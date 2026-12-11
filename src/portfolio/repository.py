"""
SignalFlow AI - Portfolio SQLite Persistence Layer
Stores saved portfolio configurations (`portfolio_configs`) and reproducible analysis
runs (`portfolio_runs`) inside dedicated tables isolated from live signal & prediction stores.
"""

from contextlib import contextmanager
import json
import logging
import sqlite3
from typing import Iterator, List, Optional

from config import config
from src.portfolio.models import (
    PortfolioAnalysisReport,
    PortfolioRunListItem,
    SavedPortfolioConfig,
)

logger = logging.getLogger(__name__)


class PortfolioRepository:
    """Dedicated SQLite repository for portfolio configurations and analysis reports."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or config.sqlite_db_path
        self._mem_conn: Optional[sqlite3.Connection] = None
        self.init_db()

    @contextmanager
    def _get_conn(self) -> Iterator[sqlite3.Connection]:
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
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS portfolio_configs (
                    portfolio_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    symbols_json TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    optimization_method TEXT NOT NULL,
                    weights_json TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS portfolio_runs (
                    run_id TEXT PRIMARY KEY,
                    portfolio_id TEXT,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    symbols_json TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    optimization_method TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    total_return_pct REAL,
                    sharpe_ratio REAL,
                    max_drawdown_pct REAL,
                    error_message TEXT,
                    report_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_portfolio_runs_created
                ON portfolio_runs (created_at DESC)
                """
            )

    def save_config(self, record: SavedPortfolioConfig) -> None:
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO portfolio_configs (
                    portfolio_id, name, symbols_json, timeframe, optimization_method,
                    weights_json, config_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(portfolio_id) DO UPDATE SET
                    name = excluded.name,
                    symbols_json = excluded.symbols_json,
                    timeframe = excluded.timeframe,
                    optimization_method = excluded.optimization_method,
                    weights_json = excluded.weights_json,
                    config_json = excluded.config_json,
                    updated_at = excluded.updated_at
                """,
                (
                    record.portfolio_id,
                    record.name,
                    json.dumps(record.symbols),
                    record.timeframe,
                    record.optimization_method,
                    json.dumps(record.weights),
                    record.config.model_dump_json(),
                    record.created_at,
                    record.updated_at,
                ),
            )

    def get_config(self, portfolio_id: str) -> Optional[SavedPortfolioConfig]:
        pid = (portfolio_id or "").strip()
        if not pid:
            return None
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM portfolio_configs WHERE portfolio_id = ?",
                (pid,),
            ).fetchone()
        if not row:
            return None
        try:
            return SavedPortfolioConfig(
                portfolio_id=row["portfolio_id"],
                name=row["name"],
                symbols=json.loads(row["symbols_json"]),
                timeframe=row["timeframe"],
                optimization_method=row["optimization_method"],
                weights=json.loads(row["weights_json"]),
                config=json.loads(row["config_json"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
        except Exception as exc:
            logger.warning(f"Skipping corrupted saved portfolio config '{pid}': {exc}")
            return None

    def list_configs(self, limit: int = 50) -> List[SavedPortfolioConfig]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM portfolio_configs ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        results: List[SavedPortfolioConfig] = []
        for r in rows:
            try:
                results.append(
                    SavedPortfolioConfig(
                        portfolio_id=r["portfolio_id"],
                        name=r["name"],
                        symbols=json.loads(r["symbols_json"]),
                        timeframe=r["timeframe"],
                        optimization_method=r["optimization_method"],
                        weights=json.loads(r["weights_json"]),
                        config=json.loads(r["config_json"]),
                        created_at=r["created_at"],
                        updated_at=r["updated_at"],
                    )
                )
            except Exception as exc:
                logger.warning(f"Skipping invalid saved portfolio config '{r['portfolio_id']}': {exc}")
        return results

    def delete_config(self, portfolio_id: str) -> bool:
        with self._get_conn() as conn:
            cur = conn.execute(
                "DELETE FROM portfolio_configs WHERE portfolio_id = ?",
                (portfolio_id,),
            )
            return cur.rowcount > 0

    def save_run(self, report: PortfolioAnalysisReport) -> None:
        m = report.risk_metrics
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO portfolio_runs (
                    run_id, portfolio_id, name, status, symbols_json, timeframe,
                    optimization_method, created_at, completed_at,
                    total_return_pct, sharpe_ratio, max_drawdown_pct, error_message, report_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status = excluded.status,
                    completed_at = excluded.completed_at,
                    total_return_pct = excluded.total_return_pct,
                    sharpe_ratio = excluded.sharpe_ratio,
                    max_drawdown_pct = excluded.max_drawdown_pct,
                    error_message = excluded.error_message,
                    report_json = excluded.report_json
                """,
                (
                    report.run_id,
                    report.portfolio_id,
                    report.name,
                    report.status,
                    json.dumps(report.config.symbols),
                    report.config.timeframe,
                    report.config.optimization_method,
                    report.created_at,
                    report.completed_at,
                    m.total_return_pct if m else None,
                    m.sharpe_ratio if m else None,
                    m.max_drawdown_pct if m else None,
                    report.error_message,
                    report.model_dump_json(),
                ),
            )

    def get_run(self, run_id: str) -> Optional[PortfolioAnalysisReport]:
        rid = (run_id or "").strip()
        if not rid:
            return None
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT report_json FROM portfolio_runs WHERE run_id = ?",
                (rid,),
            ).fetchone()
        if not row:
            return None
        try:
            return PortfolioAnalysisReport.model_validate_json(row["report_json"])
        except Exception as exc:
            logger.warning(f"Failed to parse stored portfolio run '{rid}': {exc}")
            return None

    def list_runs(self, limit: int = 30) -> List[PortfolioRunListItem]:
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT run_id, portfolio_id, name, status, symbols_json, timeframe,
                       optimization_method, created_at, completed_at,
                       total_return_pct, sharpe_ratio, max_drawdown_pct, error_message
                FROM portfolio_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out: List[PortfolioRunListItem] = []
        for r in rows:
            try:
                out.append(
                    PortfolioRunListItem(
                        run_id=r["run_id"],
                        portfolio_id=r["portfolio_id"],
                        name=r["name"],
                        status=r["status"],
                        symbols=json.loads(r["symbols_json"]),
                        timeframe=r["timeframe"],
                        optimization_method=r["optimization_method"],
                        created_at=r["created_at"],
                        completed_at=r["completed_at"],
                        total_return_pct=r["total_return_pct"],
                        sharpe_ratio=r["sharpe_ratio"],
                        max_drawdown_pct=r["max_drawdown_pct"],
                        error_message=r["error_message"],
                    )
                )
            except Exception as exc:
                logger.warning(f"Skipping corrupted portfolio run summary '{r['run_id']}': {exc}")
        return out
