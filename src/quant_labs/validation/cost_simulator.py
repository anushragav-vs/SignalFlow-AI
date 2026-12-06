"""
SignalFlow AI - Research-Only Transaction Cost Simulator
Evaluates gross vs net strategy returns under configurable bid/ask spread,
slippage, commission, and overnight financing/swap assumptions.
Strictly disconnected from live order execution.
"""

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional
import numpy as np

from src.forex_data.base import TIMEFRAME_MINUTES, get_asset_class, normalize_forex_symbol

DEFAULT_INSTRUMENT_COST_PROFILES: Dict[str, Dict[str, float]] = {
    "XAUUSD": {"spread_pips": 35.0, "pip_size": 0.01, "slippage_pips": 8.0, "commission_bps": 1.0, "swap_daily_bps": 1.2},
    "XAGUSD": {"spread_pips": 3.0, "pip_size": 0.01, "slippage_pips": 1.0, "commission_bps": 1.0, "swap_daily_bps": 1.2},
    "EURUSD": {"spread_pips": 1.0, "pip_size": 0.0001, "slippage_pips": 0.2, "commission_bps": 0.5, "swap_daily_bps": 0.4},
    "GBPUSD": {"spread_pips": 1.4, "pip_size": 0.0001, "slippage_pips": 0.3, "commission_bps": 0.5, "swap_daily_bps": 0.4},
}
_DEFAULT_EQUITY_COST_PROFILE: Dict[str, float] = {
    "spread_pips": 2.0,
    "pip_size": 0.01,
    "slippage_pips": 1.0,
    "commission_bps": 0.5,
    "swap_daily_bps": 0.0,
}


@dataclass
class CostConfig:
    spread_pips: float
    pip_size: float
    slippage_pips: float
    commission_bps: float
    swap_daily_bps: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TransactionCostSimulator:
    """
    Simulates gross and net performance for directional signals across chronological bars.
    Never assumes zero friction costs; strictly research-only.
    """

    @staticmethod
    def resolve_cost_config(
        symbol: str,
        spread_pips: Optional[float] = None,
        slippage_pips: Optional[float] = None,
        commission_bps: Optional[float] = None,
        swap_daily_bps: Optional[float] = None,
    ) -> CostConfig:
        norm_sym = normalize_forex_symbol(symbol)
        ac = get_asset_class(norm_sym)
        default_prof = (
            _DEFAULT_EQUITY_COST_PROFILE
            if ac == "EQUITY"
            else {"spread_pips": 1.5, "pip_size": 0.0001, "slippage_pips": 0.3, "commission_bps": 0.5, "swap_daily_bps": 0.4}
        )
        prof = DEFAULT_INSTRUMENT_COST_PROFILES.get(norm_sym, default_prof)
        return CostConfig(
            spread_pips=float(spread_pips if spread_pips is not None else prof["spread_pips"]),
            pip_size=float(prof["pip_size"]),
            slippage_pips=float(slippage_pips if slippage_pips is not None else prof["slippage_pips"]),
            commission_bps=float(commission_bps if commission_bps is not None else prof["commission_bps"]),
            swap_daily_bps=float(swap_daily_bps if swap_daily_bps is not None else prof["swap_daily_bps"]),
        )

    @staticmethod
    def _compute_series_stats(
        returns: np.ndarray,
        active_mask: np.ndarray,
        timeframe: str,
        asset_class: str = "FOREX",
    ) -> Dict[str, Any]:
        if len(returns) == 0:
            return {
                "cumulative_return_pct": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown_pct": 0.0,
                "win_rate_pct": 0.0,
            }
        equity = np.cumprod(1.0 + returns)
        cum_pct = float((equity[-1] - 1.0) * 100.0)
        peaks = np.maximum.accumulate(np.insert(equity, 0, 1.0))[1:]
        drawdowns = (equity - peaks) / np.maximum(peaks, 1e-12)
        max_dd_pct = float(abs(np.min(drawdowns)) * 100.0) if len(drawdowns) > 0 else 0.0

        active_rets = returns[active_mask]
        win_rate = float(np.mean(active_rets > 0) * 100.0) if len(active_rets) > 0 else 0.0

        tf_min = TIMEFRAME_MINUTES.get(timeframe, 60)
        # US equities trade ~6.5h/day for intraday intervals vs 24h for FX/Metals
        trading_hours_per_day = 6.5 if (asset_class == "EQUITY" and tf_min < 1440) else 24.0
        bars_per_year = (252.0 * trading_hours_per_day * 60.0) / max(tf_min, 1)
        std_r = float(np.std(returns))
        sharpe = float((np.mean(returns) / std_r) * np.sqrt(bars_per_year)) if (std_r > 1e-10 and len(active_rets) >= 2) else 0.0
        return {
            "cumulative_return_pct": round(cum_pct, 4),
            "sharpe_ratio": round(sharpe, 3),
            "max_drawdown_pct": round(max_dd_pct, 4),
            "win_rate_pct": round(win_rate, 2),
        }

    def simulate(
        self,
        symbol: str,
        timeframe: str,
        y_true_return: np.ndarray,
        y_pred_dir: np.ndarray,
        current_prices: np.ndarray,
        cost_config: Optional[CostConfig] = None,
    ) -> Dict[str, Any]:
        """
        Computes separate gross and net performance after deducting:
        - Half-spread & slippage on every unit of position turnover (|pos_t - pos_{t-1}|)
        - Proportional commission (bps * turnover)
        - Time-scaled swap/financing cost while holding non-zero overnight/swing exposure
        """
        norm_sym = normalize_forex_symbol(symbol)
        asset_class = get_asset_class(norm_sym)
        cfg = cost_config or self.resolve_cost_config(norm_sym)

        n = len(y_true_return)
        if n == 0 or len(y_pred_dir) != n or len(current_prices) != n:
            return {
                "symbol": norm_sym,
                "timeframe": timeframe,
                "status": "insufficient_data",
                "research_only": True,
                "live_execution_connected": False,
            }

        positions = np.where(y_pred_dir > 0, 1.0, np.where(y_pred_dir < 0, -1.0, 0.0))
        gross_returns = positions * y_true_return

        prev_positions = np.concatenate(([0.0], positions[:-1]))
        turnover = np.abs(positions - prev_positions)  # 0 (hold), 1 (open/close), 2 (flip)

        # Convert half-spread & slippage pips into fractional price return at each bar
        # Half-spread applies per side (1 unit turnover) => full spread per round-trip (2 units)
        safe_prices = np.maximum(np.asarray(current_prices, dtype=float), 1e-6)
        half_spread_frac = (0.5 * cfg.spread_pips * cfg.pip_size) / safe_prices
        slippage_frac = (0.5 * cfg.slippage_pips * cfg.pip_size) / safe_prices
        commission_frac = cfg.commission_bps * 1e-4

        tf_min = TIMEFRAME_MINUTES.get(timeframe, 60)
        bar_days = tf_min / 1440.0
        swap_frac_per_bar = (cfg.swap_daily_bps * 1e-4) * bar_days

        spread_costs = turnover * half_spread_frac
        slippage_costs = turnover * slippage_frac
        commission_costs = turnover * commission_frac
        swap_costs = np.abs(positions) * swap_frac_per_bar

        total_bar_costs = spread_costs + slippage_costs + commission_costs + swap_costs
        net_returns = gross_returns - total_bar_costs

        active_mask = positions != 0.0
        gross_stats = self._compute_series_stats(gross_returns, active_mask, timeframe, asset_class=asset_class)
        net_stats = self._compute_series_stats(net_returns, active_mask, timeframe, asset_class=asset_class)

        total_cost_drag_pct = round(gross_stats["cumulative_return_pct"] - net_stats["cumulative_return_pct"], 4)

        return {
            "symbol": norm_sym,
            "timeframe": timeframe,
            "status": "completed",
            "research_only": True,
            "live_execution_connected": False,
            "bars_simulated": int(n),
            "active_bars": int(np.sum(active_mask)),
            "turnover_events": int(np.sum(turnover > 0)),
            "total_turnover_units": float(np.sum(turnover)),
            "cost_config": cfg.to_dict(),
            "gross": gross_stats,
            "net": net_stats,
            "cost_drag_pct": total_cost_drag_pct,
            "cost_breakdown_pct": {
                "spread_pct": round(float(np.sum(spread_costs) * 100.0), 4),
                "slippage_pct": round(float(np.sum(slippage_costs) * 100.0), 4),
                "commission_pct": round(float(np.sum(commission_costs) * 100.0), 4),
                "swap_financing_pct": round(float(np.sum(swap_costs) * 100.0), 4),
            },
        }
