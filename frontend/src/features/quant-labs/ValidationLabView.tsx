import React, { useState, useEffect } from 'react';
import {
  ShieldCheck,
  AlertTriangle,
  XCircle,
  CheckCircle2,
  Activity,
  DollarSign,
  Sliders,
  Lock,
  RefreshCw,
} from 'lucide-react';
import { getPricePrecision } from '../../lib/universe';
import type { QuantValidationSummaryResponse } from '../../types';

interface ValidationLabViewProps {
  summary: QuantValidationSummaryResponse | null;
  isLoading: boolean;
  onSimulateCosts: (params: {
    spread_pips: number;
    slippage_pips: number;
    commission_bps: number;
    swap_daily_bps: number;
  }) => void;
  costResultOverride: QuantValidationSummaryResponse['backtest_and_costs'] | null;
  isSimulatingCost: boolean;
}

export const ValidationLabView: React.FC<ValidationLabViewProps> = ({
  summary,
  isLoading,
  onSimulateCosts,
  costResultOverride,
  isSimulatingCost,
}) => {
  const [spreadPips, setSpreadPips] = useState<string>('1.0');
  const [slippagePips, setSlippagePips] = useState<string>('0.2');
  const [commissionBps, setCommissionBps] = useState<string>('0.5');
  const [swapBps, setSwapBps] = useState<string>('0.4');

  const activeBacktest = costResultOverride || summary?.backtest_and_costs;
  const costSim = activeBacktest?.transaction_cost_simulation;

  useEffect(() => {
    if (costSim?.cost_config) {
      setSpreadPips(String(costSim.cost_config.spread_pips));
      setSlippagePips(String(costSim.cost_config.slippage_pips));
      setCommissionBps(String(costSim.cost_config.commission_bps));
      setSwapBps(String(costSim.cost_config.swap_daily_bps));
    }
  }, [costSim?.cost_config?.spread_pips, costSim?.cost_config?.pip_size]);

  if (isLoading && !summary) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-24 bg-[#090f1d] border border-[#16233b] rounded-xl" />
        <div className="h-64 bg-[#090f1d] border border-[#16233b] rounded-xl" />
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-8 text-center text-xs text-slate-400">
        No validation audit summary loaded.
      </div>
    );
  }

  const dq = summary.data_quality;
  const leak = summary.leakage;
  const drift = summary.drift;
  const audit = summary.prediction_audit;

  const badgeStyle = (st: string) => {
    const up = (st || '').toUpperCase();
    if (up === 'PASS' || up === 'STABLE' || up === 'VALID') {
      return 'bg-emerald-950/60 border-emerald-600/40 text-emerald-300';
    }
    if (up === 'FAIL' || up === 'ALERT' || up === 'FLAGGED') {
      return 'bg-rose-950/60 border-rose-600/40 text-rose-300';
    }
    return 'bg-amber-950/60 border-amber-600/40 text-amber-300';
  };

  const handleCostSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSimulateCosts({
      spread_pips: parseFloat(spreadPips) || 0,
      slippage_pips: parseFloat(slippagePips) || 0,
      commission_bps: parseFloat(commissionBps) || 0,
      swap_daily_bps: parseFloat(swapBps) || 0,
    });
  };

  return (
    <div className="space-y-5">
      {/* Top Integrity Status Strip */}
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <ShieldCheck className="w-5 h-5 text-cyan-400" />
          <div>
            <h3 className="text-sm font-bold text-white">
              Integrity, Leakage & Regime Validation Suite ({summary.symbol} • {summary.timeframe})
            </h3>
            <p className="text-xs text-slate-400">
              Non-destructive audit across OHLC data quality, look-ahead guards, drift statistics, and transaction friction.
            </p>
          </div>
        </div>
        <span className={`px-3 py-1 rounded-full text-xs font-mono font-bold border ${badgeStyle(summary.overall_status)}`}>
          OVERALL: {summary.overall_status}
        </span>
      </div>

      {/* 1. Data Quality & Look-Ahead Bias Audit */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Market Data Quality */}
        <div className="bg-[#090f1d] border border-[#16233b] hover:border-[#213659] transition-colors duration-150 rounded-xl p-5 shadow-lg space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-slate-800">
            <div>
              <h4 className="text-sm font-bold text-white">Market Data Quality Validation</h4>
              <span className="text-[11px] font-mono text-slate-400">
                Candles: {dq.candle_count} • Providers: {(dq.providers || []).join(', ') || 'None'}
              </span>
            </div>
            <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-mono border ${badgeStyle(dq.status)}`}>
              {dq.status}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2 text-xs">
            {Object.entries(dq.checks || {}).map(([key, ok]) => (
              <div
                key={key}
                className="flex items-center justify-between px-2.5 py-1.5 rounded bg-[#0d1627] border border-slate-800"
              >
                <span className="text-slate-300 capitalize">{key.replace(/_/g, ' ')}</span>
                {ok ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                ) : (
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                )}
              </div>
            ))}
          </div>

          {(dq.errors?.length > 0 || dq.warnings?.length > 0) && (
            <div className="space-y-1.5 pt-2">
              {dq.errors.slice(0, 3).map((err, i) => (
                <div key={i} className="text-[11px] text-rose-300 bg-rose-950/30 border border-rose-800/40 rounded px-2.5 py-1.5 flex items-start gap-1.5">
                  <XCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
                  <span><strong>{err.code}:</strong> {err.message}</span>
                </div>
              ))}
              {dq.warnings.slice(0, 3).map((warn, i) => (
                <div key={i} className="text-[11px] text-amber-300 bg-amber-950/30 border border-amber-800/40 rounded px-2.5 py-1.5 flex items-start gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                  <span><strong>{warn.code}:</strong> {warn.message}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Look-Ahead Bias Audit */}
        <div className="bg-[#090f1d] border border-[#16233b] hover:border-[#213659] transition-colors duration-150 rounded-xl p-5 shadow-lg space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-slate-800">
            <div>
              <h4 className="text-sm font-bold text-white">Look-Ahead Bias & Leakage Audit</h4>
              <span className="text-[11px] font-mono text-slate-400">
                {leak.checks_passed} / {leak.total_checks} automated causality checks passed
              </span>
            </div>
            <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-mono border ${badgeStyle(leak.status)}`}>
              {leak.status}
            </span>
          </div>

          <div className="space-y-2">
            {leak.checks.map((c) => (
              <div
                key={c.check_name}
                className="p-2.5 rounded-lg bg-[#0d1627] border border-slate-800 hover:border-slate-700 transition-colors duration-150 text-xs"
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="font-mono font-semibold text-white">{c.check_name}</span>
                  <span className={`px-1.5 py-0.5 rounded text-[10px] font-mono ${
                    c.passed ? 'text-emerald-300 bg-emerald-950/60' : 'text-amber-300 bg-amber-950/60'
                  }`}>
                    {c.passed ? 'PASSED' : 'WARNING'}
                  </span>
                </div>
                <p className="text-[11px] text-slate-400">{c.details}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 2. Transaction Cost Simulator (Gross vs Net) + Out-of-Sample Walk-Forward */}
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-800">
          <div>
            <h4 className="text-sm font-bold text-white flex items-center gap-2">
              <DollarSign className="w-4 h-4 text-amber-400" />
              Out-of-Sample Validation & Transaction Cost Simulator
            </h4>
            <p className="text-xs text-slate-400">
              Separates gross forecast return from net simulated return after spread, slippage, commission, and swap costs.
            </p>
          </div>
          <span className="px-2.5 py-1 rounded text-[10px] font-mono bg-slate-900 border border-slate-700 text-slate-300 flex items-center gap-1">
            <Lock className="w-3 h-3 text-cyan-400" />
            Research-Only • No Live Order Execution
          </span>
        </div>

        {/* Configurable Cost Form */}
        <form onSubmit={handleCostSubmit} className="grid grid-cols-2 sm:grid-cols-5 gap-3 items-end bg-[#0d1627] border border-slate-800 rounded-lg p-3 text-xs">
          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">Spread (pips)</label>
            <input
              type="number"
              step="0.1"
              min="0"
              value={spreadPips}
              onChange={(e) => setSpreadPips(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded bg-[#070c18] border border-slate-700 text-white font-mono focus:outline-none focus:border-cyan-500"
            />
          </div>
          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">Slippage (pips)</label>
            <input
              type="number"
              step="0.1"
              min="0"
              value={slippagePips}
              onChange={(e) => setSlippagePips(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded bg-[#070c18] border border-slate-700 text-white font-mono focus:outline-none focus:border-cyan-500"
            />
          </div>
          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">Commission (bps)</label>
            <input
              type="number"
              step="0.1"
              min="0"
              value={commissionBps}
              onChange={(e) => setCommissionBps(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded bg-[#070c18] border border-slate-700 text-white font-mono focus:outline-none focus:border-cyan-500"
            />
          </div>
          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">Swap/Day (bps)</label>
            <input
              type="number"
              step="0.1"
              min="0"
              value={swapBps}
              onChange={(e) => setSwapBps(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded bg-[#070c18] border border-slate-700 text-white font-mono focus:outline-none focus:border-cyan-500"
            />
          </div>
          <button
            type="submit"
            disabled={isSimulatingCost}
            className="px-3 py-1.5 rounded bg-cyan-600/20 hover:bg-cyan-600/30 text-cyan-300 border border-cyan-500/40 font-semibold flex items-center justify-center gap-1.5 transition-all duration-150 cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isSimulatingCost ? 'animate-spin' : ''}`} />
            <span>Simulate Costs</span>
          </button>
        </form>

        {costSim?.status === 'completed' && costSim.gross && costSim.net ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs font-mono">
            <div className="p-3.5 rounded-lg bg-[#0d1627] border border-slate-800 space-y-1.5">
              <div className="text-[10px] uppercase font-sans text-slate-400 font-bold">Gross Simulated Performance</div>
              <div className="flex justify-between">
                <span className="text-slate-400">Cum. Return:</span>
                <span className={costSim.gross.cumulative_return_pct >= 0 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                  {costSim.gross.cumulative_return_pct >= 0 ? '+' : ''}{costSim.gross.cumulative_return_pct.toFixed(4)}%
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Gross Sharpe:</span>
                <span className="text-white">{costSim.gross.sharpe_ratio.toFixed(3)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Max Drawdown:</span>
                <span className="text-rose-300">{costSim.gross.max_drawdown_pct.toFixed(4)}%</span>
              </div>
            </div>

            <div className="p-3.5 rounded-lg bg-[#0d1627] border border-cyan-900/40 space-y-1.5">
              <div className="text-[10px] uppercase font-sans text-cyan-300 font-bold">Net Simulated (After Friction)</div>
              <div className="flex justify-between">
                <span className="text-slate-400">Net Return:</span>
                <span className={costSim.net.cumulative_return_pct >= 0 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                  {costSim.net.cumulative_return_pct >= 0 ? '+' : ''}{costSim.net.cumulative_return_pct.toFixed(4)}%
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Net Sharpe:</span>
                <span className="text-white">{costSim.net.sharpe_ratio.toFixed(3)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Net Drawdown:</span>
                <span className="text-rose-300">{costSim.net.max_drawdown_pct.toFixed(4)}%</span>
              </div>
            </div>

            <div className="p-3.5 rounded-lg bg-[#0d1627] border border-amber-900/40 space-y-1.5">
              <div className="text-[10px] uppercase font-sans text-amber-300 font-bold">
                Total Friction Drag: {costSim.cost_drag_pct?.toFixed(4)}% ({costSim.turnover_events} turns)
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Spread Drag:</span>
                <span className="text-amber-300">{costSim.cost_breakdown_pct?.spread_pct?.toFixed(4)}%</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Slippage + Comm:</span>
                <span className="text-amber-300">
                  {((costSim.cost_breakdown_pct?.slippage_pct || 0) + (costSim.cost_breakdown_pct?.commission_pct || 0)).toFixed(4)}%
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Swap Financing:</span>
                <span className="text-amber-300">{costSim.cost_breakdown_pct?.swap_financing_pct?.toFixed(4)}%</span>
              </div>
            </div>
          </div>
        ) : (
          <div className="text-xs text-slate-400 py-3">
            Insufficient out-of-sample holdout bars for transaction cost simulation.
          </div>
        )}
      </div>

      {/* 3. Statistical Drift Monitor */}
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800">
          <div>
            <h4 className="text-sm font-bold text-white flex items-center gap-2">
              <Activity className="w-4 h-4 text-indigo-400" />
              Statistical Model & Regime Drift Monitoring
            </h4>
            <p className="text-xs text-slate-400">
              PSI & Kolmogorov-Smirnov tests comparing reference vs recent distributions. Auto-retrain disabled for human control.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
              Auto-Retrain: {drift.auto_retrain_triggered ? 'ON' : 'OFF (Read-Only Monitor)'}
            </span>
            <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-mono border ${badgeStyle(drift.drift_status)}`}>
              DRIFT: {drift.drift_status}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono">
          <div className="p-2.5 rounded bg-[#0d1627] border border-slate-800">
            <div className="text-[10px] font-sans text-slate-400">Max PSI</div>
            <div className="text-base font-bold text-cyan-300">{drift.psi_max.toFixed(4)}</div>
          </div>
          <div className="p-2.5 rounded bg-[#0d1627] border border-slate-800">
            <div className="text-[10px] font-sans text-slate-400">Min KS p-value</div>
            <div className="text-base font-bold text-indigo-300">{drift.ks_pvalue_min.toFixed(4)}</div>
          </div>
          <div className="p-2.5 rounded bg-[#0d1627] border border-slate-800">
            <div className="text-[10px] font-sans text-slate-400">Volatility Regime</div>
            <div className="text-xs font-bold text-slate-200 mt-0.5">
              {drift.volatility_regime?.status} ({drift.volatility_regime?.ratio?.toFixed(2)}x)
            </div>
          </div>
          <div className="p-2.5 rounded bg-[#0d1627] border border-slate-800">
            <div className="text-[10px] font-sans text-slate-400">Rolling Error Δ</div>
            <div className="text-base font-bold text-slate-200">{drift.rolling_error_delta.toFixed(5)}</div>
          </div>
        </div>

        {drift.feature_drifts?.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase text-[10px]">
                  <th className="py-2 px-2">Feature</th>
                  <th className="py-2 px-2 text-right">PSI</th>
                  <th className="py-2 px-2 text-right">KS Stat</th>
                  <th className="py-2 px-2 text-right">KS p-val</th>
                  <th className="py-2 px-2 text-right">Ref Mean</th>
                  <th className="py-2 px-2 text-right">Rec Mean</th>
                  <th className="py-2 px-2 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono text-slate-300">
                {drift.feature_drifts.map((fd) => (
                  <tr key={fd.feature} className="hover:bg-slate-800/40 transition-colors duration-150">
                    <td className="py-1.5 px-2">{fd.feature}</td>
                    <td className="py-1.5 px-2 text-right">{fd.psi.toFixed(4)}</td>
                    <td className="py-1.5 px-2 text-right">{fd.ks_statistic.toFixed(3)}</td>
                    <td className="py-1.5 px-2 text-right">{fd.ks_pvalue.toFixed(4)}</td>
                    <td className="py-1.5 px-2 text-right">{fd.ref_mean.toFixed(5)}</td>
                    <td className="py-1.5 px-2 text-right">{fd.rec_mean.toFixed(5)}</td>
                    <td className="py-1.5 px-2 text-right font-sans">
                      <span className={`px-1.5 py-0.5 rounded text-[10px] border ${badgeStyle(fd.status)}`}>
                        {fd.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 4. Non-Destructive Prediction Accountability Audit */}
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800">
          <div>
            <h4 className="text-sm font-bold text-white flex items-center gap-2">
              <Sliders className="w-4 h-4 text-emerald-400" />
              Non-Destructive Prediction Ledger Audit
            </h4>
            <p className="text-xs text-slate-400">
              Validates stored base price, target price formula, interval bounds, and settlement consistency across {audit.total_audited} records.
            </p>
          </div>
          <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-mono border ${badgeStyle(audit.audit_status)}`}>
            VALID: {audit.valid_records} • FLAGGED: {audit.flagged_records}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 uppercase text-[10px]">
                <th className="py-2 px-2">ID</th>
                <th className="py-2 px-2">Timestamp (UTC)</th>
                <th className="py-2 px-2">Model Ver</th>
                <th className="py-2 px-2">Dir</th>
                <th className="py-2 px-2 text-right">Base</th>
                <th className="py-2 px-2 text-right">Target</th>
                <th className="py-2 px-2 text-right">Settled</th>
                <th className="py-2 px-2 text-center">Audit Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono text-slate-300">
              {audit.records.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-6 text-center text-slate-500 font-sans">
                    No ledger records found for {audit.symbol}.
                  </td>
                </tr>
              ) : (
                audit.records.slice(0, 15).map((r) => (
                  <tr key={r.id} className="hover:bg-slate-800/40 transition-colors duration-150">
                    <td className="py-2 px-2 text-slate-400">#{r.id}</td>
                    <td className="py-2 px-2">{r.prediction_timestamp.replace('T', ' ').substring(0, 19)}</td>
                    <td className="py-2 px-2 text-indigo-300">{r.model_version}</td>
                    <td className="py-2 px-2 font-sans">{r.predicted_direction}</td>
                    <td className="py-2 px-2 text-right">{r.current_price.toFixed(getPricePrecision(r.symbol || audit.symbol))}</td>
                    <td className="py-2 px-2 text-right">{r.predicted_target_price.toFixed(getPricePrecision(r.symbol || audit.symbol))}</td>
                    <td className="py-2 px-2 text-right">
                      {r.is_settled && r.realized_price ? r.realized_price.toFixed(getPricePrecision(r.symbol || audit.symbol)) : 'Pending'}
                    </td>
                    <td className="py-2 px-2 text-center font-sans">
                      <span className={`px-2 py-0.5 rounded text-[10px] border ${badgeStyle(r.audit_status)}`}>
                        {r.audit_status}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export default ValidationLabView;
