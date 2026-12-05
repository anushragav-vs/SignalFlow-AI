# SignalFlow AI — Chronological Walk-Forward Backtesting Methodology

## 1. Core Principles

Time-series financial forecasting cannot use random cross-validation shuffling. `ResearchWalkForwardEngine` (`src/quant_labs/research/walk_forward.py`) enforces strict temporal causality:

1. **Zero Random Shuffling**: Observations remain ordered chronologically ($t_0 < t_1 < \dots < t_{N-1}$).
2. **Expanding & Rolling Windows**:
   - `expanding`: Training start remains fixed at $t_0$ while `train_end` advances across folds.
   - `rolling`: Training window maintains fixed trailing width `rolling_window_size`.
3. **Purging and Embargo (`gap = purge_bars + embargo_bars`)**: Enforces separation between `train_end` and `eval_start` so overlapping forward return labels or lagging rolling indicators do not bridge train and evaluation sets.
4. **Untouched Final Holdout Segment**: When $N \ge 35$, the final `holdout_ratio` (default `20%`) is withheld completely from cross-validation selection and evaluated strictly once after all CV folds complete.

---

## 2. Preventing Pre-Processing & Threshold Leakage

A subtle source of leakage occurs when feature scalers (`StandardScaler`) or adaptive classification thresholds ($\tau$) are fit across the full series before splitting:
- Inside every CV fold **and** the final holdout split, `ResearchWalkForwardEngine._evaluate_single_split()` computes:
  1. $\tau_{\text{train}} = \text{clip}(0.45 \cdot \sigma(R_{\text{train}}), \tau_{\min}, \tau_{\max})$ strictly from `y_return[train_idx]`.
  2. Direction class labels $y_{\text{train}}, y_{\text{eval}}$ using $\tau_{\text{train}}$.
  3. `StandardScaler().fit(X[train_idx])` applied via `.transform(X[eval_idx])`.

---

## 3. Window Metadata Persistence

Every walk-forward evaluation records per-window metadata into `quant_experiments.windows_json`:
- `window_id`
- `window_mode` (`expanding` or `rolling`)
- `train_period` and `eval_period` (UTC ISO timestamps)
- `n_train`, `n_eval`, `train_tau`
- `mae` and `directional_accuracy` per fold

---

## 4. Known Limitations

- **Limited Intraday Cache Depth**: On compact datasets (e.g., 80–120 bars cached from rate-limited free APIs), individual early CV folds may have smaller training counts; models with high sample requirements (such as `LSTM` requiring $\ge 60$ training bars) skip undersized folds or mark the experiment `skipped` honestly.
- **Historical News Density**: Backtest ablation performance on news groups (`C`, `D`, `E`) depends directly on the overlap between stored news timestamps in SQLite `signals` and the candle timestamp range in `forex_candles`.
