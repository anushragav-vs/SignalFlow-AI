import React, { useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Calendar,
  Filter,
  Play,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type {
  EventBenchmarkMethodology,
  EventStudyEventsResponse,
  EventStudyObservation,
  EventStudyOverviewResponse,
  EventWindow,
  UniverseInstrument,
} from '../../types';

interface EventStudyLabViewProps {
  universeInstruments: UniverseInstrument[];
  overview: EventStudyOverviewResponse | null;
  eventsResponse: EventStudyEventsResponse | null;
  selectedSymbol: string;
  selectedSentiment: string;
  selectedWindow: EventWindow;
  startDate: string;
  endDate: string;
  benchmarkMethodology: EventBenchmarkMethodology;
  isLoading: boolean;
  isRunningStudy: boolean;
  actionNotice: string | null;
  onChangeSymbol: (val: string) => void;
  onChangeSentiment: (val: string) => void;
  onChangeWindow: (val: EventWindow) => void;
  onChangeStartDate: (val: string) => void;
  onChangeEndDate: (val: string) => void;
  onChangeBenchmarkMethodology: (val: EventBenchmarkMethodology) => void;
  onRunStudy: () => void;
  onRefresh: () => void;
}

const EVENT_WINDOW_OPTIONS: Array<{ value: EventWindow; label: string }> = [
  { value: '5m', label: '5m (5 Min)' },
  { value: '15m', label: '15m (15 Min)' },
  { value: '1h', label: '1h (1 Hour)' },
  { value: '1d', label: '1d (1 Trading Day)' },
  { value: '5d', label: '5d (5 Trading Days)' },
];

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

export const EventStudyLabView: React.FC<EventStudyLabViewProps> = ({
  universeInstruments,
  overview,
  eventsResponse,
  selectedSymbol,
  selectedSentiment,
  selectedWindow,
  startDate,
  endDate,
  benchmarkMethodology,
  isLoading,
  isRunningStudy,
  actionNotice,
  onChangeSymbol,
  onChangeSentiment,
  onChangeWindow,
  onChangeStartDate,
  onChangeEndDate,
  onChangeBenchmarkMethodology,
  onRunStudy,
  onRefresh,
}) => {
  const [selectedEvent, setSelectedEvent] = useState<EventStudyObservation | null>(null);
  const [primaryOnly, setPrimaryOnly] = useState<boolean>(true);

  const summary = useMemo(() => {
    if (!overview?.has_run) return null;
    return overview.window_summaries?.[selectedWindow] || overview.overall_summary || null;
  }, [overview, selectedWindow]);

  const carPoints = useMemo(() => {
    return overview?.car_series?.[selectedWindow] || [];
  }, [overview, selectedWindow]);

  const sentimentRows = useMemo(() => {
    return overview?.breakdowns?.by_sentiment || [];
  }, [overview]);

  const confidenceRows = useMemo(() => {
    return overview?.breakdowns?.by_confidence_bucket || [];
  }, [overview]);

  const visibleEvents = useMemo(() => {
    const raw = eventsResponse?.events || [];
    if (!primaryOnly) return raw;
    return raw.filter((e) => e.is_primary_in_group);
  }, [eventsResponse, primaryOnly]);

  const warnings = useMemo(() => {
    return summary?.warnings || overview?.overall_summary?.warnings || [];
  }, [summary, overview]);

  return (
    <div className="space-y-5">
      {/* Header & Controls Bar */}
      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-cyan-400" />
              <h2 className="text-sm font-bold text-white">
                Historical News Event Study & Signal Effectiveness Engine
              </h2>
              {overview?.run_id && (
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300">
                  Run {overview.run_id}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Measures realized post-event returns, category benchmarks, abnormal returns (AR = R_asset - R_benchmark),
              and cumulative abnormal returns (CAR) with causal entry alignment and cluster-adjusted validation.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Event Study Benchmark Methodology"
              value={benchmarkMethodology}
              onChange={(e) => onChangeBenchmarkMethodology(e.target.value as EventBenchmarkMethodology)}
              className="px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#1e2f4d] text-xs font-mono text-slate-200 focus:outline-none focus:border-cyan-500"
            >
              <option value="category_benchmark">Category Benchmark (SPY Eq / Zero-Drift FX)</option>
              <option value="market_model_ols">OLS Market Model (Pre-Event Beta)</option>
              <option value="usd_index_adjusted">USD Index Adjusted (1 / DX-Y.NYB)</option>
              <option value="raw_zero_drift">Raw Return (Zero-Drift Baseline)</option>
            </select>

            <button
              onClick={onRunStudy}
              disabled={isRunningStudy}
              className="px-3.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
            >
              <Play className={`w-3.5 h-3.5 ${isRunningStudy ? 'animate-pulse' : ''}`} />
              <span>{isRunningStudy ? 'Running Event Study...' : 'Run Event Study'}</span>
            </button>

            <button
              onClick={onRefresh}
              disabled={isLoading}
              aria-label="Reload Event Study Data"
              className="px-2.5 py-1.5 rounded-lg bg-[#0d1627] hover:bg-slate-800 border border-[#1e2f4d] text-slate-300 text-xs flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
              <span>Reload</span>
            </button>
          </div>
        </div>

        {/* Filter Controls */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 pt-2 border-t border-[#142138]">
          <div>
            <label className="text-[10px] font-mono uppercase text-slate-400 block mb-1">
              <Filter className="w-3 h-3 inline mr-1" />Instrument
            </label>
            <select
              aria-label="Event Study Instrument Filter"
              value={selectedSymbol}
              onChange={(e) => onChangeSymbol(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1e2f4d] text-xs font-mono text-white"
            >
              <option value="ALL">ALL Active Universe ({universeInstruments.length})</option>
              {universeInstruments.map((inst) => (
                <option key={inst.symbol} value={inst.symbol}>
                  {inst.symbol} ({inst.asset_class})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-[10px] font-mono uppercase text-slate-400 block mb-1">Sentiment</label>
            <select
              aria-label="Event Study Sentiment Filter"
              value={selectedSentiment}
              onChange={(e) => onChangeSentiment(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1e2f4d] text-xs font-mono text-white"
            >
              <option value="ALL">All Sentiments</option>
              <option value="Bullish">Bullish</option>
              <option value="Bearish">Bearish</option>
              <option value="Neutral">Neutral (Non-Directional)</option>
            </select>
          </div>

          <div>
            <label className="text-[10px] font-mono uppercase text-slate-400 block mb-1">Event Window</label>
            <select
              aria-label="Event Study Window Selector"
              value={selectedWindow}
              onChange={(e) => onChangeWindow(e.target.value as EventWindow)}
              className="w-full px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1e2f4d] text-xs font-mono text-white"
            >
              {EVENT_WINDOW_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-[10px] font-mono uppercase text-slate-400 block mb-1">
              <Calendar className="w-3 h-3 inline mr-1" />Start Date (UTC)
            </label>
            <input
              type="date"
              aria-label="Event Study Start Date"
              value={startDate}
              onChange={(e) => onChangeStartDate(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1e2f4d] text-xs font-mono text-white"
            />
          </div>

          <div>
            <label className="text-[10px] font-mono uppercase text-slate-400 block mb-1">
              <Calendar className="w-3 h-3 inline mr-1" />End Date (UTC)
            </label>
            <input
              type="date"
              aria-label="Event Study End Date"
              value={endDate}
              onChange={(e) => onChangeEndDate(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1e2f4d] text-xs font-mono text-white"
            />
          </div>
        </div>

        {actionNotice && (
          <div className="p-2.5 rounded-lg bg-cyan-950/40 border border-cyan-700/40 text-xs text-cyan-200">
            {actionNotice}
          </div>
        )}
      </div>

      {/* Empty / Uninitialized State */}
      {!overview?.has_run && !isLoading && (
        <div className="p-6 rounded-xl bg-[#090f1d] border border-[#16233b] text-center space-y-2">
          <BarChart3 className="w-7 h-7 text-cyan-400 mx-auto opacity-80" />
          <div className="text-sm font-semibold text-white">No Historical Event Study Run Recorded</div>
          <p className="text-xs text-slate-400 max-w-xl mx-auto">
            {overview?.message || 'Click Run Event Study to analyze historical news events against real OHLCV market and benchmark returns.'}
          </p>
        </div>
      )}

      {/* Active Study Metrics & Visualizations */}
      {overview?.has_run && summary && (
        <>
          {/* Sample Size & Methodology Warning Banner */}
          {warnings.length > 0 && (
            <div className="p-3.5 rounded-xl bg-amber-950/30 border border-amber-700/40 text-xs text-amber-200 space-y-1">
              <div className="font-bold flex items-center gap-1.5 text-amber-300">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>Statistical & Data Integrity Notices ({summary.significance_status})</span>
              </div>
              <ul className="list-disc pl-5 space-y-0.5 text-[11px] text-amber-200/90">
                {warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          {/* KPI Summary Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
            <div className="p-3 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <div className="text-[10px] font-mono uppercase text-slate-400">Independent Events</div>
              <div className="text-lg font-bold font-mono text-white mt-0.5">{summary.independent_events}</div>
              <div className="text-[10px] text-slate-500">
                {summary.valid_observations} valid / {summary.missing_data_count} missing
              </div>
            </div>

            <div className="p-3 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <div className="text-[10px] font-mono uppercase text-slate-400">Mean Actual Return</div>
              <div className="text-lg font-bold font-mono text-cyan-300 mt-0.5">
                {fmtPct(summary.mean_actual_return)}
              </div>
              <div className="text-[10px] text-slate-500">Median: {fmtPct(summary.median_actual_return)}</div>
            </div>

            <div className="p-3 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <div className="text-[10px] font-mono uppercase text-slate-400">Mean Abnormal Return</div>
              <div className="text-lg font-bold font-mono text-white mt-0.5">
                {fmtPct(summary.mean_abnormal_return)}
              </div>
              <div className="text-[10px] text-slate-500">
                95% CI: [{fmtPct(summary.ci_95_lower, 2)}, {fmtPct(summary.ci_95_upper, 2)}]
              </div>
            </div>

            <div className="p-3 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <div className="text-[10px] font-mono uppercase text-slate-400">Cumulative AR (CAR)</div>
              <div
                className={`text-lg font-bold font-mono mt-0.5 ${
                  (summary.cumulative_abnormal_return ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {fmtPct(summary.cumulative_abnormal_return)}
              </div>
              <div className="text-[10px] text-slate-500">Window: {selectedWindow}</div>
            </div>

            <div className="p-3 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <div className="text-[10px] font-mono uppercase text-slate-400">Directional Accuracy</div>
              <div className="text-lg font-bold font-mono text-white mt-0.5">
                {fmtRatePct(summary.directional_accuracy)}
              </div>
              <div className="text-[10px] text-slate-500">
                FP Rate: {fmtRatePct(summary.false_positive_rate)} (Neutral excl.)
              </div>
            </div>

            <div className="p-3 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <div className="text-[10px] font-mono uppercase text-slate-400">Validation (Holm / Cluster)</div>
              <div
                className={`text-sm font-bold font-mono mt-1 ${
                  summary.is_statistically_significant ? 'text-emerald-400' : 'text-amber-300'
                }`}
              >
                {summary.conclusion_tier === 'statistically_supported'
                  ? 'SUPPORTED'
                  : summary.conclusion_tier === 'exploratory_unadjusted_only'
                  ? 'EXPLORATORY ONLY'
                  : summary.conclusion_tier === 'non_directional_baseline'
                  ? 'NON-DIRECTIONAL'
                  : summary.is_statistically_significant
                  ? 'SUPPORTED'
                  : 'NOT SIGNIFICANT'}
              </div>
              <div className="text-[10px] text-slate-500">
                t={fmtNum(summary.cluster_adjusted_t_stat ?? summary.t_statistic, 2)}, p_holm=
                {fmtNum(summary.holm_adjusted_p_value ?? summary.cluster_adjusted_p_value ?? summary.p_value_ttest, 4)}
              </div>
            </div>
          </div>

          {/* Charts: CAR Curve + Actual vs Benchmark Return */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
                  <Activity className="w-3.5 h-3.5 text-cyan-400" />
                  <span>Cumulative Abnormal Return (CAR %) — {selectedWindow}</span>
                </h3>
                <span className="text-[10px] font-mono text-slate-400">{carPoints.length} independent points</span>
              </div>
              {carPoints.length > 0 ? (
                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={carPoints}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#16233b" />
                      <XAxis dataKey="event_index" stroke="#64748b" fontSize={10} />
                      <YAxis stroke="#64748b" fontSize={10} tickFormatter={(v) => `${v}%`} />
                      <Tooltip
                        contentStyle={{ backgroundColor: '#090f1d', borderColor: '#1e2f4d', fontSize: '11px' }}
                      />
                      <ReferenceLine y={0} stroke="#475569" strokeDasharray="3 3" />
                      <Area
                        type="monotone"
                        dataKey="cumulative_abnormal_return_pct"
                        name="Cumulative AR (%)"
                        stroke="#06b6d4"
                        fill="#06b6d4"
                        fillOpacity={0.18}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-60 flex items-center justify-center text-xs text-slate-500">
                  No valid CAR observations for window {selectedWindow}.
                </div>
              )}
            </div>

            <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
                  <BarChart3 className="w-3.5 h-3.5 text-cyan-400" />
                  <span>Actual vs Benchmark Event Returns (%) — {selectedWindow}</span>
                </h3>
                <span className="text-[10px] font-mono text-slate-400">Category-matched benchmarks</span>
              </div>
              {carPoints.length > 0 ? (
                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={carPoints}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#16233b" />
                      <XAxis dataKey="event_index" stroke="#64748b" fontSize={10} />
                      <YAxis stroke="#64748b" fontSize={10} tickFormatter={(v) => `${v}%`} />
                      <Tooltip
                        contentStyle={{ backgroundColor: '#090f1d', borderColor: '#1e2f4d', fontSize: '11px' }}
                      />
                      <Legend wrapperStyle={{ fontSize: '11px' }} />
                      <ReferenceLine y={0} stroke="#475569" />
                      <Bar dataKey="actual_return_pct" name="Actual Return (%)" fill="#22d3ee" />
                      <Bar dataKey="benchmark_return_pct" name="Benchmark Return (%)" fill="#64748b" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-60 flex items-center justify-center text-xs text-slate-500">
                  No valid event vs benchmark return pairs for window {selectedWindow}.
                </div>
              )}
            </div>
          </div>

          {/* Breakdowns: Bullish vs Bearish & Confidence Buckets */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 mb-3">
                Bullish vs Bearish Effectiveness (Neutral Kept Non-Directional)
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="text-[10px] font-mono uppercase text-slate-400 border-b border-[#16233b]">
                    <tr>
                      <th className="py-2">Classification</th>
                      <th className="py-2 text-right">N (Valid)</th>
                      <th className="py-2 text-right">Mean AR</th>
                      <th className="py-2 text-right">Dir Acc</th>
                      <th className="py-2 text-right">FP Rate</th>
                      <th className="py-2 text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#142138]">
                    {sentimentRows.map((r) => (
                      <tr key={r.group_key} className="text-slate-300">
                        <td className="py-2 font-semibold">{r.group_label}</td>
                        <td className="py-2 text-right font-mono">{r.event_count} ({r.valid_count})</td>
                        <td className="py-2 text-right font-mono">{fmtPct(r.mean_abnormal_return)}</td>
                        <td className="py-2 text-right font-mono">{fmtRatePct(r.directional_accuracy)}</td>
                        <td className="py-2 text-right font-mono">{fmtRatePct(r.false_positive_rate)}</td>
                        <td className="py-2 text-right font-mono text-[10px] text-slate-400">{r.significance_status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b]">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 mb-3">
                Confidence-Bucket Analysis
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="text-[10px] font-mono uppercase text-slate-400 border-b border-[#16233b]">
                    <tr>
                      <th className="py-2">Bucket</th>
                      <th className="py-2 text-right">N (Valid)</th>
                      <th className="py-2 text-right">Mean AR</th>
                      <th className="py-2 text-right">Median AR</th>
                      <th className="py-2 text-right">Dir Acc</th>
                      <th className="py-2 text-right">Consistency</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#142138]">
                    {confidenceRows.map((r) => (
                      <tr key={r.group_key} className="text-slate-300">
                        <td className="py-2 font-mono font-semibold">{r.group_label}</td>
                        <td className="py-2 text-right font-mono">{r.event_count} ({r.valid_count})</td>
                        <td className="py-2 text-right font-mono">{fmtPct(r.mean_abnormal_return)}</td>
                        <td className="py-2 text-right font-mono">{fmtPct(r.median_abnormal_return)}</td>
                        <td className="py-2 text-right font-mono">{fmtRatePct(r.directional_accuracy)}</td>
                        <td className="py-2 text-right font-mono">{fmtNum(r.signal_consistency, 3)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Individual Event Inspection Table */}
          <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Individual News Event Inspection ({visibleEvents.length} rows)
              </h3>
              <label className="text-xs text-slate-300 flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={primaryOnly}
                  onChange={(e) => setPrimaryOnly(e.target.checked)}
                  className="rounded border-slate-600 bg-[#0d1627]"
                />
                <span>Deduplicated Primary Events Only</span>
              </label>
            </div>

            <div className="overflow-x-auto max-h-80">
              <table className="w-full text-xs text-left">
                <thead className="text-[10px] font-mono uppercase text-slate-400 border-b border-[#16233b] sticky top-0 bg-[#090f1d]">
                  <tr>
                    <th className="py-2 pr-2">Published (UTC)</th>
                    <th className="py-2 pr-2">Instrument</th>
                    <th className="py-2 pr-2">Sentiment</th>
                    <th className="py-2 pr-2 text-right">Conf</th>
                    <th className="py-2 pr-2 text-right">Actual</th>
                    <th className="py-2 pr-2 text-right">Bench</th>
                    <th className="py-2 pr-2 text-right">Abnormal (AR)</th>
                    <th className="py-2 pr-2">Session / Status</th>
                    <th className="py-2">Headline</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#142138]">
                  {visibleEvents.map((ev) => (
                    <tr
                      key={ev.event_key}
                      onClick={() => setSelectedEvent(ev)}
                      className="text-slate-300 hover:bg-[#0d1627] cursor-pointer transition-colors"
                    >
                      <td className="py-2 pr-2 font-mono whitespace-nowrap">{ev.published_timestamp.slice(0, 16)}</td>
                      <td className="py-2 pr-2 font-mono font-bold text-cyan-300">{ev.canonical_symbol}</td>
                      <td className="py-2 pr-2 font-semibold">{ev.sentiment}</td>
                      <td className="py-2 pr-2 text-right font-mono">{(ev.confidence * 100).toFixed(1)}%</td>
                      <td className="py-2 pr-2 text-right font-mono">{fmtPct(ev.actual_return)}</td>
                      <td className="py-2 pr-2 text-right font-mono">{fmtPct(ev.benchmark_return)}</td>
                      <td
                        className={`py-2 pr-2 text-right font-mono font-semibold ${
                          ev.abnormal_return === null || ev.abnormal_return === undefined
                            ? 'text-slate-500'
                            : ev.abnormal_return >= 0
                            ? 'text-emerald-400'
                            : 'text-rose-400'
                        }`}
                      >
                        {fmtPct(ev.abnormal_return)}
                      </td>
                      <td className="py-2 pr-2 font-mono text-[10px]">
                        {ev.data_status} / {ev.session_status}
                      </td>
                      <td className="py-2 max-w-xs truncate" title={ev.headline}>
                        {ev.headline}
                      </td>
                    </tr>
                  ))}
                  {visibleEvents.length === 0 && (
                    <tr>
                      <td colSpan={9} className="py-6 text-center text-slate-500">
                        No events matched the selected filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {selectedEvent && (
              <div className="p-3 rounded-lg bg-[#0d1627] border border-cyan-800/40 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-cyan-300 font-mono">
                    Event #{selectedEvent.signal_id} • {selectedEvent.canonical_symbol} ({selectedEvent.event_window})
                  </span>
                  <button
                    onClick={() => setSelectedEvent(null)}
                    className="text-[11px] text-slate-400 hover:text-white cursor-pointer"
                  >
                    Close
                  </button>
                </div>
                <div className="text-white font-medium">{selectedEvent.headline}</div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] font-mono text-slate-300 pt-1">
                  <div>Entry: {selectedEvent.entry_timestamp || 'N/A'} @ {selectedEvent.entry_price ?? 'N/A'}</div>
                  <div>Exit: {selectedEvent.exit_timestamp || 'N/A'} @ {selectedEvent.exit_price ?? 'N/A'}</div>
                  <div>Benchmark ({selectedEvent.benchmark_symbol || 'Zero-Drift'}): {fmtPct(selectedEvent.benchmark_return)}</div>
                  <div>Group: {selectedEvent.event_group_id} ({selectedEvent.is_primary_in_group ? 'Primary' : 'Duplicate'})</div>
                </div>
                {selectedEvent.notes && (
                  <div className="text-[11px] text-amber-300 flex items-center gap-1">
                    <ShieldAlert className="w-3.5 h-3.5 shrink-0" />
                    <span>{selectedEvent.notes}</span>
                  </div>
                )}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
};

export default EventStudyLabView;
