"""
SignalFlow AI - Quant Labs SQLite Persistence Layer
Stores experiment metadata, walk-forward backtests, performance benchmarks,
and validation/drift audit snapshots cleanly without altering production tables.
"""

import json
import sqlite3
import logging
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

from config import config
from src.forex_data.base import normalize_forex_symbol
from src.market_universe.registry import market_universe_registry

logger = logging.getLogger(__name__)


class QuantLabsStorage:
    """
    Manages dedicated SQLite tables for Quant Research, Performance, and Validation Labs.
    Supports both persistent SQLite files and ':memory:' connections for deterministic testing.
    """

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or config.sqlite_db_path
        self._mem_conn: Optional[sqlite3.Connection] = None
        self.init_db()

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        if self.db_path == ":memory:":
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
                self._mem_conn.row_factory = sqlite3.Row
            yield self._mem_conn
            return

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def init_db(self) -> None:
        """Initializes all Quant Labs tables and indices idempotently."""
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS quant_experiments (
                    experiment_id TEXT PRIMARY KEY,
                    experiment_type TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    feature_config TEXT NOT NULL,
                    dataset_version TEXT NOT NULL,
                    git_commit TEXT,
                    train_period TEXT,
                    val_period TEXT,
                    test_period TEXT,
                    hyperparameters_json TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    explainability_json TEXT,
                    windows_json TEXT,
                    status TEXT NOT NULL DEFAULT 'completed',
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_qexp_sym_tf_type
                ON quant_experiments (symbol, timeframe, experiment_type, created_at)
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS quant_benchmarks (
                    benchmark_id TEXT PRIMARY KEY,
                    benchmark_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    workload_size INTEGER NOT NULL,
                    environment_json TEXT NOT NULL,
                    latency_json TEXT NOT NULL,
                    throughput_json TEXT NOT NULL,
                    resources_json TEXT NOT NULL,
                    before_after_json TEXT,
                    git_commit TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_qbench_cat_ts
                ON quant_benchmarks (category, created_at)
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS quant_validation_runs (
                    validation_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    check_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    warnings_json TEXT NOT NULL,
                    errors_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_qval_type_ts
                ON quant_validation_runs (check_type, symbol, created_at)
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS quant_drift_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    drift_status TEXT NOT NULL,
                    psi_max REAL NOT NULL,
                    ks_pvalue_min REAL NOT NULL,
                    rolling_error_delta REAL NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_qdrift_sym_ts
                ON quant_drift_snapshots (symbol, timeframe, created_at)
            """)
            for tbl in ("quant_experiments", "quant_validation_runs", "quant_drift_snapshots"):
                t_cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                if "is_legacy" not in t_cols:
                    conn.execute(f"ALTER TABLE {tbl} ADD COLUMN is_legacy INTEGER DEFAULT 0")
                for old_s, new_s in (("EUR/USD", "EURUSD"), ("GBP/USD", "GBPUSD"), ("XAU/USD", "XAUUSD"), ("XAG/USD", "XAGUSD")):
                    conn.execute(f"UPDATE {tbl} SET symbol = ?, is_legacy = 0 WHERE symbol = ?", (new_s, old_s))
                for row in conn.execute(f"SELECT DISTINCT symbol FROM {tbl}").fetchall():
                    if not market_universe_registry.is_supported(row["symbol"]):
                        conn.execute(f"UPDATE {tbl} SET is_legacy = 1 WHERE symbol = ?", (row["symbol"],))
            conn.commit()

    def save_experiment(self, record: Dict[str, Any]) -> str:
        """Persists a reproducible research experiment record strictly for supported instruments."""
        norm_sym = normalize_forex_symbol(record["symbol"], strict=True)
        created_at = record.get("created_at") or datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO quant_experiments (
                    experiment_id, experiment_type, symbol, timeframe,
                    model_name, model_version, feature_config, dataset_version,
                    git_commit, train_period, val_period, test_period,
                    hyperparameters_json, metrics_json, explainability_json,
                    windows_json, status, is_legacy, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    record["experiment_id"],
                    record["experiment_type"],
                    norm_sym,
                    record["timeframe"],
                    record["model_name"],
                    record["model_version"],
                    record["feature_config"],
                    record["dataset_version"],
                    record.get("git_commit"),
                    record.get("train_period"),
                    record.get("val_period"),
                    record.get("test_period"),
                    json.dumps(record.get("hyperparameters", {})),
                    json.dumps(record.get("metrics", {})),
                    json.dumps(record.get("explainability", {})),
                    json.dumps(record.get("windows", [])),
                    record.get("status", "completed"),
                    created_at,
                ),
            )
            conn.commit()
        return record["experiment_id"]

    def list_experiments(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        experiment_type: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Retrieves persisted research experiments ordered newest-first."""
        query = "SELECT * FROM quant_experiments WHERE 1=1"
        params: List[Any] = []
        if symbol:
            query += " AND symbol = ?"
            params.append(normalize_forex_symbol(symbol))
        if timeframe:
            query += " AND timeframe = ?"
            params.append(timeframe)
        if experiment_type:
            query += " AND experiment_type = ?"
            params.append(experiment_type)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()

        results = []
        for r in rows:
            results.append({
                "experiment_id": r["experiment_id"],
                "experiment_type": r["experiment_type"],
                "symbol": r["symbol"],
                "timeframe": r["timeframe"],
                "model_name": r["model_name"],
                "model_version": r["model_version"],
                "feature_config": r["feature_config"],
                "dataset_version": r["dataset_version"],
                "git_commit": r["git_commit"],
                "train_period": r["train_period"],
                "val_period": r["val_period"],
                "test_period": r["test_period"],
                "hyperparameters": json.loads(r["hyperparameters_json"] or "{}"),
                "metrics": json.loads(r["metrics_json"] or "{}"),
                "explainability": json.loads(r["explainability_json"] or "{}"),
                "windows": json.loads(r["windows_json"] or "[]"),
                "status": r["status"],
                "created_at": r["created_at"],
            })
        return results

    def save_benchmark(self, record: Dict[str, Any]) -> str:
        """Persists a hardware/latency/throughput benchmark record."""
        created_at = record.get("created_at") or datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO quant_benchmarks (
                    benchmark_id, benchmark_name, category, workload_size,
                    environment_json, latency_json, throughput_json,
                    resources_json, before_after_json, git_commit, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["benchmark_id"],
                    record["benchmark_name"],
                    record["category"],
                    int(record["workload_size"]),
                    json.dumps(record.get("environment", {})),
                    json.dumps(record.get("latency", {})),
                    json.dumps(record.get("throughput", {})),
                    json.dumps(record.get("resources", {})),
                    json.dumps(record.get("before_after")) if record.get("before_after") is not None else None,
                    record.get("git_commit"),
                    created_at,
                ),
            )
            conn.commit()
        return record["benchmark_id"]

    def list_benchmarks(self, category: Optional[str] = None, limit: int = 30) -> List[Dict[str, Any]]:
        """Retrieves persisted benchmark runs ordered newest-first."""
        query = "SELECT * FROM quant_benchmarks WHERE 1=1"
        params: List[Any] = []
        if category:
            query += " AND category = ?"
            params.append(category)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()

        results = []
        for r in rows:
            results.append({
                "benchmark_id": r["benchmark_id"],
                "benchmark_name": r["benchmark_name"],
                "category": r["category"],
                "workload_size": r["workload_size"],
                "environment": json.loads(r["environment_json"] or "{}"),
                "latency": json.loads(r["latency_json"] or "{}"),
                "throughput": json.loads(r["throughput_json"] or "{}"),
                "resources": json.loads(r["resources_json"] or "{}"),
                "before_after": json.loads(r["before_after_json"]) if r["before_after_json"] else None,
                "git_commit": r["git_commit"],
                "created_at": r["created_at"],
            })
        return results

    def save_validation_run(self, record: Dict[str, Any]) -> str:
        """Persists a validation audit run strictly for supported instruments."""
        norm_sym = normalize_forex_symbol(record["symbol"], strict=True)
        created_at = record.get("created_at") or datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO quant_validation_runs (
                    validation_id, symbol, timeframe, check_type, status,
                    summary_json, warnings_json, errors_json, is_legacy, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    record["validation_id"],
                    norm_sym,
                    record["timeframe"],
                    record["check_type"],
                    record["status"],
                    json.dumps(record.get("summary", {})),
                    json.dumps(record.get("warnings", [])),
                    json.dumps(record.get("errors", [])),
                    created_at,
                ),
            )
            conn.commit()
        return record["validation_id"]

    def list_validation_runs(
        self,
        check_type: Optional[str] = None,
        symbol: Optional[str] = None,
        limit: int = 30,
    ) -> List[Dict[str, Any]]:
        """Retrieves historical validation audit runs."""
        query = "SELECT * FROM quant_validation_runs WHERE 1=1"
        params: List[Any] = []
        if check_type:
            query += " AND check_type = ?"
            params.append(check_type)
        if symbol:
            query += " AND symbol = ?"
            params.append(normalize_forex_symbol(symbol))
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            {
                "validation_id": r["validation_id"],
                "symbol": r["symbol"],
                "timeframe": r["timeframe"],
                "check_type": r["check_type"],
                "status": r["status"],
                "summary": json.loads(r["summary_json"] or "{}"),
                "warnings": json.loads(r["warnings_json"] or "[]"),
                "errors": json.loads(r["errors_json"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def save_drift_snapshot(self, record: Dict[str, Any]) -> str:
        """Persists a statistical drift snapshot strictly for supported instruments."""
        norm_sym = normalize_forex_symbol(record["symbol"], strict=True)
        created_at = record.get("created_at") or datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO quant_drift_snapshots (
                    snapshot_id, symbol, timeframe, model_version,
                    drift_status, psi_max, ks_pvalue_min,
                    rolling_error_delta, details_json, is_legacy, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    record["snapshot_id"],
                    norm_sym,
                    record["timeframe"],
                    record["model_version"],
                    record["drift_status"],
                    float(record.get("psi_max", 0.0)),
                    float(record.get("ks_pvalue_min", 1.0)),
                    float(record.get("rolling_error_delta", 0.0)),
                    json.dumps(record.get("details", {})),
                    created_at,
                ),
            )
            conn.commit()
        return record["snapshot_id"]

    def list_drift_snapshots(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        limit: int = 30,
    ) -> List[Dict[str, Any]]:
        """Retrieves historical drift monitoring snapshots."""
        query = "SELECT * FROM quant_drift_snapshots WHERE 1=1"
        params: List[Any] = []
        if symbol:
            query += " AND symbol = ?"
            params.append(normalize_forex_symbol(symbol))
        if timeframe:
            query += " AND timeframe = ?"
            params.append(timeframe)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            {
                "snapshot_id": r["snapshot_id"],
                "symbol": r["symbol"],
                "timeframe": r["timeframe"],
                "model_version": r["model_version"],
                "drift_status": r["drift_status"],
                "psi_max": r["psi_max"],
                "ks_pvalue_min": r["ks_pvalue_min"],
                "rolling_error_delta": r["rolling_error_delta"],
                "details": json.loads(r["details_json"] or "{}"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
