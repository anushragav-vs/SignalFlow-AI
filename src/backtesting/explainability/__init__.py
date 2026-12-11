"""SignalFlow AI - Strategy Performance Attribution & Trade-Level Explainability Package."""

from src.backtesting.explainability.models import (
    BacktestAttributionResponse,
    EntryExitQualitySummary,
    ImprovementHypothesis,
    PerformanceDriver,
    PnLAttributionSummary,
    SegmentAttributionRow,
    StrategyDiagnosis,
    StrategyWeakness,
    TradeAttribution,
    TradeEntryEvidence,
    TradeExitAnalysis,
    TradeExplanation,
    TradeExplorerItem,
    TradeExplorerResponse,
    TradeMovementMetrics,
    TradePricePathPoint,
    WinLossComparison,
)
from src.backtesting.explainability.service import BacktestExplainabilityService

__all__ = [
    "BacktestAttributionResponse",
    "BacktestExplainabilityService",
    "EntryExitQualitySummary",
    "ImprovementHypothesis",
    "PerformanceDriver",
    "PnLAttributionSummary",
    "SegmentAttributionRow",
    "StrategyDiagnosis",
    "StrategyWeakness",
    "TradeAttribution",
    "TradeEntryEvidence",
    "TradeExitAnalysis",
    "TradeExplanation",
    "TradeExplorerItem",
    "TradeExplorerResponse",
    "TradeMovementMetrics",
    "TradePricePathPoint",
    "WinLossComparison",
]
