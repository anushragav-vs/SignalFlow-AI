/**
 * Centralized Frontend Helpers for the 24-Asset Market Universe
 * Fixed non-stock instruments: XAUUSD, XAGUSD, EURUSD, GBPUSD
 * Plus Dynamic Top-20 US Mega-Cap Stocks loaded from GET /api/universe.
 */

import type { MarketTicker, UniverseInstrument } from '../types';

export const FIXED_NON_STOCK_INSTRUMENTS: UniverseInstrument[] = [
  {
    symbol: 'XAUUSD',
    display_name: 'Gold / US Dollar',
    asset_class: 'METAL',
    exchange: 'CMX',
    base_currency: 'XAU',
    quote_currency: 'USD',
    company_name: null,
    aliases: ['XAUUSD', 'XAU/USD', 'Spot Gold'],
    is_active: true,
    is_fixed: true,
    provider_symbols: { canonical: 'XAUUSD', twelvedata: 'XAU/USD', yahoo: 'GC=F' },
    market_cap: null,
    rank: null,
    pip_size: 0.01,
    pip_decimal: 2,
    trading_calendar: '24x5',
  },
  {
    symbol: 'XAGUSD',
    display_name: 'Silver / US Dollar',
    asset_class: 'METAL',
    exchange: 'CMX',
    base_currency: 'XAG',
    quote_currency: 'USD',
    company_name: null,
    aliases: ['XAGUSD', 'XAG/USD', 'Spot Silver'],
    is_active: true,
    is_fixed: true,
    provider_symbols: { canonical: 'XAGUSD', twelvedata: 'XAG/USD', yahoo: 'SI=F' },
    market_cap: null,
    rank: null,
    pip_size: 0.01,
    pip_decimal: 2,
    trading_calendar: '24x5',
  },
  {
    symbol: 'EURUSD',
    display_name: 'Euro / US Dollar',
    asset_class: 'FOREX',
    exchange: 'FX',
    base_currency: 'EUR',
    quote_currency: 'USD',
    company_name: null,
    aliases: ['EURUSD', 'EUR/USD', 'Fiber'],
    is_active: true,
    is_fixed: true,
    provider_symbols: { canonical: 'EURUSD', twelvedata: 'EUR/USD', yahoo: 'EURUSD=X' },
    market_cap: null,
    rank: null,
    pip_size: 0.0001,
    pip_decimal: 4,
    trading_calendar: '24x5',
  },
  {
    symbol: 'GBPUSD',
    display_name: 'British Pound / US Dollar',
    asset_class: 'FOREX',
    exchange: 'FX',
    base_currency: 'GBP',
    quote_currency: 'USD',
    company_name: null,
    aliases: ['GBPUSD', 'GBP/USD', 'Cable'],
    is_active: true,
    is_fixed: true,
    provider_symbols: { canonical: 'GBPUSD', twelvedata: 'GBP/USD', yahoo: 'GBPUSD=X' },
    market_cap: null,
    rank: null,
    pip_size: 0.0001,
    pip_decimal: 4,
    trading_calendar: '24x5',
  },
];

export const FIXED_FALLBACK_TICKERS: MarketTicker[] = FIXED_NON_STOCK_INSTRUMENTS.map((inst) => ({
  symbol: inst.symbol,
  display_symbol: inst.symbol,
  label: inst.symbol,
  category: inst.asset_class,
  asset_class: inst.asset_class,
  name: inst.display_name,
  company_name: null,
  market_cap: null,
  rank: null,
  price: null,
  prev_close: null,
  change_abs: null,
  change_pct: null,
  is_positive: true,
  currency: 'USD',
  exchange: inst.exchange,
  sparkline: [],
  updated_at: 'Unavailable',
  is_live: false,
  data_status: 'unavailable',
}));

export function inferAssetClass(symbol: string, assetClass?: string | null): 'METAL' | 'FOREX' | 'EQUITY' {
  const upAc = (assetClass || '').toUpperCase();
  if (upAc === 'METAL' || upAc === 'COMMODITY') return 'METAL';
  if (upAc === 'FOREX') return 'FOREX';
  if (upAc === 'EQUITY') return 'EQUITY';
  const sym = (symbol || '').toUpperCase().replace('/', '');
  if (sym === 'XAUUSD' || sym === 'XAGUSD') return 'METAL';
  if (sym === 'EURUSD' || sym === 'GBPUSD') return 'FOREX';
  return 'EQUITY';
}

export function getPricePrecision(symbol: string, assetClass?: string | null): number {
  const ac = inferAssetClass(symbol, assetClass);
  return ac === 'FOREX' ? 5 : 2;
}

export function formatAssetPrice(
  price: number | null | undefined,
  symbol: string,
  assetClass?: string | null,
  forexDigits: number = 4
): string {
  if (price === null || price === undefined || !Number.isFinite(price)) {
    return 'Unavailable';
  }
  const ac = inferAssetClass(symbol, assetClass);
  if (ac === 'FOREX') {
    return price.toFixed(forexDigits);
  }
  const formatted = price.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `$${formatted}`;
}

export function formatMarketCap(mcap?: number | null): string {
  if (mcap === null || mcap === undefined || !Number.isFinite(mcap) || mcap <= 0) {
    return 'Unavailable';
  }
  if (mcap >= 1e12) return `$${(mcap / 1e12).toFixed(2)}T`;
  if (mcap >= 1e9) return `$${(mcap / 1e9).toFixed(1)}B`;
  if (mcap >= 1e6) return `$${(mcap / 1e6).toFixed(1)}M`;
  return `$${mcap.toLocaleString()}`;
}
