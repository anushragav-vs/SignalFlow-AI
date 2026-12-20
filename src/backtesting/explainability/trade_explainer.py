"""
SignalFlow AI - Deterministic, Evidence-Backed Trade Explainer
Generates rule-based explanations from causal entry evidence, post-entry OHLCV excursions,
execution costs, and exit mechanics without fabricating claims or blaming losses on valid setups.
"""

from typing import List, Optional

from src.backtesting.explainability.models import (
    TradeAttribution,
    TradeEntryEvidence,
    TradeExitAnalysis,
    TradeExplanation,
    TradeMovementMetrics,
    TradePricePathPoint,
)
from src.backtesting.explainability.trade_attribution import classify_outcome
from src.backtesting.models import SimulatedTrade


INSUFFICIENT_DATA_REASON = "Insufficient data to determine the reason."


def explain_single_trade(
    run_id: str,
    symbol: str,
    asset_class: str,
    strategy_type: str,
    strategy_version: str,
    timeframe: str,
    dataset_note: str,
    trade: SimulatedTrade,
    attribution: TradeAttribution,
    entry_evidence: TradeEntryEvidence,
    movement: TradeMovementMetrics,
    exit_analysis: TradeExitAnalysis,
    price_path: List[TradePricePathPoint],
) -> TradeExplanation:
    """
    Produces a deterministic explanation combining entry context, movement, costs, and exit.
    Emits 'Insufficient data to determine the reason.' whenever neither causal entry features
    nor excursion path evidence are available to support an attribution claim.
    """
    outcome = classify_outcome(attribution.net_pnl)
    tags: List[str] = []
    bullets: List[str] = []

    has_entry = entry_evidence.evidence_available
    has_path = movement.path_available

    if not has_entry and not has_path:
        bullets.append(INSUFFICIENT_DATA_REASON)
        return TradeExplanation(
            run_id=run_id,
            trade_id=trade.trade_id,
            symbol=symbol,
            asset_class=asset_class,
            strategy_type=strategy_type,
            strategy_version=strategy_version,
            timeframe=timeframe,
            dataset_note=dataset_note,
            direction=trade.direction,
            outcome=outcome,  # type: ignore[arg-type]
            holding_bars=trade.holding_bars,
            holding_minutes=trade.holding_minutes,
            explainability_status="insufficient_data",
            headline_summary=INSUFFICIENT_DATA_REASON,
            evidence_tags=["INSUFFICIENT_EVIDENCE"],
            explanation_bullets=bullets,
            valid_strategy_loss_distinction=None,
            attribution=attribution,
            entry_evidence=entry_evidence,
            movement=movement,
            exit_analysis=exit_analysis,
            price_path=price_path,
        )

    # 1. Causal entry alignment & regime tags
    reg = (entry_evidence.entry_regime or "").upper()
    if entry_evidence.entry_aligned_with_trend is True:
        tags.append("TREND_ALIGNED")
        adx_txt = f" (ADX={entry_evidence.adx:.1f})" if entry_evidence.adx is not None else ""
        bullets.append(
            f"Entry was aligned with the prevailing {entry_evidence.trend_direction.lower()} trend"
            f"{adx_txt} under {reg or 'UNKNOWN'} regime."
        )
    elif entry_evidence.entry_aligned_with_trend is False:
        tags.append("COUNTER_TREND_ENTRY")
        bullets.append(
            f"Entry went against the prevailing {entry_evidence.trend_direction.lower()} MA/slope direction "
            f"under {reg or 'UNKNOWN'} regime."
        )
    elif reg:
        bullets.append(f"Entered in {reg} market regime via signal '{entry_evidence.entry_reason}'.")

    if reg == "HIGH_VOLATILITY":
        tags.append("HIGH_VOL_ENTRY")
        vol_txt = (
            f" (ATR%={entry_evidence.atr_norm * 100:.3f}%, VolPct={entry_evidence.volatility_percentile:.0f}%)"
            if entry_evidence.atr_norm is not None and entry_evidence.volatility_percentile is not None
            else ""
        )
        bullets.append(f"Trade opened during HIGH_VOLATILITY conditions{vol_txt}.")
    elif reg == "RANGING":
        tags.append("RANGING_ENTRY")
        er_txt = (
            f" (Efficiency Ratio={entry_evidence.efficiency_ratio:.2f})"
            if entry_evidence.efficiency_ratio is not None
            else ""
        )
        bullets.append(f"Trade opened inside a RANGING market regime{er_txt}.")
    elif reg == "TRENDING":
        tags.append("TRENDING_ENTRY")
    elif reg == "LOW_VOLATILITY":
        tags.append("LOW_VOL_ENTRY")

    # 2. Movement & excursion evidence
    if has_path:
        mfe_pct = movement.mfe_pct or 0.0
        mae_pct = movement.mae_pct or 0.0
        if attribution.gross_pnl > 0 and mfe_pct > 0:
            tags.append("FAVORABLE_MOVE")
            bullets.append(
                f"Price moved favorably up to +{mfe_pct:.3f}% MFE "
                f"({movement.bars_to_mfe} bar(s) after entry) against -{mae_pct:.3f}% MAE."
            )
        elif attribution.gross_pnl <= 0 and mae_pct > mfe_pct:
            tags.append("ADVERSE_REVERSAL")
            bullets.append(
                f"Price moved adversely by -{mae_pct:.3f}% MAE "
                f"(peak favorable excursion only +{mfe_pct:.3f}% MFE before exit)."
            )
        elif has_path:
            bullets.append(
                f"Excursion range spanned +{mfe_pct:.3f}% MFE to -{mae_pct:.3f}% MAE over {movement.bars_observed} candle(s)."
            )

        if movement.recovered_after_adverse_move:
            tags.append("RECOVERED_FROM_ADVERSE")
            bullets.append(
                f"Position withstood -{mae_pct:.3f}% early adverse movement before recovering to finish net positive."
            )

        if (
            attribution.gross_pnl > 0
            and movement.profit_giveback_pct is not None
            and movement.profit_giveback_pct >= 50.0
            and movement.mfe_abs is not None
            and movement.mfe_abs > 1e-6
        ):
            tags.append("PROFIT_GIVEBACK")
            bullets.append(
                f"Trade gave back {movement.profit_giveback_pct:.1f}% of its peak ${movement.mfe_abs:.2f} unrealized gross MFE before exit."
            )

        if movement.missing_candle_bars > 0:
            tags.append("PARTIAL_CANDLE_COVERAGE")
            bullets.append(
                f"Note: {movement.missing_candle_bars} expected holding bar(s) missing from stored OHLCV history."
            )

    # 3. Exit mechanics evidence
    ex_cat = exit_analysis.exit_category
    if ex_cat == "stop_loss":
        tags.append("SL_TRIGGERED")
        bullets.append(exit_analysis.summary_note)
    elif ex_cat == "trailing_stop":
        tags.append("TRAILING_STOP_EXIT")
        bullets.append(exit_analysis.summary_note)
    elif ex_cat == "take_profit":
        tags.append("TP_REACHED")
        bullets.append(exit_analysis.summary_note)
    elif ex_cat == "strategy_reversal":
        tags.append("SIGNAL_REVERSAL_EXIT")
        bullets.append(exit_analysis.summary_note)
    elif ex_cat == "end_of_test":
        tags.append("END_OF_TEST_EXIT")
        bullets.append(exit_analysis.summary_note)
    elif ex_cat == "time_based_exit":
        tags.append("TIME_BASED_EXIT")
        bullets.append(exit_analysis.summary_note)
    elif ex_cat == "risk_circuit_breaker":
        tags.append("CIRCUIT_BREAKER_EXIT")
        bullets.append(exit_analysis.summary_note)

    # 4. Transaction cost attribution evidence
    if attribution.flipped_positive_to_negative_by_costs:
        tags.append("COST_EXCEEDED_GROSS")
        bullets.append(
            f"Transaction costs (${attribution.total_cost:.2f}: spread ${attribution.spread_cost:.2f}, "
            f"slippage ${attribution.slippage_cost:.2f}, comm ${attribution.commission_cost:.2f}, "
            f"swap ${attribution.swap_cost:.2f}) exceeded gross gain (${attribution.gross_pnl:+.2f}), "
            f"flipping trade to net ${attribution.net_pnl:+.2f}."
        )
    elif (
        attribution.cost_pct_of_gross_abs is not None
        and attribution.cost_pct_of_gross_abs >= 25.0
        and attribution.total_cost > 0
    ):
        tags.append("HIGH_COST_DRAG")
        bullets.append(
            f"Execution costs of ${attribution.total_cost:.2f} consumed {attribution.cost_pct_of_gross_abs:.1f}% "
            f"of gross magnitude (${abs(attribution.gross_pnl):.2f})."
        )

    # 5. Distinguish valid rule-compliant loss vs demonstrable weakness
    valid_loss_note: Optional[str] = None
    if outcome == "LOSS":
        if attribution.flipped_positive_to_negative_by_costs:
            valid_loss_note = (
                "Execution cost drag converted a gross-positive price move into a net loss."
            )
        elif (
            entry_evidence.entry_aligned_with_trend is True
            and ex_cat in ("stop_loss", "trailing_stop")
            and (movement.adverse_vs_initial_stop_ratio is None or movement.adverse_vs_initial_stop_ratio <= 1.25)
        ):
            valid_loss_note = (
                "Valid strategy loss: entry satisfied causal trend/rule filters and initial protective stop capped downside cleanly."
            )
        elif entry_evidence.entry_aligned_with_trend is False:
            valid_loss_note = (
                "Counter-trend entry suffered adverse continuation against the prevailing MA/slope trend."
            )
        else:
            valid_loss_note = (
                "Normal adverse price variance under strategy rules; evaluate in aggregate sample context before adjusting stops."
            )

    status = "complete" if (has_entry and has_path and movement.missing_candle_bars == 0) else "partial"
    headline = _compose_headline(trade.direction, outcome, attribution, exit_analysis, entry_evidence)

    return TradeExplanation(
        run_id=run_id,
        trade_id=trade.trade_id,
        symbol=symbol,
        asset_class=asset_class,
        strategy_type=strategy_type,
        strategy_version=strategy_version,
        timeframe=timeframe,
        dataset_note=dataset_note,
        direction=trade.direction,
        outcome=outcome,  # type: ignore[arg-type]
        holding_bars=trade.holding_bars,
        holding_minutes=trade.holding_minutes,
        explainability_status=status,
        headline_summary=headline,
        evidence_tags=tags,
        explanation_bullets=bullets,
        valid_strategy_loss_distinction=valid_loss_note,
        attribution=attribution,
        entry_evidence=entry_evidence,
        movement=movement,
        exit_analysis=exit_analysis,
        price_path=price_path,
    )


def _compose_headline(
    direction: str,
    outcome: str,
    attr: TradeAttribution,
    exit_an: TradeExitAnalysis,
    entry_ev: TradeEntryEvidence,
) -> str:
    reg = entry_ev.entry_regime or "UNKNOWN"
    ex = exit_an.exit_category.replace("_", " ")
    if attr.flipped_positive_to_negative_by_costs:
        return (
            f"{direction} gross +{attr.gross_pnl:.2f} turned net {attr.net_pnl:.2f} due to ${attr.total_cost:.2f} costs ({reg})"
        )
    if outcome == "WIN":
        return f"Winning {direction} ({attr.net_pnl:+.2f}) exited via {ex} from {reg} regime"
    if outcome == "LOSS":
        return f"Losing {direction} ({attr.net_pnl:+.2f}) exited via {ex} in {reg} regime"
    return f"Breakeven {direction} ({attr.net_pnl:+.2f}) closed via {ex} in {reg} regime"
