import React, { useEffect, useState } from 'react';
import { BookOpen, Plus } from 'lucide-react';
import { platformApi, type JournalEntry } from '../../lib/platform-api';

export const TradingJournalPage: React.FC = () => {
  const [entries, setEntries] = useState<JournalEntry[]>([]);
  const [analytics, setAnalytics] = useState<any>(null);
  const [symbol, setSymbol] = useState('EURUSD');
  const [direction, setDirection] = useState<'LONG' | 'SHORT'>('LONG');
  const [thesis, setThesis] = useState('');
  const [mistakes, setMistakes] = useState('');
  const [tags, setTags] = useState('');

  const load = async () => {
    const res = await platformApi.listJournal();
    setEntries(res.entries);
    setAnalytics(res.analytics);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const handleAdd = async () => {
    if (!thesis.trim()) return;
    await platformApi.createJournalEntry({
      symbol,
      direction,
      thesis: thesis.trim(),
      mistakes: mistakes.trim(),
      tags: tags.split(',').map((t) => t.trim()).filter(Boolean),
    });
    setThesis('');
    setMistakes('');
    setTags('');
    load();
  };

  return (
    <div className="space-y-4">
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4">
        <h2 className="text-lg font-bold text-white flex items-center gap-2">
          <BookOpen className="w-5 h-5 text-cyan-400" />
          Trading Journal
        </h2>
        <p className="text-xs text-slate-400 mt-0.5">
          Automatic execution records linked from Paper Trading alongside manual trading theses, observations, mistakes, and tags.
        </p>
      </div>

      {analytics && (
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 bg-[#090f1d] border border-[#16233b] rounded-xl p-3.5 font-mono text-xs">
          <div><span className="text-[10px] text-slate-400 block">ENTRIES</span><strong className="text-white">{analytics.total_entries}</strong></div>
          <div><span className="text-[10px] text-slate-400 block">CLOSED</span><strong className="text-white">{analytics.closed_trades}</strong></div>
          <div><span className="text-[10px] text-slate-400 block">WIN RATE</span><strong className="text-cyan-300">{analytics.win_rate_pct != null ? `${analytics.win_rate_pct}%` : 'N/A'}</strong></div>
          <div><span className="text-[10px] text-slate-400 block">PROFIT FACTOR</span><strong className="text-emerald-300">{analytics.profit_factor ?? 'N/A'}</strong></div>
          <div><span className="text-[10px] text-slate-400 block">NET REALIZED</span><strong className={analytics.net_realized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}>${analytics.net_realized_pnl}</strong></div>
        </div>
      )}

      {/* Manual Entry Form */}
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-2.5 text-xs font-mono">
        <div className="flex flex-wrap gap-2">
          <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white">
            {['EURUSD', 'GBPUSD', 'XAUUSD', 'XAGUSD', 'AAPL', 'MSFT', 'NVDA', 'TSLA'].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select value={direction} onChange={(e) => setDirection(e.target.value as any)} className="px-2.5 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white">
            <option value="LONG">LONG</option>
            <option value="SHORT">SHORT</option>
          </select>
          <input value={thesis} onChange={(e) => setThesis(e.target.value)} placeholder="Trading thesis / rationale..." className="flex-1 min-w-[200px] px-3 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
          <input value={mistakes} onChange={(e) => setMistakes(e.target.value)} placeholder="Mistakes / lessons..." className="w-48 px-3 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
          <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="tags (comma)" className="w-36 px-3 py-1.5 rounded bg-[#0d1627] border border-[#1b2a47] text-white" />
          <button type="button" onClick={handleAdd} className="px-3.5 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white font-bold flex items-center gap-1 cursor-pointer">
            <Plus className="w-3.5 h-3.5" /> Log Entry
          </button>
        </div>
      </div>

      {/* Entries Table */}
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-2">
        {entries.length === 0 ? (
          <div className="py-8 text-center text-xs text-slate-400">No journal entries yet. Place a paper trade or log a manual thesis above.</div>
        ) : (
          entries.map((e) => (
            <div key={e.entry_id} className="p-3 rounded-lg bg-[#0d1627] border border-[#1b2a47] text-xs space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2 font-mono">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-white">{e.symbol}</span>
                  <span className={`font-bold ${e.direction === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}`}>{e.direction}</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-900 text-slate-400">
                    {e.auto_created ? 'AUTO (PAPER)' : 'MANUAL'}
                  </span>
                </div>
                <span className={`font-bold ${(e.realized_pnl ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                  {e.realized_pnl != null ? `$${e.realized_pnl.toFixed(2)}` : 'OPEN / NOTE'}
                </span>
              </div>
              {e.thesis && <div className="text-slate-200">{e.thesis}</div>}
              {e.entry_reason && <div className="text-[11px] text-slate-400">Entry: {e.entry_reason}</div>}
              {e.mistakes && <div className="text-[11px] text-amber-300">Lesson: {e.mistakes}</div>}
              {e.tags.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-0.5">
                  {e.tags.map((t) => (
                    <span key={t} className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-950/60 text-cyan-300">#{t}</span>
                  ))}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
};
