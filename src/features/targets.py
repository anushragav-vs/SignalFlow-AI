"""
SignalFlow AI - Quantitative Prediction Targets
Calculates forward numerical percentage returns, directional classes
(Bullish / Bearish / Sideways), and settlement prices with asset-class-adapted thresholds.
"""

from typing import Dict, Tuple, Optional
import numpy as np
import pandas as pd

# Default directional thresholds (fractional return) per timeframe (FOREX baseline)
TIMEFRAME_DIRECTION_THRESHOLDS: Dict[str, float] = {
    "15m": 0.00025,
    "1h": 0.00060,
    "4h": 0.00120,
    "1D": 0.00250,
    "1W": 0.00500,
}

# Empirical min/max bounds for adaptive volatility-based thresholds by asset class
TIMEFRAME_THRESHOLD_BOUNDS: Dict[str, Tuple[float, float]] = {
    "15m": (0.00015, 0.0006),
    "1h": (0.00030, 0.0012),
    "4h": (0.00060, 0.0024),
    "1D": (0.00120, 0.0045),
    "1W": (0.00250, 0.0080),
}

EQUITY_TIMEFRAME_THRESHOLD_BOUNDS: Dict[str, Tuple[float, float]] = {
    "15m": (0.00080, 0.0040),
    "1h": (0.00200, 0.0100),
    "4h": (0.00400, 0.0180),
    "1D": (0.00750, 0.0300),
    "1W": (0.01500, 0.0600),
}


def compute_adaptive_threshold(
    returns: pd.Series,
    timeframe: str = "15m",
    asset_class: str = "FOREX",
) -> float:
    """
    Computes an adaptive volatility-calibrated threshold tau for directional classification.
    Adjusts bounds for FOREX, METAL (1.5x FX volatility band), and EQUITY (US cash equity band).
    """
    ac = (asset_class or "FOREX").upper()
    if ac == "EQUITY":
        bounds = EQUITY_TIMEFRAME_THRESHOLD_BOUNDS.get(timeframe, (0.0020, 0.0120))
        default_tau = (bounds[0] + bounds[1]) / 2.0
    elif ac == "METAL":
        base_min, base_max = TIMEFRAME_THRESHOLD_BOUNDS.get(timeframe, (0.0002, 0.0015))
        bounds = (base_min * 1.5, base_max * 1.5)
        default_tau = TIMEFRAME_DIRECTION_THRESHOLDS.get(timeframe, base_min) * 1.5
    else:
        bounds = TIMEFRAME_THRESHOLD_BOUNDS.get(timeframe, (0.0002, 0.0015))
        default_tau = TIMEFRAME_DIRECTION_THRESHOLDS.get(timeframe, bounds[0])

    tau_min, tau_max = bounds
    clean_returns = returns.dropna()
    if len(clean_returns) >= 10:
        std = float(clean_returns.std())
        if std > 0:
            adaptive_tau = 0.45 * std
            return float(np.clip(adaptive_tau, tau_min, tau_max))

    return default_tau


def compute_prediction_targets(
    df: pd.DataFrame,
    timeframe: str = "1h",
    horizon_steps: int = 1,
    threshold: Optional[float] = None,
    asset_class: str = "FOREX",
) -> pd.DataFrame:
    """
    Computes forward return targets for training and evaluation.
    Target at row t represents the return from Close_t to Close_{t + horizon_steps}.
    """
    if df.empty or "close" not in df.columns:
        return df

    df["target_future_price"] = df["close"].shift(-horizon_steps)
    df["target_forward_return"] = (df["target_future_price"] - df["close"]) / df["close"]

    if threshold is not None:
        tau = threshold
    else:
        tau = compute_adaptive_threshold(
            df["target_forward_return"],
            timeframe=timeframe,
            asset_class=asset_class,
        )

    conditions = [
        df["target_forward_return"] > tau,
        df["target_forward_return"] < -tau,
        df["target_forward_return"].abs() <= tau,
    ]
    choices = [1, -1, 0]
    df["target_direction"] = np.select(conditions, choices, default=np.nan)
    label_choices = ["Bullish", "Bearish", "Sideways"]
    df["target_direction_label"] = np.select(conditions, label_choices, default=None)
    df["threshold_tau"] = tau
    return df
