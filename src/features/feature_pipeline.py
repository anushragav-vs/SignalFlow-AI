"""
SignalFlow AI - Unified Feature Pipeline
Orchestrates technical, temporal, and news-sentiment feature calculations.
Provides cleanly separated feature matrices for full models and market-only ablations.
"""

import logging
from typing import List, Dict, Any, Optional, Tuple
import numpy as np
import pandas as pd

from src.forex_data.base import ForexCandle, get_asset_class, normalize_forex_symbol
from src.features.technical_features import compute_technical_indicators
from src.features.temporal_features import compute_temporal_features
from src.features.news_features import compute_news_features_for_series
from src.features.targets import compute_prediction_targets

logger = logging.getLogger(__name__)

MARKET_FEATURE_COLS = [
    "return_1",
    "return_3",
    "return_5",
    "return_12",
    "return_24",
    "dist_to_ema_9",
    "dist_to_ema_21",
    "dist_to_ema_50",
    "ema_spread_9_21",
    "rsi_14",
    "macd_hist_norm",
    "atr_pct",
    "bb_width",
    "bb_pct_b",
    "volatility_12",
    "volatility_24",
    "high_low_ratio",
    "body_to_range_ratio",
    "upper_shadow_ratio",
    "lower_shadow_ratio",
    "hour_sin",
    "hour_cos",
    "day_sin",
    "day_cos",
    "is_tokyo_session",
    "is_london_session",
    "is_ny_session",
    "is_london_ny_overlap",
    "is_tokyo_london_overlap",
    "is_friday_evening",
    "is_sunday_open",
]

NEWS_FEATURE_COLS = [
    "news_decayed_sentiment",
    "news_count_6h",
    "news_count_24h",
    "news_impact_sum_6h",
    "news_impact_sum_24h",
    "news_net_sentiment_24h",
    "news_max_impact_24h",
    "news_has_critical_event_24h",
    "news_hours_since_last",
]

FULL_FEATURE_COLS = MARKET_FEATURE_COLS + NEWS_FEATURE_COLS


class FeaturePipeline:
    """
    Unified transformer generating ML-ready feature matrices and targets
    under strict zero-lookahead temporal integrity.
    """

    def __init__(
        self,
        warmup_periods: int = 30,
        half_life_hours: float = 12.0,
    ):
        self.warmup_periods = warmup_periods
        self.half_life_hours = half_life_hours

    def transform(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        raw_signals: Optional[List[Dict[str, Any]]] = None,
        include_targets: bool = True,
        drop_warmup: bool = True,
    ) -> pd.DataFrame:
        """
        Executes the full pipeline:
        Candles -> Technical Indicators -> Temporal Features -> News Alignment -> Targets
        """
        if not candles:
            return pd.DataFrame()

        asset_class = get_asset_class(symbol)

        # Step 1: Technical indicators
        df = compute_technical_indicators(candles)

        # Step 2: Temporal session features (asset-class calendar aware)
        df = compute_temporal_features(df, asset_class=asset_class)

        # Step 3: Zero-lookahead news features
        signals = raw_signals or []
        df = compute_news_features_for_series(
            df=df,
            symbol=symbol,
            raw_signals=signals,
            half_life_hours=self.half_life_hours,
        )

        # Step 4: Targets
        if include_targets:
            df = compute_prediction_targets(df=df, timeframe=timeframe, asset_class=asset_class)

        # Step 5: Warmup trimming
        if drop_warmup and len(df) > self.warmup_periods:
            df = df.iloc[self.warmup_periods:].reset_index(drop=True)

        return df

    def prepare_training_dataset(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        raw_signals: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Generates full and market-only feature matrices along with regression
        and classification targets for training. Drops trailing NaN target rows.
        """
        df = self.transform(
            candles=candles,
            symbol=symbol,
            timeframe=timeframe,
            raw_signals=raw_signals,
            include_targets=True,
            drop_warmup=True,
        )

        # Drop the last row which has NaN target
        valid_mask = ~df["target_forward_return"].isna()
        clean_df = df[valid_mask].copy().reset_index(drop=True)

        # Fill any remaining NaNs in features with column median or 0
        clean_df[FULL_FEATURE_COLS] = clean_df[FULL_FEATURE_COLS].fillna(0.0)

        X_full = clean_df[FULL_FEATURE_COLS].to_numpy(dtype=np.float32)
        X_market = clean_df[MARKET_FEATURE_COLS].to_numpy(dtype=np.float32)
        y_return = clean_df["target_forward_return"].to_numpy(dtype=np.float32)
        y_direction = clean_df["target_direction"].to_numpy(dtype=np.int64)
        y_price = clean_df["target_future_price"].to_numpy(dtype=np.float32)

        return {
            "df": clean_df,
            "X_full": X_full,
            "X_market": X_market,
            "y_return": y_return,
            "y_direction": y_direction,
            "y_price": y_price,
            "timestamps": clean_df["timestamp"].tolist(),
            "feature_names_full": FULL_FEATURE_COLS,
            "feature_names_market": MARKET_FEATURE_COLS,
            "feature_names_news": NEWS_FEATURE_COLS,
        }

    def prepare_live_inference_row(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        raw_signals: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Extracts feature vectors for the very latest candle for real-time inference.
        """
        df = self.transform(
            candles=candles,
            symbol=symbol,
            timeframe=timeframe,
            raw_signals=raw_signals,
            include_targets=False,
            drop_warmup=False,
        )
        if df.empty:
            raise ValueError(f"No candles provided for {symbol}")

        latest_row = df.iloc[-1]
        x_full = latest_row[FULL_FEATURE_COLS].fillna(0.0).to_numpy(dtype=np.float32).reshape(1, -1)
        x_market = latest_row[MARKET_FEATURE_COLS].fillna(0.0).to_numpy(dtype=np.float32).reshape(1, -1)

        return {
            "x_full": x_full,
            "x_market": x_market,
            "timestamp": str(latest_row["timestamp"]),
            "current_price": float(latest_row["close"]),
            "feature_dict": latest_row[FULL_FEATURE_COLS].to_dict(),
        }
