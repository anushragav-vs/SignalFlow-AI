"""
SignalFlow AI - Quantitative Evaluation Metrics
Computes institutional performance metrics: Directional Accuracy, Macro F1,
MAE, RMSE, Information Coefficient, Multi-Class Brier Score, and Prediction Interval Coverage (PICP).
"""

from typing import Dict, List, Optional, Any
import numpy as np
from sklearn.metrics import (
    mean_absolute_error,
    root_mean_squared_error,
    accuracy_score,
    precision_recall_fscore_support,
)


def calculate_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    """
    Computes continuous return prediction metrics.
    """
    if len(y_true) == 0:
        return {"mae": 0.0, "rmse": 0.0, "correlation": 0.0}

    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(root_mean_squared_error(y_true, y_pred))

    # Pearson Information Coefficient (IC)
    if np.std(y_true) > 1e-8 and np.std(y_pred) > 1e-8:
        corr = float(np.corrcoef(y_true, y_pred)[0, 1])
        if np.isnan(corr):
            corr = 0.0
    else:
        corr = 0.0

    return {
        "mae": round(mae, 6),
        "rmse": round(rmse, 6),
        "correlation": round(corr, 4),
    }


def calculate_classification_metrics(y_true_dir: np.ndarray, y_pred_dir: np.ndarray) -> Dict[str, float]:
    """
    Computes directional classification metrics across Bullish, Bearish, and Sideways.
    """
    if len(y_true_dir) == 0:
        return {
            "directional_accuracy": 0.0,
            "precision_macro": 0.0,
            "recall_macro": 0.0,
            "f1_macro": 0.0,
        }

    acc = float(accuracy_score(y_true_dir, y_pred_dir))
    prec, rec, f1, _ = precision_recall_fscore_support(
        y_true_dir, y_pred_dir, average="macro", zero_division=0
    )

    return {
        "directional_accuracy": round(acc * 100.0, 2),  # Percentage e.g. 58.4%
        "precision_macro": round(float(prec), 4),
        "recall_macro": round(float(rec), 4),
        "f1_macro": round(float(f1), 4),
    }


def calculate_brier_score(y_true_indices: np.ndarray, prob_matrix: np.ndarray) -> float:
    """
    Computes multi-class Brier score: lower score indicates superior probability calibration.
    BS = (1 / N) * sum_{i} sum_{c} (p_{ic} - y_{ic})^2
    """
    if len(y_true_indices) == 0 or len(prob_matrix) == 0:
        return 0.0

    n_samples = len(y_true_indices)
    n_classes = prob_matrix.shape[1]

    # One-hot encode targets
    one_hot = np.zeros((n_samples, n_classes), dtype=float)
    for i, idx in enumerate(y_true_indices):
        if 0 <= idx < n_classes:
            one_hot[i, idx] = 1.0

    brier = float(np.mean(np.sum((prob_matrix - one_hot) ** 2, axis=1)))
    return round(brier, 4)


def calculate_interval_coverage(
    y_true_prices: np.ndarray,
    lower_bounds: np.ndarray,
    upper_bounds: np.ndarray,
) -> Dict[str, float]:
    """
    Computes Prediction Interval Coverage Probability (PICP)
    and Mean Prediction Interval Width (MPIW).
    """
    if len(y_true_prices) == 0:
        return {"picp": 0.0, "mpiw": 0.0}

    inside = (y_true_prices >= lower_bounds) & (y_true_prices <= upper_bounds)
    picp = float(np.mean(inside) * 100.0)
    width = float(np.mean(upper_bounds - lower_bounds))

    return {
        "picp": round(picp, 2),  # Percentage e.g. 84.5%
        "mpiw": round(width, 5),
    }
