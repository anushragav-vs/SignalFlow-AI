"""
SignalFlow AI - Performance Lab Package
Provides high-resolution monotonic latency instrumentation, throughput benchmarking,
CPU/memory profiling (psutil, tracemalloc, cProfile), and verifiable
before-and-after optimization comparisons.
"""

from src.quant_labs.performance.profiler import (
    PerformanceProfiler,
    collect_system_environment,
    compute_latency_stats,
)
from src.quant_labs.performance.benchmarks import PerformanceBenchmarkSuite

__all__ = [
    "PerformanceProfiler",
    "PerformanceBenchmarkSuite",
    "collect_system_environment",
    "compute_latency_stats",
]
