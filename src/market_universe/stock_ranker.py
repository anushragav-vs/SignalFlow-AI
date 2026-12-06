"""
SignalFlow AI - Dynamic Top-20 US Mega-Cap Stock Ranking Service
Retrieves, validates, filters, and ranks US-listed common stocks by market capitalization,
persisting valid snapshots in SQLite cache with strict outage fallback and zero fabricated data.
"""

import json
import logging
import math
import re
import sqlite3
import threading
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
import requests

from config import config
from src.market_universe.models import UniverseInstrument, UniverseRefreshStatus
from src.market_universe.registry import (
    MarketUniverseRegistry,
    market_universe_registry,
    normalize_equity_symbol,
)

logger = logging.getLogger(__name__)

# Security/instrument name exclusion markers
_ETF_MARKERS = re.compile(
    r"\b(etf|etn|exchange traded fund|exchange traded note|index fund|proshares|ishares|spdr|invesco qqq|vanguard .* fund)\b",
    re.IGNORECASE,
)
_FUND_MARKERS = re.compile(
    r"\b(mutual fund|closed[- ]end fund|investment trust|income fund|bond fund|unit trust|royalty trust)\b",
    re.IGNORECASE,
)
_ADR_MARKERS = re.compile(
    r"\b(adr|ads|american depositary|depositary share|depositary shares|depositary receipt|new york registry shares|gdr|sponsored adr)\b",
    re.IGNORECASE,
)
_NON_COMMON_MARKERS = re.compile(
    r"\b(preferred stock|preferred share|mandatory convertible|warrant|warrants|rights|subordinated notes|senior notes|beneficial interest)\b",
    re.IGNORECASE,
)
_EXCHANGE_SUFFIX_NOISE = re.compile(
    r"(?:,\s*|\s+)(?:"
    r"Class\s+[A-Z](?:\s+(?:Common|Capital)\s+(?:Stock|Shares)|\s+Stock|\s+Shares)?|"
    r"Common\s+Stock(?:\s*\([A-Z]{2}\))?|"
    r"Capital\s+Stock|"
    r"Ordinary\s+Shares|"
    r"Common\s+Shares"
    r")\s*$",
    re.IGNORECASE,
)
_CORP_SUFFIX_CLEAN = re.compile(
    r",?\s*\b(incorporated|inc\.?|corporation|corp\.?|company|co\.?|holdings?|plc|llc|ltd\.?|group|pbc)\s*$",
    re.IGNORECASE,
)
_VALID_US_TICKER_RE = re.compile(r"^[A-Z]{1,5}(?:[-.][A-Z])?$")

_US_EXCHANGE_CANONICAL: Dict[str, str] = {
    "NASDAQ": "NASDAQ",
    "NMS": "NASDAQ",
    "NGM": "NASDAQ",
    "NCM": "NASDAQ",
    "NASDAQGS": "NASDAQ",
    "NASDAQGM": "NASDAQ",
    "NASDAQCM": "NASDAQ",
    "NASDAQ GLOBAL SELECT": "NASDAQ",
    "NASDAQ GLOBAL MARKET": "NASDAQ",
    "NASDAQ CAPITAL MARKET": "NASDAQ",
    "XNAS": "NASDAQ",
    "NYSE": "NYSE",
    "NYQ": "NYSE",
    "NYS": "NYSE",
    "XNYS": "NYSE",
    "NEW YORK STOCK EXCHANGE": "NYSE",
    "NYSE MKT": "NYSE",
    "NYSE ARCA": "NYSE",
    "ARCX": "NYSE",
    "ARCA": "NYSE",
    "AMEX": "AMEX",
    "ASE": "AMEX",
    "XASE": "AMEX",
    "NYSE AMERICAN": "AMEX",
    "BATS": "CBOE",
    "BZX": "CBOE",
    "CBOE": "CBOE",
    "IEX": "IEX",
}


def normalize_us_exchange(raw_exchange: Any) -> Optional[str]:
    """
    Normalizes an exchange identifier strictly to a verified US equity listing venue
    (NASDAQ, NYSE, AMEX, CBOE, IEX). Returns None for invalid, missing, OTC, or foreign venues.
    """
    if raw_exchange is None or isinstance(raw_exchange, bool):
        return None
    clean = " ".join(str(raw_exchange).strip().upper().split())
    if not clean:
        return None
    return _US_EXCHANGE_CANONICAL.get(clean)


class StockRankingProvider(ABC):
    """Abstract provider interface returning raw candidate equity records."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        ...

    @abstractmethod
    def fetch_us_equity_candidates(self) -> List[Dict[str, Any]]:
        ...


class NasdaqScreenerProvider(StockRankingProvider):
    """
    Retrieves US-listed equity candidates with live market capitalization from
    Nasdaq's public JSON screener endpoint across all major US exchanges
    (NASDAQ, NYSE, AMEX) so each company receives its true listing exchange.
    """

    URL = "https://api.nasdaq.com/api/screener/stocks"
    US_EXCHANGES = ("nasdaq", "nyse", "amex")

    def __init__(self, timeout_sec: int = 15):
        self.timeout_sec = timeout_sec
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Origin": "https://www.nasdaq.com",
            "Referer": "https://www.nasdaq.com/",
        }

    @property
    def provider_name(self) -> str:
        return "nasdaq_screener"

    def fetch_us_equity_candidates(self) -> List[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        seen_raw_symbols: set[str] = set()
        session = requests.Session()
        try:
            for ex in self.US_EXCHANGES:
                resp = session.get(
                    self.URL,
                    params={"tableonly": "true", "download": "true", "exchange": ex},
                    headers=self.headers,
                    timeout=self.timeout_sec,
                )
                resp.raise_for_status()
                payload = resp.json()
                data = payload.get("data") or {}
                rows = data.get("rows") or (data.get("table") or {}).get("rows") or []
                if not isinstance(rows, list):
                    raise RuntimeError(f"Nasdaq screener returned invalid row payload for exchange={ex}.")

                ex_label = ex.upper()
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    raw_sym = str(r.get("symbol") or "").strip().upper()
                    if not raw_sym or raw_sym in seen_raw_symbols:
                        continue
                    seen_raw_symbols.add(raw_sym)
                    candidates.append(
                        {
                            "symbol": r.get("symbol"),
                            "raw_symbol": raw_sym,
                            "name": r.get("name"),
                            "market_cap": r.get("marketCap"),
                            "market_cap_currency": "USD",
                            "country": r.get("country"),
                            "exchange": r.get("exchange") or ex_label,
                            "sector": r.get("sector"),
                            "industry": r.get("industry"),
                            "security_type": r.get("assetClass") or r.get("type"),
                            "is_etf": r.get("isEtf"),
                            "is_fund": r.get("isFund"),
                            "is_adr": r.get("isAdr"),
                        }
                    )
        finally:
            session.close()

        if not candidates:
            raise RuntimeError("Nasdaq screener returned empty payload across US exchanges.")
        return candidates


class FmpScreenerProvider(StockRankingProvider):
    """
    Retrieves US-listed common stocks ranked by market capitalization using
    Financial Modeling Prep's official company screener API (requires API key).
    """

    URL = "https://financialmodelingprep.com/stable/company-screener"

    def __init__(self, api_key: Optional[str] = None, timeout_sec: int = 15):
        self.api_key = api_key if api_key is not None else config.stock_universe_api_key
        self.timeout_sec = timeout_sec

    @property
    def provider_name(self) -> str:
        return "fmp_screener"

    def fetch_us_equity_candidates(self) -> List[Dict[str, Any]]:
        if not self.api_key or not self.api_key.strip():
            raise ValueError("STOCK_UNIVERSE_API_KEY / FMP_API_KEY is not configured.")
        params = {
            "country": "US",
            "isEtf": "false" if config.stock_universe_exclude_etfs else "true",
            "isFund": "false" if config.stock_universe_exclude_funds else "true",
            "isActivelyTrading": "true",
            "marketCapMoreThan": "50000000000",
            "limit": "150",
            "apikey": self.api_key.strip(),
        }
        try:
            resp = requests.get(self.URL, params=params, timeout=self.timeout_sec)
            resp.raise_for_status()
        except requests.RequestException as exc:
            # Never leak apikey query param into raised exception/log strings
            raise RuntimeError(f"FMP screener request failed ({type(exc).__name__})") from None

        rows = resp.json()
        if not isinstance(rows, list) or not rows:
            raise RuntimeError("FMP screener returned empty payload.")

        candidates: List[Dict[str, Any]] = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            candidates.append(
                {
                    "symbol": r.get("symbol"),
                    "raw_symbol": r.get("symbol"),
                    "name": r.get("companyName") or r.get("name"),
                    "market_cap": r.get("marketCap"),
                    "market_cap_currency": r.get("currency") or "USD",
                    "country": r.get("country") or "United States",
                    "exchange": r.get("exchangeShortName") or r.get("exchange"),
                    "sector": r.get("sector"),
                    "industry": r.get("industry"),
                    "is_etf": r.get("isEtf"),
                    "is_fund": r.get("isFund"),
                    "is_actively_trading": r.get("isActivelyTrading", True),
                }
            )
        return candidates


def parse_market_cap(raw_val: Any) -> Optional[float]:
    """Parses numeric or comma-formatted market capitalization string safely."""
    if raw_val is None or isinstance(raw_val, bool):
        return None
    if isinstance(raw_val, (int, float)):
        val = float(raw_val)
        return val if (math.isfinite(val) and val > 0) else None
    cleaned = str(raw_val).replace(",", "").replace("$", "").strip()
    if not cleaned:
        return None
    mult = 1.0
    if cleaned.endswith(("T", "t")):
        mult = 1e12
        cleaned = cleaned[:-1]
    elif cleaned.endswith(("B", "b")):
        mult = 1e9
        cleaned = cleaned[:-1]
    elif cleaned.endswith(("M", "m")):
        mult = 1e6
        cleaned = cleaned[:-1]
    try:
        val = float(cleaned) * mult
    except ValueError:
        return None
    return val if (math.isfinite(val) and val > 0) else None


def clean_company_name(raw_name: Optional[str], fallback_symbol: str) -> str:
    """Strips share-class suffix boilerplate (e.g. 'Common Stock', 'Class A') while preserving legal identity."""
    if not raw_name or not str(raw_name).strip():
        return fallback_symbol
    name = " ".join(str(raw_name).strip().split())
    cleaned = _EXCHANGE_SUFFIX_NOISE.sub("", name).strip(" ,")
    if cleaned.endswith("(The)"):
        cleaned = cleaned[:-5].strip()
        if cleaned and not cleaned.lower().startswith("the "):
            cleaned = f"The {cleaned}"
    return cleaned or name


def company_root_key(company_name: str) -> str:
    """Produces a normalized corporate stem for dual-class share deduplication (e.g. GOOGL/GOOG -> 'alphabet')."""
    stem = (company_name or "").strip()
    for _ in range(4):
        next_stem = _EXCHANGE_SUFFIX_NOISE.sub("", stem).strip(" ,.")
        next_stem = _CORP_SUFFIX_CLEAN.sub("", next_stem).strip(" ,.")
        if next_stem == stem:
            break
        stem = next_stem
    return re.sub(r"[^a-z0-9]+", " ", stem.lower()).strip()


def build_equity_aliases(symbol: str, company_name: str) -> List[str]:
    """Generates clean, unambiguous company and ticker aliases for Smart Ticker Detection."""
    aliases: List[str] = [symbol]
    if "-" in symbol:
        aliases.append(symbol.replace("-", "."))
        aliases.append(symbol.replace("-", "/"))

    if company_name and company_name.upper() != symbol:
        aliases.append(company_name)
        short = company_name
        for _ in range(2):
            stripped = _CORP_SUFFIX_CLEAN.sub("", short).strip(" ,.")
            if stripped == short:
                break
            short = stripped
        if short and len(short) >= 3 and short.lower() != company_name.lower():
            aliases.append(short)
        # Handle "The Coca-Cola Company" -> "Coca-Cola"
        if short.lower().startswith("the ") and len(short) > 7:
            aliases.append(short[4:].strip())

    # Deduplicate preserving order
    seen: set[str] = set()
    out: List[str] = []
    for item in aliases:
        norm_k = item.strip().lower()
        if norm_k and norm_k not in seen:
            seen.add(norm_k)
            out.append(item.strip())
    return out


class DynamicStockRanker:
    """
    Manages fetching, eligibility filtering, market-cap ranking, SQLite caching,
    and outage-safe updates of the active US mega-cap universe.
    """

    def __init__(
        self,
        registry: Optional[MarketUniverseRegistry] = None,
        db_path: Optional[str] = None,
        provider: Optional[StockRankingProvider] = None,
        fallback_provider: Optional[StockRankingProvider] = None,
    ):
        self.registry = registry or market_universe_registry
        self.db_path = db_path or config.sqlite_db_path
        self._mem_conn: Optional[sqlite3.Connection] = None
        self._refresh_lock = threading.Lock()
        self._refresh_in_progress = False

        if provider is not None:
            self.provider = provider
        elif (config.stock_universe_provider or "nasdaq").strip().lower() == "fmp" and config.is_stock_universe_key_configured():
            self.provider = FmpScreenerProvider(api_key=config.stock_universe_api_key)
        else:
            self.provider = NasdaqScreenerProvider()

        self.fallback_provider = fallback_provider
        if self.fallback_provider is None:
            if isinstance(self.provider, FmpScreenerProvider):
                self.fallback_provider = NasdaqScreenerProvider()
            elif config.is_stock_universe_key_configured():
                self.fallback_provider = FmpScreenerProvider(api_key=config.stock_universe_api_key)

        self.init_db()
        self.load_cached_universe()

    def _get_conn(self) -> sqlite3.Connection:
        if self.db_path == ":memory:":
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
                self._mem_conn.row_factory = sqlite3.Row
            return self._mem_conn
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _close_if_file(self, conn: sqlite3.Connection) -> None:
        if self.db_path != ":memory:":
            conn.close()

    def init_db(self) -> None:
        conn = self._get_conn()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS market_universe_cache (
                    symbol TEXT PRIMARY KEY,
                    company_name TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    exchange_symbol TEXT,
                    sector TEXT,
                    industry TEXT,
                    market_cap REAL NOT NULL,
                    market_cap_currency TEXT DEFAULT 'USD',
                    market_cap_source TEXT,
                    rank INTEGER NOT NULL,
                    aliases_json TEXT NOT NULL,
                    provider_symbols_json TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            existing_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(market_universe_cache)").fetchall()
            }
            for col_name, col_def in (
                ("exchange_symbol", "TEXT"),
                ("market_cap_currency", "TEXT DEFAULT 'USD'"),
                ("market_cap_source", "TEXT"),
            ):
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE market_universe_cache ADD COLUMN {col_name} {col_def}")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS market_universe_meta (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    provider TEXT NOT NULL,
                    refresh_status TEXT NOT NULL,
                    last_successful_update TEXT,
                    last_attempt_at TEXT,
                    cache_expires_at TEXT,
                    error_message TEXT,
                    eligibility_rules_json TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS market_universe_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    snapshot_at TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    symbols_json TEXT NOT NULL,
                    added_symbols_json TEXT NOT NULL,
                    removed_symbols_json TEXT NOT NULL,
                    stock_count INTEGER NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            self._close_if_file(conn)

    @staticmethod
    def get_eligibility_rules() -> Dict[str, Any]:
        return {
            "max_stocks": config.stock_universe_max_stocks,
            "exclude_etfs": config.stock_universe_exclude_etfs,
            "exclude_funds": config.stock_universe_exclude_funds,
            "exclude_adrs": config.stock_universe_exclude_adrs,
            "exclude_non_us": config.stock_universe_exclude_non_us,
            "deduplicate_share_classes": config.stock_universe_deduplicate_share_classes,
            "require_positive_market_cap": True,
            "require_valid_us_ticker": True,
        }

    def filter_and_rank(
        self,
        raw_candidates: List[Dict[str, Any]],
        provider_name: str,
        max_stocks: Optional[int] = None,
    ) -> Tuple[List[UniverseInstrument], Dict[str, int]]:
        """
        Applies US common stock eligibility rules, rejects duplicates/invalid caps,
        sorts descending by market capitalization, and returns the top N companies.
        """
        rules = self.get_eligibility_rules()
        target_n = max_stocks if max_stocks is not None else int(rules["max_stocks"])

        stats = {
            "raw_count": len(raw_candidates),
            "rejected_invalid_symbol": 0,
            "rejected_invalid_exchange": 0,
            "rejected_duplicate_ticker": 0,
            "rejected_missing_market_cap": 0,
            "rejected_non_us": 0,
            "rejected_ineligible_security": 0,
            "rejected_duplicate_company_class": 0,
        }

        seen_tickers: set[str] = set()
        eligible: List[Dict[str, Any]] = []
        now_iso = datetime.now(timezone.utc).isoformat()

        for row in raw_candidates:
            if not isinstance(row, dict):
                stats["rejected_invalid_symbol"] += 1
                continue

            raw_sym = str(row.get("symbol") or "").strip().upper()
            if not raw_sym:
                stats["rejected_invalid_symbol"] += 1
                continue

            # Reject warrant/right/preferred symbols carrying Nasdaq/NYSE punctuation
            if any(ch in raw_sym for ch in ("^", "+", "~", "$", " ")):
                stats["rejected_invalid_symbol"] += 1
                continue

            norm_sym = normalize_equity_symbol(raw_sym)
            if not _VALID_US_TICKER_RE.match(norm_sym):
                stats["rejected_invalid_symbol"] += 1
                continue

            if norm_sym in seen_tickers:
                stats["rejected_duplicate_ticker"] += 1
                continue

            if row.get("is_actively_trading") is False:
                stats["rejected_ineligible_security"] += 1
                continue

            raw_name = str(row.get("name") or row.get("companyName") or "").strip()
            sec_type = str(row.get("security_type") or "").strip()

            # Non-US country check
            country = row.get("country")
            if rules["exclude_non_us"] and country is not None and str(country).strip():
                c_norm = str(country).strip().lower()
                if c_norm not in ("united states", "us", "usa", "u.s."):
                    stats["rejected_non_us"] += 1
                    continue

            # ETF / Fund / ADR / Preferred / Warrant checks
            is_etf = row.get("is_etf") is True or _ETF_MARKERS.search(raw_name) or _ETF_MARKERS.search(sec_type)
            if rules["exclude_etfs"] and is_etf:
                stats["rejected_ineligible_security"] += 1
                continue

            is_fund = row.get("is_fund") is True or _FUND_MARKERS.search(raw_name) or _FUND_MARKERS.search(sec_type)
            if rules["exclude_funds"] and is_fund:
                stats["rejected_ineligible_security"] += 1
                continue

            is_adr = row.get("is_adr") is True or _ADR_MARKERS.search(raw_name) or _ADR_MARKERS.search(sec_type)
            if rules["exclude_adrs"] and is_adr:
                stats["rejected_ineligible_security"] += 1
                continue

            if _NON_COMMON_MARKERS.search(raw_name):
                stats["rejected_ineligible_security"] += 1
                continue

            # Verify valid US listing exchange independently of provider ticker format
            verified_exchange = normalize_us_exchange(row.get("exchange"))
            if not verified_exchange:
                stats["rejected_invalid_exchange"] += 1
                continue

            # Verify positive numeric USD market capitalization (never fabricate)
            mcap_currency = str(row.get("market_cap_currency") or "USD").strip().upper()
            if mcap_currency != "USD":
                stats["rejected_missing_market_cap"] += 1
                continue

            mcap = parse_market_cap(row.get("market_cap"))
            if mcap is None:
                stats["rejected_missing_market_cap"] += 1
                continue

            seen_tickers.add(norm_sym)
            comp_name = clean_company_name(raw_name, fallback_symbol=norm_sym)
            raw_nasdaq_sym = str(row.get("raw_symbol") or raw_sym or norm_sym).strip().upper()
            eligible.append(
                {
                    "symbol": norm_sym,
                    "raw_symbol": raw_nasdaq_sym,
                    "company_name": comp_name,
                    "market_cap": mcap,
                    "market_cap_currency": mcap_currency,
                    "exchange": verified_exchange,
                    "sector": (str(row.get("sector")).strip() if row.get("sector") else None),
                    "industry": (str(row.get("industry")).strip() if row.get("industry") else None),
                }
            )

        # Deterministic sort descending by market cap, then symbol ascending
        eligible.sort(key=lambda item: (-item["market_cap"], item["symbol"]))

        # Deduplicate dual-class shares of the same company (e.g. GOOGL vs GOOG)
        deduped: List[Dict[str, Any]] = []
        seen_roots: set[str] = set()
        for item in eligible:
            if rules["deduplicate_share_classes"]:
                rkey = company_root_key(item["company_name"])
                if rkey and rkey in seen_roots:
                    stats["rejected_duplicate_company_class"] += 1
                    continue
                if rkey:
                    seen_roots.add(rkey)
            deduped.append(item)
            if len(deduped) >= target_n:
                break

        instruments: List[UniverseInstrument] = []
        for idx, item in enumerate(deduped, start=1):
            sym = item["symbol"]
            ex_sym = sym.replace("-", ".")
            nasdaq_sym = item["raw_symbol"] if "/" in item["raw_symbol"] else sym.replace("-", "/")
            cname = item["company_name"]
            aliases = build_equity_aliases(sym, cname)
            instruments.append(
                UniverseInstrument(
                    symbol=sym,
                    display_name=cname,
                    asset_class="EQUITY",
                    exchange=item["exchange"],
                    exchange_symbol=ex_sym,
                    base_currency=None,
                    quote_currency="USD",
                    company_name=cname,
                    aliases=aliases,
                    is_active=True,
                    is_fixed=False,
                    provider_symbols={
                        "canonical": sym,
                        "exchange_symbol": ex_sym,
                        "twelvedata": sym.replace("-", "."),
                        "yahoo": sym,
                        "nasdaq": nasdaq_sym,
                        "provider": provider_name,
                    },
                    market_cap=item["market_cap"],
                    market_cap_currency=item["market_cap_currency"],
                    market_cap_source=provider_name,
                    rank=idx,
                    sector=item["sector"],
                    industry=item["industry"],
                    pip_size=0.01,
                    pip_decimal=2,
                    trading_calendar="US_EQUITY",
                    last_verified_at=now_iso,
                )
            )
        return instruments, stats

    def load_cached_universe(self) -> bool:
        """Loads last persisted equity ranking from SQLite without failing on empty cache."""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM market_universe_cache ORDER BY rank ASC"
            ).fetchall()
            meta = conn.execute("SELECT * FROM market_universe_meta WHERE id = 1").fetchone()
        finally:
            self._close_if_file(conn)

        if not rows:
            return False

        equities: List[UniverseInstrument] = []
        for r in rows:
            try:
                aliases = json.loads(r["aliases_json"])
            except Exception:
                aliases = [r["symbol"]]
            try:
                prov_syms = json.loads(r["provider_symbols_json"])
            except Exception:
                prov_syms = {"canonical": r["symbol"], "yahoo": r["symbol"], "twelvedata": r["symbol"].replace("-", ".")}

            ex_sym = r["exchange_symbol"] if "exchange_symbol" in r.keys() and r["exchange_symbol"] else prov_syms.get("exchange_symbol") or r["symbol"].replace("-", ".")
            mcap_curr = r["market_cap_currency"] if "market_cap_currency" in r.keys() and r["market_cap_currency"] else "USD"
            mcap_src = r["market_cap_source"] if "market_cap_source" in r.keys() and r["market_cap_source"] else (meta["provider"] if meta else prov_syms.get("provider"))

            equities.append(
                UniverseInstrument(
                    symbol=r["symbol"],
                    display_name=r["display_name"],
                    asset_class="EQUITY",
                    exchange=r["exchange"],
                    exchange_symbol=ex_sym,
                    base_currency=None,
                    quote_currency="USD",
                    company_name=r["company_name"],
                    aliases=aliases,
                    is_active=True,
                    is_fixed=False,
                    provider_symbols=prov_syms,
                    market_cap=float(r["market_cap"]),
                    market_cap_currency=mcap_curr,
                    market_cap_source=mcap_src,
                    rank=int(r["rank"]),
                    sector=r["sector"],
                    industry=r["industry"],
                    pip_size=0.01,
                    pip_decimal=2,
                    trading_calendar="US_EQUITY",
                    last_verified_at=r["updated_at"],
                )
            )

        now_dt = datetime.now(timezone.utc)
        last_ok = meta["last_successful_update"] if meta else equities[0].last_verified_at
        expires_at = meta["cache_expires_at"] if meta else None
        is_stale = False
        if expires_at:
            try:
                exp_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                is_stale = now_dt >= exp_dt
            except Exception:
                is_stale = False

        status = UniverseRefreshStatus(
            provider=meta["provider"] if meta else (equities[0].provider_symbols.get("provider", "cached")),
            refresh_status="stale" if is_stale else "cached",
            last_successful_update=last_ok,
            last_attempt_at=meta["last_attempt_at"] if meta else last_ok,
            cache_expires_at=expires_at,
            is_stale=is_stale,
            error_message=meta["error_message"] if meta else None,
            eligibility_rules=self.get_eligibility_rules(),
        )
        self.registry.update_dynamic_equities(equities, status_update=status)
        return True

    def _save_snapshot(
        self,
        equities: List[UniverseInstrument],
        status: UniverseRefreshStatus,
    ) -> None:
        conn = self._get_conn()
        try:
            prev_rows = conn.execute("SELECT symbol FROM market_universe_cache ORDER BY rank ASC").fetchall()
            prev_syms = [r["symbol"] for r in prev_rows]
            new_syms = [eq.symbol for eq in equities]

            conn.execute("DELETE FROM market_universe_cache")
            for eq in equities:
                conn.execute(
                    """
                    INSERT INTO market_universe_cache (
                        symbol, company_name, display_name, exchange, exchange_symbol, sector, industry,
                        market_cap, market_cap_currency, market_cap_source, rank, aliases_json, provider_symbols_json, provider, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        eq.symbol,
                        eq.company_name or eq.display_name,
                        eq.display_name,
                        eq.exchange,
                        eq.exchange_symbol or eq.symbol.replace("-", "."),
                        eq.sector,
                        eq.industry,
                        float(eq.market_cap or 0.0),
                        eq.market_cap_currency or "USD",
                        eq.market_cap_source or status.provider,
                        int(eq.rank or 0),
                        json.dumps(eq.aliases),
                        json.dumps(eq.provider_symbols),
                        status.provider,
                        eq.last_verified_at,
                    ),
                )

            conn.execute(
                """
                INSERT INTO market_universe_meta (
                    id, provider, refresh_status, last_successful_update,
                    last_attempt_at, cache_expires_at, error_message, eligibility_rules_json
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    provider=excluded.provider,
                    refresh_status=excluded.refresh_status,
                    last_successful_update=excluded.last_successful_update,
                    last_attempt_at=excluded.last_attempt_at,
                    cache_expires_at=excluded.cache_expires_at,
                    error_message=excluded.error_message,
                    eligibility_rules_json=excluded.eligibility_rules_json
                """,
                (
                    status.provider,
                    status.refresh_status,
                    status.last_successful_update,
                    status.last_attempt_at,
                    status.cache_expires_at,
                    status.error_message,
                    json.dumps(status.eligibility_rules),
                ),
            )

            if prev_syms != new_syms:
                added = [s for s in new_syms if s not in set(prev_syms)]
                removed = [s for s in prev_syms if s not in set(new_syms)]
                conn.execute(
                    """
                    INSERT INTO market_universe_history (
                        snapshot_at, provider, symbols_json, added_symbols_json, removed_symbols_json, stock_count
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        status.last_successful_update or datetime.now(timezone.utc).isoformat(),
                        status.provider,
                        json.dumps(new_syms),
                        json.dumps(added),
                        json.dumps(removed),
                        len(new_syms),
                    ),
                )
            conn.commit()
        finally:
            self._close_if_file(conn)

    def _record_failure_meta(self, status: UniverseRefreshStatus) -> None:
        conn = self._get_conn()
        try:
            conn.execute(
                """
                INSERT INTO market_universe_meta (
                    id, provider, refresh_status, last_successful_update,
                    last_attempt_at, cache_expires_at, error_message, eligibility_rules_json
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    provider=excluded.provider,
                    refresh_status=excluded.refresh_status,
                    last_attempt_at=excluded.last_attempt_at,
                    error_message=excluded.error_message,
                    eligibility_rules_json=excluded.eligibility_rules_json
                """,
                (
                    status.provider,
                    status.refresh_status,
                    status.last_successful_update,
                    status.last_attempt_at,
                    status.cache_expires_at,
                    status.error_message,
                    json.dumps(status.eligibility_rules),
                ),
            )
            conn.commit()
        finally:
            self._close_if_file(conn)

    @property
    def is_refresh_in_progress(self) -> bool:
        return self._refresh_in_progress

    def should_refresh(self, force: bool = False, interval_sec: Optional[float] = None) -> bool:
        if force:
            return True
        status = self.registry.get_refresh_status()
        if status.stock_count == 0 or not status.last_successful_update:
            return True
        try:
            last_dt = datetime.fromisoformat(status.last_successful_update.replace("Z", "+00:00"))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            age_sec = (datetime.now(timezone.utc) - last_dt).total_seconds()
            effective_interval = (
                max(0.01, float(interval_sec))
                if interval_sec is not None
                else max(1.0, float(config.stock_universe_refresh_interval_sec))
            )
            return age_sec >= effective_interval
        except Exception:
            return True

    def try_refresh_if_due(self, interval_sec: Optional[float] = None) -> Optional[UniverseRefreshStatus]:
        """
        Non-blocking lock attempt used by periodic background schedulers so overlapping
        cycles never queue duplicate refreshes while one is already running.
        """
        acquired = self._refresh_lock.acquire(blocking=False)
        if not acquired:
            return None
        try:
            if not self.should_refresh(force=False, interval_sec=interval_sec):
                return self.registry.get_refresh_status()
            return self._execute_refresh_locked()
        finally:
            self._refresh_lock.release()

    def refresh_universe(self, force: bool = False, interval_sec: Optional[float] = None) -> UniverseRefreshStatus:
        """
        Thread-safe single-flight refresh of the top-20 US mega-cap stock ranking.
        On any error or insufficient result count, retains the last valid cached universe
        and reports stale/failed status honestly without inventing fallback stocks.
        """
        with self._refresh_lock:
            if not self.should_refresh(force=force, interval_sec=interval_sec):
                return self.registry.get_refresh_status()
            return self._execute_refresh_locked()

    def _execute_refresh_locked(self) -> UniverseRefreshStatus:
        self._refresh_in_progress = True
        try:
            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.isoformat()
            target_n = int(config.stock_universe_max_stocks)
            providers = [p for p in (self.provider, self.fallback_provider) if p is not None]
            errors: List[str] = []

            for prov in providers:
                try:
                    raw_rows = prov.fetch_us_equity_candidates()
                    equities, _stats = self.filter_and_rank(
                        raw_rows,
                        provider_name=prov.provider_name,
                        max_stocks=target_n,
                    )
                    if len(equities) < target_n:
                        raise RuntimeError(
                            f"Provider '{prov.provider_name}' returned only {len(equities)}/{target_n} eligible US common stocks."
                        )
                    expires_iso = (now_dt + timedelta(seconds=int(config.stock_universe_cache_ttl_sec))).isoformat()
                    new_status = UniverseRefreshStatus(
                        provider=prov.provider_name,
                        refresh_status="fresh",
                        last_successful_update=now_iso,
                        last_attempt_at=now_iso,
                        cache_expires_at=expires_iso,
                        is_stale=False,
                        error_message=None,
                        eligibility_rules=self.get_eligibility_rules(),
                    )
                    self.registry.update_dynamic_equities(equities, status_update=new_status)
                    self._save_snapshot(equities, new_status)
                    return self.registry.get_refresh_status()
                except Exception as exc:
                    msg = f"{prov.provider_name}: {exc}"
                    logger.warning(f"Dynamic stock ranking failed for {msg}")
                    errors.append(msg)

            # Preserve last valid cached equities if present; mark stale/failed honestly
            prev = self.registry.get_refresh_status()
            has_cached = prev.stock_count > 0
            fail_status = UniverseRefreshStatus(
                provider=self.provider.provider_name,
                refresh_status="stale" if has_cached else "failed",
                last_successful_update=prev.last_successful_update,
                last_attempt_at=now_iso,
                cache_expires_at=prev.cache_expires_at,
                is_stale=True,
                error_message="; ".join(errors) if errors else "Provider refresh failed.",
                eligibility_rules=self.get_eligibility_rules(),
            )
            self.registry.set_refresh_status(fail_status)
            self._record_failure_meta(fail_status)
            return self.registry.get_refresh_status()
        finally:
            self._refresh_in_progress = False


class UniverseAutoRefresher:
    """
    Non-blocking background scheduler for periodic stock universe refreshes.
    Integrates with FastAPI lifespan startup/shutdown cleanly without blocking
    uvicorn port binding or exposing provider credentials.
    """

    def __init__(
        self,
        ranker: DynamicStockRanker,
        interval_sec: Optional[float] = None,
        enabled: Optional[bool] = None,
    ):
        self.ranker = ranker
        self._explicit_interval = interval_sec
        self._explicit_enabled = enabled
        self._stop_event = threading.Event()
        self._lifecycle_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self.cycle_count: int = 0
        self.last_cycle_error: Optional[str] = None

    @property
    def enabled(self) -> bool:
        if self._explicit_enabled is not None:
            return bool(self._explicit_enabled)
        return bool(config.stock_universe_auto_refresh)

    @property
    def interval_sec(self) -> float:
        if self._explicit_interval is not None:
            return max(0.02, float(self._explicit_interval))
        return max(1.0, float(config.stock_universe_refresh_interval_sec))

    def is_running(self) -> bool:
        return bool(self._thread is not None and self._thread.is_alive())

    def _run_cycle(self) -> None:
        self.cycle_count += 1
        try:
            self.ranker.try_refresh_if_due(interval_sec=self._explicit_interval)
            self.last_cycle_error = None
        except Exception as exc:
            self.last_cycle_error = type(exc).__name__
            logger.warning(f"Background stock universe auto-refresh cycle failed: {exc}")

    def _loop(self) -> None:
        # Run startup check asynchronously so FastAPI startup is never blocked
        self._run_cycle()
        while not self._stop_event.wait(timeout=self.interval_sec):
            if self._stop_event.is_set():
                break
            self._run_cycle()

    def start(self) -> bool:
        with self._lifecycle_lock:
            if not self.enabled:
                return False
            if self.is_running():
                return True
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="universe-auto-refresher",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self, timeout: float = 2.0) -> None:
        with self._lifecycle_lock:
            self._stop_event.set()
            thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        with self._lifecycle_lock:
            if self._thread is thread and (thread is None or not thread.is_alive()):
                self._thread = None
