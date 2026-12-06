"""
SignalFlow AI - Persistent SQLite Forex Candle Store
Provides local caching, deduplication, and fast querying of historical OHLCV data.
Guarantees zero duplicate candles and minimizes external API requests.
"""

import sqlite3
import logging
from datetime import datetime, timezone
from typing import List, Optional, Tuple, Dict, Any

from config import config
from src.market_universe.registry import market_universe_registry
from src.forex_data.base import (
    ForexCandle,
    get_asset_class,
    normalize_forex_symbol,
)

logger = logging.getLogger(__name__)


class ForexCandleStore:
    """
    Manages SQLite storage for historical forex and commodity candles.
    """

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or config.sqlite_db_path
        self._mem_conn = None
        self.init_db()

    def _get_connection(self) -> sqlite3.Connection:
        if self.db_path == ":memory:":
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(":memory:")
                self._mem_conn.row_factory = sqlite3.Row
            return self._mem_conn
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self):
        """Initializes tables and high-performance indices."""
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS forex_candles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    open REAL NOT NULL,
                    high REAL NOT NULL,
                    low REAL NOT NULL,
                    close REAL NOT NULL,
                    volume REAL DEFAULT 0.0,
                    is_complete INTEGER DEFAULT 1,
                    provider TEXT NOT NULL,
                    asset_class TEXT DEFAULT 'FOREX',
                    is_legacy INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(symbol, timeframe, timestamp)
                )
            """)
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(forex_candles)").fetchall()}
            if "asset_class" not in cols:
                conn.execute("ALTER TABLE forex_candles ADD COLUMN asset_class TEXT DEFAULT 'FOREX'")
            if "is_legacy" not in cols:
                conn.execute("ALTER TABLE forex_candles ADD COLUMN is_legacy INTEGER DEFAULT 0")
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_candles_sym_tf_ts 
                ON forex_candles (symbol, timeframe, timestamp)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_candles_ts 
                ON forex_candles (timestamp)
            """)

            # Non-destructive migration of legacy slash fixed symbols -> canonical (EURUSD, GBPUSD, XAUUSD, XAGUSD)
            for old_sym, new_sym, ac in (
                ("EUR/USD", "EURUSD", "FOREX"),
                ("GBP/USD", "GBPUSD", "FOREX"),
                ("XAU/USD", "XAUUSD", "METAL"),
                ("XAG/USD", "XAGUSD", "METAL"),
            ):
                conn.execute(
                    """
                    UPDATE OR IGNORE forex_candles
                    SET symbol = ?, asset_class = ?, is_legacy = 0
                    WHERE symbol = ?
                    """,
                    (new_sym, ac, old_sym),
                )
            # Mark any remaining unsupported historical symbols as legacy without deleting rows
            distinct_syms = [r["symbol"] for r in conn.execute("SELECT DISTINCT symbol FROM forex_candles").fetchall()]
            for dsym in distinct_syms:
                if not market_universe_registry.is_supported(dsym):
                    conn.execute("UPDATE forex_candles SET is_legacy = 1 WHERE symbol = ?", (dsym,))

            conn.commit()

    def save_candles(self, candles: List[ForexCandle]) -> int:
        """
        Saves or updates candles in batch using INSERT OR REPLACE.
        Returns the number of candles saved.
        """
        if not candles:
            return 0

        valid_candles = [c for c in candles if c.validate()]
        if not valid_candles:
            return 0

        now_iso = datetime.now(timezone.utc).isoformat()
        records = []
        for c in valid_candles:
            norm_sym = normalize_forex_symbol(c.symbol, strict=True)
            records.append((
                norm_sym,
                c.timeframe,
                c.timestamp,
                c.open,
                c.high,
                c.low,
                c.close,
                c.volume,
                1 if c.is_complete else 0,
                c.provider,
                get_asset_class(norm_sym),
                0,
                now_iso,
            ))

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.executemany(
                """
                INSERT INTO forex_candles (
                    symbol, timeframe, timestamp, open, high, low, close,
                    volume, is_complete, provider, asset_class, is_legacy, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, timeframe, timestamp) DO UPDATE SET
                    open=excluded.open,
                    high=excluded.high,
                    low=excluded.low,
                    close=excluded.close,
                    volume=excluded.volume,
                    is_complete=excluded.is_complete,
                    provider=excluded.provider,
                    asset_class=excluded.asset_class,
                    is_legacy=0,
                    created_at=excluded.created_at
                """,
                records,
            )
            conn.commit()
            return cursor.rowcount

    def get_candles(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 500,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> List[ForexCandle]:
        """
        Retrieves candles sorted chronologically (earliest to latest).
        """
        norm_sym = normalize_forex_symbol(symbol)
        query = """
            SELECT symbol, timeframe, timestamp, open, high, low, close, volume, is_complete, provider
            FROM forex_candles
            WHERE symbol = ? AND timeframe = ?
        """
        params: List[Any] = [norm_sym, timeframe]

        if start_date:
            query += " AND timestamp >= ?"
            params.append(start_date)
        if end_date:
            query += " AND timestamp <= ?"
            params.append(end_date)

        # Order descending to get the most recent candles, then reverse to chronological order
        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()

        candles = [
            ForexCandle(
                symbol=row["symbol"],
                timeframe=row["timeframe"],
                timestamp=row["timestamp"],
                open=row["open"],
                high=row["high"],
                low=row["low"],
                close=row["close"],
                volume=row["volume"],
                is_complete=bool(row["is_complete"]),
                provider=row["provider"],
            )
            for row in rows
        ]

        # Reverse to return earliest -> latest
        candles.reverse()
        return candles

    def get_latest_candle(self, symbol: str, timeframe: str) -> Optional[ForexCandle]:
        """Returns the most recent single candle for a symbol and timeframe."""
        candles = self.get_candles(symbol, timeframe, limit=1)
        return candles[-1] if candles else None

    def get_candle_count(self, symbol: str, timeframe: str) -> int:
        """Returns total cached candles for an instrument and timeframe."""
        norm_sym = normalize_forex_symbol(symbol)
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT COUNT(*) FROM forex_candles WHERE symbol = ? AND timeframe = ?",
                (norm_sym, timeframe),
            )
            return cursor.fetchone()[0]

    def get_timestamp_range(self, symbol: str, timeframe: str) -> Tuple[Optional[str], Optional[str]]:
        """Returns (min_timestamp, max_timestamp) stored for the pair."""
        norm_sym = normalize_forex_symbol(symbol)
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT MIN(timestamp), MAX(timestamp) FROM forex_candles WHERE symbol = ? AND timeframe = ?",
                (norm_sym, timeframe),
            )
            row = cursor.fetchone()
            if row:
                return row[0], row[1]
            return None, None
