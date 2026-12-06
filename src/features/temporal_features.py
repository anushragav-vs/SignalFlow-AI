"""
SignalFlow AI - Temporal & Trading-Session Feature Engineering
Computes cyclical time representations and asset-class-aware market session indicators
supporting 24/5 interbank Forex/Metals and US Cash Equity regular trading hours.
"""

import numpy as np
import pandas as pd


def compute_temporal_features(df: pd.DataFrame, asset_class: str = "FOREX") -> pd.DataFrame:
    """
    Appends cyclical time features and trading session indicators
    to a DataFrame with a UTC timestamp column while preserving stable column names.
    """
    if df.empty or "timestamp" not in df.columns:
        return df

    timestamps = pd.to_datetime(df["timestamp"])
    hour = timestamps.dt.hour + (timestamps.dt.minute / 60.0)
    day_of_week = timestamps.dt.dayofweek

    df["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
    df["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
    df["day_sin"] = np.sin(2 * np.pi * day_of_week / 7.0)
    df["day_cos"] = np.cos(2 * np.pi * day_of_week / 7.0)

    if (asset_class or "").upper() == "EQUITY":
        # US Cash Equity hours (~14:30-21:00 UTC standard / 13:30-20:00 UTC DST; broad NY equity window 13:30-21:00 UTC)
        is_weekday = day_of_week < 5
        in_us_cash = is_weekday & (hour >= 13.5) & (hour < 21.0)
        df["is_tokyo_session"] = 0.0
        df["is_london_session"] = (is_weekday & (hour >= 13.5) & (hour < 16.0)).astype(float)
        df["is_ny_session"] = in_us_cash.astype(float)
        df["is_london_ny_overlap"] = (is_weekday & (hour >= 13.5) & (hour < 16.5)).astype(float)
        df["is_tokyo_london_overlap"] = 0.0
        df["is_friday_evening"] = ((day_of_week == 4) & (hour >= 19.5)).astype(float)
        df["is_sunday_open"] = ((day_of_week == 0) & (hour >= 13.5) & (hour < 14.5)).astype(float)
        return df

    # 24/5 Interbank FX & Precious Metals session windows (UTC)
    df["is_tokyo_session"] = ((hour >= 0) & (hour < 9)).astype(float)
    df["is_london_session"] = ((hour >= 8) & (hour < 17)).astype(float)
    df["is_ny_session"] = ((hour >= 13) & (hour < 22)).astype(float)
    df["is_london_ny_overlap"] = ((hour >= 13) & (hour < 17)).astype(float)
    df["is_tokyo_london_overlap"] = ((hour >= 8) & (hour < 9)).astype(float)
    df["is_friday_evening"] = ((day_of_week == 4) & (hour >= 17)).astype(float)
    df["is_sunday_open"] = ((day_of_week == 6) & (hour >= 21)).astype(float)

    return df
