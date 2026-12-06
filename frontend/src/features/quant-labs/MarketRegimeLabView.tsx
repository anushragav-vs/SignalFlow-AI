import React, { useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Calendar,
  Compass,
  Filter,
  GitBranch,
  Layers,
  Play,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type {
  ConditionalBreakdownItem,
  ConditionalEventItem,
  ConditionalRegimeEventsResponse,
  ConditionalRegimeOverviewResponse,
  EventConclusionTier,
  EventWindow,
  MarketRegimeDistributionResponse,
  MarketRegimeTimelineResponse,
  MarketRegimeType,
  RegimeTimeframe,
  UniverseInstrument,
} from '../../types';

interface MarketRegimeLabViewProps {
  universeInstruments: UniverseInstrument[];
  timelineSymbol: string;
  regimeTimeframe: RegimeTimeframe;
  selectedSymbolFilter: string;
  selectedSentiment: string;
  selectedRegimeFilter: string;
  selectedWindow: EventWindow;
  startDate: string;
  endDate: string;
  timeline: MarketRegimeTimelineResponse | null;
  universeDistribution: MarketRegimeDistributionResponse | null;
  conditionalOverview: ConditionalRegimeOverviewResponse | null;
  conditionalEvents: ConditionalRegimeEventsResponse | null;
  isLoading: boolean;
  isRunningConditional: boolean;
  actionNotice: string | null;
  onChangeTimelineSymbol: (val: string) => void;
  onChangeRegimeTimeframe: (val: RegimeTimeframe) => void;
  onChangeSelectedSymbolFilter: (val: string) => void;
  onChangeSelectedSentiment: (val: string) => void;
  onChangeSelectedRegimeFilter: (val: string) => void;
  onChangeSelectedWindow: (val: EventWindow) => void;
  onChangeStartDate: (val: string) => void;
  onChangeEndDate: (val: string) => void;
  onRecalculateTimeline: () => void;
  onRunConditionalAnalysis: () => void;
  onRefresh: () => void;
}

const REGIMES_ORDER: MarketRegimeType[] = [
  'TRENDING',
  'RANGING',
  'HIGH_VOLATILITY',
  'LOW_VOLATILITY',
];

const REGIME_META: Record<
  MarketRegimeType,
  { label: string; color: string; bgClass: string; textClass: string; borderClass: string }
> = {
  TRENDING: {
    label: 'Trending',
    color: '#06b6d4',
    bgClass: 'bg-cyan-500/15',
    textClass: 'text-cyan-300',
    borderClass: 'border-cyan-500/40',
  },
  RANGING: {
    label: 'Ranging',
    color: '#64748b',
    bgClass: 'bg-slate-500/15',
    textClass: 'text-slate-300',
    borderClass: 'border-slate-500/40',
  },
  HIGH_VOLATILITY: {
    label: 'High Volatility',
    color: '#f43f5e',
    bgClass: 'bg-rose-500/15',
    textClass: 'text-rose-300',
    borderClass: 'border-rose-500/40',
  },
  LOW_VOLATILITY: {
    label: 'Low Volatility',
    color: '#10b981',
    bgClass: 'bg-emerald-500/15',
    textClass: 'text-emerald-300',
    borderClass: 'border-emerald-500/40',
  },
};

const REGIME_TIMEFRAMES: RegimeTimeframe[] = ['5m', '15m', '1h', '4h', '1D'];
const EVENT_WINDOWS: EventWindow[] = ['5m', '15m', '1h', '1d', '5d'];

function fmtPct(val: number | null | undefined, digits: number = 3): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  const pct = val * 100;
  return `${pct >= 0 ? '+' : ''}${pct.toFixed(digits)}%`;
}

function fmtRatePct(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  return `${(val * 100).toFixed(1)}%`;
}

function fmtNum(val: number | null | undefined, digits: number = 4): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  return val.toFixed(digits);
}

function fmtDuration(mins: number): string {
  if (!Number.isFinite(mins) || mins <= 0) return '0m';
  if (mins >= 1440) return `${(mins / 1440).toFixed(1)}d`;
  if (mins >= 60) return `${(mins / 60).toFixed(1)}h`;
  return `${Math.round(mins)}m`;
}

function conclusionBadge(tier?: EventConclusionTier, isSig?: boolean) {
  if (tier === 'statistically_supported' || isSig) {
    return (
      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-emerald-950/60 border border-emerald-700/60 text-emerald-300">
        Supported (Holm p &lt; 0.05)
      </span>
    );
  }
  if (tier === 'exploratory_unadjusted_only') {
    return (
      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-950/60 border border-amber-700/60 text-amber-300">
        Exploratory Only
      </span>
    );
  }
  if (tier === 'non_directional_baseline') {
    return (
      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 border border-slate-600 text-slate-300">
        Non-Directional Baseline
      </span>
    );
  }
  if (tier === 'not_significant') {
    return (
      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
        Not Significant
      </span>
    );
  }
  return (
    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-400">
      Insufficient Sample
    </span>
  );
}

function regimePill(regime: string) {
  const meta = REGIME_META[regime as MarketRegimeType];
  if (!meta) {
    return (
      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-400">
        {regime}
      </span>
    );
  }
  return (
    <span
      className={`text-[10px] font-mono font-semibold px-2 py-0.5 rounded border ${meta.bgClass} ${meta.textClass} ${meta.borderClass}`}
    >
      {meta.label}
    </span>
  );
}

export const MarketRegimeLabView: React.FC<MarketRegimeLabViewProps> = ({
  universeInstruments,
  timelineSymbol,
  regimeTimeframe,
  selectedSymbolFilter,
  selectedSentiment,
  selectedRegimeFilter,
  selectedWindow,
  startDate,
  endDate,
  timeline,
  universeDistribution,
  conditionalOverview,
  conditionalEvents,
  isLoading,
  isRunningConditional,
  actionNotice,
  onChangeTimelineSymbol,
  onChangeRegimeTimeframe,
  onChangeSelectedSymbolFilter,
  onChangeSelectedSentiment,
  onChangeSelectedRegimeFilter,
  onChangeSelectedWindow,
  onChangeStartDate,
  onChangeEndDate,
  onRecalculateTimeline,
  onRunConditionalAnalysis,
  onRefresh,
}) => {
  const [selectedEvent, setSelectedEvent] = useState<ConditionalEventItem | null>(null);
  const [primaryOnly, setPrimaryOnly] = useState<boolean>(true);

  const distRows = useMemo(() => timeline?.distribution || [], [timeline]);

  const totalIntervalDuration = useMemo(() => {
    const ivs = timeline?.intervals || [];
    const sum = ivs.reduce((acc, iv) => acc + Math.max(iv.duration_minutes, 1), 0);
    return sum > 0 ? sum : 1;
  }, [timeline]);

  // Conditional grouped bar chart: for each Regime, compare Bullish / Bearish / Neutral Mean AR (%)
  const conditionalChartData = useMemo(() => {
    const matrix = conditionalOverview?.conditional_matrix || [];
    return REGIMES_ORDER.map((reg) => {
      const findMeanArPct = (sent: string) => {
        const row = matrix.find((m) => m.regime === reg && m.sentiment === sent);
        if (!row || row.mean_abnormal_return === null || row.mean_abnormal_return === undefined) return null;
        return Number((row.mean_abnormal_return * 100).toFixed(4));
      };
      return {
        regime: REGIME_META[reg].label,
        regime_key: reg,
        Bullish: findMeanArPct('Bullish'),
        Bearish: findMeanArPct('Bearish'),
        Neutral: findMeanArPct('Neutral'),
      };
    });
  }, [conditionalOverview]);

  const matrixRows: ConditionalBreakdownItem[] = useMemo(() => {
    return conditionalOverview?.conditional_matrix || [];
  }, [conditionalOverview]);

  const regimeSummaryRows: ConditionalBreakdownItem[] = useMemo(() => {
    return conditionalOverview?.regime_summaries || [];
  }, [conditionalOverview]);

  const transitionSummaryRows: ConditionalBreakdownItem[] = useMemo(() => {
    return conditionalOverview?.transition_conditioned_summaries || [];
  }, [conditionalOverview]);

  const visibleEvents = useMemo(() => {
    const raw = conditionalEvents?.events || [];
    if (!primaryOnly) return raw;
    return raw.filter((e) => e.is_primary_in_group);
  }, [conditionalEvents, primaryOnly]);

  const warnings = useMemo(() => {
    const list: string[] = [];
    if (timeline?.data_warnings) list.push(...timeline.data_warnings);
    if (conditionalOverview?.overall_summary?.warnings) {
      for (const w of conditionalOverview.overall_summary.warnings) {
        if (!list.includes(w)) list.push(w);
      }
    }
    return list;
  }, [timeline, conditionalOverview]);

  return (
    <div className="space-y-5">
      {/* Header & Controls Bar */}
      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <Compass className="w-4 h-4 text-cyan-400" />
              <h2 className="text-sm font-bold text-white">
                Market Regime Detection &amp; Conditional Signal Analysis Engine
              </h2>
              {conditionalOverview?.run_id && (
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300">
                  Run {conditionalOverview.run_id}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Classifies historical market structure strictly causally (HIGH_VOLATILITY &rarr; TRENDING &rarr; LOW_VOLATILITY &rarr; RANGING)
              using ADX, normalized ATR, realized volatility, MA slope, efficiency ratio, and rolling volatility percentile,
              then tests whether Bullish, Bearish, and Neutral news signals behave differently across regimes.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={onRecalculateTimeline}
              disabled={isLoading}
              className="px-3 py-1.5 rounded-lg bg-[#0d1627] hover:bg-slate-800 border border-[#16233b] text-slate-200 text-xs font-medium flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
              <span>Recalculate Regimes</span>
            </button>

            <button
              onClick={onRefresh}
              disabled={isLoading}
              className="px-3 py-1.5 rounded-lg bg-[#0d1627] hover:bg-slate-800 border border-[#16233b] text-slate-200 text-xs font-medium flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
              <span>Reload</span>
            </button>

            <button
              onClick={onRunConditionalAnalysis}
              disabled={isRunningConditional}
              className="px-3.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              <span>{isRunningConditional ? 'Running Analysis...' : 'Run Conditional Analysis'}</span>
            </button>
          </div>
        </div>

        {/* Filter Controls */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 pt-2 border-t border-slate-800/80">
          <div>
            <label className="text-[10px] font-mono text-slate-400 flex items-center gap-1 mb-1">
              <Layers className="w-3 h-3" /> Timeline Instrument
            </label>
            <select
              aria-label="Regime Timeline Instrument"
              value={timelineSymbol}
              onChange={(e) => onChangeTimelineSymbol(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-xs font-mono text-white"
            >
              {universeInstruments.map((inst) => (
                <option key={inst.symbol} value={inst.symbol}>
                  {inst.symbol} — {inst.company_name || inst.display_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-[10px] font-mono text-slate-400 flex items-center gap-1 mb-1">
              <Activity className="w-3 h-3" /> Regime Bar Timeframe
            </label>
            <select
              aria-label="Regime Bar Timeframe"
              value={regimeTimeframe}
              onChange={(e) => onChangeRegimeTimeframe(e.target.value as RegimeTimeframe)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-xs font-mono text-white"
            >
              {REGIME_TIMEFRAMES.map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-[10px] font-mono text-slate-400 flex items-center gap-1 mb-1">
              <Filter className="w-3 h-3" /> Study Scope
            </label>
            <select
              aria-label="Conditional Instrument Filter"
              value={selectedSymbolFilter}
              onChange={(e) => onChangeSelectedSymbolFilter(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-xs font-mono text-white"
            >
              <option value="ALL">All Active Instruments</option>
              {universeInstruments.map((inst) => (
                <option key={inst.symbol} value={inst.symbol}>
                  {inst.symbol} ({inst.asset_class})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-[10px] font-mono text-slate-400 flex items-center gap-1 mb-1">
              <Filter className="w-3 h-3" /> Sentiment / Regime
            </label>
            <div className="flex gap-1.5">
              <select
                aria-label="Conditional Sentiment Filter"
                value={selectedSentiment}
                onChange={(e) => onChangeSelectedSentiment(e.target.value)}
                className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-xs font-mono text-white"
              >
                <option value="ALL">All Sent.</option>
                <option value="Bullish">Bullish</option>
                <option value="Bearish">Bearish</option>
                <option value="Neutral">Neutral</option>
              </select>
              <select
                aria-label="Conditional Regime Filter"
                value={selectedRegimeFilter}
                onChange={(e) => onChangeSelectedRegimeFilter(e.target.value)}
                className="w-1/2 px-2 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-xs font-mono text-white"
              >
                <option value="ALL">All Regimes</option>
                {REGIMES_ORDER.map((r) => (
                  <option key={r} value={r}>
                    {REGIME_META[r].label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="text-[10px] font-mono text-slate-400 flex items-center gap-1 mb-1">
              <BarChart3 className="w-3 h-3" /> Event Horizon
            </label>
            <select
              aria-label="Conditional Event Horizon"
              value={selectedWindow}
              onChange={(e) => onChangeSelectedWindow(e.target.value as EventWindow)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-xs font-mono text-white"
            >
              {EVENT_WINDOWS.map((w) => (
                <option key={w} value={w}>
                  {w} Horizon
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-[10px] font-mono text-slate-400 flex items-center gap-1 mb-1">
              <Calendar className="w-3 h-3" /> Date Range
            </label>
            <div className="flex gap-1">
              <input
                type="date"
                aria-label="Regime Start Date"
                value={startDate}
                onChange={(e) => onChangeStartDate(e.target.value)}
                className="w-1/2 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-[11px] font-mono text-white"
              />
              <input
                type="date"
                aria-label="Regime End Date"
                value={endDate}
                onChange={(e) => onChangeEndDate(e.target.value)}
                className="w-1/2 px-1.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#16233b] text-[11px] font-mono text-white"
              />
            </div>
          </div>
        </div>

        {actionNotice && (
          <div className="px-3 py-2 rounded-lg bg-cyan-950/40 border border-cyan-700/50 text-xs text-cyan-200 font-mono">
            {actionNotice}
          </div>
        )}
      </div>

      {/* Current Instrument Regime Snapshot */}
      {timeline && (
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="text-xs font-mono uppercase tracking-wider text-slate-400">
                Current Causal Regime ({timeline.symbol} • {timeline.timeframe})
              </span>
              {timeline.current_regime ? (
                regimePill(timeline.current_regime)
              ) : (
                <span className="text-xs font-mono text-amber-300">Insufficient Historical Bars</span>
              )}
            </div>
            <div className="text-[11px] font-mono text-slate-400">
              {timeline.classified_bar_count} classified / {timeline.candle_count} clean candles (warmup: {timeline.warmup_bars}, skipped: {timeline.incomplete_skipped}, gaps: {timeline.gap_count})
            </div>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
            <div className="p-2.5 rounded-lg bg-[#0d1627] border border-[#16233b]">
              <div className="text-[10px] font-mono text-slate-400">ADX (14)</div>
              <div className="text-sm font-mono font-bold text-white mt-0.5">
                {fmtNum(timeline.current_features?.adx, 2)}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#0d1627] border border-[#16233b]">
              <div className="text-[10px] font-mono text-slate-400">Normalized ATR</div>
              <div className="text-sm font-mono font-bold text-white mt-0.5">
                {timeline.current_features?.atr_norm !== null && timeline.current_features?.atr_norm !== undefined
                  ? `${(timeline.current_features.atr_norm * 100).toFixed(3)}%`
                  : 'N/A'}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#0d1627] border border-[#16233b]">
              <div className="text-[10px] font-mono text-slate-400">Realized Vol</div>
              <div className="text-sm font-mono font-bold text-white mt-0.5">
                {timeline.current_features?.realized_vol !== null && timeline.current_features?.realized_vol !== undefined
                  ? `${(timeline.current_features.realized_vol * 100).toFixed(3)}%`
                  : 'N/A'}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#0d1627] border border-[#16233b]">
              <div className="text-[10px] font-mono text-slate-400">MA Slope / Bar</div>
              <div className="text-sm font-mono font-bold text-white mt-0.5">
                {fmtPct(timeline.current_features?.ma_slope_norm, 3)}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#0d1627] border border-[#16233b]">
              <div className="text-[10px] font-mono text-slate-400">Efficiency Ratio</div>
              <div className="text-sm font-mono font-bold text-white mt-0.5">
                {fmtNum(timeline.current_features?.efficiency_ratio, 3)}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#0d1627] border border-[#16233b]">
              <div className="text-[10px] font-mono text-slate-400">Vol Percentile</div>
              <div className="text-sm font-mono font-bold text-cyan-300 mt-0.5">
                {fmtRatePct(timeline.current_features?.vol_percentile)}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Regime Distribution + Historical Transition Matrix */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300">
              Historical Time Spent by Regime ({timeline?.symbol || timelineSymbol})
            </h3>
            <span className="text-[10px] font-mono text-slate-400">
              {timeline?.total_transitions ?? 0} Transitions
            </span>
          </div>

          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={distRows} margin={{ top: 10, right: 10, left: 0, bottom: 5 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="regime_label" tick={{ fill: '#94a3b8', fontSize: 10 }} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} unit="%" />
                <Tooltip
                  contentStyle={{ backgroundColor: '#090f1d', borderColor: '#1e3a5f', fontSize: 11 }}
                  formatter={(v: any) => [`${Number(v).toFixed(2)}%`, 'Time Share']}
                />
                <Bar dataKey="pct_time" name="% Time">
                  {distRows.map((entry) => (
                    <Cell
                      key={entry.regime}
                      fill={REGIME_META[entry.regime]?.color || '#06b6d4'}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {distRows.map((row) => (
              <div key={row.regime} className="p-2 rounded-lg bg-[#0d1627] border border-[#16233b]">
                <div className="text-[10px] font-mono text-slate-400">{row.regime_label}</div>
                <div className="text-sm font-mono font-bold text-white">{row.pct_time.toFixed(1)}%</div>
                <div className="text-[10px] font-mono text-slate-400">
                  {row.interval_count} seg • avg {fmtDuration(row.avg_duration_minutes)}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Regime Transition Matrix */}
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
              <GitBranch className="w-3.5 h-3.5 text-cyan-400" />
              Regime Transition Matrix (Empirical Row Probabilities)
            </h3>
            <span className="text-[10px] font-mono text-slate-400">From &rarr; To</span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono">
              <thead>
                <tr className="text-slate-400 border-b border-slate-800">
                  <th className="py-1.5 text-left">From \ To</th>
                  {REGIMES_ORDER.map((r) => (
                    <th key={r} className="py-1.5 text-right">{REGIME_META[r].label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {REGIMES_ORDER.map((rFrom) => (
                  <tr key={rFrom} className="border-b border-slate-800/60">
                    <td className="py-2 text-slate-200 font-semibold">{REGIME_META[rFrom].label}</td>
                    {REGIMES_ORDER.map((rTo) => {
                      const prob = timeline?.transition_matrix?.[rFrom]?.[rTo] ?? 0;
                      const match = timeline?.transitions?.find(
                        (t) => t.from_regime === rFrom && t.to_regime === rTo
                      );
                      const cnt = match?.transition_count ?? 0;
                      return (
                        <td
                          key={rTo}
                          className={`py-2 text-right ${
                            prob > 0.35 ? 'text-cyan-300 font-bold' : prob > 0 ? 'text-slate-200' : 'text-slate-600'
                          }`}
                        >
                          {rFrom === rTo ? '—' : `${(prob * 100).toFixed(0)}% (${cnt})`}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {transitionSummaryRows.length > 0 && (
            <div className="pt-2 border-t border-slate-800 space-y-1.5">
              <div className="text-[10px] font-mono uppercase text-slate-400">
                Signal Effectiveness: Post-Transition (&le;24h) vs Established Regime
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {transitionSummaryRows.map((tr) => (
                  <div key={tr.slice_key} className="p-2 rounded-lg bg-[#0d1627] border border-[#16233b] text-[11px] font-mono">
                    <div className="text-slate-200 font-semibold">{tr.slice_label}</div>
                    <div className="text-slate-400 mt-0.5">
                      N={tr.valid_observations} • Mean AR: <span className="text-cyan-300">{fmtPct(tr.mean_abnormal_return)}</span> • Dir Acc: {fmtRatePct(tr.directional_accuracy)}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Historical Regime Timeline Visualization */}
      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300">
            Historical Regime Timeline ({timeline?.intervals?.length ?? 0} Contiguous Segments)
          </h3>
          {timeline?.coverage_start && timeline?.coverage_end && (
            <span className="text-[10px] font-mono text-slate-400">
              {timeline.coverage_start.slice(0, 16)} &rarr; {timeline.coverage_end.slice(0, 16)} UTC
            </span>
          )}
        </div>

        {(timeline?.intervals?.length || 0) > 0 ? (
          <>
            <div className="w-full h-7 rounded-lg overflow-hidden flex border border-[#16233b] bg-[#0d1627]">
              {timeline!.intervals.map((iv, idx) => {
                const widthPct = Math.max(0.4, (Math.max(iv.duration_minutes, 1) / totalIntervalDuration) * 100);
                return (
                  <div
                    key={`${iv.start_timestamp}-${idx}`}
                    style={{
                      width: `${widthPct}%`,
                      backgroundColor: REGIME_META[iv.regime]?.color || '#64748b',
                    }}
                    title={`${REGIME_META[iv.regime]?.label || iv.regime}: ${iv.start_timestamp} -> ${iv.end_timestamp} (${fmtDuration(iv.duration_minutes)}, ${iv.bar_count} bars)`}
                    className="h-full border-r border-[#080e1c]/50"
                  />
                );
              })}
            </div>

            <div className="overflow-x-auto max-h-56 overflow-y-auto">
              <table className="w-full text-[11px] font-mono">
                <thead className="sticky top-0 bg-[#090f1d]">
                  <tr className="text-slate-400 border-b border-slate-800">
                    <th className="py-1.5 text-left">Regime</th>
                    <th className="py-1.5 text-left">Start (UTC)</th>
                    <th className="py-1.5 text-left">End (UTC)</th>
                    <th className="py-1.5 text-right">Duration</th>
                    <th className="py-1.5 text-right">Bars</th>
                    <th className="py-1.5 text-right">Mean ADX</th>
                    <th className="py-1.5 text-right">Mean ATR %</th>
                  </tr>
                </thead>
                <tbody>
                  {timeline!.intervals.slice(-25).reverse().map((iv) => (
                    <tr key={iv.start_timestamp} className="border-b border-slate-800/50">
                      <td className="py-1.5">{regimePill(iv.regime)}</td>
                      <td className="py-1.5 text-slate-300">{iv.start_timestamp.slice(0, 19).replace('T', ' ')}</td>
                      <td className="py-1.5 text-slate-300">{iv.end_timestamp.slice(0, 19).replace('T', ' ')}</td>
                      <td className="py-1.5 text-right text-slate-200">{fmtDuration(iv.duration_minutes)}</td>
                      <td className="py-1.5 text-right text-slate-300">{iv.bar_count}</td>
                      <td className="py-1.5 text-right text-slate-300">{fmtNum(iv.mean_adx, 1)}</td>
                      <td className="py-1.5 text-right text-slate-300">
                        {iv.mean_atr_norm !== null && iv.mean_atr_norm !== undefined
                          ? `${(iv.mean_atr_norm * 100).toFixed(3)}%`
                          : 'N/A'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <div className="py-6 text-center text-xs text-slate-400">
            No regime timeline intervals available for this instrument/timeframe with current candle coverage.
          </div>
        )}
      </div>

      {/* Conditional Bullish / Bearish / Neutral Comparison */}
      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300">
              Conditional Signal Performance Across Market Regimes ({selectedWindow} Horizon)
            </h3>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Compares Bullish, Bearish, and non-directional Neutral baseline abnormal returns stratified strictly by pre-event regime.
            </p>
          </div>
          {conditionalOverview?.has_run && conditionalOverview.overall_summary && (
            <div>
              {conclusionBadge(
                conditionalOverview.overall_summary.conclusion_tier,
                conditionalOverview.overall_summary.is_statistically_significant
              )}
            </div>
          )}
        </div>

        {!conditionalOverview?.has_run ? (
          <div className="p-6 rounded-xl bg-[#0d1627] border border-dashed border-[#1e3154] text-center space-y-2">
            <p className="text-xs text-slate-300">
              {conditionalOverview?.message || 'No Conditional Market Regime Analysis run persisted yet.'}
            </p>
            <button
              onClick={onRunConditionalAnalysis}
              disabled={isRunningConditional}
              className="px-4 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              {isRunningConditional ? 'Running...' : 'Execute Conditional Signal Study'}
            </button>
          </div>
        ) : (
          <>
            {/* Regime overall cards */}
            {regimeSummaryRows.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {regimeSummaryRows.map((row) => (
                  <div key={row.slice_key} className="p-3 rounded-lg bg-[#0d1627] border border-[#16233b] space-y-1">
                    <div className="flex items-center justify-between">
                      {regimePill(row.regime)}
                      <span className="text-[10px] font-mono text-slate-400">
                        N={row.valid_observations} (cl={row.overlapping_cluster_count})
                      </span>
                    </div>
                    <div className="text-sm font-mono font-bold text-white pt-1">
                      Mean AR: {fmtPct(row.mean_abnormal_return)}
                    </div>
                    <div className="text-[11px] font-mono text-slate-400">
                      Dir Acc: {fmtRatePct(row.directional_accuracy)} • Holm p: {fmtNum(row.holm_adjusted_p_value, 4)}
                    </div>
                    <div className="pt-1">{conclusionBadge(row.conclusion_tier, row.is_statistically_significant)}</div>
                  </div>
                ))}
              </div>
            )}

            {/* Chart: Bullish / Bearish / Neutral Mean AR across regimes */}
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={conditionalChartData} margin={{ top: 10, right: 16, left: 0, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="regime" tick={{ fill: '#94a3b8', fontSize: 10 }} />
                  <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} unit="%" />
                  <ReferenceLine y={0} stroke="#475569" />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#090f1d', borderColor: '#1e3a5f', fontSize: 11 }}
                    formatter={(v: any) => [`${Number(v).toFixed(4)}%`, 'Mean AR']}
                  />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="Bullish" fill="#10b981" name="Bullish AR %" />
                  <Bar dataKey="Bearish" fill="#f43f5e" name="Bearish AR %" />
                  <Bar dataKey="Neutral" fill="#64748b" name="Neutral Baseline AR %" />
                </BarChart>
              </ResponsiveContainer>
            </div>

            {/* Matrix Table */}
            <div className="overflow-x-auto">
              <table className="w-full text-[11px] font-mono">
                <thead>
                  <tr className="text-slate-400 border-b border-slate-800">
                    <th className="py-2 text-left">Regime &times; Sentiment</th>
                    <th className="py-2 text-right">Valid / Indep</th>
                    <th className="py-2 text-right">Clusters (n_eff)</th>
                    <th className="py-2 text-right">Mean Actual</th>
                    <th className="py-2 text-right">Mean AR</th>
                    <th className="py-2 text-right">95% CI</th>
                    <th className="py-2 text-right">Dir Acc</th>
                    <th className="py-2 text-right">Cluster p</th>
                    <th className="py-2 text-right">Holm p</th>
                    <th className="py-2 text-left pl-3">Validation Status</th>
                  </tr>
                </thead>
                <tbody>
                  {matrixRows.map((row) => (
                    <tr key={row.slice_key} className="border-b border-slate-800/60 hover:bg-[#0d1627]/70">
                      <td className="py-2 text-slate-200 font-semibold">{row.slice_label}</td>
                      <td className="py-2 text-right text-slate-300">
                        {row.valid_observations} / {row.independent_events}
                      </td>
                      <td className="py-2 text-right text-slate-300">
                        {row.overlapping_cluster_count} ({row.effective_sample_size.toFixed(0)})
                      </td>
                      <td className="py-2 text-right text-slate-300">{fmtPct(row.mean_actual_return)}</td>
                      <td
                        className={`py-2 text-right font-semibold ${
                          (row.mean_abnormal_return ?? 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'
                        }`}
                      >
                        {fmtPct(row.mean_abnormal_return)}
                      </td>
                      <td className="py-2 text-right text-slate-400">
                        {row.ci_95_lower !== null && row.ci_95_upper !== null
                          ? `[${(row.ci_95_lower * 100).toFixed(2)}%, ${(row.ci_95_upper * 100).toFixed(2)}%]`
                          : 'N/A'}
                      </td>
                      <td className="py-2 text-right text-slate-200">{fmtRatePct(row.directional_accuracy)}</td>
                      <td className="py-2 text-right text-slate-300">{fmtNum(row.cluster_adjusted_p_value, 4)}</td>
                      <td className="py-2 text-right text-cyan-300">{fmtNum(row.holm_adjusted_p_value, 4)}</td>
                      <td className="py-2 pl-3">{conclusionBadge(row.conclusion_tier, row.is_statistically_significant)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>

      {/* Universe Instrument Comparison */}
      {universeDistribution?.instruments && universeDistribution.instruments.length > 0 && (
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300">
              Active Market Universe Regime Comparison ({universeDistribution.covered_instruments_count}/{universeDistribution.active_universe_count} Covered • {universeDistribution.timeframe})
            </h3>
            <span className="text-[10px] font-mono text-slate-400">
              Click any row to load its timeline
            </span>
          </div>

          <div className="overflow-x-auto max-h-72 overflow-y-auto">
            <table className="w-full text-[11px] font-mono">
              <thead className="sticky top-0 bg-[#090f1d]">
                <tr className="text-slate-400 border-b border-slate-800">
                  <th className="py-1.5 text-left">Instrument</th>
                  <th className="py-1.5 text-left">Class</th>
                  <th className="py-1.5 text-left">Current Regime</th>
                  <th className="py-1.5 text-right">Trending %</th>
                  <th className="py-1.5 text-right">Ranging %</th>
                  <th className="py-1.5 text-right">High Vol %</th>
                  <th className="py-1.5 text-right">Low Vol %</th>
                  <th className="py-1.5 text-right">Bars</th>
                </tr>
              </thead>
              <tbody>
                {universeDistribution.instruments.map((inst) => (
                  <tr
                    key={inst.symbol}
                    onClick={() => onChangeTimelineSymbol(inst.symbol)}
                    className={`border-b border-slate-800/50 cursor-pointer hover:bg-[#0d1627] ${
                      inst.symbol === timelineSymbol ? 'bg-cyan-950/25' : ''
                    }`}
                  >
                    <td className="py-1.5 text-white font-semibold">{inst.symbol}</td>
                    <td className="py-1.5 text-slate-400">{inst.asset_class}</td>
                    <td className="py-1.5">
                      {inst.current_regime ? regimePill(inst.current_regime) : <span className="text-slate-500">N/A</span>}
                    </td>
                    <td className="py-1.5 text-right text-cyan-300">{(inst.pct_by_regime?.TRENDING ?? 0).toFixed(1)}%</td>
                    <td className="py-1.5 text-right text-slate-300">{(inst.pct_by_regime?.RANGING ?? 0).toFixed(1)}%</td>
                    <td className="py-1.5 text-right text-rose-300">{(inst.pct_by_regime?.HIGH_VOLATILITY ?? 0).toFixed(1)}%</td>
                    <td className="py-1.5 text-right text-emerald-300">{(inst.pct_by_regime?.LOW_VOLATILITY ?? 0).toFixed(1)}%</td>
                    <td className="py-1.5 text-right text-slate-400">{inst.classified_bar_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Event-Level Inspection */}
      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300">
            Event-Level Conditional Inspection ({visibleEvents.length} Events)
          </h3>
          <label className="text-[11px] font-mono text-slate-300 flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={primaryOnly}
              onChange={(e) => setPrimaryOnly(e.target.checked)}
              className="rounded border-slate-700 bg-[#0d1627]"
            />
            Primary independent headlines only
          </label>
        </div>

        {visibleEvents.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400">
            No conditional event observations match current filters.
          </div>
        ) : (
          <div className="overflow-x-auto max-h-80 overflow-y-auto">
            <table className="w-full text-[11px] font-mono">
              <thead className="sticky top-0 bg-[#090f1d]">
                <tr className="text-slate-400 border-b border-slate-800">
                  <th className="py-1.5 text-left">Time (UTC)</th>
                  <th className="py-1.5 text-left">Symbol</th>
                  <th className="py-1.5 text-left">Sentiment</th>
                  <th className="py-1.5 text-left">Pre-Event Regime</th>
                  <th className="py-1.5 text-right">Lag</th>
                  <th className="py-1.5 text-right">Actual Ret</th>
                  <th className="py-1.5 text-right">Abnormal Ret</th>
                  <th className="py-1.5 text-left pl-3">Headline</th>
                </tr>
              </thead>
              <tbody>
                {visibleEvents.slice(0, 120).map((ev) => (
                  <tr
                    key={ev.event_key}
                    onClick={() => setSelectedEvent(ev)}
                    className="border-b border-slate-800/50 hover:bg-[#0d1627] cursor-pointer"
                  >
                    <td className="py-1.5 text-slate-300 whitespace-nowrap">
                      {ev.event_timestamp.slice(0, 16).replace('T', ' ')}
                    </td>
                    <td className="py-1.5 text-white font-semibold">{ev.canonical_symbol}</td>
                    <td
                      className={`py-1.5 ${
                        ev.sentiment === 'Bullish'
                          ? 'text-emerald-300'
                          : ev.sentiment === 'Bearish'
                          ? 'text-rose-300'
                          : 'text-slate-300'
                      }`}
                    >
                      {ev.sentiment}
                    </td>
                    <td className="py-1.5">{regimePill(ev.pre_event_regime)}</td>
                    <td className="py-1.5 text-right text-slate-400">
                      {ev.regime_lag_minutes !== null && ev.regime_lag_minutes !== undefined
                        ? fmtDuration(ev.regime_lag_minutes)
                        : 'N/A'}
                    </td>
                    <td className="py-1.5 text-right text-slate-300">{fmtPct(ev.actual_return)}</td>
                    <td
                      className={`py-1.5 text-right font-semibold ${
                        (ev.abnormal_return ?? 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'
                      }`}
                    >
                      {fmtPct(ev.abnormal_return)}
                    </td>
                    <td className="py-1.5 pl-3 text-slate-300 max-w-md truncate">{ev.headline}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Data Coverage Warnings & Methodology Disclosures */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2">
          <div className="text-xs font-mono uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
            <AlertTriangle className="w-3.5 h-3.5" />
            Data Coverage &amp; Missing-Data Diagnostics
          </div>
          {warnings.length === 0 ? (
            <p className="text-xs text-slate-400">No coverage anomalies detected on the active slice.</p>
          ) : (
            <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
              {warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          )}
        </div>

        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2">
          <div className="text-xs font-mono uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
            <ShieldAlert className="w-3.5 h-3.5" />
            Causal Research Safeguards &amp; Limitations
          </div>
          <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
            {(conditionalOverview?.limitations || [
              'All features and regimes are computed strictly from completed candles with bar_close <= event_timestamp.',
              'Insufficient samples remain flagged and never claim statistical significance.',
            ]).map((lim, idx) => (
              <li key={idx}>{lim}</li>
            ))}
          </ul>
        </div>
      </div>

      {/* Event Detail Inspection Modal */}
      {selectedEvent && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setSelectedEvent(null)}
        >
          <div
            className="bg-[#090f1d] border border-[#1d3158] rounded-xl max-w-2xl w-full p-5 space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-white">{selectedEvent.canonical_symbol}</span>
                  <span className="text-xs font-mono text-cyan-300">{selectedEvent.sentiment}</span>
                  {regimePill(selectedEvent.pre_event_regime)}
                </div>
                <h4 className="text-sm font-bold text-white mt-1">{selectedEvent.headline}</h4>
              </div>
              <button
                onClick={() => setSelectedEvent(null)}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
              >
                Close
              </button>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs font-mono">
              <div className="p-2 rounded bg-[#0d1627] border border-[#16233b]">
                <div className="text-[10px] text-slate-400">Event UTC</div>
                <div className="text-slate-200">{selectedEvent.event_timestamp.slice(0, 19).replace('T', ' ')}</div>
              </div>
              <div className="p-2 rounded bg-[#0d1627] border border-[#16233b]">
                <div className="text-[10px] text-slate-400">Regime Bar Close</div>
                <div className="text-slate-200">
                  {selectedEvent.regime_bar_close_timestamp
                    ? selectedEvent.regime_bar_close_timestamp.slice(0, 19).replace('T', ' ')
                    : 'N/A'}
                </div>
              </div>
              <div className="p-2 rounded bg-[#0d1627] border border-[#16233b]">
                <div className="text-[10px] text-slate-400">Pre-Event ADX / Vol Pct</div>
                <div className="text-cyan-300">
                  {fmtNum(selectedEvent.regime_adx, 1)} / {fmtRatePct(selectedEvent.regime_vol_percentile)}
                </div>
              </div>
              <div className="p-2 rounded bg-[#0d1627] border border-[#16233b]">
                <div className="text-[10px] text-slate-400">Post-Event Entry</div>
                <div className="text-slate-200">
                  {selectedEvent.entry_price !== null && selectedEvent.entry_price !== undefined
                    ? selectedEvent.entry_price.toFixed(4)
                    : 'N/A'}
                </div>
              </div>
              <div className="p-2 rounded bg-[#0d1627] border border-[#16233b]">
                <div className="text-[10px] text-slate-400">Post-Event Exit ({selectedEvent.event_window})</div>
                <div className="text-slate-200">
                  {selectedEvent.exit_price !== null && selectedEvent.exit_price !== undefined
                    ? selectedEvent.exit_price.toFixed(4)
                    : 'N/A'}
                </div>
              </div>
              <div className="p-2 rounded bg-[#0d1627] border border-[#16233b]">
                <div className="text-[10px] text-slate-400">Abnormal Return</div>
                <div className="text-emerald-300 font-bold">{fmtPct(selectedEvent.abnormal_return)}</div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
