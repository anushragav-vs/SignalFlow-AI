"""
SignalFlow AI - Declarative Strategy Rule Engine
Safely evaluates structured AND/OR indicator rules with zero arbitrary code execution.
Shared identically across Strategy Builder, Backtesting Lab, Paper Trading, and Signal Engine.
"""

from typing import Dict, Optional

from src.backtesting.models import StrategyDecision, StrategyParameters
from src.backtesting.strategies import BaseStrategy, CausalBarContext
from src.trading_platform.models import RuleCondition, RuleGroup, StrategyDefinition


def _get_val(row: Dict[str, Optional[float]], field: Optional[str]) -> Optional[float]:
    if not field:
        return None
    v = row.get(field)
    return float(v) if v is not None else None


def evaluate_condition(
    cond: RuleCondition,
    cur: Dict[str, Optional[float]],
    prev: Optional[Dict[str, Optional[float]]],
) -> bool:
    left = _get_val(cur, cond.left)
    if left is None:
        return False

    right = _get_val(cur, cond.right_field) if cond.right_field else cond.right_value
    if right is None:
        return False

    if cond.op == "gt":
        return left > right
    if cond.op == "lt":
        return left < right
    if cond.op == "gte":
        return left >= right
    if cond.op == "lte":
        return left <= right

    if prev is None:
        return False
    prev_left = _get_val(prev, cond.left)
    prev_right = _get_val(prev, cond.right_field) if cond.right_field else cond.right_value
    if prev_left is None or prev_right is None:
        return False

    if cond.op == "cross_above":
        return prev_left <= prev_right and left > right
    if cond.op == "cross_below":
        return prev_left >= prev_right and left < right
    return False


def evaluate_rule_group(
    group: Optional[RuleGroup],
    cur: Dict[str, Optional[float]],
    prev: Optional[Dict[str, Optional[float]]],
) -> bool:
    if group is None or not group.conditions:
        return False
    results = [evaluate_condition(c, cur, prev) for c in group.conditions]
    return all(results) if group.logic == "AND" else any(results)


class DeclarativeRuleStrategy(BaseStrategy):
    """
    Adapter executing any saved StrategyDefinition inside the existing
    CausalExecutionSimulator without duplicating backtest fill/cost logic.
    """

    strategy_type = "custom_rule"
    display_name = "Custom Strategy Builder Rule"
    description = "Executes a declarative AND/OR strategy definition created in Strategy Builder."

    def __init__(self, definition: StrategyDefinition):
        self.definition = definition
        params = StrategyParameters(
            fast_period=definition.indicators.fast_period,
            slow_period=definition.indicators.slow_period,
            atr_stop_mult=definition.risk.stop_loss_atr_mult or 2.0,
            atr_take_profit_mult=definition.risk.take_profit_atr_mult or 3.0,
            breakout_lookback=definition.indicators.breakout_lookback,
        )
        super().__init__(params=params)
        self._prev_row: Optional[Dict[str, Optional[float]]] = None

    def _ctx_to_row(self, ctx: CausalBarContext) -> Dict[str, Optional[float]]:
        atr_val = float(ctx.atr) if ctx.atr is not None else None
        atr_pct = (atr_val / ctx.close) * 100.0 if (atr_val is not None and ctx.close > 0) else None
        return {
            "open": ctx.open,
            "high": ctx.high,
            "low": ctx.low,
            "close": ctx.close,
            "ema_fast": ctx.ema_fast,
            "ema_slow": ctx.ema_slow,
            "sma_fast": ctx.ema_fast,
            "sma_slow": ctx.ema_slow,
            "rsi_14": ctx.rsi_14,
            "atr_14": atr_val,
            "atr_pct": atr_pct,
            "prior_high": ctx.prior_high,
            "prior_low": ctx.prior_low,
            "bb_upper": None,
            "bb_lower": None,
            "bb_middle": None,
            "macd": None,
            "macd_signal": None,
            "macd_hist": None,
            "vwap": None,
        }

    def on_bar(self, ctx: CausalBarContext) -> StrategyDecision:
        cur = self._ctx_to_row(ctx)
        prev = self._prev_row
        self._prev_row = cur
        current_position = ctx.position_dir

        atr = float(ctx.atr) if ctx.atr is not None else None
        sl_dist = (
            atr * float(self.definition.risk.stop_loss_atr_mult)
            if (atr is not None and self.definition.risk.stop_loss_atr_mult)
            else None
        )
        tp_dist = (
            atr * float(self.definition.risk.take_profit_atr_mult)
            if (atr is not None and self.definition.risk.take_profit_atr_mult)
            else None
        )
        trail_dist = (
            atr * float(self.definition.risk.trailing_stop_atr_mult)
            if (atr is not None and self.definition.risk.trailing_stop_atr_mult)
            else None
        )

        if current_position == 1 and evaluate_rule_group(self.definition.exit_long, cur, prev):
            return StrategyDecision(action="EXIT", reason=f"{self.definition.name}:exit_long_rule")
        if current_position == -1 and evaluate_rule_group(self.definition.exit_short, cur, prev):
            return StrategyDecision(action="EXIT", reason=f"{self.definition.name}:exit_short_rule")

        if current_position == 0:
            if evaluate_rule_group(self.definition.entry_long, cur, prev):
                return StrategyDecision(
                    action="ENTER_LONG",
                    reason=f"{self.definition.name}:entry_long_rule",
                    stop_loss_distance=sl_dist,
                    take_profit_distance=tp_dist,
                    trailing_stop_distance=trail_dist,
                )
            if ctx.allow_short and self.definition.entry_short and evaluate_rule_group(self.definition.entry_short, cur, prev):
                return StrategyDecision(
                    action="ENTER_SHORT",
                    reason=f"{self.definition.name}:entry_short_rule",
                    stop_loss_distance=sl_dist,
                    take_profit_distance=tp_dist,
                    trailing_stop_distance=trail_dist,
                )

        return StrategyDecision(action="HOLD", reason="no_rule_trigger")
