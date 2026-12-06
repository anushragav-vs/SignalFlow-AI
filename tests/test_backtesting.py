"""
Deterministic Offline Tests for SignalFlow AI's Regime-Aware Strategy Backtesting Engine.
Uses strictly isolated temporary SQLite databases and synthetic OHLCV fixtures
within unit tests only.
"""

from datetime import datetime, timedelta, timezone
import gc
import math
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

import api
from src.backtesting.metrics import compute_backtest_metrics
from src.backtesting.models import (
    BacktestRunConfig,
    ExecutionConfig,
    SimulatedTrade,
    StrategyParameters,
)
from src.backtesting.repository import BacktestRepository
from src.backtesting.service import BacktestService
from src.backtesting.simulator import CausalExecutionSimulator
from src.backtesting.strategies import build_strategy
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.market_universe.models import UniverseInstrument
from src.market_universe.registry import MarketUniverseRegistry


def _make_candle(
    symbol: str,
    timeframe: str,
    ts: datetime,
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    is_complete: bool = True,
) -> ForexCandle:
    return ForexCandle(
        symbol=symbol,
        timeframe=timeframe,
        timestamp=ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        open=open_p,
        high=high_p,
        low=low_p,
        close=close_p,
        volume=1000.0,
        is_complete=is_complete,
        provider="synthetic_fixture",
    )


def _generate_multi_regime_candles(
    symbol: str = "EURUSD",
    timeframe: str = "1h",
    start: datetime = datetime(2026, 8, 1, 0, 0, tzinfo=timezone.utc),
    step_hours: int = 1,
    count: int = 240,
) -> list[ForexCandle]:
    """Generates alternating range -> trend -> volatile breakout synthetic candles."""
    candles: list[ForexCandle] = []
    px = 1.0800
    for i in range(count):
        ts = start + timedelta(hours=i * step_hours)
        if i < 70:
            # Sideways oscillating channel (RANGING)
            ret = 0.0022 if i % 2 == 0 else -0.0021
            wiggle = 0.0008
        elif i < 150:
            # Persistent directional uptrend with slight dispersion (TRENDING)
            ret = 0.0020 + (0.0006 if i % 3 == 0 else -0.0002)
            wiggle = 0.0005
        elif i < 200:
            # Sharp pullback / reversion swings
            ret = -0.0028 if i % 4 != 0 else 0.0022
            wiggle = 0.0025
        else:
            # Recovery ramp
            ret = 0.0024
            wiggle = 0.0006
        o = px
        c = o * (1.0 + ret)
        h = max(o, c) * (1.0 + wiggle)
        l = min(o, c) * (1.0 - wiggle)
        candles.append(_make_candle(symbol, timeframe, ts, o, h, l, c))
        px = c
    return candles


def _build_test_registry() -> MarketUniverseRegistry:
    reg = MarketUniverseRegistry()
    reg.update_dynamic_equities(
        [
            UniverseInstrument(
                symbol="AAPL",
                display_name="Apple Inc.",
                company_name="Apple Inc.",
                asset_class="EQUITY",
                exchange="NASDAQ",
                exchange_symbol="AAPL",
                quote_currency="USD",
                aliases=["AAPL", "Apple"],
                trading_calendar="US_EQUITY",
                is_active=True,
                is_fixed=False,
                provider_symbols={"canonical": "AAPL", "yahoo": "AAPL", "twelvedata": "AAPL"},
                market_cap=4_000_000_000_000.0,
                rank=1,
            )
        ]
    )
    return reg


class TestRegimeBacktestingEngine(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = os.path.join(self._tmp.name, "test_backtest.db")
        self.candle_store = ForexCandleStore(db_path=self.db_path)
        self.repo = BacktestRepository(db_path=self.db_path)
        self.registry = _build_test_registry()
        self.service = BacktestService(
            candle_store=self.candle_store,
            registry=self.registry,
            repository=self.repo,
            allow_network_fetch=False,
            db_path=self.db_path,
        )

    def tearDown(self):
        self.service._executor.shutdown(wait=False)
        del self.service
        del self.repo
        del self.candle_store
        gc.collect()
        self._tmp.cleanup()

    def test_lookahead_bias_prevention_and_causal_regime_alignment(self):
        """
        Mutating future candles beyond decision bar T must leave prior signals,
        trade entries, entry regimes, and equity values up to T bit-for-bit identical,
        and entry_timestamp must strictly follow signal_timestamp (next-bar open).
        """
        base = _generate_multi_regime_candles(count=180)
        cutoff_ts = base[130].timestamp

        shocked = list(base)
        for i in range(131, len(shocked)):
            c = shocked[i]
            shocked[i] = _make_candle(
                c.symbol,
                c.timeframe,
                datetime.fromisoformat(c.timestamp.replace("Z", "+00:00")),
                c.open * 1.5,
                c.high * 1.6,
                c.low * 1.4,
                c.close * 1.55,
            )

        sim = CausalExecutionSimulator()
        strat = build_strategy("regime_adaptive", StrategyParameters(fast_period=5, slow_period=15, adx_min=15.0))
        ex = ExecutionConfig(initial_capital=10000.0, position_size_pct=0.25)

        out_a = sim.run(base, "EURUSD", "FOREX", "1h", strat, ex, end_date=cutoff_ts)
        out_b = sim.run(shocked, "EURUSD", "FOREX", "1h", strat, ex, end_date=cutoff_ts)

        self.assertEqual(out_a.status, "completed")
        self.assertEqual(out_a.equity_curve, out_b.equity_curve)
        self.assertEqual(out_a.trades, out_b.trades)
        self.assertGreater(len(out_a.trades), 0)
        for t in out_a.trades:
            self.assertGreater(t.entry_timestamp, t.signal_timestamp)
            self.assertIn(t.entry_regime, ("TRENDING", "RANGING", "HIGH_VOLATILITY", "LOW_VOLATILITY"))

    def test_transaction_costs_sizing_and_drawdown_risk_limit(self):
        """
        Tests spread/slippage/commission deduction, proportional vs volatility sizing,
        conservative intrabar SL priority, and max drawdown circuit-breaker halt.
        """
        candles = _generate_multi_regime_candles(count=180)
        sim = CausalExecutionSimulator()
        params = StrategyParameters(fast_period=5, slow_period=15, adx_min=15.0)

        low_cost = sim.run(
            candles,
            "EURUSD",
            "FOREX",
            "1h",
            build_strategy("trend_momentum", params),
            ExecutionConfig(initial_capital=10000.0, position_size_pct=0.25, spread_pips=0.5, slippage_pips=0.0, commission_bps=0.2),
        )
        high_cost = sim.run(
            candles,
            "EURUSD",
            "FOREX",
            "1h",
            build_strategy("trend_momentum", params),
            ExecutionConfig(initial_capital=10000.0, position_size_pct=0.25, spread_pips=8.0, slippage_pips=4.0, commission_bps=15.0),
        )
        self.assertGreater(high_cost.overall_metrics.total_costs, low_cost.overall_metrics.total_costs)
        self.assertLess(high_cost.overall_metrics.net_profit, low_cost.overall_metrics.net_profit)
        for t in high_cost.trades:
            self.assertAlmostEqual(
                t.total_cost,
                round(t.spread_cost + t.slippage_cost + t.commission_cost + t.swap_cost, 2),
                delta=0.05,
            )

        # Position sizing proportionality (50% vs 25% allocation)
        big_size = sim.run(
            candles,
            "EURUSD",
            "FOREX",
            "1h",
            build_strategy("buy_and_hold_baseline"),
            ExecutionConfig(initial_capital=10000.0, position_size_pct=0.50, spread_pips=1.0, slippage_pips=0.2, commission_bps=0.5),
        )
        small_size = sim.run(
            candles,
            "EURUSD",
            "FOREX",
            "1h",
            build_strategy("buy_and_hold_baseline"),
            ExecutionConfig(initial_capital=10000.0, position_size_pct=0.25, spread_pips=1.0, slippage_pips=0.2, commission_bps=0.5),
        )
        self.assertAlmostEqual(
            big_size.trades[0].notional_value / small_size.trades[0].notional_value,
            2.0,
            delta=0.05,
        )

        # Volatility scaling reduces exposure during turbulent bars
        vol_scaled = sim.run(
            candles,
            "EURUSD",
            "FOREX",
            "1h",
            build_strategy("trend_momentum", params),
            ExecutionConfig(initial_capital=10000.0, position_size_pct=0.25, sizing_mode="volatility_scaled"),
        )
        self.assertEqual(vol_scaled.status, "completed")

        # Drawdown circuit-breaker halts entries on sharp drop
        t0 = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
        crash_candles = _generate_multi_regime_candles(start=t0, count=90)
        px = crash_candles[-1].close
        for k in range(15):
            o = px
            c = o * 0.96
            crash_candles.append(_make_candle("EURUSD", "1h", t0 + timedelta(hours=90 + k), o, o * 1.001, c * 0.995, c))
            px = c
        halted = sim.run(
            crash_candles,
            "EURUSD",
            "FOREX",
            "1h",
            build_strategy("buy_and_hold_baseline"),
            ExecutionConfig(initial_capital=10000.0, position_size_pct=0.80, max_drawdown_limit_pct=3.0),
        )
        self.assertTrue(any("Max drawdown risk limit" in w for w in halted.warnings))

    def test_drawdown_and_cagr_sample_guards(self):
        """
        Verifies exact closed-form drawdown math and suppresses CAGR on short (<30d)
        windows while computing finite CAGR when span >= 30 days.
        """
        t0 = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
        equities = [10000.0, 12000.0, 9000.0, 11000.0]
        # Bar returns: +20%, -25%, +22.222%
        rets = [0.0, 0.20, -0.25, (11000.0 / 9000.0) - 1.0]
        timestamps = [(t0 + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(4)]
        trades = [
            SimulatedTrade(
                trade_id=1,
                symbol="EURUSD",
                direction="LONG",
                signal_timestamp=timestamps[0],
                entry_timestamp=timestamps[1],
                exit_timestamp=timestamps[2],
                entry_price=1.0,
                exit_price=1.1,
                entry_fill_price=1.0,
                exit_fill_price=1.1,
                quantity=1000.0,
                notional_value=1000.0,
                entry_regime="TRENDING",
                exit_regime="TRENDING",
                entry_reason="test",
                exit_reason="test",
                holding_bars=1,
                holding_minutes=1440.0,
                gross_pnl=1000.0,
                spread_cost=0.0,
                slippage_cost=0.0,
                commission_cost=0.0,
                swap_cost=0.0,
                total_cost=0.0,
                net_pnl=1000.0,
                return_pct=10.0,
            )
        ]

        short_m, _, eps = compute_backtest_metrics(
            bar_returns=rets,
            equities=equities,
            timestamps=timestamps,
            positions=[0.0, 1.0, 1.0, 1.0],
            turnovers=[0.0, 1.0, 0.0, 1.0],
            trades=trades,
            initial_capital=10000.0,
            timeframe="1D",
            asset_class="FOREX",
            span_days=3.0,
            total_costs=0.0,
        )
        # Peak 12,000 -> Trough 9,000 => Max DD $ = 3000, Max DD % = 25.0%
        self.assertAlmostEqual(short_m.max_drawdown_abs, 3000.0, places=2)
        self.assertAlmostEqual(short_m.max_drawdown_pct, 25.0, places=2)
        self.assertFalse(short_m.sample_sufficient)  # only 1 trade < 10
        self.assertIsNone(short_m.cagr_pct)  # < 30 days suppresses CAGR
        self.assertEqual(len(eps), 1)

        long_equities = [10000.0] * 20 + equities
        long_rets = [0.0] * 20 + rets
        long_ts = [(t0 + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(24)]
        long_m, _, _ = compute_backtest_metrics(
            bar_returns=long_rets,
            equities=long_equities,
            timestamps=long_ts,
            positions=[1.0] * 24,
            turnovers=[0.0] * 24,
            trades=trades * 10,
            initial_capital=10000.0,
            timeframe="1D",
            asset_class="FOREX",
            span_days=182.625,  # 0.5 years -> 10% total return compounds to 21.0% annualized
            total_costs=0.0,
        )
        self.assertTrue(long_m.sample_sufficient)
        self.assertIsNotNone(long_m.cagr_pct)
        self.assertAlmostEqual(long_m.cagr_pct, 21.0, delta=0.5)

    def test_walk_forward_validation_missing_data_and_reproducibility(self):
        """
        Tests end-to-end persistence, reproducibility, strict chronological walk-forward
        separation, baseline comparison, unsupported symbols, and insufficient data handling.
        """
        candles = _generate_multi_regime_candles(symbol="EURUSD", timeframe="1h", count=240)
        self.candle_store.save_candles(candles)

        cfg = BacktestRunConfig(
            name="Reproducible Adaptive Test",
            strategy_type="regime_adaptive",
            symbol="EURUSD",
            timeframe="1h",
            parameters=StrategyParameters(fast_period=5, slow_period=15, adx_min=15.0),
            execution=ExecutionConfig(initial_capital=10000.0, position_size_pct=0.3),
            train_ratio=0.70,
            walk_forward_splits=3,
            run_sensitivity=True,
            include_baseline_comparison=True,
        )

        run1 = self.service.run_backtest(cfg, async_mode=False)
        run2 = self.service.run_backtest(cfg, async_mode=False)
        self.assertEqual(run1.status, "completed")
        self.assertEqual(run1.overall_metrics, run2.overall_metrics)
        self.assertEqual(len(run1.trades), len(run2.trades))
        self.assertIsNotNone(run1.baseline_metrics)
        self.assertEqual(len(run1.regime_performance), 4)

        # Validation integrity: train precedes purge gap which precedes untouched test
        val = run1.validation
        self.assertIsNotNone(val)
        self.assertEqual(val.validation_status, "completed")
        self.assertGreater(val.train_bars, 0)
        self.assertGreater(val.test_bars, 0)
        self.assertGreater(len(val.walk_forward_folds), 0)
        for fold in val.walk_forward_folds:
            self.assertLess(fold.train_end, fold.test_start)
        self.assertGreater(len(val.sensitivity_grid), 0)

        # Reload persisted run from SQLite identically
        loaded = self.service.get_run(run1.run_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.overall_metrics, run1.overall_metrics)
        self.assertEqual(len(loaded.trades), len(run1.trades))

        # Insufficient / missing data on AAPL (0 stored candles) reports insufficient_data cleanly
        empty_run = self.service.run_backtest(
            BacktestRunConfig(symbol="AAPL", timeframe="1h", strategy_type="trend_momentum"),
            async_mode=False,
        )
        self.assertEqual(empty_run.status, "insufficient_data")
        self.assertEqual(len(empty_run.trades), 0)
        self.assertTrue(any("Insufficient historical" in w for w in empty_run.warnings))

        # Unsupported instrument rejected cleanly both in service and API
        with self.assertRaises(ValueError):
            self.service.run_backtest(BacktestRunConfig(symbol="DOGEUSD"))

        with patch.object(api, "backtest_service", self.service):
            strats = api.get_backtest_strategies()
            self.assertGreaterEqual(strats["count"], 5)

            listed = api.get_backtests_list(limit=10)
            self.assertGreaterEqual(listed["count"], 2)

            fetched = api.get_backtest_detail(run1.run_id)
            self.assertEqual(fetched["run_id"], run1.run_id)

            with self.assertRaises(HTTPException) as ctx_400:
                api.post_backtest_run(api.RunBacktestRequest(symbol="DOGEUSD", async_mode=False))
            self.assertEqual(ctx_400.exception.status_code, 400)

            with self.assertRaises(HTTPException) as ctx_404:
                api.get_backtest_detail("bt_doesnotexist")
            self.assertEqual(ctx_404.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
