# SignalFlow AI — Performance Instrumentation & Optimization Report

## 1. Measurement Methodology

The **Performance Lab** (`src/quant_labs/performance/`) uses deterministic, profile-first measurement:

- **High-Resolution Monotonic Timing**: All stage latencies use Python `time.perf_counter()` after a cold-import warmup pass. Distributions report `p50_ms`, `p95_ms`, `p99_ms`, `mean_ms`, and `max_ms`.
- **External vs. Internal Separation**: Local cache/SQLite retrieval, normalization, feature engineering, inference, and database queries are measured strictly offline from external REST network latency (`TwelveDataProvider` / `YahooForexProvider`).
- **Low-Overhead Isolation**: Heavy tracing (`tracemalloc` allocation peak tracking and `cProfile` function-level hotspot extraction) and `psutil` RSS/CPU snapshots execute in an isolated probe (`profile_resources()`) separate from latency timing loops so profiler overhead does not distort percentile distributions.
- **Environment Provenance**: Every persisted benchmark (`quant_benchmarks`) records OS, Python version, CPU cores, total/available RAM, Git commit hash, core library versions, and profiling tool availability (`cProfile`, `tracemalloc`, `psutil`, `pytest-benchmark`, `py-spy`).

---

## 2. Measured Throughput Workloads

`PerformanceBenchmarkSuite.run_throughput_benchmarks()` measures real throughput across multiple workload sizes (`60`, `250`, `500`+ bars):
- `candles_per_sec` (technical + temporal indicators)
- `feature_rows_per_sec` & `features_per_sec` (40 features/row)
- `news_records_per_sec` (causal `news_features` alignment)
- `predictions_per_sec` (row-wise inference + quantile target reconstruction)

---

## 3. Verified Bottleneck Optimization: Incremental News Alignment

### Bottleneck Identified
Profiling `FeaturePipeline.transform()` revealed an $O(N_{\text{candles}} \times N_{\text{signals}})$ nested loop inside `compute_news_features_for_series()` (`src/features/news_features.py`). On every candle timestamp $T_i$, the pipeline sliced `visible_signals` and iterated across all prior signals recomputing `np.exp(-lambda_decay * age_sec)` and Python `to_pydatetime()` conversions.

### Optimization Implemented
Replaced the nested scan with an exact $O(N + M)$ algorithm:
1. Precompute UTC epoch float arrays once per series.
2. Advance exponential decay via the exact recurrence:
   $$S_t = S_{t-1} \cdot e^{-\lambda (t - t_{\text{prev}})} + \sum_{t_{\text{prev}} < t_j \le t} w_j \cdot e^{-\lambda (t - t_j)}$$
3. Maintain two monotonic sliding pointers (`l6`, `l24`) and a monotonic decreasing `deque` for `news_max_impact_24h` without rescanning historical events.

### Verified Before-and-After Measurement (`500` Candles × `250` News Signals, `5` Iterations)
- **Original ($O(N \times M)$)**: `p50 = 51.50 ms`, `mean = 52.96 ms`, `p95 = 58.58 ms`, `max = 60.17 ms`, `peak_memory = 315.80 KB`
- **Optimized ($O(N + M)$)**: `p50 = 7.56 ms`, `mean = 7.32 ms`, `p95 = 8.08 ms`, `max = 8.21 ms`, `peak_memory = 365.83 KB` (`+50.03 KB` buffer overhead)
- **Speedup & Correctness**: **86.17% latency reduction (`7.23x` faster)** with **maximum numerical discrepancy $\Delta_{\max} = 5.55 \times 10^{-16}$** verified across all 9 news feature columns.

---

## 4. Profiling Trade-offs & Scope Limits

- We intentionally kept the entire pipeline in vectorized NumPy/Pandas + pure Python two-pointer queues without introducing C++ or Numba compilation, because single-call latency is already under `10 ms` for 500 bars and zero build-chain fragility on Windows/Python 3.14 is preserved.
- `pytest-benchmark` and `py-spy` are checked dynamically via `importlib.util.find_spec` and reported honestly as `not installed` unless added to the environment.
