import React from 'react';

type MetricTone = 'default' | 'teal' | 'positive' | 'negative' | 'warning';
type MetricVariant = 'dark' | 'light';

interface MetricCardProps {
  label: string;
  value: React.ReactNode;
  subtext?: React.ReactNode;
  icon?: React.ReactNode;
  tone?: MetricTone;
  variant?: MetricVariant;
  className?: string;
}

const DARK_TONE_TEXT: Record<MetricTone, string> = {
  default: 'text-white',
  teal: 'text-teal-300',
  positive: 'text-emerald-400',
  negative: 'text-rose-400',
  warning: 'text-amber-300',
};

const LIGHT_TONE_TEXT: Record<MetricTone, string> = {
  default: 'text-[#0a0d11]',
  teal: 'text-teal-700',
  positive: 'text-emerald-700',
  negative: 'text-rose-700',
  warning: 'text-amber-700',
};

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  subtext,
  icon,
  tone = 'default',
  variant = 'dark',
  className = '',
}) => {
  const isLight = variant === 'light';
  return (
    <div
      className={`rounded-xl p-4 transition-colors duration-150 ${
        isLight
          ? 'sf-surface-light'
          : 'bg-[#0c1015] border border-white/10 hover:border-white/20'
      } ${className}`}
    >
      <div className="flex items-center justify-between gap-2 mb-2">
        <span
          className={`text-[10px] font-mono uppercase tracking-[0.12em] font-medium ${
            isLight ? 'text-slate-500' : 'text-slate-400'
          }`}
        >
          {label}
        </span>
        {icon && (
          <span className={isLight ? 'text-teal-700' : 'text-slate-400'}>{icon}</span>
        )}
      </div>
      <div
        className={`font-display text-2xl font-semibold sf-num leading-tight ${
          isLight ? LIGHT_TONE_TEXT[tone] : DARK_TONE_TEXT[tone]
        }`}
      >
        {value}
      </div>
      {subtext && (
        <div className={`text-[11px] mt-1.5 ${isLight ? 'text-slate-600' : 'text-slate-400'}`}>
          {subtext}
        </div>
      )}
    </div>
  );
};
