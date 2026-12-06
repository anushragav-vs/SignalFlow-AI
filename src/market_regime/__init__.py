"""
SignalFlow AI - Market Regime Detection & Conditional Signal Analysis Package
Provides strictly causal technical regime detection, historical regime timeline
persistence, and conditional Event Study evaluation across the 24-instrument
SignalFlow AI market universe.
"""

from src.market_regime.models import (
    REGIME_CATEGORIES,
    REGIME_PRECEDENCE_ORDER,
    RegimeType,
    RegimeConfig,
    RegimeFeatures,
    RegimeBarObservation,
    RegimeInterval,
    RegimeTransitionStats,
    RegimeDistributionRow,
    InstrumentRegimeTimeline,
    ConditionalEventObservation,
    ConditionalBreakdownRow,
    ConditionalAnalysisConfig,
    ConditionalAnalysisSummary,
)
from src.market_regime.features import compute_causal_regime_features
from src.market_regime.classifier import RegimeClassifier, classify_regime_bar
from src.market_regime.repository import MarketRegimeRepository
from src.market_regime.conditional_analyzer import (
    ConditionalRegimeAnalyzer,
    associate_event_to_pre_event_regime,
)
from src.market_regime.service import MarketRegimeService

__all__ = [
    "REGIME_CATEGORIES",
    "REGIME_PRECEDENCE_ORDER",
    "RegimeType",
    "RegimeConfig",
    "RegimeFeatures",
    "RegimeBarObservation",
    "RegimeInterval",
    "RegimeTransitionStats",
    "RegimeDistributionRow",
    "InstrumentRegimeTimeline",
    "ConditionalEventObservation",
    "ConditionalBreakdownRow",
    "ConditionalAnalysisConfig",
    "ConditionalAnalysisSummary",
    "compute_causal_regime_features",
    "classify_regime_bar",
    "RegimeClassifier",
    "MarketRegimeRepository",
    "ConditionalRegimeAnalyzer",
    "associate_event_to_pre_event_regime",
    "MarketRegimeService",
]
