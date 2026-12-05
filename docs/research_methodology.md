# SignalFlow AI — Quantitative Research Methodology

## 1. Objective & Design Isolation

The **Quant Research Lab** (`src/quant_labs/research/`) provides a controlled, reproducible research environment for evaluating currency-pair and precious-metal forecasting hypotheses without mutating production checkpoints (`data/models/*.joblib`) or historical ledger records (`forex_prediction_ledger`).

Every experiment records:
- Deterministic `experiment_id` (`exp_YYYYMMDDHHMMSS_<hex>`)
- Deterministic SHA-256 `dataset_version` (`ds_<12-hex>`) computed over instrument, timeframe, candle OHLC timestamps, and aligned news signal IDs
- Git short commit hash (`git_commit`), train/validation/test periods, hyperparameters, walk-forward fold summaries, and separated evaluation metrics

---

## 2. Candidate Model Families

All research wrappers implement `BaseForecaster` (`src/models/base_model.py`):

| Key | Model | Formulation & Uncertainty Bounds | Applicability Constraint |
| :--- | :--- | :--- | :--- |
| `naive_baseline` | `NaiveBaselineForecaster` | Random walk zero expected return ($E[R]=0$), empirical class priors, historical quantile spread $[q_{10}, q_{50}, q_{90}]$ | Always runnable baseline |
| `lightgbm` | `LightGBMResearchForecaster` | Reuses production `DirectionClassifier`, `ReturnRegressor`, and pinball `QuantileIntervalRegressor` | Tabular tree baseline |
| `xgboost` | `XGBoostResearchForecaster` | `XGBClassifier` + `XGBRegressor` with active-class index remapping and empirical residual quantiles | Tabular tree comparison |
| `random_forest` | `RandomForestResearchForecaster` | `RandomForestClassifier` + `RandomForestRegressor` with cross-tree prediction percentiles $[10, 50, 90]$ | Non-boosted bagged ensemble |
| `lstm` | `SequenceLSTMForecaster` | Single-layer CPU PyTorch `nn.LSTM` (`seq_len=6`) with dual classification + regression heads | Requires $\ge 60$ training samples (`min_required_samples = 60`); honestly marked `skipped` on smaller windows |

Directional labels combine calibrated directional probabilities with return magnitude relative to instrument/horizon noise thresholds $\tau$:
- Bullish ($+1$): $\hat{R}_{t+h} > \tau$ and $P(\text{Bullish}) \ge P(\text{Bearish})$
- Bearish ($-1$): $\hat{R}_{t+h} < -\tau$ and $P(\text{Bearish}) \ge P(\text{Bullish})$
- Sideways ($0$): $|\hat{R}_{t+h}| \le \tau$

---

## 3. Controlled Feature-Group Ablation Studies (Groups A–E)

`AblationRunner` (`src/quant_labs/research/ablation_engine.py`) evaluates five nested feature configurations over identical chronological folds and model hyperparameters:

- **Group A (`A_tech_only`)**: Backward-looking returns (`1, 3, 5, 12, 24`), EMA distance ratios (`9, 21, 50`), EMA spread, RSI (`14`), normalized MACD histogram, and candle geometry ratios (15 features).
- **Group B (`B_tech_volatility`)**: Group A + ATR %, Bollinger width & `%B`, rolling realized volatility (`12, 24`), cyclical UTC hour/day harmonics, and Tokyo/London/New York/overlap indicators (31 features).
- **Group C (`C_tech_news_sentiment`)**: Group B + exponentially decayed Strands Decider 2B sentiment, 6h/24h news counts, 24h net polarity, and hours since last signal (36 features).
- **Group D (`D_tech_news_impact`)**: Group C + Market Impact Predictor 6h/24h impact sums, max 24h impact, and critical-event flags (40 features).
- **Group E (`E_tech_news_cross_currency`)**: Group D + cross-currency basket returns and dispersion aligned via causal backward `pd.merge_asof(..., direction="backward")` across peer pairs stored in `forex_candles` (44 features). When peer series are absent, `cross_currency_available` is reported honestly as `False` without synthesizing peer prices.

---

## 4. Forecasting Metrics vs. Strategy Metrics

Forecasting accuracy and trading-strategy metrics are strictly separated in `src/quant_labs/research/metrics_extended.py`:
- **Forecast Metrics**: `MAE`, `RMSE`, Pearson Information Coefficient (`correlation`), `Directional Accuracy %`, `Precision (Macro)`, `Recall (Macro)`, `F1 (Macro)`, `Multi-Class Brier Score`, `Expected Calibration Error (ECE)`, `PICP 80%`, and `MPIW`.
- **Gross Simulated Strategy Metrics**: `Trades Count`, `Cumulative Return %`, annualized `Sharpe Ratio`, `Maximum Drawdown %`, and `Strategy Win Rate %` (net cost-adjusted metrics are simulated in the Validation Lab).

---

## 5. Explainability & Epistemic Boundaries

`FeatureExplainabilityEngine` computes normalized feature importances (native tree feature importances or validation-fold permutation importance) aggregated across quantitative domains (`RSI`, `MACD`, `EMA`, `ATR`, `Historical Returns`, `Volatility`, `News Sentiment`, `Market Impact`, `Cross-Currency`). Explanations are disabled for `NaiveBaseline` (`supported = False`) and explicitly distinguish statistical predictive weight from causal macroeconomic proof.

---

## 6. Reproducing Experiments via CLI or API

```powershell
# Run and persist a comparison + ablation suite via Python
.\.venv\Scripts\python.exe -c "from src.quant_labs.service import QuantLabsService; svc = QuantLabsService(); print(svc.run_research_experiment('EUR/USD', '15m', experiment_mode='both', bypass_cooldown=True)['status'])"
```

Or trigger via REST:
- `GET /api/quant/research/comparisons?symbol=EUR/USD&timeframe=15m`
- `GET /api/quant/research/ablation?symbol=EUR/USD&timeframe=15m`
- `POST /api/quant/research/experiments`
