import React, { useEffect, useState } from 'react';
import { ShieldCheck, Wallet } from 'lucide-react';
import {
  platformApi,
  type PaperAccount,
  type PaperExecution,
  type PaperOrder,
  type PaperPosition,
} from '../../lib/platform-api';

export const PaperTradingPage: React.FC = () => {
  const [accounts, setAccounts] = useState<PaperAccount[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [detail, setDetail] = useState<{
    account: PaperAccount;
    positions: PaperPosition[];
    orders: PaperOrder[];
    executions: PaperExecution[];
  } | null>(null);

  const [newName, setNewName] = useState('Research Paper Account');
  const [newCap, setNewCap] = useState(100000);
  const [symbol, setSymbol] = useState('EURUSD');
  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY');
  const [orderType, setOrderType] = useState<'market' | 'limit' | 'stop'>('market');
  const [qty, setQty] = useState(1000);
  const [sl, setSl] = useState('');
  const [tp, setTp] = useState('');
  const [notice, setNotice] = useState<string | null>(null);

  const loadAccounts = async (pickId?: string) => {
    const res = await platformApi.listPaperAccounts();
    setAccounts(res.accounts);
    const id = pickId || selectedId || res.accounts[0]?.account_id || '';
    if (id) {
      setSelectedId(id);
      const det = await platformApi.getPaperAccountDetail(id);
      setDetail(det);
    }
  };

  useEffect(() => {
    loadAccounts().catch(() => {});
  }, []);

  const handleCreateAccount = async () => {
    try {
      const acc = await platformApi.createPaperAccount({
        name: newName,
        initial_capital: newCap,
        risk_limits: {
          max_risk_per_trade_pct: 2.0,
          max_open_positions: 5,
          daily_loss_limit_pct: 5.0,
          max_drawdown_pct: 15.0,
          max_exposure_pct: 100.0,
        },
      });
      setNotice(`Created simulated paper account "${acc.name}" ($${acc.initial_capital.toLocaleString()}).`);
      await loadAccounts(acc.account_id);
    } catch (err: any) {
      setNotice(`Error: ${err?.message}`);
    }
  };

  const handleOrder = async () => {
    if (!selectedId) return;
    setNotice(null);
    try {
      const res = await platformApi.placePaperOrder({
        account_id: selectedId,
        symbol,
        side,
        order_type: orderType,
        quantity: qty,
        stop_loss: sl ? Number(sl) : undefined,
        take_profit: tp ? Number(tp) : undefined,
      });
      if (res.order.status === 'rejected') {
        setNotice(`Order REJECTED by risk engine: ${res.order.rejection_reason}`);
      } else {
        setNotice(`Order ${res.order.status.toUpperCase()}: ${side} ${qty} ${symbol} @ ${res.order.fill_price ?? 'pending'}`);
      }
      await loadAccounts(selectedId);
    } catch (err: any) {
      setNotice(`Order error: ${err?.message}`);
    }
  };

  const handleClose = async (posId: string) => {
    await platformApi.closePaperPosition(posId);
    setNotice(`Closed paper position ${posId} and updated linked Trading Journal entry.`);
    await loadAccounts(selectedId);
  };

  const acc = detail?.account;

  return (
    <div className="space-y-4">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 bg-[#0a1120] border border-[#16233b] rounded-xl p-4">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <Wallet className="w-5 h-5 text-emerald-400" />
            Paper Trading Engine
            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-950/60 border border-amber-700/50 text-amber-300">
              SIMULATED ONLY • NO LIVE BROKER
            </span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Simulated market/limit/stop orders with spread, slippage, commissions, hard account risk limits, and auto-linked journal entries.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
          <input value={newName} onChange={(e) => setNewName(e.target.value)} className="px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white w-44" />
          <input type="number" value={newCap} onChange={(e) => setNewCap(Number(e.target.value))} className="px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white w-28" />
          <button type="button" onClick={handleCreateAccount} className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-bold cursor-pointer">
            New Account
          </button>
        </div>
      </div>

      {notice && (
        <div className="p-2.5 rounded-lg bg-cyan-950/30 border border-cyan-700/40 text-xs text-cyan-200">{notice}</div>
      )}

      {accounts.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {accounts.map((a) => (
            <button
              key={a.account_id}
              type="button"
              onClick={() => loadAccounts(a.account_id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-mono border cursor-pointer ${
                selectedId === a.account_id
                  ? 'bg-emerald-950/50 border-emerald-500 text-emerald-200'
                  : 'bg-[#0a1120] border-[#16233b] text-slate-300'
              }`}
            >
              {a.name} — ${a.equity.toLocaleString()}
            </button>
          ))}
        </div>
      )}

      {acc && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5 bg-[#090f1d] border border-[#16233b] rounded-xl p-3.5 font-mono text-xs">
            <div><span className="text-[10px] text-slate-400 block">EQUITY</span><strong className="text-white">${acc.equity.toLocaleString()}</strong></div>
            <div><span className="text-[10px] text-slate-400 block">BALANCE</span><strong className="text-slate-200">${acc.balance.toLocaleString()}</strong></div>
            <div><span className="text-[10px] text-slate-400 block">UNREALIZED</span><strong className={acc.unrealized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}>${acc.unrealized_pnl.toFixed(2)}</strong></div>
            <div><span className="text-[10px] text-slate-400 block">REALIZED</span><strong className={acc.realized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}>${acc.realized_pnl.toFixed(2)}</strong></div>
            <div><span className="text-[10px] text-slate-400 block">DRAWDOWN</span><strong className="text-rose-300">-{acc.drawdown_pct.toFixed(2)}%</strong></div>
            <div><span className="text-[10px] text-slate-400 block">STATUS</span><strong className="text-cyan-300 flex items-center gap-1"><ShieldCheck className="w-3 h-3" />{acc.status}</strong></div>
          </div>

          {/* Order Ticket */}
          <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4 flex flex-wrap items-end gap-2.5 text-xs font-mono">
            <label className="text-slate-400">Symbol
              <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="block mt-1 px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white">
                {['EURUSD', 'GBPUSD', 'XAUUSD', 'XAGUSD', 'AAPL', 'MSFT', 'NVDA', 'TSLA'].map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label className="text-slate-400">Side
              <select value={side} onChange={(e) => setSide(e.target.value as any)} className="block mt-1 px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white">
                <option value="BUY">BUY (Long)</option>
                <option value="SELL">SELL (Short)</option>
              </select>
            </label>
            <label className="text-slate-400">Type
              <select value={orderType} onChange={(e) => setOrderType(e.target.value as any)} className="block mt-1 px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white">
                <option value="market">Market</option>
                <option value="limit">Limit</option>
                <option value="stop">Stop</option>
              </select>
            </label>
            <label className="text-slate-400">Qty
              <input type="number" value={qty} onChange={(e) => setQty(Number(e.target.value))} className="block mt-1 w-24 px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
            </label>
            <label className="text-slate-400">Stop Loss
              <input type="number" step="any" placeholder="Optional" value={sl} onChange={(e) => setSl(e.target.value)} className="block mt-1 w-24 px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
            </label>
            <label className="text-slate-400">Take Profit
              <input type="number" step="any" placeholder="Optional" value={tp} onChange={(e) => setTp(e.target.value)} className="block mt-1 w-24 px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
            </label>
            <button
              type="button"
              onClick={handleOrder}
              className={`px-4 py-1.5 rounded font-bold text-white cursor-pointer ${side === 'BUY' ? 'bg-emerald-600 hover:bg-emerald-500' : 'bg-rose-600 hover:bg-rose-500'}`}
            >
              Submit Paper Order
            </button>
          </div>

          {/* Open Positions */}
          <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-2">
            <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300">
              Positions ({detail?.positions.length || 0})
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono">
                <thead>
                  <tr className="text-slate-400 border-b border-slate-800">
                    <th className="py-1.5 text-left">Symbol</th>
                    <th className="py-1.5 text-left">Dir</th>
                    <th className="py-1.5 text-right">Qty</th>
                    <th className="py-1.5 text-right">Entry</th>
                    <th className="py-1.5 text-right">Current</th>
                    <th className="py-1.5 text-right">Unrealized</th>
                    <th className="py-1.5 text-right">Realized</th>
                    <th className="py-1.5 text-left pl-2">Status</th>
                    <th className="py-1.5 text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {(detail?.positions || []).map((p) => (
                    <tr key={p.position_id} className="border-b border-slate-800/50">
                      <td className="py-1.5 text-white font-bold">{p.symbol}</td>
                      <td className={`py-1.5 font-bold ${p.direction === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}`}>{p.direction}</td>
                      <td className="py-1.5 text-right text-slate-200">{p.quantity}</td>
                      <td className="py-1.5 text-right text-slate-300">{p.entry_price}</td>
                      <td className="py-1.5 text-right text-slate-300">{p.current_price}</td>
                      <td className={`py-1.5 text-right ${p.unrealized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>${p.unrealized_pnl.toFixed(2)}</td>
                      <td className={`py-1.5 text-right ${p.realized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>${p.realized_pnl.toFixed(2)}</td>
                      <td className="py-1.5 pl-2 text-cyan-300">{p.status}</td>
                      <td className="py-1.5 text-right">
                        {p.status === 'open' && (
                          <button type="button" onClick={() => handleClose(p.position_id)} className="px-2 py-0.5 rounded bg-rose-950/60 border border-rose-700 text-rose-200 text-[10px] cursor-pointer">
                            Close
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
