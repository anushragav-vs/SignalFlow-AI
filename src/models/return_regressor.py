"""
SignalFlow AI - Quantitative Expected Return Regressor
Predicts continuous forward percentage returns using gradient-boosted decision trees.
"""

import logging
from typing import Optional, Any
import numpy as np

try:
    from lightgbm import LGBMRegressor
    HAS_LGBM = True
except ImportError:
    HAS_LGBM = False

from sklearn.ensemble import GradientBoostingRegressor

logger = logging.getLogger(__name__)


class ReturnRegressor:
    """
    Gradient-boosted regressor predicting expected forward percentage return.
    """

    def __init__(
        self,
        n_estimators: int = 120,
        learning_rate: float = 0.04,
        max_depth: int = 4,
        random_state: int = 42,
    ):
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.random_state = random_state
        self.is_fitted = False

        if HAS_LGBM:
            self.model = LGBMRegressor(
                n_estimators=self.n_estimators,
                learning_rate=self.learning_rate,
                max_depth=self.max_depth,
                num_leaves=15,
                random_state=self.random_state,
                verbose=-1,
                min_child_samples=5,
            )
            self.backend = "lightgbm"
        else:
            self.model = GradientBoostingRegressor(
                n_estimators=self.n_estimators,
                learning_rate=self.learning_rate,
                max_depth=self.max_depth,
                random_state=self.random_state,
            )
            self.backend = "sklearn_gbm"

    def fit(self, X: np.ndarray, y_return: np.ndarray) -> "ReturnRegressor":
        """Fits regressor on historical feature matrix and percentage returns."""
        if len(X) < 10:
            raise ValueError(f"Insufficient training samples ({len(X)}) to fit ReturnRegressor.")

        self.model.fit(X, y_return)
        self.is_fitted = True
        return self

    def predict_return(self, x: np.ndarray) -> float:
        """Predicts expected forward percentage return for a single sample (1, D)."""
        if not self.is_fitted:
            return 0.0

        if x.ndim == 1:
            x = x.reshape(1, -1)

        pred = float(self.model.predict(x)[0])
        return round(pred, 6)
