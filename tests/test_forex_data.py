"""
Unit & Integration Tests for SignalFlow AI Forex & Commodity Data Layer (Stage 2)
Tests provider abstraction, rate limiting, Twelve Data API, Yahoo Finance fallback,
candle store SQLite persistence, deduplication, and failover mechanics.
"""

import time
import pytest
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone

from src.forex_data.base import (
    ForexCandle,
    ForexQuote,
    normalize_forex_symbol,
    get_asset_class,
    SUPPORTED_FOREX_PAIRS,
    PRECIOUS_METALS,
    ALL_SUPPORTED_INSTRUMENTS,
)
from src.forex_data.twelve_data import TwelveDataProvider, TwelveDataRateLimiter
from src.forex_data.yahoo_forex import YahooForexProvider
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.provider_factory import ForexDataManager, INSTRUMENT_METADATA


class TestBaseModelsAndNormalization:
    """Test standard normalization, validation rules, and asset classification."""

    def test_symbol_normalization(self):
        assert normalize_forex_symbol("eurusd") == "EURUSD"
        assert normalize_forex_symbol("EURUSD=X") == "EURUSD"
        assert normalize_forex_symbol("gbp/usd") == "GBPUSD"
        assert normalize_forex_symbol("GC=F") == "XAUUSD"
        assert normalize_forex_symbol("XAU/USD") == "XAUUSD"
        assert normalize_forex_symbol("GOLD") == "XAUUSD"
        assert normalize_forex_symbol("SI=F") == "XAGUSD"
        assert normalize_forex_symbol("XAG/USD") == "XAGUSD"
        assert normalize_forex_symbol("SILVER") == "XAGUSD"

    def test_asset_class_distinction(self):
        assert get_asset_class("EUR/USD") == "FOREX"
        assert get_asset_class("GBP/USD") == "FOREX"
        assert get_asset_class("XAU/USD") == "METAL"
        assert get_asset_class("GC=F") == "METAL"
        assert get_asset_class("XAG/USD") == "METAL"
        assert get_asset_class("SI=F") == "METAL"

    def test_candle_validation_success(self):
        candle = ForexCandle(
            symbol="EUR/USD",
            timeframe="15m",
            timestamp="2026-11-22T10:00:00Z",
            open=1.0850,
            high=1.0865,
            low=1.0845,
            close=1.0860,
            volume=1200.0,
        )
        assert candle.validate() is True

    def test_candle_validation_invalid_high_low(self):
        # High lower than Low
        c1 = ForexCandle(
            symbol="EUR/USD",
            timeframe="15m",
            timestamp="2026-11-22T10:00:00Z",
            open=1.0850,
            high=1.0840,
            low=1.0855,
            close=1.0850,
        )
        assert c1.validate() is False

        # Open outside High/Low range
        c2 = ForexCandle(
            symbol="EUR/USD",
            timeframe="15m",
            timestamp="2026-11-22T10:00:00Z",
            open=1.0900,
            high=1.0870,
            low=1.0840,
            close=1.0860,
        )
        assert c2.validate() is False

        # Negative price
        c3 = ForexCandle(
            symbol="EUR/USD",
            timeframe="15m",
            timestamp="2026-11-22T10:00:00Z",
            open=-1.0850,
            high=1.0870,
            low=1.0840,
            close=1.0860,
        )
        assert c3.validate() is False


class TestTwelveDataRateLimiter:
    """Test rate limiting mechanics."""

    def test_rate_limiter_allows_calls_within_limit(self):
        limiter = TwelveDataRateLimiter(max_per_minute=5)
        for _ in range(5):
            limiter.acquire()
        assert len(limiter.calls) == 5

    def test_rate_limiter_purges_old_calls(self):
        limiter = TwelveDataRateLimiter(max_per_minute=5)
        # Seed an old call from 70s ago
        limiter.calls.append(time.time() - 70.0)
        limiter.acquire()
        assert len(limiter.calls) == 1


class TestTwelveDataProvider:
    """Test Twelve Data provider with mocked HTTP payloads."""

    @patch("requests.Session.get")
    def test_get_latest_quote_success(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "symbol": "EUR/USD",
            "close": "1.0875",
            "bid": "1.0874",
            "ask": "1.0876",
            "percent_change": "0.15",
            "high": "1.0890",
            "low": "1.0830",
            "datetime": "2026-11-22 14:30:00",
        }
        mock_get.return_value = mock_resp

        provider = TwelveDataProvider(api_key="test_key")
        quote = provider.get_latest_quote("EUR/USD")

        assert quote.symbol == "EURUSD"
        assert quote.price == 1.0875
        assert quote.bid == 1.0874
        assert quote.ask == 1.0876
        assert round(quote.spread, 5) == 0.0002
        assert quote.provider == "twelvedata"
        assert quote.asset_class == "FOREX"

    @patch("requests.Session.get")
    def test_get_historical_candles_success(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "meta": {"symbol": "EUR/USD", "interval": "15min"},
            "values": [
                {"datetime": "2026-11-22 10:00:00", "open": "1.0850", "high": "1.0865", "low": "1.0845", "close": "1.0860"},
                {"datetime": "2026-11-22 10:15:00", "open": "1.0860", "high": "1.0870", "low": "1.0855", "close": "1.0868"},
            ],
            "status": "ok",
        }
        mock_get.return_value = mock_resp

        provider = TwelveDataProvider(api_key="test_key")
        candles = provider.get_historical_candles("EUR/USD", "15m", outputsize=2)

        assert len(candles) == 2
        assert candles[0].timestamp == "2026-11-22T10:00:00Z"
        assert candles[1].timestamp == "2026-11-22T10:15:00Z"
        assert candles[0].close == 1.0860
        assert candles[1].close == 1.0868

    @patch("requests.Session.get")
    def test_rate_limit_error_handling(self, mock_get):
        # First call returns Twelve Data error payload
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "status": "error",
            "code": 401,
            "message": "Invalid API key provided",
        }
        mock_get.return_value = mock_resp

        provider = TwelveDataProvider(api_key="bad_key")
        with pytest.raises(RuntimeError) as exc_info:
            provider.get_latest_quote("EUR/USD")
        assert "Twelve Data API returned error 401" in str(exc_info.value)


class TestYahooForexProvider:
    """Test Yahoo Finance fallback provider."""

    @patch("requests.Session.get")
    def test_get_latest_quote_yahoo(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "chart": {
                "result": [{
                    "meta": {
                        "regularMarketPrice": 1.2985,
                        "chartPreviousClose": 1.2950,
                        "regularMarketDayHigh": 1.3000,
                        "regularMarketDayLow": 1.2940,
                        "regularMarketTime": 1732276800,
                    }
                }]
            }
        }
        mock_get.return_value = mock_resp

        provider = YahooForexProvider()
        quote = provider.get_latest_quote("GBP/USD")

        assert quote.symbol == "GBPUSD"
        assert quote.price == 1.2985
        assert quote.provider == "yahoo"
        assert quote.asset_class == "FOREX"

    @patch("requests.Session.get")
    def test_xau_usd_commodity_mapping(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "chart": {
                "result": [{
                    "meta": {
                        "regularMarketPrice": 2748.50,
                        "chartPreviousClose": 2735.00,
                        "regularMarketTime": 1732276800,
                    }
                }]
            }
        }
        mock_get.return_value = mock_resp

        provider = YahooForexProvider()
        quote = provider.get_latest_quote("XAU/USD")

        assert quote.symbol == "XAUUSD"
        assert quote.price == 2748.50
        assert quote.asset_class == "METAL"


class TestForexCandleStore:
    """Test SQLite candle persistence, indexing, and deduplication."""

    def test_save_and_retrieve_candles(self):
        store = ForexCandleStore(db_path=":memory:")
        candles = [
            ForexCandle("EUR/USD", "15m", "2026-11-22T08:00:00Z", 1.0800, 1.0820, 1.0790, 1.0815, 100.0, True, "test"),
            ForexCandle("EUR/USD", "15m", "2026-11-22T08:15:00Z", 1.0815, 1.0830, 1.0810, 1.0825, 150.0, True, "test"),
        ]

        saved = store.save_candles(candles)
        assert saved == 2

        retrieved = store.get_candles("EUR/USD", "15m")
        assert len(retrieved) == 2
        assert retrieved[0].timestamp == "2026-11-22T08:00:00Z"
        assert retrieved[1].timestamp == "2026-11-22T08:15:00Z"

    def test_deduplication_on_conflict(self):
        store = ForexCandleStore(db_path=":memory:")
        c1 = ForexCandle("EUR/USD", "15m", "2026-11-22T08:00:00Z", 1.0800, 1.0820, 1.0790, 1.0815, 100.0, True, "provider1")
        store.save_candles([c1])
        assert store.get_candle_count("EUR/USD", "15m") == 1

        # Save duplicate with updated close price
        c2 = ForexCandle("EUR/USD", "15m", "2026-11-22T08:00:00Z", 1.0800, 1.0825, 1.0790, 1.0820, 120.0, True, "provider2")
        store.save_candles([c2])

        assert store.get_candle_count("EUR/USD", "15m") == 1
        fetched = store.get_latest_candle("EUR/USD", "15m")
        assert fetched.close == 1.0820
        assert fetched.provider == "provider2"


class TestForexDataManager:
    """Test unified manager orchestration, caching, and failover."""

    def test_manager_supported_instruments(self):
        store = ForexCandleStore(db_path=":memory:")
        manager = ForexDataManager(store=store)
        instruments = manager.get_supported_instruments()

        assert len(instruments) >= 4
        symbols = [item["symbol"] for item in instruments]
        assert "XAUUSD" in symbols
        assert "XAGUSD" in symbols
        assert "EURUSD" in symbols
        assert "GBPUSD" in symbols
        assert "USDJPY" not in symbols

        # Verify XAUUSD and XAGUSD are identified as METAL / commodity
        xau = next(item for item in instruments if item["symbol"] == "XAUUSD")
        assert xau["asset_class"] == "METAL"
        assert xau["is_commodity"] is True

    def test_manager_failover_to_fallback(self):
        store = ForexCandleStore(db_path=":memory:")
        mock_primary = MagicMock(spec=TwelveDataProvider)
        mock_primary.provider_name = "twelvedata"
        mock_primary.get_latest_quote.side_effect = RuntimeError("Twelve Data quota exhausted")

        mock_fallback = MagicMock(spec=YahooForexProvider)
        mock_fallback.provider_name = "yahoo"
        mock_fallback.get_latest_quote.return_value = ForexQuote(
            symbol="EUR/USD", price=1.0865, provider="yahoo", asset_class="forex"
        )

        manager = ForexDataManager(
            store=store,
            primary_provider=mock_primary,
            fallback_provider=mock_fallback,
        )

        quote = manager.get_latest_quote("EUR/USD")
        assert quote.price == 1.0865
        assert quote.provider == "yahoo"
        mock_primary.get_latest_quote.assert_called_once()
        mock_fallback.get_latest_quote.assert_called_once()
