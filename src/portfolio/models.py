"""
SignalFlow AI - Portfolio Construction & Risk Analytics Data Models
Strict Pydantic v2 schemas for portfolio configuration, optimization constraints,
risk metrics, correlation diagnostics, regime breakdowns, stress tests, and OOS validation.
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

PortfolioOptimizationMethod = Literal[
    "equal_weight",
    "min_variance",
    "max_sharpe",
    "risk_parity",
    "custom",
]

RebalanceFrequency = Literal[
    "none",
    "daily",
    "weekly",
    "monthly",
    "every_n_bars",
]

StressScenarioType = Literal[
    "historical_observed",
    "hypothetical_price_shock",
    "hypothetical_volatility_shock",
    "hypothetical_correlation_shock",
]


class OptimizationConstraints(BaseModel):
    """Long-only simplex bounds and estimation parameters."""

    min_weight: float = Field(default=0.0, ge=0.0, le=0.5)
    max_weight: float = Field(default=1.0, ge=0.05, le=1.0)
    risk_free_rate_annual: float = Field(default=0.02, ge=-0.05, le=0.25)
    covariance_shrinkage: bool = Field(default=True)
    rebalance_every_n_bars: Optional[int] = Field(default=None, ge=2, le=500)


class StressShockConfig(BaseModel):
    """Configurable parameters for hypothetical stress testing simulations."""

    shock_name: str = Field(default="Macro Risk-Off Shock")
    return_shocks: Dict[str, float] = Field(default_factory=dict)
    uniform_shock_pct: float = Field(default=-0.05, ge=-0.95, le=0.95)
    volatility_multiplier: float = Field(default=2.0, ge=1.0, le=10.0)
    correlation_shift: float = Field(default=0.35, ge=0.0, le=1.0)


class PortfolioConfigRequest(BaseModel):
    """Request contract for constructing, optimizing, and evaluating a portfolio."""

    portfolio_id: Optional[str] = None
    name: Optional[str] = None
    symbols: List[str] = Field(default_factory=lambda: ["EURUSD", "GBPUSD", "XAUUSD", "XAGUSD"])
    timeframe: str = Field(default="1h")
    weights: Optional[Dict[str, float]] = None
    optimization_method: PortfolioOptimizationMethod = Field(default="equal_weight")
    initial_capital: float = Field(default=100000.0, gt=0.0, le=1e9)
    rebalance_frequency: RebalanceFrequency = Field(default="weekly")
    transaction_cost_bps: float = Field(default=5.0, ge=0.0, le=500.0)
    constraints: OptimizationConstraints = Field(default_factory=OptimizationConstraints)
    benchmark_symbol: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    train_ratio: float = Field(default=0.70, ge=0.40, le=0.85)
    walk_forward_splits: int = Field(default=3, ge=2, le=6)
    rolling_corr_window: int = Field(default=24, ge=8, le=250)
    stress_shock: StressShockConfig = Field(default_factory=StressShockConfig)
    refresh_market_data: bool = Field(default=False)
    save_config: bool = Field(default=True)


class SavedPortfolioConfig(BaseModel):
    """Persisted portfolio configuration record."""

    portfolio_id: str
    name: str
    symbols: List[str]
    timeframe: str
    optimization_method: PortfolioOptimizationMethod
    weights: Dict[str, float]
    config: PortfolioConfigRequest
    created_at: str
    updated_at: str


class InstrumentCoverageRow(BaseModel):
    """Historical data coverage and alignment diagnostics per instrument."""

    symbol: str
    asset_class: str
    raw_bars: int
    aligned_bars: int
    missing_pct: float
    start_timestamp: Optional[str] = None
    end_timestamp: Optional[str] = None
    status: Literal["ok", "partial", "missing"] = "ok"


class PortfolioDataCoverage(BaseModel):
    """Multi-asset timestamp alignment coverage summary."""

    alignment_method: str
    common_observations: int
    timeframe: str
    span_days: float
    annualization_factor: float
    per_instrument: List[InstrumentCoverageRow] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    survivorship_disclosure: str


class PortfolioRiskMetrics(BaseModel):
    """Comprehensive annualized and tail-risk metrics for a simulated portfolio."""

    sample_sufficient: bool
    insufficiency_reason: Optional[str] = None
    observations: int
    span_days: float
    annualization_factor: float
    total_return_pct: float
    cagr_pct: Optional[float] = None
    annualized_volatility_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    sortino_ratio: Optional[float] = None
    max_drawdown_pct: float
    max_drawdown_abs: float
    ulcer_index: float = 0.0
    calmar_ratio: Optional[float] = None
    var_95_pct: Optional[float] = None
    cvar_95_pct: Optional[float] = None
    var_99_pct: Optional[float] = None
    cvar_99_pct: Optional[float] = None
    portfolio_beta: Optional[float] = None
    benchmark_symbol: Optional[str] = None
    benchmark_note: str = ""
    avg_turnover_per_rebalance_pct: float = 0.0
    cumulative_turnover_multiple: float = 0.0
    total_transaction_costs: float = 0.0
    cost_drag_pct: float = 0.0
    final_equity: float


class InstrumentRiskContribution(BaseModel):
    """Marginal and total volatility risk decomposition by constituent."""

    symbol: str
    asset_class: str
    weight_pct: float
    standalone_vol_pct: Optional[float] = None
    marginal_risk_contribution: Optional[float] = None
    risk_contribution_pct: Optional[float] = None
    standalone_return_pct: Optional[float] = None


class PortfolioConcentration(BaseModel):
    """Diversification ratio, effective N, and HHI concentration statistics."""

    effective_n_weights: float
    effective_n_risk: Optional[float] = None
    herfindahl_index: float
    max_weight_pct: float
    top_3_weight_pct: float
    diversification_ratio: Optional[float] = None


class RollingCorrelationSeries(BaseModel):
    """Rolling pairwise correlation series between two portfolio instruments."""

    pair_label: str
    symbol_a: str
    symbol_b: str
    points: List[Dict[str, Any]] = Field(default_factory=list)


class CorrelationAnalytics(BaseModel):
    """Pairwise correlation matrix and rolling correlation summary."""

    symbols: List[str]
    matrix: List[List[Optional[float]]]
    avg_pairwise_correlation: Optional[float] = None
    min_pair: Optional[Dict[str, Any]] = None
    max_pair: Optional[Dict[str, Any]] = None
    rolling_window: int
    rolling_series: List[RollingCorrelationSeries] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class OptimizationResultRow(BaseModel):
    """Train-fitted optimizer weights paired with untouched test/OOS performance."""

    method: PortfolioOptimizationMethod
    label: str
    weights: Dict[str, float]
    train_expected_return_pct: Optional[float] = None
    train_volatility_pct: Optional[float] = None
    train_sharpe: Optional[float] = None
    oos_metrics: Optional[PortfolioRiskMetrics] = None
    concentration: PortfolioConcentration
    solver_converged: bool = True
    note: str = ""


class PortfolioRegimeSlice(BaseModel):
    """Portfolio risk & return evaluated strictly inside causal regime slices."""

    regime: str
    label: str
    bar_count: int
    pct_of_time: float
    mean_return_pct: Optional[float] = None
    cumulative_return_pct: Optional[float] = None
    annualized_volatility_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    sortino_ratio: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    var_95_pct: Optional[float] = None
    sample_sufficient: bool = False
    insufficiency_reason: Optional[str] = None
    regime_source_symbol: str = ""


class StressScenarioResult(BaseModel):
    """Single historical observed or hypothetical simulated stress scenario."""

    scenario_id: str
    scenario_name: str
    scenario_type: StressScenarioType
    is_historical: bool
    description: str
    window_period: Optional[str] = None
    portfolio_impact_pct: float
    portfolio_impact_abs: float
    stressed_volatility_pct: Optional[float] = None
    stressed_var_95_pct: Optional[float] = None
    worst_instrument: Optional[str] = None
    instrument_impacts: Dict[str, float] = Field(default_factory=dict)


class RebalanceFrequencyRow(BaseModel):
    """Performance and turnover sensitivity across rebalancing cadences."""

    rebalance_frequency: RebalanceFrequency
    total_return_pct: float
    sharpe_ratio: Optional[float] = None
    max_drawdown_pct: float
    cumulative_turnover_multiple: float
    total_transaction_costs: float


class TransactionCostSensitivityRow(BaseModel):
    """Portfolio net performance under alternative transaction cost assumptions."""

    cost_bps: float
    total_return_pct: float
    sharpe_ratio: Optional[float] = None
    cost_drag_pct: float


class WeightSensitivityRow(BaseModel):
    """Out-of-sample sensitivity under small deterministic weight perturbations."""

    perturbation_label: str
    weight_l1_delta: float
    total_return_pct: float
    sharpe_ratio: Optional[float] = None
    max_drawdown_pct: float


class WalkForwardPortfolioSplit(BaseModel):
    """Single chronological walk-forward optimization fold (train -> untouched test)."""

    fold_id: int
    train_period: str
    test_period: str
    train_bars: int
    test_bars: int
    trained_weights: Dict[str, float]
    oos_total_return_pct: float
    oos_sharpe_ratio: Optional[float] = None
    oos_max_drawdown_pct: float
    equal_weight_oos_return_pct: float
    equal_weight_oos_sharpe: Optional[float] = None


class PortfolioValidationReport(BaseModel):
    """Complete chronological OOS validation, sensitivity, and walk-forward report."""

    train_bars: int
    test_bars: int
    train_period: str
    test_period: str
    oos_selected_metrics: PortfolioRiskMetrics
    oos_equal_weight_metrics: PortfolioRiskMetrics
    walk_forward_splits: List[WalkForwardPortfolioSplit] = Field(default_factory=list)
    cost_sensitivity: List[TransactionCostSensitivityRow] = Field(default_factory=list)
    weight_sensitivity: List[WeightSensitivityRow] = Field(default_factory=list)
    rebalance_comparison: List[RebalanceFrequencyRow] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class PortfolioRunListItem(BaseModel):
    """Compact summary row for persisted portfolio analysis runs."""

    run_id: str
    portfolio_id: Optional[str] = None
    name: str
    status: str
    symbols: List[str]
    timeframe: str
    optimization_method: PortfolioOptimizationMethod
    created_at: str
    completed_at: Optional[str] = None
    total_return_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    error_message: Optional[str] = None


class PortfolioAnalysisReport(BaseModel):
    """Full Portfolio Construction & Risk Analytics report payload."""

    run_id: str
    portfolio_id: Optional[str] = None
    name: str
    status: Literal["completed", "insufficient_data", "failed"]
    created_at: str
    completed_at: Optional[str] = None
    error_message: Optional[str] = None
    config: PortfolioConfigRequest
    data_coverage: PortfolioDataCoverage
    resolved_weights: Dict[str, float] = Field(default_factory=dict)
    risk_metrics: Optional[PortfolioRiskMetrics] = None
    equal_weight_metrics: Optional[PortfolioRiskMetrics] = None
    equity_curve: List[Dict[str, Any]] = Field(default_factory=list)
    risk_contributions: List[InstrumentRiskContribution] = Field(default_factory=list)
    concentration: Optional[PortfolioConcentration] = None
    correlation: Optional[CorrelationAnalytics] = None
    optimization_comparison: List[OptimizationResultRow] = Field(default_factory=list)
    regime_performance: List[PortfolioRegimeSlice] = Field(default_factory=list)
    stress_tests: List[StressScenarioResult] = Field(default_factory=list)
    validation: Optional[PortfolioValidationReport] = None
    methodology: Dict[str, str] = Field(default_factory=dict)
    limitations: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
