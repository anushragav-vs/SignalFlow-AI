"""
SignalFlow AI - Regime-Aware Strategy Backtesting Engine
Provides modular causal strategies, realistic cost-adjusted trade simulation,
regime-conditioned performance attribution, chronological walk-forward validation,
and reproducible SQLite persistence strictly separated from live forecasting.
"""

from src.backtesting.models import (
    BacktestMetrics,
    BacktestRunConfig,
    BacktestRunSummary,
    ExecutionConfig,
    RegimePerformanceSlice,
    SensitivityPoint,
    SimulatedTrade,
    StrategyDecision,
    StrategyParameters,
    StrategyType,
    ValidationReport,
    WalkForwardFoldResult,
)
from src.backtesting.strategies import (
    STRATEGY_REGISTRY,
    BaseStrategy,
    BuyAndHoldBaselineStrategy,
    MeanReversionStrategy,
    RegimeAdaptiveStrategy,
    TrendMomentumStrategy,
    VolatilityBreakoutStrategy,
    build_strategy,
    list_strategy_metadata,
)
from src.backtesting.simulator import CausalExecutionSimulator
from src.backtesting.validation import BacktestValidator
from src.backtesting.repository import BacktestRepository
from src.backtesting.service import BacktestService

__all__ = [
    "StrategyType",
    "StrategyParameters",
    "ExecutionConfig",
    "StrategyDecision",
    "BacktestRunConfig",
    "SimulatedTrade",
    "BacktestMetrics",
    "RegimePerformanceSlice",
    "WalkForwardFoldResult",
    "SensitivityPoint",
    "ValidationReport",
    "BacktestRunSummary",
    "STRATEGY_REGISTRY",
    "BaseStrategy",
    "BuyAndHoldBaselineStrategy",
    "TrendMomentumStrategy",
    "MeanReversionStrategy",
    "VolatilityBreakoutStrategy",
    "RegimeAdaptiveStrategy",
    "build_strategy",
    "list_strategy_metadata",
    "CausalExecutionSimulator",
    "BacktestValidator",
    "BacktestRepository",
    "BacktestService",
]
