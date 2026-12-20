import React from 'react';

type StatusTone = 'live' | 'standby' | 'warning' | 'error' | 'neutral';

interface StatusIndicatorProps {
  label: string;
  tone?: StatusTone;
  pulse?: boolean;
  className?: string;
}

const DOT_COLOR: Record<StatusTone, string> = {
  live: 'bg-emerald-400',
  standby: 'bg-teal-400',
  warning: 'bg-amber-400',
  error: 'bg-rose-400',
  neutral: 'bg-slate-400',
};

const PILL_COLOR: Record<StatusTone, string> = {
  live: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25',
  standby: 'bg-teal-500/10 text-teal-300 border-teal-500/25',
  warning: 'bg-amber-500/10 text-amber-300 border-amber-500/25',
  error: 'bg-rose-500/10 text-rose-300 border-rose-500/25',
  neutral: 'bg-white/[0.04] text-slate-300 border-white/10',
};

export const StatusIndicator: React.FC<StatusIndicatorProps> = ({
  label,
  tone = 'neutral',
  pulse = false,
  className = '',
}) => (
  <span
    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-mono uppercase tracking-wider font-medium ${PILL_COLOR[tone]} ${className}`}
  >
    <span className={`w-1.5 h-1.5 rounded-full ${DOT_COLOR[tone]} ${pulse ? 'animate-pulse' : ''}`} />
    {label}
  </span>
);
