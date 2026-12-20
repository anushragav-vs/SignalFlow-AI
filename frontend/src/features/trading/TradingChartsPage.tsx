import React, { useEffect, useRef, useState } from 'react';
import {
  CandlestickSeries,
  ColorType,
  createChart,
  HistogramSeries,
  LineSeries,
  type IChartApi,
  type UTCTimestamp,
} from 'lightweight-charts';
import { AlertTriangle, CandlestickChart, Minus, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { api } from '../../lib/api-client';
import { platformApi, type ChartDrawing, type ChartSeriesResponse } from '../../lib/platform-api';
import { FIXED_NON_STOCK_INSTRUMENTS } from '../../lib/universe';
import type { UniverseInstrument } from '../../types';

interface TradingChartsPageProps {
  initialSymbol?: string;
}

const TIMEFRAMES = ['5m', '15m', '1h', '4h', '1D', '1W'];

export const TradingChartsPage: React.FC<TradingChartsPageProps> = ({ initialSymbol = 'EURUSD' }) => {
  const [universe, setUniverse] = useState<UniverseInstrument[]>(FIXED_NON_STOCK_INSTRUMENTS);
  const [symbol, setSymbol] = useState<string>(initialSymbol);
  const [timeframe, setTimeframe] = useState<string>('1h');
  const [chartData, setChartData] = useState<ChartSeriesResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Indicator toggles
  const [showEma, setShowEma] = useState<boolean>(true);
  const [showSma, setShowSma] = useState<boolean>(false);
  const [showBb, setShowBb] = useState<boolean>(false);
  const [showVwap, setShowVwap] = useState<boolean>(false);
  const [showVolume, setShowVolume] = useState<boolean>(true);
  const [showOverlays, setShowOverlays] = useState<boolean>(true);

  // Drawing creation
  const [drawingPrice, setDrawingPrice] = useState<string>('');
  const [drawingLabel, setDrawingLabel] = useState<string>('Key Level');
  const [drawingType, setDrawingType] = useState<ChartDrawing['drawing_type']>('horizontal_line');
  const [drawingColor, setDrawingColor] = useState<string>('#14b8a6');

  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);

  useEffect(() => {
    setSymbol(initialSymbol);
  }, [initialSymbol]);

  useEffect(() => {
    api
      .getUniverse()
      .then((res) => {
        if (res?.supported_instruments?.length) setUniverse(res.supported_instruments);
      })
      .catch(() => {});
  }, []);

  const loadChart = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await platformApi.getChartSeries(symbol, timeframe, 500);
      setChartData(data);
    } catch (err: any) {
      setError(err?.message || 'Failed to load candlestick data');
      setChartData(null);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadChart();
  }, [symbol, timeframe]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !chartData || chartData.bars.length === 0) return;

    if (chartRef.current) {
      chartRef.current.remove();
      chartRef.current = null;
    }

    const chart = createChart(el, {
      width: el.clientWidth,
      height: 460,
      layout: {
        background: { type: ColorType.Solid, color: '#070c17' },
        textColor: '#94a3b8',
      },
      grid: {
        vertLines: { color: 'rgba(148,163,184,0.08)' },
        horzLines: { color: 'rgba(148,163,184,0.08)' },
      },
      crosshair: { mode: 0 },
      rightPriceScale: { borderColor: '#1b2a47' },
      timeScale: { borderColor: '#1b2a47', timeVisible: true, secondsVisible: false },
    });
    chartRef.current = chart;

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#10b981',
      downColor: '#f43f5e',
      borderVisible: false,
      wickUpColor: '#10b981',
      wickDownColor: '#f43f5e',
    });

    candleSeries.setData(
      chartData.bars.map((b) => ({
        time: b.time as UTCTimestamp,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      }))
    );

    if (showVolume && chartData.data_quality.has_reliable_volume) {
      const volSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: 'volume' },
        priceScaleId: '',
      });
      volSeries.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
      volSeries.setData(
        chartData.bars.map((b) => ({
          time: b.time as UTCTimestamp,
          value: b.volume,
          color: b.close >= b.open ? 'rgba(16,185,129,0.28)' : 'rgba(244,63,94,0.28)',
        }))
      );
    }

    const bars = chartData.bars;
    const addOverlayLine = (
      getter: (b: (typeof bars)[0]) => number | null,
      color: string,
      title: string
    ) => {
      const pts = bars
        .map((b) => ({ time: b.time as UTCTimestamp, value: getter(b) }))
        .filter((p): p is { time: UTCTimestamp; value: number } => p.value !== null && Number.isFinite(p.value));
      if (pts.length === 0) return;
      const line = chart.addSeries(LineSeries, { color, lineWidth: 1, title });
      line.setData(pts);
    };

    if (showEma) {
      addOverlayLine((b) => b.ema_fast, '#14b8a6', 'EMA 9');
      addOverlayLine((b) => b.ema_slow, '#f59e0b', 'EMA 21');
    }
    if (showSma) {
      addOverlayLine((b) => b.sma_fast, '#38bdf8', 'SMA 9');
      addOverlayLine((b) => b.sma_slow, '#a78bfa', 'SMA 21');
    }
    if (showBb) {
      addOverlayLine((b) => b.bb_upper, 'rgba(148,163,184,0.55)', 'BB+');
      addOverlayLine((b) => b.bb_lower, 'rgba(148,163,184,0.55)', 'BB-');
    }
    if (showVwap && chartData.data_quality.has_reliable_volume) {
      addOverlayLine((b) => b.vwap, '#eab308', 'VWAP');
    }

    // Persistent drawings as price lines
    for (const d of chartData.drawings) {
      if (d.points?.[0]?.price) {
        candleSeries.createPriceLine({
          price: d.points[0].price,
          color: d.color || '#14b8a6',
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: d.label || d.drawing_type,
        });
      }
    }

    // Paper-trade position overlays
    if (showOverlays) {
      for (const ov of chartData.trade_overlays) {
        candleSeries.createPriceLine({
          price: ov.entry_price,
          color: ov.direction === 'LONG' ? '#10b981' : '#f43f5e',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: `${ov.direction} Entry`,
        });
        if (ov.stop_loss) {
          candleSeries.createPriceLine({
            price: ov.stop_loss,
            color: '#ef4444',
            lineWidth: 1,
            lineStyle: 3,
            axisLabelVisible: true,
            title: 'SL',
          });
        }
        if (ov.take_profit) {
          candleSeries.createPriceLine({
            price: ov.take_profit,
            color: '#06b6d4',
            lineWidth: 1,
            lineStyle: 3,
            axisLabelVisible: true,
            title: 'TP',
          });
        }
      }
    }

    chart.timeScale().fitContent();

    const onResize = () => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      chart.remove();
      chartRef.current = null;
    };
  }, [chartData, showEma, showSma, showBb, showVwap, showVolume, showOverlays]);

  const handleAddDrawing = async () => {
    const px = Number(drawingPrice);
    if (!Number.isFinite(px) || px <= 0 || !chartData?.bars.length) return;
    await platformApi.createDrawing({
      symbol,
      timeframe,
      drawing_type: drawingType,
      label: drawingLabel.trim() || drawingType,
      color: drawingColor,
      points: [{ time: chartData.bars[chartData.bars.length - 1].timestamp, price: px }],
    });
    setDrawingPrice('');
    loadChart();
  };

  const handleDeleteDrawing = async (id: string) => {
    await platformApi.deleteDrawing(id);
    loadChart();
  };

  const lastBar = chartData?.bars[chartData.bars.length - 1];

  return (
    <div className="space-y-4">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 bg-[#0a1120] border border-[#16233b] rounded-xl p-4">
        <div className="flex items-center gap-2.5">
          <CandlestickChart className="w-5 h-5 text-cyan-400" />
          <div>
            <h2 className="text-lg font-bold text-white">Advanced Trading Charts</h2>
            <p className="text-xs text-slate-400">
              TradingView Lightweight Charts • Real stored OHLCV candles • Causal overlays &amp; persistent drawings
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Chart Instrument"
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className="px-3 py-1.5 rounded-lg bg-[#0d1627] border border-[#1b2a47] text-xs font-mono text-white"
          >
            {universe.map((u) => (
              <option key={u.symbol} value={u.symbol}>
                {u.symbol} — {u.display_name} ({u.asset_class})
              </option>
            ))}
          </select>
          <div className="flex items-center gap-0.5 bg-[#0d1627] border border-[#1b2a47] rounded-lg p-0.5">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                type="button"
                onClick={() => setTimeframe(tf)}
                className={`px-2 py-1 rounded text-xs font-mono font-semibold cursor-pointer ${
                  timeframe === tf ? 'bg-cyan-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                {tf}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={loadChart}
            className="px-3 py-1.5 rounded-lg bg-cyan-600/20 border border-cyan-500/40 text-cyan-300 text-xs flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Indicator Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-[#090f1d] border border-[#16233b] rounded-xl px-4 py-2.5 text-xs font-mono">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1.5 text-slate-300 cursor-pointer">
            <input type="checkbox" checked={showEma} onChange={(e) => setShowEma(e.target.checked)} />
            EMA 9/21
          </label>
          <label className="flex items-center gap-1.5 text-slate-300 cursor-pointer">
            <input type="checkbox" checked={showSma} onChange={(e) => setShowSma(e.target.checked)} />
            SMA 9/21
          </label>
          <label className="flex items-center gap-1.5 text-slate-300 cursor-pointer">
            <input type="checkbox" checked={showBb} onChange={(e) => setShowBb(e.target.checked)} />
            Bollinger (20,2)
          </label>
          <label className="flex items-center gap-1.5 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={showVwap}
              onChange={(e) => setShowVwap(e.target.checked)}
              disabled={!chartData?.data_quality.has_reliable_volume}
            />
            VWAP {!chartData?.data_quality.has_reliable_volume && '(no vol)'}
          </label>
          <label className="flex items-center gap-1.5 text-slate-300 cursor-pointer">
            <input type="checkbox" checked={showVolume} onChange={(e) => setShowVolume(e.target.checked)} />
            Volume
          </label>
          <label className="flex items-center gap-1.5 text-slate-300 cursor-pointer">
            <input type="checkbox" checked={showOverlays} onChange={(e) => setShowOverlays(e.target.checked)} />
            Trade Overlays
          </label>
        </div>
        {lastBar && (
          <div className="flex items-center gap-3 text-[11px] text-slate-300">
            <span>C: <strong className="text-white">{lastBar.close}</strong></span>
            <span>RSI: <strong className="text-cyan-300">{lastBar.rsi_14 ?? 'N/A'}</strong></span>
            <span>MACD: <strong className="text-amber-300">{lastBar.macd ?? 'N/A'}</strong></span>
            <span>ATR: <strong className="text-emerald-300">{lastBar.atr_14 ?? 'N/A'}</strong></span>
          </div>
        )}
      </div>

      {chartData?.data_disclosure && (
        <div className="p-2.5 rounded-lg bg-amber-950/30 border border-amber-700/40 text-[11px] text-amber-200 flex items-center gap-2">
          <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
          <span>{chartData.data_disclosure}</span>
        </div>
      )}

      {error && (
        <div className="p-3 rounded-lg bg-rose-950/40 border border-rose-700/50 text-xs text-rose-300">{error}</div>
      )}

      {/* Candlestick Canvas */}
      <div className="bg-[#070c17] border border-[#16233b] rounded-xl p-2 overflow-hidden">
        {chartData && chartData.bars.length === 0 ? (
          <div className="py-20 text-center text-xs text-slate-400 font-mono">
            No cached {timeframe} OHLCV candles available for {symbol}.
          </div>
        ) : (
          <div ref={containerRef} className="w-full" />
        )}
      </div>

      {/* Persistent Drawings & Level Markers */}
      <div className="bg-[#0a1120] border border-[#16233b] rounded-xl p-4 space-y-3">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
          <h3 className="text-xs font-mono uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
            <Minus className="w-3.5 h-3.5 text-teal-400" />
            Persistent Price Drawings ({chartData?.drawings.length || 0})
          </h3>
          <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
            <select
              aria-label="Drawing Type"
              value={drawingType}
              onChange={(e) => setDrawingType(e.target.value as ChartDrawing['drawing_type'])}
              className="px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white"
            >
              <option value="horizontal_line">Horizontal Line</option>
              <option value="support_resistance">Support / Resistance</option>
              <option value="price_marker">Price Marker</option>
              <option value="trendline">Trendline Note</option>
              <option value="vertical_line">Vertical Marker</option>
              <option value="rectangle">Zone Marker</option>
            </select>
            <input
              type="number"
              step="any"
              placeholder={lastBar ? String(lastBar.close) : 'Price'}
              value={drawingPrice}
              onChange={(e) => setDrawingPrice(e.target.value)}
              className="w-28 px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white"
            />
            <input
              type="text"
              placeholder="Label"
              value={drawingLabel}
              onChange={(e) => setDrawingLabel(e.target.value)}
              className="w-32 px-2 py-1 rounded bg-[#0d1627] border border-[#1b2a47] text-white"
            />
            <input
              type="color"
              value={drawingColor}
              onChange={(e) => setDrawingColor(e.target.value)}
              aria-label="Drawing Color"
              className="w-7 h-7 rounded bg-transparent cursor-pointer"
            />
            <button
              type="button"
              onClick={handleAddDrawing}
              className="px-3 py-1 rounded bg-teal-600 hover:bg-teal-500 text-white font-semibold flex items-center gap-1 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" /> Add
            </button>
          </div>
        </div>

        {(chartData?.drawings.length || 0) > 0 && (
          <div className="flex flex-wrap gap-2">
            {chartData!.drawings.map((d) => (
              <div
                key={d.drawing_id}
                className="flex items-center gap-2 px-2.5 py-1 rounded-lg bg-[#0d1627] border border-[#1b2a47] text-[11px] font-mono text-slate-200"
              >
                <span className="w-2 h-2 rounded-full" style={{ backgroundColor: d.color }} />
                <span>{d.label}: <strong>{d.points?.[0]?.price}</strong></span>
                <button
                  type="button"
                  onClick={() => handleDeleteDrawing(d.drawing_id)}
                  aria-label={`Delete drawing ${d.label}`}
                  className="text-slate-500 hover:text-rose-400 cursor-pointer"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
