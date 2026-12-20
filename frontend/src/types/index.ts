export type MarketSentiment = 'Bullish' | 'Bearish' | 'Neutral' | 'Noise';

export type PolicyAction = 'APPROVE' | 'BLOCK_NOISE' | 'BLOCK_NEUTRAL' | 'REVIEW_QUEUE';

export type ReviewStatus = 'NONE' | 'PENDING' | 'CONFIRMED' | 'RECLASSIFIED' | 'DISMISSED';

export interface Signal {
  id: number;
  timestamp: string;
  headline: string;
  canonical_url: string;
  publisher: string;
  article_body?: string;
  is_live: number | boolean;
  decider_sentiment: MarketSentiment;
  decider_confidence: number;
  probabilities: Record<string, number>;
  decider_latency_ms: number;
  decider_model_id: string;
  policy_action: PolicyAction;
  policy_reason: string;
  review_status: ReviewStatus;
  reviewer_action?: string;
  reviewer_notes?: string;
  corrected_label?: string;
  reviewed_at?: string;
  gemini_model_id?: string;
  gemini_status?: string;
  raw_summary?: string;
  event_summary?: string;
  transmission_mechanism?: string;
  affected_assets: string[];
  directional_implications?: string;
  uncertainties: string[];
  reported_facts: string[];
  analytical_hypotheses: string[];
  catalyst_watchpoints?: string[];
  market_impact_horizon?: string;
  institutional_risk_level?: string;
  peer_impact?: string[];
  cloud_latency_ms: number;
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  estimated_cost_usd: number;

  // Market Intelligence & Smart Ticker Detection
  detected_entities?: DetectedEntity[];
  affected_instruments?: AffectedInstrument[];
  currencies?: string[];
  economic_events?: string[];
  impact_score?: number;
  impact_level?: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  impact_dimensions?: ImpactDimensions;
  event_category?: string;
  volatility_assessment?: 'low' | 'moderate' | 'elevated' | 'extreme';
  impact_explanation?: string;
  impact_methodology?: string;
  impact_limitations?: string[];
  historical_context?: HistoricalContext;
}

export interface DetectedEntity {
  name: string;
  entity_type: 'forex_pair' | 'currency' | 'central_bank' | 'economic_indicator' | 'commodity' | 'equity' | string;
  mention_type: 'explicit' | 'implicit' | 'contextual' | string;
  raw_match?: string;
  confidence?: number;
}

export interface AffectedInstrument {
  symbol: string;
  relationship: 'direct' | 'indirect' | 'potential';
  confidence: number;
  reason: string;
  mentioned_explicitly: boolean;
  potential_direction?: 'bullish' | 'bearish' | 'mixed' | 'uncertain';
}

export interface ImpactDimensions {
  economic_importance: number;
  surprise_magnitude: number;
  instrument_relevance: number;
  source_reliability: number;
  news_novelty: number;
  potential_volatility: number;
}

export interface HistoricalReactionWindow {
  status: string;
  absolute_return_pct?: number | null;
  signed_return_pct?: number | null;
  realized_volatility_pct?: number | null;
  max_favorable_move_pct?: number | null;
  max_adverse_move_pct?: number | null;
}

export interface HistoricalContext {
  has_historical_data: boolean;
  data_status: string;
  methodology: string;
  windows: Record<string, HistoricalReactionWindow>;
  disclaimer: string;
}

export interface MarketAlert {
  id: number;
  signal_id: number;
  rule_id?: number;
  alert_type: string;
  title: string;
  message: string;
  severity: 'info' | 'warning' | 'critical';
  created_at: string;
  is_read: boolean;
}

export interface AlertRule {
  id: number;
  name: string;
  condition_type: string;
  target_value?: string | null;
  min_confidence: number;
  enabled: boolean;
  created_at: string;
}

export type AssetClass = 'METAL' | 'FOREX' | 'EQUITY';

export interface UniverseInstrument {
  symbol: string;
  display_name: string;
  asset_class: AssetClass;
  exchange: string;
  base_currency?: string | null;
  quote_currency: string;
  company_name?: string | null;
  aliases: string[];
  is_active: boolean;
  is_fixed: boolean;
  provider_symbols: Record<string, string>;
  market_cap?: number | null;
  rank?: number | null;
  sector?: string | null;
  industry?: string | null;
  pip_size: number;
  pip_decimal: number;
  trading_calendar: string;
  last_verified_at?: string;
}

export interface UniverseRefreshStatus {
  provider: string;
  refresh_status: 'fresh' | 'cached' | 'stale' | 'failed' | 'uninitialized' | string;
  last_successful_update?: string | null;
  last_attempt_at?: string | null;
  cache_expires_at?: string | null;
  is_stale: boolean;
  stock_count: number;
  fixed_count: number;
  total_count: number;
  error_message?: string | null;
  eligibility_rules?: Record<string, any>;
}

export interface MarketUniverseResponse {
  supported_instruments: UniverseInstrument[];
  fixed_instruments: UniverseInstrument[];
  stock_ranking: UniverseInstrument[];
  asset_classes: AssetClass[];
  counts: {
    fixed: number;
    metals: number;
    forex: number;
    equity: number;
    total: number;
  };
  data_source: string;
  last_successful_update?: string | null;
  last_attempt_at?: string | null;
  cache_expires_at?: string | null;
  refresh_status: 'fresh' | 'cached' | 'stale' | 'failed' | 'uninitialized' | string;
  is_stale: boolean;
  error_message?: string | null;
  eligibility_rules?: Record<string, any>;
}

export interface SupportedInstrument {
  symbol: string;
  display_name?: string;
  name: string;
  asset_class?: AssetClass | string;
  exchange?: string;
  base_currency?: string | null;
  quote_currency: string;
  company_name?: string | null;
  market_cap?: number | null;
  rank?: number | null;
  is_fixed?: boolean;
  category: string;
  aliases: string[];
}

export interface InstrumentSummary {
  symbol: string;
  display_name?: string;
  name: string;
  asset_class?: AssetClass | string;
  exchange?: string;
  base_currency?: string | null;
  quote_currency: string;
  company_name?: string | null;
  market_cap?: number | null;
  rank?: number | null;
  is_fixed?: boolean;
  total_mentions: number;
  direct_count: number;
  indirect_count: number;
  potential_count: number;
  avg_impact_score: number;
  dominant_sentiment: string;
  sentiments: Record<string, number>;
}

export interface ForexInstrumentDetail {
  symbol: string;
  name: string;
  asset_class?: AssetClass | string;
  exchange?: string;
  company_name?: string | null;
  market_cap?: number | null;
  rank?: number | null;
  base_currency?: string | null;
  quote_currency: string;
  category: string;
  aliases: string[];
  total_correlated_signals: number;
  direct_count: number;
  indirect_count: number;
  potential_count: number;
  average_impact_score: number;
  critical_events_count: number;
  high_events_count: number;
  highest_impact_news?: Signal | null;
  relationship_counts: Record<string, number>;
  sentiment_counts: Record<string, number>;
  dominant_sentiment: string;
  sentiment_score: number;
  related_central_banks: string[];
  related_currencies: string[];
  macro_indicators: string[];
  historical_reaction?: HistoricalContext | null;
  market_quote?: any;
  signals: Signal[];
}

export interface IntelligenceStats {
  total_analyzed: number;
  avg_impact_score: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  top_events: Array<{ category: string; count: number }>;
  total_alerts: number;
  unread_alerts: number;
}

export interface MarketTicker {
  symbol: string;
  display_symbol: string;
  label: string;
  category: string;
  asset_class?: AssetClass | string;
  name: string;
  company_name?: string | null;
  market_cap?: number | null;
  rank?: number | null;
  price: number | null;
  prev_close: number | null;
  change_abs: number | null;
  change_pct: number | null;
  is_positive: boolean;
  day_high?: number | null;
  day_low?: number | null;
  year_high?: number | null;
  year_low?: number | null;
  volume?: number | null;
  currency: string;
  exchange: string;
  sparkline: number[];
  updated_at: string;
  is_live: boolean;
  data_status?: string;
}

export interface StockDetail extends MarketTicker {
  related_signals: Signal[];
  related_signals_count: number;
  sentiment_stats: {
    bullish: number;
    bearish: number;
    neutral: number;
    sentiment_score: number;
    sentiment_label: 'Bullish' | 'Bearish' | 'Neutral';
  };
}

export interface KPIs {
  total_received: number;
  unique_processed: number;
  bullish_count: number;
  bearish_count: number;
  neutral_count: number;
  noise_count: number;
  escalated_for_review: number;
  sent_to_gemini: number;
  successful_analyses: number;
  failed_analyses: number;
  cloud_calls_avoided_count: number;
  cloud_calls_avoided_pct: number;
  total_cloud_spend_usd: number;
  avg_decider_latency_ms: number;
  avg_cloud_latency_ms: number;
}

export interface AppHealth {
  status: string;
  system_one: {
    model: string;
    server_url: string;
    status: string;
  };
  system_two: {
    provider: string;
    model: string;
    configured: boolean;
    masked_key: string;
  };
  database: {
    path: string;
    status: string;
  };
  disclaimer: string;
  timestamp: string;
}

export interface LatencyStats {
  mean: number;
  median: number;
  p95: number;
}

export interface BenchmarkSummary {
  dataset_size: number;
  baseline_cloud_calls: number;
  proposed_cloud_calls: number;
  cloud_calls_avoided_pct: number;
  baseline_estimated_spend_usd: number;
  proposed_estimated_spend_usd: number;
  cost_savings_pct: number;
  decider_latency_stats: LatencyStats;
  cloud_latency_stats: LatencyStats;
}

export interface AppConfig {
  min_confidence_threshold: number;
  gemini_model_id: string;
  decider_checkpoint: string;
  decider_server_url: string;
  sqlite_db_path: string;
  masked_api_key: string;
  disclaimer: string;
  tags?: string[];
}

// -----------------------------------------------------------------------------
// Quantitative Forex Intelligence & Price Prediction Types
// -----------------------------------------------------------------------------
export type PredictionTimeframe = '15m' | '1h' | '4h' | '1D' | '1W';

export interface ForexInstrument {
  symbol: string;
  display_name?: string;
  name: string;
  base_currency?: string | null;
  quote_currency: string;
  exchange?: string;
  company_name?: string | null;
  market_cap?: number | null;
  rank?: number | null;
  pip_size: number;
  pip_decimal?: number;
  asset_class: AssetClass | string;
  is_fixed?: boolean;
  is_commodity: boolean;
  is_equity?: boolean;
  trading_calendar?: string;
  price: number | null;
  change_pct_24h?: number | null;
  bid?: number | null;
  ask?: number | null;
  spread?: number | null;
  timestamp?: string | null;
  provider?: string | null;
  data_status?: string;
}

export interface ForexPredictionResult {
  symbol: string;
  timeframe: string;
  timestamp: string;
  current_price: number;
  direction: 'Bullish' | 'Bearish' | 'Sideways';
  direction_probabilities: {
    Bullish: number;
    Bearish: number;
    Sideways: number;
  };
  confidence: number;
  expected_return: number;
  expected_return_pct: number;
  target_price: number;
  quantile_10: number;
  quantile_50: number;
  quantile_90: number;
  target_price_lower: number;
  target_price_upper: number;
  model_name: string;
  is_news_aware: boolean;
  features_count: number;
  metadata?: Record<string, any>;
}

export interface ForexCandleData {
  symbol: string;
  timeframe: string;
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  is_complete: boolean;
  provider: string;
}

export interface PredictionResponse {
  symbol: string;
  timeframe: string;
  timestamp: string;
  current_price: number;
  base_price?: number;
  provider?: string;
  data_freshness?: 'Live' | 'Delayed' | 'Stale' | 'Unavailable' | string;
  data_freshness_detail?: string;
  last_candle_timestamp?: string;
  forecast: ForexPredictionResult;
  market_only_forecast: ForexPredictionResult;
  ablation: {
    return_delta_pct: number;
    confidence_delta: number;
    models_agree: boolean;
    sentiment_bias: string;
  };
  top_features: Record<string, any>;
  candles: ForexCandleData[];
}

export interface AblationScorecard {
  mae: number;
  rmse: number;
  correlation: number;
  directional_accuracy: number;
  precision_macro: number;
  recall_macro: number;
  f1_macro: number;
  brier_score: number;
  picp?: number;
  mpiw?: number;
}

export interface AblationAnalytics {
  status: string;
  symbol: string;
  timeframe: string;
  samples_evaluated: number;
  news_aware?: AblationScorecard;
  market_only?: AblationScorecard;
  comparative_lift?: {
    directional_accuracy_lift_pct: number;
    mae_reduction_pct: number;
    information_coefficient_lift: number;
    brier_score_improvement: number;
    sentiment_alpha_confirmed: boolean;
  };
}

export interface PredictionLedgerRecord {
  id: number;
  symbol: string;
  timeframe: string;
  prediction_timestamp: string;
  horizon_timestamp: string;
  current_price: number;
  predicted_direction: 'Bullish' | 'Bearish' | 'Sideways';
  predicted_return: number;
  predicted_target_price: number;
  quantile_10: number;
  quantile_90: number;
  realized_price: number | null;
  realized_return: number | null;
  realized_direction: string | null;
  is_direction_correct: boolean | null;
  is_within_interval: boolean | null;
  is_settled: boolean;
  is_news_aware: boolean;
}

export interface PredictionPerformanceOverview {
  scorecard: {
    total_predictions_logged: number;
    settled_predictions_count: number;
    pending_predictions_count: number;
    live_directional_accuracy_pct: number;
    live_interval_coverage_pct: number;
    sample_size_status?: 'low_sample_size' | 'accumulating' | 'sufficient' | string;
    sample_size_label?: string;
    evaluation_period?: string;
  };
  recent_predictions: PredictionLedgerRecord[];
}

// -----------------------------------------------------------------------------
// Quant Labs Suite Types (Research, Performance, Validation)
// -----------------------------------------------------------------------------
export interface QuantForecastMetrics {
  mae: number;
  rmse: number;
  correlation: number;
  directional_accuracy: number;
  precision_macro: number;
  recall_macro: number;
  f1_macro: number;
  brier_score: number;
  ece?: number;
  picp: number;
  mpiw: number;
}

export interface QuantStrategyMetricsGross {
  trades_count: number;
  cumulative_return_pct: number;
  sharpe_ratio: number;
  max_drawdown_pct: number;
  strategy_win_rate_pct: number;
}

export interface QuantExplainability {
  schema_version?: number;
  model_name?: string;
  dataset_version?: string | null;
  supported: boolean;
  status_category?: 'supported' | 'unsupported_model' | 'unavailable_data' | 'calculation_error' | string;
  reason?: string;
  method?: string;
  method_label?: string;
  top_features?: Array<{ feature: string; domain: string; importance: number; importance_pct?: number }>;
  domain_breakdown?: Array<{ domain: string; importance: number; importance_pct?: number }>;
  disclaimer?: string;
}

export interface QuantWalkForwardWindow {
  window_id: number;
  window_mode: string;
  train_period: string;
  eval_period: string;
  n_train: number;
  n_eval: number;
  train_tau: number;
  mae: number;
  directional_accuracy: number;
}

export interface QuantExperimentRecord {
  experiment_id?: string | null;
  experiment_type?: string;
  model_key?: string;
  model_name: string;
  model_version: string;
  status: string;
  reason?: string;
  dataset_version: string;
  feature_config: string;
  git_commit?: string | null;
  train_period?: string;
  val_period?: string;
  test_period?: string;
  hyperparameters?: Record<string, any>;
  metrics?: {
    forecast_metrics: QuantForecastMetrics;
    strategy_metrics_gross: QuantStrategyMetricsGross;
    cv?: any;
    holdout?: any;
    delta_vs_tech_only?: {
      mae_reduction_pct: number;
      directional_accuracy_delta_pct: number;
      improves_over_group_a: boolean;
    };
  };
  explainability?: QuantExplainability;
  windows?: QuantWalkForwardWindow[];
  created_at?: string;
  group_key?: string;
  label?: string;
  feature_count?: number;
  cross_currency_available?: boolean | null;
}

export interface QuantComparisonsResponse {
  status: string;
  source?: string;
  symbol: string;
  timeframe: string;
  dataset_version?: string;
  samples_total?: number;
  comparisons: QuantExperimentRecord[];
}

export interface QuantAblationResponse {
  status: string;
  source?: string;
  symbol: string;
  timeframe: string;
  model_key?: string;
  dataset_version?: string;
  cross_currency_peers?: string[];
  experiments: QuantExperimentRecord[];
}

export interface QuantLatencyStageStats {
  count: number;
  p50_ms: number;
  p95_ms: number;
  p99_ms: number;
  mean_ms: number;
  max_ms: number;
}

export interface QuantThroughputWorkload {
  workload_candles: number;
  workload_news: number;
  candles_per_sec: number;
  feature_rows_per_sec: number;
  features_per_sec: number;
  news_records_per_sec: number;
  predictions_per_sec: number;
  stage_durations_ms: Record<string, number>;
}

export interface QuantBenchmarkRecord {
  benchmark_id: string;
  benchmark_name: string;
  category: string;
  workload_size: number;
  environment: {
    os: string;
    python_version: string;
    cpu_processor: string;
    cpu_cores_physical: number;
    cpu_cores_logical: number;
    ram_total_gb: number;
    ram_available_gb: number;
    git_commit?: string | null;
    libraries: Record<string, string>;
    profiling_tools: Record<string, boolean>;
    profiling_tool_details?: Record<
      string,
      {
        installed: boolean;
        available: boolean;
        status: 'ready' | 'limited' | 'blocked' | 'error' | 'not_installed' | string;
        version?: string | null;
        note?: string;
      }
    >;
  };
  latency: {
    workload: Record<string, number>;
    external_api_separated: boolean;
    stages: Record<string, QuantLatencyStageStats>;
  };
  throughput: {
    workloads: QuantThroughputWorkload[];
  };
  resources: {
    cpu_percent: number;
    system_cpu_percent: number;
    rss_before_mb: number;
    rss_after_mb: number;
    memory_growth_mb: number;
    tracemalloc_current_mb: number;
    tracemalloc_peak_mb: number;
    model_load_time_ms: number;
    cached_model_present: boolean;
    inference_time_ms: number;
    top_hotspots: Array<{
      function: string;
      calls: number;
      total_time_ms: number;
      cum_time_ms: number;
    }>;
  };
  before_after?: {
    optimization_name: string;
    identified_bottleneck: string;
    optimization_applied: string;
    workload: Record<string, number>;
    original_benchmark: QuantLatencyStageStats & { peak_memory_kb: number };
    optimized_benchmark: QuantLatencyStageStats & { peak_memory_kb: number };
    improvement_pct: number;
    speedup_factor: number;
    memory_delta_kb: number;
    correctness_verified: boolean;
    max_abs_diff: number;
  } | null;
  git_commit?: string | null;
  created_at: string;
}

export interface QuantPerformanceSummaryResponse {
  status: string;
  environment: QuantBenchmarkRecord['environment'];
  latest_benchmark: QuantBenchmarkRecord;
  benchmark_history: QuantBenchmarkRecord[];
}

export interface QuantValidationSummaryResponse {
  symbol: string;
  timeframe: string;
  overall_status: 'PASS' | 'WARNING' | 'FAIL' | string;
  data_quality: {
    symbol: string;
    timeframe: string;
    status: string;
    candle_count: number;
    providers?: string[];
    checks: Record<string, boolean>;
    metrics: Record<string, number | null>;
    errors: Array<{ code: string; message: string }>;
    warnings: Array<{ code: string; message: string }>;
  };
  leakage: {
    symbol: string;
    timeframe: string;
    status: string;
    checks_passed: number;
    total_checks: number;
    checks: Array<{
      check_name: string;
      passed: boolean;
      details: string;
      max_abs_diff?: number | null;
    }>;
  };
  drift: {
    snapshot_id?: string;
    symbol: string;
    timeframe: string;
    model_version: string;
    drift_status: string;
    auto_retrain_triggered: boolean;
    psi_max: number;
    ks_pvalue_min: number;
    rolling_error_delta: number;
    volatility_regime: { status: string; ratio: number; ref_vol?: number; rec_vol?: number };
    ledger_drift?: Record<string, any>;
    feature_drifts: Array<{
      feature: string;
      psi: number;
      ks_statistic: number;
      ks_pvalue: number;
      ref_mean: number;
      rec_mean: number;
      status: string;
    }>;
    warnings: string[];
  };
  prediction_audit: {
    symbol: string;
    audit_status: string;
    total_audited: number;
    valid_records: number;
    flagged_records: number;
    records: Array<{
      id: number;
      symbol: string;
      timeframe: string;
      prediction_timestamp: string;
      horizon_timestamp: string;
      current_price: number;
      predicted_target_price: number;
      predicted_direction: string;
      realized_price: number | null;
      realized_return: number | null;
      is_direction_correct: boolean | null;
      is_within_interval: boolean | null;
      is_settled: boolean;
      model_version: string;
      audit_status: string;
      flags: string[];
    }>;
  };
  backtest_and_costs: {
    status: string;
    walk_forward?: {
      window_mode: string;
      purge_bars: number;
      embargo_bars: number;
      train_period: string;
      val_period: string;
      test_period: string;
      windows: QuantWalkForwardWindow[];
      cv_metrics: { forecast_metrics: QuantForecastMetrics; strategy_metrics_gross: QuantStrategyMetricsGross };
      holdout_metrics?: any;
    };
    transaction_cost_simulation?: {
      status: string;
      research_only: boolean;
      live_execution_connected: boolean;
      bars_simulated?: number;
      turnover_events?: number;
      cost_config?: {
        spread_pips: number;
        pip_size: number;
        slippage_pips: number;
        commission_bps: number;
        swap_daily_bps: number;
      };
      gross?: {
        cumulative_return_pct: number;
        sharpe_ratio: number;
        max_drawdown_pct: number;
        win_rate_pct: number;
      };
      net?: {
        cumulative_return_pct: number;
        sharpe_ratio: number;
        max_drawdown_pct: number;
        win_rate_pct: number;
      };
      cost_drag_pct?: number;
      cost_breakdown_pct?: Record<string, number>;
    };
  };
}

// Historical News Event Study & Signal Effectiveness Types
export type EventWindow = '5m' | '15m' | '1h' | '1d' | '5d';
export type EventBenchmarkMethodology = 'category_benchmark' | 'market_model_ols' | 'usd_index_adjusted' | 'raw_zero_drift';
export type EventConclusionTier =
  | 'statistically_supported'
  | 'exploratory_unadjusted_only'
  | 'insufficient_sample_size'
  | 'not_significant'
  | 'non_directional_baseline';

export interface EventStudyStatisticalSummary {
  total_matched_events: number;
  independent_events: number;
  valid_observations: number;
  missing_data_count: number;
  excluded_neutral_for_direction: number;
  mean_actual_return: number | null;
  median_actual_return: number | null;
  mean_benchmark_return: number | null;
  mean_abnormal_return: number | null;
  median_abnormal_return: number | null;
  std_abnormal_return: number | null;
  cumulative_abnormal_return: number | null;
  positive_ar_rate: number | null;
  directional_accuracy: number | null;
  raw_directional_accuracy: number | null;
  false_positive_rate: number | null;
  win_count: number;
  loss_count: number;
  win_loss_ratio: number | null;
  signal_consistency: number | null;
  ci_95_lower: number | null;
  ci_95_upper: number | null;
  t_statistic: number | null;
  p_value_ttest: number | null;
  p_value_wilcoxon: number | null;
  overlapping_cluster_count: number;
  effective_sample_size: number;
  cluster_adjusted_t_stat: number | null;
  cluster_adjusted_p_value: number | null;
  holm_adjusted_p_value?: number | null;
  tests_in_family?: number;
  is_significant_holm?: boolean;
  conclusion_tier?: EventConclusionTier;
  significance_status: string;
  is_statistically_significant: boolean;
  warnings: string[];
}

export interface EventStudyBreakdownRow {
  group_key: string;
  group_label: string;
  event_count: number;
  valid_count: number;
  missing_count: number;
  mean_actual_return: number | null;
  mean_benchmark_return: number | null;
  mean_abnormal_return: number | null;
  median_abnormal_return: number | null;
  cumulative_abnormal_return: number | null;
  win_rate: number | null;
  directional_accuracy: number | null;
  false_positive_rate: number | null;
  signal_consistency: number | null;
  p_value_ttest: number | null;
  cluster_adjusted_p_value?: number | null;
  holm_adjusted_p_value?: number | null;
  conclusion_tier?: EventConclusionTier;
  significance_status: string;
}

export interface EventStudyCarPoint {
  event_index: number;
  event_timestamp: string;
  symbol: string;
  sentiment: string;
  actual_return_pct: number;
  benchmark_return_pct: number;
  abnormal_return_pct: number;
  cumulative_abnormal_return_pct: number;
  cumulative_actual_return_pct: number;
  cumulative_benchmark_return_pct: number;
}

export interface EventStudyObservation {
  event_key: string;
  signal_id: number;
  canonical_symbol: string;
  asset_class: string;
  headline: string;
  sentiment: 'Bullish' | 'Bearish' | 'Neutral';
  confidence: number;
  confidence_bucket: string;
  publisher: string;
  event_category?: string | null;
  event_group_id: string;
  is_primary_in_group: boolean;
  published_timestamp: string;
  event_timestamp: string;
  timestamp_source: string;
  event_window: EventWindow;
  candle_timeframe: string;
  entry_timestamp?: string | null;
  exit_timestamp?: string | null;
  entry_price?: number | null;
  exit_price?: number | null;
  session_status: string;
  candle_provider?: string | null;
  retrieved_at?: string | null;
  actual_return?: number | null;
  benchmark_symbol?: string | null;
  benchmark_methodology: EventBenchmarkMethodology;
  benchmark_entry_price?: number | null;
  benchmark_exit_price?: number | null;
  benchmark_return?: number | null;
  abnormal_return?: number | null;
  market_model_alpha?: number | null;
  market_model_beta?: number | null;
  direction_correct?: boolean | null;
  false_positive?: boolean | null;
  data_status: string;
  notes?: string | null;
}

export interface EventStudyOverviewResponse {
  has_run: boolean;
  filtered?: boolean;
  run_id?: string;
  status: string;
  message?: string;
  created_at?: string;
  completed_at?: string | null;
  error_message?: string | null;
  config?: {
    symbols?: string[] | null;
    windows: EventWindow[];
    sentiments: string[];
    min_confidence: number;
    start_date?: string | null;
    end_date?: string | null;
    benchmark_methodology: EventBenchmarkMethodology;
    deduplicate_events: boolean;
    dedup_overlap_hours: number;
    include_inferred_tickers: boolean;
    refresh_market_data: boolean;
  };
  methodology?: {
    return_formula?: string;
    entry_rule?: string;
    benchmark_policy?: Record<string, string>;
    neutral_handling?: string;
    deduplication?: string;
    significance_guard?: string;
  };
  limitations?: string[];
  overall_summary?: EventStudyStatisticalSummary;
  window_summaries?: Record<string, EventStudyStatisticalSummary>;
  car_series?: Record<string, EventStudyCarPoint[]>;
  breakdowns?: {
    by_sentiment?: EventStudyBreakdownRow[];
    by_confidence_bucket?: EventStudyBreakdownRow[];
    by_instrument?: EventStudyBreakdownRow[];
    by_event_category?: EventStudyBreakdownRow[];
    by_window?: EventStudyBreakdownRow[];
    by_period?: EventStudyBreakdownRow[];
  };
  universe_coverage?: {
    active_universe_count: number;
    instruments_with_events: string[];
    instruments_with_valid_returns: string[];
    raw_matched_events: number;
    independent_events: number;
  };
  recent_runs?: Array<{
    run_id: string;
    status: string;
    created_at: string;
    completed_at?: string | null;
  }>;
}

export interface EventStudyEventsResponse {
  run_id: string | null;
  count: number;
  events: EventStudyObservation[];
}

// Market Regime Detection & Conditional Signal Analysis Types
export type MarketRegimeType = 'TRENDING' | 'RANGING' | 'HIGH_VOLATILITY' | 'LOW_VOLATILITY';
export type RegimeTimeframe = '5m' | '15m' | '1h' | '4h' | '1D';

export interface RegimeFeaturesSnapshot {
  timestamp: string;
  bar_close_timestamp: string;
  adx: number | null;
  plus_di: number | null;
  minus_di: number | null;
  atr: number | null;
  atr_norm: number | null;
  realized_vol: number | null;
  ma_slope: number | null;
  ma_slope_norm: number | null;
  efficiency_ratio: number | null;
  vol_percentile: number | null;
  vol_ratio_to_median: number | null;
  has_preceding_gap: boolean;
}

export interface RegimeDistributionItem {
  regime: MarketRegimeType;
  regime_label: string;
  bar_count: number;
  interval_count: number;
  pct_time: number;
  total_duration_minutes: number;
  avg_duration_minutes: number;
}

export interface RegimeIntervalItem {
  symbol: string;
  timeframe: string;
  asset_class: string;
  regime: MarketRegimeType;
  start_timestamp: string;
  end_timestamp: string;
  duration_minutes: number;
  bar_count: number;
  mean_adx: number | null;
  mean_atr_norm: number | null;
  mean_realized_vol: number | null;
  mean_efficiency_ratio: number | null;
  mean_vol_percentile: number | null;
}

export interface RegimeTransitionItem {
  from_regime: MarketRegimeType;
  to_regime: MarketRegimeType;
  transition_count: number;
  transition_probability: number;
}

export interface MarketRegimeTimelineResponse {
  symbol: string;
  display_name: string;
  asset_class: string;
  trading_calendar: string;
  timeframe: string;
  calculated_at: string;
  status: 'completed' | 'insufficient_data' | string;
  filtered?: boolean;
  candle_count: number;
  classified_bar_count: number;
  warmup_bars: number;
  incomplete_skipped: number;
  gap_count: number;
  coverage_start?: string | null;
  coverage_end?: string | null;
  current_regime?: MarketRegimeType | null;
  current_regime_label?: string | null;
  current_bar_timestamp?: string | null;
  current_features?: RegimeFeaturesSnapshot | null;
  distribution: RegimeDistributionItem[];
  intervals: RegimeIntervalItem[];
  total_transitions: number;
  transitions: RegimeTransitionItem[];
  transition_matrix: Record<string, Record<string, number>>;
  data_warnings: string[];
}

export interface MarketRegimeDistributionResponse {
  scope: 'instrument' | 'universe';
  timeframe: string;
  symbol?: string;
  status?: string;
  active_universe_count?: number;
  covered_instruments_count?: number;
  total_classified_bars?: number;
  aggregate_distribution?: Array<{
    regime: MarketRegimeType;
    regime_label: string;
    bar_count: number;
    interval_count: number;
    pct_time: number;
    total_duration_minutes: number;
  }>;
  instruments?: Array<{
    symbol: string;
    display_name: string;
    asset_class: string;
    status: string;
    current_regime?: MarketRegimeType | null;
    candle_count: number;
    classified_bar_count: number;
    total_transitions: number;
    coverage_start?: string | null;
    coverage_end?: string | null;
    pct_by_regime: Record<string, number>;
    data_warnings: string[];
  }>;
  distribution?: RegimeDistributionItem[];
  transition_matrix?: Record<string, Record<string, number>>;
  data_warnings?: string[];
}

export interface ConditionalBreakdownItem {
  slice_key: string;
  slice_label: string;
  regime: string;
  sentiment?: string | null;
  event_count: number;
  independent_events: number;
  valid_observations: number;
  missing_data_count: number;
  overlapping_cluster_count: number;
  effective_sample_size: number;
  mean_actual_return: number | null;
  mean_benchmark_return: number | null;
  mean_abnormal_return: number | null;
  median_abnormal_return: number | null;
  cumulative_abnormal_return: number | null;
  win_rate: number | null;
  directional_accuracy: number | null;
  false_positive_rate: number | null;
  signal_consistency: number | null;
  ci_95_lower: number | null;
  ci_95_upper: number | null;
  p_value_ttest: number | null;
  cluster_adjusted_p_value: number | null;
  holm_adjusted_p_value: number | null;
  tests_in_family: number;
  conclusion_tier: EventConclusionTier;
  significance_status: string;
  is_statistically_significant: boolean;
}

export interface ConditionalEventItem {
  event_key: string;
  signal_id: number;
  canonical_symbol: string;
  asset_class: string;
  headline: string;
  sentiment: 'Bullish' | 'Bearish' | 'Neutral';
  confidence: number;
  confidence_bucket: string;
  publisher: string;
  event_category?: string | null;
  event_group_id: string;
  is_primary_in_group: boolean;
  published_timestamp: string;
  event_timestamp: string;
  timestamp_source: string;
  event_window: EventWindow;
  candle_timeframe: string;
  pre_event_regime: string;
  previous_regime?: string | null;
  regime_transition_recent: boolean;
  regime_timeframe: string;
  regime_bar_timestamp?: string | null;
  regime_bar_close_timestamp?: string | null;
  regime_lag_minutes?: number | null;
  regime_adx?: number | null;
  regime_atr_norm?: number | null;
  regime_realized_vol?: number | null;
  regime_ma_slope_norm?: number | null;
  regime_efficiency_ratio?: number | null;
  regime_vol_percentile?: number | null;
  regime_status: string;
  entry_timestamp?: string | null;
  exit_timestamp?: string | null;
  entry_price?: number | null;
  exit_price?: number | null;
  session_status: string;
  actual_return?: number | null;
  benchmark_symbol?: string | null;
  benchmark_methodology: EventBenchmarkMethodology;
  benchmark_return?: number | null;
  abnormal_return?: number | null;
  direction_correct?: boolean | null;
  false_positive?: boolean | null;
  data_status: string;
  notes?: string | null;
}

export interface ConditionalRegimeOverviewResponse {
  has_run: boolean;
  filtered?: boolean;
  run_id?: string;
  status: string;
  message?: string;
  created_at?: string;
  completed_at?: string | null;
  error_message?: string | null;
  config?: {
    symbols?: string[] | null;
    windows: EventWindow[];
    sentiments: string[];
    regime_timeframe: string;
    min_confidence: number;
    start_date?: string | null;
    end_date?: string | null;
    benchmark_methodology: EventBenchmarkMethodology;
  };
  overall_summary?: EventStudyStatisticalSummary;
  window_summaries?: Record<string, EventStudyStatisticalSummary>;
  regime_summaries?: ConditionalBreakdownItem[];
  conditional_matrix?: ConditionalBreakdownItem[];
  instrument_regime_summaries?: ConditionalBreakdownItem[];
  transition_conditioned_summaries?: ConditionalBreakdownItem[];
  transition_statistics?: {
    reference_window?: string | null;
    total_primary_events?: number;
    regime_assigned_events?: number;
    unassigned_regime_events?: number;
    recent_transition_events?: number;
    stable_regime_events?: number;
    events_by_regime?: Record<string, number>;
    recent_transition_paths?: Record<string, number>;
  };
  regime_coverage_summary?: {
    regime_timeframe?: string;
    instruments?: Record<string, any>;
  };
  universe_coverage?: {
    active_universe_count: number;
    instruments_with_events: string[];
    instruments_with_valid_returns: string[];
    raw_matched_events: number;
    independent_events: number;
  };
  methodology?: Record<string, string>;
  limitations?: string[];
  recent_runs?: Array<{
    run_id: string;
    status: string;
    created_at: string;
    completed_at?: string | null;
    independent_events?: number;
  }>;
}

export interface ConditionalRegimeEventsResponse {
  run_id: string | null;
  count: number;
  events: ConditionalEventItem[];
}

// Regime-Aware Strategy Backtesting Engine Types
export type BacktestStrategyType =
  | 'trend_momentum'
  | 'mean_reversion'
  | 'volatility_breakout'
  | 'regime_adaptive'
  | 'buy_and_hold_baseline';

export type BacktestSizingMode = 'fixed_fractional' | 'volatility_scaled';

export interface BacktestStrategyInfo {
  strategy_type: BacktestStrategyType;
  display_name: string;
  description: string;
  default_parameters: Record<string, any>;
}

export interface BacktestMetrics {
  sample_sufficient: boolean;
  insufficiency_reason?: string | null;
  total_return_pct: number;
  net_profit: number;
  gross_profit: number;
  gross_loss: number;
  total_costs: number;
  cost_drag_pct: number;
  cagr_pct?: number | null;
  sharpe_ratio?: number | null;
  sortino_ratio?: number | null;
  max_drawdown_pct: number;
  max_drawdown_abs: number;
  avg_drawdown_pct: number;
  ulcer_index: number;
  max_drawdown_duration_bars: number;
  win_rate_pct?: number | null;
  profit_factor?: number | null;
  num_trades: number;
  winning_trades: number;
  losing_trades: number;
  avg_win?: number | null;
  avg_loss?: number | null;
  avg_holding_bars?: number | null;
  avg_holding_minutes?: number | null;
  exposure_pct: number;
  turnover_multiple: number;
  daily_win_rate_pct?: number | null;
}

export interface BacktestRegimeSlice {
  regime: string;
  regime_label: string;
  bar_count: number;
  pct_bars: number;
  entry_trades_count: number;
  attributed_net_pnl: number;
  attributed_return_pct: number;
  metrics: BacktestMetrics;
}

export interface BacktestTrade {
  trade_id: number;
  symbol: string;
  direction: 'LONG' | 'SHORT';
  signal_timestamp: string;
  entry_timestamp: string;
  exit_timestamp: string;
  entry_price: number;
  exit_price: number;
  entry_fill_price: number;
  exit_fill_price: number;
  quantity: number;
  notional_value: number;
  entry_regime: string;
  exit_regime: string;
  entry_reason: string;
  exit_reason: string;
  holding_bars: number;
  holding_minutes: number;
  gross_pnl: number;
  spread_cost: number;
  slippage_cost: number;
  commission_cost: number;
  swap_cost: number;
  total_cost: number;
  net_pnl: number;
  return_pct: number;
}

export interface BacktestValidationReport {
  validation_status: 'completed' | 'insufficient_data' | string;
  notes: string[];
  train_period?: string | null;
  test_period?: string | null;
  train_bars: number;
  test_bars: number;
  purge_bars: number;
  train_metrics?: BacktestMetrics | null;
  test_metrics?: BacktestMetrics | null;
  walk_forward_folds: Array<{
    fold_id: number;
    train_start: string;
    train_end: string;
    test_start: string;
    test_end: string;
    train_bars: number;
    test_bars: number;
    selected_parameters: Record<string, any>;
    train_sharpe?: number | null;
    train_return_pct: number;
    oos_return_pct: number;
    oos_sharpe?: number | null;
    oos_max_drawdown_pct: number;
    oos_trades: number;
  }>;
  walk_forward_oos_mean_return_pct?: number | null;
  walk_forward_oos_mean_sharpe?: number | null;
  baseline_name?: string;
  baseline_test_metrics?: BacktestMetrics | null;
  excess_return_vs_baseline_pct?: number | null;
  sensitivity_grid: Array<{
    param_label: string;
    params: Record<string, any>;
    trades: number;
    total_return_pct: number;
    sharpe_ratio?: number | null;
    max_drawdown_pct: number;
  }>;
  multi_instrument_robustness: Array<{
    symbol: string;
    asset_class: string;
    status: string;
    evaluated_bars: number;
    num_trades: number;
    total_return_pct?: number | null;
    sharpe_ratio?: number | null;
    max_drawdown_pct?: number | null;
    note?: string | null;
  }>;
}

export interface BacktestListItem {
  run_id: string;
  name: string;
  strategy_type: BacktestStrategyType;
  strategy_version: string;
  symbol: string;
  timeframe: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'insufficient_data' | string;
  created_at: string;
  completed_at?: string | null;
  error_message?: string | null;
  total_return_pct: number;
  net_profit: number;
  sharpe_ratio?: number | null;
  max_drawdown_pct: number;
  num_trades: number;
  evaluated_bars: number;
  sparkline: number[];
}

export interface BacktestRunDetail {
  run_id: string;
  name: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'insufficient_data' | string;
  created_at: string;
  completed_at?: string | null;
  error_message?: string | null;
  config: {
    name?: string | null;
    strategy_type: BacktestStrategyType;
    strategy_version: string;
    symbol: string;
    timeframe: string;
    start_date?: string | null;
    end_date?: string | null;
    parameters: Record<string, any>;
    execution: Record<string, any>;
    train_ratio: number;
    walk_forward_splits: number;
    run_sensitivity: boolean;
    run_multi_instrument_robustness: boolean;
    include_baseline_comparison: boolean;
  };
  resolved_costs: {
    spread_pips: number;
    pip_size: number;
    slippage_pips: number;
    commission_bps: number;
    swap_daily_bps: number;
  };
  data_coverage: {
    symbol?: string;
    asset_class?: string;
    timeframe?: string;
    total_candles?: number;
    clean_candles?: number;
    evaluated_bars?: number;
    warmup_bars?: number;
    incomplete_skipped?: number;
    gap_count?: number;
    start_timestamp?: string | null;
    end_timestamp?: string | null;
    span_days?: number;
  };
  overall_metrics: BacktestMetrics;
  baseline_metrics?: BacktestMetrics | null;
  regime_performance: BacktestRegimeSlice[];
  equity_curve: Array<{
    timestamp: string;
    equity: number;
    gross_equity: number;
    baseline_equity?: number;
    drawdown_pct: number;
    drawdown_abs: number;
    regime: string;
    position_dir: number;
    close: number;
  }>;
  daily_pnl: Array<{ date: string; net_pnl: number }>;
  drawdown_episodes: Array<{
    start_timestamp: string;
    trough_timestamp: string;
    recovery_timestamp?: string | null;
    recovered: boolean;
    depth_pct: number;
    depth_abs: number;
    duration_bars: number;
  }>;
  trades: BacktestTrade[];
  validation?: BacktestValidationReport | null;
  warnings: string[];
  methodology: Record<string, string>;
  limitations: string[];
}

export type ExplainabilityConclusionTier =
  | 'insufficient_sample_size'
  | 'statistically_supported'
  | 'exploratory_unadjusted_only'
  | 'not_significant';

export type TradeExitCategory =
  | 'stop_loss'
  | 'take_profit'
  | 'trailing_stop'
  | 'strategy_reversal'
  | 'end_of_test'
  | 'time_based_exit'
  | 'risk_circuit_breaker'
  | 'other';

export interface TradePricePathPoint {
  timestamp: string;
  bar_index: number;
  open: number;
  high: number;
  low: number;
  close: number;
  is_entry_bar: boolean;
  is_exit_bar: boolean;
}

export interface TradeAttribution {
  run_id: string;
  trade_id: number;
  symbol: string;
  strategy_type: string;
  timeframe: string;
  direction: 'LONG' | 'SHORT';
  gross_pnl: number;
  spread_cost: number;
  slippage_cost: number;
  commission_cost: number;
  swap_cost: number;
  other_costs: number;
  total_cost: number;
  net_pnl: number;
  return_pct: number;
  gross_return_pct?: number | null;
  cost_pct_of_gross_abs?: number | null;
  cost_pct_of_notional: number;
  flipped_positive_to_negative_by_costs: boolean;
  reconciliation_diff: number;
  reconciled_exactly: boolean;
}

export interface TradeEntryEvidence {
  signal_timestamp: string;
  entry_timestamp: string;
  entry_regime: string;
  entry_reason: string;
  evidence_available: boolean;
  evidence_source: string;
  trend_direction?: 'BULLISH' | 'BEARISH' | 'NEUTRAL' | null;
  entry_aligned_with_trend?: boolean | null;
  ma_alignment?: 'BULLISH_STACK' | 'BEARISH_STACK' | 'MIXED' | null;
  adx?: number | null;
  atr?: number | null;
  atr_norm?: number | null;
  rsi_14?: number | null;
  bb_zscore?: number | null;
  ma_slope_norm?: number | null;
  efficiency_ratio?: number | null;
  volatility_percentile?: number | null;
  ema_fast?: number | null;
  ema_slow?: number | null;
  prior_high?: number | null;
  prior_low?: number | null;
  entry_price: number;
  entry_fill_price: number;
  initial_stop_loss?: number | null;
  initial_take_profit?: number | null;
  trailing_stop_distance?: number | null;
  allocated_capital?: number | null;
  initial_capital?: number | null;
}

export interface TradeMovementMetrics {
  path_available: boolean;
  bars_observed: number;
  expected_bars: number;
  missing_candle_bars: number;
  incomplete_candle_bars: number;
  mfe_price?: number | null;
  mae_price?: number | null;
  mfe_abs?: number | null;
  mae_abs?: number | null;
  mfe_pct?: number | null;
  mae_pct?: number | null;
  mfe_timestamp?: string | null;
  mae_timestamp?: string | null;
  bars_to_mfe?: number | null;
  bars_to_mae?: number | null;
  minutes_to_mfe?: number | null;
  minutes_to_mae?: number | null;
  realized_vs_mfe_ratio?: number | null;
  profit_giveback_pct?: number | null;
  adverse_vs_initial_stop_ratio?: number | null;
  recovered_after_adverse_move: boolean;
  intrabar_sequence_ambiguous: boolean;
  ambiguity_note?: string | null;
}

export interface TradeExitAnalysis {
  exit_timestamp: string;
  exit_regime: string;
  exit_price: number;
  exit_fill_price: number;
  raw_exit_reason: string;
  exit_category: TradeExitCategory;
  trailing_stop_activated: boolean;
  exit_consistent_with_rules?: boolean | null;
  initial_stop_loss?: number | null;
  initial_take_profit?: number | null;
  distance_from_initial_sl_pct?: number | null;
  distance_from_initial_tp_pct?: number | null;
  summary_note: string;
}

export interface TradeExplanation {
  run_id: string;
  trade_id: number;
  symbol: string;
  asset_class: string;
  strategy_type: string;
  strategy_version: string;
  timeframe: string;
  dataset_note: string;
  direction: 'LONG' | 'SHORT';
  outcome: 'WIN' | 'LOSS' | 'BREAKEVEN';
  holding_bars: number;
  holding_minutes: number;
  explainability_status: 'complete' | 'partial' | 'insufficient_data';
  headline_summary: string;
  evidence_tags: string[];
  explanation_bullets: string[];
  valid_strategy_loss_distinction?: string | null;
  attribution: TradeAttribution;
  entry_evidence: TradeEntryEvidence;
  movement: TradeMovementMetrics;
  exit_analysis: TradeExitAnalysis;
  price_path: TradePricePathPoint[];
}

export interface TradeExplorerItem {
  run_id: string;
  trade_id: number;
  symbol: string;
  direction: 'LONG' | 'SHORT';
  outcome: 'WIN' | 'LOSS' | 'BREAKEVEN';
  entry_timestamp: string;
  exit_timestamp: string;
  entry_price: number;
  exit_price: number;
  entry_fill_price: number;
  exit_fill_price: number;
  holding_bars: number;
  holding_minutes: number;
  gross_pnl: number;
  total_cost: number;
  net_pnl: number;
  return_pct: number;
  entry_regime: string;
  exit_regime: string;
  exit_reason: string;
  exit_category: TradeExitCategory;
  mfe_pct?: number | null;
  mae_pct?: number | null;
  explainability_status: 'complete' | 'partial' | 'insufficient_data';
  headline_summary: string;
  evidence_tags: string[];
}

export interface TradeExplorerResponse {
  run_id: string;
  symbol: string;
  strategy_type: string;
  timeframe: string;
  total_trades: number;
  filtered_trades: number;
  page: number;
  page_size: number;
  total_pages: number;
  trades: TradeExplorerItem[];
}

export interface PnLAttributionSummary {
  gross_profit_all_trades: number;
  gross_loss_all_trades: number;
  gross_profit_winning_trades: number;
  gross_loss_losing_trades: number;
  gross_total_pnl: number;
  total_spread_cost: number;
  total_slippage_cost: number;
  total_commission_cost: number;
  total_swap_cost: number;
  total_other_costs: number;
  total_costs: number;
  sum_trade_net_pnl: number;
  reported_net_profit: number;
  reconciliation_residual: number;
  reconciled_exactly: boolean;
  cost_drag_pct_of_capital: number;
  cost_share_of_abs_gross_pct?: number | null;
  gross_positive_net_negative_count: number;
  cumulative_trade_contributions: Array<{
    trade_id: number;
    exit_timestamp: string;
    net_pnl: number;
    gross_pnl: number;
    total_cost: number;
    cumulative_net_pnl: number;
    cumulative_gross_pnl: number;
    cumulative_cost: number;
    outcome: string;
  }>;
}

export interface WinLossComparison {
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  breakeven_trades: number;
  win_rate_pct?: number | null;
  avg_win_pnl?: number | null;
  avg_loss_pnl?: number | null;
  median_win_pnl?: number | null;
  median_loss_pnl?: number | null;
  largest_win_pnl?: number | null;
  largest_loss_pnl?: number | null;
  avg_win_loss_ratio?: number | null;
  expectancy_per_trade?: number | null;
  profit_factor?: number | null;
  max_consecutive_wins: number;
  max_consecutive_losses: number;
  primary_loss_drivers: string[];
  winning_avg_holding_bars?: number | null;
  losing_avg_holding_bars?: number | null;
  winning_avg_atr_norm?: number | null;
  losing_avg_atr_norm?: number | null;
  winning_avg_adx?: number | null;
  losing_avg_adx?: number | null;
  winning_avg_mfe_pct?: number | null;
  losing_avg_mfe_pct?: number | null;
  winning_avg_mae_pct?: number | null;
  losing_avg_mae_pct?: number | null;
  winning_avg_cost?: number | null;
  losing_avg_cost?: number | null;
  winning_dominant_regime?: string | null;
  losing_dominant_regime?: string | null;
  winning_dominant_direction?: string | null;
  losing_dominant_direction?: string | null;
}

export interface SegmentAttributionRow {
  segment_key: string;
  segment_label: string;
  trade_count: number;
  win_count: number;
  loss_count: number;
  breakeven_count: number;
  win_rate_pct?: number | null;
  gross_pnl: number;
  total_cost: number;
  net_pnl: number;
  avg_net_pnl?: number | null;
  median_net_pnl?: number | null;
  profit_factor?: number | null;
  avg_holding_bars?: number | null;
  max_drawdown_abs: number;
  ci_95_lower?: number | null;
  ci_95_upper?: number | null;
  raw_p_value?: number | null;
  holm_adjusted_p_value?: number | null;
  sample_sufficient: boolean;
  conclusion_tier: ExplainabilityConclusionTier;
  note?: string | null;
}

export interface PerformanceDriver {
  rank: number;
  driver_id: string;
  title: string;
  impact_usd: number;
  impact_share_pct?: number | null;
  impact_direction: 'positive' | 'negative' | 'neutral';
  supporting_trade_count: number;
  evidence_strength: ExplainabilityConclusionTier;
  description: string;
}

export interface EntryExitQualitySummary {
  sl_exit_count: number;
  tp_exit_count: number;
  trailing_stop_exit_count: number;
  reversal_exit_count: number;
  eod_exit_count: number;
  circuit_breaker_exit_count: number;
  other_exit_count: number;
  winning_median_mfe_capture_pct?: number | null;
  losing_median_mae_to_sl_ratio?: number | null;
  winning_avg_mfe_pct?: number | null;
  losing_avg_mae_pct?: number | null;
  trend_aligned_win_rate_pct?: number | null;
  counter_trend_win_rate_pct?: number | null;
  profit_giveback_trades_count: number;
  quality_observations: string[];
}

export interface StrategyWeakness {
  diagnostic_id: string;
  name: string;
  severity: 'high' | 'medium' | 'low' | 'info';
  supporting_trade_count: number;
  total_trade_count: number;
  measured_result: string;
  comparison_baseline: string;
  explanation: string;
  evidence_quality: string;
  sample_sufficient: boolean;
  holm_adjusted_p_value?: number | null;
  conclusion_tier: ExplainabilityConclusionTier;
}

export interface ImprovementHypothesis {
  hypothesis_id: string;
  weakness_id: string;
  identified_problem: string;
  supporting_evidence: string;
  proposed_experiment: string;
  metric_to_monitor: string;
  potential_trade_off: string;
  sample_size: number;
  research_disclaimer: string;
}

export interface StrategyDiagnosis {
  run_id: string;
  symbol: string;
  asset_class: string;
  strategy_type: string;
  strategy_version: string;
  timeframe: string;
  generated_at: string;
  data_coverage: Record<string, any>;
  health_status: 'Profitable' | 'Unprofitable' | 'Breakeven' | 'Insufficient Evidence';
  headline: string;
  pnl_attribution: PnLAttributionSummary;
  win_loss_comparison: WinLossComparison;
  main_drivers: PerformanceDriver[];
  regime_performance: SegmentAttributionRow[];
  directional_performance: SegmentAttributionRow[];
  exit_reason_performance: SegmentAttributionRow[];
  holding_bucket_performance: SegmentAttributionRow[];
  time_session_performance: SegmentAttributionRow[];
  hour_performance: SegmentAttributionRow[];
  weekday_performance: SegmentAttributionRow[];
  month_performance: SegmentAttributionRow[];
  entry_exit_quality: EntryExitQualitySummary;
  weaknesses: StrategyWeakness[];
  improvement_hypotheses: ImprovementHypothesis[];
  statistical_notes: string[];
  limitations: string[];
}

export interface BacktestAttributionResponse {
  run_id: string;
  symbol: string;
  strategy_type: string;
  strategy_version: string;
  timeframe: string;
  generated_at: string;
  health_status: string;
  headline: string;
  pnl_attribution: PnLAttributionSummary;
  main_drivers: PerformanceDriver[];
  win_loss_comparison: WinLossComparison;
  entry_exit_quality: EntryExitQualitySummary;
  statistical_notes: string[];
}

export type PortfolioOptimizationMethod =
  | 'equal_weight'
  | 'min_variance'
  | 'max_sharpe'
  | 'risk_parity'
  | 'custom';

export type PortfolioRebalanceFrequency = 'none' | 'daily' | 'weekly' | 'monthly' | 'every_n_bars';

export interface PortfolioConfigRequest {
  portfolio_id?: string | null;
  name?: string | null;
  symbols: string[];
  timeframe: string;
  weights?: Record<string, number> | null;
  optimization_method: PortfolioOptimizationMethod;
  initial_capital: number;
  rebalance_frequency: PortfolioRebalanceFrequency;
  transaction_cost_bps: number;
  constraints: {
    min_weight: number;
    max_weight: number;
    risk_free_rate_annual: number;
    covariance_shrinkage: boolean;
    rebalance_every_n_bars?: number | null;
  };
  benchmark_symbol?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  train_ratio: number;
  walk_forward_splits: number;
  rolling_corr_window: number;
  stress_shock: {
    shock_name: string;
    return_shocks: Record<string, number>;
    uniform_shock_pct: number;
    volatility_multiplier: number;
    correlation_shift: number;
  };
  refresh_market_data?: boolean;
  save_config?: boolean;
}

export interface SavedPortfolioConfig {
  portfolio_id: string;
  name: string;
  symbols: string[];
  timeframe: string;
  optimization_method: PortfolioOptimizationMethod;
  weights: Record<string, number>;
  config: PortfolioConfigRequest;
  created_at: string;
  updated_at: string;
}

export interface PortfolioRiskMetrics {
  sample_sufficient: boolean;
  insufficiency_reason?: string | null;
  observations: number;
  span_days: number;
  annualization_factor: number;
  total_return_pct: number;
  cagr_pct?: number | null;
  annualized_volatility_pct?: number | null;
  sharpe_ratio?: number | null;
  sortino_ratio?: number | null;
  max_drawdown_pct: number;
  max_drawdown_abs: number;
  ulcer_index?: number;
  calmar_ratio?: number | null;
  var_95_pct?: number | null;
  cvar_95_pct?: number | null;
  var_99_pct?: number | null;
  cvar_99_pct?: number | null;
  portfolio_beta?: number | null;
  benchmark_symbol?: string | null;
  benchmark_note: string;
  avg_turnover_per_rebalance_pct: number;
  cumulative_turnover_multiple: number;
  total_transaction_costs: number;
  cost_drag_pct: number;
  final_equity: number;
}

export interface PortfolioConcentration {
  effective_n_weights: number;
  effective_n_risk?: number | null;
  herfindahl_index: number;
  max_weight_pct: number;
  top_3_weight_pct: number;
  diversification_ratio?: number | null;
}

export interface PortfolioRunListItem {
  run_id: string;
  portfolio_id?: string | null;
  name: string;
  status: string;
  symbols: string[];
  timeframe: string;
  optimization_method: PortfolioOptimizationMethod;
  created_at: string;
  completed_at?: string | null;
  total_return_pct?: number | null;
  sharpe_ratio?: number | null;
  max_drawdown_pct?: number | null;
  error_message?: string | null;
}

export interface PortfolioAnalysisReport {
  run_id: string;
  portfolio_id?: string | null;
  name: string;
  status: 'completed' | 'insufficient_data' | 'failed' | string;
  created_at: string;
  completed_at?: string | null;
  error_message?: string | null;
  config: PortfolioConfigRequest;
  data_coverage: {
    alignment_method: string;
    common_observations: number;
    timeframe: string;
    span_days: number;
    annualization_factor: number;
    per_instrument: Array<{
      symbol: string;
      asset_class: string;
      raw_bars: number;
      aligned_bars: number;
      missing_pct: number;
      start_timestamp?: string | null;
      end_timestamp?: string | null;
      status: string;
    }>;
    warnings: string[];
    survivorship_disclosure: string;
  };
  resolved_weights: Record<string, number>;
  risk_metrics?: PortfolioRiskMetrics | null;
  equal_weight_metrics?: PortfolioRiskMetrics | null;
  equity_curve: Array<{
    timestamp: string;
    portfolio_equity: number;
    equal_weight_equity: number;
    drawdown_pct: number;
    is_oos: boolean;
  }>;
  risk_contributions: Array<{
    symbol: string;
    asset_class: string;
    weight_pct: number;
    standalone_vol_pct?: number | null;
    marginal_risk_contribution?: number | null;
    risk_contribution_pct?: number | null;
    standalone_return_pct?: number | null;
  }>;
  concentration?: PortfolioConcentration | null;
  correlation?: {
    symbols: string[];
    matrix: Array<Array<number | null>>;
    avg_pairwise_correlation?: number | null;
    min_pair?: { pair: string; a: string; b: string; corr: number } | null;
    max_pair?: { pair: string; a: string; b: string; corr: number } | null;
    rolling_window: number;
    rolling_series: Array<{
      pair_label: string;
      symbol_a: string;
      symbol_b: string;
      points: Array<{ timestamp: string; correlation: number }>;
    }>;
    warnings: string[];
  } | null;
  optimization_comparison: Array<{
    method: PortfolioOptimizationMethod;
    label: string;
    weights: Record<string, number>;
    train_expected_return_pct?: number | null;
    train_volatility_pct?: number | null;
    train_sharpe?: number | null;
    oos_metrics?: PortfolioRiskMetrics | null;
    concentration: PortfolioConcentration;
    solver_converged: boolean;
    note: string;
  }>;
  regime_performance: Array<{
    regime: string;
    label: string;
    bar_count: number;
    pct_of_time: number;
    mean_return_pct?: number | null;
    cumulative_return_pct?: number | null;
    annualized_volatility_pct?: number | null;
    sharpe_ratio?: number | null;
    sortino_ratio?: number | null;
    max_drawdown_pct?: number | null;
    var_95_pct?: number | null;
    sample_sufficient: boolean;
    insufficiency_reason?: string | null;
    regime_source_symbol: string;
  }>;
  stress_tests: Array<{
    scenario_id: string;
    scenario_name: string;
    scenario_type: string;
    is_historical: boolean;
    description: string;
    window_period?: string | null;
    portfolio_impact_pct: number;
    portfolio_impact_abs: number;
    stressed_volatility_pct?: number | null;
    stressed_var_95_pct?: number | null;
    worst_instrument?: string | null;
    instrument_impacts: Record<string, number>;
  }>;
  validation?: {
    train_bars: number;
    test_bars: number;
    train_period: string;
    test_period: string;
    oos_selected_metrics: PortfolioRiskMetrics;
    oos_equal_weight_metrics: PortfolioRiskMetrics;
    walk_forward_splits: Array<{
      fold_id: number;
      train_period: string;
      test_period: string;
      train_bars: number;
      test_bars: number;
      trained_weights: Record<string, number>;
      oos_total_return_pct: number;
      oos_sharpe_ratio?: number | null;
      oos_max_drawdown_pct: number;
      equal_weight_oos_return_pct: number;
      equal_weight_oos_sharpe?: number | null;
    }>;
    cost_sensitivity: Array<{
      cost_bps: number;
      total_return_pct: number;
      sharpe_ratio?: number | null;
      cost_drag_pct: number;
    }>;
    weight_sensitivity: Array<{
      perturbation_label: string;
      weight_l1_delta: number;
      total_return_pct: number;
      sharpe_ratio?: number | null;
      max_drawdown_pct: number;
    }>;
    rebalance_comparison: Array<{
      rebalance_frequency: PortfolioRebalanceFrequency;
      total_return_pct: number;
      sharpe_ratio?: number | null;
      max_drawdown_pct: number;
      cumulative_turnover_multiple: number;
      total_transaction_costs: number;
    }>;
    warnings: string[];
  } | null;
  methodology: Record<string, string>;
  limitations: string[];
  warnings: string[];
}
