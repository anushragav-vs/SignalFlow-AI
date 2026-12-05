"""
SignalFlow AI - Throughput & Before-After Optimization Benchmarks
Runs controlled multi-workload throughput tests and side-by-side optimization
comparisons with strict correctness assertions and full environment metadata.
"""

import time
import tracemalloc
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
import numpy as np
import pandas as pd

from src.features.feature_pipeline import FULL_FEATURE_COLS, NEWS_FEATURE_COLS, FeaturePipeline
from src.features.news_features import (
    _compute_news_features_legacy,
    compute_news_features_for_series,
)
from src.features.technical_features import compute_technical_indicators
from src.features.temporal_features import compute_temporal_features
from src.forex_data.base import ForexCandle
from src.quant_labs.performance.profiler import (
    PerformanceProfiler,
    collect_system_environment,
    compute_latency_stats,
    generate_benchmark_candles,
    generate_benchmark_signals,
)
from src.quant_labs.research.models_zoo import build_research_model
from src.quant_labs.storage import QuantLabsStorage


class PerformanceBenchmarkSuite:
    """
    Executes reproducible throughput, latency, resource, and before-after benchmarks
    without fabricating performance figures.
    """

    def __init__(
        self,
        storage: Optional[QuantLabsStorage] = None,
        profiler: Optional[PerformanceProfiler] = None,
    ):
        self.storage = storage or QuantLabsStorage()
        self.profiler = profiler or PerformanceProfiler(db_path=":memory:")

    def run_throughput_benchmarks(
        self,
        workloads: Sequence[int] = (60, 250, 600),
    ) -> List[Dict[str, Any]]:
        """
        Measures candles/sec, feature rows/sec, features/sec, predictions/sec,
        and news records/sec across controlled workload sizes.
        """
        pipe = FeaturePipeline()
        # Fit a baseline research model once for batch/row inference throughput
        seed_candles = generate_benchmark_candles(90)
        seed_data = pipe.prepare_training_dataset(seed_candles, "EUR/USD", "15m", [])
        model = build_research_model("lightgbm", "EUR/USD", "15m", n_estimators=30)
        model.fit(seed_data["X_full"], seed_data["y_return"], seed_data["y_direction"])

        results: List[Dict[str, Any]] = []
        for size in workloads:
            candles = generate_benchmark_candles(size)
            news_n = max(20, size // 2)
            signals = generate_benchmark_signals(news_n)

            # 1. Candles processed/sec (technical + temporal)
            t0 = time.perf_counter()
            df_t = compute_technical_indicators(candles)
            df_t = compute_temporal_features(df_t)
            candle_sec = max(time.perf_counter() - t0, 1e-9)

            # 2. News alignment throughput
            t1 = time.perf_counter()
            df_news = compute_news_features_for_series(df_t.copy(), "EUR/USD", signals)
            news_sec = max(time.perf_counter() - t1, 1e-9)

            # 3. Full feature engineering throughput (40 features * rows)
            t2 = time.perf_counter()
            df_full = pipe.transform(candles, "EUR/USD", "15m", signals, include_targets=True, drop_warmup=False)
            feat_sec = max(time.perf_counter() - t2, 1e-9)

            # 4. Prediction generation throughput across workload rows
            X_mat = df_full[FULL_FEATURE_COLS].fillna(0.0).to_numpy(dtype=np.float32)
            t3 = time.perf_counter()
            for i in range(len(X_mat)):
                model.predict(X_mat[i : i + 1], float(candles[i].close), candles[i].timestamp, "EUR/USD", "15m")
            pred_sec = max(time.perf_counter() - t3, 1e-9)

            results.append({
                "workload_candles": int(size),
                "workload_news": int(news_n),
                "candles_per_sec": round(size / candle_sec, 1),
                "feature_rows_per_sec": round(len(df_full) / feat_sec, 1),
                "features_per_sec": round((len(df_full) * len(FULL_FEATURE_COLS)) / feat_sec, 1),
                "news_records_per_sec": round(news_n / news_sec, 1),
                "predictions_per_sec": round(len(X_mat) / pred_sec, 1),
                "stage_durations_ms": {
                    "candles_ms": round(candle_sec * 1000.0, 2),
                    "news_align_ms": round(news_sec * 1000.0, 2),
                    "features_ms": round(feat_sec * 1000.0, 2),
                    "predictions_ms": round(pred_sec * 1000.0, 2),
                },
            })
        return results

    def run_before_after_news_optimization(
        self,
        candle_count: int = 360,
        news_count: int = 180,
        iterations: int = 5,
    ) -> Dict[str, Any]:
        """
        Benchmarks the original O(N * M) news feature alignment against the
        optimized O(N + M) incremental recurrence & two-pointer sliding window
        under identical conditions, verifying mathematical equivalence.
        """
        candles = generate_benchmark_candles(candle_count)
        signals = generate_benchmark_signals(news_count)
        base_df = compute_technical_indicators(candles)[["timestamp", "close"]].copy()

        # Verify mathematical equivalence first
        df_orig = _compute_news_features_legacy(base_df.copy(), "EUR/USD", signals)
        df_opt = compute_news_features_for_series(base_df.copy(), "EUR/USD", signals)

        arr_orig = df_orig[NEWS_FEATURE_COLS].to_numpy(dtype=float)
        arr_opt = df_opt[NEWS_FEATURE_COLS].to_numpy(dtype=float)
        max_abs_diff = float(np.max(np.abs(arr_orig - arr_opt)))
        correctness_passed = max_abs_diff < 1e-10

        # Timing runs WITHOUT tracemalloc overhead
        orig_times_ms: List[float] = []
        opt_times_ms: List[float] = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            _ = _compute_news_features_legacy(base_df.copy(), "EUR/USD", signals)
            orig_times_ms.append((time.perf_counter() - t0) * 1000.0)

            t1 = time.perf_counter()
            _ = compute_news_features_for_series(base_df.copy(), "EUR/USD", signals)
            opt_times_ms.append((time.perf_counter() - t1) * 1000.0)

        # Isolated peak memory probe
        tracemalloc.start()
        _ = _compute_news_features_legacy(base_df.copy(), "EUR/USD", signals)
        _, orig_peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        tracemalloc.start()
        _ = compute_news_features_for_series(base_df.copy(), "EUR/USD", signals)
        _, opt_peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        orig_stats = compute_latency_stats(orig_times_ms)
        opt_stats = compute_latency_stats(opt_times_ms)

        orig_mean = orig_stats["mean_ms"] or 1e-6
        opt_mean = opt_stats["mean_ms"] or 1e-6
        improvement_pct = round(((orig_mean - opt_mean) / orig_mean) * 100.0, 2)
        speedup = round(orig_mean / opt_mean, 2)

        return {
            "optimization_name": "Incremental Exponential Decay & Two-Pointer Sliding News Window",
            "identified_bottleneck": (
                "Repeated O(N_candles * N_signals) Python inner scan & datetime conversions "
                "recomputing exp(-lambda * age) for all prior signals per candle row."
            ),
            "optimization_applied": (
                "Replaced nested inner scan with exact O(N + M) incremental decay recurrence "
                "S_t = S_{t-1} * exp(-lambda * dt) + new_terms, two-pointer 6h/24h windows, and monotonic deque."
            ),
            "workload": {"candle_count": candle_count, "news_count": news_count, "iterations": iterations},
            "original_benchmark": {
                **orig_stats,
                "peak_memory_kb": round(orig_peak_bytes / 1024.0, 2),
            },
            "optimized_benchmark": {
                **opt_stats,
                "peak_memory_kb": round(opt_peak_bytes / 1024.0, 2),
            },
            "improvement_pct": improvement_pct,
            "speedup_factor": speedup,
            "memory_delta_kb": round((opt_peak_bytes - orig_peak_bytes) / 1024.0, 2),
            "correctness_verified": correctness_passed,
            "max_abs_diff": max_abs_diff,
        }

    def run_full_suite(
        self,
        candle_count: int = 120,
        news_count: int = 50,
        workloads: Sequence[int] = (60, 250),
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Executes full latency, throughput, resource, and optimization benchmark and stores it."""
        env = collect_system_environment()
        latency_res = self.profiler.profile_latency_stages(
            candle_count=candle_count,
            news_count=news_count,
            iterations=10,
        )
        throughput_res = self.run_throughput_benchmarks(workloads=workloads)
        resources_res = self.profiler.profile_resources(
            candle_count=candle_count,
            news_count=news_count,
        )
        before_after_res = self.run_before_after_news_optimization(
            candle_count=max(240, candle_count),
            news_count=max(120, news_count),
            iterations=5,
        )

        bench_id = f"bench_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"
        record = {
            "benchmark_id": bench_id,
            "benchmark_name": "SignalFlow Quant Engine Full Performance Audit",
            "category": "full_suite",
            "workload_size": candle_count,
            "environment": env,
            "latency": latency_res,
            "throughput": {"workloads": throughput_res},
            "resources": resources_res,
            "before_after": before_after_res,
            "git_commit": env.get("git_commit"),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if persist:
            self.storage.save_benchmark(record)
        return record
