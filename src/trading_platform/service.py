"""
SignalFlow AI - Unified Quantitative Trading Platform Service Facade
Coordinates Candlestick Charting & Indicators, Drawings, Market Scanner, Declarative
Strategy Builder (integrated into Backtesting Lab), Paper Trading & Risk Engine,
Multi-Strategy Signals, and Trading Journal.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from config import config
from src.backtesting.models import BacktestRunConfig, ExecutionConfig
from src.backtesting.service import BacktestService
from src.forex_data.candle_store import ForexCandleStore
from src.market_regime.service import MarketRegimeService
from src.market_universe.registry import MarketUniverseRegistry, market_universe_registry
from src.trading_platform.indicators import compute_indicator_series, sanitize_chart_candles
from src.trading_platform.journal import compute_journal_analytics
from src.trading_platform.models import (
    ChartDrawing,
    ChartDrawingCreate,
    JournalEntryUpdate,
    PaperAccountCreate,
    PaperOrderRequest,
    SUPPORTED_CHART_TIMEFRAMES,
    SavedScannerConfig,
    ScannerConfigRequest,
    StrategyDefinition,
    StrategyDefinitionCreate,
    TradingJournalEntry,
    utc_now_iso,
)
from src.trading_platform.paper_trading import PaperTradingEngine
from src.trading_platform.repository import TradingPlatformRepository
from src.trading_platform.scanner import QuantitativeMarketScanner
from src.trading_platform.signals import MultiStrategySignalEngine
from src.trading_platform.strategy_engine import DeclarativeRuleStrategy


class TradingPlatformService:
    def __init__(
        self,
        candle_store: Optional[ForexCandleStore] = None,
        registry: Optional[MarketUniverseRegistry] = None,
        regime_service: Optional[MarketRegimeService] = None,
        backtest_service: Optional[BacktestService] = None,
        repository: Optional[TradingPlatformRepository] = None,
        db_path: Optional[str] = None,
    ):
        resolved_db = db_path or config.sqlite_db_path
        self.candle_store = candle_store or ForexCandleStore(db_path=resolved_db)
        self.registry = registry or market_universe_registry
        self.repository = repository or TradingPlatformRepository(db_path=resolved_db)
        self.regime_service = regime_service
        self.backtest_service = backtest_service
        self.scanner = QuantitativeMarketScanner(
            candle_store=self.candle_store,
            registry=self.registry,
            regime_service=self.regime_service,
        )
        self.paper = PaperTradingEngine(
            repository=self.repository,
            candle_store=self.candle_store,
            registry=self.registry,
        )
        self.signals = MultiStrategySignalEngine(
            repository=self.repository,
            candle_store=self.candle_store,
            registry=self.registry,
        )

    # ---- Professional Candlestick Charts & Drawings ----
    def get_chart_series(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 400,
    ) -> Dict[str, Any]:
        norm_sym = self.registry.normalize_symbol(symbol)
        if not norm_sym or not self.registry.is_supported(norm_sym):
            raise ValueError(f"Unsupported instrument '{symbol}'. Active universe enforces 24 supported symbols.")
        if timeframe not in SUPPORTED_CHART_TIMEFRAMES:
            raise ValueError(f"Unsupported timeframe '{timeframe}'. Provider supports {SUPPORTED_CHART_TIMEFRAMES}.")

        inst = self.registry.get_instrument(norm_sym)
        asset_class = inst.asset_class if inst else "FOREX"
        raw = self.candle_store.get_candles(norm_sym, timeframe, limit=max(50, min(2000, limit)))
        clean, meta = sanitize_chart_candles(raw, timeframe=timeframe)
        series = compute_indicator_series(clean, has_reliable_volume=meta["has_reliable_volume"])

        bars = []
        for idx, c in enumerate(clean):
            try:
                ep = int(datetime.fromisoformat(c.timestamp.replace("Z", "+00:00")).timestamp())
            except Exception:
                continue
            bars.append(
                {
                    "time": ep,
                    "timestamp": c.timestamp,
                    "open": round(float(c.open), 6),
                    "high": round(float(c.high), 6),
                    "low": round(float(c.low), 6),
                    "close": round(float(c.close), 6),
                    "volume": float(c.volume or 0.0),
                    "ema_fast": series["ema_fast"][idx],
                    "ema_slow": series["ema_slow"][idx],
                    "sma_fast": series["sma_fast"][idx],
                    "sma_slow": series["sma_slow"][idx],
                    "rsi_14": series["rsi_14"][idx],
                    "macd": series["macd"][idx],
                    "macd_signal": series["macd_signal"][idx],
                    "macd_hist": series["macd_hist"][idx],
                    "bb_upper": series["bb_upper"][idx],
                    "bb_middle": series["bb_middle"][idx],
                    "bb_lower": series["bb_lower"][idx],
                    "atr_14": series["atr_14"][idx],
                    "vwap": series["vwap"][idx],
                }
            )

        # Attach trade overlays from open/closed paper positions & recent backtest runs for this symbol
        overlays: List[Dict[str, Any]] = []
        for acc in self.repository.list_paper_accounts_raw():
            for pos in self.repository.list_paper_positions(acc["account_id"]):
                if pos.symbol == norm_sym:
                    overlays.append(
                        {
                            "source": "paper",
                            "id": pos.position_id,
                            "direction": pos.direction,
                            "entry_price": pos.entry_price,
                            "exit_price": pos.close_price,
                            "stop_loss": pos.stop_loss,
                            "take_profit": pos.take_profit,
                            "status": pos.status,
                            "opened_at": pos.opened_at,
                            "closed_at": pos.closed_at,
                        }
                    )

        disclosure = None
        if norm_sym in ("XAUUSD", "XAGUSD"):
            disclosure = "Stored precious metal OHLC bars derive from futures proxy feeds (GC=F / SI=F) unless configured for OTC spot."
        elif asset_class == "US_EQUITY":
            disclosure = "Cached Yahoo Finance bars may reflect delayed entitlements; intraday volume is exchange-reported where available."

        return {
            "symbol": norm_sym,
            "display_name": inst.display_name if inst else norm_sym,
            "asset_class": asset_class,
            "timeframe": timeframe,
            "supported_timeframes": SUPPORTED_CHART_TIMEFRAMES,
            "data_quality": meta,
            "data_disclosure": disclosure,
            "bars": bars,
            "drawings": [d.model_dump() for d in self.repository.list_drawings(norm_sym, timeframe)],
            "trade_overlays": overlays,
        }

    def create_drawing(self, req: ChartDrawingCreate) -> ChartDrawing:
        norm_sym = self.registry.normalize_symbol(req.symbol)
        if not norm_sym or not self.registry.is_supported(norm_sym):
            raise ValueError(f"Unsupported symbol '{req.symbol}'.")
        now = utc_now_iso()
        drawing = ChartDrawing(
            drawing_id=f"drw_{uuid.uuid4().hex[:10]}",
            symbol=norm_sym,
            timeframe=req.timeframe,
            drawing_type=req.drawing_type,
            label=req.label,
            color=req.color,
            points=req.points,
            meta=req.meta,
            version=1,
            created_at=now,
            updated_at=now,
        )
        return self.repository.save_drawing(drawing)

    def delete_drawing(self, drawing_id: str) -> bool:
        return self.repository.delete_drawing(drawing_id)

    # ---- Scanner ----
    def run_scan(self, req: ScannerConfigRequest) -> Dict[str, Any]:
        return self.scanner.scan(req)

    def save_scanner(self, req: ScannerConfigRequest) -> SavedScannerConfig:
        cfg = SavedScannerConfig(scanner_id=f"scn_{uuid.uuid4().hex[:8]}", **req.model_dump())
        return self.repository.save_scanner_config(cfg)

    def list_scanners(self) -> List[SavedScannerConfig]:
        return self.repository.list_scanner_configs()

    def delete_scanner(self, scanner_id: str) -> bool:
        return self.repository.delete_scanner_config(scanner_id)

    # ---- Strategy Builder (Reused by Backtesting, Paper Trading & Signals) ----
    def create_strategy(self, req: StrategyDefinitionCreate) -> StrategyDefinition:
        now = utc_now_iso()
        strat = StrategyDefinition(
            strategy_id=f"str_{uuid.uuid4().hex[:10]}",
            version=1,
            created_at=now,
            updated_at=now,
            **req.model_dump(),
        )
        return self.repository.save_strategy(strat)

    def update_strategy(self, strategy_id: str, req: StrategyDefinitionCreate) -> StrategyDefinition:
        existing = self.repository.get_strategy(strategy_id)
        if not existing:
            raise KeyError(f"Strategy '{strategy_id}' not found.")
        updated = StrategyDefinition(
            strategy_id=strategy_id,
            version=existing.version + 1,
            created_at=existing.created_at,
            updated_at=utc_now_iso(),
            **req.model_dump(),
        )
        return self.repository.save_strategy(updated)

    def list_strategies(self) -> List[StrategyDefinition]:
        return self.repository.list_strategies()

    def delete_strategy(self, strategy_id: str) -> bool:
        return self.repository.delete_strategy(strategy_id)

    def list_strategy_versions(self, strategy_id: str) -> List[Dict[str, Any]]:
        return self.repository.list_strategy_versions(strategy_id)

    def backtest_custom_strategy(
        self,
        strategy_id: str,
        symbol: str,
        timeframe: str = "1h",
        initial_capital: float = 10000.0,
    ) -> Dict[str, Any]:
        """Runs a Strategy Builder definition directly through the existing CausalExecutionSimulator."""
        strat_def = self.repository.get_strategy(strategy_id)
        if not strat_def:
            raise KeyError(f"Strategy '{strategy_id}' not found.")
        norm_sym = self.registry.normalize_symbol(symbol)
        if not norm_sym or not self.registry.is_supported(norm_sym):
            raise ValueError(f"Unsupported symbol '{symbol}'.")
        inst = self.registry.get_instrument(norm_sym)
        ac = inst.asset_class if inst else "FOREX"
        candles = self.candle_store.get_candles(norm_sym, timeframe, limit=5000)
        if not self.backtest_service:
            raise RuntimeError("BacktestService not connected.")
        custom_strat = DeclarativeRuleStrategy(strat_def)
        ex = ExecutionConfig(
            initial_capital=initial_capital,
            position_size_pct=strat_def.risk.position_size_pct,
            sizing_mode=strat_def.risk.position_sizing,
        )
        sim = self.backtest_service.simulator.run(
            candles=candles,
            symbol=norm_sym,
            asset_class=ac,
            timeframe=timeframe,
            strategy=custom_strat,
            execution=ex,
        )
        return {
            "strategy_id": strat_def.strategy_id,
            "strategy_name": strat_def.name,
            "strategy_version": strat_def.version,
            "symbol": norm_sym,
            "timeframe": timeframe,
            "status": sim.status,
            "overall_metrics": sim.overall_metrics.model_dump(),
            "regime_performance": [r.model_dump() for r in sim.regime_performance],
            "equity_curve": sim.equity_curve,
            "trades": [t.model_dump() for t in sim.trades],
            "warnings": sim.warnings,
        }

    # ---- Journal ----
    def list_journal(self, symbol: Optional[str] = None, strategy_id: Optional[str] = None) -> Dict[str, Any]:
        entries = self.repository.list_journal_entries(symbol=symbol, strategy_id=strategy_id)
        return {
            "count": len(entries),
            "analytics": compute_journal_analytics(entries),
            "entries": [e.model_dump() for e in entries],
        }

    def update_journal_entry(self, entry_id: str, req: JournalEntryUpdate) -> TradingJournalEntry:
        entry = self.repository.get_journal_entry(entry_id)
        if not entry:
            raise KeyError(f"Journal entry '{entry_id}' not found.")
        updates = req.model_dump(exclude_none=True)
        for k, v in updates.items():
            setattr(entry, k, v)
        entry.updated_at = utc_now_iso()
        return self.repository.save_journal_entry(entry)

    def create_manual_journal_entry(self, payload: Dict[str, Any]) -> TradingJournalEntry:
        now = utc_now_iso()
        sym = self.registry.normalize_symbol(payload.get("symbol", "EURUSD")) or "EURUSD"
        entry = TradingJournalEntry(
            entry_id=f"je_{uuid.uuid4().hex[:10]}",
            symbol=sym,
            direction="LONG" if str(payload.get("direction", "LONG")).upper() == "LONG" else "SHORT",
            strategy_id=payload.get("strategy_id"),
            entry_price=payload.get("entry_price"),
            exit_price=payload.get("exit_price"),
            realized_pnl=payload.get("realized_pnl"),
            thesis=str(payload.get("thesis", "")),
            entry_reason=str(payload.get("entry_reason", "")),
            exit_reason=str(payload.get("exit_reason", "")),
            observations=str(payload.get("observations", "")),
            mistakes=str(payload.get("mistakes", "")),
            screenshot_url=str(payload.get("screenshot_url", "")),
            tags=list(payload.get("tags", [])),
            auto_created=False,
            created_at=now,
            updated_at=now,
        )
        return self.repository.save_journal_entry(entry)
