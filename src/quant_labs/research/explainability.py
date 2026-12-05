"""
SignalFlow AI - Feature Explainability & Attribution Engine
Computes model-backed feature importance across LightGBM, XGBoost, RandomForest,
and permutation importance, grouped by quantitative finance domain categories.
Distinguishes statistical model attribution from causal economic proof.
"""

from typing import Any, Dict, List, Optional, Sequence
import numpy as np

FEATURE_DOMAIN_MAP: Dict[str, str] = {
    "return_1": "Historical Returns",
    "return_3": "Historical Returns",
    "return_5": "Historical Returns",
    "return_12": "Historical Returns",
    "return_24": "Historical Returns",
    "dist_to_ema_9": "EMA",
    "dist_to_ema_21": "EMA",
    "dist_to_ema_50": "EMA",
    "ema_spread_9_21": "EMA",
    "rsi_14": "RSI",
    "macd_hist_norm": "MACD",
    "atr_pct": "ATR",
    "bb_width": "Volatility",
    "bb_pct_b": "Volatility",
    "volatility_12": "Volatility",
    "volatility_24": "Volatility",
    "high_low_ratio": "Candle Geometry",
    "body_to_range_ratio": "Candle Geometry",
    "upper_shadow_ratio": "Candle Geometry",
    "lower_shadow_ratio": "Candle Geometry",
    "hour_sin": "Session & Time",
    "hour_cos": "Session & Time",
    "day_sin": "Session & Time",
    "day_cos": "Session & Time",
    "is_tokyo_session": "Session & Time",
    "is_london_session": "Session & Time",
    "is_ny_session": "Session & Time",
    "is_london_ny_overlap": "Session & Time",
    "is_tokyo_london_overlap": "Session & Time",
    "is_friday_evening": "Session & Time",
    "is_sunday_open": "Session & Time",
    "news_decayed_sentiment": "News Sentiment",
    "news_count_6h": "News Sentiment",
    "news_count_24h": "News Sentiment",
    "news_net_sentiment_24h": "News Sentiment",
    "news_hours_since_last": "News Sentiment",
    "news_impact_sum_6h": "Market Impact",
    "news_impact_sum_24h": "Market Impact",
    "news_max_impact_24h": "Market Impact",
    "news_has_critical_event_24h": "Market Impact",
    "cross_usd_basket_ret_1": "Cross-Currency",
    "cross_usd_basket_ret_4": "Cross-Currency",
    "cross_eur_gbp_ret_1": "Cross-Currency",
    "cross_dispersion_1": "Cross-Currency",
}


class FeatureExplainabilityEngine:
    """
    Computes normalized feature importances and domain-category rollups.
    Never invents importance weights for baseline models lacking learnable weights.
    """

    @staticmethod
    def _normalize_vector(vals: np.ndarray) -> np.ndarray:
        vals = np.abs(np.nan_to_num(vals, nan=0.0))
        total = float(np.sum(vals))
        if total <= 0:
            return np.zeros_like(vals, dtype=float)
        return vals / total

    def explain_model(
        self,
        model: Any,
        feature_names: Sequence[str],
        X_val: Optional[np.ndarray] = None,
        y_val_return: Optional[np.ndarray] = None,
        top_k: int = 12,
    ) -> Dict[str, Any]:
        """
        Extracts feature importance from a fitted research model (native tree importances
        or validation permutation importance when X_val is provided).
        """
        if not getattr(model, "is_fitted", False):
            return {"supported": False, "reason": "Model is not fitted."}

        if getattr(model, "model_name", "").lower().startswith("naive"):
            return {
                "supported": False,
                "reason": "Naive baseline uses zero-drift prior without learned feature weights.",
            }

        raw_imp: Optional[np.ndarray] = None
        method = "native_feature_importance"

        # 1. Native model-provided feature importance (LightGBM / XGBoost / RandomForest)
        if hasattr(model, "get_feature_importances"):
            raw_imp = model.get_feature_importances()

        # 2. Fallback to permutation importance on validation data (never training data)
        if (raw_imp is None or float(np.sum(np.abs(raw_imp))) == 0.0) and X_val is not None and y_val_return is not None and len(X_val) >= 5:
            method = "validation_permutation_importance"
            raw_imp = self._permutation_importance(model, X_val, y_val_return)

        if raw_imp is None or len(raw_imp) != len(feature_names):
            return {
                "supported": False,
                "reason": "Selected model architecture does not expose compatible feature attributions.",
            }

        norm_imp = self._normalize_vector(np.asarray(raw_imp, dtype=float))
        features_ranked: List[Dict[str, Any]] = []
        domain_totals: Dict[str, float] = {}

        for name, score in zip(feature_names, norm_imp):
            domain = FEATURE_DOMAIN_MAP.get(name, "Other")
            val = round(float(score), 4)
            features_ranked.append({
                "feature": name,
                "domain": domain,
                "importance": val,
            })
            domain_totals[domain] = round(domain_totals.get(domain, 0.0) + val, 4)

        features_ranked.sort(key=lambda d: d["importance"], reverse=True)
        domain_ranked = sorted(
            [{"domain": k, "importance": v} for k, v in domain_totals.items()],
            key=lambda d: d["importance"],
            reverse=True,
        )

        return {
            "supported": True,
            "method": method,
            "top_features": features_ranked[:top_k],
            "domain_breakdown": domain_ranked,
            "disclaimer": (
                "Feature attributions reflect predictive contribution within historical model weights, "
                "not causal macroeconomic proof."
            ),
        }

    def _permutation_importance(
        self,
        model: Any,
        X_val: np.ndarray,
        y_val_return: np.ndarray,
    ) -> np.ndarray:
        """Computes out-of-sample MAE increase per shuffled feature column."""
        rng = np.random.default_rng(42)
        base_preds = np.array([
            model.predict(X_val[i : i + 1], 1.0, "eval", model._symbol, model._timeframe).expected_return
            for i in range(len(X_val))
        ])
        base_mae = float(np.mean(np.abs(y_val_return - base_preds)))
        n_features = X_val.shape[1]
        importances = np.zeros(n_features, dtype=float)

        for col in range(n_features):
            X_perm = X_val.copy()
            X_perm[:, col] = rng.permutation(X_perm[:, col])
            perm_preds = np.array([
                model.predict(X_perm[i : i + 1], 1.0, "eval", model._symbol, model._timeframe).expected_return
                for i in range(len(X_perm))
            ])
            perm_mae = float(np.mean(np.abs(y_val_return - perm_preds)))
            importances[col] = max(0.0, perm_mae - base_mae)
        return importances
