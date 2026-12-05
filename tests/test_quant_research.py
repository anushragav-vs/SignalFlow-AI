"""
Phase 2 Tests: Quant Research Lab
Verifies chronological walk-forward backtesting (expanding/rolling, purge/embargo,
untouched holdout), model comparison (Naive, LightGBM, XGBoost, RandomForest, conditional LSTM),
ablation feature-groups A-E, explainability, and reproducible experiment tracking.
"""

from datetime import datetime, timedelta, timezone
import unittest
import numpy as np

from src.forex_data.base import ForexCandle
from src.quant_labs.research import (
    AblationRunner,
    ExperimentTracker,
    FeatureExplainabilityEngine,
    FEATURE_GROUPS,
    ModelComparisonRunner,
    ResearchWalkForwardEngine,
    build_research_model,
)
from src.quant_labs.research.experiment_tracker import compute_dataset_version
from src.quant_labs.storage import QuantLabsStorage


def _make_candles(count: int = 90, symbol: str = "EUR/USD", base: float = 1.0950) -> list[ForexCandle]:
    start = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
    rng = np.random.default_rng(7 if symbol == "EUR/USD" else 13)
    candles = []
    price = base
    for i in range(count):
        ts = (start + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        delta = float(rng.normal(0.0, 0.0005))
        o = round(price, 5)
        c = round(max(0.1, price + delta), 5)
        h = round(max(o, c) + abs(float(rng.normal(0.0001, 0.0001))), 5)
        l = round(min(o, c) - abs(float(rng.normal(0.0001, 0.0001))), 5)
        candles.append(
            ForexCandle(
                symbol=symbol,
                timeframe="15m",
                timestamp=ts,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=150.0 + (i % 20),
                is_complete=True,
                provider="twelvedata",
            )
        )
        price = c
    return candles


def _make_signals(start: datetime) -> list[dict]:
    return [
        {
            "id": 10 + i,
            "timestamp": (start + timedelta(hours=2 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "headline": f"EUR/USD Fed ECB macro release #{i}",
            "decider_sentiment": "Bullish" if i % 2 == 0 else "Bearish",
            "decider_confidence": 0.85,
            "impact_score": 75.0 if i % 2 == 0 else 45.0,
            "institutional_risk_level": "HIGH" if i % 2 == 0 else "MEDIUM",
        }
        for i in range(6)
    ]


class TestQuantResearchLab(unittest.TestCase):
    def setUp(self):
        self.storage = QuantLabsStorage(db_path=":memory:")
        self.tracker = ExperimentTracker(storage=self.storage)

    def test_dataset_version_determinism(self):
        candles = _make_candles(40)
        v1 = compute_dataset_version("EUR/USD", "15m", candles, [])
        v2 = compute_dataset_version("EUR/USD", "15m", candles, [])
        self.assertEqual(v1, v2)

        candles_mod = _make_candles(40)
        candles_mod[5].close += 0.001
        v3 = compute_dataset_version("EUR/USD", "15m", candles_mod, [])
        self.assertNotEqual(v1, v3)

    def test_walk_forward_chronological_expanding_and_rolling_with_embargo(self):
        candles = _make_candles(100)
        signals = _make_signals(datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc))

        for mode in ("expanding", "rolling"):
            wf = ResearchWalkForwardEngine(
                window_mode=mode,
                n_splits=3,
                purge_bars=2,
                embargo_bars=2,
                holdout_ratio=0.20,
                rolling_window_size=30,
            )
            runner = ModelComparisonRunner(tracker=self.tracker, walk_forward=wf)
            out = runner.run_comparison(
                candles=candles,
                symbol="EUR/USD",
                timeframe="15m",
                raw_signals=signals,
                model_keys=["naive_baseline", "lightgbm"],
                persist=False,
            )
            self.assertEqual(out["status"], "completed")
            lgb = next(c for c in out["comparisons"] if c["model_key"] == "lightgbm")
            self.assertEqual(lgb["status"], "completed")
            self.assertGreaterEqual(len(lgb["windows"]), 1)
            # Check strict chronological window separation
            for w in lgb["windows"]:
                tr_end = w["train_period"].split(" .. ")[1]
                ev_start = w["eval_period"].split(" .. ")[0]
                self.assertLess(tr_end, ev_start)
            # Holdout exists untouched
            self.assertIsNotNone(lgb["metrics"]["holdout"])
            self.assertIn("forecast_metrics", lgb["metrics"])
            self.assertIn("strategy_metrics_gross", lgb["metrics"])

    def test_model_comparison_skips_lstm_on_small_dataset_and_runs_on_large(self):
        # Small dataset (~55 bars -> ~24 post-warmup training bars) -> LSTM skipped honestly
        small_candles = _make_candles(60)
        runner = ModelComparisonRunner(tracker=self.tracker)
        small_res = runner.run_comparison(
            candles=small_candles,
            symbol="EUR/USD",
            timeframe="15m",
            model_keys=["naive_baseline", "lightgbm", "xgboost", "random_forest", "lstm"],
            persist=True,
        )
        self.assertEqual(small_res["status"], "completed")
        by_key = {c["model_key"]: c for c in small_res["comparisons"]}
        for k in ("naive_baseline", "lightgbm", "xgboost", "random_forest"):
            self.assertEqual(by_key[k]["status"], "completed")
        self.assertEqual(by_key["lstm"]["status"], "skipped")
        self.assertIn("60", by_key["lstm"]["reason"])

        # All 4 completed models persisted under identical dataset_version
        stored = self.tracker.list_experiments(symbol="EUR/USD", experiment_type="model_comparison")
        self.assertEqual(len(stored), 4)
        self.assertEqual(len({e["dataset_version"] for e in stored}), 1)

        # Larger dataset -> later expanding folds + holdout reach min_required_samples=60
        large_candles = _make_candles(160)
        large_res = runner.run_comparison(
            candles=large_candles,
            symbol="EUR/USD",
            timeframe="15m",
            model_keys=["lstm"],
            persist=False,
        )
        self.assertEqual(large_res["comparisons"][0]["status"], "completed")

    def test_ablation_suite_groups_a_to_e(self):
        candles_eur = _make_candles(95, symbol="EUR/USD", base=1.0950)
        candles_gbp = _make_candles(95, symbol="GBP/USD", base=1.2980)
        signals = _make_signals(datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc))

        ablation = AblationRunner(tracker=self.tracker)

        # Without peer pairs -> Group E marks cross_currency_available = False
        res_no_peers = ablation.run_ablation_suite(
            candles=candles_eur,
            symbol="EUR/USD",
            timeframe="15m",
            raw_signals=signals,
            model_key="random_forest",
            peer_candles=None,
            persist=False,
        )
        self.assertEqual(res_no_peers["status"], "completed")
        self.assertEqual(len(res_no_peers["experiments"]), 5)
        group_e_no = next(e for e in res_no_peers["experiments"] if e["group_key"] == "E_tech_news_cross_currency")
        self.assertFalse(group_e_no["cross_currency_available"])

        # With peer pairs -> Group E uses aligned cross-currency features
        res_with_peers = ablation.run_ablation_suite(
            candles=candles_eur,
            symbol="EUR/USD",
            timeframe="15m",
            raw_signals=signals,
            model_key="lightgbm",
            peer_candles={"GBP/USD": candles_gbp},
            persist=True,
        )
        self.assertIn("GBP/USD", res_with_peers["cross_currency_peers"])
        group_e_yes = next(e for e in res_with_peers["experiments"] if e["group_key"] == "E_tech_news_cross_currency")
        self.assertTrue(group_e_yes["cross_currency_available"])
        self.assertEqual(len(self.tracker.list_experiments(experiment_type="ablation_study")), 5)

    def test_explainability_supports_trees_and_rejects_naive(self):
        explainer = FeatureExplainabilityEngine()
        X = np.random.default_rng(1).normal(size=(40, 15)).astype(np.float32)
        y_ret = np.random.default_rng(1).normal(0.0, 0.001, size=40).astype(np.float32)
        y_dir = np.where(y_ret > 0.0002, 1, np.where(y_ret < -0.0002, -1, 0))
        feature_names = FEATURE_GROUPS["A_tech_only"]["columns"]

        naive = build_research_model("naive_baseline", "EUR/USD", "15m").fit(X, y_ret, y_dir)
        self.assertFalse(explainer.explain_model(naive, feature_names)["supported"])

        xgb = build_research_model("xgboost", "EUR/USD", "15m").fit(X, y_ret, y_dir)
        exp_xgb = explainer.explain_model(xgb, feature_names)
        self.assertTrue(exp_xgb["supported"])
        self.assertGreater(len(exp_xgb["top_features"]), 0)
        self.assertIn("disclaimer", exp_xgb)
