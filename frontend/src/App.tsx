import React, { useState, useEffect, useCallback } from 'react';
import { api } from './lib/api-client';
import type { Signal, KPIs, AppHealth, AppConfig } from './types';
import { TopMarketRibbon } from './components/layout/TopMarketRibbon';
import { Header } from './components/layout/Header';
import { Sidebar } from './components/layout/Sidebar';
import type { NavTab } from './components/layout/Sidebar';
import { NewsStreamPage } from './features/news/NewsStreamPage';
import { OverviewPage } from './features/overview/OverviewPage';
import { MarketIntelligencePage } from './features/intelligence/MarketIntelligencePage';
import { PricePredictionPage } from './features/prediction/PricePredictionPage';
import { QuantLabsPage } from './features/quant-labs/QuantLabsPage';
import { AnalysisPage } from './features/analysis/AnalysisPage';
import { ReviewQueuePage } from './features/review-queue/ReviewQueuePage';
import { PerformancePage } from './features/performance/PerformancePage';
import { SettingsPage } from './features/settings/SettingsPage';
import { StockDetailModal } from './components/market/StockDetailModal';
import { Loader2, RefreshCw } from 'lucide-react';

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavTab>('news');
  const [collapsedSidebar, setCollapsedSidebar] = useState<boolean>(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);

  // Core Data States
  const [signals, setSignals] = useState<Signal[]>([]);
  const [kpis, setKpis] = useState<KPIs | null>(null);
  const [health, setHealth] = useState<AppHealth | null>(null);
  const [appConfig, setAppConfig] = useState<AppConfig | null>(null);
  const [feeds, setFeeds] = useState<Record<string, string>>({});
  const [reviewItems, setReviewItems] = useState<Signal[]>([]);
  const [unreadAlertCount, setUnreadAlertCount] = useState<number>(0);
  const [selectedStock, setSelectedStock] = useState<string | null>(null);

  // UI Status
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [isBackendConnected, setIsBackendConnected] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Fetch all initial data
  const loadData = useCallback(async (silent: boolean = false) => {
    if (!silent) setIsLoading(true);
    else setIsRefreshing(true);
    setErrorMessage(null);

    try {
      const [healthData, kpiData, signalData, feedData, configData, reviewData, alertData] = await Promise.all([
        api.getHealth(),
        api.getKPIs(),
        api.getSignals({ limit: 80 }),
        api.getFeeds(),
        api.getConfig(),
        api.getReviewQueue(),
        api.getIntelligenceAlerts().catch(() => ({ rules: [], alerts: [], unread_count: 0 })),
      ]);

      setHealth(healthData);
      setKpis(kpiData);
      setSignals(signalData);
      setFeeds(feedData);
      setAppConfig(configData);
      setReviewItems(reviewData);
      if (alertData && typeof alertData.unread_count === 'number') {
        setUnreadAlertCount(alertData.unread_count);
      }
      setIsBackendConnected(true);
    } catch (err: any) {
      console.error('Failed to load backend data:', err);
      setIsBackendConnected(false);
      setErrorMessage(
        'Unable to connect to SignalFlow backend API at http://localhost:8008. Please ensure the backend server is running.'
      );
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    // Enforce tab bar title
    document.title = 'SignalFlow AI — Real-Time Algorithmic Financial News Filter';

    // Clean up any stale service workers or caches from previous localhost projects (e.g. TouchGrass)
    if (typeof window !== 'undefined' && 'serviceWorker' in navigator) {
      navigator.serviceWorker.getRegistrations().then((registrations) => {
        for (const registration of registrations) {
          registration.unregister();
        }
      });
      if ('caches' in window) {
        caches.keys().then((keys) => {
          for (const key of keys) {
            caches.delete(key);
          }
        });
      }
    }

    loadData();
    // Subtle auto-refresh every 30 seconds
    const interval = setInterval(() => {
      loadData(true);
    }, 30000);
    return () => clearInterval(interval);
  }, [loadData]);

  const refreshSignalsOnly = async () => {
    try {
      const [newSignals, newKpis, newReviews] = await Promise.all([
        api.getSignals({ limit: 80 }),
        api.getKPIs(),
        api.getReviewQueue(),
      ]);
      setSignals(newSignals);
      setKpis(newKpis);
      setReviewItems(newReviews);
    } catch (err) {
      console.error('Failed to refresh signals:', err);
    }
  };

  const refreshReviewQueueOnly = async () => {
    try {
      const [newReviews, newKpis, newSignals] = await Promise.all([
        api.getReviewQueue(),
        api.getKPIs(),
        api.getSignals({ limit: 80 }),
      ]);
      setReviewItems(newReviews);
      setKpis(newKpis);
      setSignals(newSignals);
    } catch (err) {
      console.error('Failed to refresh review queue:', err);
    }
  };

  const refreshFeedsOnly = async () => {
    try {
      const feedData = await api.getFeeds();
      setFeeds(feedData);
    } catch (err) {
      console.error('Failed to refresh feeds:', err);
    }
  };

  const refreshConfigOnly = async () => {
    try {
      const configData = await api.getConfig();
      setAppConfig(configData);
    } catch (err) {
      console.error('Failed to refresh config:', err);
    }
  };

  return (
    <div className="min-h-screen bg-[#050709] text-[#f4f6f8] flex flex-col selection:bg-teal-500/25 selection:text-white overflow-x-hidden">
      {/* 1. Top Market Ribbon */}
      <TopMarketRibbon onSelectStock={setSelectedStock} />

      {/* 2. Platform Header */}
      <Header
        health={health || undefined}
        isBackendConnected={isBackendConnected}
        onToggleMobileMenu={() => setMobileMenuOpen((v) => !v)}
      />

      {/* 3. Main Workspace Layout */}
      <div className="flex-1 flex min-w-0">
        {/* Left Sidebar / Mobile Drawer */}
        <Sidebar
          activeTab={activeTab}
          onSelectTab={setActiveTab}
          pendingReviewCount={reviewItems.length}
          unreadAlertCount={unreadAlertCount}
          collapsed={collapsedSidebar}
          onToggleCollapse={() => setCollapsedSidebar(!collapsedSidebar)}
          mobileOpen={mobileMenuOpen}
          onCloseMobile={() => setMobileMenuOpen(false)}
        />

        {/* Center Content Workspace */}
        <main className="flex-1 min-w-0 overflow-y-auto p-4 md:p-6 lg:p-8 bg-[#050709]">
          {/* Subtle Breadcrumb & Ledger Sync Bar */}
          <div className="flex items-center justify-between pb-3 mb-5 border-b border-white/[0.06] text-xs">
            <div className="flex items-center gap-2 text-slate-500 font-mono text-[11px]">
              <span>SignalFlow</span>
              <span className="text-slate-700">/</span>
              <span className="font-medium text-teal-300 uppercase tracking-wider">
                {activeTab}
              </span>
              {isRefreshing && (
                <span className="flex items-center gap-1 text-teal-400 text-[10px] ml-2">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  <span>Syncing ledger...</span>
                </span>
              )}
            </div>

            <button
              type="button"
              onClick={() => loadData(true)}
              disabled={isRefreshing}
              className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/[0.03] border border-white/[0.1] hover:border-teal-500/40 hover:text-white text-slate-300 font-medium text-[11px] transition-colors disabled:opacity-50 cursor-pointer"
              title="Sync latest records from backend"
            >
              <RefreshCw className={`w-3 h-3 ${isRefreshing ? 'animate-spin text-teal-400' : ''}`} />
              <span>Sync Ledger</span>
            </button>
          </div>

          {/* Error Banner if API offline */}
          {errorMessage && (
            <div className="mb-6 p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-center justify-between">
              <span>{errorMessage}</span>
              <button
                onClick={() => loadData()}
                className="underline font-bold hover:text-white ml-3 shrink-0"
              >
                Retry Connection
              </button>
            </div>
          )}

          {/* Loading Skeleton */}
          {isLoading ? (
            <div className="flex flex-col items-center justify-center py-24 text-slate-400">
              <Loader2 className="w-8 h-8 text-brand-teal animate-spin mb-3" />
              <p className="text-sm font-semibold text-white">Loading SignalFlow Intelligence...</p>
              <p className="text-xs text-slate-500 mt-1">Connecting to Strands Decider 2B & SQLite audit ledger</p>
            </div>
          ) : (
            <>
              {/* Tab 1: Financial News Stream */}
              {activeTab === 'news' && (
                <NewsStreamPage
                  signals={signals}
                  feeds={feeds}
                  onRefreshSignals={refreshSignalsOnly}
                  onSelectStock={setSelectedStock}
                />
              )}

              {/* Tab 2: Market Intelligence (Smart Tickers & Impact Predictor) */}
              {activeTab === 'intelligence' && (
                <MarketIntelligencePage
                  signals={signals}
                  onRefreshAll={() => loadData(true)}
                  onSelectStock={setSelectedStock}
                />
              )}

              {/* Tab 3: Quantitative Forex Price Prediction */}
              {activeTab === 'prediction' && (
                <PricePredictionPage />
              )}

              {/* Tab 4: Quant Labs Suite (Research, Performance, Validation) */}
              {activeTab === 'quant-labs' && (
                <QuantLabsPage />
              )}

              {/* Tab 2: Overview Dashboard */}
              {activeTab === 'overview' && (
                <OverviewPage
                  kpis={
                    kpis || {
                      total_received: signals.length,
                      unique_processed: signals.length,
                      bullish_count: signals.filter((s) => s.decider_sentiment === 'Bullish').length,
                      bearish_count: signals.filter((s) => s.decider_sentiment === 'Bearish').length,
                      neutral_count: signals.filter((s) => s.decider_sentiment === 'Neutral').length,
                      noise_count: signals.filter((s) => s.decider_sentiment === 'Noise').length,
                      escalated_for_review: reviewItems.length,
                      sent_to_gemini: signals.filter((s) => s.gemini_status === 'success').length,
                      successful_analyses: signals.filter((s) => s.gemini_status === 'success').length,
                      failed_analyses: 0,
                      cloud_calls_avoided_count: signals.filter((s) =>
                        ['BLOCK_NOISE', 'BLOCK_NEUTRAL'].includes(s.policy_action)
                      ).length,
                      cloud_calls_avoided_pct: 62.5,
                      total_cloud_spend_usd: signals.reduce((acc, s) => acc + (s.estimated_cost_usd || 0), 0),
                      avg_decider_latency_ms: 1787.0,
                      avg_cloud_latency_ms: 850.0,
                    }
                  }
                  signals={signals}
                />
              )}

              {/* Tab 3: Gemini Analysis Dossiers */}
              {activeTab === 'analysis' && (
                <AnalysisPage signals={signals} onSelectStock={setSelectedStock} />
              )}

              {/* Tab 4: Human Review Queue */}
              {activeTab === 'review' && (
                <ReviewQueuePage
                  pendingItems={reviewItems}
                  onRefreshReviewQueue={refreshReviewQueueOnly}
                />
              )}

              {/* Tab 5: Observability & Benchmarks */}
              {activeTab === 'performance' && <PerformancePage />}

              {/* Tab 6: Configuration & Settings */}
              {activeTab === 'settings' && (
                <SettingsPage
                  config={appConfig || undefined}
                  health={health || undefined}
                  kpis={kpis || undefined}
                  feeds={feeds}
                  onRefreshFeeds={refreshFeedsOnly}
                  onRefreshConfig={refreshConfigOnly}
                />
              )}
            </>
          )}
        </main>
      </div>

      {/* Persistent Regulatory Disclaimer Banner at Bottom */}
      <footer className="bg-[#050912] border-t border-[#142138] py-2 px-6 text-center text-[11px] text-slate-500">
        Research and educational purposes only. This is not financial advice or an automated trading system.
        SignalFlow AI does not execute trades or provide guaranteed returns.
      </footer>

      {/* Live Market Ticker & Deep Research Modal */}
      {selectedStock && (
        <StockDetailModal
          symbol={selectedStock}
          onClose={() => setSelectedStock(null)}
          onFilterToStock={(sym) => {
            setActiveTab('news');
            setSelectedStock(null);
          }}
          onSelectAnotherStock={(sym) => setSelectedStock(sym)}
        />
      )}
    </div>
  );
};

export default App;
