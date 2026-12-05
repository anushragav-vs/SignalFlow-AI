"""
SignalFlow AI - Statistical Model Drift Monitor
Detects feature distribution shift (Population Stability Index & KS test),
volatility regime changes, and rolling forecast error degradation cleanly
without generating noise alerts or silently retraining production models.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
import uuid
import numpy as np
from scipy.stats import ks_2samp

from src.evaluation.accountability import PredictionAccountabilityLedger
from src.features.feature_pipeline import FeaturePipeline
from src.forex_data.base import ForexCandle, normalize_forex_symbol
from src.quant_labs.storage import QuantLabsStorage

MONITORED_DRIFT_FEATURES = [
    "return_1",
    "high_low_ratio",
    "body_to_range_ratio",
    "volatility_12",
    "news_decayed_sentiment",
    "news_count_24h",
]

# Rolling multi-bar features carry higher autocorrelation across adjacent bars;
# require both stronger PSI and tighter KS significance to avoid false alerts.
AUTOCORRELATED_FEATURES = {"volatility_12", "news_decayed_sentiment", "news_count_24h"}


def compute_psi(reference: np.ndarray, recent: np.ndarray, n_bins: int = 8) -> float:
    """
    Computes Population Stability Index (PSI) using reference quantile bins
    and Jeffreys/Laplace (+0.5) bin smoothing + adaptive bin count to prevent
    spurious false alarms on finite-sample fluctuations.
    """
    ref = np.asarray(reference, dtype=float)
    rec = np.asarray(recent, dtype=float)
    ref = ref[~np.isnan(ref)]
    rec = rec[~np.isnan(rec)]

    if len(ref) < 5 or len(rec) < 5:
        return 0.0
    if float(np.std(ref)) < 1e-12 and float(np.std(rec)) < 1e-12:
        return 0.0

    eff_bins = min(n_bins, max(3, min(len(ref), len(rec)) // 8))
    quantiles = np.linspace(0.0, 1.0, eff_bins + 1)
    edges = np.quantile(ref, quantiles)
    edges = np.unique(edges)
    if len(edges) < 3:
        return 0.0

    edges[0] = -np.inf
    edges[-1] = np.inf

    ref_counts, _ = np.histogram(ref, bins=edges)
    rec_counts, _ = np.histogram(rec, bins=edges)

    k = len(ref_counts)
    ref_pct = (ref_counts + 0.5) / (len(ref) + 0.5 * k)
    rec_pct = (rec_counts + 0.5) / (len(rec) + 0.5 * k)
    psi_val = float(np.sum((rec_pct - ref_pct) * np.log(rec_pct / ref_pct)))
    return round(max(0.0, psi_val), 4)


class ModelDriftMonitor:
    """
    Computes statistical drift indicators and persists snapshots without
    mutating or retraining production models.
    """

    def __init__(
        self,
        storage: Optional[QuantLabsStorage] = None,
        ledger: Optional[PredictionAccountabilityLedger] = None,
        psi_warning_threshold: float = 0.20,
        psi_alert_threshold: float = 0.30,
        ks_alpha: float = 0.01,
        min_window_samples: int = 15,
    ):
        self.storage = storage or QuantLabsStorage()
        self.ledger = ledger or PredictionAccountabilityLedger()
        self.pipeline = FeaturePipeline(warmup_periods=20)
        self.psi_warning_threshold = psi_warning_threshold
        self.psi_alert_threshold = psi_alert_threshold
        self.ks_alpha = ks_alpha
        self.min_window_samples = min_window_samples

    def evaluate_drift(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        raw_signals: Optional[List[Dict[str, Any]]] = None,
        model_version: str = "v1-prod",
        persist: bool = True,
    ) -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol)
        signals = raw_signals or []

        if len(candles) < (self.min_window_samples * 2) + 20:
            return {
                "symbol": norm_sym,
                "timeframe": timeframe,
                "model_version": model_version,
                "drift_status": "INSUFFICIENT_DATA",
                "auto_retrain_triggered": False,
                "psi_max": 0.0,
                "ks_pvalue_min": 1.0,
                "rolling_error_delta": 0.0,
                "volatility_regime": {"status": "unknown", "ratio": 1.0},
                "feature_drifts": [],
                "warnings": [
                    f"Need >= {(self.min_window_samples * 2) + 20} candles to compare reference vs recent distribution cleanly (got {len(candles)})."
                ],
            }

        df = self.pipeline.transform(
            candles=candles,
            symbol=norm_sym,
            timeframe=timeframe,
            raw_signals=signals,
            include_targets=False,
            drop_warmup=True,
        )

        split_idx = len(df) // 2
        if split_idx < self.min_window_samples or (len(df) - split_idx) < self.min_window_samples:
            return {
                "symbol": norm_sym,
                "timeframe": timeframe,
                "model_version": model_version,
                "drift_status": "INSUFFICIENT_DATA",
                "auto_retrain_triggered": False,
                "psi_max": 0.0,
                "ks_pvalue_min": 1.0,
                "rolling_error_delta": 0.0,
                "volatility_regime": {"status": "unknown", "ratio": 1.0},
                "feature_drifts": [],
                "warnings": ["Insufficient post-warmup samples to perform two-window drift test."],
            }

        ref_df = df.iloc[:split_idx]
        rec_df = df.iloc[split_idx:]

        feature_drifts: List[Dict[str, Any]] = []
        warnings: List[str] = []
        psi_max = 0.0
        ks_min_p = 1.0

        for col in MONITORED_DRIFT_FEATURES:
            if col not in df.columns:
                continue
            ref_vals = ref_df[col].fillna(0.0).to_numpy(dtype=float)
            rec_vals = rec_df[col].fillna(0.0).to_numpy(dtype=float)

            psi = compute_psi(ref_vals, rec_vals)
            if float(np.std(ref_vals)) < 1e-12 and float(np.std(rec_vals)) < 1e-12:
                ks_stat, ks_p = 0.0, 1.0
            else:
                ks_res = ks_2samp(ref_vals, rec_vals)
                ks_stat = round(float(ks_res.statistic), 4)
                ks_p = round(float(ks_res.pvalue), 5)

            psi_max = max(psi_max, psi)
            ks_min_p = min(ks_min_p, ks_p)

            is_autocorr = col in AUTOCORRELATED_FEATURES
            col_psi_alert = max(self.psi_alert_threshold * (2.0 if is_autocorr else 1.0), self.psi_alert_threshold)
            col_ks_alpha = self.ks_alpha * (0.25 if is_autocorr else 1.0)

            col_status = "STABLE"
            if (psi >= col_psi_alert and ks_p < col_ks_alpha) or (not is_autocorr and psi >= col_psi_alert * 1.5):
                col_status = "DRIFT_DETECTED"
                warnings.append(f"Distribution shift in '{col}' (PSI={psi:.3f}, KS p={ks_p:.4f}).")
            elif psi >= self.psi_warning_threshold * (2.0 if is_autocorr else 1.0):
                col_status = "WATCH"

            feature_drifts.append({
                "feature": col,
                "psi": psi,
                "ks_statistic": ks_stat,
                "ks_pvalue": ks_p,
                "ref_mean": round(float(np.mean(ref_vals)), 6),
                "rec_mean": round(float(np.mean(rec_vals)), 6),
                "status": col_status,
            })

        # Volatility regime comparison
        vol_ref = float(np.mean(ref_df["volatility_12"].fillna(0.0)))
        vol_rec = float(np.mean(rec_df["volatility_12"].fillna(0.0)))
        vol_ratio = round(vol_rec / vol_ref, 3) if vol_ref > 1e-10 else 1.0
        vol_regime = (
            "ELEVATED_VOLATILITY"
            if vol_ratio >= 1.6
            else ("COMPRESSED_VOLATILITY" if vol_ratio <= 0.6 else "NORMAL")
        )
        if vol_regime == "ELEVATED_VOLATILITY":
            warnings.append(f"Realized volatility regime expanded {vol_ratio:.2f}x relative to reference window.")

        # Rolling prediction error & direction-share drift from Accountability Ledger
        rolling_error_delta, ledger_drift = self._evaluate_ledger_drift(norm_sym)

        # Conservative global drift classification (avoid noisy alerts from minor single-feature jitters)
        drifted_cols = sum(1 for d in feature_drifts if d["status"] == "DRIFT_DETECTED")
        stationary_drifted = sum(
            1 for d in feature_drifts if d["status"] == "DRIFT_DETECTED" and d["feature"] not in AUTOCORRELATED_FEATURES
        )
        if stationary_drifted >= 1 or (drifted_cols >= 2 and vol_regime != "NORMAL"):
            overall_status = "ALERT"
        elif drifted_cols >= 1 or vol_regime != "NORMAL":
            overall_status = "WATCH"
        else:
            overall_status = "STABLE"

        snapshot_id = f"drift_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"
        result = {
            "snapshot_id": snapshot_id,
            "symbol": norm_sym,
            "timeframe": timeframe,
            "model_version": model_version,
            "drift_status": overall_status,
            "auto_retrain_triggered": False,
            "psi_max": round(psi_max, 4),
            "ks_pvalue_min": round(ks_min_p, 5),
            "rolling_error_delta": rolling_error_delta,
            "reference_samples": int(len(ref_df)),
            "recent_samples": int(len(rec_df)),
            "volatility_regime": {
                "status": vol_regime,
                "ratio": vol_ratio,
                "ref_vol": round(vol_ref, 6),
                "rec_vol": round(vol_rec, 6),
            },
            "ledger_drift": ledger_drift,
            "feature_drifts": feature_drifts,
            "warnings": warnings,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        if persist:
            self.storage.save_drift_snapshot({
                "snapshot_id": snapshot_id,
                "symbol": norm_sym,
                "timeframe": timeframe,
                "model_version": model_version,
                "drift_status": overall_status,
                "psi_max": result["psi_max"],
                "ks_pvalue_min": result["ks_pvalue_min"],
                "rolling_error_delta": rolling_error_delta,
                "details": {
                    "volatility_regime": result["volatility_regime"],
                    "ledger_drift": ledger_drift,
                    "warnings": warnings,
                },
                "created_at": result["created_at"],
            })

        return result

    def _evaluate_ledger_drift(self, symbol: str) -> tuple[float, Dict[str, Any]]:
        """Compares early vs recent prediction errors and directional shares in ledger."""
        records = self.ledger.get_recent_predictions(symbol=symbol, limit=100)
        settled = [r for r in records if r.get("is_settled") and r.get("realized_return") is not None]
        # Reverse so chronological
        settled = list(reversed(settled))
        if len(settled) < 6:
            return 0.0, {
                "status": "insufficient_settled_history",
                "settled_count": len(settled),
                "early_mae": None,
                "recent_mae": None,
            }

        mid = len(settled) // 2
        early_errs = [abs(float(r["realized_return"]) - float(r["predicted_return"])) for r in settled[:mid]]
        recent_errs = [abs(float(r["realized_return"]) - float(r["predicted_return"])) for r in settled[mid:]]
        early_mae = float(np.mean(early_errs))
        recent_mae = float(np.mean(recent_errs))
        delta = round(recent_mae - early_mae, 6)

        return delta, {
            "status": "evaluated",
            "settled_count": len(settled),
            "early_mae": round(early_mae, 6),
            "recent_mae": round(recent_mae, 6),
            "error_delta": delta,
        }
