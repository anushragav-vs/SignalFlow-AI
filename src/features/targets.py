"""
SignalFlow AI - Quantitative Prediction Targets
Calculates forward numerical percentage returns, directional classes
(Bullish / Bearish / Sideways), and settlement prices with timeframe-adapted thresholds.
"""

from typing import Dict, Any, Tuple, Optional
import numpy as np
import pandas as pd

# Default directional thresholds (fractional return) per timeframe
TIMEFRAME_DIRECTION_THRESHOLDS: Dict[str, float] = {
    "15m": 0.00025,  # ~2.5 pips on EUR/USD
    "1h": 0.00060,   # ~6 pips
    "4h": 0.00120,   # ~12 pips
    "1D": 0.00250,   # ~25 pips
    "1W": 0.00500,   # ~50 pips
}

# Empirical min/max bounds for adaptive volatility-based thresholds
TIMEFRAME_THRESHOLD_BOUNDS: Dict[str, Tuple[float, float]] = {
    "15m": (0.00015, 0.0006),  # 1.5 to 6 pips
    "1h": (0.00030, 0.0012),   # 3 to 12 pips
    "4h": (0.00060, 0.0024),   # 6 to 24 pips
    "1D": (0.00120, 0.0045),   # 12 to 45 pips
    "1W": (0.00250, 0.0080),   # 25 to 80 pips
}


def compute_adaptive_threshold(returns: pd.Series, timeframe: str = "15m") -> float:
    """
    Computes an adaptive volatility-calibrated threshold tau for directional classification.
    Calibrated to 0.45 * std(returns), bounded within [tau_min, tau_max] to account for
    spread costs, market microstructure noise, and timeframe horizon.
    """
    bounds = TIMEFRAME_THRESHOLD_BOUNDS.get(timeframe, (0.0002, 0.0015))
    tau_min, tau_max = bounds

    clean_returns = returns.dropna()
    if len(clean_returns) >= 10:
        std = float(clean_returns.std())
        if std > 0:
            adaptive_tau = 0.45 * std
            return float(np.clip(adaptive_tau, tau_min, tau_max))

    return TIMEFRAME_DIRECTION_THRESHOLDS.get(timeframe, tau_min)


def compute_prediction_targets(
    df: pd.DataFrame,
    timeframe: str = "1h",
    horizon_steps: int = 1,
    threshold: Optional[float] = None,
) -> pd.DataFrame:
    """
    Computes forward return targets for training and evaluation.
    Target at row t represents the return from Close_t to Close_{t + horizon_steps}.
    Note: The last horizon_steps rows will have NaN targets (unrealized future).
    """
    if df.empty or "close" not in df.columns:
        return df

    # Future settlement price
    df["target_future_price"] = df["close"].shift(-horizon_steps)

    # Forward percentage return: (Close_{t+h} - Close_t) / Close_t
    df["target_forward_return"] = (df["target_future_price"] - df["close"]) / df["close"]

    # Compute adaptive or specified threshold tau
    if threshold is not None:
        tau = threshold
    else:
        tau = compute_adaptive_threshold(df["target_forward_return"], timeframe=timeframe)

    # Direction class: 1 (Bullish), -1 (Bearish), 0 (Sideways)
    conditions = [
        df["target_forward_return"] > tau,
        df["target_forward_return"] < -tau,
        df["target_forward_return"].abs() <= tau,
    ]
    choices = [1, -1, 0]  # Bullish, Bearish, Sideways
    df["target_direction"] = np.select(conditions, choices, default=np.nan)

    # Textual label for evaluation
    label_choices = ["Bullish", "Bearish", "Sideways"]
    df["target_direction_label"] = np.select(conditions, label_choices, default=None)

    df["threshold_tau"] = tau
    return df
