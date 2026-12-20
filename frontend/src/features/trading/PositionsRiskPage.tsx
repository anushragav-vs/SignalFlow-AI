import React, { useEffect, useState } from 'react';
import { Calculator, ShieldAlert } from 'lucide-react';
import { platformApi, type PaperAccount, type PaperPosition } from '../../lib/platform-api';

export const PositionsRiskPage: React.FC = () => {
  const [accounts, setAccounts] = useState<PaperAccount[]>([]);
  const [openPositions, setOpenPositions] = useState<PaperPosition[]>([]);

  const [equity, setEquity] = useState(100000);
  const [riskPct, setRiskPct] = useState(1.0);
  const [entryPx, setEntryPx] = useState(1.1);
  const [slPx, setSlPx] = useState(1.095);
  const [tpPx, setTpPx] = useState(1.115);
  const [calcResult, setCalcResult] = useState<any>(null);
  const [calcErr, setCalcErr] = useState<string | null>(null);

  useEffect(() => {
    platformApi
      .listPaperAccounts()
      .then(async (res) => {
        setAccounts(res.accounts);
        const allOpen: PaperPosition[] = [];
        for (const a of res.accounts) {
          const det = await platformApi.getPaperAccountDetail(a.account_id);
          allOpen.push(...det.positions.filter((p) => p.status === 'open'));
        }
        setOpenPositions(allOpen);
      })
      .catch(() => {});
  }, []);

  const handleCalc = async () => {
    setCalcErr(null);
    try {
      const r = await platformApi.calcPositionSize({
        account_equity: equity,
        risk_pct: riskPct,
        entry_price: entryPx,
        stop_loss_price: slPx,
        take_profit_price: tpPx,
      });
      setCalcResult(r);
    } catch (err: any) {
      setCalcErr(err?.message);
    }
  };

  return (
    <div className="space-y-4">
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4">
        <h2 className="text-lg font-bold text-white flex items-center gap-2">
          <ShieldAlert className="w-5 h-5 text-amber-400" />
          Positions &amp; Risk Management
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-950/60 border border-amber-700/50 text-amber-300">
            PAPER ACCOUNTS ONLY
          </span>
        </h2>
        <p className="text-xs text-slate-400 mt-0.5">
          Centralized exposure monitor, daily loss/drawdown tracking, and position-sizing / risk-reward calculator.
        </p>
      </div>

      {/* Account Risk Summary Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 font-mono text-xs">
        {accounts.length === 0 ? (
          <div className="md:col-span-3 p-6 rounded-xl bg-[#0a1120] border border-[#16233b] text-center text-slate-400">
            No paper accounts created yet. Open Paper Trading to initialize a simulated account.
          </div>
        ) : (
          accounts.map((a) => (
            <div key={a.account_id} className="p-4 rounded-xl bg-[#0a1120] border border-[#16233b] space-y-2">
              <div className="flex justify-between items-center">
                <span className="font-bold text-white">{a.name}</span>
                <span className={`text-[10px] px-1.5 py-0.5 rounded ${a.status === 'active' ? 'bg-emerald-950/60 text-emerald-300' : 'bg-rose-950/60 text-rose-300'}`}>
                  {a.status}
                </span>
              </div>
              <div className="flex justify-between"><span className="text-slate-400">Equity</span><span className="text-white">${a.equity.toLocaleString()}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Gross Exposure</span><span className="text-cyan-300">${a.gross_exposure.toLocaleString()}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Drawdown / Limit</span><span className="text-rose-300">-{a.drawdown_pct.toFixed(2)}% / -{a.risk_limits.max_drawdown_pct}%</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Daily PnL</span><span className={a.daily_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}>${a.daily_pnl.toFixed(2)}</span></div>
            </div>
          ))
        )}
      </div>

      {/* Position Sizing & Risk/Reward Calculator */}
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-3 text-xs font-mono">
        <h3 className="text-xs uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
          <Calculator className="w-4 h-4 text-cyan-400" />
          Position-Sizing &amp; Risk/Reward Calculator
        </h3>
        <div className="grid grid-cols-2 md:grid-cols-6 gap-2 items-end">
          <label className="text-slate-400">Equity ($)
            <input type="number" value={equity} onChange={(e) => setEquity(Number(e.target.value))} className="block w-full mt-1 px-2 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
          </label>
          <label className="text-slate-400">Risk (%)
            <input type="number" step="0.1" value={riskPct} onChange={(e) => setRiskPct(Number(e.target.value))} className="block w-full mt-1 px-2 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
          </label>
          <label className="text-slate-400">Entry
            <input type="number" step="any" value={entryPx} onChange={(e) => setEntryPx(Number(e.target.value))} className="block w-full mt-1 px-2 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
          </label>
          <label className="text-slate-400">Stop Loss
            <input type="number" step="any" value={slPx} onChange={(e) => setSlPx(Number(e.target.value))} className="block w-full mt-1 px-2 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
          </label>
          <label className="text-slate-400">Take Profit
            <input type="number" step="any" value={tpPx} onChange={(e) => setTpPx(Number(e.target.value))} className="block w-full mt-1 px-2 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
          </label>
          <button type="button" onClick={handleCalc} className="px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white font-bold cursor-pointer">
            Calculate
          </button>
        </div>
        {calcErr && <div className="text-rose-400">{calcErr}</div>}
        {calcResult && (
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 p-3 rounded bg-[#070c17] border border-slate-800">
            <div><span className="text-slate-500 block">Risk $</span><strong className="text-amber-300">${calcResult.risk_amount_usd}</strong></div>
            <div><span className="text-slate-500 block">Stop Distance</span><strong className="text-white">{calcResult.stop_distance} ({calcResult.stop_distance_pct}%)</strong></div>
            <div><span className="text-slate-500 block">Recommended Qty</span><strong className="text-emerald-400">{calcResult.recommended_quantity}</strong></div>
            <div><span className="text-slate-500 block">Notional Exposure</span><strong className="text-cyan-300">${calcResult.notional_exposure_usd.toLocaleString()}</strong></div>
            <div><span className="text-slate-500 block">Risk / Reward</span><strong className="text-white">{calcResult.risk_reward_ratio != null ? `1:${calcResult.risk_reward_ratio}` : 'N/A'}</strong></div>
          </div>
        )}
      </div>

      {/* Open Positions */}
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-2">
        <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300">
          All Open Simulated Positions ({openPositions.length})
        </h3>
        {openPositions.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400">No open simulated positions.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono">
              <thead>
                <tr className="text-slate-400 border-b border-slate-800">
                  <th className="py-1.5 text-left">Instrument</th>
                  <th className="py-1.5 text-left">Dir</th>
                  <th className="py-1.5 text-right">Entry</th>
                  <th className="py-1.5 text-right">Current</th>
                  <th className="py-1.5 text-right">SL / TP</th>
                  <th className="py-1.5 text-right">Exposure</th>
                  <th className="py-1.5 text-right">Unrealized PnL</th>
                </tr>
              </thead>
              <tbody>
                {openPositions.map((p) => (
                  <tr key={p.position_id} className="border-b border-slate-800/50">
                    <td className="py-1.5 font-bold text-white">{p.symbol}</td>
                    <td className={`py-1.5 font-bold ${p.direction === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}`}>{p.direction}</td>
                    <td className="py-1.5 text-right text-slate-300">{p.entry_price}</td>
                    <td className="py-1.5 text-right text-slate-300">{p.current_price}</td>
                    <td className="py-1.5 text-right text-slate-400">{p.stop_loss ?? '—'} / {p.take_profit ?? '—'}</td>
                    <td className="py-1.5 text-right text-cyan-300">${p.risk_exposure.toLocaleString()}</td>
                    <td className={`py-1.5 text-right font-bold ${p.unrealized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>${p.unrealized_pnl.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
