import React from 'react';

interface DataCardProps {
  children: React.ReactNode;
  variant?: 'default' | 'elevated' | 'light';
  padding?: 'none' | 'sm' | 'md' | 'lg';
  className?: string;
}

const PAD_MAP = {
  none: '',
  sm: 'p-3.5',
  md: 'p-5',
  lg: 'p-6',
};

export const DataCard: React.FC<DataCardProps> = ({
  children,
  variant = 'default',
  padding = 'md',
  className = '',
}) => {
  const variantClass =
    variant === 'light'
      ? 'sf-surface-light'
      : variant === 'elevated'
      ? 'sf-card-elevated'
      : 'bg-[#0c1015] border border-white/10';
  return <div className={`rounded-2xl ${variantClass} ${PAD_MAP[padding]} ${className}`}>{children}</div>;
};
