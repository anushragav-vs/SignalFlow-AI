import React from 'react';
import { AlertCircle, Inbox, Loader2 } from 'lucide-react';

export const EmptyState: React.FC<{
  title: string;
  description?: string;
  icon?: React.ReactNode;
  action?: React.ReactNode;
}> = ({ title, description, icon, action }) => (
  <div className="flex flex-col items-center justify-center text-center py-12 px-6 rounded-2xl border border-dashed border-white/15 bg-[#0a0d11]/60">
    <div className="w-10 h-10 rounded-xl bg-white/[0.04] border border-white/10 flex items-center justify-center text-slate-400 mb-3">
      {icon || <Inbox className="w-5 h-5" />}
    </div>
    <h3 className="font-display text-sm font-semibold text-white">{title}</h3>
    {description && <p className="text-xs text-slate-400 max-w-md mt-1">{description}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const LoadingState: React.FC<{
  title?: string;
  subtitle?: string;
}> = ({ title = 'Loading data...', subtitle }) => (
  <div className="flex flex-col items-center justify-center py-16 px-6 text-center">
    <Loader2 className="w-6 h-6 text-teal-400 animate-spin mb-3" />
    <p className="text-sm font-medium text-white">{title}</p>
    {subtitle && <p className="text-xs text-slate-500 mt-1">{subtitle}</p>}
  </div>
);

export const ErrorState: React.FC<{
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}> = ({ message, onRetry, retryLabel = 'Retry' }) => (
  <div
    role="alert"
    className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/25 text-rose-200 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3"
  >
    <div className="flex items-start gap-2.5">
      <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
      <span className="leading-relaxed">{message}</span>
    </div>
    {onRetry && (
      <button
        type="button"
        onClick={onRetry}
        className="px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/30 text-rose-100 font-medium text-xs shrink-0 transition-colors cursor-pointer"
      >
        {retryLabel}
      </button>
    )}
  </div>
);
