import React from 'react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import {
  Cpu,
  Gauge,
  HardDrive,
  Play,
  Loader2,
  Zap,
  CheckCircle2,
  History,
  Info,
} from 'lucide-react';
import type { QuantPerformanceSummaryResponse } from '../../types';

interface PerformanceLabViewProps {
  summary: QuantPerformanceSummaryResponse | null;
  isLoading: boolean;
  isRunning: boolean;
  actionNotice: string | null;
  onRunBenchmark: () => void;
}

export const PerformanceLabView: React.FC<PerformanceLabViewProps> = ({
  summary,
  isLoading,
  isRunning,
  actionNotice,
  onRunBenchmark,
}) => {
  if (isLoading && !summary) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-24 bg-[#090f1d] border border-[#16233b] rounded-xl" />
        <div className="h-64 bg-[#090f1d] border border-[#16233b] rounded-xl" />
      </div>
    );
  }

  const latest = summary?.latest_benchmark;
  const env = summary?.environment || latest?.environment;
  const stages = latest?.latency?.stages || {};
  const workloads = latest?.throughput?.workloads || [];
  const resources = latest?.resources;
  const ba = latest?.before_after;
  const history = summary?.benchmark_history || [];

  const stageRows = Object.entries(stages).map(([stageKey, st]) => ({
    stage: stageKey.replace(/_/g, ' '),
    ...st,
  }));

  return (
    <div className="space-y-5">
      {/* Header & Trigger */}
      <div className="bg-[#090f1d] border border-[#16233b] hover:border-[#213659] transition-colors duration-150 rounded-xl p-4 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-white flex items-center gap-1.5">
              <Gauge className="w-4 h-4 text-cyan-400" />
              Monotonic Latency, Throughput & Resource Profiling
            </span>
            <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-cyan-950/60 border border-cyan-700/40 text-cyan-300">
              time.perf_counter() • External API Separated
            </span>
          </div>
          {env && (
            <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-slate-400">
              <span>{env.os}</span>
              <span>• Python {env.python_version}</span>
              <span>• {env.cpu_cores_physical}P/{env.cpu_cores_logical}L Cores</span>
              <span>• RAM {env.ram_available_gb}/{env.ram_total_gb} GB</span>
              {env.git_commit && <span>• Git {env.git_commit}</span>}
            </div>
          )}
        </div>

        <button
          onClick={onRunBenchmark}
          disabled={isRunning}
          className="px-4 py-2 rounded-lg bg-gradient-to-r from-indigo-600 to-cyan-600 hover:brightness-110 text-white text-xs font-semibold flex items-center gap-2 transition-all duration-150 active:scale-95 disabled:opacity-50 cursor-pointer shrink-0"
        >
          {isRunning ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5 fill-white" />}
          <span>{isRunning ? 'Benchmarking...' : 'Run Benchmark Suite'}</span>
        </button>
      </div>

      {actionNotice && (
        <div className="px-4 py-2.5 rounded-lg bg-amber-950/40 border border-amber-500/40 text-xs text-amber-200 flex items-center gap-2">
          <Info className="w-4 h-4 text-amber-400 shrink-0" />
          <span>{actionNotice}</span>
        </div>
      )}

      {/* KPI Summary Cards */}
      {resources && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="bg-[#090f1d] border border-[#16233b] hover:border-slate-700 transition-colors duration-150 rounded-xl p-4">
            <div className="text-[11px] text-slate-400 flex items-center gap-1.5">
              <Cpu className="w-3.5 h-3.5 text-cyan-400" /> Process / Sys CPU
            </div>
            <div className="text-xl font-bold font-mono text-white mt-1">
              {resources.cpu_percent.toFixed(1)}% <span className="text-xs text-slate-400 font-normal">/ {resources.system_cpu_percent.toFixed(1)}%</span>
            </div>
            <div className="text-[10px] font-mono text-slate-500 mt-1">psutil telemetry</div>
          </div>

          <div className="bg-[#090f1d] border border-[#16233b] hover:border-slate-700 transition-colors duration-150 rounded-xl p-4">
            <div className="text-[11px] text-slate-400 flex items-center gap-1.5">
              <HardDrive className="w-3.5 h-3.5 text-indigo-400" /> RSS & Peak Traced RAM
            </div>
            <div className="text-xl font-bold font-mono text-indigo-300 mt-1">
              {resources.rss_after_mb.toFixed(1)} MB
            </div>
            <div className="text-[10px] font-mono text-slate-400 mt-1">
              Peak Alloc: {resources.tracemalloc_peak_mb.toFixed(2)} MB (Δ {resources.memory_growth_mb >= 0 ? '+' : ''}{resources.memory_growth_mb.toFixed(2)} MB)
            </div>
          </div>

          <div className="bg-[#090f1d] border border-[#16233b] hover:border-slate-700 transition-colors duration-150 rounded-xl p-4">
            <div className="text-[11px] text-slate-400 flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5 text-amber-400" /> Model Load / Inference
            </div>
            <div className="text-xl font-bold font-mono text-amber-300 mt-1">
              {resources.model_load_time_ms.toFixed(2)} ms
            </div>
            <div className="text-[10px] font-mono text-slate-400 mt-1">
              Single Inference: {resources.inference_time_ms.toFixed(2)} ms
            </div>
          </div>

          <div className="bg-[#090f1d] border border-[#16233b] hover:border-slate-700 transition-colors duration-150 rounded-xl p-4">
            <div className="text-[11px] text-slate-400 flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> Optimization Speedup
            </div>
            <div className="text-xl font-bold font-mono text-emerald-300 mt-1">
              {ba ? `${ba.speedup_factor.toFixed(2)}x` : '—'}
            </div>
            <div className="text-[10px] font-mono text-emerald-400/80 mt-1">
              {ba ? `${ba.improvement_pct.toFixed(1)}% Latency Reduction` : 'No optimization diff'}
            </div>
          </div>
        </div>
      )}

      {/* Latency Table & Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
          <h3 className="text-sm font-bold text-white mb-1">Pipeline Stage Latencies (ms)</h3>
          <p className="text-xs text-slate-400 mb-3">p50, p95, p99, mean, and max execution timings.</p>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase text-[10px]">
                  <th className="py-2 px-2.5">Stage</th>
                  <th className="py-2 px-2.5 text-right">p50</th>
                  <th className="py-2 px-2.5 text-right">p95</th>
                  <th className="py-2 px-2.5 text-right">p99</th>
                  <th className="py-2 px-2.5 text-right">Mean</th>
                  <th className="py-2 px-2.5 text-right">Max</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono text-slate-200">
                {stageRows.map((row) => (
                  <tr key={row.stage} className="hover:bg-slate-800/40 transition-colors duration-150">
                    <td className="py-2 px-2.5 font-sans capitalize text-slate-200">{row.stage}</td>
                    <td className="py-2 px-2.5 text-right text-cyan-300 font-bold">{row.p50_ms.toFixed(2)}</td>
                    <td className="py-2 px-2.5 text-right text-amber-300">{row.p95_ms.toFixed(2)}</td>
                    <td className="py-2 px-2.5 text-right text-slate-300">{row.p99_ms.toFixed(2)}</td>
                    <td className="py-2 px-2.5 text-right text-slate-400">{row.mean_ms.toFixed(2)}</td>
                    <td className="py-2 px-2.5 text-right text-rose-300">{row.max_ms.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="lg:col-span-5 bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
          <h3 className="text-sm font-bold text-white mb-1">p50 vs p95 Stage Latency Chart</h3>
          <p className="text-xs text-slate-400 mb-3">Visual distribution across internal stages.</p>
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={stageRows} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#16233b" />
                <XAxis type="number" stroke="#94a3b8" fontSize={10} />
                <YAxis dataKey="stage" type="category" width={115} stroke="#94a3b8" fontSize={10} />
                <Tooltip contentStyle={{ backgroundColor: '#070c18', borderColor: '#1e293b', fontSize: '12px' }} />
                <Bar dataKey="p50_ms" name="p50 (ms)" fill="#06b6d4" radius={[0, 3, 3, 0]} />
                <Bar dataKey="p95_ms" name="p95 (ms)" fill="#f59e0b" radius={[0, 3, 3, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Before-and-After Optimization Comparison */}
      {ba && (
        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-800/80">
            <div>
              <h3 className="text-sm font-bold text-white">{ba.optimization_name}</h3>
              <p className="text-xs text-slate-400">{ba.identified_bottleneck}</p>
            </div>
            <span className="px-2.5 py-1 rounded-full text-[11px] font-mono bg-emerald-950/60 border border-emerald-600/40 text-emerald-300">
              Equivalence Verified (Δ={ba.max_abs_diff.toExponential(2)})
            </span>
          </div>

          <p className="text-xs text-slate-300 bg-[#0d1627] border border-slate-800 rounded-lg p-3">
            <strong className="text-cyan-300">Optimization:</strong> {ba.optimization_applied}
          </p>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs font-mono">
            <div className="p-3 rounded-lg bg-[#0d1627] border border-slate-800">
              <div className="text-[10px] text-slate-400 uppercase font-sans">Original Baseline</div>
              <div className="text-lg font-bold text-amber-300 mt-1">{ba.original_benchmark.mean_ms.toFixed(2)} ms mean</div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                p50: {ba.original_benchmark.p50_ms.toFixed(2)} ms • Peak Mem: {ba.original_benchmark.peak_memory_kb.toFixed(1)} KB
              </div>
            </div>
            <div className="p-3 rounded-lg bg-[#0d1627] border border-cyan-900/50">
              <div className="text-[10px] text-slate-400 uppercase font-sans">Optimized Incremental</div>
              <div className="text-lg font-bold text-cyan-300 mt-1">{ba.optimized_benchmark.mean_ms.toFixed(2)} ms mean</div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                p50: {ba.optimized_benchmark.p50_ms.toFixed(2)} ms • Peak Mem: {ba.optimized_benchmark.peak_memory_kb.toFixed(1)} KB
              </div>
            </div>
            <div className="p-3 rounded-lg bg-[#0d1627] border border-emerald-900/50">
              <div className="text-[10px] text-slate-400 uppercase font-sans">Measured Impact</div>
              <div className="text-lg font-bold text-emerald-400 mt-1">
                -{ba.improvement_pct.toFixed(2)}% ({ba.speedup_factor.toFixed(2)}x faster)
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                Mem Delta: {ba.memory_delta_kb >= 0 ? '+' : ''}{ba.memory_delta_kb.toFixed(1)} KB
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Multi-Workload Throughput & Hotspots / History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
          <h3 className="text-sm font-bold text-white mb-3">Controlled Throughput Benchmarks</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase text-[10px]">
                  <th className="py-2 px-2">Bars / News</th>
                  <th className="py-2 px-2 text-right">Candles/s</th>
                  <th className="py-2 px-2 text-right">Features/s</th>
                  <th className="py-2 px-2 text-right">News/s</th>
                  <th className="py-2 px-2 text-right">Preds/s</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono text-slate-200">
                {workloads.map((w) => (
                  <tr key={w.workload_candles} className="hover:bg-slate-800/40 transition-colors duration-150">
                    <td className="py-2 px-2 text-slate-300">{w.workload_candles} / {w.workload_news}</td>
                    <td className="py-2 px-2 text-right text-cyan-300">{w.candles_per_sec.toLocaleString()}</td>
                    <td className="py-2 px-2 text-right text-indigo-300">{w.features_per_sec.toLocaleString()}</td>
                    <td className="py-2 px-2 text-right text-emerald-300">{w.news_records_per_sec.toLocaleString()}</td>
                    <td className="py-2 px-2 text-right text-amber-300">{w.predictions_per_sec.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {env?.profiling_tools && (
            <div className="mt-4 pt-3 border-t border-slate-800 flex flex-wrap gap-1.5">
              {Object.entries(env.profiling_tools).map(([tool, available]) => {
                const detail = env.profiling_tool_details?.[tool];
                const status = detail?.status || (available ? 'ready' : 'not_installed');
                const verLabel = detail?.version ? ` v${detail.version}` : '';
                const statusText =
                  status === 'ready'
                    ? 'ready'
                    : status === 'limited'
                    ? 'limited (Windows)'
                    : status === 'blocked'
                    ? 'blocked (OS policy)'
                    : status === 'error'
                    ? 'unavailable'
                    : 'not installed';
                const badgeClass =
                  status === 'ready'
                    ? 'bg-emerald-950/50 border-emerald-700/40 text-emerald-300'
                    : status === 'limited' || status === 'blocked'
                    ? 'bg-amber-950/50 border-amber-700/40 text-amber-300'
                    : status === 'error'
                    ? 'bg-rose-950/50 border-rose-700/40 text-rose-300'
                    : 'bg-slate-900 border-slate-800 text-slate-500';
                return (
                  <span
                    key={tool}
                    title={detail?.note || statusText}
                    className={`px-2 py-0.5 rounded text-[10px] font-mono border ${badgeClass}`}
                  >
                    {tool}
                    {verLabel}: {statusText}
                  </span>
                );
              })}
            </div>
          )}
        </div>

        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
          <h3 className="text-sm font-bold text-white flex items-center gap-2 mb-3">
            <History className="w-4 h-4 text-cyan-400" />
            cProfile Top Hotspots & Run History ({history.length})
          </h3>
          <div className="overflow-x-auto max-h-60">
            <table className="w-full text-left text-[11px] border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase">
                  <th className="py-1.5 px-2">Function Hotspot</th>
                  <th className="py-1.5 px-2 text-right">Calls</th>
                  <th className="py-1.5 px-2 text-right">Cum ms</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono text-slate-300">
                {(resources?.top_hotspots || []).slice(0, 6).map((h) => (
                  <tr key={h.function} className="hover:bg-slate-800/40 transition-colors duration-150">
                    <td className="py-1.5 px-2 truncate max-w-[220px]" title={h.function}>{h.function}</td>
                    <td className="py-1.5 px-2 text-right text-slate-400">{h.calls}</td>
                    <td className="py-1.5 px-2 text-right text-amber-300">{h.cum_time_ms.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};

export default PerformanceLabView;
