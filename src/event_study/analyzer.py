"""
SignalFlow AI - Signal Effectiveness & Breakdown Analyzer
Produces stratified event-study breakdowns across:
  - Bullish vs Bearish vs Neutral (keeping Neutral strictly non-directional)
  - Confidence buckets (0.50-0.65, 0.65-0.80, 0.80-0.90, 0.90-1.00)
  - Canonical instrument
  - Event category
  - Event window (5m, 15m, 1h, 1d, 5d)
  - Historical weekly/monthly periods
Plus chronological CAR curves and transparent research methodology disclosures.
"""

from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence
from src.event_study.models import (
    BreakdownRow,
    EventReturnObservation,
    StatisticalSummary,
    WINDOW_LABELS,
)
from src.event_study.statistics import compute_statistical_summary


def _summary_to_breakdown(
    group_key: str,
    group_label: str,
    group_obs: Sequence[EventReturnObservation],
) -> BreakdownRow:
    stats = compute_statistical_summary(group_obs, primary_only=True)
    return BreakdownRow(
        group_key=group_key,
        group_label=group_label,
        event_count=stats.independent_events,
        valid_count=stats.valid_observations,
        missing_count=stats.missing_data_count,
        mean_actual_return=stats.mean_actual_return,
        mean_benchmark_return=stats.mean_benchmark_return,
        mean_abnormal_return=stats.mean_abnormal_return,
        median_abnormal_return=stats.median_abnormal_return,
        cumulative_abnormal_return=stats.cumulative_abnormal_return,
        win_rate=stats.positive_ar_rate,
        directional_accuracy=stats.directional_accuracy,
        false_positive_rate=stats.false_positive_rate,
        signal_consistency=stats.signal_consistency,
        p_value_ttest=stats.p_value_ttest,
        significance_status=stats.significance_status,
    )


def _group_breakdown(
    observations: Sequence[EventReturnObservation],
    key_fn: Callable[[EventReturnObservation], str],
    label_fn: Optional[Callable[[str], str]] = None,
    sort_keys: Optional[Sequence[str]] = None,
) -> List[BreakdownRow]:
    buckets: Dict[str, List[EventReturnObservation]] = defaultdict(list)
    for obs in observations:
        if not obs.is_primary_in_group:
            continue
        k = key_fn(obs)
        buckets[k].append(obs)

    if sort_keys:
        ordered = [k for k in sort_keys if k in buckets] + sorted(k for k in buckets if k not in sort_keys)
    else:
        ordered = sorted(buckets.keys())

    return [
        _summary_to_breakdown(k, label_fn(k) if label_fn else k, buckets[k])
        for k in ordered
    ]


def build_car_series(
    observations: Sequence[EventReturnObservation],
    window: str,
) -> List[Dict[str, Any]]:
    """
    Constructs chronological Cumulative Abnormal Return (CAR) curve for one window
    across independent valid events (excluding missing data and duplicates).
    """
    valid = sorted(
        (
            o
            for o in observations
            if o.event_window == window
            and o.is_primary_in_group
            and o.data_status == "valid"
            and o.abnormal_return is not None
            and o.actual_return is not None
        ),
        key=lambda x: (x.event_timestamp, x.signal_id, x.canonical_symbol),
    )
    cum_ar = 0.0
    cum_act = 0.0
    cum_bench = 0.0
    series: List[Dict[str, Any]] = []
    for idx, obs in enumerate(valid, start=1):
        ar = float(obs.abnormal_return or 0.0)
        act = float(obs.actual_return or 0.0)
        b_ret = float(obs.benchmark_return or 0.0)
        cum_ar += ar
        cum_act += act
        cum_bench += b_ret
        series.append(
            {
                "event_index": idx,
                "event_timestamp": obs.event_timestamp,
                "symbol": obs.canonical_symbol,
                "sentiment": obs.sentiment,
                "actual_return_pct": round(act * 100.0, 4),
                "benchmark_return_pct": round(b_ret * 100.0, 4),
                "abnormal_return_pct": round(ar * 100.0, 4),
                "cumulative_abnormal_return_pct": round(cum_ar * 100.0, 4),
                "cumulative_actual_return_pct": round(cum_act * 100.0, 4),
                "cumulative_benchmark_return_pct": round(cum_bench * 100.0, 4),
            }
        )
    return series


class EventStudyAnalyzer:
    """Computes full statistical summaries, breakdowns, and CAR trajectories."""

    @staticmethod
    def analyze(observations: Sequence[EventReturnObservation]) -> Dict[str, Any]:
        overall_summary = compute_statistical_summary(observations, primary_only=True)

        windows_present = sorted({o.event_window for o in observations})
        window_summaries: Dict[str, StatisticalSummary] = {}
        car_series: Dict[str, List[Dict[str, Any]]] = {}
        for w in windows_present:
            w_obs = [o for o in observations if o.event_window == w]
            window_summaries[w] = compute_statistical_summary(w_obs, primary_only=True)
            car_series[w] = build_car_series(observations, w)

        breakdowns = {
            "by_sentiment": _group_breakdown(
                observations,
                lambda o: o.sentiment,
                sort_keys=["Bullish", "Bearish", "Neutral"],
            ),
            "by_confidence_bucket": _group_breakdown(
                observations,
                lambda o: o.confidence_bucket,
                sort_keys=["0.50-0.65", "0.65-0.80", "0.80-0.90", "0.90-1.00", "<0.50"],
            ),
            "by_instrument": _group_breakdown(
                observations,
                lambda o: o.canonical_symbol,
            ),
            "by_event_category": _group_breakdown(
                observations,
                lambda o: o.event_category or "uncategorized",
            ),
            "by_window": _group_breakdown(
                observations,
                lambda o: o.event_window,
                label_fn=lambda k: WINDOW_LABELS.get(k, k),  # type: ignore[arg-type]
                sort_keys=["5m", "15m", "1h", "1d", "5d"],
            ),
            "by_period": _group_breakdown(
                observations,
                lambda o: o.event_timestamp[:7] if o.event_timestamp else "unknown",
            ),
        }

        methodology = {
            "return_formula": "R_asset = (P_exit / P_entry) - 1; R_benchmark = (B_exit / B_entry) - 1; AR = R_asset - R_benchmark; CAR = sum(AR_i)",
            "entry_rule": "First complete market bar opening strictly after UTC news publication (or first session close strictly after publication for daily windows).",
            "benchmark_policy": {
                "EQUITY": "SPY (SPDR S&P 500 ETF proxy)",
                "FOREX": "Inverse Broad USD Index (1 / DX-Y.NYB) or Zero-Drift Baseline",
                "METAL": "Inverse Broad USD Index (1 / DX-Y.NYB) or Zero-Drift Baseline",
            },
            "neutral_handling": "Neutral articles are tracked for volatility/baseline context only and excluded from directional accuracy and false-positive rate.",
            "deduplication": "Repeated/syndicated headlines per instrument inside the configured overlap window are grouped and only the earliest primary publication enters summary statistics.",
            "significance_guard": "Requires N >= 10 independent non-overlapping symbol-time clusters before claiming significance at alpha=0.05.",
        }

        limitations = [
            "Simplified single-factor market / USD-index benchmark models do not control for sector rotation, earnings seasonality, or concurrent macro releases.",
            "On systemic USD macro announcements (FOMC, CPI, NFP), inverse DXY also reacts to the same shock, partially absorbing USD move into R_benchmark.",
            "Historical SignalFlow AI news archives span recent collection dates; intraday Yahoo bars are limited to ~60 calendar days and US cash equity sessions (09:30-16:00 ET).",
            "Observed historical abnormal returns reflect post-event statistical association only and never imply causal proof or future predictive performance.",
        ]

        return {
            "overall_summary": overall_summary,
            "window_summaries": window_summaries,
            "car_series": car_series,
            "breakdowns": breakdowns,
            "methodology": methodology,
            "limitations": limitations,
        }
