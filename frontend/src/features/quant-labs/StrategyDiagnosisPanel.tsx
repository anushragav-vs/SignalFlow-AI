import React, { useMemo } from 'react';
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  Compass,
  FlaskConical,
  HelpCircle,
  Layers,
  Lightbulb,
  RefreshCw,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type {
  BacktestRunDetail,
  ExplainabilityConclusionTier,
  SegmentAttributionRow,
  StrategyDiagnosis,
} from '../../types';

interface StrategyDiagnosisPanelProps {
  activeRun: BacktestRunDetail;
  diagnosis: StrategyDiagnosis | null;
  isLoading: boolean;
  error: string | null;
  onRefreshExplain: () => void;
}

const fmtMoney = (v?: number | null, signed = false) => {
  if (v === null || v === undefined || Number.isNaN(v)) return 'N/A';
  const sign = signed ? (v > 0 ? '+' : v < 0 ? '-' : '') : v < 0 ? '-' : '';
  return `${sign}$${Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

const fmtNum = (v?: number | null, digits = 2, suffix = '') => {
  if (v === null || v === undefined || Number.isNaN(v)) return 'N/A';
  return `${v.toFixed(digits)}${suffix}`;
};

const tierBadge = (tier: ExplainabilityConclusionTier) => {
  if (tier === 'statistically_supported') {
    return (
      <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-950/70 border border-emerald-700/70 text-emerald-300 font-mono">
        Holm-Bonferroni Supported
      </span>
    );
  }
  if (tier === 'exploratory_unadjusted_only') {
    return (
      <span className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-950/70 border border-cyan-700/70 text-cyan-300 font-mono">
        Exploratory
      </span>
    );
  }
  if (tier === 'not_significant') {
    return (
      <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 font-mono">
        Not Significant
      </span>
    );
  }
  return (
    <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-950/60 border border-amber-700/60 text-amber-300 font-mono">
      Insufficient (&lt;10)
    </span>
  );
};

export const StrategyDiagnosisPanel: React.FC<StrategyDiagnosisPanelProps> = ({
  activeRun,
  diagnosis,
  isLoading,
  error,
  onRefreshExplain,
}) => {
  const costDecompData = useMemo(() => {
    if (!diagnosis) return [];
    const p = diagnosis.pnl_attribution;
    return [
      { name: 'Gross Wins', value: p.gross_profit_all_trades, fill: '#10b981' },
      { name: 'Gross Losses', value: p.gross_loss_all_trades, fill: '#f43f5e' },
      { name: 'Spread', value: -p.total_spread_cost, fill: '#f59e0b' },
      { name: 'Slippage', value: -p.total_slippage_cost, fill: '#fb923c' },
      { name: 'Comm', value: -p.total_commission_cost, fill: '#eab308' },
      { name: 'Swap', value: -p.total_swap_cost, fill: '#a855f7' },
      { name: 'Net PnL', value: p.reported_net_profit, fill: p.reported_net_profit >= 0 ? '#06b6d4' : '#e11d48' },
    ];
  }, [diagnosis]);

  const segmentToChart = (rows: SegmentAttributionRow[]) =>
    rows
      .filter((r) => r.trade_count > 0)
      .map((r) => ({
        label: r.segment_label,
        net_pnl: r.net_pnl,
        trades: r.trade_count,
        win_rate: r.win_rate_pct ?? 0,
      }));

  if (isLoading && !diagnosis) {
    return (
      <div className="p-8 rounded-xl bg-[#090f1d] border border-[#16233b] text-center text-xs text-slate-400 font-mono">
        Computing causal attribution, MFE/MAE excursions, and statistical diagnostics...
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-4 rounded-xl bg-rose-950/30 border border-rose-700/50 text-xs text-rose-200 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>Failed to load strategy diagnosis: {error}</span>
        </div>
        <button
          onClick={onRefreshExplain}
          className="px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-xs font-mono text-white cursor-pointer"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!diagnosis) {
    return (
      <div className="p-6 rounded-xl bg-[#090f1d] border border-[#16233b] text-center space-y-2">
        <HelpCircle className="w-6 h-6 text-slate-400 mx-auto" />
        <p className="text-xs text-slate-400">
          Attribution diagnostics are not yet generated for this backtest run.
        </p>
        <button
          onClick={onRefreshExplain}
          className="px-3 py-1.5 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-mono font-bold cursor-pointer"
        >
          Compute Attribution
        </button>
      </div>
    );
  }

  const pnl = diagnosis.pnl_attribution;
  const wl = diagnosis.win_loss_comparison;
  const eq = diagnosis.entry_exit_quality;
  const healthColors: Record<string, string> = {
    Profitable: 'bg-emerald-950/70 border-emerald-600/60 text-emerald-300',
    Unprofitable: 'bg-rose-950/70 border-rose-600/60 text-rose-300',
    Breakeven: 'bg-slate-900 border-slate-600 text-slate-200',
    'Insufficient Evidence': 'bg-amber-950/70 border-amber-600/60 text-amber-300',
  };

  return (
    <div className="space-y-4">
      {/* 1. WHY IS THIS STRATEGY WINNING OR LOSING? — STRATEGY HEALTH OVERVIEW */}
      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
          <div className="space-y-1">
            <div className="flex items-center gap-2 flex-wrap">
              <Compass className="w-4 h-4 text-amber-400" />
              <h4 className="text-sm font-bold text-white font-mono">
                Why Is This Strategy Winning or Losing?
              </h4>
              <span className={`text-[10px] font-mono px-2 py-0.5 rounded border ${healthColors[diagnosis.health_status] || ''}`}>
                {diagnosis.health_status}
              </span>
              <span
                className={`text-[10px] font-mono px-2 py-0.5 rounded border flex items-center gap-1 ${
                  pnl.reconciled_exactly
                    ? 'bg-emerald-950/50 border-emerald-700/50 text-emerald-300'
                    : 'bg-amber-950/50 border-amber-700/50 text-amber-300'
                }`}
              >
                <CheckCircle2 className="w-3 h-3" />
                PnL Reconciled ({fmtMoney(pnl.reconciliation_residual, true)})
              </span>
            </div>
            <p className="text-xs text-slate-300">{diagnosis.headline}</p>
          </div>
          <button
            onClick={onRefreshExplain}
            disabled={isLoading}
            className="px-2.5 py-1.5 rounded-lg bg-[#0d1627] border border-[#1d3158] hover:border-amber-400/50 text-xs font-mono text-slate-200 flex items-center gap-1.5 self-start cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            Recompute Attribution
          </button>
        </div>

        {/* 8-card attribution scorecard */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 p-3 rounded-lg bg-[#070c17] border border-[#132038] font-mono">
          <div>
            <div className="text-[10px] text-slate-400">NET PNL</div>
            <div className={`text-sm font-bold ${pnl.reported_net_profit >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
              {fmtMoney(pnl.reported_net_profit, true)}
            </div>
          </div>
          <div>
            <div className="text-[10px] text-slate-400">GROSS PNL</div>
            <div className={`text-sm font-bold ${pnl.gross_total_pnl >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
              {fmtMoney(pnl.gross_total_pnl, true)}
            </div>
          </div>
          <div>
            <div className="text-[10px] text-slate-400">TOTAL COSTS</div>
            <div className="text-sm font-bold text-amber-300">-{fmtMoney(pnl.total_costs)}</div>
          </div>
          <div>
            <div className="text-[10px] text-slate-400">COST DRAG</div>
            <div className="text-sm font-bold text-amber-200">{pnl.cost_drag_pct_of_capital.toFixed(2)}%</div>
          </div>
          <div>
            <div className="text-[10px] text-slate-400">EXPECTANCY</div>
            <div className={`text-sm font-bold ${(wl.expectancy_per_trade ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
              {fmtMoney(wl.expectancy_per_trade, true)}
            </div>
          </div>
          <div>
            <div className="text-[10px] text-slate-400">WIN RATE</div>
            <div className="text-sm font-bold text-white">{fmtNum(wl.win_rate_pct, 1, '%')}</div>
          </div>
          <div>
            <div className="text-[10px] text-slate-400">PROFIT FACTOR</div>
            <div className="text-sm font-bold text-cyan-300">{fmtNum(wl.profit_factor, 2)}</div>
          </div>
          <div>
            <div className="text-[10px] text-slate-400">MAX DD</div>
            <div className="text-sm font-bold text-rose-400">-{activeRun.overall_metrics.max_drawdown_pct.toFixed(2)}%</div>
          </div>
        </div>

        {/* Reconciliation bridge */}
        <div className="grid grid-cols-2 sm:grid-cols-6 gap-2 text-[11px] font-mono bg-[#070c17] p-2.5 rounded-lg border border-slate-800/70">
          <div>
            <span className="text-slate-500 block">Gross Winners</span>
            <span className="text-emerald-400 font-semibold">{fmtMoney(pnl.gross_profit_winning_trades, true)}</span>
          </div>
          <div>
            <span className="text-slate-500 block">Gross Losers</span>
            <span className="text-rose-400 font-semibold">{fmtMoney(pnl.gross_loss_losing_trades, true)}</span>
          </div>
          <div>
            <span className="text-slate-500 block">Spread</span>
            <span className="text-amber-300">-${pnl.total_spread_cost.toFixed(2)}</span>
          </div>
          <div>
            <span className="text-slate-500 block">Slippage</span>
            <span className="text-amber-300">-${pnl.total_slippage_cost.toFixed(2)}</span>
          </div>
          <div>
            <span className="text-slate-500 block">Commissions</span>
            <span className="text-amber-300">-${pnl.total_commission_cost.toFixed(2)}</span>
          </div>
          <div>
            <span className="text-slate-500 block">Swap / Cost-Flipped</span>
            <span className="text-purple-300">
              -${pnl.total_swap_cost.toFixed(2)} ({pnl.gross_positive_net_negative_count} flipped)
            </span>
          </div>
        </div>
      </div>

      {/* 2. MAIN PERFORMANCE DRIVERS & WINNING VS LOSING COMPARISON */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Ranked Performance Drivers */}
        <div className="lg:col-span-6 p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
              Main Performance Drivers (Ranked by USD Impact)
            </h4>
            <span className="text-[10px] font-mono text-slate-400">{diagnosis.main_drivers.length} factors</span>
          </div>
          {diagnosis.main_drivers.length === 0 ? (
            <div className="text-xs text-slate-400 py-4 text-center">No trade drivers available yet.</div>
          ) : (
            <div className="space-y-2">
              {diagnosis.main_drivers.map((drv) => {
                const isPos = drv.impact_direction === 'positive';
                return (
                  <div
                    key={drv.driver_id}
                    className="p-2.5 rounded-lg bg-[#0d1627] border border-slate-800 space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 text-slate-300">
                          #{drv.rank}
                        </span>
                        {isPos ? (
                          <ArrowUpRight className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                        ) : (
                          <ArrowDownRight className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                        )}
                        <span className="text-xs font-semibold text-white truncate">{drv.title}</span>
                      </div>
                      <span
                        className={`text-xs font-mono font-bold shrink-0 ${
                          isPos ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        {fmtMoney(drv.impact_usd, true)}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-400">{drv.description}</div>
                    <div className="flex items-center justify-between pt-0.5">
                      <span className="text-[10px] font-mono text-slate-500">
                        {drv.supporting_trade_count} trades • Share{' '}
                        {drv.impact_share_pct !== null && drv.impact_share_pct !== undefined
                          ? `${drv.impact_share_pct.toFixed(1)}%`
                          : 'N/A'}
                      </span>
                      {tierBadge(drv.evidence_strength)}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Winning vs Losing Trade Comparison */}
        <div className="lg:col-span-6 p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
              Winning vs Losing Trade Comparison
            </h4>
            <span className="text-[10px] font-mono text-slate-400">
              {wl.winning_trades}W / {wl.losing_trades}L / {wl.breakeven_trades}BE
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono">
              <thead>
                <tr className="text-slate-400 border-b border-slate-800">
                  <th className="py-1 text-left">Metric</th>
                  <th className="py-1 text-right text-emerald-400">Winning</th>
                  <th className="py-1 text-right text-rose-400">Losing</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                <tr>
                  <td className="py-1.5 text-slate-300">Average Net PnL</td>
                  <td className="py-1.5 text-right text-emerald-300">{fmtMoney(wl.avg_win_pnl, true)}</td>
                  <td className="py-1.5 text-right text-rose-300">{fmtMoney(wl.avg_loss_pnl, true)}</td>
                </tr>
                <tr>
                  <td className="py-1.5 text-slate-300">Median Net PnL</td>
                  <td className="py-1.5 text-right text-emerald-300">{fmtMoney(wl.median_win_pnl, true)}</td>
                  <td className="py-1.5 text-right text-rose-300">{fmtMoney(wl.median_loss_pnl, true)}</td>
                </tr>
                <tr>
                  <td className="py-1.5 text-slate-300">Largest Trade / Max Streak</td>
                  <td className="py-1.5 text-right text-emerald-300">
                    {fmtMoney(wl.largest_win_pnl, true)} ({wl.max_consecutive_wins}x)
                  </td>
                  <td className="py-1.5 text-right text-rose-300">
                    {fmtMoney(wl.largest_loss_pnl, true)} ({wl.max_consecutive_losses}x)
                  </td>
                </tr>
                <tr>
                  <td className="py-1.5 text-slate-300">Avg Holding Bars</td>
                  <td className="py-1.5 text-right text-slate-200">{fmtNum(wl.winning_avg_holding_bars, 1, 'b')}</td>
                  <td className="py-1.5 text-right text-slate-200">{fmtNum(wl.losing_avg_holding_bars, 1, 'b')}</td>
                </tr>
                <tr>
                  <td className="py-1.5 text-slate-300">Entry ADX / ATR%</td>
                  <td className="py-1.5 text-right text-slate-200">
                    {fmtNum(wl.winning_avg_adx, 1)} /{' '}
                    {wl.winning_avg_atr_norm != null ? `${(wl.winning_avg_atr_norm * 100).toFixed(3)}%` : 'N/A'}
                  </td>
                  <td className="py-1.5 text-right text-slate-200">
                    {fmtNum(wl.losing_avg_adx, 1)} /{' '}
                    {wl.losing_avg_atr_norm != null ? `${(wl.losing_avg_atr_norm * 100).toFixed(3)}%` : 'N/A'}
                  </td>
                </tr>
                <tr>
                  <td className="py-1.5 text-slate-300">Avg MFE% / Avg MAE%</td>
                  <td className="py-1.5 text-right text-emerald-300">
                    +{fmtNum(wl.winning_avg_mfe_pct, 3, '%')} / -{fmtNum(wl.winning_avg_mae_pct, 3, '%')}
                  </td>
                  <td className="py-1.5 text-right text-rose-300">
                    +{fmtNum(wl.losing_avg_mfe_pct, 3, '%')} / -{fmtNum(wl.losing_avg_mae_pct, 3, '%')}
                  </td>
                </tr>
                <tr>
                  <td className="py-1.5 text-slate-300">Avg Execution Cost</td>
                  <td className="py-1.5 text-right text-amber-300">{fmtMoney(wl.winning_avg_cost)}</td>
                  <td className="py-1.5 text-right text-amber-300">{fmtMoney(wl.losing_avg_cost)}</td>
                </tr>
                <tr>
                  <td className="py-1.5 text-slate-300">Dominant Regime &amp; Side</td>
                  <td className="py-1.5 text-right text-cyan-300">
                    {wl.winning_dominant_regime || 'N/A'} • {wl.winning_dominant_direction || 'N/A'}
                  </td>
                  <td className="py-1.5 text-right text-amber-300">
                    {wl.losing_dominant_regime || 'N/A'} • {wl.losing_dominant_direction || 'N/A'}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Entry/Exit Quality observations */}
          {eq.quality_observations.length > 0 && (
            <div className="p-2.5 rounded-lg bg-[#0d1627] border border-cyan-900/40 text-[11px] text-cyan-200 space-y-1">
              {eq.quality_observations.map((obs, idx) => (
                <div key={idx}>• {obs}</div>
              ))}
            </div>
          )}
          {wl.primary_loss_drivers.length > 0 && (
            <div className="p-2.5 rounded-lg bg-rose-950/25 border border-rose-800/40 text-[11px] text-rose-200 space-y-1">
              <div className="font-mono font-bold text-[10px] uppercase text-rose-300">Primary Loss Factors</div>
              {wl.primary_loss_drivers.map((d, i) => (
                <div key={i}>• {d}</div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* 3. PERFORMANCE ATTRIBUTION CHARTS */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Gross vs Costs Bridge */}
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2">
          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
            Gross Profit vs Loss &amp; Cost Decomposition
          </h4>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={costDecompData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="name" tick={{ fill: '#94a3b8', fontSize: 10 }} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 11 }}
                  formatter={(v: any) => fmtMoney(Number(v), true)}
                />
                <ReferenceLine y={0} stroke="#475569" />
                <Bar dataKey="value" name="USD Impact">
                  {costDecompData.map((entry, idx) => (
                    <Cell key={idx} fill={entry.fill} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Cumulative Contribution by Trade */}
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2">
          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
            Cumulative Gross vs Net Contribution by Trade
          </h4>
          {pnl.cumulative_trade_contributions.length > 0 ? (
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={pnl.cumulative_trade_contributions}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="trade_id" tick={{ fill: '#94a3b8', fontSize: 10 }} tickFormatter={(v) => `#${v}`} />
                  <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 11 }}
                    labelFormatter={(l) => `Trade #${l}`}
                    formatter={(v: any) => fmtMoney(Number(v), true)}
                  />
                  <Legend wrapperStyle={{ fontSize: 10 }} />
                  <ReferenceLine y={0} stroke="#475569" />
                  <Area type="monotone" dataKey="cumulative_gross_pnl" name="Cumulative Gross" stroke="#10b981" fill="#10b981" fillOpacity={0.12} />
                  <Area type="monotone" dataKey="cumulative_net_pnl" name="Cumulative Net" stroke="#f59e0b" fill="#f59e0b" fillOpacity={0.2} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-52 flex items-center justify-center text-xs text-slate-400">No completed trades.</div>
          )}
        </div>

        {/* PnL by Regime & Direction */}
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2">
          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
            Net PnL by Market Regime &amp; Direction
          </h4>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={[
                  ...segmentToChart(diagnosis.regime_performance),
                  ...segmentToChart(diagnosis.directional_performance),
                ]}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 9 }} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 11 }}
                  formatter={(v: any) => fmtMoney(Number(v), true)}
                />
                <ReferenceLine y={0} stroke="#475569" />
                <Bar dataKey="net_pnl" name="Net PnL">
                  {[
                    ...segmentToChart(diagnosis.regime_performance),
                    ...segmentToChart(diagnosis.directional_performance),
                  ].map((d, idx) => (
                    <Cell key={idx} fill={d.net_pnl >= 0 ? '#10b981' : '#f43f5e'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* PnL by Exit Reason & Holding Duration Bucket */}
        <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2">
          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300">
            Net PnL by Exit Category &amp; Holding Bucket
          </h4>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={[
                  ...segmentToChart(diagnosis.exit_reason_performance),
                  ...segmentToChart(diagnosis.holding_bucket_performance),
                ]}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 9 }} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#080e1c', borderColor: '#1d3158', fontSize: 11 }}
                  formatter={(v: any) => fmtMoney(Number(v), true)}
                />
                <ReferenceLine y={0} stroke="#475569" />
                <Bar dataKey="net_pnl" name="Net PnL">
                  {[
                    ...segmentToChart(diagnosis.exit_reason_performance),
                    ...segmentToChart(diagnosis.holding_bucket_performance),
                  ].map((d, idx) => (
                    <Cell key={idx} fill={d.net_pnl >= 0 ? '#06b6d4' : '#fb7185'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* 4. WEAKNESS DIAGNOSTICS & POTENTIAL IMPROVEMENT HYPOTHESES */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-6 p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
              <ShieldAlert className="w-4 h-4 text-rose-400" />
              Detected Strategy Weaknesses
            </h4>
            <span className="text-[10px] font-mono text-slate-400">{diagnosis.weaknesses.length} finding(s)</span>
          </div>
          {diagnosis.weaknesses.length === 0 ? (
            <div className="text-xs text-slate-400 py-4 text-center">
              No major structural weaknesses triggered under deterministic diagnostic thresholds.
            </div>
          ) : (
            <div className="space-y-2">
              {diagnosis.weaknesses.map((w) => {
                const sevClass =
                  w.severity === 'high'
                    ? 'bg-rose-950/60 border-rose-700 text-rose-300'
                    : w.severity === 'medium'
                    ? 'bg-amber-950/60 border-amber-700 text-amber-300'
                    : 'bg-slate-900 border-slate-700 text-slate-300';
                return (
                  <div key={w.diagnostic_id} className="p-3 rounded-lg bg-[#0d1627] border border-slate-800 space-y-1.5">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="text-xs font-bold text-white">{w.name}</span>
                      <div className="flex items-center gap-1.5">
                        <span className={`text-[10px] font-mono uppercase px-1.5 py-0.5 rounded border ${sevClass}`}>
                          {w.severity}
                        </span>
                        {tierBadge(w.conclusion_tier)}
                      </div>
                    </div>
                    <div className="text-[11px] font-mono text-amber-200">
                      Measured: {w.measured_result} <span className="text-slate-500">| Baseline: {w.comparison_baseline}</span>
                    </div>
                    <p className="text-[11px] text-slate-300">{w.explanation}</p>
                    <div className="text-[10px] font-mono text-slate-400">
                      Support: {w.supporting_trade_count}/{w.total_trade_count} trades • {w.evidence_quality}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Potential Strategy Improvements */}
        <div className="lg:col-span-6 p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
              <Lightbulb className="w-4 h-4 text-amber-400" />
              Potential Strategy Improvements (Research Hypotheses)
            </h4>
            <span className="text-[10px] font-mono text-slate-400">Non-prescriptive</span>
          </div>
          {diagnosis.improvement_hypotheses.length === 0 ? (
            <div className="text-xs text-slate-400 py-4 text-center">
              No improvement hypotheses generated for this run.
            </div>
          ) : (
            <div className="space-y-2">
              {diagnosis.improvement_hypotheses.map((h) => (
                <div key={h.hypothesis_id} className="p-3 rounded-lg bg-[#0d1627] border border-amber-900/30 space-y-1.5">
                  <div className="text-xs font-semibold text-amber-200">{h.identified_problem}</div>
                  <div className="text-[11px] text-slate-300">
                    <span className="text-slate-400 font-semibold">Proposed Experiment: </span>
                    {h.proposed_experiment}
                  </div>
                  <div className="text-[11px] text-cyan-300">
                    <span className="text-slate-400 font-semibold">Monitor: </span>
                    {h.metric_to_monitor}
                  </div>
                  <div className="text-[11px] text-rose-200/80">
                    <span className="text-slate-400 font-semibold">Trade-off: </span>
                    {h.potential_trade_off}
                  </div>
                  <div className="text-[10px] font-mono text-slate-500 pt-0.5">
                    Sample n={h.sample_size} • {h.research_disclaimer}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* 5. TRADING SESSION / TIME-BASED ATTRIBUTION TABLE */}
      <div className="p-4 rounded-xl bg-[#090f1d] border border-[#16233b] space-y-2.5">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
            <Layers className="w-4 h-4 text-cyan-400" />
            Time-Based Attribution (Market Sessions &amp; Days of Week)
          </h4>
          <span className="text-[10px] font-mono text-slate-400">
            {diagnosis.asset_class === 'US_EQUITY' ? 'US Equity ET Calendar' : '24h FX/Commodity UTC Sessions'}
          </span>
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono">
              <thead>
                <tr className="text-slate-400 border-b border-slate-800">
                  <th className="py-1 text-left">Session</th>
                  <th className="py-1 text-right">Trades</th>
                  <th className="py-1 text-right">Win%</th>
                  <th className="py-1 text-right">Net PnL</th>
                  <th className="py-1 text-left pl-2">Inference</th>
                </tr>
              </thead>
              <tbody>
                {diagnosis.time_session_performance.map((s) => (
                  <tr key={s.segment_key} className="border-b border-slate-800/50">
                    <td className="py-1.5 text-slate-200">{s.segment_label}</td>
                    <td className="py-1.5 text-right text-slate-300">{s.trade_count}</td>
                    <td className="py-1.5 text-right text-slate-300">{fmtNum(s.win_rate_pct, 1, '%')}</td>
                    <td className={`py-1.5 text-right font-bold ${s.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {fmtMoney(s.net_pnl, true)}
                    </td>
                    <td className="py-1.5 pl-2">{tierBadge(s.conclusion_tier)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono">
              <thead>
                <tr className="text-slate-400 border-b border-slate-800">
                  <th className="py-1 text-left">Day</th>
                  <th className="py-1 text-right">Trades</th>
                  <th className="py-1 text-right">Win%</th>
                  <th className="py-1 text-right">Net PnL</th>
                  <th className="py-1 text-right">95% CI</th>
                </tr>
              </thead>
              <tbody>
                {diagnosis.weekday_performance.map((w) => (
                  <tr key={w.segment_key} className="border-b border-slate-800/50">
                    <td className="py-1.5 text-slate-200">{w.segment_label}</td>
                    <td className="py-1.5 text-right text-slate-300">{w.trade_count}</td>
                    <td className="py-1.5 text-right text-slate-300">{fmtNum(w.win_rate_pct, 1, '%')}</td>
                    <td className={`py-1.5 text-right font-bold ${w.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {fmtMoney(w.net_pnl, true)}
                    </td>
                    <td className="py-1.5 text-right text-slate-400">
                      {w.ci_95_lower != null && w.ci_95_upper != null
                        ? `[${w.ci_95_lower.toFixed(1)}, ${w.ci_95_upper.toFixed(1)}]`
                        : 'N/A (<5)'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Statistical Disclosures */}
      <div className="p-3 rounded-xl bg-[#070c17] border border-slate-800 text-[11px] text-slate-400 space-y-1">
        <div className="font-mono uppercase text-[10px] text-slate-300 flex items-center gap-1.5">
          <FlaskConical className="w-3.5 h-3.5 text-cyan-400" />
          Attribution Statistical Integrity &amp; Data Notes
        </div>
        {diagnosis.statistical_notes.map((n, i) => (
          <div key={i}>• {n}</div>
        ))}
      </div>
    </div>
  );
};
