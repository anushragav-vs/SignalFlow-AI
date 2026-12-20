"""
SignalFlow AI - Backtest SQLite Persistence Layer
Stores reproducible strategy backtest runs and simulated trade ledgers in
dedicated tables (`backtest_runs`, `backtest_trades`) without touching live
signals, candles, or production prediction ledgers.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Tuple

from config import config
from src.backtesting.models import (
    BacktestMetrics,
    BacktestRunConfig,
    BacktestRunSummary,
    RegimePerformanceSlice,
    SimulatedTrade,
    ValidationReport,
)
from src.market_universe.registry import market_universe_registry


class BacktestRepository:
    """Dedicated SQLite storage for reproducible Regime-Aware Strategy Backtests."""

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
                CREATE TABLE IF NOT EXISTS backtest_runs (
                    run_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    strategy_type TEXT NOT NULL,
                    strategy_version TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    error_message TEXT,
                    config_json TEXT NOT NULL,
                    resolved_costs_json TEXT NOT NULL,
                    data_coverage_json TEXT NOT NULL,
                    overall_metrics_json TEXT NOT NULL,
                    baseline_metrics_json TEXT,
                    regime_performance_json TEXT NOT NULL,
                    equity_curve_json TEXT NOT NULL,
                    daily_pnl_json TEXT NOT NULL,
                    drawdown_episodes_json TEXT NOT NULL,
                    validation_json TEXT,
                    warnings_json TEXT NOT NULL,
                    methodology_json TEXT NOT NULL,
                    limitations_json TEXT NOT NULL,
                    is_legacy INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_bt_runs_created
                ON backtest_runs (created_at DESC, symbol, strategy_type)
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS backtest_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    trade_id INTEGER NOT NULL,
                    symbol TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    signal_timestamp TEXT NOT NULL,
                    entry_timestamp TEXT NOT NULL,
                    exit_timestamp TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL NOT NULL,
                    entry_fill_price REAL NOT NULL,
                    exit_fill_price REAL NOT NULL,
                    quantity REAL NOT NULL,
                    notional_value REAL NOT NULL,
                    entry_regime TEXT NOT NULL,
                    exit_regime TEXT NOT NULL,
                    entry_reason TEXT NOT NULL,
                    exit_reason TEXT NOT NULL,
                    holding_bars INTEGER NOT NULL,
                    holding_minutes REAL NOT NULL,
                    gross_pnl REAL NOT NULL,
                    spread_cost REAL NOT NULL,
                    slippage_cost REAL NOT NULL,
                    commission_cost REAL NOT NULL,
                    swap_cost REAL NOT NULL,
                    total_cost REAL NOT NULL,
                    net_pnl REAL NOT NULL,
                    return_pct REAL NOT NULL,
                    UNIQUE(run_id, trade_id)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_bt_trades_run
                ON backtest_trades (run_id, trade_id)
                """
            )

            existing_cols = {
                r["name"] for r in conn.execute("PRAGMA table_info(backtest_trades)").fetchall()
            }
            migrations = [
                ("initial_capital", "REAL"),
                ("allocated_capital", "REAL"),
                ("initial_stop_loss", "REAL"),
                ("initial_take_profit", "REAL"),
                ("trailing_stop_distance", "REAL"),
                ("entry_indicators_json", "TEXT"),
            ]
            for col_name, col_type in migrations:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE backtest_trades ADD COLUMN {col_name} {col_type}")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS backtest_explainability (
                    run_id TEXT PRIMARY KEY,
                    diagnosis_json TEXT NOT NULL,
                    trade_explanations_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

            for row in conn.execute("SELECT DISTINCT symbol FROM backtest_runs").fetchall():
                if not market_universe_registry.is_supported(row["symbol"]):
                    conn.execute("UPDATE backtest_runs SET is_legacy = 1 WHERE symbol = ?", (row["symbol"],))
            conn.commit()

    def save_run(self, summary: BacktestRunSummary) -> None:
        is_legacy = 0 if market_universe_registry.is_supported(summary.config.symbol) else 1
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO backtest_runs (
                    run_id, name, strategy_type, strategy_version, symbol, timeframe,
                    status, created_at, completed_at, error_message, config_json,
                    resolved_costs_json, data_coverage_json, overall_metrics_json,
                    baseline_metrics_json, regime_performance_json, equity_curve_json,
                    daily_pnl_json, drawdown_episodes_json, validation_json,
                    warnings_json, methodology_json, limitations_json, is_legacy
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    name=excluded.name,
                    status=excluded.status,
                    completed_at=excluded.completed_at,
                    error_message=excluded.error_message,
                    resolved_costs_json=excluded.resolved_costs_json,
                    data_coverage_json=excluded.data_coverage_json,
                    overall_metrics_json=excluded.overall_metrics_json,
                    baseline_metrics_json=excluded.baseline_metrics_json,
                    regime_performance_json=excluded.regime_performance_json,
                    equity_curve_json=excluded.equity_curve_json,
                    daily_pnl_json=excluded.daily_pnl_json,
                    drawdown_episodes_json=excluded.drawdown_episodes_json,
                    validation_json=excluded.validation_json,
                    warnings_json=excluded.warnings_json,
                    methodology_json=excluded.methodology_json,
                    limitations_json=excluded.limitations_json,
                    is_legacy=excluded.is_legacy
                """,
                (
                    summary.run_id,
                    summary.name,
                    summary.config.strategy_type,
                    summary.config.strategy_version,
                    summary.config.symbol,
                    summary.config.timeframe,
                    summary.status,
                    summary.created_at,
                    summary.completed_at,
                    summary.error_message,
                    json.dumps(summary.config.model_dump()),
                    json.dumps(summary.resolved_costs),
                    json.dumps(summary.data_coverage),
                    json.dumps(summary.overall_metrics.model_dump()),
                    json.dumps(summary.baseline_metrics.model_dump()) if summary.baseline_metrics else None,
                    json.dumps([r.model_dump() for r in summary.regime_performance]),
                    json.dumps(summary.equity_curve),
                    json.dumps(summary.daily_pnl),
                    json.dumps(summary.drawdown_episodes),
                    json.dumps(summary.validation.model_dump()) if summary.validation else None,
                    json.dumps(summary.warnings),
                    json.dumps(summary.methodology),
                    json.dumps(summary.limitations),
                    is_legacy,
                ),
            )
            conn.execute("DELETE FROM backtest_trades WHERE run_id = ?", (summary.run_id,))
            if summary.trades:
                conn.executemany(
                    """
                    INSERT INTO backtest_trades (
                        run_id, trade_id, symbol, direction, signal_timestamp,
                        entry_timestamp, exit_timestamp, entry_price, exit_price,
                        entry_fill_price, exit_fill_price, quantity, notional_value,
                        entry_regime, exit_regime, entry_reason, exit_reason,
                        holding_bars, holding_minutes, gross_pnl, spread_cost,
                        slippage_cost, commission_cost, swap_cost, total_cost,
                        net_pnl, return_pct,
                        initial_capital, allocated_capital, initial_stop_loss,
                        initial_take_profit, trailing_stop_distance, entry_indicators_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            summary.run_id,
                            t.trade_id,
                            t.symbol,
                            t.direction,
                            t.signal_timestamp,
                            t.entry_timestamp,
                            t.exit_timestamp,
                            t.entry_price,
                            t.exit_price,
                            t.entry_fill_price,
                            t.exit_fill_price,
                            t.quantity,
                            t.notional_value,
                            t.entry_regime,
                            t.exit_regime,
                            t.entry_reason,
                            t.exit_reason,
                            t.holding_bars,
                            t.holding_minutes,
                            t.gross_pnl,
                            t.spread_cost,
                            t.slippage_cost,
                            t.commission_cost,
                            t.swap_cost,
                            t.total_cost,
                            t.net_pnl,
                            t.return_pct,
                            t.initial_capital,
                            t.allocated_capital,
                            t.initial_stop_loss,
                            t.initial_take_profit,
                            t.trailing_stop_distance,
                            json.dumps(t.entry_indicators or {}),
                        )
                        for t in summary.trades
                    ],
                )
            conn.commit()

    def get_run(self, run_id: str) -> Optional[BacktestRunSummary]:
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM backtest_runs WHERE run_id = ?", (run_id,)).fetchone()
            if not row:
                return None
            t_rows = conn.execute(
                "SELECT * FROM backtest_trades WHERE run_id = ? ORDER BY trade_id ASC",
                (run_id,),
            ).fetchall()

        trades = []
        for r in t_rows:
            keys = set(r.keys())
            raw_ind = r["entry_indicators_json"] if "entry_indicators_json" in keys else None
            trades.append(
                SimulatedTrade(
                    trade_id=int(r["trade_id"]),
                    symbol=r["symbol"],
                    direction=r["direction"],
                    signal_timestamp=r["signal_timestamp"],
                    entry_timestamp=r["entry_timestamp"],
                    exit_timestamp=r["exit_timestamp"],
                    entry_price=float(r["entry_price"]),
                    exit_price=float(r["exit_price"]),
                    entry_fill_price=float(r["entry_fill_price"]),
                    exit_fill_price=float(r["exit_fill_price"]),
                    quantity=float(r["quantity"]),
                    notional_value=float(r["notional_value"]),
                    entry_regime=r["entry_regime"],
                    exit_regime=r["exit_regime"],
                    entry_reason=r["entry_reason"],
                    exit_reason=r["exit_reason"],
                    holding_bars=int(r["holding_bars"]),
                    holding_minutes=float(r["holding_minutes"]),
                    gross_pnl=float(r["gross_pnl"]),
                    spread_cost=float(r["spread_cost"]),
                    slippage_cost=float(r["slippage_cost"]),
                    commission_cost=float(r["commission_cost"]),
                    swap_cost=float(r["swap_cost"]),
                    total_cost=float(r["total_cost"]),
                    net_pnl=float(r["net_pnl"]),
                    return_pct=float(r["return_pct"]),
                    initial_capital=(
                        float(r["initial_capital"])
                        if ("initial_capital" in keys and r["initial_capital"] is not None)
                        else None
                    ),
                    allocated_capital=(
                        float(r["allocated_capital"])
                        if ("allocated_capital" in keys and r["allocated_capital"] is not None)
                        else None
                    ),
                    initial_stop_loss=(
                        float(r["initial_stop_loss"])
                        if ("initial_stop_loss" in keys and r["initial_stop_loss"] is not None)
                        else None
                    ),
                    initial_take_profit=(
                        float(r["initial_take_profit"])
                        if ("initial_take_profit" in keys and r["initial_take_profit"] is not None)
                        else None
                    ),
                    trailing_stop_distance=(
                        float(r["trailing_stop_distance"])
                        if ("trailing_stop_distance" in keys and r["trailing_stop_distance"] is not None)
                        else None
                    ),
                    entry_indicators=json.loads(raw_ind) if raw_ind else {},
                )
            )

        return BacktestRunSummary(
            run_id=row["run_id"],
            name=row["name"],
            status=row["status"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
            error_message=row["error_message"],
            config=BacktestRunConfig(**json.loads(row["config_json"])),
            resolved_costs=json.loads(row["resolved_costs_json"]),
            data_coverage=json.loads(row["data_coverage_json"]),
            overall_metrics=BacktestMetrics(**json.loads(row["overall_metrics_json"])),
            baseline_metrics=(
                BacktestMetrics(**json.loads(row["baseline_metrics_json"]))
                if row["baseline_metrics_json"]
                else None
            ),
            regime_performance=[RegimePerformanceSlice(**r) for r in json.loads(row["regime_performance_json"])],
            equity_curve=json.loads(row["equity_curve_json"]),
            daily_pnl=json.loads(row["daily_pnl_json"]),
            drawdown_episodes=json.loads(row["drawdown_episodes_json"]),
            trades=trades,
            validation=ValidationReport(**json.loads(row["validation_json"])) if row["validation_json"] else None,
            warnings=json.loads(row["warnings_json"]),
            methodology=json.loads(row["methodology_json"]),
            limitations=json.loads(row["limitations_json"]),
        )

    def list_runs(
        self,
        symbol: Optional[str] = None,
        strategy_type: Optional[str] = None,
        limit: int = 25,
    ) -> List[Dict[str, Any]]:
        query = """
            SELECT run_id, name, strategy_type, strategy_version, symbol, timeframe,
                   status, created_at, completed_at, error_message, overall_metrics_json,
                   equity_curve_json, data_coverage_json
            FROM backtest_runs
            WHERE is_legacy = 0
        """
        params: List[Any] = []
        if symbol and symbol.upper() != "ALL":
            query += " AND symbol = ?"
            params.append(symbol)
        if strategy_type and strategy_type.lower() != "all":
            query += " AND strategy_type = ?"
            params.append(strategy_type)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._get_conn() as conn:
            rows = conn.execute(query, params).fetchall()

        out: List[Dict[str, Any]] = []
        for r in rows:
            m = json.loads(r["overall_metrics_json"]) if r["overall_metrics_json"] else {}
            eq_pts = json.loads(r["equity_curve_json"]) if r["equity_curve_json"] else []
            # Downsample mini sparkline to max 30 points for sidebar list
            step = max(1, len(eq_pts) // 30) if eq_pts else 1
            sparkline = [pt["equity"] for pt in eq_pts[::step]] if eq_pts else []
            cov = json.loads(r["data_coverage_json"]) if r["data_coverage_json"] else {}
            out.append(
                {
                    "run_id": r["run_id"],
                    "name": r["name"],
                    "strategy_type": r["strategy_type"],
                    "strategy_version": r["strategy_version"],
                    "symbol": r["symbol"],
                    "timeframe": r["timeframe"],
                    "status": r["status"],
                    "created_at": r["created_at"],
                    "completed_at": r["completed_at"],
                    "error_message": r["error_message"],
                    "total_return_pct": m.get("total_return_pct", 0.0),
                    "net_profit": m.get("net_profit", 0.0),
                    "sharpe_ratio": m.get("sharpe_ratio"),
                    "max_drawdown_pct": m.get("max_drawdown_pct", 0.0),
                    "num_trades": m.get("num_trades", 0),
                    "evaluated_bars": cov.get("evaluated_bars", 0),
                    "sparkline": sparkline,
                }
            )
        return out

    def save_explainability(
        self,
        run_id: str,
        diagnosis_dict: Dict[str, Any],
        trade_explanations: List[Dict[str, Any]],
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO backtest_explainability (
                    run_id, diagnosis_json, trade_explanations_json, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    diagnosis_json=excluded.diagnosis_json,
                    trade_explanations_json=excluded.trade_explanations_json,
                    updated_at=excluded.updated_at
                """,
                (run_id, json.dumps(diagnosis_dict), json.dumps(trade_explanations), now),
            )
            conn.commit()

    def get_explainability(self, run_id: str) -> Optional[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT diagnosis_json, trade_explanations_json FROM backtest_explainability WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if not row:
            return None
        return json.loads(row["diagnosis_json"]), json.loads(row["trade_explanations_json"])

    def delete_explainability(self, run_id: str) -> None:
        with self._get_conn() as conn:
            conn.execute("DELETE FROM backtest_explainability WHERE run_id = ?", (run_id,))
            conn.commit()
