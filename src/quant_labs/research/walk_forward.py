"""
SignalFlow AI - Research Chronological Walk-Forward Backtesting Engine
Implements non-shuffled chronological expanding or rolling windows with
purge + embargo gaps, train-only threshold & scaler fitting, and an untouched
final holdout evaluation segment.
"""

from typing import Any, Callable, Dict, List, Optional, Sequence
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

from src.features.targets import compute_adaptive_threshold
from src.quant_labs.research.metrics_extended import compile_research_metrics


def _classify_directions_with_tau(returns: np.ndarray, tau: float) -> np.ndarray:
    return np.where(returns > tau, 1, np.where(returns < -tau, -1, 0)).astype(np.int64)


class ResearchWalkForwardEngine:
    """
    Chronological backtester guaranteeing:
    1. No random shuffling.
    2. Train-only fitting of scalers and adaptive direction thresholds.
    3. Purge + embargo spacing between train and evaluation windows.
    4. Untouched final holdout period evaluated strictly once after CV windows.
    """

    def __init__(
        self,
        window_mode: str = "expanding",
        n_splits: int = 3,
        purge_bars: int = 1,
        embargo_bars: int = 1,
        holdout_ratio: float = 0.20,
        rolling_window_size: Optional[int] = None,
        min_train_samples: int = 15,
    ):
        if window_mode not in ("expanding", "rolling"):
            raise ValueError("window_mode must be 'expanding' or 'rolling'")
        self.window_mode = window_mode
        self.n_splits = max(1, n_splits)
        self.purge_bars = max(0, purge_bars)
        self.embargo_bars = max(0, embargo_bars)
        self.holdout_ratio = max(0.0, min(0.4, holdout_ratio))
        self.rolling_window_size = rolling_window_size
        self.min_train_samples = max(10, min_train_samples)

    def _build_windows(self, n_samples: int) -> Dict[str, Any]:
        """Generates strictly chronological purged CV folds + final holdout slice."""
        gap = self.purge_bars + self.embargo_bars
        holdout_len = int(round(n_samples * self.holdout_ratio)) if n_samples >= 35 else 0
        dev_end = n_samples - holdout_len - (gap if holdout_len > 0 else 0)

        if dev_end < self.min_train_samples + 4:
            # Fallback for compact sample counts while preserving strict chronological separation
            split_pt = max(self.min_train_samples, int(n_samples * 0.65))
            val_start = min(n_samples - 2, split_pt + gap)
            return {
                "cv_windows": [(np.arange(0, split_pt), np.arange(val_start, n_samples))],
                "holdout": None,
                "gap_bars": gap,
            }

        # Carve development range [0 .. dev_end) into chronological folds
        avail_for_test = max(6, dev_end - self.min_train_samples)
        fold_size = max(3, avail_for_test // self.n_splits)
        cv_windows = []

        for k in range(self.n_splits):
            test_start = self.min_train_samples + k * fold_size
            test_end = min(dev_end, test_start + fold_size)
            train_end = test_start - gap
            if train_end < self.min_train_samples or test_start >= dev_end or test_start >= test_end:
                continue

            if self.window_mode == "rolling":
                win_len = self.rolling_window_size or self.min_train_samples
                train_start = max(0, train_end - win_len)
            else:
                train_start = 0

            cv_windows.append((np.arange(train_start, train_end), np.arange(test_start, test_end)))

        holdout_slice = None
        if holdout_len > 0:
            h_start = n_samples - holdout_len
            h_train_end = h_start - gap
            if h_train_end >= self.min_train_samples:
                h_train_start = (
                    max(0, h_train_end - (self.rolling_window_size or h_train_end))
                    if self.window_mode == "rolling"
                    else 0
                )
                holdout_slice = (np.arange(h_train_start, h_train_end), np.arange(h_start, n_samples))

        return {"cv_windows": cv_windows, "holdout": holdout_slice, "gap_bars": gap}

    def run_backtest(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        current_prices: np.ndarray,
        y_future_prices: np.ndarray,
        timestamps: Sequence[str],
        model_factory: Callable[[], Any],
        symbol: str,
        timeframe: str,
    ) -> Dict[str, Any]:
        """
        Executes full chronological walk-forward CV and separate untouched holdout evaluation.
        """
        n_samples = len(X)
        if n_samples < self.min_train_samples + 4:
            return {
                "status": "insufficient_data",
                "reason": f"Need at least {self.min_train_samples + 4} chronological rows; got {n_samples}.",
                "samples_evaluated": 0,
            }

        plan = self._build_windows(n_samples)
        cv_windows = plan["cv_windows"]
        if not cv_windows:
            return {
                "status": "insufficient_data",
                "reason": "Unable to construct non-overlapping purged CV folds from current sample length.",
                "samples_evaluated": 0,
            }

        cv_pred_ret, cv_pred_dir, cv_probs = [], [], []
        cv_low_p, cv_high_p = [], []
        cv_true_ret, cv_true_dir, cv_true_p = [], [], []
        window_summaries: List[Dict[str, Any]] = []

        skipped_reasons: List[str] = []
        last_cv_model = None
        last_cv_val_X: Optional[np.ndarray] = None
        last_cv_val_y_return: Optional[np.ndarray] = None
        for win_id, (tr_idx, te_idx) in enumerate(cv_windows, start=1):
            res_w = self._evaluate_single_split(
                X=X,
                y_return=y_return,
                current_prices=current_prices,
                y_future_prices=y_future_prices,
                timestamps=timestamps,
                train_idx=tr_idx,
                eval_idx=te_idx,
                model_factory=model_factory,
                symbol=symbol,
                timeframe=timeframe,
            )
            if res_w.get("skipped"):
                skipped_reasons.append(res_w.get("reason", "Skipped due to insufficient training window."))
                continue

            cv_pred_ret.extend(res_w["pred_ret"])
            cv_pred_dir.extend(res_w["pred_dir"])
            cv_probs.extend(res_w["probs"])
            cv_low_p.extend(res_w["low_p"])
            cv_high_p.extend(res_w["high_p"])
            cv_true_ret.extend(res_w["true_ret"])
            cv_true_dir.extend(res_w["true_dir"])
            cv_true_p.extend(res_w["true_p"])

            last_cv_model = res_w["model"]
            last_cv_val_X = res_w["X_eval"]
            last_cv_val_y_return = np.asarray(res_w["true_ret"], dtype=float)

            window_summaries.append({
                "window_id": win_id,
                "window_mode": self.window_mode,
                "train_period": f"{timestamps[tr_idx[0]]} .. {timestamps[tr_idx[-1]]}",
                "eval_period": f"{timestamps[te_idx[0]]} .. {timestamps[te_idx[-1]]}",
                "n_train": int(len(tr_idx)),
                "n_eval": int(len(te_idx)),
                "train_tau": round(float(res_w["tau"]), 6),
                "mae": res_w["metrics"]["forecast_metrics"]["mae"],
                "directional_accuracy": res_w["metrics"]["forecast_metrics"]["directional_accuracy"],
            })

        if not cv_true_ret:
            return {
                "status": "skipped",
                "reason": skipped_reasons[-1] if skipped_reasons else "All CV folds skipped due to model sample constraints.",
                "samples_evaluated": 0,
            }

        cv_metrics = compile_research_metrics(
            y_true_return=np.asarray(cv_true_ret, dtype=float),
            y_pred_return=np.asarray(cv_pred_ret, dtype=float),
            y_true_dir=np.asarray(cv_true_dir, dtype=int),
            y_pred_dir=np.asarray(cv_pred_dir, dtype=int),
            prob_matrix=np.asarray(cv_probs, dtype=float),
            y_true_prices=np.asarray(cv_true_p, dtype=float),
            lower_bounds=np.asarray(cv_low_p, dtype=float),
            upper_bounds=np.asarray(cv_high_p, dtype=float),
            timeframe=timeframe,
        )

        # Evaluate untouched final holdout segment if available
        holdout_report: Optional[Dict[str, Any]] = None
        last_fitted_model = None
        last_scaler = None
        if plan["holdout"] is not None:
            h_tr, h_te = plan["holdout"]
            res_h = self._evaluate_single_split(
                X=X,
                y_return=y_return,
                current_prices=current_prices,
                y_future_prices=y_future_prices,
                timestamps=timestamps,
                train_idx=h_tr,
                eval_idx=h_te,
                model_factory=model_factory,
                symbol=symbol,
                timeframe=timeframe,
            )
            if not res_h.get("skipped"):
                last_fitted_model = res_h["model"]
                last_scaler = res_h["scaler"]
                holdout_report = {
                    "period": f"{timestamps[h_te[0]]} .. {timestamps[h_te[-1]]}",
                    "n_train": int(len(h_tr)),
                    "n_holdout": int(len(h_te)),
                    "train_tau": round(float(res_h["tau"]), 6),
                    **res_h["metrics"],
                }

        train_period_all = f"{window_summaries[0]['train_period'].split(' .. ')[0]} .. {window_summaries[-1]['train_period'].split(' .. ')[1]}"
        val_period_all = f"{window_summaries[0]['eval_period'].split(' .. ')[0]} .. {window_summaries[-1]['eval_period'].split(' .. ')[1]}"
        test_period_all = holdout_report["period"] if holdout_report else val_period_all

        return {
            "status": "completed",
            "symbol": symbol,
            "timeframe": timeframe,
            "window_mode": self.window_mode,
            "purge_bars": self.purge_bars,
            "embargo_bars": self.embargo_bars,
            "train_period": train_period_all,
            "val_period": val_period_all,
            "test_period": test_period_all,
            "windows": window_summaries,
            "cv_metrics": cv_metrics,
            "holdout_metrics": holdout_report,
            "fitted_model": last_fitted_model,
            "fitted_scaler": last_scaler,
            "cv_fitted_model": last_cv_model,
            "cv_val_X": last_cv_val_X,
            "cv_val_y_return": last_cv_val_y_return,
        }

    def _evaluate_single_split(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        current_prices: np.ndarray,
        y_future_prices: np.ndarray,
        timestamps: Sequence[str],
        train_idx: np.ndarray,
        eval_idx: np.ndarray,
        model_factory: Callable[[], Any],
        symbol: str,
        timeframe: str,
    ) -> Dict[str, Any]:
        # Train-only adaptive threshold tau (prevents threshold lookahead leakage)
        tau = compute_adaptive_threshold(pd.Series(y_return[train_idx]), timeframe=timeframe)
        if "XAU" in symbol.upper():
            tau = tau * 1.5

        y_dir_train = _classify_directions_with_tau(y_return[train_idx], tau)
        y_dir_eval = _classify_directions_with_tau(y_return[eval_idx], tau)

        # Train-only feature standardization
        scaler = StandardScaler()
        X_train = scaler.fit_transform(X[train_idx])
        X_eval = scaler.transform(X[eval_idx])

        model = model_factory()
        if hasattr(model, "min_required_samples") and len(X_train) < model.min_required_samples:
            return {
                "skipped": True,
                "reason": (
                    f"{model.model_name} requires at least {model.min_required_samples} training bars "
                    f"(got {len(X_train)})."
                ),
            }

        model.fit(X_train, y_return[train_idx], y_dir_train)

        pred_ret, pred_dir, probs = [], [], []
        low_p, high_p = [], []
        for pos, idx in enumerate(eval_idx):
            curr_p = float(current_prices[idx])
            res = model.predict(
                X_eval[pos : pos + 1],
                current_price=curr_p,
                timestamp=str(timestamps[idx]),
                symbol=symbol,
                timeframe=timeframe,
            )
            pred_ret.append(res.expected_return)
            dir_num = 1 if res.direction == "Bullish" else (-1 if res.direction == "Bearish" else 0)
            pred_dir.append(dir_num)
            probs.append([
                res.direction_probabilities.get("Bearish", 0.333),
                res.direction_probabilities.get("Sideways", 0.334),
                res.direction_probabilities.get("Bullish", 0.333),
            ])
            low_p.append(res.target_price_lower)
            high_p.append(res.target_price_upper)

        true_ret = y_return[eval_idx]
        true_p = y_future_prices[eval_idx]
        split_metrics = compile_research_metrics(
            y_true_return=np.asarray(true_ret, dtype=float),
            y_pred_return=np.asarray(pred_ret, dtype=float),
            y_true_dir=np.asarray(y_dir_eval, dtype=int),
            y_pred_dir=np.asarray(pred_dir, dtype=int),
            prob_matrix=np.asarray(probs, dtype=float),
            y_true_prices=np.asarray(true_p, dtype=float),
            lower_bounds=np.asarray(low_p, dtype=float),
            upper_bounds=np.asarray(high_p, dtype=float),
            timeframe=timeframe,
        )

        return {
            "skipped": False,
            "tau": tau,
            "model": model,
            "scaler": scaler,
            "X_eval": X_eval,
            "pred_ret": pred_ret,
            "pred_dir": pred_dir,
            "probs": probs,
            "low_p": low_p,
            "high_p": high_p,
            "true_ret": true_ret.tolist(),
            "true_dir": y_dir_eval.tolist(),
            "true_p": true_p.tolist(),
            "metrics": split_metrics,
        }
