import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  TrendingUp,
  RefreshCw,
  Clock,
  Cpu,
  Layers,
  AlertCircle,
  ShieldCheck,
  Activity,
} from 'lucide-react';
import { apiClient } from '../../lib/api-client';
import type {
  ForexInstrument,
  PredictionTimeframe,
  PredictionResponse,
  AblationAnalytics,
  PredictionPerformanceOverview,
} from '../../types';
import { ForexPairSelector } from './ForexPairSelector';
import { PredictionTimeframeBar } from './PredictionTimeframeBar';
import { ForecastSummaryCard } from './ForecastSummaryCard';
import { AblationComparisonCard } from './AblationComparisonCard';
import { InteractivePriceChart } from './InteractivePriceChart';
import { FIXED_NON_STOCK_INSTRUMENTS } from '../../lib/universe';
import { WalkForwardMetricsPanel } from './WalkForwardMetricsPanel';
import { HistoricalPredictionsLedger } from './HistoricalPredictionsLedger';

export const PricePredictionPage: React.FC = () => {
  const [instruments, setInstruments] = useState<ForexInstrument[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState<string>('EURUSD');
  const [selectedTimeframe, setSelectedTimeframe] = useState<PredictionTimeframe>('15m');

  const [forecastData, setForecastData] = useState<PredictionResponse | null>(null);
  const [ablationData, setAblationData] = useState<AblationAnalytics | null>(null);
  const [performanceData, setPerformanceData] = useState<PredictionPerformanceOverview | null>(null);

  const [isLoadingPairs, setIsLoadingPairs] = useState<boolean>(true);
  const [isLoadingForecast, setIsLoadingForecast] = useState<boolean>(true);
  const [isLoadingAnalytics, setIsLoadingAnalytics] = useState<boolean>(true);
  const [isLoadingPerformance, setIsLoadingPerformance] = useState<boolean>(true);

  const [error, setError] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);
  const [lastRefreshed, setLastRefreshed] = useState<Date>(new Date());
  const [currentTimeUTC, setCurrentTimeUTC] = useState<string>('');

  const refreshIntervalRef = useRef<number | null>(null);

  // Update live UTC clock
  useEffect(() => {
    const updateTime = () => {
      const now = new Date();
      setCurrentTimeUTC(now.toISOString().replace('T', ' ').substring(0, 19) + ' UTC');
    };
    updateTime();
    const timer = setInterval(updateTime, 1000);
    return () => clearInterval(timer);
  }, []);

  // Fetch Instruments on mount
  useEffect(() => {
    let isMounted = true;
    const fetchInstruments = async () => {
      setIsLoadingPairs(true);
      try {
        const pairs = await apiClient.getPredictionPairs();
        if (isMounted && pairs && pairs.length > 0) {
          setInstruments(pairs);
        }
      } catch (err: any) {
        console.warn('Failed to load centralized instruments from API; using fixed non-stock metadata (no fabricated prices):', err);
        if (isMounted) {
          setInstruments(
            FIXED_NON_STOCK_INSTRUMENTS.map((u) => ({
              symbol: u.symbol,
              display_name: u.display_name,
              name: u.display_name,
              base_currency: u.base_currency || '',
              quote_currency: u.quote_currency,
              exchange: u.exchange,
              pip_size: u.pip_size,
              pip_decimal: u.pip_decimal,
              asset_class: u.asset_class,
              is_fixed: true,
              is_commodity: u.asset_class === 'METAL',
              is_equity: false,
              price: null,
              change_pct_24h: null,
              timestamp: null,
              provider: null,
              data_status: 'unavailable',
            }))
          );
        }
      } finally {
        if (isMounted) setIsLoadingPairs(false);
      }
    };

    fetchInstruments();
    return () => {
      isMounted = false;
    };
  }, []);

  // Fetch Forecast for current symbol & timeframe
  const fetchForecast = useCallback(async () => {
    setIsLoadingForecast(true);
    setError(null);
    try {
      const data = await apiClient.getForexForecast(selectedSymbol, selectedTimeframe);
      setForecastData(data);
      setLastRefreshed(new Date());
    } catch (err: any) {
      console.error('Failed to fetch forecast:', err);
      setError(err?.message || 'Error generating forecast. Check backend connection.');
    } finally {
      setIsLoadingForecast(false);
    }
  }, [selectedSymbol, selectedTimeframe]);

  // Fetch Ablation Analytics & Walk-Forward Metrics
  const fetchAnalytics = useCallback(async () => {
    setIsLoadingAnalytics(true);
    try {
      const data = await apiClient.getAblationAnalytics(selectedSymbol, selectedTimeframe);
      setAblationData(data);
    } catch (err: any) {
      console.warn('Failed to load ablation analytics:', err);
    } finally {
      setIsLoadingAnalytics(false);
    }
  }, [selectedSymbol, selectedTimeframe]);

  // Fetch Performance Ledger
  const fetchPerformance = useCallback(async () => {
    setIsLoadingPerformance(true);
    try {
      const data = await apiClient.getPredictionPerformance(selectedSymbol);
      setPerformanceData(data);
    } catch (err: any) {
      console.warn('Failed to load prediction performance:', err);
    } finally {
      setIsLoadingPerformance(false);
    }
  }, [selectedSymbol]);

  // Primary data load trigger
  useEffect(() => {
    fetchForecast();
    fetchAnalytics();
    fetchPerformance();
  }, [fetchForecast, fetchAnalytics, fetchPerformance]);

  // Auto-refresh interval (every 30 seconds)
  useEffect(() => {
    if (refreshIntervalRef.current) {
      clearInterval(refreshIntervalRef.current);
      refreshIntervalRef.current = null;
    }

    if (autoRefresh) {
      refreshIntervalRef.current = window.setInterval(() => {
        fetchForecast();
        fetchPerformance();
      }, 30000);
    }

    return () => {
      if (refreshIntervalRef.current) {
        clearInterval(refreshIntervalRef.current);
      }
    };
  }, [autoRefresh, fetchForecast, fetchPerformance]);

  const handleManualRefresh = () => {
    fetchForecast();
    fetchAnalytics();
    fetchPerformance();
  };

  return (
    <div className="space-y-6 pb-12 animate-fade-in">
      {/* Top Header & Terminal Status Bar */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between pb-4 border-b border-slate-800 gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="px-2 py-0.5 rounded text-[10px] font-mono tracking-wider uppercase bg-cyan-950/80 text-cyan-400 border border-cyan-800/60 flex items-center gap-1">
              <Cpu className="w-3 h-3 text-cyan-400" />
              Strands Decider 2B + LightGBM + PyTorch NN
            </span>
            <span className="px-2 py-0.5 rounded text-[10px] font-mono tracking-wider uppercase bg-indigo-950/80 text-indigo-300 border border-indigo-800/60 flex items-center gap-1">
              <ShieldCheck className="w-3 h-3 text-indigo-400" />
              Zero-Lookahead Validated
            </span>
            {forecastData?.provider && (
              <span className="px-2 py-0.5 rounded text-[10px] font-mono tracking-wider uppercase bg-slate-900 border border-slate-700 text-slate-300 flex items-center gap-1">
                Provider: {forecastData.provider === 'twelvedata' ? 'Twelve Data' : forecastData.provider}
              </span>
            )}
            {forecastData?.data_freshness && (
              <span
                className={`px-2 py-0.5 rounded text-[10px] font-mono tracking-wider uppercase border flex items-center gap-1 ${
                  forecastData.data_freshness === 'Live'
                    ? 'bg-emerald-950/80 text-emerald-300 border-emerald-800/60'
                    : forecastData.data_freshness === 'Delayed'
                    ? 'bg-amber-950/80 text-amber-300 border-amber-800/60'
                    : 'bg-rose-950/80 text-rose-300 border-rose-800/60'
                }`}
                title={forecastData.data_freshness_detail || `Market data status: ${forecastData.data_freshness}`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${
                  forecastData.data_freshness === 'Live' ? 'bg-emerald-400 animate-pulse' : 'bg-amber-400'
                }`} />
                Status: {forecastData.data_freshness}
              </span>
            )}
          </div>
          <h1 className="font-display text-2xl md:text-3xl font-semibold text-white mt-2 tracking-tight flex items-center space-x-3">
            <TrendingUp className="w-6 h-6 text-teal-400" />
            <span>Forex Intelligence & Price Prediction Engine</span>
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Institutional forecasting combining decayed news sentiment signals, real-time market microstructure, and quantile regression intervals.
          </p>
        </div>

        {/* Controls: Clock, Refresh, Auto-refresh toggle */}
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center space-x-1.5 px-3 py-1.5 bg-white/[0.03] border border-white/[0.1] rounded-full text-xs font-mono sf-num text-slate-300">
            <Clock className="w-3.5 h-3.5 text-teal-400" />
            <span>{currentTimeUTC || 'UTC Sync'}</span>
          </div>

          <div className="flex items-center space-x-2 bg-white/[0.03] border border-white/[0.1] rounded-full px-3 py-1.5 text-xs text-slate-300">
            <label className="flex items-center space-x-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
                className="rounded border-slate-700 bg-slate-900 text-teal-500 focus:ring-0 focus:ring-offset-0 cursor-pointer"
              />
              <span className="text-[11px] font-mono">Auto 30s</span>
            </label>
          </div>

          <button
            onClick={handleManualRefresh}
            disabled={isLoadingForecast}
            className="flex items-center space-x-2 px-3.5 py-1.5 bg-teal-500/15 hover:bg-teal-500/25 text-teal-300 border border-teal-500/35 rounded-full text-xs font-medium transition-colors disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoadingForecast ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Error Banner */}
      {error && (
        <div className="bg-rose-950/40 border border-rose-800/60 rounded-xl p-4 text-xs text-rose-300 flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 text-rose-400 flex-shrink-0" />
            <span>{error}</span>
          </div>
          <button
            onClick={handleManualRefresh}
            className="px-2.5 py-1 bg-rose-900/60 hover:bg-rose-900 text-rose-200 rounded font-medium text-[11px]"
          >
            Retry
          </button>
        </div>
      )}

      {/* Target Instrument Selector Bar */}
      <ForexPairSelector
        instruments={instruments}
        selectedSymbol={selectedSymbol}
        onSelectSymbol={setSelectedSymbol}
        isLoading={isLoadingPairs}
      />

      {/* Timeframe Selector Bar */}
      <PredictionTimeframeBar
        selectedTimeframe={selectedTimeframe}
        onSelectTimeframe={setSelectedTimeframe}
        isLoading={isLoadingForecast}
      />

      {/* Primary Forecast Cards Grid: Left = Summary Card, Right = Ablation Alpha Comparison */}
      {forecastData && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
          <div className="lg:col-span-7 flex flex-col">
            <ForecastSummaryCard
              forecast={forecastData.forecast}
              isLoading={isLoadingForecast}
            />
          </div>
          <div className="lg:col-span-5 flex flex-col">
            <AblationComparisonCard
              newsForecast={forecastData.forecast}
              marketForecast={forecastData.market_only_forecast}
              ablation={forecastData.ablation}
            />
          </div>
        </div>
      )}

      {/* Interactive Candlestick & Quantile Interval Forecast Chart */}
      {forecastData && (
        <InteractivePriceChart
          candles={forecastData.candles}
          forecast={forecastData.forecast}
          isLoading={isLoadingForecast}
        />
      )}

      {/* Walk-Forward Out-Of-Sample Rolling Backtest Metrics */}
      <WalkForwardMetricsPanel
        analytics={ablationData}
        isLoading={isLoadingAnalytics}
      />

      {/* Historical Predictions Accountability Ledger (Live Audit) */}
      <HistoricalPredictionsLedger
        performance={performanceData}
        isLoading={isLoadingPerformance}
      />
    </div>
  );
};
export default PricePredictionPage;
