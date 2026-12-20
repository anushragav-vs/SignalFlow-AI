import React, { useEffect, useState } from 'react';
import { CandlestickChart, Filter, Play, Save } from 'lucide-react';
import { platformApi, type ScannerMatch } from '../../lib/platform-api';

interface MarketScannerPageProps {
  onOpenChart: (symbol: string) => void;
}

const CONDITIONS = [
  { key: 'ema_cross_bullish', label: 'EMA 9/21 Bull Cross' },
  { key: 'ema_cross_bearish', label: 'EMA 9/21 Bear Cross' },
  { key: 'sma_cross_bullish', label: 'SMA 9/21 Bull Cross' },
  { key: 'sma_cross_bearish', label: 'SMA 9/21 Bear Cross' },
  { key: 'rsi_oversold', label: 'RSI Oversold' },
  { key: 'rsi_overbought', label: 'RSI Overbought' },
  { key: 'macd_cross_bullish', label: 'MACD Bull Cross' },
  { key: 'macd_cross_bearish', label: 'MACD Bear Cross' },
  { key: 'atr_expansion', label: 'ATR Expansion' },
  { key: 'breakout_high', label: '20-Bar High Breakout' },
  { key: 'breakout_low', label: '20-Bar Low Breakdown' },
  { key: 'sr_proximity', label: 'S/R Proximity' },
  { key: 'momentum_bullish', label: 'Bullish Momentum' },
  { key: 'momentum_bearish', label: 'Bearish Momentum' },
  { key: 'volume_spike', label: 'Volume Spike (Vol Assets)' },
];

export const MarketScannerPage: React.FC<MarketScannerPageProps> = ({ onOpenChart }) => {
  const [timeframe, setTimeframe] = useState<string>('1h');
  const [selectedConds, setSelectedConds] = useState<string[]>([
    'ema_cross_bullish',
    'ema_cross_bearish',
    'rsi_oversold',
    'rsi_overbought',
    'macd_cross_bullish',
    'macd_cross_bearish',
    'breakout_high',
    'breakout_low',
    'atr_expansion',
  ]);
  const [matches, setMatches] = useState<ScannerMatch[]>([]);
  const [dirFilter, setDirFilter] = useState<string>('ALL');
  const [scannedCount, setScannedCount] = useState<number>(0);
  const [skippedCount, setSkippedCount] = useState<number>(0);
  const [scanName, setScanName] = useState<string>('Momentum & Breakout Scan');
  const [isScanning, setIsScanning] = useState<boolean>(false);
  const [notice, setNotice] = useState<string | null>(null);

  const toggleCond = (k: string) => {
    setSelectedConds((prev) => (prev.includes(k) ? prev.filter((x) => x !== k) : [...prev, k]));
  };

  const runScan = async () => {
    setIsScanning(true);
    setNotice(null);
    try {
      const res = await platformApi.runScan({ timeframe, conditions: selectedConds });
      setMatches(res.matches);
      setScannedCount(res.instruments_scanned);
      setSkippedCount(res.instruments_skipped.length);
    } catch (err: any) {
      setNotice(`Scan failed: ${err?.message}`);
    } finally {
      setIsScanning(false);
    }
  };

  const saveConfig = async () => {
    try {
      await platformApi.saveScannerConfig({ name: scanName, timeframe, conditions: selectedConds });
      setNotice(`Saved scanner config "${scanName}".`);
    } catch (err: any) {
      setNotice(`Save failed: ${err?.message}`);
    }
  };

  useEffect(() => {
    runScan();
  }, [timeframe]);

  const filtered = dirFilter === 'ALL' ? matches : matches.filter((m) => m.signal_direction === dirFilter);

  return (
    <div className="space-y-4">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 bg-[#0a1120] border border-[#16233b] rounded-xl p-4">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <Filter className="w-5 h-5 text-cyan-400" />
            Quantitative Market Scanner
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Screens all 24 active universe instruments for detected technical conditions (not guaranteed trade opportunities).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Scanner Timeframe"
            value={timeframe}
            onChange={(e) => setTimeframe(e.target.value)}
            className="px-3 py-1.5 rounded-lg bg-[#0d1627] border border-[#1b2a47] text-xs font-mono text-white"
          >
            {['5m', '15m', '1h', '4h', '1D', '1W'].map((tf) => (
              <option key={tf} value={tf}>{tf}</option>
            ))}
          </select>
          <input
            type="text"
            value={scanName}
            onChange={(e) => setScanName(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#1b2a47] text-xs text-white w-44"
          />
          <button
            type="button"
            onClick={saveConfig}
            className="px-3 py-1.5 rounded-lg bg-[#0d1627] border border-[#1b2a47] hover:border-cyan-500/50 text-xs text-slate-200 flex items-center gap-1.5 cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" /> Save
          </button>
          <button
            type="button"
            onClick={runScan}
            disabled={isScanning}
            className="px-3.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" /> {isScanning ? 'Scanning...' : 'Run Scan'}
          </button>
        </div>
      </div>

      {/* Condition toggles */}
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-3 flex flex-wrap gap-1.5">
        {CONDITIONS.map((c) => {
          const active = selectedConds.includes(c.key);
          return (
            <button
              key={c.key}
              type="button"
              onClick={() => toggleCond(c.key)}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-mono border cursor-pointer ${
                active
                  ? 'bg-cyan-950/60 border-cyan-500/60 text-cyan-200'
                  : 'bg-[#0d1627] border-[#1b2a47] text-slate-400 hover:text-white'
              }`}
            >
              {c.label}
            </button>
          );
        })}
      </div>

      {notice && (
        <div className="p-2.5 rounded-lg bg-cyan-950/30 border border-cyan-700/40 text-xs text-cyan-200">{notice}</div>
      )}

      {/* Results Table */}
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono">
          <span className="text-slate-300">
            {filtered.length} condition match(es) • {scannedCount} scanned ({skippedCount} skipped for insufficient cache)
          </span>
          <div className="flex items-center gap-1">
            {['ALL', 'BULLISH', 'BEARISH', 'NEUTRAL'].map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => setDirFilter(d)}
                className={`px-2.5 py-1 rounded text-[11px] cursor-pointer ${
                  dirFilter === d ? 'bg-cyan-600 text-white' : 'bg-[#0d1627] text-slate-400'
                }`}
              >
                {d}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs font-mono">
            <thead>
              <tr className="text-slate-400 border-b border-slate-800">
                <th className="py-2 text-left">Instrument</th>
                <th className="py-2 text-right">Price</th>
                <th className="py-2 text-left pl-3">Direction</th>
                <th className="py-2 text-left">Trigger Condition</th>
                <th className="py-2 text-left">Regime</th>
                <th className="py-2 text-right">RSI / ATR%</th>
                <th className="py-2 text-right">Score</th>
                <th className="py-2 text-right">Chart</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-slate-400">
                    No instruments currently match the selected conditions on {timeframe}.
                  </td>
                </tr>
              ) : (
                filtered.map((m, idx) => (
                  <tr key={`${m.symbol}-${m.trigger_condition}-${idx}`} className="border-b border-slate-800/50 hover:bg-[#0d1627]">
                    <td className="py-2">
                      <span className="font-bold text-white">{m.symbol}</span>
                      <span className="text-[10px] text-slate-500 ml-1.5">{m.asset_class}</span>
                    </td>
                    <td className="py-2 text-right text-slate-200">{m.current_price ?? 'N/A'}</td>
                    <td className="py-2 pl-3">
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${
                          m.signal_direction === 'BULLISH'
                            ? 'bg-emerald-950/60 text-emerald-300'
                            : m.signal_direction === 'BEARISH'
                            ? 'bg-rose-950/60 text-rose-300'
                            : 'bg-slate-800 text-slate-300'
                        }`}
                      >
                        {m.signal_direction}
                      </span>
                    </td>
                    <td className="py-2 text-slate-200">{m.condition_label}</td>
                    <td className="py-2 text-cyan-300">{m.regime || '—'}</td>
                    <td className="py-2 text-right text-slate-400">
                      {m.indicator_values.rsi_14 ?? 'N/A'} / {m.indicator_values.atr_pct ?? 'N/A'}%
                    </td>
                    <td className="py-2 text-right font-bold text-amber-300">{m.score.toFixed(0)}</td>
                    <td className="py-2 text-right">
                      <button
                        type="button"
                        onClick={() => onOpenChart(m.symbol)}
                        className="px-2 py-1 rounded bg-cyan-950/60 border border-cyan-700/50 text-cyan-300 hover:bg-cyan-900 text-[10px] inline-flex items-center gap-1 cursor-pointer"
                      >
                        <CandlestickChart className="w-3 h-3" /> Chart
                      </button>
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
