"""
SignalFlow AI - Historical News Event Study & Signal Effectiveness Engine
"""

from src.event_study.analyzer import EventStudyAnalyzer, build_car_series
from src.event_study.benchmark import BENCHMARK_SPEC_BY_ASSET_CLASS, BenchmarkBar, EventStudyBenchmarkProvider
from src.event_study.event_builder import EventStudyBuilder, parse_publication_timestamp
from src.event_study.models import (
    CONFIDENCE_BUCKETS,
    EVENT_WINDOWS,
    WINDOW_LABELS,
    WINDOW_TO_CANDLE_SPEC,
    BenchmarkMethodology,
    BreakdownRow,
    ConclusionTier,
    EventReturnObservation,
    EventStudyRunConfig,
    EventStudyRunSummary,
    EventWindow,
    NormalizedNewsEvent,
    SentimentLabel,
    StatisticalSummary,
    classify_confidence_bucket,
)
from src.event_study.repository import EventStudyRepository
from src.event_study.returns_calculator import EventReturnsCalculator
from src.event_study.service import EventStudyService
from src.event_study.statistics import (
    MIN_SIGNIFICANCE_N,
    apply_holm_bonferroni_summaries,
    compute_statistical_summary,
)

__all__ = [
    "BENCHMARK_SPEC_BY_ASSET_CLASS",
    "CONFIDENCE_BUCKETS",
    "EVENT_WINDOWS",
    "MIN_SIGNIFICANCE_N",
    "WINDOW_LABELS",
    "WINDOW_TO_CANDLE_SPEC",
    "BenchmarkBar",
    "BenchmarkMethodology",
    "BreakdownRow",
    "ConclusionTier",
    "EventReturnObservation",
    "EventReturnsCalculator",
    "EventStudyAnalyzer",
    "EventStudyBenchmarkProvider",
    "EventStudyBuilder",
    "EventStudyRepository",
    "EventStudyRunConfig",
    "EventStudyRunSummary",
    "EventStudyService",
    "EventWindow",
    "NormalizedNewsEvent",
    "SentimentLabel",
    "StatisticalSummary",
    "apply_holm_bonferroni_summaries",
    "build_car_series",
    "classify_confidence_bucket",
    "compute_statistical_summary",
    "parse_publication_timestamp",
]
