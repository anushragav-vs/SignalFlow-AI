"""
SignalFlow AI - Portfolio Historical & Hypothetical Stress Testing Engine
Clearly distinguishes empirical historical stress episodes observed in real candle data
from hypothetical configurable market, volatility, and correlation breakdown shocks.
"""

import math
from typing import Dict, List, Sequence
import numpy as np

from src.portfolio.models import StressScenarioResult, StressShockConfig


def _ensure_psd_correlation(mat: np.ndarray) -> np.ndarray:
    sym = 0.5 * (mat + mat.T)
    eigvals, eigvecs = np.linalg.eigh(sym)
    eigvals = np.maximum(eigvals, 1e-6)
    rebuilt = eigvecs @ np.diag(eigvals) @ eigvecs.T
    diag_sqrt = np.sqrt(np.maximum(np.diag(rebuilt), 1e-12))
    corr = rebuilt / np.outer(diag_sqrt, diag_sqrt)
    np.fill_diagonal(corr, 1.0)
    return 0.5 * (corr + corr.T)


def run_portfolio_stress_tests(
    symbols: Sequence[str],
    weights: Dict[str, float],
    return_matrix: np.ndarray,
    return_timestamps: Sequence[str],
    portfolio_net_returns: np.ndarray,
    equities: Sequence[float],
    initial_capital: float,
    annualization_factor: float,
    shock_cfg: StressShockConfig,
) -> List[StressScenarioResult]:
    """
    Runs empirical historical stress scenarios alongside configurable hypothetical shocks.
    """
    r_mat = np.nan_to_num(np.asarray(return_matrix, dtype=float), nan=0.0, posinf=0.0, neginf=0.0)
    n_obs, n_assets = r_mat.shape
    w = np.asarray([float(weights.get(s, 0.0)) for s in symbols], dtype=float)
    w_sum = float(np.sum(w))
    if w_sum > 0:
        w = w / w_sum

    scenarios: List[StressScenarioResult] = []
    if n_obs == 0 or n_assets == 0:
        return scenarios

    # ------------------------------------------------------------------
    # 1. HISTORICAL SCENARIOS (strictly from real observed returns)
    # ------------------------------------------------------------------
    worst_bar_idx = int(np.argmin(portfolio_net_returns))
    worst_bar_ret = float(portfolio_net_returns[worst_bar_idx])
    inst_impacts_bar = {
        sym: round(float(r_mat[worst_bar_idx, i] * 100.0), 4)
        for i, sym in enumerate(symbols)
    }
    weighted_contrib_bar = {sym: w[i] * r_mat[worst_bar_idx, i] for i, sym in enumerate(symbols)}
    worst_inst_bar = min(weighted_contrib_bar.keys(), key=lambda s: weighted_contrib_bar[s])
    scenarios.append(
        StressScenarioResult(
            scenario_id="hist_worst_bar",
            scenario_name="Historical: Worst Single-Bar Portfolio Loss",
            scenario_type="historical_observed",
            is_historical=True,
            description=(
                f"Worst single-bar realized return observed in aligned history at {return_timestamps[worst_bar_idx]}."
            ),
            window_period=return_timestamps[worst_bar_idx],
            portfolio_impact_pct=round(worst_bar_ret * 100.0, 4),
            portfolio_impact_abs=round(worst_bar_ret * initial_capital, 2),
            worst_instrument=worst_inst_bar,
            instrument_impacts=inst_impacts_bar,
        )
    )

    # Worst Peak-to-Trough Drawdown Episode in realized portfolio equity
    if len(equities) >= 2:
        eq = np.asarray(equities, dtype=float)
        running_peak_idx = 0
        best_peak_val = eq[0]
        dd_peak_idx, dd_trough_idx, best_dd = 0, 0, 0.0
        for idx, val in enumerate(eq):
            if val >= best_peak_val:
                best_peak_val = val
                running_peak_idx = idx
            dd = (best_peak_val - val) / best_peak_val if best_peak_val > 1e-12 else 0.0
            if dd > best_dd:
                best_dd = dd
                dd_peak_idx = running_peak_idx
                dd_trough_idx = idx

        if dd_trough_idx > dd_peak_idx and best_dd > 1e-9:
            slice_r = r_mat[dd_peak_idx + 1 : dd_trough_idx + 1]
            inst_cum = {
                sym: round((float(np.prod(1.0 + slice_r[:, i])) - 1.0) * 100.0, 4)
                for i, sym in enumerate(symbols)
            }
            worst_dd_inst = min(inst_cum.keys(), key=lambda s: inst_cum[s] * w[symbols.index(s)])
            win_str = f"{return_timestamps[dd_peak_idx]} .. {return_timestamps[dd_trough_idx]}"
            scenarios.append(
                StressScenarioResult(
                    scenario_id="hist_worst_drawdown",
                    scenario_name="Historical: Maximum Peak-to-Trough Drawdown",
                    scenario_type="historical_observed",
                    is_historical=True,
                    description="Worst cumulative realized peak-to-trough portfolio decline in stored data.",
                    window_period=win_str,
                    portfolio_impact_pct=round(-best_dd * 100.0, 4),
                    portfolio_impact_abs=round(-best_dd * best_peak_val, 2),
                    worst_instrument=worst_dd_inst,
                    instrument_impacts=inst_cum,
                )
            )

    # Worst Rolling Multi-Bar Cumulative Shock (window = min(10, n_obs // 3))
    roll_k = min(10, max(2, n_obs // 4))
    if n_obs >= roll_k + 2:
        best_win_ret = 0.0
        best_start = 0
        found_neg = False
        for s_idx in range(0, n_obs - roll_k + 1):
            c_ret = float(np.prod(1.0 + portfolio_net_returns[s_idx : s_idx + roll_k]) - 1.0)
            if not found_neg or c_ret < best_win_ret:
                best_win_ret = c_ret
                best_start = s_idx
                found_neg = True
        sub_r = r_mat[best_start : best_start + roll_k]
        inst_roll = {
            sym: round((float(np.prod(1.0 + sub_r[:, i])) - 1.0) * 100.0, 4)
            for i, sym in enumerate(symbols)
        }
        worst_roll_inst = min(inst_roll.keys(), key=lambda s: inst_roll[s] * w[symbols.index(s)])
        scenarios.append(
            StressScenarioResult(
                scenario_id="hist_worst_rolling_window",
                scenario_name=f"Historical: Worst {roll_k}-Bar Cumulative Selloff",
                scenario_type="historical_observed",
                is_historical=True,
                description=f"Worst consecutive {roll_k}-bar realized return episode observed in history.",
                window_period=f"{return_timestamps[best_start]} .. {return_timestamps[best_start + roll_k - 1]}",
                portfolio_impact_pct=round(best_win_ret * 100.0, 4),
                portfolio_impact_abs=round(best_win_ret * initial_capital, 2),
                worst_instrument=worst_roll_inst,
                instrument_impacts=inst_roll,
            )
        )

    # ------------------------------------------------------------------
    # 2. HYPOTHETICAL SIMULATIONS (explicitly tagged as simulated)
    # ------------------------------------------------------------------
    # 2a. Configurable Market Return Shock
    inst_shocks: Dict[str, float] = {}
    shock_vec = np.zeros(n_assets, dtype=float)
    for i, sym in enumerate(symbols):
        val = float(shock_cfg.return_shocks.get(sym, shock_cfg.uniform_shock_pct))
        shock_vec[i] = val
        inst_shocks[sym] = round(val * 100.0, 2)
    port_shock_ret = float(w @ shock_vec)
    worst_hyp_inst = min(symbols, key=lambda s: w[symbols.index(s)] * shock_vec[symbols.index(s)])
    scenarios.append(
        StressScenarioResult(
            scenario_id="hyp_price_shock",
            scenario_name=f"Hypothetical Simulation: {shock_cfg.shock_name}",
            scenario_type="hypothetical_price_shock",
            is_historical=False,
            description=(
                f"Simulated instantaneous price shock applying configurable asset shocks "
                f"(default {shock_cfg.uniform_shock_pct * 100.0:+.1f}%)."
            ),
            portfolio_impact_pct=round(port_shock_ret * 100.0, 4),
            portfolio_impact_abs=round(port_shock_ret * initial_capital, 2),
            worst_instrument=worst_hyp_inst,
            instrument_impacts=inst_shocks,
        )
    )

    # Covariance baseline for volatility & correlation shock analysis
    if n_obs >= 5:
        cov_ann = np.cov(r_mat.T, ddof=1) * annualization_factor
        if n_assets == 1:
            cov_ann = np.asarray([[float(cov_ann)]], dtype=float)
        cov_ann = 0.5 * (cov_ann + cov_ann.T)
        base_vol_ann = math.sqrt(max(float(w @ cov_ann @ w), 0.0))
        base_bar_vol = base_vol_ann / math.sqrt(max(annualization_factor, 1.0))

        # 2b. Volatility Shock (sigma -> m * sigma)
        vol_mult = max(1.0, float(shock_cfg.volatility_multiplier))
        stressed_vol_ann = base_vol_ann * vol_mult
        stressed_var_95_bar = 1.64485 * (base_bar_vol * vol_mult)
        vol_shock_impact = -(stressed_var_95_bar - (1.64485 * base_bar_vol))
        scenarios.append(
            StressScenarioResult(
                scenario_id="hyp_volatility_shock",
                scenario_name=f"Hypothetical Simulation: {vol_mult:.1f}x Volatility Regime Spike",
                scenario_type="hypothetical_volatility_shock",
                is_historical=False,
                description=(
                    f"Hypothetical {vol_mult:.1f}x expansion in asset return volatilities holding correlations constant. "
                    f"Impact reports incremental 1-bar 95% parametric VaR expansion."
                ),
                portfolio_impact_pct=round(vol_shock_impact * 100.0, 4),
                portfolio_impact_abs=round(vol_shock_impact * initial_capital, 2),
                stressed_volatility_pct=round(stressed_vol_ann * 100.0, 2),
                stressed_var_95_pct=round(stressed_var_95_bar * 100.0, 4),
                instrument_impacts={
                    sym: round(math.sqrt(max(cov_ann[i, i], 0.0)) * vol_mult * 100.0, 2)
                    for i, sym in enumerate(symbols)
                },
            )
        )

        # 2c. Correlation Shock (blend pairwise correlation matrix toward +1.0)
        shift = float(np.clip(shock_cfg.correlation_shift, 0.0, 1.0))
        vols_ann = np.sqrt(np.maximum(np.diag(cov_ann), 1e-12))
        corr_base = cov_ann / np.outer(vols_ann, vols_ann)
        np.fill_diagonal(corr_base, 1.0)
        corr_ones = np.ones_like(corr_base)
        corr_shocked = _ensure_psd_correlation((1.0 - shift) * corr_base + shift * corr_ones)
        cov_corr_shocked = np.outer(vols_ann, vols_ann) * corr_shocked
        vol_corr_shocked = math.sqrt(max(float(w @ cov_corr_shocked @ w), 0.0))
        bar_var95_corr = 1.64485 * (vol_corr_shocked / math.sqrt(max(annualization_factor, 1.0)))
        var_delta = -(bar_var95_corr - (1.64485 * base_bar_vol))
        scenarios.append(
            StressScenarioResult(
                scenario_id="hyp_correlation_shock",
                scenario_name=f"Hypothetical Simulation: Correlation Convergence (+{int(shift * 100)}% Toward 1.0)",
                scenario_type="hypothetical_correlation_shock",
                is_historical=False,
                description=(
                    f"Hypothetical diversification breakdown shifting off-diagonal correlations "
                    f"{int(shift * 100)}% toward +1.0 (PSD-projected). Impact measures added 95% bar VaR."
                ),
                portfolio_impact_pct=round(var_delta * 100.0, 4),
                portfolio_impact_abs=round(var_delta * initial_capital, 2),
                stressed_volatility_pct=round(vol_corr_shocked * 100.0, 2),
                stressed_var_95_pct=round(bar_var95_corr * 100.0, 4),
                instrument_impacts={
                    sym: round(float(w[i] * ((cov_corr_shocked @ w)[i] / max(vol_corr_shocked, 1e-12)) * 100.0), 2)
                    for i, sym in enumerate(symbols)
                },
            )
        )

    return scenarios
