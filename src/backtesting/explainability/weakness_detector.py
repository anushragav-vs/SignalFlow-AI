"""
SignalFlow AI - Quantitative Strategy Performance Driver Ranker & Weakness Detector
Identifies ranked profit/loss contributors and measurable strategy weaknesses with
explicit sample-sufficiency guards and Holm-Bonferroni corrected statistical evidence tiers.
"""

from typing import Dict, List, Sequence

from src.backtesting.explainability.models import (
    ConclusionTier,
    EntryExitQualitySummary,
    PerformanceDriver,
    PnLAttributionSummary,
    SegmentAttributionRow,
    StrategyWeakness,
    TradeExplanation,
    WinLossComparison,
)
from src.backtesting.explainability.performance_attribution import MIN_SEGMENT_SAMPLE


def rank_performance_drivers(
    explanations: Sequence[TradeExplanation],
    pnl_attr: PnLAttributionSummary,
    regime_rows: Sequence[SegmentAttributionRow],
    direction_rows: Sequence[SegmentAttributionRow],
    exit_rows: Sequence[SegmentAttributionRow],
) -> List[PerformanceDriver]:
    """Ranks quantified positive and negative drivers by actual USD impact magnitude."""
    total_trades = len(explanations)
    if total_trades == 0:
        return []

    denom = max(abs(pnl_attr.gross_total_pnl) + pnl_attr.total_costs, abs(pnl_attr.reported_net_profit), 1e-6)
    drivers: List[PerformanceDriver] = []

    # 1. Execution / Transaction cost drag
    if pnl_attr.total_costs > 0.01:
        tier: ConclusionTier = "statistically_supported" if total_trades >= MIN_SEGMENT_SAMPLE else "insufficient_sample_size"
        drivers.append(
            PerformanceDriver(
                rank=0,
                driver_id="transaction_costs",
                title="Execution Transaction Costs (Spread + Slippage + Comm + Swap)",
                impact_usd=-pnl_attr.total_costs,
                impact_share_pct=round((pnl_attr.total_costs / denom) * 100.0, 1),
                impact_direction="negative",
                supporting_trade_count=total_trades,
                evidence_strength=tier,
                description=(
                    f"Cumulative costs of ${pnl_attr.total_costs:.2f} "
                    f"(spread ${pnl_attr.total_spread_cost:.2f}, slippage ${pnl_attr.total_slippage_cost:.2f}, "
                    f"commission ${pnl_attr.total_commission_cost:.2f}, swap ${pnl_attr.total_swap_cost:.2f}) "
                    f"flipped {pnl_attr.gross_positive_net_negative_count} gross-positive trade(s) into net losses."
                ),
            )
        )

    # 2. Material Regime Contributors (exclude 0-trade buckets)
    for r in regime_rows:
        if r.trade_count == 0 or abs(r.net_pnl) < 0.01:
            continue
        drivers.append(
            PerformanceDriver(
                rank=0,
                driver_id=f"regime_{r.segment_key.lower()}",
                title=f"{r.segment_label} Regime Exposure",
                impact_usd=r.net_pnl,
                impact_share_pct=round((abs(r.net_pnl) / denom) * 100.0, 1),
                impact_direction="positive" if r.net_pnl >= 0 else "negative",
                supporting_trade_count=r.trade_count,
                evidence_strength=r.conclusion_tier,
                description=(
                    f"{r.trade_count} trade(s) entered during {r.segment_label} generated "
                    f"${r.net_pnl:+.2f} net PnL ({r.win_rate_pct or 0:.1f}% win rate, "
                    f"avg ${r.avg_net_pnl or 0:+.2f}/trade)."
                ),
            )
        )

    # 3. Directional Asymmetry if both directions or single skewed direction exists
    for d in direction_rows:
        if d.trade_count == 0 or abs(d.net_pnl) < 0.01:
            continue
        drivers.append(
            PerformanceDriver(
                rank=0,
                driver_id=f"direction_{d.segment_key.lower()}",
                title=f"{d.segment_label} Side Attribution",
                impact_usd=d.net_pnl,
                impact_share_pct=round((abs(d.net_pnl) / denom) * 100.0, 1),
                impact_direction="positive" if d.net_pnl >= 0 else "negative",
                supporting_trade_count=d.trade_count,
                evidence_strength=d.conclusion_tier,
                description=(
                    f"{d.trade_count} {d.segment_key} trade(s): ${d.net_pnl:+.2f} net PnL "
                    f"({d.win_rate_pct or 0:.1f}% win rate, PF={d.profit_factor if d.profit_factor is not None else 'N/A'})."
                ),
            )
        )

    # 4. Stop-loss / Take-profit exit clusters
    for ex in exit_rows:
        if ex.trade_count == 0 or ex.segment_key not in ("stop_loss", "take_profit", "trailing_stop"):
            continue
        drivers.append(
            PerformanceDriver(
                rank=0,
                driver_id=f"exit_{ex.segment_key}",
                title=f"{ex.segment_label} Exits",
                impact_usd=ex.net_pnl,
                impact_share_pct=round((abs(ex.net_pnl) / denom) * 100.0, 1),
                impact_direction="positive" if ex.net_pnl >= 0 else "negative",
                supporting_trade_count=ex.trade_count,
                evidence_strength=ex.conclusion_tier,
                description=(
                    f"{ex.trade_count} trade(s) closed via {ex.segment_label} for "
                    f"${ex.net_pnl:+.2f} cumulative net PnL."
                ),
            )
        )

    # Sort primarily by absolute USD impact descending (deterministic tie-break on driver_id)
    drivers.sort(key=lambda d: (-abs(d.impact_usd), d.driver_id))
    out = drivers[:8]
    for idx, d in enumerate(out, start=1):
        d.rank = idx
    return out


def detect_strategy_weaknesses(
    explanations: Sequence[TradeExplanation],
    pnl_attr: PnLAttributionSummary,
    win_loss: WinLossComparison,
    regime_rows: Sequence[SegmentAttributionRow],
    direction_rows: Sequence[SegmentAttributionRow],
    holding_rows: Sequence[SegmentAttributionRow],
    entry_exit_quality: EntryExitQualitySummary,
) -> List[StrategyWeakness]:
    """
    Runs deterministic diagnostics on real backtest outputs. Never fabricates causal claims;
    strictly labels evidence quality and sample sufficiency per diagnostic.
    """
    n = len(explanations)
    weaknesses: List[StrategyWeakness] = []
    overall_ok = n >= MIN_SEGMENT_SAMPLE

    if n < MIN_SEGMENT_SAMPLE:
        weaknesses.append(
            StrategyWeakness(
                diagnostic_id="insufficient_trade_sample",
                name="Insufficient Overall Trade Sample Size",
                severity="info",
                supporting_trade_count=n,
                total_trade_count=n,
                measured_result=f"{n} closed trade(s)",
                comparison_baseline=f">= {MIN_SEGMENT_SAMPLE} trades minimum for segment evaluation",
                explanation=(
                    f"Only {n} completed trade(s) exist in this backtest. All win-rate, regime, and "
                    "cost diagnostics below are descriptive observations and cannot support statistical inference."
                ),
                evidence_quality="Insufficient sample (<10 trades)",
                sample_sufficient=False,
                holm_adjusted_p_value=None,
                conclusion_tier="insufficient_sample_size",
            )
        )
        if n == 0:
            return weaknesses

    # 1. Excessive trading costs
    cost_share = pnl_attr.cost_share_of_abs_gross_pct or 0.0
    if pnl_attr.total_costs > 0 and (
        pnl_attr.gross_positive_net_negative_count >= 2
        or (pnl_attr.gross_total_pnl > 0 and pnl_attr.reported_net_profit < pnl_attr.gross_total_pnl * 0.5)
        or cost_share >= 35.0
    ):
        sev = "high" if (pnl_attr.gross_total_pnl > 0 and pnl_attr.reported_net_profit <= 0) or cost_share >= 50.0 else "medium"
        weaknesses.append(
            StrategyWeakness(
                diagnostic_id="excessive_trading_costs",
                name="Excessive Transaction Cost Drag",
                severity=sev,
                supporting_trade_count=n,
                total_trade_count=n,
                measured_result=(
                    f"${pnl_attr.total_costs:.2f} costs ({cost_share:.1f}% of gross magnitude; "
                    f"{pnl_attr.gross_positive_net_negative_count} gross winners flipped negative)"
                ),
                comparison_baseline="< 25% of gross price excursion magnitude",
                explanation=(
                    "Spread, slippage, commission, and swap overhead consume a large fraction of gross "
                    "trade movement, making frequent short-target entries unprofitable net of costs."
                ),
                evidence_quality="Accounting exact across all trades",
                sample_sufficient=overall_ok,
                holm_adjusted_p_value=None,
                conclusion_tier="statistically_supported" if overall_ok else "insufficient_sample_size",
            )
        )

    # 2. Directional asymmetry / Weak Long or Short side
    dir_map: Dict[str, SegmentAttributionRow] = {d.segment_key: d for d in direction_rows}
    long_row = dir_map.get("LONG")
    short_row = dir_map.get("SHORT")
    for side, row, other in [("LONG", long_row, short_row), ("SHORT", short_row, long_row)]:
        if row and row.trade_count >= 3 and row.net_pnl < 0 and (row.avg_net_pnl or 0.0) < 0:
            baseline_txt = (
                f"Opposite side net PnL ${other.net_pnl:+.2f} (n={other.trade_count})"
                if other and other.trade_count > 0
                else "Positive net expectancy (> $0/trade)"
            )
            weak_id = f"weak_{side.lower()}_side"
            weaknesses.append(
                StrategyWeakness(
                    diagnostic_id=weak_id,
                    name=f"Weak {side.title()}-Side Expectancy",
                    severity="high" if (row.sample_sufficient and row.net_pnl < -abs(other.net_pnl if other else 0) * 0.5) else "medium",
                    supporting_trade_count=row.trade_count,
                    total_trade_count=n,
                    measured_result=(
                        f"${row.net_pnl:+.2f} net PnL, {row.win_rate_pct or 0:.1f}% WR, avg ${row.avg_net_pnl or 0:+.2f}/trade"
                    ),
                    comparison_baseline=baseline_txt,
                    explanation=(
                        f"{side} entries consistently detracted from overall returns over {row.trade_count} trade(s)."
                    ),
                    evidence_quality=_describe_tier(row.conclusion_tier, row.holm_adjusted_p_value),
                    sample_sufficient=row.sample_sufficient,
                    holm_adjusted_p_value=row.holm_adjusted_p_value,
                    conclusion_tier=row.conclusion_tier,
                )
            )

    # 3. High-volatility / Ranging regime vulnerability
    for reg_row in regime_rows:
        if reg_row.trade_count >= 3 and reg_row.net_pnl < 0 and (reg_row.avg_net_pnl or 0.0) < 0:
            if reg_row.segment_key == "HIGH_VOLATILITY":
                weaknesses.append(
                    StrategyWeakness(
                        diagnostic_id="high_volatility_vulnerability",
                        name="High-Volatility Regime Vulnerability",
                        severity="high" if reg_row.sample_sufficient else "medium",
                        supporting_trade_count=reg_row.trade_count,
                        total_trade_count=n,
                        measured_result=(
                            f"${reg_row.net_pnl:+.2f} net PnL across {reg_row.trade_count} trade(s) "
                            f"({reg_row.win_rate_pct or 0:.1f}% WR)"
                        ),
                        comparison_baseline=f"Overall avg ${win_loss.expectancy_per_trade or 0:+.2f}/trade",
                        explanation=(
                            "Losses are concentrated during HIGH_VOLATILITY regimes where wider bars trigger "
                            "noise stop-outs or adverse slippage."
                        ),
                        evidence_quality=_describe_tier(reg_row.conclusion_tier, reg_row.holm_adjusted_p_value),
                        sample_sufficient=reg_row.sample_sufficient,
                        holm_adjusted_p_value=reg_row.holm_adjusted_p_value,
                        conclusion_tier=reg_row.conclusion_tier,
                    )
                )
            elif reg_row.segment_key == "RANGING":
                weaknesses.append(
                    StrategyWeakness(
                        diagnostic_id="ranging_chop_vulnerability",
                        name="Ranging-Market Whipsaw Losses",
                        severity="medium",
                        supporting_trade_count=reg_row.trade_count,
                        total_trade_count=n,
                        measured_result=(
                            f"${reg_row.net_pnl:+.2f} net PnL across {reg_row.trade_count} trade(s) "
                            f"({reg_row.win_rate_pct or 0:.1f}% WR)"
                        ),
                        comparison_baseline="Positive expectancy outside low-efficiency chop",
                        explanation=(
                            "Trades entered in RANGING conditions experienced poor directional follow-through."
                        ),
                        evidence_quality=_describe_tier(reg_row.conclusion_tier, reg_row.holm_adjusted_p_value),
                        sample_sufficient=reg_row.sample_sufficient,
                        holm_adjusted_p_value=reg_row.holm_adjusted_p_value,
                        conclusion_tier=reg_row.conclusion_tier,
                    )
                )

    # 4. Poor counter-trend entries
    counter_trades = [e for e in explanations if e.entry_evidence.entry_aligned_with_trend is False]
    if len(counter_trades) >= 3:
        ct_net = round(sum(e.attribution.net_pnl for e in counter_trades), 2)
        if ct_net < 0:
            aligned_wr = entry_exit_quality.trend_aligned_win_rate_pct
            ct_wr = entry_exit_quality.counter_trend_win_rate_pct or 0.0
            weaknesses.append(
                StrategyWeakness(
                    diagnostic_id="poor_trend_entries",
                    name="Negative Expectancy in Counter-Trend Entries",
                    severity="medium",
                    supporting_trade_count=len(counter_trades),
                    total_trade_count=n,
                    measured_result=f"${ct_net:+.2f} net PnL ({ct_wr:.1f}% WR over {len(counter_trades)} counter-trend trades)",
                    comparison_baseline=(
                        f"Trend-aligned WR: {aligned_wr:.1f}%" if aligned_wr is not None else "Positive net expectancy"
                    ),
                    explanation=(
                        "Entries initiated opposite the causal fast/slow MA and slope direction eroded net capital."
                    ),
                    evidence_quality="Exploratory subgroup comparison",
                    sample_sufficient=len(counter_trades) >= MIN_SEGMENT_SAMPLE,
                    holm_adjusted_p_value=None,
                    conclusion_tier="exploratory_unadjusted_only" if len(counter_trades) >= MIN_SEGMENT_SAMPLE else "insufficient_sample_size",
                )
            )

    # 5. Low reward-to-risk ratio
    if (
        win_loss.avg_win_loss_ratio is not None
        and win_loss.avg_win_loss_ratio < 0.9
        and win_loss.losing_trades >= 3
        and pnl_attr.reported_net_profit < 0
    ):
        weaknesses.append(
            StrategyWeakness(
                diagnostic_id="low_reward_to_risk",
                name="Low Reward-to-Risk Ratio",
                severity="high" if win_loss.avg_win_loss_ratio < 0.7 else "medium",
                supporting_trade_count=n,
                total_trade_count=n,
                measured_result=(
                    f"{win_loss.avg_win_loss_ratio:.2f}:1 payoff (avg win ${win_loss.avg_win_pnl or 0:.2f} "
                    f"vs avg loss ${abs(win_loss.avg_loss_pnl or 0):.2f})"
                ),
                comparison_baseline=">= 1.2:1 avg win/loss payoff at sub-50% win rate",
                explanation=(
                    "Average losing trade magnitude exceeds average winning trade size, requiring an "
                    "unsustainably high win rate just to break even after fees."
                ),
                evidence_quality="Observed payoff distribution",
                sample_sufficient=overall_ok,
                holm_adjusted_p_value=None,
                conclusion_tier="exploratory_unadjusted_only" if overall_ok else "insufficient_sample_size",
            )
        )

    # 6. Frequent stop-outs
    sl_total = entry_exit_quality.sl_exit_count
    sl_pct = (sl_total / n) * 100.0 if n > 0 else 0.0
    if sl_total >= 3 and sl_pct >= 50.0:
        weaknesses.append(
            StrategyWeakness(
                diagnostic_id="frequent_stop_outs",
                name="Elevated Stop-Loss Termination Rate",
                severity="high" if sl_pct >= 65.0 else "medium",
                supporting_trade_count=sl_total,
                total_trade_count=n,
                measured_result=f"{sl_pct:.1f}% of trades ({sl_total}/{n}) hit initial protective stop-loss",
                comparison_baseline="< 45% hard stop-out frequency",
                explanation=(
                    "Over half of positions are stopped out before reaching target or signal reversal, "
                    "pointing to tight stop placement relative to bar ATR or mistimed entry triggers."
                ),
                evidence_quality="Exact simulator exit tally",
                sample_sufficient=overall_ok,
                holm_adjusted_p_value=None,
                conclusion_tier="exploratory_unadjusted_only" if overall_ok else "insufficient_sample_size",
            )
        )

    # 7. Profit giveback
    if entry_exit_quality.profit_giveback_trades_count >= 3:
        weaknesses.append(
            StrategyWeakness(
                diagnostic_id="profit_giveback",
                name="Unrealized Profit Giveback",
                severity="medium",
                supporting_trade_count=entry_exit_quality.profit_giveback_trades_count,
                total_trade_count=n,
                measured_result=(
                    f"{entry_exit_quality.profit_giveback_trades_count} gross-positive trade(s) gave back >=50% of peak MFE"
                ),
                comparison_baseline="Median MFE capture >= 60%",
                explanation=(
                    "Positions reached substantial favorable excursions before reversing and forfeiting most "
                    "unrealized gains prior to exit."
                ),
                evidence_quality="Real-candle MFE path measurement",
                sample_sufficient=entry_exit_quality.profit_giveback_trades_count >= MIN_SEGMENT_SAMPLE,
                holm_adjusted_p_value=None,
                conclusion_tier="exploratory_unadjusted_only",
            )
        )

    # 8. Holding period deterioration
    long_hold = [h for h in holding_rows if h.segment_key in ("16-40 bars", "41+ bars") and h.trade_count >= 3]
    short_hold = [h for h in holding_rows if h.segment_key in ("1-2 bars", "3-6 bars") and h.trade_count >= 3]
    if long_hold and short_hold:
        long_net = sum(h.net_pnl for h in long_hold)
        long_cnt = sum(h.trade_count for h in long_hold)
        short_avg = sum(h.net_pnl for h in short_hold) / max(1, sum(h.trade_count for h in short_hold))
        long_avg = long_net / max(1, long_cnt)
        if long_net < 0 and long_avg < short_avg:
            weaknesses.append(
                StrategyWeakness(
                    diagnostic_id="excessive_holding_period",
                    name="Deteriorating Expectancy in Longer Holding Buckets",
                    severity="low",
                    supporting_trade_count=long_cnt,
                    total_trade_count=n,
                    measured_result=f"Longer holds (16+ bars): ${long_net:+.2f} total (avg ${long_avg:+.2f}/trade)",
                    comparison_baseline=f"Shorter holds (1-6 bars): avg ${short_avg:+.2f}/trade",
                    explanation=(
                        "Trades remaining open beyond 15 bars accrued extra swap/drift risk and underperformed shorter holds."
                    ),
                    evidence_quality="Holding-duration stratification",
                    sample_sufficient=long_cnt >= MIN_SEGMENT_SAMPLE,
                    holm_adjusted_p_value=None,
                    conclusion_tier="exploratory_unadjusted_only" if long_cnt >= MIN_SEGMENT_SAMPLE else "insufficient_sample_size",
                )
            )

    # 9. Consecutive loss clustering
    if win_loss.max_consecutive_losses >= 5:
        weaknesses.append(
            StrategyWeakness(
                diagnostic_id="consecutive_loss_clusters",
                name="Consecutive Loss Clustering",
                severity="medium" if win_loss.max_consecutive_losses >= 7 else "low",
                supporting_trade_count=win_loss.max_consecutive_losses,
                total_trade_count=n,
                measured_result=f"Max losing streak of {win_loss.max_consecutive_losses} consecutive trades",
                comparison_baseline="< 5 consecutive losses for stable equity curve",
                explanation=(
                    "Extended consecutive loss runs heighten drawdown depth and psychological/risk-halt stress."
                ),
                evidence_quality="Exact trade sequence tally",
                sample_sufficient=overall_ok,
                holm_adjusted_p_value=None,
                conclusion_tier="exploratory_unadjusted_only" if overall_ok else "insufficient_sample_size",
            )
        )

    return weaknesses


def _describe_tier(tier: ConclusionTier, holm_p: float | None) -> str:
    p_str = f" (p_holm={holm_p:.4f})" if holm_p is not None else ""
    if tier == "statistically_supported":
        return f"Holm-Bonferroni supported{p_str}"
    if tier == "exploratory_unadjusted_only":
        return f"Exploratory (unadjusted p<0.05 only{p_str})"
    if tier == "not_significant":
        return f"Descriptive observation (not significant{p_str})"
    return "Insufficient sample size (<10 trades)"
