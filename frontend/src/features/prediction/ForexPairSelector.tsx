import React from 'react';
import { Coins, Sparkles, TrendingUp, TrendingDown } from 'lucide-react';
import type { ForexInstrument } from '../../types';
import { formatAssetPrice, inferAssetClass } from '../../lib/universe';

interface ForexPairSelectorProps {
  instruments: ForexInstrument[];
  selectedSymbol: string;
  onSelectSymbol: (symbol: string) => void;
  isLoading?: boolean;
}

export const ForexPairSelector: React.FC<ForexPairSelectorProps> = ({
  instruments,
  selectedSymbol,
  onSelectSymbol,
  isLoading = false,
}) => {
  return (
    <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-3 shadow-lg">
      <div className="flex items-center justify-between mb-2 px-1">
        <span className="text-[11px] font-mono tracking-wider uppercase text-slate-400 flex items-center gap-1.5">
          <Coins className="w-3.5 h-3.5 text-blue-400" />
          Target Instruments (4 Fixed Metals/Forex + Top-20 US Equities)
        </span>
        <span className="text-[10px] text-slate-500 font-mono">
          {instruments.length} Active Instruments
        </span>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2 max-h-[260px] overflow-y-auto pr-1 custom-scrollbar">
        {instruments.map((inst) => {
          const isSelected = inst.symbol === selectedSymbol;
          const ac = inferAssetClass(inst.symbol, inst.asset_class);
          const hasChg = inst.change_pct_24h !== null && inst.change_pct_24h !== undefined && Number.isFinite(inst.change_pct_24h);
          const change = hasChg ? (inst.change_pct_24h as number) : 0;
          const isPositive = change >= 0;

          return (
            <button
              key={inst.symbol}
              onClick={() => onSelectSymbol(inst.symbol)}
              disabled={isLoading}
              className={`text-left p-2.5 rounded-lg border transition-all duration-150 relative group flex flex-col justify-between cursor-pointer focus:outline-none focus:ring-1 focus:ring-cyan-500/50 ${
                isSelected
                  ? 'bg-blue-950/40 border-blue-500/80 shadow-[0_0_12px_rgba(59,130,246,0.25)]'
                  : 'bg-[#0d1627] border-[#16233b] hover:border-slate-600 hover:bg-[#121e38] hover:-translate-y-0.5 hover:shadow-md'
              }`}
              title={`${inst.company_name || inst.name} (${inst.symbol})`}
            >
              <div className="flex items-center justify-between w-full mb-0.5 gap-1">
                <span className={`font-mono text-xs font-bold tracking-tight truncate ${isSelected ? 'text-blue-300' : 'text-white'}`}>
                  {inst.rank != null ? `#${inst.rank} ` : ''}{inst.symbol}
                </span>
                {ac === 'METAL' ? (
                  <span className="text-[9px] px-1 py-0.2 rounded font-mono font-medium bg-amber-500/20 text-amber-300 border border-amber-500/30 flex items-center gap-0.5 shrink-0">
                    <Sparkles className="w-2.5 h-2.5" />
                    METAL
                  </span>
                ) : ac === 'EQUITY' ? (
                  <span className="text-[9px] px-1 py-0.2 rounded font-mono text-cyan-300 bg-cyan-500/15 border border-cyan-500/30 shrink-0">
                    EQUITY
                  </span>
                ) : (
                  <span className="text-[9px] px-1 py-0.2 rounded font-mono text-slate-300 bg-slate-800/70 shrink-0">
                    FOREX
                  </span>
                )}
              </div>

              <div className="text-[9px] text-slate-400 truncate mb-1">
                {inst.company_name || inst.name}
              </div>

              <div>
                <div className="font-mono text-xs font-semibold text-slate-200">
                  {inst.price !== null && inst.price !== undefined && inst.price > 0
                    ? formatAssetPrice(inst.price, inst.symbol, ac, 5)
                    : 'Unavailable'}
                </div>
                <div className="flex items-center justify-between text-[10px] mt-0.5 font-mono">
                  {hasChg ? (
                    <span className={isPositive ? 'text-emerald-400 flex items-center' : 'text-rose-400 flex items-center'}>
                      {isPositive ? <TrendingUp className="w-2.5 h-2.5 mr-0.5 inline" /> : <TrendingDown className="w-2.5 h-2.5 mr-0.5 inline" />}
                      {isPositive ? '+' : ''}{change.toFixed(2)}%
                    </span>
                  ) : (
                    <span className="text-slate-500 text-[9px]">No quote</span>
                  )}
                  <span className="text-slate-500 text-[9px]">
                    {ac === 'FOREX'
                      ? (inst.spread ? `${(inst.spread / (inst.pip_size || 0.0001)).toFixed(1)}p` : '—')
                      : (inst.spread ? `$${inst.spread.toFixed(2)}` : ac)}
                  </span>
                </div>
              </div>

              {isSelected && (
                <div className="absolute -top-1 -right-1 w-2.5 h-2.5 bg-blue-500 rounded-full border-2 border-[#090f1d]" />
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
};
