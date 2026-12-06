"""
SignalFlow AI - Unified Quant Labs Orchestration Service
Coordinates Quant Research Lab, Performance Lab, and Validation Lab cleanly
over existing SignalFlow SQLite stores with cooldown/in-flight protection
and zero mutation of live production forecasting pipelines.
"""

import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
import numpy as np

from config import config
from src.database import SignalFlowDatabase
from src.evaluation.accountability import PredictionAccountabilityLedger
from src.features.feature_pipeline import FULL_FEATURE_COLS, FeaturePipeline
from src.forex_data.base import ForexCandle, normalize_forex_symbol
from src.forex_data.candle_store import ForexCandleStore
from src.quant_labs.performance import (
    PerformanceBenchmarkSuite,
    PerformanceProfiler,
    collect_system_environment,
)
from src.quant_labs.research import (
    AblationRunner,
    ExperimentTracker,
    FeatureExplainabilityEngine,
    ModelComparisonRunner,
    ResearchWalkForwardEngine,
    SUPPORTED_RESEARCH_MODELS,
    build_research_model,
)
from src.quant_labs.storage import QuantLabsStorage
from src.quant_labs.validation import (
    LookAheadBiasDetector,
    MarketDataValidator,
    ModelDriftMonitor,
    PredictionAuditService,
    TransactionCostSimulator,
)

logger = logging.getLogger(__name__)


class CooldownGuard:
    """Prevents accidental repeated execution of heavy benchmarks/experiments."""

    def __init__(self, cooldown_seconds: float = 4.0):
        self.cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._last_run_at: Dict[str, float] = {}
        self._in_flight: set[str] = set()

    def try_acquire(self, key: str, bypass_cooldown: bool = False) -> Optional[float]:
        """Returns None if acquired; otherwise remaining cooldown seconds (or -1 if in-flight)."""
        with self._lock:
            if key in self._in_flight:
                return -1.0
            last = self._last_run_at.get(key)
            now = time.monotonic()
            if not bypass_cooldown and last is not None and (now - last) < self.cooldown_seconds:
                return round(self.cooldown_seconds - (now - last), 2)
            self._in_flight.add(key)
            return None

    def release(self, key: str) -> None:
        with self._lock:
            self._in_flight.discard(key)
            self._last_run_at[key] = time.monotonic()


class QuantLabsService:
    """Facade exposing Research, Performance, and Validation Labs for REST endpoints."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        cooldown_seconds: float = 4.0,
    ):
        resolved_db = db_path or config.sqlite_db_path
        self.db = SignalFlowDatabase(resolved_db)
        self.candle_store = ForexCandleStore(resolved_db)
        self.ledger = PredictionAccountabilityLedger(resolved_db)
        self.storage = QuantLabsStorage(resolved_db)

        self.tracker = ExperimentTracker(storage=self.storage)
        self.walk_forward = ResearchWalkForwardEngine()
        self.explainer = FeatureExplainabilityEngine()
        self.comparison_runner = ModelComparisonRunner(
            tracker=self.tracker,
            walk_forward=self.walk_forward,
            explainer=self.explainer,
        )
        self.ablation_runner = AblationRunner(
            tracker=self.tracker,
            walk_forward=self.walk_forward,
            candle_store=self.candle_store,
        )

        self.profiler = PerformanceProfiler(db_path=":memory:")
        self.benchmark_suite = PerformanceBenchmarkSuite(storage=self.storage, profiler=self.profiler)

        self.data_validator = MarketDataValidator()
        self.leakage_detector = LookAheadBiasDetector()
        self.prediction_audit = PredictionAuditService(ledger=self.ledger)
        self.cost_simulator = TransactionCostSimulator()
        self.drift_monitor = ModelDriftMonitor(storage=self.storage, ledger=self.ledger)

        self._guard = CooldownGuard(cooldown_seconds=cooldown_seconds)
        self._last_latency: Optional[Dict[str, Any]] = None
        self._last_resources: Optional[Dict[str, Any]] = None

    def _load_candles(self, symbol: str, timeframe: str, limit: int = 300) -> List[ForexCandle]:
        """Reads stored historical candles directly without fabricating missing bars."""
        norm_sym = normalize_forex_symbol(symbol)
        return self.candle_store.get_candles(norm_sym, timeframe, limit=limit)

    def _load_signals(self, limit: int = 150) -> List[Dict[str, Any]]:
        try:
            return self.db.get_recent_signals(limit=limit)
        except Exception as e:
            logger.debug(f"Could not read signals table: {e}")
            return []

    # ------------------------------------------------------------------
    # RESEARCH LAB
    # ------------------------------------------------------------------
    def list_experiments(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        experiment_type: Optional[str] = None,
        limit: int = 40,
    ) -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol) if symbol else None
        exps = self.tracker.list_experiments(
            symbol=norm_sym,
            timeframe=timeframe,
            experiment_type=experiment_type,
            limit=limit,
        )
        return {
            "count": len(exps),
            "mlflow_available": self.tracker.mlflow_available,
            "experiments": exps,
        }

    def run_research_experiment(
        self,
        symbol: str = "EURUSD",
        timeframe: str = "15m",
        experiment_mode: str = "both",
        model_keys: Optional[Sequence[str]] = None,
        ablation_model: str = "lightgbm",
        bypass_cooldown: bool = False,
    ) -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        guard_key = f"research:{norm_sym}:{timeframe}"
        wait_sec = self._guard.try_acquire(guard_key, bypass_cooldown=bypass_cooldown)
        if wait_sec is not None:
            return {
                "status": "throttled",
                "cooldown_remaining_sec": wait_sec,
                "message": "Experiment execution already running or completed recently; please wait before retrying.",
                "recent_experiments": self.tracker.list_experiments(symbol=norm_sym, timeframe=timeframe, limit=10),
            }

        try:
            candles = self._load_candles(norm_sym, timeframe, limit=300)
            signals = self._load_signals(limit=150)
            if len(candles) < 35:
                return {
                    "status": "insufficient_data",
                    "symbol": norm_sym,
                    "timeframe": timeframe,
                    "candles_found": len(candles),
                    "message": f"Only {len(candles)} stored candles found for {norm_sym} ({timeframe}); need >= 35 for chronological split.",
                }

            out: Dict[str, Any] = {
                "status": "completed",
                "symbol": norm_sym,
                "timeframe": timeframe,
                "candles_used": len(candles),
            }
            if experiment_mode in ("comparison", "both"):
                out["comparison"] = self.comparison_runner.run_comparison(
                    candles=candles,
                    symbol=norm_sym,
                    timeframe=timeframe,
                    raw_signals=signals,
                    model_keys=model_keys or SUPPORTED_RESEARCH_MODELS,
                    persist=True,
                )
            if experiment_mode in ("ablation", "both"):
                out["ablation"] = self.ablation_runner.run_ablation_suite(
                    candles=candles,
                    symbol=norm_sym,
                    timeframe=timeframe,
                    raw_signals=signals,
                    model_key=ablation_model,
                    persist=True,
                )
            return out
        finally:
            self._guard.release(guard_key)

    def get_research_models_catalog(self) -> Dict[str, Any]:
        return {
            "production_isolated": True,
            "models": [
                {"key": "naive_baseline", "name": "NaiveBaseline", "family": "Statistical Prior", "supports_explainability": False},
                {"key": "lightgbm", "name": "LightGBM", "family": "Gradient-Boosted Trees", "supports_explainability": True},
                {"key": "xgboost", "name": "XGBoost", "family": "Gradient-Boosted Trees", "supports_explainability": True},
                {"key": "random_forest", "name": "RandomForest", "family": "Bagged Decision Trees", "supports_explainability": True},
                {"key": "lstm", "name": "LSTM", "family": "PyTorch Sequence Neural Network (min 60 train bars)", "supports_explainability": True},
            ],
        }

    def get_model_comparisons(self, symbol: str = "EURUSD", timeframe: str = "15m") -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        existing = self.tracker.list_experiments(
            symbol=norm_sym,
            timeframe=timeframe,
            experiment_type="model_comparison",
            limit=20,
        )
        if existing:
            latest_ds = existing[0]["dataset_version"]
            latest_batch = [e for e in existing if e["dataset_version"] == latest_ds]
            needs_explain_refresh = any(
                not str(e.get("model_name", "")).lower().startswith("naive")
                and e.get("status") == "completed"
                and (e.get("explainability", {}).get("schema_version", 1) < 2)
                for e in latest_batch
            )
            if not needs_explain_refresh:
                return {
                    "status": "completed",
                    "source": "persisted",
                    "symbol": norm_sym,
                    "timeframe": timeframe,
                    "dataset_version": latest_ds,
                    "comparisons": latest_batch,
                }
            candles = self._load_candles(norm_sym, timeframe, limit=300)
            if len(candles) >= 40:
                signals = self._load_signals(limit=150)
                return self.comparison_runner.run_comparison(
                    candles=candles,
                    symbol=norm_sym,
                    timeframe=timeframe,
                    raw_signals=signals,
                    persist=True,
                )
            return {
                "status": "completed",
                "source": "persisted",
                "symbol": norm_sym,
                "timeframe": timeframe,
                "dataset_version": latest_ds,
                "comparisons": latest_batch,
            }

        candles = self._load_candles(norm_sym, timeframe, limit=300)
        signals = self._load_signals(limit=150)
        return self.comparison_runner.run_comparison(
            candles=candles,
            symbol=norm_sym,
            timeframe=timeframe,
            raw_signals=signals,
            persist=True,
        )

    def get_ablation_results(self, symbol: str = "EURUSD", timeframe: str = "15m") -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        existing = self.tracker.list_experiments(
            symbol=norm_sym,
            timeframe=timeframe,
            experiment_type="ablation_study",
            limit=20,
        )
        if existing:
            latest_ds = existing[0]["dataset_version"]
            latest_batch = list(reversed([e for e in existing if e["dataset_version"] == latest_ds]))
            return {
                "status": "completed",
                "source": "persisted",
                "symbol": norm_sym,
                "timeframe": timeframe,
                "dataset_version": latest_ds,
                "experiments": latest_batch,
            }

        candles = self._load_candles(norm_sym, timeframe, limit=300)
        signals = self._load_signals(limit=150)
        return self.ablation_runner.run_ablation_suite(
            candles=candles,
            symbol=norm_sym,
            timeframe=timeframe,
            raw_signals=signals,
            persist=True,
        )

    # ------------------------------------------------------------------
    # PERFORMANCE LAB
    # ------------------------------------------------------------------
    def get_performance_summary(self) -> Dict[str, Any]:
        history = self.storage.list_benchmarks(limit=20)
        env = collect_system_environment()
        if history:
            latest = history[0]
            return {
                "status": "available",
                "environment": env,
                "latest_benchmark": latest,
                "benchmark_history": history,
            }
        # Run an initial lightweight real benchmark snapshot if none persisted yet
        initial = self.benchmark_suite.run_full_suite(
            candle_count=100,
            news_count=40,
            workloads=(60, 200),
            persist=True,
        )
        return {
            "status": "available",
            "environment": env,
            "latest_benchmark": initial,
            "benchmark_history": [initial],
        }

    def get_latency_metrics(self) -> Dict[str, Any]:
        history = self.storage.list_benchmarks(limit=1)
        if history and history[0].get("latency"):
            return history[0]["latency"]
        if self._last_latency is None:
            self._last_latency = self.profiler.profile_latency_stages(candle_count=100, news_count=40, iterations=8)
        return self._last_latency

    def get_throughput_metrics(self) -> Dict[str, Any]:
        history = self.storage.list_benchmarks(limit=1)
        if history and history[0].get("throughput"):
            return history[0]["throughput"]
        return {"workloads": self.benchmark_suite.run_throughput_benchmarks(workloads=(60, 200))}

    def get_resource_metrics(self) -> Dict[str, Any]:
        history = self.storage.list_benchmarks(limit=1)
        if history and history[0].get("resources"):
            return {
                "environment": history[0].get("environment") or collect_system_environment(),
                "resources": history[0]["resources"],
            }
        if self._last_resources is None:
            self._last_resources = self.profiler.profile_resources(candle_count=120, news_count=50)
        return {"environment": collect_system_environment(), "resources": self._last_resources}

    def run_performance_benchmark(
        self,
        candle_count: int = 120,
        news_count: int = 50,
        bypass_cooldown: bool = False,
    ) -> Dict[str, Any]:
        guard_key = "perf:benchmark"
        wait_sec = self._guard.try_acquire(guard_key, bypass_cooldown=bypass_cooldown)
        if wait_sec is not None:
            return {
                "status": "throttled",
                "cooldown_remaining_sec": wait_sec,
                "message": "Benchmark executed recently; returning latest persisted run.",
                "latest_benchmark": (self.storage.list_benchmarks(limit=1) or [None])[0],
            }
        try:
            res = self.benchmark_suite.run_full_suite(
                candle_count=candle_count,
                news_count=news_count,
                workloads=(60, 250, 500),
                persist=True,
            )
            self._last_latency = res["latency"]
            self._last_resources = res["resources"]
            return {"status": "completed", "benchmark": res}
        finally:
            self._guard.release(guard_key)

    # ------------------------------------------------------------------
    # VALIDATION LAB
    # ------------------------------------------------------------------
    def get_data_quality(self, symbol: str = "EURUSD", timeframe: str = "15m") -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        candles = self._load_candles(norm_sym, timeframe, limit=300)
        report = self.data_validator.validate_candles(candles, norm_sym, timeframe)
        self.storage.save_validation_run({
            "validation_id": f"val_dq_{uuid.uuid4().hex[:8]}",
            "symbol": norm_sym,
            "timeframe": timeframe,
            "check_type": "data_quality",
            "status": report["status"],
            "summary": report.get("metrics", {}),
            "warnings": report.get("warnings", []),
            "errors": report.get("errors", []),
        })
        return report

    def get_leakage_audit(self, symbol: str = "EURUSD", timeframe: str = "15m") -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        candles = self._load_candles(norm_sym, timeframe, limit=200)
        signals = self._load_signals(limit=150)
        report = self.leakage_detector.run_full_audit(candles, norm_sym, timeframe, raw_signals=signals)
        self.storage.save_validation_run({
            "validation_id": f"val_lk_{uuid.uuid4().hex[:8]}",
            "symbol": norm_sym,
            "timeframe": timeframe,
            "check_type": "leakage",
            "status": report["status"],
            "summary": {"checks_passed": report["checks_passed"], "total_checks": report["total_checks"]},
            "warnings": [c for c in report["checks"] if not c["passed"]],
            "errors": [],
        })
        return report

    def get_validation_backtest_with_costs(
        self,
        symbol: str = "EURUSD",
        timeframe: str = "15m",
        spread_pips: Optional[float] = None,
        slippage_pips: Optional[float] = None,
        commission_bps: Optional[float] = None,
        swap_daily_bps: Optional[float] = None,
    ) -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        candles = self._load_candles(norm_sym, timeframe, limit=300)
        signals = self._load_signals(limit=150)

        pipe = FeaturePipeline()
        data = pipe.prepare_training_dataset(candles, norm_sym, timeframe, signals)
        df = data["df"]
        if df.empty or len(df) < 20:
            return {
                "status": "insufficient_data",
                "symbol": norm_sym,
                "timeframe": timeframe,
                "message": f"Insufficient post-warmup candles ({len(df)}) for chronological OOS cost simulation.",
            }

        X = df[FULL_FEATURE_COLS].fillna(0.0).to_numpy(dtype=np.float32)
        y_ret = data["y_return"]
        prices = df["close"].to_numpy(dtype=float)
        y_p = data["y_price"]
        timestamps = [str(t) for t in data["timestamps"]]

        wf = ResearchWalkForwardEngine(window_mode="expanding", n_splits=3, purge_bars=1, embargo_bars=1, holdout_ratio=0.20)
        wf_res = wf.run_backtest(
            X=X,
            y_return=y_ret,
            current_prices=prices,
            y_future_prices=y_p,
            timestamps=timestamps,
            model_factory=lambda: build_research_model("lightgbm", norm_sym, timeframe),
            symbol=norm_sym,
            timeframe=timeframe,
        )
        if wf_res["status"] != "completed":
            return wf_res

        # Simulate realistic transaction costs over the untouched holdout (or final CV test slice)
        cost_cfg = self.cost_simulator.resolve_cost_config(
            symbol=norm_sym,
            spread_pips=spread_pips,
            slippage_pips=slippage_pips,
            commission_bps=commission_bps,
            swap_daily_bps=swap_daily_bps,
        )
        holdout_len = int(wf_res["holdout_metrics"]["n_holdout"]) if wf_res.get("holdout_metrics") else min(20, len(X) // 3)
        eval_start = len(X) - holdout_len
        fitted_model = wf_res.get("fitted_model")
        fitted_scaler = wf_res.get("fitted_scaler")

        if fitted_model is not None and fitted_scaler is not None:
            X_eval = fitted_scaler.transform(X[eval_start:])
            pred_dirs = []
            for idx_rel, abs_idx in enumerate(range(eval_start, len(X))):
                pr = fitted_model.predict(X_eval[idx_rel : idx_rel + 1], float(prices[abs_idx]), timestamps[abs_idx], norm_sym, timeframe)
                pred_dirs.append(1 if pr.direction == "Bullish" else (-1 if pr.direction == "Bearish" else 0))
            cost_res = self.cost_simulator.simulate(
                symbol=norm_sym,
                timeframe=timeframe,
                y_true_return=y_ret[eval_start:],
                y_pred_dir=np.asarray(pred_dirs, dtype=int),
                current_prices=prices[eval_start:],
                cost_config=cost_cfg,
            )
        else:
            cost_res = {"status": "insufficient_holdout_data", "research_only": True, "live_execution_connected": False}

        return {
            "status": "completed",
            "symbol": norm_sym,
            "timeframe": timeframe,
            "walk_forward": {
                "window_mode": wf_res["window_mode"],
                "purge_bars": wf_res["purge_bars"],
                "embargo_bars": wf_res["embargo_bars"],
                "train_period": wf_res["train_period"],
                "val_period": wf_res["val_period"],
                "test_period": wf_res["test_period"],
                "windows": wf_res["windows"],
                "cv_metrics": wf_res["cv_metrics"],
                "holdout_metrics": wf_res["holdout_metrics"],
            },
            "transaction_cost_simulation": cost_res,
        }

    def get_drift_status(self, symbol: str = "EURUSD", timeframe: str = "15m") -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        candles = self._load_candles(norm_sym, timeframe, limit=300)
        signals = self._load_signals(limit=150)
        current = self.drift_monitor.evaluate_drift(candles, norm_sym, timeframe, raw_signals=signals, persist=True)
        history = self.storage.list_drift_snapshots(symbol=norm_sym, timeframe=timeframe, limit=15)
        return {
            **current,
            "history": history,
        }

    def get_prediction_audit(self, symbol: Optional[str] = None, limit: int = 50) -> Dict[str, Any]:
        return self.prediction_audit.audit_ledger(symbol=symbol, limit=limit)

    def get_validation_summary(self, symbol: str = "EURUSD", timeframe: str = "15m") -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        dq = self.get_data_quality(norm_sym, timeframe)
        leak = self.get_leakage_audit(norm_sym, timeframe)
        drift = self.get_drift_status(norm_sym, timeframe)
        audit = self.get_prediction_audit(symbol=norm_sym, limit=30)
        backtest_cost = self.get_validation_backtest_with_costs(norm_sym, timeframe)

        statuses = [dq["status"], leak["status"], audit["audit_status"]]
        overall = "FAIL" if "FAIL" in statuses else ("WARNING" if ("WARNING" in statuses or drift["drift_status"] in ("ALERT", "WATCH")) else "PASS")

        return {
            "symbol": norm_sym,
            "timeframe": timeframe,
            "overall_status": overall,
            "data_quality": dq,
            "leakage": leak,
            "drift": drift,
            "prediction_audit": audit,
            "backtest_and_costs": backtest_cost,
        }
