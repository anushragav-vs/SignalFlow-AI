import React from 'react';
import {
  Activity,
  BarChart3,
  BookOpen,
  CandlestickChart,
  ChevronLeft,
  ChevronRight,
  Code2,
  Filter,
  LayoutDashboard,
  Newspaper,
  PieChart,
  Radar,
  Radio,
  Scale,
  Settings,
  ShieldAlert,
  TrendingUp,
  Wallet,
} from 'lucide-react';

export type NavTab =
  | 'overview'
  | 'intelligence'
  | 'news'
  | 'prediction'
  | 'scanner'
  | 'charts'
  | 'signals'
  | 'strategy-builder'
  | 'backtesting'
  | 'paper-trading'
  | 'positions-risk'
  | 'attribution'
  | 'portfolio'
  | 'journal'
  | 'settings'
  // Preserved internal legacy routes (accessible programmatically)
  | 'quant-labs'
  | 'analysis'
  | 'review'
  | 'performance';

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  pendingReviewCount: number;
  unreadAlertCount?: number;
  collapsed: boolean;
  onToggleCollapse: () => void;
}

interface NavGroup {
  title: string;
  items: Array<{
    id: NavTab;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    badge: number | null;
    badgeColor?: string;
  }>;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  onSelectTab,
  pendingReviewCount,
  unreadAlertCount = 0,
  collapsed,
  onToggleCollapse,
}) => {
  const navGroups: NavGroup[] = [
    {
      title: 'Market Overview',
      items: [
        { id: 'overview', label: 'Dashboard', icon: LayoutDashboard, badge: null },
        {
          id: 'intelligence',
          label: 'Market Intelligence',
          icon: Radar,
          badge: unreadAlertCount > 0 ? unreadAlertCount : null,
          badgeColor: 'bg-rose-500/20 text-rose-400 border border-rose-500/30',
        },
        { id: 'news', label: 'News Stream', icon: Newspaper, badge: null },
        { id: 'prediction', label: 'Predictions', icon: TrendingUp, badge: null },
        { id: 'scanner', label: 'Market Scanner', icon: Filter, badge: null },
        { id: 'charts', label: 'Trading Charts', icon: CandlestickChart, badge: null },
      ],
    },
    {
      title: 'Trading',
      items: [
        {
          id: 'signals',
          label: 'Multi-Strategy Signals',
          icon: Radio,
          badge: pendingReviewCount > 0 ? pendingReviewCount : null,
          badgeColor: 'bg-amber-500/20 text-amber-400 border border-amber-500/30',
        },
        { id: 'strategy-builder', label: 'Strategy Builder', icon: Code2, badge: null },
        { id: 'backtesting', label: 'Backtesting Lab', icon: BarChart3, badge: null },
        { id: 'paper-trading', label: 'Paper Trading', icon: Wallet, badge: null },
        { id: 'positions-risk', label: 'Positions & Risk', icon: ShieldAlert, badge: null },
      ],
    },
    {
      title: 'Performance',
      items: [
        { id: 'attribution', label: 'Strategy Attribution', icon: Activity, badge: null },
        { id: 'portfolio', label: 'Portfolio Analytics', icon: PieChart, badge: null },
        { id: 'journal', label: 'Trading Journal', icon: BookOpen, badge: null },
      ],
    },
    {
      title: 'Configuration',
      items: [{ id: 'settings', label: 'Settings', icon: Settings, badge: null }],
    },
  ];

  return (
    <aside
      className={`bg-[#070c18] border-r border-[#16233b] flex flex-col justify-between transition-all duration-300 select-none shrink-0 ${
        collapsed ? 'w-20' : 'w-64'
      }`}
    >
      <div className="p-3 overflow-y-auto space-y-4">
        <div className="flex justify-end mb-1">
          <button
            onClick={onToggleCollapse}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-[#111c34] transition-colors cursor-pointer"
            title={collapsed ? 'Expand Sidebar' : 'Collapse Sidebar'}
          >
            {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
          </button>
        </div>

        <nav className="space-y-4">
          {navGroups.map((group) => (
            <div key={group.title} className="space-y-1">
              {!collapsed && (
                <div className="px-3 text-[10px] font-mono uppercase tracking-wider text-slate-500 font-semibold">
                  {group.title}
                </div>
              )}
              {group.items.map((item) => {
                const Icon = item.icon;
                const isActive = activeTab === item.id;
                return (
                  <button
                    key={item.id}
                    onClick={() => onSelectTab(item.id)}
                    className={`w-full flex items-center gap-3 px-3 py-2 rounded-xl font-medium text-xs transition-all duration-150 cursor-pointer relative ${
                      isActive
                        ? 'bg-gradient-to-r from-brand-teal/20 to-brand-cyan/10 text-white border border-brand-teal/40 shadow-sm shadow-brand-teal/10'
                        : 'text-slate-400 hover:text-slate-200 hover:bg-[#0c1527] border border-transparent'
                    }`}
                    title={collapsed ? item.label : undefined}
                  >
                    <Icon
                      className={`w-4 h-4 shrink-0 ${
                        isActive ? 'text-brand-teal' : 'text-slate-400'
                      }`}
                    />
                    {!collapsed && (
                      <span className="truncate text-left flex-1 font-medium">{item.label}</span>
                    )}
                    {!collapsed && item.badge !== null && (
                      <span
                        className={`text-[10px] font-mono px-1.5 py-0.5 rounded-full font-bold ${item.badgeColor}`}
                      >
                        {item.badge}
                      </span>
                    )}
                    {collapsed && item.badge !== null && (
                      <span className="w-2 h-2 rounded-full bg-amber-400 absolute top-2 right-2" />
                    )}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>
      </div>

      {!collapsed && (
        <div className="p-3.5 m-3 rounded-xl bg-[#091122] border border-[#16233b] text-[11px] text-slate-400 leading-relaxed">
          <div className="flex items-center gap-1.5 text-slate-300 font-semibold mb-1">
            <Scale className="w-3.5 h-3.5 text-brand-teal" />
            <span>Research &amp; Simulation</span>
          </div>
          <p className="text-slate-500 text-[10px]">
            Paper trading and research analytics only. No real-money broker execution.
          </p>
        </div>
      )}
    </aside>
  );
};
