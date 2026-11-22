"""
SignalFlow AI - Quantile Uncertainty Interval Regressor
Trains pinball-loss quantile regressors at alpha = 0.10, 0.50, and 0.90
to construct institutional uncertainty intervals and dynamic fan charts.
"""

import logging
from typing import Tuple, List, Optional
import numpy as np

try:
    from lightgbm import LGBMRegressor
    HAS_LGBM = True
except ImportError:
    HAS_LGBM = False

from sklearn.ensemble import GradientBoostingRegressor

logger = logging.getLogger(__name__)


class QuantileIntervalRegressor:
    """
    Fits separate quantile regression models for alpha = 0.10, 0.50, and 0.90
    with strict monotonic sorting enforcement to prevent quantile crossing.
    """

    def __init__(
        self,
        quantiles: Tuple[float, float, float] = (0.10, 0.50, 0.90),
        n_estimators: int = 100,
        learning_rate: float = 0.05,
        max_depth: int = 4,
        random_state: int = 42,
    ):
        self.quantiles = quantiles
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.random_state = random_state
        self.models = {}
        self.is_fitted = False

        for q in self.quantiles:
            if HAS_LGBM:
                m = LGBMRegressor(
                    objective="quantile",
                    alpha=q,
                    n_estimators=self.n_estimators,
                    learning_rate=self.learning_rate,
                    max_depth=self.max_depth,
                    num_leaves=15,
                    random_state=self.random_state,
                    verbose=-1,
                    min_child_samples=5,
                )
            else:
                m = GradientBoostingRegressor(
                    loss="quantile",
                    alpha=q,
                    n_estimators=self.n_estimators,
                    learning_rate=self.learning_rate,
                    max_depth=self.max_depth,
                    random_state=self.random_state,
                )
            self.models[q] = m

    def fit(self, X: np.ndarray, y_return: np.ndarray) -> "QuantileIntervalRegressor":
        """Fits all three quantile models on feature matrix and return targets."""
        if len(X) < 10:
            raise ValueError(f"Insufficient training samples ({len(X)}) to fit QuantileIntervalRegressor.")

        for q in self.quantiles:
            self.models[q].fit(X, y_return)

        self.is_fitted = True
        return self

    def predict_quantiles(self, x: np.ndarray) -> Tuple[float, float, float]:
        """
        Returns (q10, q50, q90) for a single feature row.
        Enforces monotonic ordering: q10 <= q50 <= q90.
        """
        if not self.is_fitted:
            return -0.002, 0.0, 0.002

        if x.ndim == 1:
            x = x.reshape(1, -1)

        raw_q10 = float(self.models[0.10].predict(x)[0])
        raw_q50 = float(self.models[0.50].predict(x)[0])
        raw_q90 = float(self.models[0.90].predict(x)[0])

        # Enforce monotonicity (prevent crossing)
        sorted_vals = sorted([raw_q10, raw_q50, raw_q90])
        q10 = round(sorted_vals[0], 6)
        q50 = round(sorted_vals[1], 6)
        q90 = round(sorted_vals[2], 6)

        return q10, q50, q90
