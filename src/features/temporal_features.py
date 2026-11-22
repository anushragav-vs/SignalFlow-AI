"""
SignalFlow AI - Temporal & Forex Session Feature Engineering
Computes cyclical time representations and global interbank session indicators
(Tokyo, London, New York, and liquidity overlaps).
"""

import math
from typing import Dict, Any
import numpy as np
import pandas as pd


def compute_temporal_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Appends cyclical time features and forex market session indicators
    to a DataFrame with a UTC timestamp column.
    """
    if df.empty or "timestamp" not in df.columns:
        return df

    timestamps = pd.to_datetime(df["timestamp"])

    # Extract time units
    hour = timestamps.dt.hour + (timestamps.dt.minute / 60.0)
    day_of_week = timestamps.dt.dayofweek  # 0=Monday, 6=Sunday

    # Cyclical hour encoding (smooth 24-hour periodic circle)
    df["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
    df["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)

    # Cyclical day of week encoding (smooth 7-day periodic circle)
    df["day_sin"] = np.sin(2 * np.pi * day_of_week / 7.0)
    df["day_cos"] = np.cos(2 * np.pi * day_of_week / 7.0)

    # Forex Interbank Session Indicators (UTC)
    # Tokyo: 00:00 - 09:00 UTC
    df["is_tokyo_session"] = ((hour >= 0) & (hour < 9)).astype(float)

    # London: 08:00 - 17:00 UTC
    df["is_london_session"] = ((hour >= 8) & (hour < 17)).astype(float)

    # New York: 13:00 - 22:00 UTC
    df["is_ny_session"] = ((hour >= 13) & (hour < 22)).astype(float)

    # London / New York Overlap (Highest Liquidity & Price Velocity for EUR/USD and GBP/USD)
    df["is_london_ny_overlap"] = ((hour >= 13) & (hour < 17)).astype(float)

    # Tokyo / London Overlap
    df["is_tokyo_london_overlap"] = ((hour >= 8) & (hour < 9)).astype(float)

    # Weekend / Liquidity Boundary Features
    # Friday afternoon de-risking (Friday after 17:00 UTC)
    df["is_friday_evening"] = ((day_of_week == 4) & (hour >= 17)).astype(float)

    # Sunday opening / gap risk window (Sunday 21:00 - 24:00 UTC)
    df["is_sunday_open"] = ((day_of_week == 6) & (hour >= 21)).astype(float)

    return df
