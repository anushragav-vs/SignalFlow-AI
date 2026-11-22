"""
SignalFlow AI - Forex & Commodity Market Data Layer Base Definitions
Provides standardized dataclasses, symbol mappings, interval definitions,
and abstract provider interface across Twelve Data, Yahoo Finance, and future brokers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import logging

logger = logging.getLogger(__name__)

# Standard institutional symbols
SUPPORTED_FOREX_PAIRS = [
    "EUR/USD",
    "GBP/USD",
    "USD/JPY",
    "AUD/USD",
    "USD/CAD",
    "USD/CHF",
    "NZD/USD",
]

PRECIOUS_METALS = [
    "XAU/USD",  # Gold / US Dollar (Commodity distinction)
]

ALL_SUPPORTED_INSTRUMENTS = SUPPORTED_FOREX_PAIRS + PRECIOUS_METALS

TIMEFRAME_MINUTES: Dict[str, int] = {
    "15m": 15,
    "1h": 60,
    "4h": 240,
    "1D": 1440,
    "1W": 10080,
}

VALID_TIMEFRAMES = list(TIMEFRAME_MINUTES.keys())


@dataclass
class ForexCandle:
    """
    Standardized OHLCV candle record for Forex and Commodity pricing.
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
        """
        Validates internal price consistency.
        Rules:
        - All prices must be > 0
        - High must be >= Low
        - High must be >= Open and High >= Close
        - Low must be <= Open and Low <= Close
        """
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
    """
    Real-time quote snapshot with bid/ask/spread and asset classification.
    """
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
    asset_class: str = "forex"  # 'forex' or 'commodity'

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_forex_symbol(symbol: str) -> str:
    """
    Normalizes any variant (e.g. 'EURUSD', 'eur/usd', 'EURUSD=X', 'GC=F')
    to standard institutional format ('EUR/USD', 'XAU/USD').
    """
    if not symbol:
        return ""
    s = symbol.strip().upper().replace("=X", "").replace("-USD", "/USD")

    # Map commodities
    if s in ["GC=F", "GC", "GOLD", "XAUUSD", "XAU"]:
        return "XAU/USD"

    # Map standard FX pairs
    clean = s.replace("/", "").replace("_", "")
    if len(clean) == 6:
        return f"{clean[:3]}/{clean[3:]}"

    if "/" in s:
        parts = s.split("/")
        if len(parts) == 2 and len(parts[0]) == 3 and len(parts[1]) == 3:
            return f"{parts[0]}/{parts[1]}"

    return s


def get_asset_class(symbol: str) -> str:
    """
    Returns 'commodity' for gold (XAU/USD) or 'forex' for currency pairs.
    """
    norm = normalize_forex_symbol(symbol)
    if norm in PRECIOUS_METALS:
        return "commodity"
    return "forex"


class BaseForexProvider(ABC):
    """
    Abstract interface for all forex and commodity market data providers.
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Name of the provider, e.g. 'twelvedata', 'yahoo', 'oanda'."""
        pass

    @abstractmethod
    def get_latest_quote(self, symbol: str) -> ForexQuote:
        """
        Fetches the latest live quote for the given symbol.
        """
        pass

    @abstractmethod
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
        pass
