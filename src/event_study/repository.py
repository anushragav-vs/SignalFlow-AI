"""
SignalFlow AI - Event Study SQLite Persistence Layer
Creates and manages dedicated Event Study tables (`event_study_runs`,
`event_study_events`, alongside `event_study_benchmark_candles`) non-destructively
without altering or deleting any existing news or historical market records.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Sequence

from config import config
from src.event_study.models import (
    EventReturnObservation,
    EventStudyRunConfig,
    EventStudyRunSummary,
)
from src.market_universe.registry import market_universe_registry


class EventStudyRepository:
    """Dedicated SQLite repository for reproducible Event Study runs and event rows."""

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
        """Initializes Event Study tables & indices idempotently (zero destructive mutations)."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS event_study_runs (
                    run_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    error_message TEXT,
                    config_json TEXT NOT NULL,
                    methodology_json TEXT NOT NULL,
                    limitations_json TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    universe_coverage_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_es_runs_created
                ON event_study_runs (created_at DESC)
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS event_study_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    event_key TEXT NOT NULL,
                    signal_id INTEGER NOT NULL,
                    canonical_symbol TEXT NOT NULL,
                    asset_class TEXT NOT NULL,
                    headline TEXT NOT NULL,
                    sentiment TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    confidence_bucket TEXT NOT NULL,
                    publisher TEXT NOT NULL,
                    event_category TEXT,
                    event_group_id TEXT NOT NULL,
                    is_primary_in_group INTEGER NOT NULL DEFAULT 1,
                    published_timestamp TEXT NOT NULL,
                    event_timestamp TEXT NOT NULL,
                    timestamp_source TEXT NOT NULL,
                    event_window TEXT NOT NULL,
                    candle_timeframe TEXT NOT NULL,
                    entry_timestamp TEXT,
                    exit_timestamp TEXT,
                    entry_price REAL,
                    exit_price REAL,
                    session_status TEXT NOT NULL,
                    candle_provider TEXT,
                    retrieved_at TEXT,
                    actual_return REAL,
                    benchmark_symbol TEXT,
                    benchmark_methodology TEXT NOT NULL,
                    benchmark_entry_price REAL,
                    benchmark_exit_price REAL,
                    benchmark_return REAL,
                    abnormal_return REAL,
                    market_model_alpha REAL,
                    market_model_beta REAL,
                    direction_correct INTEGER,
                    false_positive INTEGER,
                    data_status TEXT NOT NULL,
                    notes TEXT,
                    is_legacy INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(run_id, event_key)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_es_events_run_filter
                ON event_study_events (run_id, canonical_symbol, event_window, sentiment, event_timestamp)
                """
            )

            # Non-destructive column guard for future migrations & legacy tagging
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(event_study_events)").fetchall()}
            if "is_legacy" not in cols:
                conn.execute("ALTER TABLE event_study_events ADD COLUMN is_legacy INTEGER NOT NULL DEFAULT 0")
            for row in conn.execute("SELECT DISTINCT canonical_symbol FROM event_study_events").fetchall():
                if not market_universe_registry.is_supported(row["canonical_symbol"]):
                    conn.execute(
                        "UPDATE event_study_events SET is_legacy = 1 WHERE canonical_symbol = ?",
                        (row["canonical_symbol"],),
                    )
            conn.commit()

    def create_or_update_run(self, summary: EventStudyRunSummary) -> None:
        summary_payload = {
            "overall_summary": summary.overall_summary.model_dump(),
            "window_summaries": {k: v.model_dump() for k, v in summary.window_summaries.items()},
            "car_series": summary.car_series,
            "breakdowns": {k: [row.model_dump() for row in rows] for k, rows in summary.breakdowns.items()},
        }
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO event_study_runs (
                    run_id, status, created_at, completed_at, error_message,
                    config_json, methodology_json, limitations_json,
                    summary_json, universe_coverage_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status=excluded.status,
                    completed_at=excluded.completed_at,
                    error_message=excluded.error_message,
                    config_json=excluded.config_json,
                    methodology_json=excluded.methodology_json,
                    limitations_json=excluded.limitations_json,
                    summary_json=excluded.summary_json,
                    universe_coverage_json=excluded.universe_coverage_json
                """,
                (
                    summary.run_id,
                    summary.status,
                    summary.created_at,
                    summary.completed_at,
                    summary.error_message,
                    json.dumps(summary.config.model_dump()),
                    json.dumps(summary.methodology),
                    json.dumps(summary.limitations),
                    json.dumps(summary_payload),
                    json.dumps(summary.universe_coverage),
                ),
            )
            conn.commit()

    def save_events(self, run_id: str, observations: Sequence[EventReturnObservation]) -> int:
        if not observations:
            return 0
        with self._get_conn() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO event_study_events (
                    run_id, event_key, signal_id, canonical_symbol, asset_class,
                    headline, sentiment, confidence, confidence_bucket, publisher,
                    event_category, event_group_id, is_primary_in_group,
                    published_timestamp, event_timestamp, timestamp_source,
                    event_window, candle_timeframe, entry_timestamp, exit_timestamp,
                    entry_price, exit_price, session_status, candle_provider, retrieved_at,
                    actual_return, benchmark_symbol, benchmark_methodology,
                    benchmark_entry_price, benchmark_exit_price, benchmark_return,
                    abnormal_return, market_model_alpha, market_model_beta,
                    direction_correct, false_positive, data_status, notes, is_legacy
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                [
                    (
                        run_id,
                        o.event_key,
                        o.signal_id,
                        o.canonical_symbol,
                        o.asset_class,
                        o.headline,
                        o.sentiment,
                        float(o.confidence),
                        o.confidence_bucket,
                        o.publisher,
                        o.event_category,
                        o.event_group_id,
                        1 if o.is_primary_in_group else 0,
                        o.published_timestamp,
                        o.event_timestamp,
                        o.timestamp_source,
                        o.event_window,
                        o.candle_timeframe,
                        o.entry_timestamp,
                        o.exit_timestamp,
                        o.entry_price,
                        o.exit_price,
                        o.session_status,
                        o.candle_provider,
                        o.retrieved_at,
                        o.actual_return,
                        o.benchmark_symbol,
                        o.benchmark_methodology,
                        o.benchmark_entry_price,
                        o.benchmark_exit_price,
                        o.benchmark_return,
                        o.abnormal_return,
                        o.market_model_alpha,
                        o.market_model_beta,
                        None if o.direction_correct is None else (1 if o.direction_correct else 0),
                        None if o.false_positive is None else (1 if o.false_positive else 0),
                        o.data_status,
                        o.notes,
                        0 if market_universe_registry.is_supported(o.canonical_symbol) else 1,
                    )
                    for o in observations
                ],
            )
            conn.commit()
            return len(observations)

    @staticmethod
    def _row_to_run_summary(row: sqlite3.Row) -> EventStudyRunSummary:
        summary_data = json.loads(row["summary_json"] or "{}")
        return EventStudyRunSummary(
            run_id=row["run_id"],
            status=row["status"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
            error_message=row["error_message"],
            config=EventStudyRunConfig(**json.loads(row["config_json"] or "{}")),
            methodology=json.loads(row["methodology_json"] or "{}"),
            limitations=json.loads(row["limitations_json"] or "[]"),
            overall_summary=summary_data.get("overall_summary") or {},
            window_summaries=summary_data.get("window_summaries") or {},
            car_series=summary_data.get("car_series") or {},
            breakdowns=summary_data.get("breakdowns") or {},
            universe_coverage=json.loads(row["universe_coverage_json"] or "{}"),
        )

    def get_run(self, run_id: str) -> Optional[EventStudyRunSummary]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM event_study_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if not row:
            return None
        return self._row_to_run_summary(row)

    def get_latest_run(self, completed_only: bool = True) -> Optional[EventStudyRunSummary]:
        with self._get_conn() as conn:
            if completed_only:
                row = conn.execute(
                    "SELECT * FROM event_study_runs WHERE status = 'completed' ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
                if not row:
                    row = conn.execute(
                        "SELECT * FROM event_study_runs ORDER BY created_at DESC LIMIT 1"
                    ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM event_study_runs ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
        if not row:
            return None
        return self._row_to_run_summary(row)

    def list_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT run_id, status, created_at, completed_at, error_message, config_json FROM event_study_runs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "run_id": r["run_id"],
                "status": r["status"],
                "created_at": r["created_at"],
                "completed_at": r["completed_at"],
                "error_message": r["error_message"],
                "config": json.loads(r["config_json"] or "{}"),
            }
            for r in rows
        ]

    def query_events(
        self,
        run_id: str,
        symbol: Optional[str] = None,
        sentiment: Optional[str] = None,
        window: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        primary_only: bool = False,
        limit: int = 500,
    ) -> List[EventReturnObservation]:
        query = "SELECT * FROM event_study_events WHERE run_id = ? AND is_legacy = 0"
        params: List[Any] = [run_id]

        if symbol and symbol.upper() != "ALL":
            query += " AND canonical_symbol = ?"
            params.append(symbol)
        if sentiment and sentiment.upper() != "ALL":
            query += " AND sentiment = ?"
            params.append(sentiment)
        if window and window.upper() != "ALL":
            query += " AND event_window = ?"
            params.append(window)
        if start_date:
            query += " AND event_timestamp >= ?"
            params.append(start_date.strip())
        if end_date:
            end_val = end_date.strip()
            if len(end_val) <= 10:
                end_val = f"{end_val}T23:59:59Z"
            query += " AND event_timestamp <= ?"
            params.append(end_val)
        if primary_only:
            query += " AND is_primary_in_group = 1"

        query += " ORDER BY event_timestamp ASC, signal_id ASC LIMIT ?"
        params.append(limit)

        with self._get_conn() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            EventReturnObservation(
                event_key=r["event_key"],
                signal_id=int(r["signal_id"]),
                canonical_symbol=r["canonical_symbol"],
                asset_class=r["asset_class"],
                headline=r["headline"],
                sentiment=r["sentiment"],
                confidence=float(r["confidence"]),
                confidence_bucket=r["confidence_bucket"],
                publisher=r["publisher"],
                event_category=r["event_category"],
                event_group_id=r["event_group_id"],
                is_primary_in_group=bool(r["is_primary_in_group"]),
                published_timestamp=r["published_timestamp"],
                event_timestamp=r["event_timestamp"],
                timestamp_source=r["timestamp_source"],
                event_window=r["event_window"],
                candle_timeframe=r["candle_timeframe"],
                entry_timestamp=r["entry_timestamp"],
                exit_timestamp=r["exit_timestamp"],
                entry_price=r["entry_price"],
                exit_price=r["exit_price"],
                session_status=r["session_status"],
                candle_provider=r["candle_provider"],
                retrieved_at=r["retrieved_at"],
                actual_return=r["actual_return"],
                benchmark_symbol=r["benchmark_symbol"],
                benchmark_methodology=r["benchmark_methodology"],
                benchmark_entry_price=r["benchmark_entry_price"],
                benchmark_exit_price=r["benchmark_exit_price"],
                benchmark_return=r["benchmark_return"],
                abnormal_return=r["abnormal_return"],
                market_model_alpha=r["market_model_alpha"],
                market_model_beta=r["market_model_beta"],
                direction_correct=None if r["direction_correct"] is None else bool(r["direction_correct"]),
                false_positive=None if r["false_positive"] is None else bool(r["false_positive"]),
                data_status=r["data_status"],
                notes=r["notes"],
            )
            for r in rows
        ]
