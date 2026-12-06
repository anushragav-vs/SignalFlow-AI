import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';
import { QuantLabsPage } from '../features/quant-labs/QuantLabsPage';
import { Sidebar } from '../components/layout/Sidebar';
import { api } from '../lib/api-client';
import type {
  ConditionalRegimeEventsResponse,
  ConditionalRegimeOverviewResponse,
  EventStudyEventsResponse,
  EventStudyOverviewResponse,
  MarketRegimeDistributionResponse,
  MarketRegimeTimelineResponse,
  QuantAblationResponse,
  QuantComparisonsResponse,
  QuantPerformanceSummaryResponse,
  QuantValidationSummaryResponse,
} from '../types';

const mockComparisons: QuantComparisonsResponse = {
  status: 'completed',
  symbol: 'EUR/USD',
  timeframe: '15m',
  dataset_version: 'ds_abc123456789',
  comparisons: [
    {
      experiment_id: 'exp_1',
      model_key: 'lightgbm',
      model_name: 'LightGBM',
      model_version: 'v1-lgbm-research',
      status: 'completed',
      dataset_version: 'ds_abc123456789',
      feature_config: 'full_40_features',
      git_commit: '277a996',
      train_period: '2026-11-20T00:00:00Z .. 2026-11-21T00:00:00Z',
      val_period: '2026-11-21T00:15:00Z .. 2026-11-22T00:00:00Z',
      test_period: '2026-11-22T00:15:00Z .. 2026-11-22T12:00:00Z',
      metrics: {
        forecast_metrics: {
          mae: 0.00025,
          rmse: 0.00034,
          correlation: 0.21,
          directional_accuracy: 61.5,
          precision_macro: 0.6,
          recall_macro: 0.61,
          f1_macro: 0.605,
          brier_score: 0.38,
          ece: 0.04,
          picp: 82.0,
          mpiw: 0.0021,
        },
        strategy_metrics_gross: {
          trades_count: 14,
          cumulative_return_pct: 0.42,
          sharpe_ratio: 1.45,
          max_drawdown_pct: 0.18,
          strategy_win_rate_pct: 64.3,
        },
      },
      explainability: {
        supported: true,
        method: 'native_feature_importance',
        domain_breakdown: [
          { domain: 'EMA', importance: 0.35 },
          { domain: 'RSI', importance: 0.25 },
          { domain: 'News Sentiment', importance: 0.2 },
        ],
        disclaimer: 'Model attribution only, not causal proof.',
      },
      windows: [
        {
          window_id: 1,
          window_mode: 'expanding',
          train_period: '2026-11-20T00:00:00Z .. 2026-11-21T00:00:00Z',
          eval_period: '2026-11-21T00:15:00Z .. 2026-11-22T00:00:00Z',
          n_train: 30,
          n_eval: 10,
          train_tau: 0.00025,
          mae: 0.00025,
          directional_accuracy: 60.0,
        },
      ],
    },
    {
      model_key: 'lstm',
      model_name: 'LSTM',
      model_version: 'v1-lstm-research',
      status: 'skipped',
      reason: 'LSTM requires >= 60 training bars (got 30).',
      dataset_version: 'ds_abc123456789',
      feature_config: 'full_40_features',
    },
  ],
};

const mockAblation: QuantAblationResponse = {
  status: 'completed',
  symbol: 'EUR/USD',
  timeframe: '15m',
  dataset_version: 'ds_abc123456789',
  cross_currency_peers: ['GBP/USD'],
  experiments: [
    {
      group_key: 'A_tech_only',
      label: 'A: Technical Indicators Only',
      feature_count: 15,
      model_name: 'LightGBM',
      model_version: 'v1-ablation',
      status: 'completed',
      dataset_version: 'ds_abc123456789',
      feature_config: 'A_tech_only',
      metrics: {
        forecast_metrics: {
          mae: 0.0003,
          rmse: 0.0004,
          correlation: 0.1,
          directional_accuracy: 54.0,
          precision_macro: 0.52,
          recall_macro: 0.53,
          f1_macro: 0.52,
          brier_score: 0.44,
          picp: 80.0,
          mpiw: 0.0024,
        },
        strategy_metrics_gross: {
          trades_count: 10,
          cumulative_return_pct: 0.12,
          sharpe_ratio: 0.65,
          max_drawdown_pct: 0.25,
          strategy_win_rate_pct: 55.0,
        },
        delta_vs_tech_only: {
          mae_reduction_pct: 0,
          directional_accuracy_delta_pct: 0,
          improves_over_group_a: false,
        },
      },
    },
  ],
};

const mockPerf: QuantPerformanceSummaryResponse = {
  status: 'available',
  environment: {
    os: 'Windows-11',
    python_version: '3.14.7',
    cpu_processor: 'x86_64',
    cpu_cores_physical: 8,
    cpu_cores_logical: 16,
    ram_total_gb: 16.0,
    ram_available_gb: 9.5,
    git_commit: '277a996',
    libraries: { numpy: '2.5.4', lightgbm: '4.7.0' },
    profiling_tools: { cProfile: true, tracemalloc: true, psutil: true, pytest_benchmark: false, py_spy: false },
  },
  latest_benchmark: {
    benchmark_id: 'bench_1',
    benchmark_name: 'SignalFlow Quant Engine Full Performance Audit',
    category: 'full_suite',
    workload_size: 120,
    environment: {
      os: 'Windows-11',
      python_version: '3.14.7',
      cpu_processor: 'x86_64',
      cpu_cores_physical: 8,
      cpu_cores_logical: 16,
      ram_total_gb: 16.0,
      ram_available_gb: 9.5,
      git_commit: '277a996',
      libraries: { numpy: '2.5.4' },
      profiling_tools: { cProfile: true, tracemalloc: true, psutil: true },
    },
    latency: {
      workload: { candle_count: 120 },
      external_api_separated: true,
      stages: {
        feature_engineering: { count: 10, p50_ms: 8.1, p95_ms: 9.5, p99_ms: 9.9, mean_ms: 8.3, max_ms: 10.1 },
        model_inference: { count: 10, p50_ms: 0.9, p95_ms: 1.2, p99_ms: 1.3, mean_ms: 0.95, max_ms: 1.4 },
      },
    },
    throughput: {
      workloads: [
        {
          workload_candles: 120,
          workload_news: 50,
          candles_per_sec: 18500,
          feature_rows_per_sec: 12400,
          features_per_sec: 496000,
          news_records_per_sec: 9500,
          predictions_per_sec: 1120,
          stage_durations_ms: { candles_ms: 6.4 },
        },
      ],
    },
    resources: {
      cpu_percent: 12.5,
      system_cpu_percent: 18.2,
      rss_before_mb: 210.0,
      rss_after_mb: 212.4,
      memory_growth_mb: 2.4,
      tracemalloc_current_mb: 1.2,
      tracemalloc_peak_mb: 4.5,
      model_load_time_ms: 5.2,
      cached_model_present: true,
      inference_time_ms: 0.92,
      top_hotspots: [{ function: 'news_features.py:130(compute_news_features_for_series)', calls: 1, total_time_ms: 2.1, cum_time_ms: 4.8 }],
    },
    before_after: {
      optimization_name: 'Incremental Exponential Decay & Two-Pointer Sliding News Window',
      identified_bottleneck: 'Repeated O(N*M) Python scan',
      optimization_applied: 'O(N+M) incremental decay recurrence',
      workload: { candle_count: 500, news_count: 250 },
      original_benchmark: { count: 5, p50_ms: 51.5, p95_ms: 58.6, p99_ms: 59.8, mean_ms: 52.9, max_ms: 60.2, peak_memory_kb: 315.8 },
      optimized_benchmark: { count: 5, p50_ms: 7.5, p95_ms: 8.1, p99_ms: 8.2, mean_ms: 7.3, max_ms: 8.2, peak_memory_kb: 365.8 },
      improvement_pct: 86.17,
      speedup_factor: 7.23,
      memory_delta_kb: 50.0,
      correctness_verified: true,
      max_abs_diff: 5.55e-16,
    },
    created_at: '2026-12-05T08:00:00Z',
  },
  benchmark_history: [],
};

const mockValidation: QuantValidationSummaryResponse = {
  symbol: 'EUR/USD',
  timeframe: '15m',
  overall_status: 'PASS',
  data_quality: {
    symbol: 'EUR/USD',
    timeframe: '15m',
    status: 'PASS',
    candle_count: 80,
    providers: ['twelvedata'],
    checks: { ohlc_valid: true, no_duplicates: true, chronological_order: true, authentic_provider: true },
    metrics: { ohlc_violations: 0 },
    errors: [],
    warnings: [],
  },
  leakage: {
    symbol: 'EUR/USD',
    timeframe: '15m',
    status: 'PASS',
    checks_passed: 4,
    total_checks: 4,
    checks: [
      { check_name: 'causal_feature_invariance', passed: true, details: 'Zero leakage confirmed (max diff 0.00e+00).' },
    ],
  },
  drift: {
    symbol: 'EUR/USD',
    timeframe: '15m',
    model_version: 'v1-prod',
    drift_status: 'STABLE',
    auto_retrain_triggered: false,
    psi_max: 0.09,
    ks_pvalue_min: 0.51,
    rolling_error_delta: 0.0,
    volatility_regime: { status: 'NORMAL', ratio: 1.02 },
    feature_drifts: [
      { feature: 'return_1', psi: 0.09, ks_statistic: 0.15, ks_pvalue: 0.51, ref_mean: 0.0, rec_mean: 0.0001, status: 'STABLE' },
    ],
    warnings: [],
  },
  prediction_audit: {
    symbol: 'EUR/USD',
    audit_status: 'PASS',
    total_audited: 1,
    valid_records: 1,
    flagged_records: 0,
    records: [
      {
        id: 1,
        symbol: 'EUR/USD',
        timeframe: '15m',
        prediction_timestamp: '2026-11-22T22:15:00Z',
        horizon_timestamp: '2026-11-22T22:30:00Z',
        current_price: 1.09682,
        predicted_target_price: 1.0975,
        predicted_direction: 'Bullish',
        realized_price: 1.0972,
        realized_return: 0.00035,
        is_direction_correct: true,
        is_within_interval: true,
        is_settled: true,
        model_version: 'v1-prod',
        audit_status: 'VALID',
        flags: [],
      },
    ],
  },
  backtest_and_costs: {
    status: 'completed',
    transaction_cost_simulation: {
      status: 'completed',
      research_only: true,
      live_execution_connected: false,
      bars_simulated: 16,
      turnover_events: 4,
      cost_config: { spread_pips: 1.0, pip_size: 0.0001, slippage_pips: 0.2, commission_bps: 0.5, swap_daily_bps: 0.4 },
      gross: { cumulative_return_pct: 0.45, sharpe_ratio: 1.6, max_drawdown_pct: 0.12, win_rate_pct: 62.5 },
      net: { cumulative_return_pct: 0.38, sharpe_ratio: 1.35, max_drawdown_pct: 0.15, win_rate_pct: 60.0 },
      cost_drag_pct: 0.07,
      cost_breakdown_pct: { spread_pct: 0.04, slippage_pct: 0.01, commission_pct: 0.02, swap_financing_pct: 0.0 },
    },
  },
};

describe('SignalFlow AI - Quant Labs Frontend Suite', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders QUANT LABS navigation entry in Sidebar cleanly', () => {
    const onSelectTab = vi.fn();
    render(
      <Sidebar
        activeTab="quant-labs"
        onSelectTab={onSelectTab}
        pendingReviewCount={0}
        collapsed={false}
        onToggleCollapse={vi.fn()}
      />
    );
    const btn = screen.getByText('QUANT LABS');
    expect(btn).toBeInTheDocument();
    fireEvent.click(btn);
    expect(onSelectTab).toHaveBeenCalledWith('quant-labs');
  });

  it('mounts QuantLabsPage and navigates Research, Performance, and Validation Labs', async () => {
    vi.spyOn(api, 'getQuantResearchComparisons').mockResolvedValue(mockComparisons);
    vi.spyOn(api, 'getQuantResearchAblation').mockResolvedValue(mockAblation);
    vi.spyOn(api, 'getQuantResearchExperiments').mockResolvedValue({ count: 1, mlflow_available: false, experiments: [] });
    vi.spyOn(api, 'getQuantPerformanceSummary').mockResolvedValue(mockPerf);
    vi.spyOn(api, 'getQuantValidationSummary').mockResolvedValue(mockValidation);
    const costSpy = vi.spyOn(api, 'getQuantValidationBacktests').mockResolvedValue(mockValidation.backtest_and_costs);

    render(<QuantLabsPage />);

    // 1. Verify Research Lab default view
    await waitFor(() => {
      expect(screen.getByText(/Model Comparison Engine/i)).toBeInTheDocument();
      expect(screen.getAllByText('LightGBM').length).toBeGreaterThan(0);
      expect(screen.getByText('ds_abc123456789')).toBeInTheDocument();
      expect(screen.getByText('A: Technical Indicators Only')).toBeInTheDocument();
      expect(screen.getByText(/LSTM requires >= 60 training bars/i)).toBeInTheDocument();
    });

    // 2. Switch to Performance Lab
    fireEvent.click(screen.getByText('Performance Lab'));
    await waitFor(() => {
      expect(screen.getByText(/Monotonic Latency, Throughput & Resource Profiling/i)).toBeInTheDocument();
      expect(screen.getAllByText(/7\.23\s*x/i).length).toBeGreaterThan(0);
      expect(screen.getByText(/Incremental Exponential Decay/i)).toBeInTheDocument();
    });

    // 3. Switch to Validation Lab and trigger transaction cost simulation
    fireEvent.click(screen.getByText('Validation Lab'));
    await waitFor(() => {
      expect(screen.getByText('Market Data Quality Validation')).toBeInTheDocument();
      expect(screen.getByText('Look-Ahead Bias & Leakage Audit')).toBeInTheDocument();
      expect(screen.getByText(/Statistical Model & Regime Drift Monitoring/i)).toBeInTheDocument();
      expect(screen.getByText(/Non-Destructive Prediction Ledger Audit/i)).toBeInTheDocument();
      expect(screen.getByText(/Total Friction Drag: 0\.0700%/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Simulate Costs'));
    await waitFor(() => {
      expect(costSpy).toHaveBeenCalled();
    });
  });

  it('navigates Historical Event Study tab and filters/runs study with backend data', async () => {
    const mockEventOverview: EventStudyOverviewResponse = {
      has_run: true,
      run_id: 'es_test001',
      status: 'completed',
      created_at: '2026-12-06T10:00:00Z',
      completed_at: '2026-12-06T10:00:01Z',
      overall_summary: {
        total_matched_events: 4,
        independent_events: 3,
        valid_observations: 3,
        missing_data_count: 0,
        excluded_neutral_for_direction: 1,
        mean_actual_return: 0.0042,
        median_actual_return: 0.004,
        mean_benchmark_return: 0.0007,
        mean_abnormal_return: 0.0035,
        median_abnormal_return: 0.0032,
        std_abnormal_return: 0.001,
        cumulative_abnormal_return: 0.0105,
        positive_ar_rate: 1.0,
        directional_accuracy: 1.0,
        raw_directional_accuracy: 1.0,
        false_positive_rate: 0.0,
        win_count: 2,
        loss_count: 0,
        win_loss_ratio: 2.0,
        signal_consistency: 2.5,
        ci_95_lower: 0.001,
        ci_95_upper: 0.006,
        t_statistic: 4.1,
        p_value_ttest: 0.054,
        p_value_wilcoxon: null,
        overlapping_cluster_count: 3,
        effective_sample_size: 3,
        cluster_adjusted_t_stat: 4.1,
        cluster_adjusted_p_value: 0.054,
        significance_status: 'insufficient_sample_size',
        is_statistically_significant: false,
        warnings: ['Sample size too small (n=3 < 10): statistical significance cannot be claimed.'],
      },
      window_summaries: {
        '1h': {
          total_matched_events: 4,
          independent_events: 3,
          valid_observations: 3,
          missing_data_count: 0,
          excluded_neutral_for_direction: 1,
          mean_actual_return: 0.0042,
          median_actual_return: 0.004,
          mean_benchmark_return: 0.0007,
          mean_abnormal_return: 0.0035,
          median_abnormal_return: 0.0032,
          std_abnormal_return: 0.001,
          cumulative_abnormal_return: 0.0105,
          positive_ar_rate: 1.0,
          directional_accuracy: 1.0,
          raw_directional_accuracy: 1.0,
          false_positive_rate: 0.0,
          win_count: 2,
          loss_count: 0,
          win_loss_ratio: 2.0,
          signal_consistency: 2.5,
          ci_95_lower: 0.001,
          ci_95_upper: 0.006,
          t_statistic: 4.1,
          p_value_ttest: 0.054,
          p_value_wilcoxon: null,
          overlapping_cluster_count: 3,
          effective_sample_size: 3,
          cluster_adjusted_t_stat: 4.1,
          cluster_adjusted_p_value: 0.054,
          significance_status: 'insufficient_sample_size',
          is_statistically_significant: false,
          warnings: ['Sample size too small (n=3 < 10): statistical significance cannot be claimed.'],
        },
      },
      car_series: {
        '1h': [
          {
            event_index: 1,
            event_timestamp: '2026-11-18T15:00:00Z',
            symbol: 'EURUSD',
            sentiment: 'Bullish',
            actual_return_pct: 0.42,
            benchmark_return_pct: 0.07,
            abnormal_return_pct: 0.35,
            cumulative_abnormal_return_pct: 0.35,
            cumulative_actual_return_pct: 0.42,
            cumulative_benchmark_return_pct: 0.07,
          },
        ],
      },
      breakdowns: {
        by_sentiment: [
          {
            group_key: 'Bullish',
            group_label: 'Bullish',
            event_count: 2,
            valid_count: 2,
            missing_count: 0,
            mean_actual_return: 0.0045,
            mean_benchmark_return: 0.0005,
            mean_abnormal_return: 0.004,
            median_abnormal_return: 0.004,
            cumulative_abnormal_return: 0.008,
            win_rate: 1.0,
            directional_accuracy: 1.0,
            false_positive_rate: 0.0,
            signal_consistency: 3.0,
            p_value_ttest: 0.08,
            significance_status: 'insufficient_sample_size',
          },
        ],
        by_confidence_bucket: [
          {
            group_key: '0.80-0.90',
            group_label: '0.80-0.90',
            event_count: 2,
            valid_count: 2,
            missing_count: 0,
            mean_actual_return: 0.0045,
            mean_benchmark_return: 0.0005,
            mean_abnormal_return: 0.004,
            median_abnormal_return: 0.004,
            cumulative_abnormal_return: 0.008,
            win_rate: 1.0,
            directional_accuracy: 1.0,
            false_positive_rate: 0.0,
            signal_consistency: 3.0,
            p_value_ttest: 0.08,
            significance_status: 'insufficient_sample_size',
          },
        ],
      },
    };

    const mockEventRows: EventStudyEventsResponse = {
      run_id: 'es_test001',
      count: 1,
      events: [
        {
          event_key: '101:EURUSD:1h:category_benchmark',
          signal_id: 101,
          canonical_symbol: 'EURUSD',
          asset_class: 'FOREX',
          headline: 'ECB policy tone strengthens Euro cross',
          sentiment: 'Bullish',
          confidence: 0.87,
          confidence_bucket: '0.80-0.90',
          publisher: 'Reuters',
          event_group_id: 'EURUSD:grp1',
          is_primary_in_group: true,
          published_timestamp: '2026-11-18T14:30:00Z',
          event_timestamp: '2026-11-18T14:30:00Z',
          timestamp_source: 'published_rfc2822',
          event_window: '1h',
          candle_timeframe: '1h',
          entry_timestamp: '2026-11-18T15:00:00Z',
          exit_timestamp: '2026-11-18T16:00:00Z',
          entry_price: 1.085,
          exit_price: 1.0895,
          session_status: 'in_session',
          actual_return: 0.0042,
          benchmark_symbol: 'DX-Y.NYB_INV',
          benchmark_methodology: 'category_benchmark',
          benchmark_return: 0.0007,
          abnormal_return: 0.0035,
          direction_correct: true,
          false_positive: false,
          data_status: 'valid',
        },
      ],
    };

    vi.spyOn(api, 'getQuantResearchComparisons').mockResolvedValue(mockComparisons);
    vi.spyOn(api, 'getQuantResearchAblation').mockResolvedValue(mockAblation);
    vi.spyOn(api, 'getQuantResearchExperiments').mockResolvedValue({ count: 0, mlflow_available: false, experiments: [] });
    vi.spyOn(api, 'getQuantPerformanceSummary').mockResolvedValue(mockPerf);
    vi.spyOn(api, 'getQuantValidationSummary').mockResolvedValue(mockValidation);
    const esOvSpy = vi.spyOn(api, 'getEventStudyOverview').mockResolvedValue(mockEventOverview);
    vi.spyOn(api, 'getEventStudyEvents').mockResolvedValue(mockEventRows);
    const runEsSpy = vi.spyOn(api, 'runEventStudy').mockResolvedValue({ run_id: 'es_test001', status: 'completed' });

    render(<QuantLabsPage />);

    fireEvent.click(screen.getByText('Historical Event Study'));
    await waitFor(() => {
      expect(screen.getByText(/Historical News Event Study & Signal Effectiveness Engine/i)).toBeInTheDocument();
      expect(screen.getByText(/Sample size too small/i)).toBeInTheDocument();
      expect(screen.getByText(/ECB policy tone strengthens Euro cross/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Event Study Sentiment Filter'), { target: { value: 'Bullish' } });
    await waitFor(() => {
      expect(esOvSpy).toHaveBeenCalledWith(expect.objectContaining({ sentiment: 'Bullish' }));
    });

    fireEvent.click(screen.getByText('Run Event Study'));
    await waitFor(() => {
      expect(runEsSpy).toHaveBeenCalled();
    });
  });

  it('navigates Market Regime Analysis tab, renders timeline/matrix/events, and runs conditional study', async () => {
    const mockTimeline: MarketRegimeTimelineResponse = {
      symbol: 'EURUSD',
      display_name: 'Euro / US Dollar',
      asset_class: 'FOREX',
      trading_calendar: '24x5',
      timeframe: '1h',
      calculated_at: '2026-12-06T12:00:00Z',
      status: 'completed',
      candle_count: 180,
      classified_bar_count: 145,
      warmup_bars: 35,
      incomplete_skipped: 2,
      gap_count: 1,
      coverage_start: '2026-11-10T00:00:00Z',
      coverage_end: '2026-12-06T12:00:00Z',
      current_regime: 'TRENDING',
      current_regime_label: 'Trending',
      current_bar_timestamp: '2026-12-06T11:00:00Z',
      current_features: {
        timestamp: '2026-12-06T11:00:00Z',
        bar_close_timestamp: '2026-12-06T12:00:00Z',
        adx: 31.4,
        plus_di: 29.2,
        minus_di: 12.8,
        atr: 0.0014,
        atr_norm: 0.00129,
        realized_vol: 0.0011,
        ma_slope: 0.00045,
        ma_slope_norm: 0.00041,
        efficiency_ratio: 0.58,
        vol_percentile: 0.62,
        vol_ratio_to_median: 1.09,
        has_preceding_gap: false,
      },
      distribution: [
        { regime: 'TRENDING', regime_label: 'Trending', bar_count: 60, interval_count: 3, pct_time: 41.38, total_duration_minutes: 3600, avg_duration_minutes: 1200 },
        { regime: 'RANGING', regime_label: 'Ranging', bar_count: 50, interval_count: 4, pct_time: 34.48, total_duration_minutes: 3000, avg_duration_minutes: 750 },
        { regime: 'HIGH_VOLATILITY', regime_label: 'High Volatility', bar_count: 20, interval_count: 2, pct_time: 13.79, total_duration_minutes: 1200, avg_duration_minutes: 600 },
        { regime: 'LOW_VOLATILITY', regime_label: 'Low Volatility', bar_count: 15, interval_count: 1, pct_time: 10.34, total_duration_minutes: 900, avg_duration_minutes: 900 },
      ],
      intervals: [
        {
          symbol: 'EURUSD',
          timeframe: '1h',
          asset_class: 'FOREX',
          regime: 'RANGING',
          start_timestamp: '2026-11-10T00:00:00Z',
          end_timestamp: '2026-11-12T02:00:00Z',
          duration_minutes: 3000,
          bar_count: 50,
          mean_adx: 16.5,
          mean_atr_norm: 0.0009,
          mean_realized_vol: 0.0008,
          mean_efficiency_ratio: 0.18,
          mean_vol_percentile: 0.45,
        },
        {
          symbol: 'EURUSD',
          timeframe: '1h',
          asset_class: 'FOREX',
          regime: 'TRENDING',
          start_timestamp: '2026-11-12T02:00:00Z',
          end_timestamp: '2026-11-14T14:00:00Z',
          duration_minutes: 3600,
          bar_count: 60,
          mean_adx: 32.1,
          mean_atr_norm: 0.0012,
          mean_realized_vol: 0.0011,
          mean_efficiency_ratio: 0.61,
          mean_vol_percentile: 0.6,
        },
      ],
      total_transitions: 4,
      transitions: [
        { from_regime: 'RANGING', to_regime: 'TRENDING', transition_count: 2, transition_probability: 0.6667 },
        { from_regime: 'TRENDING', to_regime: 'HIGH_VOLATILITY', transition_count: 1, transition_probability: 0.5 },
      ],
      transition_matrix: {
        TRENDING: { TRENDING: 0, RANGING: 0.5, HIGH_VOLATILITY: 0.5, LOW_VOLATILITY: 0 },
        RANGING: { TRENDING: 0.6667, RANGING: 0, HIGH_VOLATILITY: 0.3333, LOW_VOLATILITY: 0 },
        HIGH_VOLATILITY: { TRENDING: 0, RANGING: 1, HIGH_VOLATILITY: 0, LOW_VOLATILITY: 0 },
        LOW_VOLATILITY: { TRENDING: 0, RANGING: 1, HIGH_VOLATILITY: 0, LOW_VOLATILITY: 0 },
      },
      data_warnings: ['Excluded 2 incomplete or invalid OHLCV candle(s).'],
    };

    const mockDistribution: MarketRegimeDistributionResponse = {
      scope: 'universe',
      timeframe: '1h',
      active_universe_count: 24,
      covered_instruments_count: 4,
      total_classified_bars: 500,
      instruments: [
        {
          symbol: 'EURUSD',
          display_name: 'Euro / US Dollar',
          asset_class: 'FOREX',
          status: 'completed',
          current_regime: 'TRENDING',
          candle_count: 180,
          classified_bar_count: 145,
          total_transitions: 4,
          pct_by_regime: { TRENDING: 41.38, RANGING: 34.48, HIGH_VOLATILITY: 13.79, LOW_VOLATILITY: 10.34 },
          data_warnings: [],
        },
      ],
    };

    const mockCondOverview: ConditionalRegimeOverviewResponse = {
      has_run: true,
      run_id: 'mr_test001',
      status: 'completed',
      overall_summary: {
        total_matched_events: 14,
        independent_events: 12,
        valid_observations: 12,
        missing_data_count: 0,
        excluded_neutral_for_direction: 2,
        mean_actual_return: 0.0021,
        median_actual_return: 0.0019,
        mean_benchmark_return: 0.0,
        mean_abnormal_return: 0.0021,
        median_abnormal_return: 0.0019,
        std_abnormal_return: 0.0031,
        cumulative_abnormal_return: 0.0252,
        positive_ar_rate: 0.75,
        directional_accuracy: 0.7,
        raw_directional_accuracy: 0.7,
        false_positive_rate: 0.3,
        win_count: 7,
        loss_count: 3,
        win_loss_ratio: 2.33,
        signal_consistency: 0.67,
        ci_95_lower: 0.0002,
        ci_95_upper: 0.004,
        t_statistic: 2.3,
        p_value_ttest: 0.04,
        p_value_wilcoxon: 0.05,
        overlapping_cluster_count: 10,
        effective_sample_size: 10,
        cluster_adjusted_t_stat: 2.2,
        cluster_adjusted_p_value: 0.055,
        holm_adjusted_p_value: 0.11,
        tests_in_family: 2,
        is_significant_holm: false,
        conclusion_tier: 'exploratory_unadjusted_only',
        significance_status: 'exploratory_failed_holm_m2',
        is_statistically_significant: false,
        warnings: ['Observational event study association does not imply causal proof.'],
      },
      regime_summaries: [
        {
          slice_key: 'TRENDING',
          slice_label: 'Trending',
          regime: 'TRENDING',
          event_count: 6,
          independent_events: 6,
          valid_observations: 6,
          missing_data_count: 0,
          overlapping_cluster_count: 5,
          effective_sample_size: 5,
          mean_actual_return: 0.0035,
          mean_benchmark_return: 0.0,
          mean_abnormal_return: 0.0035,
          median_abnormal_return: 0.0031,
          cumulative_abnormal_return: 0.021,
          win_rate: 0.83,
          directional_accuracy: 0.83,
          false_positive_rate: 0.17,
          signal_consistency: 1.2,
          ci_95_lower: 0.001,
          ci_95_upper: 0.006,
          p_value_ttest: 0.04,
          cluster_adjusted_p_value: 0.06,
          holm_adjusted_p_value: 0.06,
          tests_in_family: 1,
          conclusion_tier: 'insufficient_sample_size',
          significance_status: 'insufficient_sample_size',
          is_statistically_significant: false,
        },
      ],
      conditional_matrix: [
        {
          slice_key: 'TRENDING|Bullish',
          slice_label: 'Trending • Bullish',
          regime: 'TRENDING',
          sentiment: 'Bullish',
          event_count: 4,
          independent_events: 4,
          valid_observations: 4,
          missing_data_count: 0,
          overlapping_cluster_count: 4,
          effective_sample_size: 4,
          mean_actual_return: 0.0041,
          mean_benchmark_return: 0.0,
          mean_abnormal_return: 0.0041,
          median_abnormal_return: 0.004,
          cumulative_abnormal_return: 0.0164,
          win_rate: 0.75,
          directional_accuracy: 0.75,
          false_positive_rate: 0.25,
          signal_consistency: 1.1,
          ci_95_lower: null,
          ci_95_upper: null,
          p_value_ttest: null,
          cluster_adjusted_p_value: null,
          holm_adjusted_p_value: null,
          tests_in_family: 1,
          conclusion_tier: 'insufficient_sample_size',
          significance_status: 'insufficient_sample_size',
          is_statistically_significant: false,
        },
        {
          slice_key: 'RANGING|Neutral',
          slice_label: 'Ranging • Neutral',
          regime: 'RANGING',
          sentiment: 'Neutral',
          event_count: 2,
          independent_events: 2,
          valid_observations: 2,
          missing_data_count: 0,
          overlapping_cluster_count: 2,
          effective_sample_size: 2,
          mean_actual_return: 0.0002,
          mean_benchmark_return: 0.0,
          mean_abnormal_return: 0.0002,
          median_abnormal_return: 0.0002,
          cumulative_abnormal_return: 0.0004,
          win_rate: 0.5,
          directional_accuracy: null,
          false_positive_rate: null,
          signal_consistency: null,
          ci_95_lower: null,
          ci_95_upper: null,
          p_value_ttest: null,
          cluster_adjusted_p_value: null,
          holm_adjusted_p_value: null,
          tests_in_family: 1,
          conclusion_tier: 'non_directional_baseline',
          significance_status: 'non_directional_baseline',
          is_statistically_significant: false,
        },
      ],
      transition_conditioned_summaries: [
        {
          slice_key: 'recent_transition',
          slice_label: 'Post-Transition Regime (<=24h)',
          regime: 'TRANSITION',
          event_count: 3,
          independent_events: 3,
          valid_observations: 3,
          missing_data_count: 0,
          overlapping_cluster_count: 3,
          effective_sample_size: 3,
          mean_actual_return: 0.0028,
          mean_benchmark_return: 0.0,
          mean_abnormal_return: 0.0028,
          median_abnormal_return: 0.0025,
          cumulative_abnormal_return: 0.0084,
          win_rate: 0.67,
          directional_accuracy: 0.67,
          false_positive_rate: 0.33,
          signal_consistency: 0.9,
          ci_95_lower: null,
          ci_95_upper: null,
          p_value_ttest: null,
          cluster_adjusted_p_value: null,
          holm_adjusted_p_value: null,
          tests_in_family: 1,
          conclusion_tier: 'insufficient_sample_size',
          significance_status: 'insufficient_sample_size',
          is_statistically_significant: false,
        },
      ],
      limitations: ['Observational event study association does not imply causal proof.'],
    };

    const mockCondEvents: ConditionalRegimeEventsResponse = {
      run_id: 'mr_test001',
      count: 1,
      events: [
        {
          event_key: '201:EURUSD:1h:category_benchmark:1h',
          signal_id: 201,
          canonical_symbol: 'EURUSD',
          asset_class: 'FOREX',
          headline: 'Eurozone GDP beats expectations under trending dollar move',
          sentiment: 'Bullish',
          confidence: 0.89,
          confidence_bucket: '0.80-0.90',
          publisher: 'Reuters',
          event_group_id: 'EURUSD:grp_mr',
          is_primary_in_group: true,
          published_timestamp: '2026-11-18T14:30:00Z',
          event_timestamp: '2026-11-18T14:30:00Z',
          timestamp_source: 'published_iso',
          event_window: '1h',
          candle_timeframe: '1h',
          pre_event_regime: 'TRENDING',
          previous_regime: 'RANGING',
          regime_transition_recent: false,
          regime_timeframe: '1h',
          regime_bar_timestamp: '2026-11-18T13:00:00Z',
          regime_bar_close_timestamp: '2026-11-18T14:00:00Z',
          regime_lag_minutes: 30,
          regime_adx: 31.4,
          regime_atr_norm: 0.00129,
          regime_vol_percentile: 0.62,
          regime_status: 'valid',
          entry_timestamp: '2026-11-18T15:00:00Z',
          exit_timestamp: '2026-11-18T16:00:00Z',
          entry_price: 1.085,
          exit_price: 1.0895,
          session_status: 'in_session',
          actual_return: 0.0041,
          benchmark_symbol: null,
          benchmark_methodology: 'category_benchmark',
          benchmark_return: 0.0,
          abnormal_return: 0.0041,
          direction_correct: true,
          false_positive: false,
          data_status: 'valid',
        },
      ],
    };

    vi.spyOn(api, 'getQuantResearchComparisons').mockResolvedValue(mockComparisons);
    vi.spyOn(api, 'getQuantResearchAblation').mockResolvedValue(mockAblation);
    vi.spyOn(api, 'getQuantResearchExperiments').mockResolvedValue({ count: 0, mlflow_available: false, experiments: [] });
    vi.spyOn(api, 'getQuantPerformanceSummary').mockResolvedValue(mockPerf);
    vi.spyOn(api, 'getQuantValidationSummary').mockResolvedValue(mockValidation);
    vi.spyOn(api, 'getMarketRegimeTimeline').mockResolvedValue(mockTimeline);
    vi.spyOn(api, 'getMarketRegimeDistribution').mockResolvedValue(mockDistribution);
    const condOvSpy = vi.spyOn(api, 'getConditionalRegimeOverview').mockResolvedValue(mockCondOverview);
    vi.spyOn(api, 'getConditionalRegimeEvents').mockResolvedValue(mockCondEvents);
    const runCondSpy = vi
      .spyOn(api, 'runConditionalRegimeAnalysis')
      .mockResolvedValue({ run_id: 'mr_test001', status: 'completed' });

    render(<QuantLabsPage />);

    fireEvent.click(screen.getByText('Market Regime Analysis'));
    await waitFor(() => {
      expect(screen.getByText(/Market Regime Detection & Conditional Signal Analysis Engine/i)).toBeInTheDocument();
      expect(screen.getByText(/Eurozone GDP beats expectations under trending dollar move/i)).toBeInTheDocument();
      expect(screen.getByText(/Excluded 2 incomplete or invalid OHLCV candle/i)).toBeInTheDocument();
      expect(screen.getByText(/Active Market Universe Regime Comparison/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Conditional Regime Filter'), { target: { value: 'TRENDING' } });
    await waitFor(() => {
      expect(condOvSpy).toHaveBeenCalledWith(expect.objectContaining({ regime: 'TRENDING' }));
    });

    fireEvent.click(screen.getByText('Run Conditional Analysis'));
    await waitFor(() => {
      expect(runCondSpy).toHaveBeenCalled();
    });
  });
});
