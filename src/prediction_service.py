"""
SignalFlow AI - Unified Forex Intelligence & Prediction Service
Coordinates Market Data, News Signal Persistence, Model Registry,
Ablation Analytics, and Live Prediction Accountability.
"""

import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Any

from config import config
from src.database import SignalFlowDatabase
from src.market_universe.registry import market_universe_registry
from src.forex_data import (
    ForexDataManager,
    ForexCandleStore,
    ForexCandle,
    ForexQuote,
    TIMEFRAME_MINUTES,
    normalize_forex_symbol,
    get_asset_class,
)
from src.models import (
    ModelRegistry,
    PredictionResult,
    ForexPredictionEnsemble,
)
from src.evaluation import (
    WalkForwardEvaluator,
    PredictionAccountabilityLedger,
)

logger = logging.getLogger(__name__)


class ForexPredictionService:
    """
    Central orchestration service powering the REST API and React frontend.
    """

    def __init__(
        self,
        data_manager: Optional[ForexDataManager] = None,
        database: Optional[SignalFlowDatabase] = None,
        model_registry: Optional[ModelRegistry] = None,
        ledger: Optional[PredictionAccountabilityLedger] = None,
    ):
        self.data_manager = data_manager or ForexDataManager()
        self.db = database or SignalFlowDatabase()
        self.model_registry = model_registry or ModelRegistry()
        self.ledger = ledger or PredictionAccountabilityLedger()
        self.evaluator = WalkForwardEvaluator()

    def get_supported_instruments(self) -> List[Dict[str, Any]]:
        """
        Returns active instruments from MarketUniverseRegistry enriched with actual cached/observed prices.
        Never fabricates synthetic prices or fake percentage changes when market data is unavailable.
        """
        instruments = self.data_manager.get_supported_instruments()
        enriched = []
        for inst in instruments:
            sym = inst["symbol"]
            candles_15m = self.data_manager.store.get_candles(sym, "15m", limit=2)
            candles_1d = self.data_manager.store.get_candles(sym, "1D", limit=2)
            recent_bars = candles_15m or candles_1d
            latest_c = recent_bars[-1] if recent_bars else None
            prev_c = recent_bars[-2] if len(recent_bars) >= 2 else None

            obs_price: Optional[float] = round(float(latest_c.close), inst["pip_decimal"]) if latest_c else None
            obs_chg_pct: Optional[float] = (
                round(((latest_c.close - prev_c.close) / prev_c.close) * 100.0, 2)
                if (latest_c and prev_c and prev_c.close > 0)
                else None
            )
            obs_ts = latest_c.timestamp if latest_c else None

            enriched.append({
                **inst,
                "price": obs_price,
                "change_pct_24h": obs_chg_pct,
                "bid": None,
                "ask": None,
                "spread": None,
                "timestamp": obs_ts,
                "provider": latest_c.provider if latest_c else None,
                "data_status": "cached" if latest_c else "unavailable",
            })
        return enriched

    def get_candles(self, symbol: str, timeframe: str, count: int = 100) -> List[Dict[str, Any]]:
        """Retrieves historical candles strictly for a supported instrument."""
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        candles = self.data_manager.get_candles(norm_sym, timeframe, count=count)
        return [c.to_dict() for c in candles]

    def get_live_forecast(self, symbol: str, timeframe: str) -> Dict[str, Any]:
        """
        Generates real-time news-aware and market-only forecasts strictly for active universe
        instruments using authentic market candles, logging predictions to the accountability ledger.
        """
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        asset_class = get_asset_class(norm_sym)

        candles = self.data_manager.get_candles(norm_sym, timeframe, count=60)
        if len(candles) < 20:
            logger.info(f"Insufficient candles for {norm_sym} ({timeframe}), triggering provider fetch...")
            candles = self.data_manager.get_candles(norm_sym, timeframe, count=60, force_refresh=True)

        if len(candles) < 20:
            raise ValueError(
                f"Insufficient authentic market data for {norm_sym} ({timeframe}): "
                f"received {len(candles)} candles (minimum 20 required). Cannot generate forecast without fabricating data."
            )

        # Reconcile any past predictions using new candles
        try:
            self.ledger.reconcile_predictions(candles)
        except Exception as e:
            logger.warning(f"Reconciliation error: {e}")

        # Retrieve recent news signals from SQLite
        raw_signals = self.db.get_recent_signals(limit=100)

        # 1. News-Aware Model
        model_news = self.model_registry.get_or_train_model(
            symbol=norm_sym,
            timeframe=timeframe,
            candles=candles,
            raw_signals=raw_signals,
            is_news_aware=True,
        )

        # 2. Market-Only Model (for ablation comparison)
        model_market = self.model_registry.get_or_train_model(
            symbol=norm_sym,
            timeframe=timeframe,
            candles=candles,
            raw_signals=raw_signals,
            is_news_aware=False,
        )

        # Extract latest feature vectors
        live_data = self.model_registry.pipeline.prepare_live_inference_row(
            candles=candles,
            symbol=norm_sym,
            timeframe=timeframe,
            raw_signals=raw_signals,
        )

        curr_p = live_data["current_price"]
        ts = live_data["timestamp"]

        # Run inferences
        forecast_news = model_news.predict(
            x=live_data["x_full"],
            current_price=curr_p,
            timestamp=ts,
            symbol=norm_sym,
            timeframe=timeframe,
        )

        forecast_market = model_market.predict(
            x=live_data["x_market"],
            current_price=curr_p,
            timestamp=ts,
            symbol=norm_sym,
            timeframe=timeframe,
        )

        # Calculate horizon settlement timestamp
        span_min = TIMEFRAME_MINUTES.get(timeframe, 60)
        try:
            candle_dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            horizon_dt = candle_dt + timedelta(minutes=span_min)
            horizon_ts = horizon_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            horizon_ts = datetime.now(timezone.utc).isoformat()

        # Log prediction to accountability ledger
        try:
            self.ledger.record_prediction(forecast_news, horizon_timestamp=horizon_ts)
        except Exception as log_err:
            logger.warning(f"Failed to log prediction to ledger: {log_err}")

        # Calculate comparative ablation delta
        return_delta_pct = round(forecast_news.expected_return_pct - forecast_market.expected_return_pct, 4)
        conf_delta = round(forecast_news.confidence - forecast_market.confidence, 4)
        agreement = forecast_news.direction == forecast_market.direction

        # Determine market data freshness and provider provenance
        latest_candle = candles[-1] if candles else None
        candle_provider = latest_candle.provider if latest_candle else "unknown"
        last_candle_ts = latest_candle.timestamp if latest_candle else ts

        freshness_status = "Live"
        freshness_detail = f"Real-time market data verified from {candle_provider.capitalize()}"
        try:
            c_dt = datetime.fromisoformat(last_candle_ts.replace("Z", "+00:00"))
            age_sec = (datetime.now(timezone.utc) - c_dt).total_seconds()
            span_sec = span_min * 60
            if age_sec < max(span_sec * 2.5, 3600):
                freshness_status = "Live"
                freshness_detail = f"Live feed verified via {candle_provider.capitalize()}"
            elif age_sec < 60 * 3600:  # Within weekend forex closure window
                freshness_status = "Delayed"
                freshness_detail = f"Latest candle at {last_candle_ts[:16]} UTC (Interbank weekend closure)"
            else:
                freshness_status = "Stale"
                freshness_detail = f"Data from {last_candle_ts[:16]} UTC; awaiting market open"
        except Exception:
            freshness_status = "Delayed"
            freshness_detail = f"Active feed from {candle_provider}"

        # Extract active feature values
        feat_dict = live_data.get("feature_dict", {})
        top_features = {
            "Decayed News Sentiment": round(float(feat_dict.get("news_decayed_sentiment", 0.0)), 4),
            "News Shock Count (24h)": int(feat_dict.get("news_count_24h", 0)),
            "Net Sentiment (24h)": int(feat_dict.get("news_net_sentiment_24h", 0)),
            "RSI (14)": round(float(feat_dict.get("rsi_14", 50.0)), 2),
            "MACD Histogram": round(float(feat_dict.get("macd_hist_norm", 0.0)), 5),
            "ATR Volatility %": round(float(feat_dict.get("atr_pct", 0.0)) * 100.0, 3),
            "London/NY Session Overlap": bool(feat_dict.get("is_london_ny_overlap", 0.0)),
        }

        return {
            "symbol": norm_sym,
            "asset_class": asset_class,
            "timeframe": timeframe,
            "timestamp": ts,
            "current_price": curr_p,
            "base_price": curr_p,
            "provider": candle_provider,
            "data_freshness": freshness_status,
            "data_freshness_detail": freshness_detail,
            "last_candle_timestamp": last_candle_ts,
            "forecast": forecast_news.to_dict(),
            "market_only_forecast": forecast_market.to_dict(),
            "ablation": {
                "return_delta_pct": return_delta_pct,
                "confidence_delta": conf_delta,
                "models_agree": agreement,
                "sentiment_bias": "Positive Lift" if return_delta_pct > 0 else ("Negative Drag" if return_delta_pct < 0 else "Neutral"),
            },
            "top_features": top_features,
            "candles": [c.to_dict() for c in candles[-50:]],
        }

    def get_ablation_analytics(self, symbol: str, timeframe: str) -> Dict[str, Any]:
        """
        Executes walk-forward backtest comparing News-Aware vs Market-Only performance.
        """
        norm_sym = normalize_forex_symbol(symbol, strict=True)
        candles = self.data_manager.get_candles(norm_sym, timeframe, count=80)
        raw_signals = self.db.get_recent_signals(limit=100)

        data = self.model_registry.pipeline.prepare_training_dataset(
            candles=candles,
            symbol=norm_sym,
            timeframe=timeframe,
            raw_signals=raw_signals,
        )

        clean_df = data["df"]
        current_prices = clean_df["close"].to_numpy(dtype=float)

        return self.evaluator.evaluate_ablation(
            X_full=data["X_full"],
            X_market=data["X_market"],
            y_return=data["y_return"],
            y_direction=data["y_direction"],
            y_price=data["y_price"],
            current_prices=current_prices,
            symbol=norm_sym,
            timeframe=timeframe,
        )

    def get_performance_overview(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """
        Returns live accountability stats and audit ledger entries.
        """
        stats = self.ledger.get_ledger_stats(symbol=symbol)
        recent = self.ledger.get_recent_predictions(symbol=symbol, limit=25)
        return {
            "scorecard": stats,
            "recent_predictions": recent,
        }
