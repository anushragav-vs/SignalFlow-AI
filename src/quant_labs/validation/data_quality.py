"""
SignalFlow AI - Market Data Quality Validator
Audits historical and live OHLC candle series for structural invariants,
missing bars, duplicates, timestamp ordering, staleness, abnormal jumps,
and non-exchange continuity fallback contamination without fabricating values.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from src.market_universe.registry import market_universe_registry
from src.forex_data.base import (
    TIMEFRAME_MINUTES,
    ForexCandle,
    get_asset_class,
    normalize_forex_symbol,
)


class MarketDataValidator:
    """Validates OHLCV candle series integrity and data provenance."""

    def __init__(
        self,
        jump_threshold_pct: float = 0.03,
        zscore_jump_threshold: float = 6.0,
    ):
        self.jump_threshold_pct = jump_threshold_pct
        self.zscore_jump_threshold = zscore_jump_threshold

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
            return None

    @staticmethod
    def _is_expected_session_gap(prev_dt: datetime, curr_dt: datetime, asset_class: str = "FOREX") -> bool:
        """
        Detects normal market-closure spans without firing false missing-candle warnings:
        - FOREX / METAL (24/5): Friday ~22:00 UTC into Sunday/Monday (~40-56h).
        - EQUITY (US Cash): Overnight close (~14-18h) on weekdays & ~62-92h weekend/holiday closures.
        """
        gap_hours = (curr_dt - prev_dt).total_seconds() / 3600.0
        if (asset_class or "").upper() == "EQUITY":
            if 14.0 <= gap_hours <= 19.5 and curr_dt.weekday() < 5:
                return True
            if prev_dt.weekday() == 4 and curr_dt.weekday() == 0 and 58.0 <= gap_hours <= 72.0:
                return True
            if 36.0 <= gap_hours <= 96.0 and curr_dt.weekday() < 5:
                return True
            return False
        return prev_dt.weekday() == 4 and curr_dt.weekday() in (6, 0) and 40.0 <= gap_hours <= 56.0

    def validate_candles(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        reference_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Executes full structural and provenance audit over a candle list.
        Never mutates or fabricates missing prices.
        """
        norm_sym = normalize_forex_symbol(symbol)
        asset_class = get_asset_class(norm_sym) if market_universe_registry.is_supported(norm_sym) else "FOREX"
        now_dt = reference_time or datetime.now(timezone.utc)
        errors: List[Dict[str, Any]] = []
        warnings: List[Dict[str, Any]] = []

        # 1. Symbol & Timeframe checks
        if not norm_sym or not market_universe_registry.is_supported(norm_sym):
            warnings.append({
                "code": "UNREGISTERED_SYMBOL",
                "message": f"Symbol '{symbol}' normalized to '{norm_sym}' is outside active centralized universe.",
            })
        if timeframe not in TIMEFRAME_MINUTES:
            errors.append({
                "code": "INVALID_TIMEFRAME",
                "message": f"Unsupported timeframe '{timeframe}'. Expected one of {list(TIMEFRAME_MINUTES.keys())}.",
            })

        # 2. Missing provider / empty series check
        if not candles:
            errors.append({
                "code": "MISSING_PROVIDER_DATA",
                "message": f"No candles available for {norm_sym} ({timeframe}). Cannot compute valid forecasts.",
            })
            return {
                "symbol": norm_sym,
                "timeframe": timeframe,
                "status": "FAIL",
                "candle_count": 0,
                "checks": {
                    "ohlc_valid": False,
                    "timestamps_valid": False,
                    "chronological_order": False,
                    "no_duplicates": False,
                    "freshness_ok": False,
                    "authentic_provider": False,
                },
                "metrics": {
                    "ohlc_violations": 0,
                    "duplicate_timestamps": 0,
                    "out_of_order_count": 0,
                    "missing_gaps_count": 0,
                    "weekend_gaps_count": 0,
                    "invalid_timestamps_count": 0,
                    "price_jumps_count": 0,
                    "unclosed_candles_count": 0,
                    "synthetic_fallback_count": 0,
                    "age_minutes": None,
                },
                "errors": errors,
                "warnings": warnings,
            }

        expected_step_min = TIMEFRAME_MINUTES.get(timeframe, 60)
        parsed_rows: List[Tuple[int, Optional[datetime], ForexCandle]] = []
        invalid_ts_count = 0
        ohlc_violations = 0
        unclosed_count = 0
        synthetic_fallback_count = 0
        wrong_symbol_count = 0
        wrong_tf_count = 0

        for idx, c in enumerate(candles):
            if normalize_forex_symbol(c.symbol) != norm_sym:
                wrong_symbol_count += 1
            if c.timeframe != timeframe:
                wrong_tf_count += 1
            if not c.is_complete:
                unclosed_count += 1
            if (c.provider or "").lower() in ("continuity_cache", "synthetic", "unknown", ""):
                synthetic_fallback_count += 1

            # Strict OHLC relationship check: High >= max(Open, Close), Low <= min(Open, Close), High >= Low, > 0
            if not c.validate():
                ohlc_violations += 1
                errors.append({
                    "code": "OHLC_INVARIANT_VIOLATION",
                    "index": idx,
                    "timestamp": c.timestamp,
                    "message": f"OHLC invariant failed at {c.timestamp}: O={c.open}, H={c.high}, L={c.low}, C={c.close}",
                })

            dt = self._parse_utc(c.timestamp)
            if dt is None:
                invalid_ts_count += 1
                errors.append({
                    "code": "INVALID_TIMESTAMP",
                    "index": idx,
                    "timestamp": c.timestamp,
                    "message": f"Unparseable UTC timestamp '{c.timestamp}' at index {idx}.",
                })
            parsed_rows.append((idx, dt, c))

        if wrong_symbol_count > 0:
            errors.append({
                "code": "SYMBOL_MISMATCH",
                "message": f"Detected {wrong_symbol_count} candles with symbol != {norm_sym}.",
            })
        if wrong_tf_count > 0:
            errors.append({
                "code": "INTERVAL_MISMATCH",
                "message": f"Detected {wrong_tf_count} candles with timeframe != {timeframe}.",
            })
        if unclosed_count > 0:
            warnings.append({
                "code": "UNCLOSED_CANDLES_PRESENT",
                "message": f"Detected {unclosed_count} unclosed candles (is_complete=False).",
            })
        if synthetic_fallback_count > 0:
            warnings.append({
                "code": "NON_EXCHANGE_PROVIDER_DATA",
                "message": f"Detected {synthetic_fallback_count} candles from '{candles[-1].provider}' instead of live/historical exchange feed.",
            })

        # 3. Sequence ordering, duplicates, missing bars, and price jumps
        seen_ts = set()
        duplicate_count = 0
        out_of_order_count = 0
        missing_gaps_count = 0
        weekend_gaps_count = 0
        unexpected_interval_count = 0
        returns: List[Tuple[int, str, float]] = []

        prev_dt: Optional[datetime] = None
        prev_close: Optional[float] = None

        for idx, dt, c in parsed_rows:
            if dt is None:
                continue

            ts_key = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            if ts_key in seen_ts:
                duplicate_count += 1
                errors.append({
                    "code": "DUPLICATE_CANDLE",
                    "index": idx,
                    "timestamp": c.timestamp,
                    "message": f"Duplicate candle timestamp detected: {ts_key}",
                })
            else:
                seen_ts.add(ts_key)

            if prev_dt is not None:
                diff_min = (dt - prev_dt).total_seconds() / 60.0
                if diff_min < 0:
                    out_of_order_count += 1
                    errors.append({
                        "code": "OUT_OF_ORDER_TIMESTAMP",
                        "index": idx,
                        "timestamp": c.timestamp,
                        "message": f"Timestamp {ts_key} precedes previous candle {prev_dt.strftime('%Y-%m-%dT%H:%M:%SZ')}.",
                    })
                elif diff_min > expected_step_min * 1.5:
                    if self._is_expected_session_gap(prev_dt, dt, asset_class=asset_class):
                        weekend_gaps_count += 1
                    else:
                        missing_gaps_count += 1
                        warnings.append({
                            "code": "MISSING_CANDLE_GAP",
                            "index": idx,
                            "timestamp": ts_key,
                            "message": f"Gap of {diff_min:.1f} min detected (expected {expected_step_min} min) ending at {ts_key}.",
                        })
                elif diff_min > 0 and abs(diff_min - expected_step_min) > max(1.0, expected_step_min * 0.25):
                    unexpected_interval_count += 1
                    warnings.append({
                        "code": "IRREGULAR_CANDLE_INTERVAL",
                        "index": idx,
                        "timestamp": ts_key,
                        "message": f"Irregular interval {diff_min:.1f} min vs expected {expected_step_min} min at {ts_key}.",
                    })

            if prev_close is not None and prev_close > 0:
                ret = abs((c.close - prev_close) / prev_close)
                returns.append((idx, ts_key, ret))

            prev_dt = dt
            prev_close = c.close

        # 4. Unexpected Price Jump Detection (using robust MAD to avoid outlier masking)
        price_jumps_count = 0
        if returns:
            ret_vals = np.array([r[2] for r in returns], dtype=float)
            med = float(np.median(ret_vals))
            mad = float(np.median(np.abs(ret_vals - med)))
            robust_sigma = 1.4826 * mad if mad > 0 else float(np.std(ret_vals))
            adaptive_cutoff = max(self.jump_threshold_pct, med + self.zscore_jump_threshold * robust_sigma)
            for idx, ts_key, ret in returns:
                if ret > adaptive_cutoff:
                    price_jumps_count += 1
                    warnings.append({
                        "code": "UNEXPECTED_PRICE_JUMP",
                        "index": idx,
                        "timestamp": ts_key,
                        "message": f"Abnormal bar-to-bar return {ret * 100:.2f}% exceeds cutoff {adaptive_cutoff * 100:.2f}% at {ts_key}.",
                    })

        # 5. Market Data Freshness Check
        valid_dts = [dt for _, dt, _ in parsed_rows if dt is not None]
        age_minutes: Optional[float] = None
        freshness_ok = False
        if valid_dts:
            latest_dt = max(valid_dts)
            age_minutes = round((now_dt - latest_dt).total_seconds() / 60.0, 2)
            # Stale if older than max(2.5 * step, 60 min) during weekdays, or > 60h over weekend
            stale_limit_min = max(expected_step_min * 2.5, 60.0)
            if age_minutes <= stale_limit_min:
                freshness_ok = True
            elif age_minutes <= 60.0 * 60.0:
                warnings.append({
                    "code": "DELAYED_MARKET_DATA",
                    "message": f"Latest candle is {age_minutes:.1f} min old (may reflect weekend closure or cache).",
                })
            else:
                warnings.append({
                    "code": "STALE_MARKET_DATA",
                    "message": f"Latest candle is {age_minutes / 60.0:.1f} hours old relative to {now_dt.isoformat()}.",
                })

        status = "FAIL" if errors else ("WARNING" if warnings else "PASS")
        providers = sorted({c.provider for c in candles if c.provider})

        return {
            "symbol": norm_sym,
            "timeframe": timeframe,
            "status": status,
            "candle_count": len(candles),
            "providers": providers,
            "checks": {
                "ohlc_valid": ohlc_violations == 0,
                "timestamps_valid": invalid_ts_count == 0,
                "chronological_order": out_of_order_count == 0,
                "no_duplicates": duplicate_count == 0,
                "interval_consistent": unexpected_interval_count == 0 and wrong_tf_count == 0,
                "freshness_ok": freshness_ok,
                "authentic_provider": synthetic_fallback_count == 0,
            },
            "metrics": {
                "ohlc_violations": ohlc_violations,
                "duplicate_timestamps": duplicate_count,
                "out_of_order_count": out_of_order_count,
                "missing_gaps_count": missing_gaps_count,
                "weekend_gaps_count": weekend_gaps_count,
                "invalid_timestamps_count": invalid_ts_count,
                "price_jumps_count": price_jumps_count,
                "unclosed_candles_count": unclosed_count,
                "synthetic_fallback_count": synthetic_fallback_count,
                "age_minutes": age_minutes,
            },
            "errors": errors[:50],
            "warnings": warnings[:50],
        }
