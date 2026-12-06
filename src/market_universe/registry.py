"""
SignalFlow AI - Centralized Market Universe Registry
Single source of truth for the active 24-instrument market universe:
  - Fixed non-stock instruments: XAUUSD, XAGUSD, EURUSD, GBPUSD
  - Dynamic top-20 eligible US mega-cap common stocks ranked by market capitalization
"""

import logging
import re
import threading
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple, Any

from src.market_universe.models import (
    AssetClass,
    UniverseInstrument,
    UniverseRefreshStatus,
)

logger = logging.getLogger(__name__)

FIXED_INSTRUMENT_ORDER: Tuple[str, ...] = ("XAUUSD", "XAGUSD", "EURUSD", "GBPUSD")


def _build_fixed_instruments() -> Dict[str, UniverseInstrument]:
    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "XAUUSD": UniverseInstrument(
            symbol="XAUUSD",
            display_name="Gold / US Dollar",
            asset_class="METAL",
            exchange="CMX",
            base_currency="XAU",
            quote_currency="USD",
            company_name=None,
            aliases=[
                "XAUUSD",
                "XAU/USD",
                "XAU-USD",
                "Gold Dollar",
                "Spot Gold",
                "Gold Spot",
                "GC=F",
                "GC",
                "XAU",
            ],
            is_active=True,
            is_fixed=True,
            provider_symbols={
                "canonical": "XAUUSD",
                "twelvedata": "XAU/USD",
                "yahoo": "GC=F",
            },
            pip_size=0.01,
            pip_decimal=2,
            trading_calendar="24x5",
            last_verified_at=now_iso,
        ),
        "XAGUSD": UniverseInstrument(
            symbol="XAGUSD",
            display_name="Silver / US Dollar",
            asset_class="METAL",
            exchange="CMX",
            base_currency="XAG",
            quote_currency="USD",
            company_name=None,
            aliases=[
                "XAGUSD",
                "XAG/USD",
                "XAG-USD",
                "Silver Dollar",
                "Spot Silver",
                "Silver Spot",
                "SI=F",
                "SI",
                "XAG",
            ],
            is_active=True,
            is_fixed=True,
            provider_symbols={
                "canonical": "XAGUSD",
                "twelvedata": "XAG/USD",
                "yahoo": "SI=F",
            },
            pip_size=0.01,
            pip_decimal=2,
            trading_calendar="24x5",
            last_verified_at=now_iso,
        ),
        "EURUSD": UniverseInstrument(
            symbol="EURUSD",
            display_name="Euro / US Dollar",
            asset_class="FOREX",
            exchange="FX",
            base_currency="EUR",
            quote_currency="USD",
            company_name=None,
            aliases=[
                "EURUSD",
                "EUR/USD",
                "EUR-USD",
                "Euro Dollar",
                "Euro versus US Dollar",
                "Fiber",
                "EURUSD=X",
            ],
            is_active=True,
            is_fixed=True,
            provider_symbols={
                "canonical": "EURUSD",
                "twelvedata": "EUR/USD",
                "yahoo": "EURUSD=X",
            },
            pip_size=0.0001,
            pip_decimal=4,
            trading_calendar="24x5",
            last_verified_at=now_iso,
        ),
        "GBPUSD": UniverseInstrument(
            symbol="GBPUSD",
            display_name="British Pound / US Dollar",
            asset_class="FOREX",
            exchange="FX",
            base_currency="GBP",
            quote_currency="USD",
            company_name=None,
            aliases=[
                "GBPUSD",
                "GBP/USD",
                "GBP-USD",
                "Cable",
                "Pound Dollar",
                "Sterling Dollar",
                "GBPUSD=X",
            ],
            is_active=True,
            is_fixed=True,
            provider_symbols={
                "canonical": "GBPUSD",
                "twelvedata": "GBP/USD",
                "yahoo": "GBPUSD=X",
            },
            pip_size=0.0001,
            pip_decimal=4,
            trading_calendar="24x5",
            last_verified_at=now_iso,
        ),
    }


FIXED_INSTRUMENTS: Dict[str, UniverseInstrument] = _build_fixed_instruments()

# Backward-compatible fixed aliases accepted in input/legacy DB rows and mapped to the 4 fixed canonical symbols
FIXED_SYNONYM_MAP: Dict[str, str] = {
    "xauusd": "XAUUSD",
    "xau/usd": "XAUUSD",
    "xau-usd": "XAUUSD",
    "xau_usd": "XAUUSD",
    "gc=f": "XAUUSD",
    "gc": "XAUUSD",
    "gold": "XAUUSD",
    "spot gold": "XAUUSD",
    "gold spot": "XAUUSD",
    "gold dollar": "XAUUSD",
    "xau": "XAUUSD",
    "xagusd": "XAGUSD",
    "xag/usd": "XAGUSD",
    "xag-usd": "XAGUSD",
    "xag_usd": "XAGUSD",
    "si=f": "XAGUSD",
    "si": "XAGUSD",
    "silver": "XAGUSD",
    "spot silver": "XAGUSD",
    "silver spot": "XAGUSD",
    "silver dollar": "XAGUSD",
    "xag": "XAGUSD",
    "eurusd": "EURUSD",
    "eur/usd": "EURUSD",
    "eur-usd": "EURUSD",
    "eur_usd": "EURUSD",
    "eurusd=x": "EURUSD",
    "euro dollar": "EURUSD",
    "euro versus us dollar": "EURUSD",
    "fiber": "EURUSD",
    "gbpusd": "GBPUSD",
    "gbp/usd": "GBPUSD",
    "gbp-usd": "GBPUSD",
    "gbp_usd": "GBPUSD",
    "gbpusd=x": "GBPUSD",
    "cable": "GBPUSD",
    "pound dollar": "GBPUSD",
    "sterling dollar": "GBPUSD",
}

# Known historical / deprecated symbols kept strictly read-only for historical DB classification
LEGACY_REMOVED_SYMBOLS: Dict[str, str] = {
    "USD/JPY": "USDJPY",
    "USDJPY": "USDJPY",
    "USDJPY=X": "USDJPY",
    "AUD/USD": "AUDUSD",
    "AUDUSD": "AUDUSD",
    "AUDUSD=X": "AUDUSD",
    "USD/CAD": "USDCAD",
    "USDCAD": "USDCAD",
    "USDCAD=X": "USDCAD",
    "USD/CHF": "USDCHF",
    "USDCHF": "USDCHF",
    "USDCHF=X": "USDCHF",
    "NZD/USD": "NZDUSD",
    "NZDUSD": "NZDUSD",
    "NZDUSD=X": "NZDUSD",
    "EUR/GBP": "EURGBP",
    "EURGBP": "EURGBP",
    "EURGBP=X": "EURGBP",
    "EUR/JPY": "EURJPY",
    "EURJPY": "EURJPY",
    "EURJPY=X": "EURJPY",
    "GBP/JPY": "GBPJPY",
    "GBPJPY": "GBPJPY",
    "GBPJPY=X": "GBPJPY",
    "AUD/JPY": "AUDJPY",
    "AUDJPY": "AUDJPY",
    "AUDJPY=X": "AUDJPY",
    "^IXIC": "^IXIC",
    "^GSPC": "^GSPC",
    "^DJI": "^DJI",
    "CL=F": "CL=F",
    "BZ=F": "BZ=F",
    "BTC-USD": "BTC-USD",
    "ETH-USD": "ETH-USD",
}


def normalize_equity_symbol(raw: str) -> str:
    """Normalizes US equity class delimiters (e.g. BRK/B or BRK.B -> BRK-B) into canonical ticker."""
    cleaned = raw.strip().upper().lstrip("$")
    if "/" in cleaned and len(cleaned) <= 7:
        # Handle Nasdaq class format like BRK/B -> BRK-B (avoid touching 6-char FX pairs checked elsewhere)
        parts = cleaned.split("/")
        if len(parts) == 2 and len(parts[1]) == 1 and len(parts[0]) <= 4:
            return f"{parts[0]}-{parts[1]}"
    if "." in cleaned:
        parts = cleaned.split(".")
        if len(parts) == 2 and len(parts[1]) == 1 and len(parts[0]) <= 4:
            return f"{parts[0]}-{parts[1]}"
    return cleaned


class MarketUniverseRegistry:
    """
    Thread-safe centralized registry holding the 4 fixed instruments and
    up to 20 dynamically ranked eligible US mega-cap equities.
    """

    def __init__(
        self,
        max_stocks: int = 20,
        fixed_instruments: Optional[Dict[str, UniverseInstrument]] = None,
    ):
        self._lock = threading.RLock()
        self.max_stocks = max_stocks
        self._fixed: Dict[str, UniverseInstrument] = dict(
            fixed_instruments or _build_fixed_instruments()
        )
        self._equities: Dict[str, UniverseInstrument] = {}
        self._alias_lookup: Dict[str, str] = {}
        self._subscribers: List[Callable[[], None]] = []
        self._refresh_status = UniverseRefreshStatus(
            provider="nasdaq",
            refresh_status="uninitialized",
            fixed_count=len(self._fixed),
            stock_count=0,
            total_count=len(self._fixed),
        )
        self._rebuild_lookup()

    def _rebuild_lookup(self) -> None:
        lookup: Dict[str, str] = dict(FIXED_SYNONYM_MAP)
        for sym, inst in self._fixed.items():
            lookup[sym.lower()] = sym
            lookup[inst.display_name.lower()] = sym
            for a in inst.aliases:
                lookup[a.lower()] = sym
            for psym in inst.provider_symbols.values():
                lookup[psym.lower()] = sym

        for sym, inst in self._equities.items():
            lookup[sym.lower()] = sym
            lookup[f"${sym.lower()}"] = sym
            lookup[sym.replace("-", ".").lower()] = sym
            lookup[sym.replace("-", "/").lower()] = sym
            if inst.company_name:
                lookup[inst.company_name.lower()] = sym
            lookup[inst.display_name.lower()] = sym
            for a in inst.aliases:
                lookup[a.lower()] = sym
            for psym in inst.provider_symbols.values():
                lookup[psym.lower()] = sym
        self._alias_lookup = lookup

    def subscribe(self, callback: Callable[[], None]) -> None:
        """Registers a listener invoked whenever dynamic equity membership updates."""
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def _notify_subscribers(self) -> None:
        with self._lock:
            callbacks = list(self._subscribers)
        for cb in callbacks:
            try:
                cb()
            except Exception as exc:
                logger.warning(f"Universe subscriber callback error: {exc}")

    def is_supported(self, symbol: Optional[str]) -> bool:
        """Returns True strictly if symbol resolves to an active instrument in the registry."""
        if not symbol or not isinstance(symbol, str):
            return False
        return self.normalize_symbol(symbol) is not None

    def normalize_symbol(self, symbol: Optional[str]) -> Optional[str]:
        """
        Resolves any supported canonical symbol, alias, or provider ticker into canonical
        format (e.g. 'EUR/USD' -> 'EURUSD', 'GC=F' -> 'XAUUSD', 'BRK.B' -> 'BRK-B').
        Returns None for unsupported or legacy-removed instruments.
        """
        if not symbol or not isinstance(symbol, str):
            return None
        cleaned = symbol.strip()
        if not cleaned:
            return None
        low = cleaned.lower()

        with self._lock:
            if low in self._alias_lookup:
                cand = self._alias_lookup[low]
                if cand in self._fixed or cand in self._equities:
                    return cand

            norm_eq = normalize_equity_symbol(cleaned)
            if norm_eq in self._equities or norm_eq in self._fixed:
                return norm_eq

            # Handle arbitrary slash/dash/yahoo variants of fixed symbols
            upper_compact = re.sub(r"[/_\-\s]", "", cleaned.upper()).replace("=X", "")
            if upper_compact in self._fixed:
                return upper_compact

        return None

    def is_legacy_symbol(self, symbol: Optional[str]) -> bool:
        """True if symbol belongs to historical legacy universe but is NOT currently active."""
        if not symbol or not isinstance(symbol, str):
            return False
        if self.is_supported(symbol):
            return False
        up = symbol.strip().upper()
        return up in LEGACY_REMOVED_SYMBOLS or bool(re.match(r"^[A-Z]{1,6}$", up))

    def classify_historical_symbol(self, symbol: str) -> Dict[str, Any]:
        """Returns status metadata for historical DB rows without authorizing active trading."""
        norm = self.normalize_symbol(symbol)
        if norm:
            inst = self.get_instrument(norm)
            return {
                "symbol": norm,
                "original_symbol": symbol,
                "is_active": True,
                "status": "active",
                "asset_class": inst.asset_class if inst else "FOREX",
            }
        up = (symbol or "").strip().upper()
        legacy_norm = LEGACY_REMOVED_SYMBOLS.get(up, up)
        return {
            "symbol": legacy_norm,
            "original_symbol": symbol,
            "is_active": False,
            "status": "legacy",
            "asset_class": "LEGACY",
        }

    def get_instrument(self, symbol: str) -> Optional[UniverseInstrument]:
        norm = self.normalize_symbol(symbol)
        if not norm:
            return None
        with self._lock:
            return self._fixed.get(norm) or self._equities.get(norm)

    def get_asset_class(self, symbol: str) -> Optional[AssetClass]:
        inst = self.get_instrument(symbol)
        if inst:
            return inst.asset_class
        return None

    def get_provider_symbol(self, symbol: str, provider: str = "canonical") -> Optional[str]:
        """Returns the exact ticker string expected by a given market data provider or exchange."""
        inst = self.get_instrument(symbol)
        if not inst:
            return None
        prov = (provider or "canonical").strip().lower()
        if prov in ("exchange", "exchange_symbol"):
            if inst.exchange_symbol:
                return inst.exchange_symbol
            if "exchange_symbol" in inst.provider_symbols:
                return inst.provider_symbols["exchange_symbol"]
            return inst.symbol.replace("-", ".") if inst.asset_class == "EQUITY" else inst.symbol
        if prov in inst.provider_symbols:
            return inst.provider_symbols[prov]
        if inst.asset_class == "EQUITY":
            if prov == "twelvedata":
                return inst.symbol.replace("-", ".")
            if prov == "nasdaq":
                return inst.symbol.replace("-", "/")
            return inst.symbol
        return inst.symbol

    def get_all_instruments(self, asset_class: Optional[AssetClass] = None) -> List[UniverseInstrument]:
        with self._lock:
            items: List[UniverseInstrument] = [self._fixed[k] for k in FIXED_INSTRUMENT_ORDER if k in self._fixed]
            items.extend(
                sorted(
                    self._equities.values(),
                    key=lambda x: (x.rank if x.rank is not None else 9999, -(x.market_cap or 0.0), x.symbol),
                )
            )
            if asset_class:
                return [item for item in items if item.asset_class == asset_class]
            return items

    def get_all_supported_symbols(self, asset_class: Optional[AssetClass] = None) -> List[str]:
        return [inst.symbol for inst in self.get_all_instruments(asset_class=asset_class)]

    def get_fixed_instruments(self) -> List[UniverseInstrument]:
        with self._lock:
            return [self._fixed[k] for k in FIXED_INSTRUMENT_ORDER if k in self._fixed]

    def get_equity_instruments(self) -> List[UniverseInstrument]:
        return self.get_all_instruments(asset_class="EQUITY")

    def get_instruments_for_currency(self, currency_code: str) -> List[UniverseInstrument]:
        curr = (currency_code or "").upper().strip()
        if not curr:
            return []
        return [
            inst
            for inst in self.get_all_instruments()
            if inst.base_currency == curr or inst.quote_currency == curr
        ]

    def update_dynamic_equities(
        self,
        equities: List[UniverseInstrument],
        status_update: Optional[UniverseRefreshStatus] = None,
    ) -> None:
        """
        Atomically replaces the dynamic equity slice while preserving the 4 fixed instruments.
        Enforces uniqueness, EQUITY asset_class, and max_stocks limit.
        """
        seen: set[str] = set()
        validated: Dict[str, UniverseInstrument] = {}
        for idx, eq in enumerate(equities):
            sym = normalize_equity_symbol(eq.symbol)
            if not sym or sym in self._fixed or sym in seen:
                continue
            seen.add(sym)
            ranked_eq = eq.model_copy(
                update={
                    "symbol": sym,
                    "asset_class": "EQUITY",
                    "is_fixed": False,
                    "is_active": True,
                    "rank": eq.rank if eq.rank is not None else (idx + 1),
                    "quote_currency": eq.quote_currency or "USD",
                    "pip_size": 0.01,
                    "pip_decimal": 2,
                    "trading_calendar": "US_EQUITY",
                    "provider_symbols": {
                        "canonical": sym,
                        "twelvedata": eq.provider_symbols.get("twelvedata", sym.replace("-", ".")),
                        "yahoo": eq.provider_symbols.get("yahoo", sym),
                        **{k: v for k, v in eq.provider_symbols.items() if k not in ("canonical", "twelvedata", "yahoo")},
                    },
                }
            )
            validated[sym] = ranked_eq
            if len(validated) >= self.max_stocks:
                break

        with self._lock:
            self._equities = validated
            if status_update is not None:
                self._refresh_status = status_update.model_copy(
                    update={
                        "fixed_count": len(self._fixed),
                        "stock_count": len(self._equities),
                        "total_count": len(self._fixed) + len(self._equities),
                    }
                )
            else:
                self._refresh_status = self._refresh_status.model_copy(
                    update={
                        "fixed_count": len(self._fixed),
                        "stock_count": len(self._equities),
                        "total_count": len(self._fixed) + len(self._equities),
                    }
                )
            self._rebuild_lookup()

        self._notify_subscribers()

    def set_refresh_status(self, status_update: UniverseRefreshStatus) -> None:
        with self._lock:
            self._refresh_status = status_update.model_copy(
                update={
                    "fixed_count": len(self._fixed),
                    "stock_count": len(self._equities),
                    "total_count": len(self._fixed) + len(self._equities),
                }
            )

    def get_refresh_status(self) -> UniverseRefreshStatus:
        with self._lock:
            return self._refresh_status

    def get_universe_snapshot(self) -> Dict[str, Any]:
        """Structured payload for GET /api/universe and UI consumption."""
        with self._lock:
            instruments = self.get_all_instruments()
            status = self._refresh_status
            fixed_list = [i.model_dump() for i in instruments if i.is_fixed]
            equity_list = [i.model_dump() for i in instruments if not i.is_fixed]
            return {
                "supported_instruments": [i.model_dump() for i in instruments],
                "fixed_instruments": fixed_list,
                "stock_ranking": equity_list,
                "asset_classes": ["METAL", "FOREX", "EQUITY"],
                "counts": {
                    "fixed": len(fixed_list),
                    "metals": sum(1 for i in fixed_list if i["asset_class"] == "METAL"),
                    "forex": sum(1 for i in fixed_list if i["asset_class"] == "FOREX"),
                    "equity": len(equity_list),
                    "total": len(instruments),
                },
                "data_source": status.provider,
                "last_successful_update": status.last_successful_update,
                "last_attempt_at": status.last_attempt_at,
                "cache_expires_at": status.cache_expires_at,
                "refresh_status": status.refresh_status,
                "is_stale": status.is_stale,
                "error_message": status.error_message,
                "eligibility_rules": status.eligibility_rules,
            }


# Global centralized singleton shared across backend services
market_universe_registry = MarketUniverseRegistry()
