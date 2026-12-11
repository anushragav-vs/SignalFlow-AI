"""
SignalFlow AI - Strategy Performance Attribution & Trade Explainability Orchestrator
Produces, caches, and serves trade-level explanations and strategy-level diagnostics
reproducibly from saved backtest runs and stored historical OHLCV candles.
"""

from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.backtesting.explainability.improvement_hypotheses import generate_improvement_hypotheses
from src.backtesting.explainability.models import (
    BacktestAttributionResponse,
    StrategyDiagnosis,
    TradeExplanation,
    TradeExplorerItem,
    TradeExplorerResponse,
)
from src.backtesting.explainability.performance_attribution import (
    MIN_SEGMENT_SAMPLE,
    compute_all_segment_breakdowns,
    compute_entry_exit_quality,
    compute_pnl_attribution,
    compute_win_loss_comparison,
)
from src.backtesting.explainability.trade_attribution import (
    build_trade_attribution,
    build_trade_entry_evidence,
    build_trade_exit_analysis,
    build_trade_movement_and_path,
    prepare_causal_indicator_context,
)
from src.backtesting.explainability.trade_explainer import explain_single_trade
from src.backtesting.explainability.weakness_detector import (
    detect_strategy_weaknesses,
    rank_performance_drivers,
)
from src.backtesting.models import BacktestRunSummary
from src.backtesting.repository import BacktestRepository
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.market_regime.features import parse_utc_timestamp

logger = logging.getLogger(__name__)


def _dataset_disclosure(run: BacktestRunSummary) -> str:
    sym = (run.config.symbol or "").upper()
    ac = str((run.data_coverage or {}).get("asset_class") or "FOREX")
    bars = (run.data_coverage or {}).get("clean_candles", 0)
    span = (run.data_coverage or {}).get("span_days", 0)
    notes = [f"{sym} ({ac}) • {run.config.timeframe} • {bars} clean bars ({span}d)"]
    if sym in ("XAUUSD", "XAGUSD"):
        notes.append("Yahoo/FX candle store for precious metals may derive from COMEX futures proxies (GC=F/SI=F) rather than OTC spot.")
    elif ac == "US_EQUITY":
        notes.append("US equity universe uses current top-20 mega-cap constituents (subject to survivorship bias on multi-year histories).")
    return " | ".join(notes)


class BacktestExplainabilityService:
    """Computes, caches, filters, and serves Strategy Diagnosis and Trade Explainability."""

    def __init__(
        self,
        repository: BacktestRepository,
        candle_store: ForexCandleStore,
    ):
        self.repository = repository
        self.candle_store = candle_store

    def compute_bundle(
        self,
        run: BacktestRunSummary,
        candles: Optional[Sequence[ForexCandle]] = None,
    ) -> Tuple[StrategyDiagnosis, List[TradeExplanation]]:
        """
        Deterministically builds complete TradeExplanation list + StrategyDiagnosis for a run.
        If `candles` is omitted, reads locally stored candles for (symbol, timeframe) without
        fabricating or fetching synthetic prices.
        """
        raw_candles: Sequence[ForexCandle]
        if candles is not None:
            raw_candles = candles
        else:
            raw_candles = self.candle_store.get_candles(run.config.symbol, run.config.timeframe, limit=30000)

        asset_class = str((run.data_coverage or {}).get("asset_class") or "FOREX")
        dataset_note = _dataset_disclosure(run)

        causal_ctx = (
            prepare_causal_indicator_context(raw_candles, run.config, asset_class=asset_class)
            if raw_candles
            else {"clean_candles": [], "incomplete_count": 0, "ts_to_idx": {}, "feature_rows": [], "ind": {}}
        )

        explanations: List[TradeExplanation] = []
        for t in run.trades:
            attr = build_trade_attribution(
                run_id=run.run_id,
                strategy_type=run.config.strategy_type,
                timeframe=run.config.timeframe,
                trade=t,
            )
            entry_ev = build_trade_entry_evidence(t, causal_ctx=causal_ctx)
            movement, path_pts = build_trade_movement_and_path(
                trade=t,
                timeframe=run.config.timeframe,
                candles=raw_candles,
                causal_ctx=causal_ctx,
            )
            exit_an = build_trade_exit_analysis(t, movement=movement)
            exp = explain_single_trade(
                run_id=run.run_id,
                symbol=run.config.symbol,
                asset_class=asset_class,
                strategy_type=run.config.strategy_type,
                strategy_version=run.config.strategy_version,
                timeframe=run.config.timeframe,
                dataset_note=dataset_note,
                trade=t,
                attribution=attr,
                entry_evidence=entry_ev,
                movement=movement,
                exit_analysis=exit_an,
                price_path=path_pts,
            )
            explanations.append(exp)

        pnl_attr = compute_pnl_attribution(run, explanations)
        win_loss = compute_win_loss_comparison(explanations, pnl_attr)
        segments = compute_all_segment_breakdowns(
            explanations,
            asset_class=asset_class,
            timeframe=run.config.timeframe,
        )
        entry_exit_quality = compute_entry_exit_quality(explanations)
        drivers = rank_performance_drivers(
            explanations=explanations,
            pnl_attr=pnl_attr,
            regime_rows=segments["regime"],
            direction_rows=segments["direction"],
            exit_rows=segments["exit_reason"],
        )
        weaknesses = detect_strategy_weaknesses(
            explanations=explanations,
            pnl_attr=pnl_attr,
            win_loss=win_loss,
            regime_rows=segments["regime"],
            direction_rows=segments["direction"],
            holding_rows=segments["holding_bucket"],
            entry_exit_quality=entry_exit_quality,
        )
        hypotheses = generate_improvement_hypotheses(weaknesses)

        n_trades = len(explanations)
        if n_trades < MIN_SEGMENT_SAMPLE:
            health = "Insufficient Evidence"
            headline = (
                f"Exploratory only: {n_trades} trade(s) (< {MIN_SEGMENT_SAMPLE} minimum) yielded "
                f"${pnl_attr.reported_net_profit:+.2f} net PnL (${pnl_attr.gross_total_pnl:+.2f} gross, "
                f"-${pnl_attr.total_costs:.2f} costs)."
            )
        elif pnl_attr.reported_net_profit > 1.0:
            health = "Profitable"
            headline = (
                f"Net profitable (${pnl_attr.reported_net_profit:+.2f}) over {n_trades} trades: "
                f"${pnl_attr.gross_total_pnl:+.2f} gross return minus ${pnl_attr.total_costs:.2f} execution costs."
            )
        elif pnl_attr.reported_net_profit < -1.0:
            top_neg = next((d.title for d in drivers if d.impact_direction == "negative"), "Negative expectancy")
            health = "Unprofitable"
            headline = (
                f"Net unprofitable (${pnl_attr.reported_net_profit:+.2f}) over {n_trades} trades; "
                f"top measured detractor: {top_neg}."
            )
        else:
            health = "Breakeven"
            headline = (
                f"Near breakeven (${pnl_attr.reported_net_profit:+.2f}) over {n_trades} trades "
                f"(${pnl_attr.gross_total_pnl:+.2f} gross offset by ${pnl_attr.total_costs:.2f} costs)."
            )

        stat_notes = [
            f"Segment significance uses two-sided 1-sample t-tests against $0 mean PnL with deterministic bootstrap 95% CIs (n>=5) and step-down Holm-Bonferroni correction across tested cohorts (n>={MIN_SEGMENT_SAMPLE}).",
            "Segments with fewer than 10 trades remain flagged 'insufficient_sample_size' and are strictly exploratory.",
            f"Net profit reconciliation vs trade sum residual: ${pnl_attr.reconciliation_residual:+.2f} ({'exact within rounding tolerance' if pnl_attr.reconciled_exactly else 'discrepancy flagged'}).",
        ]
        if not raw_candles:
            stat_notes.append(
                "Local candle cache for this run window was absent; trade excursion paths and missing snapshots are marked insufficient_data."
            )

        limitations = list(run.limitations or [])
        limitations.append(
            "Explainability attribution diagnoses historical simulated trades deterministically and does not guarantee future out-of-sample performance."
        )
        if run.config.symbol.upper() in ("XAUUSD", "XAGUSD"):
            limitations.append(
                "Precious metals historical series (XAUUSD/XAGUSD) reflect stored provider bars (commonly COMEX futures proxies GC=F/SI=F) unless explicitly configured for spot."
            )
        if asset_class == "US_EQUITY":
            limitations.append(
                "Dynamic top-20 mega-cap equity universe reflects current constituents; historical multi-year runs inherit survivorship selection effects."
            )

        diagnosis = StrategyDiagnosis(
            run_id=run.run_id,
            symbol=run.config.symbol,
            asset_class=asset_class,
            strategy_type=run.config.strategy_type,
            strategy_version=run.config.strategy_version,
            timeframe=run.config.timeframe,
            generated_at=datetime.now(timezone.utc).isoformat(),
            data_coverage=dict(run.data_coverage or {}),
            health_status=health,  # type: ignore[arg-type]
            headline=headline,
            pnl_attribution=pnl_attr,
            win_loss_comparison=win_loss,
            main_drivers=drivers,
            regime_performance=segments["regime"],
            directional_performance=segments["direction"],
            exit_reason_performance=segments["exit_reason"],
            holding_bucket_performance=segments["holding_bucket"],
            time_session_performance=segments["session"],
            hour_performance=segments["hour"],
            weekday_performance=segments["weekday"],
            month_performance=segments["month"],
            entry_exit_quality=entry_exit_quality,
            weaknesses=weaknesses,
            improvement_hypotheses=hypotheses,
            statistical_notes=stat_notes,
            limitations=limitations,
        )
        return diagnosis, explanations

    def explain_run(
        self,
        run_id: str,
        candles_override: Optional[Sequence[ForexCandle]] = None,
        force_refresh: bool = False,
    ) -> Optional[Tuple[StrategyDiagnosis, List[TradeExplanation]]]:
        """Retrieves cached explainability or computes and persists it reproducibly."""
        run = self.repository.get_run(run_id)
        if run is None:
            return None

        if not force_refresh and candles_override is None:
            cached = self.repository.get_explainability(run_id)
            if cached is not None:
                diag_dict, trade_dicts = cached
                try:
                    return (
                        StrategyDiagnosis(**diag_dict),
                        [TradeExplanation(**td) for td in trade_dicts],
                    )
                except Exception as exc:
                    logger.warning(f"Cached explainability schema mismatch for {run_id}, recomputing: {exc}")

        diag, exps = self.compute_bundle(run, candles=candles_override)
        self.repository.save_explainability(
            run_id=run_id,
            diagnosis_dict=diag.model_dump(),
            trade_explanations=[e.model_dump() for e in exps],
        )
        return diag, exps

    def get_diagnostics(self, run_id: str) -> Optional[StrategyDiagnosis]:
        bundle = self.explain_run(run_id)
        return bundle[0] if bundle else None

    def get_attribution(self, run_id: str) -> Optional[BacktestAttributionResponse]:
        diag = self.get_diagnostics(run_id)
        if diag is None:
            return None
        return BacktestAttributionResponse(
            run_id=diag.run_id,
            symbol=diag.symbol,
            strategy_type=diag.strategy_type,
            strategy_version=diag.strategy_version,
            timeframe=diag.timeframe,
            generated_at=diag.generated_at,
            health_status=diag.health_status,
            headline=diag.headline,
            pnl_attribution=diag.pnl_attribution,
            main_drivers=diag.main_drivers,
            win_loss_comparison=diag.win_loss_comparison,
            entry_exit_quality=diag.entry_exit_quality,
            statistical_notes=diag.statistical_notes,
        )

    def get_trade_detail(self, run_id: str, trade_id: int) -> Optional[TradeExplanation]:
        bundle = self.explain_run(run_id)
        if bundle is None:
            return None
        _diag, exps = bundle
        for e in exps:
            if e.trade_id == trade_id:
                return e
        return None

    def list_trades(
        self,
        run_id: str,
        outcome: Optional[str] = None,
        direction: Optional[str] = None,
        regime: Optional[str] = None,
        exit_reason: Optional[str] = None,
        instrument: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        sort_by: str = "entry_time",
        sort_order: str = "asc",
        page: int = 1,
        page_size: int = 50,
    ) -> Optional[TradeExplorerResponse]:
        bundle = self.explain_run(run_id)
        if bundle is None:
            return None
        diag, exps = bundle

        start_dt = parse_utc_timestamp(start_date) if start_date else None
        end_dt = parse_utc_timestamp(end_date) if end_date else None

        filtered: List[TradeExplanation] = []
        for e in exps:
            if outcome and outcome.upper() != "ALL" and e.outcome != outcome.upper():
                continue
            if direction and direction.upper() != "ALL" and e.direction != direction.upper():
                continue
            if regime and regime.upper() != "ALL" and e.entry_evidence.entry_regime.upper() != regime.upper():
                continue
            if exit_reason and exit_reason.lower() != "all":
                if (
                    e.exit_analysis.exit_category.lower() != exit_reason.lower()
                    and exit_reason.lower() not in (e.exit_analysis.raw_exit_reason or "").lower()
                ):
                    continue
            if instrument and instrument.upper() != "ALL" and e.symbol.upper() != instrument.upper():
                continue
            if start_dt is not None:
                ent_dt = parse_utc_timestamp(e.entry_evidence.entry_timestamp)
                if ent_dt and ent_dt < start_dt:
                    continue
            if end_dt is not None:
                ent_dt = parse_utc_timestamp(e.entry_evidence.entry_timestamp)
                if ent_dt and ent_dt > end_dt:
                    continue
            filtered.append(e)

        reverse = sort_order.lower() == "desc"

        def _sort_key(e: TradeExplanation) -> Any:
            if sort_by == "net_pnl":
                return e.attribution.net_pnl
            if sort_by == "return_pct":
                return e.attribution.return_pct
            if sort_by == "mae":
                return e.movement.mae_pct if e.movement.mae_pct is not None else -1.0
            if sort_by == "mfe":
                return e.movement.mfe_pct if e.movement.mfe_pct is not None else -1.0
            if sort_by == "holding_bars":
                return e.holding_bars
            return e.entry_evidence.entry_timestamp

        filtered.sort(key=_sort_key, reverse=reverse)

        safe_size = max(1, min(200, page_size))
        total_filtered = len(filtered)
        total_pages = max(1, (total_filtered + safe_size - 1) // safe_size)
        safe_page = max(1, min(page, total_pages))
        offset = (safe_page - 1) * safe_size
        slice_exps = filtered[offset : offset + safe_size]

        items = [
            TradeExplorerItem(
                run_id=e.run_id,
                trade_id=e.trade_id,
                symbol=e.symbol,
                direction=e.direction,
                outcome=e.outcome,
                entry_timestamp=e.entry_evidence.entry_timestamp,
                exit_timestamp=e.exit_analysis.exit_timestamp,
                entry_price=e.entry_evidence.entry_price,
                exit_price=e.exit_analysis.exit_price,
                entry_fill_price=e.entry_evidence.entry_fill_price,
                exit_fill_price=e.exit_analysis.exit_fill_price,
                holding_bars=e.holding_bars,
                holding_minutes=e.holding_minutes,
                gross_pnl=e.attribution.gross_pnl,
                total_cost=e.attribution.total_cost,
                net_pnl=e.attribution.net_pnl,
                return_pct=e.attribution.return_pct,
                entry_regime=e.entry_evidence.entry_regime,
                exit_regime=e.exit_analysis.exit_regime or e.entry_evidence.entry_regime,
                exit_reason=e.exit_analysis.raw_exit_reason,
                exit_category=e.exit_analysis.exit_category,
                mfe_pct=e.movement.mfe_pct,
                mae_pct=e.movement.mae_pct,
                explainability_status=e.explainability_status,
                headline_summary=e.headline_summary,
                evidence_tags=e.evidence_tags,
            )
            for e in slice_exps
        ]

        return TradeExplorerResponse(
            run_id=diag.run_id,
            symbol=diag.symbol,
            strategy_type=diag.strategy_type,
            timeframe=diag.timeframe,
            total_trades=len(exps),
            filtered_trades=total_filtered,
            page=safe_page,
            page_size=safe_size,
            total_pages=total_pages,
            trades=items,
        )
