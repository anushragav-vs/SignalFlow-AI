import React, { useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  GitBranch,
  Layers,
  PieChart as PieIcon,
  Play,
  RefreshCw,
  Save,
  ShieldAlert,
  Sliders,
  Trash2,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type {
  PortfolioAnalysisReport,
  PortfolioConfigRequest,
  PortfolioOptimizationMethod,
  PortfolioRebalanceFrequency,
  PortfolioRunListItem,
  SavedPortfolioConfig,
  UniverseInstrument,
} from '../../types';

interface PortfolioFeedback {
  kind: 'info' | 'success' | 'warning' | 'error';
  message: string;
}

interface PortfolioLabViewProps {
  universeInstruments: UniverseInstrument[];
  savedConfigs: SavedPortfolioConfig[];
  runsList: PortfolioRunListItem[];
  activeReport: PortfolioAnalysisReport | null;
  selectedRunId: string | null;
  isLoading: boolean;
  isRunning: boolean;
  isSavingConfig?: boolean;
  feedback?: PortfolioFeedback | null;
  actionNotice: string | null;
  onSelectRun: (runId: string) => void;
  onRefresh: () => void;
  onAnalyze: (payload: PortfolioConfigRequest) => void;
  onSaveConfig: (payload: PortfolioConfigRequest) => void;
  onDeleteConfig: (portfolioId: string) => void;
}

type PortfolioSubTab = 'overview' | 'correlation-regime' | 'optimization-stress-validation';

const METHODS: Array<{ key: PortfolioOptimizationMethod; label: string }> = [
  { key: 'equal_weight', label: 'Equal Weight (1/N)' },
  { key: 'min_variance', label: 'Minimum Variance' },
  { key: 'max_sharpe', label: 'Maximum Sharpe' },
  { key: 'risk_parity', label: 'Risk Parity (ERC)' },
  { key: 'custom', label: 'Custom Weights' },
];

const TIMEFRAMES = ['5m', '15m', '1h', '4h', '1D'] as const;
const REBALANCE_OPTIONS: Array<{ key: PortfolioRebalanceFrequency; label: string }> = [
  { key: 'none', label: 'Buy & Hold (None)' },
  { key: 'daily', label: 'Daily' },
  { key: 'weekly', label: 'Weekly' },
  { key: 'monthly', label: 'Monthly' },
];

const LINE_COLORS = ['#06b6d4', '#10b981', '#a855f7', '#f59e0b'];

function fmtPct(v: number | null | undefined, digits = 2, plus = true): string {
  if (v === null || v === undefined || Number.isNaN(v)) return 'N/A';
  const sign = v > 0 && plus ? '+' : '';
  return `${sign}${v.toFixed(digits)}%`;
}

function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return 'N/A';
  return v.toFixed(digits);
}

function fmtMoney(v: number | null | undefined, showSign = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return 'N/A';
  const sign = v > 0 && showSign ? '+' : v < 0 ? '-' : '';
  return `${sign}$${Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function corrCellStyle(corr: number | null | undefined): string {
  if (corr === null || corr === undefined || Number.isNaN(corr)) {
    return 'bg-slate-900/70 text-slate-500 border-slate-800';
  }
  if (corr >= 0.65) return 'bg-rose-950/75 text-rose-200 border-rose-700/50';
  if (corr >= 0.25) return 'bg-amber-950/60 text-amber-200 border-amber-700/40';
  if (corr <= -0.35) return 'bg-emerald-950/75 text-emerald-200 border-emerald-700/50';
  return 'bg-cyan-950/40 text-cyan-200 border-cyan-800/40';
}

export const PortfolioLabView: React.FC<PortfolioLabViewProps> = ({
  universeInstruments,
  savedConfigs,
  runsList,
  activeReport,
  selectedRunId,
  isLoading,
  isRunning,
  isSavingConfig = false,
  feedback = null,
  actionNotice,
  onSelectRun,
  onRefresh,
  onAnalyze,
  onSaveConfig,
  onDeleteConfig,
}) => {
  const [subTab, setSubTab] = useState<PortfolioSubTab>('overview');
  const [name, setName] = useState<string>('');
  const [selectedSymbols, setSelectedSymbols] = useState<string[]>(['EURUSD', 'GBPUSD', 'XAUUSD', 'XAGUSD']);
  const [timeframe, setTimeframe] = useState<string>('1h');
  const [method, setMethod] = useState<PortfolioOptimizationMethod>('risk_parity');
  const [rebalance, setRebalance] = useState<PortfolioRebalanceFrequency>('weekly');
  const [capital, setCapital] = useState<number>(100000);
  const [costBps, setCostBps] = useState<number>(5);
  const [minWeightPct, setMinWeightPct] = useState<number>(0);
  const [maxWeightPct, setMaxWeightPct] = useState<number>(60);
  const [benchmarkSym, setBenchmarkSym] = useState<string>('');
  const [customWeights, setCustomWeights] = useState<Record<string, number>>({
    EURUSD: 0.25,
    GBPUSD: 0.25,
    XAUUSD: 0.25,
    XAGUSD: 0.25,
  });
  const [uniformShockPct, setUniformShockPct] = useState<number>(-5);
  const [volMultiplier, setVolMultiplier] = useState<number>(2.0);
  const [corrShiftPct, setCorrShiftPct] = useState<number>(35);
  const [showBuilder, setShowBuilder] = useState<boolean>(true);
  const [hoveredCell, setHoveredCell] = useState<{ a: string; b: string; corr: number | null } | null>(null);
  const [localFeedback, setLocalFeedback] = useState<PortfolioFeedback | null>(null);

  const activeUniverseSet = useMemo(
    () => new Set((universeInstruments || []).map((u) => u.symbol)),
    [universeInstruments]
  );

  const syncCustomWeightsForSymbols = (syms: string[], existing: Record<string, number>) => {
    const next: Record<string, number> = {};
    const eq = syms.length > 0 ? Number((1 / syms.length).toFixed(4)) : 0;
    syms.forEach((s) => {
      next[s] = existing[s] !== undefined ? existing[s] : eq;
    });
    const sum = Object.values(next).reduce((a, b) => a + b, 0);
    if (sum > 0 && Math.abs(sum - 1) > 0.01) {
      syms.forEach((s) => {
        next[s] = Number((next[s] / sum).toFixed(4));
      });
    }
    return next;
  };

  const toggleSymbol = (sym: string) => {
    setLocalFeedback(null);
    setSelectedSymbols((prev) => {
      const exists = prev.includes(sym);
      const next = exists ? prev.filter((x) => x !== sym) : [...prev, sym];
      setCustomWeights((cw) => syncCustomWeightsForSymbols(next, cw));
      return next;
    });
  };

  const applyPreset = (presetSymbols: string[], label: string) => {
    const filtered = presetSymbols.filter((s) => activeUniverseSet.has(s));
    if (filtered.length < 2) {
      setLocalFeedback({
        kind: 'warning',
        message: `${label} requires dynamic universe instruments that are not currently active (${universeInstruments.length} loaded).`,
      });
      return;
    }
    setSelectedSymbols(filtered);
    setCustomWeights((cw) => syncCustomWeightsForSymbols(filtered, cw));
    if (filtered.length < presetSymbols.length) {
      const skipped = presetSymbols.filter((s) => !activeUniverseSet.has(s));
      setLocalFeedback({
        kind: 'warning',
        message: `${label} applied (${filtered.join(', ')}); skipped inactive symbol(s): ${skipped.join(', ')}.`,
      });
    } else {
      setLocalFeedback(null);
    }
  };

  const normalizeCustom = () => {
    setLocalFeedback(null);
    const syms = selectedSymbols;
    const rawTotal = syms.reduce((acc, s) => acc + Math.max(0, Number(customWeights[s] || 0)), 0);
    const out: Record<string, number> = {};
    if (rawTotal <= 0) {
      const eq = syms.length > 0 ? Number((1 / syms.length).toFixed(4)) : 0;
      syms.forEach((s) => {
        out[s] = eq;
      });
    } else {
      syms.forEach((s) => {
        out[s] = Number((Math.max(0, Number(customWeights[s] || 0)) / rawTotal).toFixed(4));
      });
    }
    setCustomWeights(out);
  };

  const validateInputs = (): string | null => {
    const validSelected = selectedSymbols.filter((s) => activeUniverseSet.has(s));
    if (selectedSymbols.length < 2) {
      return 'Select at least 2 instruments before saving or running portfolio analysis.';
    }
    if (validSelected.length !== selectedSymbols.length) {
      const stale = selectedSymbols.filter((s) => !activeUniverseSet.has(s));
      return `Selection contains symbol(s) outside active universe: ${stale.join(', ')}.`;
    }
    if (!Number.isFinite(capital) || capital <= 0) {
      return 'Initial capital must be greater than $0.';
    }
    if (!Number.isFinite(costBps) || costBps < 0 || costBps > 500) {
      return 'Transaction cost must be between 0 and 500 bps.';
    }
    if (!Number.isFinite(minWeightPct) || !Number.isFinite(maxWeightPct) || minWeightPct < 0 || maxWeightPct > 100) {
      return 'Weight bounds must be between 0% and 100%.';
    }
    if (minWeightPct > maxWeightPct) {
      return `Min weight (${minWeightPct}%) cannot exceed max weight (${maxWeightPct}%).`;
    }
    if (minWeightPct * selectedSymbols.length > 100 + 0.01) {
      return `Infeasible min weight: ${minWeightPct}% × ${selectedSymbols.length} instruments exceeds 100%.`;
    }
    if (maxWeightPct * selectedSymbols.length < 100 - 0.01) {
      return `Infeasible max weight: ${maxWeightPct}% × ${selectedSymbols.length} instruments is below 100%.`;
    }
    if (!Number.isFinite(uniformShockPct) || uniformShockPct <= -95 || uniformShockPct >= 95) {
      return 'Price shock must be strictly between -95% and +95%.';
    }
    if (!Number.isFinite(volMultiplier) || volMultiplier < 1.0 || volMultiplier > 10.0) {
      return 'Volatility shock multiplier must be between 1.0x and 10.0x.';
    }
    if (!Number.isFinite(corrShiftPct) || corrShiftPct < 0 || corrShiftPct > 100) {
      return 'Correlation shift must be between 0% and 100%.';
    }
    if (method === 'custom') {
      const sumPct = selectedSymbols.reduce((acc, s) => acc + Number(customWeights[s] || 0) * 100, 0);
      if (Math.abs(sumPct - 100) > 1.5) {
        return `Custom weights sum to ${sumPct.toFixed(1)}% (must be 100% ± 1.5%). Click "Normalize to 100%".`;
      }
      for (const s of selectedSymbols) {
        const wPct = Number(customWeights[s] || 0) * 100;
        if (!Number.isFinite(wPct) || wPct < minWeightPct - 0.1 || wPct > maxWeightPct + 0.1) {
          return `Custom weight for ${s} (${wPct.toFixed(1)}%) violates [${minWeightPct}%, ${maxWeightPct}%] bounds.`;
        }
      }
    }
    return null;
  };

  const buildPayload = (): PortfolioConfigRequest => {
    const normMap = method === 'custom' ? syncCustomWeightsForSymbols(selectedSymbols, customWeights) : null;
    return {
      name: name.trim() || undefined,
      symbols: selectedSymbols,
      timeframe,
      weights: normMap,
      optimization_method: method,
      initial_capital: Number(capital),
      rebalance_frequency: rebalance,
      transaction_cost_bps: Number(costBps),
      constraints: {
        min_weight: Number(minWeightPct) / 100,
        max_weight: Number(maxWeightPct) / 100,
        risk_free_rate_annual: 0.02,
        covariance_shrinkage: true,
      },
      benchmark_symbol: benchmarkSym.trim() || null,
      train_ratio: 0.7,
      walk_forward_splits: 3,
      rolling_corr_window: 24,
      stress_shock: {
        shock_name: 'Configured Portfolio Shock',
        return_shocks: {},
        uniform_shock_pct: Number(uniformShockPct) / 100,
        volatility_multiplier: Number(volMultiplier),
        correlation_shift: Number(corrShiftPct) / 100,
      },
      refresh_market_data: false,
      save_config: true,
    };
  };

  const handleSaveClick = () => {
    const err = validateInputs();
    if (err) {
      setLocalFeedback({ kind: 'error', message: err });
      return;
    }
    setLocalFeedback(null);
    onSaveConfig(buildPayload());
  };

  const handleAnalyzeClick = () => {
    const err = validateInputs();
    if (err) {
      setLocalFeedback({ kind: 'error', message: err });
      return;
    }
    setLocalFeedback(null);
    onAnalyze(buildPayload());
  };

  const applySavedConfig = (cfgRecord: SavedPortfolioConfig) => {
    const c = cfgRecord.config;
    const rawSyms = Array.isArray(c?.symbols) ? c.symbols : cfgRecord.symbols || [];
    const activeSyms = rawSyms.filter((s) => activeUniverseSet.has(s));
    const inactiveSyms = rawSyms.filter((s) => !activeUniverseSet.has(s));
    setName(cfgRecord.name);
    setSelectedSymbols(activeSyms.length > 0 ? activeSyms : rawSyms);
    setTimeframe(c?.timeframe || cfgRecord.timeframe || '1h');
    setMethod(c?.optimization_method || cfgRecord.optimization_method || 'equal_weight');
    setRebalance(c?.rebalance_frequency || 'weekly');
    setCapital(c?.initial_capital ?? 100000);
    setCostBps(c?.transaction_cost_bps ?? 5);
    setMinWeightPct(Number((((c?.constraints?.min_weight ?? 0) * 100)).toFixed(1)));
    setMaxWeightPct(Number((((c?.constraints?.max_weight ?? 1) * 100)).toFixed(1)));
    setBenchmarkSym(c?.benchmark_symbol || '');
    setCustomWeights(syncCustomWeightsForSymbols(activeSyms.length > 0 ? activeSyms : rawSyms, cfgRecord.weights || {}));
    if (inactiveSyms.length > 0) {
      setLocalFeedback({
        kind: 'warning',
        message: `Loaded "${cfgRecord.name}", but symbol(s) ${inactiveSyms.join(', ')} are not in the currently active universe.`,
      });
    } else {
      setLocalFeedback(null);
    }
  };

  const customWeightSumPct = useMemo(
    () => selectedSymbols.reduce((acc, s) => acc + Number(customWeights[s] || 0), 0) * 100,
    [selectedSymbols, customWeights]
  );

  const m = activeReport?.risk_metrics;
  const conc = activeReport?.concentration;
  const corr = activeReport?.correlation;
  const val = activeReport?.validation;

  const allocationChartData = useMemo(() => {
    if (!activeReport) return [];
    if (activeReport.risk_contributions.length > 0) {
      return activeReport.risk_contributions.map((r) => ({
        symbol: r.symbol,
        weight_pct: r.weight_pct,
        risk_pct: r.risk_contribution_pct ?? 0,
      }));
    }
    return Object.entries(activeReport.resolved_weights || {}).map(([sym, w]) => ({
      symbol: sym,
      weight_pct: Number((w * 100).toFixed(2)),
      risk_pct: 0,
    }));
  }, [activeReport]);

  const rollingChartData = useMemo(() => {
    if (!corr?.rolling_series?.length) return [];
    const byTs: Record<string, Record<string, any>> = {};
    corr.rolling_series.forEach((series) => {
      series.points.forEach((pt) => {
        if (!byTs[pt.timestamp]) byTs[pt.timestamp] = { timestamp: pt.timestamp };
        byTs[pt.timestamp][series.pair_label] = pt.correlation;
      });
    });
    return Object.values(byTs);
  }, [corr]);

  const historicalScenarios = useMemo(
    () => (activeReport?.stress_tests || []).filter((s) => s.is_historical),
    [activeReport]
  );
  const hypotheticalScenarios = useMemo(
    () => (activeReport?.stress_tests || []).filter((s) => !s.is_historical),
    [activeReport]
  );

  return (
    <div className="space-y-5">
      {/* Banner Header */}
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <span className="px-2 py-0.5 rounded text-[10px] font-mono uppercase tracking-wider bg-indigo-950/70 text-indigo-300 border border-indigo-700/40">
              Multi-Asset Portfolio Construction & Risk Analytics • 24-Instrument Universe
            </span>
            <h2 className="text-lg font-bold text-white mt-1.5 flex items-center gap-2">
              <PieIcon className="w-5 h-5 text-cyan-400" />
              Portfolio Construction, Optimization & Risk Decomposition
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Construct long-only portfolios across FX, Metals & US Mega-Cap Equities with chronological train/test
              optimization, Euler risk attribution, causal regime slicing, and stress tests.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => setShowBuilder((v) => !v)}
              className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-medium flex items-center gap-1.5 cursor-pointer"
            >
              <Sliders className="w-3.5 h-3.5 text-cyan-400" />
              <span>{showBuilder ? 'Hide Builder' : 'Configure Portfolio'}</span>
            </button>
            <button
              onClick={handleSaveClick}
              disabled={isSavingConfig || isRunning || selectedSymbols.length < 2}
              className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-medium flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5 text-emerald-400" />
              <span>{isSavingConfig ? 'Saving...' : 'Save Config'}</span>
            </button>
            <button
              onClick={onRefresh}
              disabled={isLoading}
              className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 text-xs font-medium flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
              <span>Reload</span>
            </button>
            <button
              onClick={handleAnalyzeClick}
              disabled={isRunning || selectedSymbols.length < 2}
              className="px-4 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold flex items-center gap-1.5 cursor-pointer active:scale-95 disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              <span>{isRunning ? 'Analyzing...' : 'Run Portfolio Analysis'}</span>
            </button>
          </div>
        </div>

        {(() => {
          const activeBanner: PortfolioFeedback | null =
            localFeedback || feedback || (actionNotice ? { kind: 'info', message: actionNotice } : null);
          if (!activeBanner) return null;
          const styleMap: Record<PortfolioFeedback['kind'], string> = {
            error: 'bg-rose-950/50 border-rose-700/60 text-rose-200',
            warning: 'bg-amber-950/45 border-amber-700/50 text-amber-200',
            success: 'bg-emerald-950/45 border-emerald-700/50 text-emerald-200',
            info: 'bg-cyan-950/40 border-cyan-700/40 text-cyan-200',
          };
          return (
            <div
              role={activeBanner.kind === 'error' ? 'alert' : 'status'}
              className={`mt-3 px-3 py-2 rounded-lg border text-xs flex items-center gap-2 ${styleMap[activeBanner.kind]}`}
            >
              {activeBanner.kind === 'error' || activeBanner.kind === 'warning' ? (
                <AlertTriangle className="w-4 h-4 shrink-0" />
              ) : (
                <CheckCircle2 className="w-4 h-4 shrink-0" />
              )}
              <span>{activeBanner.message}</span>
            </div>
          );
        })()}

        {/* Interactive Builder */}
        {showBuilder && (
          <div className="mt-4 pt-4 border-t border-slate-800/80 space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Portfolio Name</label>
                <input
                  type="text"
                  placeholder="Optional custom label"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono focus:outline-none focus:border-cyan-500"
                />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Optimization Method</label>
                <select
                  aria-label="Portfolio Optimization Method"
                  value={method}
                  onChange={(e) => setMethod(e.target.value as PortfolioOptimizationMethod)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                >
                  {METHODS.map((opt) => (
                    <option key={opt.key} value={opt.key}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Timeframe</label>
                <select
                  aria-label="Portfolio Timeframe"
                  value={timeframe}
                  onChange={(e) => setTimeframe(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                >
                  {TIMEFRAMES.map((tf) => (
                    <option key={tf} value={tf}>
                      {tf}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Rebalance Cadence</label>
                <select
                  aria-label="Rebalance Cadence"
                  value={rebalance}
                  onChange={(e) => setRebalance(e.target.value as PortfolioRebalanceFrequency)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                >
                  {REBALANCE_OPTIONS.map((r) => (
                    <option key={r.key} value={r.key}>
                      {r.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Capital ($)</label>
                <input
                  type="number"
                  min={1000}
                  step={5000}
                  value={capital}
                  onChange={(e) => setCapital(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Tx Cost (bps)</label>
                <input
                  type="number"
                  min={0}
                  max={200}
                  step={1}
                  value={costBps}
                  onChange={(e) => setCostBps(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Min / Max W (%)</label>
                <div className="flex gap-1">
                  <input
                    type="number"
                    min={0}
                    max={45}
                    value={minWeightPct}
                    onChange={(e) => setMinWeightPct(Number(e.target.value))}
                    className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                  />
                  <input
                    type="number"
                    min={10}
                    max={100}
                    value={maxWeightPct}
                    onChange={(e) => setMaxWeightPct(Number(e.target.value))}
                    className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Beta Benchmark</label>
                <input
                  type="text"
                  placeholder="Auto (SPY) or symbol"
                  value={benchmarkSym}
                  onChange={(e) => setBenchmarkSym(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Price Shock (%)</label>
                <input
                  type="number"
                  step={1}
                  value={uniformShockPct}
                  onChange={(e) => setUniformShockPct(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Vol / Corr Shock</label>
                <div className="flex gap-1">
                  <input
                    type="number"
                    min={1}
                    max={10}
                    step={0.5}
                    title="Volatility multiplier"
                    value={volMultiplier}
                    onChange={(e) => setVolMultiplier(Number(e.target.value))}
                    className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                  />
                  <input
                    type="number"
                    min={0}
                    max={100}
                    step={5}
                    title="Correlation convergence %"
                    value={corrShiftPct}
                    onChange={(e) => setCorrShiftPct(Number(e.target.value))}
                    className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-white font-mono"
                  />
                </div>
              </div>
            </div>

            {/* Universe Instrument Multi-Selector */}
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                  Select Instruments ({selectedSymbols.length} / {universeInstruments.length} Active)
                </span>
                <div className="flex gap-2 text-[10px] font-mono">
                  <button
                    type="button"
                    onClick={() => applyPreset(['EURUSD', 'GBPUSD', 'XAUUSD', 'AAPL'], 'Multi-Asset Preset')}
                    className="text-cyan-400 hover:text-cyan-300 cursor-pointer"
                  >
                    Multi-Asset Preset
                  </button>
                  <button
                    type="button"
                    onClick={() => applyPreset(['EURUSD', 'GBPUSD', 'XAUUSD', 'XAGUSD'], 'FX & Metals')}
                    className="text-emerald-400 hover:text-emerald-300 cursor-pointer"
                  >
                    FX & Metals
                  </button>
                  <button
                    type="button"
                    onClick={() => applyPreset(['AAPL', 'MSFT', 'NVDA', 'GOOGL', 'META'], 'Tech Mega-Caps')}
                    className="text-indigo-400 hover:text-indigo-300 cursor-pointer"
                  >
                    Tech Mega-Caps
                  </button>
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {universeInstruments.map((inst) => {
                  const active = selectedSymbols.includes(inst.symbol);
                  return (
                    <button
                      type="button"
                      key={inst.symbol}
                      onClick={() => toggleSymbol(inst.symbol)}
                      className={`px-2 py-1 rounded text-[11px] font-mono border transition-colors cursor-pointer ${
                        active
                          ? 'bg-cyan-950/70 border-cyan-500/70 text-cyan-200 font-semibold'
                          : 'bg-[#0d1627] border-[#16233b] text-slate-400 hover:text-white'
                      }`}
                    >
                      {inst.symbol}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Custom Weights Editor */}
            {method === 'custom' && selectedSymbols.length >= 2 && (
              <div className="p-3 rounded-lg bg-[#0d1627] border border-[#16233b] space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-mono text-slate-300">
                    Custom Target Weights (Sum:{' '}
                    <span className={Math.abs(customWeightSumPct - 100) <= 1 ? 'text-emerald-400' : 'text-amber-400'}>
                      {customWeightSumPct.toFixed(1)}%
                    </span>
                    )
                  </span>
                  <button
                    type="button"
                    onClick={normalizeCustom}
                    className="px-2 py-0.5 rounded bg-cyan-950/60 border border-cyan-700/50 text-cyan-300 text-[11px] font-mono cursor-pointer"
                  >
                    Normalize to 100%
                  </button>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2">
                  {selectedSymbols.map((sym) => (
                    <div key={sym} className="flex items-center justify-between bg-[#090f1d] border border-slate-800 rounded px-2 py-1 text-xs font-mono">
                      <span className="text-slate-300">{sym}</span>
                      <input
                        type="number"
                        min={0}
                        max={100}
                        step={1}
                        aria-label={`Weight ${sym}`}
                        value={Number(((customWeights[sym] || 0) * 100).toFixed(1))}
                        onChange={(e) =>
                          setCustomWeights((prev) => ({
                            ...prev,
                            [sym]: Math.max(0, Number(e.target.value) / 100),
                          }))
                        }
                        className="w-14 text-right bg-transparent text-cyan-300 focus:outline-none"
                      />
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Main Split: Left Saved Configs / Recent Runs + Right Analytics Terminal */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-3 space-y-4">
          <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-4 shadow-lg">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-3 flex items-center justify-between">
              <span>Portfolio Runs ({runsList.length})</span>
            </h3>
            {runsList.length === 0 ? (
              <p className="text-xs text-slate-500 py-4 text-center">
                No portfolio evaluations yet. Configure instruments above and click Run Portfolio Analysis.
              </p>
            ) : (
              <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                {runsList.map((r) => {
                  const selected = (selectedRunId || activeReport?.run_id) === r.run_id;
                  return (
                    <button
                      key={r.run_id}
                      onClick={() => onSelectRun(r.run_id)}
                      className={`w-full text-left p-2.5 rounded-lg border transition-all cursor-pointer ${
                        selected
                          ? 'bg-cyan-950/35 border-cyan-500/70'
                          : 'bg-[#0d1627]/70 border-[#16233b] hover:border-slate-600'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-white truncate">{r.name}</span>
                        <span className="text-[10px] font-mono text-slate-400">{r.timeframe}</span>
                      </div>
                      <div className="mt-1 flex items-center justify-between text-[11px] font-mono">
                        <span className="text-slate-400">{r.symbols.length} assets</span>
                        {r.total_return_pct !== null && r.total_return_pct !== undefined ? (
                          <span className={r.total_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                            {fmtPct(r.total_return_pct, 2)} | SR {fmtNum(r.sharpe_ratio)}
                          </span>
                        ) : (
                          <span className="text-amber-400">{r.status}</span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-4 shadow-lg">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-3">
              Saved Configurations ({savedConfigs.length})
            </h3>
            {savedConfigs.length === 0 ? (
              <p className="text-xs text-slate-500 py-3 text-center">No saved portfolio configs yet.</p>
            ) : (
              <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                {savedConfigs.map((cfgItem) => (
                  <div
                    key={cfgItem.portfolio_id}
                    className="p-2.5 rounded-lg bg-[#0d1627]/60 border border-[#16233b] flex items-center justify-between gap-2"
                  >
                    <button
                      type="button"
                      onClick={() => applySavedConfig(cfgItem)}
                      className="text-left min-w-0 flex-1 cursor-pointer"
                    >
                      <div className="text-xs font-medium text-slate-200 truncate hover:text-cyan-300">
                        {cfgItem.name}
                      </div>
                      <div className="text-[10px] font-mono text-slate-400 truncate">
                        {cfgItem.symbols.join(', ')} ({cfgItem.timeframe})
                      </div>
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete ${cfgItem.name}`}
                      onClick={() => onDeleteConfig(cfgItem.portfolio_id)}
                      className="p-1 text-slate-500 hover:text-rose-400 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right Analytics Workspace */}
        <div className="xl:col-span-9 space-y-5">
          {isLoading && !activeReport ? (
            <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-10 text-center space-y-2 animate-pulse">
              <RefreshCw className="w-7 h-7 text-cyan-400 mx-auto animate-spin" />
              <div className="text-sm font-semibold text-white">Loading Portfolio Configurations & Analysis Runs...</div>
              <p className="text-xs text-slate-400">Syncing persisted configurations and research outputs from backend.</p>
            </div>
          ) : !activeReport ? (
            <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-10 text-center space-y-2">
              <PieIcon className="w-8 h-8 text-cyan-400 mx-auto opacity-80" />
              <div className="text-sm font-semibold text-white">Ready for Multi-Asset Portfolio Evaluation</div>
              <p className="text-xs text-slate-400 max-w-lg mx-auto">
                Select 2 or more instruments from the 24-instrument Market Universe above and click Run Portfolio
                Analysis to optimize allocations on historical training data and evaluate out-of-sample risk.
              </p>
            </div>
          ) : (
            <>
              {/* Active Run Status + Warnings */}
              <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-4 shadow-lg">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-white">{activeReport.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
                          activeReport.status === 'completed'
                            ? 'bg-emerald-950/60 border-emerald-700/40 text-emerald-300'
                            : 'bg-amber-950/60 border-amber-700/40 text-amber-300'
                        }`}
                      >
                        {activeReport.status}
                      </span>
                    </div>
                    <div className="text-[11px] font-mono text-slate-400 mt-1">
                      Alignment: {activeReport.data_coverage?.alignment_method || 'N/A'} • Obs:{' '}
                      {activeReport.data_coverage?.common_observations ?? 0} • Span:{' '}
                      {(activeReport.data_coverage?.span_days ?? 0).toFixed(1)}d • Ann. Factor:{' '}
                      {activeReport.data_coverage?.annualization_factor ?? 252}
                    </div>
                  </div>

                  {/* Internal Portfolio Tabs */}
                  <div className="flex items-center gap-1 bg-[#0d1627] border border-[#16233b] rounded-lg p-1">
                    <button
                      onClick={() => setSubTab('overview')}
                      className={`px-2.5 py-1 rounded text-xs font-medium cursor-pointer ${
                        subTab === 'overview' ? 'bg-cyan-600 text-white' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      Overview & Risk
                    </button>
                    <button
                      onClick={() => setSubTab('correlation-regime')}
                      className={`px-2.5 py-1 rounded text-xs font-medium cursor-pointer ${
                        subTab === 'correlation-regime' ? 'bg-cyan-600 text-white' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      Correlation & Regimes
                    </button>
                    <button
                      onClick={() => setSubTab('optimization-stress-validation')}
                      className={`px-2.5 py-1 rounded text-xs font-medium cursor-pointer ${
                        subTab === 'optimization-stress-validation'
                          ? 'bg-cyan-600 text-white'
                          : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      Optimizers, Stress & Validation
                    </button>
                  </div>
                </div>

                {activeReport.error_message && (
                  <div className="mt-3 p-3 rounded-lg bg-amber-950/40 border border-amber-700/50 text-xs text-amber-200 flex items-start gap-2">
                    <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                    <span>{activeReport.error_message}</span>
                  </div>
                )}

                {(activeReport.warnings || []).length > 0 && (
                  <div className="mt-3 p-2.5 rounded-lg bg-slate-900/70 border border-slate-800 space-y-1">
                    {(activeReport.warnings || []).map((w, idx) => (
                      <div key={idx} className="text-[11px] text-amber-300/90 flex items-start gap-1.5">
                        <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        <span>{w}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {activeReport.status === 'completed' && m && (
                <>
                  {/* SUB-TAB 1: OVERVIEW, EQUITY, DRAWDOWN, ALLOCATION & RISK CONTRIBUTION */}
                  {subTab === 'overview' && (
                    <div className="space-y-5">
                      {/* Risk KPI Strip */}
                      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-3.5">
                          <div className="text-[10px] font-mono uppercase text-slate-400">Net Return / Equity</div>
                          <div className={`text-lg font-bold font-mono mt-1 ${m.total_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                            {fmtPct(m.total_return_pct, 2)}
                          </div>
                          <div className="text-[11px] font-mono text-slate-400">{fmtMoney(m.final_equity)}</div>
                        </div>

                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-3.5">
                          <div className="text-[10px] font-mono uppercase text-slate-400">Ann. Vol / Sharpe</div>
                          <div className="text-lg font-bold font-mono text-cyan-300 mt-1">
                            {fmtPct(m.annualized_volatility_pct, 2, false)}
                          </div>
                          <div className="text-[11px] font-mono text-slate-400">
                            Sharpe {fmtNum(m.sharpe_ratio)} • Sortino {fmtNum(m.sortino_ratio)}
                          </div>
                        </div>

                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-3.5">
                          <div className="text-[10px] font-mono uppercase text-slate-400">Max DD / Calmar</div>
                          <div className="text-lg font-bold font-mono text-rose-400 mt-1">
                            -{(m.max_drawdown_pct ?? 0).toFixed(2)}%
                          </div>
                          <div className="text-[11px] font-mono text-slate-400">
                            Calmar {fmtNum(m.calmar_ratio)} • UI {fmtNum(m.ulcer_index)} • CAGR {fmtPct(m.cagr_pct, 2)}
                          </div>
                        </div>

                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-3.5">
                          <div className="text-[10px] font-mono uppercase text-slate-400">Bar VaR 95% / CVaR 95%</div>
                          <div className="text-lg font-bold font-mono text-amber-300 mt-1">
                            -{fmtPct(m.var_95_pct, 3, false)}
                          </div>
                          <div className="text-[11px] font-mono text-slate-400">
                            CVaR 95%: -{fmtPct(m.cvar_95_pct, 3, false)} | 99%: -{fmtPct(m.cvar_99_pct, 3, false)}
                          </div>
                        </div>

                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-3.5">
                          <div className="text-[10px] font-mono uppercase text-slate-400">Beta / Turnover / Costs</div>
                          <div className="text-lg font-bold font-mono text-indigo-300 mt-1">
                            β {fmtNum(m.portfolio_beta, 3)}
                          </div>
                          <div className="text-[11px] font-mono text-slate-400" title={m.benchmark_note}>
                            Turn {m.cumulative_turnover_multiple.toFixed(2)}x • {fmtMoney(m.total_transaction_costs)}
                          </div>
                        </div>
                      </div>

                      {/* Equity Curve + Drawdown Chart */}
                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
                          <div className="flex items-center justify-between mb-3">
                            <h3 className="text-sm font-bold text-white flex items-center gap-2">
                              <Activity className="w-4 h-4 text-cyan-400" />
                              Portfolio Equity vs Equal-Weight Baseline
                            </h3>
                            <span className="text-[10px] font-mono text-slate-400">
                              Net after {activeReport.config.transaction_cost_bps} bps
                            </span>
                          </div>
                          <div className="h-64">
                            <ResponsiveContainer width="100%" height="100%">
                              <LineChart data={activeReport.equity_curve}>
                                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                                <XAxis dataKey="timestamp" tick={{ fontSize: 10, fill: '#94a3b8' }} hide />
                                <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} domain={['auto', 'auto']} />
                                <Tooltip
                                  contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 11 }}
                                />
                                <Legend wrapperStyle={{ fontSize: 11 }} />
                                <Line
                                  type="monotone"
                                  dataKey="portfolio_equity"
                                  name="Selected Portfolio"
                                  stroke="#06b6d4"
                                  strokeWidth={2}
                                  dot={false}
                                />
                                <Line
                                  type="monotone"
                                  dataKey="equal_weight_equity"
                                  name="Equal-Weight (1/N)"
                                  stroke="#94a3b8"
                                  strokeDasharray="4 4"
                                  strokeWidth={1.6}
                                  dot={false}
                                />
                              </LineChart>
                            </ResponsiveContainer>
                          </div>
                        </div>

                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
                          <div className="flex items-center justify-between mb-3">
                            <h3 className="text-sm font-bold text-white flex items-center gap-2">
                              <ShieldAlert className="w-4 h-4 text-rose-400" />
                              Portfolio Underwater Drawdown (%)
                            </h3>
                            <span className="text-[10px] font-mono text-rose-300">
                              Peak MaxDD: -{m.max_drawdown_pct.toFixed(2)}%
                            </span>
                          </div>
                          <div className="h-64">
                            <ResponsiveContainer width="100%" height="100%">
                              <AreaChart data={activeReport.equity_curve}>
                                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                                <XAxis dataKey="timestamp" hide />
                                <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} />
                                <Tooltip
                                  contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 11 }}
                                />
                                <Area
                                  type="monotone"
                                  dataKey="drawdown_pct"
                                  name="Drawdown %"
                                  stroke="#f43f5e"
                                  fill="#881337"
                                  fillOpacity={0.45}
                                />
                              </AreaChart>
                            </ResponsiveContainer>
                          </div>
                        </div>
                      </div>

                      {/* Allocation vs Risk Contribution Chart + Table + Concentration */}
                      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                        <div className="lg:col-span-5 bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
                          <h3 className="text-sm font-bold text-white mb-2 flex items-center gap-2">
                            <BarChart3 className="w-4 h-4 text-cyan-400" />
                            Weight Allocation vs Risk Contribution (%)
                          </h3>
                          {conc && (
                            <div className="flex flex-wrap gap-2 mb-3 text-[10px] font-mono">
                              <span className="px-2 py-0.5 rounded bg-cyan-950/60 border border-cyan-800/50 text-cyan-300">
                                Div. Ratio: {fmtNum(conc.diversification_ratio, 2)}x
                              </span>
                              <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                                Eff. N (W/RC): {conc.effective_n_weights} / {fmtNum(conc.effective_n_risk)}
                              </span>
                              <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                                HHI: {conc.herfindahl_index.toFixed(3)}
                              </span>
                            </div>
                          )}
                          <div className="h-56">
                            <ResponsiveContainer width="100%" height="100%">
                              <BarChart data={allocationChartData}>
                                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                                <XAxis dataKey="symbol" tick={{ fontSize: 10, fill: '#cbd5e1' }} />
                                <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} />
                                <Tooltip
                                  contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 11 }}
                                />
                                <Legend wrapperStyle={{ fontSize: 11 }} />
                                <Bar dataKey="weight_pct" name="Capital Weight %" fill="#06b6d4" radius={[3, 3, 0, 0]} />
                                <Bar dataKey="risk_pct" name="Risk Contrib %" fill="#a855f7" radius={[3, 3, 0, 0]} />
                              </BarChart>
                            </ResponsiveContainer>
                          </div>
                        </div>

                        <div className="lg:col-span-7 bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
                          <h3 className="text-sm font-bold text-white mb-3 flex items-center gap-2">
                            <Layers className="w-4 h-4 text-purple-400" />
                            Instrument Risk Decomposition & Coverage
                          </h3>
                          <div className="overflow-x-auto">
                            <table className="w-full text-left text-xs border-collapse">
                              <thead>
                                <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-400">
                                  <th className="py-2 px-2">Instrument</th>
                                  <th className="py-2 px-2">Class</th>
                                  <th className="py-2 px-2 text-right">Weight %</th>
                                  <th className="py-2 px-2 text-right">Standalone Vol</th>
                                  <th className="py-2 px-2 text-right">Risk Contrib %</th>
                                  <th className="py-2 px-2 text-right">Standalone Ret</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-slate-800/60 font-mono text-slate-200">
                                {activeReport.risk_contributions.map((row) => (
                                  <tr key={row.symbol} className="hover:bg-slate-800/40">
                                    <td className="py-2 px-2 font-semibold text-white">{row.symbol}</td>
                                    <td className="py-2 px-2 text-slate-400">{row.asset_class}</td>
                                    <td className="py-2 px-2 text-right text-cyan-300">{row.weight_pct.toFixed(2)}%</td>
                                    <td className="py-2 px-2 text-right">{fmtPct(row.standalone_vol_pct, 2, false)}</td>
                                    <td className="py-2 px-2 text-right text-purple-300">
                                      {fmtPct(row.risk_contribution_pct, 2, false)}
                                    </td>
                                    <td
                                      className={`py-2 px-2 text-right ${
                                        (row.standalone_return_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                                      }`}
                                    >
                                      {fmtPct(row.standalone_return_pct, 2)}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* SUB-TAB 2: CORRELATION HEATMAP, ROLLING CORRELATION & REGIME BREAKDOWN */}
                  {subTab === 'correlation-regime' && (
                    <div className="space-y-5">
                      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                        {/* Interactive Correlation Heatmap */}
                        <div className="lg:col-span-6 bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
                          <div className="flex items-center justify-between mb-3">
                            <h3 className="text-sm font-bold text-white">Interactive Historical Correlation Matrix</h3>
                            <span className="text-[11px] font-mono text-slate-400">
                              Avg Corr: {fmtNum(corr?.avg_pairwise_correlation, 3)}
                            </span>
                          </div>
                          {corr && (
                            <>
                              <div className="overflow-x-auto">
                                <table className="w-full border-collapse text-[11px] font-mono">
                                  <thead>
                                    <tr>
                                      <th className="p-1.5 text-left text-slate-400" />
                                      {corr.symbols.map((sym) => (
                                        <th key={sym} className="p-1.5 text-center text-slate-300">
                                          {sym}
                                        </th>
                                      ))}
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {corr.symbols.map((rowSym, i) => (
                                      <tr key={rowSym}>
                                        <td className="p-1.5 font-semibold text-slate-300">{rowSym}</td>
                                        {corr.symbols.map((colSym, j) => {
                                          const v = corr.matrix[i]?.[j] ?? null;
                                          return (
                                            <td
                                              key={`${rowSym}-${colSym}`}
                                              onMouseEnter={() => setHoveredCell({ a: rowSym, b: colSym, corr: v })}
                                              onMouseLeave={() => setHoveredCell(null)}
                                              className={`p-1.5 text-center border cursor-default ${corrCellStyle(v)}`}
                                            >
                                              {v !== null ? v.toFixed(2) : 'N/A'}
                                            </td>
                                          );
                                        })}
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                              <div className="mt-3 flex flex-wrap justify-between gap-2 text-[11px] font-mono text-slate-400">
                                <span>
                                  {hoveredCell
                                    ? `Pair ${hoveredCell.a} / ${hoveredCell.b}: ${
                                        hoveredCell.corr !== null ? hoveredCell.corr.toFixed(4) : 'N/A'
                                      }`
                                    : 'Hover a cell to inspect exact pairwise correlation'}
                                </span>
                                {corr.min_pair && corr.max_pair && (
                                  <span>
                                    Range: {corr.min_pair.pair} ({corr.min_pair.corr.toFixed(2)}) .. {corr.max_pair.pair} (
                                    {corr.max_pair.corr.toFixed(2)})
                                  </span>
                                )}
                              </div>
                            </>
                          )}
                        </div>

                        {/* Rolling Correlation */}
                        <div className="lg:col-span-6 bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
                          <div className="flex items-center justify-between mb-3">
                            <h3 className="text-sm font-bold text-white">
                              Rolling Pairwise Correlation ({corr?.rolling_window || 24}-Bar Window)
                            </h3>
                          </div>
                          <div className="h-64">
                            {rollingChartData.length === 0 ? (
                              <div className="h-full flex items-center justify-center text-xs text-slate-500">
                                Not enough aligned bars for rolling correlation series.
                              </div>
                            ) : (
                              <ResponsiveContainer width="100%" height="100%">
                                <LineChart data={rollingChartData}>
                                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                                  <XAxis dataKey="timestamp" hide />
                                  <YAxis domain={[-1, 1]} tick={{ fontSize: 10, fill: '#94a3b8' }} />
                                  <Tooltip
                                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 11 }}
                                  />
                                  <Legend wrapperStyle={{ fontSize: 11 }} />
                                  {(corr?.rolling_series || []).map((s, idx) => (
                                    <Line
                                      key={s.pair_label}
                                      type="monotone"
                                      dataKey={s.pair_label}
                                      stroke={LINE_COLORS[idx % LINE_COLORS.length]}
                                      strokeWidth={1.8}
                                      dot={false}
                                    />
                                  ))}
                                </LineChart>
                              </ResponsiveContainer>
                            )}
                          </div>
                        </div>
                      </div>

                      {/* Causal Regime-Aware Portfolio Breakdown */}
                      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
                        <div className="flex items-center justify-between mb-3">
                          <div>
                            <h3 className="text-sm font-bold text-white">
                              Causal Market-Regime Portfolio Performance
                            </h3>
                            <p className="text-[11px] text-slate-400">
                              Each bar return t is attributed strictly to prior regime state t-1 from anchor{' '}
                              {activeReport.regime_performance[0]?.regime_source_symbol || activeReport.config.symbols[0]}.
                            </p>
                          </div>
                        </div>
                        <div className="overflow-x-auto">
                          <table className="w-full text-left text-xs border-collapse">
                            <thead>
                              <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-400">
                                <th className="py-2 px-3">Regime</th>
                                <th className="py-2 px-3 text-right">Bars (% Time)</th>
                                <th className="py-2 px-3 text-right">Cum Return</th>
                                <th className="py-2 px-3 text-right">Ann. Vol</th>
                                <th className="py-2 px-3 text-right">Sharpe</th>
                                <th className="py-2 px-3 text-right">Max DD</th>
                                <th className="py-2 px-3 text-right">VaR 95%</th>
                                <th className="py-2 px-3">Sample Reliability</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800/60 font-mono text-slate-200">
                              {activeReport.regime_performance.map((reg) => (
                                <tr key={reg.regime} className="hover:bg-slate-800/40">
                                  <td className="py-2.5 px-3 font-sans font-semibold text-white">{reg.label}</td>
                                  <td className="py-2.5 px-3 text-right text-slate-300">
                                    {reg.bar_count} ({reg.pct_of_time.toFixed(1)}%)
                                  </td>
                                  <td
                                    className={`py-2.5 px-3 text-right ${
                                      (reg.cumulative_return_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                                    }`}
                                  >
                                    {fmtPct(reg.cumulative_return_pct, 2)}
                                  </td>
                                  <td className="py-2.5 px-3 text-right">{fmtPct(reg.annualized_volatility_pct, 2, false)}</td>
                                  <td className="py-2.5 px-3 text-right text-cyan-300">{fmtNum(reg.sharpe_ratio)}</td>
                                  <td className="py-2.5 px-3 text-right text-rose-300">
                                    {reg.max_drawdown_pct !== null && reg.max_drawdown_pct !== undefined
                                      ? `-${reg.max_drawdown_pct.toFixed(2)}%`
                                      : 'N/A'}
                                  </td>
                                  <td className="py-2.5 px-3 text-right text-amber-300">
                                    {reg.var_95_pct !== null && reg.var_95_pct !== undefined
                                      ? `-${reg.var_95_pct.toFixed(3)}%`
                                      : 'N/A'}
                                  </td>
                                  <td className="py-2.5 px-3 font-sans text-[11px]">
                                    {reg.sample_sufficient ? (
                                      <span className="text-emerald-400 inline-flex items-center gap-1">
                                        <CheckCircle2 className="w-3 h-3" /> Adequate
                                      </span>
                                    ) : (
                                      <span className="text-amber-300" title={reg.insufficiency_reason || ''}>
                                        Exploratory ({reg.bar_count} bars)
                                      </span>
                                    )}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* SUB-TAB 3: OPTIMIZERS, STRESS TESTING & OOS VALIDATION */}
                  {subTab === 'optimization-stress-validation' && (
                    <div className="space-y-5">
                      {/* Optimization Comparison */}
                      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
                        <h3 className="text-sm font-bold text-white mb-1 flex items-center gap-2">
                          <GitBranch className="w-4 h-4 text-cyan-400" />
                          Portfolio Optimization Comparison (Train-Fitted → Untouched OOS Evaluation)
                        </h3>
                        <p className="text-[11px] text-slate-400 mb-3">
                          All optimizer weights are estimated strictly on the chronological training window ({val?.train_bars ?? 0}{' '}
                          bars) and evaluated out-of-sample on the untouched test window ({val?.test_bars ?? 0} bars).
                        </p>
                        <div className="overflow-x-auto">
                          <table className="w-full text-left text-xs border-collapse">
                            <thead>
                              <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-400">
                                <th className="py-2 px-3">Method</th>
                                <th className="py-2 px-3 text-right">Train Sharpe</th>
                                <th className="py-2 px-3 text-right">OOS Return</th>
                                <th className="py-2 px-3 text-right">OOS Vol</th>
                                <th className="py-2 px-3 text-right">OOS Sharpe</th>
                                <th className="py-2 px-3 text-right">OOS MaxDD</th>
                                <th className="py-2 px-3 text-right">Div Ratio</th>
                                <th className="py-2 px-3">Top Allocations</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800/60 font-mono text-slate-200">
                              {activeReport.optimization_comparison.map((opt) => {
                                const topW = Object.entries(opt.weights)
                                  .sort((a, b) => b[1] - a[1])
                                  .slice(0, 4)
                                  .map(([s, w]) => `${s} ${(w * 100).toFixed(0)}%`)
                                  .join(' • ');
                                return (
                                  <tr
                                    key={opt.method}
                                    className={
                                      opt.method === activeReport.config.optimization_method
                                        ? 'bg-cyan-950/25'
                                        : 'hover:bg-slate-800/40'
                                    }
                                  >
                                    <td className="py-2.5 px-3 font-sans font-semibold text-white">{opt.label}</td>
                                    <td className="py-2.5 px-3 text-right text-slate-300">{fmtNum(opt.train_sharpe)}</td>
                                    <td
                                      className={`py-2.5 px-3 text-right ${
                                        (opt.oos_metrics?.total_return_pct ?? 0) >= 0
                                          ? 'text-emerald-400'
                                          : 'text-rose-400'
                                      }`}
                                    >
                                      {fmtPct(opt.oos_metrics?.total_return_pct, 2)}
                                    </td>
                                    <td className="py-2.5 px-3 text-right">
                                      {fmtPct(opt.oos_metrics?.annualized_volatility_pct, 2, false)}
                                    </td>
                                    <td className="py-2.5 px-3 text-right text-cyan-300">
                                      {fmtNum(opt.oos_metrics?.sharpe_ratio)}
                                    </td>
                                    <td className="py-2.5 px-3 text-right text-rose-300">
                                      {opt.oos_metrics ? `-${opt.oos_metrics.max_drawdown_pct.toFixed(2)}%` : 'N/A'}
                                    </td>
                                    <td className="py-2.5 px-3 text-right">
                                      {fmtNum(opt.concentration.diversification_ratio)}x
                                    </td>
                                    <td className="py-2.5 px-3 text-[11px] text-slate-300">{topW}</td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      </div>

                      {/* Stress Testing: Historical vs Hypothetical Separated Explicitly */}
                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg space-y-3">
                          <div className="flex items-center justify-between">
                            <h3 className="text-sm font-bold text-white">Historical Observed Stress Scenarios</h3>
                            <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-emerald-950/60 border border-emerald-700/40 text-emerald-300">
                              Real Stored Data
                            </span>
                          </div>
                          {historicalScenarios.map((sc) => (
                            <div key={sc.scenario_id} className="p-3 rounded-lg bg-[#0d1627] border border-[#16233b] space-y-1">
                              <div className="flex items-center justify-between text-xs">
                                <span className="font-semibold text-white">{sc.scenario_name}</span>
                                <span className="font-mono font-bold text-rose-400">
                                  {fmtPct(sc.portfolio_impact_pct, 2)} ({fmtMoney(sc.portfolio_impact_abs, true)})
                                </span>
                              </div>
                              <p className="text-[11px] text-slate-400">{sc.description}</p>
                              {sc.worst_instrument && (
                                <div className="text-[10px] font-mono text-slate-400">
                                  Largest drag: {sc.worst_instrument} • Window: {sc.window_period}
                                </div>
                              )}
                            </div>
                          ))}
                        </div>

                        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg space-y-3">
                          <div className="flex items-center justify-between">
                            <h3 className="text-sm font-bold text-white">Hypothetical Stress Simulations</h3>
                            <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-amber-950/60 border border-amber-700/40 text-amber-300">
                              Simulated What-If Shocks
                            </span>
                          </div>
                          {hypotheticalScenarios.map((sc) => (
                            <div key={sc.scenario_id} className="p-3 rounded-lg bg-[#0d1627] border border-[#16233b] space-y-1">
                              <div className="flex items-center justify-between text-xs">
                                <span className="font-semibold text-white">{sc.scenario_name}</span>
                                <span className="font-mono font-bold text-amber-300">
                                  {fmtPct(sc.portfolio_impact_pct, 2)} ({fmtMoney(sc.portfolio_impact_abs, true)})
                                </span>
                              </div>
                              <p className="text-[11px] text-slate-400">{sc.description}</p>
                              {(sc.stressed_volatility_pct || sc.stressed_var_95_pct) && (
                                <div className="text-[10px] font-mono text-slate-300">
                                  Stressed Vol: {fmtPct(sc.stressed_volatility_pct, 2, false)} • Stressed 95% VaR: -
                                  {fmtPct(sc.stressed_var_95_pct, 3, false)}
                                </div>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Validation Tables */}
                      {val && (
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
                          <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-4 shadow-lg">
                            <h4 className="text-xs font-bold uppercase tracking-wider text-white mb-2">
                              Walk-Forward OOS Folds ({val.walk_forward_splits.length})
                            </h4>
                            <div className="space-y-2 text-[11px] font-mono">
                              {val.walk_forward_splits.map((f) => (
                                <div key={f.fold_id} className="p-2 rounded bg-[#0d1627] border border-slate-800">
                                  <div className="flex justify-between text-slate-300">
                                    <span>Fold {f.fold_id} (OOS {f.test_bars}b)</span>
                                    <span className={f.oos_total_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                                      {fmtPct(f.oos_total_return_pct, 2)} (vs 1/N {fmtPct(f.equal_weight_oos_return_pct, 2)})
                                    </span>
                                  </div>
                                  <div className="text-[10px] text-slate-500">
                                    Sharpe {fmtNum(f.oos_sharpe_ratio)} • MaxDD -{f.oos_max_drawdown_pct.toFixed(2)}%
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>

                          <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-4 shadow-lg">
                            <h4 className="text-xs font-bold uppercase tracking-wider text-white mb-2">
                              Transaction Cost & Weight Sensitivity
                            </h4>
                            <div className="space-y-2 text-[11px] font-mono">
                              {val.cost_sensitivity.map((c) => (
                                <div key={c.cost_bps} className="flex justify-between border-b border-slate-800/60 pb-1">
                                  <span className="text-slate-400">{c.cost_bps} bps</span>
                                  <span className="text-slate-200">
                                    {fmtPct(c.total_return_pct, 2)} (drag {c.cost_drag_pct.toFixed(3)}%)
                                  </span>
                                </div>
                              ))}
                              <div className="pt-2 text-[10px] uppercase text-slate-400">Weight Perturbations</div>
                              {val.weight_sensitivity.map((w) => (
                                <div key={w.perturbation_label} className="flex justify-between text-slate-300">
                                  <span className="truncate max-w-[145px]" title={w.perturbation_label}>
                                    {w.perturbation_label}
                                  </span>
                                  <span>
                                    {fmtPct(w.total_return_pct, 2)} (SR {fmtNum(w.sharpe_ratio)})
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>

                          <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-4 shadow-lg">
                            <h4 className="text-xs font-bold uppercase tracking-wider text-white mb-2">
                              Rebalancing Frequency Comparison
                            </h4>
                            <div className="space-y-2 text-[11px] font-mono">
                              {val.rebalance_comparison.map((rb) => (
                                <div key={rb.rebalance_frequency} className="p-2 rounded bg-[#0d1627] border border-slate-800">
                                  <div className="flex justify-between">
                                    <span className="text-white uppercase">{rb.rebalance_frequency}</span>
                                    <span className={rb.total_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                                      {fmtPct(rb.total_return_pct, 2)}
                                    </span>
                                  </div>
                                  <div className="text-[10px] text-slate-400">
                                    SR {fmtNum(rb.sharpe_ratio)} • Turn {rb.cumulative_turnover_multiple.toFixed(2)}x •{' '}
                                    {fmtMoney(rb.total_transaction_costs)}
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        </div>
                      )}

                      {/* Limitations & Methodology */}
                      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-4 text-[11px] text-slate-400 space-y-1.5">
                        <div className="text-xs font-semibold text-slate-200">Research Disclosures & Bias Controls</div>
                        {(activeReport.limitations || []).map((lim, i) => (
                          <div key={i}>• {lim}</div>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default PortfolioLabView;
