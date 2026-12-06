"""
SignalFlow AI - Market Regime & Conditional Signal Analysis Orchestration Service
Enforces the centralized 24-instrument MarketUniverseRegistry, computes and persists
idempotent causal regime timelines from real OHLCV candles, and runs reproducible
conditional Event Study evaluations.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid

from src.database import SignalFlowDatabase
from src.event_study.benchmark import EventStudyBenchmarkProvider
from src.event_study.event_builder import EventStudyBuilder
from src.event_study.models import EVENT_WINDOWS, EventReturnObservation, WINDOW_TO_CANDLE_SPEC
from src.event_study.returns_calculator import EventReturnsCalculator
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.yahoo_forex import YahooForexProvider
from src.market_regime.classifier import RegimeClassifier
from src.market_regime.conditional_analyzer import (
    ConditionalRegimeAnalyzer,
    associate_event_to_pre_event_regime,
    merge_event_return_and_regime,
)
from src.market_regime.features import parse_utc_timestamp
from src.market_regime.models import (
    ConditionalAnalysisConfig,
    ConditionalAnalysisSummary,
    ConditionalEventObservation,
    InstrumentRegimeTimeline,
    REGIME_CATEGORIES,
    RegimeBarObservation,
    RegimeConfig,
    VALID_REGIME_TIMEFRAMES,
)
from src.market_regime.repository import MarketRegimeRepository
from src.market_universe.registry import MarketUniverseRegistry, market_universe_registry

logger = logging.getLogger(__name__)

_TIMEFRAME_YAHOO_RANGES: Dict[str, str] = {
    "5m": "60d",
    "15m": "60d",
    "1h": "3mo",
    "4h": "3mo",
    "1D": "2y",
}


class MarketRegimeService:
    """Production research facade for Market Regime detection & Conditional Event Studies."""

    def __init__(
        self,
        db: Optional[SignalFlowDatabase] = None,
        candle_store: Optional[ForexCandleStore] = None,
        registry: Optional[MarketUniverseRegistry] = None,
        repository: Optional[MarketRegimeRepository] = None,
        benchmark_provider: Optional[EventStudyBenchmarkProvider] = None,
        market_provider: Optional[YahooForexProvider] = None,
        allow_network_fetch: bool = True,
        regime_config: Optional[RegimeConfig] = None,
    ):
        self.db = db or SignalFlowDatabase()
        self.candle_store = candle_store or ForexCandleStore(db_path=self.db.db_path)
        self.registry = registry or market_universe_registry
        self.repository = repository or MarketRegimeRepository(db_path=self.db.db_path)
        self.benchmark_provider = benchmark_provider or EventStudyBenchmarkProvider(db_path=self.db.db_path)
        self.market_provider = market_provider or YahooForexProvider()
        self.allow_network_fetch = allow_network_fetch
        self.regime_config = regime_config or RegimeConfig()

        self.classifier = RegimeClassifier(cfg=self.regime_config)
        self.event_builder = EventStudyBuilder(db=self.db, registry=self.registry)
        self.returns_calculator = EventReturnsCalculator()
        self.conditional_analyzer = ConditionalRegimeAnalyzer()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="regime-worker")
        self._run_lock = threading.Lock()

    def _validate_symbol(self, symbol: str) -> str:
        norm = self.registry.normalize_symbol(symbol)
        if not norm or not self.registry.is_supported(norm):
            raise ValueError(
                f"Unsupported instrument '{symbol}'. Active universe contains only "
                f"{self.registry.get_all_supported_symbols()}."
            )
        return norm

    def _validate_timeframe(self, timeframe: str) -> str:
        if timeframe not in VALID_REGIME_TIMEFRAMES:
            raise ValueError(
                f"Unsupported regime timeframe '{timeframe}'. Must be one of {VALID_REGIME_TIMEFRAMES}."
            )
        return timeframe

    def _load_candles(
        self,
        symbol: str,
        timeframe: str,
        refresh: bool = False,
        min_bars: int = 60,
    ) -> List[ForexCandle]:
        cached = self.candle_store.get_candles(symbol, timeframe, limit=25000)
        if self.allow_network_fetch and (refresh or len(cached) < min_bars):
            try:
                rng = _TIMEFRAME_YAHOO_RANGES.get(timeframe, "60d")
                fetched = self.market_provider.get_historical_candles(
                    symbol=symbol,
                    timeframe=timeframe,
                    outputsize=25000,
                    range_override=rng,
                )
                if fetched:
                    self.candle_store.save_candles(fetched)
                    return self.candle_store.get_candles(symbol, timeframe, limit=25000)
            except Exception as exc:
                logger.warning(f"Regime market candle fetch failed for {symbol} ({timeframe}): {exc}")
        return cached

    def compute_and_persist_timeline(
        self,
        symbol: str,
        timeframe: str = "1h",
        refresh: bool = False,
        cfg: Optional[RegimeConfig] = None,
    ) -> Tuple[InstrumentRegimeTimeline, List[RegimeBarObservation]]:
        """Computes causal regime timeline strictly from real candles and saves idempotently."""
        norm_sym = self._validate_symbol(symbol)
        tf = self._validate_timeframe(timeframe)
        inst = self.registry.get_instrument(norm_sym)
        use_cfg = cfg or self.regime_config
        candles = self._load_candles(norm_sym, tf, refresh=refresh, min_bars=use_cfg.min_history_bars + 20)

        timeline, bar_obs = self.classifier.build_timeline(
            candles=candles,
            symbol=norm_sym,
            display_name=inst.company_name or inst.display_name if inst else norm_sym,
            asset_class=inst.asset_class if inst else "FOREX",
            trading_calendar=inst.trading_calendar if inst else "24x5",
            timeframe=tf,
            cfg=use_cfg,
        )
        self.repository.save_timeline(timeline)
        return timeline, bar_obs

    def get_current_regime(
        self,
        symbol: str,
        timeframe: str = "1h",
        refresh: bool = False,
    ) -> Dict[str, Any]:
        """Returns latest causal regime classification & feature values for an active instrument."""
        timeline, _ = self.compute_and_persist_timeline(symbol=symbol, timeframe=timeframe, refresh=refresh)
        return {
            "symbol": timeline.symbol,
            "display_name": timeline.display_name,
            "asset_class": timeline.asset_class,
            "trading_calendar": timeline.trading_calendar,
            "timeframe": timeline.timeframe,
            "status": timeline.status,
            "calculated_at": timeline.calculated_at,
            "current_regime": timeline.current_regime,
            "current_regime_label": timeline.current_regime_label,
            "current_bar_timestamp": timeline.current_bar_timestamp,
            "current_features": timeline.current_features.model_dump() if timeline.current_features else None,
            "candle_count": timeline.candle_count,
            "classified_bar_count": timeline.classified_bar_count,
            "warmup_bars": timeline.warmup_bars,
            "coverage_start": timeline.coverage_start,
            "coverage_end": timeline.coverage_end,
            "data_warnings": timeline.data_warnings,
        }

    def get_timeline(
        self,
        symbol: str,
        timeframe: str = "1h",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        recalculate: bool = False,
        refresh: bool = False,
    ) -> Dict[str, Any]:
        """Returns full historical regime timeline, intervals, transitions, and distribution."""
        norm_sym = self._validate_symbol(symbol)
        tf = self._validate_timeframe(timeframe)

        persisted = None if (recalculate or refresh) else self.repository.get_timeline(
            norm_sym,
            timeframe=tf,
            start_date=start_date,
            end_date=end_date,
        )
        if persisted is None:
            self.compute_and_persist_timeline(norm_sym, timeframe=tf, refresh=refresh)
            persisted = self.repository.get_timeline(
                norm_sym,
                timeframe=tf,
                start_date=start_date,
                end_date=end_date,
            )

        if persisted is None:
            raise RuntimeError(f"Failed to load regime timeline for {norm_sym} ({tf}).")

        return {
            **persisted.model_dump(),
            "filtered": bool(start_date or end_date),
        }

    def get_distribution(
        self,
        symbol: Optional[str] = None,
        timeframe: str = "1h",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        recalculate: bool = False,
    ) -> Dict[str, Any]:
        """Returns regime distribution for one instrument or across the full 24-instrument universe."""
        tf = self._validate_timeframe(timeframe)
        if symbol and symbol.upper() != "ALL":
            tl = self.get_timeline(
                symbol=symbol,
                timeframe=tf,
                start_date=start_date,
                end_date=end_date,
                recalculate=recalculate,
            )
            return {
                "scope": "instrument",
                "timeframe": tf,
                "symbol": tl["symbol"],
                "status": tl["status"],
                "classified_bar_count": tl["classified_bar_count"],
                "total_transitions": tl["total_transitions"],
                "distribution": tl["distribution"],
                "transition_matrix": tl["transition_matrix"],
                "data_warnings": tl["data_warnings"],
            }

        active_syms = self.registry.get_all_supported_symbols()
        instruments_out: List[Dict[str, Any]] = []
        agg_bars: Dict[str, int] = {r: 0 for r in REGIME_CATEGORIES}
        agg_intervals: Dict[str, int] = {r: 0 for r in REGIME_CATEGORIES}
        agg_duration: Dict[str, float] = {r: 0.0 for r in REGIME_CATEGORIES}
        covered_count = 0

        for sym in active_syms:
            tl = self.get_timeline(
                symbol=sym,
                timeframe=tf,
                start_date=start_date,
                end_date=end_date,
                recalculate=recalculate,
            )
            if tl["status"] == "completed" and tl["classified_bar_count"] > 0:
                covered_count += 1
            for d in tl["distribution"]:
                reg = d["regime"]
                agg_bars[reg] += int(d["bar_count"])
                agg_intervals[reg] += int(d["interval_count"])
                agg_duration[reg] += float(d["total_duration_minutes"])
            pct_map = {d["regime"]: d["pct_time"] for d in tl["distribution"]}
            instruments_out.append(
                {
                    "symbol": tl["symbol"],
                    "display_name": tl["display_name"],
                    "asset_class": tl["asset_class"],
                    "status": tl["status"],
                    "current_regime": tl["current_regime"],
                    "candle_count": tl["candle_count"],
                    "classified_bar_count": tl["classified_bar_count"],
                    "total_transitions": tl["total_transitions"],
                    "coverage_start": tl["coverage_start"],
                    "coverage_end": tl["coverage_end"],
                    "pct_by_regime": pct_map,
                    "data_warnings": tl["data_warnings"],
                }
            )

        total_bars = sum(agg_bars.values())
        agg_dist = [
            {
                "regime": reg,
                "regime_label": reg.replace("_", " ").title(),
                "bar_count": agg_bars[reg],
                "interval_count": agg_intervals[reg],
                "pct_time": round((agg_bars[reg] / total_bars) * 100.0, 2) if total_bars > 0 else 0.0,
                "total_duration_minutes": round(agg_duration[reg], 2),
            }
            for reg in REGIME_CATEGORIES
        ]
        return {
            "scope": "universe",
            "timeframe": tf,
            "active_universe_count": len(active_syms),
            "covered_instruments_count": covered_count,
            "total_classified_bars": total_bars,
            "aggregate_distribution": agg_dist,
            "instruments": instruments_out,
        }

    def _validate_conditional_config(self, cfg: ConditionalAnalysisConfig) -> ConditionalAnalysisConfig:
        norm_symbols: Optional[List[str]] = None
        if cfg.symbols:
            norm_symbols = []
            for s in cfg.symbols:
                norm = self._validate_symbol(s)
                if norm not in norm_symbols:
                    norm_symbols.append(norm)
        tf = self._validate_timeframe(cfg.regime_timeframe)
        invalid_w = [w for w in cfg.windows if w not in EVENT_WINDOWS]
        if invalid_w:
            raise ValueError(f"Unsupported event window(s) {invalid_w}. Must be subset of {EVENT_WINDOWS}.")
        return cfg.model_copy(update={"symbols": norm_symbols, "regime_timeframe": tf})

    def _execute_conditional_run(
        self,
        run_id: str,
        cfg: ConditionalAnalysisConfig,
    ) -> ConditionalAnalysisSummary:
        started = self.repository.get_conditional_run(run_id) or ConditionalAnalysisSummary(
            run_id=run_id,
            status="running",
            config=cfg,
        )
        started.status = "running"
        self.repository.create_or_update_conditional_run(started)

        try:
            events = self.event_builder.build_events(
                symbols=cfg.symbols,
                sentiments=cfg.sentiments,
                min_confidence=cfg.min_confidence,
                start_date=cfg.start_date,
                end_date=cfg.end_date,
                deduplicate=cfg.deduplicate_events,
                dedup_overlap_hours=cfg.dedup_overlap_hours,
                include_inferred_tickers=cfg.include_inferred_tickers,
            )

            event_syms = sorted({ev.canonical_symbol for ev in events})
            # 1. Build causal pre-event regime timelines per instrument
            regime_bars_map: Dict[str, List[RegimeBarObservation]] = {}
            regime_close_dts_map: Dict[str, List[datetime]] = {}
            regime_timelines_meta: Dict[str, Dict[str, Any]] = {}

            for sym in event_syms:
                tl, bars = self.compute_and_persist_timeline(
                    symbol=sym,
                    timeframe=cfg.regime_timeframe,
                    refresh=cfg.refresh_market_data,
                    cfg=cfg.regime_config,
                )
                regime_bars_map[sym] = bars
                regime_close_dts_map[sym] = [
                    dt for dt in (parse_utc_timestamp(b.bar_close_timestamp) for b in bars) if dt is not None
                ]
                regime_timelines_meta[sym] = {
                    "status": tl.status,
                    "classified_bar_count": tl.classified_bar_count,
                    "current_regime": tl.current_regime,
                    "coverage_start": tl.coverage_start,
                    "coverage_end": tl.coverage_end,
                    "warnings": tl.data_warnings,
                }

            # 2. Load post-event asset & benchmark candles reusing Event Study infrastructure
            sym_tfs = {
                (ev.canonical_symbol, WINDOW_TO_CANDLE_SPEC[w][0])
                for ev in events
                for w in cfg.windows
            }
            candles_cache: Dict[tuple, List[ForexCandle]] = {}
            for sym, tf in sorted(sym_tfs):
                candles_cache[(sym, tf)] = self._load_candles(sym, tf, refresh=cfg.refresh_market_data, min_bars=20)

            bench_cache: Dict[tuple, tuple] = {}
            for ev in events:
                ac = ev.asset_class
                needs_series = (
                    (ac == "EQUITY" and cfg.benchmark_methodology in ("category_benchmark", "market_model_ols", "usd_index_adjusted"))
                    or (ac in ("FOREX", "METAL") and cfg.benchmark_methodology in ("usd_index_adjusted", "market_model_ols"))
                )
                if not needs_series:
                    continue
                for w in cfg.windows:
                    tf = WINDOW_TO_CANDLE_SPEC[w][0]
                    if (ac, tf) in bench_cache:
                        continue
                    if self.allow_network_fetch or cfg.refresh_market_data:
                        bench_cache[(ac, tf)] = self.benchmark_provider.get_benchmark_series(
                            asset_class=ac,
                            timeframe=tf,
                            refresh=cfg.refresh_market_data,
                        )
                    else:
                        spec = self.benchmark_provider.get_benchmark_spec(ac)
                        bsym = spec.get("series_symbol") or spec["benchmark_symbol"]
                        bench_cache[(ac, tf)] = (bsym, self.benchmark_provider.load_cached_bars(bsym, tf))

            # 3. Associate each news event strictly to pre-event regime + post-event returns
            conditional_obs: List[ConditionalEventObservation] = []
            for ev in events:
                ev_dt = parse_utc_timestamp(ev.event_timestamp)
                if ev_dt is None:
                    regime_ctx = {"pre_event_regime": "UNAVAILABLE", "regime_status": "invalid_event_timestamp"}
                else:
                    regime_ctx = associate_event_to_pre_event_regime(
                        event_dt=ev_dt,
                        regime_bars=regime_bars_map.get(ev.canonical_symbol, []),
                        regime_close_dts=regime_close_dts_map.get(ev.canonical_symbol, []),
                        max_lag_hours=cfg.max_regime_lag_hours,
                        transition_lookback_hours=cfg.transition_lookback_hours,
                    )

                for w in cfg.windows:
                    tf = WINDOW_TO_CANDLE_SPEC[w][0]
                    c_list = candles_cache.get((ev.canonical_symbol, tf), [])
                    b_sym, b_bars = bench_cache.get((ev.asset_class, tf), (None, []))
                    ret_obs: EventReturnObservation = self.returns_calculator.compute_observation(
                        event=ev,
                        window=w,
                        candles=c_list,
                        benchmark_symbol=b_sym,
                        benchmark_bars=b_bars,
                        methodology=cfg.benchmark_methodology,
                    )
                    conditional_obs.append(
                        merge_event_return_and_regime(
                            event=ev,
                            return_obs=ret_obs,
                            regime_context=regime_ctx,
                            regime_timeframe=cfg.regime_timeframe,
                        )
                    )

            if conditional_obs:
                self.repository.save_conditional_events(run_id, conditional_obs)

            analysis = self.conditional_analyzer.analyze(conditional_obs)
            active_syms = self.registry.get_all_supported_symbols()
            final_summary = ConditionalAnalysisSummary(
                run_id=run_id,
                status="completed",
                created_at=started.created_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                error_message=None,
                config=cfg,
                overall_summary=analysis["overall_summary"],
                window_summaries=analysis["window_summaries"],
                regime_summaries=analysis["regime_summaries"],
                conditional_matrix=analysis["conditional_matrix"],
                instrument_regime_summaries=analysis["instrument_regime_summaries"],
                transition_conditioned_summaries=analysis["transition_conditioned_summaries"],
                transition_statistics=analysis["transition_statistics"],
                regime_coverage_summary={
                    "regime_timeframe": cfg.regime_timeframe,
                    "instruments": regime_timelines_meta,
                },
                universe_coverage={
                    "active_universe_count": len(active_syms),
                    "instruments_with_events": event_syms,
                    "instruments_with_valid_returns": sorted({o.canonical_symbol for o in conditional_obs if o.data_status == "valid"}),
                    "raw_matched_events": len(events),
                    "independent_events": sum(1 for ev in events if ev.is_primary_in_group),
                },
                methodology=analysis["methodology"],
                limitations=analysis["limitations"],
            )
            self.repository.create_or_update_conditional_run(final_summary)
            return final_summary
        except Exception as exc:
            logger.exception(f"Conditional regime analysis run {run_id} failed: {exc}")
            failed = ConditionalAnalysisSummary(
                run_id=run_id,
                status="failed",
                created_at=started.created_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                error_message=str(exc),
                config=cfg,
            )
            self.repository.create_or_update_conditional_run(failed)
            return failed

    def run_conditional_analysis(
        self,
        config_req: Optional[ConditionalAnalysisConfig] = None,
        async_mode: bool = False,
    ) -> ConditionalAnalysisSummary:
        cfg = self._validate_conditional_config(config_req or ConditionalAnalysisConfig())
        run_id = f"mr_{uuid.uuid4().hex[:10]}"
        pending = ConditionalAnalysisSummary(
            run_id=run_id,
            status="pending" if async_mode else "running",
            created_at=datetime.now(timezone.utc).isoformat(),
            config=cfg,
        )
        self.repository.create_or_update_conditional_run(pending)
        if async_mode:
            self._executor.submit(self._execute_conditional_run, run_id, cfg)
            return pending
        with self._run_lock:
            return self._execute_conditional_run(run_id, cfg)

    def get_conditional_run(self, run_id: str) -> Optional[ConditionalAnalysisSummary]:
        return self.repository.get_conditional_run(run_id)

    def list_conditional_runs(self, limit: int = 10) -> List[Dict[str, Any]]:
        return self.repository.list_conditional_runs(limit=limit)

    def get_conditional_overview(
        self,
        run_id: Optional[str] = None,
        symbol: Optional[str] = None,
        sentiment: Optional[str] = None,
        window: Optional[str] = None,
        regime: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        if symbol and symbol.upper() != "ALL":
            symbol = self._validate_symbol(symbol)
        if window and window.upper() != "ALL" and window not in EVENT_WINDOWS:
            raise ValueError(f"Unsupported event window '{window}'. Must be one of {EVENT_WINDOWS}.")
        if regime and regime.upper() != "ALL" and regime.upper() not in REGIME_CATEGORIES:
            raise ValueError(f"Unsupported regime '{regime}'. Must be one of {REGIME_CATEGORIES}.")

        run = (
            self.repository.get_conditional_run(run_id)
            if run_id
            else self.repository.get_latest_conditional_run(completed_only=True)
        )
        if run is None:
            return {
                "has_run": False,
                "status": "uninitialized",
                "message": "No Conditional Market Regime Analysis run persisted yet. Execute POST /api/market-regime/conditional/run.",
                "active_universe_count": len(self.registry.get_all_supported_symbols()),
                "supported_regimes": list(REGIME_CATEGORIES),
                "supported_windows": list(EVENT_WINDOWS),
                "recent_runs": self.repository.list_conditional_runs(limit=10),
            }

        has_filter = any(
            v is not None and str(v).strip() not in ("", "ALL", "all")
            for v in (symbol, sentiment, window, regime, start_date, end_date)
        )
        if not has_filter or run.status != "completed":
            return {
                "has_run": True,
                "filtered": False,
                **run.model_dump(),
                "recent_runs": self.repository.list_conditional_runs(limit=10),
            }

        filtered_obs = self.repository.query_conditional_events(
            run_id=run.run_id,
            symbol=symbol,
            sentiment=sentiment,
            window=window,
            regime=regime,
            start_date=start_date,
            end_date=end_date,
            primary_only=False,
            limit=2000,
        )
        analysis = self.conditional_analyzer.analyze(filtered_obs)
        return {
            "has_run": True,
            "filtered": True,
            "run_id": run.run_id,
            "status": run.status,
            "created_at": run.created_at,
            "completed_at": run.completed_at,
            "config": run.config.model_dump(),
            "overall_summary": analysis["overall_summary"].model_dump(),
            "window_summaries": {k: v.model_dump() for k, v in analysis["window_summaries"].items()},
            "regime_summaries": [r.model_dump() for r in analysis["regime_summaries"]],
            "conditional_matrix": [r.model_dump() for r in analysis["conditional_matrix"]],
            "instrument_regime_summaries": [r.model_dump() for r in analysis["instrument_regime_summaries"]],
            "transition_conditioned_summaries": [r.model_dump() for r in analysis["transition_conditioned_summaries"]],
            "transition_statistics": analysis["transition_statistics"],
            "regime_coverage_summary": run.regime_coverage_summary,
            "universe_coverage": run.universe_coverage,
            "methodology": analysis["methodology"],
            "limitations": analysis["limitations"],
            "recent_runs": self.repository.list_conditional_runs(limit=10),
        }

    def get_conditional_events(
        self,
        run_id: Optional[str] = None,
        symbol: Optional[str] = None,
        sentiment: Optional[str] = None,
        window: Optional[str] = None,
        regime: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        primary_only: bool = False,
        limit: int = 200,
    ) -> Dict[str, Any]:
        if symbol and symbol.upper() != "ALL":
            symbol = self._validate_symbol(symbol)
        if window and window.upper() != "ALL" and window not in EVENT_WINDOWS:
            raise ValueError(f"Unsupported event window '{window}'. Must be one of {EVENT_WINDOWS}.")
        if regime and regime.upper() != "ALL" and regime.upper() not in REGIME_CATEGORIES:
            raise ValueError(f"Unsupported regime '{regime}'. Must be one of {REGIME_CATEGORIES}.")

        run = (
            self.repository.get_conditional_run(run_id)
            if run_id
            else self.repository.get_latest_conditional_run(completed_only=True)
        )
        if run is None:
            return {"run_id": None, "count": 0, "events": []}

        obs = self.repository.query_conditional_events(
            run_id=run.run_id,
            symbol=symbol,
            sentiment=sentiment,
            window=window,
            regime=regime,
            start_date=start_date,
            end_date=end_date,
            primary_only=primary_only,
            limit=limit,
        )
        return {
            "run_id": run.run_id,
            "count": len(obs),
            "events": [o.model_dump() for o in obs],
        }
