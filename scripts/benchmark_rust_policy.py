"""
SignalFlow AI - Reproducible Financial News Policy Benchmark Suite (Phase 5)
Measures and separates:
  1. Pure normalization, SHA-256 hashing, single-item policy evaluation, and batch evaluation
  2. Python reference vs Rust PyO3 extension (reports 'unavailable' honestly if not compiled)
  3. Adapter integration overhead
  4. Real DeciderClient inference latency over `data/sample_headlines.json`
  5. Memory allocation (`tracemalloc`) and process RSS (`psutil`) under sustained workloads
"""

import argparse
import cProfile
import io
import json
import os
import pstats
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import psutil

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from data.sample_headlines import load_sample_headlines
from src.decider_client import DeciderClient
from src.rust_policy_adapter import (
    RustPolicyAdapter,
    evaluate_batch_python,
    evaluate_policy_python,
    py_compute_article_fingerprint,
    py_normalize_headline,
)

try:
    import signalflow_rust_policy as rust_policy
except ImportError:
    rust_policy = None


def _compute_stats(latencies_ms: List[float], records_per_iter: int) -> Dict[str, float]:
    if not latencies_ms:
        return {
            "iterations": 0,
            "mean_ms": 0.0,
            "p50_ms": 0.0,
            "p95_ms": 0.0,
            "p99_ms": 0.0,
            "max_ms": 0.0,
            "min_ms": 0.0,
            "records_per_sec": 0.0,
        }
    arr = np.asarray(latencies_ms, dtype=np.float64)
    total_sec = float(np.sum(arr)) / 1000.0
    total_records = len(latencies_ms) * records_per_iter
    return {
        "iterations": len(latencies_ms),
        "records_per_iter": records_per_iter,
        "mean_ms": round(float(np.mean(arr)), 4),
        "p50_ms": round(float(np.percentile(arr, 50)), 4),
        "p95_ms": round(float(np.percentile(arr, 95)), 4),
        "p99_ms": round(float(np.percentile(arr, 99)), 4),
        "max_ms": round(float(np.max(arr)), 4),
        "min_ms": round(float(np.min(arr)), 4),
        "records_per_sec": round(total_records / total_sec, 1) if total_sec > 0 else 0.0,
    }


def _time_callable(
    fn: Callable[[], Any],
    iterations: int,
    warmup: int,
    records_per_iter: int,
) -> Dict[str, Any]:
    for _ in range(warmup):
        fn()

    proc = psutil.Process(os.getpid())
    rss_before_mb = proc.memory_info().rss / (1024.0 * 1024.0)
    cpu_before = proc.cpu_times()
    wall_start = time.perf_counter()

    tracemalloc.start()
    latencies_ms: List[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        fn()
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    wall_total_s = max(time.perf_counter() - wall_start, 1e-9)
    cpu_after = proc.cpu_times()
    cpu_user_ms = max(0.0, (cpu_after.user - cpu_before.user) * 1000.0)
    cpu_sys_ms = max(0.0, (cpu_after.system - cpu_before.system) * 1000.0)
    cpu_total_ms = cpu_user_ms + cpu_sys_ms
    cpu_util_pct = round((cpu_total_ms / 1000.0) / wall_total_s * 100.0, 1)

    rss_after_mb = proc.memory_info().rss / (1024.0 * 1024.0)
    stats = _compute_stats(latencies_ms, records_per_iter=records_per_iter)
    stats["peak_traced_kb"] = round(peak_bytes / 1024.0, 2)
    stats["rss_mb"] = round(rss_after_mb, 2)
    stats["rss_delta_mb"] = round(rss_after_mb - rss_before_mb, 3)
    stats["cpu_time_ms"] = round(cpu_total_ms, 2)
    stats["cpu_utilization_pct"] = cpu_util_pct
    return stats


def build_workloads() -> Dict[str, List[Dict[str, Any]]]:
    base_samples = load_sample_headlines() or [
        {
            "headline": "Tesla reports Q3 net income surges 17% beating estimates.",
            "expected_category": "Bullish",
            "source": "Bloomberg Markets",
        },
        {
            "headline": "Fed leaves benchmark rate unchanged at 5.25%-5.50%.",
            "expected_category": "Neutral",
            "source": "Wall Street Journal",
        },
        {
            "headline": "Celebrity chef spotted attending luxury watch gala.",
            "expected_category": "Noise",
            "source": "Page Six",
        },
    ]

    def make_item(idx: int, headline: str, decision: str, conf: float, pub: str, url: str) -> Dict[str, Any]:
        return {
            "headline": headline,
            "raw_decision": decision,
            "confidence": conf,
            "status": "success",
            "canonical_url": url,
            "publisher": pub,
            "published_at": "2026-12-05T10:30:00Z",
            "idx": idx,
        }

    single = [
        make_item(
            0,
            base_samples[0]["headline"],
            "Bullish",
            0.94,
            base_samples[0].get("source", "Bloomberg"),
            "https://www.bloomberg.com/news/tsla-q3?utm_source=rss",
        )
    ]

    small_batch = [
        make_item(
            i,
            f"{base_samples[i % len(base_samples)]['headline']} [Item {i}]",
            ["Bullish", "Bearish", "Neutral", "Noise"][i % 4],
            0.92 if i % 5 != 0 else 0.65,
            base_samples[i % len(base_samples)].get("source", "Reuters"),
            f"https://reuters.com/markets/story-{i}?utm_medium=rss",
        )
        for i in range(10)
    ]

    medium_batch = [
        make_item(
            i,
            f"{base_samples[i % len(base_samples)]['headline']} [Batch100 #{i}]",
            ["Bullish", "Bearish", "Neutral", "Noise"][i % 4],
            0.91 if i % 4 != 0 else 0.72,
            base_samples[i % len(base_samples)].get("source", "Reuters"),
            f"https://reuters.com/markets/med-{i}?utm_source=feed",
        )
        for i in range(100)
    ]

    large_batch = [
        make_item(
            i,
            f"{base_samples[i % len(base_samples)]['headline']} [Batch500 #{i}]",
            ["Bullish", "Bearish", "Neutral", "Noise"][i % 4],
            0.93 if i % 6 != 0 else 0.58,
            base_samples[i % len(base_samples)].get("source", "Bloomberg"),
            f"https://bloomberg.com/markets/large-{i}?ref=terminal",
        )
        for i in range(500)
    ]

    repeated_duplicates = [
        make_item(
            i,
            base_samples[i % len(base_samples)]["headline"],
            "Bullish",
            0.95,
            "Reuters",
            f"https://reuters.com/wire/item-{i % 8}?utm_source=copy_{i}",
        )
        for i in range(200)
    ]

    unicode_pool = [
        "“ECB Holds Rates” — Lagarde Signals Neutral Stance… (€1.08/USD)",
        "Société Générale issues €500M green bond — Zürich FX steady",
        "‘BoJ’ maintains −0.10% guidance ahead of Tokyo CPI…",
        "Deutsche Börse volumes surge +18.4% in Q4; DAX beats estimates!",
    ]
    unicode_heavy = [
        make_item(
            i,
            f"{unicode_pool[i % len(unicode_pool)]} #{i}",
            ["Bullish", "Neutral", "Bearish", "Noise"][i % 4],
            0.89,
            "Financial Times",
            f"https://ft.com/content/uni-{i}",
        )
        for i in range(200)
    ]

    return {
        "single_headline": single,
        "small_batch_10": small_batch,
        "medium_batch_100": medium_batch,
        "large_batch_500": large_batch,
        "repeated_duplicates_200": repeated_duplicates,
        "unicode_heavy_200": unicode_heavy,
    }


def measure_decider_baseline(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    client = DeciderClient()
    latencies_ms: List[float] = []
    modes_seen = set()
    for item in samples:
        t0 = time.perf_counter()
        res = client.ask(item["headline"])
        wall_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(wall_ms)
        modes_seen.add(res.model_id)
    stats = _compute_stats(latencies_ms, records_per_iter=1)
    stats["model_ids_observed"] = sorted(modes_seen)
    stats["http_endpoint_available"] = bool(client._http_available)
    return stats


def profile_python_batch(items: List[Dict[str, Any]], repeats: int = 20) -> List[Dict[str, Any]]:
    prof = cProfile.Profile()
    prof.enable()
    for _ in range(repeats):
        evaluate_batch_python(items, min_confidence=0.80, max_batch_size=500)
    prof.disable()

    stream = io.StringIO()
    ps = pstats.Stats(prof, stream=stream).sort_stats("cumtime")
    top_entries = []
    for func, (_, ncalls, tottime, cumtime, _) in sorted(
        ps.stats.items(), key=lambda kv: kv[1][3], reverse=True
    )[:8]:
        filename, lineno, func_name = func
        top_entries.append(
            {
                "function": f"{Path(filename).name}:{lineno}:{func_name}",
                "calls": ncalls,
                "tottime_ms": round(tottime * 1000.0, 3),
                "cumtime_ms": round(cumtime * 1000.0, 3),
            }
        )
    return top_entries


def run_all_benchmarks(
    iterations: int = 50,
    warmup: int = 5,
    include_decider: bool = True,
) -> Dict[str, Any]:
    workloads = build_workloads()
    py_adapter = RustPolicyAdapter(enabled=False, resolve_rust_module=False)
    rs_adapter = (
        RustPolicyAdapter(enabled=True, fallback_to_python=False, rust_module=rust_policy)
        if rust_policy is not None
        else None
    )

    sample = workloads["single_headline"][0]

    # 1. Pure micro-benchmarks (single record)
    micro_python = {
        "normalize_headline": _time_callable(
            lambda: py_normalize_headline(sample["headline"]),
            iterations=iterations * 10,
            warmup=20,
            records_per_iter=1,
        ),
        "sha256_fingerprint": _time_callable(
            lambda: py_compute_article_fingerprint(
                canonical_url=sample["canonical_url"],
                headline=sample["headline"],
                publisher=sample["publisher"],
                published_at=sample["published_at"],
            ),
            iterations=iterations * 10,
            warmup=20,
            records_per_iter=1,
        ),
        "single_policy_pure_py": _time_callable(
            lambda: evaluate_policy_python(
                headline=sample["headline"],
                raw_decision=sample["raw_decision"],
                confidence=sample["confidence"],
                canonical_url=sample["canonical_url"],
                publisher=sample["publisher"],
                published_at=sample["published_at"],
            ),
            iterations=iterations * 10,
            warmup=20,
            records_per_iter=1,
        ),
        "single_policy_adapter_py": _time_callable(
            lambda: py_adapter.evaluate_policy(
                headline=sample["headline"],
                raw_decision=sample["raw_decision"],
                confidence=sample["confidence"],
                canonical_url=sample["canonical_url"],
                publisher=sample["publisher"],
                published_at=sample["published_at"],
            ),
            iterations=iterations * 10,
            warmup=20,
            records_per_iter=1,
        ),
    }

    micro_rust: Dict[str, Any]
    if rs_adapter is not None:
        micro_rust = {
            "status": "available",
            "normalize_headline": _time_callable(
                lambda: rust_policy.normalize_headline(sample["headline"]),
                iterations=iterations * 10,
                warmup=20,
                records_per_iter=1,
            ),
            "sha256_fingerprint": _time_callable(
                lambda: rust_policy.compute_article_fingerprint(
                    None,
                    sample["canonical_url"],
                    sample["headline"],
                    sample["publisher"],
                    sample["published_at"],
                ),
                iterations=iterations * 10,
                warmup=20,
                records_per_iter=1,
            ),
            "single_policy_pyo3": _time_callable(
                lambda: rs_adapter.evaluate_policy(
                    headline=sample["headline"],
                    raw_decision=sample["raw_decision"],
                    confidence=sample["confidence"],
                    canonical_url=sample["canonical_url"],
                    publisher=sample["publisher"],
                    published_at=sample["published_at"],
                ),
                iterations=iterations * 10,
                warmup=20,
                records_per_iter=1,
            ),
        }
    else:
        micro_rust = {
            "status": "unavailable_not_compiled",
            "reason": "signalflow_rust_policy PyO3 extension is not compiled on this host.",
        }

    # 2. Batch workloads
    batch_benchmarks: Dict[str, Any] = {}
    for name, items in workloads.items():
        iters = iterations if len(items) <= 100 else max(15, iterations // 2)
        py_stats = _time_callable(
            lambda b=items: evaluate_batch_python(b, min_confidence=0.80, max_batch_size=500),
            iterations=iters,
            warmup=warmup,
            records_per_iter=len(items),
        )
        entry: Dict[str, Any] = {"python": py_stats}
        if rs_adapter is not None:
            entry["rust"] = _time_callable(
                lambda b=items: rs_adapter.evaluate_batch(b, min_confidence=0.80, max_batch_size=500),
                iterations=iters,
                warmup=warmup,
                records_per_iter=len(items),
            )
        else:
            entry["rust"] = {"status": "unavailable_not_compiled"}
        batch_benchmarks[name] = entry

    # 3. Real Decider baseline & cProfile hotspots
    decider_baseline: Dict[str, Any]
    if include_decider:
        decider_baseline = measure_decider_baseline(load_sample_headlines())
    else:
        decider_baseline = {"status": "skipped_by_flag"}
    hotspots = profile_python_batch(workloads["medium_batch_100"], repeats=20)

    return {
        "rust_extension_loaded": rust_policy is not None,
        "python_version": sys.version.split()[0],
        "cpu_count": os.cpu_count(),
        "micro_python": micro_python,
        "micro_rust": micro_rust,
        "batch_workloads": batch_benchmarks,
        "decider_inference_measured": decider_baseline,
        "python_profile_top_cumtime_100_items_x20": hotspots,
    }


def main():
    parser = argparse.ArgumentParser(description="SignalFlow AI Rust vs Python Policy Benchmarks")
    parser.add_argument("--iterations", type=int, default=40)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--skip-decider", action="store_true")
    parser.add_argument("--output-json", type=str, default=None)
    args = parser.parse_args()

    results = run_all_benchmarks(
        iterations=args.iterations,
        warmup=args.warmup,
        include_decider=not args.skip_decider,
    )
    if args.output_json:
        Path(args.output_json).write_text(json.dumps(results, indent=2), encoding="utf-8")

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
