"""
SignalFlow AI - Event Study Category-Specific Benchmark Provider
Provides authentic, non-equity-contaminated benchmark return series:
  - EQUITY: SPDR S&P 500 ETF Proxy ('SPY')
  - FOREX / METAL: Inverted Broad US Dollar Index ('1 / DX-Y.NYB') so XXX/USD
    spot moves are compared against broad USD counter-currency strength rather
    than equity prices.
Caches benchmark candles strictly inside a dedicated Event Study table without
ever injecting benchmark ETFs/indices into MarketUniverseRegistry.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Tuple
import requests

from config import config

logger = logging.getLogger(__name__)

BENCHMARK_SPEC_BY_ASSET_CLASS: Dict[str, Dict[str, Any]] = {
    "EQUITY": {
        "benchmark_symbol": "SPY",
        "series_symbol": "SPY",
        "yahoo_ticker": "SPY",
        "invert_price": False,
        "uses_zero_drift_default": False,
        "label": "SPDR S&P 500 ETF Trust (US Equity Market Proxy)",
        "methodology_note": (
            "US mega-cap equities are benchmarked against SPY (S&P 500 market return) over the "
            "identical post-event trading timestamps or daily close dates. "
            "Limitation: top-20 US mega-caps carry ~45-50% cap weight in SPY, causing partial "
            "index self-overlap, and simple spread AR assumes beta=1.0 (use market_model_ols for beta adjustment)."
        ),
    },
    "FOREX": {
        "benchmark_symbol": "ZERO_DRIFT_FX",
        "series_symbol": "DX-Y.NYB_INV",
        "yahoo_ticker": "DX-Y.NYB",
        "invert_price": True,
        "uses_zero_drift_default": True,
        "label": "Zero-Drift FX Random-Walk Null (Optional 1 / DX-Y.NYB USD Index)",
        "methodology_note": (
            "Default category benchmark for EURUSD and GBPUSD uses a Zero-Drift random-walk baseline "
            "(R_benchmark=0.0 -> AR=R_asset) rather than DXY because EUR (~57.6%) and GBP (~11.9%) "
            "comprise nearly 70% of ICE DXY, introducing severe mechanical component overlap. "
            "An optional 'usd_index_adjusted' (1 / DX-Y.NYB) mode is provided separately to isolate cross-currency divergence."
        ),
    },
    "METAL": {
        "benchmark_symbol": "ZERO_DRIFT_METAL",
        "series_symbol": "DX-Y.NYB_INV",
        "yahoo_ticker": "DX-Y.NYB",
        "invert_price": True,
        "uses_zero_drift_default": True,
        "label": "Zero-Drift Metal Baseline (Optional 1 / DX-Y.NYB USD Index)",
        "methodology_note": (
            "Default category benchmark for XAUUSD and XAGUSD uses a Zero-Drift baseline (never US equities) "
            "because precious metals react to real yields and safe-haven demand independently of USD equity indices. "
            "Optional 'usd_index_adjusted' mode removes broad DXY USD denomination moves."
        ),
    },
}

_YAHOO_BENCH_RANGE_MAP: Dict[str, Dict[str, str]] = {
    "5m": {"interval": "5m", "range": "60d"},
    "15m": {"interval": "15m", "range": "60d"},
    "1h": {"interval": "60m", "range": "3mo"},
    "1D": {"interval": "1d", "range": "1y"},
}


@dataclass
class BenchmarkBar:
    benchmark_symbol: str
    timeframe: str
    timestamp: str
    close: float
    provider: str
    retrieved_at: str


class EventStudyBenchmarkProvider:
    """
    Fetches, caches, and serves authentic category-specific benchmark series for
    the Historical News Event Study Engine.
    """

    def __init__(
        self,
        db_path: Optional[str] = None,
        timeout_sec: int = 12,
    ):
        self.db_path = db_path or config.sqlite_db_path
        self.timeout_sec = timeout_sec
        self._mem_conn: Optional[sqlite3.Connection] = None
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
                )
            }
        )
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
                CREATE TABLE IF NOT EXISTS event_study_benchmark_candles (
                    benchmark_symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    close REAL NOT NULL,
                    provider TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL,
                    PRIMARY KEY (benchmark_symbol, timeframe, timestamp)
                )
                """
            )
            conn.commit()

    @staticmethod
    def get_benchmark_spec(asset_class: str) -> Dict[str, Any]:
        ac = (asset_class or "FOREX").upper()
        return dict(BENCHMARK_SPEC_BY_ASSET_CLASS.get(ac, BENCHMARK_SPEC_BY_ASSET_CLASS["FOREX"]))

    def save_benchmark_bars(self, bars: List[BenchmarkBar]) -> int:
        if not bars:
            return 0
        with self._get_conn() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO event_study_benchmark_candles (
                    benchmark_symbol, timeframe, timestamp, close, provider, retrieved_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        b.benchmark_symbol,
                        b.timeframe,
                        b.timestamp,
                        float(b.close),
                        b.provider,
                        b.retrieved_at,
                    )
                    for b in bars
                    if b.close > 0
                ],
            )
            conn.commit()
            return len(bars)

    def load_cached_bars(self, benchmark_symbol: str, timeframe: str) -> List[BenchmarkBar]:
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT benchmark_symbol, timeframe, timestamp, close, provider, retrieved_at
                FROM event_study_benchmark_candles
                WHERE benchmark_symbol = ? AND timeframe = ?
                ORDER BY timestamp ASC
                """,
                (benchmark_symbol, timeframe),
            ).fetchall()
        return [
            BenchmarkBar(
                benchmark_symbol=r["benchmark_symbol"],
                timeframe=r["timeframe"],
                timestamp=r["timestamp"],
                close=float(r["close"]),
                provider=r["provider"],
                retrieved_at=r["retrieved_at"],
            )
            for r in rows
        ]

    def get_benchmark_series(
        self,
        asset_class: str,
        timeframe: str,
        refresh: bool = False,
    ) -> Tuple[str, List[BenchmarkBar]]:
        """
        Returns (benchmark_symbol, chronological BenchmarkBar list).
        Uses persistent SQLite cache first unless refresh=True or cache is empty.
        """
        spec = self.get_benchmark_spec(asset_class)
        bench_sym = spec.get("series_symbol") or spec["benchmark_symbol"]

        cached = self.load_cached_bars(bench_sym, timeframe)
        if cached and not refresh:
            return bench_sym, cached

        tf_cfg = _YAHOO_BENCH_RANGE_MAP.get(timeframe)
        if not tf_cfg:
            return bench_sym, cached

        ticker = spec["yahoo_ticker"]
        invert = bool(spec["invert_price"])
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
        now_iso = datetime.now(timezone.utc).isoformat()
        fetched: List[BenchmarkBar] = []

        try:
            resp = self.session.get(
                url,
                params={"interval": tf_cfg["interval"], "range": tf_cfg["range"]},
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            payload = resp.json()
            result = (payload.get("chart") or {}).get("result") or []
            if result:
                timestamps = result[0].get("timestamp") or []
                closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
                for ts_sec, raw_close in zip(timestamps, closes):
                    if raw_close is None or float(raw_close) <= 0:
                        continue
                    val = (1.0 / float(raw_close)) if invert else float(raw_close)
                    dt_str = datetime.fromtimestamp(ts_sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    fetched.append(
                        BenchmarkBar(
                            benchmark_symbol=bench_sym,
                            timeframe=timeframe,
                            timestamp=dt_str,
                            close=round(val, 8),
                            provider="yahoo_benchmark",
                            retrieved_at=now_iso,
                        )
                    )
            if fetched:
                self.save_benchmark_bars(fetched)
                return bench_sym, fetched
        except Exception as exc:
            logger.warning(f"Benchmark fetch failed for {bench_sym} ({timeframe}): {exc}")

        return bench_sym, cached
