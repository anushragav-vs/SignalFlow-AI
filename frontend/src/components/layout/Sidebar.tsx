import React from 'react';
import {
  Newspaper,
  LayoutDashboard,
  BrainCircuit,
  ShieldAlert,
  BarChart3,
  Settings,
  Scale,
  Radar,
  TrendingUp,
  FlaskConical,
  ChevronLeft,
  ChevronRight,
  X,
} from 'lucide-react';

export type NavTab =
  | 'news'
  | 'intelligence'
  | 'prediction'
  | 'quant-labs'
  | 'overview'
  | 'analysis'
  | 'review'
  | 'performance'
  | 'settings';

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  pendingReviewCount: number;
  unreadAlertCount?: number;
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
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
  mobileOpen = false,
  onCloseMobile,
}) => {
  const groups: NavGroup[] = [
    {
      title: 'Intelligence',
      items: [
        { id: 'news', label: 'News Stream', icon: Newspaper, badge: null },
        {
          id: 'intelligence',
          label: 'Market Intelligence',
          icon: Radar,
          badge: unreadAlertCount > 0 ? unreadAlertCount : null,
          badgeColor: 'bg-rose-500/15 text-rose-300 border border-rose-500/30',
        },
        { id: 'overview', label: 'Overview', icon: LayoutDashboard, badge: null },
        { id: 'analysis', label: 'Gemini Intel', icon: BrainCircuit, badge: null },
      ],
    },
    {
      title: 'Research & Models',
      items: [
        { id: 'prediction', label: 'Price Prediction', icon: TrendingUp, badge: null },
        { id: 'quant-labs', label: 'QUANT LABS', icon: FlaskConical, badge: null },
        {
          id: 'review',
          label: 'Review Queue',
          icon: ShieldAlert,
          badge: pendingReviewCount > 0 ? pendingReviewCount : null,
          badgeColor: 'bg-amber-500/15 text-amber-300 border border-amber-500/30',
        },
      ],
    },
    {
      title: 'System',
      items: [
        { id: 'performance', label: 'Benchmarks', icon: BarChart3, badge: null },
        { id: 'settings', label: 'Configuration', icon: Settings, badge: null },
      ],
    },
  ];

  const handleSelect = (tab: NavTab) => {
    onSelectTab(tab);
    onCloseMobile?.();
  };

  const renderContent = (isMobileDrawer: boolean) => {
    const isCollapsed = isMobileDrawer ? false : collapsed;
    return (
      <div className="flex flex-col justify-between h-full select-none">
        <div className="p-3 space-y-5 overflow-y-auto">
          {/* Collapse / Close Header */}
          <div className="flex items-center justify-between px-1">
            {!isCollapsed && (
              <span className="text-[10px] font-mono uppercase tracking-[0.14em] text-slate-500">
                Workspace
              </span>
            )}
            {isMobileDrawer ? (
              <button
                type="button"
                onClick={onCloseMobile}
                aria-label="Close navigation menu"
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/[0.06] transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            ) : (
              <button
                type="button"
                onClick={onToggleCollapse}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/[0.06] transition-colors ml-auto cursor-pointer"
                title={collapsed ? 'Expand Sidebar' : 'Collapse Sidebar'}
                aria-label={collapsed ? 'Expand Sidebar' : 'Collapse Sidebar'}
              >
                {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
              </button>
            )}
          </div>

          {/* Grouped Navigation */}
          <nav aria-label="Main navigation" className="space-y-5">
            {groups.map((group) => (
              <div key={group.title} className="space-y-1">
                {!isCollapsed && (
                  <div className="px-2.5 pb-1 text-[10px] font-mono uppercase tracking-[0.12em] text-slate-500">
                    {group.title}
                  </div>
                )}
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const isActive = activeTab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => handleSelect(item.id)}
                      aria-current={isActive ? 'page' : undefined}
                      className={`relative w-full flex items-center gap-3 px-2.5 py-2 rounded-lg text-sm transition-all duration-150 cursor-pointer ${
                        isActive
                          ? 'bg-white/[0.06] text-white font-medium border border-white/[0.09]'
                          : 'text-slate-400 hover:text-slate-100 hover:bg-white/[0.03] border border-transparent'
                      }`}
                      title={isCollapsed ? item.label : undefined}
                    >
                      {isActive && (
                        <span className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-full bg-teal-400" />
                      )}
                      <Icon
                        className={`w-4 h-4 shrink-0 ${
                          isActive ? 'text-teal-400' : 'text-slate-500'
                        }`}
                      />
                      {!isCollapsed && (
                        <span className="truncate text-left flex-1 text-[13px]">{item.label}</span>
                      )}
                      {!isCollapsed && item.badge !== null && (
                        <span
                          className={`text-[10px] font-mono sf-num px-1.5 py-0.5 rounded-full font-semibold ${item.badgeColor}`}
                        >
                          {item.badge}
                        </span>
                      )}
                      {isCollapsed && item.badge !== null && (
                        <span className="w-1.5 h-1.5 rounded-full bg-teal-400 absolute top-1.5 right-1.5" />
                      )}
                    </button>
                  );
                })}
              </div>
            ))}
          </nav>
        </div>

        {/* Minimal Compliance Footer */}
        {!isCollapsed && (
          <div className="p-3.5 m-3 rounded-xl bg-white/[0.02] border border-white/[0.07] text-[10px] text-slate-400 leading-relaxed">
            <div className="flex items-center gap-1.5 text-slate-200 font-medium mb-1">
              <Scale className="w-3 h-3 text-teal-400" />
              <span>Research Disclaimer</span>
            </div>
            <p className="text-slate-500">
              Educational purposes only. SignalFlow AI does not execute trades or provide financial advice.
            </p>
          </div>
        )}
      </div>
    );
  };

  return (
    <>
      {/* Desktop Rail */}
      <aside
        className={`hidden lg:flex flex-col bg-[#080a0e] border-r border-white/[0.07] transition-all duration-200 shrink-0 ${
          collapsed ? 'w-[68px]' : 'w-60'
        }`}
      >
        {renderContent(false)}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-sm"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-64 max-w-[82vw] bg-[#080a0e] border-r border-white/[0.1] h-full shadow-2xl">
            {renderContent(true)}
          </aside>
        </div>
      )}
    </>
  );
};
