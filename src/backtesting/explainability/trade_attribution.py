"""
SignalFlow AI - Per-Trade PnL Decomposition, MFE/MAE, and Causal Entry Evidence Builder
Guarantees exact cost reconciliation without double-counting, strictly causal pre-entry
indicator reconstruction, real-candle MFE/MAE computation, and explicit intrabar ambiguity.
"""

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from src.backtesting.explainability.models import (
    ExitCategory,
    TradeAttribution,
    TradeEntryEvidence,
    TradeExitAnalysis,
    TradeMovementMetrics,
    TradePricePathPoint,
)
from src.backtesting.models import BacktestRunConfig, SimulatedTrade
from src.forex_data.base import ForexCandle, TIMEFRAME_MINUTES
from src.market_regime.features import (
    compute_causal_regime_features,
    parse_utc_timestamp,
)
from src.market_regime.models import RegimeConfig, RegimeFeatures


def classify_outcome(net_pnl: float, eps: float = 1e-6) -> str:
    if net_pnl > eps:
        return "WIN"
    if net_pnl < -eps:
        return "LOSS"
    return "BREAKEVEN"


def classify_exit_category(
    raw_exit_reason: str,
    trailing_stop_activated: bool = False,
) -> ExitCategory:
    r = (raw_exit_reason or "").strip().lower()
    if "circuit_breaker" in r or "risk_halt" in r or "max_drawdown" in r:
        return "risk_circuit_breaker"
    if "trailing" in r or (trailing_stop_activated and r in ("stop_loss", "stop_loss_gap")):
        return "trailing_stop"
    if "stop_loss" in r or r == "sl":
        return "stop_loss"
    if "take_profit" in r or r == "tp":
        return "take_profit"
    if "time_exit" in r or "max_holding" in r or "holding_limit" in r or "expired" in r:
        return "time_based_exit"
    if "end_of_period" in r or "end_of_test" in r:
        return "end_of_test"
    if (
        "strategy" in r
        or "reversal" in r
        or "cross" in r
        or "rsi" in r
        or "zscore" in r
        or "regime" in r
        or "breakout" in r
        or "signal" in r
        or "overbought" in r
        or "oversold" in r
    ):
        return "strategy_reversal"
    return "other"


def _is_valid_candle(c: ForexCandle) -> bool:
    vals = (float(c.open), float(c.high), float(c.low), float(c.close))
    if any(not math.isfinite(v) or v <= 0.0 for v in vals):
        return False
    if vals[1] < vals[2]:  # high < low
        return False
    return True


def build_trade_attribution(
    run_id: str,
    strategy_type: str,
    timeframe: str,
    trade: SimulatedTrade,
) -> TradeAttribution:
    """
    Decomposes gross PnL, spread, slippage, commission, swap, and other explicit costs.
    Never double-counts spread/slippage embedded into entry/exit fill prices:
    Gross PnL reflects raw price excursion (direction-adjusted), while Net PnL reflects
    actual net cash change = Gross PnL - Total Costs (with rounding residual disclosed).
    """
    gross_pnl = round(float(trade.gross_pnl), 2)
    spread = round(float(trade.spread_cost), 2)
    slip = round(float(trade.slippage_cost), 2)
    comm = round(float(trade.commission_cost), 2)
    swap = round(float(trade.swap_cost), 2)
    total_cost = round(float(trade.total_cost), 2)
    component_sum = round(spread + slip + comm + swap, 2)
    other_costs = round(max(0.0, total_cost - component_sum), 2) if abs(total_cost - component_sum) > 0.02 else 0.0

    net_pnl = round(float(trade.net_pnl), 2)
    implied_net = round(gross_pnl - total_cost, 2)
    recon_diff = round(net_pnl - implied_net, 4)
    # 2-decimal independent rounding across gross/costs/net can introduce up to $0.03 residual
    reconciled_exactly = abs(recon_diff) <= 0.03

    notional = max(float(trade.notional_value), 1e-9)
    gross_ret_pct = round((gross_pnl / notional) * 100.0, 4) if float(trade.notional_value) > 0 else None
    cost_pct_gross = (
        round((total_cost / abs(gross_pnl)) * 100.0, 2) if abs(gross_pnl) > 1e-6 else None
    )
    cost_pct_notional = round((total_cost / notional) * 100.0, 4) if float(trade.notional_value) > 0 else 0.0
    flipped = gross_pnl > 0.0 and net_pnl <= 0.0 and total_cost > 0.0

    return TradeAttribution(
        run_id=run_id,
        trade_id=trade.trade_id,
        symbol=trade.symbol,
        strategy_type=strategy_type,
        timeframe=timeframe,
        direction=trade.direction,
        gross_pnl=gross_pnl,
        spread_cost=spread,
        slippage_cost=slip,
        commission_cost=comm,
        swap_cost=swap,
        other_costs=other_costs,
        total_cost=total_cost,
        net_pnl=net_pnl,
        return_pct=round(float(trade.return_pct), 4),
        gross_return_pct=gross_ret_pct,
        cost_pct_of_gross_abs=cost_pct_gross,
        cost_pct_of_notional=cost_pct_notional,
        flipped_positive_to_negative_by_costs=flipped,
        reconciliation_diff=recon_diff,
        reconciled_exactly=reconciled_exactly,
    )


def prepare_causal_indicator_context(
    candles: Sequence[ForexCandle],
    cfg: BacktestRunConfig,
    asset_class: str = "FOREX",
) -> Dict[str, Any]:
    """
    Precomputes causal regime features + strategy indicators once per run over stored clean
    candles strictly from historical bar indices <= t, enabling deterministic explainability
    both for fresh runs and legacy backtests lacking persisted entry_indicators.
    """
    from src.backtesting.simulator import _compute_strategy_indicators

    clean = sorted([c for c in candles if _is_valid_candle(c)], key=lambda c: c.timestamp)
    incomplete_count = len(candles) - len(clean)
    if len(clean) < 10:
        return {
            "clean_candles": clean,
            "incomplete_count": incomplete_count,
            "ts_to_idx": {c.timestamp: i for i, c in enumerate(clean)},
            "feature_rows": [],
            "ind": {},
            "reg_cfg": cfg.regime_config,
        }

    reg_cfg = cfg.regime_config if isinstance(cfg.regime_config, RegimeConfig) else RegimeConfig()
    closes = np.asarray([float(c.close) for c in clean], dtype=float)
    highs = np.asarray([float(c.high) for c in clean], dtype=float)
    lows = np.asarray([float(c.low) for c in clean], dtype=float)

    feature_rows, _, _ = compute_causal_regime_features(
        candles=clean,
        timeframe=cfg.timeframe,
        asset_class=asset_class,
        cfg=reg_cfg,
    )
    ind = _compute_strategy_indicators(
        closes=closes,
        highs=highs,
        lows=lows,
        fast_period=cfg.parameters.fast_period,
        slow_period=cfg.parameters.slow_period,
        breakout_lookback=cfg.parameters.breakout_lookback,
    )
    return {
        "clean_candles": clean,
        "incomplete_count": incomplete_count,
        "ts_to_idx": {c.timestamp: i for i, c in enumerate(clean)},
        "feature_rows": feature_rows,
        "ind": ind,
        "reg_cfg": reg_cfg,
    }


def build_trade_entry_evidence(
    trade: SimulatedTrade,
    causal_ctx: Optional[Dict[str, Any]] = None,
) -> TradeEntryEvidence:
    """
    Builds causal entry evidence strictly at or before trade decision time.
    Uses persisted simulation snapshot first; falls back to reconstructed causal context
    at signal_timestamp for legacy runs without persisted entry_indicators.
    """
    snap = dict(trade.entry_indicators or {})
    source = "simulation_snapshot" if snap else "unavailable"

    if not snap and causal_ctx and causal_ctx.get("ts_to_idx"):
        ts_to_idx: Dict[str, int] = causal_ctx["ts_to_idx"]
        sig_idx = ts_to_idx.get(trade.signal_timestamp)
        if sig_idx is None and trade.entry_timestamp in ts_to_idx:
            ent_i = ts_to_idx[trade.entry_timestamp]
            if ent_i > 0:
                sig_idx = ent_i - 1
        if sig_idx is not None and sig_idx < len(causal_ctx.get("feature_rows", [])):
            _dt, _cdt, feat = causal_ctx["feature_rows"][sig_idx]
            ind = causal_ctx.get("ind", {})
            if isinstance(feat, RegimeFeatures):
                snap = {
                    "adx": round(float(feat.adx), 3) if feat.adx is not None else None,
                    "atr": round(float(feat.atr), 6) if feat.atr is not None else None,
                    "atr_norm": round(float(feat.atr_norm), 6) if feat.atr_norm is not None else None,
                    "ma_slope_norm": round(float(feat.ma_slope_norm), 6) if feat.ma_slope_norm is not None else None,
                    "efficiency_ratio": round(float(feat.efficiency_ratio), 4) if feat.efficiency_ratio is not None else None,
                    "vol_percentile": round(float(feat.vol_percentile) * 100.0, 2) if feat.vol_percentile is not None else None,
                    "ema_fast": round(float(ind["ema_fast"][sig_idx]), 6) if ind.get("ema_fast") is not None and ind["ema_fast"][sig_idx] is not None else None,
                    "ema_slow": round(float(ind["ema_slow"][sig_idx]), 6) if ind.get("ema_slow") is not None and ind["ema_slow"][sig_idx] is not None else None,
                    "rsi_14": round(float(ind["rsi"][sig_idx]), 2) if ind.get("rsi") is not None and ind["rsi"][sig_idx] is not None else None,
                    "bb_zscore": round(float(ind["bb_z"][sig_idx]), 3) if ind.get("bb_z") is not None and ind["bb_z"][sig_idx] is not None else None,
                    "prior_high": round(float(ind["prior_high"][sig_idx]), 6) if ind.get("prior_high") is not None and ind["prior_high"][sig_idx] is not None else None,
                    "prior_low": round(float(ind["prior_low"][sig_idx]), 6) if ind.get("prior_low") is not None and ind["prior_low"][sig_idx] is not None else None,
                }
                source = "reconstructed_causal_candles"

    adx = _opt_float(snap.get("adx"))
    atr = _opt_float(snap.get("atr"))
    atr_norm = _opt_float(snap.get("atr_norm"))
    rsi_14 = _opt_float(snap.get("rsi_14"))
    bb_z = _opt_float(snap.get("bb_zscore"))
    slope = _opt_float(snap.get("ma_slope_norm"))
    eff = _opt_float(snap.get("efficiency_ratio"))
    vol_pct = _opt_float(snap.get("vol_percentile"))
    ema_fast = _opt_float(snap.get("ema_fast"))
    ema_slow = _opt_float(snap.get("ema_slow"))
    prior_high = _opt_float(snap.get("prior_high"))
    prior_low = _opt_float(snap.get("prior_low"))

    trend_dir: Optional[str] = None
    ma_align: Optional[str] = None
    if ema_fast is not None and ema_slow is not None:
        if ema_fast > ema_slow * 1.00001 and (slope is None or slope >= 0):
            ma_align = "BULLISH_STACK"
        elif ema_fast < ema_slow * 0.99999 and (slope is None or slope <= 0):
            ma_align = "BEARISH_STACK"
        else:
            ma_align = "MIXED"

    if slope is not None or ema_fast is not None:
        bull_votes = int(slope is not None and slope > 0.0001) + int(
            ema_fast is not None and ema_slow is not None and ema_fast > ema_slow
        )
        bear_votes = int(slope is not None and slope < -0.0001) + int(
            ema_fast is not None and ema_slow is not None and ema_fast < ema_slow
        )
        if bull_votes > bear_votes:
            trend_dir = "BULLISH"
        elif bear_votes > bull_votes:
            trend_dir = "BEARISH"
        else:
            trend_dir = "NEUTRAL"

    aligned: Optional[bool] = None
    if trend_dir in ("BULLISH", "BEARISH"):
        aligned = (trade.direction == "LONG" and trend_dir == "BULLISH") or (
            trade.direction == "SHORT" and trend_dir == "BEARISH"
        )

    evidence_available = any(
        v is not None for v in (adx, atr, atr_norm, rsi_14, bb_z, slope, ema_fast, vol_pct)
    )

    return TradeEntryEvidence(
        signal_timestamp=trade.signal_timestamp,
        entry_timestamp=trade.entry_timestamp,
        entry_regime=trade.entry_regime,
        entry_reason=trade.entry_reason,
        evidence_available=evidence_available,
        evidence_source=source,
        trend_direction=trend_dir,  # type: ignore[arg-type]
        entry_aligned_with_trend=aligned,
        ma_alignment=ma_align,  # type: ignore[arg-type]
        adx=adx,
        atr=atr,
        atr_norm=atr_norm,
        rsi_14=rsi_14,
        bb_zscore=bb_z,
        ma_slope_norm=slope,
        efficiency_ratio=eff,
        volatility_percentile=vol_pct,
        ema_fast=ema_fast,
        ema_slow=ema_slow,
        prior_high=prior_high,
        prior_low=prior_low,
        entry_price=round(float(trade.entry_price), 6),
        entry_fill_price=round(float(trade.entry_fill_price), 6),
        initial_stop_loss=trade.initial_stop_loss,
        initial_take_profit=trade.initial_take_profit,
        trailing_stop_distance=trade.trailing_stop_distance,
        allocated_capital=trade.allocated_capital if trade.allocated_capital is not None else trade.notional_value,
        initial_capital=trade.initial_capital,
    )


def build_trade_movement_and_path(
    trade: SimulatedTrade,
    timeframe: str,
    candles: Optional[Sequence[ForexCandle]] = None,
    causal_ctx: Optional[Dict[str, Any]] = None,
) -> Tuple[TradeMovementMetrics, List[TradePricePathPoint]]:
    """
    Computes MFE, MAE, time-to-excursion, profit giveback, and real historical price path
    between [entry_timestamp, exit_timestamp]. Handles zero-duration trades, missing candles,
    incomplete bars, and explicitly discloses OHLC intrabar sequence ambiguity.
    """
    if causal_ctx is not None:
        clean = causal_ctx.get("clean_candles", [])
        ts_to_idx = causal_ctx.get("ts_to_idx", {})
    elif candles:
        clean = sorted([c for c in candles if _is_valid_candle(c)], key=lambda c: c.timestamp)
        ts_to_idx = {c.timestamp: i for i, c in enumerate(clean)}
    else:
        clean = []
        ts_to_idx = {}

    if not clean:
        return (
            TradeMovementMetrics(
                path_available=False,
                expected_bars=max(1, int(trade.holding_bars)),
                missing_candle_bars=max(1, int(trade.holding_bars)),
                ambiguity_note="Historical OHLCV candles for this run window are not stored locally; excursion path unavailable.",
            ),
            [],
        )

    ent_i = ts_to_idx.get(trade.entry_timestamp)
    ext_i = ts_to_idx.get(trade.exit_timestamp)

    # Fallback binary search by timestamp string / parsed datetime if exact string misses
    if ent_i is None or ext_i is None:
        ent_dt = parse_utc_timestamp(trade.entry_timestamp)
        ext_dt = parse_utc_timestamp(trade.exit_timestamp)
        window_candles = [
            c
            for c in clean
            if (ent_dt is None or (parse_utc_timestamp(c.timestamp) or ent_dt) >= ent_dt)
            and (ext_dt is None or (parse_utc_timestamp(c.timestamp) or ext_dt) <= ext_dt)
        ]
    else:
        lo_i = min(ent_i, ext_i)
        hi_i = max(ent_i, ext_i)
        window_candles = clean[lo_i : hi_i + 1]

    if not window_candles:
        return (
            TradeMovementMetrics(
                path_available=False,
                expected_bars=max(1, int(trade.holding_bars)),
                missing_candle_bars=max(1, int(trade.holding_bars)),
                ambiguity_note="No matching clean candles found between entry and exit timestamps.",
            ),
            [],
        )

    raw_exit_r = (trade.raw_exit_reason if hasattr(trade, "raw_exit_reason") else trade.exit_reason) or ""
    low_r = raw_exit_r.lower()
    exited_at_exit_bar_open = (
        low_r.endswith("_gap")
        or "strategy_exit" in low_r
        or "reversal" in low_r
        or "cross" in low_r
        or "rsi" in low_r
        or "zscore" in low_r
        or "regime" in low_r
        or "breakout" in low_r
    )

    ref_entry = float(trade.entry_price) if float(trade.entry_price) > 0 else float(trade.entry_fill_price)
    if ref_entry <= 0:
        return TradeMovementMetrics(path_available=False), []

    is_long = trade.direction == "LONG"
    ent_dt = parse_utc_timestamp(trade.entry_timestamp)
    tf_min = TIMEFRAME_MINUTES.get(timeframe, 15)

    best_fav_px = ref_entry
    best_fav_abs = 0.0
    best_fav_ts = trade.entry_timestamp
    best_fav_bar_offset = 0

    worst_adv_px = ref_entry
    worst_adv_abs = 0.0
    worst_adv_ts = trade.entry_timestamp
    worst_adv_bar_offset = 0

    intrabar_ambiguous = False
    path_points: List[TradePricePathPoint] = []
    n_win = len(window_candles)

    for offset, c in enumerate(window_candles):
        o = float(c.open)
        h = float(c.high)
        l = float(c.low)
        cl = float(c.close)
        path_points.append(
            TradePricePathPoint(
                timestamp=c.timestamp,
                bar_index=offset,
                open=round(o, 6),
                high=round(h, 6),
                low=round(l, 6),
                close=round(cl, 6),
                is_entry_bar=(offset == 0),
                is_exit_bar=(offset == n_win - 1),
            )
        )

        # Avoid post-exit intrabar bias when position actually exited at exit candle's OPEN
        if offset == n_win - 1 and offset > 0 and exited_at_exit_bar_open:
            bar_hi = o
            bar_lo = o
        elif offset == n_win - 1 and offset == 0 and exited_at_exit_bar_open:
            bar_hi = o
            bar_lo = o
        else:
            bar_hi = h
            bar_lo = l

        if bar_hi > bar_lo:
            # Standard OHLC cannot distinguish whether high or low occurred first within a single candle
            if (is_long and bar_hi > ref_entry and bar_lo < ref_entry) or (
                not is_long and bar_lo < ref_entry and bar_hi > ref_entry
            ):
                intrabar_ambiguous = True

        if is_long:
            fav_px = max(bar_hi, ref_entry)
            fav_move = max(0.0, fav_px - ref_entry)
            adv_px = min(bar_lo, ref_entry)
            adv_move = max(0.0, ref_entry - adv_px)
        else:
            fav_px = min(bar_lo, ref_entry)
            fav_move = max(0.0, ref_entry - fav_px)
            adv_px = max(bar_hi, ref_entry)
            adv_move = max(0.0, adv_px - ref_entry)

        if fav_move >= best_fav_abs:
            best_fav_abs = fav_move
            best_fav_px = fav_px
            best_fav_ts = c.timestamp
            best_fav_bar_offset = offset

        if adv_move >= worst_adv_abs:
            worst_adv_abs = adv_move
            worst_adv_px = adv_px
            worst_adv_ts = c.timestamp
            worst_adv_bar_offset = offset

    qty = float(trade.quantity) if float(trade.quantity) > 0 else 0.0
    mfe_abs_usd = round(best_fav_abs * qty, 2) if qty > 0 else None
    mae_abs_usd = round(worst_adv_abs * qty, 2) if qty > 0 else None
    mfe_pct = round((best_fav_abs / ref_entry) * 100.0, 4)
    mae_pct = round((worst_adv_abs / ref_entry) * 100.0, 4)

    def _mins_from_entry(ts: str, fallback_offset: int) -> float:
        dt = parse_utc_timestamp(ts)
        if ent_dt and dt:
            return round(max(0.0, (dt - ent_dt).total_seconds() / 60.0), 2)
        return float(fallback_offset * tf_min)

    mins_mfe = _mins_from_entry(best_fav_ts, best_fav_bar_offset)
    mins_mae = _mins_from_entry(worst_adv_ts, worst_adv_bar_offset)

    # Realized profit capture vs MFE (computed on gross favorable price move or net USD)
    realized_vs_mfe: Optional[float] = None
    giveback_pct: Optional[float] = None
    if mfe_abs_usd is not None and mfe_abs_usd > 1e-6:
        realized_vs_mfe = round(float(trade.gross_pnl) / mfe_abs_usd, 4)
        if float(trade.gross_pnl) < mfe_abs_usd:
            giveback_pct = round(((mfe_abs_usd - float(trade.gross_pnl)) / mfe_abs_usd) * 100.0, 2)
        else:
            giveback_pct = 0.0

    # Adverse excursion relative to initial stop-loss distance
    adv_vs_sl: Optional[float] = None
    if trade.initial_stop_loss is not None:
        init_sl_dist = abs(float(trade.entry_fill_price) - float(trade.initial_stop_loss))
        if init_sl_dist > 1e-9:
            adv_vs_sl = round(worst_adv_abs / init_sl_dist, 3)

    recovered = bool(worst_adv_abs > 0 and float(trade.net_pnl) > 0 and mae_pct >= 0.05)

    expected_bars = max(1, int(trade.holding_bars))
    missing_bars = max(0, expected_bars - n_win)
    ambiguity_note = None
    if intrabar_ambiguous:
        ambiguity_note = (
            "OHLC candle data records high and low per bar without tick timestamps; exact intrabar "
            "ordering between favorable and adverse excursions inside the same candle is not observable."
        )

    return (
        TradeMovementMetrics(
            path_available=True,
            bars_observed=n_win,
            expected_bars=expected_bars,
            missing_candle_bars=missing_bars,
            incomplete_candle_bars=int(causal_ctx.get("incomplete_count", 0)) if causal_ctx else 0,
            mfe_price=round(best_fav_px, 6),
            mae_price=round(worst_adv_px, 6),
            mfe_abs=mfe_abs_usd,
            mae_abs=mae_abs_usd,
            mfe_pct=mfe_pct,
            mae_pct=mae_pct,
            mfe_timestamp=best_fav_ts,
            mae_timestamp=worst_adv_ts,
            bars_to_mfe=best_fav_bar_offset,
            bars_to_mae=worst_adv_bar_offset,
            minutes_to_mfe=mins_mfe,
            minutes_to_mae=mins_mae,
            realized_vs_mfe_ratio=realized_vs_mfe,
            profit_giveback_pct=giveback_pct,
            adverse_vs_initial_stop_ratio=adv_vs_sl,
            recovered_after_adverse_move=recovered,
            intrabar_sequence_ambiguous=intrabar_ambiguous,
            ambiguity_note=ambiguity_note,
        ),
        path_points,
    )


def build_trade_exit_analysis(
    trade: SimulatedTrade,
    movement: TradeMovementMetrics,
) -> TradeExitAnalysis:
    """Evaluates how the position exited relative to initial SL/TP levels and strategy rules."""
    init_sl = trade.initial_stop_loss
    init_tp = trade.initial_take_profit
    raw_reason = trade.exit_reason or ""
    trailing_dist = trade.trailing_stop_distance

    # Trailing stop activated when initial SL tightened favorably before triggering
    trailing_activated = False
    if trailing_dist is not None and init_sl is not None:
        if trade.direction == "LONG" and float(trade.exit_price) > float(init_sl) + 1e-9:
            trailing_activated = raw_reason in ("stop_loss", "stop_loss_gap")
        elif trade.direction == "SHORT" and float(trade.exit_price) < float(init_sl) - 1e-9:
            trailing_activated = raw_reason in ("stop_loss", "stop_loss_gap")

    exit_cat = classify_exit_category(raw_reason, trailing_stop_activated=trailing_activated)
    ref_entry = float(trade.entry_fill_price) if float(trade.entry_fill_price) > 0 else float(trade.entry_price)

    dist_sl_pct: Optional[float] = None
    if init_sl is not None and ref_entry > 0:
        dist_sl_pct = round((abs(float(trade.exit_price) - float(init_sl)) / ref_entry) * 100.0, 4)

    dist_tp_pct: Optional[float] = None
    if init_tp is not None and ref_entry > 0:
        dist_tp_pct = round((abs(float(trade.exit_price) - float(init_tp)) / ref_entry) * 100.0, 4)

    consistent: Optional[bool] = True
    summary_note = f"Exited via {exit_cat.replace('_', ' ')} ({raw_reason or 'n/a'})."
    if exit_cat == "stop_loss":
        summary_note = (
            f"Protective stop-loss filled at {trade.exit_fill_price:.5f} (initial SL {init_sl:.5f})"
            if init_sl is not None
            else f"Protective stop-loss triggered at {trade.exit_fill_price:.5f}."
        )
    elif exit_cat == "trailing_stop":
        summary_note = (
            f"Trailing stop tightened above/beyond initial SL ({init_sl:.5f}) and exited at {trade.exit_fill_price:.5f}."
            if init_sl is not None
            else f"Trailing stop exited at {trade.exit_fill_price:.5f}."
        )
    elif exit_cat == "take_profit":
        summary_note = (
            f"Take-profit target reached at {trade.exit_fill_price:.5f} (initial TP {init_tp:.5f})."
            if init_tp is not None
            else f"Take-profit target hit at {trade.exit_fill_price:.5f}."
        )
    elif exit_cat == "strategy_reversal":
        summary_note = (
            f"Strategy exit rule ({raw_reason}) closed position after {trade.holding_bars} bar(s)."
        )
    elif exit_cat == "end_of_test":
        summary_note = "Position remained open at backtest horizon end and was marked flat at final bar close."
    elif exit_cat == "risk_circuit_breaker":
        summary_note = "Max drawdown risk circuit breaker forced position closure."
    elif not movement.path_available and not raw_reason:
        consistent = None

    return TradeExitAnalysis(
        exit_timestamp=trade.exit_timestamp,
        exit_regime=trade.exit_regime,
        exit_price=round(float(trade.exit_price), 6),
        exit_fill_price=round(float(trade.exit_fill_price), 6),
        raw_exit_reason=raw_reason,
        exit_category=exit_cat,
        trailing_stop_activated=trailing_activated,
        exit_consistent_with_rules=consistent,
        initial_stop_loss=init_sl,
        initial_take_profit=init_tp,
        distance_from_initial_sl_pct=dist_sl_pct,
        distance_from_initial_tp_pct=dist_tp_pct,
        summary_note=summary_note,
    )


def _opt_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None
