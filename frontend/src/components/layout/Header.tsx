import React from 'react';
import type { AppHealth } from '../../types';
import { ShieldCheck, Database, Radio, CheckCircle2, AlertCircle, Menu } from 'lucide-react';

interface HeaderProps {
  health?: AppHealth;
  isBackendConnected: boolean;
  onToggleMobileMenu?: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  health,
  isBackendConnected,
  onToggleMobileMenu,
}) => {
  const geminiConfigured = health?.system_two.configured ?? false;

  return (
    <header className="w-full bg-[#080a0e]/95 backdrop-blur-md border-b border-white/[0.07] px-4 md:px-6 py-3 flex flex-wrap items-center justify-between gap-3 sticky top-0 z-30">
      {/* Brand & Mobile Nav Trigger */}
      <div className="flex items-center gap-3">
        {onToggleMobileMenu && (
          <button
            type="button"
            onClick={onToggleMobileMenu}
            aria-label="Toggle navigation menu"
            className="lg:hidden p-2 rounded-lg text-slate-400 hover:text-white hover:bg-white/[0.06] border border-white/[0.08] transition-colors cursor-pointer"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}

        <div className="w-8 h-8 rounded-lg bg-[#0d1419] border border-teal-500/40 flex items-center justify-center shrink-0">
          <span className="w-2.5 h-2.5 rounded-sm bg-teal-400 rotate-45 shadow-[0_0_12px_rgba(45,212,191,0.6)]" />
        </div>

        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h1 className="font-display text-base md:text-lg font-semibold tracking-tight text-white">
              SignalFlow AI
            </h1>
            <span className="text-[10px] font-mono uppercase tracking-wider bg-teal-500/10 text-teal-300 border border-teal-500/25 px-2 py-0.5 rounded-full font-medium">
              v2.0
            </span>
          </div>
          <p className="text-[11px] text-slate-400 hidden sm:block truncate">
            Quantitative Market Intelligence &amp; Policy Gatekeeper
          </p>
        </div>
      </div>

      {/* Minimal System Telemetry Strip */}
      <div className="flex items-center gap-2 flex-wrap">
        <div className="hidden md:flex items-center gap-1.5 bg-white/[0.025] border border-white/[0.08] rounded-full px-2.5 py-1 text-[11px]">
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              geminiConfigured ? 'bg-emerald-400' : 'bg-amber-400'
            }`}
          />
          <span className="text-slate-300 font-medium">Gemini</span>
          <span className="text-slate-500 font-mono text-[10px]">
            {health?.system_two.model || '3.5'}
          </span>
        </div>

        <div className="hidden xl:flex items-center gap-1.5 bg-white/[0.025] border border-white/[0.08] rounded-full px-2.5 py-1 text-[11px]">
          <ShieldCheck className="w-3 h-3 text-teal-400" />
          <span className="text-slate-300 font-medium">Strands Decider 2B</span>
          <span className="text-slate-500 font-mono text-[10px]">CPU</span>
        </div>

        <div className="hidden xl:flex items-center gap-1.5 bg-white/[0.025] border border-white/[0.08] rounded-full px-2.5 py-1 text-[11px]">
          <Database className="w-3 h-3 text-slate-400" />
          <span className="text-slate-300 font-medium">SQLite</span>
        </div>

        <div className="hidden sm:flex items-center gap-1.5 bg-white/[0.025] border border-white/[0.08] rounded-full px-2.5 py-1 text-[11px]">
          <Radio className="w-3 h-3 text-cyan-400" />
          <span className="text-slate-300 font-medium">RSS</span>
        </div>

        <div
          className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-mono font-medium ${
            isBackendConnected
              ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
              : 'bg-rose-500/10 border-rose-500/25 text-rose-300'
          }`}
          title={isBackendConnected ? 'Backend API Connected (:8008)' : 'Backend API Disconnected'}
        >
          {isBackendConnected ? (
            <>
              <CheckCircle2 className="w-3 h-3" />
              <span>API Live</span>
            </>
          ) : (
            <>
              <AlertCircle className="w-3 h-3" />
              <span>API Offline</span>
            </>
          )}
        </div>
      </div>
    </header>
  );
};
