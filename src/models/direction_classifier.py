"""
SignalFlow AI - Directional Market Bias Classifier
Classifies forward market state into Bullish (+1), Bearish (-1), or Sideways (0)
with calibrated softmax probabilities and confidence estimation.
"""

import logging
from typing import Dict, List, Optional, Tuple, Any
import numpy as np

try:
    from lightgbm import LGBMClassifier
    HAS_LGBM = True
except ImportError:
    HAS_LGBM = False

from sklearn.ensemble import GradientBoostingClassifier

logger = logging.getLogger(__name__)

# Mapping from raw numeric target (-1, 0, 1) to multi-class index (0, 1, 2)
LABEL_TO_IDX = {-1: 0, 0: 1, 1: 2}
IDX_TO_LABEL = {0: "Bearish", 1: "Sideways", 2: "Bullish"}


class DirectionClassifier:
    """
    Gradient-boosted multi-class classifier predicting Bullish, Bearish, or Sideways bias.
    """

    def __init__(
        self,
        n_estimators: int = 100,
        learning_rate: float = 0.05,
        max_depth: int = 4,
        random_state: int = 42,
    ):
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.random_state = random_state
        self.is_fitted = False

        if HAS_LGBM:
            self.model = LGBMClassifier(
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
            self.model = GradientBoostingClassifier(
                n_estimators=self.n_estimators,
                learning_rate=self.learning_rate,
                max_depth=self.max_depth,
                random_state=self.random_state,
            )
            self.backend = "sklearn_gbm"

    def fit(self, X: np.ndarray, y_direction: np.ndarray) -> "DirectionClassifier":
        """
        Fits classifier on feature matrix X and direction array (-1, 0, 1).
        """
        if len(X) < 10:
            raise ValueError(f"Insufficient training samples ({len(X)}) to fit DirectionClassifier.")

        # Map targets to 0, 1, 2
        y_indexed = np.array([LABEL_TO_IDX.get(int(val), 1) for val in y_direction], dtype=np.int64)

        # Ensure all 3 classes exist or handle degenerate sample
        unique_classes = np.unique(y_indexed)
        if len(unique_classes) < 2:
            logger.warning("Training set has only 1 directional class; synthetic smoothing applied.")
            # Inject small smoothing jitter to allow multi-class fitting
            X = np.vstack([X, X[0] * 1.01, X[0] * 0.99])
            y_indexed = np.concatenate([y_indexed, [0, 2]])

        self.model.fit(X, y_indexed)
        self.is_fitted = True
        return self

    def predict_probabilities(self, x: np.ndarray) -> Dict[str, float]:
        """
        Predicts calibrated probabilities for a single sample (1, D).
        """
        if not self.is_fitted:
            # Default prior before fit
            return {"Bullish": 0.333, "Bearish": 0.333, "Sideways": 0.334}

        if x.ndim == 1:
            x = x.reshape(1, -1)

        probas = self.model.predict_proba(x)[0]
        # Align probas with classes present in model
        classes = self.model.classes_
        full_probas = [0.0, 0.0, 0.0]
        for idx, cls in enumerate(classes):
            full_probas[int(cls)] = float(probas[idx])

        # Normalize in case of missing class
        total = sum(full_probas) or 1.0
        p_bear = full_probas[0] / total
        p_side = full_probas[1] / total
        p_bull = full_probas[2] / total

        return {
            "Bearish": round(p_bear, 4),
            "Sideways": round(p_side, 4),
            "Bullish": round(p_bull, 4),
        }

    def predict_direction(self, x: np.ndarray) -> Tuple[str, float, Dict[str, float]]:
        """
        Returns (predicted_label, confidence, probabilities_dict).
        """
        probs = self.predict_probabilities(x)
        # Select class with highest probability
        best_label = max(probs.keys(), key=lambda k: probs[k])
        confidence = probs[best_label]
        return best_label, confidence, probs
