import React, { useState, useEffect } from 'react';
import { api } from '../../lib/api-client';
import { FIXED_FALLBACK_TICKERS, formatAssetPrice } from '../../lib/universe';
import type { MarketTicker } from '../../types';
import { TrendingUp, TrendingDown } from 'lucide-react';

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
    <div className="w-full bg-[#050709] border-b border-white/[0.07] py-1.5 px-4 overflow-x-auto scrollbar-none flex items-center gap-3 text-xs select-none">
      {/* Live Universe Indicator */}
      <div className="flex items-center gap-2 shrink-0 pr-3 border-r border-white/[0.08]">
        <span
          className={`w-1.5 h-1.5 rounded-full ${
            isLiveActive ? 'bg-emerald-400 animate-pulse' : 'bg-teal-400'
          }`}
        />
        <span className="text-[10px] font-mono uppercase tracking-[0.14em] text-slate-300 font-medium">
          24-Asset Universe
        </span>
        <span
          className={`text-[9px] font-mono uppercase tracking-wider px-1.5 py-0.5 rounded-full border ${
            isLiveActive
              ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25'
              : 'bg-white/[0.04] text-teal-300 border-teal-500/25'
          }`}
        >
          {isLiveActive ? 'LIVE' : 'STANDBY'}
        </span>
      </div>

      {/* Interactive Ticker Strip */}
      <div className="flex items-center gap-1.5 shrink-0">
        {tickers.map((t) => {
          const displayLabel = t.label || t.display_symbol || t.symbol;
          const ac = t.asset_class || t.category;
          const hasChg =
            t.change_pct !== null && t.change_pct !== undefined && Number.isFinite(t.change_pct);
          const isPos = hasChg ? (t.change_pct as number) >= 0 : t.is_positive;
          return (
            <button
              key={t.symbol}
              type="button"
              onClick={() => onSelectStock?.(t.symbol)}
              className="flex items-center gap-2 bg-transparent hover:bg-white/[0.05] border border-transparent hover:border-white/[0.12] rounded-lg px-2.5 py-1 whitespace-nowrap cursor-pointer transition-all duration-150 group"
              title={`${t.name} (${t.symbol}) — Click to inspect market quote & news correlation`}
            >
              <span className="font-mono font-semibold text-white group-hover:text-teal-300 transition-colors text-[11px]">
                {displayLabel}
              </span>
              <span className="text-[9px] font-mono uppercase tracking-wider text-slate-500">
                {ac}
              </span>
              <span className="font-mono sf-num text-slate-200 font-medium text-[11px]">
                {formatAssetPrice(t.price, t.symbol, ac, 4)}
              </span>
              {hasChg ? (
                <span
                  className={`font-mono sf-num font-semibold flex items-center gap-0.5 text-[11px] ${
                    isPos ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {isPos ? (
                    <TrendingUp className="w-2.5 h-2.5" />
                  ) : (
                    <TrendingDown className="w-2.5 h-2.5" />
                  )}
                  {isPos ? '+' : ''}
                  {(t.change_pct as number).toFixed(2)}%
                </span>
              ) : (
                <span className="font-mono text-slate-600 text-[10px]">—</span>
              )}
            </button>
          );
        })}
      </div>

      <div className="ml-auto text-[10px] text-slate-500 font-mono hidden xl:flex items-center gap-1.5 shrink-0 pl-3 border-l border-white/[0.06]">
        <span>4 Fixed + Top-20 US Mega-Caps</span>
      </div>
    </div>
  );
};
