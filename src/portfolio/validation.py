"""
SignalFlow AI - Chronological Walk-Forward & Sensitivity Validation Engine
Validates portfolio allocations strictly out-of-sample on untouched chronological test
windows, compares against 1/N equal-weight baseline, and measures transaction cost,
weight perturbation, and rebalancing frequency sensitivity.
"""

from typing import Dict, List, Optional, Sequence
import numpy as np

from src.portfolio.models import (
    OptimizationConstraints,
    PortfolioConfigRequest,
    PortfolioValidationReport,
    RebalanceFrequency,
    RebalanceFrequencyRow,
    TransactionCostSensitivityRow,
    WalkForwardPortfolioSplit,
    WeightSensitivityRow,
)
from src.portfolio.optimizer import project_to_constrained_simplex, solve_portfolio_weights
from src.portfolio.risk import simulate_portfolio_path


def run_portfolio_validation(
    cfg: PortfolioConfigRequest,
    symbols: Sequence[str],
    return_matrix: np.ndarray,
    return_timestamps: Sequence[str],
    annualization_factor: float,
    selected_weights: Dict[str, float],
    benchmark_returns: Optional[np.ndarray],
    benchmark_symbol: Optional[str],
    benchmark_note: str,
) -> Optional[PortfolioValidationReport]:
    """
    Executes out-of-sample chronological holdout evaluation, walk-forward re-optimization,
    and deterministic cost / weight / rebalance sensitivity tests.
    """
    n_obs, n_assets = return_matrix.shape
    if n_obs < 25:
        return None

    split_idx = max(12, min(n_obs - 8, int(round(n_obs * float(cfg.train_ratio)))))
    r_train = return_matrix[:split_idx]
    r_test = return_matrix[split_idx:]
    ts_test = return_timestamps[split_idx:]
    bench_test = benchmark_returns[split_idx:] if benchmark_returns is not None else None

    train_period = f"{return_timestamps[0]} .. {return_timestamps[split_idx - 1]}"
    test_period = f"{ts_test[0]} .. {ts_test[-1]}"
    warnings: List[str] = []
    if len(r_test) < 30:
        warnings.append(
            f"Untouched out-of-sample test slice has {len(r_test)} observations (< 30); treat OOS metrics cautiously."
        )

    eq_weights = {s: round(1.0 / n_assets, 6) for s in symbols}

    # Evaluate train-fitted selected weights strictly on untouched OOS test slice
    oos_sel_sim = simulate_portfolio_path(
        return_matrix=r_test,
        return_timestamps=ts_test,
        symbols=symbols,
        target_weights=selected_weights,
        initial_capital=cfg.initial_capital,
        rebalance_frequency=cfg.rebalance_frequency,
        transaction_cost_bps=cfg.transaction_cost_bps,
        annualization_factor=annualization_factor,
        risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
        benchmark_returns=bench_test,
        benchmark_symbol=benchmark_symbol,
        benchmark_note=benchmark_note,
        rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
    )
    oos_eq_sim = simulate_portfolio_path(
        return_matrix=r_test,
        return_timestamps=ts_test,
        symbols=symbols,
        target_weights=eq_weights,
        initial_capital=cfg.initial_capital,
        rebalance_frequency=cfg.rebalance_frequency,
        transaction_cost_bps=cfg.transaction_cost_bps,
        annualization_factor=annualization_factor,
        risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
        benchmark_returns=bench_test,
        benchmark_symbol=benchmark_symbol,
        benchmark_note=benchmark_note,
        rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
    )

    # Walk-Forward Expanding Optimization Folds
    wf_splits: List[WalkForwardPortfolioSplit] = []
    k_folds = int(cfg.walk_forward_splits)
    min_tr = max(12, n_obs // (k_folds + 2))
    remaining = n_obs - min_tr
    fold_len = max(5, remaining // k_folds)
    for fold_id in range(1, k_folds + 1):
        tr_end = min_tr + (fold_id - 1) * fold_len
        te_end = n_obs if fold_id == k_folds else min(n_obs, tr_end + fold_len)
        if tr_end < 12 or te_end - tr_end < 5:
            continue
        r_f_tr = return_matrix[:tr_end]
        r_f_te = return_matrix[tr_end:te_end]
        ts_f_te = return_timestamps[tr_end:te_end]
        b_f_te = benchmark_returns[tr_end:te_end] if benchmark_returns is not None else None

        solved = solve_portfolio_weights(
            method=cfg.optimization_method,
            symbols=symbols,
            return_matrix_train=r_f_tr,
            annualization_factor=annualization_factor,
            constraints=cfg.constraints,
            custom_weights=cfg.weights,
        )
        if not solved["solver_converged"]:
            warnings.append(f"Walk-forward fold {fold_id} skipped: {solved['note']}")
            continue
        fold_w = solved["weights"]  # type: ignore[assignment]
        sim_sel = simulate_portfolio_path(
            return_matrix=r_f_te,
            return_timestamps=ts_f_te,
            symbols=symbols,
            target_weights=fold_w,
            initial_capital=cfg.initial_capital,
            rebalance_frequency=cfg.rebalance_frequency,
            transaction_cost_bps=cfg.transaction_cost_bps,
            annualization_factor=annualization_factor,
            risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
            benchmark_returns=b_f_te,
            benchmark_symbol=benchmark_symbol,
            benchmark_note=benchmark_note,
            rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
        )
        sim_eq = simulate_portfolio_path(
            return_matrix=r_f_te,
            return_timestamps=ts_f_te,
            symbols=symbols,
            target_weights=eq_weights,
            initial_capital=cfg.initial_capital,
            rebalance_frequency=cfg.rebalance_frequency,
            transaction_cost_bps=cfg.transaction_cost_bps,
            annualization_factor=annualization_factor,
            risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
            benchmark_returns=b_f_te,
            benchmark_symbol=benchmark_symbol,
            benchmark_note=benchmark_note,
            rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
        )
        wf_splits.append(
            WalkForwardPortfolioSplit(
                fold_id=fold_id,
                train_period=f"{return_timestamps[0]} .. {return_timestamps[tr_end - 1]}",
                test_period=f"{ts_f_te[0]} .. {ts_f_te[-1]}",
                train_bars=int(tr_end),
                test_bars=int(te_end - tr_end),
                trained_weights=fold_w,
                oos_total_return_pct=sim_sel.metrics.total_return_pct,
                oos_sharpe_ratio=sim_sel.metrics.sharpe_ratio,
                oos_max_drawdown_pct=sim_sel.metrics.max_drawdown_pct,
                equal_weight_oos_return_pct=sim_eq.metrics.total_return_pct,
                equal_weight_oos_sharpe=sim_eq.metrics.sharpe_ratio,
            )
        )

    # Transaction Cost Sensitivity evaluated on untouched test slice
    bps_grid = sorted({0.0, 2.0, 5.0, 10.0, 25.0, 50.0, float(cfg.transaction_cost_bps)})
    cost_sensitivity: List[TransactionCostSensitivityRow] = []
    for bps in bps_grid:
        s_cost = simulate_portfolio_path(
            return_matrix=r_test,
            return_timestamps=ts_test,
            symbols=symbols,
            target_weights=selected_weights,
            initial_capital=cfg.initial_capital,
            rebalance_frequency=cfg.rebalance_frequency,
            transaction_cost_bps=bps,
            annualization_factor=annualization_factor,
            risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
            rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
        )
        cost_sensitivity.append(
            TransactionCostSensitivityRow(
                cost_bps=round(bps, 2),
                total_return_pct=s_cost.metrics.total_return_pct,
                sharpe_ratio=s_cost.metrics.sharpe_ratio,
                cost_drag_pct=s_cost.metrics.cost_drag_pct,
            )
        )

    # Weight Sensitivity on untouched test slice (tilt top weight +/-5%, tilt highest-vol +/-5%)
    weight_sensitivity: List[WeightSensitivityRow] = []
    base_vec = np.asarray([float(selected_weights.get(s, 0.0)) for s in symbols], dtype=float)
    top_idx = int(np.argmax(base_vec))
    vols = np.std(r_train, axis=0, ddof=1)
    hvol_idx = int(np.argmax(vols))

    perturb_specs = [
        ("Base Weights", base_vec.copy()),
    ]
    if n_assets >= 2:
        p1 = base_vec.copy()
        p1[top_idx] += 0.05
        p1 = project_to_constrained_simplex(p1 / np.sum(p1), cfg.constraints.min_weight, cfg.constraints.max_weight)
        perturb_specs.append((f"+5% {symbols[top_idx]} Concentration Tilt", p1))

        p2 = base_vec.copy()
        p2[top_idx] = max(0.0, p2[top_idx] - 0.05)
        p2 = project_to_constrained_simplex(
            p2 / max(np.sum(p2), 1e-9), cfg.constraints.min_weight, cfg.constraints.max_weight
        )
        perturb_specs.append((f"-5% {symbols[top_idx]} De-Concentration", p2))

        p3 = base_vec.copy()
        p3[hvol_idx] += 0.05
        p3 = project_to_constrained_simplex(p3 / np.sum(p3), cfg.constraints.min_weight, cfg.constraints.max_weight)
        perturb_specs.append((f"+5% High-Vol ({symbols[hvol_idx]}) Shift", p3))

    for label, vec in perturb_specs:
        w_map = {s: float(vec[i]) for i, s in enumerate(symbols)}
        sim_w = simulate_portfolio_path(
            return_matrix=r_test,
            return_timestamps=ts_test,
            symbols=symbols,
            target_weights=w_map,
            initial_capital=cfg.initial_capital,
            rebalance_frequency=cfg.rebalance_frequency,
            transaction_cost_bps=cfg.transaction_cost_bps,
            annualization_factor=annualization_factor,
            risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
            rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
        )
        l1_delta = float(np.sum(np.abs(vec - base_vec)))
        weight_sensitivity.append(
            WeightSensitivityRow(
                perturbation_label=label,
                weight_l1_delta=round(l1_delta, 4),
                total_return_pct=sim_w.metrics.total_return_pct,
                sharpe_ratio=sim_w.metrics.sharpe_ratio,
                max_drawdown_pct=sim_w.metrics.max_drawdown_pct,
            )
        )

    # Rebalancing Frequency Comparison on untouched test slice
    freqs: List[RebalanceFrequency] = ["none", "daily", "weekly", "monthly"]
    rebal_rows: List[RebalanceFrequencyRow] = []
    for freq in freqs:
        sim_f = simulate_portfolio_path(
            return_matrix=r_test,
            return_timestamps=ts_test,
            symbols=symbols,
            target_weights=selected_weights,
            initial_capital=cfg.initial_capital,
            rebalance_frequency=freq,
            transaction_cost_bps=cfg.transaction_cost_bps,
            annualization_factor=annualization_factor,
            risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
        )
        rebal_rows.append(
            RebalanceFrequencyRow(
                rebalance_frequency=freq,
                total_return_pct=sim_f.metrics.total_return_pct,
                sharpe_ratio=sim_f.metrics.sharpe_ratio,
                max_drawdown_pct=sim_f.metrics.max_drawdown_pct,
                cumulative_turnover_multiple=sim_f.metrics.cumulative_turnover_multiple,
                total_transaction_costs=sim_f.metrics.total_transaction_costs,
            )
        )

    return PortfolioValidationReport(
        train_bars=int(len(r_train)),
        test_bars=int(len(r_test)),
        train_period=train_period,
        test_period=test_period,
        oos_selected_metrics=oos_sel_sim.metrics,
        oos_equal_weight_metrics=oos_eq_sim.metrics,
        walk_forward_splits=wf_splits,
        cost_sensitivity=cost_sensitivity,
        weight_sensitivity=weight_sensitivity,
        rebalance_comparison=rebal_rows,
        warnings=warnings,
    )
