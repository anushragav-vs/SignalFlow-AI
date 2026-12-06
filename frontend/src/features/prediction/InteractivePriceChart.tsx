import React from 'react';
import {
  ResponsiveContainer,
  ComposedChart,
  Area,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ReferenceLine,
  CartesianGrid,
} from 'recharts';
import { LineChart, Sparkles } from 'lucide-react';
import { inferAssetClass } from '../../lib/universe';
import type { ForexCandleData, ForexPredictionResult } from '../../types';

interface InteractivePriceChartProps {
  candles: ForexCandleData[];
  forecast: ForexPredictionResult;
  isLoading?: boolean;
}

export const InteractivePriceChart: React.FC<InteractivePriceChartProps> = ({
  candles,
  forecast,
  isLoading = false,
}) => {
  if (!candles || candles.length === 0) {
    return (
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-6 flex flex-col items-center justify-center min-h-[320px]">
        <LineChart className="w-8 h-8 text-slate-600 mb-2" />
        <span className="text-sm font-mono text-slate-400">Loading price action candles...</span>
      </div>
    );
  }

  const digits = inferAssetClass(forecast.symbol) === 'FOREX' ? 5 : 2;

  // Format candles for recharts
  const chartData = candles.map((c, idx) => {
    const timeLabel = c.timestamp.includes('T')
      ? c.timestamp.split('T')[1].slice(0, 5)
      : c.timestamp.slice(-8, -3);
    return {
      index: idx,
      time: timeLabel,
      fullTime: c.timestamp,
      close: c.close,
      open: c.open,
      high: c.high,
      low: c.low,
      targetPrice: null as number | null,
      lowerBound: null as number | null,
      upperBound: null as number | null,
    };
  });

  // Append projected settlement point
  const lastCandle = candles[candles.length - 1];
  const projectedTime = 'Target';
  chartData.push({
    index: chartData.length,
    time: projectedTime,
    fullTime: 'Forecast Settlement Horizon',
    close: forecast.target_price,
    open: lastCandle.close,
    high: forecast.target_price_upper,
    low: forecast.target_price_lower,
    targetPrice: forecast.target_price,
    lowerBound: forecast.target_price_lower,
    upperBound: forecast.target_price_upper,
  });

  // Calculate Y-axis domain
  const allPrices = candles
    .flatMap((c) => [c.low, c.high])
    .concat([forecast.target_price, forecast.target_price_lower, forecast.target_price_upper]);
  const minPrice = Math.min(...allPrices);
  const maxPrice = Math.max(...allPrices);
  const padding = (maxPrice - minPrice) * 0.1 || 0.001;
  const yDomain = [minPrice - padding, maxPrice + padding];

  return (
    <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-xl">
      <div className="flex items-center justify-between mb-4">
        <div>
          <span className="text-[10px] font-mono tracking-wider text-slate-400 uppercase flex items-center gap-1.5">
            <LineChart className="w-3.5 h-3.5 text-blue-400" />
            Institutional Price Action & Quantitative Trajectory
          </span>
          <h4 className="font-mono text-sm font-bold text-white mt-0.5">
            {forecast.symbol} ({forecast.timeframe}) Price Curve with 80% Quantile Confidence Cone
          </h4>
        </div>

        <div className="flex items-center gap-3 text-[11px] font-mono">
          <div className="flex items-center gap-1.5 text-blue-400">
            <span className="w-3 h-0.5 bg-blue-500 inline-block" />
            Historical Price
          </div>
          <div className="flex items-center gap-1.5 text-amber-400">
            <span className="w-3 h-0.5 border-t border-dashed border-amber-400 inline-block" />
            ML Forecast Target
          </div>
          <div className="flex items-center gap-1.5 text-purple-400">
            <span className="w-2.5 h-2.5 rounded-sm bg-purple-500/20 border border-purple-500/40 inline-block" />
            Quantile Range
          </div>
        </div>
      </div>

      <div className="h-[300px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="priceGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.25} />
                <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.0} />
              </linearGradient>
            </defs>

            <CartesianGrid strokeDasharray="3 3" stroke="#16233b" vertical={false} />

            <XAxis
              dataKey="time"
              stroke="#64748b"
              tick={{ fontSize: 10, fill: '#64748b' }}
              tickLine={false}
              axisLine={{ stroke: '#1e293b' }}
            />

            <YAxis
              domain={yDomain}
              stroke="#64748b"
              tick={{ fontSize: 10, fill: '#64748b' }}
              tickFormatter={(v) => v.toFixed(digits)}
              tickLine={false}
              axisLine={{ stroke: '#1e293b' }}
              orientation="right"
            />

            <Tooltip
              content={({ active, payload }) => {
                if (!active || !payload || !payload.length) return null;
                const d = payload[0].payload;
                const isProjected = d.time === projectedTime;

                return (
                  <div className="bg-[#0b1222] border border-[#1e293b] rounded-lg p-3 shadow-xl font-mono text-xs">
                    <div className="text-[10px] text-slate-400 border-b border-slate-800 pb-1 mb-2">
                      {d.fullTime}
                    </div>
                    {isProjected ? (
                      <div className="space-y-1">
                        <div className="text-amber-300 font-bold flex items-center gap-1">
                          <Sparkles className="w-3 h-3" />
                          Forecast Target: {forecast.target_price.toFixed(digits)}
                        </div>
                        <div className="text-purple-300 text-[11px]">
                          Upper (q90): {forecast.target_price_upper.toFixed(digits)}
                        </div>
                        <div className="text-purple-300 text-[11px]">
                          Lower (q10): {forecast.target_price_lower.toFixed(digits)}
                        </div>
                        <div className="text-slate-400 text-[10px] pt-1 border-t border-slate-800">
                          Expected Return: {forecast.expected_return_pct.toFixed(3)}%
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-0.5">
                        <div className="text-white font-bold">Close: {d.close?.toFixed(digits)}</div>
                        <div className="text-slate-400 text-[11px]">Open: {d.open?.toFixed(digits)}</div>
                        <div className="text-slate-400 text-[11px]">High: {d.high?.toFixed(digits)}</div>
                        <div className="text-slate-400 text-[11px]">Low: {d.low?.toFixed(digits)}</div>
                      </div>
                    )}
                  </div>
                );
              }}
            />

            {/* Target Price Horizontal Reference */}
            <ReferenceLine
              y={forecast.target_price}
              stroke="#f59e0b"
              strokeDasharray="4 4"
              strokeWidth={1.5}
            />

            {/* Price Area Curve */}
            <Area
              type="monotone"
              dataKey="close"
              stroke="#3b82f6"
              strokeWidth={2}
              fill="url(#priceGradient)"
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};
