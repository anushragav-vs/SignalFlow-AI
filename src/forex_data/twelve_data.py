"""
SignalFlow AI - Twelve Data Forex & Commodity Provider
Implements production-grade connectivity to Twelve Data API with rate limiting,
token-bucket backoff (8 req/min free tier), pagination, and OHLCV parsing.
"""

import re
import time
import logging
from collections import deque
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import requests

from config import config
from src.market_universe.registry import market_universe_registry
from src.forex_data.base import (
    BaseForexProvider,
    ForexCandle,
    ForexQuote,
    normalize_forex_symbol,
    get_asset_class,
    TIMEFRAME_MINUTES,
)

logger = logging.getLogger(__name__)

TWELVE_DATA_INTERVAL_MAP = {
    "5m": "5min",
    "15m": "15min",
    "1h": "1h",
    "4h": "4h",
    "1D": "1day",
    "1W": "1week",
}


class TwelveDataRateLimiter:
    """
    Enforces a strict sliding-window rate limit (e.g. 8 requests per minute)
    to safely respect Twelve Data free tier quotas without receiving 429 errors.
    """

    def __init__(self, max_per_minute: int = 8):
        self.max_per_minute = max_per_minute
        self.calls: deque = deque()

    def acquire(self):
        now = time.time()
        # Remove calls older than 60 seconds
        while self.calls and now - self.calls[0] >= 60.0:
            self.calls.popleft()

        if len(self.calls) >= self.max_per_minute:
            sleep_needed = 60.0 - (now - self.calls[0]) + 0.25
            if sleep_needed > 0:
                logger.warning(
                    f"Twelve Data rate limit reached ({self.max_per_minute} req/min). "
                    f"Throttling for {sleep_needed:.2f}s..."
                )
                time.sleep(sleep_needed)
                now = time.time()
                while self.calls and now - self.calls[0] >= 60.0:
                    self.calls.popleft()

        self.calls.append(time.time())


class TwelveDataProvider(BaseForexProvider):
    """
    Production market data provider for Twelve Data REST API.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        rate_limit_per_min: Optional[int] = None,
        timeout_sec: int = 15,
    ):
        self.api_key = api_key or config.twelve_data_api_key or ""
        rpm = rate_limit_per_min or config.forex_rate_limit_per_min or 8
        self.rate_limiter = TwelveDataRateLimiter(max_per_minute=rpm)
        self.timeout_sec = timeout_sec
        self.base_url = "https://api.twelvedata.com"
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "SignalFlowAI/2.0 (Forex Intelligence & Prediction Engine)"
        })

    @property
    def provider_name(self) -> str:
        return "twelvedata"

    @staticmethod
    def _redact_api_key(text: Any) -> str:
        return re.sub(r"([?&]apikey=)[^&\s]+", r"\1***", str(text))

    def is_available(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def _execute_request(self, endpoint: str, params: Dict[str, Any], max_retries: int = 3) -> Dict[str, Any]:
        """
        Executes request with rate-limiting, authentication, and exponential backoff retry.
        """
        if not self.is_available():
            raise ValueError("Twelve Data API key is not configured. Please set TWELVE_DATA_API_KEY in .env.")

        full_params = {**params, "apikey": self.api_key}
        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        for attempt in range(max_retries):
            self.rate_limiter.acquire()
            try:
                resp = self.session.get(url, params=full_params, timeout=self.timeout_sec)
                if resp.status_code == 200:
                    data = resp.json()
                    # Check for Twelve Data error status payload
                    if data.get("status") == "error":
                        msg = data.get("message", "Unknown Twelve Data API error")
                        code = data.get("code")
                        if code == 429 or "rate limit" in msg.lower():
                            logger.warning(f"Twelve Data 429 rate limit hit: {msg}. Retrying in 10s...")
                            time.sleep(10.0 * (attempt + 1))
                            continue
                        raise RuntimeError(f"Twelve Data API returned error {code}: {msg}")
                    return data
                elif resp.status_code == 429:
                    backoff = 10.0 * (attempt + 1)
                    logger.warning(f"Twelve Data HTTP 429 Too Many Requests. Backing off for {backoff}s...")
                    time.sleep(backoff)
                else:
                    logger.error(f"Twelve Data HTTP {resp.status_code}: {self._redact_api_key(resp.text)}")
                    if attempt == max_retries - 1:
                        raise RuntimeError(
                            f"Twelve Data HTTP {resp.status_code} for endpoint '{endpoint}' (credentials redacted)"
                        )
                    time.sleep(2.0 * (attempt + 1))
            except (requests.RequestException, RuntimeError) as e:
                safe_err = self._redact_api_key(e)
                logger.warning(f"Twelve Data attempt {attempt + 1}/{max_retries} failed: {safe_err}")
                if attempt == max_retries - 1:
                    raise RuntimeError(safe_err) from None

        raise RuntimeError(f"Twelve Data request to {endpoint} failed after {max_retries} retries.")

    def _to_twelvedata_symbol(self, norm_sym: str) -> str:
        mapped = market_universe_registry.get_provider_symbol(norm_sym, "twelvedata")
        if mapped:
            return mapped
        if norm_sym in ("EURUSD", "GBPUSD", "XAUUSD", "XAGUSD"):
            return f"{norm_sym[:3]}/{norm_sym[3:]}"
        return norm_sym.replace("-", ".")

    def get_latest_quote(self, symbol: str) -> ForexQuote:
        """
        Fetches live price / quote for a supported Metal, Forex, or US Equity symbol.
        Note: Free Twelve Data tier restricts XAG/USD -> fails over to YahooForexProvider (SI=F).
        """
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        td_symbol = self._to_twelvedata_symbol(norm_sym)
        asset_class = get_asset_class(norm_sym)

        try:
            # Query the detailed quote endpoint
            data = self._execute_request("quote", {"symbol": td_symbol})
            price = float(data.get("close") or data.get("price") or 0.0)
            bid = float(data.get("bid")) if data.get("bid") is not None else None
            ask = float(data.get("ask")) if data.get("ask") is not None else None
            spread = (ask - bid) if (bid is not None and ask is not None) else None
            change_pct = float(data.get("percent_change") or 0.0)
            high_24h = float(data.get("high")) if data.get("high") is not None else None
            low_24h = float(data.get("low")) if data.get("low") is not None else None
            ts = data.get("datetime")
            iso_ts = self._normalize_timestamp(ts) if ts else datetime.now(timezone.utc).isoformat()

            return ForexQuote(
                symbol=norm_sym,
                price=price,
                bid=bid,
                ask=ask,
                spread=spread,
                change_pct_24h=change_pct,
                high_24h=high_24h,
                low_24h=low_24h,
                timestamp=iso_ts,
                provider=self.provider_name,
                asset_class=asset_class,
            )
        except Exception as e:
            logger.warning(f"Failed to fetch detailed quote for {norm_sym} ({td_symbol}) from Twelve Data: {e}. Trying /price endpoint.")
            # Fallback to simple /price endpoint
            p_data = self._execute_request("price", {"symbol": td_symbol})
            price = float(p_data.get("price", 0.0))
            return ForexQuote(
                symbol=norm_sym,
                price=price,
                timestamp=datetime.now(timezone.utc).isoformat(),
                provider=self.provider_name,
                asset_class=asset_class,
            )

    def get_historical_candles(
        self,
        symbol: str,
        timeframe: str,
        outputsize: int = 500,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> List[ForexCandle]:
        """
        Fetches historical OHLCV candles chronologically (earliest to latest).
        """
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        td_symbol = self._to_twelvedata_symbol(norm_sym)
        interval = TWELVE_DATA_INTERVAL_MAP.get(timeframe)
        if not interval:
            raise ValueError(f"Unsupported timeframe '{timeframe}'. Must be one of {list(TWELVE_DATA_INTERVAL_MAP.keys())}")

        params: Dict[str, Any] = {
            "symbol": td_symbol,
            "interval": interval,
            "outputsize": min(outputsize, 5000),
            "order": "ASC",  # Order chronologically (earliest to latest)
        }
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date

        data = self._execute_request("time_series", params)
        raw_values = data.get("values", [])

        candles: List[ForexCandle] = []
        for v in raw_values:
            try:
                c = ForexCandle(
                    symbol=norm_sym,
                    timeframe=timeframe,
                    timestamp=self._normalize_timestamp(v["datetime"]),
                    open=float(v["open"]),
                    high=float(v["high"]),
                    low=float(v["low"]),
                    close=float(v["close"]),
                    volume=float(v.get("volume", 0.0) or 0.0),
                    is_complete=True,
                    provider=self.provider_name,
                )
                if c.validate():
                    candles.append(c)
                else:
                    logger.warning(f"Discarding invalid candle for {norm_sym}: {v}")
            except (KeyError, ValueError) as err:
                logger.warning(f"Error parsing candle from Twelve Data: {err}")

        # Ensure sorted ascending by timestamp
        candles.sort(key=lambda x: x.timestamp)
        return candles

    def _normalize_timestamp(self, ts_str: str) -> str:
        """
        Converts Twelve Data datetime string (e.g. '2026-11-22 21:45:00' or '2026-11-22')
        to standard ISO 8601 UTC format.
        """
        ts_str = ts_str.strip()
        if "T" in ts_str and (ts_str.endswith("Z") or "+00:00" in ts_str):
            return ts_str

        # Check datetime formats
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(ts_str, fmt).replace(tzinfo=timezone.utc)
                return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                continue

        # Fallback to current UTC if unrecognizable
        return datetime.now(timezone.utc).isoformat()
