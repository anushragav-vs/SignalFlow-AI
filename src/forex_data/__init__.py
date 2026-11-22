"""
SignalFlow AI - Forex & Commodity Market Data Package
"""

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
from src.forex_data.twelve_data import TwelveDataProvider, TwelveDataRateLimiter
from src.forex_data.yahoo_forex import YahooForexProvider
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.provider_factory import ForexDataManager, INSTRUMENT_METADATA

__all__ = [
    "BaseForexProvider",
    "ForexCandle",
    "ForexQuote",
    "TwelveDataProvider",
    "TwelveDataRateLimiter",
    "YahooForexProvider",
    "ForexCandleStore",
    "ForexDataManager",
    "SUPPORTED_FOREX_PAIRS",
    "PRECIOUS_METALS",
    "ALL_SUPPORTED_INSTRUMENTS",
    "VALID_TIMEFRAMES",
    "TIMEFRAME_MINUTES",
    "INSTRUMENT_METADATA",
    "normalize_forex_symbol",
    "get_asset_class",
]
