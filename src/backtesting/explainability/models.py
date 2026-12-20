"""
SignalFlow AI - Strategy Performance Attribution & Trade Explainability Contracts
Strongly typed Pydantic v2 schemas referencing originating run, trade, instrument,
strategy, timeframe, and dataset metadata across trade-level and strategy-level outputs.
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


ConclusionTier = Literal[
    "insufficient_sample_size",
    "statistically_supported",
    "exploratory_unadjusted_only",
    "not_significant",
]

ExitCategory = Literal[
    "stop_loss",
    "take_profit",
    "trailing_stop",
    "strategy_reversal",
    "end_of_test",
    "time_based_exit",
    "risk_circuit_breaker",
    "other",
]


class TradePricePathPoint(BaseModel):
    """Actual historical OHLC bar observed during [entry, exit] for price-path inspection."""

    timestamp: str
    bar_index: int
    open: float
    high: float
    low: float
    close: float
    is_entry_bar: bool = False
    is_exit_bar: bool = False


class TradeAttribution(BaseModel):
    """Exact per-trade PnL and execution cost decomposition (Net PnL = Gross PnL - Total Costs)."""

    run_id: str
    trade_id: int
    symbol: str
    strategy_type: str
    timeframe: str
    direction: Literal["LONG", "SHORT"]
    gross_pnl: float
    spread_cost: float
    slippage_cost: float
    commission_cost: float
    swap_cost: float
    other_costs: float = 0.0
    total_cost: float
    net_pnl: float
    return_pct: float
    gross_return_pct: Optional[float] = None
    cost_pct_of_gross_abs: Optional[float] = None
    cost_pct_of_notional: float = 0.0
    flipped_positive_to_negative_by_costs: bool = False
    reconciliation_diff: float = 0.0
    reconciled_exactly: bool = True


class TradeEntryEvidence(BaseModel):
    """Strictly causal market and indicator state observed at or before trade entry."""

    signal_timestamp: str
    entry_timestamp: str
    entry_regime: str
    entry_reason: str
    evidence_available: bool = False
    evidence_source: str = "unavailable"
    trend_direction: Optional[Literal["BULLISH", "BEARISH", "NEUTRAL"]] = None
    entry_aligned_with_trend: Optional[bool] = None
    ma_alignment: Optional[Literal["BULLISH_STACK", "BEARISH_STACK", "MIXED"]] = None
    adx: Optional[float] = None
    atr: Optional[float] = None
    atr_norm: Optional[float] = None
    rsi_14: Optional[float] = None
    bb_zscore: Optional[float] = None
    ma_slope_norm: Optional[float] = None
    efficiency_ratio: Optional[float] = None
    volatility_percentile: Optional[float] = None
    ema_fast: Optional[float] = None
    ema_slow: Optional[float] = None
    prior_high: Optional[float] = None
    prior_low: Optional[float] = None
    entry_price: float = 0.0
    entry_fill_price: float = 0.0
    initial_stop_loss: Optional[float] = None
    initial_take_profit: Optional[float] = None
    trailing_stop_distance: Optional[float] = None
    allocated_capital: Optional[float] = None
    initial_capital: Optional[float] = None


class TradeMovementMetrics(BaseModel):
    """Post-entry MFE/MAE excursion analysis strictly over real observed candles."""

    path_available: bool = False
    bars_observed: int = 0
    expected_bars: int = 0
    missing_candle_bars: int = 0
    incomplete_candle_bars: int = 0
    mfe_price: Optional[float] = None
    mae_price: Optional[float] = None
    mfe_abs: Optional[float] = None
    mae_abs: Optional[float] = None
    mfe_pct: Optional[float] = None
    mae_pct: Optional[float] = None
    mfe_timestamp: Optional[str] = None
    mae_timestamp: Optional[str] = None
    bars_to_mfe: Optional[int] = None
    bars_to_mae: Optional[int] = None
    minutes_to_mfe: Optional[float] = None
    minutes_to_mae: Optional[float] = None
    realized_vs_mfe_ratio: Optional[float] = None
    profit_giveback_pct: Optional[float] = None
    adverse_vs_initial_stop_ratio: Optional[float] = None
    recovered_after_adverse_move: bool = False
    intrabar_sequence_ambiguous: bool = False
    ambiguity_note: Optional[str] = None


class TradeExitAnalysis(BaseModel):
    """Rule-based analysis of trade exit execution relative to initial stops and excursions."""

    exit_timestamp: str
    exit_regime: str = ""
    exit_price: float
    exit_fill_price: float
    raw_exit_reason: str
    exit_category: ExitCategory
    trailing_stop_activated: bool = False
    exit_consistent_with_rules: Optional[bool] = None
    initial_stop_loss: Optional[float] = None
    initial_take_profit: Optional[float] = None
    distance_from_initial_sl_pct: Optional[float] = None
    distance_from_initial_tp_pct: Optional[float] = None
    summary_note: str = ""


class TradeExplanation(BaseModel):
    """Complete deterministic explainability record for a single simulated trade."""

    run_id: str
    trade_id: int
    symbol: str
    asset_class: str = "FOREX"
    strategy_type: str
    strategy_version: str = "1.0.0"
    timeframe: str
    dataset_note: str = ""
    direction: Literal["LONG", "SHORT"]
    outcome: Literal["WIN", "LOSS", "BREAKEVEN"]
    holding_bars: int
    holding_minutes: float
    explainability_status: Literal["complete", "partial", "insufficient_data"]
    headline_summary: str
    evidence_tags: List[str] = Field(default_factory=list)
    explanation_bullets: List[str] = Field(default_factory=list)
    valid_strategy_loss_distinction: Optional[str] = None
    attribution: TradeAttribution
    entry_evidence: TradeEntryEvidence
    movement: TradeMovementMetrics
    exit_analysis: TradeExitAnalysis
    price_path: List[TradePricePathPoint] = Field(default_factory=list)


class TradeExplorerItem(BaseModel):
    """Paginated Trade Explorer row summarizing trade attribution, regime, excursion, and status."""

    run_id: str
    trade_id: int
    symbol: str
    direction: Literal["LONG", "SHORT"]
    outcome: Literal["WIN", "LOSS", "BREAKEVEN"]
    entry_timestamp: str
    exit_timestamp: str
    entry_price: float
    exit_price: float
    entry_fill_price: float
    exit_fill_price: float
    holding_bars: int
    holding_minutes: float
    gross_pnl: float
    total_cost: float
    net_pnl: float
    return_pct: float
    entry_regime: str
    exit_regime: str
    exit_reason: str
    exit_category: ExitCategory
    mfe_pct: Optional[float] = None
    mae_pct: Optional[float] = None
    explainability_status: Literal["complete", "partial", "insufficient_data"]
    headline_summary: str
    evidence_tags: List[str] = Field(default_factory=list)


class PnLAttributionSummary(BaseModel):
    """Aggregate strategy PnL attribution reconciling exactly against backtest net profit."""

    gross_profit_all_trades: float
    gross_loss_all_trades: float
    gross_profit_winning_trades: float
    gross_loss_losing_trades: float
    gross_total_pnl: float
    total_spread_cost: float
    total_slippage_cost: float
    total_commission_cost: float
    total_swap_cost: float
    total_other_costs: float = 0.0
    total_costs: float
    sum_trade_net_pnl: float
    reported_net_profit: float
    reconciliation_residual: float
    reconciled_exactly: bool
    cost_drag_pct_of_capital: float
    cost_share_of_abs_gross_pct: Optional[float] = None
    gross_positive_net_negative_count: int = 0
    cumulative_trade_contributions: List[Dict[str, Any]] = Field(default_factory=list)


class WinLossComparison(BaseModel):
    """Side-by-side statistical comparison between winning, losing, and breakeven trades."""

    total_trades: int
    winning_trades: int
    losing_trades: int
    breakeven_trades: int
    win_rate_pct: Optional[float] = None
    avg_win_pnl: Optional[float] = None
    avg_loss_pnl: Optional[float] = None
    median_win_pnl: Optional[float] = None
    median_loss_pnl: Optional[float] = None
    largest_win_pnl: Optional[float] = None
    largest_loss_pnl: Optional[float] = None
    avg_win_loss_ratio: Optional[float] = None
    expectancy_per_trade: Optional[float] = None
    profit_factor: Optional[float] = None
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0
    primary_loss_drivers: List[str] = Field(default_factory=list)
    winning_avg_holding_bars: Optional[float] = None
    losing_avg_holding_bars: Optional[float] = None
    winning_avg_atr_norm: Optional[float] = None
    losing_avg_atr_norm: Optional[float] = None
    winning_avg_adx: Optional[float] = None
    losing_avg_adx: Optional[float] = None
    winning_avg_mfe_pct: Optional[float] = None
    losing_avg_mfe_pct: Optional[float] = None
    winning_avg_mae_pct: Optional[float] = None
    losing_avg_mae_pct: Optional[float] = None
    winning_avg_cost: Optional[float] = None
    losing_avg_cost: Optional[float] = None
    winning_dominant_regime: Optional[str] = None
    losing_dominant_regime: Optional[str] = None
    winning_dominant_direction: Optional[str] = None
    losing_dominant_direction: Optional[str] = None


class SegmentAttributionRow(BaseModel):
    """Uniform attribution segment with bootstrap 95% CI, Holm-Bonferroni correction, and sample sufficiency."""

    segment_key: str
    segment_label: str
    trade_count: int
    win_count: int
    loss_count: int
    breakeven_count: int = 0
    win_rate_pct: Optional[float] = None
    gross_pnl: float
    total_cost: float
    net_pnl: float
    avg_net_pnl: Optional[float] = None
    median_net_pnl: Optional[float] = None
    profit_factor: Optional[float] = None
    avg_holding_bars: Optional[float] = None
    max_drawdown_abs: float = 0.0
    ci_95_lower: Optional[float] = None
    ci_95_upper: Optional[float] = None
    raw_p_value: Optional[float] = None
    holm_adjusted_p_value: Optional[float] = None
    sample_sufficient: bool = False
    conclusion_tier: ConclusionTier = "insufficient_sample_size"
    note: Optional[str] = None


class PerformanceDriver(BaseModel):
    """Ranked quantitative factor explaining why the strategy gained or lost money."""

    rank: int
    driver_id: str
    title: str
    impact_usd: float
    impact_share_pct: Optional[float] = None
    impact_direction: Literal["positive", "negative", "neutral"]
    supporting_trade_count: int
    evidence_strength: ConclusionTier
    description: str


class EntryExitQualitySummary(BaseModel):
    """Aggregated entry/exit timing, MFE capture, and adverse excursion relative to stops."""

    sl_exit_count: int = 0
    tp_exit_count: int = 0
    trailing_stop_exit_count: int = 0
    reversal_exit_count: int = 0
    eod_exit_count: int = 0
    circuit_breaker_exit_count: int = 0
    other_exit_count: int = 0
    winning_median_mfe_capture_pct: Optional[float] = None
    losing_median_mae_to_sl_ratio: Optional[float] = None
    winning_avg_mfe_pct: Optional[float] = None
    losing_avg_mae_pct: Optional[float] = None
    trend_aligned_win_rate_pct: Optional[float] = None
    counter_trend_win_rate_pct: Optional[float] = None
    profit_giveback_trades_count: int = 0
    quality_observations: List[str] = Field(default_factory=list)


class StrategyWeakness(BaseModel):
    """Deterministic diagnostic flagging a measured strategy weakness with statistical rigor."""

    diagnostic_id: str
    name: str
    severity: Literal["high", "medium", "low", "info"]
    supporting_trade_count: int
    total_trade_count: int
    measured_result: str
    comparison_baseline: str
    explanation: str
    evidence_quality: str
    sample_sufficient: bool
    holm_adjusted_p_value: Optional[float] = None
    conclusion_tier: ConclusionTier


class ImprovementHypothesis(BaseModel):
    """Research hypothesis generated from detected weaknesses (never modifies live parameters)."""

    hypothesis_id: str
    weakness_id: str
    identified_problem: str
    supporting_evidence: str
    proposed_experiment: str
    metric_to_monitor: str
    potential_trade_off: str
    sample_size: int
    research_disclaimer: str = (
        "Exploratory research hypothesis only; must be validated on held-out out-of-sample data before adoption."
    )


class StrategyDiagnosis(BaseModel):
    """Complete strategy performance diagnosis ('Why Is This Strategy Winning or Losing?')."""

    run_id: str
    symbol: str
    asset_class: str = "FOREX"
    strategy_type: str
    strategy_version: str = "1.0.0"
    timeframe: str
    generated_at: str
    data_coverage: Dict[str, Any] = Field(default_factory=dict)
    health_status: Literal["Profitable", "Unprofitable", "Breakeven", "Insufficient Evidence"]
    headline: str
    pnl_attribution: PnLAttributionSummary
    win_loss_comparison: WinLossComparison
    main_drivers: List[PerformanceDriver] = Field(default_factory=list)
    regime_performance: List[SegmentAttributionRow] = Field(default_factory=list)
    directional_performance: List[SegmentAttributionRow] = Field(default_factory=list)
    exit_reason_performance: List[SegmentAttributionRow] = Field(default_factory=list)
    holding_bucket_performance: List[SegmentAttributionRow] = Field(default_factory=list)
    time_session_performance: List[SegmentAttributionRow] = Field(default_factory=list)
    hour_performance: List[SegmentAttributionRow] = Field(default_factory=list)
    weekday_performance: List[SegmentAttributionRow] = Field(default_factory=list)
    month_performance: List[SegmentAttributionRow] = Field(default_factory=list)
    entry_exit_quality: EntryExitQualitySummary
    weaknesses: List[StrategyWeakness] = Field(default_factory=list)
    improvement_hypotheses: List[ImprovementHypothesis] = Field(default_factory=list)
    statistical_notes: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)


class TradeExplorerResponse(BaseModel):
    """Paginated response returned by GET /api/backtests/{run_id}/trades."""

    run_id: str
    symbol: str
    strategy_type: str
    timeframe: str
    total_trades: int
    filtered_trades: int
    page: int
    page_size: int
    total_pages: int
    trades: List[TradeExplorerItem] = Field(default_factory=list)


class BacktestAttributionResponse(BaseModel):
    """Response returned by GET /api/backtests/{run_id}/attribution."""

    run_id: str
    symbol: str
    strategy_type: str
    strategy_version: str
    timeframe: str
    generated_at: str
    health_status: str
    headline: str
    pnl_attribution: PnLAttributionSummary
    main_drivers: List[PerformanceDriver] = Field(default_factory=list)
    win_loss_comparison: WinLossComparison
    entry_exit_quality: EntryExitQualitySummary
    statistical_notes: List[str] = Field(default_factory=list)
