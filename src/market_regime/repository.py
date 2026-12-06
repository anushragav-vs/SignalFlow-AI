"""
SignalFlow AI - Market Regime & Conditional Analysis SQLite Repository
Persists historical regime intervals, instrument regime snapshots, conditional
analysis runs, and event-level regime observations in dedicated tables without
altering or deleting existing user news, market candles, or prediction records.
"""

from contextlib import contextmanager
import json
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Sequence

from config import config
from src.market_regime.models import (
    ConditionalAnalysisConfig,
    ConditionalAnalysisSummary,
    ConditionalBreakdownRow,
    ConditionalEventObservation,
    InstrumentRegimeTimeline,
    REGIME_CATEGORIES,
    REGIME_LABELS,
    RegimeConfig,
    RegimeDistributionRow,
    RegimeFeatures,
    RegimeInterval,
    RegimeTransitionStats,
)
from src.event_study.models import StatisticalSummary
from src.market_universe.registry import market_universe_registry


class MarketRegimeRepository:
    """Dedicated SQLite repository for Market Regime timelines and Conditional Event Studies."""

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
        """Creates Market Regime tables & indices idempotently without modifying existing data."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS market_regime_snapshots (
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    asset_class TEXT NOT NULL,
                    trading_calendar TEXT NOT NULL,
                    status TEXT NOT NULL,
                    calculated_at TEXT NOT NULL,
                    candle_count INTEGER NOT NULL DEFAULT 0,
                    classified_bar_count INTEGER NOT NULL DEFAULT 0,
                    warmup_bars INTEGER NOT NULL DEFAULT 0,
                    incomplete_skipped INTEGER NOT NULL DEFAULT 0,
                    gap_count INTEGER NOT NULL DEFAULT 0,
                    coverage_start TEXT,
                    coverage_end TEXT,
                    current_regime TEXT,
                    current_regime_label TEXT,
                    current_bar_timestamp TEXT,
                    current_features_json TEXT,
                    distribution_json TEXT NOT NULL,
                    total_transitions INTEGER NOT NULL DEFAULT 0,
                    transitions_json TEXT NOT NULL,
                    transition_matrix_json TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    data_warnings_json TEXT NOT NULL,
                    is_legacy INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (symbol, timeframe)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS market_regime_intervals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    asset_class TEXT NOT NULL,
                    regime TEXT NOT NULL,
                    start_timestamp TEXT NOT NULL,
                    end_timestamp TEXT NOT NULL,
                    duration_minutes REAL NOT NULL,
                    bar_count INTEGER NOT NULL,
                    mean_adx REAL,
                    mean_atr_norm REAL,
                    mean_realized_vol REAL,
                    mean_efficiency_ratio REAL,
                    mean_vol_percentile REAL,
                    is_legacy INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(symbol, timeframe, start_timestamp)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_mr_intervals_sym_tf
                ON market_regime_intervals (symbol, timeframe, start_timestamp)
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS market_regime_conditional_runs (
                    run_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    error_message TEXT,
                    config_json TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    methodology_json TEXT NOT NULL,
                    limitations_json TEXT NOT NULL,
                    universe_coverage_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_mr_cond_runs_created
                ON market_regime_conditional_runs (created_at DESC)
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS market_regime_conditional_events (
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
                    pre_event_regime TEXT NOT NULL,
                    previous_regime TEXT,
                    regime_transition_recent INTEGER NOT NULL DEFAULT 0,
                    regime_timeframe TEXT NOT NULL,
                    regime_bar_timestamp TEXT,
                    regime_bar_close_timestamp TEXT,
                    regime_lag_minutes REAL,
                    regime_adx REAL,
                    regime_atr_norm REAL,
                    regime_realized_vol REAL,
                    regime_ma_slope_norm REAL,
                    regime_efficiency_ratio REAL,
                    regime_vol_percentile REAL,
                    regime_status TEXT NOT NULL,
                    entry_timestamp TEXT,
                    exit_timestamp TEXT,
                    entry_price REAL,
                    exit_price REAL,
                    session_status TEXT NOT NULL,
                    actual_return REAL,
                    benchmark_symbol TEXT,
                    benchmark_methodology TEXT NOT NULL,
                    benchmark_return REAL,
                    abnormal_return REAL,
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
                CREATE INDEX IF NOT EXISTS idx_mr_cond_events_filter
                ON market_regime_conditional_events (run_id, canonical_symbol, event_window, pre_event_regime, sentiment, event_timestamp)
                """
            )

            # Tag non-active symbols cleanly without deleting rows
            for table, sym_col in (
                ("market_regime_snapshots", "symbol"),
                ("market_regime_intervals", "symbol"),
                ("market_regime_conditional_events", "canonical_symbol"),
            ):
                for row in conn.execute(f"SELECT DISTINCT {sym_col} AS sym FROM {table}").fetchall():
                    if not market_universe_registry.is_supported(row["sym"]):
                        conn.execute(f"UPDATE {table} SET is_legacy = 1 WHERE {sym_col} = ?", (row["sym"],))
            conn.commit()

    def save_timeline(self, timeline: InstrumentRegimeTimeline) -> None:
        """
        Idempotently persists an instrument's regime snapshot and historical intervals
        for (symbol, timeframe), replacing prior intervals for the identical slice cleanly.
        """
        is_legacy = 0 if market_universe_registry.is_supported(timeline.symbol) else 1
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO market_regime_snapshots (
                    symbol, timeframe, display_name, asset_class, trading_calendar, status,
                    calculated_at, candle_count, classified_bar_count, warmup_bars,
                    incomplete_skipped, gap_count, coverage_start, coverage_end,
                    current_regime, current_regime_label, current_bar_timestamp,
                    current_features_json, distribution_json, total_transitions,
                    transitions_json, transition_matrix_json, config_json,
                    data_warnings_json, is_legacy
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, timeframe) DO UPDATE SET
                    display_name=excluded.display_name,
                    asset_class=excluded.asset_class,
                    trading_calendar=excluded.trading_calendar,
                    status=excluded.status,
                    calculated_at=excluded.calculated_at,
                    candle_count=excluded.candle_count,
                    classified_bar_count=excluded.classified_bar_count,
                    warmup_bars=excluded.warmup_bars,
                    incomplete_skipped=excluded.incomplete_skipped,
                    gap_count=excluded.gap_count,
                    coverage_start=excluded.coverage_start,
                    coverage_end=excluded.coverage_end,
                    current_regime=excluded.current_regime,
                    current_regime_label=excluded.current_regime_label,
                    current_bar_timestamp=excluded.current_bar_timestamp,
                    current_features_json=excluded.current_features_json,
                    distribution_json=excluded.distribution_json,
                    total_transitions=excluded.total_transitions,
                    transitions_json=excluded.transitions_json,
                    transition_matrix_json=excluded.transition_matrix_json,
                    config_json=excluded.config_json,
                    data_warnings_json=excluded.data_warnings_json,
                    is_legacy=excluded.is_legacy
                """,
                (
                    timeline.symbol,
                    timeline.timeframe,
                    timeline.display_name,
                    timeline.asset_class,
                    timeline.trading_calendar,
                    timeline.status,
                    timeline.calculated_at,
                    timeline.candle_count,
                    timeline.classified_bar_count,
                    timeline.warmup_bars,
                    timeline.incomplete_skipped,
                    timeline.gap_count,
                    timeline.coverage_start,
                    timeline.coverage_end,
                    timeline.current_regime,
                    timeline.current_regime_label,
                    timeline.current_bar_timestamp,
                    json.dumps(timeline.current_features.model_dump()) if timeline.current_features else None,
                    json.dumps([d.model_dump() for d in timeline.distribution]),
                    timeline.total_transitions,
                    json.dumps([t.model_dump() for t in timeline.transitions]),
                    json.dumps(timeline.transition_matrix),
                    json.dumps(timeline.config.model_dump()),
                    json.dumps(timeline.data_warnings),
                    is_legacy,
                ),
            )
            conn.execute(
                "DELETE FROM market_regime_intervals WHERE symbol = ? AND timeframe = ?",
                (timeline.symbol, timeline.timeframe),
            )
            if timeline.intervals:
                conn.executemany(
                    """
                    INSERT INTO market_regime_intervals (
                        symbol, timeframe, asset_class, regime,
                        start_timestamp, end_timestamp, duration_minutes, bar_count,
                        mean_adx, mean_atr_norm, mean_realized_vol,
                        mean_efficiency_ratio, mean_vol_percentile, is_legacy
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            iv.symbol,
                            iv.timeframe,
                            iv.asset_class,
                            iv.regime,
                            iv.start_timestamp,
                            iv.end_timestamp,
                            iv.duration_minutes,
                            iv.bar_count,
                            iv.mean_adx,
                            iv.mean_atr_norm,
                            iv.mean_realized_vol,
                            iv.mean_efficiency_ratio,
                            iv.mean_vol_percentile,
                            is_legacy,
                        )
                        for iv in timeline.intervals
                    ],
                )
            conn.commit()

    def get_timeline(
        self,
        symbol: str,
        timeframe: str = "1h",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Optional[InstrumentRegimeTimeline]:
        with self._get_conn() as conn:
            snap = conn.execute(
                "SELECT * FROM market_regime_snapshots WHERE symbol = ? AND timeframe = ?",
                (symbol, timeframe),
            ).fetchone()
            if not snap:
                return None

            query = "SELECT * FROM market_regime_intervals WHERE symbol = ? AND timeframe = ?"
            params: List[Any] = [symbol, timeframe]
            if start_date:
                query += " AND end_timestamp >= ?"
                params.append(start_date)
            if end_date:
                query += " AND start_timestamp <= ?"
                params.append(end_date)
            query += " ORDER BY start_timestamp ASC"
            iv_rows = conn.execute(query, params).fetchall()

        intervals = [
            RegimeInterval(
                symbol=r["symbol"],
                timeframe=r["timeframe"],
                asset_class=r["asset_class"],
                regime=r["regime"],
                start_timestamp=r["start_timestamp"],
                end_timestamp=r["end_timestamp"],
                duration_minutes=float(r["duration_minutes"]),
                bar_count=int(r["bar_count"]),
                mean_adx=r["mean_adx"],
                mean_atr_norm=r["mean_atr_norm"],
                mean_realized_vol=r["mean_realized_vol"],
                mean_efficiency_ratio=r["mean_efficiency_ratio"],
                mean_vol_percentile=r["mean_vol_percentile"],
            )
            for r in iv_rows
        ]
        dist = [RegimeDistributionRow(**d) for d in json.loads(snap["distribution_json"])]
        if (start_date or end_date) and iv_rows:
            # Recompute filtered distribution accurately over filtered intervals
            total_bars = sum(iv.bar_count for iv in intervals)
            filtered_dist: List[RegimeDistributionRow] = []
            for reg in REGIME_CATEGORIES:
                sub = [iv for iv in intervals if iv.regime == reg]
                b_cnt = sum(iv.bar_count for iv in sub)
                tot_dur = round(sum(iv.duration_minutes for iv in sub), 2)
                i_cnt = len(sub)
                filtered_dist.append(
                    RegimeDistributionRow(
                        regime=reg,
                        regime_label=REGIME_LABELS[reg],
                        bar_count=b_cnt,
                        interval_count=i_cnt,
                        pct_time=round((b_cnt / total_bars) * 100.0, 2) if total_bars > 0 else 0.0,
                        total_duration_minutes=tot_dur,
                        avg_duration_minutes=round(tot_dur / i_cnt, 2) if i_cnt > 0 else 0.0,
                    )
                )
            dist = filtered_dist

        cur_feat = (
            RegimeFeatures(**json.loads(snap["current_features_json"]))
            if snap["current_features_json"]
            else None
        )
        return InstrumentRegimeTimeline(
            symbol=snap["symbol"],
            display_name=snap["display_name"],
            asset_class=snap["asset_class"],
            trading_calendar=snap["trading_calendar"],
            timeframe=snap["timeframe"],
            calculated_at=snap["calculated_at"],
            status=snap["status"],
            config=RegimeConfig(**json.loads(snap["config_json"])),
            candle_count=int(snap["candle_count"]),
            classified_bar_count=int(snap["classified_bar_count"]),
            warmup_bars=int(snap["warmup_bars"]),
            incomplete_skipped=int(snap["incomplete_skipped"]),
            gap_count=int(snap["gap_count"]),
            coverage_start=snap["coverage_start"],
            coverage_end=snap["coverage_end"],
            current_regime=snap["current_regime"],
            current_regime_label=snap["current_regime_label"],
            current_bar_timestamp=snap["current_bar_timestamp"],
            current_features=cur_feat,
            distribution=dist,
            intervals=intervals,
            total_transitions=int(snap["total_transitions"]),
            transitions=[RegimeTransitionStats(**t) for t in json.loads(snap["transitions_json"])],
            transition_matrix=json.loads(snap["transition_matrix_json"]),
            data_warnings=json.loads(snap["data_warnings_json"]),
        )

    def create_or_update_conditional_run(self, summary: ConditionalAnalysisSummary) -> None:
        summary_payload = {
            "overall_summary": summary.overall_summary.model_dump(),
            "window_summaries": {k: v.model_dump() for k, v in summary.window_summaries.items()},
            "regime_summaries": [r.model_dump() for r in summary.regime_summaries],
            "conditional_matrix": [r.model_dump() for r in summary.conditional_matrix],
            "instrument_regime_summaries": [r.model_dump() for r in summary.instrument_regime_summaries],
            "transition_conditioned_summaries": [r.model_dump() for r in summary.transition_conditioned_summaries],
            "transition_statistics": summary.transition_statistics,
            "regime_coverage_summary": summary.regime_coverage_summary,
        }
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO market_regime_conditional_runs (
                    run_id, status, created_at, completed_at, error_message,
                    config_json, summary_json, methodology_json, limitations_json,
                    universe_coverage_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status=excluded.status,
                    completed_at=excluded.completed_at,
                    error_message=excluded.error_message,
                    config_json=excluded.config_json,
                    summary_json=excluded.summary_json,
                    methodology_json=excluded.methodology_json,
                    limitations_json=excluded.limitations_json,
                    universe_coverage_json=excluded.universe_coverage_json
                """,
                (
                    summary.run_id,
                    summary.status,
                    summary.created_at,
                    summary.completed_at,
                    summary.error_message,
                    json.dumps(summary.config.model_dump()),
                    json.dumps(summary_payload),
                    json.dumps(summary.methodology),
                    json.dumps(summary.limitations),
                    json.dumps(summary.universe_coverage),
                ),
            )
            conn.commit()

    def save_conditional_events(
        self,
        run_id: str,
        events: Sequence[ConditionalEventObservation],
    ) -> int:
        if not events:
            return 0
        with self._get_conn() as conn:
            cur = conn.executemany(
                """
                INSERT INTO market_regime_conditional_events (
                    run_id, event_key, signal_id, canonical_symbol, asset_class,
                    headline, sentiment, confidence, confidence_bucket, publisher,
                    event_category, event_group_id, is_primary_in_group,
                    published_timestamp, event_timestamp, timestamp_source,
                    event_window, candle_timeframe, pre_event_regime, previous_regime,
                    regime_transition_recent, regime_timeframe, regime_bar_timestamp,
                    regime_bar_close_timestamp, regime_lag_minutes, regime_adx,
                    regime_atr_norm, regime_realized_vol, regime_ma_slope_norm,
                    regime_efficiency_ratio, regime_vol_percentile, regime_status,
                    entry_timestamp, exit_timestamp, entry_price, exit_price,
                    session_status, actual_return, benchmark_symbol,
                    benchmark_methodology, benchmark_return, abnormal_return,
                    direction_correct, false_positive, data_status, notes, is_legacy
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, event_key) DO UPDATE SET
                    pre_event_regime=excluded.pre_event_regime,
                    previous_regime=excluded.previous_regime,
                    regime_transition_recent=excluded.regime_transition_recent,
                    regime_lag_minutes=excluded.regime_lag_minutes,
                    actual_return=excluded.actual_return,
                    benchmark_return=excluded.benchmark_return,
                    abnormal_return=excluded.abnormal_return,
                    direction_correct=excluded.direction_correct,
                    false_positive=excluded.false_positive,
                    data_status=excluded.data_status
                """,
                [
                    (
                        run_id,
                        ev.event_key,
                        ev.signal_id,
                        ev.canonical_symbol,
                        ev.asset_class,
                        ev.headline,
                        ev.sentiment,
                        ev.confidence,
                        ev.confidence_bucket,
                        ev.publisher,
                        ev.event_category,
                        ev.event_group_id,
                        1 if ev.is_primary_in_group else 0,
                        ev.published_timestamp,
                        ev.event_timestamp,
                        ev.timestamp_source,
                        ev.event_window,
                        ev.candle_timeframe,
                        ev.pre_event_regime,
                        ev.previous_regime,
                        1 if ev.regime_transition_recent else 0,
                        ev.regime_timeframe,
                        ev.regime_bar_timestamp,
                        ev.regime_bar_close_timestamp,
                        ev.regime_lag_minutes,
                        ev.regime_adx,
                        ev.regime_atr_norm,
                        ev.regime_realized_vol,
                        ev.regime_ma_slope_norm,
                        ev.regime_efficiency_ratio,
                        ev.regime_vol_percentile,
                        ev.regime_status,
                        ev.entry_timestamp,
                        ev.exit_timestamp,
                        ev.entry_price,
                        ev.exit_price,
                        ev.session_status,
                        ev.actual_return,
                        ev.benchmark_symbol,
                        ev.benchmark_methodology,
                        ev.benchmark_return,
                        ev.abnormal_return,
                        None if ev.direction_correct is None else (1 if ev.direction_correct else 0),
                        None if ev.false_positive is None else (1 if ev.false_positive else 0),
                        ev.data_status,
                        ev.notes,
                        0 if market_universe_registry.is_supported(ev.canonical_symbol) else 1,
                    )
                    for ev in events
                ],
            )
            conn.commit()
            return cur.rowcount

    def _hydrate_run(self, row: sqlite3.Row) -> ConditionalAnalysisSummary:
        summary_data = json.loads(row["summary_json"]) if row["summary_json"] else {}
        return ConditionalAnalysisSummary(
            run_id=row["run_id"],
            status=row["status"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
            error_message=row["error_message"],
            config=ConditionalAnalysisConfig(**json.loads(row["config_json"])),
            overall_summary=StatisticalSummary(**summary_data.get("overall_summary", {})),
            window_summaries={
                k: StatisticalSummary(**v)
                for k, v in summary_data.get("window_summaries", {}).items()
            },
            regime_summaries=[ConditionalBreakdownRow(**r) for r in summary_data.get("regime_summaries", [])],
            conditional_matrix=[ConditionalBreakdownRow(**r) for r in summary_data.get("conditional_matrix", [])],
            instrument_regime_summaries=[
                ConditionalBreakdownRow(**r) for r in summary_data.get("instrument_regime_summaries", [])
            ],
            transition_conditioned_summaries=[
                ConditionalBreakdownRow(**r) for r in summary_data.get("transition_conditioned_summaries", [])
            ],
            transition_statistics=summary_data.get("transition_statistics", {}),
            regime_coverage_summary=summary_data.get("regime_coverage_summary", {}),
            universe_coverage=json.loads(row["universe_coverage_json"]) if row["universe_coverage_json"] else {},
            methodology=json.loads(row["methodology_json"]) if row["methodology_json"] else {},
            limitations=json.loads(row["limitations_json"]) if row["limitations_json"] else [],
        )

    def get_conditional_run(self, run_id: str) -> Optional[ConditionalAnalysisSummary]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM market_regime_conditional_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            return self._hydrate_run(row) if row else None

    def get_latest_conditional_run(self, completed_only: bool = True) -> Optional[ConditionalAnalysisSummary]:
        with self._get_conn() as conn:
            q = "SELECT * FROM market_regime_conditional_runs"
            if completed_only:
                q += " WHERE status = 'completed'"
            q += " ORDER BY created_at DESC LIMIT 1"
            row = conn.execute(q).fetchone()
            return self._hydrate_run(row) if row else None

    def list_conditional_runs(self, limit: int = 10) -> List[Dict[str, Any]]:
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT run_id, status, created_at, completed_at, error_message, universe_coverage_json
                FROM market_regime_conditional_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                cov = json.loads(r["universe_coverage_json"]) if r["universe_coverage_json"] else {}
                out.append(
                    {
                        "run_id": r["run_id"],
                        "status": r["status"],
                        "created_at": r["created_at"],
                        "completed_at": r["completed_at"],
                        "error_message": r["error_message"],
                        "independent_events": cov.get("independent_events", 0),
                    }
                )
            return out

    def query_conditional_events(
        self,
        run_id: str,
        symbol: Optional[str] = None,
        sentiment: Optional[str] = None,
        window: Optional[str] = None,
        regime: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        primary_only: bool = False,
        limit: int = 500,
    ) -> List[ConditionalEventObservation]:
        query = """
            SELECT * FROM market_regime_conditional_events
            WHERE run_id = ? AND is_legacy = 0
        """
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
        if regime and regime.upper() != "ALL":
            query += " AND pre_event_regime = ?"
            params.append(regime.upper())
        if start_date:
            query += " AND event_timestamp >= ?"
            params.append(start_date)
        if end_date:
            query += " AND event_timestamp <= ?"
            params.append(end_date)
        if primary_only:
            query += " AND is_primary_in_group = 1"

        query += " ORDER BY event_timestamp DESC, signal_id DESC LIMIT ?"
        params.append(limit)

        with self._get_conn() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            ConditionalEventObservation(
                event_key=r["event_key"],
                signal_id=r["signal_id"],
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
                pre_event_regime=r["pre_event_regime"],
                previous_regime=r["previous_regime"],
                regime_transition_recent=bool(r["regime_transition_recent"]),
                regime_timeframe=r["regime_timeframe"],
                regime_bar_timestamp=r["regime_bar_timestamp"],
                regime_bar_close_timestamp=r["regime_bar_close_timestamp"],
                regime_lag_minutes=r["regime_lag_minutes"],
                regime_adx=r["regime_adx"],
                regime_atr_norm=r["regime_atr_norm"],
                regime_realized_vol=r["regime_realized_vol"],
                regime_ma_slope_norm=r["regime_ma_slope_norm"],
                regime_efficiency_ratio=r["regime_efficiency_ratio"],
                regime_vol_percentile=r["regime_vol_percentile"],
                regime_status=r["regime_status"],
                entry_timestamp=r["entry_timestamp"],
                exit_timestamp=r["exit_timestamp"],
                entry_price=r["entry_price"],
                exit_price=r["exit_price"],
                session_status=r["session_status"],
                actual_return=r["actual_return"],
                benchmark_symbol=r["benchmark_symbol"],
                benchmark_methodology=r["benchmark_methodology"],
                benchmark_return=r["benchmark_return"],
                abnormal_return=r["abnormal_return"],
                direction_correct=None if r["direction_correct"] is None else bool(r["direction_correct"]),
                false_positive=None if r["false_positive"] is None else bool(r["false_positive"]),
                data_status=r["data_status"],
                notes=r["notes"],
            )
            for r in rows
        ]
