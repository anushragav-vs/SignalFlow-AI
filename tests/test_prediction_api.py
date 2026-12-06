"""
Unit & Integration Tests for FastAPI Quantitative Prediction Endpoints
Tests get_prediction_pairs, get_forex_forecast, get_forex_candles,
get_ablation_analytics, and get_prediction_performance directly.
"""

import unittest
from api import (
    get_prediction_pairs,
    get_forex_forecast,
    get_forex_candles,
    get_ablation_analytics,
    get_prediction_performance,
)


class TestPredictionAPI(unittest.TestCase):
    """Test REST API endpoints for the quantitative prediction engine."""

    def test_get_prediction_pairs(self):
        data = get_prediction_pairs()
        self.assertIsInstance(data, list)
        symbols = [item["symbol"] for item in data]
        self.assertIn("EURUSD", symbols)
        self.assertIn("GBPUSD", symbols)
        self.assertIn("XAUUSD", symbols)
        self.assertIn("XAGUSD", symbols)
        self.assertNotIn("USD/JPY", symbols)

        # Verify commodity/metal distinction
        gold = next(item for item in data if item["symbol"] == "XAUUSD")
        self.assertEqual(gold["asset_class"], "METAL")
        self.assertTrue(gold["is_commodity"])

    def test_get_forex_candles(self):
        data = get_forex_candles(symbol="EUR/USD", timeframe="15m", count=15)
        self.assertIsInstance(data, list)
        if data:
            candle = data[0]
            self.assertIn("open", candle)
            self.assertIn("high", candle)
            self.assertIn("low", candle)
            self.assertIn("close", candle)
            self.assertIn("timestamp", candle)
            self.assertEqual(candle["symbol"], "EURUSD")

    def test_get_forex_forecast(self):
        data = get_forex_forecast(symbol="EUR/USD", timeframe="15m")
        self.assertEqual(data["symbol"], "EURUSD")
        self.assertEqual(data["timeframe"], "15m")
        self.assertIn("forecast", data)
        self.assertIn("market_only_forecast", data)
        self.assertIn("ablation", data)
        self.assertIn("top_features", data)

        fc = data["forecast"]
        self.assertIn(fc["direction"], ["Bullish", "Bearish", "Sideways"])
        self.assertIn("expected_return", fc)
        self.assertIn("target_price", fc)
        self.assertLessEqual(fc["target_price_lower"], fc["target_price_upper"])
        self.assertTrue(0.0 <= fc["confidence"] <= 1.0)

    def test_get_ablation_analytics(self):
        data = get_ablation_analytics(symbol="EUR/USD", timeframe="15m")
        self.assertIn(data["status"], ["success", "insufficient_data"])
        if data["status"] == "success":
            self.assertIn("news_aware", data)
            self.assertIn("market_only", data)
            self.assertIn("comparative_lift", data)
            lift = data["comparative_lift"]
            self.assertIn("directional_accuracy_lift_pct", lift)
            self.assertIn("mae_reduction_pct", lift)

    def test_get_prediction_performance(self):
        data = get_prediction_performance(symbol=None)
        self.assertIn("scorecard", data)
        self.assertIn("recent_predictions", data)
        sc = data["scorecard"]
        self.assertIn("total_predictions_logged", sc)
        self.assertIn("live_directional_accuracy_pct", sc)
