"""
SignalFlow AI - Live Prediction Accountability Ledger
Audits every live model forecast in SQLite and automatically reconciles
against realized candle settlement prices once horizons elapse.
"""

import sqlite3
import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any

from config import config
from src.market_universe.registry import market_universe_registry
from src.forex_data.base import ForexCandle, get_asset_class, normalize_forex_symbol
from src.features.targets import TIMEFRAME_DIRECTION_THRESHOLDS
from src.models.base_model import PredictionResult

logger = logging.getLogger(__name__)


class PredictionAccountabilityLedger:
    """
    Manages persistence and reconciliation for live prediction accountability.
    Guarantees strict idempotency so duplicate requests do not create duplicate predictions.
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
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS forex_prediction_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    prediction_timestamp TEXT NOT NULL,
                    horizon_timestamp TEXT NOT NULL,
                    current_price REAL NOT NULL,
                    predicted_direction TEXT NOT NULL,
                    predicted_return REAL NOT NULL,
                    predicted_target_price REAL NOT NULL,
                    quantile_10 REAL NOT NULL,
                    quantile_90 REAL NOT NULL,
                    realized_price REAL,
                    realized_return REAL,
                    realized_direction TEXT,
                    is_direction_correct INTEGER,
                    is_within_interval INTEGER,
                    is_settled INTEGER DEFAULT 0,
                    is_news_aware INTEGER DEFAULT 1,
                    model_version TEXT DEFAULT 'v1-prod',
                    settlement_timestamp TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_ledger_sym_settled 
                ON forex_prediction_ledger (symbol, is_settled)
            """)

            # Non-destructive column migration for existing databases
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(forex_prediction_ledger)").fetchall()}
            if "model_version" not in cols:
                conn.execute("ALTER TABLE forex_prediction_ledger ADD COLUMN model_version TEXT DEFAULT 'v1-prod'")
            if "settlement_timestamp" not in cols:
                conn.execute("ALTER TABLE forex_prediction_ledger ADD COLUMN settlement_timestamp TEXT")
            if "asset_class" not in cols:
                conn.execute("ALTER TABLE forex_prediction_ledger ADD COLUMN asset_class TEXT DEFAULT 'FOREX'")
            if "is_legacy" not in cols:
                conn.execute("ALTER TABLE forex_prediction_ledger ADD COLUMN is_legacy INTEGER DEFAULT 0")

            # Deduplicate any pre-existing duplicate rows before adding unique constraint
            try:
                conn.execute("""
                    DELETE FROM forex_prediction_ledger
                    WHERE id NOT IN (
                        SELECT MIN(id)
                        FROM forex_prediction_ledger
                        GROUP BY symbol, timeframe, prediction_timestamp
                    )
                """)
                conn.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_ledger_idempotent 
                    ON forex_prediction_ledger (symbol, timeframe, prediction_timestamp)
                """)
            except Exception as e:
                logger.debug(f"Index migration notice: {e}")

            # Non-destructive canonical migration for fixed historical ledger records (never deletes rows)
            for old_sym, new_sym, ac in (
                ("EUR/USD", "EURUSD", "FOREX"),
                ("GBP/USD", "GBPUSD", "FOREX"),
                ("XAU/USD", "XAUUSD", "METAL"),
                ("XAG/USD", "XAGUSD", "METAL"),
            ):
                conn.execute(
                    "UPDATE OR IGNORE forex_prediction_ledger SET symbol = ?, asset_class = ?, is_legacy = 0 WHERE symbol = ?",
                    (new_sym, ac, old_sym),
                )
            distinct_syms = [r["symbol"] for r in conn.execute("SELECT DISTINCT symbol FROM forex_prediction_ledger").fetchall()]
            for dsym in distinct_syms:
                if not market_universe_registry.is_supported(dsym):
                    conn.execute("UPDATE forex_prediction_ledger SET is_legacy = 1 WHERE symbol = ?", (dsym,))

            conn.commit()

    def record_prediction(
        self,
        pred: PredictionResult,
        horizon_timestamp: str,
        model_version: Optional[str] = None,
    ) -> int:
        """
        Logs a newly generated prediction strictly for an active supported instrument.
        Enforces strict idempotency without permitting unsupported instruments into the ledger.
        """
        norm_sym = normalize_forex_symbol(pred.symbol, strict=True)
        asset_class = get_asset_class(norm_sym)
        now_iso = datetime.now(timezone.utc).isoformat()
        resolved_version = model_version or (
            pred.metadata.get("model_version") if isinstance(pred.metadata, dict) else None
        ) or "v1-prod"

        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT id FROM forex_prediction_ledger
                WHERE symbol = ? AND timeframe = ? AND prediction_timestamp = ?
                """,
                (norm_sym, pred.timeframe, pred.timestamp),
            )
            existing = cursor.fetchone()
            if existing:
                return existing["id"]

            cursor = conn.execute(
                """
                INSERT INTO forex_prediction_ledger (
                    symbol, timeframe, prediction_timestamp, horizon_timestamp,
                    current_price, predicted_direction, predicted_return,
                    predicted_target_price, quantile_10, quantile_90,
                    is_settled, is_news_aware, model_version, asset_class, is_legacy, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 0, ?)
                """,
                (
                    norm_sym,
                    pred.timeframe,
                    pred.timestamp,
                    horizon_timestamp,
                    pred.current_price,
                    pred.direction,
                    pred.expected_return,
                    pred.target_price,
                    pred.target_price_lower,
                    pred.target_price_upper,
                    1 if pred.is_news_aware else 0,
                    resolved_version,
                    asset_class,
                    now_iso,
                ),
            )
            conn.commit()
            return cursor.lastrowid

    @staticmethod
    def _normalize_utc_key(ts: str) -> str:
        """Normalizes timestamp strings to YYYY-MM-DDTHH:MM:SSZ for reliable settlement matching."""
        try:
            clean = ts.strip().replace(" ", "T")
            if clean.endswith("Z"):
                dt = datetime.fromisoformat(clean.replace("Z", "+00:00"))
            elif "+" in clean or "-" in clean[10:]:
                dt = datetime.fromisoformat(clean)
            else:
                dt = datetime.fromisoformat(clean).replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            return ts

    def reconcile_predictions(self, candles: List[ForexCandle]) -> int:
        """
        Reconciles pending predictions whose settlement horizons have closed.
        Uses exact closed candle close at the horizon timestamp.
        """
        if not candles:
            return 0

        # Build candle lookup: (symbol, normalized_utc_timestamp) -> ForexCandle
        candle_map = {}
        for c in candles:
            if not getattr(c, "is_complete", True):
                continue
            sym_norm = normalize_forex_symbol(c.symbol)
            candle_map[(sym_norm, c.timestamp)] = c
            candle_map[(sym_norm, self._normalize_utc_key(c.timestamp))] = c

        reconciled_count = 0
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM forex_prediction_ledger WHERE is_settled = 0"
            )
            pending_rows = cursor.fetchall()

            for row in pending_rows:
                sym = row["symbol"]
                norm_row_sym = normalize_forex_symbol(sym, strict=False)
                hz_ts = row["horizon_timestamp"]
                settled_candle = (
                    candle_map.get((norm_row_sym, hz_ts))
                    or candle_map.get((norm_row_sym, self._normalize_utc_key(hz_ts)))
                    or candle_map.get((sym, hz_ts))
                    or candle_map.get((sym, self._normalize_utc_key(hz_ts)))
                )

                if settled_candle is not None:
                    realized_price = float(settled_candle.close)
                    curr_p = float(row["current_price"])
                    realized_ret = (realized_price - curr_p) / (curr_p or 1.0)

                    tf = row["timeframe"]
                    ac = get_asset_class(norm_row_sym)
                    tau = TIMEFRAME_DIRECTION_THRESHOLDS.get(tf, 0.00025)
                    if ac == "METAL" or "XAU" in sym.upper() or "XAG" in sym.upper():
                        tau = tau * 1.5
                    elif ac == "EQUITY":
                        tau = tau * 4.0

                    if realized_ret > tau:
                        realized_dir = "Bullish"
                    elif realized_ret < -tau:
                        realized_dir = "Bearish"
                    else:
                        realized_dir = "Sideways"

                    is_correct = 1 if realized_dir == row["predicted_direction"] else 0
                    q10_p = float(row["quantile_10"])
                    q90_p = float(row["quantile_90"])
                    within_interval = 1 if q10_p <= realized_price <= q90_p else 0

                    conn.execute(
                        """
                        UPDATE forex_prediction_ledger SET
                            realized_price = ?,
                            realized_return = ?,
                            realized_direction = ?,
                            is_direction_correct = ?,
                            is_within_interval = ?,
                            is_settled = 1,
                            settlement_timestamp = ?
                        WHERE id = ?
                        """,
                        (
                            realized_price,
                            round(realized_ret, 6),
                            realized_dir,
                            is_correct,
                            within_interval,
                            settled_candle.timestamp,
                            row["id"],
                        ),
                    )
                    reconciled_count += 1

            conn.commit()
        return reconciled_count

    def get_ledger_stats(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """
        Returns live prediction scorecard and accuracy audit.
        Clearly indicates sample size status to prevent misleading 100% metrics on low sample counts.
        """
        query = "SELECT * FROM forex_prediction_ledger"
        params: List[Any] = []
        if symbol:
            query += " WHERE symbol = ?"
            params.append(normalize_forex_symbol(symbol))

        with self._get_connection() as conn:
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()

        total = len(rows)
        settled = [r for r in rows if r["is_settled"] == 1]
        n_settled = len(settled)

        if n_settled > 0:
            correct = sum(1 for r in settled if r["is_direction_correct"] == 1)
            in_interval = sum(1 for r in settled if r["is_within_interval"] == 1)
            win_rate = round((correct / n_settled) * 100.0, 2)
            interval_coverage = round((in_interval / n_settled) * 100.0, 2)
        else:
            win_rate = 0.0
            interval_coverage = 0.0

        sample_size_status = (
            "sufficient"
            if n_settled >= 30
            else ("accumulating" if n_settled >= 10 else "low_sample_size")
        )
        sample_size_label = (
            f"Sufficient (N={n_settled})"
            if n_settled >= 30
            else (f"Accumulating (N={n_settled})" if n_settled >= 10 else f"Low sample size (N={n_settled})")
        )

        earliest_ts = min((r["prediction_timestamp"] for r in rows), default=None)
        latest_ts = max((r["prediction_timestamp"] for r in rows), default=None)
        evaluation_period = (
            f"{earliest_ts[:10]} to {latest_ts[:10]}"
            if earliest_ts and latest_ts and len(earliest_ts) >= 10 and len(latest_ts) >= 10
            else "Live forward audit"
        )

        return {
            "total_predictions_logged": total,
            "settled_predictions_count": n_settled,
            "pending_predictions_count": total - n_settled,
            "live_directional_accuracy_pct": win_rate,
            "live_interval_coverage_pct": interval_coverage,
            "sample_size_status": sample_size_status,
            "sample_size_label": sample_size_label,
            "evaluation_period": evaluation_period,
        }

    def get_recent_predictions(
        self,
        symbol: Optional[str] = None,
        limit: int = 40,
    ) -> List[Dict[str, Any]]:
        """
        Returns latest prediction records for the audit table.
        """
        query = "SELECT * FROM forex_prediction_ledger"
        params: List[Any] = []
        if symbol:
            query += " WHERE symbol = ?"
            params.append(normalize_forex_symbol(symbol))

        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()

        return [
            {
                "id": r["id"],
                "symbol": r["symbol"],
                "timeframe": r["timeframe"],
                "prediction_timestamp": r["prediction_timestamp"],
                "horizon_timestamp": r["horizon_timestamp"],
                "current_price": r["current_price"],
                "predicted_direction": r["predicted_direction"],
                "predicted_return": r["predicted_return"],
                "predicted_target_price": r["predicted_target_price"],
                "quantile_10": r["quantile_10"],
                "quantile_90": r["quantile_90"],
                "realized_price": r["realized_price"],
                "realized_return": r["realized_return"],
                "realized_direction": r["realized_direction"],
                "is_direction_correct": bool(r["is_direction_correct"]) if r["is_direction_correct"] is not None else None,
                "is_within_interval": bool(r["is_within_interval"]) if r["is_within_interval"] is not None else None,
                "is_settled": bool(r["is_settled"]),
                "is_news_aware": bool(r["is_news_aware"]),
                "model_version": r["model_version"] if "model_version" in r.keys() and r["model_version"] else "v1-prod",
                "settlement_timestamp": r["settlement_timestamp"] if "settlement_timestamp" in r.keys() else None,
                "asset_class": (r["asset_class"] if "asset_class" in r.keys() and r["asset_class"] else get_asset_class(r["symbol"])),
                "is_legacy": bool(r["is_legacy"]) if "is_legacy" in r.keys() else (not market_universe_registry.is_supported(r["symbol"])),
            }
            for r in rows
        ]
