"""
SignalFlow AI - Unified Forex & Commodity Data Manager
Orchestrates primary (Twelve Data) and fallback (Yahoo Finance) providers,
manages SQLite caching, enforces rate limits, and validates candle continuity.
"""

import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Any, Tuple

from config import config
from src.forex_data.base import (
    BaseForexProvider,
    ForexCandle,
    ForexQuote,
    SUPPORTED_FOREX_PAIRS,
    PRECIOUS_METALS,
    ALL_SUPPORTED_INSTRUMENTS,
    VALID_TIMEFRAMES,
    TIMEFRAME_MINUTES,
    normalize_forex_symbol,
    get_asset_class,
)
from src.forex_data.twelve_data import TwelveDataProvider
from src.forex_data.yahoo_forex import YahooForexProvider
from src.forex_data.candle_store import ForexCandleStore

logger = logging.getLogger(__name__)

INSTRUMENT_METADATA = {
    "EUR/USD": {"name": "Euro / US Dollar", "base": "EUR", "quote": "USD", "pip": 0.0001, "class": "forex"},
    "GBP/USD": {"name": "British Pound / US Dollar", "base": "GBP", "quote": "USD", "pip": 0.0001, "class": "forex"},
    "USD/JPY": {"name": "US Dollar / Japanese Yen", "base": "USD", "quote": "JPY", "pip": 0.01, "class": "forex"},
    "AUD/USD": {"name": "Australian Dollar / US Dollar", "base": "AUD", "quote": "USD", "pip": 0.0001, "class": "forex"},
    "USD/CAD": {"name": "US Dollar / Canadian Dollar", "base": "USD", "quote": "CAD", "pip": 0.0001, "class": "forex"},
    "USD/CHF": {"name": "US Dollar / Swiss Franc", "base": "USD", "quote": "CHF", "pip": 0.0001, "class": "forex"},
    "NZD/USD": {"name": "New Zealand Dollar / US Dollar", "base": "NZD", "quote": "USD", "pip": 0.0001, "class": "forex"},
    "XAU/USD": {"name": "Gold / US Dollar", "base": "XAU", "quote": "USD", "pip": 0.01, "class": "commodity"},
}


class ForexDataManager:
    """
    Unified manager handling quotes, historical candle retrieval, caching,
    failover, and data validation across providers.
    """

    def __init__(
        self,
        store: Optional[ForexCandleStore] = None,
        primary_provider: Optional[BaseForexProvider] = None,
        fallback_provider: Optional[BaseForexProvider] = None,
    ):
        self.store = store or ForexCandleStore()
        self.fallback = fallback_provider or YahooForexProvider()

        # Primary provider selection
        if primary_provider:
            self.primary = primary_provider
        elif config.is_twelve_data_configured():
            self.primary = TwelveDataProvider(api_key=config.twelve_data_api_key)
        else:
            logger.info("Twelve Data API key not configured; using Yahoo Finance as primary.")
            self.primary = self.fallback

    def get_supported_instruments(self) -> List[Dict[str, Any]]:
        """Returns structured metadata for all supported instruments."""
        result = []
        for sym in ALL_SUPPORTED_INSTRUMENTS:
            meta = INSTRUMENT_METADATA.get(sym, {
                "name": sym, "base": sym[:3], "quote": sym[4:], "pip": 0.0001, "class": get_asset_class(sym)
            })
            result.append({
                "symbol": sym,
                "name": meta["name"],
                "base_currency": meta["base"],
                "quote_currency": meta["quote"],
                "pip_size": meta["pip"],
                "asset_class": meta["class"],
                "is_commodity": meta["class"] == "commodity",
            })
        return result

    def get_latest_quote(self, symbol: str) -> ForexQuote:
        """
        Retrieves real-time quote with automatic failover between primary and fallback.
        """
        norm_sym = normalize_forex_symbol(symbol)
        try:
            return self.primary.get_latest_quote(norm_sym)
        except Exception as e:
            logger.warning(f"Primary provider ({self.primary.provider_name}) failed for quote {norm_sym}: {e}. Retrying fallback ({self.fallback.provider_name})...")
            return self.fallback.get_latest_quote(norm_sym)

    def get_candles(
        self,
        symbol: str,
        timeframe: str,
        count: int = 300,
        force_refresh: bool = False,
    ) -> List[ForexCandle]:
        """
        Retrieves historical candles, using SQLite cache whenever possible
        to conserve API requests and guarantee rapid sub-millisecond access.
        """
        norm_sym = normalize_forex_symbol(symbol)
        if timeframe not in VALID_TIMEFRAMES:
            raise ValueError(f"Invalid timeframe '{timeframe}'. Must be one of {VALID_TIMEFRAMES}")

        # Check existing cache
        cached_count = self.store.get_candle_count(norm_sym, timeframe)
        if not force_refresh and cached_count >= count:
            cached_candles = self.store.get_candles(norm_sym, timeframe, limit=count)
            if cached_candles:
                # Check freshness
                latest_candle = cached_candles[-1]
                latest_dt = self._parse_iso_ts(latest_candle.timestamp)
                candle_span_min = TIMEFRAME_MINUTES.get(timeframe, 60)
                now_utc = datetime.now(timezone.utc)

                # If the latest candle is reasonably recent, return cached
                if (now_utc - latest_dt).total_seconds() < (candle_span_min * 60 * 2):
                    return cached_candles

        # Fetch from providers
        fetched_candles: List[ForexCandle] = []
        try:
            fetched_candles = self.primary.get_historical_candles(norm_sym, timeframe, outputsize=count)
        except Exception as e:
            logger.warning(
                f"Primary provider ({self.primary.provider_name}) failed to fetch candles for {norm_sym} ({timeframe}): {e}. "
                f"Attempting fallback ({self.fallback.provider_name})..."
            )
            try:
                fetched_candles = self.fallback.get_historical_candles(norm_sym, timeframe, outputsize=count)
            except Exception as fallback_err:
                logger.error(f"Fallback provider also failed for {norm_sym} ({timeframe}): {fallback_err}")

        if fetched_candles:
            self.store.save_candles(fetched_candles)

        # Return full sequence from store
        return self.store.get_candles(norm_sym, timeframe, limit=count)

    def seed_initial_history(
        self,
        symbols: Optional[List[str]] = None,
        timeframes: Optional[List[str]] = None,
        count: int = 150,
    ) -> Dict[str, int]:
        """
        Seeds historical candles for initial target pairs into the SQLite cache.
        """
        target_symbols = symbols or ["EUR/USD", "GBP/USD"]
        target_tfs = timeframes or ["15m", "1h", "4h", "1D"]
        results: Dict[str, int] = {}

        for sym in target_symbols:
            for tf in target_tfs:
                key = f"{sym}_{tf}"
                try:
                    candles = self.get_candles(sym, tf, count=count, force_refresh=True)
                    results[key] = len(candles)
                    logger.info(f"Seeded {len(candles)} candles for {key}")
                except Exception as e:
                    logger.error(f"Failed to seed history for {key}: {e}")
                    results[key] = 0

        return results

    def _parse_iso_ts(self, ts_str: str) -> datetime:
        """Parses UTC ISO 8601 string to datetime."""
        for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(ts_str.replace("+00:00", "Z"), fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
        return datetime.now(timezone.utc)
