"""
SignalFlow AI - Historical News Event Study Data Contracts
Defines canonical event windows, benchmark methodologies, normalized news events,
post-event return observations, statistical validation summaries, and run configs.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, Field

EventWindow = Literal["5m", "15m", "1h", "1d", "5d"]
SentimentLabel = Literal["Bullish", "Bearish", "Neutral"]
BenchmarkMethodology = Literal["category_benchmark", "market_model_ols", "usd_index_adjusted", "raw_zero_drift"]
ConclusionTier = Literal[
    "statistically_supported",
    "exploratory_unadjusted_only",
    "insufficient_sample_size",
    "not_significant",
    "non_directional_baseline",
]

EVENT_WINDOWS: Tuple[EventWindow, ...] = ("5m", "15m", "1h", "1d", "5d")

WINDOW_LABELS: Dict[EventWindow, str] = {
    "5m": "5 Minutes",
    "15m": "15 Minutes",
    "1h": "1 Hour",
    "1d": "1 Trading Day",
    "5d": "5 Trading Days",
}

# Maps event window -> (OHLCV candle timeframe, forward bar count)
WINDOW_TO_CANDLE_SPEC: Dict[EventWindow, Tuple[str, int]] = {
    "5m": ("5m", 1),
    "15m": ("15m", 1),
    "1h": ("1h", 1),
    "1d": ("1D", 1),
    "5d": ("1D", 5),
}

CONFIDENCE_BUCKETS: Tuple[Tuple[str, float, float], ...] = (
    ("0.50-0.65", 0.50, 0.65),
    ("0.65-0.80", 0.65, 0.80),
    ("0.80-0.90", 0.80, 0.90),
    ("0.90-1.00", 0.90, 1.01),
)


def classify_confidence_bucket(confidence: float) -> str:
    """Assigns calibrated classification confidence cleanly into reporting buckets."""
    val = float(confidence or 0.0)
    if val < 0.50:
        return "<0.50"
    for label, lo, hi in CONFIDENCE_BUCKETS:
        if lo <= val < hi:
            return label
    return "0.90-1.00"


class NormalizedNewsEvent(BaseModel):
    """Canonical historical news event linked strictly to an active universe instrument."""

    signal_id: int
    canonical_symbol: str
    asset_class: str
    headline: str
    sentiment: SentimentLabel
    original_sentiment: str
    corrected_label: Optional[str] = None
    confidence: float
    confidence_bucket: str
    published_timestamp: str
    event_timestamp: str
    timestamp_source: str = Field(
        default="published_utc",
        description="published_rfc2822, published_iso, or ingestion_fallback",
    )
    publisher: str
    data_source: str = "signalflow_sqlite"
    event_group_id: str
    is_primary_in_group: bool = True
    event_category: Optional[str] = None
    article_fingerprint: Optional[str] = None
    symbol_source: str = Field(
        default="persisted_signal",
        description="persisted_signal or ticker_detector_readonly",
    )


class EventReturnObservation(BaseModel):
    """Post-event market return and benchmark-adjusted abnormal return for one window."""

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

    # Entry & exit market prices strictly observed at/after event timestamp
    entry_timestamp: Optional[str] = None
    exit_timestamp: Optional[str] = None
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    session_status: str = "missing_data"
    candle_provider: Optional[str] = None
    retrieved_at: Optional[str] = None

    # Quantitative return decomposition (None when unavailable; never fabricated as 0.0)
    actual_return: Optional[float] = None
    benchmark_symbol: Optional[str] = None
    benchmark_methodology: BenchmarkMethodology = "category_benchmark"
    benchmark_entry_price: Optional[float] = None
    benchmark_exit_price: Optional[float] = None
    benchmark_return: Optional[float] = None
    abnormal_return: Optional[float] = None
    market_model_alpha: Optional[float] = None
    market_model_beta: Optional[float] = None

    # Signal evaluation (strictly None for Neutral or missing observations)
    direction_correct: Optional[bool] = None
    false_positive: Optional[bool] = None
    data_status: str = "valid"
    notes: Optional[str] = None


class StatisticalSummary(BaseModel):
    """Rigorous statistical validation metrics accounting for sample size & clustering."""

    total_matched_events: int = 0
    independent_events: int = 0
    valid_observations: int = 0
    missing_data_count: int = 0
    excluded_neutral_for_direction: int = 0

    mean_actual_return: Optional[float] = None
    median_actual_return: Optional[float] = None
    mean_benchmark_return: Optional[float] = None
    mean_abnormal_return: Optional[float] = None
    median_abnormal_return: Optional[float] = None
    std_abnormal_return: Optional[float] = None
    cumulative_abnormal_return: Optional[float] = None

    positive_ar_rate: Optional[float] = None
    directional_accuracy: Optional[float] = None
    raw_directional_accuracy: Optional[float] = None
    false_positive_rate: Optional[float] = None
    win_count: int = 0
    loss_count: int = 0
    win_loss_ratio: Optional[float] = None
    signal_consistency: Optional[float] = None

    ci_95_lower: Optional[float] = None
    ci_95_upper: Optional[float] = None
    t_statistic: Optional[float] = None
    p_value_ttest: Optional[float] = None
    p_value_wilcoxon: Optional[float] = None
    overlapping_cluster_count: int = 0
    effective_sample_size: float = 0.0
    cluster_adjusted_t_stat: Optional[float] = None
    cluster_adjusted_p_value: Optional[float] = None
    holm_adjusted_p_value: Optional[float] = None
    tests_in_family: int = 1
    is_significant_holm: bool = False
    conclusion_tier: ConclusionTier = "insufficient_sample_size"

    significance_status: str = "insufficient_sample_size"
    is_statistically_significant: bool = False
    warnings: List[str] = Field(default_factory=list)


class BreakdownRow(BaseModel):
    """Segmented signal effectiveness metrics for a slice (sentiment/bucket/symbol/category/window/period)."""

    group_key: str
    group_label: str
    event_count: int = 0
    valid_count: int = 0
    missing_count: int = 0
    mean_actual_return: Optional[float] = None
    mean_benchmark_return: Optional[float] = None
    mean_abnormal_return: Optional[float] = None
    median_abnormal_return: Optional[float] = None
    cumulative_abnormal_return: Optional[float] = None
    win_rate: Optional[float] = None
    directional_accuracy: Optional[float] = None
    false_positive_rate: Optional[float] = None
    signal_consistency: Optional[float] = None
    p_value_ttest: Optional[float] = None
    cluster_adjusted_p_value: Optional[float] = None
    holm_adjusted_p_value: Optional[float] = None
    conclusion_tier: ConclusionTier = "insufficient_sample_size"
    significance_status: str = "insufficient_sample_size"


class EventStudyRunConfig(BaseModel):
    """Exact parameters governing a reproducible event-study execution."""

    symbols: Optional[List[str]] = None
    windows: List[EventWindow] = Field(default_factory=lambda: ["5m", "15m", "1h", "1d", "5d"])
    sentiments: List[SentimentLabel] = Field(default_factory=lambda: ["Bullish", "Bearish", "Neutral"])
    min_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    benchmark_methodology: BenchmarkMethodology = "category_benchmark"
    deduplicate_events: bool = True
    dedup_overlap_hours: float = Field(default=24.0, ge=1.0, le=168.0)
    include_inferred_tickers: bool = True
    refresh_market_data: bool = False


class EventStudyRunSummary(BaseModel):
    """Persisted top-level metadata & summary results of an event-study run."""

    run_id: str
    status: Literal["pending", "running", "completed", "failed"] = "completed"
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None
    error_message: Optional[str] = None
    config: EventStudyRunConfig
    methodology: Dict[str, Any] = Field(default_factory=dict)
    limitations: List[str] = Field(default_factory=list)
    overall_summary: StatisticalSummary = Field(default_factory=StatisticalSummary)
    window_summaries: Dict[str, StatisticalSummary] = Field(default_factory=dict)
    car_series: Dict[str, List[Dict[str, Any]]] = Field(default_factory=dict)
    breakdowns: Dict[str, List[BreakdownRow]] = Field(default_factory=dict)
    universe_coverage: Dict[str, Any] = Field(default_factory=dict)
