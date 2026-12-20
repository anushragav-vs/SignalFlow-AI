"""
SignalFlow AI - Regime-Aware Strategy Backtesting Data Contracts
Defines modular strategy parameters, realistic transaction-cost & sizing configs,
simulated trade ledgers, regime-conditioned scorecards, and validation reports.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

from src.market_regime.models import RegimeConfig, RegimeType

StrategyType = Literal[
    "trend_momentum",
    "mean_reversion",
    "volatility_breakout",
    "regime_adaptive",
    "buy_and_hold_baseline",
]

SizingMode = Literal["fixed_fractional", "volatility_scaled"]


class StrategyParameters(BaseModel):
    """Configurable strategy entry, exit, risk-control, and regime-conditioning knobs."""

    fast_period: int = Field(default=9, ge=2, le=100)
    slow_period: int = Field(default=21, ge=4, le=250)
    adx_min: float = Field(default=20.0, ge=0.0, le=60.0)
    rsi_oversold: float = Field(default=35.0, ge=5.0, le=49.0)
    rsi_overbought: float = Field(default=65.0, ge=51.0, le=95.0)
    bb_zscore_entry: float = Field(default=1.4, ge=0.3, le=4.0)
    breakout_lookback: int = Field(default=20, ge=5, le=120)
    atr_stop_mult: Optional[float] = Field(default=2.0, ge=0.25, le=15.0)
    atr_take_profit_mult: Optional[float] = Field(default=3.0, ge=0.25, le=25.0)
    trailing_stop_atr_mult: Optional[float] = Field(default=None, ge=0.25, le=15.0)
    max_holding_bars: Optional[int] = Field(default=48, ge=1, le=500)
    allowed_regimes: Optional[List[RegimeType]] = None
    high_vol_size_scale: float = Field(default=0.5, ge=0.1, le=1.0)


class ExecutionConfig(BaseModel):
    """Execution friction, capital allocation, sizing, and circuit-breaker limits."""

    initial_capital: float = Field(default=10000.0, gt=0.0, le=1e9)
    position_size_pct: float = Field(default=0.25, ge=0.01, le=1.0)
    sizing_mode: SizingMode = "fixed_fractional"
    max_position_pct: float = Field(default=1.0, ge=0.05, le=1.0)
    spread_pips: Optional[float] = Field(default=None, ge=0.0, le=500.0)
    slippage_pips: Optional[float] = Field(default=None, ge=0.0, le=500.0)
    commission_bps: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    swap_daily_bps: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    max_drawdown_limit_pct: Optional[float] = Field(default=None, ge=1.0, le=95.0)
    allow_short: bool = True


class StrategyDecision(BaseModel):
    """Pure decision output emitted by a strategy at bar t close (never accesses t+1)."""

    action: Literal["ENTER_LONG", "ENTER_SHORT", "EXIT", "HOLD"]
    reason: str = ""
    size_scale: float = Field(default=1.0, ge=0.0, le=2.0)
    stop_loss_distance: Optional[float] = None
    take_profit_distance: Optional[float] = None
    trailing_stop_distance: Optional[float] = None


class BacktestRunConfig(BaseModel):
    """Complete reproducible specification for a historical strategy backtest run."""

    name: Optional[str] = None
    strategy_type: StrategyType = "regime_adaptive"
    strategy_version: str = "1.0.0"
    symbol: str = "EURUSD"
    timeframe: str = "1h"
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    parameters: StrategyParameters = Field(default_factory=StrategyParameters)
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    regime_config: RegimeConfig = Field(default_factory=RegimeConfig)

    # Validation configuration (strictly chronological)
    train_ratio: float = Field(default=0.70, ge=0.40, le=0.85)
    walk_forward_splits: int = Field(default=3, ge=2, le=6)
    run_sensitivity: bool = True
    run_multi_instrument_robustness: bool = False
    include_baseline_comparison: bool = True
    refresh_market_data: bool = False


class SimulatedTrade(BaseModel):
    """Single closed (or end-of-period closed) round-trip trade with exact cost breakdown."""

    trade_id: int
    symbol: str
    direction: Literal["LONG", "SHORT"]
    signal_timestamp: str
    entry_timestamp: str
    exit_timestamp: str
    entry_price: float
    exit_price: float
    entry_fill_price: float
    exit_fill_price: float
    quantity: float
    notional_value: float
    entry_regime: str
    exit_regime: str
    entry_reason: str
    exit_reason: str
    holding_bars: int
    holding_minutes: float
    gross_pnl: float
    spread_cost: float
    slippage_cost: float
    commission_cost: float
    swap_cost: float
    total_cost: float
    net_pnl: float
    return_pct: float
    initial_capital: Optional[float] = None
    allocated_capital: Optional[float] = None
    initial_stop_loss: Optional[float] = None
    initial_take_profit: Optional[float] = None
    trailing_stop_distance: Optional[float] = None
    entry_indicators: Dict[str, Any] = Field(default_factory=dict)


class BacktestMetrics(BaseModel):
    """Institutional performance & risk scorecard with sample-sufficiency guards."""

    sample_sufficient: bool = False
    insufficiency_reason: Optional[str] = None

    total_return_pct: float = 0.0
    net_profit: float = 0.0
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    total_costs: float = 0.0
    cost_drag_pct: float = 0.0

    cagr_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    sortino_ratio: Optional[float] = None

    max_drawdown_pct: float = 0.0
    max_drawdown_abs: float = 0.0
    avg_drawdown_pct: float = 0.0
    ulcer_index: float = 0.0
    max_drawdown_duration_bars: int = 0

    win_rate_pct: Optional[float] = None
    profit_factor: Optional[float] = None
    num_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    avg_win: Optional[float] = None
    avg_loss: Optional[float] = None
    avg_holding_bars: Optional[float] = None
    avg_holding_minutes: Optional[float] = None

    exposure_pct: float = 0.0
    turnover_multiple: float = 0.0
    daily_win_rate_pct: Optional[float] = None


class RegimePerformanceSlice(BaseModel):
    """Performance and trade statistics conditioned on one historical causal regime."""

    regime: str
    regime_label: str
    bar_count: int = 0
    pct_bars: float = 0.0
    entry_trades_count: int = 0
    attributed_net_pnl: float = 0.0
    attributed_return_pct: float = 0.0
    metrics: BacktestMetrics = Field(default_factory=BacktestMetrics)


class WalkForwardFoldResult(BaseModel):
    """One chronological walk-forward optimization/validation fold."""

    fold_id: int
    train_start: str
    train_end: str
    test_start: str
    test_end: str
    train_bars: int
    test_bars: int
    selected_parameters: Dict[str, Any] = Field(default_factory=dict)
    train_sharpe: Optional[float] = None
    train_return_pct: float = 0.0
    oos_return_pct: float = 0.0
    oos_sharpe: Optional[float] = None
    oos_max_drawdown_pct: float = 0.0
    oos_trades: int = 0


class SensitivityPoint(BaseModel):
    """Single grid point from train-only parameter sensitivity evaluation."""

    param_label: str
    params: Dict[str, Any]
    trades: int
    total_return_pct: float
    sharpe_ratio: Optional[float] = None
    max_drawdown_pct: float


class RobustnessInstrumentRow(BaseModel):
    """Out-of-sample / full-period sanity check on another active universe instrument."""

    symbol: str
    asset_class: str
    status: str
    evaluated_bars: int = 0
    num_trades: int = 0
    total_return_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    note: Optional[str] = None


class ValidationReport(BaseModel):
    """Out-of-sample, walk-forward, sensitivity, baseline & cross-instrument checks."""

    validation_status: Literal["completed", "insufficient_data"] = "completed"
    notes: List[str] = Field(default_factory=list)

    train_period: Optional[str] = None
    test_period: Optional[str] = None
    train_bars: int = 0
    test_bars: int = 0
    purge_bars: int = 1

    train_metrics: Optional[BacktestMetrics] = None
    test_metrics: Optional[BacktestMetrics] = None
    walk_forward_folds: List[WalkForwardFoldResult] = Field(default_factory=list)
    walk_forward_oos_mean_return_pct: Optional[float] = None
    walk_forward_oos_mean_sharpe: Optional[float] = None

    baseline_name: str = "Buy & Hold Baseline"
    baseline_test_metrics: Optional[BacktestMetrics] = None
    excess_return_vs_baseline_pct: Optional[float] = None

    sensitivity_grid: List[SensitivityPoint] = Field(default_factory=list)
    multi_instrument_robustness: List[RobustnessInstrumentRow] = Field(default_factory=list)


class BacktestRunSummary(BaseModel):
    """Complete persisted reproducible output of a Regime-Aware Strategy Backtest."""

    run_id: str
    name: str
    status: Literal["pending", "running", "completed", "failed", "insufficient_data"] = "completed"
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None
    error_message: Optional[str] = None

    config: BacktestRunConfig
    resolved_costs: Dict[str, Any] = Field(default_factory=dict)
    data_coverage: Dict[str, Any] = Field(default_factory=dict)

    overall_metrics: BacktestMetrics = Field(default_factory=BacktestMetrics)
    baseline_metrics: Optional[BacktestMetrics] = None
    regime_performance: List[RegimePerformanceSlice] = Field(default_factory=list)

    equity_curve: List[Dict[str, Any]] = Field(default_factory=list)
    daily_pnl: List[Dict[str, Any]] = Field(default_factory=list)
    drawdown_episodes: List[Dict[str, Any]] = Field(default_factory=list)
    trades: List[SimulatedTrade] = Field(default_factory=list)
    validation: Optional[ValidationReport] = None

    warnings: List[str] = Field(default_factory=list)
    methodology: Dict[str, Any] = Field(default_factory=dict)
    limitations: List[str] = Field(default_factory=list)
