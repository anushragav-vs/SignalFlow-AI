"""
SignalFlow AI - Quant Research Extended Metrics
Strictly separates forecasting error/calibration metrics from simulated strategy metrics
(Sharpe ratio, Maximum Drawdown) and handles small sample sizes honestly.
"""

from typing import Any, Dict, List
import numpy as np

from src.evaluation.metrics import (
    calculate_brier_score,
    calculate_classification_metrics,
    calculate_interval_coverage,
    calculate_regression_metrics,
)
from src.forex_data.base import TIMEFRAME_MINUTES


def calculate_expected_calibration_error(
    y_true_indices: np.ndarray,
    prob_matrix: np.ndarray,
    n_bins: int = 5,
) -> float:
    """
    Computes Expected Calibration Error (ECE) over predicted max-class confidences.
    Lower ECE indicates predicted probabilities match empirical win frequencies.
    """
    if len(y_true_indices) == 0 or len(prob_matrix) == 0:
        return 0.0

    confidences = np.max(prob_matrix, axis=1)
    predictions = np.argmax(prob_matrix, axis=1)
    accuracies = (predictions == y_true_indices).astype(float)

    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true_indices)
    for b in range(n_bins):
        lo, hi = bins[b], bins[b + 1]
        if b == n_bins - 1:
            mask = (confidences >= lo) & (confidences <= hi)
        else:
            mask = (confidences >= lo) & (confidences < hi)
        if np.any(mask):
            bin_acc = float(np.mean(accuracies[mask]))
            bin_conf = float(np.mean(confidences[mask]))
            ece += (float(np.sum(mask)) / n) * abs(bin_acc - bin_conf)
    return round(float(ece), 4)


def calculate_strategy_metrics(
    y_true_return: np.ndarray,
    y_pred_dir: np.ndarray,
    timeframe: str = "15m",
) -> Dict[str, Any]:
    """
    Computes simulated gross strategy metrics (Sharpe, Max Drawdown, Cumulative Return).
    Directional signal acts as position (+1 Long, -1 Short, 0 Flat).
    Kept strictly distinct from forecasting error metrics.
    """
    if len(y_true_return) == 0:
        return {
            "trades_count": 0,
            "cumulative_return_pct": 0.0,
            "sharpe_ratio": 0.0,
            "max_drawdown_pct": 0.0,
            "strategy_win_rate_pct": 0.0,
        }

    positions = np.where(y_pred_dir > 0, 1.0, np.where(y_pred_dir < 0, -1.0, 0.0))
    strat_returns = positions * y_true_return
    active_mask = positions != 0.0
    trades_count = int(np.sum(active_mask))

    if trades_count > 0:
        win_rate = float(np.mean(strat_returns[active_mask] > 0) * 100.0)
    else:
        win_rate = 0.0

    # Equity curve (starting at 1.0)
    equity = np.cumprod(1.0 + strat_returns)
    cum_ret_pct = float((equity[-1] - 1.0) * 100.0)

    # Max drawdown
    peaks = np.maximum.accumulate(np.insert(equity, 0, 1.0))[1:]
    drawdowns = (equity - peaks) / np.maximum(peaks, 1e-12)
    max_dd_pct = float(abs(np.min(drawdowns)) * 100.0) if len(drawdowns) > 0 else 0.0

    # Annualization factor assuming ~252 trading days * 24h for FX
    tf_min = TIMEFRAME_MINUTES.get(timeframe, 60)
    bars_per_year = (252.0 * 24.0 * 60.0) / max(tf_min, 1)
    std_ret = float(np.std(strat_returns))
    if std_ret > 1e-10 and trades_count >= 2:
        sharpe = float((np.mean(strat_returns) / std_ret) * np.sqrt(bars_per_year))
    else:
        sharpe = 0.0

    return {
        "trades_count": trades_count,
        "cumulative_return_pct": round(cum_ret_pct, 4),
        "sharpe_ratio": round(sharpe, 3),
        "max_drawdown_pct": round(max_dd_pct, 4),
        "strategy_win_rate_pct": round(win_rate, 2),
    }


def compile_research_metrics(
    y_true_return: np.ndarray,
    y_pred_return: np.ndarray,
    y_true_dir: np.ndarray,
    y_pred_dir: np.ndarray,
    prob_matrix: np.ndarray,
    y_true_prices: np.ndarray,
    lower_bounds: np.ndarray,
    upper_bounds: np.ndarray,
    timeframe: str = "15m",
) -> Dict[str, Any]:
    """
    Compiles full research scorecard with separated forecast metrics and strategy metrics,
    plus explicit sample-size sufficiency indicators.
    """
    label_to_idx = {-1: 0, 0: 1, 1: 2}
    y_true_idx = np.array([label_to_idx.get(int(v), 1) for v in y_true_dir], dtype=int)

    reg = calculate_regression_metrics(y_true_return, y_pred_return)
    cls = calculate_classification_metrics(y_true_dir, y_pred_dir)
    brier = calculate_brier_score(y_true_idx, prob_matrix)
    ece = calculate_expected_calibration_error(y_true_idx, prob_matrix)
    interval = calculate_interval_coverage(y_true_prices, lower_bounds, upper_bounds)
    strategy = calculate_strategy_metrics(y_true_return, y_pred_dir, timeframe=timeframe)

    n = int(len(y_true_return))
    sample_status = "sufficient" if n >= 30 else ("limited" if n >= 10 else "insufficient")

    return {
        "samples_evaluated": n,
        "sample_size_status": sample_status,
        "forecast_metrics": {
            **reg,
            **cls,
            "brier_score": brier,
            "ece": ece,
            **interval,
        },
        "strategy_metrics_gross": strategy,
    }
