"""
SignalFlow AI - Mutually Exclusive Market Regime Classifier & Timeline Builder
Applies configurable thresholds and documented precedence to causal bar features,
constructs contiguous historical regime intervals, empirical transition matrices,
and exact time-in-regime distributions without future look-ahead.
"""

from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np

from src.forex_data.base import ForexCandle
from src.market_regime.features import compute_causal_regime_features
from src.market_regime.models import (
    InstrumentRegimeTimeline,
    REGIME_CATEGORIES,
    REGIME_LABELS,
    RegimeBarObservation,
    RegimeConfig,
    RegimeDistributionRow,
    RegimeFeatures,
    RegimeInterval,
    RegimeTransitionStats,
    RegimeType,
)


def classify_regime_bar(
    features: RegimeFeatures,
    cfg: Optional[RegimeConfig] = None,
) -> Tuple[RegimeType, str]:
    """
    Classifies a single causal feature snapshot into one mutually exclusive regime.

    Documented precedence order:
      1. HIGH_VOLATILITY: vol_percentile >= high_vol_percentile_threshold
                          OR vol_ratio_to_median >= high_vol_ratio_threshold
      2. TRENDING:        adx >= trending_adx_threshold
                          AND (efficiency_ratio >= trending_efficiency_threshold
                               OR |ma_slope_norm| >= trending_slope_threshold)
      3. LOW_VOLATILITY:  vol_percentile <= low_vol_percentile_threshold
                          OR vol_ratio_to_median <= low_vol_ratio_threshold
      4. RANGING:         All remaining normal-volatility / non-trending states
    """
    c = cfg or RegimeConfig()
    vol_pct = float(features.vol_percentile if features.vol_percentile is not None else 0.5)
    vol_ratio = float(features.vol_ratio_to_median if features.vol_ratio_to_median is not None else 1.0)
    adx = float(features.adx if features.adx is not None else 0.0)
    er = float(features.efficiency_ratio if features.efficiency_ratio is not None else 0.0)
    slope_abs = abs(float(features.ma_slope_norm if features.ma_slope_norm is not None else 0.0))

    if vol_pct >= c.high_vol_percentile_threshold or vol_ratio >= c.high_vol_ratio_threshold:
        return (
            "HIGH_VOLATILITY",
            f"precedence_1_high_vol(vol_pct={vol_pct:.2f}>={c.high_vol_percentile_threshold}, ratio={vol_ratio:.2f}>={c.high_vol_ratio_threshold})",
        )

    if adx >= c.trending_adx_threshold and (
        er >= c.trending_efficiency_threshold or slope_abs >= c.trending_slope_threshold
    ):
        return (
            "TRENDING",
            f"precedence_2_trending(adx={adx:.1f}>={c.trending_adx_threshold}, er={er:.2f}, |slope|={slope_abs:.5f})",
        )

    if vol_pct <= c.low_vol_percentile_threshold or vol_ratio <= c.low_vol_ratio_threshold:
        return (
            "LOW_VOLATILITY",
            f"precedence_3_low_vol(vol_pct={vol_pct:.2f}<={c.low_vol_percentile_threshold}, ratio={vol_ratio:.2f}<={c.low_vol_ratio_threshold})",
        )

    return (
        "RANGING",
        f"precedence_4_ranging(adx={adx:.1f}, vol_pct={vol_pct:.2f}, er={er:.2f})",
    )


def _mean_or_none(vals: Sequence[Optional[float]], digits: int = 6) -> Optional[float]:
    clean = [float(v) for v in vals if v is not None and np.isfinite(v)]
    if not clean:
        return None
    return round(float(np.mean(clean)), digits)


class RegimeClassifier:
    """Builds complete causal historical regime timelines from OHLCV candle history."""

    def __init__(self, cfg: Optional[RegimeConfig] = None):
        self.cfg = cfg or RegimeConfig()

    def classify_bars(
        self,
        candles: Sequence[ForexCandle],
        symbol: str,
        asset_class: str = "FOREX",
        timeframe: str = "1h",
        cfg: Optional[RegimeConfig] = None,
    ) -> Tuple[List[RegimeBarObservation], int, int, int]:
        """
        Computes per-bar causal regime observations after indicator warmup.
        Returns: (observations, total_clean_candles, incomplete_skipped, gap_count)
        """
        use_cfg = cfg or self.cfg
        feature_rows, incomplete_skipped, gap_count = compute_causal_regime_features(
            candles=candles,
            timeframe=timeframe,
            asset_class=asset_class,
            cfg=use_cfg,
        )
        observations: List[RegimeBarObservation] = []
        for _open_dt, _close_dt, feat in feature_rows:
            if feat is None:
                continue
            regime, rule = classify_regime_bar(feat, use_cfg)
            observations.append(
                RegimeBarObservation(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=feat.timestamp,
                    bar_close_timestamp=feat.bar_close_timestamp,
                    regime=regime,
                    precedence_rule=rule,
                    features=feat,
                )
            )
        return observations, len(feature_rows), incomplete_skipped, gap_count

    def build_timeline(
        self,
        candles: Sequence[ForexCandle],
        symbol: str,
        display_name: str,
        asset_class: str = "FOREX",
        trading_calendar: str = "24x5",
        timeframe: str = "1h",
        cfg: Optional[RegimeConfig] = None,
    ) -> Tuple[InstrumentRegimeTimeline, List[RegimeBarObservation]]:
        """
        Constructs intervals, distribution statistics, and empirical transition
        probabilities for one instrument strictly from available real candles.
        """
        use_cfg = cfg or self.cfg
        observations, clean_count, incomplete_skipped, gap_count = self.classify_bars(
            candles=candles,
            symbol=symbol,
            asset_class=asset_class,
            timeframe=timeframe,
            cfg=use_cfg,
        )
        warmup_bars = max(0, clean_count - len(observations))
        warnings: List[str] = []
        if incomplete_skipped > 0:
            warnings.append(f"Excluded {incomplete_skipped} incomplete or invalid OHLCV candle(s).")
        if gap_count > 0:
            warnings.append(f"Detected {gap_count} historical data gap(s) beyond normal session/weekend closures.")

        if not observations:
            if clean_count == 0:
                warnings.append(f"No historical {timeframe} candles available for {symbol}.")
            else:
                warnings.append(
                    f"Insufficient {timeframe} candle history for {symbol}: "
                    f"{clean_count} valid bar(s) available, need >= {use_cfg.min_history_bars} for causal warmup."
                )
            empty_dist = [
                RegimeDistributionRow(
                    regime=reg,
                    regime_label=REGIME_LABELS[reg],
                )
                for reg in REGIME_CATEGORIES
            ]
            empty_matrix = {r_from: {r_to: 0.0 for r_to in REGIME_CATEGORIES} for r_from in REGIME_CATEGORIES}
            timeline = InstrumentRegimeTimeline(
                symbol=symbol,
                display_name=display_name,
                asset_class=asset_class,
                trading_calendar=trading_calendar,
                timeframe=timeframe,
                status="insufficient_data",
                config=use_cfg,
                candle_count=clean_count,
                classified_bar_count=0,
                warmup_bars=warmup_bars,
                incomplete_skipped=incomplete_skipped,
                gap_count=gap_count,
                distribution=empty_dist,
                transition_matrix=empty_matrix,
                data_warnings=warnings,
            )
            return timeline, []

        # Build contiguous RegimeIntervals and transition counts
        intervals: List[RegimeInterval] = []
        transition_counts: Dict[Tuple[RegimeType, RegimeType], int] = defaultdict(int)
        from_totals: Dict[RegimeType, int] = defaultdict(int)

        bucket: List[RegimeBarObservation] = [observations[0]]
        for obs in observations[1:]:
            if obs.regime == bucket[-1].regime:
                bucket.append(obs)
            else:
                intervals.append(self._summarize_interval(symbol, timeframe, asset_class, bucket))
                transition_counts[(bucket[-1].regime, obs.regime)] += 1
                from_totals[bucket[-1].regime] += 1
                bucket = [obs]
        intervals.append(self._summarize_interval(symbol, timeframe, asset_class, bucket))

        total_bars = len(observations)
        bars_per_regime: Dict[RegimeType, int] = defaultdict(int)
        intervals_per_regime: Dict[RegimeType, int] = defaultdict(int)
        duration_per_regime: Dict[RegimeType, float] = defaultdict(float)

        for obs in observations:
            bars_per_regime[obs.regime] += 1
        for iv in intervals:
            intervals_per_regime[iv.regime] += 1
            duration_per_regime[iv.regime] += iv.duration_minutes

        distribution: List[RegimeDistributionRow] = []
        for reg in REGIME_CATEGORIES:
            b_cnt = bars_per_regime[reg]
            i_cnt = intervals_per_regime[reg]
            tot_dur = round(duration_per_regime[reg], 2)
            distribution.append(
                RegimeDistributionRow(
                    regime=reg,
                    regime_label=REGIME_LABELS[reg],
                    bar_count=b_cnt,
                    interval_count=i_cnt,
                    pct_time=round((b_cnt / total_bars) * 100.0, 2) if total_bars > 0 else 0.0,
                    total_duration_minutes=tot_dur,
                    avg_duration_minutes=round(tot_dur / i_cnt, 2) if i_cnt > 0 else 0.0,
                )
            )

        transitions: List[RegimeTransitionStats] = []
        transition_matrix: Dict[str, Dict[str, float]] = {}
        for r_from in REGIME_CATEGORIES:
            denom = from_totals[r_from]
            transition_matrix[r_from] = {}
            for r_to in REGIME_CATEGORIES:
                cnt = transition_counts[(r_from, r_to)]
                prob = round(cnt / denom, 4) if denom > 0 else 0.0
                transition_matrix[r_from][r_to] = prob
                if cnt > 0:
                    transitions.append(
                        RegimeTransitionStats(
                            from_regime=r_from,
                            to_regime=r_to,
                            transition_count=cnt,
                            transition_probability=prob,
                        )
                    )

        latest = observations[-1]
        timeline = InstrumentRegimeTimeline(
            symbol=symbol,
            display_name=display_name,
            asset_class=asset_class,
            trading_calendar=trading_calendar,
            timeframe=timeframe,
            status="completed",
            config=use_cfg,
            candle_count=clean_count,
            classified_bar_count=total_bars,
            warmup_bars=warmup_bars,
            incomplete_skipped=incomplete_skipped,
            gap_count=gap_count,
            coverage_start=observations[0].timestamp,
            coverage_end=latest.bar_close_timestamp,
            current_regime=latest.regime,
            current_regime_label=REGIME_LABELS[latest.regime],
            current_bar_timestamp=latest.timestamp,
            current_features=latest.features,
            distribution=distribution,
            intervals=intervals,
            total_transitions=sum(transition_counts.values()),
            transitions=transitions,
            transition_matrix=transition_matrix,
            data_warnings=warnings,
        )
        return timeline, observations

    @staticmethod
    def _summarize_interval(
        symbol: str,
        timeframe: str,
        asset_class: str,
        bars: Sequence[RegimeBarObservation],
    ) -> RegimeInterval:
        start_ts = bars[0].timestamp
        end_ts = bars[-1].bar_close_timestamp
        try:
            s_dt = datetime.fromisoformat(start_ts.replace("Z", "+00:00"))
            e_dt = datetime.fromisoformat(end_ts.replace("Z", "+00:00"))
            dur_min = max(0.0, round((e_dt - s_dt).total_seconds() / 60.0, 2))
        except Exception:
            dur_min = 0.0

        return RegimeInterval(
            symbol=symbol,
            timeframe=timeframe,
            asset_class=asset_class,
            regime=bars[0].regime,
            start_timestamp=start_ts,
            end_timestamp=end_ts,
            duration_minutes=dur_min,
            bar_count=len(bars),
            mean_adx=_mean_or_none([b.features.adx for b in bars], digits=2),
            mean_atr_norm=_mean_or_none([b.features.atr_norm for b in bars], digits=6),
            mean_realized_vol=_mean_or_none([b.features.realized_vol for b in bars], digits=6),
            mean_efficiency_ratio=_mean_or_none([b.features.efficiency_ratio for b in bars], digits=4),
            mean_vol_percentile=_mean_or_none([b.features.vol_percentile for b in bars], digits=4),
        )
