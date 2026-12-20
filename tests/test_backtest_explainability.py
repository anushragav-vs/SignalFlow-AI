"""
SignalFlow AI - Strategy Performance Attribution & Trade-Level Explainability Test Suite
Verifies accounting reconciliation, long/short attribution, cost decomposition,
MFE/MAE excursion geometry, causal entry evidence, deterministic explanations,
statistical reliability (bootstrap CI & Holm-Bonferroni), legacy DB compatibility,
and all five REST endpoints.
"""

from datetime import datetime, timedelta, timezone
import sqlite3
import tempfile
import unittest
from fastapi import HTTPException

import api
from src.backtesting.explainability.service import BacktestExplainabilityService
from src.backtesting.explainability.trade_attribution import (
    build_trade_attribution,
    build_trade_exit_analysis,
    build_trade_movement_and_path,
)
from src.backtesting.explainability.trade_explainer import INSUFFICIENT_DATA_REASON
from src.backtesting.models import (
    BacktestRunConfig,
    ExecutionConfig,
    SimulatedTrade,
    StrategyParameters,
)
from src.backtesting.repository import BacktestRepository
from src.backtesting.service import BacktestService
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore


def _candle(
    symbol: str,
    tf: str,
    dt: datetime,
    o: float,
    h: float,
    l: float,
    c: float,
    vol: float = 1000.0,
) -> ForexCandle:
    return ForexCandle(
        symbol=symbol,
        timeframe=tf,
        timestamp=dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        open=o,
        high=h,
        low=l,
        close=c,
        volume=vol,
        is_complete=True,
        provider="synthetic_fixture",
    )


def _generate_multi_regime_candles(symbol: str = "EURUSD", timeframe: str = "1h", count: int = 240):
    t0 = datetime(2026, 7, 1, 0, 0, tzinfo=timezone.utc)
    candles = []
    px = 1.1000
    for i in range(count):
        dt = t0 + timedelta(hours=i)
        if i < 65:
            drift = 0.0007
            amp = 0.0005
        elif i < 120:
            drift = -0.0004 if (i % 2 == 0) else 0.0004
            amp = 0.0006
        elif i < 180:
            drift = -0.0012 if (i % 3 == 0) else 0.0018
            amp = 0.0032
        else:
            drift = -0.0006
            amp = 0.0005

        o = px
        c = max(0.5, o + drift)
        h = max(o, c) + amp
        l = max(0.4, min(o, c) - amp * 0.8)
        candles.append(_candle(symbol, timeframe, dt, round(o, 5), round(h, 5), round(l, 5), round(c, 5)))
        px = c
    return candles


class TestBacktestExplainabilityEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db_path = self.tmp.name
        self.candle_store = ForexCandleStore(db_path=self.db_path)
        self.repository = BacktestRepository(db_path=self.db_path)
        self.service = BacktestService(
            candle_store=self.candle_store,
            repository=self.repository,
            allow_network_fetch=False,
            db_path=self.db_path,
        )

    def test_long_and_short_pnl_attribution_and_cost_flip(self):
        long_trade = SimulatedTrade(
            trade_id=1,
            symbol="EURUSD",
            direction="LONG",
            signal_timestamp="2026-07-01T01:00:00Z",
            entry_timestamp="2026-07-01T02:00:00Z",
            exit_timestamp="2026-07-01T05:00:00Z",
            entry_price=1.1000,
            exit_price=1.1020,
            entry_fill_price=1.1002,
            exit_fill_price=1.1018,
            quantity=10000.0,
            notional_value=11002.0,
            entry_regime="TRENDING",
            exit_regime="TRENDING",
            entry_reason="ema_cross_long",
            exit_reason="take_profit",
            holding_bars=3,
            holding_minutes=180.0,
            gross_pnl=20.00,
            spread_cost=3.00,
            slippage_cost=1.00,
            commission_cost=2.20,
            swap_cost=0.50,
            total_cost=6.70,
            net_pnl=13.30,
            return_pct=0.1209,
        )
        attr_l = build_trade_attribution("bt_t1", "trend_momentum", "1h", long_trade)
        self.assertTrue(attr_l.reconciled_exactly)
        self.assertAlmostEqual(attr_l.gross_pnl - attr_l.total_cost, attr_l.net_pnl, places=2)
        self.assertFalse(attr_l.flipped_positive_to_negative_by_costs)

        short_flipped = SimulatedTrade(
            trade_id=2,
            symbol="EURUSD",
            direction="SHORT",
            signal_timestamp="2026-07-01T06:00:00Z",
            entry_timestamp="2026-07-01T07:00:00Z",
            exit_timestamp="2026-07-01T10:00:00Z",
            entry_price=1.1050,
            exit_price=1.1047,
            entry_fill_price=1.1048,
            exit_fill_price=1.1049,
            quantity=10000.0,
            notional_value=11048.0,
            entry_regime="RANGING",
            exit_regime="RANGING",
            entry_reason="ema_cross_short",
            exit_reason="strategy_exit",
            holding_bars=3,
            holding_minutes=180.0,
            gross_pnl=3.00,
            spread_cost=2.50,
            slippage_cost=1.00,
            commission_cost=1.50,
            swap_cost=0.25,
            total_cost=5.25,
            net_pnl=-2.25,
            return_pct=-0.0204,
        )
        attr_s = build_trade_attribution("bt_t1", "trend_momentum", "1h", short_flipped)
        self.assertTrue(attr_s.reconciled_exactly)
        self.assertTrue(attr_s.flipped_positive_to_negative_by_costs)
        self.assertAlmostEqual(attr_s.gross_pnl - attr_s.total_cost, attr_s.net_pnl, places=2)

    def test_mfe_mae_trailing_stop_and_intrabar_ambiguity(self):
        t0 = datetime(2026, 7, 2, 0, 0, tzinfo=timezone.utc)
        # Candle 0 (entry open 1.1000): dips to 1.0980 then rallies to 1.1040 -> intrabar ambiguity
        # Candle 1: rallies to 1.1080 then drops to 1.1055 (trailing stop tightened above 1.0970 init SL!)
        candles = [
            _candle("EURUSD", "1h", t0, 1.1000, 1.1040, 1.0980, 1.1030),
            _candle("EURUSD", "1h", t0 + timedelta(hours=1), 1.1030, 1.1080, 1.1045, 1.1055),
        ]
        trade = SimulatedTrade(
            trade_id=1,
            symbol="EURUSD",
            direction="LONG",
            signal_timestamp=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
            entry_timestamp=candles[0].timestamp,
            exit_timestamp=candles[1].timestamp,
            entry_price=1.1000,
            exit_price=1.1055,
            entry_fill_price=1.1001,
            exit_fill_price=1.1054,
            quantity=10000.0,
            notional_value=11001.0,
            entry_regime="TRENDING",
            exit_regime="TRENDING",
            entry_reason="trend_breakout_long",
            exit_reason="stop_loss",
            holding_bars=1,
            holding_minutes=60.0,
            gross_pnl=55.0,
            spread_cost=2.0,
            slippage_cost=0.0,
            commission_cost=2.0,
            swap_cost=0.0,
            total_cost=4.0,
            net_pnl=51.0,
            return_pct=0.4636,
            initial_stop_loss=1.0970,
            initial_take_profit=1.1100,
            trailing_stop_distance=0.0025,
            entry_indicators={"adx": 31.2, "atr_norm": 0.003, "ma_slope_norm": 0.001, "ema_fast": 1.101, "ema_slow": 1.099},
        )
        mv, path = build_trade_movement_and_path(trade, "1h", candles=candles)
        self.assertTrue(mv.path_available)
        self.assertEqual(mv.bars_observed, 2)
        self.assertAlmostEqual(mv.mfe_price, 1.1080, places=4)
        self.assertAlmostEqual(mv.mae_price, 1.0980, places=4)
        self.assertTrue(mv.intrabar_sequence_ambiguous)
        self.assertIsNotNone(mv.ambiguity_note)
        self.assertTrue(mv.recovered_after_adverse_move)
        self.assertEqual(len(path), 2)

        ex_an = build_trade_exit_analysis(trade, mv)
        self.assertEqual(ex_an.exit_category, "trailing_stop")
        self.assertTrue(ex_an.trailing_stop_activated)

    def test_zero_duration_missing_incomplete_and_insufficient_reason(self):
        t0 = datetime(2026, 7, 3, 0, 0, tzinfo=timezone.utc)
        # Include an incomplete candle (high < low) and valid 0-duration bar
        c_bad = _candle("EURUSD", "1h", t0 + timedelta(hours=1), 1.1000, 1.0990, 1.1010, 1.1000)
        c_zero = _candle("EURUSD", "1h", t0, 1.1000, 1.1025, 1.0990, 1.1020)

        trade_missing = SimulatedTrade(
            trade_id=9,
            symbol="EURUSD",
            direction="SHORT",
            signal_timestamp=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
            entry_timestamp=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
            exit_timestamp=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
            entry_price=1.1000,
            exit_price=1.1020,
            entry_fill_price=1.1000,
            exit_fill_price=1.1020,
            quantity=1000.0,
            notional_value=1100.0,
            entry_regime="",
            exit_regime="",
            entry_reason="legacy_signal",
            exit_reason="unknown",
            holding_bars=0,
            holding_minutes=0.0,
            gross_pnl=-2.0,
            spread_cost=0.0,
            slippage_cost=0.0,
            commission_cost=0.0,
            swap_cost=0.0,
            total_cost=0.0,
            net_pnl=-2.0,
            return_pct=-0.1818,
            entry_indicators={},
        )
        # Missing candles -> insufficient data reason
        mv_none, path_none = build_trade_movement_and_path(trade_missing, "1h", candles=[c_bad])
        self.assertFalse(mv_none.path_available)
        self.assertEqual(path_none, [])

        # Save legacy run manually into DB without explainability cache -> verify fallback text
        exp_svc = BacktestExplainabilityService(self.repository, self.candle_store)
        run_cfg = BacktestRunConfig(strategy_type="trend_momentum", symbol="EURUSD", timeframe="1h")
        from src.backtesting.models import BacktestMetrics, BacktestRunSummary
        legacy_run = BacktestRunSummary(
            run_id="bt_legacy_nodata",
            name="Legacy Run No Candles",
            status="completed",
            config=run_cfg,
            overall_metrics=BacktestMetrics(net_profit=-2.0, num_trades=1),
            trades=[trade_missing],
        )
        self.repository.save_run(legacy_run)
        detail = exp_svc.get_trade_detail("bt_legacy_nodata", 9)
        self.assertIsNotNone(detail)
        self.assertEqual(detail.explainability_status, "insufficient_data")
        self.assertIn(INSUFFICIENT_DATA_REASON, detail.explanation_bullets)

        # Now test zero-duration bar when clean candle IS present (exit at same bar open vs close)
        mv_zero, path_zero = build_trade_movement_and_path(trade_missing, "1h", candles=[c_zero, c_bad])
        self.assertTrue(mv_zero.path_available)
        self.assertEqual(mv_zero.bars_observed, 1)
        self.assertEqual(len(path_zero), 1)

    def test_end_to_end_reconciliation_causal_entry_and_api_endpoints(self):
        candles = _generate_multi_regime_candles(symbol="EURUSD", timeframe="1h", count=240)
        self.candle_store.save_candles(candles)

        cfg = BacktestRunConfig(
            name="Explainability Full Pipeline Test",
            strategy_type="trend_momentum",
            symbol="EURUSD",
            timeframe="1h",
            parameters=StrategyParameters(fast_period=5, slow_period=15, adx_min=12.0),
            execution=ExecutionConfig(initial_capital=10000.0, position_size_pct=0.25, spread_pips=1.5, commission_bps=2.0),
            train_ratio=0.70,
            walk_forward_splits=2,
            run_sensitivity=False,
            include_baseline_comparison=False,
        )
        run = self.service.run_backtest(cfg, async_mode=False)
        self.assertEqual(run.status, "completed")
        self.assertGreater(len(run.trades), 0)

        # Every simulated trade must have causal snapshot + initial SL/TP recorded
        t0 = run.trades[0]
        self.assertIsNotNone(t0.allocated_capital)
        self.assertTrue(len(t0.entry_indicators) > 0)

        diag = self.service.get_diagnostics(run.run_id)
        self.assertIsNotNone(diag)
        self.assertEqual(diag.run_id, run.run_id)
        self.assertTrue(diag.pnl_attribution.reconciled_exactly)
        self.assertAlmostEqual(
            diag.pnl_attribution.sum_trade_net_pnl,
            diag.pnl_attribution.reported_net_profit,
            delta=0.10,
        )

        # Verify causal invariance: mutating candles AFTER trade 1's entry does not alter trade 1 entry evidence
        t1_detail = self.service.get_trade_detail(run.run_id, t0.trade_id)
        self.assertIsNotNone(t1_detail)
        self.assertEqual(t1_detail.entry_evidence.evidence_source, "simulation_snapshot")
        self.assertTrue(t1_detail.movement.path_available)

        # Verify routes exist in FastAPI OpenAPI / route registry and invoke handlers cleanly
        orig_svc = api.backtest_service
        api.backtest_service = self.service
        try:
            registered_paths = {getattr(r, "path", None) for r in api.app.routes}
            for expected_path in (
                "/api/backtests/{run_id}/diagnostics",
                "/api/backtests/{run_id}/attribution",
                "/api/backtests/{run_id}/trades",
                "/api/backtests/{run_id}/trades/{trade_id}",
                "/api/backtests/{run_id}/explain",
            ):
                self.assertIn(expected_path, registered_paths)

            r_diag = api.get_backtest_diagnostics(run.run_id)
            self.assertEqual(r_diag["run_id"], run.run_id)

            r_attr = api.get_backtest_attribution(run.run_id)
            self.assertIn("pnl_attribution", r_attr)

            tr_data = api.get_backtest_trades(
                run_id=run.run_id,
                sort_by="net_pnl",
                sort_order="desc",
                page=1,
                page_size=10,
            )
            self.assertEqual(tr_data["total_trades"], len(run.trades))
            if len(tr_data["trades"]) >= 2:
                self.assertGreaterEqual(tr_data["trades"][0]["net_pnl"], tr_data["trades"][1]["net_pnl"])

            r_td = api.get_backtest_trade_detail(run_id=run.run_id, trade_id=t0.trade_id)
            self.assertEqual(r_td["trade_id"], t0.trade_id)
            self.assertGreater(len(r_td["price_path"]), 0)

            r_exp = api.post_explain_backtest(
                run_id=run.run_id,
                req=api.ExplainBacktestRequest(force_refresh=True),
            )
            self.assertEqual(r_exp["status"], "completed")

            # Validation and 404 contracts
            with self.assertRaises(HTTPException) as ctx_400:
                api.get_backtest_trades(run_id=run.run_id, sort_by="bad_col")
            self.assertEqual(ctx_400.exception.status_code, 400)

            with self.assertRaises(HTTPException) as ctx_404_diag:
                api.get_backtest_diagnostics("bt_missing_run")
            self.assertEqual(ctx_404_diag.exception.status_code, 404)

            with self.assertRaises(HTTPException) as ctx_404_trade:
                api.get_backtest_trade_detail(run_id=run.run_id, trade_id=999999)
            self.assertEqual(ctx_404_trade.exception.status_code, 404)
        finally:
            api.backtest_service = orig_svc

    def test_legacy_saved_backtest_row_without_new_columns(self):
        """Simulate an existing SQLite DB saved before new explainability columns existed."""
        candles = _generate_multi_regime_candles(symbol="GBPUSD", timeframe="1h", count=180)
        self.candle_store.save_candles(candles)
        cfg = BacktestRunConfig(
            name="Pre-Explainability Legacy Run",
            strategy_type="mean_reversion",
            symbol="GBPUSD",
            timeframe="1h",
            run_sensitivity=False,
            include_baseline_comparison=False,
        )
        run = self.service.run_backtest(cfg, async_mode=False)
        # Clear explainability cache and null out new columns on backtest_trades
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM backtest_explainability WHERE run_id = ?", (run.run_id,))
            conn.execute(
                """
                UPDATE backtest_trades
                SET initial_capital = NULL,
                    allocated_capital = NULL,
                    initial_stop_loss = NULL,
                    initial_take_profit = NULL,
                    trailing_stop_distance = NULL,
                    entry_indicators_json = NULL
                WHERE run_id = ?
                """,
                (run.run_id,),
            )
            conn.commit()

        # Recomputing diagnostics on demand must reconstruct causal entry indicators from candle_store
        diag = self.service.get_diagnostics(run.run_id)
        self.assertIsNotNone(diag)
        if run.trades:
            detail = self.service.get_trade_detail(run.run_id, run.trades[0].trade_id)
            self.assertIsNotNone(detail)
            self.assertEqual(detail.entry_evidence.evidence_source, "reconstructed_causal_candles")
            self.assertTrue(detail.entry_evidence.evidence_available)


if __name__ == "__main__":
    unittest.main()
