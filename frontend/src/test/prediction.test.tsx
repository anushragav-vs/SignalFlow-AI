import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';
import { ForexPairSelector } from '../features/prediction/ForexPairSelector';
import { PredictionTimeframeBar } from '../features/prediction/PredictionTimeframeBar';
import { ForecastSummaryCard } from '../features/prediction/ForecastSummaryCard';
import { AblationComparisonCard } from '../features/prediction/AblationComparisonCard';
import { WalkForwardMetricsPanel } from '../features/prediction/WalkForwardMetricsPanel';
import { HistoricalPredictionsLedger } from '../features/prediction/HistoricalPredictionsLedger';
import { PricePredictionPage } from '../features/prediction/PricePredictionPage';
import type {
  ForexInstrument,
  ForexPredictionResult,
  AblationAnalytics,
  PredictionPerformanceOverview,
} from '../types';
import { apiClient } from '../lib/api-client';

const mockInstruments: ForexInstrument[] = [
  {
    symbol: 'EUR/USD',
    name: 'Euro / US Dollar',
    base_currency: 'EUR',
    quote_currency: 'USD',
    pip_size: 0.0001,
    asset_class: 'forex',
    is_commodity: false,
    price: 1.09682,
    change_pct_24h: 0.15,
    timestamp: '2026-11-22T12:00:00Z',
    provider: 'twelve_data',
  },
  {
    symbol: 'GBP/USD',
    name: 'British Pound / US Dollar',
    base_currency: 'GBP',
    quote_currency: 'USD',
    pip_size: 0.0001,
    asset_class: 'forex',
    is_commodity: false,
    price: 1.2985,
    change_pct_24h: -0.25,
    timestamp: '2026-11-22T12:00:00Z',
    provider: 'twelve_data',
  },
  {
    symbol: 'XAU/USD',
    name: 'Gold / US Dollar',
    base_currency: 'XAU',
    quote_currency: 'USD',
    pip_size: 0.01,
    asset_class: 'commodity',
    is_commodity: true,
    price: 3537.28,
    change_pct_24h: 0.95,
    timestamp: '2026-11-22T12:00:00Z',
    provider: 'twelve_data',
  },
];

const mockForecast: ForexPredictionResult = {
  symbol: 'EUR/USD',
  timeframe: '15m',
  timestamp: '2026-11-22T12:00:00Z',
  current_price: 1.09682,
  direction: 'Bullish',
  direction_probabilities: {
    Bullish: 0.65,
    Bearish: 0.20,
    Sideways: 0.15,
  },
  confidence: 0.65,
  expected_return: 0.00185,
  expected_return_pct: 0.185,
  target_price: 1.09885,
  quantile_10: 1.09550,
  quantile_50: 1.09885,
  quantile_90: 1.10120,
  target_price_lower: 1.09550,
  target_price_upper: 1.10120,
  model_name: 'ForexPredictionEnsemble',
  is_news_aware: true,
  features_count: 40,
};

const mockMarketOnlyForecast: ForexPredictionResult = {
  ...mockForecast,
  direction: 'Sideways',
  direction_probabilities: { Bullish: 0.38, Bearish: 0.32, Sideways: 0.30 },
  confidence: 0.38,
  expected_return: 0.0002,
  expected_return_pct: 0.02,
  target_price: 1.09704,
  is_news_aware: false,
  features_count: 31,
};

const mockAnalytics: AblationAnalytics = {
  status: 'success',
  symbol: 'EUR/USD',
  timeframe: '15m',
  samples_evaluated: 150,
  news_aware: {
    mae: 0.00175,
    rmse: 0.00245,
    correlation: 0.165,
    directional_accuracy: 0.628,
    precision_macro: 0.622,
    recall_macro: 0.630,
    f1_macro: 0.626,
    brier_score: 0.375,
    picp: 0.832,
    mpiw: 0.0058,
  },
  market_only: {
    mae: 0.00238,
    rmse: 0.00332,
    correlation: 0.058,
    directional_accuracy: 0.531,
    precision_macro: 0.525,
    recall_macro: 0.529,
    f1_macro: 0.527,
    brier_score: 0.452,
    picp: 0.775,
    mpiw: 0.0069,
  },
  comparative_lift: {
    directional_accuracy_lift_pct: 9.7,
    mae_reduction_pct: 26.5,
    information_coefficient_lift: 0.107,
    brier_score_improvement: 0.077,
    sentiment_alpha_confirmed: true,
  },
};

const mockPerformance: PredictionPerformanceOverview = {
  scorecard: {
    total_predictions_logged: 4,
    settled_predictions_count: 3,
    pending_predictions_count: 1,
    live_directional_accuracy_pct: 66.7,
    live_interval_coverage_pct: 100.0,
  },
  recent_predictions: [
    {
      id: 1,
      symbol: 'EUR/USD',
      timeframe: '15m',
      prediction_timestamp: '2026-11-22T10:00:00Z',
      horizon_timestamp: '2026-11-22T10:15:00Z',
      current_price: 1.09600,
      predicted_direction: 'Bullish',
      predicted_return: 0.0012,
      predicted_target_price: 1.09732,
      quantile_10: 1.09500,
      quantile_90: 1.09850,
      realized_price: 1.09710,
      realized_return: 0.0010,
      realized_direction: 'Bullish',
      is_direction_correct: true,
      is_within_interval: true,
      is_settled: true,
      is_news_aware: true,
    },
    {
      id: 2,
      symbol: 'GBP/USD',
      timeframe: '1h',
      prediction_timestamp: '2026-11-22T09:00:00Z',
      horizon_timestamp: '2026-11-22T10:00:00Z',
      current_price: 1.29800,
      predicted_direction: 'Bearish',
      predicted_return: -0.0015,
      predicted_target_price: 1.29605,
      quantile_10: 1.29400,
      quantile_90: 1.29950,
      realized_price: 1.29620,
      realized_return: -0.00138,
      realized_direction: 'Bearish',
      is_direction_correct: true,
      is_within_interval: true,
      is_settled: true,
      is_news_aware: true,
    },
    {
      id: 3,
      symbol: 'EUR/USD',
      timeframe: '15m',
      prediction_timestamp: '2026-11-22T11:00:00Z',
      horizon_timestamp: '2026-11-22T11:15:00Z',
      current_price: 1.09700,
      predicted_direction: 'Bullish',
      predicted_return: 0.0009,
      predicted_target_price: 1.09799,
      quantile_10: 1.09620,
      quantile_90: 1.09910,
      realized_price: 1.09650,
      realized_return: -0.00045,
      realized_direction: 'Bearish',
      is_direction_correct: false,
      is_within_interval: true,
      is_settled: true,
      is_news_aware: true,
    },
    {
      id: 4,
      symbol: 'EUR/USD',
      timeframe: '15m',
      prediction_timestamp: '2026-11-22T12:00:00Z',
      horizon_timestamp: '2026-11-22T12:15:00Z',
      current_price: 1.09682,
      predicted_direction: 'Bullish',
      predicted_return: 0.00185,
      predicted_target_price: 1.09885,
      quantile_10: 1.09550,
      quantile_90: 1.10120,
      realized_price: null,
      realized_return: null,
      realized_direction: null,
      is_direction_correct: null,
      is_within_interval: null,
      is_settled: false,
      is_news_aware: true,
    },
  ],
};

describe('SignalFlow AI - Quantitative Price Prediction Frontend Tests', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders ForexPairSelector and fires callback when a pair is clicked', () => {
    const handleSelect = vi.fn();
    render(
      <ForexPairSelector
        instruments={mockInstruments}
        selectedSymbol="EUR/USD"
        onSelectSymbol={handleSelect}
      />
    );

    expect(screen.getByText('EUR/USD')).toBeInTheDocument();
    expect(screen.getByText('GBP/USD')).toBeInTheDocument();
    expect(screen.getByText('XAU/USD')).toBeInTheDocument();

    // Clicking GBP/USD triggers callback
    fireEvent.click(screen.getByText('GBP/USD'));
    expect(handleSelect).toHaveBeenCalledWith('GBP/USD');
  });

  it('renders PredictionTimeframeBar and handles intraday & swing selections', () => {
    const handleSelectTf = vi.fn();
    render(
      <PredictionTimeframeBar
        selectedTimeframe="15m"
        onSelectTimeframe={handleSelectTf}
      />
    );

    expect(screen.getByText('15M')).toBeInTheDocument();
    expect(screen.getByText('1H')).toBeInTheDocument();
    expect(screen.getByText('4H')).toBeInTheDocument();
    expect(screen.getByText('1D')).toBeInTheDocument();
    expect(screen.getByText('1W')).toBeInTheDocument();

    fireEvent.click(screen.getByText('4H'));
    expect(handleSelectTf).toHaveBeenCalledWith('4h');
  });

  it('renders ForecastSummaryCard with direction, target price, and probability distribution', () => {
    render(<ForecastSummaryCard forecast={mockForecast} />);

    expect(screen.getByText('Bullish')).toBeInTheDocument();
    expect(screen.getByText('1.09885')).toBeInTheDocument();
    expect(screen.getByText('+0.185%')).toBeInTheDocument();
    expect(screen.getByText(/65\.0%/)).toBeInTheDocument();
    expect(screen.getByText(/Features \(Decider 2B \+ Gemini \+ Technicals\)/)).toBeInTheDocument();
  });

  it('renders AblationComparisonCard showing sentiment alpha lift and model agreement', () => {
    render(
      <AblationComparisonCard
        newsForecast={mockForecast}
        marketForecast={mockMarketOnlyForecast}
        ablation={{
          return_delta_pct: 0.165,
          confidence_delta: 0.27,
          models_agree: false,
          sentiment_bias: 'Bullish Sentiment Alpha Boost',
        }}
      />
    );

    expect(screen.getByText(/Sentiment Divergence/i)).toBeInTheDocument();
    expect(screen.getByText(/News-Aware Model/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Market-Only Baseline/i).length).toBeGreaterThan(0);
  });

  it('renders WalkForwardMetricsPanel with rigorous out-of-sample metrics', () => {
    render(<WalkForwardMetricsPanel analytics={mockAnalytics} />);

    expect(screen.getByText('Walk-Forward Out-Of-Sample Evaluation')).toBeInTheDocument();
    expect(screen.getByText('62.8%')).toBeInTheDocument(); // Directional accuracy
    expect(screen.getByText('+0.165')).toBeInTheDocument(); // Information coefficient
    expect(screen.getAllByText('83.2%').length).toBeGreaterThan(0); // PICP coverage
    expect(screen.getByText(/Sentiment Alpha Confirmed/i)).toBeInTheDocument();
  });

  it('renders HistoricalPredictionsLedger with accountability audit and filtering', () => {
    render(<HistoricalPredictionsLedger performance={mockPerformance} />);

    expect(screen.getByText('Live Prediction Accountability Ledger')).toBeInTheDocument();
    expect(screen.getByText('Date (UTC)')).toBeInTheDocument();
    expect(screen.getByText('Time (UTC)')).toBeInTheDocument();
    expect(screen.getByText(/Low Sample Size/i)).toBeInTheDocument();
    expect(screen.getByText('66.7%')).toBeInTheDocument(); // Settled accuracy
    expect(screen.getByText('100.0%')).toBeInTheDocument(); // Interval coverage

    // Check WIN/LOSS badges
    expect(screen.getAllByText('WIN').length).toBe(2);
    expect(screen.getByText('LOSS')).toBeInTheDocument();

    // Check pending settlement indicator
    expect(screen.getByText('Pending settlement')).toBeInTheDocument();

    // Check filtering
    fireEvent.click(screen.getByText(/Settled \(3\)/));
    expect(screen.queryByText('Pending settlement')).not.toBeInTheDocument();
  });

  it('mounts PricePredictionPage and loads initial data without crashing', async () => {
    vi.spyOn(apiClient, 'getPredictionPairs').mockResolvedValue(mockInstruments);
    vi.spyOn(apiClient, 'getForexForecast').mockResolvedValue({
      symbol: 'EUR/USD',
      timeframe: '15m',
      timestamp: '2026-11-22T12:00:00Z',
      current_price: 1.09682,
      forecast: mockForecast,
      market_only_forecast: mockMarketOnlyForecast,
      ablation: {
        return_delta_pct: 0.165,
        confidence_delta: 0.27,
        models_agree: false,
        sentiment_bias: 'Bullish Alpha',
      },
      top_features: { rsi_14: 58.2, sentiment_decayed_6h: 0.65 },
      candles: [
        {
          symbol: 'EUR/USD',
          timeframe: '15m',
          timestamp: '2026-11-22T11:45:00Z',
          open: 1.0960,
          high: 1.0970,
          low: 1.0958,
          close: 1.09682,
          volume: 1200,
          is_complete: true,
          provider: 'twelve_data',
        },
      ],
    });
    vi.spyOn(apiClient, 'getAblationAnalytics').mockResolvedValue(mockAnalytics);
    vi.spyOn(apiClient, 'getPredictionPerformance').mockResolvedValue(mockPerformance);

    render(<PricePredictionPage />);

    expect(screen.getByText(/Forex Intelligence & Price Prediction Engine/i)).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('EUR/USD Price Settlement Target')).toBeInTheDocument();
    });
  });
});
