"""
Phase 1 Tests: Validation Foundation & Quant Labs Persistence
Verifies QuantLabsStorage, MarketDataValidator, LookAheadBiasDetector,
PredictionAuditService, and non-destructive AccountabilityLedger extensions.
"""

from datetime import datetime, timedelta, timezone
import unittest

from src.evaluation.accountability import PredictionAccountabilityLedger
from src.forex_data.base import ForexCandle
from src.models.base_model import PredictionResult
from src.quant_labs.storage import QuantLabsStorage
from src.quant_labs.validation import (
    CostConfig,
    LookAheadBiasDetector,
    MarketDataValidator,
    ModelDriftMonitor,
    PredictionAuditService,
    TransactionCostSimulator,
)


def _make_valid_candles(
    count: int = 40,
    symbol: str = "EUR/USD",
    timeframe: str = "15m",
    start_dt: datetime = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
    step_min: int = 15,
    provider: str = "twelvedata",
) -> list[ForexCandle]:
    candles = []
    price = 1.0950
    for i in range(count):
        ts = (start_dt + timedelta(minutes=step_min * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        delta = 0.0002 if i % 3 == 0 else (-0.0001 if i % 2 == 0 else 0.00005)
        o = round(price, 5)
        c = round(price + delta, 5)
        h = round(max(o, c) + 0.00015, 5)
        l = round(min(o, c) - 0.00015, 5)
        candles.append(
            ForexCandle(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=ts,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=100.0 + i,
                is_complete=True,
                provider=provider,
            )
        )
        price = c
    return candles


class TestQuantLabsStorage(unittest.TestCase):
    def test_storage_tables_and_roundtrip(self):
        storage = QuantLabsStorage(db_path=":memory:")

        exp_id = storage.save_experiment({
            "experiment_id": "exp_001",
            "experiment_type": "comparison",
            "symbol": "EUR/USD",
            "timeframe": "15m",
            "model_name": "LightGBM",
            "model_version": "v1-research",
            "feature_config": "group_A",
            "dataset_version": "ds_abc123",
            "git_commit": "277a996",
            "hyperparameters": {"n_estimators": 50},
            "metrics": {"mae": 0.0002},
        })
        self.assertEqual(exp_id, "exp_001")
        exps = storage.list_experiments(symbol="EUR/USD")
        self.assertEqual(len(exps), 1)
        self.assertEqual(exps[0]["metrics"]["mae"], 0.0002)

        bench_id = storage.save_benchmark({
            "benchmark_id": "bench_001",
            "benchmark_name": "Feature Pipeline Latency",
            "category": "latency",
            "workload_size": 200,
            "environment": {"os": "Windows"},
            "latency": {"p50_ms": 4.2, "p95_ms": 6.1},
            "throughput": {"candles_per_sec": 4500.0},
            "resources": {"rss_mb": 120.5},
        })
        self.assertEqual(bench_id, "bench_001")
        self.assertEqual(len(storage.list_benchmarks(category="latency")), 1)

        val_id = storage.save_validation_run({
            "validation_id": "val_001",
            "symbol": "EUR/USD",
            "timeframe": "15m",
            "check_type": "data_quality",
            "status": "PASS",
            "summary": {"candle_count": 40},
            "warnings": [],
            "errors": [],
        })
        self.assertEqual(val_id, "val_001")
        self.assertEqual(len(storage.list_validation_runs(check_type="data_quality")), 1)

        drift_id = storage.save_drift_snapshot({
            "snapshot_id": "drift_001",
            "symbol": "EUR/USD",
            "timeframe": "15m",
            "model_version": "v1-prod",
            "drift_status": "STABLE",
            "psi_max": 0.04,
            "ks_pvalue_min": 0.45,
            "rolling_error_delta": 0.00001,
            "details": {"features_checked": 10},
        })
        self.assertEqual(drift_id, "drift_001")
        self.assertEqual(len(storage.list_drift_snapshots(symbol="EUR/USD")), 1)


class TestMarketDataValidator(unittest.TestCase):
    def setUp(self):
        self.validator = MarketDataValidator()

    def test_valid_fresh_candles_pass(self):
        ref_time = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
        start_dt = ref_time - timedelta(minutes=15 * 40)
        candles = _make_valid_candles(40, start_dt=start_dt)
        report = self.validator.validate_candles(candles, "EUR/USD", "15m", reference_time=ref_time)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["checks"]["ohlc_valid"])
        self.assertTrue(report["checks"]["no_duplicates"])
        self.assertTrue(report["checks"]["chronological_order"])
        self.assertTrue(report["checks"]["freshness_ok"])
        self.assertTrue(report["checks"]["authentic_provider"])

    def test_missing_provider_data_fails(self):
        report = self.validator.validate_candles([], "EUR/USD", "15m")
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["errors"][0]["code"], "MISSING_PROVIDER_DATA")

    def test_ohlc_duplicate_and_ordering_violations(self):
        candles = _make_valid_candles(10)
        # Corrupt OHLC invariant (High < Close)
        candles[2].high = candles[2].close - 0.005
        # Duplicate timestamp
        candles[5].timestamp = candles[4].timestamp
        # Out-of-order timestamp
        candles[7].timestamp = candles[1].timestamp

        report = self.validator.validate_candles(candles, "EUR/USD", "15m")
        self.assertEqual(report["status"], "FAIL")
        self.assertGreaterEqual(report["metrics"]["ohlc_violations"], 1)
        self.assertGreaterEqual(report["metrics"]["duplicate_timestamps"], 1)
        self.assertGreaterEqual(report["metrics"]["out_of_order_count"], 1)

    def test_continuity_cache_and_price_jump_warnings(self):
        ref_time = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
        start_dt = ref_time - timedelta(minutes=15 * 20)
        candles = _make_valid_candles(20, start_dt=start_dt, provider="continuity_cache")
        # Inject abnormal 8% price jump
        candles[15].close = round(candles[14].close * 1.08, 5)
        candles[15].high = max(candles[15].high, candles[15].close)

        report = self.validator.validate_candles(candles, "EUR/USD", "15m", reference_time=ref_time)
        self.assertEqual(report["status"], "WARNING")
        self.assertFalse(report["checks"]["authentic_provider"])
        self.assertGreaterEqual(report["metrics"]["synthetic_fallback_count"], 1)
        self.assertGreaterEqual(report["metrics"]["price_jumps_count"], 1)


class TestLookAheadBiasDetector(unittest.TestCase):
    def setUp(self):
        self.detector = LookAheadBiasDetector()

    def test_causal_invariance_and_future_news_masking(self):
        start_dt = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
        candles = _make_valid_candles(45, start_dt=start_dt)
        raw_signals = [
            {
                "id": 1,
                "timestamp": (start_dt + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "headline": "ECB signals steady eurozone rates",
                "decider_sentiment": "Bullish",
                "decider_confidence": 0.85,
                "impact_score": 70,
            }
        ]
        audit = self.detector.run_full_audit(candles, "EUR/USD", "15m", raw_signals=raw_signals)
        self.assertEqual(audit["status"], "PASS")
        self.assertEqual(audit["checks_passed"], audit["total_checks"])

    def test_detects_unclosed_candles_and_target_leakage(self):
        candles = _make_valid_candles(10)
        candles[-1].is_complete = False
        unclosed_check = self.detector.check_unclosed_candles(candles)
        self.assertFalse(unclosed_check["passed"])

        target_check = self.detector.check_target_column_leakage(["rsi_14", "target_forward_return"])
        self.assertFalse(target_check["passed"])

    def test_chronological_split_and_embargo(self):
        t_train = ["2026-12-01T00:00:00Z", "2026-12-01T01:00:00Z"]
        t_val = ["2026-12-01T01:30:00Z", "2026-12-01T02:00:00Z"]
        t_test = ["2026-12-01T03:00:00Z", "2026-12-01T04:00:00Z"]

        res_ok = self.detector.check_chronological_splits(t_train, t_val, t_test, embargo_minutes=15)
        self.assertTrue(res_ok["passed"])

        # Fail if embargo requires 60 minutes but gap is 30 min
        res_fail = self.detector.check_chronological_splits(t_train, t_val, t_test, embargo_minutes=60)
        self.assertFalse(res_fail["passed"])

        # Fail on overlap
        res_overlap = self.detector.check_chronological_splits(t_train, None, ["2026-12-01T01:00:00Z"])
        self.assertFalse(res_overlap["passed"])


class TestPredictionAuditService(unittest.TestCase):
    def test_ledger_reconciliation_and_audit_flags(self):
        ledger = PredictionAccountabilityLedger(db_path=":memory:")
        audit_svc = PredictionAuditService(ledger=ledger)

        pred = PredictionResult(
            symbol="EUR/USD",
            timeframe="15m",
            timestamp="2026-12-01T10:00:00Z",
            current_price=1.10000,
            direction="Bullish",
            direction_probabilities={"Bullish": 0.6, "Bearish": 0.2, "Sideways": 0.2},
            confidence=0.6,
            expected_return=0.001,
            expected_return_pct=0.1,
            target_price=1.10110,
            quantile_10=-0.001,
            quantile_50=0.001,
            quantile_90=0.003,
            target_price_lower=1.09890,
            target_price_upper=1.10330,
            model_name="TestEnsemble",
            metadata={"model_version": "v1-test"},
        )
        rec_id = ledger.record_prediction(pred, horizon_timestamp="2026-12-01T10:15:00Z")
        self.assertGreater(rec_id, 0)

        # Unclosed candle must NOT settle prediction
        unclosed = ForexCandle(
            symbol="EUR/USD",
            timeframe="15m",
            timestamp="2026-12-01T10:15:00Z",
            open=1.1000,
            high=1.1015,
            low=1.0998,
            close=1.1012,
            is_complete=False,
            provider="twelvedata",
        )
        self.assertEqual(ledger.reconcile_predictions([unclosed]), 0)

        # Closed candle settles cleanly (even with space/offset horizon match test)
        closed = ForexCandle(
            symbol="EUR/USD",
            timeframe="15m",
            timestamp="2026-12-01T10:15:00Z",
            open=1.1000,
            high=1.1015,
            low=1.0998,
            close=1.1012,
            is_complete=True,
            provider="twelvedata",
        )
        self.assertEqual(ledger.reconcile_predictions([closed]), 1)

        report = audit_svc.audit_ledger(symbol="EUR/USD")
        self.assertEqual(report["audit_status"], "PASS")
        self.assertEqual(report["valid_records"], 1)
        self.assertEqual(report["flagged_records"], 0)
        self.assertEqual(report["records"][0]["model_version"], "v1-test")
        self.assertTrue(report["records"][0]["is_direction_correct"])
        self.assertTrue(report["records"][0]["is_within_interval"])

    def test_audit_flags_inconsistent_and_premature_records_non_destructively(self):
        ledger = PredictionAccountabilityLedger(db_path=":memory:")
        audit_svc = PredictionAuditService(ledger=ledger)

        bad_pred = PredictionResult(
            symbol="GBP/USD",
            timeframe="15m",
            timestamp="2026-12-01T11:00:00Z",
            current_price=1.25000,
            direction="Bullish",
            direction_probabilities={"Bullish": 0.6, "Bearish": 0.2, "Sideways": 0.2},
            confidence=0.6,
            expected_return=0.002,
            expected_return_pct=0.2,
            target_price=1.99999,  # Deliberate formula mismatch
            quantile_10=-0.001,
            quantile_50=0.002,
            quantile_90=0.004,
            target_price_lower=1.26000,  # Deliberate inverted interval (lower > upper)
            target_price_upper=1.24000,
            model_name="TestEnsemble",
        )
        ledger.record_prediction(bad_pred, horizon_timestamp="2026-12-01T11:15:00Z")

        report = audit_svc.audit_ledger(symbol="GBP/USD")
        self.assertEqual(report["audit_status"], "WARNING")
        self.assertEqual(report["flagged_records"], 1)
        flags = report["records"][0]["flags"]
        self.assertIn("TARGET_PRICE_FORMULA_MISMATCH", flags)
        self.assertIn("INVERTED_PREDICTION_INTERVAL", flags)


class TestTransactionCostSimulatorAndDrift(unittest.TestCase):
    def test_transaction_cost_simulator_gross_vs_net_drag(self):
        sim = TransactionCostSimulator()
        import numpy as np

        y_ret = np.array([0.001, 0.001, -0.001, 0.001, 0.001], dtype=float)
        y_dir = np.array([1, 1, -1, 1, 1], dtype=int)
        prices = np.array([1.1000, 1.1011, 1.1022, 1.1011, 1.1022], dtype=float)

        cfg = CostConfig(
            spread_pips=2.0,
            pip_size=0.0001,
            slippage_pips=0.5,
            commission_bps=1.0,
            swap_daily_bps=1.0,
        )
        res = sim.simulate("EUR/USD", "15m", y_ret, y_dir, prices, cost_config=cfg)
        self.assertEqual(res["status"], "completed")
        self.assertTrue(res["research_only"])
        self.assertFalse(res["live_execution_connected"])
        self.assertGreater(res["cost_drag_pct"], 0.0)
        self.assertLess(res["net"]["cumulative_return_pct"], res["gross"]["cumulative_return_pct"])
        self.assertEqual(res["turnover_events"], 3)

    def test_drift_monitor_stable_vs_shifted_distribution(self):
        import numpy as np

        storage = QuantLabsStorage(db_path=":memory:")
        ledger = PredictionAccountabilityLedger(db_path=":memory:")
        monitor = ModelDriftMonitor(storage=storage, ledger=ledger)

        # Stationary i.i.d. baseline & recent series (100 bars)
        rng = np.random.default_rng(77)
        start = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
        stable_candles = []
        p = 1.0950
        for i in range(100):
            ts = (start + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            delta = float(rng.normal(0.0, 0.0003))
            o = round(p, 5)
            c = round(p + delta, 5)
            h = round(max(o, c) + 0.00015, 5)
            l = round(min(o, c) - 0.00015, 5)
            stable_candles.append(ForexCandle("EUR/USD", "15m", ts, o, h, l, c, 100.0, True, "twelvedata"))
            p = c

        res_stable = monitor.evaluate_drift(stable_candles, "EUR/USD", "15m", persist=True)
        self.assertEqual(res_stable["drift_status"], "STABLE")
        self.assertFalse(res_stable["auto_retrain_triggered"])

        # Drifted second half: sharp volatility expansion & trend regime shift
        drifted_candles = _make_valid_candles(100)
        rng_d = np.random.default_rng(99)
        price = drifted_candles[50].close
        for i in range(51, 100):
            jump = abs(float(rng_d.normal(0.004, 0.002)))
            o = round(price, 5)
            c = round(price + jump, 5)
            h = round(c + 0.001, 5)
            l = round(o - 0.001, 5)
            drifted_candles[i].open = o
            drifted_candles[i].high = h
            drifted_candles[i].low = l
            drifted_candles[i].close = c
            price = c

        res_drifted = monitor.evaluate_drift(drifted_candles, "EUR/USD", "15m", persist=True)
        self.assertIn(res_drifted["drift_status"], ("WATCH", "ALERT"))
        self.assertGreater(res_drifted["psi_max"], 0.15)
        self.assertEqual(len(storage.list_drift_snapshots(symbol="EUR/USD")), 2)


