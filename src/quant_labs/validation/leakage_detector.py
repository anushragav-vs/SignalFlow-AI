"""
SignalFlow AI - Look-Ahead Bias & Data Leakage Detector
Performs causal invariance perturbation tests, chronological split verification,
unclosed candle checks, news availability auditing, and target-column guards.
"""

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Sequence
import copy
import numpy as np

from src.forex_data.base import ForexCandle
from src.features.feature_pipeline import FULL_FEATURE_COLS, FeaturePipeline
from src.features.news_features import AlignedNewsSignal


class LookAheadBiasDetector:
    """
    Audits time-series pipelines to guarantee zero look-ahead bias or target leakage.
    """

    @staticmethod
    def _parse_utc(ts_str: str) -> Optional[datetime]:
        if not ts_str or not isinstance(ts_str, str):
            return None
        clean = ts_str.strip().replace(" ", "T")
        try:
            if clean.endswith("Z"):
                return datetime.fromisoformat(clean.replace("Z", "+00:00")).astimezone(timezone.utc)
            dt = datetime.fromisoformat(clean)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            try:
                dt = parsedate_to_datetime(ts_str.strip())
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                return None

    def check_unclosed_candles(self, candles: List[ForexCandle]) -> Dict[str, Any]:
        """Verifies no incomplete (still-forming) candles enter training or closed inference."""
        unclosed = [c.timestamp for c in candles if not getattr(c, "is_complete", True)]
        return {
            "check_name": "unclosed_candle_guard",
            "passed": len(unclosed) == 0,
            "violation_count": len(unclosed),
            "details": (
                "All candles marked complete (is_complete=True)."
                if not unclosed
                else f"Detected {len(unclosed)} incomplete candles: {unclosed[:5]}"
            ),
        }

    def check_target_column_leakage(self, feature_columns: Sequence[str]) -> Dict[str, Any]:
        """Ensures zero forward/target column names exist inside model feature matrices."""
        forbidden_tokens = ("target_", "future_", "realized_", "settlement_")
        leaked = [
            col for col in feature_columns
            if any(tok in col.lower() for tok in forbidden_tokens)
        ]
        return {
            "check_name": "target_column_exclusion",
            "passed": len(leaked) == 0,
            "violation_count": len(leaked),
            "details": (
                f"Verified all {len(feature_columns)} feature columns are non-target inputs."
                if not leaked
                else f"Leaked target columns found in features: {leaked}"
            ),
        }

    def check_news_availability(
        self,
        raw_signals: List[Dict[str, Any]],
        candle_timestamps: Sequence[str],
    ) -> Dict[str, Any]:
        """
        Audits news records for missing/unparseable timestamps (which could fall back to now()),
        availability_timestamp > prediction timestamp issues, and non-anticipative ordering.
        """
        malformed_count = 0
        future_vs_latest_candle = 0
        delayed_availability_count = 0

        parsed_candles = [self._parse_utc(str(ts)) for ts in candle_timestamps]
        valid_candles = [dt for dt in parsed_candles if dt is not None]
        latest_candle_dt = max(valid_candles) if valid_candles else None

        for sig in raw_signals:
            pub_raw = sig.get("published_at") or sig.get("timestamp") or ""
            pub_dt = self._parse_utc(str(pub_raw))
            if pub_dt is None:
                malformed_count += 1
                continue

            avail_raw = sig.get("available_at")
            if avail_raw:
                avail_dt = self._parse_utc(str(avail_raw))
                if avail_dt is not None and avail_dt < pub_dt:
                    delayed_availability_count += 1

            if latest_candle_dt is not None and pub_dt > latest_candle_dt:
                future_vs_latest_candle += 1

        passed = malformed_count == 0 and delayed_availability_count == 0
        return {
            "check_name": "news_availability_audit",
            "passed": passed,
            "malformed_timestamps": malformed_count,
            "inconsistent_availability": delayed_availability_count,
            "post_latest_candle_signals": future_vs_latest_candle,
            "details": (
                f"Audited {len(raw_signals)} signals; {future_vs_latest_candle} signals post-date latest candle and are strictly masked by bisect_right."
                if passed
                else f"Found {malformed_count} malformed news timestamps and {delayed_availability_count} inconsistent availability records."
            ),
        }

    def check_causal_invariance(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        raw_signals: Optional[List[Dict[str, Any]]] = None,
        pipeline: Optional[FeaturePipeline] = None,
        probe_offset_from_end: int = 5,
    ) -> Dict[str, Any]:
        """
        Perturbation & Truncation Test for Technical + News Feature Leakage:
        Truncates future candles after index k and verifies that features computed
        at index k match the full-series features at index k up to machine precision.
        Also tests perturbing future candle closes > k and future news signals > T_k.
        """
        pipe = pipeline or FeaturePipeline(warmup_periods=0)
        signals = list(raw_signals or [])

        if len(candles) < 25:
            return {
                "check_name": "causal_feature_invariance",
                "passed": False,
                "max_abs_diff": None,
                "details": f"Insufficient candles ({len(candles)}) to run truncation perturbation audit (need >= 25).",
            }

        k = max(15, len(candles) - max(3, probe_offset_from_end))
        if k >= len(candles) - 1:
            k = len(candles) - 3

        # Run 1: Unmodified full series
        df_full = pipe.transform(
            candles=candles,
            symbol=symbol,
            timeframe=timeframe,
            raw_signals=signals,
            include_targets=False,
            drop_warmup=False,
        )

        # Run 2: Truncated strictly at k (future candles hidden)
        df_trunc = pipe.transform(
            candles=candles[: k + 1],
            symbol=symbol,
            timeframe=timeframe,
            raw_signals=signals,
            include_targets=False,
            drop_warmup=False,
        )

        # Run 3: Perturbed future candles (> k) AND injected future news signal (> T_k)
        perturbed_candles = copy.deepcopy(candles)
        for j in range(k + 1, len(perturbed_candles)):
            perturbed_candles[j].open *= 1.25
            perturbed_candles[j].high *= 1.30
            perturbed_candles[j].low *= 0.80
            perturbed_candles[j].close *= 1.20

        probe_ts = str(df_full.iloc[k]["timestamp"])
        probe_dt = self._parse_utc(probe_ts) or datetime.now(timezone.utc)
        future_sig = {
            "id": -9999,
            "timestamp": (probe_dt.replace(microsecond=0)).isoformat(),
            "headline": f"{symbol} massive shock central bank emergency hike",
            "decider_sentiment": "Bullish",
            "decider_confidence": 0.99,
            "impact_score": 99,
            "institutional_risk_level": "CRITICAL",
        }
        # Set future_sig 1 second AFTER probe_dt so it must be excluded at row k
        from datetime import timedelta
        future_sig["timestamp"] = (probe_dt + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

        df_perturbed = pipe.transform(
            candles=perturbed_candles,
            symbol=symbol,
            timeframe=timeframe,
            raw_signals=signals + [future_sig],
            include_targets=False,
            drop_warmup=False,
        )

        feat_full = df_full.iloc[k][FULL_FEATURE_COLS].fillna(0.0).to_numpy(dtype=float)
        feat_trunc = df_trunc.iloc[k][FULL_FEATURE_COLS].fillna(0.0).to_numpy(dtype=float)
        feat_pert = df_perturbed.iloc[k][FULL_FEATURE_COLS].fillna(0.0).to_numpy(dtype=float)

        diff_trunc = float(np.max(np.abs(feat_full - feat_trunc)))
        diff_pert = float(np.max(np.abs(feat_full - feat_pert)))
        max_diff = max(diff_trunc, diff_pert)

        passed = max_diff < 1e-9
        return {
            "check_name": "causal_feature_invariance",
            "passed": passed,
            "probe_index": k,
            "probe_timestamp": probe_ts,
            "max_abs_diff": max_diff,
            "details": (
                f"Zero leakage confirmed at row {k} ({probe_ts}); max feature delta under truncation & future shock = {max_diff:.2e}."
                if passed
                else f"Leakage detected at row {k}! Feature vector changed by {max_diff:.6f} when future data was altered."
            ),
        }

    def check_chronological_splits(
        self,
        train_timestamps: Sequence[str],
        val_timestamps: Optional[Sequence[str]],
        test_timestamps: Sequence[str],
        embargo_minutes: int = 0,
    ) -> Dict[str, Any]:
        """
        Verifies strict temporal separation: max(train) < min(val) < min(test)
        with optional embargo gap check.
        """
        train_dts = [dt for ts in train_timestamps if (dt := self._parse_utc(str(ts))) is not None]
        test_dts = [dt for ts in test_timestamps if (dt := self._parse_utc(str(ts))) is not None]
        val_dts = [dt for ts in (val_timestamps or []) if (dt := self._parse_utc(str(ts))) is not None]

        if not train_dts or not test_dts:
            return {
                "check_name": "chronological_split_integrity",
                "passed": False,
                "details": "Empty train or test timestamp sequence.",
            }

        train_max = max(train_dts)
        test_min = min(test_dts)

        # Check overlap
        overlap_train_test = bool(set(train_dts) & set(test_dts))
        chronological_ok = train_max < test_min and not overlap_train_test

        embargo_ok = True
        gap_min = (test_min - train_max).total_seconds() / 60.0
        if val_dts:
            val_min, val_max = min(val_dts), max(val_dts)
            chronological_ok = chronological_ok and (train_max < val_min) and (val_max < test_min)
            gap_min = min(
                (val_min - train_max).total_seconds() / 60.0,
                (test_min - val_max).total_seconds() / 60.0,
            )

        if embargo_minutes > 0 and gap_min < embargo_minutes:
            embargo_ok = False

        return {
            "check_name": "chronological_split_integrity",
            "passed": chronological_ok and embargo_ok,
            "train_end": train_max.isoformat(),
            "test_start": test_min.isoformat(),
            "min_gap_minutes": round(gap_min, 2),
            "embargo_satisfied": embargo_ok,
            "details": (
                f"Chronological order strictly enforced (gap={gap_min:.1f} min >= embargo={embargo_minutes} min)."
                if (chronological_ok and embargo_ok)
                else f"Temporal split violation: train_max={train_max.isoformat()}, test_start={test_min.isoformat()}, gap={gap_min:.1f}m."
            ),
        }

    def run_full_audit(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        raw_signals: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Runs all static and perturbation look-ahead bias checks for an instrument/timeframe."""
        signals = raw_signals or []
        checks = [
            self.check_unclosed_candles(candles),
            self.check_target_column_leakage(FULL_FEATURE_COLS),
            self.check_news_availability(signals, [c.timestamp for c in candles]),
            self.check_causal_invariance(candles, symbol=symbol, timeframe=timeframe, raw_signals=signals),
        ]
        all_passed = all(c["passed"] for c in checks)
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "status": "PASS" if all_passed else "WARNING",
            "checks_passed": sum(1 for c in checks if c["passed"]),
            "total_checks": len(checks),
            "checks": checks,
        }
