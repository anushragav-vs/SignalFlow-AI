"""
SignalFlow AI - Market Data Layer Base Definitions
Provides standardized dataclasses, symbol normalization backed by the centralized
MarketUniverseRegistry (4 fixed non-stock + Top-20 US equities), interval definitions,
and abstract provider interface across Twelve Data and Yahoo Finance.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import logging

from src.market_universe.registry import (
    FIXED_INSTRUMENT_ORDER,
    LEGACY_REMOVED_SYMBOLS,
    market_universe_registry,
    normalize_equity_symbol,
)

logger = logging.getLogger(__name__)

# Fixed non-stock universe (single canonical source via MarketUniverseRegistry)
SUPPORTED_FOREX_PAIRS = ["EURUSD", "GBPUSD"]
PRECIOUS_METALS = ["XAUUSD", "XAGUSD"]
FIXED_NON_STOCK_INSTRUMENTS = list(FIXED_INSTRUMENT_ORDER)


def get_all_supported_instruments() -> List[str]:
    """Returns active symbols from the centralized MarketUniverseRegistry."""
    return market_universe_registry.get_all_supported_symbols()


# Dynamic module helper fallback list initialized to current active symbols
ALL_SUPPORTED_INSTRUMENTS = market_universe_registry.get_all_supported_symbols()

TIMEFRAME_MINUTES: Dict[str, int] = {
    "5m": 5,
    "15m": 15,
    "1h": 60,
    "4h": 240,
    "1D": 1440,
    "1W": 10080,
}

VALID_TIMEFRAMES = ["15m", "1h", "4h", "1D", "1W"]


@dataclass
class ForexCandle:
    """
    Standardized OHLCV candle record for Metal, Forex, and Equity pricing.
    All timestamps are strictly normalized to ISO 8601 UTC.
    """

    symbol: str
    timeframe: str
    timestamp: str  # e.g., '2026-11-22T21:45:00Z'
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    is_complete: bool = True
    provider: str = "unknown"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ForexCandle":
        return cls(
            symbol=data["symbol"],
            timeframe=data["timeframe"],
            timestamp=data["timestamp"],
            open=float(data["open"]),
            high=float(data["high"]),
            low=float(data["low"]),
            close=float(data["close"]),
            volume=float(data.get("volume", 0.0)),
            is_complete=bool(data.get("is_complete", True)),
            provider=data.get("provider", "unknown"),
        )

    def validate(self) -> bool:
        """Validates internal OHLC price consistency."""
        if self.open <= 0 or self.high <= 0 or self.low <= 0 or self.close <= 0:
            return False
        if self.high < self.low:
            return False
        if self.high < self.open or self.high < self.close:
            return False
        if self.low > self.open or self.low > self.close:
            return False
        return True


@dataclass
class ForexQuote:
    """Real-time quote snapshot across METAL, FOREX, and EQUITY asset classes."""

    symbol: str
    price: float
    bid: Optional[float] = None
    ask: Optional[float] = None
    spread: Optional[float] = None
    change_pct_24h: Optional[float] = None
    high_24h: Optional[float] = None
    low_24h: Optional[float] = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    provider: str = "unknown"
    asset_class: str = "FOREX"  # 'METAL', 'FOREX', or 'EQUITY'

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_forex_symbol(symbol: str, strict: bool = False) -> str:
    """
    Normalizes supported symbol aliases/variants into centralized canonical format
    ('XAUUSD', 'XAGUSD', 'EURUSD', 'GBPUSD', or US equity ticker like 'AAPL', 'BRK-B').
    If `strict=True`, raises ValueError when the symbol is not active in MarketUniverseRegistry.
    """
    if not symbol or not isinstance(symbol, str):
        if strict:
            raise ValueError("Instrument symbol must be a non-empty string.")
        return ""

    resolved = market_universe_registry.normalize_symbol(symbol)
    if resolved:
        return resolved

    if strict:
        raise ValueError(
            f"Unsupported instrument '{symbol}'. Active universe contains only "
            f"{market_universe_registry.get_all_supported_symbols()}."
        )

    # Read-only historical fallback for DB lookups/auditing of legacy symbols
    up = symbol.strip().upper()
    if up in LEGACY_REMOVED_SYMBOLS:
        return LEGACY_REMOVED_SYMBOLS[up]
    return normalize_equity_symbol(up)


def is_symbol_supported(symbol: str) -> bool:
    """Returns True strictly if symbol belongs to the active centralized universe."""
    return market_universe_registry.is_supported(symbol)


def get_asset_class(symbol: str) -> str:
    """
    Returns 'METAL', 'FOREX', or 'EQUITY' from centralized MarketUniverseRegistry.
    """
    ac = market_universe_registry.get_asset_class(symbol)
    if ac:
        return ac
    up = normalize_forex_symbol(symbol, strict=False)
    if up in ("XAUUSD", "XAGUSD"):
        return "METAL"
    if up in ("EURUSD", "GBPUSD"):
        return "FOREX"
    return "EQUITY"


class BaseForexProvider(ABC):
    """Abstract interface for all market data providers (Metals, Forex, Equities)."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        ...

    @abstractmethod
    def is_available(self) -> bool:
        ...

    @abstractmethod
    def get_latest_quote(self, symbol: str) -> ForexQuote:
        ...

    @abstractmethod
    def get_historical_candles(
        self,
        symbol: str,
        timeframe: str,
        outputsize: int = 500,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> List[ForexCandle]:
        ...
