import React, { useEffect, useState } from 'react';
import { Code2, Play, Plus, Trash2 } from 'lucide-react';
import { platformApi, type RuleCondition, type StrategyDefinition } from '../../lib/platform-api';

const FIELDS = ['close', 'ema_fast', 'ema_slow', 'sma_fast', 'sma_slow', 'rsi_14', 'atr_14', 'atr_pct', 'prior_high', 'prior_low'];
const OPS: RuleCondition['op'][] = ['gt', 'lt', 'gte', 'lte', 'cross_above', 'cross_below'];

export const StrategyBuilderPage: React.FC = () => {
  const [strategies, setStrategies] = useState<StrategyDefinition[]>([]);
  const [name, setName] = useState('EMA Trend + RSI Filter');
  const [description, setDescription] = useState('Long when fast EMA crosses above slow EMA with RSI > 50.');
  const [symbol, setSymbol] = useState('EURUSD');
  const [timeframe, setTimeframe] = useState('1h');
  const [logic, setLogic] = useState<'AND' | 'OR'>('AND');
  const [conditions, setConditions] = useState<RuleCondition[]>([
    { left: 'ema_fast', op: 'cross_above', right_field: 'ema_slow', right_value: null },
    { left: 'rsi_14', op: 'gt', right_field: null, right_value: 50 },
  ]);
  const [slMult, setSlMult] = useState<number>(2.0);
  const [tpMult, setTpMult] = useState<number>(3.0);
  const [sizePct, setSizePct] = useState<number>(10);
  const [btResult, setBtResult] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = async () => {
    const res = await platformApi.listStrategies();
    setStrategies(res.strategies);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const handleSave = async () => {
    setNotice(null);
    try {
      await platformApi.createStrategy({
        name,
        description,
        symbols: [symbol],
        timeframe,
        is_active: true,
        indicators: { fast_period: 9, slow_period: 21, rsi_period: 14, atr_period: 14, breakout_lookback: 20 },
        entry_long: { logic, conditions },
        entry_short: null,
        exit_long: { logic: 'OR', conditions: [{ left: 'ema_fast', op: 'cross_below', right_field: 'ema_slow' }] },
        exit_short: null,
        risk: {
          stop_loss_atr_mult: slMult,
          take_profit_atr_mult: tpMult,
          trailing_stop_atr_mult: null,
          position_sizing: 'fixed_fractional',
          position_size_pct: sizePct / 100,
          max_concurrent_positions: 3,
          allowed_sessions: [],
        },
      });
      setNotice(`Saved declarative strategy "${name}". Reusable in Backtesting, Paper Trading & Signals.`);
      await load();
    } catch (err: any) {
      setNotice(`Error: ${err?.message}`);
    }
  };

  const handleRunBt = async (strat: StrategyDefinition) => {
    setNotice(`Running causal backtest for "${strat.name}" on ${strat.symbols[0] || 'EURUSD'}...`);
    try {
      const res = await platformApi.backtestCustomStrategy(
        strat.strategy_id,
        strat.symbols[0] || 'EURUSD',
        strat.timeframe,
        10000
      );
      setBtResult(res);
      setNotice(null);
    } catch (err: any) {
      setNotice(`Backtest failed: ${err?.message}`);
    }
  };

  return (
    <div className="space-y-4">
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4">
        <h2 className="text-lg font-bold text-white flex items-center gap-2">
          <Code2 className="w-5 h-5 text-cyan-400" />
          Algorithmic Strategy Builder
        </h2>
        <p className="text-xs text-slate-400 mt-0.5">
          Safe declarative AND/OR rule definitions (zero arbitrary Python execution). Versioned and reused identically across Backtesting Lab, Paper Trading, and Multi-Strategy Signals.
        </p>
      </div>

      {notice && (
        <div className="p-2.5 rounded-lg bg-cyan-950/30 border border-cyan-700/40 text-xs text-cyan-200">{notice}</div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Builder Form */}
        <div className="lg:col-span-7 bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-3 text-xs font-mono">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Strategy Name"
              className="md:col-span-2 px-3 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white"
            />
            <select
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              className="px-2 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white"
            >
              {['EURUSD', 'GBPUSD', 'XAUUSD', 'XAGUSD', 'AAPL', 'MSFT', 'NVDA', 'TSLA'].map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
          <input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Description"
            className="w-full px-3 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-slate-200"
          />

          <div className="flex flex-wrap items-center gap-2">
            <span className="text-slate-400">Entry Long Logic:</span>
            <select
              value={logic}
              onChange={(e) => setLogic(e.target.value as 'AND' | 'OR')}
              className="px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-cyan-300"
            >
              <option value="AND">AND (All rules)</option>
              <option value="OR">OR (Any rule)</option>
            </select>
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white"
            >
              {['5m', '15m', '1h', '4h', '1D'].map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </select>
            <button
              type="button"
              onClick={() =>
                setConditions((prev) => [...prev, { left: 'close', op: 'gt', right_field: 'ema_slow', right_value: null }])
              }
              className="ml-auto px-2.5 py-1 rounded bg-teal-600/30 border border-teal-500/40 text-teal-200 flex items-center gap-1 cursor-pointer"
            >
              <Plus className="w-3 h-3" /> Add Rule
            </button>
          </div>

          <div className="space-y-2">
            {conditions.map((c, idx) => (
              <div key={idx} className="flex flex-wrap items-center gap-2 p-2 rounded bg-[#070c17] border border-slate-800">
                <select
                  value={c.left}
                  onChange={(e) => setConditions((p) => p.map((x, i) => (i === idx ? { ...x, left: e.target.value } : x)))}
                  className="px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white"
                >
                  {FIELDS.map((f) => (
                    <option key={f} value={f}>{f}</option>
                  ))}
                </select>
                <select
                  value={c.op}
                  onChange={(e) => setConditions((p) => p.map((x, i) => (i === idx ? { ...x, op: e.target.value as any } : x)))}
                  className="px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-amber-300"
                >
                  {OPS.map((o) => (
                    <option key={o} value={o}>{o}</option>
                  ))}
                </select>
                <input
                  type="number"
                  step="any"
                  placeholder="Value (optional)"
                  value={c.right_value ?? ''}
                  onChange={(e) =>
                    setConditions((p) =>
                      p.map((x, i) =>
                        i === idx
                          ? { ...x, right_value: e.target.value === '' ? null : Number(e.target.value), right_field: e.target.value === '' ? x.right_field || 'ema_slow' : null }
                          : x
                      )
                    )
                  }
                  className="w-28 px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white"
                />
                {!c.right_value && c.right_value !== 0 && (
                  <select
                    value={c.right_field || 'ema_slow'}
                    onChange={(e) => setConditions((p) => p.map((x, i) => (i === idx ? { ...x, right_field: e.target.value, right_value: null } : x)))}
                    className="px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-cyan-300"
                  >
                    {FIELDS.map((f) => (
                      <option key={f} value={f}>{f}</option>
                    ))}
                  </select>
                )}
                <button
                  type="button"
                  onClick={() => setConditions((p) => p.filter((_, i) => i !== idx))}
                  className="ml-auto text-slate-500 hover:text-rose-400 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-800">
            <label className="text-[11px] text-slate-400">
              SL (ATRx)
              <input type="number" step="0.25" value={slMult} onChange={(e) => setSlMult(Number(e.target.value))} className="w-full mt-1 px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
            </label>
            <label className="text-[11px] text-slate-400">
              TP (ATRx)
              <input type="number" step="0.25" value={tpMult} onChange={(e) => setTpMult(Number(e.target.value))} className="w-full mt-1 px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
            </label>
            <label className="text-[11px] text-slate-400">
              Position %
              <input type="number" step="1" value={sizePct} onChange={(e) => setSizePct(Number(e.target.value))} className="w-full mt-1 px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
            </label>
          </div>

          <button
            type="button"
            onClick={handleSave}
            className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-bold cursor-pointer"
          >
            Save Versioned Strategy
          </button>
        </div>

        {/* Saved Strategies */}
        <div className="lg:col-span-5 bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-2.5">
          <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300">
            Saved Strategies ({strategies.length})
          </h3>
          {strategies.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-400">No custom strategies saved yet.</div>
          ) : (
            strategies.map((s) => (
              <div key={s.strategy_id} className="p-3 rounded-lg bg-[#0d1627] border border-[#1b2a47] space-y-1.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-white">{s.name}</span>
                  <span className="text-[10px] font-mono text-cyan-300">v{s.version} • {s.timeframe}</span>
                </div>
                <p className="text-[11px] text-slate-400">{s.description}</p>
                <div className="flex items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => handleRunBt(s)}
                    className="px-2.5 py-1 rounded bg-emerald-600/25 border border-emerald-500/40 text-emerald-300 text-[11px] font-mono flex items-center gap-1 cursor-pointer"
                  >
                    <Play className="w-3 h-3" /> Backtest
                  </button>
                  <button
                    type="button"
                    onClick={async () => { await platformApi.deleteStrategy(s.strategy_id); load(); }}
                    className="ml-auto text-slate-500 hover:text-rose-400 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {btResult && (
        <div className="bg-[#0a1120] border border-emerald-700/40 rounded-xl p-4 text-xs font-mono space-y-2">
          <div className="font-bold text-emerald-300">
            Backtest Result: {btResult.strategy_name} (v{btResult.strategy_version}) • {btResult.symbol} ({btResult.timeframe})
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div><span className="text-slate-500 block">Net Profit</span><strong className={btResult.overall_metrics.net_profit >= 0 ? 'text-emerald-400' : 'text-rose-400'}>${btResult.overall_metrics.net_profit}</strong></div>
            <div><span className="text-slate-500 block">Return %</span><strong className="text-white">{btResult.overall_metrics.total_return_pct}%</strong></div>
            <div><span className="text-slate-500 block">Trades</span><strong className="text-white">{btResult.overall_metrics.num_trades}</strong></div>
            <div><span className="text-slate-500 block">Win Rate</span><strong className="text-cyan-300">{btResult.overall_metrics.win_rate_pct ?? 'N/A'}%</strong></div>
            <div><span className="text-slate-500 block">Max DD</span><strong className="text-rose-400">-{btResult.overall_metrics.max_drawdown_pct}%</strong></div>
          </div>
        </div>
      )}
    </div>
  );
};
