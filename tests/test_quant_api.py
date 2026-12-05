"""
Phase 4 Tests: Quant Labs Service & FastAPI Endpoints
Tests /api/quant/research/*, /api/quant/performance/*, /api/quant/validation/*
routes, cooldown throttling against accidental duplicate runs, and secret-free responses.
"""

from datetime import datetime, timedelta, timezone
import json
import os
import tempfile
import unittest
import numpy as np

from api import (
    RunExperimentRequest,
    RunPerfBenchmarkRequest,
    get_quant_performance_latency,
    get_quant_performance_resources,
    get_quant_performance_summary,
    get_quant_performance_throughput,
    get_quant_research_ablation,
    get_quant_research_comparisons,
    get_quant_research_experiments,
    get_quant_research_models,
    get_quant_validation_backtests,
    get_quant_validation_data_quality,
    get_quant_validation_drift,
    get_quant_validation_leakage,
    get_quant_validation_prediction_audit,
    get_quant_validation_summary,
    post_quant_performance_benchmark,
    post_quant_research_experiment,
)
from config import config
from src.forex_data.base import ForexCandle
from src.quant_labs.service import QuantLabsService


def _seed_temp_db(db_path: str) -> None:
    svc = QuantLabsService(db_path=db_path)
    start = datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc)
    rng = np.random.default_rng(11)
    candles = []
    p = 1.0950
    for i in range(90):
        ts = (start + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        delta = float(rng.normal(0.0, 0.0005))
        o = round(p, 5)
        c = round(p + delta, 5)
        h = round(max(o, c) + 0.0002, 5)
        l = round(min(o, c) - 0.0002, 5)
        candles.append(ForexCandle("EUR/USD", "15m", ts, o, h, l, c, 120.0, True, "twelvedata"))
        p = c
    svc.candle_store.save_candles(candles)


class TestQuantLabsServiceAndAPI(unittest.TestCase):
    def test_service_end_to_end_and_cooldown_guard(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            db_path = os.path.join(tmpdir, "quant_test.db")
            _seed_temp_db(db_path)

            svc = QuantLabsService(db_path=db_path, cooldown_seconds=10.0)

            # 1. Research Experiment + Cooldown Protection
            exp1 = svc.run_research_experiment(
                symbol="EUR/USD",
                timeframe="15m",
                experiment_mode="comparison",
                model_keys=["naive_baseline", "lightgbm"],
            )
            self.assertEqual(exp1["status"], "completed")
            # Immediate duplicate call must throttle instead of repeating expensive compute
            exp2 = svc.run_research_experiment(
                symbol="EUR/USD",
                timeframe="15m",
                experiment_mode="comparison",
                model_keys=["naive_baseline", "lightgbm"],
            )
            self.assertEqual(exp2["status"], "throttled")
            self.assertGreater(exp2["cooldown_remaining_sec"], 0.0)

            # 2. Validation Summary (data quality, leakage, drift, audit, backtest+cost)
            val = svc.get_validation_summary("EUR/USD", "15m")
            self.assertEqual(val["leakage"]["status"], "PASS")
            self.assertEqual(val["backtest_and_costs"]["status"], "completed")
            cost_sim = val["backtest_and_costs"]["transaction_cost_simulation"]
            self.assertTrue(cost_sim["research_only"])
            self.assertFalse(cost_sim["live_execution_connected"])

            # 3. Performance Summary & Benchmark Cooldown
            perf1 = svc.run_performance_benchmark(candle_count=60, news_count=20)
            self.assertEqual(perf1["status"], "completed")
            perf2 = svc.run_performance_benchmark(candle_count=60, news_count=20)
            self.assertEqual(perf2["status"], "throttled")

    def test_fastapi_quant_endpoints_and_no_secret_exposure(self):
        # Verify all API endpoints execute cleanly even on empty CI checkout or populated local DB
        import api as api_module

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            db_path = os.path.join(tmpdir, "api_ci.db")
            _seed_temp_db(db_path)
            orig_service = api_module.quant_labs_service
            api_module.quant_labs_service = QuantLabsService(db_path=db_path, cooldown_seconds=0.0)
            try:
                models = get_quant_research_models()
                self.assertTrue(models["production_isolated"])
                self.assertEqual(len(models["models"]), 5)

                exps = get_quant_research_experiments(
                    symbol="EUR/USD",
                    timeframe="15m",
                    experiment_type=None,
                    limit=40,
                )
                self.assertIn("experiments", exps)

                cmp_res = get_quant_research_comparisons(symbol="EUR/USD", timeframe="15m")
                self.assertEqual(cmp_res["status"], "completed")

                abl_res = get_quant_research_ablation(symbol="EUR/USD", timeframe="15m")
                self.assertEqual(abl_res["status"], "completed")

                post_exp = post_quant_research_experiment(
                    RunExperimentRequest(symbol="EUR/USD", timeframe="15m", experiment_mode="comparison")
                )
                self.assertIn(post_exp["status"], ("completed", "throttled"))

                dq = get_quant_validation_data_quality(symbol="EUR/USD", timeframe="15m")
                self.assertIn(dq["status"], ("PASS", "WARNING", "FAIL"))

                lk = get_quant_validation_leakage(symbol="EUR/USD", timeframe="15m")
                self.assertEqual(lk["status"], "PASS")

                bt = get_quant_validation_backtests(
                    symbol="EUR/USD",
                    timeframe="15m",
                    spread_pips=1.2,
                    slippage_pips=None,
                    commission_bps=None,
                    swap_daily_bps=None,
                )
                self.assertEqual(bt["status"], "completed")

                dr = get_quant_validation_drift(symbol="EUR/USD", timeframe="15m")
                self.assertIn("drift_status", dr)

                pa = get_quant_validation_prediction_audit(symbol="EUR/USD", limit=50)
                self.assertIn("records", pa)

                val_sum = get_quant_validation_summary(symbol="EUR/USD", timeframe="15m")
                self.assertIn("overall_status", val_sum)

                perf_sum = get_quant_performance_summary()
                self.assertEqual(perf_sum["status"], "available")
                self.assertIn("stages", get_quant_performance_latency())
                self.assertIn("workloads", get_quant_performance_throughput())
                self.assertIn("resources", get_quant_performance_resources())
                post_bench = post_quant_performance_benchmark(
                    RunPerfBenchmarkRequest(candle_count=60, news_count=20)
                )
                self.assertIn(post_bench["status"], ("completed", "throttled"))

                # Verify zero API credentials appear in serialized outputs
                serialized = json.dumps([models, cmp_res, val_sum, perf_sum])
                if config.twelve_data_api_key:
                    self.assertNotIn(config.twelve_data_api_key, serialized)
                if config.gemini_api_key:
                    self.assertNotIn(config.gemini_api_key, serialized)
            finally:
                api_module.quant_labs_service = orig_service
