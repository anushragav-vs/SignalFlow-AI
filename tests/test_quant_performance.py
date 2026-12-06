"""
Phase 3 Tests: Performance Lab
Verifies latency instrumentation (p50/p95/p99/mean/max), throughput calculations,
CPU & memory profiling, O(N+M) news optimization exact mathematical equivalence,
and reproducible benchmark storage.
"""

import importlib.metadata
import subprocess
import unittest
from unittest.mock import patch
import numpy as np

from src.features.news_features import (
    _compute_news_features_legacy,
    compute_news_features_for_series,
)
from src.features.feature_pipeline import NEWS_FEATURE_COLS
from src.features.technical_features import compute_technical_indicators
from src.quant_labs.performance import (
    PerformanceBenchmarkSuite,
    PerformanceProfiler,
    collect_system_environment,
    compute_latency_stats,
)
from src.quant_labs.performance.profiler import (
    generate_benchmark_candles,
    generate_benchmark_signals,
)
from src.quant_labs.storage import QuantLabsStorage


class TestPerformanceLab(unittest.TestCase):
    def setUp(self):
        self.storage = QuantLabsStorage(db_path=":memory:")
        self.profiler = PerformanceProfiler(db_path=":memory:")
        self.suite = PerformanceBenchmarkSuite(storage=self.storage, profiler=self.profiler)

    def test_latency_percentile_stats_and_environment(self):
        stats = compute_latency_stats([1.0, 2.0, 3.0, 4.0, 10.0])
        self.assertEqual(stats["count"], 5)
        self.assertEqual(stats["p50_ms"], 3.0)
        self.assertGreaterEqual(stats["p95_ms"], stats["p50_ms"])
        self.assertGreaterEqual(stats["p99_ms"], stats["p95_ms"])
        self.assertEqual(stats["max_ms"], 10.0)

        env = collect_system_environment()
        self.assertIn("python_version", env)
        self.assertIn("ram_total_gb", env)
        self.assertIn("cpu_cores_logical", env)
        self.assertTrue(env["profiling_tools"]["cProfile"])
        self.assertTrue(env["profiling_tools"]["tracemalloc"])
        self.assertTrue(env["profiling_tools"]["psutil"])

    def test_latency_and_resource_profiling(self):
        lat = self.profiler.profile_latency_stages(candle_count=80, news_count=30, iterations=6)
        self.assertTrue(lat["external_api_separated"])
        for stage in (
            "market_data_cache_retrieval",
            "data_normalization",
            "feature_engineering",
            "model_inference",
            "prediction_generation",
            "database_operations",
            "end_to_end_internal",
        ):
            self.assertIn(stage, lat["stages"])
            self.assertGreater(lat["stages"][stage]["mean_ms"], 0.0)
            self.assertGreaterEqual(lat["stages"][stage]["p95_ms"], lat["stages"][stage]["p50_ms"])

        res = self.profiler.profile_resources(candle_count=80, news_count=30)
        self.assertGreater(res["rss_after_mb"], 0.0)
        self.assertGreater(res["tracemalloc_peak_mb"], 0.0)
        self.assertGreater(len(res["top_hotspots"]), 0)

    def test_news_optimization_exact_equivalence_sorted_and_unsorted(self):
        candles = generate_benchmark_candles(250)
        signals = generate_benchmark_signals(120)
        base_df = compute_technical_indicators(candles)[["timestamp", "close"]].copy()

        # Chronological comparison
        df_old = _compute_news_features_legacy(base_df.copy(), "EUR/USD", signals)
        df_new = compute_news_features_for_series(base_df.copy(), "EUR/USD", signals)
        max_diff = float(np.max(np.abs(df_old[NEWS_FEATURE_COLS].to_numpy() - df_new[NEWS_FEATURE_COLS].to_numpy())))
        self.assertLess(max_diff, 1e-10)

        # Unsorted DataFrame fallback safety
        shuffled = base_df.sample(frac=1.0, random_state=42).reset_index(drop=True)
        df_old_shuf = _compute_news_features_legacy(shuffled.copy(), "EUR/USD", signals)
        df_new_shuf = compute_news_features_for_series(shuffled.copy(), "EUR/USD", signals)
        max_diff_shuf = float(
            np.max(np.abs(df_old_shuf[NEWS_FEATURE_COLS].to_numpy() - df_new_shuf[NEWS_FEATURE_COLS].to_numpy()))
        )
        self.assertLess(max_diff_shuf, 1e-10)

    def test_throughput_and_full_benchmark_persistence(self):
        report = self.suite.run_full_suite(
            candle_count=80,
            news_count=40,
            workloads=(60, 150),
            persist=True,
        )
        self.assertIn("benchmark_id", report)
        self.assertEqual(len(report["throughput"]["workloads"]), 2)
        for wl in report["throughput"]["workloads"]:
            self.assertGreater(wl["candles_per_sec"], 0.0)
            self.assertGreater(wl["feature_rows_per_sec"], 0.0)
            self.assertGreater(wl["predictions_per_sec"], 0.0)

        ba = report["before_after"]
        self.assertTrue(ba["correctness_verified"])
        self.assertLess(ba["max_abs_diff"], 1e-10)
        self.assertGreater(ba["speedup_factor"], 1.0)

        stored = self.storage.list_benchmarks(category="full_suite")
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["benchmark_id"], report["benchmark_id"])

    def test_profiling_tool_detection_ready_missing_and_blocked(self):
        env = collect_system_environment()
        self.assertIn("profiling_tools", env)
        self.assertIn("profiling_tool_details", env)
        for key in ("cProfile", "tracemalloc", "psutil", "pytest_benchmark", "py_spy"):
            self.assertIn(key, env["profiling_tools"])
            self.assertIn(key, env["profiling_tool_details"])
            self.assertIn(
                env["profiling_tool_details"][key]["status"],
                {"ready", "limited", "blocked", "error", "not_installed"},
            )

        # Missing optional packages -> clean not_installed without crashing
        with (
            patch("importlib.metadata.version", side_effect=importlib.metadata.PackageNotFoundError("missing")),
            patch("shutil.which", return_value=None),
            patch("os.path.isfile", return_value=False),
            patch.dict("sys.modules", {"pytest_benchmark": None}),
        ):
            missing_env = collect_system_environment()
            self.assertFalse(missing_env["profiling_tools"]["pytest_benchmark"])
            self.assertEqual(missing_env["profiling_tool_details"]["pytest_benchmark"]["status"], "not_installed")
            self.assertFalse(missing_env["profiling_tools"]["py_spy"])
            self.assertEqual(missing_env["profiling_tool_details"]["py_spy"]["status"], "not_installed")

        # POSIX py-spy ready vs Windows py-spy limited vs OS-blocked OSError
        completed_proc = subprocess.CompletedProcess(args=["py-spy", "--version"], returncode=0, stdout="py-spy 0.4.4\n", stderr="")
        with (
            patch("shutil.which", return_value="/usr/local/bin/py-spy"),
            patch("subprocess.run", return_value=completed_proc),
            patch("src.quant_labs.performance.profiler.os.name", "posix"),
        ):
            posix_env = collect_system_environment()
            self.assertTrue(posix_env["profiling_tools"]["py_spy"])
            self.assertEqual(posix_env["profiling_tool_details"]["py_spy"]["status"], "ready")
            self.assertEqual(posix_env["profiling_tool_details"]["py_spy"]["version"], "0.4.4")

        with (
            patch("shutil.which", return_value="C:\\venv\\Scripts\\py-spy.exe"),
            patch("subprocess.run", return_value=completed_proc),
            patch("src.quant_labs.performance.profiler.os.name", "nt"),
        ):
            win_env = collect_system_environment()
            self.assertTrue(win_env["profiling_tools"]["py_spy"])
            self.assertEqual(win_env["profiling_tool_details"]["py_spy"]["status"], "limited")

        with (
            patch("shutil.which", return_value="C:\\venv\\Scripts\\py-spy.exe"),
            patch("subprocess.run", side_effect=OSError(4551, "An Application Control policy has blocked this file")),
        ):
            blocked_env = collect_system_environment()
            self.assertFalse(blocked_env["profiling_tools"]["py_spy"])
            self.assertTrue(blocked_env["profiling_tool_details"]["py_spy"]["installed"])
            self.assertEqual(blocked_env["profiling_tool_details"]["py_spy"]["status"], "blocked")
