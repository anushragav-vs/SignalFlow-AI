"""
SignalFlow AI - Ticker Detection Registry Bridge
Delegates directly to the centralized MarketUniverseRegistry so Smart Ticker Detection
always uses the single active 24-instrument universe (XAUUSD, XAGUSD, EURUSD, GBPUSD + Top 20 US Stocks).
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from src.market_universe.models import UniverseInstrument
from src.market_universe.registry import (
    FIXED_INSTRUMENTS,
    MarketUniverseRegistry,
    market_universe_registry,
)


@dataclass(frozen=True)
class InstrumentDefinition:
    """Backward-compatible projection of UniverseInstrument for legacy callers/tests."""

    symbol: str
    base_currency: str
    quote_currency: str
    name: str
    category: str
    pip_decimal: int = 2
    is_active: bool = True
    aliases: List[str] = field(default_factory=list)
    asset_class: str = "FOREX"
    exchange: str = "FX"
    company_name: Optional[str] = None
    market_cap: Optional[float] = None
    rank: Optional[int] = None

    @classmethod
    def from_universe(cls, inst: UniverseInstrument) -> "InstrumentDefinition":
        cat = "commodity" if inst.asset_class == "METAL" else inst.asset_class.lower()
        return cls(
            symbol=inst.symbol,
            base_currency=inst.base_currency or "",
            quote_currency=inst.quote_currency,
            name=inst.display_name,
            category=cat,
            pip_decimal=inst.pip_decimal,
            is_active=inst.is_active,
            aliases=list(inst.aliases),
            asset_class=inst.asset_class,
            exchange=inst.exchange,
            company_name=inst.company_name,
            market_cap=inst.market_cap,
            rank=inst.rank,
        )


DEFAULT_SUPPORTED_INSTRUMENTS: Dict[str, InstrumentDefinition] = {
    sym: InstrumentDefinition.from_universe(inst) for sym, inst in FIXED_INSTRUMENTS.items()
}


class InstrumentRegistry:
    """
    Compatibility facade over the centralized MarketUniverseRegistry.
    When constructed without arguments, wraps the global market_universe_registry singleton;
    when supplied an explicit instrument dict, initializes an isolated MarketUniverseRegistry
    while still keeping dynamic registration isolated for unit tests.
    """

    def __init__(
        self,
        instruments: Optional[Dict[str, InstrumentDefinition]] = None,
        universe_registry: Optional[MarketUniverseRegistry] = None,
    ):
        if universe_registry is not None:
            self._universe = universe_registry
        elif instruments is None:
            self._universe = market_universe_registry
        else:
            converted = {
                sym: UniverseInstrument(
                    symbol=d.symbol,
                    display_name=d.name,
                    asset_class=(
                        "METAL"
                        if d.category == "commodity" or d.asset_class == "METAL"
                        else ("EQUITY" if d.category == "equity" or d.asset_class == "EQUITY" else "FOREX")
                    ),
                    exchange=d.exchange,
                    base_currency=d.base_currency or None,
                    quote_currency=d.quote_currency or "USD",
                    company_name=d.company_name,
                    aliases=list(d.aliases),
                    is_active=d.is_active,
                    is_fixed=d.asset_class != "EQUITY",
                    pip_decimal=d.pip_decimal,
                    pip_size=0.0001 if d.pip_decimal == 4 else 0.01,
                    market_cap=d.market_cap,
                    rank=d.rank,
                )
                for sym, d in instruments.items()
            }
            self._universe = MarketUniverseRegistry(fixed_instruments=converted)

    @property
    def universe(self) -> MarketUniverseRegistry:
        return self._universe

    def is_supported(self, symbol: str) -> bool:
        return self._universe.is_supported(symbol)

    def normalize_symbol(self, symbol: str) -> Optional[str]:
        return self._universe.normalize_symbol(symbol)

    def get_instrument(self, symbol: str) -> Optional[InstrumentDefinition]:
        u_inst = self._universe.get_instrument(symbol)
        return InstrumentDefinition.from_universe(u_inst) if u_inst else None

    def get_all_supported_symbols(self) -> List[str]:
        return self._universe.get_all_supported_symbols()

    def get_instruments_for_currency(self, currency_code: str) -> List[InstrumentDefinition]:
        return [
            InstrumentDefinition.from_universe(u)
            for u in self._universe.get_instruments_for_currency(currency_code)
        ]

    def update_dynamic_equities(self, equities: List[UniverseInstrument]) -> None:
        self._universe.update_dynamic_equities(equities)


instrument_registry = InstrumentRegistry(universe_registry=market_universe_registry)
