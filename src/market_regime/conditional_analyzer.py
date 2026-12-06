"""
SignalFlow AI - Conditional Event Study & Regime Stratification Engine
Associates deduplicated historical news events strictly with pre-event market
regimes (bar_close_dt <= event_dt), computes causal post-event abnormal returns
via EventReturnsCalculator, and evaluates statistical significance per horizon
and regime x sentiment slice with symbol-time clustering & Holm-Bonferroni control.
"""

from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.event_study.models import (
    EventReturnObservation,
    EVENT_WINDOWS,
    NormalizedNewsEvent,
    StatisticalSummary,
)
from src.event_study.statistics import (
    apply_holm_bonferroni_summaries,
    compute_statistical_summary,
)
from src.market_regime.features import parse_utc_timestamp
from src.market_regime.models import (
    ConditionalBreakdownRow,
    ConditionalEventObservation,
    REGIME_CATEGORIES,
    REGIME_LABELS,
    RegimeBarObservation,
)


def associate_event_to_pre_event_regime(
    event_dt: datetime,
    regime_bars: Sequence[RegimeBarObservation],
    regime_close_dts: Sequence[datetime],
    max_lag_hours: float = 96.0,
    transition_lookback_hours: float = 24.0,
) -> Dict[str, Any]:
    """
    Finds the latest completed RegimeBarObservation strictly before or at event_dt
    (bar_close_dt <= event_dt), guaranteeing zero future candle leakage.
    """
    if not regime_bars or not regime_close_dts:
        return {
            "pre_event_regime": "UNAVAILABLE",
            "previous_regime": None,
            "regime_transition_recent": False,
            "regime_status": "insufficient_regime_history",
        }

    # bisect_right returns first index where close_dt > event_dt -> idx - 1 has close_dt <= event_dt
    idx = bisect_right(regime_close_dts, event_dt) - 1
    if idx < 0:
        return {
            "pre_event_regime": "UNAVAILABLE",
            "previous_regime": None,
            "regime_transition_recent": False,
            "regime_status": "event_before_regime_warmup",
        }

    bar = regime_bars[idx]
    bar_close_dt = regime_close_dts[idx]
    lag_minutes = round((event_dt - bar_close_dt).total_seconds() / 60.0, 2)
    lag_hours = lag_minutes / 60.0
    if lag_hours > max_lag_hours:
        return {
            "pre_event_regime": "UNAVAILABLE",
            "previous_regime": None,
            "regime_transition_recent": False,
            "regime_bar_timestamp": bar.timestamp,
            "regime_bar_close_timestamp": bar.bar_close_timestamp,
            "regime_lag_minutes": lag_minutes,
            "regime_status": "stale_regime_history",
        }

    # Check strictly preceding regime transitions before idx within lookback window
    prev_regime: Optional[str] = None
    recent_transition = False
    for j in range(idx - 1, -1, -1):
        prior_bar = regime_bars[j]
        if prior_bar.regime != bar.regime:
            prev_regime = prior_bar.regime
            # Transition occurred at the bar right after j (index j + 1)
            trans_dt = regime_close_dts[j + 1]
            trans_age_hours = (event_dt - trans_dt).total_seconds() / 3600.0
            recent_transition = 0.0 <= trans_age_hours <= transition_lookback_hours
            break

    feat = bar.features
    return {
        "pre_event_regime": bar.regime,
        "previous_regime": prev_regime,
        "regime_transition_recent": recent_transition,
        "regime_bar_timestamp": bar.timestamp,
        "regime_bar_close_timestamp": bar.bar_close_timestamp,
        "regime_lag_minutes": lag_minutes,
        "regime_adx": feat.adx,
        "regime_atr_norm": feat.atr_norm,
        "regime_realized_vol": feat.realized_vol,
        "regime_ma_slope_norm": feat.ma_slope_norm,
        "regime_efficiency_ratio": feat.efficiency_ratio,
        "regime_vol_percentile": feat.vol_percentile,
        "regime_status": "valid",
    }


def merge_event_return_and_regime(
    event: NormalizedNewsEvent,
    return_obs: EventReturnObservation,
    regime_context: Dict[str, Any],
    regime_timeframe: str,
) -> ConditionalEventObservation:
    """Combines a causal EventReturnObservation with strictly pre-event regime context."""
    return ConditionalEventObservation(
        event_key=f"{return_obs.event_key}:{regime_timeframe}",
        signal_id=event.signal_id,
        canonical_symbol=event.canonical_symbol,
        asset_class=event.asset_class,
        headline=event.headline,
        sentiment=event.sentiment,
        confidence=event.confidence,
        confidence_bucket=event.confidence_bucket,
        publisher=event.publisher,
        event_category=event.event_category,
        event_group_id=event.event_group_id,
        is_primary_in_group=event.is_primary_in_group,
        published_timestamp=event.published_timestamp,
        event_timestamp=event.event_timestamp,
        timestamp_source=event.timestamp_source,
        event_window=return_obs.event_window,
        candle_timeframe=return_obs.candle_timeframe,
        pre_event_regime=regime_context.get("pre_event_regime", "UNAVAILABLE"),
        previous_regime=regime_context.get("previous_regime"),
        regime_transition_recent=bool(regime_context.get("regime_transition_recent", False)),
        regime_timeframe=regime_timeframe,
        regime_bar_timestamp=regime_context.get("regime_bar_timestamp"),
        regime_bar_close_timestamp=regime_context.get("regime_bar_close_timestamp"),
        regime_lag_minutes=regime_context.get("regime_lag_minutes"),
        regime_adx=regime_context.get("regime_adx"),
        regime_atr_norm=regime_context.get("regime_atr_norm"),
        regime_realized_vol=regime_context.get("regime_realized_vol"),
        regime_ma_slope_norm=regime_context.get("regime_ma_slope_norm"),
        regime_efficiency_ratio=regime_context.get("regime_efficiency_ratio"),
        regime_vol_percentile=regime_context.get("regime_vol_percentile"),
        regime_status=regime_context.get("regime_status", "insufficient_regime_history"),
        entry_timestamp=return_obs.entry_timestamp,
        exit_timestamp=return_obs.exit_timestamp,
        entry_price=return_obs.entry_price,
        exit_price=return_obs.exit_price,
        session_status=return_obs.session_status,
        actual_return=return_obs.actual_return,
        benchmark_symbol=return_obs.benchmark_symbol,
        benchmark_methodology=return_obs.benchmark_methodology,
        benchmark_return=return_obs.benchmark_return,
        abnormal_return=return_obs.abnormal_return,
        direction_correct=return_obs.direction_correct,
        false_positive=return_obs.false_positive,
        data_status=return_obs.data_status,
        notes=return_obs.notes,
    )


def _to_event_return_observation(c_obs: ConditionalEventObservation) -> EventReturnObservation:
    return EventReturnObservation(
        event_key=c_obs.event_key,
        signal_id=c_obs.signal_id,
        canonical_symbol=c_obs.canonical_symbol,
        asset_class=c_obs.asset_class,
        headline=c_obs.headline,
        sentiment=c_obs.sentiment,
        confidence=c_obs.confidence,
        confidence_bucket=c_obs.confidence_bucket,
        publisher=c_obs.publisher,
        event_category=c_obs.event_category,
        event_group_id=c_obs.event_group_id,
        is_primary_in_group=c_obs.is_primary_in_group,
        published_timestamp=c_obs.published_timestamp,
        event_timestamp=c_obs.event_timestamp,
        timestamp_source=c_obs.timestamp_source,
        event_window=c_obs.event_window,
        candle_timeframe=c_obs.candle_timeframe,
        entry_timestamp=c_obs.entry_timestamp,
        exit_timestamp=c_obs.exit_timestamp,
        entry_price=c_obs.entry_price,
        exit_price=c_obs.exit_price,
        session_status=c_obs.session_status,
        actual_return=c_obs.actual_return,
        benchmark_symbol=c_obs.benchmark_symbol,
        benchmark_methodology=c_obs.benchmark_methodology,
        benchmark_return=c_obs.benchmark_return,
        abnormal_return=c_obs.abnormal_return,
        direction_correct=c_obs.direction_correct,
        false_positive=c_obs.false_positive,
        data_status=c_obs.data_status,
        notes=c_obs.notes,
    )


def _compute_conditional_slice(
    observations: Sequence[ConditionalEventObservation],
    slice_key: str,
    slice_label: str,
    regime: str,
    sentiment: Optional[str] = None,
) -> Tuple[ConditionalBreakdownRow, StatisticalSummary]:
    ret_obs = [_to_event_return_observation(o) for o in observations]
    stats = compute_statistical_summary(ret_obs, primary_only=True)
    row = ConditionalBreakdownRow(
        slice_key=slice_key,
        slice_label=slice_label,
        regime=regime,
        sentiment=sentiment,
        event_count=stats.total_matched_events,
        independent_events=stats.independent_events,
        valid_observations=stats.valid_observations,
        missing_data_count=stats.missing_data_count,
        overlapping_cluster_count=stats.overlapping_cluster_count,
        effective_sample_size=stats.effective_sample_size,
        mean_actual_return=stats.mean_actual_return,
        mean_benchmark_return=stats.mean_benchmark_return,
        mean_abnormal_return=stats.mean_abnormal_return,
        median_abnormal_return=stats.median_abnormal_return,
        cumulative_abnormal_return=stats.cumulative_abnormal_return,
        win_rate=stats.positive_ar_rate,
        directional_accuracy=stats.directional_accuracy,
        false_positive_rate=stats.false_positive_rate,
        signal_consistency=stats.signal_consistency,
        ci_95_lower=stats.ci_95_lower,
        ci_95_upper=stats.ci_95_upper,
        p_value_ttest=stats.p_value_ttest,
        cluster_adjusted_p_value=stats.cluster_adjusted_p_value,
        holm_adjusted_p_value=stats.holm_adjusted_p_value,
        tests_in_family=stats.tests_in_family,
        conclusion_tier=stats.conclusion_tier,
        significance_status=stats.significance_status,
        is_statistically_significant=stats.is_statistically_significant,
    )
    return row, stats


def _group_conditional_family(
    observations: Sequence[ConditionalEventObservation],
    key_fn: Callable[[ConditionalEventObservation], Tuple[str, str, str, Optional[str]]],
    ordered_keys: Optional[Sequence[str]] = None,
) -> List[ConditionalBreakdownRow]:
    buckets: Dict[str, List[ConditionalEventObservation]] = defaultdict(list)
    meta: Dict[str, Tuple[str, str, Optional[str]]] = {}
    for obs in observations:
        if not obs.is_primary_in_group:
            continue
        k, label, reg, sent = key_fn(obs)
        buckets[k].append(obs)
        meta[k] = (label, reg, sent)

    if ordered_keys:
        keys = [k for k in ordered_keys if k in buckets] + sorted(k for k in buckets if k not in ordered_keys)
    else:
        keys = sorted(buckets.keys())

    pairs = [
        _compute_conditional_slice(
            buckets[k],
            slice_key=k,
            slice_label=meta[k][0],
            regime=meta[k][1],
            sentiment=meta[k][2],
        )
        for k in keys
    ]
    rows = [p[0] for p in pairs]
    summaries = [p[1] for p in pairs]
    apply_holm_bonferroni_summaries(summaries)
    for row, s in zip(rows, summaries):
        row.holm_adjusted_p_value = s.holm_adjusted_p_value
        row.tests_in_family = s.tests_in_family
        row.conclusion_tier = s.conclusion_tier
        row.significance_status = s.significance_status
        row.is_statistically_significant = s.is_statistically_significant
    return rows


class ConditionalRegimeAnalyzer:
    """Evaluates conditional signal effectiveness across pre-event market regimes."""

    @staticmethod
    def analyze(observations: Sequence[ConditionalEventObservation]) -> Dict[str, Any]:
        windows_present = [
            w for w in EVENT_WINDOWS if any(o.event_window == w for o in observations)
        ]

        window_summaries: Dict[str, StatisticalSummary] = {}
        for w in windows_present:
            w_obs = [_to_event_return_observation(o) for o in observations if o.event_window == w]
            window_summaries[w] = compute_statistical_summary(w_obs, primary_only=True)
        if windows_present:
            apply_holm_bonferroni_summaries([window_summaries[w] for w in windows_present])

        # Enforce strict single-horizon inference for regime comparisons (never mix horizons)
        ref_window = "1h" if "1h" in window_summaries else (windows_present[0] if windows_present else None)
        if ref_window is not None:
            overall_summary = window_summaries[ref_window]
            ref_obs = [o for o in observations if o.event_window == ref_window]
        else:
            overall_summary = compute_statistical_summary(
                [_to_event_return_observation(o) for o in observations],
                primary_only=True,
            )
            ref_obs = list(observations)

        # Only include events with a known pre-event regime for regime-stratified comparisons
        regime_valid_obs = [o for o in ref_obs if o.pre_event_regime in REGIME_CATEGORIES]
        unassigned_cnt = sum(1 for o in ref_obs if o.is_primary_in_group and o.pre_event_regime not in REGIME_CATEGORIES)

        regime_summaries = _group_conditional_family(
            regime_valid_obs,
            lambda o: (
                o.pre_event_regime,
                REGIME_LABELS.get(o.pre_event_regime, o.pre_event_regime),  # type: ignore[arg-type]
                o.pre_event_regime,
                None,
            ),
            ordered_keys=list(REGIME_CATEGORIES),
        )

        matrix_order = [
            f"{reg}|{sent}"
            for reg in REGIME_CATEGORIES
            for sent in ("Bullish", "Bearish", "Neutral")
        ]
        conditional_matrix = _group_conditional_family(
            regime_valid_obs,
            lambda o: (
                f"{o.pre_event_regime}|{o.sentiment}",
                f"{REGIME_LABELS.get(o.pre_event_regime, o.pre_event_regime)} • {o.sentiment}",  # type: ignore[arg-type]
                o.pre_event_regime,
                o.sentiment,
            ),
            ordered_keys=matrix_order,
        )

        instrument_regime_summaries = _group_conditional_family(
            regime_valid_obs,
            lambda o: (
                f"{o.canonical_symbol}|{o.pre_event_regime}",
                f"{o.canonical_symbol} • {REGIME_LABELS.get(o.pre_event_regime, o.pre_event_regime)}",  # type: ignore[arg-type]
                o.pre_event_regime,
                None,
            ),
        )

        transition_conditioned_summaries = _group_conditional_family(
            regime_valid_obs,
            lambda o: (
                "recent_transition" if o.regime_transition_recent else "stable_regime",
                "Post-Transition Regime (<=24h)" if o.regime_transition_recent else "Established Regime (>24h)",
                "TRANSITION" if o.regime_transition_recent else "STABLE",
                None,
            ),
            ordered_keys=["recent_transition", "stable_regime"],
        )

        primary_ref = [o for o in ref_obs if o.is_primary_in_group]
        regime_counts = {reg: sum(1 for o in primary_ref if o.pre_event_regime == reg) for reg in REGIME_CATEGORIES}
        transition_pair_counts: Dict[str, int] = defaultdict(int)
        for o in primary_ref:
            if o.regime_transition_recent and o.previous_regime and o.pre_event_regime in REGIME_CATEGORIES:
                transition_pair_counts[f"{o.previous_regime}->{o.pre_event_regime}"] += 1

        transition_statistics = {
            "reference_window": ref_window,
            "total_primary_events": len(primary_ref),
            "regime_assigned_events": sum(regime_counts.values()),
            "unassigned_regime_events": unassigned_cnt,
            "recent_transition_events": sum(1 for o in primary_ref if o.regime_transition_recent),
            "stable_regime_events": sum(
                1 for o in primary_ref if o.pre_event_regime in REGIME_CATEGORIES and not o.regime_transition_recent
            ),
            "events_by_regime": regime_counts,
            "recent_transition_paths": dict(sorted(transition_pair_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        }

        methodology = {
            "causality_rule": "Pre-event regime at event time T is strictly sampled from the latest completed OHLCV candle whose close timestamp <= T.",
            "regime_precedence": "1. HIGH_VOLATILITY -> 2. TRENDING -> 3. LOW_VOLATILITY -> 4. RANGING (mutually exclusive).",
            "horizon_isolation": f"Cross-regime and sentiment comparisons evaluate a single canonical horizon ({ref_window}) so multi-horizon observations never inflate sample size.",
            "neutral_handling": "Neutral articles are tracked as a separate non-directional baseline and excluded from directional accuracy and directional tests.",
            "deduplication_and_clustering": "Duplicate/syndicated reports share an event_group_id (only primary enters inference) and overlapping same-symbol windows are clustered.",
            "multiple_testing": "Holm-Bonferroni step-down correction applied within each breakdown family; N >= 10 independent non-overlapping clusters required for statistical claims.",
        }

        limitations = [
            "Pre-event regime assignment uses the selected regime candle timeframe (default 1h) up to bar_close <= event_timestamp; gaps or stale bars produce UNAVAILABLE rather than fabricated regimes.",
            "Sub-stratifying events across 4 regimes x 3 sentiments substantially reduces per-cell sample size; small cells are flagged as insufficient_sample_size.",
            "Intraday Yahoo candle lookback (~60 days) limits long-horizon historical regime sample depth compared to multi-year daily archives.",
            "Conditional abnormal returns reflect historical statistical associations under past regimes and do not imply trading profitability or live strategy signals.",
        ]

        return {
            "overall_summary": overall_summary,
            "window_summaries": window_summaries,
            "regime_summaries": regime_summaries,
            "conditional_matrix": conditional_matrix,
            "instrument_regime_summaries": instrument_regime_summaries,
            "transition_conditioned_summaries": transition_conditioned_summaries,
            "transition_statistics": transition_statistics,
            "methodology": methodology,
            "limitations": limitations,
        }
