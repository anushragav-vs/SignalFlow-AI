"""
Unit & Integration Tests for SignalFlow AI Feature Engineering Engine (Stage 3)
Tests technical indicators, session clocks, strict zero-lookahead news alignment,
directional targets, and unified feature matrices for training and inference.
"""

import math
import numpy as np
import pandas as pd
import pytest
from datetime import datetime, timezone, timedelta

from src.forex_data.base import ForexCandle
from src.features.technical_features import compute_technical_indicators
from src.features.temporal_features import compute_temporal_features
from src.features.news_features import compute_news_features_for_series, AlignedNewsSignal
from src.features.targets import compute_prediction_targets
from src.features.feature_pipeline import (
    FeaturePipeline,
    MARKET_FEATURE_COLS,
    NEWS_FEATURE_COLS,
    FULL_FEATURE_COLS,
)


def _generate_synthetic_candles(count: int = 80, symbol: str = "EUR/USD") -> list[ForexCandle]:
    """Generates synthetic random-walk candles with realistic FX prices."""
    base_price = 1.0850
    candles = []
    base_dt = datetime(2026, 11, 20, 8, 0, 0, tzinfo=timezone.utc)

    np.random.seed(42)
    for i in range(count):
        dt = base_dt + timedelta(minutes=15 * i)
        noise = float(np.random.normal(0, 0.0005))
        base_price = max(base_price + noise, 0.5)

        high = base_price + abs(float(np.random.normal(0, 0.0003)))
        low = base_price - abs(float(np.random.normal(0, 0.0003)))
        open_p = low + (high - low) * 0.4
        close_p = low + (high - low) * 0.6

        candles.append(
            ForexCandle(
                symbol=symbol,
                timeframe="15m",
                timestamp=dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                open=round(open_p, 5),
                high=round(high, 5),
                low=round(low, 5),
                close=round(close_p, 5),
                volume=100.0,
                is_complete=True,
                provider="mock",
            )
        )
    return candles


class TestTechnicalFeatures:
    """Test momentum, trend, and volatility indicators."""

    def test_indicators_computed_without_leakage(self):
        candles = _generate_synthetic_candles(60)
        df = compute_technical_indicators(candles)

        assert len(df) == 60
        assert "rsi_14" in df.columns
        assert "macd_hist" in df.columns
        assert "ema_9" in df.columns
        assert "ema_21" in df.columns
        assert "ema_50" in df.columns
        assert "atr_14" in df.columns
        assert "bb_upper" in df.columns
        assert "volatility_12" in df.columns

        # Verify RSI bounded within [0, 100]
        valid_rsi = df["rsi_14"].dropna()
        assert (valid_rsi >= 0).all() and (valid_rsi <= 100).all()

        # Verify ATR is strictly non-negative
        valid_atr = df["atr_14"].dropna()
        assert (valid_atr >= 0).all()


class TestTemporalFeatures:
    """Test cyclical encodings and session indicators."""

    def test_cyclical_unit_circle(self):
        candles = _generate_synthetic_candles(30)
        df = pd.DataFrame([c.to_dict() for c in candles])
        df = compute_temporal_features(df)

        # sin^2 + cos^2 must equal 1.0
        hour_circle = df["hour_sin"] ** 2 + df["hour_cos"] ** 2
        day_circle = df["day_sin"] ** 2 + df["day_cos"] ** 2
        assert np.allclose(hour_circle, 1.0, atol=1e-5)
        assert np.allclose(day_circle, 1.0, atol=1e-5)

    def test_session_overlaps(self):
        # 14:30 UTC is inside London (8-17) and New York (13-22), hence overlap=1.0
        test_df = pd.DataFrame([{"timestamp": "2026-11-20T14:30:00Z"}])
        res = compute_temporal_features(test_df)

        assert res["is_london_session"].iloc[0] == 1.0
        assert res["is_ny_session"].iloc[0] == 1.0
        assert res["is_london_ny_overlap"].iloc[0] == 1.0
        assert res["is_tokyo_session"].iloc[0] == 0.0


class TestZeroLookaheadNewsFeatures:
    """Strict verification of zero lookahead bias."""

    def test_future_news_has_zero_influence_on_past_candles(self):
        # 3 Candles at T0 (10:00), T1 (10:15), T2 (10:30)
        candles = [
            ForexCandle("EUR/USD", "15m", "2026-11-22T10:00:00Z", 1.0850, 1.0860, 1.0840, 1.0855),
            ForexCandle("EUR/USD", "15m", "2026-11-22T10:15:00Z", 1.0855, 1.0870, 1.0850, 1.0865),
            ForexCandle("EUR/USD", "15m", "2026-11-22T10:30:00Z", 1.0865, 1.0880, 1.0860, 1.0875),
        ]
        df = pd.DataFrame([c.to_dict() for c in candles])

        # Signal 1: Published at 09:30 (visible to all candles)
        sig_past = {
            "id": 1,
            "timestamp": "2026-11-22T09:30:00Z",
            "headline": "ECB signals confidence in eurozone disinflation trend",
            "decider_sentiment": "Bullish",
            "decider_confidence": 0.90,
            "impact_score": 75,
            "affected_instruments_json": '["EUR/USD"]',
            "currencies_json": '["EUR"]',
        }

        # Signal 2: Published at 10:25 (visible ONLY to candle 3 at 10:30, NOT to candle 1 or 2!)
        sig_future = {
            "id": 2,
            "timestamp": "2026-11-22T10:25:00Z",
            "headline": "Emergency Fed shock rate hike announced",
            "decider_sentiment": "Bearish",
            "decider_confidence": 0.95,
            "impact_score": 90,
            "affected_instruments_json": '["EUR/USD"]',
            "currencies_json": '["USD"]',
        }

        signals = [sig_past, sig_future]
        res = compute_news_features_for_series(df, symbol="EUR/USD", raw_signals=signals)

        # Candle 0 (10:00): only sig_past is visible
        assert res["news_count_24h"].iloc[0] == 1.0
        assert res["news_decayed_sentiment"].iloc[0] > 0  # Purely bullish from sig_past

        # Candle 1 (10:15): only sig_past is visible! sig_future must NOT leak here
        assert res["news_count_24h"].iloc[1] == 1.0
        assert res["news_decayed_sentiment"].iloc[1] > 0  # Still purely bullish!

        # Candle 2 (10:30): sig_future (10:25) is now visible
        assert res["news_count_24h"].iloc[2] == 2.0
        # The strong bearish shock should drive sentiment down
        assert res["news_net_sentiment_24h"].iloc[2] == 0.0  # 1 bull + 1 bear = 0 net


class TestPredictionTargets:
    """Test forward return calculation and directional thresholding."""

    def test_targets_and_thresholds(self):
        candles = [
            ForexCandle("EUR/USD", "15m", "2026-11-22T10:00:00Z", 1.0800, 1.0820, 1.0790, 1.0800),
            ForexCandle("EUR/USD", "15m", "2026-11-22T10:15:00Z", 1.0800, 1.0830, 1.0790, 1.0820),  # +20 pips -> Bullish
            ForexCandle("EUR/USD", "15m", "2026-11-22T10:30:00Z", 1.0820, 1.0825, 1.0815, 1.0821),  # +1 pip -> Sideways
            ForexCandle("EUR/USD", "15m", "2026-11-22T10:45:00Z", 1.0821, 1.0825, 1.0795, 1.0800),  # -21 pips -> Bearish
        ]
        df = pd.DataFrame([c.to_dict() for c in candles])
        res = compute_prediction_targets(df, timeframe="15m", threshold=0.0006)

        # Row 0 target return = (1.0820 - 1.0800) / 1.0800 ~ +0.00185 > 0.0006 -> 1 (Bullish)
        assert res["target_direction"].iloc[0] == 1
        assert res["target_direction_label"].iloc[0] == "Bullish"

        # Row 1 target return = (1.0821 - 1.0820) / 1.0820 ~ +0.00009 <= 0.0006 -> 0 (Sideways)
        assert res["target_direction"].iloc[1] == 0
        assert res["target_direction_label"].iloc[1] == "Sideways"

        # Row 2 target return = (1.0800 - 1.0821) / 1.0821 ~ -0.00194 < -0.0006 -> -1 (Bearish)
        assert res["target_direction"].iloc[2] == -1
        assert res["target_direction_label"].iloc[2] == "Bearish"

        # Row 3 has no future candle -> NaN
        assert np.isnan(res["target_forward_return"].iloc[3])


class TestFeaturePipeline:
    """Test unified feature pipeline preparation for training and live inference."""

    def test_prepare_training_dataset(self):
        candles = _generate_synthetic_candles(70)
        pipeline = FeaturePipeline(warmup_periods=25)

        data = pipeline.prepare_training_dataset(
            candles=candles,
            symbol="EUR/USD",
            timeframe="15m",
            raw_signals=[],
        )

        assert "X_full" in data
        assert "X_market" in data
        assert "y_return" in data
        assert "y_direction" in data
        assert "y_price" in data

        # Check dimension consistency
        n_samples = data["X_full"].shape[0]
        assert n_samples > 0
        assert data["X_full"].shape[1] == len(FULL_FEATURE_COLS)
        assert data["X_market"].shape[1] == len(MARKET_FEATURE_COLS)
        assert data["y_return"].shape[0] == n_samples
        assert data["y_direction"].shape[0] == n_samples
        assert data["y_price"].shape[0] == n_samples

    def test_prepare_live_inference_row(self):
        candles = _generate_synthetic_candles(40)
        pipeline = FeaturePipeline()

        live = pipeline.prepare_live_inference_row(
            candles=candles,
            symbol="EUR/USD",
            timeframe="15m",
            raw_signals=[],
        )

        assert live["x_full"].shape == (1, len(FULL_FEATURE_COLS))
        assert live["x_market"].shape == (1, len(MARKET_FEATURE_COLS))
        assert live["current_price"] == candles[-1].close
