import React, { useEffect, useState } from 'react';
import { CandlestickChart, Radio, RefreshCw } from 'lucide-react';
import { platformApi, type SignalAggregation, type StrategySignal } from '../../lib/platform-api';

interface SignalsPageProps {
  onOpenChart: (symbol: string) => void;
}

export const SignalsPage: React.FC<SignalsPageProps> = ({ onOpenChart }) => {
  const [timeframe, setTimeframe] = useState('1h');
  const [aggs, setAggs] = useState<SignalAggregation[]>([]);
  const [signals, setSignals] = useState<StrategySignal[]>([]);
  const [isLoading, setIsLoading] = useState(false);

  const load = async () => {
    const res = await platformApi.listSignals('ALL', timeframe);
    setAggs(res.aggregations);
    setSignals(res.signals);
  };

  const generate = async () => {
    setIsLoading(true);
    try {
      const res = await platformApi.generateSignals(timeframe);
      setAggs(res.aggregations);
      setSignals(res.signals);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    load().catch(() => {});
  }, [timeframe]);

  return (
    <div className="space-y-4">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 bg-[#0a1120] border border-[#16233b] rounded-xl p-4">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <Radio className="w-5 h-5 text-cyan-400" />
            AI &amp; Multi-Strategy Signals
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Deduplicated strategy agreement/disagreement across saved Strategy Builder rules and built-in quantitative triggers. Correlated signals are not independent confirmation.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className="px-3 py-1.5 rounded-lg bg-[#0d1627] border border-[#1b2a47] text-xs font-mono text-white">
            {['5m', '15m', '1h', '4h', '1D'].map((tf) => <option key={tf} value={tf}>{tf}</option>)}
          </select>
          <button type="button" onClick={generate} disabled={isLoading} className="px-3.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer disabled:opacity-50">
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            Generate Signals
          </button>
        </div>
      </div>

      {/* Aggregation Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 font-mono text-xs">
        {aggs.map((a) => (
          <div key={`${a.symbol}-${a.timeframe}`} className="p-3.5 rounded-xl bg-[#0a1120] border border-[#16233b] space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="font-bold text-white">{a.symbol}</span>
              <button type="button" onClick={() => onOpenChart(a.symbol)} className="text-cyan-400 hover:text-cyan-200 cursor-pointer" title="Open in Chart">
                <CandlestickChart className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="text-[11px]">
              <span className={`font-bold ${a.agreement_state === 'aligned_long' ? 'text-emerald-400' : a.agreement_state === 'aligned_short' ? 'text-rose-400' : 'text-amber-300'}`}>
                {a.agreement_state.replace('_', ' ').toUpperCase()}
              </span>
              <span className="text-slate-400 ml-2">Score: {a.consensus_score}</span>
            </div>
            <div className="text-[10px] text-slate-400">
              {a.long_count} Long • {a.short_count} Short • {a.total_signals} Strategies
            </div>
          </div>
        ))}
      </div>

      {/* Signal Ledger */}
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4">
        <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300 mb-2">
          Signal Ledger ({signals.length})
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full text-xs font-mono">
            <thead>
              <tr className="text-slate-400 border-b border-slate-800">
                <th className="py-1.5 text-left">Time</th>
                <th className="py-1.5 text-left">Instrument</th>
                <th className="py-1.5 text-left">Strategy</th>
                <th className="py-1.5 text-left">Direction</th>
                <th className="py-1.5 text-right">Ref Price</th>
                <th className="py-1.5 text-right">SL / TP</th>
                <th className="py-1.5 text-left pl-2">Regime</th>
              </tr>
            </thead>
            <tbody>
              {signals.length === 0 ? (
                <tr><td colSpan={7} className="py-8 text-center text-slate-400">Click Generate Signals to evaluate active strategies against latest stored bars.</td></tr>
              ) : (
                signals.slice(0, 80).map((s) => (
                  <tr key={s.signal_id} className="border-b border-slate-800/50">
                    <td className="py-1.5 text-slate-400 whitespace-nowrap">{s.signal_timestamp.slice(5, 16).replace('T', ' ')}</td>
                    <td className="py-1.5 font-bold text-white">{s.symbol}</td>
                    <td className="py-1.5 text-slate-300">{s.strategy_name}</td>
                    <td className={`py-1.5 font-bold ${s.direction === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}`}>{s.direction}</td>
                    <td className="py-1.5 text-right text-slate-200">{s.entry_reference_price ?? '—'}</td>
                    <td className="py-1.5 text-right text-slate-400">{s.stop_loss ?? '—'} / {s.take_profit ?? '—'}</td>
                    <td className="py-1.5 pl-2 text-cyan-300">{s.regime || '—'}</td>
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
