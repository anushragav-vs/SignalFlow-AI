import React, { useState, useEffect } from 'react';
import { api } from '../../lib/api-client';
import { FIXED_FALLBACK_TICKERS, formatAssetPrice } from '../../lib/universe';
import type { MarketTicker } from '../../types';
import { TrendingUp, TrendingDown, Sparkles } from 'lucide-react';

interface TopMarketRibbonProps {
  onSelectStock?: (symbol: string) => void;
}

export const TopMarketRibbon: React.FC<TopMarketRibbonProps> = ({ onSelectStock }) => {
  const [tickers, setTickers] = useState<MarketTicker[]>(FIXED_FALLBACK_TICKERS);
  const [isLiveActive, setIsLiveActive] = useState<boolean>(false);

  useEffect(() => {
    let isMounted = true;
    const fetchLiveTickers = async () => {
      try {
        const data = await api.getMarketTickers();
        if (isMounted && data && data.length > 0) {
          setTickers(data);
          setIsLiveActive(data.some((d) => d.is_live));
        }
      } catch (err) {
        console.warn('Using fixed universe metadata (market ticker feed unavailable):', err);
        if (isMounted) setIsLiveActive(false);
      }
    };

    fetchLiveTickers();
    const interval = setInterval(fetchLiveTickers, 25000);
    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, []);

  return (
    <div className="w-full bg-[#070d1a] border-b border-[#16233b] py-2 px-4 overflow-x-auto scrollbar-none flex items-center gap-3 text-xs select-none">
      {/* Live Badge */}
      <div className="flex items-center gap-1.5 text-slate-400 font-bold uppercase tracking-wider text-[10px] shrink-0 pr-3 border-r border-[#1a2944]">
        <span className={`w-2 h-2 rounded-full ${isLiveActive ? 'bg-emerald-400 animate-pulse' : 'bg-amber-400'}`} />
        <span className="text-white flex items-center gap-1 font-mono">
          <span>24-ASSET UNIVERSE</span>
        </span>
        <span className="text-[9px] px-1.5 py-0.2 rounded bg-cyan-950 text-cyan-400 border border-cyan-800">
          {isLiveActive ? 'LIVE' : 'STANDBY'}
        </span>
      </div>

      {/* Interactive Ribbon Ticker Chips */}
      <div className="flex items-center gap-2.5 shrink-0">
        {tickers.map((t) => {
          const displayLabel = t.label || t.display_symbol || t.symbol;
          const ac = t.asset_class || t.category;
          const hasChg = t.change_pct !== null && t.change_pct !== undefined && Number.isFinite(t.change_pct);
          const isPos = hasChg ? (t.change_pct as number) >= 0 : t.is_positive;
          return (
            <button
              key={t.symbol}
              type="button"
              onClick={() => onSelectStock?.(t.symbol)}
              className="flex items-center gap-2 bg-[#0c1527] hover:bg-[#13223f] border border-[#1b2a47] hover:border-cyan-500/60 rounded-lg px-2.5 py-1 whitespace-nowrap cursor-pointer transition-all duration-150 group shadow-sm active:scale-95"
              title={`${t.name} (${t.symbol}) — Click to inspect market quote & news correlation`}
            >
              <div className="flex items-center gap-1">
                <span className="font-bold text-white group-hover:text-cyan-300 transition-colors font-mono">
                  {displayLabel}
                </span>
                <span className="text-[9px] uppercase px-1 rounded bg-[#070d18] text-slate-400 font-mono">
                  {ac}
                </span>
              </div>

              <span className="font-mono text-slate-100 font-semibold text-xs">
                {formatAssetPrice(t.price, t.symbol, ac, 4)}
              </span>

              {hasChg ? (
                <span
                  className={`font-mono font-bold flex items-center text-[11px] ${
                    isPos ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {isPos ? '+' : ''}
                  {(t.change_pct as number).toFixed(2)}%
                </span>
              ) : (
                <span className="font-mono text-slate-500 text-[10px]">—</span>
              )}

              {hasChg && (
                <span
                  className={`text-[9px] px-1.5 py-0.5 rounded font-mono font-medium flex items-center gap-0.5 ${
                    isPos
                      ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                      : 'bg-rose-500/15 text-rose-400 border border-rose-500/30'
                  }`}
                >
                  {isPos ? <TrendingUp className="w-2.5 h-2.5" /> : <TrendingDown className="w-2.5 h-2.5" />}
                  <span>{isPos ? 'BULL' : 'BEAR'}</span>
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className="ml-auto text-[10px] text-slate-500 font-mono hidden md:flex items-center gap-1 shrink-0 pl-2">
        <Sparkles className="w-3 h-3 text-cyan-400" />
        <span>4 Fixed + Top-20 US Mega-Caps</span>
      </div>
    </div>
  );
};
