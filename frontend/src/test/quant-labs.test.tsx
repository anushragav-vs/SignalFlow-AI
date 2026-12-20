import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import React from 'react';
import { QuantLabsPage } from '../features/quant-labs/QuantLabsPage';
import { ResearchLabView } from '../features/quant-labs/ResearchLabView';
import { PerformanceLabView } from '../features/quant-labs/PerformanceLabView';
import { PortfolioLabView } from '../features/quant-labs/PortfolioLabView';
import { BacktestingLabView } from '../features/quant-labs/BacktestingLabView';
import { Sidebar } from '../components/layout/Sidebar';
import { ApiError, api } from '../lib/api-client';
import type {
  BacktestListItem,
  BacktestRunDetail,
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
  PortfolioAnalysisReport,
  StrategyDiagnosis,
  TradeExplanation,
  TradeExplorerResponse,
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

  it('renders restructured quantitative trading navigation in Sidebar cleanly', () => {
    const onSelectTab = vi.fn();
    render(
      <Sidebar
        activeTab="backtesting"
        onSelectTab={onSelectTab}
        pendingReviewCount={0}
        collapsed={false}
        onToggleCollapse={vi.fn()}
      />
    );
    expect(screen.getByText('Market Overview')).toBeInTheDocument();
    expect(screen.getByText('Trading')).toBeInTheDocument();
    expect(screen.getByText('Performance')).toBeInTheDocument();
    expect(screen.getByText('Configuration')).toBeInTheDocument();
    expect(screen.getByText('Market Scanner')).toBeInTheDocument();
    expect(screen.getByText('Trading Charts')).toBeInTheDocument();
    expect(screen.getByText('Strategy Builder')).toBeInTheDocument();
    expect(screen.getByText('Paper Trading')).toBeInTheDocument();
    expect(screen.getByText('Positions & Risk')).toBeInTheDocument();
    expect(screen.getByText('Trading Journal')).toBeInTheDocument();
    const btBtn = screen.getByText('Backtesting Lab');
    fireEvent.click(btBtn);
    expect(onSelectTab).toHaveBeenCalledWith('backtesting');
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

  it('navigates Backtesting Lab tab, renders summary/regimes/trades/validation, and executes a backtest', async () => {
    const mockListItem: BacktestListItem = {
      run_id: 'bt_ui001',
      name: 'regime_adaptive • EURUSD (15m)',
      strategy_type: 'regime_adaptive',
      strategy_version: '1.0.0',
      symbol: 'EURUSD',
      timeframe: '15m',
      status: 'completed',
      created_at: '2026-12-06T12:00:00Z',
      completed_at: '2026-12-06T12:00:02Z',
      total_return_pct: 4.82,
      net_profit: 482.5,
      sharpe_ratio: 1.42,
      max_drawdown_pct: 2.15,
      num_trades: 14,
      evaluated_bars: 500,
      sparkline: [10000, 10120, 10080, 10310, 10482.5],
    };

    const mockRunDetail: BacktestRunDetail = {
      run_id: 'bt_ui001',
      name: 'regime_adaptive • EURUSD (15m)',
      status: 'completed',
      created_at: '2026-12-06T12:00:00Z',
      completed_at: '2026-12-06T12:00:02Z',
      config: {
        name: 'regime_adaptive • EURUSD (15m)',
        strategy_type: 'regime_adaptive',
        strategy_version: '1.0.0',
        symbol: 'EURUSD',
        timeframe: '15m',
        parameters: { fast_period: 9, slow_period: 21 },
        execution: { initial_capital: 10000, position_size_pct: 0.25 },
        train_ratio: 0.7,
        walk_forward_splits: 3,
        run_sensitivity: true,
        run_multi_instrument_robustness: false,
        include_baseline_comparison: true,
      },
      resolved_costs: {
        spread_pips: 1.0,
        pip_size: 0.0001,
        slippage_pips: 0.2,
        commission_bps: 0.5,
        swap_daily_bps: 0.4,
      },
      data_coverage: {
        symbol: 'EURUSD',
        asset_class: 'FOREX',
        timeframe: '15m',
        total_candles: 540,
        clean_candles: 540,
        evaluated_bars: 500,
        warmup_bars: 40,
        span_days: 45,
      },
      overall_metrics: {
        sample_sufficient: true,
        total_return_pct: 4.82,
        net_profit: 482.5,
        gross_profit: 810.0,
        gross_loss: -245.0,
        total_costs: 82.5,
        cost_drag_pct: 0.825,
        cagr_pct: 46.1,
        sharpe_ratio: 1.42,
        sortino_ratio: 2.05,
        max_drawdown_pct: 2.15,
        max_drawdown_abs: 220.0,
        avg_drawdown_pct: 0.65,
        ulcer_index: 0.91,
        max_drawdown_duration_bars: 22,
        win_rate_pct: 64.3,
        profit_factor: 2.97,
        num_trades: 14,
        winning_trades: 9,
        losing_trades: 5,
        avg_win: 81.3,
        avg_loss: -49.8,
        avg_holding_bars: 11.2,
        avg_holding_minutes: 168.0,
        exposure_pct: 38.5,
        turnover_multiple: 14.0,
        daily_win_rate_pct: 61.5,
      },
      baseline_metrics: {
        sample_sufficient: false,
        total_return_pct: 1.4,
        net_profit: 140.0,
        gross_profit: 140.0,
        gross_loss: 0.0,
        total_costs: 2.0,
        cost_drag_pct: 0.02,
        max_drawdown_pct: 3.1,
        max_drawdown_abs: 310.0,
        avg_drawdown_pct: 1.1,
        ulcer_index: 1.4,
        max_drawdown_duration_bars: 40,
        num_trades: 1,
        winning_trades: 1,
        losing_trades: 0,
        exposure_pct: 99.0,
        turnover_multiple: 1.0,
      },
      regime_performance: [
        {
          regime: 'TRENDING',
          regime_label: 'Trending',
          bar_count: 180,
          pct_bars: 36.0,
          entry_trades_count: 6,
          attributed_net_pnl: 350.0,
          attributed_return_pct: 3.5,
          metrics: {
            sample_sufficient: false,
            total_return_pct: 3.5,
            net_profit: 350.0,
            gross_profit: 410.0,
            gross_loss: -40.0,
            total_costs: 20.0,
            cost_drag_pct: 0.2,
            max_drawdown_pct: 1.1,
            max_drawdown_abs: 110.0,
            avg_drawdown_pct: 0.4,
            ulcer_index: 0.5,
            max_drawdown_duration_bars: 10,
            win_rate_pct: 83.3,
            profit_factor: 5.5,
            sharpe_ratio: 1.85,
            num_trades: 6,
            winning_trades: 5,
            losing_trades: 1,
            exposure_pct: 45.0,
            turnover_multiple: 6.0,
          },
        },
      ],
      equity_curve: [
        { timestamp: '2026-10-20T00:00:00Z', equity: 10000, gross_equity: 10000, baseline_equity: 10000, drawdown_pct: 0, drawdown_abs: 0, regime: 'RANGING', position_dir: 0, close: 1.08 },
        { timestamp: '2026-11-15T00:00:00Z', equity: 10482.5, gross_equity: 10565, baseline_equity: 10140, drawdown_pct: -0.4, drawdown_abs: -42, regime: 'TRENDING', position_dir: 1, close: 1.095 },
      ],
      daily_pnl: [
        { date: '2026-10-20', net_pnl: 120 },
        { date: '2026-11-15', net_pnl: -45 },
      ],
      drawdown_episodes: [
        { start_timestamp: '2026-10-22T00:00:00Z', trough_timestamp: '2026-10-24T00:00:00Z', recovery_timestamp: '2026-10-28T00:00:00Z', recovered: true, depth_pct: 2.15, depth_abs: 220, duration_bars: 22 },
      ],
      trades: [
        {
          trade_id: 1,
          symbol: 'EURUSD',
          direction: 'LONG',
          signal_timestamp: '2026-10-21T01:00:00Z',
          entry_timestamp: '2026-10-21T01:15:00Z',
          exit_timestamp: '2026-10-21T04:00:00Z',
          entry_price: 1.082,
          exit_price: 1.0885,
          entry_fill_price: 1.0821,
          exit_fill_price: 1.0884,
          quantity: 2300,
          notional_value: 2500,
          entry_regime: 'TRENDING',
          exit_regime: 'TRENDING',
          entry_reason: 'adaptive[TRENDING]->trend_long',
          exit_reason: 'take_profit',
          holding_bars: 11,
          holding_minutes: 165,
          gross_pnl: 14.95,
          spread_cost: 0.23,
          slippage_cost: 0.05,
          commission_cost: 0.25,
          swap_cost: 0.02,
          total_cost: 0.55,
          net_pnl: 14.4,
          return_pct: 0.58,
        },
      ],
      validation: {
        validation_status: 'completed',
        notes: ['Chronological split enforced: train/test purge gap verified.'],
        train_bars: 350,
        test_bars: 148,
        purge_bars: 2,
        train_metrics: {
          sample_sufficient: true, total_return_pct: 3.1, net_profit: 310, gross_profit: 400, gross_loss: -60, total_costs: 30, cost_drag_pct: 0.3,
          max_drawdown_pct: 1.8, max_drawdown_abs: 180, avg_drawdown_pct: 0.5, ulcer_index: 0.7, max_drawdown_duration_bars: 12,
          num_trades: 10, winning_trades: 7, losing_trades: 3, sharpe_ratio: 1.35, exposure_pct: 35, turnover_multiple: 10,
        },
        test_metrics: {
          sample_sufficient: false, total_return_pct: 1.7, net_profit: 170, gross_profit: 210, gross_loss: -30, total_costs: 10, cost_drag_pct: 0.1,
          max_drawdown_pct: 1.2, max_drawdown_abs: 120, avg_drawdown_pct: 0.4, ulcer_index: 0.5, max_drawdown_duration_bars: 8,
          num_trades: 4, winning_trades: 3, losing_trades: 1, sharpe_ratio: 1.5, exposure_pct: 40, turnover_multiple: 4,
        },
        walk_forward_folds: [
          {
            fold_id: 1,
            train_start: '2026-10-20T00:00:00Z',
            train_end: '2026-11-01T00:00:00Z',
            test_start: '2026-11-01T01:00:00Z',
            test_end: '2026-11-08T00:00:00Z',
            train_bars: 200,
            test_bars: 100,
            selected_parameters: { fast_period: 9, slow_period: 21 },
            train_sharpe: 1.25,
            train_return_pct: 2.1,
            oos_return_pct: 1.4,
            oos_sharpe: 1.32,
            oos_max_drawdown_pct: 1.1,
            oos_trades: 5,
          },
        ],
        walk_forward_oos_mean_return_pct: 1.4,
        walk_forward_oos_mean_sharpe: 1.32,
        baseline_test_metrics: {
          sample_sufficient: false, total_return_pct: 0.6, net_profit: 60, gross_profit: 62, gross_loss: 0, total_costs: 2, cost_drag_pct: 0.02,
          max_drawdown_pct: 2.0, max_drawdown_abs: 200, avg_drawdown_pct: 0.8, ulcer_index: 0.9, max_drawdown_duration_bars: 14,
          num_trades: 1, winning_trades: 1, losing_trades: 0, exposure_pct: 99, turnover_multiple: 1,
        },
        excess_return_vs_baseline_pct: 1.1,
        sensitivity_grid: [
          { param_label: 'EMA(9/21)', params: { fast_period: 9, slow_period: 21 }, trades: 10, total_return_pct: 3.1, sharpe_ratio: 1.35, max_drawdown_pct: 1.8 },
        ],
        multi_instrument_robustness: [],
      },
      warnings: [],
      methodology: { execution_timing: 'Next bar open fill.' },
      limitations: ['Strictly research-only simulation.'],
    };

    vi.spyOn(api, 'getQuantResearchComparisons').mockResolvedValue(mockComparisons);
    vi.spyOn(api, 'getQuantResearchAblation').mockResolvedValue(mockAblation);
    vi.spyOn(api, 'getQuantResearchExperiments').mockResolvedValue({ count: 0, mlflow_available: false, experiments: [] });
    vi.spyOn(api, 'getQuantPerformanceSummary').mockResolvedValue(mockPerf);
    vi.spyOn(api, 'getQuantValidationSummary').mockResolvedValue(mockValidation);
    vi.spyOn(api, 'getBacktestStrategies').mockResolvedValue({
      count: 1,
      strategies: [
        {
          strategy_type: 'regime_adaptive',
          display_name: 'Regime-Adaptive Switcher',
          description: 'Switches by causal regime',
          default_parameters: {},
        },
      ],
    });
    vi.spyOn(api, 'listBacktests').mockResolvedValue({ count: 1, runs: [mockListItem] });
    vi.spyOn(api, 'getBacktestDetail').mockResolvedValue(mockRunDetail);
    const runBtSpy = vi.spyOn(api, 'runBacktest').mockResolvedValue(mockRunDetail);

    render(<QuantLabsPage />);

    fireEvent.click(screen.getByText('Backtesting Lab'));
    await waitFor(() => {
      expect(screen.getByText(/Regime-Aware Strategy Backtesting Terminal/i)).toBeInTheDocument();
      expect(screen.getByText(/EQUITY CURVE & UNDERWATER DRAWDOWN/i)).toBeInTheDocument();
      expect(screen.getByText(/DRAWDOWN EPISODES/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Regimes & Trades'));
    await waitFor(() => {
      expect(screen.getByText(/Regime-Wise Strategy Performance/i)).toBeInTheDocument();
      expect(screen.getByText(/Simulated Trade History/i)).toBeInTheDocument();
      expect(screen.getByText(/take_profit/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Validation'));
    await waitFor(() => {
      expect(screen.getByText(/UNTOUCHED OOS TEST/i)).toBeInTheDocument();
      expect(screen.getByText(/Chronological Walk-Forward Evaluation/i)).toBeInTheDocument();
      expect(screen.getByText(/Parameter Sensitivity Sweep/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Run Backtest'));
    await waitFor(() => {
      expect(runBtSpy).toHaveBeenCalled();
    });
  });

  it('switches Feature Explainability model badge and normalized features cleanly across Tree, LSTM, and NaiveBaseline', () => {
    const compFixture: QuantComparisonsResponse = {
      status: 'completed',
      symbol: 'EUR/USD',
      timeframe: '15m',
      dataset_version: 'ds_unit_exp_1',
      comparisons: [
        {
          model_name: 'RandomForest',
          model_version: 'v1-rf-research',
          status: 'completed',
          dataset_version: 'ds_unit_exp_1',
          feature_config: 'full_40_features',
          metrics: {
            forecast_metrics: {
              mae: 0.0003,
              rmse: 0.0004,
              correlation: 0.2,
              directional_accuracy: 58.0,
              precision_macro: 0.55,
              recall_macro: 0.55,
              f1_macro: 0.55,
              brier_score: 0.39,
              picp: 80.0,
              mpiw: 0.002,
            },
            strategy_metrics_gross: {
              trades_count: 10,
              cumulative_return_pct: 0.25,
              sharpe_ratio: 1.1,
              max_drawdown_pct: 0.2,
              strategy_win_rate_pct: 60.0,
            },
          },
          explainability: {
            schema_version: 2,
            model_name: 'RandomForest',
            supported: true,
            status_category: 'supported',
            method: 'random_forest_impurity_importance',
            method_label: 'RandomForest Mean Decrease Impurity',
            top_features: [
              { feature: 'rsi_14', domain: 'RSI', importance: 0.42, importance_pct: 42.0 },
              { feature: 'atr_pct', domain: 'ATR', importance: 0.31, importance_pct: 31.0 },
            ],
            domain_breakdown: [{ domain: 'RSI', importance: 0.42, importance_pct: 42.0 }],
          },
        },
        {
          model_name: 'LSTM',
          model_version: 'v1-lstm-research',
          status: 'completed',
          dataset_version: 'ds_unit_exp_1',
          feature_config: 'full_40_features',
          metrics: {
            forecast_metrics: {
              mae: 0.00035,
              rmse: 0.00045,
              correlation: 0.15,
              directional_accuracy: 55.0,
              precision_macro: 0.52,
              recall_macro: 0.52,
              f1_macro: 0.52,
              brier_score: 0.41,
              picp: 79.0,
              mpiw: 0.0022,
            },
            strategy_metrics_gross: {
              trades_count: 8,
              cumulative_return_pct: 0.15,
              sharpe_ratio: 0.85,
              max_drawdown_pct: 0.3,
              strategy_win_rate_pct: 55.0,
            },
          },
          explainability: {
            schema_version: 2,
            model_name: 'LSTM',
            supported: true,
            status_category: 'supported',
            method: 'validation_permutation_importance',
            method_label: 'Validation Permutation Importance (ΔMAE)',
            top_features: [
              { feature: 'dist_to_ema_9', domain: 'EMA', importance: 0.55, importance_pct: 55.0 },
            ],
            domain_breakdown: [{ domain: 'EMA', importance: 0.55, importance_pct: 55.0 }],
          },
        },
        {
          model_name: 'NaiveBaseline',
          model_version: 'v1-naive',
          status: 'completed',
          dataset_version: 'ds_unit_exp_1',
          feature_config: 'full_40_features',
          explainability: {
            schema_version: 2,
            model_name: 'NaiveBaseline',
            supported: false,
            status_category: 'unsupported_model',
            reason: 'NaiveBaseline uses a deterministic zero-drift statistical prior without learned feature weights.',
          },
        },
      ],
    };

    render(
      <ResearchLabView
        symbol="EUR/USD"
        timeframe="15m"
        comparisons={compFixture}
        ablation={mockAblation}
        experimentsHistory={[]}
        mlflowAvailable={false}
        isLoading={false}
        isRunning={false}
        actionNotice={null}
        onRunExperiment={() => {}}
      />
    );

    // Defaults to first supported model when LightGBM not present (RandomForest)
    expect(screen.getByTestId('explainability-model-badge')).toHaveTextContent('RandomForest');
    expect(screen.getByText('RandomForest Mean Decrease Impurity')).toBeInTheDocument();
    expect(screen.getByText('rsi_14')).toBeInTheDocument();
    expect(screen.getAllByText('42.0%').length).toBeGreaterThan(0);

    // Select LSTM row -> badge and permutation features update together
    fireEvent.click(screen.getAllByText('LSTM')[0]);
    expect(screen.getByTestId('explainability-model-badge')).toHaveTextContent('LSTM');
    expect(screen.getByText(/Validation Permutation Importance/i)).toBeInTheDocument();
    expect(screen.getByText('dist_to_ema_9')).toBeInTheDocument();

    // Select NaiveBaseline -> badge matches NaiveBaseline and shows clear non-parametric message
    fireEvent.click(screen.getAllByText('NaiveBaseline')[0]);
    expect(screen.getByTestId('explainability-model-badge')).toHaveTextContent('NaiveBaseline');
    expect(screen.getByText(/Non-Parametric Prior/i)).toBeInTheDocument();
  });

  it('renders Performance Lab profiling tool badges with accurate ready, limited, blocked, and not installed states', () => {
    const perfWithDetails: QuantPerformanceSummaryResponse = {
      ...mockPerf,
      environment: {
        ...mockPerf.environment,
        profiling_tools: {
          cProfile: true,
          pytest_benchmark: true,
          py_spy: true,
          other_blocked: false,
          missing_tool: false,
        },
        profiling_tool_details: {
          cProfile: { installed: true, available: true, status: 'ready', version: '3.14.7', note: 'Ready' },
          pytest_benchmark: { installed: true, available: true, status: 'ready', version: '5.3.1', note: 'Ready' },
          py_spy: { installed: true, available: true, status: 'limited', version: '0.4.4', note: 'Windows caveat' },
          other_blocked: { installed: true, available: false, status: 'blocked', version: '0.4.4', note: 'Blocked by policy' },
          missing_tool: { installed: false, available: false, status: 'not_installed', version: null, note: 'Not installed' },
        },
      },
    };

    render(
      <PerformanceLabView
        summary={perfWithDetails}
        isLoading={false}
        isRunning={false}
        actionNotice={null}
        onRunBenchmark={() => {}}
      />
    );

    expect(screen.getByText('pytest_benchmark v5.3.1: ready')).toBeInTheDocument();
    expect(screen.getByText('py_spy v0.4.4: limited (Windows)')).toBeInTheDocument();
    expect(screen.getByText('other_blocked v0.4.4: blocked (OS policy)')).toBeInTheDocument();
    expect(screen.getByText('missing_tool: not installed')).toBeInTheDocument();
  });

  it('navigates Portfolio Analytics tab, renders risk, correlation, regimes, stress tests, and triggers analysis', async () => {
    const mockPortfolioReport: PortfolioAnalysisReport = {
      run_id: 'pfr_test_1',
      portfolio_id: 'pf_test_1',
      name: 'Multi-Asset Risk Parity Portfolio',
      status: 'completed',
      created_at: '2026-12-06T12:00:00Z',
      completed_at: '2026-12-06T12:00:02Z',
      config: {
        portfolio_id: 'pf_test_1',
        name: 'Multi-Asset Risk Parity Portfolio',
        symbols: ['EURUSD', 'GBPUSD', 'XAUUSD', 'AAPL'],
        timeframe: '1h',
        optimization_method: 'risk_parity',
        initial_capital: 100000,
        rebalance_frequency: 'weekly',
        transaction_cost_bps: 5,
        constraints: { min_weight: 0, max_weight: 0.6, risk_free_rate_annual: 0.02, covariance_shrinkage: true },
        train_ratio: 0.7,
        walk_forward_splits: 3,
        rolling_corr_window: 24,
        stress_shock: {
          shock_name: 'Configured Shock',
          return_shocks: {},
          uniform_shock_pct: -0.05,
          volatility_multiplier: 2,
          correlation_shift: 0.35,
        },
      },
      data_coverage: {
        alignment_method: 'exact_timestamp_intersection',
        common_observations: 60,
        timeframe: '1h',
        span_days: 35.0,
        annualization_factor: 1638,
        per_instrument: [
          { symbol: 'EURUSD', asset_class: 'FOREX', raw_bars: 100, aligned_bars: 61, missing_pct: 39.0, status: 'partial' },
        ],
        warnings: ['Mixed sessions reduced aligned bars.'],
        survivorship_disclosure: 'Current active 24-instrument MarketUniverseRegistry without delisted history.',
      },
      resolved_weights: { EURUSD: 0.35, GBPUSD: 0.25, XAUUSD: 0.2, AAPL: 0.2 },
      risk_metrics: {
        sample_sufficient: true,
        observations: 60,
        span_days: 35.0,
        annualization_factor: 1638,
        total_return_pct: 3.45,
        cagr_pct: 42.1,
        annualized_volatility_pct: 8.4,
        sharpe_ratio: 1.65,
        sortino_ratio: 2.1,
        max_drawdown_pct: 1.9,
        max_drawdown_abs: 1920,
        calmar_ratio: 22.1,
        var_95_pct: 0.31,
        cvar_95_pct: 0.44,
        var_99_pct: 0.55,
        cvar_99_pct: 0.68,
        portfolio_beta: 0.32,
        benchmark_symbol: 'SPY',
        benchmark_note: 'OLS Beta against SPY',
        avg_turnover_per_rebalance_pct: 1.8,
        cumulative_turnover_multiple: 0.14,
        total_transaction_costs: 7.2,
        cost_drag_pct: 0.0072,
        final_equity: 103450,
      },
      equity_curve: [
        { timestamp: '2026-11-01T14:00:00Z', portfolio_equity: 100500, equal_weight_equity: 100200, drawdown_pct: 0.0, is_oos: false },
        { timestamp: '2026-11-15T14:00:00Z', portfolio_equity: 103450, equal_weight_equity: 102100, drawdown_pct: 0.8, is_oos: true },
      ],
      risk_contributions: [
        { symbol: 'EURUSD', asset_class: 'FOREX', weight_pct: 35.0, standalone_vol_pct: 6.2, marginal_risk_contribution: 5.1, risk_contribution_pct: 25.0, standalone_return_pct: 2.1 },
        { symbol: 'AAPL', asset_class: 'EQUITY', weight_pct: 20.0, standalone_vol_pct: 18.0, marginal_risk_contribution: 11.2, risk_contribution_pct: 25.0, standalone_return_pct: 5.8 },
      ],
      concentration: {
        effective_n_weights: 3.77,
        effective_n_risk: 4.0,
        herfindahl_index: 0.265,
        max_weight_pct: 35.0,
        top_3_weight_pct: 80.0,
        diversification_ratio: 1.48,
      },
      correlation: {
        symbols: ['EURUSD', 'AAPL'],
        matrix: [
          [1.0, 0.18],
          [0.18, 1.0],
        ],
        avg_pairwise_correlation: 0.18,
        min_pair: { pair: 'EURUSD / AAPL', a: 'EURUSD', b: 'AAPL', corr: 0.18 },
        max_pair: { pair: 'EURUSD / AAPL', a: 'EURUSD', b: 'AAPL', corr: 0.18 },
        rolling_window: 24,
        rolling_series: [
          { pair_label: 'EURUSD / AAPL', symbol_a: 'EURUSD', symbol_b: 'AAPL', points: [{ timestamp: '2026-11-15T14:00:00Z', correlation: 0.18 }] },
        ],
        warnings: [],
      },
      optimization_comparison: [
        {
          method: 'risk_parity',
          label: 'Risk Parity (Equal Risk Contribution)',
          weights: { EURUSD: 0.35, GBPUSD: 0.25, XAUUSD: 0.2, AAPL: 0.2 },
          train_sharpe: 1.52,
          oos_metrics: {
            sample_sufficient: false,
            observations: 18,
            span_days: 10,
            annualization_factor: 1638,
            total_return_pct: 1.25,
            annualized_volatility_pct: 7.9,
            sharpe_ratio: 1.42,
            max_drawdown_pct: 0.9,
            max_drawdown_abs: 910,
            benchmark_note: '',
            avg_turnover_per_rebalance_pct: 1.1,
            cumulative_turnover_multiple: 0.04,
            total_transaction_costs: 2.1,
            cost_drag_pct: 0.0021,
            final_equity: 101250,
          },
          concentration: { effective_n_weights: 3.77, herfindahl_index: 0.265, max_weight_pct: 35.0, top_3_weight_pct: 80.0, diversification_ratio: 1.48 },
          solver_converged: true,
          note: 'Train only',
        },
      ],
      regime_performance: [
        {
          regime: 'TRENDING',
          label: 'Trending Market',
          bar_count: 25,
          pct_of_time: 41.7,
          mean_return_pct: 0.08,
          cumulative_return_pct: 2.1,
          annualized_volatility_pct: 7.2,
          sharpe_ratio: 1.9,
          max_drawdown_pct: 0.6,
          var_95_pct: 0.22,
          sample_sufficient: true,
          regime_source_symbol: 'EURUSD',
        },
      ],
      stress_tests: [
        {
          scenario_id: 'hist_worst_bar',
          scenario_name: 'Historical: Worst Single-Bar Portfolio Loss',
          scenario_type: 'historical_observed',
          is_historical: true,
          description: 'Worst historical bar observed.',
          window_period: '2026-11-10T15:00:00Z',
          portfolio_impact_pct: -0.75,
          portfolio_impact_abs: -750,
          worst_instrument: 'AAPL',
          instrument_impacts: { AAPL: -2.5 },
        },
        {
          scenario_id: 'hyp_price_shock',
          scenario_name: 'Hypothetical Simulation: Configured Portfolio Shock',
          scenario_type: 'hypothetical_price_shock',
          is_historical: false,
          description: 'Simulated -5% uniform shock.',
          portfolio_impact_pct: -5.0,
          portfolio_impact_abs: -5000,
          worst_instrument: 'EURUSD',
          instrument_impacts: { EURUSD: -5.0 },
        },
      ],
      validation: {
        train_bars: 42,
        test_bars: 18,
        train_period: '2026-11-01 .. 2026-11-10',
        test_period: '2026-11-10 .. 2026-11-15',
        oos_selected_metrics: {
          sample_sufficient: false,
          observations: 18,
          span_days: 10,
          annualization_factor: 1638,
          total_return_pct: 1.25,
          max_drawdown_pct: 0.9,
          max_drawdown_abs: 910,
          benchmark_note: '',
          avg_turnover_per_rebalance_pct: 1.1,
          cumulative_turnover_multiple: 0.04,
          total_transaction_costs: 2.1,
          cost_drag_pct: 0.0021,
          final_equity: 101250,
        },
        oos_equal_weight_metrics: {
          sample_sufficient: false,
          observations: 18,
          span_days: 10,
          annualization_factor: 1638,
          total_return_pct: 0.95,
          max_drawdown_pct: 1.2,
          max_drawdown_abs: 1200,
          benchmark_note: '',
          avg_turnover_per_rebalance_pct: 1.0,
          cumulative_turnover_multiple: 0.03,
          total_transaction_costs: 1.5,
          cost_drag_pct: 0.0015,
          final_equity: 100950,
        },
        walk_forward_splits: [
          {
            fold_id: 1,
            train_period: 'p1',
            test_period: 'p2',
            train_bars: 20,
            test_bars: 10,
            trained_weights: { EURUSD: 0.35 },
            oos_total_return_pct: 0.65,
            oos_sharpe_ratio: 1.2,
            oos_max_drawdown_pct: 0.5,
            equal_weight_oos_return_pct: 0.45,
            equal_weight_oos_sharpe: 0.9,
          },
        ],
        cost_sensitivity: [{ cost_bps: 5, total_return_pct: 1.25, sharpe_ratio: 1.42, cost_drag_pct: 0.0021 }],
        weight_sensitivity: [{ perturbation_label: 'Base Weights', weight_l1_delta: 0, total_return_pct: 1.25, sharpe_ratio: 1.42, max_drawdown_pct: 0.9 }],
        rebalance_comparison: [{ rebalance_frequency: 'weekly', total_return_pct: 1.25, sharpe_ratio: 1.42, max_drawdown_pct: 0.9, cumulative_turnover_multiple: 0.04, total_transaction_costs: 2.1 }],
        warnings: [],
      },
      methodology: { weight_estimation: 'Train-only estimation.' },
      limitations: ['Current active 24-instrument MarketUniverseRegistry without delisted history.'],
      warnings: ['Mixed sessions reduced aligned bars.'],
    };

    vi.spyOn(api, 'getQuantResearchComparisons').mockResolvedValue(mockComparisons);
    vi.spyOn(api, 'getQuantResearchAblation').mockResolvedValue(mockAblation);
    vi.spyOn(api, 'getQuantResearchExperiments').mockResolvedValue({ count: 0, mlflow_available: false, experiments: [] });
    vi.spyOn(api, 'getQuantPerformanceSummary').mockResolvedValue(mockPerf);
    vi.spyOn(api, 'getQuantValidationSummary').mockResolvedValue(mockValidation);
    vi.spyOn(api, 'getPortfolioConfigs').mockResolvedValue({ count: 0, configs: [] });
    vi.spyOn(api, 'listPortfolioRuns').mockResolvedValue({
      count: 1,
      runs: [
        {
          run_id: 'pfr_test_1',
          name: 'Multi-Asset Risk Parity Portfolio',
          status: 'completed',
          symbols: ['EURUSD', 'GBPUSD', 'XAUUSD', 'AAPL'],
          timeframe: '1h',
          optimization_method: 'risk_parity',
          created_at: '2026-12-06T12:00:00Z',
          total_return_pct: 3.45,
          sharpe_ratio: 1.65,
          max_drawdown_pct: 1.9,
        },
      ],
    });
    vi.spyOn(api, 'getPortfolioRunDetail').mockResolvedValue(mockPortfolioReport);
    const analyzeSpy = vi.spyOn(api, 'analyzePortfolio').mockResolvedValue(mockPortfolioReport);

    render(<QuantLabsPage />);

    fireEvent.click(screen.getByText('Portfolio Analytics'));
    await waitFor(() => {
      expect(screen.getByText(/Portfolio Construction, Optimization & Risk Decomposition/i)).toBeInTheDocument();
      expect(screen.getByText(/Portfolio Equity vs Equal-Weight Baseline/i)).toBeInTheDocument();
      expect(screen.getByText(/Instrument Risk Decomposition & Coverage/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Correlation & Regimes'));
    await waitFor(() => {
      expect(screen.getByText(/Interactive Historical Correlation Matrix/i)).toBeInTheDocument();
      expect(screen.getByText(/Causal Market-Regime Portfolio Performance/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Optimizers, Stress & Validation'));
    await waitFor(() => {
      expect(screen.getByText(/Historical Observed Stress Scenarios/i)).toBeInTheDocument();
      expect(screen.getByText(/Hypothetical Stress Simulations/i)).toBeInTheDocument();
      expect(screen.getByText(/Walk-Forward OOS Folds/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Run Portfolio Analysis'));
    await waitFor(() => {
      expect(analyzeSpy).toHaveBeenCalled();
    });
  });

  it('handles Portfolio Analytics empty DB states, 404 ApiError context, save/delete configs, and client validation cleanly', async () => {
    // 1. Verify ApiError enriches raw FastAPI "Not Found" with HTTP 404 + endpoint URL
    const rawNotFoundErr = new ApiError(404, 'GET', '/api/portfolio/configs', 'Not Found');
    expect(rawNotFoundErr.message).toContain('HTTP 404 Not Found');
    expect(rawNotFoundErr.message).toContain('/api/portfolio/configs');

    vi.spyOn(api, 'getQuantResearchComparisons').mockResolvedValue(mockComparisons);
    vi.spyOn(api, 'getQuantResearchAblation').mockResolvedValue(mockAblation);
    vi.spyOn(api, 'getQuantResearchExperiments').mockResolvedValue({ count: 0, mlflow_available: false, experiments: [] });
    vi.spyOn(api, 'getQuantPerformanceSummary').mockResolvedValue(mockPerf);
    vi.spyOn(api, 'getQuantValidationSummary').mockResolvedValue(mockValidation);

    // 2. Empty DB (HTTP 200 empty arrays) -> renders clean empty cards with NO error banner
    const cfgSpy = vi.spyOn(api, 'getPortfolioConfigs').mockResolvedValue({ count: 0, configs: [] });
    const runsSpy = vi.spyOn(api, 'listPortfolioRuns').mockResolvedValue({ count: 0, runs: [] });

    render(<QuantLabsPage />);
    fireEvent.click(screen.getByText('Portfolio Analytics'));

    await waitFor(() => {
      expect(screen.getByText('No portfolio evaluations yet. Configure instruments above and click Run Portfolio Analysis.')).toBeInTheDocument();
      expect(screen.getByText('No saved portfolio configs yet.')).toBeInTheDocument();
    });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    // Single-fetch guard: should not double-call on initial load
    expect(cfgSpy).toHaveBeenCalledTimes(1);
    expect(runsSpy).toHaveBeenCalledTimes(1);

    // 3. Reload when API returns 404 -> displays explicit endpoint error alert instead of bare "Not Found"
    cfgSpy.mockRejectedValueOnce(new ApiError(404, 'GET', '/api/portfolio/configs', 'Not Found'));
    fireEvent.click(screen.getByText('Reload'));
    await waitFor(() => {
      const alertBox = screen.getByRole('alert');
      expect(alertBox).toHaveTextContent(/HTTP 404 Not Found/i);
      expect(alertBox).toHaveTextContent('/api/portfolio/configs');
    });

    // 4. Reload recovery (HTTP 200) clears the error banner cleanly and renders saved config + delete
    const savedCfg = {
      portfolio_id: 'pf_saved_1',
      name: 'FX Core Config',
      symbols: ['EURUSD', 'GBPUSD', 'XAUUSD', 'XAGUSD'],
      timeframe: '1h',
      optimization_method: 'risk_parity' as const,
      weights: { EURUSD: 0.25, GBPUSD: 0.25, XAUUSD: 0.25, XAGUSD: 0.25 },
      config: {
        portfolio_id: 'pf_saved_1',
        name: 'FX Core Config',
        symbols: ['EURUSD', 'GBPUSD', 'XAUUSD', 'XAGUSD'],
        timeframe: '1h',
        optimization_method: 'risk_parity' as const,
        initial_capital: 100000,
        rebalance_frequency: 'weekly' as const,
        transaction_cost_bps: 5,
        constraints: { min_weight: 0, max_weight: 0.6, risk_free_rate_annual: 0.02, covariance_shrinkage: true },
        train_ratio: 0.7,
        walk_forward_splits: 3,
        rolling_corr_window: 24,
        stress_shock: {
          shock_name: 'Configured Portfolio Shock',
          return_shocks: {},
          uniform_shock_pct: -0.05,
          volatility_multiplier: 2,
          correlation_shift: 0.35,
        },
      },
      created_at: '2026-12-06T12:00:00Z',
      updated_at: '2026-12-06T12:00:00Z',
    };
    cfgSpy.mockResolvedValue({ count: 1, configs: [savedCfg] });
    const saveSpy = vi.spyOn(api, 'savePortfolioConfig').mockResolvedValue(savedCfg);
    const delSpy = vi.spyOn(api, 'deletePortfolioConfig').mockResolvedValue({ deleted: true, portfolio_id: 'pf_saved_1' });

    fireEvent.click(screen.getByText('Reload'));
    await waitFor(() => {
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
      expect(screen.getByText('FX Core Config')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Save Config'));
    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalled();
    });

    fireEvent.click(screen.getByLabelText('Delete FX Core Config'));
    await waitFor(() => {
      expect(delSpy).toHaveBeenCalledWith('pf_saved_1');
      expect(screen.queryByText('FX Core Config')).not.toBeInTheDocument();
    });
  });

  it('validates portfolio inputs client-side and renders partial PortfolioLabView reports without crashing', () => {
    const onAnalyze = vi.fn();
    const onSave = vi.fn();
    const partialReport: PortfolioAnalysisReport = {
      run_id: 'pfr_partial',
      name: 'Partial Report',
      status: 'completed',
      created_at: '2026-12-06T12:00:00Z',
      config: {
        symbols: ['EURUSD', 'GBPUSD'],
        timeframe: '1h',
        optimization_method: 'equal_weight',
        initial_capital: 50000,
        rebalance_frequency: 'weekly',
        transaction_cost_bps: 5,
        constraints: { min_weight: 0, max_weight: 1, risk_free_rate_annual: 0.02, covariance_shrinkage: true },
        train_ratio: 0.7,
        walk_forward_splits: 3,
        rolling_corr_window: 24,
        stress_shock: { shock_name: 'S', return_shocks: {}, uniform_shock_pct: -0.05, volatility_multiplier: 2, correlation_shift: 0.35 },
      },
      data_coverage: {
        alignment_method: 'exact_timestamp_intersection',
        common_observations: 35,
        timeframe: '1h',
        span_days: 15,
        annualization_factor: 6048,
        per_instrument: [],
        warnings: [],
        survivorship_disclosure: 'Active universe disclosure.',
      },
      resolved_weights: { EURUSD: 0.5, GBPUSD: 0.5 },
      risk_metrics: {
        sample_sufficient: true,
        observations: 35,
        span_days: 15,
        annualization_factor: 6048,
        total_return_pct: 1.2,
        max_drawdown_pct: 0.8,
        max_drawdown_abs: 400,
        benchmark_note: '',
        avg_turnover_per_rebalance_pct: 0,
        cumulative_turnover_multiple: 0,
        total_transaction_costs: 0,
        cost_drag_pct: 0,
        final_equity: 50600,
      },
      equity_curve: [],
      risk_contributions: [],
      optimization_comparison: [],
      regime_performance: [],
      stress_tests: [],
      validation: null,
      methodology: {},
      limitations: [],
      warnings: [],
    };

    render(
      <PortfolioLabView
        universeInstruments={[
          { symbol: 'EURUSD', display_name: 'EUR/USD', asset_class: 'FOREX', base_currency: 'EUR', quote_currency: 'USD', aliases: [], is_active: true, is_fixed: true, provider_symbols: {}, pip_size: 0.0001, pip_decimal: 4, trading_calendar: '24x5' },
          { symbol: 'GBPUSD', display_name: 'GBP/USD', asset_class: 'FOREX', base_currency: 'GBP', quote_currency: 'USD', aliases: [], is_active: true, is_fixed: true, provider_symbols: {}, pip_size: 0.0001, pip_decimal: 4, trading_calendar: '24x5' },
        ]}
        savedConfigs={[]}
        runsList={[]}
        activeReport={partialReport}
        selectedRunId="pfr_partial"
        isLoading={false}
        isRunning={false}
        actionNotice={null}
        onSelectRun={() => {}}
        onRefresh={() => {}}
        onAnalyze={onAnalyze}
        onSaveConfig={onSave}
        onDeleteConfig={() => {}}
      />
    );

    // Preset requiring dynamic equities shows clean warning when only fixed FX are loaded
    fireEvent.click(screen.getByText('Tech Mega-Caps'));
    expect(screen.getByText(/requires dynamic universe instruments/i)).toBeInTheDocument();

    // Selecting invalid symbols / default 4 symbols when only 2 active -> shows validation error instead of calling backend
    fireEvent.click(screen.getByText('Run Portfolio Analysis'));
    expect(onAnalyze).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(/outside active universe/i);
  });

  it('renders Strategy Diagnosis ("Why Win/Lose"), Interactive Trade Explorer filtering/sorting/pagination, TradeDetailModal, and error states cleanly', async () => {
    const mockRun: BacktestRunDetail = {
      run_id: 'bt_exp_ui',
      name: 'Momentum EURUSD Attribution Test',
      status: 'completed',
      created_at: '2026-12-10T10:00:00Z',
      completed_at: '2026-12-10T10:01:00Z',
      config: {
        strategy_type: 'trend_momentum',
        strategy_version: '1.0.0',
        symbol: 'EURUSD',
        timeframe: '1h',
        parameters: { fast_period: 9, slow_period: 21 },
        execution: { initial_capital: 10000, position_size_pct: 0.25 },
        train_ratio: 0.7,
        walk_forward_splits: 2,
        run_sensitivity: false,
        run_multi_instrument_robustness: false,
        include_baseline_comparison: false,
      },
      resolved_costs: { spread_pips: 1.5, pip_size: 0.0001, slippage_pips: 0.5, commission_bps: 2.0, swap_daily_bps: 0.0 },
      data_coverage: { symbol: 'EURUSD', asset_class: 'FOREX', timeframe: '1h', clean_candles: 240, evaluated_bars: 200, span_days: 10 },
      overall_metrics: {
        sample_sufficient: true,
        total_return_pct: -1.4,
        net_profit: -140.0,
        gross_profit: 210.0,
        gross_loss: -240.0,
        total_costs: 110.0,
        cost_drag_pct: 1.1,
        max_drawdown_pct: 3.4,
        max_drawdown_abs: 340.0,
        avg_drawdown_pct: 1.1,
        ulcer_index: 1.4,
        max_drawdown_duration_bars: 25,
        num_trades: 12,
        winning_trades: 4,
        losing_trades: 8,
        win_rate_pct: 33.33,
        profit_factor: 0.62,
        sharpe_ratio: -0.45,
        sortino_ratio: -0.6,
        exposure_pct: 42.0,
        turnover_multiple: 12.0,
      },
      baseline_metrics: null,
      regime_performance: [],
      equity_curve: [
        { timestamp: '2026-12-01T00:00:00Z', equity: 10000, gross_equity: 10000, drawdown_pct: 0, drawdown_abs: 0, regime: 'TRENDING', position_dir: 0, close: 1.1 },
        { timestamp: '2026-12-10T00:00:00Z', equity: 9860, gross_equity: 9970, drawdown_pct: 1.4, drawdown_abs: 140, regime: 'RANGING', position_dir: 0, close: 1.095 },
      ],
      daily_pnl: [],
      drawdown_episodes: [],
      trades: [],
      validation: null,
      warnings: [],
      methodology: {},
      limitations: [],
    };

    const mockDiagnosis: StrategyDiagnosis = {
      run_id: 'bt_exp_ui',
      symbol: 'EURUSD',
      asset_class: 'FOREX',
      strategy_type: 'trend_momentum',
      strategy_version: '1.0.0',
      timeframe: '1h',
      generated_at: '2026-12-10T10:01:05Z',
      data_coverage: { clean_candles: 240 },
      health_status: 'Unprofitable',
      headline: 'Net unprofitable (-$140.00) over 12 trades; top measured detractor: Execution Transaction Costs.',
      pnl_attribution: {
        gross_profit_all_trades: 210,
        gross_loss_all_trades: -240,
        gross_profit_winning_trades: 210,
        gross_loss_losing_trades: -240,
        gross_total_pnl: -30,
        total_spread_cost: 65,
        total_slippage_cost: 25,
        total_commission_cost: 20,
        total_swap_cost: 0,
        total_other_costs: 0,
        total_costs: 110,
        sum_trade_net_pnl: -140,
        reported_net_profit: -140,
        reconciliation_residual: 0,
        reconciled_exactly: true,
        cost_drag_pct_of_capital: 1.1,
        cost_share_of_abs_gross_pct: 24.4,
        gross_positive_net_negative_count: 2,
        cumulative_trade_contributions: [
          { trade_id: 1, exit_timestamp: '2026-12-03T00:00:00Z', net_pnl: 85, gross_pnl: 95, total_cost: 10, cumulative_net_pnl: 85, cumulative_gross_pnl: 95, cumulative_cost: 10, outcome: 'WIN' },
          { trade_id: 2, exit_timestamp: '2026-12-05T00:00:00Z', net_pnl: -75, gross_pnl: -65, total_cost: 10, cumulative_net_pnl: 10, cumulative_gross_pnl: 30, cumulative_cost: 20, outcome: 'LOSS' },
        ],
      },
      win_loss_comparison: {
        total_trades: 12,
        winning_trades: 4,
        losing_trades: 8,
        breakeven_trades: 0,
        win_rate_pct: 33.33,
        avg_win_pnl: 52.5,
        avg_loss_pnl: -43.75,
        median_win_pnl: 48,
        median_loss_pnl: -42,
        largest_win_pnl: 85,
        largest_loss_pnl: -75,
        avg_win_loss_ratio: 1.2,
        expectancy_per_trade: -11.67,
        profit_factor: 0.62,
        max_consecutive_wins: 2,
        max_consecutive_losses: 5,
        primary_loss_drivers: ['Low win rate (33.3% across 12 trades)'],
        winning_avg_holding_bars: 9,
        losing_avg_holding_bars: 5,
        winning_avg_mfe_pct: 0.65,
        losing_avg_mfe_pct: 0.14,
        winning_avg_mae_pct: 0.18,
        losing_avg_mae_pct: 0.45,
        winning_avg_cost: 9.1,
        losing_avg_cost: 9.2,
        winning_dominant_regime: 'TRENDING',
        losing_dominant_regime: 'RANGING',
        winning_dominant_direction: 'LONG',
        losing_dominant_direction: 'SHORT',
      },
      main_drivers: [
        {
          rank: 1,
          driver_id: 'transaction_costs',
          title: 'Execution Transaction Costs (Spread + Slippage + Comm + Swap)',
          impact_usd: -110,
          impact_share_pct: 78.6,
          impact_direction: 'negative',
          supporting_trade_count: 12,
          evidence_strength: 'statistically_supported',
          description: 'Cumulative costs of $110.00 flipped 2 gross-positive trade(s) into net losses.',
        },
      ],
      regime_performance: [
        {
          segment_key: 'RANGING',
          segment_label: 'Ranging / Mean-Reverting',
          trade_count: 6,
          win_count: 1,
          loss_count: 5,
          breakeven_count: 0,
          win_rate_pct: 16.7,
          gross_pnl: -110,
          total_cost: 55,
          net_pnl: -165,
          avg_net_pnl: -27.5,
          max_drawdown_abs: 165,
          sample_sufficient: false,
          conclusion_tier: 'insufficient_sample_size',
        },
      ],
      directional_performance: [],
      exit_reason_performance: [],
      holding_bucket_performance: [],
      time_session_performance: [
        {
          segment_key: 'LONDON (07-12 UTC)',
          segment_label: 'LONDON (07-12 UTC)',
          trade_count: 7,
          win_count: 3,
          loss_count: 4,
          breakeven_count: 0,
          win_rate_pct: 42.9,
          gross_pnl: 20,
          total_cost: 60,
          net_pnl: -40,
          max_drawdown_abs: 80,
          sample_sufficient: false,
          conclusion_tier: 'insufficient_sample_size',
        },
      ],
      hour_performance: [],
      weekday_performance: [],
      month_performance: [],
      entry_exit_quality: {
        sl_exit_count: 6,
        tp_exit_count: 3,
        trailing_stop_exit_count: 1,
        reversal_exit_count: 2,
        eod_exit_count: 0,
        circuit_breaker_exit_count: 0,
        other_exit_count: 0,
        profit_giveback_trades_count: 1,
        quality_observations: ['Trend-aligned entries achieved 50.0% win rate vs 16.7% counter-trend.'],
      },
      weaknesses: [
        {
          diagnostic_id: 'excessive_trading_costs',
          name: 'Excessive Transaction Cost Drag',
          severity: 'high',
          supporting_trade_count: 12,
          total_trade_count: 12,
          measured_result: '$110.00 costs',
          comparison_baseline: '< 25% of gross price excursion magnitude',
          explanation: 'Spread and slippage materially eroded net expectancy.',
          evidence_quality: 'Accounting exact across all trades',
          sample_sufficient: true,
          conclusion_tier: 'statistically_supported',
        },
      ],
      improvement_hypotheses: [
        {
          hypothesis_id: 'hyp_1_excessive_trading_costs',
          weakness_id: 'excessive_trading_costs',
          identified_problem: 'Excessive Transaction Cost Drag: $110.00 costs',
          supporting_evidence: 'Spread and slippage materially eroded net expectancy (n=12).',
          proposed_experiment: 'Evaluate shifting from 15m to 1h signals to lower cost turnover.',
          metric_to_monitor: 'Out-of-sample cost share of gross profit & net Sharpe ratio',
          potential_trade_off: 'Fewer total trades.',
          sample_size: 12,
          research_disclaimer: 'Exploratory research hypothesis only.',
        },
      ],
      statistical_notes: ['Holm-Bonferroni adjusted across cohorts (n>=10).'],
      limitations: ['Strictly research-only simulation.'],
    };

    const mockExplorer: TradeExplorerResponse = {
      run_id: 'bt_exp_ui',
      symbol: 'EURUSD',
      strategy_type: 'trend_momentum',
      timeframe: '1h',
      total_trades: 12,
      filtered_trades: 2,
      page: 1,
      page_size: 25,
      total_pages: 2,
      trades: [
        {
          run_id: 'bt_exp_ui',
          trade_id: 1,
          symbol: 'EURUSD',
          direction: 'LONG',
          outcome: 'WIN',
          entry_timestamp: '2026-12-01T08:00:00Z',
          exit_timestamp: '2026-12-01T14:00:00Z',
          entry_price: 1.1,
          exit_price: 1.104,
          entry_fill_price: 1.1002,
          exit_fill_price: 1.1038,
          holding_bars: 6,
          holding_minutes: 360,
          gross_pnl: 95,
          total_cost: 10,
          net_pnl: 85,
          return_pct: 0.85,
          entry_regime: 'TRENDING',
          exit_regime: 'TRENDING',
          exit_reason: 'take_profit',
          exit_category: 'take_profit',
          mfe_pct: 0.48,
          mae_pct: 0.12,
          explainability_status: 'complete',
          headline_summary: 'Winning LONG (+85.00) exited via take profit',
          evidence_tags: ['TREND_ALIGNED', 'TP_REACHED'],
        },
        {
          run_id: 'bt_exp_ui',
          trade_id: 2,
          symbol: 'EURUSD',
          direction: 'SHORT',
          outcome: 'LOSS',
          entry_timestamp: '2026-12-02T10:00:00Z',
          exit_timestamp: '2026-12-02T12:00:00Z',
          entry_price: 1.102,
          exit_price: 1.105,
          entry_fill_price: 1.1018,
          exit_fill_price: 1.1052,
          holding_bars: 2,
          holding_minutes: 120,
          gross_pnl: -65,
          total_cost: 10,
          net_pnl: -75,
          return_pct: -0.75,
          entry_regime: 'RANGING',
          exit_regime: 'RANGING',
          exit_reason: 'stop_loss',
          exit_category: 'stop_loss',
          mfe_pct: null,
          mae_pct: null,
          explainability_status: 'insufficient_data',
          headline_summary: 'Insufficient data to determine the reason.',
          evidence_tags: ['INSUFFICIENT_EVIDENCE'],
        },
      ],
    };

    const mockTradeDetail: TradeExplanation = {
      run_id: 'bt_exp_ui',
      trade_id: 1,
      symbol: 'EURUSD',
      asset_class: 'FOREX',
      strategy_type: 'trend_momentum',
      strategy_version: '1.0.0',
      timeframe: '1h',
      dataset_note: 'EURUSD (FOREX) • 1h • 240 clean bars',
      direction: 'LONG',
      outcome: 'WIN',
      holding_bars: 6,
      holding_minutes: 360,
      explainability_status: 'complete',
      headline_summary: 'Winning LONG (+85.00) exited via take profit',
      evidence_tags: ['TREND_ALIGNED', 'TP_REACHED'],
      explanation_bullets: [
        'Entry was aligned with the prevailing bullish trend (ADX=29.4) under TRENDING regime.',
        'Take-profit target reached at 1.10380.',
      ],
      valid_strategy_loss_distinction: null,
      attribution: {
        run_id: 'bt_exp_ui',
        trade_id: 1,
        symbol: 'EURUSD',
        strategy_type: 'trend_momentum',
        timeframe: '1h',
        direction: 'LONG',
        gross_pnl: 95,
        spread_cost: 6,
        slippage_cost: 2,
        commission_cost: 2,
        swap_cost: 0,
        other_costs: 0,
        total_cost: 10,
        net_pnl: 85,
        return_pct: 0.85,
        cost_pct_of_notional: 0.1,
        flipped_positive_to_negative_by_costs: false,
        reconciliation_diff: 0,
        reconciled_exactly: true,
      },
      entry_evidence: {
        signal_timestamp: '2026-12-01T07:00:00Z',
        entry_timestamp: '2026-12-01T08:00:00Z',
        entry_regime: 'TRENDING',
        entry_reason: 'ema_crossover_long',
        evidence_available: true,
        evidence_source: 'simulation_snapshot',
        trend_direction: 'BULLISH',
        entry_aligned_with_trend: true,
        ma_alignment: 'BULLISH_STACK',
        adx: 29.4,
        atr: 0.0012,
        atr_norm: 0.0011,
        rsi_14: 58.2,
        bb_zscore: 1.15,
        volatility_percentile: 45,
        entry_price: 1.1,
        entry_fill_price: 1.1002,
        initial_stop_loss: 1.0975,
        initial_take_profit: 1.104,
        allocated_capital: 2500,
      },
      movement: {
        path_available: true,
        bars_observed: 3,
        expected_bars: 6,
        missing_candle_bars: 0,
        incomplete_candle_bars: 0,
        mfe_price: 1.1045,
        mae_price: 1.0992,
        mfe_abs: 102,
        mae_abs: 18,
        mfe_pct: 0.48,
        mae_pct: 0.12,
        bars_to_mfe: 2,
        bars_to_mae: 1,
        realized_vs_mfe_ratio: 0.93,
        recovered_after_adverse_move: true,
        intrabar_sequence_ambiguous: false,
      },
      exit_analysis: {
        exit_timestamp: '2026-12-01T14:00:00Z',
        exit_regime: 'TRENDING',
        exit_price: 1.104,
        exit_fill_price: 1.1038,
        raw_exit_reason: 'take_profit',
        exit_category: 'take_profit',
        trailing_stop_activated: false,
        exit_consistent_with_rules: true,
        summary_note: 'Take-profit target reached at 1.10380.',
      },
      price_path: [
        { timestamp: '2026-12-01T08:00:00Z', bar_index: 0, open: 1.1, high: 1.101, low: 1.0992, close: 1.1005, is_entry_bar: true, is_exit_bar: false },
        { timestamp: '2026-12-01T14:00:00Z', bar_index: 1, open: 1.1015, high: 1.1045, low: 1.101, close: 1.104, is_entry_bar: false, is_exit_bar: true },
      ],
    };

    const diagSpy = vi.spyOn(api, 'getBacktestDiagnostics').mockResolvedValue(mockDiagnosis);
    const tradesSpy = vi.spyOn(api, 'getBacktestTrades').mockResolvedValue(mockExplorer);
    const detailSpy = vi.spyOn(api, 'getBacktestTradeDetail').mockResolvedValue(mockTradeDetail);

    render(
      <BacktestingLabView
        universeInstruments={[]}
        strategies={[]}
        runsList={[]}
        activeRun={mockRun}
        selectedRunId="bt_exp_ui"
        isLoadingList={false}
        isLoadingRun={false}
        isRunningBacktest={false}
        actionNotice={null}
        onSelectRun={() => {}}
        onRefresh={() => {}}
        onRunBacktest={() => {}}
      />
    );

    await waitFor(() => {
      expect(diagSpy).toHaveBeenCalledWith('bt_exp_ui');
      expect(tradesSpy).toHaveBeenCalled();
    });

    // Switch to Why Win/Lose diagnosis view
    fireEvent.click(screen.getByText('Why Win/Lose'));
    await waitFor(() => {
      expect(screen.getByText(/Why Is This Strategy Winning or Losing\?/i)).toBeInTheDocument();
      expect(screen.getAllByText(/Excessive Transaction Cost Drag/i).length).toBeGreaterThanOrEqual(2);
      expect(screen.getByText(/Potential Strategy Improvements/i)).toBeInTheDocument();
      expect(screen.getByText(/PnL Reconciled/i)).toBeInTheDocument();
    });

    // Switch to Regimes & Trades -> Trade Explorer filters, sorting, pagination & detail modal
    fireEvent.click(screen.getByText('Regimes & Trades'));
    await waitFor(() => {
      expect(screen.getByText(/Interactive Explorer/i)).toBeInTheDocument();
      expect(screen.getByText(/#1/)).toBeInTheDocument();
      expect(screen.getByText(/insufficient_data/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Next'));
    fireEvent.change(screen.getByLabelText('Filter Trades by Outcome'), { target: { value: 'WIN' } });
    fireEvent.change(screen.getByLabelText('Sort Trades By'), { target: { value: 'net_pnl' } });
    await waitFor(() => {
      expect(tradesSpy).toHaveBeenCalledWith(
        'bt_exp_ui',
        expect.objectContaining({ outcome: 'WIN', sort_by: 'net_pnl' })
      );
    });
    const row1Cell = await screen.findByText('#1');

    // Click row #1 to inspect individual trade explanation modal
    fireEvent.click(row1Cell);
    await waitFor(() => {
      expect(detailSpy).toHaveBeenCalledWith('bt_exp_ui', 1);
      const modal = screen.getByRole('dialog', { name: /Trade Explanation Detail/i });
      expect(modal).toBeInTheDocument();
      expect(within(modal).getByText(/Causal Entry Evidence/i)).toBeInTheDocument();
      expect(within(modal).getByText(/Actual Historical Price Path/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByLabelText('Close trade detail modal'));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
  });
});
