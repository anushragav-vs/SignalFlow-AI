import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowUpDown,
  BarChart3,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Compass,
  FlaskConical,
  Layers,
  ListChecks,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type {
  BacktestListItem,
  BacktestRunDetail,
  BacktestSizingMode,
  BacktestStrategyInfo,
  BacktestStrategyType,
  MarketRegimeType,
  RegimeTimeframe,
  StrategyDiagnosis,
  TradeExplanation,
  TradeExplorerResponse,
  UniverseInstrument,
} from '../../types';
import { apiClient } from '../../lib/api-client';
import { StrategyDiagnosisPanel } from './StrategyDiagnosisPanel';
import { TradeDetailModal } from './TradeDetailModal';

interface BacktestingLabViewProps {
  universeInstruments: UniverseInstrument[];
  strategies: BacktestStrategyInfo[];
  runsList: BacktestListItem[];
  activeRun: BacktestRunDetail | null;
  selectedRunId: string | null;
  isLoadingList: boolean;
  isLoadingRun: boolean;
  isRunningBacktest: boolean;
  actionNotice: string | null;
  onSelectRun: (runId: string) => void;
  onRefresh: () => void;
  onRunBacktest: (payload: {
    name?: string;
    strategy_type: BacktestStrategyType;
    symbol: string;
    timeframe: RegimeTimeframe;
    start_date?: string;
    end_date?: string;
    parameters: Record<string, any>;
    execution: Record<string, any>;
    train_ratio: number;
    walk_forward_splits: number;
    run_sensitivity: boolean;
    run_multi_instrument_robustness: boolean;
    include_baseline_comparison: boolean;
    async_mode: boolean;
  }) => void;
}

type SubTab = 'summary' | 'diagnosis' | 'regimes-trades' | 'validation';

const TIMEFRAMES: RegimeTimeframe[] = ['5m', '15m', '1h', '4h', '1D'];
const REGIME_OPTIONS: Array<{ key: MarketRegimeType; label: string }> = [
  { key: 'TRENDING', label: 'Trending' },
  { key: 'RANGING', label: 'Ranging' },
  { key: 'HIGH_VOLATILITY', label: 'High Vol' },
  { key: 'LOW_VOLATILITY', label: 'Low Vol' },
];

function fmtMoney(val: number | null | undefined, showSign: boolean = false): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  const sign = val > 0 && showSign ? '+' : val < 0 ? '-' : '';
  return `${sign}$${Math.abs(val).toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}

function fmtPct(val: number | null | undefined, digits: number = 2, showSign: boolean = true): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  const sign = val > 0 && showSign ? '+' : '';
  return `${sign}${val.toFixed(digits)}%`;
}

function fmtNum(val: number | null | undefined, digits: number = 2): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  return val.toFixed(digits);
}

function MiniSparkline({ points, positive }: { points: number[]; positive: boolean }) {
  if (!points || points.length < 2) {
    return <div className="w-16 h-6 rounded bg-slate-900/60 border border-slate-800/80" />;
  }
  const min = Math.min(...points);
  const max = Math.max(...points);
  const range = max - min || 1;
  const w = 64;
  const h = 24;
  const coords = points.map((p, idx) => {
    const x = (idx / (points.length - 1)) * w;
    const y = h - 2 - ((p - min) / range) * (h - 4);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  return (
    <svg width={w} height={h} className="shrink-0 overflow-visible">
      <polyline
        fill="none"
        stroke={positive ? '#10b981' : '#f43f5e'}
        strokeWidth="1.6"
        points={coords.join(' ')}
      />
    </svg>
  );
}

export const BacktestingLabView: React.FC<BacktestingLabViewProps> = ({
  universeInstruments,
  strategies,
  runsList,
  activeRun,
  selectedRunId,
  isLoadingList,
  isLoadingRun,
  isRunningBacktest,
  actionNotice,
  onSelectRun,
  onRefresh,
  onRunBacktest,
}) => {
  const [subTab, setSubTab] = useState<SubTab>('summary');
  const [showConfigDrawer, setShowConfigDrawer] = useState<boolean>(runsList.length === 0);

  // Backtest configuration state
  const [runName, setRunName] = useState<string>('');
  const [strategyType, setStrategyType] = useState<BacktestStrategyType>('regime_adaptive');
  const [symbol, setSymbol] = useState<string>('EURUSD');
  const [timeframe, setTimeframe] = useState<RegimeTimeframe>('15m');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');

  // Execution & risk controls
  const [initialCapital, setInitialCapital] = useState<number>(10000);
  const [positionSizePct, setPositionSizePct] = useState<number>(25);
  const [sizingMode, setSizingMode] = useState<BacktestSizingMode>('fixed_fractional');
  const [spreadPips, setSpreadPips] = useState<string>('');
  const [slippagePips, setSlippagePips] = useState<string>('');
  const [commissionBps, setCommissionBps] = useState<string>('');
  const [maxDdLimitPct, setMaxDdLimitPct] = useState<string>('');
  const [allowShort, setAllowShort] = useState<boolean>(true);

  // Strategy & validation parameters
  const [fastPeriod, setFastPeriod] = useState<number>(9);
  const [slowPeriod, setSlowPeriod] = useState<number>(21);
  const [adxMin, setAdxMin] = useState<number>(20);
  const [atrStopMult, setAtrStopMult] = useState<number>(2.0);
  const [atrTpMult, setAtrTpMult] = useState<number>(3.0);
  const [allowedRegimes, setAllowedRegimes] = useState<MarketRegimeType[]>([]);
  const [trainRatio, setTrainRatio] = useState<number>(0.7);
  const [wfSplits, setWfSplits] = useState<number>(3);
  const [runMultiInstrument, setRunMultiInstrument] = useState<boolean>(false);

  // Chart series toggles (inspired by reference image strip)
  const [showBaseline, setShowBaseline] = useState<boolean>(true);
  const [showDrawdownBand, setShowDrawdownBand] = useState<boolean>(true);

  // Explainability & Interactive Trade Explorer state
  const [diagnosis, setDiagnosis] = useState<StrategyDiagnosis | null>(null);
  const [isLoadingDiag, setIsLoadingDiag] = useState<boolean>(false);
  const [diagError, setDiagError] = useState<string | null>(null);

  const [tradeOutcomeFilter, setTradeOutcomeFilter] = useState<string>('ALL');
  const [tradeDirectionFilter, setTradeDirectionFilter] = useState<string>('ALL');
  const [tradeRegimeFilter, setTradeRegimeFilter] = useState<string>('ALL');
  const [tradeExitFilter, setTradeExitFilter] = useState<string>('all');
  const [tradeStartDate, setTradeStartDate] = useState<string>('');
  const [tradeEndDate, setTradeEndDate] = useState<string>('');
  const [tradeSortBy, setTradeSortBy] = useState<string>('entry_time');
  const [tradeSortOrder, setTradeSortOrder] = useState<'asc' | 'desc'>('asc');
  const [tradePage, setTradePage] = useState<number>(1);

  const [explorerResp, setExplorerResp] = useState<TradeExplorerResponse | null>(null);
  const [isLoadingExplorer, setIsLoadingExplorer] = useState<boolean>(false);
  const [explorerError, setExplorerError] = useState<string | null>(null);

  const [selectedTradeDetail, setSelectedTradeDetail] = useState<TradeExplanation | null>(null);
  const [isLoadingTradeDetail, setIsLoadingTradeDetail] = useState<boolean>(false);
  const [tradeDetailError, setTradeDetailError] = useState<string | null>(null);

  useEffect(() => {
    setTradePage(1);
  }, [
    activeRun?.run_id,
    tradeOutcomeFilter,
    tradeDirectionFilter,
    tradeRegimeFilter,
    tradeExitFilter,
    tradeStartDate,
    tradeEndDate,
    tradeSortBy,
    tradeSortOrder,
  ]);

  useEffect(() => {
    const runId = activeRun?.run_id;
    if (!runId || activeRun?.status !== 'completed') {
      setDiagnosis(null);
      setDiagError(null);
      return;
    }
    let cancelled = false;
    setIsLoadingDiag(true);
    setDiagError(null);
    apiClient
      .getBacktestDiagnostics(runId)
      .then((res) => {
        if (!cancelled) setDiagnosis(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setDiagnosis(null);
          setDiagError(err instanceof Error ? err.message : 'Unable to fetch diagnostics');
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoadingDiag(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeRun?.run_id, activeRun?.status]);

  useEffect(() => {
    const runId = activeRun?.run_id;
    if (!runId || activeRun?.status !== 'completed') {
      setExplorerResp(null);
      setExplorerError(null);
      return;
    }
    let cancelled = false;
    setIsLoadingExplorer(true);
    setExplorerError(null);
    apiClient
      .getBacktestTrades(runId, {
        outcome: tradeOutcomeFilter,
        direction: tradeDirectionFilter,
        regime: tradeRegimeFilter,
        exit_reason: tradeExitFilter,
        start_date: tradeStartDate || undefined,
        end_date: tradeEndDate || undefined,
        sort_by: tradeSortBy,
        sort_order: tradeSortOrder,
        page: tradePage,
        page_size: 25,
      })
      .then((res) => {
        if (!cancelled) setExplorerResp(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setExplorerResp(null);
          setExplorerError(err instanceof Error ? err.message : 'Unable to fetch trade explorer');
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoadingExplorer(false);
      });
    return () => {
      cancelled = true;
    };
  }, [
    activeRun?.run_id,
    activeRun?.status,
    tradeOutcomeFilter,
    tradeDirectionFilter,
    tradeRegimeFilter,
    tradeExitFilter,
    tradeStartDate,
    tradeEndDate,
    tradeSortBy,
    tradeSortOrder,
    tradePage,
  ]);

  const handleRefreshExplain = async () => {
    if (!activeRun?.run_id) return;
    setIsLoadingDiag(true);
    setDiagError(null);
    try {
      const res = await apiClient.explainBacktest(activeRun.run_id, true);
      setDiagnosis(res.diagnosis);
    } catch (err) {
      setDiagError(err instanceof Error ? err.message : 'Recomputation failed');
    } finally {
      setIsLoadingDiag(false);
    }
  };

  const handleInspectTrade = async (tradeId: number) => {
    if (!activeRun?.run_id) return;
    setSelectedTradeDetail(null);
    setTradeDetailError(null);
    setIsLoadingTradeDetail(true);
    try {
      const detail = await apiClient.getBacktestTradeDetail(activeRun.run_id, tradeId);
      setSelectedTradeDetail(detail);
    } catch (err) {
      setTradeDetailError(err instanceof Error ? err.message : `Unable to load trade #${tradeId}`);
    } finally {
      setIsLoadingTradeDetail(false);
    }
  };

  const toggleAllowedRegime = (reg: MarketRegimeType) => {
    setAllowedRegimes((prev) => (prev.includes(reg) ? prev.filter((r) => r !== reg) : [...prev, reg]));
  };

  const handleLaunch = () => {
    onRunBacktest({
      name: runName.trim() || undefined,
      strategy_type: strategyType,
      symbol,
      timeframe,
      start_date: startDate || undefined,
      end_date: endDate || undefined,
      parameters: {
        fast_period: fastPeriod,
        slow_period: slowPeriod,
        adx_min: adxMin,
        atr_stop_mult: atrStopMult,
        atr_take_profit_mult: atrTpMult,
        allowed_regimes: allowedRegimes.length > 0 ? allowedRegimes : null,
      },
      execution: {
        initial_capital: initialCapital,
        position_size_pct: positionSizePct / 100.0,
        sizing_mode: sizingMode,
        spread_pips: spreadPips !== '' ? Number(spreadPips) : null,
        slippage_pips: slippagePips !== '' ? Number(slippagePips) : null,
        commission_bps: commissionBps !== '' ? Number(commissionBps) : null,
        max_drawdown_limit_pct: maxDdLimitPct !== '' ? Number(maxDdLimitPct) : null,
        allow_short: allowShort,
      },
      train_ratio: trainRatio,
      walk_forward_splits: wfSplits,
      run_sensitivity: true,
      run_multi_instrument_robustness: runMultiInstrument,
      include_baseline_comparison: true,
      async_mode: true,
    });
    setShowConfigDrawer(false);
  };

  const chartSeries = useMemo(() => {
    const raw = activeRun?.equity_curve || [];
    if (raw.length <= 250) return raw;
    const step = Math.ceil(raw.length / 250);
    return raw.filter((_, idx) => idx % step === 0 || idx === raw.length - 1);
  }, [activeRun]);

  const filteredTrades = useMemo(() => {
    const list = activeRun?.trades || [];
    if (tradeRegimeFilter === 'ALL') return list;
    return list.filter((t) => t.entry_regime === tradeRegimeFilter);
  }, [activeRun, tradeRegimeFilter]);

  const m = activeRun?.overall_metrics;

  return (
    <div className="space-y-4">
      {/* Top Action & Configuration Drawer Toggle */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 p-3.5 rounded-xl bg-[#090f1d] border border-[#16233b]">
        <div>
          <div className="flex items-center gap-2">
            <FlaskConical className="w-4 h-4 text-amber-400" />
            <h2 className="text-sm font-bold text-white">
              Regime-Aware Strategy Backtesting Terminal
            </h2>
            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-950/50 border border-amber-700/50 text-amber-300">
              Research Only • Causal Bar-Open Fills
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Evaluates configurable strategies across TRENDING, RANGING, HIGH_VOLATILITY, and LOW_VOLATILITY regimes with realistic execution friction and train/test isolation.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setShowConfigDrawer((v) => !v)}
            className="px-3 py-1.5 rounded-lg bg-[#0d1627] hover:bg-slate-800 border border-[#1d3158] text-xs font-mono text-amber-300 flex items-center gap-1.5 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>{showConfigDrawer ? 'Hide Config' : 'Configure Backtest'}</span>
          </button>

          <button
            onClick={onRefresh}
            disabled={isLoadingList || isLoadingRun}
            className="px-3 py-1.5 rounded-lg bg-[#0d1627] hover:bg-slate-800 border border-[#16233b] text-xs text-slate-200 flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoadingList || isLoadingRun ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>

          <button
            onClick={handleLaunch}
            disabled={isRunningBacktest}
            className="px-3.5 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            <span>{isRunningBacktest ? 'Running Backtest...' : 'Run Backtest'}</span>
          </button>
        </div>
      </div>

      {actionNotice && (
        <div className="px-3.5 py-2 rounded-lg bg-amber-950/35 border border-amber-700/50 text-xs font-mono text-amber-200">
          {actionNotice}
        </div>
      )}

      {/* Collapsible Strategy & Execution Configuration Studio */}
      {showConfigDrawer && (
        <div className="p-4 rounded-xl bg-[#090f1d] border border-amber-500/30 space-y-4">
          <div className="text-xs font-mono uppercase tracking-wider text-amber-300">
            Backtest Specification, Execution Costs &amp; Validation Controls
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs font-mono">
            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Run Label (optional)</label>
              <input
                type="text"
                placeholder="e.g. adaptive_eurusd_15m"
                value={runName}
                onChange={(e) => setRunName(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
              />
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Strategy</label>
              <select
                aria-label="Backtest Strategy"
                value={strategyType}
                onChange={(e) => setStrategyType(e.target.value as BacktestStrategyType)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
              >
                {strategies.length > 0 ? (
                  strategies.map((s) => (
                    <option key={s.strategy_type} value={s.strategy_type}>
                      {s.display_name}
                    </option>
                  ))
                ) : (
                  <>
                    <option value="regime_adaptive">Regime-Adaptive Switcher</option>
                    <option value="trend_momentum">Trend Momentum (EMA + ADX)</option>
                    <option value="mean_reversion">Mean Reversion (Z-Score + RSI)</option>
                    <option value="volatility_breakout">Volatility Breakout (Channel + ATR)</option>
                    <option value="buy_and_hold_baseline">Buy &amp; Hold Baseline</option>
                  </>
                )}
              </select>
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Universe Instrument</label>
              <select
                aria-label="Backtest Instrument"
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
              >
                {universeInstruments.map((inst) => (
                  <option key={inst.symbol} value={inst.symbol}>
                    {inst.symbol} — {inst.company_name || inst.display_name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Timeframe</label>
              <select
                aria-label="Backtest Timeframe"
                value={timeframe}
                onChange={(e) => setTimeframe(e.target.value as RegimeTimeframe)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
              >
                {TIMEFRAMES.map((tf) => (
                  <option key={tf} value={tf}>
                    {tf}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Start Date (UTC)</label>
              <input
                type="date"
                aria-label="Backtest Start Date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
              />
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">End Date (UTC)</label>
              <input
                type="date"
                aria-label="Backtest End Date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
              />
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Initial Capital ($)</label>
              <input
                type="number"
                aria-label="Initial Capital"
                min={100}
                value={initialCapital}
                onChange={(e) => setInitialCapital(Number(e.target.value) || 10000)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
              />
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Position Size (% Equity / Mode)</label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  aria-label="Position Size Pct"
                  min={1}
                  max={100}
                  value={positionSizePct}
                  onChange={(e) => setPositionSizePct(Number(e.target.value) || 25)}
                  className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
                <select
                  aria-label="Sizing Mode"
                  value={sizingMode}
                  onChange={(e) => setSizingMode(e.target.value as BacktestSizingMode)}
                  className="w-1/2 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white text-[10px]"
                >
                  <option value="fixed_fractional">Fixed %</option>
                  <option value="volatility_scaled">Vol Scaled</option>
                </select>
              </div>
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Spread / Slippage (pips, blank=auto)</label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.1"
                  placeholder="Auto"
                  value={spreadPips}
                  onChange={(e) => setSpreadPips(e.target.value)}
                  className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
                <input
                  type="number"
                  step="0.1"
                  placeholder="Slip"
                  value={slippagePips}
                  onChange={(e) => setSlippagePips(e.target.value)}
                  className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
              </div>
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Comm (bps) / Max DD Limit (%)</label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.1"
                  placeholder="Auto"
                  value={commissionBps}
                  onChange={(e) => setCommissionBps(e.target.value)}
                  className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
                <input
                  type="number"
                  step="1"
                  placeholder="No limit"
                  value={maxDdLimitPct}
                  onChange={(e) => setMaxDdLimitPct(e.target.value)}
                  className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
              </div>
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">Fast / Slow EMA &amp; ADX Min</label>
              <div className="flex gap-1">
                <input
                  type="number"
                  min={2}
                  value={fastPeriod}
                  onChange={(e) => setFastPeriod(Number(e.target.value) || 9)}
                  className="w-1/3 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
                <input
                  type="number"
                  min={4}
                  value={slowPeriod}
                  onChange={(e) => setSlowPeriod(Number(e.target.value) || 21)}
                  className="w-1/3 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
                <input
                  type="number"
                  min={0}
                  value={adxMin}
                  onChange={(e) => setAdxMin(Number(e.target.value) || 20)}
                  className="w-1/3 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
              </div>
            </div>

            <div>
              <label className="text-[10px] text-slate-400 block mb-1">SL / TP (ATR mult) &amp; Train Ratio</label>
              <div className="flex gap-1">
                <input
                  type="number"
                  step="0.5"
                  value={atrStopMult}
                  onChange={(e) => setAtrStopMult(Number(e.target.value) || 2.0)}
                  className="w-1/3 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
                <input
                  type="number"
                  step="0.5"
                  value={atrTpMult}
                  onChange={(e) => setAtrTpMult(Number(e.target.value) || 3.0)}
                  className="w-1/3 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
                <input
                  type="number"
                  step="0.05"
                  min={0.4}
                  max={0.85}
                  value={trainRatio}
                  onChange={(e) => setTrainRatio(Number(e.target.value) || 0.7)}
                  className="w-1/3 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white"
                />
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800/80 text-xs font-mono">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] text-slate-400">Allowed Entry Regimes (empty = all):</span>
              {REGIME_OPTIONS.map((r) => {
                const active = allowedRegimes.includes(r.key);
                return (
                  <button
                    key={r.key}
                    type="button"
                    onClick={() => toggleAllowedRegime(r.key)}
                    className={`px-2 py-0.5 rounded text-[10px] border cursor-pointer ${
                      active
                        ? 'bg-cyan-950/60 border-cyan-500 text-cyan-200'
                        : 'bg-[#0d1627] border-[#16233b] text-slate-400'
                    }`}
                  >
                    {r.label}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-4 text-[11px] text-slate-300">
              <label className="flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={allowShort} onChange={(e) => setAllowShort(e.target.checked)} />
                Allow Short
              </label>
              <label className="flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={runMultiInstrument}
                  onChange={(e) => setRunMultiInstrument(e.target.checked)}
                />
                Cross-Instrument Robustness
              </label>
              <div className="flex items-center gap-1">
                <span>WF Folds:</span>
                <input
                  type="number"
                  min={2}
                  max={6}
                  value={wfSplits}
                  onChange={(e) => setWfSplits(Number(e.target.value) || 3)}
                  className="w-12 px-1.5 py-0.5 rounded bg-[#0d1627] border border-[#16233b] text-white"
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Main Reference Terminal Grid: Left Saved Runs Rail + Right Analytics Canvas */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left Sidebar: Saved Backtests with mini sparklines */}
        <div className="lg:col-span-3 rounded-xl bg-[#090f1d] border border-[#16233b] flex flex-col overflow-hidden">
          <div className="px-3.5 py-2.5 border-b border-slate-800 flex items-center justify-between">
            <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-slate-300">
              BACKTESTS ({runsList.length})
            </span>
            <button
              onClick={() => setShowConfigDrawer(true)}
              className="p-1 rounded hover:bg-slate-800 text-amber-400 cursor-pointer"
              title="New backtest configuration"
            >
              <Plus className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="divide-y divide-slate-800/70 max-h-[760px] overflow-y-auto">
            {runsList.length === 0 ? (
              <div className="p-5 text-center text-xs text-slate-400">
                No backtests persisted yet. Configure parameters above and click <strong className="text-amber-300">Run Backtest</strong>.
              </div>
            ) : (
              runsList.map((item) => {
                const isSelected = item.run_id === (selectedRunId || activeRun?.run_id);
                const pos = item.net_profit >= 0;
                return (
                  <button
                    key={item.run_id}
                    onClick={() => onSelectRun(item.run_id)}
                    className={`w-full px-3 py-2.5 text-left transition-colors flex items-center justify-between gap-2 cursor-pointer ${
                      isSelected ? 'bg-[#0d1830] border-l-2 border-l-amber-400' : 'hover:bg-[#0d1627]/70'
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs font-mono font-semibold text-slate-100 truncate">
                          {item.name}
                        </span>
                      </div>
                      <div className="text-[10px] font-mono text-slate-400 mt-0.5">
                        {item.symbol} • {item.timeframe} • {item.num_trades} trades
                      </div>
                    </div>

                    <MiniSparkline points={item.sparkline} positive={pos} />

                    <div className="text-right shrink-0 font-mono">
                      <div className={`text-[11px] font-bold ${pos ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {fmtMoney(item.net_profit, true)}
                      </div>
                      <div className="text-[10px] text-slate-400">
                        {fmtPct(item.total_return_pct, 2)} • Sh {fmtNum(item.sharpe_ratio, 2)}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Right Canvas: Active Backtest Results */}
        <div className="lg:col-span-9 space-y-4">
          {!activeRun ? (
            <div className="p-10 rounded-xl bg-[#090f1d] border border-dashed border-[#1e3154] text-center space-y-3">
              <BarChart3 className="w-8 h-8 text-amber-400 mx-auto" />
              <h3 className="text-sm font-bold text-white">Select or Execute a Regime-Aware Backtest</h3>
              <p className="text-xs text-slate-400 max-w-lg mx-auto">
                Click <strong>Run Backtest</strong> to run a strictly causal strategy evaluation on real stored OHLCV candles with full spread, slippage, and commission modeling.
              </p>
            </div>
          ) : (
            <>
              {/* Active Run Header & View Sub-tabs */}
              <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <h3 className="text-base font-bold text-white font-mono">{activeRun.name}</h3>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                        {activeRun.run_id} • v{activeRun.config.strategy_version}
                      </span>
                      {activeRun.status === 'insufficient_data' && (
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-950/60 border border-amber-700 text-amber-300">
                          Insufficient Data
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] font-mono text-slate-400 mt-1">
                      {activeRun.config.symbol} ({activeRun.data_coverage.asset_class}) • {activeRun.config.timeframe} • Cap {fmtMoney(activeRun.config.execution?.initial_capital)} • Spread {activeRun.resolved_costs.spread_pips}p • Slip {activeRun.resolved_costs.slippage_pips}p • Comm {activeRun.resolved_costs.commission_bps}bps
                    </div>
                  </div>

                  {/* Reference-style sub-tab pills */}
                  <div className="flex items-center gap-1.5 bg-[#080e1c] p-1 rounded-lg border border-[#16233b]">
                    <button
                      onClick={() => setSubTab('summary')}
                      className={`px-3 py-1 rounded-md text-xs font-mono font-semibold flex items-center gap-1.5 cursor-pointer ${
                        subTab === 'summary' ? 'bg-amber-500 text-slate-950' : 'text-slate-300 hover:text-white'
                      }`}
                    >
                      <BarChart3 className="w-3.5 h-3.5" />
                      Summary
                    </button>
                    <button
                      onClick={() => setSubTab('diagnosis')}
                      className={`px-3 py-1 rounded-md text-xs font-mono font-semibold flex items-center gap-1.5 cursor-pointer ${
                        subTab === 'diagnosis' ? 'bg-amber-500 text-slate-950' : 'text-slate-300 hover:text-white'
                      }`}
                    >
                      <Compass className="w-3.5 h-3.5" />
                      Why Win/Lose
                    </button>
                    <button
                      onClick={() => setSubTab('regimes-trades')}
                      className={`px-3 py-1 rounded-md text-xs font-mono font-semibold flex items-center gap-1.5 cursor-pointer ${
                        subTab === 'regimes-trades' ? 'bg-amber-500 text-slate-950' : 'text-slate-300 hover:text-white'
                      }`}
                    >
                      <Layers className="w-3.5 h-3.5" />
                      Regimes &amp; Trades
                    </button>
                    <button
                      onClick={() => setSubTab('validation')}
                      className={`px-3 py-1 rounded-md text-xs font-mono font-semibold flex items-center gap-1.5 cursor-pointer ${
                        subTab === 'validation' ? 'bg-amber-500 text-slate-950' : 'text-slate-300 hover:text-white'
                      }`}
                    >
                      <ListChecks className="w-3.5 h-3.5" />
                      Validation
                    </button>
                  </div>
                </div>

                {/* Warnings banner if sample insufficient or data gaps */}
                {activeRun.warnings && activeRun.warnings.length > 0 && (
                  <div className="p-2.5 rounded-lg bg-amber-950/30 border border-amber-700/40 text-[11px] text-amber-200 flex items-start gap-2">
                    <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                    <div className="space-y-0.5">
                      {activeRun.warnings.map((w, i) => (
                        <div key={i}>{w}</div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* SUB-TAB 1B: STRATEGY DIAGNOSIS & PERFORMANCE ATTRIBUTION */}
              {subTab === 'diagnosis' && (
                <StrategyDiagnosisPanel
                  activeRun={activeRun}
                  diagnosis={diagnosis}
                  isLoading={isLoadingDiag}
                  error={diagError}
                  onRefreshExplain={handleRefreshExplain}
                />
              )}

              {/* SUB-TAB 1: SUMMARY (Matches dark institutional reference UI) */}
              {subTab === 'summary' && m && (
                <div className="space-y-4">
                  {/* Top 8-KPI Scorecard Grid */}
                  <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 p-3.5 rounded-xl bg-[#090f1d] border border-[#16233b] font-mono">
                    <div>
                      <div className="text-[10px] text-slate-400">CAGR*</div>
                      <div className={`text-sm font-bold ${(m.cagr_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {m.cagr_pct !== null && m.cagr_pct !== undefined ? fmtPct(m.cagr_pct, 1) : 'N/A (<30d)'}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">TOTAL RETURN</div>
                      <div className={`text-sm font-bold ${m.total_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {fmtPct(m.total_return_pct, 2)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">NET PROFIT</div>
                      <div className={`text-sm font-bold ${m.net_profit >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {fmtMoney(m.net_profit, true)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">MAX DD</div>
                      <div className="text-sm font-bold text-rose-400">
                        -{fmtMoney(m.max_drawdown_abs)} ({m.max_drawdown_pct.toFixed(1)}%)
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">WIN RATE</div>
                      <div className="text-sm font-bold text-white">
                        {m.win_rate_pct !== null && m.win_rate_pct !== undefined ? `${m.win_rate_pct.toFixed(1)}%` : 'N/A'}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">PROFIT FACTOR</div>
                      <div className="text-sm font-bold text-emerald-300">
                        {fmtNum(m.profit_factor, 2)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">SHARPE</div>
                      <div className="text-sm font-bold text-cyan-300">{fmtNum(m.sharpe_ratio, 2)}</div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">SORTINO</div>
                      <div className="text-sm font-bold text-cyan-300">{fmtNum(m.sortino_ratio, 2)}</div>
                    </div>
                  </div>

                  {/* Center Grid: Left Equity & Underwater DD | Right Daily PnL, PnL, Risk, Trade Stats */}
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
                    {/* Equity Curve + Underwater Drawdown */}
                    <div className="lg:col-span-8 space-y-4">
                      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-[11px] font-mono uppercase tracking-wider text-slate-300">
                            EQUITY CURVE &amp; UNDERWATER DRAWDOWN
                          </span>
                          <div className="flex items-center gap-3 text-[10px] font-mono">
                            <span className="text-amber-400">● Net Equity</span>
                            {activeRun.baseline_metrics && (
                              <label className="flex items-center gap-1 text-cyan-300 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={showBaseline}
                                  onChange={(e) => setShowBaseline(e.target.checked)}
                                />
                                Baseline
                              </label>
                            )}
                            <label className="flex items-center gap-1 text-rose-400 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={showDrawdownBand}
                                onChange={(e) => setShowDrawdownBand(e.target.checked)}
                              />
                              Drawdown
                            </label>
                          </div>
                        </div>

                        {chartSeries.length > 0 ? (
                          <>
                            <div className="h-56">
                              <ResponsiveContainer width="100%" height="100%">
                                <ComposedChart data={chartSeries} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                                  <defs>
                                    <linearGradient id="eqGoldGrad" x1="0" y1="0" x2="0" y2="1">
                                      <stop offset="5%" stopColor="#f59e0b" stopOpacity={0.35} />
                                      <stop offset="95%" stopColor="#f59e0b" stopOpacity={0.0} />
                                    </linearGradient>
                                  </defs>
                                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                                  <XAxis
                                    dataKey="timestamp"
                                    tick={{ fill: '#64748b', fontSize: 10 }}
                                    tickFormatter={(v: string) => (v ? v.slice(5, 10) : '')}
                                    minTickGap={24}
                                  />
                                  <YAxis
                                    tick={{ fill: '#94a3b8', fontSize: 10 }}
                                    domain={['auto', 'auto']}
                                    tickFormatter={(v: number) => `$${v.toLocaleString()}`}
                                  />
                                  <Tooltip
                                    contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 11 }}
                                    labelFormatter={(l: any) => String(l).slice(0, 19).replace('T', ' ')}
                                  />
                                  <Area
                                    type="monotone"
                                    dataKey="equity"
                                    name="Net Equity"
                                    stroke="#f59e0b"
                                    strokeWidth={2}
                                    fill="url(#eqGoldGrad)"
                                  />
                                  {showBaseline && activeRun.baseline_metrics && (
                                    <Line
                                      type="monotone"
                                      dataKey="baseline_equity"
                                      name="Buy & Hold Baseline"
                                      stroke="#06b6d4"
                                      strokeDasharray="4 4"
                                      dot={false}
                                      strokeWidth={1.5}
                                    />
                                  )}
                                </ComposedChart>
                              </ResponsiveContainer>
                            </div>

                            {showDrawdownBand && (
                              <div className="h-28 border-t border-slate-800/70 pt-2">
                                <ResponsiveContainer width="100%" height="100%">
                                  <AreaChart data={chartSeries} margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
                                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                                    <XAxis dataKey="timestamp" hide />
                                    <YAxis
                                      tick={{ fill: '#f43f5e', fontSize: 10 }}
                                      unit="%"
                                      domain={['auto', 0]}
                                    />
                                    <ReferenceLine y={0} stroke="#334155" />
                                    <Tooltip
                                      contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 11 }}
                                      formatter={(v: any) => [`${Number(v).toFixed(2)}%`, 'Drawdown']}
                                    />
                                    <Area
                                      type="monotone"
                                      dataKey="drawdown_pct"
                                      name="Underwater DD %"
                                      stroke="#f43f5e"
                                      fill="#f43f5e"
                                      fillOpacity={0.22}
                                      strokeWidth={1.5}
                                    />
                                  </AreaChart>
                                </ResponsiveContainer>
                              </div>
                            )}
                          </>
                        ) : (
                          <div className="py-12 text-center text-xs text-slate-400">
                            No equity trajectory recorded for this run.
                          </div>
                        )}
                      </div>

                      {/* Drawdowns Episode Summary Panel (Reference bottom left) */}
                      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2.5">
                        <div className="flex items-center justify-between">
                          <span className="text-[11px] font-mono uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                            <TrendingDown className="w-3.5 h-3.5 text-rose-400" />
                            DRAWDOWN EPISODES ({activeRun.drawdown_episodes.length})
                          </span>
                          <span className="text-[10px] font-mono text-slate-400">
                            Longest: {m.max_drawdown_duration_bars} bars • Ulcer Index: {m.ulcer_index.toFixed(2)}%
                          </span>
                        </div>
                        {activeRun.drawdown_episodes.length === 0 ? (
                          <div className="text-xs text-slate-400">No drawdown episodes recorded.</div>
                        ) : (
                          <div className="overflow-x-auto max-h-44 overflow-y-auto">
                            <table className="w-full text-[11px] font-mono">
                              <thead>
                                <tr className="text-slate-400 border-b border-slate-800">
                                  <th className="py-1 text-left">Start</th>
                                  <th className="py-1 text-left">Trough</th>
                                  <th className="py-1 text-left">Recovery</th>
                                  <th className="py-1 text-right">Depth %</th>
                                  <th className="py-1 text-right">Depth $</th>
                                  <th className="py-1 text-right">Duration</th>
                                </tr>
                              </thead>
                              <tbody>
                                {activeRun.drawdown_episodes.slice(0, 8).map((ep, idx) => (
                                  <tr key={idx} className="border-b border-slate-800/50">
                                    <td className="py-1 text-slate-300">{ep.start_timestamp.slice(0, 16).replace('T', ' ')}</td>
                                    <td className="py-1 text-slate-300">{ep.trough_timestamp.slice(0, 16).replace('T', ' ')}</td>
                                    <td className="py-1 text-slate-400">
                                      {ep.recovery_timestamp ? ep.recovery_timestamp.slice(0, 16).replace('T', ' ') : 'Ongoing'}
                                    </td>
                                    <td className="py-1 text-right text-rose-400">-{ep.depth_pct.toFixed(2)}%</td>
                                    <td className="py-1 text-right text-rose-300">-${ep.depth_abs.toFixed(2)}</td>
                                    <td className="py-1 text-right text-slate-300">{ep.duration_bars} bars</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Right Column: Daily PnL Histogram + PnL + Risk + Trade Stats */}
                    <div className="lg:col-span-4 space-y-3">
                      <div className="p-3.5 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2">
                        <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                          DAILY PNL
                        </div>
                        <div className="h-32">
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart data={activeRun.daily_pnl}>
                              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                              <XAxis dataKey="date" hide />
                              <YAxis tick={{ fill: '#64748b', fontSize: 9 }} />
                              <ReferenceLine y={0} stroke="#334155" />
                              <Tooltip
                                contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 10 }}
                                formatter={(v: any) => [fmtMoney(Number(v), true), 'Daily PnL']}
                              />
                              <Bar dataKey="net_pnl">
                                {activeRun.daily_pnl.map((d, idx) => (
                                  <Cell key={idx} fill={d.net_pnl >= 0 ? '#10b981' : '#f43f5e'} />
                                ))}
                              </Bar>
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-3">
                        {/* PNL Card */}
                        <div className="p-3 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-1.5 text-[11px] font-mono">
                          <div className="text-[10px] text-slate-400 uppercase font-bold">PNL</div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Net Profit</span>
                            <span className={m.net_profit >= 0 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                              {fmtMoney(m.net_profit, true)}
                            </span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Gross Win</span>
                            <span className="text-emerald-300">{fmtMoney(m.gross_profit, true)}</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Gross Loss</span>
                            <span className="text-rose-300">{fmtMoney(m.gross_loss, true)}</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Costs</span>
                            <span className="text-amber-300">-{fmtMoney(m.total_costs)}</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Cost Drag</span>
                            <span className="text-slate-200">{m.cost_drag_pct.toFixed(2)}%</span>
                          </div>
                        </div>

                        {/* RISK Card */}
                        <div className="p-3 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-1.5 text-[11px] font-mono">
                          <div className="text-[10px] text-slate-400 uppercase font-bold">RISK</div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Max DD $</span>
                            <span className="text-rose-400">-{fmtMoney(m.max_drawdown_abs)}</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Max DD %</span>
                            <span className="text-rose-400">-{m.max_drawdown_pct.toFixed(2)}%</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Ulcer Idx</span>
                            <span className="text-amber-300">{m.ulcer_index.toFixed(2)}%</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Exposure</span>
                            <span className="text-slate-200">{m.exposure_pct.toFixed(1)}%</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Turnover</span>
                            <span className="text-slate-200">{m.turnover_multiple.toFixed(1)}x</span>
                          </div>
                        </div>
                      </div>

                      {/* TRADE STATS Card */}
                      <div className="p-3.5 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-1.5 text-[11px] font-mono">
                        <div className="flex items-center justify-between">
                          <span className="text-[10px] text-slate-400 uppercase font-bold">TRADE STATS</span>
                          <span className="text-white font-bold">{m.num_trades} trades</span>
                        </div>
                        <div className="grid grid-cols-2 gap-x-4 gap-y-1 pt-1">
                          <div className="flex justify-between">
                            <span className="text-emerald-400">{m.winning_trades} wins</span>
                            <span className="text-slate-200">{fmtMoney(m.avg_win, true)}</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-rose-400">{m.losing_trades} losses</span>
                            <span className="text-slate-200">{fmtMoney(m.avg_loss, true)}</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Avg Hold</span>
                            <span className="text-slate-200">{fmtNum(m.avg_holding_bars, 1)} bars</span>
                          </div>
                          <div className="flex justify-between">
                            <span className="text-slate-400">Daily Win%</span>
                            <span className="text-slate-200">
                              {m.daily_win_rate_pct !== null && m.daily_win_rate_pct !== undefined
                                ? `${m.daily_win_rate_pct.toFixed(1)}%`
                                : 'N/A'}
                            </span>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* SUB-TAB 2: REGIMES & TRADES */}
              {subTab === 'regimes-trades' && (
                <div className="space-y-4">
                  {/* Regime-Wise Performance Comparison */}
                  <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
                    <div className="flex items-center justify-between">
                      <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                        <TrendingUp className="w-3.5 h-3.5 text-cyan-400" />
                        Regime-Wise Strategy Performance (Causal Pre-Bar Attribution)
                      </h4>
                      <span className="text-[10px] font-mono text-slate-400">
                        {activeRun.data_coverage.evaluated_bars} evaluated bars
                      </span>
                    </div>

                    <div className="h-52">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={activeRun.regime_performance} margin={{ top: 8, right: 12, left: 0, bottom: 4 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                          <XAxis dataKey="regime_label" tick={{ fill: '#94a3b8', fontSize: 10 }} />
                          <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} unit="%" />
                          <ReferenceLine y={0} stroke="#475569" />
                          <Tooltip
                            contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 11 }}
                            formatter={(v: any) => [`${Number(v).toFixed(2)}%`, 'Regime Return %']}
                          />
                          <Bar dataKey="attributed_return_pct" name="Attributed Return %">
                            {activeRun.regime_performance.map((slice) => (
                              <Cell
                                key={slice.regime}
                                fill={slice.attributed_return_pct >= 0 ? '#10b981' : '#f43f5e'}
                              />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>

                    <div className="overflow-x-auto">
                      <table className="w-full text-[11px] font-mono">
                        <thead>
                          <tr className="text-slate-400 border-b border-slate-800">
                            <th className="py-1.5 text-left">Regime</th>
                            <th className="py-1.5 text-right">Bars (%)</th>
                            <th className="py-1.5 text-right">Trades</th>
                            <th className="py-1.5 text-right">Net PnL</th>
                            <th className="py-1.5 text-right">Return %</th>
                            <th className="py-1.5 text-right">Win Rate</th>
                            <th className="py-1.5 text-right">Profit Factor</th>
                            <th className="py-1.5 text-right">Sharpe</th>
                            <th className="py-1.5 text-right">Max DD</th>
                            <th className="py-1.5 text-left pl-3">Sample Status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeRun.regime_performance.map((r) => (
                            <tr key={r.regime} className="border-b border-slate-800/60">
                              <td className="py-1.5 text-white font-semibold">{r.regime_label}</td>
                              <td className="py-1.5 text-right text-slate-300">
                                {r.bar_count} ({r.pct_bars.toFixed(1)}%)
                              </td>
                              <td className="py-1.5 text-right text-slate-200">{r.entry_trades_count}</td>
                              <td
                                className={`py-1.5 text-right font-semibold ${
                                  r.attributed_net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'
                                }`}
                              >
                                {fmtMoney(r.attributed_net_pnl, true)}
                              </td>
                              <td
                                className={`py-1.5 text-right ${
                                  r.attributed_return_pct >= 0 ? 'text-emerald-300' : 'text-rose-300'
                                }`}
                              >
                                {fmtPct(r.attributed_return_pct)}
                              </td>
                              <td className="py-1.5 text-right text-slate-200">
                                {r.metrics.win_rate_pct !== null && r.metrics.win_rate_pct !== undefined
                                  ? `${r.metrics.win_rate_pct.toFixed(1)}%`
                                  : 'N/A'}
                              </td>
                              <td className="py-1.5 text-right text-slate-200">{fmtNum(r.metrics.profit_factor, 2)}</td>
                              <td className="py-1.5 text-right text-cyan-300">{fmtNum(r.metrics.sharpe_ratio, 2)}</td>
                              <td className="py-1.5 text-right text-rose-300">-{r.metrics.max_drawdown_pct.toFixed(2)}%</td>
                              <td className="py-1.5 pl-3">
                                {r.metrics.sample_sufficient ? (
                                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-950/60 border border-emerald-700 text-emerald-300">
                                    Sufficient
                                  </span>
                                ) : (
                                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-amber-300">
                                    Insufficient (&lt;10)
                                  </span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {/* Interactive Trade Explorer (Filter, Sort, Paginate, Click to Inspect) */}
                  <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
                    <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-2">
                      <div>
                        <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
                          Simulated Trade History &amp; Interactive Explorer ({explorerResp ? `${explorerResp.filtered_trades} / ${explorerResp.total_trades}` : filteredTrades.length} Trades)
                        </h4>
                        <p className="text-[10px] font-mono text-slate-500">
                          Click any trade row to open its full causal entry evidence, MFE/MAE path, cost decomposition, and exit diagnosis.
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                        <select
                          aria-label="Filter Trades by Outcome"
                          value={tradeOutcomeFilter}
                          onChange={(e) => setTradeOutcomeFilter(e.target.value)}
                          className="px-2 py-1 rounded bg-[#0d1627] border border-[#16233b] text-white"
                        >
                          <option value="ALL">All Outcomes</option>
                          <option value="WIN">Winning Only</option>
                          <option value="LOSS">Losing Only</option>
                          <option value="BREAKEVEN">Breakeven</option>
                        </select>
                        <select
                          aria-label="Filter Trades by Direction"
                          value={tradeDirectionFilter}
                          onChange={(e) => setTradeDirectionFilter(e.target.value)}
                          className="px-2 py-1 rounded bg-[#0d1627] border border-[#16233b] text-white"
                        >
                          <option value="ALL">All Sides</option>
                          <option value="LONG">Long</option>
                          <option value="SHORT">Short</option>
                        </select>
                        <select
                          aria-label="Filter Trades by Entry Regime"
                          value={tradeRegimeFilter}
                          onChange={(e) => setTradeRegimeFilter(e.target.value)}
                          className="px-2 py-1 rounded bg-[#0d1627] border border-[#16233b] text-white"
                        >
                          <option value="ALL">All Entry Regimes</option>
                          {REGIME_OPTIONS.map((r) => (
                            <option key={r.key} value={r.key}>
                              {r.label}
                            </option>
                          ))}
                        </select>
                        <select
                          aria-label="Filter Trades by Exit Category"
                          value={tradeExitFilter}
                          onChange={(e) => setTradeExitFilter(e.target.value)}
                          className="px-2 py-1 rounded bg-[#0d1627] border border-[#16233b] text-white"
                        >
                          <option value="all">All Exit Reasons</option>
                          <option value="stop_loss">Stop Loss</option>
                          <option value="take_profit">Take Profit</option>
                          <option value="trailing_stop">Trailing Stop</option>
                          <option value="strategy_reversal">Strategy Reversal</option>
                          <option value="end_of_test">End of Test</option>
                        </select>
                        <select
                          aria-label="Sort Trades By"
                          value={tradeSortBy}
                          onChange={(e) => setTradeSortBy(e.target.value)}
                          className="px-2 py-1 rounded bg-[#0d1627] border border-[#16233b] text-cyan-300"
                        >
                          <option value="entry_time">Sort: Entry Time</option>
                          <option value="net_pnl">Sort: Net PnL</option>
                          <option value="return_pct">Sort: Return %</option>
                          <option value="mfe">Sort: MFE %</option>
                          <option value="mae">Sort: MAE %</option>
                          <option value="holding_bars">Sort: Duration</option>
                        </select>
                        <button
                          onClick={() => setTradeSortOrder((o) => (o === 'asc' ? 'desc' : 'asc'))}
                          aria-label="Toggle Sort Order"
                          className="px-2 py-1 rounded bg-[#0d1627] border border-[#16233b] text-slate-300 hover:text-white flex items-center gap-1 cursor-pointer"
                        >
                          <ArrowUpDown className="w-3 h-3" />
                          {tradeSortOrder.toUpperCase()}
                        </button>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                      <span className="text-slate-500">Date Filter:</span>
                      <input
                        type="date"
                        aria-label="Trade Explorer Start Date"
                        value={tradeStartDate}
                        onChange={(e) => setTradeStartDate(e.target.value)}
                        className="px-2 py-0.5 rounded bg-[#0d1627] border border-[#16233b] text-slate-200"
                      />
                      <span className="text-slate-500">to</span>
                      <input
                        type="date"
                        aria-label="Trade Explorer End Date"
                        value={tradeEndDate}
                        onChange={(e) => setTradeEndDate(e.target.value)}
                        className="px-2 py-0.5 rounded bg-[#0d1627] border border-[#16233b] text-slate-200"
                      />
                      {(tradeStartDate || tradeEndDate || tradeOutcomeFilter !== 'ALL' || tradeDirectionFilter !== 'ALL' || tradeRegimeFilter !== 'ALL' || tradeExitFilter !== 'all') && (
                        <button
                          onClick={() => {
                            setTradeOutcomeFilter('ALL');
                            setTradeDirectionFilter('ALL');
                            setTradeRegimeFilter('ALL');
                            setTradeExitFilter('all');
                            setTradeStartDate('');
                            setTradeEndDate('');
                          }}
                          className="px-2 py-0.5 rounded bg-slate-800 text-amber-300 cursor-pointer"
                        >
                          Reset Filters
                        </button>
                      )}
                    </div>

                    {explorerError && (
                      <div className="p-2 rounded bg-amber-950/30 border border-amber-800/40 text-[11px] text-amber-200">
                        Explorer endpoint unavailable ({explorerError}); displaying base run ledger rows.
                      </div>
                    )}

                    {isLoadingExplorer ? (
                      <div className="py-6 text-center text-xs text-slate-400 font-mono">
                        Loading filtered trade explanations...
                      </div>
                    ) : explorerResp ? (
                      explorerResp.trades.length === 0 ? (
                        <div className="py-6 text-center text-xs text-slate-400">
                          No simulated trades match the active filters.
                        </div>
                      ) : (
                        <>
                          <div className="overflow-x-auto max-h-96 overflow-y-auto">
                            <table className="w-full text-[11px] font-mono">
                              <thead className="sticky top-0 bg-[#090f1d]">
                                <tr className="text-slate-400 border-b border-slate-800">
                                  <th className="py-1.5 text-left">#</th>
                                  <th className="py-1.5 text-left">Sym / Dir</th>
                                  <th className="py-1.5 text-left">Entry → Exit</th>
                                  <th className="py-1.5 text-right">Entry / Exit Px</th>
                                  <th className="py-1.5 text-right">Gross</th>
                                  <th className="py-1.5 text-right">Costs</th>
                                  <th className="py-1.5 text-right">Net PnL (%)</th>
                                  <th className="py-1.5 text-right">MFE / MAE</th>
                                  <th className="py-1.5 text-left pl-2">Regime</th>
                                  <th className="py-1.5 text-left">Exit</th>
                                  <th className="py-1.5 text-left">Explain Status</th>
                                </tr>
                              </thead>
                              <tbody>
                                {explorerResp.trades.map((t) => (
                                  <tr
                                    key={t.trade_id}
                                    onClick={() => handleInspectTrade(t.trade_id)}
                                    className="border-b border-slate-800/50 hover:bg-[#0d1627] cursor-pointer transition-colors"
                                  >
                                    <td className="py-1.5 text-slate-400">#{t.trade_id}</td>
                                    <td className="py-1.5">
                                      <span className="text-slate-200 mr-1">{t.symbol}</span>
                                      <span className={`font-bold ${t.direction === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}`}>
                                        {t.direction}
                                      </span>
                                    </td>
                                    <td className="py-1.5 text-slate-300 whitespace-nowrap">
                                      {t.entry_timestamp.slice(5, 16).replace('T', ' ')} → {t.exit_timestamp.slice(5, 16).replace('T', ' ')} ({t.holding_bars}b)
                                    </td>
                                    <td className="py-1.5 text-right text-slate-300">
                                      {t.entry_price.toFixed(4)} / {t.exit_price.toFixed(4)}
                                    </td>
                                    <td className={`py-1.5 text-right ${t.gross_pnl >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
                                      {fmtMoney(t.gross_pnl, true)}
                                    </td>
                                    <td className="py-1.5 text-right text-amber-300">-${t.total_cost.toFixed(2)}</td>
                                    <td className={`py-1.5 text-right font-bold ${t.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                                      {fmtMoney(t.net_pnl, true)} ({t.return_pct.toFixed(2)}%)
                                    </td>
                                    <td className="py-1.5 text-right text-slate-300">
                                      <span className="text-emerald-300">{t.mfe_pct != null ? `+${t.mfe_pct.toFixed(2)}%` : 'N/A'}</span>
                                      {' / '}
                                      <span className="text-rose-300">{t.mae_pct != null ? `-${t.mae_pct.toFixed(2)}%` : 'N/A'}</span>
                                    </td>
                                    <td className="py-1.5 pl-2 text-cyan-300">{t.entry_regime}</td>
                                    <td className="py-1.5 text-slate-300">{t.exit_category.replace('_', ' ')}</td>
                                    <td className="py-1.5">
                                      <span
                                        className={`text-[10px] px-1.5 py-0.5 rounded border ${
                                          t.explainability_status === 'complete'
                                            ? 'bg-emerald-950/60 border-emerald-700/60 text-emerald-300'
                                            : t.explainability_status === 'partial'
                                            ? 'bg-cyan-950/60 border-cyan-700/60 text-cyan-300'
                                            : 'bg-amber-950/60 border-amber-700/60 text-amber-300'
                                        }`}
                                      >
                                        {t.explainability_status}
                                      </span>
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                          {explorerResp.total_pages > 1 && (
                            <div className="flex items-center justify-between pt-2 border-t border-slate-800/70 text-[11px] font-mono text-slate-400">
                              <span>
                                Page {explorerResp.page} of {explorerResp.total_pages} ({explorerResp.filtered_trades} filtered)
                              </span>
                              <div className="flex items-center gap-1.5">
                                <button
                                  onClick={() => setTradePage((p) => Math.max(1, p - 1))}
                                  disabled={explorerResp.page <= 1}
                                  className="px-2 py-1 rounded bg-[#0d1627] border border-slate-700 text-slate-200 disabled:opacity-40 flex items-center gap-1 cursor-pointer"
                                >
                                  <ChevronLeft className="w-3 h-3" /> Prev
                                </button>
                                <button
                                  onClick={() => setTradePage((p) => Math.min(explorerResp.total_pages, p + 1))}
                                  disabled={explorerResp.page >= explorerResp.total_pages}
                                  className="px-2 py-1 rounded bg-[#0d1627] border border-slate-700 text-slate-200 disabled:opacity-40 flex items-center gap-1 cursor-pointer"
                                >
                                  Next <ChevronRight className="w-3 h-3" />
                                </button>
                              </div>
                            </div>
                          )}
                        </>
                      )
                    ) : filteredTrades.length === 0 ? (
                      <div className="py-6 text-center text-xs text-slate-400">
                        No simulated trades match this regime filter.
                      </div>
                    ) : (
                      <div className="overflow-x-auto max-h-80 overflow-y-auto">
                        <table className="w-full text-[11px] font-mono">
                          <thead className="sticky top-0 bg-[#090f1d]">
                            <tr className="text-slate-400 border-b border-slate-800">
                              <th className="py-1.5 text-left">#</th>
                              <th className="py-1.5 text-left">Dir</th>
                              <th className="py-1.5 text-left">Entry Time</th>
                              <th className="py-1.5 text-left">Exit Time</th>
                              <th className="py-1.5 text-left">Entry Regime</th>
                              <th className="py-1.5 text-right">Fill In</th>
                              <th className="py-1.5 text-right">Fill Out</th>
                              <th className="py-1.5 text-right">Hold</th>
                              <th className="py-1.5 text-right">Costs</th>
                              <th className="py-1.5 text-right">Net PnL</th>
                              <th className="py-1.5 text-left pl-3">Exit Reason</th>
                            </tr>
                          </thead>
                          <tbody>
                            {filteredTrades.slice(0, 150).map((t) => (
                              <tr
                                key={t.trade_id}
                                onClick={() => handleInspectTrade(t.trade_id)}
                                className="border-b border-slate-800/50 hover:bg-[#0d1627]/70 cursor-pointer"
                              >
                                <td className="py-1.5 text-slate-400">{t.trade_id}</td>
                                <td className={`py-1.5 font-bold ${t.direction === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}`}>
                                  {t.direction}
                                </td>
                                <td className="py-1.5 text-slate-300 whitespace-nowrap">
                                  {t.entry_timestamp.slice(0, 16).replace('T', ' ')}
                                </td>
                                <td className="py-1.5 text-slate-300 whitespace-nowrap">
                                  {t.exit_timestamp.slice(0, 16).replace('T', ' ')}
                                </td>
                                <td className="py-1.5 text-cyan-300">{t.entry_regime}</td>
                                <td className="py-1.5 text-right text-slate-300">{t.entry_fill_price.toFixed(4)}</td>
                                <td className="py-1.5 text-right text-slate-300">{t.exit_fill_price.toFixed(4)}</td>
                                <td className="py-1.5 text-right text-slate-400">{t.holding_bars}b</td>
                                <td className="py-1.5 text-right text-amber-300">-${t.total_cost.toFixed(2)}</td>
                                <td className={`py-1.5 text-right font-bold ${t.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                                  {fmtMoney(t.net_pnl, true)}
                                </td>
                                <td className="py-1.5 pl-3 text-slate-400">{t.exit_reason}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* SUB-TAB 3: VALIDATION (Train vs OOS Test, Walk-Forward, Sensitivity, Robustness) */}
              {subTab === 'validation' && (
                <div className="space-y-4">
                  {!activeRun.validation || activeRun.validation.validation_status === 'insufficient_data' ? (
                    <div className="p-6 rounded-xl bg-[#090f1d] border border-amber-700/40 text-xs text-amber-200 space-y-2">
                      <div className="font-bold flex items-center gap-1.5">
                        <AlertTriangle className="w-4 h-4 text-amber-400" />
                        Insufficient Historical Depth for Chronological Walk-Forward Validation
                      </div>
                      {(activeRun.validation?.notes || []).map((n, i) => (
                        <div key={i}>{n}</div>
                      ))}
                    </div>
                  ) : (
                    <>
                      {/* Chronological Train vs Untouched Out-of-Sample Test + Baseline */}
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 font-mono">
                        <div className="p-3.5 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-1.5 text-xs">
                          <div className="text-[10px] text-slate-400 uppercase">IN-SAMPLE TRAIN ({activeRun.validation.train_bars} bars)</div>
                          <div className="text-lg font-bold text-white">
                            {fmtPct(activeRun.validation.train_metrics?.total_return_pct)}
                          </div>
                          <div className="text-[11px] text-slate-400">
                            Sharpe: {fmtNum(activeRun.validation.train_metrics?.sharpe_ratio, 2)} • DD: -{activeRun.validation.train_metrics?.max_drawdown_pct.toFixed(2)}% • {activeRun.validation.train_metrics?.num_trades} trades
                          </div>
                        </div>

                        <div className="p-3.5 rounded-xl bg-[#090f1d] border border-cyan-500/40 space-y-1.5 text-xs">
                          <div className="text-[10px] text-cyan-300 uppercase flex items-center gap-1">
                            <CheckCircle2 className="w-3 h-3" />
                            UNTOUCHED OOS TEST ({activeRun.validation.test_bars} bars, purge={activeRun.validation.purge_bars})
                          </div>
                          <div
                            className={`text-lg font-bold ${
                              (activeRun.validation.test_metrics?.total_return_pct ?? 0) >= 0
                                ? 'text-emerald-400'
                                : 'text-rose-400'
                            }`}
                          >
                            {fmtPct(activeRun.validation.test_metrics?.total_return_pct)}
                          </div>
                          <div className="text-[11px] text-slate-400">
                            Sharpe: {fmtNum(activeRun.validation.test_metrics?.sharpe_ratio, 2)} • DD: -{activeRun.validation.test_metrics?.max_drawdown_pct.toFixed(2)}% • {activeRun.validation.test_metrics?.num_trades} trades
                          </div>
                        </div>

                        <div className="p-3.5 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-1.5 text-xs">
                          <div className="text-[10px] text-slate-400 uppercase">OOS BASELINE (BUY &amp; HOLD)</div>
                          <div className="text-lg font-bold text-slate-200">
                            {fmtPct(activeRun.validation.baseline_test_metrics?.total_return_pct)}
                          </div>
                          <div className="text-[11px] text-amber-300">
                            Excess vs Baseline: {fmtPct(activeRun.validation.excess_return_vs_baseline_pct)}
                          </div>
                        </div>
                      </div>

                      {/* Walk-Forward Folds */}
                      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2.5">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
                            Chronological Walk-Forward Evaluation ({activeRun.validation.walk_forward_folds.length} Folds)
                          </h4>
                          <span className="text-[11px] font-mono text-cyan-300">
                            Mean OOS Return: {fmtPct(activeRun.validation.walk_forward_oos_mean_return_pct)} • Mean OOS Sharpe: {fmtNum(activeRun.validation.walk_forward_oos_mean_sharpe, 2)}
                          </span>
                        </div>
                        <div className="overflow-x-auto">
                          <table className="w-full text-[11px] font-mono">
                            <thead>
                              <tr className="text-slate-400 border-b border-slate-800">
                                <th className="py-1.5 text-left">Fold</th>
                                <th className="py-1.5 text-left">Train Window</th>
                                <th className="py-1.5 text-left">OOS Test Window</th>
                                <th className="py-1.5 text-right">Train Sharpe</th>
                                <th className="py-1.5 text-right">OOS Return</th>
                                <th className="py-1.5 text-right">OOS Sharpe</th>
                                <th className="py-1.5 text-right">OOS Max DD</th>
                                <th className="py-1.5 text-right">OOS Trades</th>
                              </tr>
                            </thead>
                            <tbody>
                              {activeRun.validation.walk_forward_folds.map((f) => (
                                <tr key={f.fold_id} className="border-b border-slate-800/50">
                                  <td className="py-1.5 text-white font-bold">#{f.fold_id}</td>
                                  <td className="py-1.5 text-slate-400">
                                    {f.train_start.slice(0, 10)} &rarr; {f.train_end.slice(0, 10)} ({f.train_bars})
                                  </td>
                                  <td className="py-1.5 text-slate-300">
                                    {f.test_start.slice(0, 10)} &rarr; {f.test_end.slice(0, 10)} ({f.test_bars})
                                  </td>
                                  <td className="py-1.5 text-right text-slate-300">{fmtNum(f.train_sharpe, 2)}</td>
                                  <td className={`py-1.5 text-right font-bold ${f.oos_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                                    {fmtPct(f.oos_return_pct)}
                                  </td>
                                  <td className="py-1.5 text-right text-cyan-300">{fmtNum(f.oos_sharpe, 2)}</td>
                                  <td className="py-1.5 text-right text-rose-300">-{f.oos_max_drawdown_pct.toFixed(2)}%</td>
                                  <td className="py-1.5 text-right text-slate-200">{f.oos_trades}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>

                      {/* Train-Only Parameter Sensitivity */}
                      {activeRun.validation.sensitivity_grid.length > 0 && (
                        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2.5">
                          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
                            Parameter Sensitivity Sweep (Evaluated Strictly on Train Period)
                          </h4>
                          <div className="overflow-x-auto">
                            <table className="w-full text-[11px] font-mono">
                              <thead>
                                <tr className="text-slate-400 border-b border-slate-800">
                                  <th className="py-1.5 text-left">Parameter Variant</th>
                                  <th className="py-1.5 text-right">Trades</th>
                                  <th className="py-1.5 text-right">Train Return %</th>
                                  <th className="py-1.5 text-right">Train Sharpe</th>
                                  <th className="py-1.5 text-right">Train Max DD</th>
                                </tr>
                              </thead>
                              <tbody>
                                {activeRun.validation.sensitivity_grid.map((pt) => (
                                  <tr key={pt.param_label} className="border-b border-slate-800/50">
                                    <td className="py-1.5 text-slate-200 font-semibold">{pt.param_label}</td>
                                    <td className="py-1.5 text-right text-slate-300">{pt.trades}</td>
                                    <td className={`py-1.5 text-right font-bold ${pt.total_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                                      {fmtPct(pt.total_return_pct)}
                                    </td>
                                    <td className="py-1.5 text-right text-cyan-300">{fmtNum(pt.sharpe_ratio, 2)}</td>
                                    <td className="py-1.5 text-right text-rose-300">-{pt.max_drawdown_pct.toFixed(2)}%</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}

                      {/* Cross-Instrument Robustness */}
                      {activeRun.validation.multi_instrument_robustness.length > 0 && (
                        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2.5">
                          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
                            Cross-Instrument Robustness Sanity Check
                          </h4>
                          <div className="overflow-x-auto">
                            <table className="w-full text-[11px] font-mono">
                              <thead>
                                <tr className="text-slate-400 border-b border-slate-800">
                                  <th className="py-1.5 text-left">Instrument</th>
                                  <th className="py-1.5 text-left">Class</th>
                                  <th className="py-1.5 text-left">Status</th>
                                  <th className="py-1.5 text-right">Trades</th>
                                  <th className="py-1.5 text-right">Return %</th>
                                  <th className="py-1.5 text-right">Sharpe</th>
                                  <th className="py-1.5 text-right">Max DD</th>
                                </tr>
                              </thead>
                              <tbody>
                                {activeRun.validation.multi_instrument_robustness.map((row) => (
                                  <tr key={row.symbol} className="border-b border-slate-800/50">
                                    <td className="py-1.5 text-white font-semibold">{row.symbol}</td>
                                    <td className="py-1.5 text-slate-400">{row.asset_class}</td>
                                    <td className="py-1.5 text-slate-300">{row.status}</td>
                                    <td className="py-1.5 text-right text-slate-300">{row.num_trades}</td>
                                    <td className="py-1.5 text-right text-slate-200">{fmtPct(row.total_return_pct)}</td>
                                    <td className="py-1.5 text-right text-cyan-300">{fmtNum(row.sharpe_ratio, 2)}</td>
                                    <td className="py-1.5 text-right text-rose-300">
                                      {row.max_drawdown_pct !== null && row.max_drawdown_pct !== undefined
                                        ? `-${row.max_drawdown_pct.toFixed(2)}%`
                                        : 'N/A'}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}
                    </>
                  )}

                  {/* Limitations & Look-Ahead Disclosures */}
                  <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2">
                    <div className="text-xs font-mono uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                      <ShieldAlert className="w-3.5 h-3.5" />
                      Backtesting Safeguards &amp; Known Limitations
                    </div>
                    <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                      {(activeRun.validation?.notes || []).map((n, idx) => (
                        <li key={`vn-${idx}`}>{n}</li>
                      ))}
                      {(activeRun.limitations || []).map((lim, idx) => (
                        <li key={`lim-${idx}`}>{lim}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>

      <TradeDetailModal
        trade={selectedTradeDetail}
        isLoading={isLoadingTradeDetail}
        error={tradeDetailError}
        onClose={() => {
          setSelectedTradeDetail(null);
          setTradeDetailError(null);
        }}
      />
    </div>
  );
};
