"""
Unit & Integration Tests for SignalFlow AI Quantitative Machine Learning Models (Stage 4)
Tests DirectionClassifier, ReturnRegressor, QuantileIntervalRegressor, PyTorchForecaster,
ForexPredictionEnsemble, and ModelRegistry persistence.
"""

import os
import shutil
import tempfile
import numpy as np
import pytest

from src.models.direction_classifier import DirectionClassifier
from src.models.return_regressor import ReturnRegressor
from src.models.quantile_regressor import QuantileIntervalRegressor
from src.models.lstm_model import PyTorchForecaster
from src.models.ensemble import ForexPredictionEnsemble
from src.models.model_registry import ModelRegistry
from src.models.base_model import PredictionResult


def _generate_synthetic_dataset(n_samples: int = 60, n_features: int = 40):
    np.random.seed(42)
    X = np.random.randn(n_samples, n_features).astype(np.float32)
    # Target return with some signal from feature 0 and 1
    y_return = (0.002 * X[:, 0] - 0.001 * X[:, 1] + np.random.normal(0, 0.0005, n_samples)).astype(np.float32)

    # Threshold for direction
    tau = 0.0008
    y_direction = np.zeros(n_samples, dtype=np.int64)
    y_direction[y_return > tau] = 1
    y_direction[y_return < -tau] = -1

    return X, y_return, y_direction


class TestDirectionClassifier:
    """Test multi-class directional market bias classifier."""

    def test_fit_and_predict_direction(self):
        X, y_ret, y_dir = _generate_synthetic_dataset(50)
        clf = DirectionClassifier()
        clf.fit(X, y_dir)

        label, conf, probs = clf.predict_direction(X[0])
        assert label in ["Bullish", "Bearish", "Sideways"]
        assert 0.0 <= conf <= 1.0
        assert set(probs.keys()) == {"Bullish", "Bearish", "Sideways"}
        assert np.isclose(sum(probs.values()), 1.0, atol=1e-3)


class TestReturnRegressor:
    """Test continuous expected percentage return regressor."""

    def test_fit_and_predict_return(self):
        X, y_ret, y_dir = _generate_synthetic_dataset(50)
        reg = ReturnRegressor()
        reg.fit(X, y_ret)

        pred_ret = reg.predict_return(X[0])
        assert isinstance(pred_ret, float)
        assert -0.05 < pred_ret < 0.05  # Realistic FX return range


class TestQuantileRegressor:
    """Test uncertainty interval quantile regressors."""

    def test_monotonic_quantiles(self):
        X, y_ret, y_dir = _generate_synthetic_dataset(50)
        quant = QuantileIntervalRegressor()
        quant.fit(X, y_ret)

        q10, q50, q90 = quant.predict_quantiles(X[0])
        # Monotonicity test: q10 <= q50 <= q90
        assert q10 <= q50
        assert q50 <= q90


class TestPyTorchForecaster:
    """Test CPU neural forecaster."""

    def test_pytorch_dual_head(self):
        X, y_ret, y_dir = _generate_synthetic_dataset(40, n_features=40)
        nn_model = PyTorchForecaster(input_dim=40, epochs=15)
        nn_model.fit(X, y_ret, y_dir)

        probs, ret = nn_model.predict(X[0])
        assert set(probs.keys()) == {"Bullish", "Bearish", "Sideways"}
        assert np.isclose(sum(probs.values()), 1.0, atol=1e-3)
        assert isinstance(ret, float)


class TestForexPredictionEnsemble:
    """Test full ensemble combining trees and neural heads."""

    def test_ensemble_prediction_and_settlement_price(self):
        X, y_ret, y_dir = _generate_synthetic_dataset(50, n_features=40)
        ensemble = ForexPredictionEnsemble(
            symbol="EUR/USD",
            timeframe="15m",
            is_news_aware=True,
            use_neural_head=True,
        )
        ensemble.fit(X, y_ret, y_dir)

        current_price = 1.08500
        timestamp = "2026-11-22T12:00:00Z"
        res: PredictionResult = ensemble.predict(
            x=X[0],
            current_price=current_price,
            timestamp=timestamp,
        )

        assert res.symbol == "EUR/USD"
        assert res.timeframe == "15m"
        assert res.direction in ["Bullish", "Bearish", "Sideways"]
        assert res.target_price_lower <= res.target_price_upper

        # Verify strict mathematical price reconstruction:
        # target_price == current_price * (1 + expected_return)
        expected_calc = current_price * (1.0 + res.expected_return)
        assert np.isclose(res.target_price, round(expected_calc, 5), atol=1e-4)


class TestModelRegistry:
    """Test model artifact serialization and timeframe separation."""

    def test_registry_save_and_retrieve(self):
        temp_dir = tempfile.mkdtemp()
        try:
            registry = ModelRegistry(model_dir=temp_dir)
            X, y_ret, y_dir = _generate_synthetic_dataset(40, n_features=40)

            ensemble = ForexPredictionEnsemble(symbol="GBP/USD", timeframe="1h")
            ensemble.fit(X, y_ret, y_dir)

            saved_path = registry.save_model(ensemble)
            assert os.path.exists(saved_path)

            # Retrieve from registry
            loaded = registry.get_model("GBP/USD", "1h")
            assert loaded is not None
            assert loaded.model_name == ensemble.model_name
            assert loaded.is_fitted is True

            # Verify distinct timeframe has no model yet
            diff_tf = registry.get_model("GBP/USD", "4h")
            assert diff_tf is None

        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
