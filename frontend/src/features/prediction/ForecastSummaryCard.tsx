import React from 'react';
import {
  TrendingUp,
  TrendingDown,
  Minus,
  Target,
  ShieldCheck,
  Zap,
  Activity,
  Layers,
} from 'lucide-react';
import type { ForexPredictionResult } from '../../types';

interface ForecastSummaryCardProps {
  forecast: ForexPredictionResult;
  isLoading?: boolean;
}

export const ForecastSummaryCard: React.FC<ForecastSummaryCardProps> = ({
  forecast,
  isLoading = false,
}) => {
  const isBullish = forecast.direction === 'Bullish';
  const isBearish = forecast.direction === 'Bearish';
  const isGold = forecast.symbol.includes('XAU') || forecast.current_price > 500;
  const digits = isGold ? 2 : 5;

  const returnPositive = forecast.expected_return >= 0;

  // Direction color themes
  const badgeTheme = isBullish
    ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/50 shadow-[0_0_15px_rgba(16,185,129,0.25)]'
    : isBearish
    ? 'bg-rose-500/20 text-rose-300 border-rose-500/50 shadow-[0_0_15px_rgba(244,63,94,0.25)]'
    : 'bg-amber-500/20 text-amber-300 border-amber-500/50 shadow-[0_0_15px_rgba(245,158,11,0.25)]';

  const DirectionIcon = isBullish ? TrendingUp : isBearish ? TrendingDown : Minus;

  const pBull = Math.round((forecast.direction_probabilities?.Bullish ?? 0.33) * 100);
  const pSide = Math.round((forecast.direction_probabilities?.Sideways ?? 0.34) * 100);
  const pBear = Math.round((forecast.direction_probabilities?.Bearish ?? 0.33) * 100);

  return (
    <div className="bg-[#090f1d] border border-[#16233b] hover:border-[#1f3358] rounded-xl p-5 shadow-xl relative overflow-hidden flex flex-col justify-between transition-colors duration-200">
      {/* Background Subtle Ambient Glow */}
      <div
        className={`absolute -top-16 -right-16 w-48 h-48 rounded-full blur-3xl pointer-events-none opacity-20 ${
          isBullish ? 'bg-emerald-500' : isBearish ? 'bg-rose-500' : 'bg-amber-500'
        }`}
      />

      {/* Header & Direction Badge */}
      <div className="flex items-center justify-between pb-3 border-b border-[#16233b]/60">
        <div>
          <span className="text-[10px] font-mono tracking-wider text-slate-400 uppercase flex items-center gap-1.5">
            <Activity className="w-3.5 h-3.5 text-blue-400" />
            Quantitative Horizon Forecast ({forecast.timeframe})
          </span>
          <h3 className="font-mono text-base font-bold text-white mt-0.5">
            {forecast.symbol} Price Settlement Target
          </h3>
        </div>

        <div className={`px-3 py-1.5 rounded-lg border font-mono font-bold text-xs uppercase flex items-center gap-1.5 hover:brightness-110 transition-all duration-150 ${badgeTheme}`}>
          <DirectionIcon className="w-4 h-4" />
          {forecast.direction}
        </div>
      </div>

      {/* Main Metric Cards Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 my-4">
        {/* Metric 1: Target Price */}
        <div className="bg-[#0d1627] border border-[#16233b] hover:border-slate-700 hover:bg-[#101c34] p-3 rounded-lg flex flex-col justify-between transition-all duration-150">
          <span className="text-[10px] font-mono text-slate-400 uppercase flex items-center gap-1">
            <Target className="w-3 h-3 text-cyan-400" />
            Target Settlement Price
          </span>
          <div className="font-mono text-xl sm:text-2xl font-black text-white mt-1">
            {isGold ? `$${forecast.target_price.toFixed(2)}` : forecast.target_price.toFixed(digits)}
          </div>
          <span className="text-[10px] font-mono text-slate-400 mt-1">
            Current: {isGold ? `$${forecast.current_price.toFixed(2)}` : forecast.current_price.toFixed(digits)}
          </span>
        </div>

        {/* Metric 2: Expected Return */}
        <div className="bg-[#0d1627] border border-[#16233b] hover:border-slate-700 hover:bg-[#101c34] p-3 rounded-lg flex flex-col justify-between transition-all duration-150">
          <span className="text-[10px] font-mono text-slate-400 uppercase flex items-center gap-1">
            <Zap className="w-3 h-3 text-amber-400" />
            Expected Return
          </span>
          <div className={`font-mono text-xl sm:text-2xl font-black mt-1 ${returnPositive ? 'text-emerald-400' : 'text-rose-400'}`}>
            {returnPositive ? '+' : ''}{forecast.expected_return_pct.toFixed(3)}%
          </div>
          <span className="text-[10px] font-mono text-slate-400 mt-1">
            Fractional: {forecast.expected_return.toFixed(6)}
          </span>
        </div>

        {/* Metric 3: Uncertainty Interval */}
        <div className="bg-[#0d1627] border border-[#16233b] hover:border-slate-700 hover:bg-[#101c34] p-3 rounded-lg flex flex-col justify-between transition-all duration-150">
          <span className="text-[10px] font-mono text-slate-400 uppercase flex items-center gap-1">
            <Layers className="w-3 h-3 text-purple-400" />
            Quantile Interval (q10 - q90)
          </span>
          <div className="font-mono text-sm sm:text-base font-bold text-slate-200 mt-1">
            [{forecast.target_price_lower.toFixed(digits)} — {forecast.target_price_upper.toFixed(digits)}]
          </div>
          <span className="text-[10px] font-mono text-purple-300/80 mt-1">
            80% Coverage Prediction Cone
          </span>
        </div>
      </div>

      {/* Direction Probability Meter */}
      <div className="bg-[#0b1222] border border-[#16233b] p-3 rounded-lg">
        <div className="flex items-center justify-between text-xs font-mono mb-2">
          <span className="text-slate-400 flex items-center gap-1">
            <ShieldCheck className="w-3.5 h-3.5 text-blue-400" />
            Model Conviction: <strong className="text-white">{(forecast.confidence * 100).toFixed(1)}%</strong>
          </span>
          <span className="text-[11px] text-slate-500">
            {forecast.features_count} Features (Decider 2B + Gemini + Technicals)
          </span>
        </div>

        {/* 3-Way Probability Bar */}
        <div className="w-full h-2.5 bg-slate-800 rounded-full overflow-hidden flex shadow-inner">
          <div
            style={{ width: `${pBull}%` }}
            className="bg-emerald-500 h-full transition-all duration-300"
            title={`Bullish: ${pBull}%`}
          />
          <div
            style={{ width: `${pSide}%` }}
            className="bg-amber-500 h-full transition-all duration-300"
            title={`Sideways: ${pSide}%`}
          />
          <div
            style={{ width: `${pBear}%` }}
            className="bg-rose-500 h-full transition-all duration-300"
            title={`Bearish: ${pBear}%`}
          />
        </div>

        <div className="flex items-center justify-between text-[10px] font-mono mt-2 text-slate-400">
          <span className="text-emerald-400 flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-emerald-500 inline-block" />
            Bullish: {pBull}%
          </span>
          <span className="text-amber-400 flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-amber-500 inline-block" />
            Sideways: {pSide}%
          </span>
          <span className="text-rose-400 flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-rose-500 inline-block" />
            Bearish: {pBear}%
          </span>
        </div>
      </div>
    </div>
  );
};
