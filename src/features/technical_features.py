"""
SignalFlow AI - Technical Price & Volatility Feature Engineering
Computes institutional momentum, trend, volatility, and return features
from historical OHLCV candle series without external C-library dependencies.
"""

import math
from typing import List, Dict, Any, Optional
import numpy as np
import pandas as pd

from src.forex_data.base import ForexCandle


def compute_technical_indicators(candles: List[ForexCandle]) -> pd.DataFrame:
    """
    Transforms a chronological list of ForexCandle objects into a DataFrame
    enriched with institutional technical indicators.
    All calculations are strictly backward-looking (no future leakage).
    """
    if not candles:
        return pd.DataFrame()

    df = pd.DataFrame([c.to_dict() for c in candles])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").reset_index(drop=True)

    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    open_p = df["open"].values
    n = len(df)

    # 1. Percentage Returns across multiple lookback windows
    df["return_1"] = df["close"].pct_change(1)
    df["return_3"] = df["close"].pct_change(3)
    df["return_5"] = df["close"].pct_change(5)
    df["return_12"] = df["close"].pct_change(12)
    df["return_24"] = df["close"].pct_change(24)

    # Log returns
    df["log_return_1"] = np.log(df["close"] / df["close"].shift(1))

    # 2. Exponential Moving Averages (Trend)
    df["ema_9"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema_21"] = df["close"].ewm(span=21, adjust=False).mean()
    df["ema_50"] = df["close"].ewm(span=50, adjust=False).mean()

    # Normalized distance to EMAs
    df["dist_to_ema_9"] = (df["close"] - df["ema_9"]) / df["ema_9"]
    df["dist_to_ema_21"] = (df["close"] - df["ema_21"]) / df["ema_21"]
    df["dist_to_ema_50"] = (df["close"] - df["ema_50"]) / df["ema_50"]
    df["ema_spread_9_21"] = (df["ema_9"] - df["ema_21"]) / df["ema_21"]

    # 3. Relative Strength Index (RSI 14)
    delta = df["close"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / 14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14, adjust=False).mean()
    rs = avg_gain / (avg_loss + 1e-10)
    df["rsi_14"] = 100 - (100 / (1 + rs))

    # 4. Moving Average Convergence Divergence (MACD 12, 26, 9)
    ema_12 = df["close"].ewm(span=12, adjust=False).mean()
    ema_26 = df["close"].ewm(span=26, adjust=False).mean()
    df["macd_line"] = ema_12 - ema_26
    df["macd_signal"] = df["macd_line"].ewm(span=9, adjust=False).mean()
    df["macd_hist"] = df["macd_line"] - df["macd_signal"]
    # Normalized MACD by price
    df["macd_hist_norm"] = df["macd_hist"] / df["close"]

    # 5. Average True Range (ATR 14) & Normalized Volatility
    prev_close = df["close"].shift(1)
    tr1 = df["high"] - df["low"]
    tr2 = (df["high"] - prev_close).abs()
    tr3 = (df["low"] - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    df["atr_14"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    df["atr_pct"] = df["atr_14"] / df["close"]

    # 6. Bollinger Bands (20 periods, 2 std devs)
    bb_mid = df["close"].rolling(window=20).mean()
    bb_std = df["close"].rolling(window=20).std()
    df["bb_upper"] = bb_mid + (2 * bb_std)
    df["bb_lower"] = bb_mid - (2 * bb_std)
    df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / (bb_mid + 1e-10)
    df["bb_pct_b"] = (df["close"] - df["bb_lower"]) / ((df["bb_upper"] - df["bb_lower"]) + 1e-10)

    # 7. Realized Return Volatility
    df["volatility_12"] = df["log_return_1"].rolling(window=12).std()
    df["volatility_24"] = df["log_return_1"].rolling(window=24).std()

    # 8. Intraday Candle Geometry
    candle_range = df["high"] - df["low"]
    body = (df["close"] - df["open"]).abs()
    df["high_low_ratio"] = candle_range / (df["close"] + 1e-10)
    df["body_to_range_ratio"] = body / (candle_range + 1e-10)
    df["upper_shadow_ratio"] = (df["high"] - df[["open", "close"]].max(axis=1)) / (candle_range + 1e-10)
    df["lower_shadow_ratio"] = (df[["open", "close"]].min(axis=1) - df["low"]) / (candle_range + 1e-10)

    return df
