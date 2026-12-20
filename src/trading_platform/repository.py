"""
SignalFlow AI - Trading Platform SQLite Repository
Manages normalized, non-destructive tables for chart drawings, scanner configs,
versioned strategy definitions, paper trading accounts/orders/positions/executions,
deduplicated strategy signals, and linked trading journal entries.
Never touches or drops any existing SignalFlow table.
"""

from contextlib import contextmanager
import json
import sqlite3
from typing import Any, Dict, Iterator, List, Optional

from config import config
from src.trading_platform.models import (
    ChartDrawing,
    PaperAccount,
    PaperExecution,
    PaperOrder,
    PaperPosition,
    PaperRiskLimits,
    SavedScannerConfig,
    StrategyDefinition,
    StrategyIndicatorConfig,
    StrategyRiskParams,
    StrategySignal,
    TradingJournalEntry,
    RuleGroup,
    utc_now_iso,
)


class TradingPlatformRepository:
    """Dedicated SQLite repository for new Quantitative Trading Platform entities."""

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
                self._mem_conn.execute("PRAGMA foreign_keys = ON")
            yield self._mem_conn
            return
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._get_conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS chart_drawings (
                    drawing_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    drawing_type TEXT NOT NULL,
                    label TEXT NOT NULL DEFAULT '',
                    color TEXT NOT NULL DEFAULT '#14b8a6',
                    points_json TEXT NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_drawings_sym_tf
                    ON chart_drawings (symbol, timeframe);

                CREATE TABLE IF NOT EXISTS scanner_configs (
                    scanner_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS strategy_definitions (
                    strategy_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    timeframe TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    definition_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS strategy_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    strategy_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(strategy_id, version),
                    FOREIGN KEY (strategy_id) REFERENCES strategy_definitions(strategy_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS paper_accounts (
                    account_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'PAPER_SIMULATION',
                    initial_capital REAL NOT NULL,
                    balance REAL NOT NULL,
                    peak_equity REAL NOT NULL,
                    realized_pnl REAL NOT NULL DEFAULT 0.0,
                    total_costs REAL NOT NULL DEFAULT 0.0,
                    daily_pnl REAL NOT NULL DEFAULT 0.0,
                    daily_pnl_date TEXT NOT NULL DEFAULT '',
                    risk_limits_json TEXT NOT NULL,
                    active_strategy_ids_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS paper_orders (
                    order_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    order_type TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    limit_price REAL,
                    stop_price REAL,
                    stop_loss REAL,
                    take_profit REAL,
                    strategy_id TEXT,
                    status TEXT NOT NULL,
                    rejection_reason TEXT,
                    signal_timestamp TEXT NOT NULL,
                    filled_at TEXT,
                    fill_price REAL,
                    execution_cost REAL NOT NULL DEFAULT 0.0,
                    notes TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (account_id) REFERENCES paper_accounts(account_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_paper_orders_acc
                    ON paper_orders (account_id, signal_timestamp DESC);

                CREATE TABLE IF NOT EXISTS paper_positions (
                    position_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    entry_price REAL NOT NULL,
                    current_price REAL NOT NULL,
                    stop_loss REAL,
                    take_profit REAL,
                    unrealized_pnl REAL NOT NULL DEFAULT 0.0,
                    realized_pnl REAL NOT NULL DEFAULT 0.0,
                    execution_costs REAL NOT NULL DEFAULT 0.0,
                    risk_exposure REAL NOT NULL DEFAULT 0.0,
                    strategy_id TEXT,
                    status TEXT NOT NULL DEFAULT 'open',
                    opened_at TEXT NOT NULL,
                    closed_at TEXT,
                    close_price REAL,
                    close_reason TEXT,
                    FOREIGN KEY (account_id) REFERENCES paper_accounts(account_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_paper_positions_acc_status
                    ON paper_positions (account_id, status);

                CREATE TABLE IF NOT EXISTS paper_executions (
                    execution_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    position_id TEXT,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    raw_price REAL NOT NULL,
                    fill_price REAL NOT NULL,
                    spread_cost REAL NOT NULL DEFAULT 0.0,
                    slippage_cost REAL NOT NULL DEFAULT 0.0,
                    commission_cost REAL NOT NULL DEFAULT 0.0,
                    total_cost REAL NOT NULL DEFAULT 0.0,
                    realized_pnl REAL NOT NULL DEFAULT 0.0,
                    strategy_id TEXT,
                    execution_note TEXT NOT NULL DEFAULT '',
                    executed_at TEXT NOT NULL,
                    FOREIGN KEY (account_id) REFERENCES paper_accounts(account_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_paper_execs_acc
                    ON paper_executions (account_id, executed_at DESC);

                CREATE TABLE IF NOT EXISTS strategy_signals (
                    signal_id TEXT PRIMARY KEY,
                    dedup_key TEXT UNIQUE NOT NULL,
                    symbol TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    strategy_id TEXT NOT NULL,
                    strategy_name TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    signal_timestamp TEXT NOT NULL,
                    entry_reference_price REAL,
                    stop_loss REAL,
                    take_profit REAL,
                    indicator_evidence_json TEXT NOT NULL DEFAULT '{}',
                    regime TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    outcome TEXT,
                    note TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_strat_signals_sym_tf
                    ON strategy_signals (symbol, timeframe, signal_timestamp DESC);

                CREATE TABLE IF NOT EXISTS trading_journal_entries (
                    entry_id TEXT PRIMARY KEY,
                    account_id TEXT,
                    position_id TEXT,
                    execution_id TEXT,
                    symbol TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    strategy_id TEXT,
                    entry_price REAL,
                    exit_price REAL,
                    realized_pnl REAL,
                    execution_costs REAL NOT NULL DEFAULT 0.0,
                    opened_at TEXT,
                    closed_at TEXT,
                    thesis TEXT NOT NULL DEFAULT '',
                    entry_reason TEXT NOT NULL DEFAULT '',
                    exit_reason TEXT NOT NULL DEFAULT '',
                    observations TEXT NOT NULL DEFAULT '',
                    mistakes TEXT NOT NULL DEFAULT '',
                    screenshot_url TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    auto_created INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_journal_created
                    ON trading_journal_entries (created_at DESC);
                """
            )

    # ---- Chart Drawings ----
    def save_drawing(self, d: ChartDrawing) -> ChartDrawing:
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO chart_drawings (
                    drawing_id, symbol, timeframe, drawing_type, label, color,
                    points_json, meta_json, version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(drawing_id) DO UPDATE SET
                    label=excluded.label,
                    color=excluded.color,
                    points_json=excluded.points_json,
                    meta_json=excluded.meta_json,
                    version=chart_drawings.version + 1,
                    updated_at=excluded.updated_at
                """,
                (
                    d.drawing_id,
                    d.symbol.upper(),
                    d.timeframe,
                    d.drawing_type,
                    d.label,
                    d.color,
                    json.dumps([p.model_dump() for p in d.points]),
                    json.dumps(d.meta),
                    d.version,
                    d.created_at,
                    d.updated_at,
                ),
            )
        return d

    def list_drawings(self, symbol: str, timeframe: str) -> List[ChartDrawing]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM chart_drawings WHERE symbol = ? AND timeframe = ? ORDER BY created_at ASC",
                (symbol.upper(), timeframe),
            ).fetchall()
        return [
            ChartDrawing(
                drawing_id=r["drawing_id"],
                symbol=r["symbol"],
                timeframe=r["timeframe"],
                drawing_type=r["drawing_type"],
                label=r["label"],
                color=r["color"],
                points=json.loads(r["points_json"]),
                meta=json.loads(r["meta_json"]),
                version=int(r["version"]),
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def delete_drawing(self, drawing_id: str) -> bool:
        with self._get_conn() as conn:
            cur = conn.execute("DELETE FROM chart_drawings WHERE drawing_id = ?", (drawing_id,))
            return cur.rowcount > 0

    # ---- Scanner Configs ----
    def save_scanner_config(self, cfg: SavedScannerConfig) -> SavedScannerConfig:
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO scanner_configs (scanner_id, name, config_json, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(scanner_id) DO UPDATE SET name=excluded.name, config_json=excluded.config_json
                """,
                (cfg.scanner_id, cfg.name, json.dumps(cfg.model_dump()), cfg.created_at),
            )
        return cfg

    def list_scanner_configs(self) -> List[SavedScannerConfig]:
        with self._get_conn() as conn:
            rows = conn.execute("SELECT config_json FROM scanner_configs ORDER BY created_at DESC").fetchall()
        return [SavedScannerConfig(**json.loads(r["config_json"])) for r in rows]

    def delete_scanner_config(self, scanner_id: str) -> bool:
        with self._get_conn() as conn:
            cur = conn.execute("DELETE FROM scanner_configs WHERE scanner_id = ?", (scanner_id,))
            return cur.rowcount > 0

    # ---- Versioned Strategies ----
    def save_strategy(self, strat: StrategyDefinition) -> StrategyDefinition:
        payload = json.dumps(strat.model_dump())
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO strategy_definitions (
                    strategy_id, name, description, timeframe, version, is_active,
                    definition_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(strategy_id) DO UPDATE SET
                    name=excluded.name,
                    description=excluded.description,
                    timeframe=excluded.timeframe,
                    version=excluded.version,
                    is_active=excluded.is_active,
                    definition_json=excluded.definition_json,
                    updated_at=excluded.updated_at
                """,
                (
                    strat.strategy_id,
                    strat.name,
                    strat.description,
                    strat.timeframe,
                    strat.version,
                    1 if strat.is_active else 0,
                    payload,
                    strat.created_at,
                    strat.updated_at,
                ),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO strategy_versions (strategy_id, version, snapshot_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (strat.strategy_id, strat.version, payload, strat.updated_at),
            )
        return strat

    def get_strategy(self, strategy_id: str) -> Optional[StrategyDefinition]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT definition_json FROM strategy_definitions WHERE strategy_id = ?",
                (strategy_id,),
            ).fetchone()
        if not row:
            return None
        return StrategyDefinition(**json.loads(row["definition_json"]))

    def list_strategies(self) -> List[StrategyDefinition]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT definition_json FROM strategy_definitions ORDER BY updated_at DESC"
            ).fetchall()
        return [StrategyDefinition(**json.loads(r["definition_json"])) for r in rows]

    def delete_strategy(self, strategy_id: str) -> bool:
        with self._get_conn() as conn:
            cur = conn.execute("DELETE FROM strategy_definitions WHERE strategy_id = ?", (strategy_id,))
            return cur.rowcount > 0

    def list_strategy_versions(self, strategy_id: str) -> List[Dict[str, Any]]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT version, snapshot_json, created_at FROM strategy_versions WHERE strategy_id = ? ORDER BY version DESC",
                (strategy_id,),
            ).fetchall()
        return [
            {"version": int(r["version"]), "snapshot": json.loads(r["snapshot_json"]), "created_at": r["created_at"]}
            for r in rows
        ]

    # ---- Paper Trading ----
    def upsert_paper_account_raw(self, acc: Dict[str, Any]) -> None:
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO paper_accounts (
                    account_id, name, mode, initial_capital, balance, peak_equity,
                    realized_pnl, total_costs, daily_pnl, daily_pnl_date,
                    risk_limits_json, active_strategy_ids_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    name=excluded.name,
                    balance=excluded.balance,
                    peak_equity=excluded.peak_equity,
                    realized_pnl=excluded.realized_pnl,
                    total_costs=excluded.total_costs,
                    daily_pnl=excluded.daily_pnl,
                    daily_pnl_date=excluded.daily_pnl_date,
                    risk_limits_json=excluded.risk_limits_json,
                    active_strategy_ids_json=excluded.active_strategy_ids_json,
                    status=excluded.status,
                    updated_at=excluded.updated_at
                """,
                (
                    acc["account_id"],
                    acc["name"],
                    acc.get("mode", "PAPER_SIMULATION"),
                    acc["initial_capital"],
                    acc["balance"],
                    acc["peak_equity"],
                    acc.get("realized_pnl", 0.0),
                    acc.get("total_costs", 0.0),
                    acc.get("daily_pnl", 0.0),
                    acc.get("daily_pnl_date", ""),
                    json.dumps(acc["risk_limits"]),
                    json.dumps(acc.get("active_strategy_ids", [])),
                    acc.get("status", "active"),
                    acc["created_at"],
                    acc["updated_at"],
                ),
            )

    def get_paper_account_raw(self, account_id: str) -> Optional[Dict[str, Any]]:
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM paper_accounts WHERE account_id = ?", (account_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["risk_limits"] = json.loads(d.pop("risk_limits_json"))
        d["active_strategy_ids"] = json.loads(d.pop("active_strategy_ids_json"))
        return d

    def list_paper_accounts_raw(self) -> List[Dict[str, Any]]:
        with self._get_conn() as conn:
            rows = conn.execute("SELECT * FROM paper_accounts ORDER BY created_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["risk_limits"] = json.loads(d.pop("risk_limits_json"))
            d["active_strategy_ids"] = json.loads(d.pop("active_strategy_ids_json"))
            out.append(d)
        return out

    def save_paper_order(self, order: PaperOrder) -> PaperOrder:
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO paper_orders (
                    order_id, account_id, symbol, side, order_type, quantity,
                    limit_price, stop_price, stop_loss, take_profit, strategy_id,
                    status, rejection_reason, signal_timestamp, filled_at, fill_price,
                    execution_cost, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    status=excluded.status,
                    rejection_reason=excluded.rejection_reason,
                    filled_at=excluded.filled_at,
                    fill_price=excluded.fill_price,
                    execution_cost=excluded.execution_cost
                """,
                (
                    order.order_id,
                    order.account_id,
                    order.symbol,
                    order.side,
                    order.order_type,
                    order.quantity,
                    order.limit_price,
                    order.stop_price,
                    order.stop_loss,
                    order.take_profit,
                    order.strategy_id,
                    order.status,
                    order.rejection_reason,
                    order.signal_timestamp,
                    order.filled_at,
                    order.fill_price,
                    order.execution_cost,
                    order.notes,
                ),
            )
        return order

    def list_paper_orders(self, account_id: str, limit: int = 100) -> List[PaperOrder]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM paper_orders WHERE account_id = ? ORDER BY signal_timestamp DESC LIMIT ?",
                (account_id, limit),
            ).fetchall()
        return [PaperOrder(**dict(r)) for r in rows]

    def save_paper_position(self, pos: PaperPosition) -> PaperPosition:
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO paper_positions (
                    position_id, account_id, symbol, direction, quantity, entry_price,
                    current_price, stop_loss, take_profit, unrealized_pnl, realized_pnl,
                    execution_costs, risk_exposure, strategy_id, status, opened_at,
                    closed_at, close_price, close_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(position_id) DO UPDATE SET
                    current_price=excluded.current_price,
                    stop_loss=excluded.stop_loss,
                    take_profit=excluded.take_profit,
                    unrealized_pnl=excluded.unrealized_pnl,
                    realized_pnl=excluded.realized_pnl,
                    execution_costs=excluded.execution_costs,
                    risk_exposure=excluded.risk_exposure,
                    status=excluded.status,
                    closed_at=excluded.closed_at,
                    close_price=excluded.close_price,
                    close_reason=excluded.close_reason
                """,
                (
                    pos.position_id,
                    pos.account_id,
                    pos.symbol,
                    pos.direction,
                    pos.quantity,
                    pos.entry_price,
                    pos.current_price,
                    pos.stop_loss,
                    pos.take_profit,
                    pos.unrealized_pnl,
                    pos.realized_pnl,
                    pos.execution_costs,
                    pos.risk_exposure,
                    pos.strategy_id,
                    pos.status,
                    pos.opened_at,
                    pos.closed_at,
                    pos.close_price,
                    pos.close_reason,
                ),
            )
        return pos

    def get_paper_position(self, position_id: str) -> Optional[PaperPosition]:
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM paper_positions WHERE position_id = ?", (position_id,)).fetchone()
        return PaperPosition(**dict(row)) if row else None

    def list_paper_positions(self, account_id: str, status: Optional[str] = None) -> List[PaperPosition]:
        with self._get_conn() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM paper_positions WHERE account_id = ? AND status = ? ORDER BY opened_at DESC",
                    (account_id, status),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM paper_positions WHERE account_id = ? ORDER BY opened_at DESC",
                    (account_id,),
                ).fetchall()
        return [PaperPosition(**dict(r)) for r in rows]

    def save_paper_execution(self, ex: PaperExecution) -> PaperExecution:
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO paper_executions (
                    execution_id, account_id, order_id, position_id, symbol, side,
                    quantity, raw_price, fill_price, spread_cost, slippage_cost,
                    commission_cost, total_cost, realized_pnl, strategy_id,
                    execution_note, executed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ex.execution_id,
                    ex.account_id,
                    ex.order_id,
                    ex.position_id,
                    ex.symbol,
                    ex.side,
                    ex.quantity,
                    ex.raw_price,
                    ex.fill_price,
                    ex.spread_cost,
                    ex.slippage_cost,
                    ex.commission_cost,
                    ex.total_cost,
                    ex.realized_pnl,
                    ex.strategy_id,
                    ex.execution_note,
                    ex.executed_at,
                ),
            )
        return ex

    def list_paper_executions(self, account_id: str, limit: int = 150) -> List[PaperExecution]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM paper_executions WHERE account_id = ? ORDER BY executed_at DESC LIMIT ?",
                (account_id, limit),
            ).fetchall()
        return [PaperExecution(**dict(r)) for r in rows]

    # ---- Multi-Strategy Signals ----
    def save_signal(self, sig: StrategySignal, dedup_key: str) -> bool:
        with self._get_conn() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO strategy_signals (
                    signal_id, dedup_key, symbol, direction, source_type,
                    strategy_id, strategy_name, timeframe, signal_timestamp,
                    entry_reference_price, stop_loss, take_profit,
                    indicator_evidence_json, regime, status, outcome, note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sig.signal_id,
                    dedup_key,
                    sig.symbol,
                    sig.direction,
                    sig.source_type,
                    sig.strategy_id,
                    sig.strategy_name,
                    sig.timeframe,
                    sig.signal_timestamp,
                    sig.entry_reference_price,
                    sig.stop_loss,
                    sig.take_profit,
                    json.dumps(sig.indicator_evidence),
                    sig.regime,
                    sig.status,
                    sig.outcome,
                    sig.note,
                ),
            )
            return cur.rowcount > 0

    def list_signals(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        limit: int = 150,
    ) -> List[StrategySignal]:
        q = "SELECT * FROM strategy_signals WHERE 1=1"
        params: List[Any] = []
        if symbol and symbol.upper() != "ALL":
            q += " AND symbol = ?"
            params.append(symbol.upper())
        if timeframe and timeframe.upper() != "ALL":
            q += " AND timeframe = ?"
            params.append(timeframe)
        q += " ORDER BY signal_timestamp DESC LIMIT ?"
        params.append(limit)
        with self._get_conn() as conn:
            rows = conn.execute(q, params).fetchall()
        return [
            StrategySignal(
                signal_id=r["signal_id"],
                symbol=r["symbol"],
                direction=r["direction"],
                source_type=r["source_type"],
                strategy_id=r["strategy_id"],
                strategy_name=r["strategy_name"],
                timeframe=r["timeframe"],
                signal_timestamp=r["signal_timestamp"],
                entry_reference_price=r["entry_reference_price"],
                stop_loss=r["stop_loss"],
                take_profit=r["take_profit"],
                indicator_evidence=json.loads(r["indicator_evidence_json"]),
                regime=r["regime"],
                status=r["status"],
                outcome=r["outcome"],
                note=r["note"],
            )
            for r in rows
        ]

    # ---- Trading Journal ----
    def save_journal_entry(self, entry: TradingJournalEntry) -> TradingJournalEntry:
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO trading_journal_entries (
                    entry_id, account_id, position_id, execution_id, symbol, direction,
                    strategy_id, entry_price, exit_price, realized_pnl, execution_costs,
                    opened_at, closed_at, thesis, entry_reason, exit_reason, observations,
                    mistakes, screenshot_url, tags_json, auto_created, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(entry_id) DO UPDATE SET
                    exit_price=excluded.exit_price,
                    realized_pnl=excluded.realized_pnl,
                    execution_costs=excluded.execution_costs,
                    closed_at=excluded.closed_at,
                    thesis=excluded.thesis,
                    entry_reason=excluded.entry_reason,
                    exit_reason=excluded.exit_reason,
                    observations=excluded.observations,
                    mistakes=excluded.mistakes,
                    screenshot_url=excluded.screenshot_url,
                    tags_json=excluded.tags_json,
                    updated_at=excluded.updated_at
                """,
                (
                    entry.entry_id,
                    entry.account_id,
                    entry.position_id,
                    entry.execution_id,
                    entry.symbol,
                    entry.direction,
                    entry.strategy_id,
                    entry.entry_price,
                    entry.exit_price,
                    entry.realized_pnl,
                    entry.execution_costs,
                    entry.opened_at,
                    entry.closed_at,
                    entry.thesis,
                    entry.entry_reason,
                    entry.exit_reason,
                    entry.observations,
                    entry.mistakes,
                    entry.screenshot_url,
                    json.dumps(entry.tags),
                    1 if entry.auto_created else 0,
                    entry.created_at,
                    entry.updated_at,
                ),
            )
        return entry

    def get_journal_entry(self, entry_id: str) -> Optional[TradingJournalEntry]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM trading_journal_entries WHERE entry_id = ?", (entry_id,)
            ).fetchone()
        return self._row_to_journal(row) if row else None

    def find_journal_by_position(self, position_id: str) -> Optional[TradingJournalEntry]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM trading_journal_entries WHERE position_id = ? LIMIT 1", (position_id,)
            ).fetchone()
        return self._row_to_journal(row) if row else None

    def list_journal_entries(
        self,
        symbol: Optional[str] = None,
        strategy_id: Optional[str] = None,
        limit: int = 200,
    ) -> List[TradingJournalEntry]:
        q = "SELECT * FROM trading_journal_entries WHERE 1=1"
        params: List[Any] = []
        if symbol and symbol.upper() != "ALL":
            q += " AND symbol = ?"
            params.append(symbol.upper())
        if strategy_id and strategy_id.lower() != "all":
            q += " AND strategy_id = ?"
            params.append(strategy_id)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._get_conn() as conn:
            rows = conn.execute(q, params).fetchall()
        return [self._row_to_journal(r) for r in rows]

    def _row_to_journal(self, r: sqlite3.Row) -> TradingJournalEntry:
        return TradingJournalEntry(
            entry_id=r["entry_id"],
            account_id=r["account_id"],
            position_id=r["position_id"],
            execution_id=r["execution_id"],
            symbol=r["symbol"],
            direction=r["direction"],
            strategy_id=r["strategy_id"],
            entry_price=r["entry_price"],
            exit_price=r["exit_price"],
            realized_pnl=r["realized_pnl"],
            execution_costs=float(r["execution_costs"] or 0.0),
            opened_at=r["opened_at"],
            closed_at=r["closed_at"],
            thesis=r["thesis"],
            entry_reason=r["entry_reason"],
            exit_reason=r["exit_reason"],
            observations=r["observations"],
            mistakes=r["mistakes"],
            screenshot_url=r["screenshot_url"],
            tags=json.loads(r["tags_json"] or "[]"),
            auto_created=bool(r["auto_created"]),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
