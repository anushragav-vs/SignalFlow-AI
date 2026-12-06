"""
SignalFlow AI - Monotonic Latency, CPU & Memory Profiler
Collects p50/p95/p99/mean/max timings via time.perf_counter(), captures
RSS / peak allocation deltas via psutil & tracemalloc in isolated probes,
and surfaces top Python hotspots via cProfile without distorting timing loops.
"""

import cProfile
import importlib.metadata
import importlib.util
import io
import os
import platform
import pstats
import shutil
import subprocess
import sys
import time
import tracemalloc
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional
import numpy as np
import psutil

from src.evaluation.accountability import PredictionAccountabilityLedger
from src.features.feature_pipeline import FeaturePipeline
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.models.model_registry import ModelRegistry
from src.quant_labs.research.experiment_tracker import get_git_commit_hash
from src.quant_labs.research.models_zoo import build_research_model


def compute_latency_stats(samples_ms: List[float]) -> Dict[str, float]:
    """Computes p50, p95, p99, mean, min, and max latency in milliseconds."""
    if not samples_ms:
        return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "mean_ms": 0.0, "max_ms": 0.0}
    arr = np.asarray(samples_ms, dtype=float)
    return {
        "count": int(len(arr)),
        "p50_ms": round(float(np.percentile(arr, 50)), 4),
        "p95_ms": round(float(np.percentile(arr, 95)), 4),
        "p99_ms": round(float(np.percentile(arr, 99)), 4),
        "mean_ms": round(float(np.mean(arr)), 4),
        "max_ms": round(float(np.max(arr)), 4),
    }


def _pkg_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except Exception:
        return "not_installed"


def _detect_pytest_benchmark() -> Dict[str, Any]:
    pkg_version: Optional[str] = None
    try:
        pkg_version = importlib.metadata.version("pytest-benchmark")
    except Exception:
        pkg_version = None

    try:
        import pytest_benchmark  # type: ignore

        ver = pkg_version or getattr(pytest_benchmark, "__version__", None)
        return {
            "installed": True,
            "available": True,
            "status": "ready",
            "version": ver,
            "note": "Ready for pytest-benchmark CLI suites; Quant Labs uses monotonic inline timers.",
        }
    except Exception as exc:
        if pkg_version is not None:
            return {
                "installed": True,
                "available": False,
                "status": "error",
                "version": pkg_version,
                "note": f"Installed ({pkg_version}), but import failed: {exc}",
            }
        return {
            "installed": False,
            "available": False,
            "status": "not_installed",
            "version": None,
            "note": 'Install optional profiling extras: pip install -e ".[perf]"',
        }


def _find_py_spy_executable() -> Optional[str]:
    which_path = shutil.which("py-spy")
    if which_path:
        return which_path
    exe_name = "py-spy.exe" if os.name == "nt" else "py-spy"
    candidate = os.path.join(os.path.dirname(sys.executable), exe_name)
    if os.path.isfile(candidate):
        return candidate
    return None


def _detect_py_spy() -> Dict[str, Any]:
    pkg_version: Optional[str] = None
    try:
        pkg_version = importlib.metadata.version("py-spy")
    except Exception:
        pkg_version = None

    cli_path = _find_py_spy_executable()
    if not cli_path and pkg_version is None:
        return {
            "installed": False,
            "available": False,
            "status": "not_installed",
            "version": None,
            "note": 'Install optional profiling extras: pip install -e ".[perf]"',
        }
    if not cli_path:
        return {
            "installed": True,
            "available": False,
            "status": "error",
            "version": pkg_version,
            "note": f"Package metadata present ({pkg_version}), but py-spy executable was not found on PATH.",
        }

    try:
        proc = subprocess.run(
            [cli_path, "--version"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except OSError as exc:
        return {
            "installed": True,
            "available": False,
            "status": "blocked",
            "version": pkg_version,
            "note": (
                f"Installed ({pkg_version or 'CLI present'}), but OS execution is blocked "
                f"({exc.__class__.__name__}: {exc}). cProfile/tracemalloc fallback active."
            ),
        }
    except subprocess.SubprocessError as exc:
        return {
            "installed": True,
            "available": False,
            "status": "error",
            "version": pkg_version,
            "note": f"py-spy version check failed: {exc}",
        }

    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or "").strip()
        status = "blocked" if "policy" in err_msg.lower() or "access" in err_msg.lower() else "error"
        return {
            "installed": True,
            "available": False,
            "status": status,
            "version": pkg_version,
            "note": f"py-spy exited with code {proc.returncode}" + (f": {err_msg}" if err_msg else "."),
        }

    out = (proc.stdout or "").strip()
    parsed_ver = out.split()[-1] if out else pkg_version
    resolved_ver = parsed_ver or pkg_version
    if os.name == "nt":
        return {
            "installed": True,
            "available": True,
            "status": "limited",
            "version": resolved_ver,
            "note": (
                "CLI verified on Windows; external PID sampling may require elevated privileges. "
                "cProfile/tracemalloc remain primary."
            ),
        }
    return {
        "installed": True,
        "available": True,
        "status": "ready",
        "version": resolved_ver,
        "note": "CLI verified and ready for sampling profiling.",
    }


def detect_profiling_tools() -> Dict[str, Any]:
    """Detects Python and external profiling tools without fabricating runtime availability."""
    pytest_bench_detail = _detect_pytest_benchmark()
    py_spy_detail = _detect_py_spy()
    details = {
        "cProfile": {
            "installed": True,
            "available": True,
            "status": "ready",
            "version": platform.python_version(),
            "note": "Python stdlib deterministic profiler active.",
        },
        "tracemalloc": {
            "installed": True,
            "available": True,
            "status": "ready",
            "version": platform.python_version(),
            "note": "Python stdlib memory allocation tracker active.",
        },
        "psutil": {
            "installed": True,
            "available": True,
            "status": "ready",
            "version": _pkg_version("psutil"),
            "note": "Process RSS and CPU telemetry active.",
        },
        "pytest_benchmark": pytest_bench_detail,
        "py_spy": py_spy_detail,
    }
    bool_map = {k: bool(v["available"]) for k, v in details.items()}
    return {"flags": bool_map, "details": details}


def collect_system_environment() -> Dict[str, Any]:
    """Collects reproducible hardware, OS, Python, and profiling library metadata."""
    vm = psutil.virtual_memory()
    profiling = detect_profiling_tools()
    return {
        "os": platform.platform(),
        "python_version": platform.python_version(),
        "cpu_processor": platform.processor() or platform.machine(),
        "cpu_cores_physical": psutil.cpu_count(logical=False) or 1,
        "cpu_cores_logical": psutil.cpu_count(logical=True) or 1,
        "ram_total_gb": round(vm.total / (1024 ** 3), 2),
        "ram_available_gb": round(vm.available / (1024 ** 3), 2),
        "git_commit": get_git_commit_hash(),
        "libraries": {
            "numpy": _pkg_version("numpy"),
            "pandas": _pkg_version("pandas"),
            "scikit_learn": _pkg_version("scikit-learn"),
            "lightgbm": _pkg_version("lightgbm"),
            "xgboost": _pkg_version("xgboost"),
            "torch": _pkg_version("torch"),
            "psutil": _pkg_version("psutil"),
            "pytest_benchmark": _pkg_version("pytest-benchmark"),
            "py_spy": _pkg_version("py-spy"),
        },
        "profiling_tools": profiling["flags"],
        "profiling_tool_details": profiling["details"],
    }


def generate_benchmark_candles(count: int = 120, symbol: str = "EURUSD") -> List[ForexCandle]:
    """Generates deterministic OHLC workload candles strictly for offline compute benchmarking."""
    start = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
    rng = np.random.default_rng(42)
    candles: List[ForexCandle] = []
    price = 1.0950
    for i in range(count):
        ts = (start + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        delta = float(rng.normal(0.0, 0.0004))
        o = round(price, 5)
        c = round(max(0.1, price + delta), 5)
        h = round(max(o, c) + 0.0002, 5)
        l = round(min(o, c) - 0.0002, 5)
        candles.append(
            ForexCandle(
                symbol=symbol,
                timeframe="15m",
                timestamp=ts,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=120.0,
                is_complete=True,
                provider="benchmark_fixture",
            )
        )
        price = c
    return candles


def generate_benchmark_signals(count: int = 50) -> List[Dict[str, Any]]:
    """Generates deterministic news signal dictionaries for compute pipeline benchmarking."""
    start = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
    return [
        {
            "id": i + 1,
            "timestamp": (start + timedelta(minutes=30 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "headline": f"EURUSD macro release Federal Reserve ECB #{i}",
            "decider_sentiment": "Bullish" if i % 2 == 0 else "Bearish",
            "decider_confidence": 0.85,
            "impact_score": 70.0,
            "institutional_risk_level": "HIGH" if i % 3 == 0 else "MEDIUM",
        }
        for i in range(count)
    ]


class PerformanceProfiler:
    """
    Measures fine-grained stage latencies and isolated CPU/memory resource usage.
    Keeps cProfile / tracemalloc instrumentation outside latency timing loops.
    """

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or ":memory:"

    @staticmethod
    def _time_iterations(fn: Callable[[], Any], iterations: int = 12) -> List[float]:
        # One warmup call to eliminate cold-import jitter
        fn()
        timings: List[float] = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            fn()
            timings.append((time.perf_counter() - t0) * 1000.0)
        return timings

    def profile_latency_stages(
        self,
        candle_count: int = 120,
        news_count: int = 50,
        iterations: int = 12,
    ) -> Dict[str, Any]:
        """
        Measures p50, p95, p99, mean, and max latencies across all internal stages:
        database_operations, data_normalization, feature_engineering,
        model_inference, prediction_generation, and end_to_end.
        """
        candles = generate_benchmark_candles(candle_count)
        raw_dicts = [c.to_dict() for c in candles]
        signals = generate_benchmark_signals(news_count)

        # Stage 1: Database operations (SQLite store + ledger in isolated memory DB)
        store = ForexCandleStore(db_path=self.db_path)
        ledger = PredictionAccountabilityLedger(db_path=self.db_path)
        store.save_candles(candles)

        def _stage_db():
            c_rows = store.get_candles("EURUSD", "15m", limit=candle_count)
            _ = ledger.get_recent_predictions(symbol="EURUSD", limit=20)
            return c_rows

        # Stage 2: Data normalization
        def _stage_norm():
            objs = [ForexCandle.from_dict(d) for d in raw_dicts]
            valid = [c for c in objs if c.validate()]
            return valid

        # Stage 3: Feature engineering
        pipe = FeaturePipeline()

        def _stage_features():
            return pipe.prepare_training_dataset(
                candles=candles,
                symbol="EURUSD",
                timeframe="15m",
                raw_signals=signals,
            )

        # Fit lightweight model once outside inference timing loop
        train_data = _stage_features()
        model = build_research_model("lightgbm", "EURUSD", "15m", n_estimators=30)
        model.fit(train_data["X_full"], train_data["y_return"], train_data["y_direction"])
        x_probe = train_data["X_full"][-1:]
        curr_p = float(candles[-1].close)
        ts_probe = candles[-1].timestamp

        # Stage 4: Model inference
        def _stage_inference():
            return model.predict(x_probe, curr_p, ts_probe, "EURUSD", "15m")

        # Stage 5: Prediction generation (live row transform + inference)
        def _stage_pred_gen():
            row = pipe.prepare_live_inference_row(
                candles=candles,
                symbol="EURUSD",
                timeframe="15m",
                raw_signals=signals,
            )
            return model.predict(row["x_full"], row["current_price"], row["timestamp"], "EURUSD", "15m")

        # Stage 6: End-to-end internal pass (DB read -> normalize -> live row -> predict)
        def _stage_e2e():
            c_seq = store.get_candles("EURUSD", "15m", limit=candle_count)
            row = pipe.prepare_live_inference_row(
                candles=c_seq,
                symbol="EURUSD",
                timeframe="15m",
                raw_signals=signals,
            )
            return model.predict(row["x_full"], row["current_price"], row["timestamp"], "EURUSD", "15m")

        stages = {
            "market_data_cache_retrieval": compute_latency_stats(self._time_iterations(_stage_db, iterations)),
            "data_normalization": compute_latency_stats(self._time_iterations(_stage_norm, iterations)),
            "feature_engineering": compute_latency_stats(self._time_iterations(_stage_features, iterations)),
            "model_inference": compute_latency_stats(self._time_iterations(_stage_inference, iterations)),
            "prediction_generation": compute_latency_stats(self._time_iterations(_stage_pred_gen, iterations)),
            "database_operations": compute_latency_stats(self._time_iterations(_stage_db, iterations)),
            "end_to_end_internal": compute_latency_stats(self._time_iterations(_stage_e2e, iterations)),
        }

        return {
            "workload": {"candle_count": candle_count, "news_count": news_count, "iterations": iterations},
            "external_api_separated": True,
            "stages": stages,
        }

    def profile_resources(
        self,
        candle_count: int = 200,
        news_count: int = 100,
    ) -> Dict[str, Any]:
        """
        Captures CPU%, RSS memory, tracemalloc peak memory, model loading time,
        and top cProfile hotspots in an isolated probe.
        """
        proc = psutil.Process(os.getpid())
        proc.cpu_percent(interval=None)  # prime baseline
        rss_before_mb = round(proc.memory_info().rss / (1024 ** 2), 3)

        candles = generate_benchmark_candles(candle_count)
        signals = generate_benchmark_signals(news_count)
        pipe = FeaturePipeline()

        # Measure model load time if disk checkpoint exists, otherwise fit+instantiate probe
        registry = ModelRegistry()
        t_load_start = time.perf_counter()
        existing_model = registry.get_model("EURUSD", "15m", is_news_aware=True)
        model_load_ms = round((time.perf_counter() - t_load_start) * 1000.0, 3)

        # Isolated tracemalloc + cProfile trace over feature engineering + inference
        tracemalloc.start()
        profiler = cProfile.Profile()
        profiler.enable()

        data = pipe.prepare_training_dataset(candles, "EURUSD", "15m", signals)
        if existing_model is None:
            probe_model = build_research_model("lightgbm", "EURUSD", "15m", n_estimators=30)
            probe_model.fit(data["X_full"], data["y_return"], data["y_direction"])
            t_inf0 = time.perf_counter()
            _ = probe_model.predict(data["X_full"][-1:], candles[-1].close, candles[-1].timestamp, "EURUSD", "15m")
            inference_ms = round((time.perf_counter() - t_inf0) * 1000.0, 3)
        else:
            t_inf0 = time.perf_counter()
            _ = existing_model.predict(data["X_full"][-1:], candles[-1].close, candles[-1].timestamp, "EURUSD", "15m")
            inference_ms = round((time.perf_counter() - t_inf0) * 1000.0, 3)

        profiler.disable()
        current_mem, peak_mem = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        rss_after_mb = round(proc.memory_info().rss / (1024 ** 2), 3)
        cpu_pct = round(proc.cpu_percent(interval=None), 2)

        # Extract top 8 cumulative time hotspots
        s_io = io.StringIO()
        ps = pstats.Stats(profiler, stream=s_io).sort_stats("cumtime")
        hotspots: List[Dict[str, Any]] = []
        for func_key, stat_tuple in list(ps.stats.items())[:1]:
            pass
        # Sort stats explicitly by cumtime
        sorted_stats = sorted(ps.stats.items(), key=lambda kv: kv[1][3], reverse=True)[:8]
        for (filename, lineno, func_name), (cc, nc, tt, ct, _) in sorted_stats:
            short_file = os.path.basename(filename)
            hotspots.append({
                "function": f"{short_file}:{lineno}({func_name})",
                "calls": int(nc),
                "total_time_ms": round(tt * 1000.0, 3),
                "cum_time_ms": round(ct * 1000.0, 3),
            })

        return {
            "cpu_percent": cpu_pct,
            "system_cpu_percent": round(psutil.cpu_percent(interval=None), 2),
            "rss_before_mb": rss_before_mb,
            "rss_after_mb": rss_after_mb,
            "memory_growth_mb": round(rss_after_mb - rss_before_mb, 3),
            "tracemalloc_current_mb": round(current_mem / (1024 ** 2), 4),
            "tracemalloc_peak_mb": round(peak_mem / (1024 ** 2), 4),
            "model_load_time_ms": model_load_ms,
            "cached_model_present": existing_model is not None,
            "inference_time_ms": inference_ms,
            "top_hotspots": hotspots,
        }
