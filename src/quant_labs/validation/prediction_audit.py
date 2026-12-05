"""
SignalFlow AI - Prediction Accountability Audit Service
Non-destructively inspects historical prediction records in forex_prediction_ledger
to verify completeness, target-price reconstruction math, interval ordering,
settlement validity, and timezone/horizon integrity without overwriting records.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.evaluation.accountability import PredictionAccountabilityLedger
from src.forex_data.base import normalize_forex_symbol


class PredictionAuditService:
    """
    Audits stored prediction records without ever mutating historical rows.
    Flags incomplete, inconsistent, or premature-settlement records explicitly.
    """

    def __init__(self, ledger: Optional[PredictionAccountabilityLedger] = None):
        self.ledger = ledger or PredictionAccountabilityLedger()

    @staticmethod
    def _parse_utc(ts_str: Optional[str]) -> Optional[datetime]:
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
            return None

    def audit_ledger(self, symbol: Optional[str] = None, limit: int = 100) -> Dict[str, Any]:
        """
        Inspects up to `limit` recent prediction records and computes an integrity audit report.
        """
        records = self.ledger.get_recent_predictions(symbol=symbol, limit=limit)
        stats = self.ledger.get_ledger_stats(symbol=symbol)

        audited_records: List[Dict[str, Any]] = []
        valid_count = 0
        flagged_count = 0

        for r in records:
            flags: List[str] = []

            pred_dt = self._parse_utc(r.get("prediction_timestamp"))
            hz_dt = self._parse_utc(r.get("horizon_timestamp"))
            if pred_dt is None:
                flags.append("INVALID_PREDICTION_TIMESTAMP")
            if hz_dt is None:
                flags.append("INVALID_HORIZON_TIMESTAMP")
            if pred_dt is not None and hz_dt is not None and hz_dt <= pred_dt:
                flags.append("HORIZON_NOT_AFTER_PREDICTION")

            base_p = float(r.get("current_price") or 0.0)
            target_p = float(r.get("predicted_target_price") or 0.0)
            pred_ret = float(r.get("predicted_return") or 0.0)
            q10 = float(r.get("quantile_10") or 0.0)
            q90 = float(r.get("quantile_90") or 0.0)

            if base_p <= 0:
                flags.append("NON_POSITIVE_BASE_PRICE")
            else:
                expected_target = base_p * (1.0 + pred_ret)
                rel_diff = abs(target_p - expected_target) / base_p
                if rel_diff > 1e-3:
                    flags.append("TARGET_PRICE_FORMULA_MISMATCH")

            if q10 > q90:
                flags.append("INVERTED_PREDICTION_INTERVAL")

            if r.get("predicted_direction") not in ("Bullish", "Bearish", "Sideways"):
                flags.append("INVALID_DIRECTION_LABEL")

            # Settlement integrity checks (only on settled records)
            if r.get("is_settled"):
                real_p = r.get("realized_price")
                real_ret = r.get("realized_return")
                if real_p is None or float(real_p) <= 0:
                    flags.append("MISSING_REALIZED_SETTLEMENT_PRICE")
                elif real_ret is not None and base_p > 0:
                    computed_ret = (float(real_p) - base_p) / base_p
                    if abs(computed_ret - float(real_ret)) > 1e-3:
                        flags.append("REALIZED_RETURN_MISMATCH")

                settle_ts = r.get("settlement_timestamp")
                if settle_ts:
                    settle_dt = self._parse_utc(settle_ts)
                    if settle_dt is not None and hz_dt is not None and settle_dt < hz_dt:
                        flags.append("PREMATURE_SETTLEMENT")

            if flags:
                flagged_count += 1
            else:
                valid_count += 1

            audited_records.append({
                "id": r["id"],
                "symbol": r["symbol"],
                "timeframe": r["timeframe"],
                "prediction_timestamp": r["prediction_timestamp"],
                "horizon_timestamp": r["horizon_timestamp"],
                "current_price": r["current_price"],
                "predicted_target_price": r["predicted_target_price"],
                "predicted_direction": r["predicted_direction"],
                "quantile_10": r["quantile_10"],
                "quantile_90": r["quantile_90"],
                "realized_price": r["realized_price"],
                "realized_return": r["realized_return"],
                "is_direction_correct": r["is_direction_correct"],
                "is_within_interval": r["is_within_interval"],
                "is_settled": r["is_settled"],
                "model_version": r.get("model_version", "v1-prod"),
                "audit_status": "FLAGGED" if flags else "VALID",
                "flags": flags,
            })

        return {
            "symbol": normalize_forex_symbol(symbol) if symbol else "ALL",
            "audit_status": "PASS" if flagged_count == 0 else "WARNING",
            "total_audited": len(audited_records),
            "valid_records": valid_count,
            "flagged_records": flagged_count,
            "scorecard": stats,
            "records": audited_records,
        }
