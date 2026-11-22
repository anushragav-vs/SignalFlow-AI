"""
SignalFlow AI - Quantitative Feature Engineering Package
"""

from src.features.technical_features import compute_technical_indicators
from src.features.temporal_features import compute_temporal_features
from src.features.news_features import compute_news_features_for_series, AlignedNewsSignal
from src.features.targets import compute_prediction_targets, TIMEFRAME_DIRECTION_THRESHOLDS
from src.features.feature_pipeline import (
    FeaturePipeline,
    MARKET_FEATURE_COLS,
    NEWS_FEATURE_COLS,
    FULL_FEATURE_COLS,
)

__all__ = [
    "compute_technical_indicators",
    "compute_temporal_features",
    "compute_news_features_for_series",
    "compute_prediction_targets",
    "AlignedNewsSignal",
    "FeaturePipeline",
    "MARKET_FEATURE_COLS",
    "NEWS_FEATURE_COLS",
    "FULL_FEATURE_COLS",
    "TIMEFRAME_DIRECTION_THRESHOLDS",
]
