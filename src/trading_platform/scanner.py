"""
SignalFlow AI - Quantitative Market Scanner
Screens the standardized 24-instrument MarketUniverseRegistry for causal technical
conditions (EMA/SMA crossovers, RSI extremes, MACD crosses, ATR expansion, breakouts,
S/R proximity, momentum, and volume spikes where reliable volume exists).
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional
import numpy as np

from src.forex_data.candle_store import ForexCandleStore
from src.market_regime.service import MarketRegimeService
from src.market_universe.registry import MarketUniverseRegistry
from src.trading_platform.indicators import compute_indicator_series, sanitize_chart_candles
from src.trading_platform.models import ScannerConfigRequest, ScannerMatchRow


_LABELS = {
    "ema_cross_bullish": "EMA 9/21 Bullish Cross",
    "ema_cross_bearish": "EMA 9/21 Bearish Cross",
    "sma_cross_bullish": "SMA 9/21 Bullish Cross",
    "sma_cross_bearish": "SMA 9/21 Bearish Cross",
    "rsi_oversold": "RSI Oversold",
    "rsi_overbought": "RSI Overbought",
    "macd_cross_bullish": "MACD Bullish Cross",
    "macd_cross_bearish": "MACD Bearish Cross",
    "atr_expansion": "ATR Volatility Expansion",
    "breakout_high": "20-Bar High Breakout",
    "breakout_low": "20-Bar Low Breakdown",
    "sr_proximity": "Support / Resistance Proximity",
    "momentum_bullish": "Positive 5-Bar Momentum",
    "momentum_bearish": "Negative 5-Bar Momentum",
    "volume_spike": "Volume Spike",
}


class QuantitativeMarketScanner:
    def __init__(
        self,
        candle_store: ForexCandleStore,
        registry: MarketUniverseRegistry,
        regime_service: Optional[MarketRegimeService] = None,
    ):
        self.candle_store = candle_store
        self.registry = registry
        self.regime_service = regime_service

    def scan(self, req: ScannerConfigRequest) -> Dict[str, object]:
        active = self.registry.get_all_supported_symbols()
        target_symbols = [
            s.upper() for s in (req.symbols or active) if self.registry.is_supported(s.upper())
        ]
        if not target_symbols:
            target_symbols = active

        results: List[ScannerMatchRow] = []
        skipped: List[Dict[str, str]] = []

        for sym in target_symbols:
            inst = self.registry.get_instrument(sym)
            display_name = inst.display_name if inst else sym
            asset_class = inst.asset_class if inst else "FOREX"

            raw = self.candle_store.get_candles(sym, req.timeframe, limit=300)
            clean, meta = sanitize_chart_candles(raw, timeframe=req.timeframe)
            if len(clean) < 36:
                skipped.append({"symbol": sym, "reason": f"Only {len(clean)} clean {req.timeframe} bar(s) cached."})
                continue

            series = compute_indicator_series(clean, has_reliable_volume=meta["has_reliable_volume"])
            i = len(clean) - 1
            p = i - 1
            close_now = float(clean[i].close)
            close_prev = float(clean[p].close)
            ts_now = clean[i].timestamp

            # Optional causal current regime lookup from existing MarketRegimeService
            regime_label: Optional[str] = None
            if self.regime_service is not None:
                try:
                    snap = self.regime_service.get_current_regime(sym, req.timeframe)
                    regime_label = snap.get("current_regime") if isinstance(snap, dict) else getattr(snap, "current_regime", None)
                except Exception:
                    regime_label = None

            ind_vals = {
                "close": round(close_now, 6),
                "ema_fast": series["ema_fast"][i],
                "ema_slow": series["ema_slow"][i],
                "rsi_14": series["rsi_14"][i],
                "macd": series["macd"][i],
                "macd_signal": series["macd_signal"][i],
                "atr_14": series["atr_14"][i],
                "atr_pct": series["atr_pct"][i],
                "prior_high": series["prior_high"][i],
                "prior_low": series["prior_low"][i],
            }

            # Evaluate each requested condition
            def _emit(cond_key: str, direction: str, score: float) -> None:
                results.append(
                    ScannerMatchRow(
                        symbol=sym,
                        display_name=display_name,
                        asset_class=asset_class,
                        timeframe=req.timeframe,
                        current_price=round(close_now, 6),
                        signal_direction=direction,  # type: ignore[arg-type]
                        trigger_condition=cond_key,
                        condition_label=_LABELS.get(cond_key, cond_key),
                        indicator_values=ind_vals,
                        regime=regime_label,
                        signal_timestamp=ts_now,
                        data_freshness="cached",
                        score=round(score, 1),
                    )
                )

            ef, es = series["ema_fast"][i], series["ema_slow"][i]
            pef, pes = series["ema_fast"][p], series["ema_slow"][p]
            if ef is not None and es is not None and pef is not None and pes is not None:
                if "ema_cross_bullish" in req.conditions and pef <= pes and ef > es:
                    _emit("ema_cross_bullish", "BULLISH", 78.0)
                if "ema_cross_bearish" in req.conditions and pef >= pes and ef < es:
                    _emit("ema_cross_bearish", "BEARISH", 78.0)

            sf, ss = series["sma_fast"][i], series["sma_slow"][i]
            psf, pss = series["sma_fast"][p], series["sma_slow"][p]
            if sf is not None and ss is not None and psf is not None and pss is not None:
                if "sma_cross_bullish" in req.conditions and psf <= pss and sf > ss:
                    _emit("sma_cross_bullish", "BULLISH", 72.0)
                if "sma_cross_bearish" in req.conditions and psf >= pss and sf < ss:
                    _emit("sma_cross_bearish", "BEARISH", 72.0)

            rsi = series["rsi_14"][i]
            if rsi is not None:
                if "rsi_oversold" in req.conditions and rsi <= req.rsi_oversold_level:
                    _emit("rsi_oversold", "BULLISH", min(95.0, 65.0 + (req.rsi_oversold_level - rsi)))
                if "rsi_overbought" in req.conditions and rsi >= req.rsi_overbought_level:
                    _emit("rsi_overbought", "BEARISH", min(95.0, 65.0 + (rsi - req.rsi_overbought_level)))

            mc, ms = series["macd"][i], series["macd_signal"][i]
            pmc, pms = series["macd"][p], series["macd_signal"][p]
            if mc is not None and ms is not None and pmc is not None and pms is not None:
                if "macd_cross_bullish" in req.conditions and pmc <= pms and mc > ms:
                    _emit("macd_cross_bullish", "BULLISH", 75.0)
                if "macd_cross_bearish" in req.conditions and pmc >= pms and mc < ms:
                    _emit("macd_cross_bearish", "BEARISH", 75.0)

            atrs = [x for x in series["atr_14"][max(0, i - 20) : i] if x is not None]
            if "atr_expansion" in req.conditions and series["atr_14"][i] is not None and len(atrs) >= 5:
                med_atr = float(np.median(atrs))
                if med_atr > 0 and float(series["atr_14"][i]) >= med_atr * req.atr_expansion_mult:  # type: ignore[arg-type]
                    ratio = float(series["atr_14"][i]) / med_atr  # type: ignore[arg-type]
                    _emit("atr_expansion", "NEUTRAL", min(90.0, 50.0 + ratio * 15.0))

            ph, pl = series["prior_high"][i], series["prior_low"][i]
            if ph is not None and "breakout_high" in req.conditions and close_now > ph:
                _emit("breakout_high", "BULLISH", 82.0)
            if pl is not None and "breakout_low" in req.conditions and close_now < pl:
                _emit("breakout_low", "BEARISH", 82.0)

            if "sr_proximity" in req.conditions and ph is not None and pl is not None and close_now > 0:
                dist_hi = abs(ph - close_now) / close_now * 100.0
                dist_lo = abs(close_now - pl) / close_now * 100.0
                if dist_hi <= req.sr_proximity_pct or dist_lo <= req.sr_proximity_pct:
                    side = "BEARISH" if dist_hi < dist_lo else "BULLISH"
                    _emit("sr_proximity", side, 62.0)

            if i >= 5:
                mom_pct = (close_now - float(clean[i - 5].close)) / max(float(clean[i - 5].close), 1e-9) * 100.0
                if "momentum_bullish" in req.conditions and mom_pct >= 0.4 and close_now > close_prev:
                    _emit("momentum_bullish", "BULLISH", min(88.0, 55.0 + mom_pct * 10.0))
                if "momentum_bearish" in req.conditions and mom_pct <= -0.4 and close_now < close_prev:
                    _emit("momentum_bearish", "BEARISH", min(88.0, 55.0 + abs(mom_pct) * 10.0))

            if "volume_spike" in req.conditions and meta["has_reliable_volume"] and i >= 20:
                vols = [float(clean[k].volume or 0.0) for k in range(i - 20, i)]
                avg_v = float(np.mean(vols))
                cur_v = float(clean[i].volume or 0.0)
                if avg_v > 0 and cur_v >= avg_v * req.volume_spike_mult:
                    _emit("volume_spike", "NEUTRAL", min(92.0, 55.0 + (cur_v / avg_v) * 10.0))

        results.sort(key=lambda r: (-r.score, r.symbol))
        return {
            "scanned_at": datetime.now(timezone.utc).isoformat(),
            "timeframe": req.timeframe,
            "instruments_scanned": len(target_symbols) - len(skipped),
            "instruments_skipped": skipped,
            "match_count": len(results),
            "matches": [r.model_dump() for r in results],
            "disclaimer": "Screening results highlight detected technical conditions on cached historical bars, not guaranteed trade opportunities.",
        }
