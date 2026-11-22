import React from 'react';
import { Clock, Zap, Calendar } from 'lucide-react';
import type { PredictionTimeframe } from '../../types';

interface PredictionTimeframeBarProps {
  selectedTimeframe: PredictionTimeframe;
  onSelectTimeframe: (timeframe: PredictionTimeframe) => void;
  isLoading?: boolean;
}

export const PredictionTimeframeBar: React.FC<PredictionTimeframeBarProps> = ({
  selectedTimeframe,
  onSelectTimeframe,
  isLoading = false,
}) => {
  const intradayTimeframes: { id: PredictionTimeframe; label: string; desc: string }[] = [
    { id: '15m', label: '15M', desc: '15-min settlement horizon' },
    { id: '1h', label: '1H', desc: '1-hour settlement horizon' },
    { id: '4h', label: '4H', desc: '4-hour session horizon' },
  ];

  const swingTimeframes: { id: PredictionTimeframe; label: string; desc: string }[] = [
    { id: '1D', label: '1D', desc: 'Daily settlement horizon' },
    { id: '1W', label: '1W', desc: 'Weekly macro horizon' },
  ];

  return (
    <div className="flex flex-wrap items-center gap-3 bg-[#090f1d] border border-[#16233b] rounded-xl p-2 px-3 shadow-md">
      {/* Intraday Section */}
      <div className="flex items-center gap-1.5">
        <span className="text-[10px] font-mono uppercase tracking-wider text-slate-400 flex items-center gap-1 mr-1">
          <Zap className="w-3 h-3 text-amber-400" />
          Intraday:
        </span>
        <div className="flex items-center gap-1 bg-[#0d1627] p-0.5 rounded-lg border border-[#16233b]">
          {intradayTimeframes.map((tf) => {
            const isSelected = selectedTimeframe === tf.id;
            return (
              <button
                key={tf.id}
                onClick={() => onSelectTimeframe(tf.id)}
                disabled={isLoading}
                title={tf.desc}
                className={`px-3 py-1 rounded-md text-xs font-mono font-semibold transition-all duration-150 cursor-pointer active:scale-95 focus:outline-none focus:ring-1 focus:ring-blue-500/40 ${
                  isSelected
                    ? 'bg-blue-600 text-white shadow-sm'
                    : 'text-slate-400 hover:text-white hover:bg-slate-800/80'
                }`}
              >
                {tf.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="w-[1px] h-5 bg-[#16233b] hidden sm:block" />

      {/* Swing Section */}
      <div className="flex items-center gap-1.5">
        <span className="text-[10px] font-mono uppercase tracking-wider text-slate-400 flex items-center gap-1 mr-1">
          <Calendar className="w-3 h-3 text-cyan-400" />
          Swing:
        </span>
        <div className="flex items-center gap-1 bg-[#0d1627] p-0.5 rounded-lg border border-[#16233b]">
          {swingTimeframes.map((tf) => {
            const isSelected = selectedTimeframe === tf.id;
            return (
              <button
                key={tf.id}
                onClick={() => onSelectTimeframe(tf.id)}
                disabled={isLoading}
                title={tf.desc}
                className={`px-3 py-1 rounded-md text-xs font-mono font-semibold transition-all duration-150 cursor-pointer active:scale-95 focus:outline-none focus:ring-1 focus:ring-blue-500/40 ${
                  isSelected
                    ? 'bg-blue-600 text-white shadow-sm'
                    : 'text-slate-400 hover:text-white hover:bg-slate-800/80'
                }`}
              >
                {tf.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="ml-auto hidden md:flex items-center gap-1.5 text-[11px] font-mono text-slate-400">
        <Clock className="w-3.5 h-3.5 text-blue-400" />
        <span>Timeframe-Specific ML Models Active (No cross-horizon sharing)</span>
      </div>
    </div>
  );
};
