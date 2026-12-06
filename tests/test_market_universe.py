"""
SignalFlow AI - Comprehensive Phase 9 Tests for Centralized 24-Asset Market Universe
Covers:
  1. Fixed 4 non-stock instruments (XAUUSD, XAGUSD, EURUSD, GBPUSD)
  2. Dynamic top-20 eligible US mega-cap selection & sorting
  3. Duplicate ticker, invalid symbol, ETF/ADR/Non-US, missing market-cap rejection
  4. Stale provider response & outage fallback without fabricated data
  5. Dynamic stock additions/removals propagating to SmartTickerDetector
  6. Backend module consistency (DataManager, MarketService, Impact, Forecasting, Ledger, Alerts, QuantLabs, Pipeline)
  7. Non-destructive SQLite historical migration & write blocking for unsupported instruments
  8. REST API (/api/universe, /api/config, 404 blocking) without credential leakage
"""

import threading
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

import api as api_module
from api import (
    CreateAlertRuleRequest,
    create_or_update_alert_rule,
    get_active_market_universe,
    get_config,
    get_intelligence_tickers,
    get_market_quote_detail,
)
from config import config
from src.alerts.alert_engine import AlertEngine
from src.classification_service import ClassificationOutput, ClassificationService, PolicyAction
from src.database import SignalFlowDatabase
from src.evaluation.accountability import PredictionAccountabilityLedger
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.provider_factory import ForexDataManager
from src.market_impact.predictor import MarketImpactPredictor
from src.market_service import MarketTickerService
from src.market_universe import (
    DynamicStockRanker,
    MarketUniverseRegistry,
    StockRankingProvider,
    UniverseAutoRefresher,
    UniverseInstrument,
    normalize_us_exchange,
    parse_market_cap,
)
from src.models.base_model import PredictionResult
from src.pipeline import SignalFlowPipeline
from src.prediction_service import ForexPredictionService
from src.quant_labs.service import QuantLabsService
from src.rss_service import NormalizedArticle
from src.ticker_detection import InstrumentRegistry, SmartTickerDetector
from src.ticker_detection.models import AffectedInstrument


def _build_25_us_plus_ineligible_candidates():
    """Creates 22 valid US common stocks + duplicate + dual-class + ETF + ADR + non-US + missing market cap."""
    rows = [
        {"symbol": "NVDA", "name": "NVIDIA Corporation Common Stock", "market_cap": "3,626,330,000,000", "country": "United States", "exchange": "NASDAQ", "sector": "Technology"},
        {"symbol": "AAPL", "name": "Apple Inc. Common Stock", "market_cap": "5,039,250,000,000", "country": "United States", "exchange": "NASDAQ", "sector": "Technology"},
        # Dual-class GOOGL / GOOG (both valid US companies, deduplicated to primary GOOGL)
        {"symbol": "GOOGL", "name": "Alphabet Inc. Class A Common Stock", "market_cap": 3_585_150_000_000, "country": "United States", "exchange": "NASDAQ", "sector": "Technology"},
        {"symbol": "GOOG", "name": "Alphabet Inc. Class C Capital Stock", "market_cap": 3_538_950_000_000, "country": "United States", "exchange": "NASDAQ", "sector": "Technology"},
        # Ineligible items that MUST be excluded:
        {"symbol": "TSM", "name": "Taiwan Semiconductor Manufacturing Company Ltd.", "market_cap": 1_949_400_000_000, "country": "Taiwan", "exchange": "NYSE"},
        {"symbol": "SKHY", "name": "SK hynix Inc. American Depositary Shares", "market_cap": 1_024_600_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "SPY", "name": "SPDR S&P 500 ETF Trust", "market_cap": 600_000_000_000, "country": "United States", "exchange": "NYSE", "is_etf": True},
        {"symbol": "VFIAX", "name": "Vanguard 500 Index Mutual Fund", "market_cap": 500_000_000_000, "country": "United States", "is_fund": True},
        {"symbol": "BADMCAP", "name": "Missing Cap Corp Common Stock", "market_cap": None, "country": "United States"},
        {"symbol": "AAPL", "name": "Apple Inc. Duplicate Row", "market_cap": 1_000_000_000, "country": "United States"},  # Duplicate ticker
        {"symbol": "BAD$SYM", "name": "Invalid Symbol Corp", "market_cap": 9_000_000_000_000, "country": "United States"},
        # Remaining valid US Mega Caps (#4 through #22)
        {"symbol": "MSFT", "name": "Microsoft Corporation Common Stock", "market_cap": 3_468_550_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "AMZN", "name": "Amazon.com Inc. Common Stock", "market_cap": 2_797_790_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "TSLA", "name": "Tesla Inc. Common Stock", "market_cap": 1_678_560_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "AVGO", "name": "Broadcom Inc. Common Stock", "market_cap": 1_642_460_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "META", "name": "Meta Platforms Inc. Class A Common Stock", "market_cap": 1_604_070_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "LLY", "name": "Eli Lilly and Company Common Stock", "market_cap": 1_308_410_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "BRK/B", "name": "Berkshire Hathaway Inc.", "market_cap": 1_267_810_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "WMT", "name": "Walmart Inc. Common Stock", "market_cap": 997_810_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "MU", "name": "Micron Technology Inc. Common Stock", "market_cap": 861_800_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "JPM", "name": "JP Morgan Chase & Co. Common Stock", "market_cap": 852_300_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "AMD", "name": "Advanced Micro Devices Inc. Common Stock", "market_cap": 812_080_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "V", "name": "Visa Inc.", "market_cap": 775_560_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "XOM", "name": "ExxonMobil Corporation Common Stock", "market_cap": 658_220_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "JNJ", "name": "Johnson & Johnson Common Stock", "market_cap": 636_250_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "MA", "name": "Mastercard Incorporated Common Stock", "market_cap": 580_870_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "ABBV", "name": "AbbVie Inc. Common Stock", "market_cap": 504_800_000_000, "country": "United States", "exchange": "NYSE"},
        {"symbol": "COST", "name": "Costco Wholesale Corporation Common Stock", "market_cap": 485_440_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "PLTR", "name": "Palantir Technologies Inc. Class A Common Stock", "market_cap": 437_760_000_000, "country": "United States", "exchange": "NASDAQ"},
        {"symbol": "CSCO", "name": "Cisco Systems Inc. Common Stock", "market_cap": 430_040_000_000, "country": "United States", "exchange": "NASDAQ"},
    ]
    return rows


class _MockRankingProvider(StockRankingProvider):
    def __init__(self, rows_fn):
        self._rows_fn = rows_fn

    @property
    def provider_name(self) -> str:
        return "mock_provider"

    def fetch_us_equity_candidates(self):
        return self._rows_fn()


class TestMarketUniverseStandardization(unittest.TestCase):
    def test_fixed_four_non_stock_instruments_only(self):
        reg = MarketUniverseRegistry()
        fixed = reg.get_fixed_instruments()
        self.assertEqual([i.symbol for i in fixed], ["XAUUSD", "XAGUSD", "EURUSD", "GBPUSD"])
        self.assertEqual(fixed[0].asset_class, "METAL")
        self.assertEqual(fixed[1].asset_class, "METAL")
        self.assertEqual(fixed[2].asset_class, "FOREX")
        self.assertEqual(fixed[3].asset_class, "FOREX")
        self.assertFalse(reg.is_supported("USD/JPY"))
        self.assertFalse(reg.is_supported("USDJPY"))
        self.assertEqual(reg.get_provider_symbol("XAUUSD", "yahoo"), "GC=F")
        self.assertEqual(reg.get_provider_symbol("XAGUSD", "yahoo"), "SI=F")
        self.assertEqual(reg.get_provider_symbol("EURUSD", "twelvedata"), "EUR/USD")

    def test_dynamic_top_20_selection_filtering_and_sorting(self):
        reg = MarketUniverseRegistry()
        prov = _MockRankingProvider(_build_25_us_plus_ineligible_candidates)
        ranker = DynamicStockRanker(registry=reg, db_path=":memory:", provider=prov)
        status = ranker.refresh_universe(force=True)

        self.assertEqual(status.refresh_status, "fresh")
        self.assertFalse(status.is_stale)
        self.assertEqual(status.fixed_count, 4)
        self.assertEqual(status.stock_count, 20)
        self.assertEqual(status.total_count, 24)

        equities = reg.get_equity_instruments()
        self.assertEqual(len(equities), 20)
        # Verify strictly descending market-cap order (#1 AAPL -> #2 NVDA -> #3 GOOGL ...)
        caps = [e.market_cap for e in equities]
        self.assertEqual(caps, sorted(caps, reverse=True))
        self.assertEqual(equities[0].symbol, "AAPL")
        self.assertEqual(equities[1].symbol, "NVDA")
        self.assertEqual(equities[2].symbol, "GOOGL")

        # Verify exclusions & normalizations
        eq_syms = {e.symbol for e in equities}
        self.assertIn("BRK-B", eq_syms)
        self.assertEqual(reg.get_provider_symbol("BRK-B", "twelvedata"), "BRK.B")
        self.assertEqual(reg.get_provider_symbol("BRK-B", "yahoo"), "BRK-B")
        self.assertNotIn("GOOG", eq_syms)  # Dual-class deduplicated
        self.assertNotIn("TSM", eq_syms)   # Non-US excluded
        self.assertNotIn("SKHY", eq_syms)  # ADR excluded
        self.assertNotIn("SPY", eq_syms)   # ETF excluded
        self.assertNotIn("VFIAX", eq_syms) # Fund excluded
        self.assertNotIn("BADMCAP", eq_syms)
        self.assertNotIn("PLTR", eq_syms)  # #21 excluded when max_stocks=20

    def test_provider_outage_retains_cached_universe_and_never_fabricates(self):
        reg = MarketUniverseRegistry()
        failing_state = {"fail": False}

        def _fetch():
            if failing_state["fail"]:
                raise RuntimeError("Upstream screener HTTP 503")
            return _build_25_us_plus_ineligible_candidates()

        ranker = DynamicStockRanker(
            registry=reg,
            db_path=":memory:",
            provider=_MockRankingProvider(_fetch),
        )
        ok_status = ranker.refresh_universe(force=True)
        self.assertEqual(ok_status.stock_count, 20)

        # Simulate outage -> preserves 20 valid cached stocks and sets stale status
        failing_state["fail"] = True
        fail_status = ranker.refresh_universe(force=True)
        self.assertEqual(fail_status.refresh_status, "stale")
        self.assertTrue(fail_status.is_stale)
        self.assertIn("503", fail_status.error_message or "")
        self.assertEqual(len(reg.get_equity_instruments()), 20)

        # Fresh empty DB + outage -> never invents fake 20 companies
        empty_reg = MarketUniverseRegistry()
        empty_ranker = DynamicStockRanker(
            registry=empty_reg,
            db_path=":memory:",
            provider=_MockRankingProvider(lambda: (_ for _ in ()).throw(RuntimeError("Offline"))),
        )
        cold_fail = empty_ranker.refresh_universe(force=True)
        self.assertEqual(cold_fail.refresh_status, "failed")
        self.assertEqual(cold_fail.stock_count, 0)
        self.assertEqual(len(empty_reg.get_all_instruments()), 4)

    def test_dynamic_stock_addition_and_removal_in_ticker_detector(self):
        reg = MarketUniverseRegistry()
        detector = SmartTickerDetector(registry=InstrumentRegistry(universe_registry=reg))

        reg.update_dynamic_equities([
            UniverseInstrument(symbol="AAPL", display_name="Apple Inc.", asset_class="EQUITY", exchange="NASDAQ", company_name="Apple Inc.", aliases=["AAPL", "Apple Inc.", "Apple"], rank=1, market_cap=4.0e12),
        ])
        r1 = detector.detect("Apple shares surge after record Q4 earnings")
        self.assertIn("AAPL", [i.symbol for i in r1.affected_instruments])

        # Replace dynamic universe -> AAPL removed, ORCL added
        reg.update_dynamic_equities([
            UniverseInstrument(symbol="ORCL", display_name="Oracle Corporation", asset_class="EQUITY", exchange="NYSE", company_name="Oracle Corporation", aliases=["ORCL", "Oracle Corporation", "Oracle"], rank=1, market_cap=5.0e11),
        ])
        r2 = detector.detect("Apple shares surge after record Q4 earnings")
        self.assertNotIn("AAPL", [i.symbol for i in r2.affected_instruments])
        r3 = detector.detect("Oracle Corporation announces cloud revenue expansion")
        self.assertIn("ORCL", [i.symbol for i in r3.affected_instruments])

    def test_pipeline_impact_ledger_alerts_reject_unsupported_instruments(self):
        # 1. Pipeline strictly filters out Gemini hallucinations outside active universe
        mock_clf = MagicMock(spec=ClassificationService)
        mock_clf.classify_headline.return_value = ClassificationOutput(
            headline="EURUSD jumps while Federal Reserve signals easing",
            decision="Bullish",
            confidence=0.92,
            probabilities={"Bullish": 0.92},
            policy_action=PolicyAction.APPROVE,
            policy_reason="High conviction",
            decider_latency_ms=5.0,
            model_id="test",
            requires_review=False,
        )
        mock_gem = MagicMock()
        mock_gem.analyze_headline.return_value = MagicMock(
            model_id="test",
            status="success",
            latency_ms=10.0,
            input_tokens=10,
            output_tokens=10,
            total_tokens=20,
            estimated_cost_usd=0.0,
            analysis=MagicMock(
                event_summary="EURUSD macro event summary",
                reported_facts=[],
                transmission_mechanism="Rate path",
                affected_assets=["EURUSD", "BTC-USD", "USD/JPY", "QQQ"],
                directional_implications="Bullish EUR",
                uncertainties_and_risks=[],
                analytical_hypotheses=[],
                catalyst_watchpoints=[],
                market_impact_horizon="1D",
                institutional_risk_level="HIGH",
                peer_impact=["GBP/USD", "AUD/USD"],
                raw_summary="summary",
            ),
        )
        db = SignalFlowDatabase(db_path=":memory:")
        pipe = SignalFlowPipeline(classification_service=mock_clf, gemini_service=mock_gem, database=db)
        art = NormalizedArticle(
            headline="EURUSD jumps while Federal Reserve signals easing",
            normalized_headline="eurusd jumps while federal reserve signals easing",
            canonical_url="https://news.example/eurusd-fed",
            publisher="Reuters",
            description="",
            published_at=datetime.now(timezone.utc).isoformat(),
            dedup_hash="h_univ_1",
            is_live=True,
        )
        res = pipe.process_article(art)
        saved = db.get_signal_by_id(res.signal_id)
        self.assertNotIn("BTC-USD", saved["affected_assets_json"])
        self.assertNotIn("QQQ", saved["affected_assets_json"])
        self.assertIn("EURUSD", saved["affected_assets_json"])

        # 2. MarketImpactPredictor rejects unsupported instruments & supports EQUITY catalysts
        predictor = MarketImpactPredictor()
        impact = predictor.predict_impact(
            headline="Apple Inc. beats Q3 earnings estimates",
            publisher="Bloomberg",
            affected_instruments=[
                AffectedInstrument(symbol="USD/JPY", relationship="direct", confidence=0.9, reason="legacy"),
            ],
        )
        self.assertEqual(impact.affected_instruments, [])

        # 3. PredictionAccountabilityLedger rejects unsupported symbols on write
        ledger = PredictionAccountabilityLedger(db_path=":memory:")
        bad_pred = PredictionResult(
            symbol="USDJPY",
            timeframe="15m",
            timestamp="2026-12-01T10:00:00Z",
            current_price=154.0,
            direction="Bullish",
            direction_probabilities={"Bullish": 0.7, "Bearish": 0.2, "Sideways": 0.1},
            confidence=0.7,
            expected_return=0.002,
            expected_return_pct=0.2,
            target_price=154.3,
            quantile_10=-0.001,
            quantile_50=0.002,
            quantile_90=0.005,
            target_price_lower=153.8,
            target_price_upper=154.7,
            model_name="test",
            is_news_aware=True,
            features_count=40,
        )
        with self.assertRaises(ValueError):
            ledger.record_prediction(bad_pred, horizon_timestamp="2026-12-01T10:15:00Z")

        # 4. Alerts reject unsupported watchlist rules
        with self.assertRaises(ValueError):
            db.save_alert_rule(name="Unsupported", condition_type="watchlist_pair", target_value="USD/JPY")

        # 5. Forecast service rejects synthetic fallback when insufficient real candles
        store = ForexCandleStore(db_path=":memory:")
        failing_mgr = ForexDataManager(store=store)
        failing_mgr.primary = MagicMock(get_historical_candles=MagicMock(side_effect=RuntimeError("offline")))
        failing_mgr.fallback = MagicMock(get_historical_candles=MagicMock(side_effect=RuntimeError("offline")))
        pred_svc = ForexPredictionService(data_manager=failing_mgr, database=db, ledger=ledger)
        with self.assertRaises(ValueError):
            pred_svc.get_live_forecast("XAGUSD", "15m")

    def test_historical_database_migration_preserves_rows_and_marks_legacy(self):
        import gc
        import os
        import sqlite3
        import tempfile

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_db = os.path.join(tmp_dir, "legacy_test.db")
            # Create pre-migration historical rows with old EUR/USD and removed USD/JPY
            conn = sqlite3.connect(tmp_db)
            conn.execute("""
                CREATE TABLE forex_candles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, timeframe TEXT, timestamp TEXT,
                    open REAL, high REAL, low REAL, close REAL, volume REAL, is_complete INTEGER,
                    provider TEXT, created_at TEXT, UNIQUE(symbol, timeframe, timestamp)
                )
            """)
            conn.execute("INSERT INTO forex_candles (symbol, timeframe, timestamp, open, high, low, close, volume, is_complete, provider, created_at) VALUES ('EUR/USD', '15m', '2026-11-01T00:00:00Z', 1.09, 1.091, 1.089, 1.0905, 10, 1, 'twelvedata', '2026-11-01')")
            conn.execute("INSERT INTO forex_candles (symbol, timeframe, timestamp, open, high, low, close, volume, is_complete, provider, created_at) VALUES ('USD/JPY', '15m', '2026-11-01T00:00:00Z', 154.0, 154.2, 153.9, 154.1, 10, 1, 'twelvedata', '2026-11-01')")
            conn.commit()
            conn.close()

            store = ForexCandleStore(db_path=tmp_db)
            conn2 = sqlite3.connect(tmp_db)
            rows = conn2.execute("SELECT symbol, is_legacy FROM forex_candles ORDER BY id ASC").fetchall()
            conn2.close()
            del store
            gc.collect()
            self.assertEqual(len(rows), 2)  # Zero historical rows deleted
            self.assertEqual(rows[0], ("EURUSD", 0))
            self.assertEqual(rows[1], ("USD/JPY", 1))  # Unsupported historical row flagged legacy

    def test_api_universe_and_security_no_credential_exposure(self):
        u_resp = get_active_market_universe(refresh=False)
        self.assertEqual(u_resp["asset_classes"], ["METAL", "FOREX", "EQUITY"])
        fixed_syms = [i["symbol"] for i in u_resp["fixed_instruments"]]
        self.assertEqual(fixed_syms, ["XAUUSD", "XAGUSD", "EURUSD", "GBPUSD"])

        cfg = get_config()
        cfg_str = str(cfg)
        if config.gemini_api_key:
            self.assertNotIn(config.gemini_api_key.strip(), cfg_str)
        if config.twelve_data_api_key:
            self.assertNotIn(config.twelve_data_api_key.strip(), cfg_str)

        with self.assertRaises(HTTPException) as cm:
            get_market_quote_detail(symbol="USD/JPY")
        self.assertEqual(cm.exception.status_code, 404)

        with self.assertRaises(HTTPException) as cm2:
            create_or_update_alert_rule(
                CreateAlertRuleRequest(
                    name="Legacy Rule",
                    condition_type="watchlist_pair",
                    target_value="USD/JPY",
                )
            )
        self.assertEqual(cm2.exception.status_code, 400)

        t_resp = get_intelligence_tickers()
        self.assertGreaterEqual(t_resp["total_supported"], 4)

    def test_auto_refresh_scheduler_startup_periodic_concurrency_failure_and_recovery(self):
        rows = _build_25_us_plus_ineligible_candidates()
        reg = MarketUniverseRegistry()
        call_events = []
        state = {"fail": False}

        def tracked_fetch():
            call_events.append(time.monotonic())
            if state["fail"]:
                raise RuntimeError("Simulated screener outage")
            return rows

        prov = _MockRankingProvider(tracked_fetch)
        ranker = DynamicStockRanker(registry=reg, db_path=":memory:", provider=prov, fallback_provider=None)
        refresher = UniverseAutoRefresher(ranker=ranker, interval_sec=0.08, enabled=True)

        self.assertTrue(refresher.start())
        self.assertTrue(refresher.is_running())
        deadline = time.monotonic() + 2.0
        while len(call_events) < 2 and time.monotonic() < deadline:
            time.sleep(0.03)
        refresher.stop()
        self.assertFalse(refresher.is_running())
        self.assertGreaterEqual(len(call_events), 2)
        self.assertEqual(len(reg.get_all_supported_symbols()), 24)

        # Simulate outage followed by recovery while preserving last valid 20 equities
        state["fail"] = True
        status_outage = ranker.refresh_universe(force=True)
        self.assertEqual(status_outage.refresh_status, "stale")
        self.assertTrue(status_outage.is_stale)
        self.assertEqual(status_outage.stock_count, 20)

        state["fail"] = False
        refresher_recovery = UniverseAutoRefresher(ranker=ranker, interval_sec=0.05, enabled=True)
        time.sleep(0.07)
        self.assertTrue(refresher_recovery.start())
        deadline = time.monotonic() + 2.0
        while reg.get_refresh_status().refresh_status != "fresh" and time.monotonic() < deadline:
            time.sleep(0.03)
        refresher_recovery.stop()
        self.assertEqual(reg.get_refresh_status().refresh_status, "fresh")
        self.assertFalse(reg.get_refresh_status().is_stale)
        self.assertEqual(reg.get_refresh_status().stock_count, 20)

    def test_concurrent_refresh_deduplication_and_nonblocking_fastapi_lifespan(self):
        rows = _build_25_us_plus_ineligible_candidates()
        reg = MarketUniverseRegistry()
        in_flight_started = threading.Event()
        release_fetch = threading.Event()
        fetch_count = 0

        def slow_fetch():
            nonlocal fetch_count
            fetch_count += 1
            in_flight_started.set()
            release_fetch.wait(timeout=1.5)
            return rows

        prov = _MockRankingProvider(slow_fetch)
        ranker = DynamicStockRanker(registry=reg, db_path=":memory:", provider=prov, fallback_provider=None)

        # 1. Start slow refresh on worker thread; second non-blocking try_refresh_if_due skips cleanly
        t1 = threading.Thread(target=lambda: ranker.refresh_universe(force=True), daemon=True)
        t1.start()
        self.assertTrue(in_flight_started.wait(timeout=1.0))
        skipped = ranker.try_refresh_if_due(interval_sec=0.01)
        self.assertIsNone(skipped)
        release_fetch.set()
        t1.join(timeout=2.0)
        self.assertEqual(fetch_count, 1)

        # 2. FastAPI lifespan starts immediately without blocking even if provider delays
        # (Drive lifespan context synchronously so sandboxed environments without local socketpair also execute it)
        def _drive_no_await(coro):
            try:
                coro.send(None)
            except StopIteration as stop:
                return stop.value
            raise AssertionError("Unexpected await during non-blocking lifespan step")

        release_fetch.clear()
        in_flight_started.clear()
        cur_status = reg.get_refresh_status()
        reg.set_refresh_status(cur_status.model_copy(update={"last_successful_update": "2020-01-01T00:00:00+00:00"}))
        lifespan_refresher = UniverseAutoRefresher(ranker=ranker, interval_sec=60.0, enabled=True)
        with patch.object(api_module, "universe_refresher", lifespan_refresher):
            cm = api_module.lifespan(api_module.app)
            t_start = time.perf_counter()
            _drive_no_await(cm.__aenter__())
            try:
                elapsed_startup = time.perf_counter() - t_start
                self.assertLess(elapsed_startup, 0.5)
                self.assertTrue(lifespan_refresher.is_running())
                cfg_resp = api_module.get_config()
                self.assertIn("scheduler_running", cfg_resp["stock_universe"])
                self.assertTrue(cfg_resp["stock_universe"]["scheduler_running"])
                release_fetch.set()
            finally:
                _drive_no_await(cm.__aexit__(None, None, None))
            self.assertFalse(lifespan_refresher.is_running())

    def test_berkshire_exchange_metadata_and_punctuation_provider_mappings(self):
        """Verifies BRK-A resolves to NYSE with explicit independent canonical/exchange/Yahoo/TwelveData/Nasdaq symbols."""
        import gc
        import os
        import tempfile

        rows = _build_25_us_plus_ineligible_candidates()
        # Include BRK/A on NYSE ahead of BRK/B
        rows.append({
            "symbol": "BRK/A",
            "raw_symbol": "BRK/A",
            "name": "Berkshire Hathaway Inc. Class A Common Stock",
            "market_cap": "$1,268.06B",
            "market_cap_currency": "USD",
            "country": "United States",
            "exchange": "NYSE",
            "sector": "Finance",
        })
        reg = MarketUniverseRegistry()
        prov = _MockRankingProvider(lambda: rows)
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "universe_brk.db")
            ranker = DynamicStockRanker(registry=reg, db_path=db_path, provider=prov, fallback_provider=None)
            status = ranker.refresh_universe(force=True)
            self.assertEqual(status.refresh_status, "fresh")

            brk = reg.get_instrument("BRK-A")
            self.assertIsNotNone(brk)
            self.assertEqual(brk.symbol, "BRK-A")
            self.assertEqual(brk.exchange, "NYSE")
            self.assertEqual(brk.exchange_symbol, "BRK.A")
            self.assertEqual(brk.market_cap_currency, "USD")
            self.assertEqual(brk.market_cap_source, "mock_provider")
            self.assertTrue(bool(brk.last_verified_at))
            self.assertEqual(brk.provider_symbols["canonical"], "BRK-A")
            self.assertEqual(brk.provider_symbols["exchange_symbol"], "BRK.A")
            self.assertEqual(brk.provider_symbols["yahoo"], "BRK-A")
            self.assertEqual(brk.provider_symbols["twelvedata"], "BRK.A")
            self.assertEqual(brk.provider_symbols["nasdaq"], "BRK/A")

            # Verify get_provider_symbol and alias resolution across all punctuation forms
            for variant in ("BRK-A", "BRK.A", "BRK/A"):
                self.assertEqual(reg.normalize_symbol(variant), "BRK-A")
            self.assertEqual(reg.get_provider_symbol("BRK.A", "yahoo"), "BRK-A")
            self.assertEqual(reg.get_provider_symbol("BRK-A", "twelvedata"), "BRK.A")
            self.assertEqual(reg.get_provider_symbol("BRK-A", "exchange"), "BRK.A")
            self.assertEqual(reg.get_provider_symbol("BRK-A", "nasdaq"), "BRK/A")

            # Reload from SQLite cache and confirm exchange + mappings survive intact
            reg_reloaded = MarketUniverseRegistry()
            ranker_reloaded = DynamicStockRanker(registry=reg_reloaded, db_path=db_path, provider=prov, fallback_provider=None)
            brk_reloaded = ranker_reloaded.registry.get_instrument("BRK-A")
            self.assertIsNotNone(brk_reloaded)
            self.assertEqual(brk_reloaded.exchange, "NYSE")
            self.assertEqual(brk_reloaded.exchange_symbol, "BRK.A")
            self.assertEqual(brk_reloaded.market_cap_currency, "USD")
            self.assertEqual(brk_reloaded.provider_symbols["twelvedata"], "BRK.A")
            del ranker_reloaded
            del ranker
            gc.collect()

    def test_newly_listed_stocks_and_duplicate_share_classes_do_not_inflate(self):
        """Preserves valid newly listed US stocks (SPCX, ANT) and deduplicates dual share classes."""
        rows = _build_25_us_plus_ineligible_candidates()
        rows.extend([
            {"symbol": "SPCX", "name": "Space Exploration Technologies Corp.", "market_cap": "1.88356T", "country": "United States", "exchange": "NASDAQ"},
            {"symbol": "ANT", "name": "Anthropic PBC", "market_cap": "1598.65B", "country": "United States", "exchange": "NASDAQ"},
            {"symbol": "BRK/A", "name": "Berkshire Hathaway Inc. Class A", "market_cap": 1_268_060_000_000, "country": "United States", "exchange": "NYSE"},
        ])
        reg = MarketUniverseRegistry()
        ranker = DynamicStockRanker(registry=reg, db_path=":memory:", provider=_MockRankingProvider(lambda: rows), fallback_provider=None)
        ranked, stats = ranker.filter_and_rank(rows, provider_name="nasdaq_screener", max_stocks=20)
        syms = [r.symbol for r in ranked]

        self.assertEqual(len(ranked), 20)
        self.assertIn("SPCX", syms)
        self.assertIn("ANT", syms)
        self.assertIn("GOOGL", syms)
        self.assertNotIn("GOOG", syms)
        self.assertIn("BRK-A", syms)
        self.assertNotIn("BRK-B", syms)
        self.assertEqual(stats["rejected_duplicate_company_class"], 2)

        # Ensure BRK-A kept its own cap (not summed with BRK-B)
        brk_a = next(i for i in ranked if i.symbol == "BRK-A")
        self.assertAlmostEqual(brk_a.market_cap, 1_268_060_000_000.0, places=2)
        self.assertEqual(brk_a.exchange, "NYSE")

    def test_invalid_exchange_metadata_and_market_cap_normalization_sorting(self):
        """Rejects invalid/foreign/OTC exchanges and non-USD caps; verifies normalized unit sorting."""
        self.assertEqual(normalize_us_exchange("NasdaqGS"), "NASDAQ")
        self.assertEqual(normalize_us_exchange("NYQ"), "NYSE")
        self.assertEqual(normalize_us_exchange("NYSE American"), "AMEX")
        self.assertIsNone(normalize_us_exchange("LSE"))
        self.assertIsNone(normalize_us_exchange("OTC"))
        self.assertIsNone(normalize_us_exchange("INVALID"))
        self.assertIsNone(normalize_us_exchange(""))

        self.assertAlmostEqual(parse_market_cap("$1.85T"), 1_850_000_000_000.0)
        self.assertAlmostEqual(parse_market_cap("812.08B"), 812_080_000_000.0)
        self.assertIsNone(parse_market_cap("-100"))
        self.assertIsNone(parse_market_cap(0))

        rows = _build_25_us_plus_ineligible_candidates()
        rows.extend([
            {"symbol": "BADEX", "name": "Bad Exchange Corp.", "market_cap": 9_000_000_000_000, "country": "United States", "exchange": "INVALID"},
            {"symbol": "OTCEX", "name": "OTC Pink Corp.", "market_cap": 8_000_000_000_000, "country": "United States", "exchange": "OTC"},
            {"symbol": "UKCO", "name": "London Stock Corp.", "market_cap": 7_000_000_000_000, "country": "United States", "exchange": "LSE"},
            {"symbol": "EURCAP", "name": "Non-USD Cap Corp.", "market_cap": 7_000_000_000_000, "market_cap_currency": "EUR", "country": "United States", "exchange": "NYSE"},
        ])
        reg = MarketUniverseRegistry()
        ranker = DynamicStockRanker(registry=reg, db_path=":memory:", provider=_MockRankingProvider(lambda: rows), fallback_provider=None)
        ranked, stats = ranker.filter_and_rank(rows, provider_name="nasdaq_screener", max_stocks=20)
        syms = [r.symbol for r in ranked]
        for bad in ("BADEX", "OTCEX", "UKCO", "EURCAP"):
            self.assertNotIn(bad, syms)
        self.assertEqual(stats["rejected_invalid_exchange"], 3)

        caps = [r.market_cap for r in ranked]
        self.assertEqual(caps, sorted(caps, reverse=True))
        self.assertTrue(all(r.market_cap > 0 and r.market_cap_currency == "USD" for r in ranked))
