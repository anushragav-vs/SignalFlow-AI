import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  FlaskConical,
  Gauge,
  ShieldCheck,
  TrendingUp,
  Compass,
  BarChart3,
  RefreshCw,
  AlertCircle,
  PieChart,
} from 'lucide-react';
import { api } from '../../lib/api-client';
import { FIXED_NON_STOCK_INSTRUMENTS } from '../../lib/universe';
import type {
  BacktestListItem,
  BacktestRunDetail,
  BacktestStrategyInfo,
  ConditionalRegimeEventsResponse,
  ConditionalRegimeOverviewResponse,
  EventBenchmarkMethodology,
  EventStudyEventsResponse,
  EventStudyOverviewResponse,
  EventWindow,
  MarketRegimeDistributionResponse,
  MarketRegimeTimelineResponse,
  PortfolioAnalysisReport,
  PortfolioConfigRequest,
  PortfolioRunListItem,
  PredictionTimeframe,
  QuantAblationResponse,
  QuantComparisonsResponse,
  QuantExperimentRecord,
  QuantPerformanceSummaryResponse,
  QuantValidationSummaryResponse,
  RegimeTimeframe,
  SavedPortfolioConfig,
  UniverseInstrument,
} from '../../types';
import { ResearchLabView } from './ResearchLabView';
import { PerformanceLabView } from './PerformanceLabView';
import { ValidationLabView } from './ValidationLabView';
import { EventStudyLabView } from './EventStudyLabView';
import { MarketRegimeLabView } from './MarketRegimeLabView';
import { BacktestingLabView } from './BacktestingLabView';
import { PortfolioLabView } from './PortfolioLabView';

export type QuantLabTab =
  | 'research'
  | 'performance'
  | 'validation'
  | 'event-study'
  | 'market-regime'
  | 'backtesting'
  | 'portfolio';

const QUANT_TIMEFRAMES: PredictionTimeframe[] = ['15m', '1h', '4h', '1D', '1W'];

export const QuantLabsPage: React.FC = () => {
  const [activeLab, setActiveLab] = useState<QuantLabTab>('research');
  const [universeInstruments, setUniverseInstruments] = useState<UniverseInstrument[]>(FIXED_NON_STOCK_INSTRUMENTS);
  const [symbol, setSymbol] = useState<string>('EURUSD');
  const [timeframe, setTimeframe] = useState<PredictionTimeframe>('15m');

  const [comparisons, setComparisons] = useState<QuantComparisonsResponse | null>(null);
  const [ablation, setAblation] = useState<QuantAblationResponse | null>(null);
  const [experimentsHistory, setExperimentsHistory] = useState<QuantExperimentRecord[]>([]);
  const [mlflowAvailable, setMlflowAvailable] = useState<boolean>(false);

  const [perfSummary, setPerfSummary] = useState<QuantPerformanceSummaryResponse | null>(null);
  const [validationSummary, setValidationSummary] = useState<QuantValidationSummaryResponse | null>(null);
  const [costResultOverride, setCostResultOverride] = useState<QuantValidationSummaryResponse['backtest_and_costs'] | null>(null);

  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isRunningResearch, setIsRunningResearch] = useState<boolean>(false);
  const [isRunningPerf, setIsRunningPerf] = useState<boolean>(false);
  const [isSimulatingCost, setIsSimulatingCost] = useState<boolean>(false);

  const [error, setError] = useState<string | null>(null);
  const [researchNotice, setResearchNotice] = useState<string | null>(null);
  const [perfNotice, setPerfNotice] = useState<string | null>(null);

  // Historical Event Study state
  const [esSymbol, setEsSymbol] = useState<string>('ALL');
  const [esSentiment, setEsSentiment] = useState<string>('ALL');
  const [esWindow, setEsWindow] = useState<EventWindow>('1h');
  const [esStartDate, setEsStartDate] = useState<string>('');
  const [esEndDate, setEsEndDate] = useState<string>('');
  const [esMethodology, setEsMethodology] = useState<EventBenchmarkMethodology>('category_benchmark');
  const [esOverview, setEsOverview] = useState<EventStudyOverviewResponse | null>(null);
  const [esEvents, setEsEvents] = useState<EventStudyEventsResponse | null>(null);
  const [isLoadingEs, setIsLoadingEs] = useState<boolean>(false);
  const [isRunningEs, setIsRunningEs] = useState<boolean>(false);
  const [esNotice, setEsNotice] = useState<string | null>(null);

  // Market Regime Analysis state
  const [mrTimelineSymbol, setMrTimelineSymbol] = useState<string>('EURUSD');
  const [mrRegimeTimeframe, setMrRegimeTimeframe] = useState<RegimeTimeframe>('1h');
  const [mrSymbolFilter, setMrSymbolFilter] = useState<string>('ALL');
  const [mrSentimentFilter, setMrSentimentFilter] = useState<string>('ALL');
  const [mrRegimeFilter, setMrRegimeFilter] = useState<string>('ALL');
  const [mrWindow, setMrWindow] = useState<EventWindow>('1h');
  const [mrStartDate, setMrStartDate] = useState<string>('');
  const [mrEndDate, setMrEndDate] = useState<string>('');
  const [mrTimeline, setMrTimeline] = useState<MarketRegimeTimelineResponse | null>(null);
  const [mrDistribution, setMrDistribution] = useState<MarketRegimeDistributionResponse | null>(null);
  const [mrOverview, setMrOverview] = useState<ConditionalRegimeOverviewResponse | null>(null);
  const [mrEvents, setMrEvents] = useState<ConditionalRegimeEventsResponse | null>(null);
  const [isLoadingMr, setIsLoadingMr] = useState<boolean>(false);
  const [isRunningMr, setIsRunningMr] = useState<boolean>(false);
  const [mrNotice, setMrNotice] = useState<string | null>(null);

  // Regime-Aware Strategy Backtesting state
  const [btStrategies, setBtStrategies] = useState<BacktestStrategyInfo[]>([]);
  const [btRunsList, setBtRunsList] = useState<BacktestListItem[]>([]);
  const [btSelectedRunId, setBtSelectedRunId] = useState<string | null>(null);
  const [btActiveRun, setBtActiveRun] = useState<BacktestRunDetail | null>(null);
  const [isLoadingBtList, setIsLoadingBtList] = useState<boolean>(false);
  const [isLoadingBtRun, setIsLoadingBtRun] = useState<boolean>(false);
  const [isRunningBt, setIsRunningBt] = useState<boolean>(false);
  const [btNotice, setBtNotice] = useState<string | null>(null);

  // Portfolio Construction & Risk Analytics state
  const [pfConfigs, setPfConfigs] = useState<SavedPortfolioConfig[]>([]);
  const [pfRunsList, setPfRunsList] = useState<PortfolioRunListItem[]>([]);
  const [pfSelectedRunId, setPfSelectedRunId] = useState<string | null>(null);
  const [pfActiveReport, setPfActiveReport] = useState<PortfolioAnalysisReport | null>(null);
  const [isLoadingPf, setIsLoadingPf] = useState<boolean>(false);
  const [isRunningPf, setIsRunningPf] = useState<boolean>(false);
  const [isSavingPfConfig, setIsSavingPfConfig] = useState<boolean>(false);
  const [pfNotice, setPfNotice] = useState<{ kind: 'info' | 'success' | 'warning' | 'error'; message: string } | null>(null);
  const pfSelectedRunIdRef = useRef<string | null>(null);
  const pfRequestSeqRef = useRef<number>(0);

  const loadLabData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    setCostResultOverride(null);
    try {
      const [cmpRes, ablRes, expRes, perfRes, valRes] = await Promise.all([
        api.getQuantResearchComparisons(symbol, timeframe),
        api.getQuantResearchAblation(symbol, timeframe),
        api.getQuantResearchExperiments(symbol, timeframe),
        api.getQuantPerformanceSummary(),
        api.getQuantValidationSummary(symbol, timeframe),
      ]);
      setComparisons(cmpRes);
      setAblation(ablRes);
      setExperimentsHistory(expRes.experiments || []);
      setMlflowAvailable(Boolean(expRes.mlflow_available));
      setPerfSummary(perfRes);
      setValidationSummary(valRes);
    } catch (err: any) {
      setError(err?.message || 'Failed to load Quant Labs data from backend.');
    } finally {
      setIsLoading(false);
    }
  }, [symbol, timeframe]);

  useEffect(() => {
    let mounted = true;
    api.getUniverse()
      .then((res) => {
        if (mounted && res?.supported_instruments?.length > 0) {
          setUniverseInstruments(res.supported_instruments);
        }
      })
      .catch(() => {
        // Retain fixed non-stock metadata if universe API unavailable
      });
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    loadLabData();
  }, [loadLabData]);

  const loadEventStudyData = useCallback(async () => {
    setIsLoadingEs(true);
    try {
      const filterParams = {
        symbol: esSymbol,
        sentiment: esSentiment,
        window: esWindow,
        start_date: esStartDate || undefined,
        end_date: esEndDate || undefined,
      };
      const [ov, evRes] = await Promise.all([
        api.getEventStudyOverview(filterParams),
        api.getEventStudyEvents({ ...filterParams, limit: 300 }),
      ]);
      setEsOverview(ov);
      setEsEvents(evRes);
    } catch (err: any) {
      setEsNotice(err?.message || 'Failed to load Historical Event Study data.');
    } finally {
      setIsLoadingEs(false);
    }
  }, [esSymbol, esSentiment, esWindow, esStartDate, esEndDate]);

  useEffect(() => {
    if (activeLab === 'event-study') {
      loadEventStudyData();
    }
  }, [activeLab, loadEventStudyData]);

  const loadMarketRegimeData = useCallback(async (recalculate: boolean = false) => {
    setIsLoadingMr(true);
    try {
      const condFilter = {
        symbol: mrSymbolFilter,
        sentiment: mrSentimentFilter,
        window: mrWindow,
        regime: mrRegimeFilter,
        start_date: mrStartDate || undefined,
        end_date: mrEndDate || undefined,
      };
      const [tlRes, distRes, ovRes, evRes] = await Promise.all([
        api.getMarketRegimeTimeline(mrTimelineSymbol, {
          timeframe: mrRegimeTimeframe,
          start_date: mrStartDate || undefined,
          end_date: mrEndDate || undefined,
          recalculate,
        }),
        api.getMarketRegimeDistribution({
          timeframe: mrRegimeTimeframe,
          start_date: mrStartDate || undefined,
          end_date: mrEndDate || undefined,
        }),
        api.getConditionalRegimeOverview(condFilter),
        api.getConditionalRegimeEvents({ ...condFilter, limit: 300 }),
      ]);
      setMrTimeline(tlRes);
      setMrDistribution(distRes);
      setMrOverview(ovRes);
      setMrEvents(evRes);
    } catch (err: any) {
      setMrNotice(err?.message || 'Failed to load Market Regime Analysis data.');
    } finally {
      setIsLoadingMr(false);
    }
  }, [
    mrTimelineSymbol,
    mrRegimeTimeframe,
    mrSymbolFilter,
    mrSentimentFilter,
    mrRegimeFilter,
    mrWindow,
    mrStartDate,
    mrEndDate,
  ]);

  useEffect(() => {
    if (activeLab === 'market-regime') {
      loadMarketRegimeData(false);
    }
  }, [activeLab, loadMarketRegimeData]);

  const handleRunConditionalRegimeAnalysis = async () => {
    setIsRunningMr(true);
    setMrNotice(null);
    try {
      const launchRes = await api.runConditionalRegimeAnalysis({
        symbols: mrSymbolFilter !== 'ALL' ? [mrSymbolFilter] : undefined,
        windows: ['5m', '15m', '1h', '1d', '5d'],
        regime_timeframe: mrRegimeTimeframe,
        start_date: mrStartDate || undefined,
        end_date: mrEndDate || undefined,
        async_mode: true,
      });

      const runId = launchRes?.run_id;
      if (launchRes?.status === 'completed' || !runId) {
        await loadMarketRegimeData(false);
        return;
      }

      setMrNotice(`Conditional regime analysis ${runId} queued in background...`);
      for (let attempt = 0; attempt < 25; attempt++) {
        await new Promise((resolve) => setTimeout(resolve, 600));
        const st = await api.getConditionalRegimeRunStatus(runId);
        if (st.status === 'completed') {
          setMrNotice(`Completed conditional regime analysis ${runId}.`);
          await loadMarketRegimeData(false);
          return;
        }
        if (st.status === 'failed') {
          setMrNotice(st.error_message || `Conditional regime analysis ${runId} failed.`);
          return;
        }
      }
      setMrNotice(`Conditional regime analysis ${runId} still running in background; click Reload shortly.`);
    } catch (err: any) {
      setMrNotice(err?.message || 'Failed to execute Conditional Market Regime Analysis.');
    } finally {
      setIsRunningMr(false);
    }
  };

  const loadBacktestingData = useCallback(async (targetRunId?: string | null) => {
    setIsLoadingBtList(true);
    try {
      const [stratRes, listRes] = await Promise.all([
        api.getBacktestStrategies(),
        api.listBacktests({ limit: 30 }),
      ]);
      setBtStrategies(stratRes.strategies || []);
      const runs = listRes.runs || [];
      setBtRunsList(runs);

      const chosenId = targetRunId || btSelectedRunId || (runs.length > 0 ? runs[0].run_id : null);
      if (chosenId) {
        setBtSelectedRunId(chosenId);
        setIsLoadingBtRun(true);
        try {
          const detail = await api.getBacktestDetail(chosenId);
          setBtActiveRun(detail);
        } finally {
          setIsLoadingBtRun(false);
        }
      } else {
        setBtActiveRun(null);
      }
    } catch (err: any) {
      setBtNotice(err?.message || 'Failed to load Strategy Backtests.');
    } finally {
      setIsLoadingBtList(false);
    }
  }, [btSelectedRunId]);

  useEffect(() => {
    if (activeLab === 'backtesting') {
      loadBacktestingData();
    }
  }, [activeLab, loadBacktestingData]);

  const loadPortfolioData = useCallback(async (targetRunId?: string | null) => {
    const seq = ++pfRequestSeqRef.current;
    setIsLoadingPf(true);
    setPfNotice(null);
    try {
      const [cfgRes, runsRes] = await Promise.all([
        api.getPortfolioConfigs(50),
        api.listPortfolioRuns(30),
      ]);
      if (seq !== pfRequestSeqRef.current) return;

      const configs = cfgRes.configs || [];
      const runs = runsRes.runs || [];
      setPfConfigs(configs);
      setPfRunsList(runs);

      const currentRef = pfSelectedRunIdRef.current;
      const validCurrent = currentRef && runs.some((r) => r.run_id === currentRef) ? currentRef : null;
      const chosenId = targetRunId || validCurrent || (runs.length > 0 ? runs[0].run_id : null);

      if (chosenId) {
        pfSelectedRunIdRef.current = chosenId;
        setPfSelectedRunId(chosenId);
        try {
          const detail = await api.getPortfolioRunDetail(chosenId);
          if (seq !== pfRequestSeqRef.current) return;
          setPfActiveReport(detail);
        } catch (detailErr: any) {
          if (seq !== pfRequestSeqRef.current) return;
          pfSelectedRunIdRef.current = null;
          setPfSelectedRunId(null);
          setPfActiveReport(null);
          setPfNotice({
            kind: 'error',
            message: `Failed to load portfolio run ${chosenId}: ${detailErr?.message || 'Unable to retrieve run details.'}`,
          });
        }
      } else {
        pfSelectedRunIdRef.current = null;
        setPfSelectedRunId(null);
        setPfActiveReport(null);
      }
    } catch (err: any) {
      if (seq !== pfRequestSeqRef.current) return;
      setPfNotice({
        kind: 'error',
        message: `Failed to load Portfolio Analytics workspace: ${err?.message || 'Backend API unavailable.'}`,
      });
    } finally {
      if (seq === pfRequestSeqRef.current) {
        setIsLoadingPf(false);
      }
    }
  }, []);

  useEffect(() => {
    if (activeLab === 'portfolio') {
      loadPortfolioData();
    }
  }, [activeLab, loadPortfolioData]);

  const handleSelectPortfolioRun = async (runId: string) => {
    const seq = ++pfRequestSeqRef.current;
    pfSelectedRunIdRef.current = runId;
    setPfSelectedRunId(runId);
    setIsLoadingPf(true);
    setPfNotice(null);
    try {
      const detail = await api.getPortfolioRunDetail(runId);
      if (seq !== pfRequestSeqRef.current) return;
      setPfActiveReport(detail);
    } catch (err: any) {
      if (seq !== pfRequestSeqRef.current) return;
      setPfNotice({
        kind: 'error',
        message: `Failed to open portfolio run ${runId}: ${err?.message || 'Run not found.'}`,
      });
    } finally {
      if (seq === pfRequestSeqRef.current) {
        setIsLoadingPf(false);
      }
    }
  };

  const handleAnalyzePortfolio = async (payload: PortfolioConfigRequest) => {
    const seq = ++pfRequestSeqRef.current;
    setIsRunningPf(true);
    setPfNotice(null);
    try {
      const report = await api.analyzePortfolio(payload);
      if (seq !== pfRequestSeqRef.current) return;
      setPfActiveReport(report);
      pfSelectedRunIdRef.current = report.run_id;
      setPfSelectedRunId(report.run_id);
      if (report.status === 'completed') {
        setPfNotice({ kind: 'success', message: `Completed portfolio evaluation ${report.run_id}.` });
      } else if (report.status === 'insufficient_data') {
        setPfNotice({
          kind: 'warning',
          message: report.error_message || `Portfolio run ${report.run_id} halted: insufficient historical data.`,
        });
      } else {
        setPfNotice({
          kind: 'error',
          message: report.error_message || `Portfolio run ${report.run_id} failed.`,
        });
      }
      const [cfgRes, runsRes] = await Promise.all([
        api.getPortfolioConfigs(50),
        api.listPortfolioRuns(30),
      ]);
      if (seq !== pfRequestSeqRef.current) return;
      setPfConfigs(cfgRes.configs || []);
      setPfRunsList(runsRes.runs || []);
    } catch (err: any) {
      if (seq !== pfRequestSeqRef.current) return;
      setPfNotice({
        kind: 'error',
        message: `Portfolio analysis failed: ${err?.message || 'Request error.'}`,
      });
    } finally {
      if (seq === pfRequestSeqRef.current) {
        setIsRunningPf(false);
      }
    }
  };

  const handleSavePortfolioConfig = async (payload: PortfolioConfigRequest) => {
    setIsSavingPfConfig(true);
    setPfNotice(null);
    try {
      const saved = await api.savePortfolioConfig(payload);
      setPfNotice({ kind: 'success', message: `Saved portfolio config "${saved.name}".` });
      const cfgRes = await api.getPortfolioConfigs(50);
      setPfConfigs(cfgRes.configs || []);
    } catch (err: any) {
      setPfNotice({
        kind: 'error',
        message: `Failed to save portfolio configuration: ${err?.message || 'Validation error.'}`,
      });
    } finally {
      setIsSavingPfConfig(false);
    }
  };

  const handleDeletePortfolioConfig = async (portfolioId: string) => {
    setPfNotice(null);
    try {
      await api.deletePortfolioConfig(portfolioId);
      setPfConfigs((prev) => prev.filter((c) => c.portfolio_id !== portfolioId));
      setPfNotice({ kind: 'info', message: `Deleted saved portfolio config ${portfolioId}.` });
    } catch (err: any) {
      setPfNotice({
        kind: 'error',
        message: `Failed to delete portfolio config ${portfolioId}: ${err?.message || 'Delete error.'}`,
      });
    }
  };

  const handleSelectBacktestRun = async (runId: string) => {
    setBtSelectedRunId(runId);
    setIsLoadingBtRun(true);
    try {
      const detail = await api.getBacktestDetail(runId);
      setBtActiveRun(detail);
    } catch (err: any) {
      setBtNotice(err?.message || `Failed to load backtest ${runId}.`);
    } finally {
      setIsLoadingBtRun(false);
    }
  };

  const handleRunBacktest = async (payload: any) => {
    setIsRunningBt(true);
    setBtNotice(null);
    try {
      const launchRes = await api.runBacktest(payload);
      const runId = launchRes?.run_id;
      if (launchRes?.status === 'completed' || launchRes?.status === 'insufficient_data' || !runId) {
        await loadBacktestingData(runId);
        return;
      }

      setBtNotice(`Backtest ${runId} queued in background...`);
      for (let attempt = 0; attempt < 30; attempt++) {
        await new Promise((resolve) => setTimeout(resolve, 600));
        const detail = await api.getBacktestDetail(runId);
        if (detail.status === 'completed' || detail.status === 'insufficient_data') {
          setBtNotice(`Completed backtest ${runId} (${detail.overall_metrics?.num_trades ?? 0} trades).`);
          await loadBacktestingData(runId);
          return;
        }
        if (detail.status === 'failed') {
          setBtNotice(detail.error_message || `Backtest ${runId} failed.`);
          return;
        }
      }
      setBtNotice(`Backtest ${runId} still running in background; click Refresh shortly.`);
    } catch (err: any) {
      setBtNotice(err?.message || 'Failed to execute Backtest.');
    } finally {
      setIsRunningBt(false);
    }
  };

  const handleRunEventStudy = async () => {
    setIsRunningEs(true);
    setEsNotice(null);
    try {
      const launchRes = await api.runEventStudy({
        symbols: esSymbol !== 'ALL' ? [esSymbol] : undefined,
        benchmark_methodology: esMethodology,
        deduplicate_events: true,
        include_inferred_tickers: true,
        async_mode: true,
      });

      const runId = launchRes?.run_id;
      if (launchRes?.status === 'completed' || !runId) {
        await loadEventStudyData();
        return;
      }

      setEsNotice(`Event study ${runId} queued in background...`);
      for (let attempt = 0; attempt < 25; attempt++) {
        await new Promise((resolve) => setTimeout(resolve, 600));
        const st = await api.getEventStudyRunStatus(runId);
        if (st.status === 'completed') {
          setEsNotice(`Completed event study run ${runId}.`);
          await loadEventStudyData();
          return;
        }
        if (st.status === 'failed') {
          setEsNotice(st.error_message || `Event study ${runId} failed.`);
          return;
        }
      }
      setEsNotice(`Event study ${runId} still running in background; click Reload shortly.`);
    } catch (err: any) {
      setEsNotice(err?.message || 'Failed to execute Event Study.');
    } finally {
      setIsRunningEs(false);
    }
  };

  const handleRunResearchExperiment = async () => {
    setIsRunningResearch(true);
    setResearchNotice(null);
    try {
      const res = await api.runQuantResearchExperiment({
        symbol,
        timeframe,
        experiment_mode: 'both',
        ablation_model: 'lightgbm',
      });
      if (res?.status === 'throttled') {
        setResearchNotice(res.message || 'Experiment cooldown active; displaying recent persisted results.');
      } else if (res?.status === 'insufficient_data') {
        setResearchNotice(res.message || 'Insufficient historical candles stored for this pair/timeframe.');
      } else {
        if (res.comparison) setComparisons(res.comparison);
        if (res.ablation) setAblation(res.ablation);
        const expRes = await api.getQuantResearchExperiments(symbol, timeframe);
        setExperimentsHistory(expRes.experiments || []);
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to run controlled experiment.');
    } finally {
      setIsRunningResearch(false);
    }
  };

  const handleRunPerfBenchmark = async () => {
    setIsRunningPerf(true);
    setPerfNotice(null);
    try {
      const res = await api.runQuantPerformanceBenchmark(120, 50);
      if (res?.status === 'throttled') {
        setPerfNotice(res.message || 'Benchmark cooldown active; showing latest recorded suite.');
      } else {
        const updated = await api.getQuantPerformanceSummary();
        setPerfSummary(updated);
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to execute performance benchmark.');
    } finally {
      setIsRunningPerf(false);
    }
  };

  const handleSimulateCosts = async (params: {
    spread_pips: number;
    slippage_pips: number;
    commission_bps: number;
    swap_daily_bps: number;
  }) => {
    setIsSimulatingCost(true);
    try {
      const res = await api.getQuantValidationBacktests({
        symbol,
        timeframe,
        ...params,
      });
      setCostResultOverride(res);
    } catch (err: any) {
      setError(err?.message || 'Failed to simulate transaction costs.');
    } finally {
      setIsSimulatingCost(false);
    }
  };

  const labs: Array<{ id: QuantLabTab; label: string; icon: React.ComponentType<any>; badge: string }> = [
    { id: 'research', label: 'Research Lab', icon: FlaskConical, badge: 'Models & Ablation' },
    { id: 'performance', label: 'Performance Lab', icon: Gauge, badge: 'Latency & Profiling' },
    { id: 'validation', label: 'Validation Lab', icon: ShieldCheck, badge: validationSummary?.overall_status || 'Audit' },
    { id: 'event-study', label: 'Historical Event Study', icon: TrendingUp, badge: esOverview?.has_run ? `${esOverview.overall_summary?.independent_events ?? 0} Events` : 'CAR & Signals' },
    { id: 'market-regime', label: 'Market Regime Analysis', icon: Compass, badge: mrTimeline?.current_regime || 'Regimes' },
    { id: 'backtesting', label: 'Backtesting Lab', icon: BarChart3, badge: btRunsList.length > 0 ? `${btRunsList.length} Runs` : 'Strategies' },
    { id: 'portfolio', label: 'Portfolio Analytics', icon: PieChart, badge: pfRunsList.length > 0 ? `${pfRunsList.length} Runs` : 'Risk & Opt' },
  ];

  return (
    <div className="space-y-6 pb-10 sf-fade-up">
      {/* Editorial Hero Header */}
      <div className="sf-hero-mesh rounded-2xl p-5 md:p-6 flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-mono uppercase tracking-[0.14em] bg-teal-500/10 text-teal-300 border border-teal-500/25">
            <span className="w-1.5 h-1.5 rounded-full bg-teal-400" />
            Quant Labs Suite • Reproducible Research & Integrity Verification
          </span>
          <h1 className="font-display text-2xl md:text-3xl font-semibold text-white mt-2 flex items-center gap-2.5">
            <FlaskConical className="w-6 h-6 text-teal-400" />
            <span>Quantitative Research, Performance & Validation Suite</span>
          </h1>
          <p className="text-xs text-slate-400 mt-1 max-w-2xl">
            Controlled experiment comparison, monotonic hardware telemetry, and non-destructive validation audits.
          </p>
        </div>

        {/* Instrument / Timeframe Selectors */}
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Quant Labs Instrument"
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className="px-3 py-1.5 rounded-full bg-white/[0.04] border border-white/[0.12] hover:border-teal-500/40 text-xs font-mono text-white focus:outline-none cursor-pointer transition-colors"
          >
            {universeInstruments.map((inst) => (
              <option key={inst.symbol} value={inst.symbol} className="bg-[#0c1015] text-white">
                {inst.symbol} — {inst.company_name || inst.display_name} ({inst.asset_class})
              </option>
            ))}
          </select>

          <div className="flex items-center gap-0.5 bg-white/[0.03] border border-white/[0.1] rounded-full p-0.5">
            {QUANT_TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                className={`px-2.5 py-1 rounded-full text-xs font-mono sf-num font-medium transition-colors cursor-pointer ${
                  timeframe === tf
                    ? 'bg-teal-500/20 text-teal-200 border border-teal-500/35'
                    : 'text-slate-400 hover:text-white border border-transparent'
                }`}
              >
                {tf}
              </button>
            ))}
          </div>

          <button
            onClick={loadLabData}
            disabled={isLoading}
            className="px-3.5 py-1.5 rounded-full bg-teal-500/15 hover:bg-teal-500/25 border border-teal-500/35 text-teal-200 text-xs font-medium flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Sub-navigation across the 7 Quant Labs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7 gap-2.5">
        {labs.map((lab) => {
          const Icon = lab.icon;
          const isActive = activeLab === lab.id;
          return (
            <button
              key={lab.id}
              onClick={() => setActiveLab(lab.id)}
              className={`relative p-3 rounded-xl border text-left transition-all duration-150 flex items-center justify-between gap-2 cursor-pointer ${
                isActive
                  ? 'bg-white/[0.06] border-teal-500/50 text-white'
                  : 'bg-[#0c1015] border-white/[0.08] hover:border-white/[0.18] hover:bg-white/[0.03] text-slate-300'
              }`}
            >
              {isActive && (
                <span className="absolute left-3 right-3 bottom-0 h-[2px] rounded-full bg-teal-400" />
              )}
              <div className="flex items-center gap-2 min-w-0">
                <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-teal-400' : 'text-slate-500'}`} />
                <span className={`text-xs font-semibold truncate ${isActive ? 'text-white' : 'text-slate-300'}`}>
                  {lab.label}
                </span>
              </div>
              <span className="text-[9px] font-mono sf-num px-1.5 py-0.5 rounded-full bg-white/[0.04] border border-white/[0.08] text-slate-400 shrink-0">
                {lab.badge}
              </span>
            </button>
          );
        })}
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-950/40 border border-rose-700/50 text-xs text-rose-300 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            onClick={loadLabData}
            className="px-2.5 py-1 rounded bg-rose-900/60 hover:bg-rose-900 text-rose-100 font-medium cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      {/* Lab Panels */}
      {activeLab === 'research' && (
        <ResearchLabView
          symbol={symbol}
          timeframe={timeframe}
          comparisons={comparisons}
          ablation={ablation}
          experimentsHistory={experimentsHistory}
          mlflowAvailable={mlflowAvailable}
          isLoading={isLoading}
          isRunning={isRunningResearch}
          actionNotice={researchNotice}
          onRunExperiment={handleRunResearchExperiment}
        />
      )}

      {activeLab === 'performance' && (
        <PerformanceLabView
          summary={perfSummary}
          isLoading={isLoading}
          isRunning={isRunningPerf}
          actionNotice={perfNotice}
          onRunBenchmark={handleRunPerfBenchmark}
        />
      )}

      {activeLab === 'validation' && (
        <ValidationLabView
          summary={validationSummary}
          isLoading={isLoading}
          onSimulateCosts={handleSimulateCosts}
          costResultOverride={costResultOverride}
          isSimulatingCost={isSimulatingCost}
        />
      )}

      {activeLab === 'event-study' && (
        <EventStudyLabView
          universeInstruments={universeInstruments}
          overview={esOverview}
          eventsResponse={esEvents}
          selectedSymbol={esSymbol}
          selectedSentiment={esSentiment}
          selectedWindow={esWindow}
          startDate={esStartDate}
          endDate={esEndDate}
          benchmarkMethodology={esMethodology}
          isLoading={isLoadingEs}
          isRunningStudy={isRunningEs}
          actionNotice={esNotice}
          onChangeSymbol={setEsSymbol}
          onChangeSentiment={setEsSentiment}
          onChangeWindow={setEsWindow}
          onChangeStartDate={setEsStartDate}
          onChangeEndDate={setEsEndDate}
          onChangeBenchmarkMethodology={setEsMethodology}
          onRunStudy={handleRunEventStudy}
          onRefresh={loadEventStudyData}
        />
      )}

      {activeLab === 'market-regime' && (
        <MarketRegimeLabView
          universeInstruments={universeInstruments}
          timelineSymbol={mrTimelineSymbol}
          regimeTimeframe={mrRegimeTimeframe}
          selectedSymbolFilter={mrSymbolFilter}
          selectedSentiment={mrSentimentFilter}
          selectedRegimeFilter={mrRegimeFilter}
          selectedWindow={mrWindow}
          startDate={mrStartDate}
          endDate={mrEndDate}
          timeline={mrTimeline}
          universeDistribution={mrDistribution}
          conditionalOverview={mrOverview}
          conditionalEvents={mrEvents}
          isLoading={isLoadingMr}
          isRunningConditional={isRunningMr}
          actionNotice={mrNotice}
          onChangeTimelineSymbol={setMrTimelineSymbol}
          onChangeRegimeTimeframe={setMrRegimeTimeframe}
          onChangeSelectedSymbolFilter={setMrSymbolFilter}
          onChangeSelectedSentiment={setMrSentimentFilter}
          onChangeSelectedRegimeFilter={setMrRegimeFilter}
          onChangeSelectedWindow={setMrWindow}
          onChangeStartDate={setMrStartDate}
          onChangeEndDate={setMrEndDate}
          onRecalculateTimeline={() => loadMarketRegimeData(true)}
          onRunConditionalAnalysis={handleRunConditionalRegimeAnalysis}
          onRefresh={() => loadMarketRegimeData(false)}
        />
      )}

      {activeLab === 'backtesting' && (
        <BacktestingLabView
          universeInstruments={universeInstruments}
          strategies={btStrategies}
          runsList={btRunsList}
          activeRun={btActiveRun}
          selectedRunId={btSelectedRunId}
          isLoadingList={isLoadingBtList}
          isLoadingRun={isLoadingBtRun}
          isRunningBacktest={isRunningBt}
          actionNotice={btNotice}
          onSelectRun={handleSelectBacktestRun}
          onRefresh={() => loadBacktestingData()}
          onRunBacktest={handleRunBacktest}
        />
      )}

      {activeLab === 'portfolio' && (
        <PortfolioLabView
          universeInstruments={universeInstruments}
          savedConfigs={pfConfigs}
          runsList={pfRunsList}
          activeReport={pfActiveReport}
          selectedRunId={pfSelectedRunId}
          isLoading={isLoadingPf}
          isRunning={isRunningPf}
          isSavingConfig={isSavingPfConfig}
          feedback={pfNotice}
          actionNotice={pfNotice?.message || null}
          onSelectRun={handleSelectPortfolioRun}
          onRefresh={() => loadPortfolioData()}
          onAnalyze={handleAnalyzePortfolio}
          onSaveConfig={handleSavePortfolioConfig}
          onDeleteConfig={handleDeletePortfolioConfig}
        />
      )}
    </div>
  );
};

export default QuantLabsPage;
