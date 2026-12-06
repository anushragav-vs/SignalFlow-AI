"""
SignalFlow AI - Causal Regime-Aware Portfolio Analysis
Reuses Market Regime Engine's causal RegimeClassifier to attribute portfolio bar returns
strictly to the prior completed regime state (TRENDING, RANGING, HIGH_VOLATILITY, LOW_VOLATILITY)
without look-ahead contamination.
"""

from bisect import bisect_right
import math
from typing import Dict, List, Sequence
import numpy as np

from src.forex_data.base import ForexCandle
from src.market_regime.classifier import RegimeClassifier
from src.market_regime.features import parse_utc_timestamp
from src.market_regime.models import REGIME_CATEGORIES, REGIME_LABELS, RegimeConfig
from src.portfolio.models import PortfolioRegimeSlice

MIN_REGIME_SAMPLE_BARS = 10


def compute_regime_aware_portfolio_performance(
    net_returns: np.ndarray,
    return_timestamps: Sequence[str],
    symbols: Sequence[str],
    weights: Dict[str, float],
    raw_candles_by_symbol: Dict[str, List[ForexCandle]],
    timeframe: str,
    annualization_factor: float,
    regime_config: RegimeConfig | None = None,
) -> List[PortfolioRegimeSlice]:
    """
    Attributes each portfolio bar return at step `t` strictly to the causal regime completed
    prior to step `t` from the portfolio's primary (highest-weight) constituent's raw candles.
    """
    n = len(net_returns)
    if n == 0 or not symbols:
        return []

    # Highest-weight constituent (tie-broken deterministically by symbol name) acts as anchor
    anchor_sym = max(sorted(symbols), key=lambda s: float(weights.get(s, 0.0)))
    anchor_candles = raw_candles_by_symbol.get(anchor_sym, [])
    if len(anchor_candles) < 30:
        return [
            PortfolioRegimeSlice(
                regime=reg,
                label=REGIME_LABELS.get(reg, reg),
                bar_count=0,
                pct_of_time=0.0,
                sample_sufficient=False,
                insufficiency_reason=f"Anchor instrument {anchor_sym} lacks >= 30 candles for causal regime estimation.",
                regime_source_symbol=anchor_sym,
            )
            for reg in REGIME_CATEGORIES
        ]

    classifier = RegimeClassifier(cfg=regime_config or RegimeConfig())
    observations, _, _, _ = classifier.classify_bars(anchor_candles, symbol=anchor_sym, timeframe=timeframe)
    obs_epochs = [int(parse_utc_timestamp(o.timestamp).timestamp()) for o in observations]
    obs_regimes = [o.regime for o in observations]

    # Map return bar t (closing at return_timestamps[t]) strictly to prior completed regime (< return_timestamps[t])
    bar_regimes: List[str] = []
    for ts in return_timestamps:
        ep = int(parse_utc_timestamp(ts).timestamp())
        # strictly prior bar (< ep): bisect_right(ep - 1) - 1
        idx = bisect_right(obs_epochs, ep - 1) - 1
        if idx >= 0:
            bar_regimes.append(obs_regimes[idx])
        elif obs_regimes:
            bar_regimes.append("RANGING")
        else:
            bar_regimes.append("RANGING")

    slices: List[PortfolioRegimeSlice] = []
    for reg in REGIME_CATEGORIES:
        indices = [i for i, r in enumerate(bar_regimes) if r == reg]
        cnt = len(indices)
        pct_time = round((cnt / n) * 100.0, 2) if n > 0 else 0.0
        if cnt == 0:
            slices.append(
                PortfolioRegimeSlice(
                    regime=reg,
                    label=REGIME_LABELS.get(reg, reg),
                    bar_count=0,
                    pct_of_time=0.0,
                    sample_sufficient=False,
                    insufficiency_reason="Zero aligned return observations occurred inside this causal regime.",
                    regime_source_symbol=anchor_sym,
                )
            )
            continue

        r_slice = np.asarray([net_returns[i] for i in indices], dtype=float)
        mean_ret_pct = round(float(np.mean(r_slice)) * 100.0, 4)
        cum_ret_pct = round((float(np.prod(1.0 + r_slice)) - 1.0) * 100.0, 4)

        ann_vol = None
        sharpe = None
        sortino = None
        var_95 = None
        if cnt >= 3:
            std_r = float(np.std(r_slice, ddof=1))
            mean_r = float(np.mean(r_slice))
            if std_r > 1e-12:
                ann_vol = round(std_r * math.sqrt(annualization_factor) * 100.0, 2)
                sharpe = round((mean_r / std_r) * math.sqrt(annualization_factor), 3)
            downside = np.minimum(0.0, r_slice)
            down_dev = float(np.sqrt(np.mean(downside ** 2)))
            if down_dev > 1e-12:
                sortino = round((mean_r / down_dev) * math.sqrt(annualization_factor), 3)

        if cnt >= 5:
            var_95 = round(max(0.0, float(np.quantile(-r_slice * 100.0, 0.95))), 4)

        # Compounded equity inside regime slice for intra-regime drawdown
        comp = np.cumprod(1.0 + r_slice)
        peaks = np.maximum.accumulate(comp)
        dd_arr = np.where(peaks > 1e-12, ((peaks - comp) / peaks) * 100.0, 0.0)
        max_dd = round(float(np.max(dd_arr)), 4)

        sample_ok = cnt >= MIN_REGIME_SAMPLE_BARS
        insuff = None if sample_ok else f"Only {cnt} observations (< {MIN_REGIME_SAMPLE_BARS} minimum); slice is exploratory."

        slices.append(
            PortfolioRegimeSlice(
                regime=reg,
                label=REGIME_LABELS.get(reg, reg),
                bar_count=cnt,
                pct_of_time=pct_time,
                mean_return_pct=mean_ret_pct,
                cumulative_return_pct=cum_ret_pct,
                annualized_volatility_pct=ann_vol,
                sharpe_ratio=sharpe,
                sortino_ratio=sortino,
                max_drawdown_pct=max_dd,
                var_95_pct=var_95,
                sample_sufficient=sample_ok,
                insufficiency_reason=insuff,
                regime_source_symbol=anchor_sym,
            )
        )

    return slices
