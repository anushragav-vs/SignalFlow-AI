"""
SignalFlow AI - Modular Causal Trading Strategy Interface
Separates pure bar-by-bar signal logic strictly from execution & cost simulation.
Every strategy receives only CausalBarContext computed from candles closed at
or before decision bar t (zero future leakage).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Type

from src.backtesting.models import StrategyDecision, StrategyParameters, StrategyType


@dataclass(frozen=True)
class CausalBarContext:
    """Strictly causal state visible to a strategy at the close of bar t."""

    bar_index: int
    total_bars_seen: int
    timestamp: str
    open: float
    high: float
    low: float
    close: float
    regime: str
    adx: Optional[float]
    atr: Optional[float]
    atr_norm: Optional[float]
    ma_slope_norm: Optional[float]
    efficiency_ratio: Optional[float]
    vol_percentile: Optional[float]
    ema_fast: float
    ema_slow: float
    prev_ema_fast: float
    prev_ema_slow: float
    rsi_14: float
    bb_zscore: float
    prior_high: float
    prior_low: float

    # Current simulated account position state
    position_dir: int  # 0 flat, +1 long, -1 short
    holding_bars: int
    allow_short: bool


class BaseStrategy(ABC):
    """Abstract base strategy isolated from execution mechanics and production predictors."""

    strategy_type: StrategyType
    display_name: str
    description: str
    default_params: StrategyParameters = StrategyParameters()

    def __init__(self, params: Optional[StrategyParameters] = None):
        self.params = params or StrategyParameters()

    def _is_regime_allowed(self, regime: str) -> bool:
        if not self.params.allowed_regimes:
            return True
        return regime in self.params.allowed_regimes

    def _risk_distances(self, ctx: CausalBarContext) -> tuple[Optional[float], Optional[float], Optional[float]]:
        atr_val = ctx.atr if (ctx.atr is not None and ctx.atr > 0) else None
        if atr_val is None:
            return None, None, None
        sl = atr_val * self.params.atr_stop_mult if self.params.atr_stop_mult else None
        tp = atr_val * self.params.atr_take_profit_mult if self.params.atr_take_profit_mult else None
        trail = atr_val * self.params.trailing_stop_atr_mult if self.params.trailing_stop_atr_mult else None
        return sl, tp, trail

    def _check_max_holding_exit(self, ctx: CausalBarContext) -> Optional[StrategyDecision]:
        if ctx.position_dir != 0 and self.params.max_holding_bars is not None:
            if ctx.holding_bars >= self.params.max_holding_bars:
                return StrategyDecision(action="EXIT", reason=f"max_holding_bars({self.params.max_holding_bars})")
        return None

    @abstractmethod
    def on_bar(self, ctx: CausalBarContext) -> StrategyDecision:
        """Evaluates causal state at bar t close and returns a StrategyDecision."""


class BuyAndHoldBaselineStrategy(BaseStrategy):
    """Simple passive long baseline holding from the first post-warmup bar onward."""

    strategy_type: StrategyType = "buy_and_hold_baseline"
    display_name = "Buy & Hold Baseline"
    description = "Passive long benchmark holding continuously from the start of the evaluation period with identical costs."

    def on_bar(self, ctx: CausalBarContext) -> StrategyDecision:
        if ctx.position_dir == 0:
            return StrategyDecision(action="ENTER_LONG", reason="baseline_initial_entry")
        return StrategyDecision(action="HOLD", reason="baseline_hold")


class TrendMomentumStrategy(BaseStrategy):
    """Causal EMA crossover + ADX directional strength strategy."""

    strategy_type: StrategyType = "trend_momentum"
    display_name = "Trend Momentum (EMA + ADX)"
    description = "Enters with causal fast/slow EMA trend alignment confirmed by ADX; exits on momentum reversal or risk stops."

    def on_bar(self, ctx: CausalBarContext) -> StrategyDecision:
        hold_exit = self._check_max_holding_exit(ctx)
        if hold_exit:
            return hold_exit

        bull_cross = ctx.ema_fast > ctx.ema_slow and (ctx.ma_slope_norm or 0.0) >= 0.0
        bear_cross = ctx.ema_fast < ctx.ema_slow and (ctx.ma_slope_norm or 0.0) <= 0.0

        if ctx.position_dir > 0 and ctx.ema_fast < ctx.ema_slow:
            return StrategyDecision(action="EXIT", reason="ema_bearish_cross_exit")
        if ctx.position_dir < 0 and ctx.ema_fast > ctx.ema_slow:
            return StrategyDecision(action="EXIT", reason="ema_bullish_cross_exit")

        if ctx.position_dir == 0:
            if not self._is_regime_allowed(ctx.regime):
                return StrategyDecision(action="HOLD", reason=f"regime_filtered({ctx.regime})")
            adx_ok = (ctx.adx or 0.0) >= self.params.adx_min
            if not adx_ok:
                return StrategyDecision(action="HOLD", reason="adx_below_min")
            sl, tp, trail = self._risk_distances(ctx)
            if bull_cross:
                return StrategyDecision(
                    action="ENTER_LONG",
                    reason=f"trend_long(adx={ctx.adx:.1f})",
                    stop_loss_distance=sl,
                    take_profit_distance=tp,
                    trailing_stop_distance=trail,
                )
            if bear_cross and ctx.allow_short:
                return StrategyDecision(
                    action="ENTER_SHORT",
                    reason=f"trend_short(adx={ctx.adx:.1f})",
                    stop_loss_distance=sl,
                    take_profit_distance=tp,
                    trailing_stop_distance=trail,
                )
        return StrategyDecision(action="HOLD")


class MeanReversionStrategy(BaseStrategy):
    """Causal Bollinger Z-score + RSI oscillator fade targeting return to mean."""

    strategy_type: StrategyType = "mean_reversion"
    display_name = "Mean Reversion (Z-Score + RSI)"
    description = "Fades extreme causal price deviations from moving mean when RSI confirms exhaustion; exits at mean reversion."

    def on_bar(self, ctx: CausalBarContext) -> StrategyDecision:
        hold_exit = self._check_max_holding_exit(ctx)
        if hold_exit:
            return hold_exit

        if ctx.position_dir > 0 and ctx.bb_zscore >= 0.0:
            return StrategyDecision(action="EXIT", reason="reverted_to_mean_long")
        if ctx.position_dir < 0 and ctx.bb_zscore <= 0.0:
            return StrategyDecision(action="EXIT", reason="reverted_to_mean_short")

        if ctx.position_dir == 0:
            if not self._is_regime_allowed(ctx.regime):
                return StrategyDecision(action="HOLD", reason=f"regime_filtered({ctx.regime})")
            sl, tp, trail = self._risk_distances(ctx)
            if ctx.bb_zscore <= -self.params.bb_zscore_entry and ctx.rsi_14 <= self.params.rsi_oversold:
                return StrategyDecision(
                    action="ENTER_LONG",
                    reason=f"mean_rev_long(z={ctx.bb_zscore:.2f},rsi={ctx.rsi_14:.1f})",
                    stop_loss_distance=sl,
                    take_profit_distance=tp,
                    trailing_stop_distance=trail,
                )
            if ctx.allow_short and ctx.bb_zscore >= self.params.bb_zscore_entry and ctx.rsi_14 >= self.params.rsi_overbought:
                return StrategyDecision(
                    action="ENTER_SHORT",
                    reason=f"mean_rev_short(z={ctx.bb_zscore:.2f},rsi={ctx.rsi_14:.1f})",
                    stop_loss_distance=sl,
                    take_profit_distance=tp,
                    trailing_stop_distance=trail,
                )
        return StrategyDecision(action="HOLD")


class VolatilityBreakoutStrategy(BaseStrategy):
    """Causal N-bar channel breakout strategy using strictly prior highs/lows."""

    strategy_type: StrategyType = "volatility_breakout"
    display_name = "Volatility Breakout (Channel + ATR)"
    description = "Enters when close breaks strictly prior N-bar high/low channel with ATR risk stops."

    def on_bar(self, ctx: CausalBarContext) -> StrategyDecision:
        hold_exit = self._check_max_holding_exit(ctx)
        if hold_exit:
            return hold_exit

        if ctx.position_dir > 0 and ctx.close < ctx.ema_slow:
            return StrategyDecision(action="EXIT", reason="breakout_long_below_ema")
        if ctx.position_dir < 0 and ctx.close > ctx.ema_slow:
            return StrategyDecision(action="EXIT", reason="breakout_short_above_ema")

        if ctx.position_dir == 0:
            if not self._is_regime_allowed(ctx.regime):
                return StrategyDecision(action="HOLD", reason=f"regime_filtered({ctx.regime})")
            sl, tp, trail = self._risk_distances(ctx)
            if ctx.close > ctx.prior_high and ctx.prior_high > 0:
                return StrategyDecision(
                    action="ENTER_LONG",
                    reason="channel_up_breakout",
                    stop_loss_distance=sl,
                    take_profit_distance=tp,
                    trailing_stop_distance=trail,
                )
            if ctx.allow_short and ctx.close < ctx.prior_low and ctx.prior_low > 0:
                return StrategyDecision(
                    action="ENTER_SHORT",
                    reason="channel_down_breakout",
                    stop_loss_distance=sl,
                    take_profit_distance=tp,
                    trailing_stop_distance=trail,
                )
        return StrategyDecision(action="HOLD")


class RegimeAdaptiveStrategy(BaseStrategy):
    """
    Regime-aware meta-strategy dispatching strictly on the causal pre-decision regime:
      - TRENDING:        Trend Momentum logic
      - RANGING:         Mean Reversion logic
      - LOW_VOLATILITY:  Tighter Mean Reversion logic
      - HIGH_VOLATILITY: Volatility Breakout with scaled-down position size
    """

    strategy_type: StrategyType = "regime_adaptive"
    display_name = "Regime-Adaptive Switcher"
    description = "Selects Trend Momentum in TRENDING, Mean Reversion in RANGING/LOW_VOLATILITY, and scaled Breakout in HIGH_VOLATILITY."

    def __init__(self, params: Optional[StrategyParameters] = None):
        super().__init__(params=params)
        self._trend = TrendMomentumStrategy(self.params)
        self._mean_rev = MeanReversionStrategy(self.params)
        self._breakout = VolatilityBreakoutStrategy(self.params)

    def on_bar(self, ctx: CausalBarContext) -> StrategyDecision:
        hold_exit = self._check_max_holding_exit(ctx)
        if hold_exit:
            return hold_exit

        if ctx.position_dir != 0:
            # Allow graceful exit across whichever rule triggers exit
            if ctx.regime in ("RANGING", "LOW_VOLATILITY"):
                dec = self._mean_rev.on_bar(ctx)
            elif ctx.regime == "HIGH_VOLATILITY":
                dec = self._breakout.on_bar(ctx)
            else:
                dec = self._trend.on_bar(ctx)
            if dec.action == "EXIT":
                return dec
            return StrategyDecision(action="HOLD")

        if not self._is_regime_allowed(ctx.regime):
            return StrategyDecision(action="HOLD", reason=f"regime_filtered({ctx.regime})")

        if ctx.regime == "TRENDING":
            dec = self._trend.on_bar(ctx)
            return dec.model_copy(update={"reason": f"adaptive[TRENDING]->{dec.reason}"})

        if ctx.regime in ("RANGING", "LOW_VOLATILITY"):
            dec = self._mean_rev.on_bar(ctx)
            return dec.model_copy(update={"reason": f"adaptive[{ctx.regime}]->{dec.reason}"})

        # HIGH_VOLATILITY -> breakout with conservative size scaling
        dec = self._breakout.on_bar(ctx)
        if dec.action in ("ENTER_LONG", "ENTER_SHORT"):
            return dec.model_copy(
                update={
                    "size_scale": self.params.high_vol_size_scale,
                    "reason": f"adaptive[HIGH_VOL]->{dec.reason}",
                }
            )
        return dec


STRATEGY_REGISTRY: Dict[StrategyType, Type[BaseStrategy]] = {
    "trend_momentum": TrendMomentumStrategy,
    "mean_reversion": MeanReversionStrategy,
    "volatility_breakout": VolatilityBreakoutStrategy,
    "regime_adaptive": RegimeAdaptiveStrategy,
    "buy_and_hold_baseline": BuyAndHoldBaselineStrategy,
}


def build_strategy(
    strategy_type: StrategyType,
    params: Optional[StrategyParameters] = None,
) -> BaseStrategy:
    cls = STRATEGY_REGISTRY.get(strategy_type)
    if cls is None:
        raise ValueError(f"Unsupported strategy_type '{strategy_type}'. Must be one of {list(STRATEGY_REGISTRY.keys())}.")
    return cls(params=params)


def list_strategy_metadata() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for key, cls in STRATEGY_REGISTRY.items():
        out.append(
            {
                "strategy_type": key,
                "display_name": cls.display_name,
                "description": cls.description,
                "default_parameters": StrategyParameters().model_dump(),
            }
        )
    return out
