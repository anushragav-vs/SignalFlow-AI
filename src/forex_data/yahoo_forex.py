"""
SignalFlow AI - Yahoo Finance Fallback Forex Provider
Provides zero-auth fallback market data using Yahoo Finance's global quote
and chart endpoints for Forex currency pairs and commodities (e.g. Gold).
"""

import time
import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import requests

from src.market_universe.registry import market_universe_registry
from src.forex_data.base import (
    BaseForexProvider,
    ForexCandle,
    ForexQuote,
    normalize_forex_symbol,
    get_asset_class,
)

logger = logging.getLogger(__name__)

YAHOO_SYMBOL_MAP = {
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "XAUUSD": "GC=F",
    "XAGUSD": "SI=F",
}

YAHOO_TIMEFRAME_MAP = {
    "5m": {"interval": "5m", "range": "60d"},
    "15m": {"interval": "15m", "range": "5d"},
    "1h": {"interval": "60m", "range": "1mo"},
    "4h": {"interval": "60m", "range": "3mo"},  # Resampled to 4h
    "1D": {"interval": "1d", "range": "1y"},
    "1W": {"interval": "1wk", "range": "2y"},
}


class YahooForexProvider(BaseForexProvider):
    """
    Zero-auth, highly resilient fallback market data provider for forex & commodities.
    """

    def __init__(self, timeout_sec: int = 12):
        self.timeout_sec = timeout_sec
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36 SignalFlowAI/2.0"
            )
        })

    @property
    def provider_name(self) -> str:
        return "yahoo"

    def is_available(self) -> bool:
        return True

    def _to_yahoo_ticker(self, symbol: str) -> str:
        norm = normalize_forex_symbol(symbol, strict=True)
        mapped = market_universe_registry.get_provider_symbol(norm, "yahoo")
        if mapped:
            return mapped
        if norm in YAHOO_SYMBOL_MAP:
            return YAHOO_SYMBOL_MAP[norm]
        # Equities use ticker directly without =X (e.g. AAPL, BRK-B)
        return norm

    def get_latest_quote(self, symbol: str) -> ForexQuote:
        """
        Fetches live price quote for the given symbol via Yahoo chart endpoint.
        """
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        ticker = self._to_yahoo_ticker(norm_sym)
        asset_class = get_asset_class(norm_sym)
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1m&range=1d"

        try:
            resp = self.session.get(url, timeout=self.timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            result = data.get("chart", {}).get("result", [])[0]
            meta = result.get("meta", {})

            price = float(meta.get("regularMarketPrice") or 0.0)
            prev_close = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price)
            change_pct = ((price - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0

            high_24h = float(meta.get("regularMarketDayHigh")) if meta.get("regularMarketDayHigh") is not None else None
            low_24h = float(meta.get("regularMarketDayLow")) if meta.get("regularMarketDayLow") is not None else None

            # Timestamp conversion
            regular_time = meta.get("regularMarketTime")
            if regular_time:
                ts = datetime.fromtimestamp(regular_time, tz=timezone.utc).isoformat()
            else:
                ts = datetime.now(timezone.utc).isoformat()

            return ForexQuote(
                symbol=norm_sym,
                price=price,
                change_pct_24h=round(change_pct, 4),
                high_24h=high_24h,
                low_24h=low_24h,
                timestamp=ts,
                provider=self.provider_name,
                asset_class=asset_class,
            )
        except Exception as e:
            logger.error(f"YahooFinance quote error for {norm_sym} ({ticker}): {e}")
            raise RuntimeError(f"Failed to fetch quote for {norm_sym} from Yahoo Finance: {e}")

    def get_historical_candles(
        self,
        symbol: str,
        timeframe: str,
        outputsize: int = 500,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        range_override: Optional[str] = None,
    ) -> List[ForexCandle]:
        """
        Fetches historical candles from Yahoo Finance chart API.
        """
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        ticker = self._to_yahoo_ticker(norm_sym)
        asset_class = get_asset_class(norm_sym)
        digits = 2 if asset_class in ("METAL", "EQUITY") else 5
        tf_cfg = YAHOO_TIMEFRAME_MAP.get(timeframe)
        if not tf_cfg:
            raise ValueError(f"Unsupported timeframe '{timeframe}'. Must be one of {list(YAHOO_TIMEFRAME_MAP.keys())}")

        req_range = range_override or tf_cfg["range"]
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval={tf_cfg['interval']}&range={req_range}"

        try:
            resp = self.session.get(url, timeout=self.timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            result = data.get("chart", {}).get("result", [])[0]
            timestamps = result.get("timestamp", [])
            indicators = result.get("indicators", {}).get("quote", [])[0]

            opens = indicators.get("open", [])
            highs = indicators.get("high", [])
            lows = indicators.get("low", [])
            closes = indicators.get("close", [])
            volumes = indicators.get("volume", [])

            candles: List[ForexCandle] = []
            for i, ts_val in enumerate(timestamps):
                o, h, l, c = opens[i], highs[i], lows[i], closes[i]
                if None in (o, h, l, c):
                    continue
                v = volumes[i] if volumes and i < len(volumes) and volumes[i] is not None else 0.0

                dt_str = datetime.fromtimestamp(ts_val, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                candle = ForexCandle(
                    symbol=norm_sym,
                    timeframe=timeframe if timeframe != "4h" else "1h",
                    timestamp=dt_str,
                    open=round(float(o), digits),
                    high=round(float(h), digits),
                    low=round(float(l), digits),
                    close=round(float(c), digits),
                    volume=float(v),
                    is_complete=True,
                    provider=self.provider_name,
                )
                if candle.validate():
                    candles.append(candle)

            # If 4h requested, resample 1h candles to 4h
            if timeframe == "4h":
                candles = self._resample_to_4h(norm_sym, candles)

            # Slicing to requested outputsize
            if len(candles) > outputsize:
                candles = candles[-outputsize:]

            candles.sort(key=lambda x: x.timestamp)
            return candles

        except Exception as e:
            logger.error(f"YahooFinance historical candles error for {norm_sym}: {e}")
            raise RuntimeError(f"Failed to fetch historical candles for {norm_sym} from Yahoo Finance: {e}")

    def _resample_to_4h(self, symbol: str, hourly_candles: List[ForexCandle]) -> List[ForexCandle]:
        """
        Resamples a list of 1-hour candles into 4-hour candles.
        """
        if not hourly_candles:
            return []

        resampled: List[ForexCandle] = []
        chunk: List[ForexCandle] = []

        for c in hourly_candles:
            chunk.append(c)
            if len(chunk) == 4:
                resampled.append(
                    ForexCandle(
                        symbol=symbol,
                        timeframe="4h",
                        timestamp=chunk[0].timestamp,
                        open=chunk[0].open,
                        high=max(item.high for item in chunk),
                        low=min(item.low for item in chunk),
                        close=chunk[-1].close,
                        volume=sum(item.volume for item in chunk),
                        is_complete=True,
                        provider=self.provider_name,
                    )
                )
                chunk = []

        # Remaining partial chunk
        if chunk:
            resampled.append(
                ForexCandle(
                    symbol=symbol,
                    timeframe="4h",
                    timestamp=chunk[0].timestamp,
                    open=chunk[0].open,
                    high=max(item.high for item in chunk),
                    low=min(item.low for item in chunk),
                    close=chunk[-1].close,
                    volume=sum(item.volume for item in chunk),
                    is_complete=False,
                    provider=self.provider_name,
                )
            )

        return resampled
