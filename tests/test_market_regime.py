"""
Deterministic Offline Tests for SignalFlow AI's Market Regime Detection
& Conditional Signal Analysis Engine.
Uses strictly isolated temporary SQLite databases and synthetic OHLCV fixtures
within unit tests only.
"""

from datetime import datetime, timedelta, timezone
import gc
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
import numpy as np

import api
from src.database import SignalFlowDatabase
from src.event_study.models import EVENT_WINDOWS
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.market_regime.classifier import RegimeClassifier, classify_regime_bar
from src.market_regime.conditional_analyzer import (
    ConditionalRegimeAnalyzer,
    associate_event_to_pre_event_regime,
)
from src.market_regime.features import compute_causal_regime_features, parse_utc_timestamp
from src.market_regime.models import (
    ConditionalAnalysisConfig,
    ConditionalEventObservation,
    REGIME_CATEGORIES,
    RegimeConfig,
    RegimeFeatures,
)
from src.market_regime.repository import MarketRegimeRepository
from src.market_regime.service import MarketRegimeService
from src.market_universe.models import UniverseInstrument
from src.market_universe.registry import MarketUniverseRegistry


def _make_candle(
    symbol: str,
    timeframe: str,
    ts: datetime,
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    is_complete: bool = True,
) -> ForexCandle:
    return ForexCandle(
        symbol=symbol,
        timeframe=timeframe,
        timestamp=ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        open=open_p,
        high=high_p,
        low=low_p,
        close=close_p,
        volume=1000.0,
        is_complete=is_complete,
        provider="synthetic_fixture",
    )


def _generate_trending_series(
    symbol: str = "EURUSD",
    timeframe: str = "1h",
    start: datetime = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc),
    count: int = 80,
    step_pct: float = 0.0025,
) -> list[ForexCandle]:
    candles = []
    price = 1.0500
    for i in range(count):
        ts = start + timedelta(hours=i)
        o = price
        c = o * (1.0 + step_pct)
        h = max(o, c) * 1.0006
        l = min(o, c) * 0.9996
        candles.append(_make_candle(symbol, timeframe, ts, o, h, l, c))
        price = c
    return candles


def _generate_ranging_series(
    symbol: str = "EURUSD",
    timeframe: str = "1h",
    start: datetime = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc),
    count: int = 90,
    spread: float = 0.0030,
) -> list[ForexCandle]:
    candles = []
    base = 1.0800
    for i in range(count):
        ts = start + timedelta(hours=i)
        # Alternates smoothly inside a tight horizontal channel
        phase = 1.0 if i % 2 == 0 else -1.0
        o = base - phase * (spread * 0.4)
        c = base + phase * (spread * 0.4)
        h = base + spread
        l = base - spread
        candles.append(_make_candle(symbol, timeframe, ts, o, h, l, c))
    return candles


def _build_test_registry() -> MarketUniverseRegistry:
    reg = MarketUniverseRegistry()
    reg.update_dynamic_equities(
        [
            UniverseInstrument(
                symbol="NVDA",
                display_name="NVIDIA Corporation",
                company_name="NVIDIA Corporation",
                asset_class="EQUITY",
                exchange="NASDAQ",
                exchange_symbol="NVDA",
                quote_currency="USD",
                aliases=["NVDA", "Nvidia"],
                trading_calendar="US_EQUITY",
                is_active=True,
                is_fixed=False,
                provider_symbols={"canonical": "NVDA", "yahoo": "NVDA", "twelvedata": "NVDA"},
                market_cap=4_000_000_000_000.0,
                rank=1,
            )
        ]
    )
    return reg


class TestMarketRegimeDetectionAndConditionalStudy(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = os.path.join(self._tmp.name, "test_regime.db")
        self.db = SignalFlowDatabase(self.db_path)
        self.candle_store = ForexCandleStore(db_path=self.db_path)
        self.repo = MarketRegimeRepository(db_path=self.db_path)
        self.registry = _build_test_registry()
        self.service = MarketRegimeService(
            db=self.db,
            candle_store=self.candle_store,
            registry=self.registry,
            repository=self.repo,
            allow_network_fetch=False,
        )

    def tearDown(self):
        self.service._executor.shutdown(wait=False)
        del self.service
        del self.repo
        del self.candle_store
        del self.db
        gc.collect()
        self._tmp.cleanup()

    def test_trend_and_range_classification(self):
        """Steady directional series yields TRENDING; sideways oscillating series yields RANGING."""
        clf = RegimeClassifier()

        trend_candles = _generate_trending_series(count=80, step_pct=0.003)
        trend_tl, trend_bars = clf.build_timeline(trend_candles, "EURUSD", "Euro / US Dollar", "FOREX", "24x5", "1h")
        self.assertEqual(trend_tl.status, "completed")
        self.assertGreater(trend_tl.classified_bar_count, 30)
        # Sustained strong upward drift drives high ADX and efficiency ratio -> TRENDING dominates
        trend_pct = next(d.pct_time for d in trend_tl.distribution if d.regime == "TRENDING")
        self.assertGreater(trend_pct, 60.0)
        self.assertEqual(trend_bars[-1].regime, "TRENDING")

        range_candles = _generate_ranging_series(count=90, spread=0.003)
        range_tl, range_bars = clf.build_timeline(range_candles, "EURUSD", "Euro / US Dollar", "FOREX", "24x5", "1h")
        self.assertEqual(range_tl.status, "completed")
        range_pct = next(d.pct_time for d in range_tl.distribution if d.regime == "RANGING")
        self.assertGreater(range_pct, 70.0)
        self.assertEqual(range_bars[-1].regime, "RANGING")

    def test_high_and_low_volatility_and_precedence_mutually_exclusive(self):
        """
        Tests HIGH_VOLATILITY on volatility expansion shock, LOW_VOLATILITY on compression,
        and precedence rule where HIGH_VOLATILITY overrides TRENDING when both thresholds trigger.
        """
        clf = RegimeClassifier()
        t0 = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)

        # Baseline 70 moderate bars -> 20 tight compression bars -> 15 explosive shock bars
        candles = []
        price = 1.1000
        for i in range(70):
            o = price
            c = o + (0.0010 if i % 2 == 0 else -0.0009)
            h = max(o, c) + 0.0012
            l = min(o, c) - 0.0012
            candles.append(_make_candle("EURUSD", "1h", t0 + timedelta(hours=i), o, h, l, c))
            price = c

        # Volatility compression phase (bars 70..89): very tiny 0.00015 bars
        for i in range(70, 90):
            o = price
            c = o + (0.0001 if i % 2 == 0 else -0.0001)
            h = max(o, c) + 0.00015
            l = min(o, c) - 0.00015
            candles.append(_make_candle("EURUSD", "1h", t0 + timedelta(hours=i), o, h, l, c))
            price = c

        # Explosive shock + directional surge (bars 90..104): 2% swings per bar
        for i in range(90, 105):
            o = price
            c = o * 1.015
            h = c * 1.008
            l = o * 0.992
            candles.append(_make_candle("EURUSD", "1h", t0 + timedelta(hours=i), o, h, l, c))
            price = c

        tl, bars = clf.build_timeline(candles, "EURUSD", "Euro / US Dollar", "FOREX", "24x5", "1h")
        self.assertEqual(tl.status, "completed")
        # Compression tail (around bar idx ~85) should classify LOW_VOLATILITY
        low_bars = [b for b in bars if "2026-10-04T1" in b.timestamp and b.regime == "LOW_VOLATILITY"]
        self.assertGreater(len(low_bars), 0)
        # Shock phase at end should classify HIGH_VOLATILITY
        self.assertEqual(bars[-1].regime, "HIGH_VOLATILITY")
        # Mutually exclusive coverage: percentages sum ~100%
        total_pct = sum(d.pct_time for d in tl.distribution)
        self.assertAlmostEqual(total_pct, 100.0, delta=0.2)
        self.assertGreater(tl.total_transitions, 0)

        # Direct precedence unit verification: both HIGH_VOL and TRENDING thresholds true -> HIGH_VOLATILITY wins
        feat_both = RegimeFeatures(
            timestamp="2026-10-05T00:00:00Z",
            bar_close_timestamp="2026-10-05T01:00:00Z",
            adx=42.0,
            atr_norm=0.02,
            efficiency_ratio=0.75,
            ma_slope_norm=0.005,
            vol_percentile=0.92,
            vol_ratio_to_median=2.1,
        )
        reg, rule = classify_regime_bar(feat_both, RegimeConfig())
        self.assertEqual(reg, "HIGH_VOLATILITY")
        self.assertIn("precedence_1_high_vol", rule)

    def test_missing_incomplete_candles_and_insufficient_history(self):
        """Incomplete bars and sparse histories are safely skipped/flagged without fabrication."""
        t0 = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
        # Only 15 bars + incomplete + bad price
        short = _generate_trending_series(start=t0, count=15)
        short.append(_make_candle("EURUSD", "1h", t0 + timedelta(hours=15), 1.0, 1.1, 0.9, 1.05, is_complete=False))
        short.append(
            ForexCandle(
                symbol="EURUSD",
                timeframe="1h",
                timestamp=(t0 + timedelta(hours=16)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                open=-1.0,
                high=1.0,
                low=-2.0,
                close=-0.5,
                is_complete=True,
                provider="synthetic",
            )
        )
        clf = RegimeClassifier()
        tl, bars = clf.build_timeline(short, "EURUSD", "Euro / US Dollar", "FOREX", "24x5", "1h")
        self.assertEqual(tl.status, "insufficient_data")
        self.assertEqual(tl.classified_bar_count, 0)
        self.assertIsNone(tl.current_regime)
        self.assertEqual(bars, [])
        self.assertGreaterEqual(tl.incomplete_skipped, 2)
        self.assertTrue(any("Insufficient 1h candle history" in w for w in tl.data_warnings))

    def test_causal_features_zero_lookahead_and_intraday_bar_close_guard(self):
        """
        Mutating candles AFTER timestamp T must never change features at or before T.
        Moreover, news arriving inside a forming 1h bar [12:00, 13:00) at 12:30 MUST only
        see the completed 11:00 bar (closing at 12:00), never the 12:00 bar!
        """
        base_candles = _generate_trending_series(count=60, step_pct=0.002)
        mutated_candles = list(base_candles)
        # Wildly shock candle #55..#59 in the future
        for idx in range(50, 60):
            c = mutated_candles[idx]
            mutated_candles[idx] = _make_candle(
                c.symbol,
                c.timeframe,
                parse_utc_timestamp(c.timestamp),
                c.open,
                c.close * 1.15,
                c.low * 0.85,
                c.close * 1.10,
            )

        feat_a, _, _ = compute_causal_regime_features(base_candles, timeframe="1h", asset_class="FOREX")
        feat_b, _, _ = compute_causal_regime_features(mutated_candles, timeframe="1h", asset_class="FOREX")
        for i in range(50):
            self.assertEqual(feat_a[i][2], feat_b[i][2])

        # Verify intra-bar guard on bar closing timestamp
        clf = RegimeClassifier()
        _, bars = clf.build_timeline(mutated_candles, "EURUSD", "Euro / US Dollar", "FOREX", "24x5", "1h")
        close_dts = [parse_utc_timestamp(b.bar_close_timestamp) for b in bars]
        # Bar index i=49 opens at base + 49h, closes at base + 50h.
        # Bar index i=50 (mutated!) opens at base + 50h, closes at base + 51h.
        # Event at base + 50h + 30m occurs WHILE bar #50 is still forming -> MUST use bar #49!
        t_event = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc) + timedelta(hours=50, minutes=30)
        assoc = associate_event_to_pre_event_regime(t_event, bars, close_dts)
        self.assertEqual(assoc["regime_status"], "valid")
        self.assertEqual(
            assoc["regime_bar_timestamp"],
            (datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc) + timedelta(hours=49)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        self.assertEqual(assoc["pre_event_regime"], "TRENDING")

    def test_instrument_specific_equity_calendar_and_universe_enforcement(self):
        """
        NVDA daily ('1D') bars close at 16:00 America/New_York (~21:00 UTC in standard time),
        while EURUSD 24x5 daily bars close at 17:00 ET (~22:00 UTC); unsupported symbols reject cleanly.
        """
        t0 = datetime(2026, 11, 10, 0, 0, tzinfo=timezone.utc)
        nvda_daily = _generate_trending_series(symbol="NVDA", timeframe="1D", start=t0, count=50, step_pct=0.004)
        # Fix daily timestamps sequentially by days
        nvda_daily = [
            _make_candle("NVDA", "1D", t0 + timedelta(days=i), c.open, c.high, c.low, c.close)
            for i, c in enumerate(nvda_daily)
        ]
        feat_nvda, _, _ = compute_causal_regime_features(nvda_daily, timeframe="1D", asset_class="EQUITY")
        last_close = feat_nvda[-1][1]
        # November 2026 is EST (-05:00), so 16:00 ET == 21:00 UTC
        self.assertEqual(last_close.hour, 21)

        with self.assertRaises(ValueError):
            self.service.get_current_regime("DOGEUSD", timeframe="1h")

    def test_idempotent_timeline_persistence_and_non_destructive_storage(self):
        """Repeated recalculation updates snapshot & replaces intervals cleanly without duplicates."""
        candles = _generate_trending_series(count=75, step_pct=0.002)
        self.candle_store.save_candles(candles)
        sig_id = self.db.insert_signal(
            headline="Original user signal preserved",
            publisher="Reuters",
            decider_sentiment="Bullish",
            decider_confidence=0.85,
            policy_action="ACCEPT",
            policy_reason="Passed Gatekeeper",
            published_at="2026-10-03T10:00:00Z",
        )
        self.assertGreater(sig_id, 0)

        tl1 = self.service.get_timeline("EURUSD", timeframe="1h", recalculate=True)
        tl2 = self.service.get_timeline("EURUSD", timeframe="1h", recalculate=True)
        self.assertEqual(len(tl1["intervals"]), len(tl2["intervals"]))
        self.assertEqual(tl1["classified_bar_count"], tl2["classified_bar_count"])
        with self.db._get_connection() as conn:
            sig_cnt = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
            iv_cnt = conn.execute(
                "SELECT COUNT(*) FROM market_regime_intervals WHERE symbol = 'EURUSD' AND timeframe = '1h'"
            ).fetchone()[0]
        self.assertEqual(sig_cnt, 1)
        self.assertEqual(iv_cnt, len(tl2["intervals"]))

    def test_conditional_event_study_overlapping_clusters_holm_and_neutral_baseline(self):
        """
        Tests full Conditional Analysis pipeline:
          - Deduplicates syndicated duplicate headlines (primary_only inference)
          - Collapses overlapping windows into independent symbol-time clusters
          - Treats Neutral strictly as non_directional_baseline
          - Never mixes horizons in conditional_matrix / regime_summaries
          - Applies Holm-Bonferroni correction cleanly
        """
        t0 = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
        # Positive trend with realistic bar-to-bar return dispersion so variance > 0 for t-tests
        candles = []
        px = 1.0500
        for idx in range(220):
            ts = t0 + timedelta(hours=idx)
            ret = 0.0014 + (0.0005 if idx % 3 == 0 else (-0.0003 if idx % 3 == 1 else 0.0001))
            o = px
            c = o * (1.0 + ret)
            h = max(o, c) * 1.0005
            l = min(o, c) * 0.9996
            candles.append(_make_candle("EURUSD", "1h", ts, o, h, l, c))
            px = c
        self.candle_store.save_candles(candles)

        def _add_signal(headline: str, sentiment: str, conf: float, publisher: str, pub_iso: str):
            sid = self.db.insert_signal(
                headline=headline,
                publisher=publisher,
                decider_sentiment=sentiment,
                decider_confidence=conf,
                policy_action="ACCEPT",
                policy_reason="Passed Gatekeeper",
                published_at=pub_iso,
            )
            with self.db._get_connection() as conn:
                conn.execute(
                    "UPDATE signals SET affected_instruments_json = ? WHERE id = ?",
                    (json.dumps([{"symbol": "EURUSD", "asset_class": "FOREX", "relevance": 1.0}]), sid),
                )
                conn.commit()

        distinct_topics = [
            "Eurozone industrial manufacturing expands briskly",
            "German services Purchasing Managers index rebounds",
            "ECB chief economist highlights resilient wage growth",
            "European retail consumption accelerates unexpectedly",
            "French sovereign auction attracts heavy foreign demand",
            "Euro area trade surplus widens sharply this quarter",
            "Italian export orders surprise consensus positively",
            "Core inflation trajectory moderates toward target",
            "Spanish employment gains exceed quarterly forecasts",
            "Brussels announces fiscal investment package update",
            "Dutch wholesale trade volume hits multi month peak",
            "European banking liquidity buffers remain robust",
        ]
        # Insert 12 primary Bullish events + 1 syndicated duplicate + 2 Neutral baseline events after warmup (hour 45+)
        for i, topic in enumerate(distinct_topics):
            ev_dt = t0 + timedelta(hours=50 + i * 10)
            _add_signal(
                headline=topic,
                sentiment="Bullish",
                conf=0.88,
                publisher="Reuters",
                pub_iso=ev_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        # Syndicated near-duplicate within 1h of event #0 -> tagged is_primary_in_group=False
        dup_dt = t0 + timedelta(hours=51)
        _add_signal(
            headline=distinct_topics[0],
            sentiment="Bullish",
            conf=0.84,
            publisher="Syndicated Wire",
            pub_iso=dup_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        neutral_topics = [
            "Central bank statistical bulletin scheduled tomorrow",
            "European treasury bond auction calendar released",
        ]
        # Neutral baseline events
        for j, topic in enumerate(neutral_topics):
            n_dt = t0 + timedelta(hours=180 + j * 10)
            _add_signal(
                headline=topic,
                sentiment="Neutral",
                conf=0.72,
                publisher="ECB",
                pub_iso=n_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )

        cfg = ConditionalAnalysisConfig(
            symbols=["EURUSD"],
            windows=["15m", "1h"],  # 15m has no stored 15m candles; 1h has full candles -> missing_data tracked separately!
            regime_timeframe="1h",
            benchmark_methodology="category_benchmark",
            deduplicate_events=True,
        )
        run = self.service.run_conditional_analysis(cfg, async_mode=False)
        self.assertEqual(run.status, "completed")
        # 14 independent headlines (12 Bullish + 2 Neutral), 15 raw including duplicate
        self.assertEqual(run.universe_coverage["raw_matched_events"], 15)
        self.assertEqual(run.universe_coverage["independent_events"], 14)

        # Cross-regime matrix evaluates canonical '1h' horizon only (never 2x across 15m + 1h)
        bull_trend = next((r for r in run.conditional_matrix if r.slice_key == "TRENDING|Bullish"), None)
        self.assertIsNotNone(bull_trend)
        self.assertEqual(bull_trend.independent_events, 12)
        self.assertEqual(bull_trend.valid_observations, 12)
        self.assertIsNotNone(bull_trend.holm_adjusted_p_value)

        neutral_row = next((r for r in run.conditional_matrix if r.sentiment == "Neutral"), None)
        self.assertIsNotNone(neutral_row)
        self.assertEqual(neutral_row.conclusion_tier, "non_directional_baseline")
        self.assertIsNone(neutral_row.directional_accuracy)

        # Verify Holm-Bonferroni correction across multiple ConditionalEventObservations directly
        obs_list = []
        for idx in range(12):
            ts = (t0 + timedelta(days=idx)).strftime("%Y-%m-%dT%H:%M:%SZ")
            ar_val = 0.004 + 0.001 * (idx % 3)
            obs_list.append(
                ConditionalEventObservation(
                    event_key=f"syn:{idx}:1h",
                    signal_id=900 + idx,
                    canonical_symbol="EURUSD",
                    asset_class="FOREX",
                    headline=f"Synthetic #{idx}",
                    sentiment="Bullish",
                    confidence=0.9,
                    confidence_bucket="0.90-1.00",
                    publisher="Test",
                    event_group_id=f"g:{idx}",
                    is_primary_in_group=True,
                    published_timestamp=ts,
                    event_timestamp=ts,
                    timestamp_source="published_iso",
                    event_window="1h",
                    candle_timeframe="1h",
                    pre_event_regime="TRENDING",
                    entry_timestamp=ts,
                    exit_timestamp=(t0 + timedelta(days=idx, hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    actual_return=ar_val,
                    benchmark_return=0.0,
                    abnormal_return=ar_val,
                    direction_correct=True,
                    false_positive=False,
                    data_status="valid",
                )
            )
        analyzed = ConditionalRegimeAnalyzer.analyze(obs_list)
        self.assertEqual(analyzed["regime_summaries"][0].regime, "TRENDING")
        self.assertTrue(analyzed["regime_summaries"][0].is_statistically_significant)

    def test_empty_database_and_api_validation(self):
        """Empty database returns clean uninitialized responses and API validates bad inputs cleanly."""
        empty_ov = self.service.get_conditional_overview()
        self.assertFalse(empty_ov["has_run"])
        self.assertEqual(empty_ov["status"], "uninitialized")
        empty_ev = self.service.get_conditional_events()
        self.assertEqual(empty_ev["count"], 0)

        with patch.object(api, "market_regime_service", self.service):
            # Unsupported instrument raises HTTP 404 on GET and 400 on POST
            with self.assertRaises(HTTPException) as ctx_404:
                api.get_market_regime_current(symbol="FAKECOIN")
            self.assertEqual(ctx_404.exception.status_code, 404)

            with self.assertRaises(HTTPException) as ctx_tf:
                api.get_market_regime_timeline(symbol="EURUSD", timeframe="2m")
            self.assertEqual(ctx_tf.exception.status_code, 404)

            with self.assertRaises(HTTPException) as ctx_reg:
                api.get_market_regime_conditional_overview(regime="INVALID_REGIME")
            self.assertEqual(ctx_reg.exception.status_code, 404)

            with self.assertRaises(HTTPException) as ctx_post:
                api.post_market_regime_conditional_run(
                    api.RunConditionalRegimeRequest(symbols=["FAKECOIN"], async_mode=False)
                )
            self.assertEqual(ctx_post.exception.status_code, 400)

            dist_res = api.get_market_regime_distribution(timeframe="1h")
            self.assertEqual(dist_res["scope"], "universe")
            self.assertEqual(dist_res["active_universe_count"], len(self.registry.get_all_supported_symbols()))

            run_resp = api.post_market_regime_conditional_run(
                api.RunConditionalRegimeRequest(symbols=["EURUSD"], async_mode=False)
            )
            self.assertEqual(run_resp["status"], "completed")
            runs_list = api.get_market_regime_conditional_runs(limit=5)
            self.assertEqual(runs_list["count"], 1)


if __name__ == "__main__":
    unittest.main()
