import React from 'react';
import { AlertTriangle, CheckCircle2, Info, X } from 'lucide-react';
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { TradeExplanation } from '../../types';

interface TradeDetailModalProps {
  trade: TradeExplanation | null;
  isLoading: boolean;
  error: string | null;
  onClose: () => void;
}

const fmtMoney = (v?: number | null, signed = false) => {
  if (v === null || v === undefined || Number.isNaN(v)) return 'N/A';
  const sign = signed ? (v > 0 ? '+' : v < 0 ? '-' : '') : v < 0 ? '-' : '';
  return `${sign}$${Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

const fmtPx = (v?: number | null) => {
  if (v === null || v === undefined || Number.isNaN(v)) return 'N/A';
  return v >= 100 ? v.toFixed(2) : v.toFixed(5);
};

export const TradeDetailModal: React.FC<TradeDetailModalProps> = ({
  trade,
  isLoading,
  error,
  onClose,
}) => {
  if (!trade && !isLoading && !error) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Trade Explanation Detail"
    >
      <div className="w-full max-w-4xl max-h-[90vh] overflow-y-auto rounded-2xl bg-[#090f1d] border border-[#1d3158] shadow-2xl p-5 space-y-4">
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 pb-3">
          <div>
            {isLoading && !trade ? (
              <h3 className="text-sm font-bold text-white font-mono">Loading Trade Attribution...</h3>
            ) : trade ? (
              <div className="space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-xs font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                    Trade #{trade.trade_id} • {trade.symbol} ({trade.timeframe})
                  </span>
                  <span
                    className={`text-xs font-mono font-bold px-2 py-0.5 rounded ${
                      trade.direction === 'LONG'
                        ? 'bg-emerald-950/60 text-emerald-300 border border-emerald-700/60'
                        : 'bg-rose-950/60 text-rose-300 border border-rose-700/60'
                    }`}
                  >
                    {trade.direction}
                  </span>
                  <span
                    className={`text-xs font-mono font-bold px-2 py-0.5 rounded ${
                      trade.outcome === 'WIN'
                        ? 'bg-emerald-950/80 text-emerald-300'
                        : trade.outcome === 'LOSS'
                        ? 'bg-rose-950/80 text-rose-300'
                        : 'bg-slate-800 text-slate-300'
                    }`}
                  >
                    {trade.outcome} ({fmtMoney(trade.attribution.net_pnl, true)})
                  </span>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-cyan-950/50 border border-cyan-800/50 text-cyan-300">
                    Evidence: {trade.explainability_status}
                  </span>
                </div>
                <h3 className="text-sm font-bold text-white">{trade.headline_summary}</h3>
                {trade.dataset_note && (
                  <p className="text-[10px] font-mono text-slate-400">{trade.dataset_note}</p>
                )}
              </div>
            ) : (
              <h3 className="text-sm font-bold text-rose-300 font-mono">Trade Inspection Error</h3>
            )}
          </div>
          <button
            onClick={onClose}
            aria-label="Close trade detail modal"
            className="p-1.5 rounded-lg bg-[#0d1627] border border-slate-700 hover:border-slate-500 text-slate-300 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-rose-950/40 border border-rose-700/50 text-xs text-rose-200 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {trade && (
          <>
            {/* Evidence Tags & Deterministic Diagnosis */}
            <div className="p-3.5 rounded-xl bg-[#0d1627] border border-[#182949] space-y-2">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <span className="text-[11px] font-mono uppercase tracking-wider text-amber-300">
                  Deterministic Trade Diagnosis
                </span>
                <div className="flex flex-wrap gap-1">
                  {trade.evidence_tags.map((tag) => (
                    <span
                      key={tag}
                      className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300"
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              </div>
              <ul className="space-y-1 text-xs text-slate-200 list-disc pl-5">
                {trade.explanation_bullets.map((b, idx) => (
                  <li key={idx}>{b}</li>
                ))}
              </ul>
              {trade.valid_strategy_loss_distinction && (
                <div className="p-2 rounded bg-slate-950/70 border border-slate-800 text-[11px] text-cyan-200 flex items-start gap-2">
                  <Info className="w-3.5 h-3.5 text-cyan-400 shrink-0 mt-0.5" />
                  <span>{trade.valid_strategy_loss_distinction}</span>
                </div>
              )}
            </div>

            {/* Historical Price Path Chart (Real stored OHLCV candles ONLY) */}
            <div className="p-3.5 rounded-xl bg-[#070c17] border border-[#16233b] space-y-2">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <span className="text-[11px] font-mono uppercase tracking-wider text-slate-300">
                  Actual Historical Price Path &amp; Execution Levels ({trade.movement.bars_observed} candle(s))
                </span>
                {trade.movement.intrabar_sequence_ambiguous && (
                  <span className="text-[10px] font-mono text-amber-300">
                    OHLC Intrabar Path Disclosed
                  </span>
                )}
              </div>

              {trade.price_path.length > 0 ? (
                <>
                  <div className="h-52">
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={trade.price_path} margin={{ top: 8, right: 16, left: 4, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis
                          dataKey="timestamp"
                          tick={{ fill: '#64748b', fontSize: 10 }}
                          tickFormatter={(v: string) => (v ? v.slice(11, 16) || v.slice(0, 10) : '')}
                        />
                        <YAxis
                          tick={{ fill: '#94a3b8', fontSize: 10 }}
                          domain={['auto', 'auto']}
                          tickFormatter={(v: number) => fmtPx(v)}
                        />
                        <Tooltip
                          contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 11 }}
                          labelFormatter={(l: any) => String(l).slice(0, 19).replace('T', ' ')}
                        />
                        <Line type="monotone" dataKey="high" name="Bar High" stroke="#334155" strokeDasharray="2 2" dot={false} />
                        <Line type="monotone" dataKey="low" name="Bar Low" stroke="#334155" strokeDasharray="2 2" dot={false} />
                        <Line type="monotone" dataKey="close" name="Close Price" stroke="#f59e0b" strokeWidth={2} dot={{ r: 2 }} />
                        <ReferenceLine
                          y={trade.entry_evidence.entry_price}
                          stroke="#10b981"
                          strokeDasharray="4 2"
                          label={{ value: 'Entry', fill: '#10b981', fontSize: 10 }}
                        />
                        <ReferenceLine
                          y={trade.exit_analysis.exit_price}
                          stroke="#06b6d4"
                          strokeDasharray="4 2"
                          label={{ value: 'Exit', fill: '#06b6d4', fontSize: 10 }}
                        />
                        {trade.entry_evidence.initial_stop_loss != null && (
                          <ReferenceLine
                            y={trade.entry_evidence.initial_stop_loss}
                            stroke="#f43f5e"
                            strokeDasharray="3 3"
                            label={{ value: 'Init SL', fill: '#f43f5e', fontSize: 10 }}
                          />
                        )}
                        {trade.entry_evidence.initial_take_profit != null && (
                          <ReferenceLine
                            y={trade.entry_evidence.initial_take_profit}
                            stroke="#a855f7"
                            strokeDasharray="3 3"
                            label={{ value: 'Init TP', fill: '#a855f7', fontSize: 10 }}
                          />
                        )}
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                  {trade.movement.ambiguity_note && (
                    <p className="text-[10px] font-mono text-amber-300/90">{trade.movement.ambiguity_note}</p>
                  )}
                </>
              ) : (
                <div className="py-6 text-center text-xs text-amber-300 font-mono">
                  {trade.movement.ambiguity_note || 'Stored historical OHLCV bars unavailable for this trade window.'}
                </div>
              )}
            </div>

            {/* 3-column quantitative evidence grid */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-[11px] font-mono">
              {/* PnL Decomposition */}
              <div className="p-3 rounded-xl bg-[#070c17] border border-[#16233b] space-y-1.5">
                <div className="flex items-center justify-between text-slate-300 font-bold uppercase text-[10px]">
                  <span>PnL Decomposition</span>
                  {trade.attribution.reconciled_exactly && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />}
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Gross PnL (Raw Move)</span>
                  <span className={trade.attribution.gross_pnl >= 0 ? 'text-emerald-300' : 'text-rose-300'}>
                    {fmtMoney(trade.attribution.gross_pnl, true)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Spread Cost</span>
                  <span className="text-amber-300">-{fmtMoney(trade.attribution.spread_cost)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Slippage Cost</span>
                  <span className="text-amber-300">-{fmtMoney(trade.attribution.slippage_cost)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Commission</span>
                  <span className="text-amber-300">-{fmtMoney(trade.attribution.commission_cost)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Swap / Financing</span>
                  <span className="text-purple-300">-{fmtMoney(trade.attribution.swap_cost)}</span>
                </div>
                <div className="flex justify-between border-t border-slate-800 pt-1 font-bold">
                  <span className="text-white">Net PnL ({trade.attribution.return_pct.toFixed(2)}%)</span>
                  <span className={trade.attribution.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                    {fmtMoney(trade.attribution.net_pnl, true)}
                  </span>
                </div>
                <div className="text-[10px] text-slate-500">
                  Allocated Capital: {fmtMoney(trade.entry_evidence.allocated_capital)} • recon diff{' '}
                  {fmtMoney(trade.attribution.reconciliation_diff, true)}
                </div>
              </div>

              {/* Causal Entry Evidence */}
              <div className="p-3 rounded-xl bg-[#070c17] border border-[#16233b] space-y-1.5">
                <div className="text-slate-300 font-bold uppercase text-[10px]">
                  Causal Entry Evidence ({trade.entry_evidence.entry_regime})
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Trend / MA Stack</span>
                  <span className="text-cyan-300">
                    {trade.entry_evidence.trend_direction || 'N/A'} / {trade.entry_evidence.ma_alignment || 'N/A'}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">ADX / Efficiency</span>
                  <span className="text-slate-200">
                    {trade.entry_evidence.adx != null ? trade.entry_evidence.adx.toFixed(1) : 'N/A'} /{' '}
                    {trade.entry_evidence.efficiency_ratio != null ? trade.entry_evidence.efficiency_ratio.toFixed(2) : 'N/A'}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">ATR / Vol Percentile</span>
                  <span className="text-slate-200">
                    {trade.entry_evidence.atr_norm != null ? `${(trade.entry_evidence.atr_norm * 100).toFixed(3)}%` : 'N/A'} /{' '}
                    {trade.entry_evidence.volatility_percentile != null
                      ? `${trade.entry_evidence.volatility_percentile.toFixed(0)}th`
                      : 'N/A'}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">RSI-14 / BB Z-Score</span>
                  <span className="text-slate-200">
                    {trade.entry_evidence.rsi_14 != null ? trade.entry_evidence.rsi_14.toFixed(1) : 'N/A'} /{' '}
                    {trade.entry_evidence.bb_zscore != null ? trade.entry_evidence.bb_zscore.toFixed(2) : 'N/A'}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Raw Entry / Fill In</span>
                  <span className="text-slate-200">
                    {fmtPx(trade.entry_evidence.entry_price)} / {fmtPx(trade.entry_evidence.entry_fill_price)}
                  </span>
                </div>
                <div className="text-[10px] text-slate-500">
                  Source: {trade.entry_evidence.evidence_source} • Rule: {trade.entry_evidence.entry_reason}
                </div>
              </div>

              {/* Excursion & Exit Analysis */}
              <div className="p-3 rounded-xl bg-[#070c17] border border-[#16233b] space-y-1.5">
                <div className="text-slate-300 font-bold uppercase text-[10px]">
                  Excursion (MFE/MAE) &amp; Exit Analysis
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">MFE (Peak Gain)</span>
                  <span className="text-emerald-300">
                    {trade.movement.mfe_pct != null ? `+${trade.movement.mfe_pct.toFixed(3)}%` : 'N/A'} (
                    {fmtMoney(trade.movement.mfe_abs, true)})
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">MAE (Max Drawdown)</span>
                  <span className="text-rose-300">
                    {trade.movement.mae_pct != null ? `-${trade.movement.mae_pct.toFixed(3)}%` : 'N/A'} (
                    {fmtMoney(trade.movement.mae_abs ? -trade.movement.mae_abs : null)})
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Bars to MFE / MAE</span>
                  <span className="text-slate-200">
                    {trade.movement.bars_to_mfe ?? 'N/A'}b / {trade.movement.bars_to_mae ?? 'N/A'}b
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">MFE Capture / MAE vs SL</span>
                  <span className="text-cyan-300">
                    {trade.movement.realized_vs_mfe_ratio != null
                      ? `${(trade.movement.realized_vs_mfe_ratio * 100).toFixed(0)}%`
                      : 'N/A'}{' '}
                    /{' '}
                    {trade.movement.adverse_vs_initial_stop_ratio != null
                      ? `${trade.movement.adverse_vs_initial_stop_ratio.toFixed(2)}x`
                      : 'N/A'}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Exit Category</span>
                  <span className="text-amber-300">{trade.exit_analysis.exit_category.replace('_', ' ')}</span>
                </div>
                <div className="text-[10px] text-slate-400 pt-0.5">{trade.exit_analysis.summary_note}</div>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
