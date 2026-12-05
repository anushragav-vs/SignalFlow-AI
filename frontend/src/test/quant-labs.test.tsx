import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';
import { QuantLabsPage } from '../features/quant-labs/QuantLabsPage';
import { Sidebar } from '../components/layout/Sidebar';
import { api } from '../lib/api-client';
import type {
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
});
