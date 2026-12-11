"""
SignalFlow AI - Constrained Quantitative Portfolio Optimizer
Implements Minimum Variance, Maximum Sharpe, Risk Parity (Equal Risk Contribution),
and Equal Weight allocations under long-only box-simplex constraints.
Parameters (mean returns & Ledoit-Wolf shrinkage / regularized covariance) are always
estimated exclusively from chronological training slices to eliminate look-ahead bias.
"""

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
from scipy.optimize import minimize
from sklearn.covariance import LedoitWolf

from src.portfolio.models import OptimizationConstraints, PortfolioOptimizationMethod

METHOD_LABELS: Dict[str, str] = {
    "equal_weight": "Equal Weight (1/N Baseline)",
    "min_variance": "Minimum Variance (Constrained)",
    "max_sharpe": "Maximum Sharpe (Constrained)",
    "risk_parity": "Risk Parity (Equal Risk Contribution)",
    "custom": "Custom Target Weights",
}


def validate_simplex_constraints(n_assets: int, constraints: OptimizationConstraints) -> None:
    """Validates feasibility of long-only simplex weight bounds."""
    if n_assets < 2:
        raise ValueError("Portfolio optimization requires at least 2 distinct instruments.")
    if constraints.min_weight > constraints.max_weight:
        raise ValueError(
            f"min_weight ({constraints.min_weight}) cannot exceed max_weight ({constraints.max_weight})."
        )
    if constraints.min_weight * n_assets > 1.0 + 1e-6:
        raise ValueError(
            f"Infeasible constraints: min_weight ({constraints.min_weight}) * {n_assets} instruments > 1.0."
        )
    if constraints.max_weight * n_assets < 1.0 - 1e-6:
        raise ValueError(
            f"Infeasible constraints: max_weight ({constraints.max_weight}) * {n_assets} instruments < 1.0."
        )


def normalize_custom_weights(
    symbols: Sequence[str],
    weights: Optional[Dict[str, float]],
    constraints: Optional[OptimizationConstraints] = None,
) -> Dict[str, float]:
    """Validates long-only custom portfolio weights summing to 1.0 across `symbols`."""
    if not weights:
        raise ValueError("Custom optimization_method requires explicit weights mapping for selected symbols.")

    out: Dict[str, float] = {}
    for sym in symbols:
        if sym not in weights:
            raise ValueError(f"Missing weight for selected instrument '{sym}'.")
        w = float(weights[sym])
        if not math.isfinite(w) or w < -1e-9:
            raise ValueError(f"Invalid long-only weight for '{sym}': {w} (must be finite and >= 0).")
        out[sym] = max(0.0, w)

    extra = [k for k in weights.keys() if k not in set(symbols)]
    if extra:
        raise ValueError(f"Weight mapping contains unselected instruments: {extra}.")

    total = sum(out.values())
    if abs(total - 1.0) > 0.015:
        raise ValueError(f"Portfolio weights must sum to 1.0 (100%); got {total:.4f}.")
    # Normalize slight float rounding differences cleanly to exact 1.0
    out = {k: round(v / total, 6) for k, v in out.items()}
    # Adjust rounding drift on largest weight
    drift = 1.0 - sum(out.values())
    max_sym = max(out.keys(), key=lambda k: out[k])
    out[max_sym] = round(out[max_sym] + drift, 6)

    if constraints is not None:
        for sym, w in out.items():
            if w < constraints.min_weight - 1e-4 or w > constraints.max_weight + 1e-4:
                raise ValueError(
                    f"Custom weight for '{sym}' ({w:.4f}) violates bounds "
                    f"[{constraints.min_weight:.4f}, {constraints.max_weight:.4f}]."
                )
    return out


def project_to_constrained_simplex(
    w: np.ndarray,
    min_w: float,
    max_w: float,
) -> np.ndarray:
    """Projects a weight vector onto {w in [min_w, max_w]^N : sum(w) = 1} via bisection."""
    n = len(w)
    if n == 0:
        return w
    lo = float(np.min(w - max_w))
    hi = float(np.max(w - min_w))
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        clipped = np.clip(w - mid, min_w, max_w)
        if np.sum(clipped) > 1.0:
            lo = mid
        else:
            hi = mid
    res = np.clip(w - 0.5 * (lo + hi), min_w, max_w)
    s = float(np.sum(res))
    if s > 0:
        res = res / s
    return res


def estimate_train_moments(
    return_matrix_train: np.ndarray,
    annualization_factor: float,
    use_shrinkage: bool = True,
) -> Tuple[np.ndarray, np.ndarray, str, bool]:
    """
    Estimates annualized expected returns `mu` and PSD annualized covariance `Sigma`
    strictly from historical training returns.
    Also reports whether the training covariance matrix is degenerate (zero-variance).
    """
    raw = np.asarray(return_matrix_train, dtype=float)
    if raw.ndim != 2 or raw.shape[0] < 2 or raw.shape[1] < 2:
        raise ValueError("Training return matrix must contain at least 2 observations and 2 instruments.")
    finite_mask = np.isfinite(raw)
    if not np.all(finite_mask):
        finite_ratio = float(np.mean(finite_mask))
        if finite_ratio < 0.8:
            raise ValueError("Training returns contain excessive non-finite (NaN/Inf) entries.")
    r = np.nan_to_num(raw, nan=0.0, posinf=0.0, neginf=0.0)
    t_len, n_assets = r.shape
    mu_ann = np.mean(r, axis=0) * annualization_factor

    col_stds = np.std(r, axis=0, ddof=1)
    is_zero_var = bool(np.max(col_stds) <= 1e-10)

    cov_method = "sample_regularized"
    if is_zero_var:
        cov_ann = np.zeros((n_assets, n_assets), dtype=float)
    elif use_shrinkage and t_len >= 10:
        try:
            lw = LedoitWolf(assume_centered=False).fit(r)
            cov_ann = np.asarray(lw.covariance_, dtype=float) * annualization_factor
            cov_method = "ledoit_wolf_shrinkage"
        except Exception:
            cov_ann = np.cov(r.T, ddof=1) * annualization_factor
    else:
        cov_ann = np.cov(r.T, ddof=1) * annualization_factor if t_len > 1 else np.eye(n_assets) * 1e-4

    cov_ann = np.nan_to_num(cov_ann, nan=0.0, posinf=0.0, neginf=0.0)
    cov_ann = 0.5 * (cov_ann + cov_ann.T)
    eigvals, eigvecs = np.linalg.eigh(cov_ann)
    eigvals = np.maximum(eigvals, 1e-10)
    cov_psd = eigvecs @ np.diag(eigvals) @ eigvecs.T
    cov_psd = 0.5 * (cov_psd + cov_psd.T)
    return mu_ann, cov_psd, cov_method, is_zero_var


def _is_valid_weight_vector(w: np.ndarray, min_w: float, max_w: float) -> bool:
    if w is None or not np.all(np.isfinite(w)):
        return False
    if abs(float(np.sum(w)) - 1.0) > 1e-3:
        return False
    if float(np.min(w)) < min_w - 1e-4 or float(np.max(w)) > max_w + 1e-4:
        return False
    return True


def _run_slsqp_multistart(
    objective: Any,
    starts: Sequence[np.ndarray],
    bounds: Sequence[Tuple[float, float]],
    eq_constraint: Dict[str, Any],
    min_w: float,
    max_w: float,
    maxiter: int = 500,
    ftol: float = 1e-9,
) -> Tuple[Optional[np.ndarray], bool]:
    best_x: Optional[np.ndarray] = None
    best_fun = float("inf")
    best_converged = False

    for x0 in starts:
        res = minimize(
            objective,
            x0=x0,
            method="SLSQP",
            bounds=bounds,
            constraints=[eq_constraint],
            options={"maxiter": maxiter, "ftol": ftol},
        )
        cand = np.asarray(res.x, dtype=float)
        if not np.all(np.isfinite(cand)) or not np.isfinite(res.fun):
            continue
        proj = project_to_constrained_simplex(cand, min_w, max_w)
        if not _is_valid_weight_vector(proj, min_w, max_w):
            continue
        is_ok = bool(res.success)
        if (is_ok and not best_converged) or (is_ok == best_converged and float(res.fun) < best_fun):
            best_x = proj
            best_fun = float(res.fun)
            best_converged = is_ok

    return best_x, best_converged


def solve_portfolio_weights(
    method: PortfolioOptimizationMethod,
    symbols: Sequence[str],
    return_matrix_train: np.ndarray,
    annualization_factor: float,
    constraints: OptimizationConstraints,
    custom_weights: Optional[Dict[str, float]] = None,
    raise_on_failure: bool = False,
) -> Dict[str, object]:
    """
    Computes target portfolio weights strictly from `return_matrix_train`.
    Returns dictionary containing weights map, train metrics, solver convergence, and note.
    """
    n = len(symbols)
    validate_simplex_constraints(n, constraints)

    mu_ann, cov_ann, cov_method, is_zero_var = estimate_train_moments(
        return_matrix_train=return_matrix_train,
        annualization_factor=annualization_factor,
        use_shrinkage=constraints.covariance_shrinkage,
    )

    min_w = float(constraints.min_weight)
    max_w = float(constraints.max_weight)
    bounds = [(min_w, max_w) for _ in range(n)]
    eq_constraint = {"type": "eq", "fun": lambda w: float(np.sum(w) - 1.0)}

    eq_init = project_to_constrained_simplex(np.full(n, 1.0 / n, dtype=float), min_w, max_w)
    inv_vols = 1.0 / np.sqrt(np.maximum(np.diag(cov_ann), 1e-10))
    inv_vol_init = project_to_constrained_simplex(inv_vols / np.sum(inv_vols), min_w, max_w)

    converged = True
    note = f"Estimated strictly on training window ({len(return_matrix_train)} bars, {cov_method})."

    if method in ("min_variance", "max_sharpe", "risk_parity") and is_zero_var:
        converged = False
        msg = (
            f"Optimization '{method}' cannot optimize covariance/risk across zero-variance "
            "constant training returns."
        )
        if raise_on_failure:
            raise ValueError(msg)
        w_vec = eq_init
        note = msg
    elif method == "custom":
        w_dict = normalize_custom_weights(symbols, custom_weights, constraints=constraints)
        w_vec = np.asarray([w_dict[s] for s in symbols], dtype=float)
        note = "User-specified target weights validated against long-only bounds."

    elif method == "equal_weight":
        w_vec = eq_init
        note = "1/N Equal Weight allocation (projected if bounds restrict 1/N)."

    elif method == "min_variance":
        def obj_min_var(w: np.ndarray) -> float:
            return float(w @ cov_ann @ w)

        best_x, converged = _run_slsqp_multistart(
            obj_min_var,
            starts=(inv_vol_init, eq_init),
            bounds=bounds,
            eq_constraint=eq_constraint,
            min_w=min_w,
            max_w=max_w,
            maxiter=400,
        )
        if best_x is None or not converged:
            converged = False
            msg = f"Optimization '{method}' failed to converge to a valid weight vector."
            if raise_on_failure:
                raise ValueError(msg)
            w_vec = best_x if best_x is not None else eq_init
            note = msg
        else:
            w_vec = best_x

    elif method == "max_sharpe":
        rf = float(constraints.risk_free_rate_annual)
        if float(np.max(mu_ann)) <= rf:
            note += " All training expected returns <= risk-free rate; maximizing excess return/risk ratio."

        def obj_neg_sharpe(w: np.ndarray) -> float:
            vol = math.sqrt(max(float(w @ cov_ann @ w), 1e-12))
            ret = float(mu_ann @ w)
            return -((ret - rf) / vol)

        top_mu = np.zeros(n, dtype=float)
        top_mu[int(np.argmax(mu_ann))] = 1.0
        top_mu_init = project_to_constrained_simplex(top_mu, min_w, max_w)
        best_x, converged = _run_slsqp_multistart(
            obj_neg_sharpe,
            starts=(eq_init, inv_vol_init, top_mu_init),
            bounds=bounds,
            eq_constraint=eq_constraint,
            min_w=min_w,
            max_w=max_w,
            maxiter=500,
        )
        if best_x is None or not converged:
            converged = False
            msg = f"Optimization '{method}' failed to converge to a valid weight vector."
            if raise_on_failure:
                raise ValueError(msg)
            w_vec = best_x if best_x is not None else eq_init
            note = msg
        else:
            w_vec = best_x

    elif method == "risk_parity":
        rp_min = max(1e-6, min_w)
        rp_bounds = [(rp_min, max_w) for _ in range(n)]
        target_share = 1.0 / n

        def obj_erc(w: np.ndarray) -> float:
            port_var = max(float(w @ cov_ann @ w), 1e-12)
            marginal = cov_ann @ w
            rc_share = (w * marginal) / port_var
            return float(np.sum((rc_share - target_share) ** 2)) * 1e4

        best_x, converged = _run_slsqp_multistart(
            obj_erc,
            starts=(np.clip(inv_vol_init, rp_min, max_w), np.clip(eq_init, rp_min, max_w)),
            bounds=rp_bounds,
            eq_constraint=eq_constraint,
            min_w=min_w,
            max_w=max_w,
            maxiter=600,
            ftol=1e-10,
        )
        if best_x is None or not converged:
            converged = False
            msg = f"Optimization '{method}' failed to converge to a valid weight vector."
            if raise_on_failure:
                raise ValueError(msg)
            w_vec = best_x if best_x is not None else eq_init
            note = msg
        else:
            w_vec = best_x
    else:
        raise ValueError(f"Unsupported optimization method: {method}")

    if not _is_valid_weight_vector(w_vec, min_w, max_w):
        msg = f"Optimization '{method}' produced invalid non-finite or out-of-bounds weights."
        if raise_on_failure:
            raise ValueError(msg)
        converged = False
        w_vec = eq_init
        note = msg

    # Clean rounding to exact 1.0 sum
    w_rounded = {sym: round(float(w_vec[i]), 6) for i, sym in enumerate(symbols)}
    drift = 1.0 - sum(w_rounded.values())
    anchor = max(w_rounded.keys(), key=lambda k: w_rounded[k])
    w_rounded[anchor] = round(w_rounded[anchor] + drift, 6)

    train_ret = float(mu_ann @ w_vec)
    train_vol = math.sqrt(max(float(w_vec @ cov_ann @ w_vec), 0.0))
    train_sharpe = ((train_ret - float(constraints.risk_free_rate_annual)) / train_vol) if train_vol > 1e-10 else None

    return {
        "weights": w_rounded,
        "weight_vector": w_vec,
        "mu_ann": mu_ann,
        "cov_ann": cov_ann,
        "train_expected_return_pct": round(train_ret * 100.0, 2) if math.isfinite(train_ret) else None,
        "train_volatility_pct": round(train_vol * 100.0, 2) if math.isfinite(train_vol) else None,
        "train_sharpe": round(train_sharpe, 3) if (train_sharpe is not None and math.isfinite(train_sharpe)) else None,
        "solver_converged": converged,
        "note": note,
    }
