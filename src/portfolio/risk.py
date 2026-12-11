"""
SignalFlow AI - Portfolio Risk Analytics, Rebalancing Simulation & Correlation Engine
Simulates portfolio net equity curves across configurable rebalancing cadences and
transaction costs, calculates risk/return & tail metrics (VaR/CVaR/Calmar/Sortino/Beta),
computes Euler risk contributions & concentration ratios, and builds correlation heatmaps.
"""

from dataclasses import dataclass
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from src.backtesting.metrics import MIN_DAYS_FOR_CAGR, _compute_drawdown_stats
from src.market_regime.features import parse_utc_timestamp
from src.portfolio.models import (
    CorrelationAnalytics,
    InstrumentRiskContribution,
    PortfolioConcentration,
    PortfolioRiskMetrics,
    RebalanceFrequency,
    RollingCorrelationSeries,
)

MIN_PORTFOLIO_OBSERVATIONS = 30


@dataclass
class PortfolioSimulationOutput:
    """Bar-by-bar portfolio equity and turnover series."""

    timestamps: List[str]
    net_returns: np.ndarray
    equities: List[float]
    drawdown_pcts: List[float]
    drifted_weights_history: np.ndarray
    turnovers: np.ndarray  # one-way turnover per bar
    transaction_costs: np.ndarray
    metrics: PortfolioRiskMetrics


def _should_rebalance(
    bar_idx: int,
    prev_ts: str,
    cur_ts: str,
    freq: RebalanceFrequency,
    every_n_bars: Optional[int],
) -> bool:
    if bar_idx == 0 or freq == "none":
        return False
    if freq == "every_n_bars":
        step = max(2, int(every_n_bars or 12))
        return bar_idx % step == 0
    if freq == "daily":
        return cur_ts[:10] != prev_ts[:10]
    if freq == "weekly":
        dt_prev = parse_utc_timestamp(prev_ts).isocalendar()
        dt_cur = parse_utc_timestamp(cur_ts).isocalendar()
        return (dt_cur.year, dt_cur.week) != (dt_prev.year, dt_prev.week)
    if freq == "monthly":
        return cur_ts[:7] != prev_ts[:7]
    return False


def simulate_portfolio_path(
    return_matrix: np.ndarray,
    return_timestamps: Sequence[str],
    symbols: Sequence[str],
    target_weights: Dict[str, float],
    initial_capital: float,
    rebalance_frequency: RebalanceFrequency,
    transaction_cost_bps: float,
    annualization_factor: float,
    risk_free_rate_annual: float = 0.02,
    benchmark_returns: Optional[np.ndarray] = None,
    benchmark_symbol: Optional[str] = None,
    benchmark_note: str = "",
    rebalance_every_n_bars: Optional[int] = None,
) -> PortfolioSimulationOutput:
    """
    Simulates drifted-weight portfolio holdings with periodic rebalancing and proportional
    transaction costs deducted directly from portfolio equity.
    """
    r_mat = np.nan_to_num(np.asarray(return_matrix, dtype=float), nan=0.0, posinf=0.0, neginf=0.0)
    t_len, n_assets = r_mat.shape
    w_target = np.asarray([float(target_weights.get(s, 0.0)) for s in symbols], dtype=float)
    w_sum = float(np.sum(w_target))
    if w_sum > 0:
        w_target = w_target / w_sum

    cost_rate = max(0.0, float(transaction_cost_bps)) / 10000.0
    equity = float(initial_capital)
    holdings = equity * w_target.copy()

    equities: List[float] = []
    net_returns = np.zeros(t_len, dtype=float)
    turnovers = np.zeros(t_len, dtype=float)
    costs = np.zeros(t_len, dtype=float)
    drifted_hist = np.zeros((t_len, n_assets), dtype=float)

    rebal_turnovers: List[float] = []

    for i in range(t_len):
        eq_before = max(float(np.sum(holdings)), 1e-9)
        holdings = holdings * (1.0 + r_mat[i])
        eq_after_move = max(float(np.sum(holdings)), 0.0)
        drifted = (holdings / eq_after_move) if eq_after_move > 1e-9 else w_target.copy()
        drifted_hist[i] = drifted

        bar_cost = 0.0
        one_way_turn = 0.0
        if i > 0 and eq_after_move > 1e-9 and _should_rebalance(
            bar_idx=i,
            prev_ts=return_timestamps[i - 1],
            cur_ts=return_timestamps[i],
            freq=rebalance_frequency,
            every_n_bars=rebalance_every_n_bars,
        ):
            abs_delta = float(np.sum(np.abs(w_target - drifted)))
            one_way_turn = 0.5 * abs_delta
            # Transaction cost applies to gross dollar notional bought/sold = sum(|V_target - V_drift|)
            bar_cost = abs_delta * eq_after_move * cost_rate
            net_eq = max(0.0, eq_after_move - bar_cost)
            holdings = net_eq * w_target.copy()
            if one_way_turn > 1e-9:
                rebal_turnovers.append(one_way_turn)
        else:
            net_eq = eq_after_move

        turnovers[i] = one_way_turn
        costs[i] = bar_cost
        net_returns[i] = (net_eq - eq_before) / eq_before if eq_before > 1e-9 else 0.0
        equities.append(round(net_eq, 2))
        equity = net_eq

    span_days = 0.0
    if len(return_timestamps) >= 2:
        span_days = max(
            0.0,
            (parse_utc_timestamp(return_timestamps[-1]) - parse_utc_timestamp(return_timestamps[0])).total_seconds()
            / 86400.0,
        )

    eq_arr = np.asarray(equities, dtype=float)
    peaks = np.maximum.accumulate(eq_arr) if len(eq_arr) > 0 else np.empty(0)
    dd_pct_arr = np.where(peaks > 1e-12, ((peaks - eq_arr) / peaks) * 100.0, 0.0) if len(eq_arr) > 0 else np.empty(0)

    metrics = compute_portfolio_risk_metrics(
        net_returns=net_returns,
        equities=equities,
        timestamps=return_timestamps,
        turnovers=turnovers,
        rebal_turnovers=rebal_turnovers,
        total_costs=float(np.sum(costs)),
        initial_capital=initial_capital,
        span_days=span_days,
        annualization_factor=annualization_factor,
        risk_free_rate_annual=risk_free_rate_annual,
        benchmark_returns=benchmark_returns,
        benchmark_symbol=benchmark_symbol,
        benchmark_note=benchmark_note,
    )

    return PortfolioSimulationOutput(
        timestamps=list(return_timestamps),
        net_returns=net_returns,
        equities=equities,
        drawdown_pcts=[round(float(x), 4) for x in dd_pct_arr],
        drifted_weights_history=drifted_hist,
        turnovers=turnovers,
        transaction_costs=costs,
        metrics=metrics,
    )


def compute_portfolio_risk_metrics(
    net_returns: np.ndarray,
    equities: Sequence[float],
    timestamps: Sequence[str],
    turnovers: np.ndarray,
    rebal_turnovers: Sequence[float],
    total_costs: float,
    initial_capital: float,
    span_days: float,
    annualization_factor: float,
    risk_free_rate_annual: float = 0.02,
    benchmark_returns: Optional[np.ndarray] = None,
    benchmark_symbol: Optional[str] = None,
    benchmark_note: str = "",
) -> PortfolioRiskMetrics:
    """Computes annualized volatility, Sharpe, Sortino, MaxDD, Calmar, VaR, CVaR, and Beta."""
    n = len(net_returns)
    sample_ok = n >= MIN_PORTFOLIO_OBSERVATIONS
    insuff_reason = (
        f"Only {n} aligned return observations (< {MIN_PORTFOLIO_OBSERVATIONS} recommended); risk ratios and tail quantiles are exploratory."
        if not sample_ok
        else None
    )

    final_equity = float(equities[-1]) if equities else float(initial_capital)
    total_ret_pct = ((final_equity / initial_capital) - 1.0) * 100.0 if initial_capital > 0 else 0.0

    cagr_pct: Optional[float] = None
    cagr_decimal: Optional[float] = None
    if span_days >= MIN_DAYS_FOR_CAGR and initial_capital > 0 and final_equity > 0:
        years = span_days / 365.25
        cagr_decimal = (final_equity / initial_capital) ** (1.0 / years) - 1.0
        if math.isfinite(cagr_decimal):
            cagr_pct = round(cagr_decimal * 100.0, 2)
        else:
            cagr_decimal = None

    ann_vol_pct: Optional[float] = None
    sharpe: Optional[float] = None
    sortino: Optional[float] = None

    rf_per_bar = risk_free_rate_annual / max(annualization_factor, 1.0)
    if n >= 3:
        mean_r = float(np.mean(net_returns))
        std_r = float(np.std(net_returns, ddof=1))
        if std_r > 1e-12:
            ann_vol = std_r * math.sqrt(annualization_factor)
            ann_vol_pct = round(ann_vol * 100.0, 2)
            sharpe = round(((mean_r - rf_per_bar) / std_r) * math.sqrt(annualization_factor), 3)
        else:
            ann_vol_pct = 0.0
        excess_r = net_returns - rf_per_bar
        downside = np.minimum(0.0, excess_r)
        down_dev = float(np.sqrt(np.mean(downside ** 2)))
        if down_dev > 1e-12:
            sortino = round(((mean_r - rf_per_bar) / down_dev) * math.sqrt(annualization_factor), 3)

    max_dd_pct, max_dd_abs, _, ulcer, _, _ = _compute_drawdown_stats(equities, timestamps)

    calmar: Optional[float] = None
    if cagr_decimal is not None and max_dd_pct > 1e-6:
        calmar = round((cagr_decimal * 100.0) / max_dd_pct, 3)

    # Empirical Historical Value at Risk & Conditional Value at Risk (Expected Shortfall)
    # Expressed as positive loss % per bar (e.g. 1.25 means 1.25% loss at 95%/99% confidence)
    var_95_pct: Optional[float] = None
    cvar_95_pct: Optional[float] = None
    var_99_pct: Optional[float] = None
    cvar_99_pct: Optional[float] = None
    if n >= 10:
        losses_pct = -np.asarray(net_returns, dtype=float) * 100.0
        q95 = float(np.quantile(losses_pct, 0.95))
        q99 = float(np.quantile(losses_pct, 0.99))
        tail95 = losses_pct[losses_pct >= q95 - 1e-12]
        tail99 = losses_pct[losses_pct >= q99 - 1e-12]
        var_95_pct = round(max(0.0, q95), 4)
        cvar_95_pct = round(max(0.0, float(np.mean(tail95)) if len(tail95) > 0 else q95), 4)
        var_99_pct = round(max(0.0, q99), 4)
        cvar_99_pct = round(max(0.0, float(np.mean(tail99)) if len(tail99) > 0 else q99), 4)

    portfolio_beta: Optional[float] = None
    if benchmark_returns is not None and len(benchmark_returns) == n:
        mask = np.isfinite(benchmark_returns) & np.isfinite(net_returns)
        if int(np.sum(mask)) >= 10:
            rp = net_returns[mask]
            rb = benchmark_returns[mask]
            var_b = float(np.var(rb, ddof=1))
            if var_b > 1e-12:
                cov_pb = float(np.cov(rp, rb, ddof=1)[0, 1])
                portfolio_beta = round(cov_pb / var_b, 3)

    avg_turn_pct = round(float(np.mean(rebal_turnovers)) * 100.0, 2) if rebal_turnovers else 0.0
    cum_turn = round(float(np.sum(turnovers)), 3)
    cost_drag = round((total_costs / initial_capital) * 100.0, 4) if initial_capital > 0 else 0.0

    return PortfolioRiskMetrics(
        sample_sufficient=sample_ok,
        insufficiency_reason=insuff_reason,
        observations=n,
        span_days=round(span_days, 2),
        annualization_factor=round(annualization_factor, 2),
        total_return_pct=round(total_ret_pct, 4) if math.isfinite(total_ret_pct) else 0.0,
        cagr_pct=cagr_pct,
        annualized_volatility_pct=ann_vol_pct,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        max_drawdown_pct=round(max_dd_pct, 4),
        max_drawdown_abs=round(max_dd_abs, 2),
        ulcer_index=round(ulcer, 4),
        var_95_pct=var_95_pct,
        cvar_95_pct=cvar_95_pct,
        var_99_pct=var_99_pct,
        cvar_99_pct=cvar_99_pct,
        portfolio_beta=portfolio_beta,
        benchmark_symbol=benchmark_symbol,
        benchmark_note=benchmark_note,
        avg_turnover_per_rebalance_pct=avg_turn_pct,
        cumulative_turnover_multiple=cum_turn,
        total_transaction_costs=round(total_costs, 2),
        cost_drag_pct=cost_drag,
        final_equity=round(final_equity, 2),
    )


def compute_risk_contributions_and_concentration(
    symbols: Sequence[str],
    asset_classes: Dict[str, str],
    weights: Dict[str, float],
    return_matrix: np.ndarray,
    annualization_factor: float,
) -> Tuple[List[InstrumentRiskContribution], PortfolioConcentration]:
    """
    Computes Euler volatility risk contribution (MRC & %RC), HHI, effective N,
    and diversification ratio: DR = (sum_i w_i * sigma_i) / sigma_p.
    """
    r_mat = np.nan_to_num(np.asarray(return_matrix, dtype=float), nan=0.0, posinf=0.0, neginf=0.0)
    n = len(symbols)
    w = np.asarray([float(weights.get(s, 0.0)) for s in symbols], dtype=float)
    w_sum = float(np.sum(w))
    if w_sum > 0:
        w = w / w_sum

    sorted_w_pct = sorted([float(x * 100.0) for x in w], reverse=True)
    hhi = float(np.sum(w ** 2))
    eff_n_weights = round(1.0 / max(hhi, 1e-12), 2)
    max_w_pct = round(sorted_w_pct[0] if sorted_w_pct else 0.0, 2)
    top3_pct = round(sum(sorted_w_pct[:3]), 2)

    if len(r_mat) < 3:
        rows = [
            InstrumentRiskContribution(
                symbol=sym,
                asset_class=asset_classes.get(sym, "FOREX"),
                weight_pct=round(float(w[i] * 100.0), 2),
            )
            for i, sym in enumerate(symbols)
        ]
        return rows, PortfolioConcentration(
            effective_n_weights=eff_n_weights,
            effective_n_risk=None,
            herfindahl_index=round(hhi, 4),
            max_weight_pct=max_w_pct,
            top_3_weight_pct=top3_pct,
            diversification_ratio=None,
        )

    cov_ann = np.cov(r_mat.T, ddof=1) * annualization_factor
    if n == 1:
        cov_ann = np.asarray([[float(cov_ann)]], dtype=float)
    cov_ann = 0.5 * (cov_ann + cov_ann.T)

    asset_vols = np.sqrt(np.maximum(np.diag(cov_ann), 0.0))
    port_var = max(float(w @ cov_ann @ w), 0.0)
    port_vol = math.sqrt(port_var)

    mrc = (cov_ann @ w) / port_vol if port_vol > 1e-12 else np.zeros(n, dtype=float)
    rc_abs = w * mrc
    rc_pct = (rc_abs / port_vol) * 100.0 if port_vol > 1e-12 else np.zeros(n, dtype=float)

    weighted_avg_vol = float(np.sum(w * asset_vols))
    div_ratio = round(weighted_avg_vol / port_vol, 3) if port_vol > 1e-12 else None

    rc_shares = rc_pct / 100.0
    hhi_rc = float(np.sum(rc_shares ** 2))
    eff_n_risk = round(1.0 / max(hhi_rc, 1e-12), 2) if hhi_rc > 1e-12 else None

    # Standalone total cumulative return per instrument over sample
    standalone_rets = (np.prod(1.0 + r_mat, axis=0) - 1.0) * 100.0

    rows: List[InstrumentRiskContribution] = []
    for i, sym in enumerate(symbols):
        rows.append(
            InstrumentRiskContribution(
                symbol=sym,
                asset_class=asset_classes.get(sym, "FOREX"),
                weight_pct=round(float(w[i] * 100.0), 2),
                standalone_vol_pct=round(float(asset_vols[i] * 100.0), 2),
                marginal_risk_contribution=round(float(mrc[i] * 100.0), 4),
                risk_contribution_pct=round(float(rc_pct[i]), 2),
                standalone_return_pct=round(float(standalone_rets[i]), 2),
            )
        )

    conc = PortfolioConcentration(
        effective_n_weights=eff_n_weights,
        effective_n_risk=eff_n_risk,
        herfindahl_index=round(hhi, 4),
        max_weight_pct=max_w_pct,
        top_3_weight_pct=top3_pct,
        diversification_ratio=div_ratio,
    )
    return rows, conc


def compute_correlation_analytics(
    symbols: Sequence[str],
    return_matrix: np.ndarray,
    return_timestamps: Sequence[str],
    rolling_window: int = 24,
) -> CorrelationAnalytics:
    """Computes pairwise correlation matrix and top rolling pairwise series cleanly."""
    r_mat = np.asarray(return_matrix, dtype=float)
    n = len(symbols)
    warnings: List[str] = []

    if len(r_mat) < 5 or n < 2:
        warnings.append("Insufficient overlapping return observations (< 5) to compute reliable correlations.")
        return CorrelationAnalytics(
            symbols=list(symbols),
            matrix=[[1.0 if i == j else None for j in range(n)] for i in range(n)],
            rolling_window=rolling_window,
            warnings=warnings,
        )

    stds = np.std(r_mat, axis=0, ddof=1)
    corr = np.full((n, n), np.nan, dtype=float)
    for i in range(n):
        corr[i, i] = 1.0
        for j in range(i + 1, n):
            if stds[i] > 1e-12 and stds[j] > 1e-12:
                val = float(np.corrcoef(r_mat[:, i], r_mat[:, j])[0, 1])
                corr[i, j] = val
                corr[j, i] = val

    matrix_out: List[List[Optional[float]]] = []
    pair_entries: List[Dict[str, Any]] = []
    for i in range(n):
        row: List[Optional[float]] = []
        for j in range(n):
            val = corr[i, j]
            if np.isfinite(val):
                rounded = round(float(val), 4)
                row.append(rounded)
                if j > i:
                    pair_entries.append(
                        {"pair": f"{symbols[i]} / {symbols[j]}", "a": symbols[i], "b": symbols[j], "corr": rounded}
                    )
            else:
                row.append(None)
        matrix_out.append(row)

    avg_corr = round(float(np.mean([p["corr"] for p in pair_entries])), 4) if pair_entries else None
    min_pair = min(pair_entries, key=lambda p: p["corr"]) if pair_entries else None
    max_pair = max(pair_entries, key=lambda p: p["corr"]) if pair_entries else None

    eff_window = min(max(5, int(rolling_window)), max(5, len(r_mat) // 2))
    if eff_window < rolling_window:
        warnings.append(
            f"Rolling correlation window reduced from {rolling_window} to {eff_window} bars to fit {len(r_mat)} aligned observations."
        )

    # Emit rolling correlation series for up to 4 informative pairs (highest |corr|, lowest corr, first pair)
    selected_pairs: List[Tuple[str, str]] = []
    candidate_sorted = sorted(pair_entries, key=lambda p: abs(p["corr"]), reverse=True)
    for item in candidate_sorted:
        tup = (item["a"], item["b"])
        if tup not in selected_pairs:
            selected_pairs.append(tup)
        if len(selected_pairs) >= 3:
            break
    if min_pair is not None:
        tup_min = (min_pair["a"], min_pair["b"])
        if tup_min not in selected_pairs:
            selected_pairs.append(tup_min)

    sym_to_idx = {s: idx for idx, s in enumerate(symbols)}
    rolling_series: List[RollingCorrelationSeries] = []
    if len(r_mat) >= eff_window:
        for a, b in selected_pairs:
            ia, ib = sym_to_idx[a], sym_to_idx[b]
            pts: List[Dict[str, Any]] = []
            for end in range(eff_window, len(r_mat) + 1):
                win_a = r_mat[end - eff_window : end, ia]
                win_b = r_mat[end - eff_window : end, ib]
                if np.std(win_a) > 1e-12 and np.std(win_b) > 1e-12:
                    c_val = float(np.corrcoef(win_a, win_b)[0, 1])
                    if np.isfinite(c_val):
                        pts.append({"timestamp": return_timestamps[end - 1], "correlation": round(c_val, 4)})
            rolling_series.append(
                RollingCorrelationSeries(
                    pair_label=f"{a} / {b}",
                    symbol_a=a,
                    symbol_b=b,
                    points=pts,
                )
            )

    return CorrelationAnalytics(
        symbols=list(symbols),
        matrix=matrix_out,
        avg_pairwise_correlation=avg_corr,
        min_pair=min_pair,
        max_pair=max_pair,
        rolling_window=eff_window,
        rolling_series=rolling_series,
        warnings=warnings,
    )
