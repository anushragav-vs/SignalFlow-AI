"""
SignalFlow AI - Backtesting Performance, Risk & Regime-Conditioned Metrics
Computes cost-adjusted Sharpe, Sortino, CAGR (only when span >= 30 days),
Ulcer index, drawdown episodes, profit factor, exposure, turnover, and strict
small-sample reliability guards.
"""

from collections import defaultdict
from datetime import datetime
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from src.backtesting.models import (
    BacktestMetrics,
    RegimePerformanceSlice,
    SimulatedTrade,
)
from src.forex_data.base import TIMEFRAME_MINUTES
from src.market_regime.models import REGIME_CATEGORIES, REGIME_LABELS

MIN_TRADES_FOR_RELIABILITY = 10
MIN_DAYS_FOR_CAGR = 30.0


def _bars_per_year(timeframe: str, asset_class: str) -> float:
    tf_min = TIMEFRAME_MINUTES.get(timeframe, 60)
    if tf_min >= 1440:
        return 252.0 if tf_min == 1440 else (252.0 / max(1.0, tf_min / 1440.0))
    trading_hours = 6.5 if (asset_class or "").upper() == "EQUITY" else 24.0
    return (252.0 * trading_hours * 60.0) / max(tf_min, 1)


def _compute_drawdown_stats(
    equities: Sequence[float],
    timestamps: Sequence[str],
) -> Tuple[float, float, float, float, int, List[Dict[str, Any]]]:
    """
    Computes max drawdown %, max drawdown $, avg drawdown %, Ulcer index,
    longest underwater duration (bars), and discrete drawdown episodes.
    """
    if not equities:
        return 0.0, 0.0, 0.0, 0.0, 0, []

    eq = np.asarray(equities, dtype=float)
    peaks = np.maximum.accumulate(eq)
    dd_abs_arr = np.maximum(0.0, peaks - eq)
    dd_pct_arr = np.where(peaks > 1e-12, dd_abs_arr / peaks, 0.0)

    max_dd_pct = float(np.max(dd_pct_arr) * 100.0)
    max_dd_abs = float(np.max(dd_abs_arr))
    ulcer = float(np.sqrt(np.mean((dd_pct_arr * 100.0) ** 2)))
    underwater_pcts = dd_pct_arr[dd_pct_arr > 1e-9] * 100.0
    avg_dd_pct = float(np.mean(underwater_pcts)) if len(underwater_pcts) > 0 else 0.0

    episodes: List[Dict[str, Any]] = []
    max_dur = 0
    in_dd = False
    ep_start_idx = 0
    trough_idx = 0

    for i in range(len(eq)):
        if dd_pct_arr[i] > 1e-9:
            if not in_dd:
                in_dd = True
                ep_start_idx = max(0, i - 1)
                trough_idx = i
            elif dd_pct_arr[i] > dd_pct_arr[trough_idx]:
                trough_idx = i
            cur_dur = i - ep_start_idx
            if cur_dur > max_dur:
                max_dur = cur_dur
        elif in_dd:
            in_dd = False
            episodes.append(
                {
                    "start_timestamp": timestamps[ep_start_idx] if ep_start_idx < len(timestamps) else "",
                    "trough_timestamp": timestamps[trough_idx] if trough_idx < len(timestamps) else "",
                    "recovery_timestamp": timestamps[i] if i < len(timestamps) else None,
                    "recovered": True,
                    "depth_pct": round(float(dd_pct_arr[trough_idx] * 100.0), 4),
                    "depth_abs": round(float(dd_abs_arr[trough_idx]), 2),
                    "duration_bars": i - ep_start_idx,
                }
            )

    if in_dd:
        episodes.append(
            {
                "start_timestamp": timestamps[ep_start_idx] if ep_start_idx < len(timestamps) else "",
                "trough_timestamp": timestamps[trough_idx] if trough_idx < len(timestamps) else "",
                "recovery_timestamp": None,
                "recovered": False,
                "depth_pct": round(float(dd_pct_arr[trough_idx] * 100.0), 4),
                "depth_abs": round(float(dd_abs_arr[trough_idx]), 2),
                "duration_bars": len(eq) - 1 - ep_start_idx,
            }
        )

    episodes.sort(key=lambda e: e["depth_pct"], reverse=True)
    return max_dd_pct, max_dd_abs, avg_dd_pct, ulcer, max_dur, episodes[:20]


def compute_backtest_metrics(
    bar_returns: Sequence[float],
    equities: Sequence[float],
    timestamps: Sequence[str],
    positions: Sequence[float],
    turnovers: Sequence[float],
    trades: Sequence[SimulatedTrade],
    initial_capital: float,
    timeframe: str,
    asset_class: str,
    span_days: float,
    total_costs: float,
) -> Tuple[BacktestMetrics, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Computes full scorecard, daily PnL histogram series, and drawdown episodes.
    Suppresses annualized CAGR on short spans (< 30 calendar days) and flags
    insufficient trade counts (< 10 trades) transparently.
    """
    rets = np.asarray(bar_returns, dtype=float)
    n_bars = len(rets)
    pos_arr = np.asarray(positions, dtype=float)
    turn_arr = np.asarray(turnovers, dtype=float)

    num_trades = len(trades)
    sample_ok = num_trades >= MIN_TRADES_FOR_RELIABILITY and n_bars >= 20
    insuff_reason: Optional[str] = None
    if n_bars < 20:
        insuff_reason = f"Only {n_bars} evaluated bar(s); insufficient history for reliable performance estimation."
    elif num_trades < MIN_TRADES_FOR_RELIABILITY:
        insuff_reason = (
            f"Only {num_trades} closed trade(s) (< {MIN_TRADES_FOR_RELIABILITY} minimum); "
            "ratios and win rates are exploratory only."
        )

    final_equity = float(equities[-1]) if equities else initial_capital
    net_profit = final_equity - initial_capital
    total_return_pct = ((final_equity / initial_capital) - 1.0) * 100.0 if initial_capital > 0 else 0.0
    cost_drag_pct = (total_costs / initial_capital) * 100.0 if initial_capital > 0 else 0.0

    gross_profit = sum(max(0.0, t.gross_pnl) for t in trades)
    gross_loss = sum(min(0.0, t.gross_pnl) for t in trades)
    net_wins = [t.net_pnl for t in trades if t.net_pnl > 0.0]
    net_losses = [t.net_pnl for t in trades if t.net_pnl <= 0.0]
    win_cnt = len(net_wins)
    loss_cnt = len(net_losses)

    win_rate_pct = round((win_cnt / num_trades) * 100.0, 2) if num_trades > 0 else None
    sum_wins = sum(net_wins)
    sum_losses_abs = abs(sum(net_losses))
    profit_factor: Optional[float] = None
    if num_trades > 0 and sum_losses_abs > 1e-9:
        profit_factor = round(sum_wins / sum_losses_abs, 3)
    elif win_cnt > 0 and loss_cnt == 0:
        profit_factor = None  # Undefined (zero losing trades) rather than misleading infinity

    avg_win = round(float(np.mean(net_wins)), 2) if net_wins else None
    avg_loss = round(float(np.mean(net_losses)), 2) if net_losses else None
    avg_hold_bars = round(float(np.mean([t.holding_bars for t in trades])), 2) if trades else None
    avg_hold_mins = round(float(np.mean([t.holding_minutes for t in trades])), 2) if trades else None

    # CAGR strictly guarded against short-window extrapolation
    cagr_pct: Optional[float] = None
    if span_days >= MIN_DAYS_FOR_CAGR and initial_capital > 0 and final_equity > 0:
        years = span_days / 365.25
        cagr_val = ((final_equity / initial_capital) ** (1.0 / years) - 1.0) * 100.0
        if math.isfinite(cagr_val):
            cagr_pct = round(cagr_val, 2)

    bpy = _bars_per_year(timeframe, asset_class)
    active_bars = int(np.sum(np.abs(pos_arr) > 1e-9))
    exposure_pct = round((active_bars / n_bars) * 100.0, 2) if n_bars > 0 else 0.0
    turnover_mult = round(float(np.sum(turn_arr)) / 2.0, 3) if n_bars > 0 else 0.0

    sharpe: Optional[float] = None
    sortino: Optional[float] = None
    if n_bars >= 2 and num_trades >= 2:
        mean_r = float(np.mean(rets))
        std_r = float(np.std(rets, ddof=1))
        if std_r > 1e-10:
            sharpe = round((mean_r / std_r) * math.sqrt(bpy), 3)
        downside = np.minimum(0.0, rets)
        down_dev = float(np.sqrt(np.mean(downside ** 2)))
        if down_dev > 1e-10:
            sortino = round((mean_r / down_dev) * math.sqrt(bpy), 3)

    max_dd_pct, max_dd_abs, avg_dd_pct, ulcer, max_dur, episodes = _compute_drawdown_stats(equities, timestamps)

    # Aggregate daily PnL curve & daily win rate
    daily_buckets: Dict[str, List[float]] = defaultdict(list)
    for ts, r_bar, eq_val in zip(timestamps, rets, equities):
        day_key = ts[:10] if ts else "unknown"
        # Dollar PnL on bar = eq_prev * r_bar; eq_val = eq_prev * (1 + r_bar)
        denom = 1.0 + r_bar
        eq_prev = (eq_val / denom) if abs(denom) > 1e-9 else eq_val
        daily_buckets[day_key].append(eq_prev * r_bar)

    daily_pnl_series: List[Dict[str, Any]] = []
    pos_days = 0
    for day in sorted(daily_buckets.keys()):
        day_pnl = float(sum(daily_buckets[day]))
        if day_pnl > 0:
            pos_days += 1
        daily_pnl_series.append({"date": day, "net_pnl": round(day_pnl, 2)})

    daily_win_rate = round((pos_days / len(daily_pnl_series)) * 100.0, 2) if daily_pnl_series else None

    metrics = BacktestMetrics(
        sample_sufficient=sample_ok,
        insufficiency_reason=insuff_reason,
        total_return_pct=round(total_return_pct, 4),
        net_profit=round(net_profit, 2),
        gross_profit=round(gross_profit, 2),
        gross_loss=round(gross_loss, 2),
        total_costs=round(total_costs, 2),
        cost_drag_pct=round(cost_drag_pct, 4),
        cagr_pct=cagr_pct,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        max_drawdown_pct=round(max_dd_pct, 4),
        max_drawdown_abs=round(max_dd_abs, 2),
        avg_drawdown_pct=round(avg_dd_pct, 4),
        ulcer_index=round(ulcer, 4),
        max_drawdown_duration_bars=max_dur,
        win_rate_pct=win_rate_pct,
        profit_factor=profit_factor,
        num_trades=num_trades,
        winning_trades=win_cnt,
        losing_trades=loss_cnt,
        avg_win=avg_win,
        avg_loss=avg_loss,
        avg_holding_bars=avg_hold_bars,
        avg_holding_minutes=avg_hold_mins,
        exposure_pct=exposure_pct,
        turnover_multiple=turnover_mult,
        daily_win_rate_pct=daily_win_rate,
    )
    return metrics, daily_pnl_series, episodes


def compute_regime_performance_slices(
    bar_regimes: Sequence[str],
    bar_returns: Sequence[float],
    bar_pnls: Sequence[float],
    bar_positions: Sequence[float],
    bar_turnovers: Sequence[float],
    bar_costs: Sequence[float],
    bar_timestamps: Sequence[str],
    trades: Sequence[SimulatedTrade],
    initial_capital: float,
    timeframe: str,
    asset_class: str,
) -> List[RegimePerformanceSlice]:
    """
    Evaluates strategy performance separately in each of the four causal regimes
    (TRENDING, RANGING, HIGH_VOLATILITY, LOW_VOLATILITY).
    Bar return at step t is attributed strictly to the regime completed prior to bar t.
    """
    total_bars = len(bar_returns)
    bpy = _bars_per_year(timeframe, asset_class)
    tf_min = TIMEFRAME_MINUTES.get(timeframe, 60)

    slices: List[RegimePerformanceSlice] = []
    for reg in REGIME_CATEGORIES:
        idx_list = [i for i, r in enumerate(bar_regimes) if r == reg]
        reg_trades = [t for t in trades if t.entry_regime == reg]
        b_cnt = len(idx_list)
        pct_bars = round((b_cnt / total_bars) * 100.0, 2) if total_bars > 0 else 0.0

        if b_cnt == 0:
            slices.append(
                RegimePerformanceSlice(
                    regime=reg,
                    regime_label=REGIME_LABELS.get(reg, reg),
                    bar_count=0,
                    pct_bars=0.0,
                    entry_trades_count=0,
                    attributed_net_pnl=0.0,
                    attributed_return_pct=0.0,
                    metrics=BacktestMetrics(
                        sample_sufficient=False,
                        insufficiency_reason=f"No historical bars classified under {reg}.",
                    ),
                )
            )
            continue

        sub_rets = np.asarray([bar_returns[i] for i in idx_list], dtype=float)
        sub_pnls = [bar_pnls[i] for i in idx_list]
        sub_pos = np.asarray([bar_positions[i] for i in idx_list], dtype=float)
        sub_turn = np.asarray([bar_turnovers[i] for i in idx_list], dtype=float)
        sub_costs = sum(bar_costs[i] for i in idx_list)
        sub_ts = [bar_timestamps[i] for i in idx_list]

        # Compound isolated regime equity curve starting at initial_capital
        sub_eq = [initial_capital]
        for r in sub_rets:
            sub_eq.append(sub_eq[-1] * (1.0 + r))
        sub_eq = sub_eq[1:]
        sub_span_days = (b_cnt * tf_min) / 1440.0

        # Estimate trade attribution cleanly from trades entered in this regime
        attr_pnl = round(sum(sub_pnls), 2)
        attr_ret = round(((sub_eq[-1] / initial_capital) - 1.0) * 100.0, 4) if initial_capital > 0 else 0.0

        m, _, _ = compute_backtest_metrics(
            bar_returns=sub_rets,
            equities=sub_eq,
            timestamps=sub_ts,
            positions=sub_pos,
            turnovers=sub_turn,
            trades=reg_trades,
            initial_capital=initial_capital,
            timeframe=timeframe,
            asset_class=asset_class,
            span_days=sub_span_days,
            total_costs=sub_costs,
        )
        # Override total_return_pct/net_profit with true bar-attributed PnL when active bars < total
        slices.append(
            RegimePerformanceSlice(
                regime=reg,
                regime_label=REGIME_LABELS.get(reg, reg),
                bar_count=b_cnt,
                pct_bars=pct_bars,
                entry_trades_count=len(reg_trades),
                attributed_net_pnl=attr_pnl,
                attributed_return_pct=attr_ret,
                metrics=m,
            )
        )

    return slices
