import type {
  KPIs,
  Signal,
  AppHealth,
  BenchmarkSummary,
  AppConfig,
  MarketTicker,
  StockDetail,
  SupportedInstrument,
  InstrumentSummary,
  ForexInstrumentDetail,
  MarketAlert,
  AlertRule,
  IntelligenceStats,
  ForexInstrument,
  PredictionResponse,
  ForexCandleData,
  AblationAnalytics,
  PredictionPerformanceOverview,
  QuantComparisonsResponse,
  QuantAblationResponse,
  QuantPerformanceSummaryResponse,
  QuantValidationSummaryResponse,
  MarketUniverseResponse,
  UniverseRefreshStatus,
  EventBenchmarkMethodology,
  EventStudyEventsResponse,
  EventStudyOverviewResponse,
  EventWindow,
  MarketRegimeTimelineResponse,
  MarketRegimeDistributionResponse,
  ConditionalRegimeOverviewResponse,
  ConditionalRegimeEventsResponse,
  BacktestStrategyInfo,
  BacktestListItem,
  BacktestRunDetail,
  PortfolioAnalysisReport,
  PortfolioConfigRequest,
  PortfolioRunListItem,
  SavedPortfolioConfig,
} from '../types';

const API_BASE = '/api';

export class ApiError extends Error {
  status: number;
  url: string;
  method: string;
  detail: string;

  constructor(status: number, method: string, url: string, detail: string) {
    const cleanDetail = detail.trim();
    const isGenericNotFound = status === 404 && (!cleanDetail || cleanDetail.toLowerCase() === 'not found');
    const formatted = isGenericNotFound
      ? `HTTP 404 Not Found (${method} ${url}) — endpoint or resource unavailable`
      : cleanDetail
      ? `${cleanDetail} (HTTP ${status} ${method} ${url})`
      : `HTTP ${status} (${method} ${url})`;
    super(formatted);
    this.name = 'ApiError';
    this.status = status;
    this.url = url;
    this.method = method;
    this.detail = cleanDetail || `HTTP ${status}`;
  }
}

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const method = (options?.method || 'GET').toUpperCase();
  const res = await fetch(url, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });

  if (!res.ok) {
    let detail = res.statusText || '';
    try {
      const errJson = await res.json();
      if (typeof errJson?.detail === 'string') {
        detail = errJson.detail;
      } else if (Array.isArray(errJson?.detail) && errJson.detail.length > 0) {
        detail = errJson.detail.map((d: any) => d?.msg || JSON.stringify(d)).join('; ');
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, method, url, detail);
  }

  return res.json();
}

export const api = {
  getHealth: () => fetchJson<AppHealth>(`${API_BASE}/health`),

  getKPIs: () => fetchJson<KPIs>(`${API_BASE}/kpis`),

  getSignals: (params?: {
    limit?: number;
    search?: string;
    sentiment?: string;
    policy_action?: string;
    review_status?: string;
  }) => {
    const query = new URLSearchParams();
    if (params?.limit) query.set('limit', String(params.limit));
    if (params?.search) query.set('search', params.search);
    if (params?.sentiment) query.set('sentiment', params.sentiment);
    if (params?.policy_action) query.set('policy_action', params.policy_action);
    if (params?.review_status) query.set('review_status', params.review_status);
    return fetchJson<Signal[]>(`${API_BASE}/signals?${query.toString()}`);
  },

  getSignal: (id: number) => fetchJson<Signal>(`${API_BASE}/signals/${id}`),

  fetchFeed: (feedName: string, maxItems: number = 6) =>
    fetchJson<{ processed_count: number; results: any[]; message: string }>(`${API_BASE}/news/fetch`, {
      method: 'POST',
      body: JSON.stringify({ feed_name: feedName, max_items: maxItems }),
    }),

  evaluateHeadline: (headline: string, publisher: string = 'Manual Input') =>
    fetchJson<Signal>(`${API_BASE}/news/evaluate-manual`, {
      method: 'POST',
      body: JSON.stringify({ headline, publisher }),
    }),

  getReviewQueue: () => fetchJson<Signal[]>(`${API_BASE}/review-queue`),

  confirmReview: (id: number) =>
    fetchJson<{ status: string; signal_id: number; gemini_result?: any }>(`${API_BASE}/review-queue/${id}/confirm`, {
      method: 'POST',
    }),

  reclassifyReview: (id: number, newLabel: string, notes: string = '') =>
    fetchJson<{ status: string; signal_id: number; corrected_label: string }>(
      `${API_BASE}/review-queue/${id}/reclassify`,
      {
        method: 'POST',
        body: JSON.stringify({ new_label: newLabel, notes }),
      }
    ),

  dismissReview: (id: number, notes: string = '') =>
    fetchJson<{ status: string; signal_id: number }>(`${API_BASE}/review-queue/${id}/dismiss`, {
      method: 'POST',
      body: JSON.stringify({ notes }),
    }),

  getFeeds: () => fetchJson<Record<string, string>>(`${API_BASE}/feeds`),

  addFeed: (name: string, url: string) =>
    fetchJson<Record<string, string>>(`${API_BASE}/feeds`, {
      method: 'POST',
      body: JSON.stringify({ name, url }),
    }),

  deleteFeed: (name: string) =>
    fetchJson<Record<string, string>>(`${API_BASE}/feeds/${encodeURIComponent(name)}`, {
      method: 'DELETE',
    }),

  runBenchmark: (invokeLiveGemini: boolean = false) =>
    fetchJson<BenchmarkSummary>(`${API_BASE}/benchmarks/run`, {
      method: 'POST',
      body: JSON.stringify({ invoke_live_gemini: invokeLiveGemini }),
    }),

  getConfig: () => fetchJson<AppConfig>(`${API_BASE}/config`),

  updateConfig: (data: { min_confidence_threshold?: number; gemini_model_id?: string }) =>
    fetchJson<AppConfig>(`${API_BASE}/config`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  getUniverse: (refresh: boolean = false) =>
    fetchJson<MarketUniverseResponse>(`${API_BASE}/universe${refresh ? '?refresh=true' : ''}`),

  refreshUniverse: () =>
    fetchJson<MarketUniverseResponse>(`${API_BASE}/universe/refresh`, {
      method: 'POST',
    }),

  getMarketTickers: () => fetchJson<MarketTicker[]>(`${API_BASE}/market/tickers`),

  getMarketQuote: (symbol: string) =>
    fetchJson<StockDetail>(`${API_BASE}/market/quote/${encodeURIComponent(symbol)}`),

  // Market Intelligence Endpoints
  getIntelligenceTickers: () =>
    fetchJson<{
      supported_universe: SupportedInstrument[];
      instruments_summary: InstrumentSummary[];
      total_supported: number;
      universe_status?: UniverseRefreshStatus;
    }>(`${API_BASE}/intelligence/tickers`),

  getIntelligenceImpact: (params?: { limit?: number; min_level?: string }) => {
    const q = new URLSearchParams();
    if (params?.limit) q.set('limit', String(params.limit));
    if (params?.min_level) q.set('min_level', params.min_level);
    return fetchJson<{
      distribution: Record<string, number>;
      dimension_averages: Record<string, number>;
      total_analyzed: number;
      signals: Signal[];
    }>(`${API_BASE}/intelligence/impact?${q.toString()}`);
  },

  getIntelligenceNewsDetail: (articleId: number) =>
    fetchJson<Signal>(`${API_BASE}/intelligence/news/${articleId}`),

  getIntelligenceInstrumentDetail: (symbol: string) =>
    fetchJson<ForexInstrumentDetail>(`${API_BASE}/intelligence/instruments/${encodeURIComponent(symbol)}`),

  getIntelligenceAlerts: (unreadOnly: boolean = false) =>
    fetchJson<{
      rules: AlertRule[];
      alerts: MarketAlert[];
      unread_count: number;
    }>(`${API_BASE}/intelligence/alerts?unread_only=${unreadOnly}`),

  createAlertRule: (rule: {
    name: string;
    condition_type: string;
    target_value?: string | null;
    min_confidence?: number;
    enabled?: boolean;
  }) =>
    fetchJson<{ status: string; rule_id: number; rules: AlertRule[] }>(`${API_BASE}/intelligence/alerts/rules`, {
      method: 'POST',
      body: JSON.stringify(rule),
    }),

  markAlertRead: (alertId: number) =>
    fetchJson<{ status: string; alert_id: number }>(`${API_BASE}/intelligence/alerts/${alertId}/read`, {
      method: 'POST',
    }),

  reanalyzeArticleIntelligence: (articleId: number, useGemini: boolean = false) =>
    fetchJson<Signal>(`${API_BASE}/intelligence/analyze/${articleId}`, {
      method: 'POST',
      body: JSON.stringify({ use_gemini: useGemini }),
    }),

  getIntelligenceStatistics: () =>
    fetchJson<IntelligenceStats>(`${API_BASE}/intelligence/statistics`),

  // Quantitative Forex Intelligence & Price Prediction Endpoints
  getPredictionPairs: () =>
    fetchJson<ForexInstrument[]>(`${API_BASE}/prediction/pairs`),

  getForexForecast: (symbol: string, timeframe: string = '15m') =>
    fetchJson<PredictionResponse>(`${API_BASE}/prediction/forecast/${encodeURIComponent(symbol)}?timeframe=${timeframe}`),

  getForexCandles: (symbol: string, timeframe: string = '15m', count: number = 100) =>
    fetchJson<ForexCandleData[]>(`${API_BASE}/prediction/candles/${encodeURIComponent(symbol)}?timeframe=${timeframe}&count=${count}`),

  getAblationAnalytics: (symbol: string, timeframe: string = '15m') =>
    fetchJson<AblationAnalytics>(`${API_BASE}/prediction/ablation/${encodeURIComponent(symbol)}?timeframe=${timeframe}`),

  getPredictionPerformance: (symbol?: string) => {
    const q = symbol ? `?symbol=${encodeURIComponent(symbol)}` : '';
    return fetchJson<PredictionPerformanceOverview>(`${API_BASE}/prediction/performance${q}`);
  },

  // Quant Labs Suite Endpoints
  getQuantResearchExperiments: (symbol?: string, timeframe?: string) => {
    const qs = new URLSearchParams();
    if (symbol) qs.set('symbol', symbol);
    if (timeframe) qs.set('timeframe', timeframe);
    return fetchJson<{ count: number; mlflow_available: boolean; experiments: any[] }>(
      `${API_BASE}/quant/research/experiments?${qs.toString()}`
    );
  },

  runQuantResearchExperiment: (payload: {
    symbol: string;
    timeframe: string;
    experiment_mode?: 'comparison' | 'ablation' | 'both';
    ablation_model?: string;
  }) =>
    fetchJson<any>(`${API_BASE}/quant/research/experiments`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getQuantResearchComparisons: (symbol: string = 'EURUSD', timeframe: string = '15m') =>
    fetchJson<QuantComparisonsResponse>(
      `${API_BASE}/quant/research/comparisons?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}`
    ),

  getQuantResearchAblation: (symbol: string = 'EURUSD', timeframe: string = '15m') =>
    fetchJson<QuantAblationResponse>(
      `${API_BASE}/quant/research/ablation?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}`
    ),

  getQuantPerformanceSummary: () =>
    fetchJson<QuantPerformanceSummaryResponse>(`${API_BASE}/quant/performance/summary`),

  runQuantPerformanceBenchmark: (candleCount: number = 120, newsCount: number = 50) =>
    fetchJson<any>(`${API_BASE}/quant/performance/benchmark`, {
      method: 'POST',
      body: JSON.stringify({ candle_count: candleCount, news_count: newsCount }),
    }),

  getQuantValidationSummary: (symbol: string = 'EURUSD', timeframe: string = '15m') =>
    fetchJson<QuantValidationSummaryResponse>(
      `${API_BASE}/quant/validation/summary?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}`
    ),

  getQuantValidationBacktests: (params: {
    symbol: string;
    timeframe: string;
    spread_pips?: number;
    slippage_pips?: number;
    commission_bps?: number;
    swap_daily_bps?: number;
  }) => {
    const qs = new URLSearchParams({ symbol: params.symbol, timeframe: params.timeframe });
    if (params.spread_pips !== undefined) qs.set('spread_pips', String(params.spread_pips));
    if (params.slippage_pips !== undefined) qs.set('slippage_pips', String(params.slippage_pips));
    if (params.commission_bps !== undefined) qs.set('commission_bps', String(params.commission_bps));
    if (params.swap_daily_bps !== undefined) qs.set('swap_daily_bps', String(params.swap_daily_bps));
    return fetchJson<QuantValidationSummaryResponse['backtest_and_costs']>(
      `${API_BASE}/quant/validation/backtests?${qs.toString()}`
    );
  },

  // Historical News Event Study & Signal Effectiveness Endpoints
  getEventStudyOverview: (params?: {
    run_id?: string;
    symbol?: string;
    sentiment?: string;
    window?: string;
    start_date?: string;
    end_date?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.run_id) qs.set('run_id', params.run_id);
    if (params?.symbol && params.symbol !== 'ALL') qs.set('symbol', params.symbol);
    if (params?.sentiment && params.sentiment !== 'ALL') qs.set('sentiment', params.sentiment);
    if (params?.window && params.window !== 'ALL') qs.set('window', params.window);
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    const queryStr = qs.toString();
    return fetchJson<EventStudyOverviewResponse>(`${API_BASE}/event-study/overview${queryStr ? `?${queryStr}` : ''}`);
  },

  getEventStudyEvents: (params?: {
    run_id?: string;
    symbol?: string;
    sentiment?: string;
    window?: string;
    start_date?: string;
    end_date?: string;
    primary_only?: boolean;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.run_id) qs.set('run_id', params.run_id);
    if (params?.symbol && params.symbol !== 'ALL') qs.set('symbol', params.symbol);
    if (params?.sentiment && params.sentiment !== 'ALL') qs.set('sentiment', params.sentiment);
    if (params?.window && params.window !== 'ALL') qs.set('window', params.window);
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    if (params?.primary_only) qs.set('primary_only', 'true');
    if (params?.limit) qs.set('limit', String(params.limit));
    const queryStr = qs.toString();
    return fetchJson<EventStudyEventsResponse>(`${API_BASE}/event-study/events${queryStr ? `?${queryStr}` : ''}`);
  },

  runEventStudy: (payload?: {
    symbols?: string[];
    windows?: EventWindow[];
    benchmark_methodology?: EventBenchmarkMethodology;
    deduplicate_events?: boolean;
    include_inferred_tickers?: boolean;
    refresh_market_data?: boolean;
    async_mode?: boolean;
  }) =>
    fetchJson<any>(`${API_BASE}/event-study/run`, {
      method: 'POST',
      body: JSON.stringify(payload || { async_mode: true }),
    }),

  getEventStudyRunStatus: (runId: string) =>
    fetchJson<EventStudyOverviewResponse>(`${API_BASE}/event-study/runs/${encodeURIComponent(runId)}`),

  // Market Regime Detection & Conditional Signal Analysis Endpoints
  getMarketRegimeTimeline: (
    symbol: string,
    params?: {
      timeframe?: string;
      start_date?: string;
      end_date?: string;
      recalculate?: boolean;
      refresh?: boolean;
    }
  ) => {
    const qs = new URLSearchParams();
    if (params?.timeframe) qs.set('timeframe', params.timeframe);
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    if (params?.recalculate) qs.set('recalculate', 'true');
    if (params?.refresh) qs.set('refresh', 'true');
    const queryStr = qs.toString();
    return fetchJson<MarketRegimeTimelineResponse>(
      `${API_BASE}/market-regime/timeline/${encodeURIComponent(symbol)}${queryStr ? `?${queryStr}` : ''}`
    );
  },

  getMarketRegimeDistribution: (params?: {
    symbol?: string;
    timeframe?: string;
    start_date?: string;
    end_date?: string;
    recalculate?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.symbol && params.symbol !== 'ALL') qs.set('symbol', params.symbol);
    if (params?.timeframe) qs.set('timeframe', params.timeframe);
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    if (params?.recalculate) qs.set('recalculate', 'true');
    const queryStr = qs.toString();
    return fetchJson<MarketRegimeDistributionResponse>(
      `${API_BASE}/market-regime/distribution${queryStr ? `?${queryStr}` : ''}`
    );
  },

  runConditionalRegimeAnalysis: (payload?: {
    symbols?: string[];
    windows?: EventWindow[];
    regime_timeframe?: string;
    benchmark_methodology?: EventBenchmarkMethodology;
    start_date?: string;
    end_date?: string;
    async_mode?: boolean;
  }) =>
    fetchJson<any>(`${API_BASE}/market-regime/conditional/run`, {
      method: 'POST',
      body: JSON.stringify(payload || { async_mode: true }),
    }),

  getConditionalRegimeRunStatus: (runId: string) =>
    fetchJson<ConditionalRegimeOverviewResponse>(
      `${API_BASE}/market-regime/conditional/runs/${encodeURIComponent(runId)}`
    ),

  getConditionalRegimeOverview: (params?: {
    run_id?: string;
    symbol?: string;
    sentiment?: string;
    window?: string;
    regime?: string;
    start_date?: string;
    end_date?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.run_id) qs.set('run_id', params.run_id);
    if (params?.symbol && params.symbol !== 'ALL') qs.set('symbol', params.symbol);
    if (params?.sentiment && params.sentiment !== 'ALL') qs.set('sentiment', params.sentiment);
    if (params?.window && params.window !== 'ALL') qs.set('window', params.window);
    if (params?.regime && params.regime !== 'ALL') qs.set('regime', params.regime);
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    const queryStr = qs.toString();
    return fetchJson<ConditionalRegimeOverviewResponse>(
      `${API_BASE}/market-regime/conditional/overview${queryStr ? `?${queryStr}` : ''}`
    );
  },

  getConditionalRegimeEvents: (params?: {
    run_id?: string;
    symbol?: string;
    sentiment?: string;
    window?: string;
    regime?: string;
    start_date?: string;
    end_date?: string;
    primary_only?: boolean;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.run_id) qs.set('run_id', params.run_id);
    if (params?.symbol && params.symbol !== 'ALL') qs.set('symbol', params.symbol);
    if (params?.sentiment && params.sentiment !== 'ALL') qs.set('sentiment', params.sentiment);
    if (params?.window && params.window !== 'ALL') qs.set('window', params.window);
    if (params?.regime && params.regime !== 'ALL') qs.set('regime', params.regime);
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    if (params?.primary_only) qs.set('primary_only', 'true');
    if (params?.limit) qs.set('limit', String(params.limit));
    const queryStr = qs.toString();
    return fetchJson<ConditionalRegimeEventsResponse>(
      `${API_BASE}/market-regime/conditional/events${queryStr ? `?${queryStr}` : ''}`
    );
  },

  // Regime-Aware Strategy Backtesting Endpoints
  getBacktestStrategies: () =>
    fetchJson<{ count: number; strategies: BacktestStrategyInfo[] }>(`${API_BASE}/backtests/strategies`),

  listBacktests: (params?: { symbol?: string; strategy_type?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.symbol && params.symbol !== 'ALL') qs.set('symbol', params.symbol);
    if (params?.strategy_type && params.strategy_type !== 'all') qs.set('strategy_type', params.strategy_type);
    if (params?.limit) qs.set('limit', String(params.limit));
    const q = qs.toString();
    return fetchJson<{ count: number; runs: BacktestListItem[] }>(`${API_BASE}/backtests${q ? `?${q}` : ''}`);
  },

  getBacktestDetail: (runId: string) =>
    fetchJson<BacktestRunDetail>(`${API_BASE}/backtests/${encodeURIComponent(runId)}`),

  runBacktest: (payload: {
    name?: string;
    strategy_type: string;
    symbol: string;
    timeframe: string;
    start_date?: string;
    end_date?: string;
    parameters?: Record<string, any>;
    execution?: Record<string, any>;
    train_ratio?: number;
    walk_forward_splits?: number;
    run_sensitivity?: boolean;
    run_multi_instrument_robustness?: boolean;
    include_baseline_comparison?: boolean;
    refresh_market_data?: boolean;
    async_mode?: boolean;
  }) =>
    fetchJson<BacktestRunDetail>(`${API_BASE}/backtests/run`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getBacktestDiagnostics: (runId: string) =>
    fetchJson<import('../types').StrategyDiagnosis>(
      `${API_BASE}/backtests/${encodeURIComponent(runId)}/diagnostics`
    ),

  getBacktestAttribution: (runId: string) =>
    fetchJson<import('../types').BacktestAttributionResponse>(
      `${API_BASE}/backtests/${encodeURIComponent(runId)}/attribution`
    ),

  getBacktestTrades: (
    runId: string,
    params?: {
      outcome?: string;
      direction?: string;
      regime?: string;
      exit_reason?: string;
      instrument?: string;
      start_date?: string;
      end_date?: string;
      sort_by?: string;
      sort_order?: string;
      page?: number;
      page_size?: number;
    }
  ) => {
    const qs = new URLSearchParams();
    if (params?.outcome && params.outcome !== 'ALL') qs.set('outcome', params.outcome);
    if (params?.direction && params.direction !== 'ALL') qs.set('direction', params.direction);
    if (params?.regime && params.regime !== 'ALL') qs.set('regime', params.regime);
    if (params?.exit_reason && params.exit_reason !== 'all') qs.set('exit_reason', params.exit_reason);
    if (params?.instrument && params.instrument !== 'ALL') qs.set('instrument', params.instrument);
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    if (params?.sort_by) qs.set('sort_by', params.sort_by);
    if (params?.sort_order) qs.set('sort_order', params.sort_order);
    if (params?.page) qs.set('page', String(params.page));
    if (params?.page_size) qs.set('page_size', String(params.page_size));
    const q = qs.toString();
    return fetchJson<import('../types').TradeExplorerResponse>(
      `${API_BASE}/backtests/${encodeURIComponent(runId)}/trades${q ? `?${q}` : ''}`
    );
  },

  getBacktestTradeDetail: (runId: string, tradeId: number) =>
    fetchJson<import('../types').TradeExplanation>(
      `${API_BASE}/backtests/${encodeURIComponent(runId)}/trades/${tradeId}`
    ),

  explainBacktest: (runId: string, forceRefresh = false) =>
    fetchJson<{ run_id: string; status: string; trade_count: number; diagnosis: import('../types').StrategyDiagnosis }>(
      `${API_BASE}/backtests/${encodeURIComponent(runId)}/explain`,
      {
        method: 'POST',
        body: JSON.stringify({ force_refresh: forceRefresh }),
      }
    ),

  // Portfolio Construction & Risk Analytics Endpoints
  getPortfolioConfigs: (limit?: number) =>
    fetchJson<{ count: number; configs: SavedPortfolioConfig[] }>(
      `${API_BASE}/portfolio/configs${limit ? `?limit=${limit}` : ''}`
    ),

  savePortfolioConfig: (payload: PortfolioConfigRequest) =>
    fetchJson<SavedPortfolioConfig>(`${API_BASE}/portfolio/configs`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deletePortfolioConfig: (portfolioId: string) =>
    fetchJson<{ deleted: boolean; portfolio_id: string }>(
      `${API_BASE}/portfolio/configs/${encodeURIComponent(portfolioId)}`,
      { method: 'DELETE' }
    ),

  listPortfolioRuns: (limit?: number) =>
    fetchJson<{ count: number; runs: PortfolioRunListItem[] }>(
      `${API_BASE}/portfolio/runs${limit ? `?limit=${limit}` : ''}`
    ),

  getPortfolioRunDetail: (runId: string) =>
    fetchJson<PortfolioAnalysisReport>(`${API_BASE}/portfolio/runs/${encodeURIComponent(runId)}`),

  analyzePortfolio: (payload: Partial<PortfolioConfigRequest>) =>
    fetchJson<PortfolioAnalysisReport>(`${API_BASE}/portfolio/analyze`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

export const apiClient = api;
export default api;
