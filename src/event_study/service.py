"""
SignalFlow AI - Historical News Event Study Service
Coordinates news extraction, deduplication, historical market & category-specific
benchmark candle retrieval, causal abnormal return estimation, statistical
validation, persistence, and non-blocking async study execution.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
import threading
from typing import Any, Dict, List, Optional, Sequence
import uuid

from src.database import SignalFlowDatabase
from src.event_study.analyzer import EventStudyAnalyzer
from src.event_study.benchmark import EventStudyBenchmarkProvider
from src.event_study.event_builder import EventStudyBuilder
from src.event_study.models import (
    EVENT_WINDOWS,
    EventReturnObservation,
    EventStudyRunConfig,
    EventStudyRunSummary,
    WINDOW_TO_CANDLE_SPEC,
)
from src.event_study.repository import EventStudyRepository
from src.event_study.returns_calculator import EventReturnsCalculator
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.yahoo_forex import YahooForexProvider
from src.market_universe.registry import MarketUniverseRegistry, market_universe_registry

logger = logging.getLogger(__name__)

_WINDOW_YAHOO_RANGES: Dict[str, str] = {
    "5m": "60d",
    "15m": "60d",
    "1h": "3mo",
    "1D": "1y",
}


class EventStudyService:
    """
    Production orchestration service for SignalFlow AI's Historical News Event Study
    & Signal Effectiveness Engine (strictly read-only over production news & models).
    """

    def __init__(
        self,
        db: Optional[SignalFlowDatabase] = None,
        candle_store: Optional[ForexCandleStore] = None,
        registry: Optional[MarketUniverseRegistry] = None,
        repository: Optional[EventStudyRepository] = None,
        benchmark_provider: Optional[EventStudyBenchmarkProvider] = None,
        market_provider: Optional[YahooForexProvider] = None,
        allow_network_fetch: bool = True,
    ):
        self.db = db or SignalFlowDatabase()
        self.candle_store = candle_store or ForexCandleStore(db_path=self.db.db_path)
        self.registry = registry or market_universe_registry
        self.repository = repository or EventStudyRepository(db_path=self.db.db_path)
        self.benchmark_provider = benchmark_provider or EventStudyBenchmarkProvider(db_path=self.db.db_path)
        self.market_provider = market_provider or YahooForexProvider()
        self.allow_network_fetch = allow_network_fetch

        self.builder = EventStudyBuilder(db=self.db, registry=self.registry)
        self.calculator = EventReturnsCalculator()
        self.analyzer = EventStudyAnalyzer()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="event-study-worker")
        self._run_lock = threading.Lock()

    def _validate_symbol(self, symbol: str) -> str:
        norm = self.registry.normalize_symbol(symbol)
        if not norm or not self.registry.is_supported(norm):
            raise ValueError(
                f"Unsupported instrument '{symbol}'. Active universe contains only "
                f"{self.registry.get_all_supported_symbols()}."
            )
        return norm

    def _validate_config(self, cfg: EventStudyRunConfig) -> EventStudyRunConfig:
        norm_symbols: Optional[List[str]] = None
        if cfg.symbols:
            norm_symbols = []
            for s in cfg.symbols:
                norm = self._validate_symbol(s)
                if norm not in norm_symbols:
                    norm_symbols.append(norm)

        invalid_w = [w for w in cfg.windows if w not in EVENT_WINDOWS]
        if invalid_w:
            raise ValueError(f"Unsupported event window(s) {invalid_w}. Must be subset of {EVENT_WINDOWS}.")

        return cfg.model_copy(update={"symbols": norm_symbols})

    def _load_asset_candles(
        self,
        symbol: str,
        timeframe: str,
        refresh: bool = False,
    ) -> List[ForexCandle]:
        cached = self.candle_store.get_candles(symbol, timeframe, limit=20000)
        should_fetch = self.allow_network_fetch and (refresh or len(cached) < 20)
        if should_fetch:
            try:
                rng = _WINDOW_YAHOO_RANGES.get(timeframe, "60d")
                fetched = self.market_provider.get_historical_candles(
                    symbol=symbol,
                    timeframe=timeframe,
                    outputsize=20000,
                    range_override=rng,
                )
                if fetched:
                    self.candle_store.save_candles(fetched)
                    return self.candle_store.get_candles(symbol, timeframe, limit=20000)
            except Exception as exc:
                logger.warning(f"Event study market candle fetch failed for {symbol} ({timeframe}): {exc}")
        return cached

    def _execute_run(self, run_id: str, cfg: EventStudyRunConfig) -> EventStudyRunSummary:
        started_summary = self.repository.get_run(run_id) or EventStudyRunSummary(
            run_id=run_id,
            status="running",
            config=cfg,
        )
        started_summary.status = "running"
        self.repository.create_or_update_run(started_summary)

        try:
            events = self.builder.build_events(
                symbols=cfg.symbols,
                sentiments=cfg.sentiments,
                min_confidence=cfg.min_confidence,
                start_date=cfg.start_date,
                end_date=cfg.end_date,
                deduplicate=cfg.deduplicate_events,
                dedup_overlap_hours=cfg.dedup_overlap_hours,
                include_inferred_tickers=cfg.include_inferred_tickers,
            )

            # Collect unique (symbol, timeframe) and (asset_class, timeframe) pairs needed
            sym_tfs = {
                (ev.canonical_symbol, WINDOW_TO_CANDLE_SPEC[w][0])
                for ev in events
                for w in cfg.windows
            }
            candles_cache: Dict[tuple, List[ForexCandle]] = {}
            for sym, tf in sorted(sym_tfs):
                candles_cache[(sym, tf)] = self._load_asset_candles(sym, tf, refresh=cfg.refresh_market_data)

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

            observations: List[EventReturnObservation] = []
            for ev in events:
                for w in cfg.windows:
                    tf = WINDOW_TO_CANDLE_SPEC[w][0]
                    c_list = candles_cache.get((ev.canonical_symbol, tf), [])
                    b_sym, b_bars = bench_cache.get((ev.asset_class, tf), (None, []))
                    obs = self.calculator.compute_observation(
                        event=ev,
                        window=w,
                        candles=c_list,
                        benchmark_symbol=b_sym,
                        benchmark_bars=b_bars,
                        methodology=cfg.benchmark_methodology,
                    )
                    observations.append(obs)

            if observations:
                self.repository.save_events(run_id, observations)

            analysis = self.analyzer.analyze(observations)
            active_syms = self.registry.get_all_supported_symbols()
            covered_syms = sorted({o.canonical_symbol for o in observations if o.data_status == "valid"})

            final_summary = EventStudyRunSummary(
                run_id=run_id,
                status="completed",
                created_at=started_summary.created_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                error_message=None,
                config=cfg,
                methodology=analysis["methodology"],
                limitations=analysis["limitations"],
                overall_summary=analysis["overall_summary"],
                window_summaries=analysis["window_summaries"],
                car_series=analysis["car_series"],
                breakdowns=analysis["breakdowns"],
                universe_coverage={
                    "active_universe_count": len(active_syms),
                    "instruments_with_events": sorted({ev.canonical_symbol for ev in events}),
                    "instruments_with_valid_returns": covered_syms,
                    "raw_matched_events": len(events),
                    "independent_events": sum(1 for ev in events if ev.is_primary_in_group),
                },
            )
            self.repository.create_or_update_run(final_summary)
            return final_summary
        except Exception as exc:
            logger.exception(f"Event study run {run_id} failed: {exc}")
            failed = EventStudyRunSummary(
                run_id=run_id,
                status="failed",
                created_at=started_summary.created_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                error_message=str(exc),
                config=cfg,
            )
            self.repository.create_or_update_run(failed)
            return failed

    def run_study(
        self,
        config_req: Optional[EventStudyRunConfig] = None,
        async_mode: bool = False,
    ) -> EventStudyRunSummary:
        """
        Executes (synchronously or asynchronously on worker pool) a full Historical
        News Event Study and persists reproducible outputs.
        """
        cfg = self._validate_config(config_req or EventStudyRunConfig())
        run_id = f"es_{uuid.uuid4().hex[:10]}"
        pending = EventStudyRunSummary(
            run_id=run_id,
            status="pending" if async_mode else "running",
            created_at=datetime.now(timezone.utc).isoformat(),
            config=cfg,
        )
        self.repository.create_or_update_run(pending)

        if async_mode:
            self._executor.submit(self._execute_run, run_id, cfg)
            return pending

        with self._run_lock:
            return self._execute_run(run_id, cfg)

    def get_run(self, run_id: str) -> Optional[EventStudyRunSummary]:
        return self.repository.get_run(run_id)

    def _resolve_target_run(self, run_id: Optional[str]) -> Optional[EventStudyRunSummary]:
        if run_id:
            return self.repository.get_run(run_id)
        return self.repository.get_latest_run(completed_only=True)

    def get_overview(
        self,
        run_id: Optional[str] = None,
        symbol: Optional[str] = None,
        sentiment: Optional[str] = None,
        window: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        if symbol and symbol.upper() != "ALL":
            symbol = self._validate_symbol(symbol)
        if window and window.upper() != "ALL" and window not in EVENT_WINDOWS:
            raise ValueError(f"Unsupported event window '{window}'. Must be one of {EVENT_WINDOWS}.")

        run = self._resolve_target_run(run_id)
        if run is None:
            return {
                "has_run": False,
                "status": "uninitialized",
                "message": "No Historical News Event Study run persisted yet. Execute POST /api/event-study/run to evaluate historical signals.",
                "active_universe_count": len(self.registry.get_all_supported_symbols()),
                "supported_windows": list(EVENT_WINDOWS),
                "recent_runs": [],
            }

        has_filter = any(
            v is not None and str(v).strip() not in ("", "ALL", "all")
            for v in (symbol, sentiment, window, start_date, end_date)
        )
        if not has_filter or run.status != "completed":
            return {
                "has_run": True,
                "filtered": False,
                **run.model_dump(),
                "recent_runs": self.repository.list_runs(limit=10),
            }

        filtered_obs = self.repository.query_events(
            run_id=run.run_id,
            symbol=symbol,
            sentiment=sentiment,
            window=window,
            start_date=start_date,
            end_date=end_date,
            primary_only=False,
            limit=2000,
        )
        analysis = self.analyzer.analyze(filtered_obs)
        return {
            "has_run": True,
            "filtered": True,
            "run_id": run.run_id,
            "status": run.status,
            "created_at": run.created_at,
            "completed_at": run.completed_at,
            "config": run.config.model_dump(),
            "methodology": analysis["methodology"],
            "limitations": analysis["limitations"],
            "overall_summary": analysis["overall_summary"].model_dump(),
            "window_summaries": {k: v.model_dump() for k, v in analysis["window_summaries"].items()},
            "car_series": analysis["car_series"],
            "breakdowns": {k: [r.model_dump() for r in rows] for k, rows in analysis["breakdowns"].items()},
            "universe_coverage": run.universe_coverage,
            "recent_runs": self.repository.list_runs(limit=10),
        }

    def get_events(
        self,
        run_id: Optional[str] = None,
        symbol: Optional[str] = None,
        sentiment: Optional[str] = None,
        window: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        primary_only: bool = False,
        limit: int = 200,
    ) -> Dict[str, Any]:
        if symbol and symbol.upper() != "ALL":
            symbol = self._validate_symbol(symbol)
        if window and window.upper() != "ALL" and window not in EVENT_WINDOWS:
            raise ValueError(f"Unsupported event window '{window}'. Must be one of {EVENT_WINDOWS}.")

        run = self._resolve_target_run(run_id)
        if run is None:
            return {"run_id": None, "count": 0, "events": []}

        obs = self.repository.query_events(
            run_id=run.run_id,
            symbol=symbol,
            sentiment=sentiment,
            window=window,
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

    def get_performance(
        self,
        run_id: Optional[str] = None,
        symbol: Optional[str] = None,
        sentiment: Optional[str] = None,
        window: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        overview = self.get_overview(
            run_id=run_id,
            symbol=symbol,
            sentiment=sentiment,
            window=window,
            start_date=start_date,
            end_date=end_date,
        )
        if not overview.get("has_run"):
            return overview
        return {
            "has_run": True,
            "run_id": overview["run_id"],
            "status": overview["status"],
            "overall_summary": overview["overall_summary"],
            "breakdowns": overview["breakdowns"],
            "methodology": overview["methodology"],
            "limitations": overview["limitations"],
        }

    def get_instrument_study(
        self,
        symbol: str,
        run_id: Optional[str] = None,
        window: Optional[str] = None,
    ) -> Dict[str, Any]:
        norm_sym = self._validate_symbol(symbol)
        inst = self.registry.get_instrument(norm_sym)
        if window and window.upper() != "ALL" and window not in EVENT_WINDOWS:
            raise ValueError(f"Unsupported event window '{window}'. Must be one of {EVENT_WINDOWS}.")

        overview = self.get_overview(run_id=run_id, symbol=norm_sym, window=window)
        events_resp = self.get_events(run_id=overview.get("run_id"), symbol=norm_sym, window=window, limit=250)
        return {
            "symbol": norm_sym,
            "instrument": inst.model_dump() if inst else None,
            "benchmark_spec": self.benchmark_provider.get_benchmark_spec(inst.asset_class if inst else "FOREX"),
            **overview,
            "events": events_resp.get("events", []),
        }
