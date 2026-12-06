"""
SignalFlow AI - News-Sentiment Quantitative Feature Engineering
Aligns Strands Decider 2B sentiment and Google Gemini institutional risk metrics
with OHLCV price series under STRICT ZERO-LOOKAHEAD constraints.
No future news article timestamp is ever visible to any candle row.
"""

import json
import logging
import math
from bisect import bisect_right
from collections import deque
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from typing import List, Dict, Any, Optional, Set
import numpy as np
import pandas as pd

from src.forex_data.base import normalize_forex_symbol
from src.market_universe.registry import market_universe_registry

logger = logging.getLogger(__name__)

CURRENCY_CENTRAL_BANK_KEYWORDS = {
    "EUR": {"ecb", "lagarde", "eurozone", "european central bank", "euro", "bund"},
    "USD": {"fed", "federal reserve", "powell", "fomc", "treasury", "cpi", "nfp", "dollar"},
    "GBP": {"boe", "bank of england", "bailey", "gilt", "pound", "sterling", "uk inflation"},
    "XAU": {"gold", "bullion", "precious metal", "safe haven", "xau"},
    "XAG": {"silver", "precious metal", "bullion", "xag", "industrial metal"},
}


class AlignedNewsSignal:
    """Lightweight representation of an ingested and evaluated news signal."""

    def __init__(self, data: Dict[str, Any]):
        self.signal_id = data.get("id")
        self.timestamp = self._parse_iso(data.get("timestamp", ""))
        self.headline = (data.get("headline") or "").lower()
        self.sentiment = data.get("decider_sentiment", "Neutral")
        self.confidence = float(data.get("decider_confidence") or 0.5)
        self.impact_score = float(data.get("impact_score") or 0.0)
        self.risk_level = data.get("institutional_risk_level", "LOW")

        # Parse JSON fields
        self.affected_instruments: Set[str] = set()
        aff = data.get("affected_instruments_json")
        if aff:
            try:
                parsed = json.loads(aff)
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, str):
                            self.affected_instruments.add(normalize_forex_symbol(item))
                        elif isinstance(item, dict) and "symbol" in item:
                            self.affected_instruments.add(normalize_forex_symbol(item["symbol"]))
            except Exception:
                pass

        self.currencies: Set[str] = set()
        curr = data.get("currencies_json")
        if curr:
            try:
                parsed_c = json.loads(curr)
                if isinstance(parsed_c, list):
                    self.currencies.update(c.upper() for c in parsed_c if isinstance(c, str))
            except Exception:
                pass

        # Numerical polarity: Bullish (+1), Bearish (-1), Neutral/Noise (0)
        s_lower = self.sentiment.lower()
        if "bull" in s_lower:
            self.polarity = 1.0
        elif "bear" in s_lower:
            self.polarity = -1.0
        else:
            self.polarity = 0.0

    def _parse_iso(self, ts_str: str) -> datetime:
        if not ts_str or not isinstance(ts_str, str):
            return datetime.max.replace(tzinfo=timezone.utc)
        raw = ts_str.strip()
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc))
        except ValueError:
            pass
        try:
            dt = parsedate_to_datetime(raw)
            return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc))
        except Exception:
            pass
        for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(raw.replace("+00:00", "Z"), fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
        # Fail-closed sentinel prevents unparseable timestamps from leaking as current-time events
        return datetime.max.replace(tzinfo=timezone.utc)

    def is_relevant_to_instrument(self, symbol: str) -> bool:
        """Determines if news impacts the target Metal, Forex, or Equity instrument."""
        norm_sym = normalize_forex_symbol(symbol)
        if norm_sym in self.affected_instruments:
            return True

        inst = market_universe_registry.get_instrument(norm_sym)
        if inst and inst.asset_class == "EQUITY":
            # Direct company name or multi-char ticker match in headline
            for alias in inst.aliases:
                low_a = alias.lower().strip()
                if len(low_a) >= 4 and low_a in self.headline:
                    return True
            if f"${norm_sym.lower()}" in self.headline:
                return True
            return False

        # Fixed Metal/Forex pair components (e.g. XAUUSD -> XAU/USD, EURUSD -> EUR/USD)
        if len(norm_sym) == 6 and norm_sym.isalpha():
            base, quote = norm_sym[:3], norm_sym[3:]
            if base in self.currencies or quote in self.currencies:
                return True
            base_kw = CURRENCY_CENTRAL_BANK_KEYWORDS.get(base, set())
            quote_kw = CURRENCY_CENTRAL_BANK_KEYWORDS.get(quote, set())
            for kw in base_kw | quote_kw:
                if kw in self.headline:
                    return True

        return False


def _compute_news_features_legacy(
    df: pd.DataFrame,
    symbol: str,
    raw_signals: List[Dict[str, Any]],
    half_life_hours: float = 12.0,
) -> pd.DataFrame:
    """
    Reference O(N * M) implementation preserved solely for before/after benchmarking
    and differential correctness verification against the optimized incremental pipeline.
    """
    if df.empty or "timestamp" not in df.columns:
        return df

    df = df.copy()
    norm_sym = normalize_forex_symbol(symbol)
    parsed_signals = [AlignedNewsSignal(s) for s in raw_signals]
    relevant_signals = [s for s in parsed_signals if s.is_relevant_to_instrument(norm_sym)]
    relevant_signals.sort(key=lambda s: s.timestamp)

    signal_timestamps = [s.timestamp for s in relevant_signals]
    lambda_decay = np.log(2.0) / (half_life_hours * 3600.0)

    n_rows = len(df)
    decayed_sentiments = np.zeros(n_rows, dtype=float)
    news_count_6h = np.zeros(n_rows, dtype=float)
    news_count_24h = np.zeros(n_rows, dtype=float)
    impact_sum_6h = np.zeros(n_rows, dtype=float)
    impact_sum_24h = np.zeros(n_rows, dtype=float)
    net_sentiment_24h = np.zeros(n_rows, dtype=float)
    max_impact_24h = np.zeros(n_rows, dtype=float)
    has_critical_event_24h = np.zeros(n_rows, dtype=float)
    hours_since_last_news = np.full(n_rows, 72.0, dtype=float)

    timestamps = pd.to_datetime(df["timestamp"]).dt.tz_localize(None).dt.tz_localize(timezone.utc)

    for i, candle_ts in enumerate(timestamps):
        candle_dt = candle_ts.to_pydatetime()
        cutoff_idx = bisect_right(signal_timestamps, candle_dt)
        visible_signals = relevant_signals[:cutoff_idx]

        if not visible_signals:
            continue

        last_sig = visible_signals[-1]
        diff_h = (candle_dt - last_sig.timestamp).total_seconds() / 3600.0
        hours_since_last_news[i] = min(max(diff_h, 0.0), 72.0)

        decay_sum = 0.0
        count_6 = 0
        count_24 = 0
        imp_6 = 0.0
        imp_24 = 0.0
        net_24 = 0.0
        max_imp_24 = 0.0
        crit_24 = 0.0

        for sig in visible_signals:
            age_sec = (candle_dt - sig.timestamp).total_seconds()
            if age_sec < 0:
                continue

            weight = np.exp(-lambda_decay * age_sec)
            decay_sum += sig.polarity * sig.confidence * weight

            age_hours = age_sec / 3600.0
            if age_hours <= 6.0:
                count_6 += 1
                imp_6 += sig.impact_score
            if age_hours <= 24.0:
                count_24 += 1
                imp_24 += sig.impact_score
                net_24 += sig.polarity
                if sig.impact_score > max_imp_24:
                    max_imp_24 = sig.impact_score
                if sig.impact_score >= 80 or sig.risk_level in ["HIGH", "CRITICAL"]:
                    crit_24 = 1.0

        decayed_sentiments[i] = decay_sum
        news_count_6h[i] = count_6
        news_count_24h[i] = count_24
        impact_sum_6h[i] = imp_6
        impact_sum_24h[i] = imp_24
        net_sentiment_24h[i] = net_24
        max_impact_24h[i] = max_imp_24
        has_critical_event_24h[i] = crit_24

    df["news_decayed_sentiment"] = decayed_sentiments
    df["news_count_6h"] = news_count_6h
    df["news_count_24h"] = news_count_24h
    df["news_impact_sum_6h"] = impact_sum_6h
    df["news_impact_sum_24h"] = impact_sum_24h
    df["news_net_sentiment_24h"] = net_sentiment_24h
    df["news_max_impact_24h"] = max_impact_24h
    df["news_has_critical_event_24h"] = has_critical_event_24h
    df["news_hours_since_last"] = hours_since_last_news
    return df


def compute_news_features_for_series(
    df: pd.DataFrame,
    symbol: str,
    raw_signals: List[Dict[str, Any]],
    half_life_hours: float = 12.0,
) -> pd.DataFrame:
    """
    Computes zero-lookahead news features for every row in df in O(N + M) time
    using incremental exponential-decay recurrence and two-pointer rolling windows.
    For candle at index i with timestamp T_i:
    Only signals with timestamp <= T_i are accessible.
    """
    if df.empty or "timestamp" not in df.columns:
        return df

    norm_sym = normalize_forex_symbol(symbol)
    parsed_signals = [AlignedNewsSignal(s) for s in raw_signals]
    relevant_signals = [s for s in parsed_signals if s.is_relevant_to_instrument(norm_sym)]
    relevant_signals.sort(key=lambda s: s.timestamp)

    n_rows = len(df)
    decayed_sentiments = np.zeros(n_rows, dtype=float)
    news_count_6h = np.zeros(n_rows, dtype=float)
    news_count_24h = np.zeros(n_rows, dtype=float)
    impact_sum_6h = np.zeros(n_rows, dtype=float)
    impact_sum_24h = np.zeros(n_rows, dtype=float)
    net_sentiment_24h = np.zeros(n_rows, dtype=float)
    max_impact_24h = np.zeros(n_rows, dtype=float)
    has_critical_event_24h = np.zeros(n_rows, dtype=float)
    hours_since_last_news = np.full(n_rows, 72.0, dtype=float)

    if relevant_signals:
        lambda_decay = math.log(2.0) / (half_life_hours * 3600.0)
        n_sigs = len(relevant_signals)
        sig_epochs = [s.timestamp.timestamp() for s in relevant_signals]
        sig_weights = [s.polarity * s.confidence for s in relevant_signals]
        sig_impacts = [s.impact_score for s in relevant_signals]
        sig_polarities = [s.polarity for s in relevant_signals]
        sig_critical = [
            1 if (s.impact_score >= 80 or s.risk_level in ("HIGH", "CRITICAL")) else 0
            for s in relevant_signals
        ]

        ts_series = pd.to_datetime(df["timestamp"], utc=True)
        candle_epochs = ts_series.map(lambda t: t.timestamp()).to_numpy(dtype=float)

        # Ensure chronological sweep even if input df was not pre-sorted
        if n_rows > 1 and not bool(np.all(np.diff(candle_epochs) >= 0)):
            order = np.argsort(candle_epochs, kind="stable")
        else:
            order = np.arange(n_rows)

        r = 0
        l6 = 0
        l24 = 0
        decay_sum = 0.0
        count_6 = 0
        imp_6 = 0.0
        count_24 = 0
        imp_24 = 0.0
        net_24 = 0.0
        crit_count_24 = 0
        max_dq: deque = deque()  # monotonic decreasing (epoch, impact)
        prev_t: Optional[float] = None

        for idx in order:
            t_curr = float(candle_epochs[idx])

            # Recurrence: scale existing active decay accumulator from prev_t to t_curr
            if prev_t is not None and r > 0:
                dt = t_curr - prev_t
                if dt > 0.0:
                    decay_sum *= math.exp(-lambda_decay * dt)

            # Advance right pointer for signals with timestamp <= t_curr (zero lookahead)
            while r < n_sigs and sig_epochs[r] <= t_curr:
                age_sec = t_curr - sig_epochs[r]
                decay_sum += sig_weights[r] * math.exp(-lambda_decay * age_sec)
                count_6 += 1
                imp_6 += sig_impacts[r]
                count_24 += 1
                imp_24 += sig_impacts[r]
                net_24 += sig_polarities[r]
                crit_count_24 += sig_critical[r]
                imp_r = sig_impacts[r]
                while max_dq and max_dq[-1][1] <= imp_r:
                    max_dq.pop()
                max_dq.append((sig_epochs[r], imp_r))
                r += 1

            prev_t = t_curr

            if r == 0:
                continue

            # Retire signals outside 6-hour window (age > 21600s)
            cutoff_6 = t_curr - 21600.0
            while l6 < r and sig_epochs[l6] < cutoff_6:
                count_6 -= 1
                imp_6 -= sig_impacts[l6]
                l6 += 1
            if count_6 == 0:
                imp_6 = 0.0

            # Retire signals outside 24-hour window (age > 86400s)
            cutoff_24 = t_curr - 86400.0
            while l24 < r and sig_epochs[l24] < cutoff_24:
                count_24 -= 1
                imp_24 -= sig_impacts[l24]
                net_24 -= sig_polarities[l24]
                crit_count_24 -= sig_critical[l24]
                l24 += 1
            if count_24 == 0:
                imp_24 = 0.0
                net_24 = 0.0

            while max_dq and max_dq[0][0] < cutoff_24:
                max_dq.popleft()

            diff_h = (t_curr - sig_epochs[r - 1]) / 3600.0
            hours_since_last_news[idx] = min(max(diff_h, 0.0), 72.0)
            decayed_sentiments[idx] = decay_sum
            news_count_6h[idx] = float(count_6)
            news_count_24h[idx] = float(count_24)
            impact_sum_6h[idx] = imp_6
            impact_sum_24h[idx] = imp_24
            net_sentiment_24h[idx] = net_24
            max_impact_24h[idx] = float(max_dq[0][1]) if max_dq else 0.0
            has_critical_event_24h[idx] = 1.0 if crit_count_24 > 0 else 0.0

    df["news_decayed_sentiment"] = decayed_sentiments
    df["news_count_6h"] = news_count_6h
    df["news_count_24h"] = news_count_24h
    df["news_impact_sum_6h"] = impact_sum_6h
    df["news_impact_sum_24h"] = impact_sum_24h
    df["news_net_sentiment_24h"] = net_sentiment_24h
    df["news_max_impact_24h"] = max_impact_24h
    df["news_has_critical_event_24h"] = has_critical_event_24h
    df["news_hours_since_last"] = hours_since_last_news

    return df
