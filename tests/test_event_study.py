"""
SignalFlow AI - Unit & Integration Tests for Historical News Event Study Engine
Uses deterministic, clearly labelled synthetic fixtures inside isolated SQLite
databases (':memory:' / TemporaryDirectory) to validate quantitative math,
benchmark alignment, session/holiday rules, look-ahead prevention, clustering,
significance guards, universe enforcement, and FastAPI routes.
"""

from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch
from fastapi import HTTPException

from api import (
    RunEventStudyRequest,
    get_event_study_by_instrument,
    get_event_study_events,
    get_event_study_overview,
    get_event_study_performance,
    get_event_study_run_status,
    post_event_study_run,
)
from src.database import SignalFlowDatabase
from src.event_study import (
    BenchmarkBar,
    EventReturnsCalculator,
    EventStudyAnalyzer,
    EventStudyBenchmarkProvider,
    EventStudyBuilder,
    EventStudyRepository,
    EventStudyRunConfig,
    EventStudyService,
    NormalizedNewsEvent,
    apply_holm_bonferroni_summaries,
    compute_statistical_summary,
    parse_publication_timestamp,
)
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.market_universe.models import UniverseInstrument
from src.market_universe.registry import MarketUniverseRegistry


def _synth_registry() -> MarketUniverseRegistry:
    reg = MarketUniverseRegistry()
    reg.update_dynamic_equities(
        [
            UniverseInstrument(
                symbol="AAPL",
                display_name="Apple Inc.",
                asset_class="EQUITY",
                exchange="NASDAQ",
                exchange_symbol="AAPL",
                quote_currency="USD",
                company_name="Apple Inc.",
                aliases=["AAPL", "Apple"],
                is_active=True,
                is_fixed=False,
                provider_symbols={"canonical": "AAPL", "yahoo": "AAPL", "twelvedata": "AAPL"},
                market_cap=5_000_000_000_000.0,
                rank=1,
                trading_calendar="US_EQUITY",
            )
        ]
    )
    return reg


def _make_candles(
    symbol: str,
    timeframe: str,
    start_dt: datetime,
    closes: list[float],
    step_minutes: int = 60,
    incomplete_indices: set[int] | None = None,
) -> list[ForexCandle]:
    inc = incomplete_indices or set()
    out: list[ForexCandle] = []
    for i, px in enumerate(closes):
        ts = (start_dt + timedelta(minutes=i * step_minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.append(
            ForexCandle(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=ts,
                open=px,
                high=px * 1.001,
                low=px * 0.999,
                close=px,
                volume=1000.0,
                is_complete=(i not in inc),
                provider="synthetic_test_fixture",
            )
        )
    return out


class TestEventStudyEngine(unittest.TestCase):
    def test_exact_returns_abnormal_returns_and_category_benchmarks(self):
        """Verifies exact R_asset, R_benchmark, AR=R_asset-R_benchmark & equity vs FX benchmark isolation."""
        calc = EventReturnsCalculator()
        t0 = datetime(2026, 11, 16, 15, 0, tzinfo=timezone.utc)  # Monday 10:00 ET (US cash session)
        # Event at 15:30 UTC -> first bar strictly after is 16:00 (idx 1, entry=100), exit at 17:00 (idx 2, exit=105)
        candles_aapl = _make_candles("AAPL", "1h", t0, [99.0, 100.0, 105.0, 104.0], step_minutes=60)
        bench_spy = [
            BenchmarkBar("SPY", "1h", "2026-11-16T15:00:00Z", 500.0, "synthetic_test", "2026-11-16T15:00:00Z"),
            BenchmarkBar("SPY", "1h", "2026-11-16T16:00:00Z", 500.0, "synthetic_test", "2026-11-16T16:00:00Z"),
            BenchmarkBar("SPY", "1h", "2026-11-16T17:00:00Z", 510.0, "synthetic_test", "2026-11-16T17:00:00Z"),
        ]
        ev = NormalizedNewsEvent(
            signal_id=101,
            canonical_symbol="AAPL",
            asset_class="EQUITY",
            headline="Synthetic test: Apple unveils AI silicon roadmap",
            sentiment="Bullish",
            original_sentiment="Bullish",
            confidence=0.92,
            confidence_bucket="0.90-1.00",
            published_timestamp="2026-11-16T15:30:00Z",
            event_timestamp="2026-11-16T15:30:00Z",
            publisher="Test Wire",
            event_group_id="AAPL:grp1",
        )
        obs = calc.compute_observation(
            event=ev,
            window="1h",
            candles=candles_aapl,
            benchmark_symbol="SPY",
            benchmark_bars=bench_spy,
            methodology="category_benchmark",
        )
        # R_asset = 105/100 - 1 = 0.05; R_bench = 510/500 - 1 = 0.02; AR = 0.03
        self.assertEqual(obs.data_status, "valid")
        self.assertEqual(obs.entry_timestamp, "2026-11-16T16:00:00Z")
        self.assertEqual(obs.exit_timestamp, "2026-11-16T17:00:00Z")
        self.assertAlmostEqual(obs.actual_return, 0.05, places=6)
        self.assertAlmostEqual(obs.benchmark_return, 0.02, places=6)
        self.assertAlmostEqual(obs.abnormal_return, 0.03, places=6)
        self.assertTrue(obs.direction_correct)
        self.assertFalse(obs.false_positive)

        # Ensure FX & Metal benchmark specs do NOT use equity benchmarks
        fx_spec = EventStudyBenchmarkProvider.get_benchmark_spec("FOREX")
        metal_spec = EventStudyBenchmarkProvider.get_benchmark_spec("METAL")
        self.assertNotEqual(fx_spec["benchmark_symbol"], "SPY")
        self.assertNotEqual(metal_spec["benchmark_symbol"], "SPY")
        self.assertTrue(fx_spec["invert_price"])

    def test_lookahead_bias_prevention_and_market_model_strictly_pre_event(self):
        """Pre-event bar closes at/before event_dt are never used as entry; OLS fits strictly pre-event."""
        calc = EventReturnsCalculator()
        start = datetime(2026, 11, 10, 0, 0, tzinfo=timezone.utc)
        # 30 hourly bars: indices 0..24 pre-event; event at idx=24 timestamp exact -> entry MUST be idx=25!
        prices = [1.10 + 0.0005 * i for i in range(30)]
        bench_prices = [1.00 + 0.0002 * i for i in range(30)]
        candles = _make_candles("EURUSD", "1h", start, prices, step_minutes=60)
        bench = [
            BenchmarkBar("DX-Y.NYB_INV", "1h", c.timestamp, bp, "synthetic_test", c.timestamp)
            for c, bp in zip(candles, bench_prices)
        ]
        ev_ts = candles[24].timestamp
        ev = NormalizedNewsEvent(
            signal_id=201,
            canonical_symbol="EURUSD",
            asset_class="FOREX",
            headline="Synthetic test: ECB policy commentary",
            sentiment="Bullish",
            original_sentiment="Bullish",
            confidence=0.84,
            confidence_bucket="0.80-0.90",
            published_timestamp=ev_ts,
            event_timestamp=ev_ts,
            publisher="Test Wire",
            event_group_id="EURUSD:grp_mm",
        )
        obs = calc.compute_observation(
            event=ev,
            window="1h",
            candles=candles,
            benchmark_symbol="DX-Y.NYB_INV",
            benchmark_bars=bench,
            methodology="market_model_ols",
        )
        self.assertEqual(obs.data_status, "valid")
        self.assertEqual(obs.entry_timestamp, candles[25].timestamp)
        self.assertGreater(obs.entry_timestamp, ev_ts)
        self.assertIsNotNone(obs.market_model_alpha)
        self.assertIsNotNone(obs.market_model_beta)

    def test_missing_candles_weekend_and_market_session_rules(self):
        """Missing candles yield None (never 0.0); weekend/after-hours map cleanly to next open."""
        calc = EventReturnsCalculator()
        # Saturday event -> next open Monday 14:30 UTC (after weekend gap < 4 days)
        mon_open = datetime(2026, 11, 16, 14, 30, tzinfo=timezone.utc)
        candles = _make_candles("AAPL", "1h", mon_open, [200.0, 202.0], step_minutes=60)
        bench = [
            BenchmarkBar("SPY", "1h", candles[0].timestamp, 500.0, "synthetic_test", candles[0].timestamp),
            BenchmarkBar("SPY", "1h", candles[1].timestamp, 501.0, "synthetic_test", candles[1].timestamp),
        ]
        ev_wknd = NormalizedNewsEvent(
            signal_id=301,
            canonical_symbol="AAPL",
            asset_class="EQUITY",
            headline="Synthetic test: Saturday supply chain article",
            sentiment="Bullish",
            original_sentiment="Bullish",
            confidence=0.81,
            confidence_bucket="0.80-0.90",
            published_timestamp="2026-11-14T16:00:00Z",  # Saturday
            event_timestamp="2026-11-14T16:00:00Z",
            publisher="Test Wire",
            event_group_id="AAPL:wknd",
        )
        obs = calc.compute_observation(ev_wknd, "1h", candles, "SPY", bench, "category_benchmark")
        self.assertEqual(obs.data_status, "valid")
        self.assertEqual(obs.session_status, "weekend_next_open")
        self.assertEqual(obs.entry_timestamp, candles[0].timestamp)

        # Incomplete candle skipped & missing benchmark bars -> actual/abnormal return withheld cleanly
        candles_inc = _make_candles("AAPL", "1h", mon_open, [200.0, 202.0], step_minutes=60, incomplete_indices={1})
        obs_inc = calc.compute_observation(ev_wknd, "1h", candles_inc, "SPY", bench, "category_benchmark")
        self.assertNotEqual(obs_inc.data_status, "valid")
        self.assertIsNone(obs_inc.abnormal_return)

        # Missing benchmark series never produces AR = R_asset - 0
        obs_no_bench = calc.compute_observation(ev_wknd, "1h", candles, "SPY", [], "category_benchmark")
        self.assertEqual(obs_no_bench.data_status, "missing_benchmark")
        self.assertIsNotNone(obs_no_bench.actual_return)
        self.assertIsNone(obs_no_bench.abnormal_return)

    def test_timestamp_parsing_deduplication_and_neutral_statistical_guards(self):
        """Verifies RFC-2822 publication parsing, duplicate clustering, Neutral handling & N<10 guard."""
        dt_rfc, src_rfc = parse_publication_timestamp("Sat, 21 Nov 2026 23:05:00 GMT")
        self.assertEqual(src_rfc, "published_rfc2822")
        self.assertEqual(dt_rfc.strftime("%Y-%m-%dT%H:%M:%SZ"), "2026-11-21T23:05:00Z")

        reg = _synth_registry()
        db = SignalFlowDatabase(db_path=":memory:")
        s1 = db.insert_signal(
            headline="EURUSD rallies sharply after surprise hawkish European Central Bank guidance",
            publisher="Reuters",
            decider_sentiment="Bullish",
            decider_confidence=0.88,
            policy_action="APPROVE",
            policy_reason="High conviction",
            published_at="Mon, 16 Nov 2026 10:00:00 GMT",
        )
        # Syndicated near-duplicate 2 hours later -> should cluster & mark is_primary_in_group=False
        s2 = db.insert_signal(
            headline="EURUSD rallies sharply following surprise hawkish European Central Bank guidance today",
            publisher="MarketWatch",
            decider_sentiment="Bullish",
            decider_confidence=0.86,
            policy_action="APPROVE",
            policy_reason="High conviction",
            published_at="Mon, 16 Nov 2026 12:00:00 GMT",
        )
        # Neutral event
        s3 = db.insert_signal(
            headline="EURUSD trades sideways ahead of holiday volume session",
            publisher="Bloomberg",
            decider_sentiment="Neutral",
            decider_confidence=0.72,
            policy_action="BLOCK_NEUTRAL",
            policy_reason="Neutral classification",
            published_at="Tue, 17 Nov 2026 10:00:00 GMT",
        )
        for sid in (s1, s2, s3):
            db.update_intelligence_analysis(
                signal_id=sid,
                detected_entities=[],
                affected_instruments=[{"symbol": "EURUSD", "relationship": "direct", "confidence": 0.9, "reason": "FX"}],
                currencies=["EUR", "USD"],
                economic_events=[],
                impact_score=70,
                impact_level="HIGH",
                impact_dimensions={},
                event_category="monetary_policy",
                volatility_assessment="medium",
                impact_explanation="Test",
                impact_methodology="test",
                impact_limitations=[],
            )

        builder = EventStudyBuilder(db=db, registry=reg)
        events = builder.build_events(deduplicate=True, dedup_overlap_hours=24.0)
        self.assertEqual(len(events), 3)
        self.assertEqual(sum(1 for e in events if e.is_primary_in_group), 2)
        self.assertEqual(events[0].event_group_id, events[1].event_group_id)
        self.assertTrue(events[0].is_primary_in_group)
        self.assertFalse(events[1].is_primary_in_group)

        # Build observations cleanly for small sample (N=2) + Neutral non-directional rule
        start = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)
        candles = _make_candles("EURUSD", "1h", start, [1.08 + 0.001 * i for i in range(40)], step_minutes=60)
        bench = [BenchmarkBar("DX-Y.NYB_INV", "1h", c.timestamp, 1.0, "synthetic_test", c.timestamp) for c in candles]
        calc = EventReturnsCalculator()
        obs = [calc.compute_observation(e, "1h", candles, "DX-Y.NYB_INV", bench, "category_benchmark") for e in events]

        # Neutral observation never gets direction_correct/false_positive
        neutral_obs = [o for o in obs if o.sentiment == "Neutral"][0]
        self.assertIsNone(neutral_obs.direction_correct)
        self.assertIsNone(neutral_obs.false_positive)

        # Statistical summary excludes duplicate s2 and guards against significance when N < 10
        stats = compute_statistical_summary(obs, primary_only=True)
        self.assertEqual(stats.total_matched_events, 3)
        self.assertEqual(stats.independent_events, 2)
        self.assertEqual(stats.excluded_neutral_for_direction, 1)
        self.assertFalse(stats.is_statistically_significant)
        self.assertEqual(stats.significance_status, "insufficient_sample_size")

    def test_cluster_significance_when_sufficient_independent_events(self):
        """With N >= 12 non-overlapping strong Bullish events, t-test & cluster significance validate."""
        calc = EventReturnsCalculator()
        base = datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc)
        observations = []
        for idx in range(12):
            ev_dt = base + timedelta(days=idx * 2)
            candles = _make_candles("XAUUSD", "1h", ev_dt, [2500.0, 2525.0, 2545.0 + idx * 1.5], step_minutes=60)
            bench = [BenchmarkBar("DX-Y.NYB_INV", "1h", c.timestamp, 1.0, "synthetic_test", c.timestamp) for c in candles]
            ev = NormalizedNewsEvent(
                signal_id=400 + idx,
                canonical_symbol="XAUUSD",
                asset_class="METAL",
                headline=f"Synthetic gold demand catalyst #{idx}",
                sentiment="Bullish",
                original_sentiment="Bullish",
                confidence=0.90,
                confidence_bucket="0.90-1.00",
                published_timestamp=candles[0].timestamp,
                event_timestamp=candles[0].timestamp,
                publisher="Test Wire",
                event_group_id=f"XAUUSD:cl_{idx}",
            )
            observations.append(calc.compute_observation(ev, "1h", candles, "DX-Y.NYB_INV", bench, "category_benchmark"))

        summary = compute_statistical_summary(observations, primary_only=True)
        self.assertEqual(summary.independent_events, 12)
        self.assertEqual(summary.overlapping_cluster_count, 12)
        self.assertEqual(summary.directional_accuracy, 1.0)
        self.assertEqual(summary.false_positive_rate, 0.0)
        self.assertEqual(summary.conclusion_tier, "exploratory_unadjusted_only")
        apply_holm_bonferroni_summaries([summary])
        self.assertTrue(summary.is_statistically_significant)
        self.assertTrue(summary.is_significant_holm)
        self.assertEqual(summary.conclusion_tier, "statistically_supported")

    def test_service_end_to_end_unsupported_symbol_and_api_routes(self):
        """Validates offline EventStudyService persistence, unsupported symbol rejection, and FastAPI routes."""
        reg = _synth_registry()
        db = SignalFlowDatabase(db_path=":memory:")
        store = ForexCandleStore(db_path=":memory:")
        repo = EventStudyRepository(db_path=":memory:")
        bench_prov = EventStudyBenchmarkProvider(db_path=":memory:")

        # Seed isolated signal & synthetic historical candles
        sid = db.insert_signal(
            headline="AAPL shares jump after strong quarterly hardware demand",
            publisher="Reuters",
            decider_sentiment="Bullish",
            decider_confidence=0.91,
            policy_action="APPROVE",
            policy_reason="High conviction",
            published_at="2026-11-16T15:00:00Z",
        )
        t0 = datetime(2026, 11, 16, 14, 30, tzinfo=timezone.utc)
        candles = _make_candles("AAPL", "1h", t0, [220.0, 222.0, 226.0, 228.0], step_minutes=60)
        with patch("src.forex_data.base.market_universe_registry", reg), patch(
            "src.forex_data.candle_store.market_universe_registry", reg
        ):
            store.save_candles(candles)
        bench_prov.save_benchmark_bars(
            [BenchmarkBar("SPY", "1h", c.timestamp, 500.0 + i, "synthetic_test", c.timestamp) for i, c in enumerate(candles)]
        )

        with patch("src.forex_data.base.market_universe_registry", reg), patch(
            "src.forex_data.candle_store.market_universe_registry", reg
        ):
            svc = EventStudyService(
                db=db,
                candle_store=store,
                registry=reg,
                repository=repo,
                benchmark_provider=bench_prov,
                allow_network_fetch=False,
            )
            run_res = svc.run_study(
                EventStudyRunConfig(
                    symbols=["AAPL"],
                    windows=["1h"],
                    include_inferred_tickers=True,
                    refresh_market_data=False,
                ),
                async_mode=False,
            )
        self.assertEqual(run_res.status, "completed")
        self.assertEqual(run_res.universe_coverage["independent_events"], 1)
        self.assertIn("1h", run_res.car_series)
        self.assertEqual(len(run_res.car_series["1h"]), 1)

        # Reject unsupported/removed instrument strictly
        with self.assertRaises(ValueError):
            svc.get_instrument_study("USD/JPY")
        with self.assertRaises(ValueError):
            svc.run_study(EventStudyRunConfig(symbols=["USDJPY"]))

        # Verify FastAPI route handlers reject unsupported instruments cleanly (404 / 400)
        with self.assertRaises(HTTPException) as cm_404:
            get_event_study_by_instrument(symbol="USD/JPY")
        self.assertEqual(cm_404.exception.status_code, 404)

        with self.assertRaises(HTTPException) as cm_400:
            post_event_study_run(RunEventStudyRequest(symbols=["USD/JPY"], async_mode=False))
        self.assertEqual(cm_400.exception.status_code, 400)

        with self.assertRaises(HTTPException) as cm_run_404:
            get_event_study_run_status(run_id="es_nonexistent")
        self.assertEqual(cm_run_404.exception.status_code, 404)

        # Verify GET endpoints respond cleanly
        ov = get_event_study_overview()
        self.assertIn("has_run", ov)
        ev = get_event_study_events()
        self.assertIn("events", ev)
        perf = get_event_study_performance()
        self.assertIn("status", perf)
        self.assertEqual(db.get_recent_signals(limit=10)[0]["id"], sid)

    def test_daily_date_alignment_intraday_causal_bench_and_fx_zero_drift_default(self):
        """
        Ensures daily benchmark matching aligns on exact calendar trading date despite UTC offset,
        intraday entry never borrows a pre-event benchmark bar, and FOREX defaults to zero-drift.
        """
        calc = EventReturnsCalculator()
        # Daily bars with differing UTC clock times (00:00Z equity-like offset vs 14:30Z) on exact same calendar dates
        d_bars = [
            ForexCandle("AAPL", "1D", "2026-11-16T14:30:00Z", 100.0, 101.0, 99.0, 100.0, 1000.0, True, "test"),
            ForexCandle("AAPL", "1D", "2026-11-17T14:30:00Z", 104.0, 105.0, 103.0, 104.0, 1000.0, True, "test"),
            ForexCandle("AAPL", "1D", "2026-11-18T14:30:00Z", 104.0, 106.0, 103.0, 106.0, 1000.0, True, "test"),
        ]
        # Benchmark timestamps shifted earlier in UTC (05:00Z) on the identical calendar dates
        b_bars = [
            BenchmarkBar("SPY", "1D", "2026-11-16T05:00:00Z", 500.0, "test", "2026-11-16T05:00:00Z"),
            BenchmarkBar("SPY", "1D", "2026-11-17T05:00:00Z", 505.0, "test", "2026-11-17T05:00:00Z"),
            BenchmarkBar("SPY", "1D", "2026-11-18T05:00:00Z", 510.0, "test", "2026-11-18T05:00:00Z"),
        ]
        ev = NormalizedNewsEvent(
            signal_id=601,
            canonical_symbol="AAPL",
            asset_class="EQUITY",
            headline="Synthetic daily date alignment check",
            sentiment="Bullish",
            original_sentiment="Bullish",
            confidence=0.9,
            confidence_bucket="0.90-1.00",
            published_timestamp="2026-11-16T15:00:00Z",  # Before 16:00 ET close -> Nov 16 session enters
            event_timestamp="2026-11-16T15:00:00Z",
            publisher="Test Wire",
            event_group_id="AAPL:d1",
        )
        obs_1d = calc.compute_observation(ev, "1d", d_bars, "SPY", b_bars, "category_benchmark")
        self.assertEqual(obs_1d.data_status, "valid")
        self.assertEqual(obs_1d.entry_timestamp, "2026-11-16T14:30:00Z")
        self.assertEqual(obs_1d.exit_timestamp, "2026-11-17T14:30:00Z")
        # AAPL = +4.0%, SPY = 505/500 - 1 = +1.0% -> AR = +3.0%
        self.assertAlmostEqual(obs_1d.abnormal_return, 0.03, places=6)

        # Intraday causal guard: benchmark bar at <= event_dt must NEVER be used as entry
        t0 = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc)
        c_intra = _make_candles("AAPL", "1h", t0, [100.0, 102.0, 104.0], step_minutes=60)
        # Only benchmark bars available at 14:00 (pre-event) and 16:00 (exit) when event is at 14:30!
        b_intra = [
            BenchmarkBar("SPY", "1h", "2026-11-16T14:00:00Z", 500.0, "test", "2026-11-16T14:00:00Z"),
            BenchmarkBar("SPY", "1h", "2026-11-16T16:00:00Z", 502.0, "test", "2026-11-16T16:00:00Z"),
        ]
        ev_intra = ev.model_copy(update={"published_timestamp": "2026-11-16T14:30:00Z", "event_timestamp": "2026-11-16T14:30:00Z"})
        obs_no_leak = calc.compute_observation(ev_intra, "1h", c_intra, "SPY", b_intra, "category_benchmark")
        self.assertEqual(obs_no_leak.data_status, "missing_benchmark")
        self.assertIsNone(obs_no_leak.abnormal_return)

        # FOREX default category_benchmark avoids DXY mechanical overlap via ZERO_DRIFT_FX
        fx_candles = _make_candles("EURUSD", "1h", t0, [1.08, 1.09, 1.10], step_minutes=60)
        ev_fx = NormalizedNewsEvent(
            signal_id=602,
            canonical_symbol="EURUSD",
            asset_class="FOREX",
            headline="Synthetic EURUSD default zero-drift test",
            sentiment="Bullish",
            original_sentiment="Bullish",
            confidence=0.85,
            confidence_bucket="0.80-0.90",
            published_timestamp="2026-11-16T14:30:00Z",
            event_timestamp="2026-11-16T14:30:00Z",
            publisher="Test Wire",
            event_group_id="EURUSD:zd",
        )
        obs_fx = calc.compute_observation(ev_fx, "1h", fx_candles, "ZERO_DRIFT_FX", [], "category_benchmark")
        self.assertEqual(obs_fx.data_status, "valid")
        self.assertEqual(obs_fx.benchmark_symbol, "ZERO_DRIFT_FX")
        self.assertAlmostEqual(obs_fx.benchmark_return, 0.0, places=6)
        self.assertAlmostEqual(obs_fx.abnormal_return, obs_fx.actual_return, places=6)

    def test_holm_bonferroni_multiple_testing_and_no_multi_horizon_pooling(self):
        """
        Ensures multiple horizons undergo Holm-Bonferroni correction, weak p<0.05 fails Holm,
        and analyzer does not pool 5 horizons to inflate sample sizes in overall_summary/breakdowns.
        """
        from src.event_study.models import EventReturnObservation

        obs_list = []
        base = datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc)
        # 12 events across two windows: '1h' has borderline raw p ~ 0.03 (fails Holm m=2 at 0.06 > 0.05)
        # while '15m' is null noise (p ~ 0.50).
        rets_1h = [0.008, -0.002, 0.007, 0.005, -0.003, 0.006, 0.004, 0.009, -0.001, 0.005, 0.004, 0.003]
        rets_15m = [0.002, -0.003, 0.001, -0.002, 0.003, -0.001, 0.002, -0.003, 0.001, -0.001, 0.002, -0.002]
        for idx in range(12):
            ts = (base + timedelta(days=idx * 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
            for win, arr in (("15m", rets_15m), ("1h", rets_1h)):
                ar = arr[idx]
                obs_list.append(
                    EventReturnObservation(
                        event_key=f"{idx}:EURUSD:{win}:category_benchmark",
                        signal_id=700 + idx,
                        canonical_symbol="EURUSD",
                        asset_class="FOREX",
                        headline=f"Synthetic multi-window #{idx}",
                        sentiment="Bullish",
                        confidence=0.88,
                        confidence_bucket="0.80-0.90",
                        publisher="Test",
                        event_group_id=f"EURUSD:g{idx}",
                        is_primary_in_group=True,
                        published_timestamp=ts,
                        event_timestamp=ts,
                        timestamp_source="published_iso",
                        event_window=win,
                        candle_timeframe=win,
                        entry_timestamp=ts,
                        exit_timestamp=(base + timedelta(days=idx * 2, hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        actual_return=ar,
                        benchmark_return=0.0,
                        abnormal_return=ar,
                        direction_correct=ar > 0,
                        false_positive=ar <= 0,
                        data_status="valid",
                    )
                )

        result = EventStudyAnalyzer.analyze(obs_list)
        # Must NOT pool 15m + 1h into 24 pseudo-events in overall_summary or by_sentiment!
        self.assertEqual(result["overall_summary"].independent_events, 12)
        self.assertEqual(result["methodology"]["reference_horizon"], "1h")
        self.assertEqual(result["breakdowns"]["by_sentiment"][0].event_count, 12)

        # Borderline 1h (~0.025 < p < 0.05) should be downgraded by Holm-Bonferroni across m=2 horizons
        w_1h = result["window_summaries"]["1h"]
        self.assertEqual(w_1h.tests_in_family, 2)
        self.assertGreater(w_1h.holm_adjusted_p_value, w_1h.cluster_adjusted_p_value)
        if w_1h.cluster_adjusted_p_value > 0.025:
            self.assertFalse(w_1h.is_statistically_significant)
            self.assertEqual(w_1h.conclusion_tier, "exploratory_unadjusted_only")
