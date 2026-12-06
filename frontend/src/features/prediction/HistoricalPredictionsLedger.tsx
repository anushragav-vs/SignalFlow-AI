import React, { useState } from 'react';
import {
  History,
  CheckCircle2,
  XCircle,
  Clock,
  ArrowUpRight,
  ArrowDownRight,
  Minus,
  ShieldCheck,
  Filter,
  Sparkles,
  AlertTriangle,
} from 'lucide-react';
import type { PredictionLedgerRecord, PredictionPerformanceOverview } from '../../types';

interface HistoricalPredictionsLedgerProps {
  performance: PredictionPerformanceOverview | null;
  isLoading?: boolean;
}

export const HistoricalPredictionsLedger: React.FC<HistoricalPredictionsLedgerProps> = ({
  performance,
  isLoading = false,
}) => {
  const [filterSymbol, setFilterSymbol] = useState<string>('ALL');
  const [filterStatus, setFilterStatus] = useState<'ALL' | 'SETTLED' | 'PENDING'>('ALL');

  if (isLoading) {
    return (
      <div className="bg-[#0b1329] border border-cyan-900/30 rounded-xl p-5 shadow-lg animate-pulse">
        <div className="h-6 bg-slate-800 rounded w-64 mb-4" />
        <div className="space-y-3">
          {[1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="h-12 bg-slate-800/60 rounded-lg" />
          ))}
        </div>
      </div>
    );
  }

  const scorecard = performance?.scorecard || {
    total_predictions_logged: 0,
    settled_predictions_count: 0,
    pending_predictions_count: 0,
    live_directional_accuracy_pct: 0,
    live_interval_coverage_pct: 0,
  };

  const records = performance?.recent_predictions || [];

  const filteredRecords = records.filter((rec) => {
    if (filterSymbol !== 'ALL' && rec.symbol !== filterSymbol) return false;
    if (filterStatus === 'SETTLED' && !rec.is_settled) return false;
    if (filterStatus === 'PENDING' && rec.is_settled) return false;
    return true;
  });

  const uniqueSymbols = ['ALL', ...Array.from(new Set(records.map((r) => r.symbol)))];

  const formatPrice = (val: number | null | undefined, symbol: string) => {
    if (val === null || val === undefined) return '—';
    const up = symbol.toUpperCase();
    if (up.includes('XAU') || up.includes('XAG')) return val.toFixed(2);
    if (up === 'EURUSD' || up === 'GBPUSD' || up === 'EUR/USD' || up === 'GBP/USD') return val.toFixed(5);
    return up.includes('JPY') ? val.toFixed(3) : val.toFixed(2);
  };

  const formatReturn = (val: number | null | undefined) => {
    if (val === null || val === undefined) return '—';
    const pct = val * 100;
    const sign = pct >= 0 ? '+' : '';
    return `${sign}${pct.toFixed(2)}%`;
  };

  const parseUtcDateTime = (ts: string) => {
    try {
      const clean = ts.replace(' ', 'T');
      const d = new Date(clean.endsWith('Z') || clean.includes('+') ? clean : clean + 'Z');
      if (isNaN(d.getTime())) {
        return {
          date: ts.substring(0, 10),
          time: ts.substring(11, 19) || '—',
        };
      }
      return {
        date: d.toISOString().substring(0, 10),
        time: d.toISOString().substring(11, 19),
      };
    } catch {
      return {
        date: ts.substring(0, 10),
        time: ts.substring(11, 19) || '—',
      };
    }
  };

  const nSettled = scorecard.settled_predictions_count;
  const isLowSample = nSettled < 10;

  return (
    <div className="bg-[#0b1329] border border-cyan-900/30 rounded-xl p-5 shadow-lg transition-colors duration-200 hover:border-cyan-800/50">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between pb-4 border-b border-slate-800 gap-3">
        <div className="flex items-center space-x-3">
          <div className="w-9 h-9 rounded-lg bg-indigo-500/10 border border-indigo-500/30 flex items-center justify-center text-indigo-400">
            <History className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-base font-semibold text-slate-100 flex items-center space-x-2">
              <span>Live Prediction Accountability Ledger</span>
              <span className="px-2 py-0.5 text-[10px] font-mono tracking-wider uppercase bg-emerald-950/70 text-emerald-300 border border-emerald-800/50 rounded-full">
                Zero Fabrication Audit
              </span>
            </h3>
            <p className="text-xs text-slate-400">
              Deterministic ledger of all forecasts logged at issue time and settled upon candle close.
            </p>
          </div>
        </div>

        {/* Live Accuracy Metric Badges & Sample Size Indicator */}
        <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
          {isLowSample && (
            <div
              className="px-2.5 py-1.5 bg-amber-950/40 border border-amber-500/40 rounded-lg flex items-center space-x-1.5 text-[11px] text-amber-300 transition-colors duration-150"
              title="Accumulating live evaluation folds; sample size currently too small for statistical certainty"
            >
              <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
              <span>Low Sample Size (N={nSettled})</span>
            </div>
          )}

          <div className="px-3 py-1.5 bg-slate-900/80 border border-slate-800 rounded-lg hover:border-slate-700 transition-colors duration-150">
            <span className="text-slate-400 block text-[10px] uppercase font-sans">Settled Accuracy</span>
            <span className="text-cyan-300 font-bold text-sm">
              {nSettled > 0
                ? `${scorecard.live_directional_accuracy_pct.toFixed(1)}%`
                : 'Evaluating...'}
            </span>
          </div>

          <div className="px-3 py-1.5 bg-slate-900/80 border border-slate-800 rounded-lg hover:border-slate-700 transition-colors duration-150">
            <span className="text-slate-400 block text-[10px] uppercase font-sans">Interval Coverage</span>
            <span className="text-emerald-300 font-bold text-sm">
              {nSettled > 0
                ? `${scorecard.live_interval_coverage_pct.toFixed(1)}%`
                : 'Evaluating...'}
            </span>
          </div>
        </div>
      </div>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 py-3 border-b border-slate-800/60 text-xs">
        <div className="flex items-center space-x-2">
          <Filter className="w-3.5 h-3.5 text-slate-400" />
          <span className="text-slate-400 font-medium">Filter Symbol:</span>
          <div className="flex items-center space-x-1">
            {uniqueSymbols.map((sym) => (
              <button
                key={sym}
                onClick={() => setFilterSymbol(sym)}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-all duration-150 cursor-pointer ${
                  filterSymbol === sym
                    ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 shadow-sm'
                    : 'bg-slate-900/80 text-slate-400 hover:text-slate-100 hover:bg-slate-800 border border-slate-800'
                }`}
              >
                {sym}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center space-x-1">
          <button
            onClick={() => setFilterStatus('ALL')}
            className={`px-2.5 py-1 rounded text-[11px] font-medium transition-all duration-150 cursor-pointer ${
              filterStatus === 'ALL'
                ? 'bg-slate-800 text-slate-100 border border-slate-700'
                : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/60'
            }`}
          >
            All ({records.length})
          </button>
          <button
            onClick={() => setFilterStatus('SETTLED')}
            className={`px-2.5 py-1 rounded text-[11px] font-medium transition-all duration-150 cursor-pointer ${
              filterStatus === 'SETTLED'
                ? 'bg-emerald-950/70 text-emerald-300 border border-emerald-700/50'
                : 'text-slate-400 hover:text-emerald-300 hover:bg-emerald-950/30'
            }`}
          >
            Settled ({records.filter((r) => r.is_settled).length})
          </button>
          <button
            onClick={() => setFilterStatus('PENDING')}
            className={`px-2.5 py-1 rounded text-[11px] font-medium transition-all duration-150 cursor-pointer ${
              filterStatus === 'PENDING'
                ? 'bg-amber-950/70 text-amber-300 border border-amber-700/50'
                : 'text-slate-400 hover:text-amber-300 hover:bg-amber-950/30'
            }`}
          >
            Pending ({records.filter((r) => !r.is_settled).length})
          </button>
        </div>
      </div>

      {/* Ledger Table with Separate DATE (UTC) and TIME (UTC) Columns */}
      <div className="overflow-x-auto mt-2">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-slate-800 text-slate-400 uppercase tracking-wider text-[11px]">
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Date (UTC)</th>
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Time (UTC)</th>
              <th className="py-2.5 px-3 font-semibold">Symbol</th>
              <th className="py-2.5 px-3 font-semibold">Horizon</th>
              <th className="py-2.5 px-3 font-semibold">Base Price</th>
              <th className="py-2.5 px-3 font-semibold">Predicted Direction</th>
              <th className="py-2.5 px-3 font-semibold">Target Price</th>
              <th className="py-2.5 px-3 font-semibold">80% Interval</th>
              <th className="py-2.5 px-3 font-semibold">Realized Settlement</th>
              <th className="py-2.5 px-3 font-semibold">Realized Ret</th>
              <th className="py-2.5 px-3 font-semibold text-center">Dir Match</th>
              <th className="py-2.5 px-3 font-semibold text-center">Interval Hit</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60 font-mono text-slate-200">
            {filteredRecords.length === 0 ? (
              <tr>
                <td colSpan={12} className="py-8 text-center text-slate-400 font-sans">
                  No predictions recorded for the selected filter yet. Run a prediction to log an entry in the accountability ledger.
                </td>
              </tr>
            ) : (
              filteredRecords.map((r) => {
                const { date, time } = parseUtcDateTime(r.prediction_timestamp);
                const isBull = r.predicted_direction === 'Bullish';
                const isBear = r.predicted_direction === 'Bearish';
                return (
                  <tr
                    key={r.id}
                    className="hover:bg-slate-800/40 transition-colors duration-150"
                  >
                    <td className="py-2.5 px-3 text-slate-300 font-medium whitespace-nowrap">
                      {date}
                    </td>
                    <td className="py-2.5 px-3 text-slate-400 whitespace-nowrap">
                      {time}
                    </td>
                    <td className="py-2.5 px-3 font-bold text-slate-100 flex items-center space-x-1">
                      <span>{r.symbol}</span>
                      {r.is_news_aware && (
                        <span title="News-Aware Prediction">
                          <Sparkles className="w-3 h-3 text-cyan-400" />
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-cyan-400 font-medium">{r.timeframe}</td>
                    <td className="py-2.5 px-3 text-slate-300">{formatPrice(r.current_price, r.symbol)}</td>
                    <td className="py-2.5 px-3">
                      <span
                        className={`inline-flex items-center space-x-1 px-2 py-0.5 rounded text-[11px] font-medium font-sans transition-transform duration-150 hover:scale-105 ${
                          isBull
                            ? 'bg-emerald-950/80 text-emerald-300 border border-emerald-800/60'
                            : isBear
                            ? 'bg-rose-950/80 text-rose-300 border border-rose-800/60'
                            : 'bg-slate-800 text-slate-300 border border-slate-700'
                        }`}
                      >
                        {isBull ? (
                          <ArrowUpRight className="w-3 h-3 text-emerald-400" />
                        ) : isBear ? (
                          <ArrowDownRight className="w-3 h-3 text-rose-400" />
                        ) : (
                          <Minus className="w-3 h-3 text-slate-400" />
                        )}
                        <span>{r.predicted_direction}</span>
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-slate-200">
                      {formatPrice(r.predicted_target_price, r.symbol)}
                      <span className="text-[10px] text-slate-400 ml-1">
                        ({formatReturn(r.predicted_return)})
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-[11px] text-slate-400 whitespace-nowrap">
                      [{formatPrice(r.quantile_10, r.symbol)} – {formatPrice(r.quantile_90, r.symbol)}]
                    </td>
                    <td className="py-2.5 px-3">
                      {r.is_settled ? (
                        <span className="text-slate-100 font-semibold">
                          {formatPrice(r.realized_price, r.symbol)}
                        </span>
                      ) : (
                        <span className="inline-flex items-center space-x-1 text-amber-400/80 font-sans text-[11px]">
                          <Clock className="w-3 h-3 animate-spin" />
                          <span>Pending settlement</span>
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-3">
                      {r.is_settled ? (
                        <span
                          className={`font-semibold ${
                            (r.realized_return || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                          }`}
                        >
                          {formatReturn(r.realized_return)}
                        </span>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-center">
                      {!r.is_settled ? (
                        <span className="text-slate-500">—</span>
                      ) : r.is_direction_correct ? (
                        <span className="inline-flex items-center space-x-1 px-1.5 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/40 text-emerald-300 font-sans text-[10px] font-semibold hover:brightness-110 transition-all duration-150">
                          <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                          <span>WIN</span>
                        </span>
                      ) : (
                        <span className="inline-flex items-center space-x-1 px-1.5 py-0.5 rounded bg-rose-950/60 border border-rose-500/40 text-rose-300 font-sans text-[10px] font-semibold hover:brightness-110 transition-all duration-150">
                          <XCircle className="w-3 h-3 text-rose-400" />
                          <span>LOSS</span>
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-center">
                      {!r.is_settled ? (
                        <span className="text-slate-500">—</span>
                      ) : r.is_within_interval ? (
                        <span className="inline-flex items-center space-x-1 px-1.5 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/40 text-emerald-300 font-sans text-[10px] font-semibold hover:brightness-110 transition-all duration-150">
                          <ShieldCheck className="w-3 h-3 text-emerald-400" />
                          <span>HIT</span>
                        </span>
                      ) : (
                        <span className="inline-flex items-center space-x-1 px-1.5 py-0.5 rounded bg-amber-950/60 border border-amber-500/40 text-amber-300 font-sans text-[10px] font-semibold hover:brightness-110 transition-all duration-150">
                          <span>OUT</span>
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
export default HistoricalPredictionsLedger;
