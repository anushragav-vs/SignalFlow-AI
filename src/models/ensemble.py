"""
SignalFlow AI - Unified Quantitative Prediction Ensemble
Combines Direction Classification, Return Regression, and Quantile Uncertainty Intervals.
Reconstructs future numerical settlement prices: P_target = P_current * (1 + R_expected).
"""

import logging
from typing import Dict, List, Optional, Any
import numpy as np

from src.models.base_model import BaseForecaster, PredictionResult
from src.models.direction_classifier import DirectionClassifier
from src.models.return_regressor import ReturnRegressor
from src.models.quantile_regressor import QuantileIntervalRegressor
from src.models.lstm_model import PyTorchForecaster

logger = logging.getLogger(__name__)


class ForexPredictionEnsemble(BaseForecaster):
    """
    Production ensemble model combining gradient-boosted trees and neural representation
    to generate directional forecasts, point estimates, and quantile uncertainty intervals.
    """

    def __init__(
        self,
        symbol: str,
        timeframe: str,
        is_news_aware: bool = True,
        use_neural_head: bool = True,
        n_estimators: int = 60,
        random_state: int = 42,
    ):
        self._symbol = symbol
        self._timeframe = timeframe
        self.is_news_aware = is_news_aware
        self.use_neural_head = use_neural_head
        self.n_estimators = n_estimators
        self.random_state = random_state

        self.classifier = DirectionClassifier(n_estimators=n_estimators, random_state=random_state)
        self.regressor = ReturnRegressor(n_estimators=n_estimators, random_state=random_state)
        self.quantiles = QuantileIntervalRegressor(n_estimators=n_estimators, random_state=random_state)
        self.neural: Optional[PyTorchForecaster] = None
        self.is_fitted = False
        self.feature_names: List[str] = []

    @property
    def model_name(self) -> str:
        mode = "NewsAware" if self.is_news_aware else "MarketOnly"
        return f"{mode}-Ensemble-{self._symbol}-{self._timeframe}"

    def fit(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        y_direction: np.ndarray,
        feature_names: Optional[List[str]] = None,
    ) -> "ForexPredictionEnsemble":
        """
        Fits all ensemble components on historical features and forward targets.
        """
        if len(X) < 10:
            raise ValueError(f"Insufficient training samples ({len(X)}) to fit {self.model_name}")

        self.feature_names = feature_names or []
        n_features = X.shape[1]

        # 1. Fit Direction Classifier
        self.classifier.fit(X, y_direction)

        # 2. Fit Continuous Return Regressor
        self.regressor.fit(X, y_return)

        # 3. Fit Quantile Uncertainty Intervals
        self.quantiles.fit(X, y_return)

        # 4. Optional PyTorch Neural Model
        if self.use_neural_head:
            try:
                self.neural = PyTorchForecaster(input_dim=n_features, epochs=25)
                self.neural.fit(X, y_return, y_direction)
            except Exception as e:
                logger.warning(f"PyTorch neural fit failed for {self.model_name}: {e}. Proceeding with tree ensemble.")
                self.neural = None

        self.is_fitted = True
        return self

    def predict(
        self,
        x: np.ndarray,
        current_price: float,
        timestamp: str,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> PredictionResult:
        """
        Executes real-time inference and computes exact settlement prices and quantile bounds.
        """
        sym = symbol or self._symbol
        tf = timeframe or self._timeframe

        if not self.is_fitted:
            raise RuntimeError(f"Model {self.model_name} must be fitted before predict.")

        if x.ndim == 1:
            x = x.reshape(1, -1)

        # 1. Direction and Class Probabilities
        label, conf, probs = self.classifier.predict_direction(x)

        # 2. Expected Return from Tree Regressor
        tree_return = self.regressor.predict_return(x)

        # 3. Optional Neural Blend
        if self.neural and self.neural.is_fitted:
            n_probs, n_return = self.neural.predict(x)
            # Weighted blend: 75% Tree, 25% Neural
            blended_return = (0.75 * tree_return) + (0.25 * n_return)
            blended_probs = {
                k: round(0.70 * probs[k] + 0.30 * n_probs.get(k, 0.33), 4)
                for k in probs
            }
            # Re-normalize
            total = sum(blended_probs.values()) or 1.0
            probs = {k: round(v / total, 4) for k, v in blended_probs.items()}
            expected_return = blended_return
        else:
            expected_return = tree_return

        # 4. Mathematically Justified Direction Determination
        # Integrates calibrated multi-class probabilities with expected return and noise threshold tau
        from src.features.targets import TIMEFRAME_DIRECTION_THRESHOLDS
        tau = TIMEFRAME_DIRECTION_THRESHOLDS.get(tf, 0.00025)
        # Adjust tau for Gold (higher volatility asset class)
        if "XAU" in sym.upper():
            tau = tau * 1.5

        p_bull = probs.get("Bullish", 0.33)
        p_bear = probs.get("Bearish", 0.33)
        p_side = probs.get("Sideways", 0.34)

        if expected_return > tau and p_bull >= p_bear:
            label = "Bullish"
        elif expected_return < -tau and p_bear >= p_bull:
            label = "Bearish"
        elif abs(expected_return) <= tau:
            # Expected return is inside market noise / spread band
            label = "Sideways"
        else:
            # Regressor and classifier have slight divergence; calculate composite conviction
            composite_score = 0.5 * (expected_return / (tau or 1e-5)) + 0.5 * ((p_bull - p_bear) / max(p_bull + p_bear, 1e-4))
            if composite_score > 0.8:
                label = "Bullish"
            elif composite_score < -0.8:
                label = "Bearish"
            else:
                label = "Sideways"

        conf = probs.get(label, max(probs.values()))

        # 5. Quantile Uncertainty Intervals
        q10, q50, q90 = self.quantiles.predict_quantiles(x)

        # 6. Settlement Price Reconstructions
        # P_future = P_current * (1 + Return)
        target_price = current_price * (1.0 + expected_return)
        target_price_lower = current_price * (1.0 + q10)
        target_price_upper = current_price * (1.0 + q90)

        # Digits precision: 5 for FX (EUR/USD), 2 for Gold (XAU/USD)
        digits = 2 if "XAU" in sym.upper() else 5

        return PredictionResult(
            symbol=sym,
            timeframe=tf,
            timestamp=timestamp,
            current_price=round(current_price, digits),
            direction=label,
            direction_probabilities=probs,
            confidence=round(conf, 4),
            expected_return=round(expected_return, 6),
            expected_return_pct=round(expected_return * 100.0, 4),
            target_price=round(target_price, digits),
            quantile_10=q10,
            quantile_50=q50,
            quantile_90=q90,
            target_price_lower=round(target_price_lower, digits),
            target_price_upper=round(target_price_upper, digits),
            model_name=self.model_name,
            is_news_aware=self.is_news_aware,
            features_count=x.shape[1],
            metadata={
                "tree_return": round(tree_return, 6),
                "has_neural_blend": bool(self.neural and self.neural.is_fitted),
            },
        )
