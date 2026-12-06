"""
SignalFlow AI - Strictly Causal Market Regime Feature Calculator
Computes ADX (+DI/-DI), ATR / normalized ATR, rolling realized volatility,
moving-average slope, Kaufman efficiency ratio, and rolling historical
volatility percentile strictly from information available at or before bar T.
"""

from datetime import datetime, timedelta, timezone
import math
from typing import List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo
import numpy as np

from src.forex_data.base import TIMEFRAME_MINUTES, ForexCandle
from src.market_regime.models import RegimeConfig, RegimeFeatures

NY_TZ = ZoneInfo("America/New_York")


def parse_utc_timestamp(ts_str: Optional[str]) -> Optional[datetime]:
    """Parses ISO-8601 timestamps cleanly into UTC datetimes."""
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


def compute_bar_close_utc(bar_dt: datetime, timeframe: str, asset_class: str) -> datetime:
    """
    Computes exact completion timestamp in UTC for a market candle so causal alignment
    only exposes indicators once the bar has fully closed:
      - Intraday bars: bar_open + timeframe duration
      - Daily ('1D') bars: 16:00 ET (US equities) or 17:00 ET (24x5 FX/metals)
    """
    if timeframe == "1D":
        d = bar_dt.date()
        hour = 16 if (asset_class or "").upper() == "EQUITY" else 17
        return datetime(d.year, d.month, d.day, hour, 0, 0, tzinfo=NY_TZ).astimezone(timezone.utc)
    mins = TIMEFRAME_MINUTES.get(timeframe, 60)
    return bar_dt + timedelta(minutes=mins)


def sanitize_chronological_candles(
    candles: Sequence[ForexCandle],
    timeframe: str,
) -> Tuple[List[Tuple[datetime, ForexCandle, bool]], int, int]:
    """
    Filters incomplete/invalid candles, orders chronologically, deduplicates timestamps,
    and flags unexpected inter-bar gaps (ignoring normal weekend closures).
    Returns: ([(dt, candle, has_preceding_gap), ...], incomplete_skipped, gap_count)
    """
    incomplete_skipped = 0
    parsed: List[Tuple[datetime, ForexCandle]] = []
    for c in candles:
        if not c.is_complete or not c.validate() or c.close <= 0:
            incomplete_skipped += 1
            continue
        dt = parse_utc_timestamp(c.timestamp)
        if dt is None:
            incomplete_skipped += 1
            continue
        parsed.append((dt, c))

    parsed.sort(key=lambda item: item[0])
    deduped: List[Tuple[datetime, ForexCandle, bool]] = []
    expected_delta = timedelta(minutes=TIMEFRAME_MINUTES.get(timeframe, 60))
    gap_threshold = (
        timedelta(days=5)
        if timeframe == "1D"
        else max(timedelta(hours=4), expected_delta * 4)
    )
    gap_count = 0
    prev_dt: Optional[datetime] = None

    for dt, c in parsed:
        if prev_dt is not None and dt <= prev_dt:
            # Keep the later duplicate bar data only if identical timestamp; skip duplicate row
            continue
        has_gap = False
        if prev_dt is not None:
            diff = dt - prev_dt
            # Weekend closure Friday->Sunday/Monday typically ~48-65 hours on intraday feeds
            weekend_bridge = prev_dt.weekday() == 4 and dt.weekday() in (6, 0) and diff <= timedelta(hours=72)
            if diff > gap_threshold and not weekend_bridge:
                has_gap = True
                gap_count += 1
        deduped.append((dt, c, has_gap))
        prev_dt = dt

    return deduped, incomplete_skipped, gap_count


def _wilder_adx_and_atr(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    adx_period: int,
    atr_period: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Computes strictly backward-looking Wilder ATR, normalized ATR, +DI, -DI, and ADX.
    Entries prior to full indicator warmup remain NaN.
    """
    n = len(closes)
    atr = np.full(n, np.nan, dtype=float)
    atr_norm = np.full(n, np.nan, dtype=float)
    plus_di = np.full(n, np.nan, dtype=float)
    minus_di = np.full(n, np.nan, dtype=float)
    adx = np.full(n, np.nan, dtype=float)

    if n < 2:
        return atr, atr_norm, plus_di, minus_di, adx

    tr = np.zeros(n, dtype=float)
    plus_dm = np.zeros(n, dtype=float)
    minus_dm = np.zeros(n, dtype=float)
    tr[0] = max(0.0, highs[0] - lows[0])

    for i in range(1, n):
        hl = highs[i] - lows[i]
        hc = abs(highs[i] - closes[i - 1])
        lc = abs(lows[i] - closes[i - 1])
        tr[i] = max(hl, hc, lc)

        up_move = highs[i] - highs[i - 1]
        down_move = lows[i - 1] - lows[i]
        plus_dm[i] = up_move if (up_move > down_move and up_move > 0.0) else 0.0
        minus_dm[i] = down_move if (down_move > up_move and down_move > 0.0) else 0.0

    # 1. Wilder ATR
    if n > atr_period:
        atr_val = float(np.mean(tr[1 : atr_period + 1]))
        atr[atr_period] = atr_val
        atr_norm[atr_period] = atr_val / closes[atr_period] if closes[atr_period] > 0 else np.nan
        for i in range(atr_period + 1, n):
            atr_val = ((atr_val * (atr_period - 1)) + tr[i]) / atr_period
            atr[i] = atr_val
            atr_norm[i] = atr_val / closes[i] if closes[i] > 0 else np.nan

    # 2. Wilder +DI / -DI / ADX
    if n > adx_period:
        sm_tr = float(np.sum(tr[1 : adx_period + 1]))
        sm_pdm = float(np.sum(plus_dm[1 : adx_period + 1]))
        sm_mdm = float(np.sum(minus_dm[1 : adx_period + 1]))
        dx_vals = np.full(n, np.nan, dtype=float)

        for i in range(adx_period, n):
            if i > adx_period:
                sm_tr = sm_tr - (sm_tr / adx_period) + tr[i]
                sm_pdm = sm_pdm - (sm_pdm / adx_period) + plus_dm[i]
                sm_mdm = sm_mdm - (sm_mdm / adx_period) + minus_dm[i]

            if sm_tr > 1e-12:
                pdi = 100.0 * (sm_pdm / sm_tr)
                mdi = 100.0 * (sm_mdm / sm_tr)
            else:
                pdi = 0.0
                mdi = 0.0
            plus_di[i] = pdi
            minus_di[i] = mdi
            di_sum = pdi + mdi
            dx_vals[i] = (100.0 * abs(pdi - mdi) / di_sum) if di_sum > 1e-12 else 0.0

        adx_start = 2 * adx_period - 1
        if n > adx_start:
            seed_slice = dx_vals[adx_period : adx_start + 1]
            adx_val = float(np.mean(seed_slice))
            adx[adx_start] = adx_val
            for i in range(adx_start + 1, n):
                adx_val = ((adx_val * (adx_period - 1)) + dx_vals[i]) / adx_period
                adx[i] = adx_val

    return atr, atr_norm, plus_di, minus_di, adx


def _mid_rank_percentile_and_ratio(history: np.ndarray, current: float) -> Tuple[float, float]:
    """
    Computes empirical mid-rank percentile in [0, 1] and ratio to rolling median.
    Mid-rank prevents constant/flat ATR sequences from artificially mapping to 1.0.
    """
    valid = history[np.isfinite(history)]
    if len(valid) == 0 or not math.isfinite(current):
        return 0.5, 1.0
    below = float(np.sum(valid < current))
    equal = float(np.sum(valid == current))
    pct = (below + 0.5 * equal) / float(len(valid))
    med = float(np.median(valid))
    ratio = (current / med) if med > 1e-12 else 1.0
    return pct, ratio


def compute_causal_regime_features(
    candles: Sequence[ForexCandle],
    timeframe: str = "1h",
    asset_class: str = "FOREX",
    cfg: Optional[RegimeConfig] = None,
) -> Tuple[List[Tuple[datetime, datetime, Optional[RegimeFeatures]]], int, int]:
    """
    Computes strictly causal technical features per cleaned chronological bar.
    Every value at index i depends ONLY on candles [0 .. i].
    Returns:
      (rows: [(bar_open_dt, bar_close_dt, RegimeFeatures | None)], incomplete_skipped, gap_count)
    """
    config_obj = cfg or RegimeConfig()
    cleaned, incomplete_skipped, gap_count = sanitize_chronological_candles(candles, timeframe=timeframe)
    n = len(cleaned)
    if n == 0:
        return [], incomplete_skipped, gap_count

    highs = np.asarray([float(c.high) for _, c, _ in cleaned], dtype=float)
    lows = np.asarray([float(c.low) for _, c, _ in cleaned], dtype=float)
    closes = np.asarray([float(c.close) for _, c, _ in cleaned], dtype=float)

    atr, atr_norm, plus_di, minus_di, adx = _wilder_adx_and_atr(
        highs=highs,
        lows=lows,
        closes=closes,
        adx_period=config_obj.adx_period,
        atr_period=config_obj.atr_period,
    )

    # Log returns for causal rolling realized volatility
    log_rets = np.full(n, np.nan, dtype=float)
    for i in range(1, n):
        if closes[i] > 0 and closes[i - 1] > 0:
            log_rets[i] = math.log(closes[i] / closes[i - 1])

    # Causal EMA for moving-average slope
    ema = np.zeros(n, dtype=float)
    ema[0] = closes[0]
    alpha_ema = 2.0 / float(config_obj.ma_slope_window + 1)
    for i in range(1, n):
        ema[i] = alpha_ema * closes[i] + (1.0 - alpha_ema) * ema[i - 1]

    # Pre-calculate bar-to-bar absolute price steps for Kaufman Efficiency Ratio
    abs_steps = np.zeros(n, dtype=float)
    for i in range(1, n):
        abs_steps[i] = abs(closes[i] - closes[i - 1])

    warmup_needed = max(
        config_obj.min_history_bars,
        2 * config_obj.adx_period,
        config_obj.atr_period + 10,
        config_obj.realized_vol_window + 1,
        config_obj.efficiency_window,
        config_obj.ma_slope_delta_bars,
    )

    results: List[Tuple[datetime, datetime, Optional[RegimeFeatures]]] = []
    vol_w = config_obj.vol_percentile_window
    rvol_w = config_obj.realized_vol_window
    er_w = config_obj.efficiency_window
    slope_k = config_obj.ma_slope_delta_bars

    for i, (dt, candle, has_gap) in enumerate(cleaned):
        close_dt = compute_bar_close_utc(dt, timeframe=timeframe, asset_class=asset_class)
        if i + 1 < warmup_needed or not np.isfinite(adx[i]) or not np.isfinite(atr_norm[i]):
            results.append((dt, close_dt, None))
            continue

        # Rolling realized volatility strictly from [i - rvol_w + 1 .. i]
        r_slice = log_rets[max(1, i - rvol_w + 1) : i + 1]
        r_valid = r_slice[np.isfinite(r_slice)]
        realized_vol = float(np.std(r_valid, ddof=1)) if len(r_valid) >= 2 else 0.0

        # Moving average slope strictly from ema[i - slope_k .. i]
        prev_ema = ema[i - slope_k]
        ma_slope = (ema[i] - prev_ema) / float(slope_k)
        ma_slope_norm = (ma_slope / prev_ema) if prev_ema > 1e-12 else 0.0

        # Price efficiency ratio strictly from [i - er_w .. i]
        net_move = abs(closes[i] - closes[i - er_w])
        path_len = float(np.sum(abs_steps[i - er_w + 1 : i + 1]))
        efficiency_ratio = min(1.0, net_move / path_len) if path_len > 1e-12 else 0.0

        # Historical volatility percentile strictly over indices <= i
        hist_start = max(config_obj.atr_period, i - vol_w + 1)
        vol_hist = atr_norm[hist_start : i + 1]
        vol_pct, vol_ratio = _mid_rank_percentile_and_ratio(vol_hist, float(atr_norm[i]))

        feat = RegimeFeatures(
            timestamp=candle.timestamp,
            bar_close_timestamp=close_dt.isoformat(),
            adx=round(float(adx[i]), 4),
            plus_di=round(float(plus_di[i]), 4) if np.isfinite(plus_di[i]) else None,
            minus_di=round(float(minus_di[i]), 4) if np.isfinite(minus_di[i]) else None,
            atr=round(float(atr[i]), 6),
            atr_norm=round(float(atr_norm[i]), 6),
            realized_vol=round(realized_vol, 6),
            ma_slope=round(ma_slope, 6),
            ma_slope_norm=round(ma_slope_norm, 6),
            efficiency_ratio=round(efficiency_ratio, 4),
            vol_percentile=round(vol_pct, 4),
            vol_ratio_to_median=round(vol_ratio, 4),
            has_preceding_gap=has_gap,
        )
        results.append((dt, close_dt, feat))

    return results, incomplete_skipped, gap_count
