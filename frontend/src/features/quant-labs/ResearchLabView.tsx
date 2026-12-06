import React, { useState, useMemo } from 'react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import {
  FlaskConical,
  Play,
  GitBranch,
  Database,
  Layers,
  Info,
  CheckCircle2,
  AlertTriangle,
  Sparkles,
  Loader2,
  History,
} from 'lucide-react';
import type {
  QuantAblationResponse,
  QuantComparisonsResponse,
  QuantExperimentRecord,
} from '../../types';

interface ResearchLabViewProps {
  symbol: string;
  timeframe: string;
  comparisons: QuantComparisonsResponse | null;
  ablation: QuantAblationResponse | null;
  experimentsHistory: QuantExperimentRecord[];
  mlflowAvailable: boolean;
  isLoading: boolean;
  isRunning: boolean;
  actionNotice: string | null;
  onRunExperiment: () => void;
}

export const ResearchLabView: React.FC<ResearchLabViewProps> = ({
  symbol,
  timeframe,
  comparisons,
  ablation,
  experimentsHistory,
  mlflowAvailable,
  isLoading,
  isRunning,
  actionNotice,
  onRunExperiment,
}) => {
  const [selectedModelName, setSelectedModelName] = useState<string>('LightGBM');

  const compRows = comparisons?.comparisons || [];
  const completedComps = compRows.filter((c) => c.status === 'completed' && c.metrics?.forecast_metrics);

  const activeExplainModel = useMemo(() => {
    const match = compRows.find((c) => c.model_name === selectedModelName);
    return match || compRows.find((c) => c.explainability?.supported) || compRows[0] || null;
  }, [compRows, selectedModelName]);

  const chartData = completedComps.map((c) => ({
    name: c.model_name,
    accuracy: c.metrics?.forecast_metrics.directional_accuracy ?? 0,
    mae_bps: Number(((c.metrics?.forecast_metrics.mae ?? 0) * 10000).toFixed(2)),
    sharpe: c.metrics?.strategy_metrics_gross.sharpe_ratio ?? 0,
  }));

  const ablationRows = ablation?.experiments || [];
  const sampleWindows = compRows.find((c) => c.windows && c.windows.length > 0)?.windows || [];

  if (isLoading && !comparisons && !ablation) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-24 bg-[#090f1d] border border-[#16233b] rounded-xl" />
        <div className="h-64 bg-[#090f1d] border border-[#16233b] rounded-xl" />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Control Banner */}
      <div className="bg-[#090f1d] border border-[#16233b] hover:border-[#213659] transition-colors duration-150 rounded-xl p-4 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-white flex items-center gap-1.5">
              <FlaskConical className="w-4 h-4 text-cyan-400" />
              Controlled Experiment & Ablation Workbench ({symbol} • {timeframe})
            </span>
            <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-emerald-950/60 border border-emerald-700/40 text-emerald-300">
              Isolated from Production Weights
            </span>
            <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-slate-900 border border-slate-700 text-slate-300">
              MLflow Hook: {mlflowAvailable ? 'Active' : 'Local SQLite Tracker'}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-[11px] font-mono text-slate-400">
            <span className="flex items-center gap-1">
              <Database className="w-3 h-3 text-blue-400" />
              Dataset Version: <strong className="text-slate-200">{comparisons?.dataset_version || ablation?.dataset_version || '—'}</strong>
            </span>
            {compRows[0]?.git_commit && (
              <span className="flex items-center gap-1">
                <GitBranch className="w-3 h-3 text-purple-400" />
                Commit: <strong className="text-slate-200">{compRows[0].git_commit}</strong>
              </span>
            )}
          </div>
        </div>

        <button
          onClick={onRunExperiment}
          disabled={isRunning}
          className="px-4 py-2 rounded-lg bg-gradient-to-r from-cyan-600 to-teal-600 hover:brightness-110 text-white text-xs font-semibold flex items-center gap-2 transition-all duration-150 active:scale-95 disabled:opacity-50 cursor-pointer shrink-0"
        >
          {isRunning ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5 fill-white" />}
          <span>{isRunning ? 'Running Experiment...' : 'Run Controlled Experiment'}</span>
        </button>
      </div>

      {actionNotice && (
        <div className="px-4 py-2.5 rounded-lg bg-amber-950/40 border border-amber-500/40 text-xs text-amber-200 flex items-center gap-2">
          <Info className="w-4 h-4 text-amber-400 shrink-0" />
          <span>{actionNotice}</span>
        </div>
      )}

      {/* 1. Model Comparison Table */}
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-slate-800/80">
          <div>
            <h3 className="text-sm font-bold text-white">Model Comparison Engine (Identical Chronological Splits)</h3>
            <p className="text-xs text-slate-400">
              Forecasting metrics strictly separated from gross simulated strategy metrics.
            </p>
          </div>
          {compRows[0]?.train_period && (
            <span className="text-[10px] font-mono text-slate-400 bg-slate-900/80 border border-slate-800 px-2.5 py-1 rounded">
              Holdout/Test: {compRows[0].test_period}
            </span>
          )}
        </div>

        {compRows.length === 0 ? (
          <div className="py-8 text-center text-xs text-slate-400">
            No model comparison data yet for {symbol} ({timeframe}). Ensure historical candles exist and run an experiment.
          </div>
        ) : (
          <div className="overflow-x-auto mt-3">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase text-[10px] tracking-wider">
                  <th className="py-2 px-3">Model</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3 text-right">Dir Acc %</th>
                  <th className="py-2 px-3 text-right">MAE</th>
                  <th className="py-2 px-3 text-right">RMSE</th>
                  <th className="py-2 px-3 text-right">Macro F1</th>
                  <th className="py-2 px-3 text-right">Brier</th>
                  <th className="py-2 px-3 text-right">ECE</th>
                  <th className="py-2 px-3 text-right">PICP 80%</th>
                  <th className="py-2 px-3 text-right border-l border-slate-800">Gross Sharpe</th>
                  <th className="py-2 px-3 text-right">Max DD %</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono text-slate-200">
                {compRows.map((row) => {
                  const fm = row.metrics?.forecast_metrics;
                  const sm = row.metrics?.strategy_metrics_gross;
                  return (
                    <tr
                      key={`${row.model_name}-${row.model_version}`}
                      onClick={() => setSelectedModelName(row.model_name)}
                      className={`hover:bg-slate-800/40 transition-colors duration-150 cursor-pointer ${
                        activeExplainModel?.model_name === row.model_name ? 'bg-cyan-950/20' : ''
                      }`}
                    >
                      <td className="py-2.5 px-3 font-sans">
                        <div className="font-semibold text-white">{row.model_name}</div>
                        <div className="text-[10px] text-slate-400 font-mono">{row.model_version}</div>
                      </td>
                      <td className="py-2.5 px-3 font-sans">
                        {row.status === 'completed' ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-600/40 text-emerald-300 text-[10px]">
                            <CheckCircle2 className="w-3 h-3" /> Evaluated
                          </span>
                        ) : (
                          <span
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-950/60 border border-amber-600/40 text-amber-300 text-[10px]"
                            title={row.reason}
                          >
                            <AlertTriangle className="w-3 h-3" /> Skipped
                          </span>
                        )}
                      </td>
                      {fm && sm ? (
                        <>
                          <td className="py-2.5 px-3 text-right text-cyan-300 font-bold">{fm.directional_accuracy.toFixed(1)}%</td>
                          <td className="py-2.5 px-3 text-right">{fm.mae.toFixed(5)}</td>
                          <td className="py-2.5 px-3 text-right text-slate-400">{fm.rmse.toFixed(5)}</td>
                          <td className="py-2.5 px-3 text-right">{fm.f1_macro.toFixed(3)}</td>
                          <td className="py-2.5 px-3 text-right">{fm.brier_score.toFixed(3)}</td>
                          <td className="py-2.5 px-3 text-right text-slate-400">{(fm.ece ?? 0).toFixed(3)}</td>
                          <td className="py-2.5 px-3 text-right text-emerald-300">{fm.picp.toFixed(1)}%</td>
                          <td className="py-2.5 px-3 text-right border-l border-slate-800 text-indigo-300">{sm.sharpe_ratio.toFixed(2)}</td>
                          <td className="py-2.5 px-3 text-right text-rose-300">{sm.max_drawdown_pct.toFixed(2)}%</td>
                        </>
                      ) : (
                        <td colSpan={9} className="py-2.5 px-3 text-left font-sans text-[11px] text-amber-300/90">
                          {row.reason || 'Skipped due to dataset constraints'}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 2. Chart + Feature Explainability */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
          <h3 className="text-sm font-bold text-white mb-1">Out-of-Sample Directional Accuracy & MAE (bps)</h3>
          <p className="text-xs text-slate-400 mb-4">Walk-forward comparison across evaluated model architectures.</p>
          {chartData.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs text-slate-500">
              No chartable model runs available.
            </div>
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#16233b" />
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#070c18', borderColor: '#1e293b', fontSize: '12px' }}
                  />
                  <Bar dataKey="accuracy" name="Dir Accuracy %" fill="#06b6d4" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="mae_bps" name="MAE (bps)" fill="#818cf8" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="lg:col-span-5 bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between gap-2 mb-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-1.5">
                <Sparkles className="w-4 h-4 text-cyan-400" />
                Feature Explainability
              </h3>
              <span
                data-testid="explainability-model-badge"
                className="text-[10px] font-mono text-cyan-300 bg-cyan-950/60 border border-cyan-800/50 px-2 py-0.5 rounded"
              >
                {activeExplainModel?.model_name || 'Select Model'}
              </span>
            </div>

            {activeExplainModel?.explainability?.method_label && activeExplainModel?.explainability?.supported && (
              <div className="mb-3 flex items-center justify-between text-[10px] font-mono text-slate-400">
                <span>{activeExplainModel.explainability.method_label}</span>
                {activeExplainModel.dataset_version && (
                  <span className="text-slate-500">{activeExplainModel.dataset_version}</span>
                )}
              </div>
            )}

            {activeExplainModel?.status && activeExplainModel.status !== 'completed' ? (
              <div className="py-8 text-xs text-amber-300/90 bg-amber-950/20 border border-amber-800/30 rounded-lg px-3">
                {activeExplainModel.reason || `${activeExplainModel.model_name} was skipped for this dataset.`}
              </div>
            ) : !activeExplainModel?.explainability?.supported ? (
              <div className="py-8 text-xs text-slate-300 bg-slate-900/50 border border-slate-800 rounded-lg px-3">
                <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400 mb-1">
                  {activeExplainModel?.explainability?.status_category === 'unsupported_model'
                    ? 'Non-Parametric Prior (No Learned Features)'
                    : activeExplainModel?.explainability?.status_category === 'calculation_error'
                    ? 'Attribution Calculation Error'
                    : 'Explainability Unavailable'}
                </div>
                <p className="text-slate-400">
                  {activeExplainModel?.explainability?.reason ||
                    'Select a tree or neural model row to inspect feature attributions.'}
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {(() => {
                  const exp = activeExplainModel.explainability!;
                  const topFeatures = (exp.top_features || []).slice(0, 6);
                  const domains = (exp.domain_breakdown || []).slice(0, 5);
                  return (
                    <>
                      {topFeatures.length > 0 && (
                        <div className="space-y-2">
                          {topFeatures.map((item) => {
                            const pct =
                              item.importance_pct !== undefined
                                ? item.importance_pct
                                : Number((item.importance * 100).toFixed(1));
                            return (
                              <div key={item.feature} className="space-y-1">
                                <div className="flex justify-between text-[11px] font-mono gap-2">
                                  <span className="text-slate-200 truncate" title={`${item.feature} (${item.domain})`}>
                                    {item.feature}
                                  </span>
                                  <span className="text-cyan-300 shrink-0">{pct.toFixed(1)}%</span>
                                </div>
                                <div className="h-1.5 w-full bg-slate-800 rounded-full overflow-hidden">
                                  <div
                                    className="h-full bg-gradient-to-r from-cyan-500 to-teal-400"
                                    style={{ width: `${Math.min(100, Math.max(0, Math.round(pct)))}%` }}
                                  />
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {domains.length > 0 && (
                        <div className={topFeatures.length > 0 ? 'pt-2 border-t border-slate-800/80 space-y-1.5' : 'space-y-2'}>
                          {topFeatures.length > 0 && (
                            <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                              Domain Summary
                            </div>
                          )}
                          {domains.map((item) => {
                            const pct =
                              item.importance_pct !== undefined
                                ? item.importance_pct
                                : Number((item.importance * 100).toFixed(1));
                            return (
                              <div key={item.domain} className="flex items-center justify-between text-[11px] font-mono">
                                <span className="text-slate-400">{item.domain}</span>
                                <span className="text-slate-200">{pct.toFixed(1)}%</span>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </>
                  );
                })()}
              </div>
            )}
          </div>

          <p className="text-[10px] text-slate-500 mt-4 pt-2 border-t border-slate-800">
            {activeExplainModel?.explainability?.disclaimer ||
              'Feature attributions describe model reliance within historical splits, not causal proof.'}
          </p>
        </div>
      </div>

      {/* 3. Controlled Feature-Group Ablation Suite (A - E) */}
      <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
        <div className="flex items-center justify-between pb-3 border-b border-slate-800/80">
          <div>
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Layers className="w-4 h-4 text-indigo-400" />
              Controlled Feature-Group Ablation Studies (Groups A–E)
            </h3>
            <p className="text-xs text-slate-400">
              Incremental impact evaluated over identical chronological windows against Technical-Only baseline (Group A).
            </p>
          </div>
          {ablation?.cross_currency_peers && ablation.cross_currency_peers.length > 0 && (
            <span className="text-[10px] font-mono text-indigo-300 bg-indigo-950/60 border border-indigo-700/40 px-2 py-0.5 rounded">
              Cross Peers: {ablation.cross_currency_peers.join(', ')}
            </span>
          )}
        </div>

        <div className="overflow-x-auto mt-3">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 uppercase text-[10px]">
                <th className="py-2 px-3">Feature Group</th>
                <th className="py-2 px-3 text-right">Features</th>
                <th className="py-2 px-3 text-right">Dir Acc %</th>
                <th className="py-2 px-3 text-right">MAE</th>
                <th className="py-2 px-3 text-right">MAE Reduction vs A</th>
                <th className="py-2 px-3 text-right">Acc Delta vs A</th>
                <th className="py-2 px-3">Conclusion</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono text-slate-200">
              {ablationRows.map((exp) => {
                const fm = exp.metrics?.forecast_metrics;
                const d = exp.metrics?.delta_vs_tech_only;
                return (
                  <tr key={exp.group_key || exp.feature_config} className="hover:bg-slate-800/40 transition-colors duration-150">
                    <td className="py-2.5 px-3 font-sans font-medium text-white">
                      {exp.label || exp.feature_config}
                      {exp.cross_currency_available === false && (
                        <span className="ml-2 text-[10px] text-amber-400">(No peer pairs cached)</span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-right text-slate-400">
                      {exp.feature_count || exp.hyperparameters?.feature_count || '—'}
                    </td>
                    <td className="py-2.5 px-3 text-right text-cyan-300 font-bold">
                      {fm ? `${fm.directional_accuracy.toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-2.5 px-3 text-right">{fm ? fm.mae.toFixed(5) : '—'}</td>
                    <td className="py-2.5 px-3 text-right">
                      {d ? (
                        <span className={d.mae_reduction_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                          {d.mae_reduction_pct >= 0 ? '+' : ''}
                          {d.mae_reduction_pct.toFixed(2)}%
                        </span>
                      ) : '—'}
                    </td>
                    <td className="py-2.5 px-3 text-right">
                      {d ? (
                        <span className={d.directional_accuracy_delta_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                          {d.directional_accuracy_delta_pct >= 0 ? '+' : ''}
                          {d.directional_accuracy_delta_pct.toFixed(2)}%
                        </span>
                      ) : '—'}
                    </td>
                    <td className="py-2.5 px-3 font-sans text-[11px]">
                      {exp.feature_config === 'A_tech_only' || exp.group_key === 'A_tech_only' ? (
                        <span className="text-slate-400">Baseline</span>
                      ) : d?.improves_over_group_a ? (
                        <span className="text-emerald-400 font-semibold">Improves over Tech-Only</span>
                      ) : (
                        <span className="text-slate-400">No Measurable Gain</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* 4. Walk-Forward Windows & Persisted Experiment History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
          <h3 className="text-sm font-bold text-white mb-3">Chronological Walk-Forward Windows</h3>
          {sampleWindows.length === 0 ? (
            <div className="text-xs text-slate-500 py-4">No window metadata recorded.</div>
          ) : (
            <div className="space-y-2 text-xs font-mono">
              {sampleWindows.map((w) => (
                <div key={w.window_id} className="p-2.5 rounded-lg bg-[#0d1627] border border-slate-800 flex flex-col gap-1">
                  <div className="flex justify-between text-cyan-300 font-semibold">
                    <span>Fold #{w.window_id} ({w.window_mode})</span>
                    <span>Train={w.n_train} • Eval={w.n_eval} • τ={w.train_tau}</span>
                  </div>
                  <div className="text-[10px] text-slate-400">Train: {w.train_period}</div>
                  <div className="text-[10px] text-slate-400">Eval: {w.eval_period}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-[#090f1d] border border-[#16233b] rounded-xl p-5 shadow-lg">
          <h3 className="text-sm font-bold text-white flex items-center gap-2 mb-3">
            <History className="w-4 h-4 text-blue-400" />
            Persisted Experiment Registry ({experimentsHistory.length})
          </h3>
          <div className="overflow-x-auto max-h-64">
            <table className="w-full text-left text-[11px] border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase">
                  <th className="py-1.5 px-2">ID</th>
                  <th className="py-1.5 px-2">Type</th>
                  <th className="py-1.5 px-2">Model / Group</th>
                  <th className="py-1.5 px-2 text-right">Dir Acc</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono text-slate-300">
                {experimentsHistory.slice(0, 12).map((e) => (
                  <tr key={e.experiment_id || Math.random()} className="hover:bg-slate-800/40 transition-colors duration-150">
                    <td className="py-1.5 px-2 text-slate-400">{(e.experiment_id || '').slice(0, 14)}</td>
                    <td className="py-1.5 px-2 font-sans">{e.experiment_type}</td>
                    <td className="py-1.5 px-2 font-sans">{e.model_name} • {e.feature_config}</td>
                    <td className="py-1.5 px-2 text-right text-cyan-300">
                      {e.metrics?.forecast_metrics ? `${e.metrics.forecast_metrics.directional_accuracy.toFixed(1)}%` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};

export default ResearchLabView;
