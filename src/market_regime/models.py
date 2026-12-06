"""
SignalFlow AI - Market Regime & Conditional Signal Analysis Data Contracts
Defines canonical regime categories, configurable thresholds, causal indicator
snapshots, timeline intervals, transition statistics, and conditional event study schemas.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, Field

from src.event_study.models import (
    BenchmarkMethodology,
    ConclusionTier,
    EventWindow,
    SentimentLabel,
    StatisticalSummary,
)

RegimeType = Literal["TRENDING", "RANGING", "HIGH_VOLATILITY", "LOW_VOLATILITY"]

REGIME_CATEGORIES: Tuple[RegimeType, ...] = (
    "TRENDING",
    "RANGING",
    "HIGH_VOLATILITY",
    "LOW_VOLATILITY",
)

# Mutually exclusive precedence order evaluated at each post-warmup bar:
#   1. HIGH_VOLATILITY (extreme volatility shock dominates structure)
#   2. TRENDING        (sustained directional ADX + path efficiency / MA slope)
#   3. LOW_VOLATILITY  (volatility compression without strong directional impulse)
#   4. RANGING         (normal-volatility non-trending / sideways market)
REGIME_PRECEDENCE_ORDER: Tuple[RegimeType, ...] = (
    "HIGH_VOLATILITY",
    "TRENDING",
    "LOW_VOLATILITY",
    "RANGING",
)

REGIME_LABELS: Dict[RegimeType, str] = {
    "TRENDING": "Trending",
    "RANGING": "Ranging",
    "HIGH_VOLATILITY": "High Volatility",
    "LOW_VOLATILITY": "Low Volatility",
}

VALID_REGIME_TIMEFRAMES: Tuple[str, ...] = ("5m", "15m", "1h", "4h", "1D")


class RegimeConfig(BaseModel):
    """Configurable lookback periods and deterministic thresholds for causal regime detection."""

    adx_period: int = Field(default=14, ge=5, le=50)
    atr_period: int = Field(default=14, ge=5, le=50)
    realized_vol_window: int = Field(default=20, ge=5, le=100)
    ma_slope_window: int = Field(default=20, ge=5, le=100)
    ma_slope_delta_bars: int = Field(default=5, ge=1, le=25)
    efficiency_window: int = Field(default=20, ge=5, le=100)
    vol_percentile_window: int = Field(default=100, ge=20, le=500)
    min_history_bars: int = Field(default=35, ge=20, le=200)

    # Classification thresholds evaluated in strict REGIME_PRECEDENCE_ORDER
    high_vol_percentile_threshold: float = Field(default=0.85, ge=0.55, le=0.99)
    high_vol_ratio_threshold: float = Field(default=1.75, ge=1.1, le=5.0)
    low_vol_percentile_threshold: float = Field(default=0.20, ge=0.01, le=0.45)
    low_vol_ratio_threshold: float = Field(default=0.65, ge=0.1, le=0.95)
    trending_adx_threshold: float = Field(default=25.0, ge=10.0, le=60.0)
    trending_efficiency_threshold: float = Field(default=0.30, ge=0.05, le=0.95)
    trending_slope_threshold: float = Field(default=0.0004, ge=0.0, le=0.05)


class RegimeFeatures(BaseModel):
    """Causal technical features computed strictly from candles at or before bar close."""

    timestamp: str
    bar_close_timestamp: str
    adx: Optional[float] = None
    plus_di: Optional[float] = None
    minus_di: Optional[float] = None
    atr: Optional[float] = None
    atr_norm: Optional[float] = None
    realized_vol: Optional[float] = None
    ma_slope: Optional[float] = None
    ma_slope_norm: Optional[float] = None
    efficiency_ratio: Optional[float] = None
    vol_percentile: Optional[float] = None
    vol_ratio_to_median: Optional[float] = None
    has_preceding_gap: bool = False


class RegimeBarObservation(BaseModel):
    """Single bar's mutually exclusive regime classification and causal feature state."""

    symbol: str
    timeframe: str
    timestamp: str
    bar_close_timestamp: str
    regime: RegimeType
    precedence_rule: str
    features: RegimeFeatures


class RegimeInterval(BaseModel):
    """Contiguous historical interval during which an instrument remained in one regime."""

    symbol: str
    timeframe: str
    asset_class: str
    regime: RegimeType
    start_timestamp: str
    end_timestamp: str
    duration_minutes: float
    bar_count: int
    mean_adx: Optional[float] = None
    mean_atr_norm: Optional[float] = None
    mean_realized_vol: Optional[float] = None
    mean_efficiency_ratio: Optional[float] = None
    mean_vol_percentile: Optional[float] = None


class RegimeTransitionStats(BaseModel):
    """Observed transition count and empirical transition probability between regimes."""

    from_regime: RegimeType
    to_regime: RegimeType
    transition_count: int
    transition_probability: float


class RegimeDistributionRow(BaseModel):
    """Summary of historical bar count, duration, and percentage time spent per regime."""

    regime: RegimeType
    regime_label: str
    bar_count: int = 0
    interval_count: int = 0
    pct_time: float = 0.0
    total_duration_minutes: float = 0.0
    avg_duration_minutes: float = 0.0


class InstrumentRegimeTimeline(BaseModel):
    """Complete historical regime timeline, transitions, and data coverage for one instrument."""

    symbol: str
    display_name: str
    asset_class: str
    trading_calendar: str
    timeframe: str
    calculated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    status: Literal["completed", "insufficient_data"] = "completed"
    config: RegimeConfig = Field(default_factory=RegimeConfig)

    candle_count: int = 0
    classified_bar_count: int = 0
    warmup_bars: int = 0
    incomplete_skipped: int = 0
    gap_count: int = 0
    coverage_start: Optional[str] = None
    coverage_end: Optional[str] = None

    current_regime: Optional[RegimeType] = None
    current_regime_label: Optional[str] = None
    current_bar_timestamp: Optional[str] = None
    current_features: Optional[RegimeFeatures] = None

    distribution: List[RegimeDistributionRow] = Field(default_factory=list)
    intervals: List[RegimeInterval] = Field(default_factory=list)
    total_transitions: int = 0
    transitions: List[RegimeTransitionStats] = Field(default_factory=list)
    transition_matrix: Dict[str, Dict[str, float]] = Field(default_factory=dict)
    data_warnings: List[str] = Field(default_factory=list)


class ConditionalEventObservation(BaseModel):
    """News event enriched with strictly pre-event regime and causal Event Study return."""

    event_key: str
    signal_id: int
    canonical_symbol: str
    asset_class: str
    headline: str
    sentiment: SentimentLabel
    confidence: float
    confidence_bucket: str
    publisher: str
    event_category: Optional[str] = None
    event_group_id: str
    is_primary_in_group: bool = True
    published_timestamp: str
    event_timestamp: str
    timestamp_source: str
    event_window: EventWindow
    candle_timeframe: str

    # Pre-event market regime context (strictly observed from bar_close_dt <= event_dt)
    pre_event_regime: str = "UNAVAILABLE"
    previous_regime: Optional[str] = None
    regime_transition_recent: bool = False
    regime_timeframe: str = "1h"
    regime_bar_timestamp: Optional[str] = None
    regime_bar_close_timestamp: Optional[str] = None
    regime_lag_minutes: Optional[float] = None
    regime_adx: Optional[float] = None
    regime_atr_norm: Optional[float] = None
    regime_realized_vol: Optional[float] = None
    regime_ma_slope_norm: Optional[float] = None
    regime_efficiency_ratio: Optional[float] = None
    regime_vol_percentile: Optional[float] = None
    regime_status: str = "valid"

    # Causal post-event return fields (matching EventReturnObservation)
    entry_timestamp: Optional[str] = None
    exit_timestamp: Optional[str] = None
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    session_status: str = "missing_data"
    actual_return: Optional[float] = None
    benchmark_symbol: Optional[str] = None
    benchmark_methodology: BenchmarkMethodology = "category_benchmark"
    benchmark_return: Optional[float] = None
    abnormal_return: Optional[float] = None
    direction_correct: Optional[bool] = None
    false_positive: Optional[bool] = None
    data_status: str = "valid"
    notes: Optional[str] = None


class ConditionalBreakdownRow(BaseModel):
    """Statistical effectiveness row conditioned on a regime / sentiment / instrument slice."""

    slice_key: str
    slice_label: str
    regime: str
    sentiment: Optional[str] = None
    event_count: int = 0
    independent_events: int = 0
    valid_observations: int = 0
    missing_data_count: int = 0
    overlapping_cluster_count: int = 0
    effective_sample_size: float = 0.0

    mean_actual_return: Optional[float] = None
    mean_benchmark_return: Optional[float] = None
    mean_abnormal_return: Optional[float] = None
    median_abnormal_return: Optional[float] = None
    cumulative_abnormal_return: Optional[float] = None
    win_rate: Optional[float] = None
    directional_accuracy: Optional[float] = None
    false_positive_rate: Optional[float] = None
    signal_consistency: Optional[float] = None
    ci_95_lower: Optional[float] = None
    ci_95_upper: Optional[float] = None
    p_value_ttest: Optional[float] = None
    cluster_adjusted_p_value: Optional[float] = None
    holm_adjusted_p_value: Optional[float] = None
    tests_in_family: int = 1
    conclusion_tier: ConclusionTier = "insufficient_sample_size"
    significance_status: str = "insufficient_sample_size"
    is_statistically_significant: bool = False


class ConditionalAnalysisConfig(BaseModel):
    """Exact configuration governing a reproducible conditional regime-signal analysis."""

    symbols: Optional[List[str]] = None
    windows: List[EventWindow] = Field(default_factory=lambda: ["15m", "1h", "1d", "5d"])
    sentiments: List[SentimentLabel] = Field(default_factory=lambda: ["Bullish", "Bearish", "Neutral"])
    regime_timeframe: str = Field(default="1h")
    min_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    benchmark_methodology: BenchmarkMethodology = "category_benchmark"
    deduplicate_events: bool = True
    dedup_overlap_hours: float = Field(default=24.0, ge=1.0, le=168.0)
    include_inferred_tickers: bool = True
    refresh_market_data: bool = False
    max_regime_lag_hours: float = Field(default=96.0, ge=1.0, le=720.0)
    transition_lookback_hours: float = Field(default=24.0, ge=1.0, le=168.0)
    regime_config: RegimeConfig = Field(default_factory=RegimeConfig)


class ConditionalAnalysisSummary(BaseModel):
    """Persisted top-level metadata & statistical summaries for conditional signal analysis."""

    run_id: str
    status: Literal["pending", "running", "completed", "failed"] = "completed"
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None
    error_message: Optional[str] = None
    config: ConditionalAnalysisConfig

    overall_summary: StatisticalSummary = Field(default_factory=StatisticalSummary)
    window_summaries: Dict[str, StatisticalSummary] = Field(default_factory=dict)
    regime_summaries: List[ConditionalBreakdownRow] = Field(default_factory=list)
    conditional_matrix: List[ConditionalBreakdownRow] = Field(default_factory=list)
    instrument_regime_summaries: List[ConditionalBreakdownRow] = Field(default_factory=list)
    transition_conditioned_summaries: List[ConditionalBreakdownRow] = Field(default_factory=list)
    transition_statistics: Dict[str, Any] = Field(default_factory=dict)
    regime_coverage_summary: Dict[str, Any] = Field(default_factory=dict)
    universe_coverage: Dict[str, Any] = Field(default_factory=dict)
    methodology: Dict[str, Any] = Field(default_factory=dict)
    limitations: List[str] = Field(default_factory=list)
