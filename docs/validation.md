# SignalFlow AI — Validation, Integrity & Drift Framework

## 1. Look-Ahead Bias Detection (`src/quant_labs/validation/leakage_detector.py`)

`LookAheadBiasDetector` runs automated checks covering:
1. **Unclosed Candle Guard (`unclosed_candle_guard`)**: Verifies no bar with `is_complete=False` enters model training or closed-bar inference.
2. **Target Column Exclusion (`target_column_exclusion`)**: Confirms zero columns matching `target_*`, `future_*`, `realized_*`, or `settlement_*` appear inside model input feature lists.
3. **News Availability Audit (`news_availability_audit`)**: Validates news timestamps (ISO 8601 and RFC 2822 RSS dates) and verifies consistent `available_at >= published_at` ordering. Unparseable timestamps fail closed (`datetime.max`) rather than silently falling back to `datetime.now()`.
4. **Causal Feature Invariance Test (`causal_feature_invariance`)**: Truncates the series at index $k$ and also injects heavily perturbed future candles ($> k$) plus post-$T_k$ news shocks (`+1s`). Asserts `max_abs_diff < 1e-9` between row-$k$ feature vectors across all three runs.
5. **Chronological Split & Embargo Audit (`check_chronological_splits`)**: Ensures $\max(\text{train}) < \min(\text{val}) < \min(\text{test})$ with enforced `embargo_minutes`.

---

## 2. Market Data Quality Validation (`src/quant_labs/validation/data_quality.py`)

`MarketDataValidator` validates candle series without ever fabricating missing prices:
- **OHLC Invariants**: `High >= max(Open, Close)`, `Low <= min(Open, Close)`, `High >= Low`, positive prices (`> 0`).
- **Temporal & Structural Checks**: Invalid timestamps, duplicate timestamps, out-of-order sequences, irregular intervals, and unexpected missing gaps (distinguishing Friday ~22:00 UTC to Sunday ~22:00 UTC forex closures as `weekend_gaps_count`).
- **Robust Price Jump Detection**: Uses **Median Absolute Deviation (MAD)** ($\sigma_{\text{robust}} = 1.4826 \cdot \text{median}(|r - \tilde{r}|)$) rather than sample standard deviation so multi-bar extreme jumps cannot mask themselves via variance inflation.
- **Provenance & Freshness**: Explicitly flags `continuity_cache` or `unknown` providers (`NON_EXCHANGE_PROVIDER_DATA`) and delayed/stale series.

---

## 3. Research-Only Transaction Cost Simulator (`src/quant_labs/validation/cost_simulator.py`)

Strictly decoupled from live order execution (`research_only = True, live_execution_connected = False`), `TransactionCostSimulator` compares gross vs. net performance using instrument-calibrated cost profiles:
- **Spread & Slippage**: Half-spread and half-slippage charged per unit of position turnover $|\text{pos}_t - \text{pos}_{t-1}|$:
  $$\text{cost}_{\text{exec},t} = \frac{|\Delta \text{pos}_t| \cdot 0.5 \cdot (\text{spread}_{\text{pips}} + \text{slippage}_{\text{pips}}) \cdot \text{pip\_size}}{P_t}$$
- **Commission**: Proportional basis-point charge $|\Delta \text{pos}_t| \cdot \text{commission\_bps} \times 10^{-4}$.
- **Financing / Swap**: Holding cost $|\text{pos}_t| \cdot \text{swap\_daily\_bps} \times 10^{-4} \cdot \Delta t_{\text{days}}$.

---

## 4. Non-Destructive Prediction Audit (`src/quant_labs/validation/prediction_audit.py`)

Audits `forex_prediction_ledger` without mutating or deleting historical predictions. Verifies timestamp validity, $T_{\text{horizon}} > T_{\text{pred}}$, positive base prices, target price reconstruction consistency ($P_0(1+\hat{R})$), ordered intervals ($q_{10} \le q_{90}$), settlement return consistency, no premature settlement before $T_{\text{horizon}}$, and `model_version` provenance.

---

## 5. Statistical Drift Monitoring (`src/quant_labs/validation/drift_monitor.py`)

`ModelDriftMonitor` compares baseline vs. recent distributions using:
- **Population Stability Index (PSI)** with Jeffreys/Laplace (`+0.5`) smoothing and adaptive quantile bins.
- **Two-Sample Kolmogorov-Smirnov Tests** (`scipy.stats.ks_2samp`).
- **Volatility Regime Ratio** ($\bar{\sigma}_{\text{recent}} / \bar{\sigma}_{\text{ref}}$) and rolling settled ledger error deltas.
- **Autocorrelation Safeguards**: Applies stricter effective thresholds on multi-bar rolling features (`volatility_12`, `news_count_24h`) alongside stationary observables (`return_1`, `high_low_ratio`) so normal random-walk fluctuations do not trigger noisy `ALERT` alarms. Auto-retraining is explicitly disabled (`auto_retrain_triggered = False`).
