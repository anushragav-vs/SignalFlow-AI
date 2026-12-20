"""
SignalFlow AI - Aggregate Strategy Performance Attribution & Segment Breakdown Engine
Reconciles overall backtest net profit with exact trade-level gross/cost components,
stratifies across regimes, directions, exit reasons, holding buckets, and asset-appropriate
trading sessions, and runs bootstrap CIs + step-down Holm-Bonferroni correction.
"""

from collections import Counter
from datetime import timezone
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import numpy as np
from scipy import stats

from src.backtesting.explainability.models import (
    ConclusionTier,
    EntryExitQualitySummary,
    PnLAttributionSummary,
    SegmentAttributionRow,
    TradeExplanation,
    WinLossComparison,
)
from src.backtesting.models import BacktestRunSummary
from src.market_regime.features import parse_utc_timestamp
from src.market_regime.models import REGIME_CATEGORIES, REGIME_LABELS


MIN_SEGMENT_SAMPLE = 10
MIN_BOOTSTRAP_SAMPLE = 5
_NY_TZ = ZoneInfo("America/New_York")


def _safe_mean(vals: Sequence[float]) -> Optional[float]:
    return round(float(np.mean(vals)), 4) if vals else None


def _safe_median(vals: Sequence[float]) -> Optional[float]:
    return round(float(np.median(vals)), 4) if vals else None


def _bootstrap_ci_95(vals: Sequence[float], seed: int = 42, n_boot: int = 1000) -> Tuple[Optional[float], Optional[float]]:
    if len(vals) < MIN_BOOTSTRAP_SAMPLE:
        return None, None
    arr = np.asarray(vals, dtype=float)
    if float(np.std(arr)) <= 1e-12:
        m = round(float(np.mean(arr)), 4)
        return m, m
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(arr), size=(n_boot, len(arr)))
    means = np.mean(arr[idx], axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return round(float(lo), 4), round(float(hi), 4)


def _one_sample_p_value(vals: Sequence[float]) -> Optional[float]:
    if len(vals) < MIN_BOOTSTRAP_SAMPLE:
        return None
    arr = np.asarray(vals, dtype=float)
    std = float(np.std(arr, ddof=1))
    if std <= 1e-12:
        return None
    _t, p = stats.ttest_1samp(arr, popmean=0.0)
    if not math.isfinite(float(p)):
        return None
    return float(p)


def apply_holm_bonferroni_segments(rows: List[SegmentAttributionRow], alpha: float = 0.05) -> None:
    """
    Applies step-down Holm-Bonferroni correction across testable segments (n >= MIN_SEGMENT_SAMPLE).
    Segments below MIN_SEGMENT_SAMPLE remain strictly labeled insufficient_sample_size.
    """
    testable = [
        (i, r.raw_p_value)
        for i, r in enumerate(rows)
        if r.sample_sufficient and r.raw_p_value is not None
    ]
    m = len(testable)
    for r in rows:
        if not r.sample_sufficient:
            r.conclusion_tier = "insufficient_sample_size"
            r.holm_adjusted_p_value = None
        else:
            r.conclusion_tier = "not_significant"

    if m == 0:
        return

    scored = sorted(testable, key=lambda item: float(item[1]))
    prev_adj = 0.0
    rejected = True
    for rank_0, (idx, raw_p) in enumerate(scored):
        mult = m - rank_0
        adj_p = min(1.0, max(prev_adj, float(raw_p) * mult))
        prev_adj = adj_p
        r = rows[idx]
        r.holm_adjusted_p_value = round(adj_p, 6)
        if rejected and adj_p < alpha:
            r.conclusion_tier = "statistically_supported"
        else:
            rejected = False
            if float(raw_p) < alpha:
                r.conclusion_tier = "exploratory_unadjusted_only"
            else:
                r.conclusion_tier = "not_significant"


def compute_pnl_attribution(
    run: BacktestRunSummary,
    explanations: Sequence[TradeExplanation],
) -> PnLAttributionSummary:
    """Computes aggregate PnL & cost decomposition reconciling exactly to run.overall_metrics.net_profit."""
    gross_all = [e.attribution.gross_pnl for e in explanations]
    gross_pos_all = round(sum(max(0.0, g) for g in gross_all), 2)
    gross_neg_all = round(sum(min(0.0, g) for g in gross_all), 2)

    gross_wins = round(sum(e.attribution.gross_pnl for e in explanations if e.outcome == "WIN"), 2)
    gross_losses = round(sum(e.attribution.gross_pnl for e in explanations if e.outcome == "LOSS"), 2)
    gross_total = round(sum(gross_all), 2)

    spread = round(sum(e.attribution.spread_cost for e in explanations), 2)
    slip = round(sum(e.attribution.slippage_cost for e in explanations), 2)
    comm = round(sum(e.attribution.commission_cost for e in explanations), 2)
    swap = round(sum(e.attribution.swap_cost for e in explanations), 2)
    other = round(sum(e.attribution.other_costs for e in explanations), 2)
    total_costs = round(sum(e.attribution.total_cost for e in explanations), 2)

    sum_net = round(sum(e.attribution.net_pnl for e in explanations), 2)
    reported_net = round(float(run.overall_metrics.net_profit), 2)
    residual = round(reported_net - sum_net, 2)
    gross_minus_cost_residual = round(sum_net - round(gross_total - total_costs, 2), 2)
    combined_res = round(reported_net - round(gross_total - total_costs, 2), 2)

    max_tol = max(0.05, len(explanations) * 0.03)
    reconciled = abs(residual) <= max_tol and abs(gross_minus_cost_residual) <= max_tol

    init_cap = float(run.config.execution.initial_capital) if run.config.execution else 10000.0
    cost_drag = round((total_costs / init_cap) * 100.0, 2) if init_cap > 0 else 0.0
    abs_gross_mag = sum(abs(g) for g in gross_all)
    cost_share_gross = round((total_costs / abs_gross_mag) * 100.0, 2) if abs_gross_mag > 1e-6 else None

    flipped_cnt = sum(1 for e in explanations if e.attribution.flipped_positive_to_negative_by_costs)

    cum_net = 0.0
    cum_gross = 0.0
    cum_cost = 0.0
    cum_series: List[Dict[str, Any]] = []
    for e in explanations:
        cum_net = round(cum_net + e.attribution.net_pnl, 2)
        cum_gross = round(cum_gross + e.attribution.gross_pnl, 2)
        cum_cost = round(cum_cost + e.attribution.total_cost, 2)
        cum_series.append(
            {
                "trade_id": e.trade_id,
                "exit_timestamp": e.exit_analysis.exit_timestamp,
                "net_pnl": e.attribution.net_pnl,
                "gross_pnl": e.attribution.gross_pnl,
                "total_cost": e.attribution.total_cost,
                "cumulative_net_pnl": cum_net,
                "cumulative_gross_pnl": cum_gross,
                "cumulative_cost": cum_cost,
                "outcome": e.outcome,
            }
        )

    return PnLAttributionSummary(
        gross_profit_all_trades=gross_pos_all,
        gross_loss_all_trades=gross_neg_all,
        gross_profit_winning_trades=gross_wins,
        gross_loss_losing_trades=gross_losses,
        gross_total_pnl=gross_total,
        total_spread_cost=spread,
        total_slippage_cost=slip,
        total_commission_cost=comm,
        total_swap_cost=swap,
        total_other_costs=other,
        total_costs=total_costs,
        sum_trade_net_pnl=sum_net,
        reported_net_profit=reported_net,
        reconciliation_residual=combined_res,
        reconciled_exactly=reconciled,
        cost_drag_pct_of_capital=cost_drag,
        cost_share_of_abs_gross_pct=cost_share_gross,
        gross_positive_net_negative_count=flipped_cnt,
        cumulative_trade_contributions=cum_series,
    )


def compute_win_loss_comparison(
    explanations: Sequence[TradeExplanation],
    pnl_attr: PnLAttributionSummary,
) -> WinLossComparison:
    total = len(explanations)
    wins = [e for e in explanations if e.outcome == "WIN"]
    losses = [e for e in explanations if e.outcome == "LOSS"]
    breakevens = [e for e in explanations if e.outcome == "BREAKEVEN"]

    win_pnls = [e.attribution.net_pnl for e in wins]
    loss_pnls = [e.attribution.net_pnl for e in losses]
    all_pnls = [e.attribution.net_pnl for e in explanations]

    win_rate = round((len(wins) / total) * 100.0, 2) if total > 0 else None
    avg_win = round(float(np.mean(win_pnls)), 2) if win_pnls else None
    avg_loss = round(float(np.mean(loss_pnls)), 2) if loss_pnls else None
    med_win = round(float(np.median(win_pnls)), 2) if win_pnls else None
    med_loss = round(float(np.median(loss_pnls)), 2) if loss_pnls else None
    max_win = round(max(win_pnls), 2) if win_pnls else None
    max_loss = round(min(loss_pnls), 2) if loss_pnls else None

    payoff_ratio = (
        round(avg_win / abs(avg_loss), 3)
        if (avg_win is not None and avg_loss is not None and abs(avg_loss) > 1e-9)
        else None
    )
    expectancy = round(float(np.mean(all_pnls)), 2) if all_pnls else None

    sum_wins = sum(win_pnls)
    sum_losses_abs = abs(sum(loss_pnls))
    pf = round(sum_wins / sum_losses_abs, 3) if sum_losses_abs > 1e-9 and total > 0 else None

    max_cw = 0
    max_cl = 0
    cur_cw = 0
    cur_cl = 0
    for e in explanations:
        if e.outcome == "WIN":
            cur_cw += 1
            cur_cl = 0
            max_cw = max(max_cw, cur_cw)
        elif e.outcome == "LOSS":
            cur_cl += 1
            cur_cw = 0
            max_cl = max(max_cl, cur_cl)
        else:
            cur_cw = 0
            cur_cl = 0

    primary_drivers: List[str] = []
    if total > 0 and pnl_attr.reported_net_profit <= 0:
        if win_rate is not None and win_rate < 40.0:
            primary_drivers.append(f"Low win rate ({win_rate:.1f}% across {total} trades)")
        if payoff_ratio is not None and payoff_ratio < 1.0:
            primary_drivers.append(
                f"Unfavorable reward-to-risk ratio ({payoff_ratio:.2f}:1; avg win ${avg_win or 0:.2f} vs avg loss ${abs(avg_loss or 0):.2f})"
            )
        if max_loss is not None and sum_losses_abs > 0 and abs(max_loss) >= 0.35 * sum_losses_abs and len(losses) >= 3:
            primary_drivers.append(f"Tail loss concentration (worst trade {max_loss:+.2f} accounts for >=35% of total losses)")
        if pnl_attr.total_costs > 0 and (
            pnl_attr.gross_total_pnl > 0 or (pnl_attr.cost_share_of_abs_gross_pct or 0.0) >= 30.0
        ):
            primary_drivers.append(
                f"Excessive transaction cost drag (${pnl_attr.total_costs:.2f}; flipped {pnl_attr.gross_positive_net_negative_count} trade(s) negative)"
            )
        if not primary_drivers:
            primary_drivers.append("Negative expectancy combination across win frequency and payoff distribution")

    def _dom_counter(items: Sequence[Optional[str]]) -> Optional[str]:
        clean_items = [x for x in items if x]
        if not clean_items:
            return None
        return Counter(clean_items).most_common(1)[0][0]

    return WinLossComparison(
        total_trades=total,
        winning_trades=len(wins),
        losing_trades=len(losses),
        breakeven_trades=len(breakevens),
        win_rate_pct=win_rate,
        avg_win_pnl=avg_win,
        avg_loss_pnl=avg_loss,
        median_win_pnl=med_win,
        median_loss_pnl=med_loss,
        largest_win_pnl=max_win,
        largest_loss_pnl=max_loss,
        avg_win_loss_ratio=payoff_ratio,
        expectancy_per_trade=expectancy,
        profit_factor=pf,
        max_consecutive_wins=max_cw,
        max_consecutive_losses=max_cl,
        primary_loss_drivers=primary_drivers,
        winning_avg_holding_bars=_safe_mean([float(e.holding_bars) for e in wins]),
        losing_avg_holding_bars=_safe_mean([float(e.holding_bars) for e in losses]),
        winning_avg_atr_norm=_safe_mean([e.entry_evidence.atr_norm for e in wins if e.entry_evidence.atr_norm is not None]),
        losing_avg_atr_norm=_safe_mean([e.entry_evidence.atr_norm for e in losses if e.entry_evidence.atr_norm is not None]),
        winning_avg_adx=_safe_mean([e.entry_evidence.adx for e in wins if e.entry_evidence.adx is not None]),
        losing_avg_adx=_safe_mean([e.entry_evidence.adx for e in losses if e.entry_evidence.adx is not None]),
        winning_avg_mfe_pct=_safe_mean([e.movement.mfe_pct for e in wins if e.movement.mfe_pct is not None]),
        losing_avg_mfe_pct=_safe_mean([e.movement.mfe_pct for e in losses if e.movement.mfe_pct is not None]),
        winning_avg_mae_pct=_safe_mean([e.movement.mae_pct for e in wins if e.movement.mae_pct is not None]),
        losing_avg_mae_pct=_safe_mean([e.movement.mae_pct for e in losses if e.movement.mae_pct is not None]),
        winning_avg_cost=_safe_mean([e.attribution.total_cost for e in wins]),
        losing_avg_cost=_safe_mean([e.attribution.total_cost for e in losses]),
        winning_dominant_regime=_dom_counter([e.entry_evidence.entry_regime for e in wins]),
        losing_dominant_regime=_dom_counter([e.entry_evidence.entry_regime for e in losses]),
        winning_dominant_direction=_dom_counter([e.direction for e in wins]),
        losing_dominant_direction=_dom_counter([e.direction for e in losses]),
    )


def build_segment_rows(
    explanations: Sequence[TradeExplanation],
    key_fn: Callable[[TradeExplanation], Optional[str]],
    label_fn: Optional[Callable[[str], str]] = None,
    fixed_keys: Optional[Sequence[str]] = None,
    sort_by_key: bool = False,
) -> List[SegmentAttributionRow]:
    """Groups trades uniformly into segments with bootstrap 95% CIs and Holm-Bonferroni correction."""
    buckets: Dict[str, List[TradeExplanation]] = {}
    if fixed_keys:
        for fk in fixed_keys:
            buckets[fk] = []

    for e in explanations:
        k = key_fn(e)
        if k is None:
            continue
        buckets.setdefault(k, []).append(e)

    rows: List[SegmentAttributionRow] = []
    keys = list(buckets.keys())
    if sort_by_key and not fixed_keys:
        keys = sorted(keys)

    for k in keys:
        items = buckets[k]
        n = len(items)
        wins = [x for x in items if x.outcome == "WIN"]
        losses = [x for x in items if x.outcome == "LOSS"]
        bes = [x for x in items if x.outcome == "BREAKEVEN"]
        net_pnls = [x.attribution.net_pnl for x in items]
        gross_sum = round(sum(x.attribution.gross_pnl for x in items), 2)
        cost_sum = round(sum(x.attribution.total_cost for x in items), 2)
        net_sum = round(sum(net_pnls), 2)

        sum_w = sum(x.attribution.net_pnl for x in wins)
        sum_l = abs(sum(x.attribution.net_pnl for x in losses))
        pf = round(sum_w / sum_l, 3) if n > 0 and sum_l > 1e-9 else None

        # Segment sequential trade drawdown
        peak = 0.0
        eq = 0.0
        max_dd = 0.0
        for p in net_pnls:
            eq += p
            peak = max(peak, eq)
            max_dd = max(max_dd, peak - eq)

        ci_lo, ci_hi = _bootstrap_ci_95(net_pnls)
        raw_p = _one_sample_p_value(net_pnls)
        sample_ok = n >= MIN_SEGMENT_SAMPLE

        note = None
        if n == 0:
            note = "No trades executed in this segment."
        elif not sample_ok:
            note = f"Only {n} trade(s) (< {MIN_SEGMENT_SAMPLE} minimum); strictly exploratory."

        rows.append(
            SegmentAttributionRow(
                segment_key=k,
                segment_label=label_fn(k) if label_fn else k,
                trade_count=n,
                win_count=len(wins),
                loss_count=len(losses),
                breakeven_count=len(bes),
                win_rate_pct=round((len(wins) / n) * 100.0, 2) if n > 0 else None,
                gross_pnl=gross_sum,
                total_cost=cost_sum,
                net_pnl=net_sum,
                avg_net_pnl=round(float(np.mean(net_pnls)), 2) if n > 0 else None,
                median_net_pnl=round(float(np.median(net_pnls)), 2) if n > 0 else None,
                profit_factor=pf,
                avg_holding_bars=round(float(np.mean([x.holding_bars for x in items])), 2) if n > 0 else None,
                max_drawdown_abs=round(max_dd, 2),
                ci_95_lower=ci_lo,
                ci_95_upper=ci_hi,
                raw_p_value=round(raw_p, 6) if raw_p is not None else None,
                sample_sufficient=sample_ok,
                note=note,
            )
        )

    apply_holm_bonferroni_segments(rows)
    return rows


def _classify_session(ts: str, asset_class: str) -> str:
    dt = parse_utc_timestamp(ts)
    if dt is None:
        return "UNKNOWN"
    if asset_class == "US_EQUITY":
        et = dt.astimezone(_NY_TZ)
        mins = et.hour * 60 + et.minute
        if 570 <= mins < 660:
            return "US_OPEN (09:30-11:00 ET)"
        if 660 <= mins < 870:
            return "US_MIDDAY (11:00-14:30 ET)"
        if 870 <= mins <= 960:
            return "US_CLOSE (14:30-16:00 ET)"
        return "EXTENDED_HOURS_ET"

    # Forex & Commodities (UTC 24h continuous market)
    utc = dt.astimezone(timezone.utc)
    hr = utc.hour
    if 0 <= hr < 7:
        return "ASIAN (00-07 UTC)"
    if 7 <= hr < 12:
        return "LONDON (07-12 UTC)"
    if 12 <= hr < 16:
        return "LONDON_NY_OVERLAP (12-16 UTC)"
    if 16 <= hr < 21:
        return "NEW_YORK_PM (16-21 UTC)"
    return "ROLLOVER_PACIFIC (21-24 UTC)"


def _holding_bucket(bars: int) -> str:
    if bars <= 2:
        return "1-2 bars"
    if bars <= 6:
        return "3-6 bars"
    if bars <= 15:
        return "7-15 bars"
    if bars <= 40:
        return "16-40 bars"
    return "41+ bars"


def compute_all_segment_breakdowns(
    explanations: Sequence[TradeExplanation],
    asset_class: str,
    timeframe: str,
) -> Dict[str, List[SegmentAttributionRow]]:
    regime_rows = build_segment_rows(
        explanations,
        key_fn=lambda e: e.entry_evidence.entry_regime or "UNKNOWN",
        label_fn=lambda k: REGIME_LABELS.get(k, k),
        fixed_keys=list(REGIME_CATEGORIES),
    )
    direction_rows = build_segment_rows(
        explanations,
        key_fn=lambda e: e.direction,
        fixed_keys=["LONG", "SHORT"],
    )
    exit_rows = build_segment_rows(
        explanations,
        key_fn=lambda e: e.exit_analysis.exit_category,
        label_fn=lambda k: k.replace("_", " ").title(),
    )
    holding_order = ["1-2 bars", "3-6 bars", "7-15 bars", "16-40 bars", "41+ bars"]
    holding_rows = build_segment_rows(
        explanations,
        key_fn=lambda e: _holding_bucket(e.holding_bars),
        fixed_keys=holding_order,
    )
    session_rows = build_segment_rows(
        explanations,
        key_fn=lambda e: _classify_session(e.entry_evidence.entry_timestamp, asset_class),
    )

    # Hourly resolution only meaningful on intraday timeframes (< 1D)
    hour_rows: List[SegmentAttributionRow] = []
    if timeframe != "1D":
        def _hour_key(e: TradeExplanation) -> Optional[str]:
            dt = parse_utc_timestamp(e.entry_evidence.entry_timestamp)
            if dt is None:
                return None
            if asset_class == "US_EQUITY":
                return f"{dt.astimezone(_NY_TZ).hour:02d}:00 ET"
            return f"{dt.astimezone(timezone.utc).hour:02d}:00 UTC"

        hour_rows = build_segment_rows(explanations, key_fn=_hour_key, sort_by_key=True)

    weekday_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    weekday_rows = build_segment_rows(
        explanations,
        key_fn=lambda e: (
            parse_utc_timestamp(e.entry_evidence.entry_timestamp).strftime("%a")
            if parse_utc_timestamp(e.entry_evidence.entry_timestamp)
            else None
        ),
        fixed_keys=weekday_order[:5],  # Sat/Sun appear automatically if crypto/weekend bars ever exist
    )
    month_rows = build_segment_rows(
        explanations,
        key_fn=lambda e: (
            parse_utc_timestamp(e.entry_evidence.entry_timestamp).strftime("%Y-%m")
            if parse_utc_timestamp(e.entry_evidence.entry_timestamp)
            else None
        ),
        sort_by_key=True,
    )

    return {
        "regime": regime_rows,
        "direction": direction_rows,
        "exit_reason": exit_rows,
        "holding_bucket": holding_rows,
        "session": session_rows,
        "hour": hour_rows,
        "weekday": weekday_rows,
        "month": month_rows,
    }


def compute_entry_exit_quality(explanations: Sequence[TradeExplanation]) -> EntryExitQualitySummary:
    counts = Counter(e.exit_analysis.exit_category for e in explanations)
    wins = [e for e in explanations if e.outcome == "WIN"]
    losses = [e for e in explanations if e.outcome == "LOSS"]

    win_mfe_cap = [
        e.movement.realized_vs_mfe_ratio * 100.0
        for e in wins
        if e.movement.realized_vs_mfe_ratio is not None and e.movement.mfe_abs and e.movement.mfe_abs > 0
    ]
    loss_mae_sl = [
        e.movement.adverse_vs_initial_stop_ratio
        for e in losses
        if e.movement.adverse_vs_initial_stop_ratio is not None
    ]
    win_mfe_pcts = [e.movement.mfe_pct for e in wins if e.movement.mfe_pct is not None]
    loss_mae_pcts = [e.movement.mae_pct for e in losses if e.movement.mae_pct is not None]

    aligned_trades = [e for e in explanations if e.entry_evidence.entry_aligned_with_trend is True]
    counter_trades = [e for e in explanations if e.entry_evidence.entry_aligned_with_trend is False]
    aligned_wr = (
        round((sum(1 for e in aligned_trades if e.outcome == "WIN") / len(aligned_trades)) * 100.0, 2)
        if aligned_trades
        else None
    )
    counter_wr = (
        round((sum(1 for e in counter_trades if e.outcome == "WIN") / len(counter_trades)) * 100.0, 2)
        if counter_trades
        else None
    )

    giveback_cnt = sum(1 for e in explanations if "PROFIT_GIVEBACK" in e.evidence_tags)

    med_cap = round(float(np.median(win_mfe_cap)), 1) if len(win_mfe_cap) >= 3 else None
    med_mae_sl = round(float(np.median(loss_mae_sl)), 2) if len(loss_mae_sl) >= 3 else None
    avg_win_mfe = round(float(np.mean(win_mfe_pcts)), 3) if win_mfe_pcts else None
    avg_loss_mae = round(float(np.mean(loss_mae_pcts)), 3) if loss_mae_pcts else None

    observations: List[str] = []
    if med_cap is not None and med_mae_sl is not None:
        observations.append(
            f"Winning trades captured a median {med_cap:.1f}% of their maximum favorable excursion (n={len(win_mfe_cap)}), "
            f"while losing trades experienced a median adverse excursion of {med_mae_sl:.2f}x their initial stop distance (n={len(loss_mae_sl)})."
        )
    elif med_cap is not None:
        observations.append(
            f"Winning trades captured a median {med_cap:.1f}% of their maximum favorable excursion across {len(win_mfe_cap)} winning trade(s)."
        )
    if giveback_cnt >= 2:
        observations.append(
            f"{giveback_cnt} profitable gross trade(s) surrendered >=50% of peak favorable excursion before closing."
        )
    if aligned_wr is not None and counter_wr is not None and len(aligned_trades) >= 3 and len(counter_trades) >= 3:
        observations.append(
            f"Trend-aligned entries achieved {aligned_wr:.1f}% win rate (n={len(aligned_trades)}) vs "
            f"{counter_wr:.1f}% for counter-trend entries (n={len(counter_trades)})."
        )

    return EntryExitQualitySummary(
        sl_exit_count=counts.get("stop_loss", 0),
        tp_exit_count=counts.get("take_profit", 0),
        trailing_stop_exit_count=counts.get("trailing_stop", 0),
        reversal_exit_count=counts.get("strategy_reversal", 0),
        eod_exit_count=counts.get("end_of_test", 0),
        circuit_breaker_exit_count=counts.get("risk_circuit_breaker", 0),
        other_exit_count=counts.get("other", 0) + counts.get("time_based_exit", 0),
        winning_median_mfe_capture_pct=med_cap,
        losing_median_mae_to_sl_ratio=med_mae_sl,
        winning_avg_mfe_pct=avg_win_mfe,
        losing_avg_mae_pct=avg_loss_mae,
        trend_aligned_win_rate_pct=aligned_wr,
        counter_trend_win_rate_pct=counter_wr,
        profit_giveback_trades_count=giveback_cnt,
        quality_observations=observations,
    )
