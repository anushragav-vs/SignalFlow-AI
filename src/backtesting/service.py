"""
SignalFlow AI - Regime-Aware Strategy Backtesting Service
Orchestrates MarketUniverseRegistry validation, real historical candle retrieval,
causal simulation, baseline comparison, chronological walk-forward validation,
and SQLite persistence completely isolated from live forecasting and trading.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
import threading
from typing import Any, Dict, List, Optional, Sequence
import uuid

from config import config
from src.backtesting.explainability.service import BacktestExplainabilityService
from src.backtesting.models import BacktestRunConfig, BacktestRunSummary
from src.backtesting.repository import BacktestRepository
from src.backtesting.simulator import CausalExecutionSimulator
from src.backtesting.strategies import build_strategy, list_strategy_metadata
from src.backtesting.validation import BacktestValidator
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.yahoo_forex import YahooForexProvider
from src.market_regime.models import VALID_REGIME_TIMEFRAMES
from src.market_universe.registry import MarketUniverseRegistry, market_universe_registry

logger = logging.getLogger(__name__)

_TIMEFRAME_YAHOO_RANGES: Dict[str, str] = {
    "5m": "60d",
    "15m": "60d",
    "1h": "3mo",
    "4h": "3mo",
    "1D": "2y",
}


class BacktestService:
    """Facade managing Strategy Backtesting runs, validation, and reproducible persistence."""

    def __init__(
        self,
        candle_store: Optional[ForexCandleStore] = None,
        registry: Optional[MarketUniverseRegistry] = None,
        repository: Optional[BacktestRepository] = None,
        market_provider: Optional[YahooForexProvider] = None,
        allow_network_fetch: bool = True,
        db_path: Optional[str] = None,
    ):
        resolved_db = db_path or config.sqlite_db_path
        self.candle_store = candle_store or ForexCandleStore(db_path=resolved_db)
        self.registry = registry or market_universe_registry
        self.repository = repository or BacktestRepository(db_path=resolved_db)
        self.market_provider = market_provider or YahooForexProvider()
        self.allow_network_fetch = allow_network_fetch

        self.simulator = CausalExecutionSimulator()
        self.validator = BacktestValidator(simulator=self.simulator)
        self.explainability = BacktestExplainabilityService(
            repository=self.repository,
            candle_store=self.candle_store,
        )
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="backtest-worker")
        self._run_lock = threading.Lock()

    def _validate_symbol(self, symbol: str) -> str:
        norm = self.registry.normalize_symbol(symbol)
        if not norm or not self.registry.is_supported(norm):
            raise ValueError(
                f"Unsupported instrument '{symbol}'. Active universe contains only "
                f"{self.registry.get_all_supported_symbols()}."
            )
        return norm

    def _validate_config(self, cfg: BacktestRunConfig) -> BacktestRunConfig:
        norm_sym = self._validate_symbol(cfg.symbol)
        if cfg.timeframe not in VALID_REGIME_TIMEFRAMES:
            raise ValueError(
                f"Unsupported timeframe '{cfg.timeframe}'. Must be one of {VALID_REGIME_TIMEFRAMES}."
            )
        # Validate strategy construction early
        build_strategy(cfg.strategy_type, cfg.parameters)
        if cfg.parameters.fast_period >= cfg.parameters.slow_period:
            raise ValueError(
                f"fast_period ({cfg.parameters.fast_period}) must be strictly smaller than slow_period ({cfg.parameters.slow_period})."
            )
        return cfg.model_copy(update={"symbol": norm_sym})

    def _load_candles(
        self,
        symbol: str,
        timeframe: str,
        refresh: bool = False,
        min_bars: int = 80,
    ) -> List[ForexCandle]:
        cached = self.candle_store.get_candles(symbol, timeframe, limit=30000)
        if self.allow_network_fetch and (refresh or len(cached) < min_bars):
            try:
                rng = _TIMEFRAME_YAHOO_RANGES.get(timeframe, "60d")
                fetched = self.market_provider.get_historical_candles(
                    symbol=symbol,
                    timeframe=timeframe,
                    outputsize=30000,
                    range_override=rng,
                )
                if fetched:
                    self.candle_store.save_candles(fetched)
                    return self.candle_store.get_candles(symbol, timeframe, limit=30000)
            except Exception as exc:
                logger.warning(f"Backtest candle fetch failed for {symbol} ({timeframe}): {exc}")
        return cached

    def _load_robustness_peers(
        self,
        primary_symbol: str,
        timeframe: str,
    ) -> List[tuple[str, str, Sequence[ForexCandle]]]:
        """Loads up to 4 active universe peers strictly from stored/active registry without fabricating."""
        out: List[tuple[str, str, Sequence[ForexCandle]]] = []
        candidates = [s for s in self.registry.get_all_supported_symbols() if s != primary_symbol][:4]
        for sym in candidates:
            inst = self.registry.get_instrument(sym)
            ac = inst.asset_class if inst else "FOREX"
            c_list = self.candle_store.get_candles(sym, timeframe, limit=30000)
            out.append((sym, ac, c_list))
        return out

    def _execute_run(self, run_id: str, run_name: str, cfg: BacktestRunConfig) -> BacktestRunSummary:
        started = self.repository.get_run(run_id) or BacktestRunSummary(
            run_id=run_id,
            name=run_name,
            status="running",
            config=cfg,
        )
        started.status = "running"
        self.repository.save_run(started)

        try:
            inst = self.registry.get_instrument(cfg.symbol)
            asset_class = inst.asset_class if inst else "FOREX"
            candles = self._load_candles(
                symbol=cfg.symbol,
                timeframe=cfg.timeframe,
                refresh=cfg.refresh_market_data,
                min_bars=cfg.regime_config.min_history_bars + 40,
            )

            strategy = build_strategy(cfg.strategy_type, cfg.parameters)
            sim = self.simulator.run(
                candles=candles,
                symbol=cfg.symbol,
                asset_class=asset_class,
                timeframe=cfg.timeframe,
                strategy=strategy,
                execution=cfg.execution,
                regime_config=cfg.regime_config,
                start_date=cfg.start_date,
                end_date=cfg.end_date,
            )

            baseline_metrics = None
            equity_curve = sim.equity_curve
            if sim.status == "completed" and cfg.include_baseline_comparison and cfg.strategy_type != "buy_and_hold_baseline":
                base_sim = self.simulator.run(
                    candles=candles,
                    symbol=cfg.symbol,
                    asset_class=asset_class,
                    timeframe=cfg.timeframe,
                    strategy=build_strategy("buy_and_hold_baseline"),
                    execution=cfg.execution,
                    regime_config=cfg.regime_config,
                    start_date=cfg.start_date,
                    end_date=cfg.end_date,
                )
                baseline_metrics = base_sim.overall_metrics
                # Overlay baseline_equity accurately by timestamp onto equity_curve
                base_map = {pt["timestamp"]: pt["equity"] for pt in base_sim.equity_curve}
                for pt in equity_curve:
                    if pt["timestamp"] in base_map:
                        pt["baseline_equity"] = base_map[pt["timestamp"]]

            validation = None
            if sim.status == "completed":
                validation = self.validator.validate(
                    candles=candles,
                    asset_class=asset_class,
                    cfg=cfg,
                    robustness_loader=(
                        (lambda: self._load_robustness_peers(cfg.symbol, cfg.timeframe))
                        if cfg.run_multi_instrument_robustness
                        else None
                    ),
                )

            methodology = {
                "execution_timing": "Signal computed strictly from completed candle t close and executed at candle t+1 open.",
                "regime_causality": "Every decision uses only historical causal regime features from [0..t] (zero future bars).",
                "cost_model": "Spread + slippage + proportional commission + bar-level overnight swap deducted from net equity.",
                "intrabar_risk": "When both stop-loss and take-profit touch within one bar, stop-loss fills conservatively first.",
                "validation_isolation": "Parameter tuning/sensitivity run strictly on chronological train slices; final test slice is never optimized.",
                "cagr_policy": "Annualized CAGR is omitted (None) whenever backtest span < 30 calendar days.",
            }
            limitations = [
                "Historical OHLCV backtests simulate deterministic bar-open fills and do not capture live order-book depth or flash liquidity gaps.",
                "Intraday Yahoo candle feeds typically cover up to ~60 calendar days; shorter spans limit statistical confidence and suppress CAGR.",
                "Regime-stratified slices with fewer than 10 trades remain flagged as insufficient_sample_size and are strictly exploratory.",
                "Strictly research-only: completely disconnected from SignalFlow AI production forecasts and live trading.",
            ]

            summary = BacktestRunSummary(
                run_id=run_id,
                name=run_name,
                status=sim.status,  # "completed" or "insufficient_data"
                created_at=started.created_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                error_message=None,
                config=cfg,
                resolved_costs=sim.resolved_costs,
                data_coverage=sim.data_coverage,
                overall_metrics=sim.overall_metrics,
                baseline_metrics=baseline_metrics,
                regime_performance=sim.regime_performance,
                equity_curve=equity_curve,
                daily_pnl=sim.daily_pnl,
                drawdown_episodes=sim.drawdown_episodes,
                trades=sim.trades,
                validation=validation,
                warnings=sim.warnings,
                methodology=methodology,
                limitations=limitations,
            )
            self.repository.save_run(summary)
            if summary.status == "completed":
                try:
                    self.explainability.explain_run(run_id, candles_override=candles, force_refresh=True)
                except Exception as exp_exc:
                    logger.warning(f"Explainability precomputation failed for {run_id}: {exp_exc}")
            return summary
        except Exception as exc:
            logger.exception(f"Backtest run {run_id} failed: {exc}")
            failed = BacktestRunSummary(
                run_id=run_id,
                name=run_name,
                status="failed",
                created_at=started.created_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                error_message=str(exc),
                config=cfg,
            )
            self.repository.save_run(failed)
            return failed

    def run_backtest(
        self,
        config_req: BacktestRunConfig,
        async_mode: bool = False,
    ) -> BacktestRunSummary:
        cfg = self._validate_config(config_req)
        run_id = f"bt_{uuid.uuid4().hex[:10]}"
        run_name = (cfg.name or "").strip() or f"{cfg.strategy_type} • {cfg.symbol} ({cfg.timeframe})"
        pending = BacktestRunSummary(
            run_id=run_id,
            name=run_name,
            status="pending" if async_mode else "running",
            created_at=datetime.now(timezone.utc).isoformat(),
            config=cfg,
        )
        self.repository.save_run(pending)
        if async_mode:
            self._executor.submit(self._execute_run, run_id, run_name, cfg)
            return pending
        with self._run_lock:
            return self._execute_run(run_id, run_name, cfg)

    def get_run(self, run_id: str) -> Optional[BacktestRunSummary]:
        return self.repository.get_run(run_id)

    def list_runs(
        self,
        symbol: Optional[str] = None,
        strategy_type: Optional[str] = None,
        limit: int = 25,
    ) -> List[Dict[str, Any]]:
        norm_sym: Optional[str] = None
        if symbol and symbol.upper() != "ALL":
            norm_sym = self._validate_symbol(symbol)
        return self.repository.list_runs(symbol=norm_sym, strategy_type=strategy_type, limit=limit)

    def list_strategies(self) -> List[Dict[str, Any]]:
        return list_strategy_metadata()

    def get_diagnostics(self, run_id: str) -> Any:
        return self.explainability.get_diagnostics(run_id)

    def get_attribution(self, run_id: str) -> Any:
        return self.explainability.get_attribution(run_id)

    def list_trades(self, **kwargs: Any) -> Any:
        return self.explainability.list_trades(**kwargs)

    def get_trade_detail(self, run_id: str, trade_id: int) -> Any:
        return self.explainability.get_trade_detail(run_id, trade_id)

    def explain_run(self, run_id: str, force_refresh: bool = False) -> Any:
        return self.explainability.explain_run(run_id, force_refresh=force_refresh)
