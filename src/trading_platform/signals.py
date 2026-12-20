"""
SignalFlow AI - Multi-Strategy Signal Engine
Aggregates deduplicated signals from saved Strategy Builder definitions, built-in
quantitative strategies, and the existing prediction ledger without averaging
incompatible outputs or falsely treating correlated triggers as independent proof.
"""

from collections import defaultdict
from typing import Any, Dict, List, Optional
import uuid

from src.backtesting.strategies import build_strategy
from src.forex_data.candle_store import ForexCandleStore
from src.market_regime.classifier import classify_regime_bar
from src.market_regime.features import compute_causal_regime_features
from src.market_universe.registry import MarketUniverseRegistry
from src.trading_platform.indicators import build_indicator_row, compute_indicator_series, sanitize_chart_candles
from src.trading_platform.models import SignalAggregationRow, StrategySignal
from src.trading_platform.repository import TradingPlatformRepository
from src.trading_platform.strategy_engine import evaluate_rule_group


class MultiStrategySignalEngine:
    def __init__(
        self,
        repository: TradingPlatformRepository,
        candle_store: ForexCandleStore,
        registry: MarketUniverseRegistry,
    ):
        self.repository = repository
        self.candle_store = candle_store
        self.registry = registry

    def generate_signals(
        self,
        timeframe: str = "1h",
        symbols: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        active = self.registry.get_all_supported_symbols()
        target_symbols = [
            s.upper() for s in (symbols or active[:8]) if self.registry.is_supported(s.upper())
        ] or active[:8]

        saved_strategies = [s for s in self.repository.list_strategies() if s.is_active]
        created = 0

        for sym in target_symbols:
            raw = self.candle_store.get_candles(sym, timeframe, limit=200)
            clean, meta = sanitize_chart_candles(raw, timeframe=timeframe)
            if len(clean) < 40:
                continue

            series = compute_indicator_series(clean, has_reliable_volume=meta["has_reliable_volume"])
            i = len(clean) - 1
            cur_row = build_indicator_row(clean, series, i)
            prev_row = build_indicator_row(clean, series, i - 1)
            bar_ts = clean[i].timestamp
            entry_px = float(clean[i].close)
            atr = cur_row.get("atr_14")

            # Optional causal regime
            regime_str: Optional[str] = None
            try:
                inst = self.registry.get_instrument(sym)
                ac = inst.asset_class if inst else "FOREX"
                feats, _, _ = compute_causal_regime_features(clean, timeframe=timeframe, asset_class=ac)
                if feats and feats[-1][2] is not None:
                    regime_str, _ = classify_regime_bar(feats[-1][2])
            except Exception:
                regime_str = None

            # 1. Saved Declarative User Strategies
            for strat in saved_strategies:
                if strat.symbols and sym not in [x.upper() for x in strat.symbols]:
                    continue
                sl_dist = atr * (strat.risk.stop_loss_atr_mult or 2.0) if atr else None
                tp_dist = atr * (strat.risk.take_profit_atr_mult or 3.0) if atr else None

                direction: Optional[str] = None
                if evaluate_rule_group(strat.entry_long, cur_row, prev_row):
                    direction = "LONG"
                elif strat.entry_short and evaluate_rule_group(strat.entry_short, cur_row, prev_row):
                    direction = "SHORT"
                if direction:
                    sl = round(entry_px - sl_dist, 6) if (sl_dist and direction == "LONG") else (round(entry_px + sl_dist, 6) if sl_dist else None)
                    tp = round(entry_px + tp_dist, 6) if (tp_dist and direction == "LONG") else (round(entry_px - tp_dist, 6) if tp_dist else None)
                    sig = StrategySignal(
                        signal_id=f"sig_{uuid.uuid4().hex[:10]}",
                        symbol=sym,
                        direction=direction,  # type: ignore[arg-type]
                        source_type="user_strategy",
                        strategy_id=strat.strategy_id,
                        strategy_name=f"{strat.name} (v{strat.version})",
                        timeframe=timeframe,
                        signal_timestamp=bar_ts,
                        entry_reference_price=round(entry_px, 6),
                        stop_loss=sl,
                        take_profit=tp,
                        indicator_evidence={k: cur_row[k] for k in ("ema_fast", "ema_slow", "rsi_14", "macd", "atr_14") if cur_row.get(k) is not None},
                        regime=regime_str,
                    )
                    dedup = f"{sym}|{timeframe}|{strat.strategy_id}|{direction}|{bar_ts}"
                    if self.repository.save_signal(sig, dedup):
                        created += 1

            # 2. Built-in quantitative indicator rule snapshots (transparent & reproducible)
            ef, es = cur_row.get("ema_fast"), cur_row.get("ema_slow")
            rsi = cur_row.get("rsi_14")
            if ef is not None and es is not None:
                dir_ema = "LONG" if ef > es else "SHORT"
                sig = StrategySignal(
                    signal_id=f"sig_{uuid.uuid4().hex[:10]}",
                    symbol=sym,
                    direction=dir_ema,  # type: ignore[arg-type]
                    source_type="builtin_quant",
                    strategy_id="builtin_trend_ema",
                    strategy_name="Trend EMA (9/21)",
                    timeframe=timeframe,
                    signal_timestamp=bar_ts,
                    entry_reference_price=round(entry_px, 6),
                    stop_loss=round(entry_px - atr * 2.0, 6) if (atr and dir_ema == "LONG") else (round(entry_px + atr * 2.0, 6) if atr else None),
                    take_profit=round(entry_px + atr * 3.0, 6) if (atr and dir_ema == "LONG") else (round(entry_px - atr * 3.0, 6) if atr else None),
                    indicator_evidence={"ema_fast": ef, "ema_slow": es, "atr_14": atr},
                    regime=regime_str,
                )
                if self.repository.save_signal(sig, f"{sym}|{timeframe}|builtin_trend_ema|{dir_ema}|{bar_ts}"):
                    created += 1

            if rsi is not None and (rsi <= 35.0 or rsi >= 65.0):
                dir_mr = "LONG" if rsi <= 35.0 else "SHORT"
                sig = StrategySignal(
                    signal_id=f"sig_{uuid.uuid4().hex[:10]}",
                    symbol=sym,
                    direction=dir_mr,  # type: ignore[arg-type]
                    source_type="builtin_quant",
                    strategy_id="builtin_mean_reversion_rsi",
                    strategy_name="RSI Mean Reversion (14)",
                    timeframe=timeframe,
                    signal_timestamp=bar_ts,
                    entry_reference_price=round(entry_px, 6),
                    indicator_evidence={"rsi_14": rsi, "atr_14": atr},
                    regime=regime_str,
                )
                if self.repository.save_signal(sig, f"{sym}|{timeframe}|builtin_mean_reversion_rsi|{dir_mr}|{bar_ts}"):
                    created += 1

        all_sigs = self.repository.list_signals(timeframe=timeframe, limit=200)
        return {
            "new_signals_created": created,
            "total_signals": len(all_sigs),
            "aggregations": [a.model_dump() for a in self.aggregate(all_sigs)],
            "signals": [s.model_dump() for s in all_sigs],
        }

    def aggregate(self, signals: List[StrategySignal]) -> List[SignalAggregationRow]:
        grouped: Dict[tuple[str, str], List[StrategySignal]] = defaultdict(list)
        for s in signals:
            grouped[(s.symbol, s.timeframe)].append(s)

        rows: List[SignalAggregationRow] = []
        for (sym, tf), items in sorted(grouped.items()):
            # Keep latest signal per strategy_id so older bars don't double-count
            latest_by_strat: Dict[str, StrategySignal] = {}
            for s in items:
                if s.strategy_id not in latest_by_strat:
                    latest_by_strat[s.strategy_id] = s
            active_items = list(latest_by_strat.values())
            lc = sum(1 for x in active_items if x.direction == "LONG")
            sc = sum(1 for x in active_items if x.direction == "SHORT")
            nc = sum(1 for x in active_items if x.direction == "NEUTRAL")
            tot = len(active_items)
            if lc > 0 and sc > 0:
                state = "disagreement"
            elif lc > 0:
                state = "aligned_long"
            elif sc > 0:
                state = "aligned_short"
            else:
                state = "neutral"
            score = round(((lc - sc) / max(tot, 1)) * 100.0, 1)
            rows.append(
                SignalAggregationRow(
                    symbol=sym,
                    timeframe=tf,
                    total_signals=tot,
                    long_count=lc,
                    short_count=sc,
                    neutral_count=nc,
                    agreement_state=state,  # type: ignore[arg-type]
                    consensus_score=score,
                    signals=active_items,
                )
            )
        return rows
