const API_BASE = '/api/platform';

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      msg = body.detail || body.message || msg;
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return res.json();
}

export interface ChartBar {
  time: number;
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema_fast: number | null;
  ema_slow: number | null;
  sma_fast: number | null;
  sma_slow: number | null;
  rsi_14: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_hist: number | null;
  bb_upper: number | null;
  bb_middle: number | null;
  bb_lower: number | null;
  atr_14: number | null;
  vwap: number | null;
}

export interface ChartDrawing {
  drawing_id: string;
  symbol: string;
  timeframe: string;
  drawing_type: 'horizontal_line' | 'trendline' | 'vertical_line' | 'rectangle' | 'support_resistance' | 'price_marker';
  label: string;
  color: string;
  points: Array<{ time: string; price: number }>;
  version: number;
}

export interface ChartTradeOverlay {
  source: string;
  id: string;
  direction: 'LONG' | 'SHORT';
  entry_price: number;
  exit_price?: number | null;
  stop_loss?: number | null;
  take_profit?: number | null;
  status: string;
  opened_at: string;
  closed_at?: string | null;
}

export interface ChartSeriesResponse {
  symbol: string;
  display_name: string;
  asset_class: string;
  timeframe: string;
  supported_timeframes: string[];
  data_quality: {
    total_input: number;
    clean_bars: number;
    invalid_removed: number;
    duplicates_removed: number;
    gap_count: number;
    has_reliable_volume: boolean;
    start_timestamp: string | null;
    end_timestamp: string | null;
  };
  data_disclosure: string | null;
  bars: ChartBar[];
  drawings: ChartDrawing[];
  trade_overlays: ChartTradeOverlay[];
}

export interface ScannerMatch {
  symbol: string;
  display_name: string;
  asset_class: string;
  timeframe: string;
  current_price: number | null;
  signal_direction: 'BULLISH' | 'BEARISH' | 'NEUTRAL';
  trigger_condition: string;
  condition_label: string;
  indicator_values: Record<string, number | null>;
  regime: string | null;
  signal_timestamp: string | null;
  data_freshness: string;
  score: number;
  note: string;
}

export interface RuleCondition {
  left: string;
  op: 'gt' | 'lt' | 'gte' | 'lte' | 'cross_above' | 'cross_below';
  right_field?: string | null;
  right_value?: number | null;
}

export interface StrategyDefinition {
  strategy_id: string;
  name: string;
  description: string;
  symbols: string[];
  timeframe: string;
  version: number;
  is_active: boolean;
  indicators: {
    fast_period: number;
    slow_period: number;
    rsi_period: number;
    atr_period: number;
    breakout_lookback: number;
  };
  entry_long: { logic: 'AND' | 'OR'; conditions: RuleCondition[] };
  entry_short?: { logic: 'AND' | 'OR'; conditions: RuleCondition[] } | null;
  exit_long: { logic: 'AND' | 'OR'; conditions: RuleCondition[] };
  exit_short?: { logic: 'AND' | 'OR'; conditions: RuleCondition[] } | null;
  risk: {
    stop_loss_atr_mult?: number | null;
    take_profit_atr_mult?: number | null;
    trailing_stop_atr_mult?: number | null;
    position_sizing: 'fixed_fractional' | 'volatility_scaled';
    position_size_pct: number;
    max_concurrent_positions: number;
    allowed_sessions: string[];
  };
  created_at: string;
  updated_at: string;
}

export interface PaperAccount {
  account_id: string;
  name: string;
  mode: 'PAPER_SIMULATION';
  initial_capital: number;
  balance: number;
  equity: number;
  unrealized_pnl: number;
  realized_pnl: number;
  total_costs: number;
  peak_equity: number;
  drawdown_pct: number;
  daily_pnl: number;
  gross_exposure: number;
  available_balance: number;
  open_positions_count: number;
  risk_limits: {
    max_risk_per_trade_pct: number;
    max_open_positions: number;
    daily_loss_limit_pct: number;
    max_drawdown_pct: number;
    max_exposure_pct: number;
  };
  active_strategy_ids: string[];
  status: 'active' | 'risk_halted';
}

export interface PaperPosition {
  position_id: string;
  account_id: string;
  symbol: string;
  direction: 'LONG' | 'SHORT';
  quantity: number;
  entry_price: number;
  current_price: number;
  stop_loss?: number | null;
  take_profit?: number | null;
  unrealized_pnl: number;
  realized_pnl: number;
  execution_costs: number;
  risk_exposure: number;
  strategy_id?: string | null;
  status: 'open' | 'closed';
  opened_at: string;
  closed_at?: string | null;
  close_price?: number | null;
  close_reason?: string | null;
}

export interface PaperOrder {
  order_id: string;
  symbol: string;
  side: 'BUY' | 'SELL';
  order_type: 'market' | 'limit' | 'stop';
  quantity: number;
  limit_price?: number | null;
  stop_price?: number | null;
  status: 'pending' | 'filled' | 'rejected' | 'cancelled';
  rejection_reason?: string | null;
  signal_timestamp: string;
  fill_price?: number | null;
  execution_cost: number;
}

export interface PaperExecution {
  execution_id: string;
  symbol: string;
  side: 'BUY' | 'SELL';
  quantity: number;
  raw_price: number;
  fill_price: number;
  spread_cost: number;
  slippage_cost: number;
  commission_cost: number;
  total_cost: number;
  realized_pnl: number;
  executed_at: string;
}

export interface StrategySignal {
  signal_id: string;
  symbol: string;
  direction: 'LONG' | 'SHORT' | 'NEUTRAL';
  source_type: string;
  strategy_id: string;
  strategy_name: string;
  timeframe: string;
  signal_timestamp: string;
  entry_reference_price?: number | null;
  stop_loss?: number | null;
  take_profit?: number | null;
  indicator_evidence: Record<string, any>;
  regime?: string | null;
  status: string;
}

export interface SignalAggregation {
  symbol: string;
  timeframe: string;
  total_signals: number;
  long_count: number;
  short_count: number;
  neutral_count: number;
  agreement_state: string;
  consensus_score: number;
  signals: StrategySignal[];
  disclosure: string;
}

export interface JournalEntry {
  entry_id: string;
  symbol: string;
  direction: 'LONG' | 'SHORT';
  strategy_id?: string | null;
  entry_price?: number | null;
  exit_price?: number | null;
  realized_pnl?: number | null;
  execution_costs: number;
  opened_at?: string | null;
  closed_at?: string | null;
  thesis: string;
  entry_reason: string;
  exit_reason: string;
  observations: string;
  mistakes: string;
  screenshot_url: string;
  tags: string[];
  auto_created: boolean;
  created_at: string;
}

export const platformApi = {
  getChartSeries: (symbol: string, timeframe = '1h', limit = 400) =>
    reqJson<ChartSeriesResponse>(
      `${API_BASE}/charts/${encodeURIComponent(symbol)}?timeframe=${encodeURIComponent(timeframe)}&limit=${limit}`
    ),

  createDrawing: (payload: {
    symbol: string;
    timeframe: string;
    drawing_type: ChartDrawing['drawing_type'];
    label: string;
    color: string;
    points: Array<{ time: string; price: number }>;
  }) =>
    reqJson<ChartDrawing>(`${API_BASE}/drawings`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteDrawing: (drawingId: string) =>
    reqJson<{ deleted: boolean }>(`${API_BASE}/drawings/${encodeURIComponent(drawingId)}`, {
      method: 'DELETE',
    }),

  runScan: (payload: {
    name?: string;
    timeframe: string;
    symbols?: string[];
    conditions: string[];
    rsi_oversold_level?: number;
    rsi_overbought_level?: number;
  }) =>
    reqJson<{
      scanned_at: string;
      timeframe: string;
      instruments_scanned: number;
      instruments_skipped: Array<{ symbol: string; reason: string }>;
      match_count: number;
      matches: ScannerMatch[];
      disclaimer: string;
    }>(`${API_BASE}/scanner/scan`, { method: 'POST', body: JSON.stringify(payload) }),

  saveScannerConfig: (payload: { name: string; timeframe: string; conditions: string[] }) =>
    reqJson<any>(`${API_BASE}/scanner/configs`, { method: 'POST', body: JSON.stringify(payload) }),

  listScannerConfigs: () =>
    reqJson<{ count: number; configs: any[] }>(`${API_BASE}/scanner/configs`),

  listStrategies: () =>
    reqJson<{ count: number; strategies: StrategyDefinition[] }>(`${API_BASE}/strategies`),

  createStrategy: (payload: Omit<StrategyDefinition, 'strategy_id' | 'version' | 'created_at' | 'updated_at'>) =>
    reqJson<StrategyDefinition>(`${API_BASE}/strategies`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteStrategy: (strategyId: string) =>
    reqJson<{ deleted: boolean }>(`${API_BASE}/strategies/${encodeURIComponent(strategyId)}`, {
      method: 'DELETE',
    }),

  backtestCustomStrategy: (strategyId: string, symbol: string, timeframe: string, initial_capital = 10000) =>
    reqJson<any>(`${API_BASE}/strategies/${encodeURIComponent(strategyId)}/backtest`, {
      method: 'POST',
      body: JSON.stringify({ symbol, timeframe, initial_capital }),
    }),

  listPaperAccounts: () =>
    reqJson<{ count: number; accounts: PaperAccount[] }>(`${API_BASE}/paper/accounts`),

  createPaperAccount: (payload: {
    name: string;
    initial_capital: number;
    risk_limits: PaperAccount['risk_limits'];
  }) =>
    reqJson<PaperAccount>(`${API_BASE}/paper/accounts`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getPaperAccountDetail: (accountId: string) =>
    reqJson<{
      account: PaperAccount;
      positions: PaperPosition[];
      orders: PaperOrder[];
      executions: PaperExecution[];
    }>(`${API_BASE}/paper/accounts/${encodeURIComponent(accountId)}`),

  placePaperOrder: (payload: {
    account_id: string;
    symbol: string;
    side: 'BUY' | 'SELL';
    order_type: 'market' | 'limit' | 'stop';
    quantity: number;
    limit_price?: number;
    stop_price?: number;
    stop_loss?: number;
    take_profit?: number;
    timeframe?: string;
    strategy_id?: string;
    notes?: string;
  }) =>
    reqJson<{
      order: PaperOrder;
      execution: PaperExecution | null;
      position: PaperPosition | null;
      account: PaperAccount;
    }>(`${API_BASE}/paper/orders`, { method: 'POST', body: JSON.stringify(payload) }),

  closePaperPosition: (positionId: string, reason = 'manual_close') =>
    reqJson<any>(
      `${API_BASE}/paper/positions/${encodeURIComponent(positionId)}/close?reason=${encodeURIComponent(reason)}`,
      { method: 'POST' }
    ),

  calcPositionSize: (payload: {
    account_equity: number;
    risk_pct: number;
    entry_price: number;
    stop_loss_price: number;
    take_profit_price?: number;
  }) =>
    reqJson<{
      account_equity: number;
      risk_pct: number;
      risk_amount_usd: number;
      stop_distance: number;
      stop_distance_pct: number;
      recommended_quantity: number;
      notional_exposure_usd: number;
      risk_reward_ratio: number | null;
    }>(`${API_BASE}/risk/position-size`, { method: 'POST', body: JSON.stringify(payload) }),

  listSignals: (symbol?: string, timeframe?: string) => {
    const qs = new URLSearchParams();
    if (symbol && symbol !== 'ALL') qs.set('symbol', symbol);
    if (timeframe && timeframe !== 'ALL') qs.set('timeframe', timeframe);
    const q = qs.toString();
    return reqJson<{ count: number; aggregations: SignalAggregation[]; signals: StrategySignal[] }>(
      `${API_BASE}/signals${q ? `?${q}` : ''}`
    );
  },

  generateSignals: (timeframe = '1h', symbols?: string[]) =>
    reqJson<{
      new_signals_created: number;
      total_signals: number;
      aggregations: SignalAggregation[];
      signals: StrategySignal[];
    }>(`${API_BASE}/signals/generate`, {
      method: 'POST',
      body: JSON.stringify({ timeframe, symbols }),
    }),

  listJournal: (symbol?: string, strategy_id?: string) => {
    const qs = new URLSearchParams();
    if (symbol && symbol !== 'ALL') qs.set('symbol', symbol);
    if (strategy_id && strategy_id !== 'all') qs.set('strategy_id', strategy_id);
    const q = qs.toString();
    return reqJson<{ count: number; analytics: any; entries: JournalEntry[] }>(
      `${API_BASE}/journal${q ? `?${q}` : ''}`
    );
  },

  createJournalEntry: (payload: Partial<JournalEntry>) =>
    reqJson<JournalEntry>(`${API_BASE}/journal`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateJournalEntry: (entryId: string, payload: Partial<JournalEntry>) =>
    reqJson<JournalEntry>(`${API_BASE}/journal/${encodeURIComponent(entryId)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
};
