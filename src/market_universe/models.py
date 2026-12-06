"""
SignalFlow AI - Centralized Market Universe Models
Defines canonical instrument metadata, asset classes (METAL, FOREX, EQUITY),
and refresh/ranking status structures shared across all modules.
"""

from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Any
from pydantic import BaseModel, Field

AssetClass = Literal["METAL", "FOREX", "EQUITY"]
RefreshStatusType = Literal["fresh", "cached", "stale", "failed", "uninitialized"]


class UniverseInstrument(BaseModel):
    """Canonical instrument definition in the centralized SignalFlow AI universe."""

    symbol: str = Field(..., description="Canonical internal symbol (e.g., XAUUSD, XAGUSD, EURUSD, GBPUSD, AAPL, BRK-A)")
    display_name: str = Field(..., description="Human-readable display name")
    asset_class: AssetClass = Field(..., description="Strictly one of METAL, FOREX, EQUITY")
    exchange: str = Field(default="FX", description="Primary listing exchange or venue (CMX, FX, NASDAQ, NYSE, AMEX)")
    exchange_symbol: Optional[str] = Field(
        default=None,
        description="Exchange trading symbol independent of data providers (e.g., BRK.A on NYSE, AAPL on NASDAQ)",
    )
    base_currency: Optional[str] = Field(default=None, description="Base currency code for FX/Metals")
    quote_currency: str = Field(default="USD", description="Quote currency code")
    company_name: Optional[str] = Field(default=None, description="Official company name for US equities")
    aliases: List[str] = Field(default_factory=list, description="Accepted symbol/alias forms")
    is_active: bool = Field(default=True)
    is_fixed: bool = Field(default=False, description="True for the 4 fixed non-stock instruments")
    provider_symbols: Dict[str, str] = Field(
        default_factory=dict,
        description="Explicit ticker mappings per data provider (canonical, exchange_symbol, twelvedata, yahoo, nasdaq)",
    )
    market_cap: Optional[float] = Field(default=None, description="Latest verified USD market cap for equities")
    market_cap_currency: str = Field(default="USD", description="Currency of reported market capitalization (USD)")
    market_cap_source: Optional[str] = Field(default=None, description="Authoritative provider that supplied market cap")
    rank: Optional[int] = Field(default=None, description="1-based market-cap rank for equities")
    sector: Optional[str] = Field(default=None)
    industry: Optional[str] = Field(default=None)
    pip_size: float = Field(default=0.01, description="Minimum quote increment (0.0001 FX, 0.01 metals/equities)")
    pip_decimal: int = Field(default=2, description="Standard display precision")
    trading_calendar: str = Field(default="24x5", description="Trading session schedule: 24x5 or US_EQUITY")
    last_verified_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def name(self) -> str:
        """Backward-compatible alias for display_name."""
        return self.display_name

    @property
    def category(self) -> str:
        """Backward-compatible lowercase category."""
        return self.asset_class.lower()

    @property
    def is_commodity(self) -> bool:
        """Backward-compatible helper matching METAL asset class."""
        return self.asset_class == "METAL"


class UniverseRefreshStatus(BaseModel):
    """Metadata describing the state and provenance of the dynamic equity ranking."""

    provider: str = Field(default="nasdaq")
    refresh_status: RefreshStatusType = Field(default="uninitialized")
    last_successful_update: Optional[str] = Field(default=None)
    last_attempt_at: Optional[str] = Field(default=None)
    cache_expires_at: Optional[str] = Field(default=None)
    is_stale: bool = Field(default=False)
    stock_count: int = Field(default=0)
    fixed_count: int = Field(default=4)
    total_count: int = Field(default=4)
    error_message: Optional[str] = Field(default=None)
    eligibility_rules: Dict[str, Any] = Field(default_factory=dict)
