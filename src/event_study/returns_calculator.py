"""
SignalFlow AI - Causal Post-Event Returns & Abnormal Return Calculator
Strictly prevents look-ahead bias:
  - Never uses pre-event candles as post-event outcomes
  - Selects first complete bar opening strictly after event_dt (or first trading
    session close strictly after event_dt for daily horizons)
  - Respects US Equity vs 24x5 FX/Metal trading sessions, weekends, and holidays
  - Distinguishes missing market data explicitly from zero returns
  - Supports both Category Benchmark AR and strictly pre-event OLS Market Model AR
"""

from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo
import numpy as np

from src.event_study.benchmark import BenchmarkBar
from src.event_study.models import (
    BenchmarkMethodology,
    EventReturnObservation,
    EventWindow,
    NormalizedNewsEvent,
    WINDOW_TO_CANDLE_SPEC,
)
from src.forex_data.base import TIMEFRAME_MINUTES, ForexCandle

NY_TZ = ZoneInfo("America/New_York")


def _parse_utc(ts_str: Optional[str]) -> Optional[datetime]:
    if not ts_str or not isinstance(ts_str, str):
        return None
    clean = ts_str.strip().replace(" ", "T")
    if clean.endswith("Z"):
        clean = clean[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _session_close_utc_for_daily(bar_dt: datetime, asset_class: str) -> datetime:
    """Maps a daily candle date into exact trading-session close time in UTC."""
    d = bar_dt.date()
    if (asset_class or "").upper() == "EQUITY":
        # NYSE / NASDAQ cash market close 16:00 America/New_York
        local_close = datetime(d.year, d.month, d.day, 16, 0, 0, tzinfo=NY_TZ)
        return local_close.astimezone(timezone.utc)
    # FX/Metals NY rollover close 17:00 America/New_York
    local_close = datetime(d.year, d.month, d.day, 17, 0, 0, tzinfo=NY_TZ)
    return local_close.astimezone(timezone.utc)


def _classify_session_delay(
    event_dt: datetime,
    entry_dt: datetime,
    asset_class: str,
    timeframe: str,
) -> str:
    delay_hours = (entry_dt - event_dt).total_seconds() / 3600.0
    if event_dt.weekday() >= 5:
        return "weekend_next_open"
    if (asset_class or "").upper() == "EQUITY":
        ny_ev = event_dt.astimezone(NY_TZ)
        mins = ny_ev.hour * 60 + ny_ev.minute
        if mins < (9 * 60 + 30) or mins >= (16 * 60):
            return "after_hours_next_open"
    tf_mins = TIMEFRAME_MINUTES.get(timeframe, 15)
    if delay_hours > max(4.0, (tf_mins * 2.0) / 60.0):
        return "outside_session_next_open"
    return "in_session"


def _match_benchmark_bar(
    target_dt: datetime,
    bench_dts: Sequence[datetime],
    bench_bars: Sequence[BenchmarkBar],
    max_tolerance_sec: int,
    timeframe: str = "1h",
    min_dt_exclusive: Optional[datetime] = None,
) -> Optional[BenchmarkBar]:
    """
    Matches benchmark observation cleanly to target_dt:
      - For daily ('1D') bars: strictly matches identical trading calendar date
        in UTC/NY date space so timezone clock offsets across providers never
        mismatch adjacent dates across holidays/weekends.
      - For intraday bars: requires strictly causal ordering (b_dt > min_dt_exclusive
        when provided) and shortest distance within tolerance.
    """
    if not bench_dts:
        return None

    if timeframe == "1D":
        target_date = target_dt.date()
        for b_dt, bar in zip(bench_dts, bench_bars):
            if b_dt.date() == target_date:
                return bar
        return None

    pos = bisect_left(bench_dts, target_dt)
    candidates: List[Tuple[float, BenchmarkBar]] = []
    for idx in (pos - 1, pos, pos + 1):
        if 0 <= idx < len(bench_dts):
            b_dt = bench_dts[idx]
            if min_dt_exclusive is not None and b_dt <= min_dt_exclusive:
                continue
            diff = abs((b_dt - target_dt).total_seconds())
            if diff <= max_tolerance_sec:
                candidates.append((diff, bench_bars[idx]))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def _estimate_pre_event_ols_market_model(
    asset_dts: Sequence[datetime],
    asset_candles: Sequence[ForexCandle],
    entry_idx: int,
    bench_dts: Sequence[datetime],
    bench_bars: Sequence[BenchmarkBar],
    tolerance_sec: int,
    timeframe: str = "1h",
    lookback: int = 60,
    min_pairs: int = 20,
) -> Optional[Tuple[float, float]]:
    """
    Fits 1-factor OLS R_asset,t = alpha + beta * R_bench,t strictly using bars
    at indices <= entry_idx - 1 (zero post-event leakage).
    """
    start_idx = max(1, entry_idx - lookback)
    if (entry_idx - start_idx) < min_pairs or not bench_dts:
        return None

    r_asset: List[float] = []
    r_bench: List[float] = []
    for idx in range(start_idx, entry_idx):
        prev_c = asset_candles[idx - 1].close
        curr_c = asset_candles[idx].close
        if prev_c <= 0 or curr_c <= 0:
            continue
        b_prev = _match_benchmark_bar(asset_dts[idx - 1], bench_dts, bench_bars, tolerance_sec, timeframe=timeframe)
        b_curr = _match_benchmark_bar(asset_dts[idx], bench_dts, bench_bars, tolerance_sec, timeframe=timeframe)
        if b_prev is None or b_curr is None or b_prev.close <= 0 or b_curr.close <= 0:
            continue
        r_asset.append((curr_c / prev_c) - 1.0)
        r_bench.append((b_curr.close / b_prev.close) - 1.0)

    if len(r_asset) < min_pairs:
        return None

    x = np.asarray(r_bench, dtype=float)
    y = np.asarray(r_asset, dtype=float)
    var_x = float(np.var(x))
    if var_x < 1e-16:
        return None
    cov_xy = float(np.mean((x - np.mean(x)) * (y - np.mean(y))))
    beta = cov_xy / var_x
    alpha = float(np.mean(y) - beta * np.mean(x))
    return round(alpha, 8), round(beta, 6)


class EventReturnsCalculator:
    """
    Computes strictly non-anticipative post-event returns and abnormal returns.
    """

    def compute_observation(
        self,
        event: NormalizedNewsEvent,
        window: EventWindow,
        candles: Sequence[ForexCandle],
        benchmark_symbol: Optional[str] = None,
        benchmark_bars: Optional[Sequence[BenchmarkBar]] = None,
        methodology: BenchmarkMethodology = "category_benchmark",
    ) -> EventReturnObservation:
        timeframe, horizon_steps = WINDOW_TO_CANDLE_SPEC[window]
        event_key = f"{event.signal_id}:{event.canonical_symbol}:{window}:{methodology}"

        base_obs = EventReturnObservation(
            event_key=event_key,
            signal_id=event.signal_id,
            canonical_symbol=event.canonical_symbol,
            asset_class=event.asset_class,
            headline=event.headline,
            sentiment=event.sentiment,
            confidence=event.confidence,
            confidence_bucket=event.confidence_bucket,
            publisher=event.publisher,
            event_category=event.event_category,
            event_group_id=event.event_group_id,
            is_primary_in_group=event.is_primary_in_group,
            published_timestamp=event.published_timestamp,
            event_timestamp=event.event_timestamp,
            timestamp_source=event.timestamp_source,
            event_window=window,
            candle_timeframe=timeframe,
            benchmark_symbol=None if methodology == "raw_zero_drift" else benchmark_symbol,
            benchmark_methodology=methodology,
        )

        ev_dt = _parse_utc(event.event_timestamp)
        if ev_dt is None:
            base_obs.data_status = "invalid_event_timestamp"
            return base_obs

        # Filter to valid, complete, strictly chronological candles
        valid_pairs: List[Tuple[datetime, ForexCandle]] = []
        last_dt: Optional[datetime] = None
        for c in sorted(candles, key=lambda item: item.timestamp):
            if not c.is_complete or c.close <= 0:
                continue
            dt = _parse_utc(c.timestamp)
            if dt is None:
                continue
            if last_dt is not None and dt <= last_dt:
                continue
            last_dt = dt
            valid_pairs.append((dt, c))

        if not valid_pairs:
            base_obs.data_status = "missing_entry_candle"
            base_obs.notes = f"No {timeframe} candles available for {event.canonical_symbol}."
            return base_obs

        asset_dts = [p[0] for p in valid_pairs]
        asset_candles = [p[1] for p in valid_pairs]

        # Strictly select FIRST eligible candle AFTER event publication
        if timeframe == "1D":
            effective_dts = [_session_close_utc_for_daily(dt, event.asset_class) for dt in asset_dts]
            entry_idx = bisect_right(effective_dts, ev_dt)
            max_entry_wait = timedelta(days=5)  # allow long holiday weekend
            max_exit_span = timedelta(days=horizon_steps * 4 + 5)
            bench_tolerance_sec = 36 * 3600
        else:
            effective_dts = asset_dts
            entry_idx = bisect_right(asset_dts, ev_dt)
            max_entry_wait = timedelta(days=4)  # weekend / holiday market open lag
            bar_min = TIMEFRAME_MINUTES.get(timeframe, 15)
            max_exit_span = timedelta(days=4, minutes=bar_min * horizon_steps * 2)
            bench_tolerance_sec = max(300, bar_min * 60)

        if entry_idx >= len(asset_candles):
            base_obs.data_status = "missing_entry_candle"
            base_obs.notes = "Event occurred after latest available market observation."
            return base_obs

        entry_dt = asset_dts[entry_idx]
        entry_candle = asset_candles[entry_idx]

        # Enforce strict look-ahead invariant on resolved timestamp
        assert effective_dts[entry_idx] > ev_dt, "Look-ahead violation: entry candle <= event timestamp"

        if (effective_dts[entry_idx] - ev_dt) > max_entry_wait:
            base_obs.data_status = "missing_entry_candle"
            base_obs.session_status = "missing_data"
            base_obs.notes = (
                f"First subsequent candle ({entry_candle.timestamp}) exceeds max session gap "
                "after event publication; missing interval data not interpolated."
            )
            return base_obs

        exit_idx = entry_idx + horizon_steps
        if exit_idx >= len(asset_candles):
            base_obs.data_status = "insufficient_post_event_bars"
            base_obs.entry_timestamp = entry_candle.timestamp
            base_obs.entry_price = entry_candle.close
            base_obs.session_status = _classify_session_delay(ev_dt, effective_dts[entry_idx], event.asset_class, timeframe)
            base_obs.notes = f"Insufficient post-event {timeframe} bars for horizon={window}."
            return base_obs

        exit_dt = asset_dts[exit_idx]
        exit_candle = asset_candles[exit_idx]
        if (exit_dt - entry_dt) > max_exit_span:
            base_obs.data_status = "missing_exit_candle"
            base_obs.entry_timestamp = entry_candle.timestamp
            base_obs.entry_price = entry_candle.close
            base_obs.notes = "Excessive time gap between entry and exit bars indicates missing market data."
            return base_obs

        actual_ret = (exit_candle.close / entry_candle.close) - 1.0
        session_status = _classify_session_delay(ev_dt, effective_dts[entry_idx], event.asset_class, timeframe)

        base_obs.entry_timestamp = entry_candle.timestamp
        base_obs.exit_timestamp = exit_candle.timestamp
        base_obs.entry_price = round(float(entry_candle.close), 6)
        base_obs.exit_price = round(float(exit_candle.close), 6)
        base_obs.session_status = session_status
        base_obs.candle_provider = exit_candle.provider
        base_obs.retrieved_at = datetime.now(timezone.utc).isoformat()
        base_obs.actual_return = round(float(actual_ret), 8)

        # Benchmark alignment & Abnormal Return calculation
        use_zero_drift = (
            methodology == "raw_zero_drift"
            or (methodology == "category_benchmark" and event.asset_class in ("FOREX", "METAL"))
        )
        if use_zero_drift:
            base_obs.benchmark_symbol = (
                "ZERO_DRIFT"
                if methodology == "raw_zero_drift"
                else ("ZERO_DRIFT_FX" if event.asset_class == "FOREX" else "ZERO_DRIFT_METAL")
            )
            bench_ret = 0.0
            abnormal_ret = actual_ret
        else:
            b_pairs: List[Tuple[datetime, BenchmarkBar]] = []
            for b in sorted(benchmark_bars or [], key=lambda x: x.timestamp):
                bdt = _parse_utc(b.timestamp)
                if bdt is not None and b.close > 0:
                    b_pairs.append((bdt, b))
            bench_dts = [p[0] for p in b_pairs]
            bench_list = [p[1] for p in b_pairs]

            # Strict causal entry: benchmark entry must NOT precede ev_dt for intraday bars
            b_entry = _match_benchmark_bar(
                entry_dt,
                bench_dts,
                bench_list,
                bench_tolerance_sec,
                timeframe=timeframe,
                min_dt_exclusive=ev_dt if timeframe != "1D" else None,
            )
            b_entry_dt = _parse_utc(b_entry.timestamp) if b_entry else None
            b_exit = _match_benchmark_bar(
                exit_dt,
                bench_dts,
                bench_list,
                bench_tolerance_sec,
                timeframe=timeframe,
                min_dt_exclusive=b_entry_dt if timeframe != "1D" else None,
            )

            if b_entry is None or b_exit is None or b_entry.close <= 0:
                base_obs.data_status = "missing_benchmark"
                base_obs.notes = (
                    f"Aligned benchmark candles unavailable for {benchmark_symbol or event.asset_class}; "
                    "abnormal return withheld rather than fabricated."
                )
                return base_obs

            bench_ret = (b_exit.close / b_entry.close) - 1.0
            base_obs.benchmark_entry_price = round(float(b_entry.close), 6)
            base_obs.benchmark_exit_price = round(float(b_exit.close), 6)

            if methodology == "market_model_ols":
                mm = _estimate_pre_event_ols_market_model(
                    asset_dts=asset_dts,
                    asset_candles=asset_candles,
                    entry_idx=entry_idx,
                    bench_dts=bench_dts,
                    bench_bars=bench_list,
                    tolerance_sec=bench_tolerance_sec,
                    timeframe=timeframe,
                )
                if mm is None:
                    base_obs.data_status = "insufficient_pre_event_market_model"
                    base_obs.benchmark_return = round(float(bench_ret), 8)
                    base_obs.notes = "Fewer than 20 aligned pre-event return pairs for OLS Market Model."
                    return base_obs
                alpha, beta = mm
                expected_ret = (alpha * horizon_steps) + (beta * bench_ret)
                abnormal_ret = actual_ret - expected_ret
                base_obs.market_model_alpha = alpha
                base_obs.market_model_beta = beta
            else:
                abnormal_ret = actual_ret - bench_ret

        base_obs.benchmark_return = round(float(bench_ret), 8)
        base_obs.abnormal_return = round(float(abnormal_ret), 8)
        base_obs.data_status = "valid"

        # Directional metrics strictly restricted to Bullish / Bearish (never Neutral)
        if event.sentiment == "Bullish":
            base_obs.direction_correct = bool(abnormal_ret > 0)
            base_obs.false_positive = bool(abnormal_ret <= 0)
        elif event.sentiment == "Bearish":
            base_obs.direction_correct = bool(abnormal_ret < 0)
            base_obs.false_positive = bool(abnormal_ret >= 0)
        else:
            base_obs.direction_correct = None
            base_obs.false_positive = None

        return base_obs
