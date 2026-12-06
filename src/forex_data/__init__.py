"""
SignalFlow AI - Market Data Package (Metals, Forex, Top-20 US Equities)
"""

from src.forex_data.base import (
    BaseForexProvider,
    ForexCandle,
    ForexQuote,
    SUPPORTED_FOREX_PAIRS,
    PRECIOUS_METALS,
    FIXED_NON_STOCK_INSTRUMENTS,
    ALL_SUPPORTED_INSTRUMENTS,
    VALID_TIMEFRAMES,
    TIMEFRAME_MINUTES,
    get_all_supported_instruments,
    is_symbol_supported,
    normalize_forex_symbol,
    get_asset_class,
)
from src.forex_data.twelve_data import TwelveDataProvider, TwelveDataRateLimiter
from src.forex_data.yahoo_forex import YahooForexProvider
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.provider_factory import ForexDataManager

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
    "FIXED_NON_STOCK_INSTRUMENTS",
    "ALL_SUPPORTED_INSTRUMENTS",
    "VALID_TIMEFRAMES",
    "TIMEFRAME_MINUTES",
    "get_all_supported_instruments",
    "is_symbol_supported",
    "normalize_forex_symbol",
    "get_asset_class",
]
