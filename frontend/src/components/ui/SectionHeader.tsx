import React from 'react';

interface SectionHeaderProps {
  title: React.ReactNode;
  subtitle?: string;
  action?: React.ReactNode;
  light?: boolean;
  className?: string;
}

export const SectionHeader: React.FC<SectionHeaderProps> = ({
  title,
  subtitle,
  action,
  light = false,
  className = '',
}) => {
  return (
    <div className={`flex flex-col sm:flex-row sm:items-end justify-between gap-2 pb-3 border-b ${light ? 'border-slate-900/10' : 'border-white/[0.08]'} ${className}`}>
      <div>
        <h2 className={`font-display text-base font-semibold tracking-tight ${light ? 'text-[#0a0d11]' : 'text-white'}`}>
          {title}
        </h2>
        {subtitle && (
          <p className={`text-xs mt-0.5 ${light ? 'text-slate-600' : 'text-slate-400'}`}>
            {subtitle}
          </p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
};
