"""
SignalFlow AI - Causal Execution Simulator
Simulates realistic bar-by-bar order fills with zero look-ahead bias:
  - Decisions made at bar t close fill at bar t+1 open
  - Conservative intrabar SL/TP ordering (stops prioritized on same-bar ambiguity)
  - Spread, slippage, proportional commission, and swap/financing deducted from equity
  - Strict separation between strategy signal logic and execution mechanics
"""

from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from src.backtesting.metrics import compute_backtest_metrics, compute_regime_performance_slices
from src.backtesting.models import (
    BacktestMetrics,
    BacktestRunConfig,
    ExecutionConfig,
    RegimePerformanceSlice,
    SimulatedTrade,
    StrategyDecision,
)
from src.backtesting.strategies import BaseStrategy, CausalBarContext, build_strategy
from src.forex_data.base import TIMEFRAME_MINUTES, ForexCandle
from src.market_regime.classifier import classify_regime_bar
from src.market_regime.features import (
    compute_causal_regime_features,
    parse_utc_timestamp,
    sanitize_chronological_candles,
)
from src.market_regime.models import RegimeConfig, RegimeFeatures
from src.quant_labs.validation.cost_simulator import CostConfig, TransactionCostSimulator


@dataclass
class SimulationOutput:
    status: str
    warnings: List[str]
    resolved_costs: Dict[str, Any]
    data_coverage: Dict[str, Any]
    overall_metrics: BacktestMetrics
    regime_performance: List[RegimePerformanceSlice]
    equity_curve: List[Dict[str, Any]]
    daily_pnl: List[Dict[str, Any]]
    drawdown_episodes: List[Dict[str, Any]]
    trades: List[SimulatedTrade]


def _compute_strategy_indicators(
    closes: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    fast_period: int,
    slow_period: int,
    breakout_lookback: int,
) -> Dict[str, np.ndarray]:
    """Computes strictly causal strategy indicators using indices <= i only."""
    n = len(closes)
    ema_fast = np.zeros(n, dtype=float)
    ema_slow = np.zeros(n, dtype=float)
    rsi = np.full(n, 50.0, dtype=float)
    bb_z = np.zeros(n, dtype=float)
    prior_high = np.zeros(n, dtype=float)
    prior_low = np.zeros(n, dtype=float)

    if n == 0:
        return {
            "ema_fast": ema_fast,
            "ema_slow": ema_slow,
            "rsi": rsi,
            "bb_z": bb_z,
            "prior_high": prior_high,
            "prior_low": prior_low,
        }

    af = 2.0 / float(max(2, fast_period) + 1)
    aslow = 2.0 / float(max(3, slow_period) + 1)
    ema_fast[0] = closes[0]
    ema_slow[0] = closes[0]

    # Wilder RSI (14)
    avg_gain = 0.0
    avg_loss = 0.0
    rsi_period = 14
    for i in range(1, n):
        ema_fast[i] = af * closes[i] + (1.0 - af) * ema_fast[i - 1]
        ema_slow[i] = aslow * closes[i] + (1.0 - aslow) * ema_slow[i - 1]

        chg = closes[i] - closes[i - 1]
        g = max(0.0, chg)
        l = max(0.0, -chg)
        if i <= rsi_period:
            avg_gain += g / rsi_period
            avg_loss += l / rsi_period
            if i == rsi_period:
                rs = avg_gain / max(avg_loss, 1e-12)
                rsi[i] = 100.0 - (100.0 / (1.0 + rs))
        else:
            avg_gain = (avg_gain * (rsi_period - 1) + g) / rsi_period
            avg_loss = (avg_loss * (rsi_period - 1) + l) / rsi_period
            rs = avg_gain / max(avg_loss, 1e-12)
            rsi[i] = 100.0 - (100.0 / (1.0 + rs))

    # Bollinger Z-score (20) & strictly prior channel highs/lows
    bb_w = 20
    for i in range(n):
        start_bb = max(0, i - bb_w + 1)
        win_c = closes[start_bb : i + 1]
        if len(win_c) >= 5:
            mu = float(np.mean(win_c))
            sd = float(np.std(win_c, ddof=1))
            bb_z[i] = ((closes[i] - mu) / sd) if sd > 1e-12 else 0.0

        if i >= breakout_lookback:
            prior_high[i] = float(np.max(highs[i - breakout_lookback : i]))
            prior_low[i] = float(np.min(lows[i - breakout_lookback : i]))

    return {
        "ema_fast": ema_fast,
        "ema_slow": ema_slow,
        "rsi": rsi,
        "bb_z": bb_z,
        "prior_high": prior_high,
        "prior_low": prior_low,
    }


class CausalExecutionSimulator:
    """
    Executes a BaseStrategy over chronological candles with strictly causal
    regimes, next-bar open execution, and configurable costs & position sizing.
    """

    def run(
        self,
        candles: Sequence[ForexCandle],
        symbol: str,
        asset_class: str,
        timeframe: str,
        strategy: BaseStrategy,
        execution: ExecutionConfig,
        regime_config: Optional[RegimeConfig] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> SimulationOutput:
        warnings: List[str] = []
        reg_cfg = regime_config or RegimeConfig()
        cost_cfg: CostConfig = TransactionCostSimulator.resolve_cost_config(
            symbol=symbol,
            spread_pips=execution.spread_pips,
            slippage_pips=execution.slippage_pips,
            commission_bps=execution.commission_bps,
            swap_daily_bps=execution.swap_daily_bps,
        )

        cleaned, incomplete_skipped, gap_count = sanitize_chronological_candles(candles, timeframe=timeframe)
        if incomplete_skipped > 0:
            warnings.append(f"Excluded {incomplete_skipped} incomplete or invalid OHLCV candle(s).")
        if gap_count > 0:
            warnings.append(f"Detected {gap_count} historical data gap(s) beyond normal session closures.")

        end_dt = parse_utc_timestamp(end_date) if end_date else None
        start_dt = parse_utc_timestamp(start_date) if start_date else None

        # Trim strictly beyond end_date so future candles beyond backtest end are never even touched
        if end_dt is not None:
            cleaned = [(dt, c, g) for dt, c, g in cleaned if dt <= end_dt]

        clean_candles = [c for _, c, _ in cleaned]
        n_clean = len(clean_candles)
        if n_clean < reg_cfg.min_history_bars + 4:
            warnings.append(
                f"Insufficient historical {timeframe} candles for {symbol}: {n_clean} clean bar(s) "
                f"(require >= {reg_cfg.min_history_bars + 4} for causal regime warmup + simulation)."
            )
            empty_m = BacktestMetrics(
                sample_sufficient=False,
                insufficiency_reason=warnings[-1],
            )
            return SimulationOutput(
                status="insufficient_data",
                warnings=warnings,
                resolved_costs=cost_cfg.to_dict(),
                data_coverage={
                    "symbol": symbol,
                    "asset_class": asset_class,
                    "timeframe": timeframe,
                    "total_candles": len(candles),
                    "clean_candles": n_clean,
                    "evaluated_bars": 0,
                    "warmup_bars": n_clean,
                    "incomplete_skipped": incomplete_skipped,
                    "gap_count": gap_count,
                    "start_timestamp": clean_candles[0].timestamp if clean_candles else None,
                    "end_timestamp": clean_candles[-1].timestamp if clean_candles else None,
                    "span_days": 0.0,
                },
                overall_metrics=empty_m,
                regime_performance=[],
                equity_curve=[],
                daily_pnl=[],
                drawdown_episodes=[],
                trades=[],
            )

        # Compute causal regimes and indicators over cleaned history
        feature_rows, _, _ = compute_causal_regime_features(
            candles=clean_candles,
            timeframe=timeframe,
            asset_class=asset_class,
            cfg=reg_cfg,
        )
        closes = np.asarray([float(c.close) for c in clean_candles], dtype=float)
        highs = np.asarray([float(c.high) for c in clean_candles], dtype=float)
        lows = np.asarray([float(c.low) for c in clean_candles], dtype=float)
        ind = _compute_strategy_indicators(
            closes=closes,
            highs=highs,
            lows=lows,
            fast_period=strategy.params.fast_period,
            slow_period=strategy.params.slow_period,
            breakout_lookback=strategy.params.breakout_lookback,
        )

        # Select post-warmup evaluation indices inside [start_date, end_date]
        eval_indices: List[int] = []
        bar_regimes: Dict[int, str] = {}
        bar_features: Dict[int, RegimeFeatures] = {}
        for i, (dt, _close_dt, feat) in enumerate(feature_rows):
            if feat is None:
                continue
            reg, _ = classify_regime_bar(feat, reg_cfg)
            bar_regimes[i] = reg
            bar_features[i] = feat
            if start_dt is not None and dt < start_dt:
                continue
            eval_indices.append(i)

        warmup_bars = n_clean - len(bar_regimes)
        if len(eval_indices) < 4:
            warnings.append(
                f"Only {len(eval_indices)} post-warmup bar(s) fall inside the requested window for {symbol} ({timeframe})."
            )
            empty_m = BacktestMetrics(sample_sufficient=False, insufficiency_reason=warnings[-1])
            return SimulationOutput(
                status="insufficient_data",
                warnings=warnings,
                resolved_costs=cost_cfg.to_dict(),
                data_coverage={
                    "symbol": symbol,
                    "asset_class": asset_class,
                    "timeframe": timeframe,
                    "total_candles": len(candles),
                    "clean_candles": n_clean,
                    "evaluated_bars": len(eval_indices),
                    "warmup_bars": warmup_bars,
                    "incomplete_skipped": incomplete_skipped,
                    "gap_count": gap_count,
                    "start_timestamp": clean_candles[eval_indices[0]].timestamp if eval_indices else None,
                    "end_timestamp": clean_candles[eval_indices[-1]].timestamp if eval_indices else None,
                    "span_days": 0.0,
                },
                overall_metrics=empty_m,
                regime_performance=[],
                equity_curve=[],
                daily_pnl=[],
                drawdown_episodes=[],
                trades=[],
            )

        # Execution accounting state
        tf_min = TIMEFRAME_MINUTES.get(timeframe, 60)
        half_spread_price = 0.5 * cost_cfg.spread_pips * cost_cfg.pip_size
        half_slippage_price = 0.5 * cost_cfg.slippage_pips * cost_cfg.pip_size
        price_impact = half_spread_price + half_slippage_price
        comm_rate = cost_cfg.commission_bps * 1e-4
        swap_bar_rate = (cost_cfg.swap_daily_bps * 1e-4) * (tf_min / 1440.0)

        cash_equity = float(execution.initial_capital)
        gross_cash_equity = float(execution.initial_capital)
        peak_equity = cash_equity
        halted_circuit_breaker = False

        # Open position tracker
        pos_dir = 0  # 0 flat, +1 long, -1 short
        entry_fill_price = 0.0
        entry_raw_price = 0.0
        quantity = 0.0
        notional = 0.0
        entry_idx = -1
        entry_signal_ts = ""
        entry_ts = ""
        entry_regime = ""
        entry_reason = ""
        entry_spread_cost = 0.0
        entry_slip_cost = 0.0
        entry_comm_cost = 0.0
        accrued_swap = 0.0
        sl_price: Optional[float] = None
        tp_price: Optional[float] = None
        initial_sl_price: Optional[float] = None
        initial_tp_price: Optional[float] = None
        trail_dist: Optional[float] = None
        trail_extreme = 0.0
        entry_allocated_cap = 0.0
        entry_indicators_snap: Dict[str, Any] = {}
        pending_decision: Optional[Tuple[StrategyDecision, str, int, RegimeFeatures]] = None

        trades: List[SimulatedTrade] = []
        equity_curve: List[Dict[str, Any]] = []
        sim_bar_returns: List[float] = []
        sim_bar_pnls: List[float] = []
        sim_bar_positions: List[float] = []
        sim_bar_turnovers: List[float] = []
        sim_bar_costs: List[float] = []
        sim_bar_regimes_entering: List[str] = []
        sim_bar_timestamps: List[str] = []
        total_costs_paid = 0.0

        prev_equity = cash_equity

        def _close_position(
            raw_exit_px: float,
            exit_candle_idx: int,
            exit_reason: str,
        ) -> float:
            nonlocal cash_equity, gross_cash_equity, pos_dir, total_costs_paid, initial_sl_price, initial_tp_price, entry_allocated_cap, entry_indicators_snap
            exit_c = clean_candles[exit_candle_idx]
            exit_reg = bar_regimes.get(exit_candle_idx, entry_regime)
            if pos_dir > 0:
                exit_fill = max(1e-8, raw_exit_px - price_impact)
                gross_pnl = (raw_exit_px - entry_raw_price) * quantity
            else:
                exit_fill = raw_exit_px + price_impact
                gross_pnl = (entry_raw_price - raw_exit_px) * quantity

            exit_spread = half_spread_price * quantity
            exit_slip = half_slippage_price * quantity
            exit_notional = exit_fill * quantity
            exit_comm = exit_notional * comm_rate

            total_spread = entry_spread_cost + exit_spread
            total_slip = entry_slip_cost + exit_slip
            total_comm = entry_comm_cost + exit_comm
            total_swap = accrued_swap
            t_cost = total_spread + total_slip + total_comm + total_swap

            # Actual net PnL computed directly from entry/exit fill prices - commission - swap
            if pos_dir > 0:
                fill_pnl = (exit_fill - entry_fill_price) * quantity
            else:
                fill_pnl = (entry_fill_price - exit_fill) * quantity
            net_pnl = fill_pnl - total_comm - total_swap

            cash_equity += fill_pnl - exit_comm - total_swap
            gross_cash_equity += gross_pnl
            total_costs_paid += exit_spread + exit_slip + exit_comm + total_swap

            hold_bars = max(1, exit_candle_idx - entry_idx)
            ent_dt = parse_utc_timestamp(entry_ts)
            ext_dt = parse_utc_timestamp(exit_c.timestamp)
            hold_mins = (
                round(max(0.0, (ext_dt - ent_dt).total_seconds() / 60.0), 2)
                if (ent_dt and ext_dt)
                else float(hold_bars * tf_min)
            )
            ret_pct = (net_pnl / max(notional, 1e-9)) * 100.0

            trades.append(
                SimulatedTrade(
                    trade_id=len(trades) + 1,
                    symbol=symbol,
                    direction="LONG" if pos_dir > 0 else "SHORT",
                    signal_timestamp=entry_signal_ts,
                    entry_timestamp=entry_ts,
                    exit_timestamp=exit_c.timestamp,
                    entry_price=round(entry_raw_price, 6),
                    exit_price=round(raw_exit_px, 6),
                    entry_fill_price=round(entry_fill_price, 6),
                    exit_fill_price=round(exit_fill, 6),
                    quantity=round(quantity, 6),
                    notional_value=round(notional, 2),
                    entry_regime=entry_regime,
                    exit_regime=exit_reg,
                    entry_reason=entry_reason,
                    exit_reason=exit_reason,
                    holding_bars=hold_bars,
                    holding_minutes=hold_mins,
                    gross_pnl=round(gross_pnl, 2),
                    spread_cost=round(total_spread, 2),
                    slippage_cost=round(total_slip, 2),
                    commission_cost=round(total_comm, 2),
                    swap_cost=round(total_swap, 2),
                    total_cost=round(t_cost, 2),
                    net_pnl=round(net_pnl, 2),
                    return_pct=round(ret_pct, 4),
                    initial_capital=round(float(execution.initial_capital), 2),
                    allocated_capital=round(entry_allocated_cap, 2) if entry_allocated_cap > 0 else round(notional, 2),
                    initial_stop_loss=round(initial_sl_price, 6) if initial_sl_price is not None else None,
                    initial_take_profit=round(initial_tp_price, 6) if initial_tp_price is not None else None,
                    trailing_stop_distance=round(trail_dist, 6) if trail_dist is not None else None,
                    entry_indicators=dict(entry_indicators_snap),
                )
            )
            pos_dir = 0
            initial_sl_price = None
            initial_tp_price = None
            entry_allocated_cap = 0.0
            entry_indicators_snap = {}
            return exit_spread + exit_slip + exit_comm + total_swap

        for s_idx, ci in enumerate(eval_indices):
            c = clean_candles[ci]
            reg = bar_regimes[ci]
            feat = bar_features[ci]
            entering_reg = bar_regimes.get(eval_indices[s_idx - 1], reg) if s_idx > 0 else reg

            bar_turnover = 0.0
            bar_cost = 0.0

            # 1. Execute pending signal decided at prior bar's close at THIS bar's OPEN
            if pending_decision is not None:
                dec, sig_ts, sig_idx, sig_feat = pending_decision
                pending_decision = None
                sig_reg = bar_regimes.get(sig_idx, reg)

                if dec.action == "EXIT" and pos_dir != 0:
                    bar_cost += _close_position(float(c.open), ci, dec.reason or "strategy_exit")
                    bar_turnover += 1.0
                elif dec.action in ("ENTER_LONG", "ENTER_SHORT") and pos_dir == 0 and not halted_circuit_breaker:
                    if execution.allow_short or dec.action == "ENTER_LONG":
                        pos_dir = 1 if dec.action == "ENTER_LONG" else -1
                        entry_raw_price = float(c.open)
                        entry_fill_price = (
                            entry_raw_price + price_impact
                            if pos_dir > 0
                            else max(1e-8, entry_raw_price - price_impact)
                        )
                        # Position sizing based strictly on current available cash_equity
                        if execution.sizing_mode == "volatility_scaled" and sig_feat.atr_norm and sig_feat.atr_norm > 1e-6:
                            vol_factor = 0.005 / float(sig_feat.atr_norm)
                            alloc = min(execution.max_position_pct, max(0.02, execution.position_size_pct * vol_factor * dec.size_scale))
                        else:
                            alloc = min(execution.max_position_pct, max(0.01, execution.position_size_pct * dec.size_scale))

                        if cash_equity > 0:
                            notional = cash_equity * alloc
                            quantity = notional / entry_fill_price
                            entry_spread_cost = half_spread_price * quantity
                            entry_slip_cost = half_slippage_price * quantity
                            entry_comm_cost = notional * comm_rate
                            accrued_swap = 0.0

                            cash_equity -= entry_comm_cost
                            total_costs_paid += entry_spread_cost + entry_slip_cost + entry_comm_cost
                            bar_cost += entry_spread_cost + entry_slip_cost + entry_comm_cost
                            bar_turnover += 1.0

                            entry_idx = ci
                            entry_signal_ts = sig_ts
                            entry_ts = c.timestamp
                            entry_regime = sig_reg
                            entry_reason = dec.reason
                            entry_allocated_cap = notional
                            entry_indicators_snap = {
                                "adx": round(float(sig_feat.adx), 3) if sig_feat.adx is not None else None,
                                "atr": round(float(sig_feat.atr), 6) if sig_feat.atr is not None else None,
                                "atr_norm": round(float(sig_feat.atr_norm), 6) if sig_feat.atr_norm is not None else None,
                                "ma_slope_norm": round(float(sig_feat.ma_slope_norm), 6) if sig_feat.ma_slope_norm is not None else None,
                                "efficiency_ratio": round(float(sig_feat.efficiency_ratio), 4) if sig_feat.efficiency_ratio is not None else None,
                                "vol_percentile": round(float(sig_feat.vol_percentile) * 100.0, 2) if sig_feat.vol_percentile is not None else None,
                                "ema_fast": round(float(ind["ema_fast"][sig_idx]), 6) if ind["ema_fast"][sig_idx] is not None else None,
                                "ema_slow": round(float(ind["ema_slow"][sig_idx]), 6) if ind["ema_slow"][sig_idx] is not None else None,
                                "rsi_14": round(float(ind["rsi"][sig_idx]), 2) if ind["rsi"][sig_idx] is not None else None,
                                "bb_zscore": round(float(ind["bb_z"][sig_idx]), 3) if ind["bb_z"][sig_idx] is not None else None,
                                "prior_high": round(float(ind["prior_high"][sig_idx]), 6) if ind["prior_high"][sig_idx] is not None else None,
                                "prior_low": round(float(ind["prior_low"][sig_idx]), 6) if ind["prior_low"][sig_idx] is not None else None,
                            }
                            trail_extreme = entry_fill_price
                            trail_dist = dec.trailing_stop_distance

                            if dec.stop_loss_distance:
                                sl_price = (
                                    entry_fill_price - dec.stop_loss_distance
                                    if pos_dir > 0
                                    else entry_fill_price + dec.stop_loss_distance
                                )
                            else:
                                sl_price = None

                            if dec.take_profit_distance:
                                tp_price = (
                                    entry_fill_price + dec.take_profit_distance
                                    if pos_dir > 0
                                    else entry_fill_price - dec.take_profit_distance
                                )
                            else:
                                tp_price = None

                            initial_sl_price = sl_price
                            initial_tp_price = tp_price
                        else:
                            pos_dir = 0

            # 2. Intrabar conservative SL / TP / Trailing Stop checks if open
            if pos_dir != 0:
                if trail_dist is not None:
                    if pos_dir > 0:
                        trail_extreme = max(trail_extreme, float(c.high))
                        dyn_sl = trail_extreme - trail_dist
                        sl_price = max(sl_price, dyn_sl) if sl_price is not None else dyn_sl
                    else:
                        trail_extreme = min(trail_extreme, float(c.low))
                        dyn_sl = trail_extreme + trail_dist
                        sl_price = min(sl_price, dyn_sl) if sl_price is not None else dyn_sl

                exit_triggered: Optional[Tuple[float, str]] = None
                if pos_dir > 0:
                    if sl_price is not None and float(c.open) <= sl_price:
                        exit_triggered = (float(c.open), "stop_loss_gap")
                    elif tp_price is not None and float(c.open) >= tp_price:
                        exit_triggered = (float(c.open), "take_profit_gap")
                    elif sl_price is not None and float(c.low) <= sl_price:
                        # Conservative: SL checked before TP if both touched inside same candle
                        exit_triggered = (sl_price, "stop_loss")
                    elif tp_price is not None and float(c.high) >= tp_price:
                        exit_triggered = (tp_price, "take_profit")
                else:
                    if sl_price is not None and float(c.open) >= sl_price:
                        exit_triggered = (float(c.open), "stop_loss_gap")
                    elif tp_price is not None and float(c.open) <= tp_price:
                        exit_triggered = (float(c.open), "take_profit_gap")
                    elif sl_price is not None and float(c.high) >= sl_price:
                        exit_triggered = (sl_price, "stop_loss")
                    elif tp_price is not None and float(c.low) <= tp_price:
                        exit_triggered = (tp_price, "take_profit")

                if exit_triggered is not None:
                    raw_px, ex_reason = exit_triggered
                    bar_cost += _close_position(raw_px, ci, ex_reason)
                    bar_turnover += 1.0
                else:
                    # Position survives bar -> accrue swap financing
                    bar_swap = notional * swap_bar_rate
                    accrued_swap += bar_swap
                    bar_cost += bar_swap

            # 3. Close any remaining position cleanly at final bar close
            is_last_bar = (s_idx == len(eval_indices) - 1)
            if is_last_bar and pos_dir != 0:
                bar_cost += _close_position(float(c.close), ci, "end_of_period_close")
                bar_turnover += 1.0

            # 4. Mark-to-market equity at bar close
            if pos_dir > 0:
                unrealized = (float(c.close) - entry_fill_price) * quantity - accrued_swap
                mtm_equity = cash_equity + unrealized
            elif pos_dir < 0:
                unrealized = (entry_fill_price - float(c.close)) * quantity - accrued_swap
                mtm_equity = cash_equity + unrealized
            else:
                mtm_equity = cash_equity

            peak_equity = max(peak_equity, mtm_equity)
            dd_abs = max(0.0, peak_equity - mtm_equity)
            dd_pct = (dd_abs / peak_equity) * 100.0 if peak_equity > 1e-12 else 0.0

            bar_pnl = mtm_equity - prev_equity
            bar_ret = (bar_pnl / prev_equity) if prev_equity > 1e-9 else 0.0
            prev_equity = mtm_equity

            sim_bar_returns.append(bar_ret)
            sim_bar_pnls.append(bar_pnl)
            sim_bar_positions.append(float(pos_dir))
            sim_bar_turnovers.append(bar_turnover)
            sim_bar_costs.append(bar_cost)
            sim_bar_regimes_entering.append(entering_reg)
            sim_bar_timestamps.append(c.timestamp)

            equity_curve.append(
                {
                    "timestamp": c.timestamp,
                    "equity": round(mtm_equity, 2),
                    "gross_equity": round(gross_cash_equity, 2),
                    "drawdown_pct": round(-dd_pct, 4),
                    "drawdown_abs": round(-dd_abs, 2),
                    "regime": reg,
                    "position_dir": pos_dir,
                    "close": round(float(c.close), 6),
                }
            )

            # 5. Risk circuit-breaker & strategy decision at bar close (to fill at NEXT bar open)
            if not is_last_bar:
                if execution.max_drawdown_limit_pct is not None and dd_pct >= execution.max_drawdown_limit_pct:
                    if not halted_circuit_breaker:
                        warnings.append(
                            f"Max drawdown risk limit ({execution.max_drawdown_limit_pct:.1f}%) triggered at {c.timestamp}; halted new entries."
                        )
                    halted_circuit_breaker = True
                    if pos_dir != 0:
                        pending_decision = (
                            StrategyDecision(action="EXIT", reason="risk_max_drawdown_limit"),
                            c.timestamp,
                            ci,
                            feat,
                        )
                else:
                    ctx = CausalBarContext(
                        bar_index=ci,
                        total_bars_seen=ci + 1,
                        timestamp=c.timestamp,
                        open=float(c.open),
                        high=float(c.high),
                        low=float(c.low),
                        close=float(c.close),
                        regime=reg,
                        adx=feat.adx,
                        atr=feat.atr,
                        atr_norm=feat.atr_norm,
                        ma_slope_norm=feat.ma_slope_norm,
                        efficiency_ratio=feat.efficiency_ratio,
                        vol_percentile=feat.vol_percentile,
                        ema_fast=float(ind["ema_fast"][ci]),
                        ema_slow=float(ind["ema_slow"][ci]),
                        prev_ema_fast=float(ind["ema_fast"][max(0, ci - 1)]),
                        prev_ema_slow=float(ind["ema_slow"][max(0, ci - 1)]),
                        rsi_14=float(ind["rsi"][ci]),
                        bb_zscore=float(ind["bb_z"][ci]),
                        prior_high=float(ind["prior_high"][ci]),
                        prior_low=float(ind["prior_low"][ci]),
                        position_dir=pos_dir,
                        holding_bars=(ci - entry_idx) if pos_dir != 0 else 0,
                        allow_short=execution.allow_short,
                    )
                    dec = strategy.on_bar(ctx)
                    if dec.action != "HOLD":
                        pending_decision = (dec, c.timestamp, ci, feat)

        start_ts = sim_bar_timestamps[0]
        end_ts = sim_bar_timestamps[-1]
        s_dt = parse_utc_timestamp(start_ts)
        e_dt = parse_utc_timestamp(end_ts)
        span_days = max(0.0, (e_dt - s_dt).total_seconds() / 86400.0) if (s_dt and e_dt) else 0.0

        equities_only = [pt["equity"] for pt in equity_curve]
        overall_metrics, daily_pnl, episodes = compute_backtest_metrics(
            bar_returns=sim_bar_returns,
            equities=equities_only,
            timestamps=sim_bar_timestamps,
            positions=sim_bar_positions,
            turnovers=sim_bar_turnovers,
            trades=trades,
            initial_capital=execution.initial_capital,
            timeframe=timeframe,
            asset_class=asset_class,
            span_days=span_days,
            total_costs=total_costs_paid,
        )
        if not overall_metrics.sample_sufficient and overall_metrics.insufficiency_reason:
            warnings.append(overall_metrics.insufficiency_reason)
        if span_days < 30.0:
            warnings.append(
                f"Test span is {span_days:.1f} days (< 30 days): annualized CAGR is suppressed to prevent misleading extrapolation."
            )

        regime_perf = compute_regime_performance_slices(
            bar_regimes=sim_bar_regimes_entering,
            bar_returns=sim_bar_returns,
            bar_pnls=sim_bar_pnls,
            bar_positions=sim_bar_positions,
            bar_turnovers=sim_bar_turnovers,
            bar_costs=sim_bar_costs,
            bar_timestamps=sim_bar_timestamps,
            trades=trades,
            initial_capital=execution.initial_capital,
            timeframe=timeframe,
            asset_class=asset_class,
        )

        return SimulationOutput(
            status="completed",
            warnings=warnings,
            resolved_costs=cost_cfg.to_dict(),
            data_coverage={
                "symbol": symbol,
                "asset_class": asset_class,
                "timeframe": timeframe,
                "total_candles": len(candles),
                "clean_candles": n_clean,
                "evaluated_bars": len(eval_indices),
                "warmup_bars": warmup_bars,
                "incomplete_skipped": incomplete_skipped,
                "gap_count": gap_count,
                "start_timestamp": start_ts,
                "end_timestamp": end_ts,
                "span_days": round(span_days, 2),
            },
            overall_metrics=overall_metrics,
            regime_performance=regime_perf,
            equity_curve=equity_curve,
            daily_pnl=daily_pnl,
            drawdown_episodes=episodes,
            trades=trades,
        )
