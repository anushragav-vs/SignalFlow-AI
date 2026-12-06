"""
SignalFlow AI - Real-Time Market Ticker & Quote Service
Strict single-universe service bound exclusively to MarketUniverseRegistry
(XAUUSD, XAGUSD, EURUSD, GBPUSD + Dynamic Top-20 US Equities).
Never invents synthetic prices or admits unsupported symbols.
"""

import logging
import time
import urllib.parse
from typing import Any, Dict, List, Optional
import requests

from src.market_universe.registry import market_universe_registry

logger = logging.getLogger(__name__)


class MarketTickerService:
    """
    Fetches, caches, and normalizes live market quotes strictly for instruments
    present in the centralized MarketUniverseRegistry.
    """

    def __init__(self, cache_ttl_sec: int = 30, candle_store: Any = None):
        self.cache_ttl_sec = cache_ttl_sec
        self.candle_store = candle_store
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._cache_time: Dict[str, float] = {}
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 SignalFlowAI/2.0"
            )
        }

    def resolve_symbol(self, query: str) -> str:
        """Resolves a query/alias strictly against active MarketUniverseRegistry instruments."""
        if not query or not isinstance(query, str):
            raise ValueError("Instrument symbol must be provided.")
        norm = market_universe_registry.normalize_symbol(query)
        if not norm:
            raise ValueError(
                f"Unsupported instrument '{query}'. Only active instruments in the 24-asset universe are permitted."
            )
        return norm

    def fetch_live_quote(self, symbol: str) -> Dict[str, Any]:
        """Fetches real market quote for an active supported instrument without fabricating fallback values."""
        norm_sym = self.resolve_symbol(symbol)
        inst = market_universe_registry.get_instrument(norm_sym)
        if not inst:
            raise ValueError(f"Unsupported instrument '{symbol}'.")

        now = time.time()
        if norm_sym in self._cache and (now - self._cache_time.get(norm_sym, 0)) < self.cache_ttl_sec:
            return self._cache[norm_sym]

        yahoo_sym = market_universe_registry.get_provider_symbol(norm_sym, "yahoo") or norm_sym
        digits = inst.pip_decimal

        try:
            safe_sym = urllib.parse.quote(yahoo_sym, safe="")
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{safe_sym}?interval=1d&range=5d"
            resp = requests.get(url, headers=self.headers, timeout=4)
            if resp.status_code == 200:
                data = resp.json()
                res = data.get("chart", {}).get("result", [])
                if res:
                    meta = res[0].get("meta", {})
                    indicators = res[0].get("indicators", {}).get("quote", [{}])[0]
                    raw_closes = indicators.get("close", [])
                    clean_closes = [round(float(c), digits) for c in raw_closes if c is not None and float(c) > 0]

                    raw_price = meta.get("regularMarketPrice")
                    price = float(raw_price) if (raw_price is not None and float(raw_price) > 0) else (clean_closes[-1] if clean_closes else None)

                    prev_raw = meta.get("chartPreviousClose") or meta.get("previousClose")
                    prev = (
                        float(prev_raw)
                        if (prev_raw is not None and float(prev_raw) > 0)
                        else (clean_closes[-2] if len(clean_closes) >= 2 else price)
                    )

                    if price is not None:
                        chg_pct = round(((price - prev) / prev * 100.0), 2) if (prev and prev > 0) else None
                        chg_abs = round(price - prev, digits) if (prev and prev > 0) else None
                        day_high = meta.get("regularMarketDayHigh")
                        day_low = meta.get("regularMarketDayLow")
                        year_high = meta.get("fiftyTwoWeekHigh")
                        year_low = meta.get("fiftyTwoWeekLow")
                        volume = meta.get("regularMarketVolume")

                        quote_data = {
                            "symbol": norm_sym,
                            "display_symbol": norm_sym,
                            "label": norm_sym,
                            "category": inst.asset_class,
                            "asset_class": inst.asset_class,
                            "name": inst.display_name,
                            "company_name": inst.company_name,
                            "market_cap": inst.market_cap,
                            "rank": inst.rank,
                            "price": round(float(price), digits),
                            "prev_close": round(float(prev), digits) if prev is not None else None,
                            "change_abs": chg_abs,
                            "change_pct": chg_pct,
                            "is_positive": (chg_pct >= 0) if chg_pct is not None else True,
                            "day_high": round(float(day_high), digits) if day_high is not None else None,
                            "day_low": round(float(day_low), digits) if day_low is not None else None,
                            "year_high": round(float(year_high), digits) if year_high is not None else None,
                            "year_low": round(float(year_low), digits) if year_low is not None else None,
                            "volume": volume,
                            "currency": meta.get("currency", inst.quote_currency),
                            "exchange": meta.get("exchangeName", inst.exchange),
                            "sparkline": clean_closes[-5:] if clean_closes else [],
                            "updated_at": time.strftime("%H:%M:%S UTC", time.gmtime()),
                            "is_live": True,
                            "data_status": "live",
                        }
                        self._cache[norm_sym] = quote_data
                        self._cache_time[norm_sym] = now
                        return quote_data
        except Exception as e:
            logger.debug(f"Failed to fetch live quote for {norm_sym} ({yahoo_sym}): {e}")

        # Honest unavailable state (or local candle close if candle_store was provided) — never fabricate fake prices
        cached_price: Optional[float] = None
        cached_prev: Optional[float] = None
        spark: List[float] = []
        updated = "Unavailable"
        if self.candle_store is not None:
            candles = self.candle_store.get_candles(norm_sym, "1D", limit=5) or self.candle_store.get_candles(norm_sym, "15m", limit=5)
            if candles:
                cached_price = round(candles[-1].close, digits)
                cached_prev = round(candles[-2].close, digits) if len(candles) >= 2 else cached_price
                spark = [round(c.close, digits) for c in candles[-5:]]
                updated = candles[-1].timestamp

        chg_pct = (
            round(((cached_price - cached_prev) / cached_prev * 100.0), 2)
            if (cached_price is not None and cached_prev and cached_prev > 0)
            else None
        )
        chg_abs = (
            round(cached_price - cached_prev, digits)
            if (cached_price is not None and cached_prev is not None)
            else None
        )

        return {
            "symbol": norm_sym,
            "display_symbol": norm_sym,
            "label": norm_sym,
            "category": inst.asset_class,
            "asset_class": inst.asset_class,
            "name": inst.display_name,
            "company_name": inst.company_name,
            "market_cap": inst.market_cap,
            "rank": inst.rank,
            "price": cached_price,
            "prev_close": cached_prev,
            "change_abs": chg_abs,
            "change_pct": chg_pct,
            "is_positive": (chg_pct >= 0) if chg_pct is not None else True,
            "day_high": None,
            "day_low": None,
            "year_high": None,
            "year_low": None,
            "volume": None,
            "currency": inst.quote_currency,
            "exchange": inst.exchange,
            "sparkline": spark,
            "updated_at": updated,
            "is_live": False,
            "data_status": "cached" if cached_price is not None else "unavailable",
        }

    def get_top_market_tickers(self, limit: int = 12) -> List[Dict[str, Any]]:
        """
        Returns ribbon quotes exclusively from the active centralized MarketUniverseRegistry
        (4 fixed instruments first, followed by top-ranked US equities).
        """
        instruments = market_universe_registry.get_all_instruments()[:max(4, limit)]
        results = []
        for inst in instruments:
            q = self.fetch_live_quote(inst.symbol)
            results.append(q)
        return results
