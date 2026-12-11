"""
Portfolio Construction & Risk Analytics Engine Tests
Covers MarketUniverseRegistry validation, leak-free train/test optimization
(Equal Weight, Min Variance, Max Sharpe, Risk Parity), alignment & insufficient-data handling,
risk metrics (VaR/CVaR/Calmar/Sortino/Beta), Euler risk contributions, correlation diagnostics,
causal regime attribution, historical vs hypothetical stress tests, walk-forward validation,
SQLite persistence, and FastAPI endpoints.
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import os
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from fastapi import HTTPException
from scipy.optimize import OptimizeResult

import api as api_module
from src.event_study.benchmark import BenchmarkBar
from src.forex_data.base import ForexCandle
from src.market_universe.models import UniverseInstrument
from src.market_universe.registry import MarketUniverseRegistry
from src.portfolio.models import OptimizationConstraints, PortfolioConfigRequest, StressShockConfig
from src.portfolio.optimizer import solve_portfolio_weights
from src.portfolio.risk import compute_correlation_analytics, compute_risk_contributions_and_concentration
from src.portfolio.service import PortfolioService


def _make_synthetic_candles(
    symbol: str,
    timeframe: str = "1h",
    count: int = 120,
    seed: int = 11,
    drift: float = 0.0002,
    vol: float = 0.004,
    start_price: float = 100.0,
) -> list[ForexCandle]:
    rng = np.random.default_rng(seed)
    start = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
    delta_td = timedelta(days=1) if timeframe == "1D" else timedelta(hours=1)
    candles: list[ForexCandle] = []
    price = start_price
    for i in range(count):
        ts = (start + delta_td * i).strftime("%Y-%m-%dT%H:%M:%SZ")
        ret = float(drift + rng.normal(0.0, vol))
        o = round(price, 5)
        c = round(max(0.01, price * (1.0 + ret)), 5)
        h = round(max(o, c) * (1.0 + abs(float(rng.normal(0.0, vol * 0.25)))), 5)
        l = round(min(o, c) * max(0.5, 1.0 - abs(float(rng.normal(0.0, vol * 0.25)))), 5)
        candles.append(
            ForexCandle(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=ts,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=1000.0 + i,
                provider="synthetic_test",
            )
        )
        price = c
    return candles


class TestPortfolioEngine(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = os.path.join(self.tmp_dir.name, "portfolio_test.db")
        self.service = PortfolioService(db_path=self.db_path, allow_network_fetch=False)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_validation_rejects_unsupported_symbols_and_infeasible_weights(self):
        with self.assertRaises(ValueError):
            self.service.validate_config(PortfolioConfigRequest(symbols=["EURUSD", "INVALID_TICKER"], timeframe="1h"))
        with self.assertRaises(ValueError):
            self.service.validate_config(PortfolioConfigRequest(symbols=["EURUSD"], timeframe="1h"))
        with self.assertRaises(ValueError):
            self.service.validate_config(
                PortfolioConfigRequest(
                    symbols=["EURUSD", "GBPUSD"],
                    timeframe="1h",
                    optimization_method="custom",
                    weights={"EURUSD": 0.4, "GBPUSD": 0.4},
                )
            )
        with self.assertRaises(ValueError):
            self.service.validate_config(
                PortfolioConfigRequest(
                    symbols=["EURUSD", "GBPUSD", "XAUUSD"],
                    timeframe="1h",
                    constraints=OptimizationConstraints(min_weight=0.45, max_weight=0.8),
                )
            )

    def test_optimizers_respect_simplex_bounds_and_risk_parity_balances_risk(self):
        rng = np.random.default_rng(123)
        # Construct 3 series with distinct volatilities: 0.2%, 0.8%, 1.8%
        r1 = rng.normal(0.0001, 0.002, size=100)
        r2 = rng.normal(0.0002, 0.008, size=100)
        r3 = rng.normal(0.0004, 0.018, size=100)
        r_train = np.column_stack([r1, r2, r3])
        syms = ["EURUSD", "XAUUSD", "AAPL"]
        constraints = OptimizationConstraints(min_weight=0.05, max_weight=0.85, covariance_shrinkage=True)

        w_map = {}
        for m in ("equal_weight", "min_variance", "max_sharpe", "risk_parity"):
            out = solve_portfolio_weights(
                method=m,
                symbols=syms,
                return_matrix_train=r_train,
                annualization_factor=252.0,
                constraints=constraints,
            )
            weights = out["weights"]
            self.assertAlmostEqual(sum(weights.values()), 1.0, places=5)
            for v in weights.values():
                self.assertGreaterEqual(v, 0.05 - 1e-5)
                self.assertLessEqual(v, 0.85 + 1e-5)
            w_map[m] = out

        # Minimum variance allocates mostly to lowest-vol asset EURUSD and has lower train vol than Equal Weight
        self.assertGreater(w_map["min_variance"]["weights"]["EURUSD"], w_map["min_variance"]["weights"]["AAPL"])
        self.assertLessEqual(
            w_map["min_variance"]["train_volatility_pct"],
            w_map["equal_weight"]["train_volatility_pct"] + 0.05,
        )

        # Risk Parity equalizes % risk contribution much tighter than Equal Weight
        rc_rp, _ = compute_risk_contributions_and_concentration(
            syms, {s: "FOREX" for s in syms}, w_map["risk_parity"]["weights"], r_train, 252.0
        )
        rc_eq, _ = compute_risk_contributions_and_concentration(
            syms, {s: "FOREX" for s in syms}, w_map["equal_weight"]["weights"], r_train, 252.0
        )
        spread_rp = max(r.risk_contribution_pct for r in rc_rp) - min(r.risk_contribution_pct for r in rc_rp)
        spread_eq = max(r.risk_contribution_pct for r in rc_eq) - min(r.risk_contribution_pct for r in rc_eq)
        self.assertLess(spread_rp, spread_eq)

    def test_no_lookahead_leakage_in_train_optimization_when_future_test_mutated(self):
        syms = ["EURUSD", "GBPUSD", "XAUUSD"]
        base_candles = {
            "EURUSD": _make_synthetic_candles("EURUSD", "1h", 110, seed=1, vol=0.002),
            "GBPUSD": _make_synthetic_candles("GBPUSD", "1h", 110, seed=2, vol=0.005),
            "XAUUSD": _make_synthetic_candles("XAUUSD", "1h", 110, seed=3, vol=0.010),
        }
        for c_list in base_candles.values():
            self.service.candle_store.save_candles(c_list)

        req = PortfolioConfigRequest(
            symbols=syms,
            timeframe="1h",
            optimization_method="max_sharpe",
            train_ratio=0.70,
            save_config=False,
        )
        res_orig = self.service.analyze_portfolio(req)

        # Mutate strictly the final 25 test bars dramatically -> train-fitted weights must be identical!
        mutated_svc = PortfolioService(
            db_path=os.path.join(self.tmp_dir.name, "mutated.db"),
            allow_network_fetch=False,
        )
        for s, c_list in base_candles.items():
            cloned = list(c_list)
            for i in range(len(cloned) - 25, len(cloned)):
                mult = 1.8 if s == "XAUUSD" else 0.6
                new_o = cloned[i].open
                new_c = round(cloned[i].close * mult, 5)
                cloned[i] = replace(
                    cloned[i],
                    close=new_c,
                    high=round(max(new_o, new_c) * 1.01, 5),
                    low=round(min(new_o, new_c) * 0.99, 5),
                )
            mutated_svc.candle_store.save_candles(cloned)
        res_mut = mutated_svc.analyze_portfolio(req)
        self.assertEqual(res_orig.data_coverage.common_observations, res_mut.data_coverage.common_observations)

        self.assertEqual(res_orig.status, "completed")
        self.assertEqual(res_mut.status, "completed")
        for s in syms:
            self.assertAlmostEqual(res_orig.resolved_weights[s], res_mut.resolved_weights[s], places=5)

    def test_insufficient_data_disclosure_never_fabricates_metrics(self):
        for sym, sd in (("EURUSD", 1), ("GBPUSD", 2)):
            self.service.candle_store.save_candles(_make_synthetic_candles(sym, "1h", count=15, seed=sd))
        report = self.service.analyze_portfolio(
            PortfolioConfigRequest(symbols=["EURUSD", "GBPUSD"], timeframe="1h")
        )
        self.assertEqual(report.status, "insufficient_data")
        self.assertIsNone(report.risk_metrics)
        self.assertIn("need >=", report.error_message)

    def test_full_analytics_correlation_regime_stress_and_validation(self):
        # Test 1: Guaranteed offline fixed 4-instrument FX/Metal universe
        for sym, sd, vol in (("EURUSD", 10, 0.005), ("GBPUSD", 11, 0.006), ("XAUUSD", 12, 0.009), ("XAGUSD", 13, 0.012)):
            self.service.candle_store.save_candles(_make_synthetic_candles(sym, "1D", count=120, seed=sd, vol=vol))
        spy_raw = _make_synthetic_candles("SPY", "1D", count=120, seed=14, vol=0.010)
        self.service.benchmark_provider.save_benchmark_bars(
            [
                BenchmarkBar(
                    benchmark_symbol="SPY",
                    timeframe="1D",
                    timestamp=c.timestamp,
                    close=c.close,
                    provider="synthetic_test",
                    retrieved_at="2026-12-06T00:00:00Z",
                )
                for c in spy_raw
            ]
        )

        req = PortfolioConfigRequest(
            name="FX Metals Balanced Stress Test",
            symbols=["EURUSD", "GBPUSD", "XAUUSD", "XAGUSD"],
            timeframe="1D",
            optimization_method="risk_parity",
            rebalance_frequency="weekly",
            transaction_cost_bps=10.0,
            benchmark_symbol="SPY",
            stress_shock=StressShockConfig(
                shock_name="Macro Risk-Off Selloff",
                return_shocks={"XAUUSD": -0.06, "XAGUSD": -0.08},
                uniform_shock_pct=-0.03,
                volatility_multiplier=2.5,
                correlation_shift=0.5,
            ),
        )
        report = self.service.analyze_portfolio(req)
        self.assertEqual(report.status, "completed")
        self.assertIsNotNone(report.risk_metrics)
        self.assertIsNotNone(report.risk_metrics.portfolio_beta)
        self.assertEqual(report.risk_metrics.benchmark_symbol, "SPY")
        # CVaR tail loss must be >= VaR threshold
        self.assertGreaterEqual(report.risk_metrics.cvar_95_pct, report.risk_metrics.var_95_pct)
        self.assertGreaterEqual(report.risk_metrics.cvar_99_pct, report.risk_metrics.var_99_pct)

        # Correlation heatmap matrix symmetry and unity diagonal
        corr_mat = np.asarray(report.correlation.matrix, dtype=float)
        self.assertEqual(corr_mat.shape, (4, 4))
        self.assertTrue(np.allclose(np.diag(corr_mat), 1.0))
        self.assertTrue(np.allclose(corr_mat, corr_mat.T))
        self.assertGreater(len(report.correlation.rolling_series), 0)

        # Optimization comparison includes all 4 core allocators
        opt_methods = {row.method for row in report.optimization_comparison}
        self.assertEqual(opt_methods, {"equal_weight", "min_variance", "max_sharpe", "risk_parity"})

        # All 4 causal market regimes reported
        self.assertEqual(len(report.regime_performance), 4)
        total_regime_bars = sum(r.bar_count for r in report.regime_performance)
        self.assertEqual(total_regime_bars, report.data_coverage.common_observations)

        # Stress tests clearly distinguish historical vs hypothetical
        hist_cases = [s for s in report.stress_tests if s.is_historical]
        hyp_cases = [s for s in report.stress_tests if not s.is_historical]
        self.assertGreaterEqual(len(hist_cases), 2)
        self.assertEqual(len(hyp_cases), 3)

        # Validation covers walk-forward folds, cost sensitivity monotonicity, weight sensitivity, rebalance comparison
        val = report.validation
        self.assertIsNotNone(val)
        self.assertGreaterEqual(len(val.walk_forward_splits), 2)
        cost_returns = [c.total_return_pct for c in val.cost_sensitivity]
        self.assertGreaterEqual(cost_returns[0], cost_returns[-1])
        self.assertEqual(len(val.rebalance_comparison), 4)

        # Persistence roundtrip
        saved_runs = self.service.list_runs()
        self.assertEqual(len(saved_runs), 1)
        loaded = self.service.get_run(report.run_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.run_id, report.run_id)
        configs = self.service.list_configs()
        self.assertEqual(len(configs), 1)
        self.assertTrue(self.service.delete_config(configs[0].portfolio_id))

        # Test 2: Mixed Equity + FX portfolio alignment & automatic SPY Beta via local Registry
        eq_reg = MarketUniverseRegistry()
        eq_reg.update_dynamic_equities([
            UniverseInstrument(
                symbol="AAPL",
                display_name="Apple Inc.",
                asset_class="EQUITY",
                exchange="NASDAQ",
                base_currency="AAPL",
                quote_currency="USD",
                company_name="Apple Inc.",
                aliases=["AAPL"],
                is_active=True,
                is_fixed=False,
                provider_symbols={"canonical": "AAPL", "yahoo": "AAPL"},
                pip_size=0.01,
                pip_decimal=2,
                trading_calendar="US_EQUITIES",
            )
        ])
        svc_eq = PortfolioService(
            candle_store=self.service.candle_store,
            registry=eq_reg,
            repository=self.service.repository,
            benchmark_provider=self.service.benchmark_provider,
            allow_network_fetch=False,
        )
        # Seed AAPL directly in candle_store for isolated clean-DB CI test
        aapl_candles = _make_synthetic_candles("AAPL", "1D", count=100, seed=15, vol=0.014)
        with self.service.candle_store._get_connection() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO forex_candles (
                    symbol, timeframe, timestamp, open, high, low, close, volume, is_complete, provider, asset_class, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.symbol,
                        c.timeframe,
                        c.timestamp,
                        c.open,
                        c.high,
                        c.low,
                        c.close,
                        c.volume,
                        1,
                        c.provider,
                        "EQUITY",
                        "2026-12-06T00:00:00Z",
                    )
                    for c in aapl_candles
                ],
            )
            conn.commit()
        mixed_report = svc_eq.analyze_portfolio(
            PortfolioConfigRequest(symbols=["EURUSD", "AAPL"], timeframe="1D", optimization_method="equal_weight", save_config=False)
        )
        self.assertEqual(mixed_report.status, "completed")
        self.assertEqual(mixed_report.risk_metrics.benchmark_symbol, "SPY")
        self.assertIsNotNone(mixed_report.risk_metrics.portfolio_beta)

    def test_fastapi_portfolio_endpoints_roundtrip_and_errors(self):
        orig_svc = api_module.portfolio_service
        try:
            api_module.portfolio_service = self.service
            for sym, sd in (("EURUSD", 21), ("GBPUSD", 22), ("XAUUSD", 23)):
                self.service.candle_store.save_candles(_make_synthetic_candles(sym, "1h", count=90, seed=sd))

            saved = api_module.post_portfolio_config(
                PortfolioConfigRequest(name="FX Metals Trio", symbols=["EUR/USD", "GBPUSD", "XAUUSD"], timeframe="1h")
            )
            self.assertEqual(saved["symbols"], ["EURUSD", "GBPUSD", "XAUUSD"])

            cfg_list = api_module.get_portfolio_configs()
            self.assertEqual(cfg_list["count"], 1)

            analyzed = api_module.post_portfolio_analyze(
                PortfolioConfigRequest(symbols=["EURUSD", "GBPUSD", "XAUUSD"], timeframe="1h", optimization_method="min_variance")
            )
            self.assertEqual(analyzed["status"], "completed")

            runs = api_module.get_portfolio_runs()
            self.assertEqual(runs["count"], 1)

            detail = api_module.get_portfolio_run_detail(analyzed["run_id"])
            self.assertEqual(detail["run_id"], analyzed["run_id"])

            with self.assertRaises(HTTPException) as ctx400:
                api_module.post_portfolio_analyze(PortfolioConfigRequest(symbols=["BAD_TICKER", "EURUSD"]))
            self.assertEqual(ctx400.exception.status_code, 400)

            with self.assertRaises(HTTPException) as ctx404:
                api_module.get_portfolio_run_detail("pfr_does_not_exist")
            self.assertEqual(ctx404.exception.status_code, 404)

            with self.assertRaises(HTTPException) as ctx400_blank:
                api_module.get_portfolio_run_detail("   ")
            self.assertEqual(ctx400_blank.exception.status_code, 400)

            deleted = api_module.delete_portfolio_config(saved["portfolio_id"])
            self.assertTrue(deleted["deleted"])

            with self.assertRaises(HTTPException) as ctx404_del:
                api_module.delete_portfolio_config("pf_nonexistent")
            self.assertEqual(ctx404_del.exception.status_code, 404)
        finally:
            api_module.portfolio_service = orig_svc

    def test_route_registration_empty_db_and_corrupted_rows(self):
        registered = {
            (r.path, tuple(sorted(r.methods)))
            for r in api_module.app.routes
            if getattr(r, "path", "").startswith("/api/portfolio")
        }
        expected = {
            ("/api/portfolio/configs", ("GET",)),
            ("/api/portfolio/configs", ("POST",)),
            ("/api/portfolio/configs/{portfolio_id}", ("DELETE",)),
            ("/api/portfolio/runs", ("GET",)),
            ("/api/portfolio/runs/{run_id}", ("GET",)),
            ("/api/portfolio/analyze", ("POST",)),
        }
        self.assertTrue(expected.issubset(registered))

        # Empty DB returns cleanly without 404/500
        self.assertEqual(self.service.list_configs(), [])
        self.assertEqual(self.service.list_runs(), [])

        # Invalid date ordering & unknown benchmark fail cleanly
        with self.assertRaises(ValueError):
            self.service.validate_config(
                PortfolioConfigRequest(
                    symbols=["EURUSD", "GBPUSD"],
                    timeframe="1h",
                    start_date="2026-11-10",
                    end_date="2026-11-01",
                )
            )
        with self.assertRaises(ValueError):
            self.service.validate_config(
                PortfolioConfigRequest(
                    symbols=["EURUSD", "GBPUSD"],
                    timeframe="1h",
                    benchmark_symbol="UNKNOWN_BENCH",
                )
            )

        # Corrupted SQLite rows in portfolio_configs / portfolio_runs are skipped without breaking list APIs
        with self.service.repository._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO portfolio_configs (
                    portfolio_id, name, symbols_json, timeframe, optimization_method,
                    weights_json, config_json, created_at, updated_at
                ) VALUES ('pf_corrupt', 'Bad', 'not-json', '1h', 'equal_weight', '{}', '{}', '2026-12-01', '2026-12-01')
                """
            )
            conn.execute(
                """
                INSERT INTO portfolio_runs (
                    run_id, portfolio_id, name, status, symbols_json, timeframe,
                    optimization_method, created_at, report_json
                ) VALUES ('pfr_corrupt', NULL, 'BadRun', 'completed', 'not-json', '1h', 'equal_weight', '2026-12-01', 'bad')
                """
            )
        self.assertEqual(self.service.list_configs(), [])
        self.assertEqual(self.service.list_runs(), [])
        self.assertIsNone(self.service.get_run("pfr_corrupt"))

    def test_optimizer_failure_zero_vol_and_nan_safety(self):
        # Zero-volatility constant series -> optimization fails honestly rather than claiming convergence
        r_const = np.zeros((40, 3), dtype=float)
        res_zero = solve_portfolio_weights(
            method="min_variance",
            symbols=["EURUSD", "GBPUSD", "XAUUSD"],
            return_matrix_train=r_const,
            annualization_factor=252.0,
            constraints=OptimizationConstraints(),
        )
        self.assertFalse(res_zero["solver_converged"])
        self.assertIn("zero-variance", str(res_zero["note"]))

        # NaN/Inf returns exceeding threshold raise clean ValueError
        r_nan = np.full((30, 2), np.nan, dtype=float)
        with self.assertRaises(ValueError):
            solve_portfolio_weights(
                method="max_sharpe",
                symbols=["EURUSD", "GBPUSD"],
                return_matrix_train=r_nan,
                annualization_factor=252.0,
                constraints=OptimizationConstraints(),
            )

        # Service marks report status='failed' when primary SLSQP solver fails or returns NaN weights
        for sym, sd in (("EURUSD", 31), ("GBPUSD", 32), ("XAUUSD", 33)):
            self.service.candle_store.save_candles(_make_synthetic_candles(sym, "1h", count=70, seed=sd))

        failed_opt = OptimizeResult(x=np.array([np.nan, np.nan, np.nan]), fun=np.nan, success=False, message="SLSQP failed")
        with patch("src.portfolio.optimizer.minimize", return_value=failed_opt):
            report = self.service.analyze_portfolio(
                PortfolioConfigRequest(
                    symbols=["EURUSD", "GBPUSD", "XAUUSD"],
                    timeframe="1h",
                    optimization_method="min_variance",
                    save_config=False,
                )
            )
        self.assertEqual(report.status, "failed")
        self.assertIsNone(report.risk_metrics)
        self.assertIn("failed", report.error_message.lower())
