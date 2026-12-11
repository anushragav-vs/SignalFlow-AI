"""
SignalFlow AI - Multi-Asset Portfolio Data Alignment & Benchmark Loader
Loads authentic historical OHLCV candles from ForexCandleStore (and YahooForexProvider
only when explicitly enabled), aligns heterogeneous instruments chronologically without
fabricating missing prices, computes empirical timeframe annualization, and provides
honest coverage & survivorship bias disclosures.
"""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from src.backtesting.metrics import _bars_per_year
from src.event_study.benchmark import EventStudyBenchmarkProvider
from src.forex_data.base import ForexCandle, TIMEFRAME_MINUTES
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.yahoo_forex import YahooForexProvider
from src.market_regime.features import parse_utc_timestamp
from src.market_universe.registry import MarketUniverseRegistry
from src.portfolio.models import InstrumentCoverageRow, PortfolioDataCoverage

logger = logging.getLogger(__name__)

_TIMEFRAME_YAHOO_RANGES: Dict[str, str] = {
    "5m": "60d",
    "15m": "60d",
    "1h": "3mo",
    "4h": "3mo",
    "1D": "2y",
}

SURVIVORSHIP_DISCLOSURE = (
    "Constituent selection uses the current active 24-instrument MarketUniverseRegistry; "
    "historical point-in-time constituent membership (delisted/replaced mega-caps) is unavailable "
    "locally, which introduces survivorship bias for multi-year equity allocations."
)


@dataclass
class AlignedPortfolioData:
    """Chronologically aligned price/return matrices and metadata."""

    symbols: List[str]
    asset_classes: Dict[str, str]
    timestamps: List[str]
    price_matrix: np.ndarray  # shape (T_prices, N)
    return_matrix: np.ndarray  # shape (T_prices - 1, N), simple returns
    return_timestamps: List[str]  # length T_prices - 1 (closing timestamp of each bar return)
    raw_candles_by_symbol: Dict[str, List[ForexCandle]]
    coverage: PortfolioDataCoverage


def _to_epoch(ts: str) -> int:
    return int(parse_utc_timestamp(ts).timestamp())


def _dedupe_sorted_candles(candles: Sequence[ForexCandle]) -> List[ForexCandle]:
    by_ts: Dict[int, ForexCandle] = {}
    for c in candles:
        if not getattr(c, "is_complete", True):
            continue
        if c.close is None or not math.isfinite(c.close) or c.close <= 0:
            continue
        by_ts[_to_epoch(c.timestamp)] = c
    return [by_ts[k] for k in sorted(by_ts.keys())]


def _filter_by_date_range(
    candles: List[ForexCandle],
    start_date: Optional[str],
    end_date: Optional[str],
) -> List[ForexCandle]:
    if not candles:
        return candles
    start_ep = _to_epoch(start_date) if start_date else None
    end_ep = _to_epoch(end_date) if end_date else None
    if start_date and len(start_date) == 10 and start_ep is not None:
        # Inclusive calendar day start
        pass
    if end_date and len(end_date) == 10 and end_ep is not None:
        end_ep = end_ep + 86399
    out: List[ForexCandle] = []
    for c in candles:
        ep = _to_epoch(c.timestamp)
        if start_ep is not None and ep < start_ep:
            continue
        if end_ep is not None and ep > end_ep:
            continue
        out.append(c)
    return out


def compute_portfolio_annualization_factor(
    timestamps: Sequence[str],
    timeframe: str,
    asset_classes: Sequence[str],
) -> float:
    """
    Computes an appropriate annualization factor matching actual aligned trading cadence.
    """
    unique_ac = {ac.upper() for ac in asset_classes}
    if timeframe == "1D":
        return 252.0
    if timeframe == "1W":
        return 52.0

    # Homogeneous asset classes reuse standard session calendar
    if unique_ac == {"EQUITY"}:
        return _bars_per_year(timeframe, "EQUITY")
    if unique_ac.issubset({"FOREX", "METAL"}):
        return _bars_per_year(timeframe, "FOREX")

    # Mixed intraday portfolios typically align onto overlapping active hours (~US session or partial day):
    # estimate empirical bars per distinct UTC trading date * 252 to avoid 24h volatility inflation.
    if len(timestamps) >= 2:
        unique_days = {ts[:10] for ts in timestamps if len(ts) >= 10}
        if unique_days:
            bars_per_day = len(timestamps) / max(1, len(unique_days))
            est = bars_per_day * 252.0
            max_fx = _bars_per_year(timeframe, "FOREX")
            return round(float(max(252.0, min(max_fx, est))), 2)
    return _bars_per_year(timeframe, "EQUITY")


def align_portfolio_candles(
    candles_by_symbol: Dict[str, List[ForexCandle]],
    symbols: Sequence[str],
    asset_classes: Dict[str, str],
    timeframe: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> AlignedPortfolioData:
    """
    Aligns multi-asset historical close prices across common timestamps without
    interpolating or inventing missing bars.
    """
    ordered_syms = list(symbols)
    cleaned: Dict[str, List[ForexCandle]] = {}
    warnings: List[str] = []

    for sym in ordered_syms:
        raw = _dedupe_sorted_candles(candles_by_symbol.get(sym, []))
        filtered = _filter_by_date_range(raw, start_date, end_date)
        cleaned[sym] = filtered

    missing_syms = [s for s in ordered_syms if len(cleaned[s]) < 2]
    eligible_syms = [s for s in ordered_syms if len(cleaned[s]) >= 2]
    if missing_syms:
        coverage_rows = [
            InstrumentCoverageRow(
                symbol=s,
                asset_class=asset_classes.get(s, "FOREX"),
                raw_bars=len(cleaned[s]),
                aligned_bars=0,
                missing_pct=100.0 if len(cleaned[s]) == 0 else round(100.0, 2),
                start_timestamp=cleaned[s][0].timestamp if cleaned[s] else None,
                end_timestamp=cleaned[s][-1].timestamp if cleaned[s] else None,
                status="missing" if len(cleaned[s]) == 0 else "partial",
            )
            for s in ordered_syms
        ]
        elig_note = (
            f" Eligible instruments with sufficient raw history ({len(eligible_syms)}): {', '.join(eligible_syms)}."
            if len(eligible_syms) >= 2
            else " Fewer than 2 selected instruments have historical candles available."
        )
        warnings.append(
            f"Insufficient historical candles for: {', '.join(missing_syms)}. Cannot align full multi-asset series.{elig_note}"
        )
        return AlignedPortfolioData(
            symbols=ordered_syms,
            asset_classes=asset_classes,
            timestamps=[],
            price_matrix=np.empty((0, len(ordered_syms)), dtype=float),
            return_matrix=np.empty((0, len(ordered_syms)), dtype=float),
            return_timestamps=[],
            raw_candles_by_symbol=cleaned,
            coverage=PortfolioDataCoverage(
                alignment_method="exact_intersection",
                common_observations=0,
                timeframe=timeframe,
                span_days=0.0,
                annualization_factor=252.0,
                per_instrument=coverage_rows,
                warnings=warnings,
                survivorship_disclosure=SURVIVORSHIP_DISCLOSURE,
            ),
        )

    alignment_method = "exact_timestamp_intersection"
    aligned_rows: List[Tuple[str, List[float]]] = []

    if timeframe in ("1D", "1W"):
        alignment_method = "utc_calendar_date_inner_join"
        date_maps: Dict[str, Dict[str, ForexCandle]] = {}
        for sym in ordered_syms:
            date_maps[sym] = {c.timestamp[:10]: c for c in cleaned[sym]}
        common_keys = sorted(set.intersection(*(set(m.keys()) for m in date_maps.values())))
        for k in common_keys:
            ts = date_maps[ordered_syms[0]][k].timestamp
            prices = [float(date_maps[sym][k].close) for sym in ordered_syms]
            aligned_rows.append((ts, prices))
    else:
        ts_maps: Dict[str, Dict[str, float]] = {}
        for sym in ordered_syms:
            ts_maps[sym] = {c.timestamp: float(c.close) for c in cleaned[sym]}
        common_ts = sorted(set.intersection(*(set(m.keys()) for m in ts_maps.values())))

        if len(common_ts) >= 15:
            for ts in common_ts:
                aligned_rows.append((ts, [ts_maps[sym][ts] for sym in ordered_syms]))
        else:
            # Handle mixed-asset intraday clock offsets (e.g. FX 1h on :00 vs US equity 1h on :30)
            # strictly causally: map onto shortest series's timestamps using latest closed bar <= T
            # within 1 bar width (never future bars!).
            bar_sec = TIMEFRAME_MINUTES.get(timeframe, 60) * 60
            anchor_sym = min(ordered_syms, key=lambda s: len(cleaned[s]))
            epochs_by_sym = {s: [_to_epoch(c.timestamp) for c in cleaned[s]] for s in ordered_syms}
            matched_rows: List[Tuple[str, List[float]]] = []
            for anchor_candle in cleaned[anchor_sym]:
                t_ep = _to_epoch(anchor_candle.timestamp)
                row_prices: List[float] = []
                valid = True
                for sym in ordered_syms:
                    ep_list = epochs_by_sym[sym]
                    idx = bisect_right(ep_list, t_ep) - 1
                    if idx < 0 or (t_ep - ep_list[idx]) > bar_sec:
                        valid = False
                        break
                    row_prices.append(float(cleaned[sym][idx].close))
                if valid:
                    matched_rows.append((anchor_candle.timestamp, row_prices))
            if len(matched_rows) > len(common_ts):
                alignment_method = "causal_intraday_tolerance_join"
                aligned_rows = matched_rows
                warnings.append(
                    "Mixed intraday session timestamps differed across asset classes; aligned using "
                    "strictly causal prior-close matching within one bar width (zero future bars used)."
                )
            else:
                for ts in common_ts:
                    aligned_rows.append((ts, [ts_maps[sym][ts] for sym in ordered_syms]))

    n_aligned = len(aligned_rows)
    if n_aligned == 0:
        timestamps: List[str] = []
        price_matrix = np.empty((0, len(ordered_syms)), dtype=float)
        return_matrix = np.empty((0, len(ordered_syms)), dtype=float)
        return_timestamps: List[str] = []
        span_days = 0.0
    else:
        timestamps = [r[0] for r in aligned_rows]
        price_matrix = np.asarray([r[1] for r in aligned_rows], dtype=float)
        if n_aligned >= 2:
            denom = np.where(price_matrix[:-1] > 1e-12, price_matrix[:-1], 1.0)
            return_matrix = (price_matrix[1:] - price_matrix[:-1]) / denom
            return_timestamps = timestamps[1:]
            span_days = max(
                0.0,
                (parse_utc_timestamp(timestamps[-1]) - parse_utc_timestamp(timestamps[0])).total_seconds() / 86400.0,
            )
        else:
            return_matrix = np.empty((0, len(ordered_syms)), dtype=float)
            return_timestamps = []
            span_days = 0.0

    max_raw = max(len(cleaned[s]) for s in ordered_syms) if ordered_syms else 0
    coverage_rows: List[InstrumentCoverageRow] = []
    for sym in ordered_syms:
        raw_cnt = len(cleaned[sym])
        missing_pct = round(max(0.0, (1.0 - (n_aligned / raw_cnt)) * 100.0), 2) if raw_cnt > 0 else 100.0
        status = "ok"
        if n_aligned == 0 or raw_cnt == 0:
            status = "missing"
        elif missing_pct > 15.0 or (max_raw > 0 and raw_cnt < 0.7 * max_raw):
            status = "partial"
        coverage_rows.append(
            InstrumentCoverageRow(
                symbol=sym,
                asset_class=asset_classes.get(sym, "FOREX"),
                raw_bars=raw_cnt,
                aligned_bars=n_aligned,
                missing_pct=missing_pct,
                start_timestamp=timestamps[0] if timestamps else (cleaned[sym][0].timestamp if cleaned[sym] else None),
                end_timestamp=timestamps[-1] if timestamps else (cleaned[sym][-1].timestamp if cleaned[sym] else None),
                status=status,
            )
        )

    if any(r.missing_pct > 25.0 for r in coverage_rows):
        warnings.append(
            "Significant non-overlapping bars were excluded during multi-asset inner-join alignment "
            "(likely FX/Metal 24x5 vs US Equity 6.5h sessions). All analytics reflect only common market hours."
        )

    ann_factor = compute_portfolio_annualization_factor(
        timestamps=timestamps,
        timeframe=timeframe,
        asset_classes=[asset_classes.get(s, "FOREX") for s in ordered_syms],
    )

    coverage = PortfolioDataCoverage(
        alignment_method=alignment_method,
        common_observations=max(0, len(return_timestamps)),
        timeframe=timeframe,
        span_days=round(span_days, 2),
        annualization_factor=ann_factor,
        per_instrument=coverage_rows,
        warnings=warnings,
        survivorship_disclosure=SURVIVORSHIP_DISCLOSURE,
    )

    return AlignedPortfolioData(
        symbols=ordered_syms,
        asset_classes=asset_classes,
        timestamps=timestamps,
        price_matrix=price_matrix,
        return_matrix=return_matrix,
        return_timestamps=return_timestamps,
        raw_candles_by_symbol=cleaned,
        coverage=coverage,
    )


def load_benchmark_returns_aligned(
    benchmark_symbol: Optional[str],
    portfolio_asset_classes: Sequence[str],
    return_timestamps: Sequence[str],
    timeframe: str,
    candle_store: ForexCandleStore,
    benchmark_provider: EventStudyBenchmarkProvider,
    registry: MarketUniverseRegistry,
    allow_network_fetch: bool = False,
) -> Tuple[Optional[np.ndarray], Optional[str], str]:
    """
    Loads authentic benchmark returns aligned to `return_timestamps` without inventing prices
    or applying SPY silently to pure FX/Metal portfolios.
    """
    unique_ac = {ac.upper() for ac in portfolio_asset_classes}
    chosen = (benchmark_symbol or "").strip().upper() or None

    if chosen is None:
        if "EQUITY" in unique_ac:
            chosen = "SPY"
        else:
            return (
                None,
                None,
                "Pure FX/Metal portfolio without an explicit benchmark symbol; Portfolio Beta omitted to avoid equity-index contamination.",
            )

    bench_candles: List[Tuple[str, float]] = []

    if chosen == "SPY":
        ev_bars = benchmark_provider.load_cached_bars("SPY", timeframe)
        if not ev_bars and allow_network_fetch:
            _, ev_bars = benchmark_provider.get_benchmark_series("EQUITY", timeframe, refresh=False)
        bench_candles = [(b.timestamp, float(b.close)) for b in ev_bars if b.close > 0]
    else:
        norm = registry.normalize_symbol(chosen)
        if norm and registry.is_supported(norm):
            chosen = norm
            bars = candle_store.get_candles(chosen, timeframe, limit=30000)
            bench_candles = [(c.timestamp, float(c.close)) for c in bars if c.close > 0]
        else:
            return (
                None,
                chosen,
                f"Benchmark '{chosen}' is neither 'SPY' nor in MarketUniverseRegistry; Beta omitted.",
            )

    if len(bench_candles) < 12 or len(return_timestamps) < 10:
        return (
            None,
            chosen,
            f"Insufficient cached '{chosen}' ({timeframe}) benchmark bars for reliable Beta estimation.",
        )

    bench_candles.sort(key=lambda x: _to_epoch(x[0]))
    use_date_key = timeframe in ("1D", "1W")
    ret_map: Dict[str, float] = {}
    for i in range(1, len(bench_candles)):
        prev_p = bench_candles[i - 1][1]
        cur_p = bench_candles[i][1]
        if prev_p > 1e-12:
            key = bench_candles[i][0][:10] if use_date_key else bench_candles[i][0]
            ret_map[key] = (cur_p - prev_p) / prev_p

    aligned = np.full(len(return_timestamps), np.nan, dtype=float)
    for idx, ts in enumerate(return_timestamps):
        key = ts[:10] if use_date_key else ts
        if key in ret_map:
            aligned[idx] = ret_map[key]

    valid_cnt = int(np.sum(np.isfinite(aligned)))
    if valid_cnt < 10:
        return (
            None,
            chosen,
            f"Only {valid_cnt} overlapping observations with benchmark '{chosen}'; Beta omitted (< 10 overlap).",
        )
    return (
        aligned,
        chosen,
        f"Portfolio Beta estimated OLS against {chosen} over {valid_cnt} matched return observations.",
    )
