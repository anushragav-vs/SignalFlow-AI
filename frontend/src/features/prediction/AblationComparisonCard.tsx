import React from 'react';
import { GitCompare, Sparkles, TrendingUp, TrendingDown, Minus, CheckCircle, AlertTriangle, ShieldCheck } from 'lucide-react';
import type { ForexPredictionResult } from '../../types';

interface AblationComparisonCardProps {
  newsForecast: ForexPredictionResult;
  marketForecast: ForexPredictionResult;
  ablation: {
    return_delta_pct: number;
    confidence_delta: number;
    models_agree: boolean;
    sentiment_bias: string;
  };
}

export const AblationComparisonCard: React.FC<AblationComparisonCardProps> = ({
  newsForecast,
  marketForecast,
  ablation,
}) => {
  const isAgree = ablation.models_agree;
  const isPositiveLift = ablation.return_delta_pct >= 0;

  const getDirectionBadge = (dir: string) => {
    if (dir === 'Bullish') {
      return (
        <span className="px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 flex items-center gap-1">
          <TrendingUp className="w-3 h-3" />
          Bullish
        </span>
      );
    }
    if (dir === 'Bearish') {
      return (
        <span className="px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-rose-500/20 text-rose-400 border border-rose-500/30 flex items-center gap-1">
          <TrendingDown className="w-3 h-3" />
          Bearish
        </span>
      );
    }
    return (
      <span className="px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-amber-500/20 text-amber-400 border border-amber-500/30 flex items-center gap-1">
        <Minus className="w-3 h-3" />
        Sideways
      </span>
    );
  };

  return (
    <div className="bg-[#090f1d] border border-[#16233b] hover:border-[#1f3358] rounded-xl p-5 shadow-xl flex flex-col justify-between transition-colors duration-200">
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-[#16233b]/60">
        <div>
          <span className="text-[10px] font-mono tracking-wider text-slate-400 uppercase flex items-center gap-1.5">
            <GitCompare className="w-3.5 h-3.5 text-purple-400" />
            Model Ablation Analytics
          </span>
          <h3 className="font-mono text-base font-bold text-white mt-0.5">
            News-Aware Alpha vs Market-Only Baseline
          </h3>
        </div>

        <div className={`px-2.5 py-1 rounded-lg border text-[11px] font-mono font-semibold flex items-center gap-1.5 hover:brightness-110 transition-all duration-150 ${
          isAgree
            ? 'bg-emerald-950/40 border-emerald-500/40 text-emerald-300'
            : 'bg-amber-950/40 border-amber-500/40 text-amber-300'
        }`}>
          {isAgree ? <CheckCircle className="w-3.5 h-3.5" /> : <AlertTriangle className="w-3.5 h-3.5" />}
          {isAgree ? 'Models Agree' : 'Sentiment Divergence'}
        </div>
      </div>

      {/* Side-by-Side Dual Column Grid */}
      <div className="grid grid-cols-2 gap-3 my-4">
        {/* Column 1: News-Aware Model */}
        <div className="bg-[#0d1627] border border-blue-500/30 hover:border-blue-400/50 hover:bg-[#101c34] rounded-lg p-3 relative overflow-hidden transition-all duration-150">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[10px] font-mono uppercase tracking-wider text-blue-300 font-bold flex items-center gap-1">
              <Sparkles className="w-3 h-3 text-blue-400" />
              News-Aware Model
            </span>
            <span className="text-[9px] font-mono bg-blue-500/20 text-blue-300 px-1 py-0.2 rounded">
              40 Features
            </span>
          </div>

          <div className="mb-2">{getDirectionBadge(newsForecast.direction)}</div>

          <div className="space-y-1 font-mono text-xs">
            <div className="flex justify-between text-slate-300">
              <span className="text-slate-400">Return:</span>
              <strong className={newsForecast.expected_return >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                {newsForecast.expected_return >= 0 ? '+' : ''}{newsForecast.expected_return_pct.toFixed(3)}%
              </strong>
            </div>
            <div className="flex justify-between text-slate-300">
              <span className="text-slate-400">Confidence:</span>
              <strong className="text-white">{(newsForecast.confidence * 100).toFixed(1)}%</strong>
            </div>
          </div>
        </div>

        {/* Column 2: Market-Only Model */}
        <div className="bg-[#0d1627] border border-slate-700/40 hover:border-slate-600 hover:bg-[#101c34] rounded-lg p-3 transition-all duration-150">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[10px] font-mono uppercase tracking-wider text-slate-400 font-bold">
              Market-Only Baseline
            </span>
            <span className="text-[9px] font-mono bg-slate-800 text-slate-400 px-1 py-0.2 rounded">
              31 Features
            </span>
          </div>

          <div className="mb-2">{getDirectionBadge(marketForecast.direction)}</div>

          <div className="space-y-1 font-mono text-xs">
            <div className="flex justify-between text-slate-300">
              <span className="text-slate-400">Return:</span>
              <strong className={marketForecast.expected_return >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                {marketForecast.expected_return >= 0 ? '+' : ''}{marketForecast.expected_return_pct.toFixed(3)}%
              </strong>
            </div>
            <div className="flex justify-between text-slate-300">
              <span className="text-slate-400">Confidence:</span>
              <strong className="text-slate-300">{(marketForecast.confidence * 100).toFixed(1)}%</strong>
            </div>
          </div>
        </div>
      </div>

      {/* Sentiment Lift Summary Footer */}
      <div className="bg-[#0b1222] border border-[#16233b] rounded-lg p-3 flex items-center justify-between font-mono text-xs">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-purple-400" />
          <span className="text-slate-400">Sentiment Alpha Impact:</span>
          <span className={`font-bold ${isPositiveLift ? 'text-emerald-400' : 'text-rose-400'}`}>
            {isPositiveLift ? '+' : ''}{ablation.return_delta_pct.toFixed(3)}% {ablation.sentiment_bias}
          </span>
        </div>

        <div className="text-[10px] text-slate-500 hidden sm:block">
          Zero Lookahead Guaranteed (T_pub ≤ t_candle)
        </div>
      </div>
    </div>
  );
};
