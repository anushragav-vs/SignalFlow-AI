"""
SignalFlow AI - Quantitative Model Registry & Persistence
Handles model serialization, disk storage (data/models/), in-memory caching,
and timeframe-specific model instantiation without cross-horizon contamination.
"""

import os
import logging
from typing import Dict, Optional, Any, List
import joblib

from src.forex_data.base import normalize_forex_symbol
from src.features.feature_pipeline import FeaturePipeline
from src.models.ensemble import ForexPredictionEnsemble

logger = logging.getLogger(__name__)

DEFAULT_MODEL_DIR = os.path.join("data", "models")


class ModelRegistry:
    """
    Manages training, caching, serialization, and retrieval of timeframe-specific models.
    """

    def __init__(self, model_dir: str = DEFAULT_MODEL_DIR):
        self.model_dir = model_dir
        os.makedirs(self.model_dir, exist_ok=True)
        self._cache: Dict[str, ForexPredictionEnsemble] = {}
        self.pipeline = FeaturePipeline()

    def _make_key(self, symbol: str, timeframe: str, is_news_aware: bool) -> str:
        norm = normalize_forex_symbol(symbol).replace("/", "_")
        mode = "news_aware" if is_news_aware else "market_only"
        return f"{norm}_{timeframe}_{mode}"

    def _get_model_path(self, key: str) -> str:
        return os.path.join(self.model_dir, f"{key}.joblib")

    def get_model(self, symbol: str, timeframe: str, is_news_aware: bool = True) -> Optional[ForexPredictionEnsemble]:
        """Retrieves model from in-memory cache or loads from disk."""
        key = self._make_key(symbol, timeframe, is_news_aware)
        if key in self._cache:
            return self._cache[key]

        path = self._get_model_path(key)
        if os.path.exists(path):
            try:
                model = joblib.load(path)
                self._cache[key] = model
                logger.info(f"Loaded trained model from disk: {path}")
                return model
            except Exception as e:
                logger.warning(f"Failed to load model from {path}: {e}")

        return None

    def save_model(self, model: ForexPredictionEnsemble) -> str:
        """Persists trained model to disk and in-memory cache."""
        key = self._make_key(model._symbol, model._timeframe, model.is_news_aware)
        path = self._get_model_path(key)
        joblib.dump(model, path)
        self._cache[key] = model
        logger.info(f"Saved trained model artifact to {path}")
        return path

    def train_and_register(
        self,
        symbol: str,
        timeframe: str,
        candles: list,
        raw_signals: Optional[list] = None,
        is_news_aware: bool = True,
        use_neural_head: bool = True,
    ) -> ForexPredictionEnsemble:
        """
        Trains a new timeframe-specific model on historical candles and saves it.
        """
        norm_sym = normalize_forex_symbol(symbol)
        data = self.pipeline.prepare_training_dataset(
            candles=candles,
            symbol=norm_sym,
            timeframe=timeframe,
            raw_signals=raw_signals or [],
        )

        X = data["X_full"] if is_news_aware else data["X_market"]
        y_return = data["y_return"]
        y_direction = data["y_direction"]
        feature_names = data["feature_names_full"] if is_news_aware else data["feature_names_market"]

        ensemble = ForexPredictionEnsemble(
            symbol=norm_sym,
            timeframe=timeframe,
            is_news_aware=is_news_aware,
            use_neural_head=use_neural_head,
        )
        ensemble.fit(X=X, y_return=y_return, y_direction=y_direction, feature_names=feature_names)
        self.save_model(ensemble)
        return ensemble

    def get_or_train_model(
        self,
        symbol: str,
        timeframe: str,
        candles: list,
        raw_signals: Optional[list] = None,
        is_news_aware: bool = True,
        force_retrain: bool = False,
    ) -> ForexPredictionEnsemble:
        """
        Retrieves existing model or automatically trains a new one if not present.
        """
        if not force_retrain:
            existing = self.get_model(symbol, timeframe, is_news_aware)
            if existing is not None:
                return existing

        return self.train_and_register(
            symbol=symbol,
            timeframe=timeframe,
            candles=candles,
            raw_signals=raw_signals,
            is_news_aware=is_news_aware,
        )
