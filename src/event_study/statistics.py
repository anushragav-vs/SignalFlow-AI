"""
SignalFlow AI - Event Study Statistical Validation Engine
Computes independent sample counts, central tendencies, dispersion, 95% t-CIs,
t-test / Wilcoxon p-values, and overlapping-window cluster adjustments while
explicitly guarding against small-sample significance claims and causal fallacy.
"""

from datetime import datetime, timezone
import math
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np
from scipy import stats

from src.event_study.models import (
    EventReturnObservation,
    StatisticalSummary,
    WINDOW_TO_CANDLE_SPEC,
)
from src.forex_data.base import TIMEFRAME_MINUTES

MIN_SIGNIFICANCE_N = 10


def _parse_utc_ts(ts_str: Optional[str]) -> Optional[datetime]:
    if not ts_str:
        return None
    clean = ts_str.strip().replace(" ", "T")
    if clean.endswith("Z"):
        clean = clean[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _signed_ar(obs: EventReturnObservation) -> Optional[float]:
    """
    Returns signal-aligned abnormal return for directional evaluation:
      Bullish -> +AR, Bearish -> -AR, Neutral -> None (never directional).
    """
    if obs.abnormal_return is None:
        return None
    if obs.sentiment == "Bullish":
        return float(obs.abnormal_return)
    if obs.sentiment == "Bearish":
        return float(-obs.abnormal_return)
    return None


def _compute_cluster_stats(
    valid_obs: Sequence[EventReturnObservation],
    values: np.ndarray,
) -> Tuple[int, float, Optional[float], Optional[float]]:
    """
    Groups observations that share the same instrument AND overlap in time window
    [entry_timestamp, exit_timestamp] into event-time clusters, returning:
      (num_clusters, effective_sample_size, cluster_t_stat, cluster_p_value).
    """
    n = len(valid_obs)
    if n < 2:
        return n, float(n), None, None

    indexed: List[Tuple[str, datetime, datetime, float]] = []
    for obs, val in zip(valid_obs, values):
        ent = _parse_utc_ts(obs.entry_timestamp or obs.event_timestamp)
        ext = _parse_utc_ts(obs.exit_timestamp)
        if ent is None:
            ent = datetime.now(timezone.utc)
        if ext is None or ext <= ent:
            tf, steps = WINDOW_TO_CANDLE_SPEC.get(obs.event_window, ("15m", 1))
            mins = TIMEFRAME_MINUTES.get(tf, 15) * steps
            from datetime import timedelta
            ext = ent + timedelta(minutes=mins)
        indexed.append((obs.canonical_symbol, ent, ext, float(val)))

    # Sort by symbol, entry_dt
    indexed.sort(key=lambda x: (x[0], x[1]))
    clusters: List[List[float]] = []
    cur_sym: Optional[str] = None
    cur_end: Optional[datetime] = None

    for sym, ent, ext, val in indexed:
        if cur_sym == sym and cur_end is not None and ent <= cur_end:
            clusters[-1].append(val)
            if ext > cur_end:
                cur_end = ext
        else:
            clusters.append([val])
            cur_sym = sym
            cur_end = ext

    c_count = len(clusters)
    if c_count < 2:
        return c_count, float(c_count), None, None

    cluster_means = np.asarray([float(np.mean(c)) for c in clusters], dtype=float)
    std_c = float(np.std(cluster_means, ddof=1))
    if std_c < 1e-12:
        return c_count, float(c_count), None, None

    se_c = std_c / math.sqrt(c_count)
    t_c = float(np.mean(cluster_means)) / se_c
    p_c = float(2.0 * (1.0 - stats.t.cdf(abs(t_c), df=c_count - 1)))
    return c_count, float(c_count), round(t_c, 4), round(p_c, 6)


def compute_statistical_summary(
    observations: Sequence[EventReturnObservation],
    primary_only: bool = True,
    alpha: float = 0.05,
) -> StatisticalSummary:
    """
    Computes statistical effectiveness and validation metrics across observations.
    When primary_only=True, duplicate/clustered articles marked is_primary_in_group=False
    are excluded from inference to prevent sample inflation.
    """
    obs_list = list(observations)
    total_matched = len(obs_list)
    independent_obs = [o for o in obs_list if o.is_primary_in_group] if primary_only else obs_list
    valid_obs = [o for o in independent_obs if o.data_status == "valid" and o.abnormal_return is not None and o.actual_return is not None]
    missing_cnt = len(independent_obs) - len(valid_obs)
    neutral_cnt = sum(1 for o in valid_obs if o.sentiment == "Neutral")

    warnings: List[str] = []
    if missing_cnt > 0:
        warnings.append(
            f"Excluded {missing_cnt} independent event(s) with unavailable or incomplete market/benchmark candles."
        )

    n_valid = len(valid_obs)
    if n_valid == 0:
        warnings.append("No valid post-event return observations available for statistical evaluation.")
        return StatisticalSummary(
            total_matched_events=total_matched,
            independent_events=len(independent_obs),
            valid_observations=0,
            missing_data_count=missing_cnt,
            excluded_neutral_for_direction=neutral_cnt,
            warnings=warnings,
        )

    actual_arr = np.asarray([float(o.actual_return) for o in valid_obs], dtype=float)
    bench_arr = np.asarray([float(o.benchmark_return or 0.0) for o in valid_obs], dtype=float)
    ar_arr = np.asarray([float(o.abnormal_return) for o in valid_obs], dtype=float)

    mean_act = float(np.mean(actual_arr))
    med_act = float(np.median(actual_arr))
    mean_bench = float(np.mean(bench_arr))
    mean_ar = float(np.mean(ar_arr))
    med_ar = float(np.median(ar_arr))
    car = float(np.sum(ar_arr))
    pos_ar_rate = float(np.mean(ar_arr > 0.0))

    std_ar = float(np.std(ar_arr, ddof=1)) if n_valid >= 2 else None

    # Directional evaluation strictly on Bullish / Bearish signals (never Neutral)
    dir_obs = [o for o in valid_obs if o.sentiment in ("Bullish", "Bearish")]
    n_dir = len(dir_obs)
    dir_acc: Optional[float] = None
    raw_dir_acc: Optional[float] = None
    fp_rate: Optional[float] = None
    win_cnt = 0
    loss_cnt = 0
    win_loss_ratio: Optional[float] = None
    consistency: Optional[float] = None
    signed_arr: Optional[np.ndarray] = None

    if n_dir > 0:
        signed_vals = [_signed_ar(o) for o in dir_obs]
        signed_arr = np.asarray([v for v in signed_vals if v is not None], dtype=float)
        win_cnt = sum(1 for o in dir_obs if o.direction_correct is True)
        loss_cnt = sum(1 for o in dir_obs if o.false_positive is True)
        dir_acc = round(win_cnt / n_dir, 4)
        fp_rate = round(loss_cnt / n_dir, 4)
        raw_hits = sum(
            1
            for o in dir_obs
            if o.actual_return is not None
            and ((o.sentiment == "Bullish" and o.actual_return > 0) or (o.sentiment == "Bearish" and o.actual_return < 0))
        )
        raw_dir_acc = round(raw_hits / n_dir, 4)
        win_loss_ratio = round(win_cnt / loss_cnt, 4) if loss_cnt > 0 else (float(win_cnt) if win_cnt > 0 else 0.0)
        if len(signed_arr) >= 2 and float(np.std(signed_arr, ddof=1)) > 1e-12:
            consistency = round(float(np.mean(signed_arr) / np.std(signed_arr, ddof=1)), 4)

    # Inferential statistics strictly on directional signals (Bullish=+AR, Bearish=-AR).
    # Neutral articles are never coerced into directional hypotheses unless the slice is 100% Neutral.
    is_pure_neutral_slice = (n_dir == 0 and neutral_cnt > 0)
    if n_dir > 0 and signed_arr is not None:
        stat_series = signed_arr
        stat_obs = dir_obs
    else:
        stat_series = ar_arr
        stat_obs = valid_obs
    n_stat = len(stat_series)

    ci_lo: Optional[float] = None
    ci_hi: Optional[float] = None
    t_stat: Optional[float] = None
    p_ttest: Optional[float] = None
    p_wilcoxon: Optional[float] = None

    if n_stat >= 2:
        sd = float(np.std(stat_series, ddof=1))
        mu = float(np.mean(stat_series))
        if sd > 1e-12:
            se = sd / math.sqrt(n_stat)
            t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df=n_stat - 1))
            ci_lo = round(mu - t_crit * se, 8)
            ci_hi = round(mu + t_crit * se, 8)
            t_val, p_val = stats.ttest_1samp(stat_series, popmean=0.0)
            if math.isfinite(float(t_val)) and math.isfinite(float(p_val)):
                t_stat = round(float(t_val), 4)
                p_ttest = round(float(p_val), 6)

    if n_stat >= 6 and np.any(np.abs(stat_series) > 1e-12):
        try:
            _, w_p = stats.wilcoxon(stat_series)
            if math.isfinite(float(w_p)):
                p_wilcoxon = round(float(w_p), 6)
        except Exception:
            p_wilcoxon = None

    c_cnt, n_eff, t_clust, p_clust = _compute_cluster_stats(stat_obs, stat_series)
    if c_cnt < n_stat:
        warnings.append(
            f"Detected overlapping event windows ({n_stat} events collapsed into {c_cnt} non-overlapping symbol-time clusters)."
        )

    eff_p = p_clust if p_clust is not None else p_ttest
    if is_pure_neutral_slice:
        sig_status = "non_directional_baseline"
        conclusion_tier = "non_directional_baseline"
        is_sig = False
    elif n_stat < MIN_SIGNIFICANCE_N or n_eff < MIN_SIGNIFICANCE_N:
        sig_status = "insufficient_sample_size"
        conclusion_tier = "insufficient_sample_size"
        is_sig = False
        warnings.append(
            f"Sample size too small (n={n_stat}, effective clusters={int(n_eff)} < {MIN_SIGNIFICANCE_N}): "
            "statistical significance cannot be claimed."
        )
    elif eff_p is not None and eff_p < alpha:
        sig_status = "exploratory_unadjusted_alpha_0.05"
        conclusion_tier = "exploratory_unadjusted_only"
        is_sig = False  # Promoted to True only after Holm-Bonferroni family correction
    else:
        sig_status = "not_statistically_significant"
        conclusion_tier = "not_significant"
        is_sig = False

    warnings.append("Observational event study association does not imply causal proof.")

    return StatisticalSummary(
        total_matched_events=total_matched,
        independent_events=len(independent_obs),
        valid_observations=n_valid,
        missing_data_count=missing_cnt,
        excluded_neutral_for_direction=neutral_cnt,
        mean_actual_return=round(mean_act, 8),
        median_actual_return=round(med_act, 8),
        mean_benchmark_return=round(mean_bench, 8),
        mean_abnormal_return=round(mean_ar, 8),
        median_abnormal_return=round(med_ar, 8),
        std_abnormal_return=round(std_ar, 8) if std_ar is not None else None,
        cumulative_abnormal_return=round(car, 8),
        positive_ar_rate=round(pos_ar_rate, 4),
        directional_accuracy=dir_acc,
        raw_directional_accuracy=raw_dir_acc,
        false_positive_rate=fp_rate,
        win_count=win_cnt,
        loss_count=loss_cnt,
        win_loss_ratio=win_loss_ratio,
        signal_consistency=consistency,
        ci_95_lower=ci_lo,
        ci_95_upper=ci_hi,
        t_statistic=t_stat,
        p_value_ttest=p_ttest,
        p_value_wilcoxon=p_wilcoxon,
        overlapping_cluster_count=c_cnt,
        effective_sample_size=n_eff,
        cluster_adjusted_t_stat=t_clust,
        cluster_adjusted_p_value=p_clust,
        holm_adjusted_p_value=round(eff_p, 6) if eff_p is not None else None,
        tests_in_family=1,
        is_significant_holm=False,
        conclusion_tier=conclusion_tier,
        significance_status=sig_status,
        is_statistically_significant=is_sig,
        warnings=warnings,
    )


def apply_holm_bonferroni_summaries(
    summaries: List[StatisticalSummary],
    alpha: float = 0.05,
) -> None:
    """
    Applies step-down Holm-Bonferroni correction across a family of StatisticalSummary
    hypotheses (e.g., multiple horizons), clearly distinguishing exploratory unadjusted
    results from family-wise statistically supported findings.
    """
    testable = [
        (idx, s)
        for idx, s in enumerate(summaries)
        if s.conclusion_tier not in ("insufficient_sample_size", "non_directional_baseline")
        and (s.cluster_adjusted_p_value is not None or s.p_value_ttest is not None)
    ]
    m = len(testable)
    if m == 0:
        for s in summaries:
            if s.conclusion_tier == "exploratory_unadjusted_only":
                s.conclusion_tier = "insufficient_sample_size"
                s.is_statistically_significant = False
        return

    scored = sorted(
        [
            (idx, float(s.cluster_adjusted_p_value if s.cluster_adjusted_p_value is not None else s.p_value_ttest))
            for idx, s in testable
        ],
        key=lambda item: item[1],
    )

    prev_adj = 0.0
    rejected = True
    for rank_0, (idx, raw_p) in enumerate(scored):
        mult = m - rank_0
        adj_p = min(1.0, max(prev_adj, raw_p * mult))
        prev_adj = adj_p
        s = summaries[idx]
        s.holm_adjusted_p_value = round(adj_p, 6)
        s.tests_in_family = m
        if rejected and adj_p < alpha:
            s.is_significant_holm = True
            s.is_statistically_significant = True
            s.conclusion_tier = "statistically_supported"
            s.significance_status = f"statistically_supported_holm_m{m}"
        else:
            rejected = False
            s.is_significant_holm = False
            s.is_statistically_significant = False
            if raw_p < alpha:
                s.conclusion_tier = "exploratory_unadjusted_only"
                s.significance_status = f"exploratory_failed_holm_m{m}"
                s.warnings.append(
                    f"Unadjusted p={raw_p:.4f} did not survive Holm-Bonferroni correction across {m} hypotheses "
                    f"(p_holm={adj_p:.4f}); classify as exploratory only."
                )
            else:
                s.conclusion_tier = "not_significant"
                s.significance_status = "not_statistically_significant"
