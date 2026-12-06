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
from src.event_study.statistics import (
    apply_holm_bonferroni_summaries,
    compute_statistical_summary,
)


def _summary_to_breakdown(
    group_key: str,
    group_label: str,
    group_obs: Sequence[EventReturnObservation],
) -> tuple[BreakdownRow, StatisticalSummary]:
    stats = compute_statistical_summary(group_obs, primary_only=True)
    row = BreakdownRow(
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
        cluster_adjusted_p_value=stats.cluster_adjusted_p_value,
        holm_adjusted_p_value=stats.holm_adjusted_p_value,
        conclusion_tier=stats.conclusion_tier,
        significance_status=stats.significance_status,
    )
    return row, stats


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

    pairs = [_summary_to_breakdown(k, label_fn(k) if label_fn else k, buckets[k]) for k in ordered]
    rows = [p[0] for p in pairs]
    summaries = [p[1] for p in pairs]
    apply_holm_bonferroni_summaries(summaries)
    for row, summary in zip(rows, summaries):
        row.holm_adjusted_p_value = summary.holm_adjusted_p_value
        row.conclusion_tier = summary.conclusion_tier
        row.significance_status = summary.significance_status
    return rows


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
        windows_present = [
            w for w in ("5m", "15m", "1h", "1d", "5d") if any(o.event_window == w for o in observations)
        ] + sorted({o.event_window for o in observations if o.event_window not in ("5m", "15m", "1h", "1d", "5d")})

        window_summaries: Dict[str, StatisticalSummary] = {}
        car_series: Dict[str, List[Dict[str, Any]]] = {}
        for w in windows_present:
            w_obs = [o for o in observations if o.event_window == w]
            window_summaries[w] = compute_statistical_summary(w_obs, primary_only=True)
            car_series[w] = build_car_series(observations, w)

        # Apply Holm-Bonferroni correction strictly across independent horizon hypotheses
        if windows_present:
            apply_holm_bonferroni_summaries([window_summaries[w] for w in windows_present])

        # Use a single canonical reference horizon ('1h' if present, else first window)
        # for overall_summary and non-window breakdowns so events are NEVER counted 5x across windows.
        ref_window = "1h" if "1h" in window_summaries else (windows_present[0] if windows_present else None)
        if ref_window is not None:
            overall_summary = window_summaries[ref_window]
            ref_obs = [o for o in observations if o.event_window == ref_window]
        else:
            overall_summary = compute_statistical_summary(observations, primary_only=True)
            ref_obs = list(observations)

        breakdowns = {
            "by_sentiment": _group_breakdown(
                ref_obs,
                lambda o: o.sentiment,
                sort_keys=["Bullish", "Bearish", "Neutral"],
            ),
            "by_confidence_bucket": _group_breakdown(
                ref_obs,
                lambda o: o.confidence_bucket,
                sort_keys=["0.50-0.65", "0.65-0.80", "0.80-0.90", "0.90-1.00", "<0.50"],
            ),
            "by_instrument": _group_breakdown(
                ref_obs,
                lambda o: o.canonical_symbol,
            ),
            "by_event_category": _group_breakdown(
                ref_obs,
                lambda o: o.event_category or "uncategorized",
            ),
            "by_window": _group_breakdown(
                observations,
                lambda o: o.event_window,
                label_fn=lambda k: WINDOW_LABELS.get(k, k),  # type: ignore[arg-type]
                sort_keys=["5m", "15m", "1h", "1d", "5d"],
            ),
            "by_period": _group_breakdown(
                ref_obs,
                lambda o: o.event_timestamp[:7] if o.event_timestamp else "unknown",
            ),
        }

        methodology = {
            "return_formula": "R_asset = (P_exit / P_entry) - 1; R_benchmark = (B_exit / B_entry) - 1; AR = R_asset - R_benchmark; CAR = sum(AR_i)",
            "reference_horizon": ref_window,
            "entry_rule": "First complete market bar opening strictly after UTC news publication (or first session close strictly after publication for daily windows).",
            "benchmark_policy": {
                "EQUITY": "SPY (SPDR S&P 500 ETF proxy; note top-20 mega-caps represent ~45-50% SPY weight; use market_model_ols for beta adjustment)",
                "FOREX": "Zero-Drift Random-Walk Null by default (avoids ~69.5% EUR+GBP mechanical overlap inside ICE DXY; optional usd_index_adjusted via 1/DX-Y.NYB)",
                "METAL": "Zero-Drift Baseline by default (never US equities; optional usd_index_adjusted via 1/DX-Y.NYB)",
            },
            "neutral_handling": "Neutral articles are tracked strictly as a non-directional baseline and excluded from directional accuracy, false-positive rate, and directional t-tests.",
            "deduplication": "Repeated/syndicated headlines per instrument inside the configured overlap window are grouped and only the earliest primary publication enters inference.",
            "multiple_testing_correction": "Holm-Bonferroni step-down correction applied across multi-horizon hypotheses and each stratified breakdown family after symbol-time clustering.",
            "significance_guard": "Requires N >= 10 independent non-overlapping symbol-time clusters AND p_holm < 0.05 before statistically_supported status.",
        }

        limitations = [
            "Simplified single-factor market / random-walk benchmarks do not control for sector rotation, earnings seasonality, or concurrent macro releases.",
            "Top-20 US mega-cap equities account for a large share of SPY market cap weight (~45-50%), creating partial index self-overlap under raw SPY subtraction.",
            "If usd_index_adjusted (1/DX-Y.NYB) is selected for EURUSD or GBPUSD, EUR (~57.6%) and GBP (~11.9%) weights inside DXY introduce mechanical component overlap.",
            "Historical SignalFlow AI news archives span recent collection dates; intraday Yahoo bars are limited to ~60 calendar days and US cash equity sessions (09:30-16:00 ET).",
            "Observed historical abnormal returns reflect post-event statistical association only and never demonstrate trading profitability or causal proof.",
        ]

        return {
            "overall_summary": overall_summary,
            "window_summaries": window_summaries,
            "car_series": car_series,
            "breakdowns": breakdowns,
            "methodology": methodology,
            "limitations": limitations,
        }
