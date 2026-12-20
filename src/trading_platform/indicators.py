"""
SignalFlow AI - Causal Technical Indicator & Candle Sanitization Engine
Computes SMA, EMA, RSI (Wilder), MACD (12/26/9), Bollinger Bands (20/2), ATR (Wilder),
prior channel highs/lows, and VWAP (only when valid positive volume exists).
Strict zero look-ahead: index i depends solely on candles [0..i].
"""

from datetime import datetime, timezone
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from src.forex_data.base import ForexCandle, TIMEFRAME_MINUTES


def _parse_iso_epoch(ts: str) -> Optional[int]:
    try:
        clean = ts.strip().replace(" ", "T")
        if clean.endswith("Z"):
            clean = clean[:-1] + "+00:00"
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        return None


def sanitize_chart_candles(
    candles: Sequence[ForexCandle],
    timeframe: str = "1h",
) -> Tuple[List[ForexCandle], Dict[str, Any]]:
    """
    Deduplicates by timestamp, sorts ascending, removes invalid/incomplete OHLC bars,
    and reports gap count and volume reliability honestly.
    """
    by_ts: Dict[str, ForexCandle] = {}
    invalid_count = 0
    for c in candles:
        vals = (float(c.open), float(c.high), float(c.low), float(c.close))
        if any(not math.isfinite(v) or v <= 0.0 for v in vals) or vals[1] < vals[2]:
            invalid_count += 1
            continue
        if hasattr(c, "is_complete") and c.is_complete is False:
            invalid_count += 1
            continue
        by_ts[c.timestamp] = c

    ordered = sorted(by_ts.values(), key=lambda x: x.timestamp)
    duplicates_removed = max(0, len(candles) - invalid_count - len(ordered))

    tf_sec = TIMEFRAME_MINUTES.get(timeframe, 60) * 60
    gap_count = 0
    prev_ep: Optional[int] = None
    positive_vol_bars = 0
    for c in ordered:
        if float(c.volume or 0.0) > 0:
            positive_vol_bars += 1
        ep = _parse_iso_epoch(c.timestamp)
        if prev_ep is not None and ep is not None:
            # Allow weekend FX closures (> 48h) without flagging every Monday as a data fault
            diff = ep - prev_ep
            if tf_sec * 1.5 < diff < 44 * 3600:
                gap_count += 1
        prev_ep = ep

    has_reliable_volume = len(ordered) > 0 and (positive_vol_bars / len(ordered)) >= 0.5
    return ordered, {
        "total_input": len(candles),
        "clean_bars": len(ordered),
        "invalid_removed": invalid_count,
        "duplicates_removed": duplicates_removed,
        "gap_count": gap_count,
        "has_reliable_volume": has_reliable_volume,
        "start_timestamp": ordered[0].timestamp if ordered else None,
        "end_timestamp": ordered[-1].timestamp if ordered else None,
    }


def _round_opt(val: float, digits: int = 6) -> Optional[float]:
    return round(float(val), digits) if math.isfinite(val) else None


def compute_indicator_series(
    candles: Sequence[ForexCandle],
    fast_period: int = 9,
    slow_period: int = 21,
    rsi_period: int = 14,
    atr_period: int = 14,
    breakout_lookback: int = 20,
    has_reliable_volume: Optional[bool] = None,
) -> Dict[str, List[Optional[float]]]:
    """
    Computes strictly causal indicator arrays aligned 1-to-1 with `candles`.
    Returns None during warmup periods instead of fabricating zeroes.
    """
    n = len(candles)
    keys = [
        "sma_fast",
        "sma_slow",
        "ema_fast",
        "ema_slow",
        "rsi_14",
        "macd",
        "macd_signal",
        "macd_hist",
        "bb_upper",
        "bb_middle",
        "bb_lower",
        "atr_14",
        "atr_pct",
        "prior_high",
        "prior_low",
        "vwap",
    ]
    out: Dict[str, List[Optional[float]]] = {k: [None] * n for k in keys}
    if n == 0:
        return out

    closes = np.asarray([float(c.close) for c in candles], dtype=float)
    highs = np.asarray([float(c.high) for c in candles], dtype=float)
    lows = np.asarray([float(c.low) for c in candles], dtype=float)
    vols = np.asarray([max(0.0, float(c.volume or 0.0)) for c in candles], dtype=float)

    if has_reliable_volume is None:
        has_reliable_volume = bool(np.sum(vols > 0) >= 0.5 * n)

    # SMA & EMA
    af = 2.0 / (fast_period + 1.0)
    aslow = 2.0 / (slow_period + 1.0)
    ema_f = closes[0]
    ema_s = closes[0]

    # MACD (12, 26, 9)
    a12 = 2.0 / 13.0
    a26 = 2.0 / 27.0
    a9 = 2.0 / 10.0
    ema12 = closes[0]
    ema26 = closes[0]
    macd_sig = 0.0

    # Wilder RSI
    avg_gain = 0.0
    avg_loss = 0.0

    # Wilder ATR
    atr_val = highs[0] - lows[0]

    # Cumulative VWAP reset per UTC calendar day (only when reliable volume exists)
    cur_day = ""
    cum_pv = 0.0
    cum_v = 0.0

    for i in range(n):
        c = closes[i]
        h = highs[i]
        l = lows[i]
        v = vols[i]

        # EMA
        if i == 0:
            ema_f = c
            ema_s = c
            ema12 = c
            ema26 = c
        else:
            ema_f = af * c + (1.0 - af) * ema_f
            ema_s = aslow * c + (1.0 - aslow) * ema_s
            ema12 = a12 * c + (1.0 - a12) * ema12
            ema26 = a26 * c + (1.0 - a26) * ema26

        if i + 1 >= fast_period:
            out["ema_fast"][i] = _round_opt(ema_f, 6)
            out["sma_fast"][i] = _round_opt(float(np.mean(closes[i - fast_period + 1 : i + 1])), 6)

        if i + 1 >= slow_period:
            out["ema_slow"][i] = _round_opt(ema_s, 6)
            out["sma_slow"][i] = _round_opt(float(np.mean(closes[i - slow_period + 1 : i + 1])), 6)

        # MACD
        macd_line = ema12 - ema26
        if i == 0:
            macd_sig = macd_line
        else:
            macd_sig = a9 * macd_line + (1.0 - a9) * macd_sig
        if i + 1 >= 26:
            out["macd"][i] = _round_opt(macd_line, 6)
            if i + 1 >= 34:
                out["macd_signal"][i] = _round_opt(macd_sig, 6)
                out["macd_hist"][i] = _round_opt(macd_line - macd_sig, 6)

        # Bollinger Bands (20, 2.0)
        bb_w = 20
        if i + 1 >= bb_w:
            win = closes[i - bb_w + 1 : i + 1]
            mu = float(np.mean(win))
            sd = float(np.std(win, ddof=1))
            out["bb_middle"][i] = _round_opt(mu, 6)
            out["bb_upper"][i] = _round_opt(mu + 2.0 * sd, 6)
            out["bb_lower"][i] = _round_opt(mu - 2.0 * sd, 6)

        # Wilder RSI
        if i >= 1:
            chg = c - closes[i - 1]
            g = max(0.0, chg)
            lo_chg = max(0.0, -chg)
            if i <= rsi_period:
                avg_gain += g / rsi_period
                avg_loss += lo_chg / rsi_period
                if i == rsi_period:
                    rs = avg_gain / max(avg_loss, 1e-12)
                    out["rsi_14"][i] = _round_opt(100.0 - (100.0 / (1.0 + rs)), 2)
            else:
                avg_gain = (avg_gain * (rsi_period - 1) + g) / rsi_period
                avg_loss = (avg_loss * (rsi_period - 1) + lo_chg) / rsi_period
                rs = avg_gain / max(avg_loss, 1e-12)
                out["rsi_14"][i] = _round_opt(100.0 - (100.0 / (1.0 + rs)), 2)

        # Wilder ATR
        tr = h - l if i == 0 else max(h - l, abs(h - closes[i - 1]), abs(l - closes[i - 1]))
        if i < atr_period:
            atr_val = tr if i == 0 else (atr_val * i + tr) / (i + 1)
        else:
            atr_val = (atr_val * (atr_period - 1) + tr) / atr_period
        if i + 1 >= atr_period:
            out["atr_14"][i] = _round_opt(atr_val, 6)
            if c > 0:
                out["atr_pct"][i] = _round_opt((atr_val / c) * 100.0, 4)

        # Strictly prior channel highs/lows (excluding current bar i)
        if i >= breakout_lookback:
            out["prior_high"][i] = _round_opt(float(np.max(highs[i - breakout_lookback : i])), 6)
            out["prior_low"][i] = _round_opt(float(np.min(lows[i - breakout_lookback : i])), 6)

        # Intraday session VWAP only when reliable positive volume exists
        if has_reliable_volume:
            day = candles[i].timestamp[:10]
            if day != cur_day:
                cur_day = day
                cum_pv = 0.0
                cum_v = 0.0
            typical = (h + l + c) / 3.0
            cum_pv += typical * v
            cum_v += v
            if cum_v > 0:
                out["vwap"][i] = _round_opt(cum_pv / cum_v, 6)

    return out


def build_indicator_row(
    candles: Sequence[ForexCandle],
    series: Dict[str, List[Optional[float]]],
    idx: int,
) -> Dict[str, Optional[float]]:
    c = candles[idx]
    row: Dict[str, Optional[float]] = {
        "open": float(c.open),
        "high": float(c.high),
        "low": float(c.low),
        "close": float(c.close),
        "volume": float(c.volume or 0.0),
    }
    for k, arr in series.items():
        row[k] = arr[idx] if idx < len(arr) else None
    return row
