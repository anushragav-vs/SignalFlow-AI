"""
SignalFlow AI - Unified Market Data Manager
Orchestrates primary (Twelve Data) and fallback (Yahoo Finance) providers across the
centralized 24-instrument universe (XAUUSD, XAGUSD, EURUSD, GBPUSD + Top-20 US Equities),
manages SQLite caching, enforces rate limits, and rejects unsupported symbols.
"""

import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any

from config import config
from src.market_universe.registry import market_universe_registry
from src.forex_data.base import (
    BaseForexProvider,
    ForexCandle,
    ForexQuote,
    VALID_TIMEFRAMES,
    TIMEFRAME_MINUTES,
    normalize_forex_symbol,
)
from src.forex_data.twelve_data import TwelveDataProvider
from src.forex_data.yahoo_forex import YahooForexProvider
from src.forex_data.candle_store import ForexCandleStore

logger = logging.getLogger(__name__)


class ForexDataManager:
    """
    Unified manager handling quotes, historical candle retrieval, caching,
    failover, and validation across Metals, Forex, and US Mega-Cap Equities.
    """

    def __init__(
        self,
        store: Optional[ForexCandleStore] = None,
        primary_provider: Optional[BaseForexProvider] = None,
        fallback_provider: Optional[BaseForexProvider] = None,
    ):
        self.store = store or ForexCandleStore()
        self.fallback = fallback_provider or YahooForexProvider()

        if primary_provider:
            self.primary = primary_provider
        elif config.is_twelve_data_configured():
            self.primary = TwelveDataProvider(api_key=config.twelve_data_api_key)
        else:
            logger.info("Twelve Data API key not configured; using Yahoo Finance as primary.")
            self.primary = self.fallback

    def get_supported_instruments(self) -> List[Dict[str, Any]]:
        """Returns structured metadata for all active instruments in MarketUniverseRegistry."""
        result = []
        for inst in market_universe_registry.get_all_instruments():
            result.append({
                "symbol": inst.symbol,
                "display_name": inst.display_name,
                "name": inst.display_name,
                "base_currency": inst.base_currency,
                "quote_currency": inst.quote_currency,
                "exchange": inst.exchange,
                "company_name": inst.company_name,
                "market_cap": inst.market_cap,
                "rank": inst.rank,
                "pip_size": inst.pip_size,
                "pip_decimal": inst.pip_decimal,
                "asset_class": inst.asset_class,
                "is_fixed": inst.is_fixed,
                "is_commodity": inst.asset_class == "METAL",
                "is_equity": inst.asset_class == "EQUITY",
                "trading_calendar": inst.trading_calendar,
                "provider_symbols": inst.provider_symbols,
            })
        return result

    def get_latest_quote(self, symbol: str) -> ForexQuote:
        """Retrieves real-time quote strictly for a supported instrument with provider failover."""
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        try:
            return self.primary.get_latest_quote(norm_sym)
        except Exception as e:
            logger.warning(
                f"Primary provider ({self.primary.provider_name}) failed for quote {norm_sym}: {e}. "
                f"Retrying fallback ({self.fallback.provider_name})..."
            )
            return self.fallback.get_latest_quote(norm_sym)

    def get_candles(
        self,
        symbol: str,
        timeframe: str,
        count: int = 300,
        force_refresh: bool = False,
    ) -> List[ForexCandle]:
        """Retrieves historical candles strictly for a supported instrument using SQLite cache + failover."""
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        if timeframe not in VALID_TIMEFRAMES:
            raise ValueError(f"Invalid timeframe '{timeframe}'. Must be one of {VALID_TIMEFRAMES}")

        cached_count = self.store.get_candle_count(norm_sym, timeframe)
        if not force_refresh and cached_count >= count:
            cached_candles = self.store.get_candles(norm_sym, timeframe, limit=count)
            if cached_candles:
                latest_candle = cached_candles[-1]
                latest_dt = self._parse_iso_ts(latest_candle.timestamp)
                candle_span_min = TIMEFRAME_MINUTES.get(timeframe, 60)
                now_utc = datetime.now(timezone.utc)
                if (now_utc - latest_dt).total_seconds() < (candle_span_min * 60 * 2):
                    return cached_candles

        fetched_candles: List[ForexCandle] = []
        try:
            fetched_candles = self.primary.get_historical_candles(norm_sym, timeframe, outputsize=count)
        except Exception as e:
            logger.warning(
                f"Primary provider ({self.primary.provider_name}) failed for {norm_sym} ({timeframe}): {e}. "
                f"Attempting fallback ({self.fallback.provider_name})..."
            )
            try:
                fetched_candles = self.fallback.get_historical_candles(norm_sym, timeframe, outputsize=count)
            except Exception as fallback_err:
                logger.error(f"Fallback provider also failed for {norm_sym} ({timeframe}): {fallback_err}")

        if fetched_candles:
            self.store.save_candles(fetched_candles)

        return self.store.get_candles(norm_sym, timeframe, limit=count)

    @staticmethod
    def _parse_iso_ts(ts_str: str) -> datetime:
        try:
            clean = ts_str.strip().replace(" ", "T")
            if clean.endswith("Z"):
                return datetime.fromisoformat(clean.replace("Z", "+00:00"))
            dt = datetime.fromisoformat(clean)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return datetime.min.replace(tzinfo=timezone.utc)

    def seed_initial_history(
        self,
        symbols: Optional[List[str]] = None,
        timeframes: Optional[List[str]] = None,
        count: int = 150,
    ) -> Dict[str, int]:
        """Seeds historical candles for fixed or specified supported symbols into SQLite cache."""
        target_symbols = symbols or market_universe_registry.get_all_supported_symbols()
        target_tfs = timeframes or ["15m", "1h", "4h", "1D"]
        results: Dict[str, int] = {}

        for sym in target_symbols:
            for tf in target_tfs:
                key = f"{sym}_{tf}"
                try:
                    candles = self.get_candles(sym, tf, count=count, force_refresh=True)
                    results[key] = len(candles)
                except Exception as e:
                    logger.error(f"Failed to seed history for {key}: {e}")
                    results[key] = 0

        return results


INSTRUMENT_METADATA = {
    sym: {
        "name": inst.display_name,
        "base": inst.base_currency or "",
        "quote": inst.quote_currency,
        "pip": inst.pip_size,
        "class": inst.asset_class,
    }
    for sym, inst in market_universe_registry._fixed.items()
}
