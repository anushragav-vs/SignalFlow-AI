"""
SignalFlow AI - Quantitative Trading Platform Test Suite
Verifies candlestick sanitization, causal indicators, persistent drawings, scanner,
versioned declarative strategy builder + Backtesting integration, paper trading
execution & hard risk limits, multi-strategy signal deduplication, trading journal
auto-linking & analytics, and FastAPI router registration.
"""

from datetime import datetime, timedelta, timezone
import tempfile
import unittest

import api
from src.backtesting.service import BacktestService
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.trading_platform.indicators import compute_indicator_series, sanitize_chart_candles
from src.trading_platform.models import (
    ChartDrawingCreate,
    ChartDrawingPoint,
    JournalEntryUpdate,
    PaperAccountCreate,
    PaperOrderRequest,
    PaperRiskLimits,
    RuleCondition,
    RuleGroup,
    ScannerConfigRequest,
    StrategyDefinitionCreate,
)
from src.trading_platform.paper_trading import PaperTradingEngine
from src.trading_platform.repository import TradingPlatformRepository
from src.trading_platform.service import TradingPlatformService


def _make_bars(symbol: str = "EURUSD", timeframe: str = "1h", count: int = 80, vol: float = 0.0):
    t0 = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
    bars = []
    px = 1.1000
    for i in range(count):
        dt = t0 + timedelta(hours=i)
        drift = 0.0005 if i < 50 else -0.0003
        o = px
        c = round(o + drift + (0.0002 if i % 2 == 0 else -0.0001), 5)
        h = round(max(o, c) + 0.0004, 5)
        l = round(min(o, c) - 0.0003, 5)
        bars.append(
            ForexCandle(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                open=o,
                high=h,
                low=l,
                close=c,
                volume=vol,
                is_complete=True,
                provider="synthetic_fixture",
            )
        )
        px = c
    return bars


class TestQuantitativeTradingPlatform(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db_path = self.tmp.name
        self.candle_store = ForexCandleStore(db_path=self.db_path)
        self.bt_svc = BacktestService(
            candle_store=self.candle_store,
            allow_network_fetch=False,
            db_path=self.db_path,
        )
        self.repo = TradingPlatformRepository(db_path=self.db_path)
        self.svc = TradingPlatformService(
            candle_store=self.candle_store,
            backtest_service=self.bt_svc,
            repository=self.repo,
            db_path=self.db_path,
        )

    def test_candlestick_sanitization_and_causal_indicators(self):
        bars = _make_bars("EURUSD", "1h", count=60, vol=0.0)
        # Inject duplicate + invalid bar (high < low)
        dup = bars[5]
        bad = ForexCandle(
            symbol="EURUSD",
            timeframe="1h",
            timestamp="2026-09-05T00:00:00Z",
            open=1.1,
            high=1.09,
            low=1.11,
            close=1.1,
            volume=0.0,
            is_complete=True,
            provider="synthetic_fixture",
        )
        clean, meta = sanitize_chart_candles(list(reversed(bars)) + [dup, bad], timeframe="1h")
        self.assertEqual(len(clean), 60)
        self.assertEqual(meta["duplicates_removed"], 1)
        self.assertEqual(meta["invalid_removed"], 1)
        self.assertFalse(meta["has_reliable_volume"])

        series = compute_indicator_series(clean, has_reliable_volume=False)
        # Warmup must stay None, never zero-filled
        self.assertIsNone(series["ema_slow"][0])
        self.assertIsNotNone(series["ema_slow"][-1])
        self.assertIsNotNone(series["rsi_14"][-1])
        self.assertIsNotNone(series["macd_signal"][-1])
        self.assertIsNotNone(series["bb_upper"][-1])
        self.assertIsNotNone(series["atr_14"][-1])
        # Zero-volume FX must NOT fabricate VWAP
        self.assertIsNone(series["vwap"][-1])

        # With real positive volume (equities), VWAP is computed
        eq_bars = _make_bars("AAPL", "1h", count=60, vol=15000.0)
        eq_series = compute_indicator_series(eq_bars, has_reliable_volume=True)
        self.assertIsNotNone(eq_series["vwap"][-1])

    def test_chart_series_drawings_and_scanner(self):
        self.candle_store.save_candles(_make_bars("EURUSD", "1h", count=80, vol=0.0))
        chart = self.svc.get_chart_series("EURUSD", "1h", limit=100)
        self.assertEqual(chart["symbol"], "EURUSD")
        self.assertEqual(len(chart["bars"]), 80)

        with self.assertRaises(ValueError):
            self.svc.get_chart_series("DOGEUSD", "1h")
        with self.assertRaises(ValueError):
            self.svc.get_chart_series("EURUSD", "3m")

        drw = self.svc.create_drawing(
            ChartDrawingCreate(
                symbol="EURUSD",
                timeframe="1h",
                drawing_type="support_resistance",
                label="Major Resistance",
                points=[ChartDrawingPoint(time="2026-09-02T00:00:00Z", price=1.125)],
            )
        )
        self.assertEqual(len(self.repo.list_drawings("EURUSD", "1h")), 1)
        self.assertTrue(self.svc.delete_drawing(drw.drawing_id))
        self.assertEqual(len(self.repo.list_drawings("EURUSD", "1h")), 0)

        scan_res = self.svc.run_scan(
            ScannerConfigRequest(timeframe="1h", symbols=["EURUSD"], conditions=["rsi_overbought", "rsi_oversold", "breakout_high", "momentum_bullish"])
        )
        self.assertEqual(scan_res["instruments_scanned"], 1)
        self.assertIn("disclaimer", scan_res)

    def test_strategy_builder_versioning_and_backtest_reuse(self):
        self.candle_store.save_candles(_make_bars("EURUSD", "1h", count=140, vol=0.0))
        req = StrategyDefinitionCreate(
            name="Test EMA RSI",
            description="Long when EMA fast > EMA slow",
            symbols=["EURUSD"],
            timeframe="1h",
            entry_long=RuleGroup(
                logic="AND",
                conditions=[RuleCondition(left="ema_fast", op="gt", right_field="ema_slow")],
            ),
            exit_long=RuleGroup(
                logic="OR",
                conditions=[RuleCondition(left="ema_fast", op="lt", right_field="ema_slow")],
            ),
        )
        s1 = self.svc.create_strategy(req)
        self.assertEqual(s1.version, 1)
        s2 = self.svc.update_strategy(s1.strategy_id, req)
        self.assertEqual(s2.version, 2)
        self.assertEqual(len(self.svc.list_strategy_versions(s1.strategy_id)), 2)

        bt = self.svc.backtest_custom_strategy(s1.strategy_id, "EURUSD", "1h", initial_capital=10000.0)
        self.assertEqual(bt["status"], "completed")
        self.assertEqual(bt["strategy_version"], 2)
        self.assertIn("overall_metrics", bt)

    def test_paper_trading_risk_limits_pnl_and_journal_auto_link(self):
        self.candle_store.save_candles(_make_bars("EURUSD", "1h", count=80, vol=0.0))
        acc = self.svc.paper.create_account(
            PaperAccountCreate(
                name="Unit Paper Account",
                initial_capital=10000.0,
                risk_limits=PaperRiskLimits(
                    max_risk_per_trade_pct=1.0,
                    max_open_positions=1,
                    daily_loss_limit_pct=5.0,
                    max_drawdown_pct=15.0,
                    max_exposure_pct=100.0,
                ),
            )
        )
        # Excess risk per trade MUST be rejected by hard risk limits
        bad_risk = self.svc.paper.place_order(
            PaperOrderRequest(
                account_id=acc.account_id,
                symbol="EURUSD",
                side="BUY",
                order_type="market",
                quantity=5000.0,
                stop_loss=0.9000,
            )
        )
        self.assertEqual(bad_risk["order"]["status"], "rejected")

        # Valid market buy
        res = self.svc.paper.place_order(
            PaperOrderRequest(
                account_id=acc.account_id,
                symbol="EURUSD",
                side="BUY",
                order_type="market",
                quantity=1000.0,
                notes="Breakout entry",
            )
        )
        self.assertEqual(res["order"]["status"], "filled")
        pos_id = res["position"]["position_id"]

        # Max open positions (1) MUST reject a second open order
        blocked_2 = self.svc.paper.place_order(
            PaperOrderRequest(
                account_id=acc.account_id,
                symbol="EURUSD",
                side="BUY",
                order_type="market",
                quantity=500.0,
            )
        )
        self.assertEqual(blocked_2["order"]["status"], "rejected")

        # Closing reconciles PnL & updates auto-created journal entry
        closed = self.svc.paper.close_position(pos_id, reason="target_hit")
        self.assertEqual(closed["position"]["status"], "closed")
        j = self.svc.list_journal()
        self.assertEqual(j["count"], 1)
        entry = j["entries"][0]
        self.assertTrue(entry["auto_created"])
        self.assertEqual(entry["exit_reason"], "target_hit")

        updated_j = self.svc.update_journal_entry(
            entry["entry_id"],
            JournalEntryUpdate(thesis="Clean momentum setup", tags=["trend", "eurusd"]),
        )
        self.assertEqual(updated_j.thesis, "Clean momentum setup")
        self.assertIn("eurusd", updated_j.tags)

        # Position sizing calculator
        calc = PaperTradingEngine.calculate_position_size(10000.0, 1.0, 1.1000, 1.0950, 1.1150)
        self.assertAlmostEqual(calc["risk_amount_usd"], 100.0, places=2)
        self.assertAlmostEqual(calc["risk_reward_ratio"], 3.0, places=2)

    def test_signals_deduplication_and_routes_registered(self):
        self.candle_store.save_candles(_make_bars("EURUSD", "1h", count=80, vol=0.0))
        r1 = self.svc.signals.generate_signals(timeframe="1h", symbols=["EURUSD"])
        r2 = self.svc.signals.generate_signals(timeframe="1h", symbols=["EURUSD"])
        self.assertGreater(r1["new_signals_created"], 0)
        self.assertEqual(r2["new_signals_created"], 0)  # Deduplicated!

        registered = set(api.app.openapi()["paths"].keys())
        for path in (
            "/api/platform/charts/{symbol}",
            "/api/platform/drawings",
            "/api/platform/scanner/scan",
            "/api/platform/strategies",
            "/api/platform/paper/accounts",
            "/api/platform/paper/orders",
            "/api/platform/risk/position-size",
            "/api/platform/signals",
            "/api/platform/journal",
        ):
            self.assertIn(path, registered)


if __name__ == "__main__":
    unittest.main()
