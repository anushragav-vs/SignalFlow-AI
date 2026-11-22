import React from 'react';
import { Coins, Sparkles, TrendingUp, TrendingDown } from 'lucide-react';
import type { ForexInstrument } from '../../types';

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
          Target Instruments (Forex Majors & Precious Metals)
        </span>
        <span className="text-[10px] text-slate-500 font-mono">
          {instruments.length} Instruments Configured
        </span>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
        {instruments.map((inst) => {
          const isSelected = inst.symbol === selectedSymbol;
          const isGold = inst.is_commodity || inst.symbol === 'XAU/USD';
          const change = inst.change_pct_24h ?? 0;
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
            >
              <div className="flex items-center justify-between w-full mb-1">
                <span className={`font-mono text-xs font-bold tracking-tight ${isSelected ? 'text-blue-300' : 'text-white'}`}>
                  {inst.symbol}
                </span>
                {isGold ? (
                  <span className="text-[9px] px-1 py-0.2 rounded font-mono font-medium bg-amber-500/20 text-amber-300 border border-amber-500/30 flex items-center gap-0.5">
                    <Sparkles className="w-2.5 h-2.5" />
                    GOLD
                  </span>
                ) : (
                  <span className="text-[9px] px-1 py-0.2 rounded font-mono text-slate-400 bg-slate-800/60">
                    FX
                  </span>
                )}
              </div>

              <div>
                <div className="font-mono text-xs font-semibold text-slate-200">
                  {inst.price > 0 ? (
                    isGold ? `$${inst.price.toFixed(2)}` : inst.price.toFixed(inst.symbol.includes('JPY') ? 3 : 5)
                  ) : (
                    '—'
                  )}
                </div>
                <div className="flex items-center justify-between text-[10px] mt-0.5 font-mono">
                  <span className={isPositive ? 'text-emerald-400 flex items-center' : 'text-rose-400 flex items-center'}>
                    {isPositive ? <TrendingUp className="w-2.5 h-2.5 mr-0.5 inline" /> : <TrendingDown className="w-2.5 h-2.5 mr-0.5 inline" />}
                    {isPositive ? '+' : ''}{change.toFixed(2)}%
                  </span>
                  <span className="text-slate-500 text-[9px]">
                    spr: {inst.spread ? (isGold ? `$${inst.spread.toFixed(2)}` : (inst.spread / inst.pip_size).toFixed(1) + 'p') : '—'}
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
