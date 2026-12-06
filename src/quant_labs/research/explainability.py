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


IMPORTANCE_METHOD_LABELS: Dict[str, str] = {
    "lightgbm_split_importance": "LightGBM Split Importance",
    "xgboost_gain_importance": "XGBoost Gain Importance",
    "random_forest_impurity_importance": "RandomForest Mean Decrease Impurity",
    "native_feature_importance": "Native Model Feature Importance",
    "validation_permutation_importance": "Validation Permutation Importance (ΔMAE)",
}


class FeatureExplainabilityEngine:
    """
    Computes normalized feature importances and domain-category rollups.
    Never invents importance weights for baseline models lacking learnable weights.
    """

    @staticmethod
    def _clean_vector(vals: Any) -> Optional[np.ndarray]:
        if vals is None:
            return None
        arr = np.asarray(vals, dtype=float)
        if arr.ndim != 1:
            arr = arr.reshape(-1)
        return np.abs(np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0))

    @staticmethod
    def _normalize_vector(vals: np.ndarray) -> np.ndarray:
        cleaned = np.abs(np.nan_to_num(np.asarray(vals, dtype=float), nan=0.0, posinf=0.0, neginf=0.0))
        total = float(np.sum(cleaned))
        if not np.isfinite(total) or total <= 0.0:
            return np.zeros_like(cleaned, dtype=float)
        return cleaned / total

    def explain_model(
        self,
        model: Any,
        feature_names: Sequence[str],
        X_val: Optional[np.ndarray] = None,
        y_val_return: Optional[np.ndarray] = None,
        top_k: int = 12,
        model_name: Optional[str] = None,
        dataset_version: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Extracts feature importance from a fitted research model (native tree importances
        or out-of-sample CV validation permutation importance when X_val is provided).
        """
        resolved_model_name = (
            model_name
            or getattr(model, "model_name", None)
            or (type(model).__name__ if model is not None else "Unknown")
        )
        base_meta: Dict[str, Any] = {
            "schema_version": 2,
            "model_name": resolved_model_name,
            "dataset_version": dataset_version,
        }

        if resolved_model_name.lower().startswith("naive"):
            return {
                **base_meta,
                "supported": False,
                "status_category": "unsupported_model",
                "reason": (
                    "NaiveBaseline uses a deterministic zero-drift statistical prior without "
                    "learned feature weights or input sensitivity."
                ),
            }

        if model is None or not getattr(model, "is_fitted", False):
            return {
                **base_meta,
                "supported": False,
                "status_category": "unavailable_data",
                "reason": "No fitted validation model artifact is available for this evaluation run.",
            }

        if not feature_names:
            return {
                **base_meta,
                "supported": False,
                "status_category": "unavailable_data",
                "reason": "Feature name list is empty for this evaluation run.",
            }

        raw_imp: Optional[np.ndarray] = None
        method = str(getattr(model, "importance_method_name", "native_feature_importance"))
        native_error: Optional[str] = None

        # 1. Native model-provided feature importance (LightGBM / XGBoost / RandomForest)
        if hasattr(model, "get_feature_importances"):
            try:
                candidate = self._clean_vector(model.get_feature_importances())
                if candidate is not None and len(candidate) == len(feature_names) and float(np.sum(candidate)) > 0.0:
                    raw_imp = candidate
            except Exception as exc:  # pragma: no cover - defensive error capture
                native_error = str(exc)

        # 2. Out-of-sample CV validation permutation importance (never untouched holdout test data)
        if raw_imp is None:
            if X_val is not None and y_val_return is not None and len(X_val) >= 5 and len(X_val) == len(y_val_return):
                try:
                    method = "validation_permutation_importance"
                    raw_imp = self._clean_vector(self._permutation_importance(model, X_val, y_val_return))
                except Exception as exc:
                    return {
                        **base_meta,
                        "supported": False,
                        "status_category": "calculation_error",
                        "reason": f"Feature attribution calculation failed: {exc}",
                    }
            elif native_error is not None:
                return {
                    **base_meta,
                    "supported": False,
                    "status_category": "calculation_error",
                    "reason": f"Native feature importance extraction failed: {native_error}",
                }
            elif X_val is not None and len(X_val) < 5:
                return {
                    **base_meta,
                    "supported": False,
                    "status_category": "unavailable_data",
                    "reason": f"Insufficient validation samples ({len(X_val)}) for permutation attribution (need >= 5).",
                }
            else:
                return {
                    **base_meta,
                    "supported": False,
                    "status_category": "unavailable_data",
                    "reason": (
                        f"{resolved_model_name} requires out-of-sample validation data to compute "
                        "permutation feature attributions."
                    ),
                }

        if raw_imp is None or len(raw_imp) != len(feature_names):
            return {
                **base_meta,
                "supported": False,
                "status_category": "calculation_error",
                "reason": "Feature attribution vector length does not match the model feature schema.",
            }

        total_raw = float(np.sum(raw_imp))
        if not np.isfinite(total_raw) or total_raw <= 0.0:
            return {
                **base_meta,
                "supported": False,
                "status_category": "unavailable_data",
                "reason": (
                    f"{resolved_model_name} produced zero non-trivial feature sensitivity across "
                    "validation inputs (flat response surface)."
                ),
            }

        norm_imp = self._normalize_vector(raw_imp)
        features_ranked: List[Dict[str, Any]] = []
        domain_totals_raw: Dict[str, float] = {}

        for name, score in zip(feature_names, norm_imp):
            domain = FEATURE_DOMAIN_MAP.get(name, "Other")
            raw_score = float(score)
            val = round(raw_score, 4)
            features_ranked.append({
                "feature": name,
                "domain": domain,
                "importance": val,
                "importance_pct": round(raw_score * 100.0, 2),
            })
            domain_totals_raw[domain] = domain_totals_raw.get(domain, 0.0) + raw_score

        features_ranked.sort(key=lambda d: (-d["importance_pct"], d["feature"]))
        domain_ranked = sorted(
            [
                {
                    "domain": k,
                    "importance": round(v, 4),
                    "importance_pct": round(v * 100.0, 2),
                }
                for k, v in domain_totals_raw.items()
            ],
            key=lambda d: (-d["importance_pct"], d["domain"]),
        )

        return {
            **base_meta,
            "supported": True,
            "status_category": "supported",
            "method": method,
            "method_label": IMPORTANCE_METHOD_LABELS.get(method, method.replace("_", " ").title()),
            "top_features": features_ranked[:top_k],
            "domain_breakdown": domain_ranked,
            "disclaimer": (
                "Feature attributions reflect predictive contribution within historical model weights, "
                "not causal macroeconomic proof."
            ),
        }

    @staticmethod
    def _predict_returns(model: Any, X: np.ndarray) -> np.ndarray:
        if hasattr(model, "predict_batch_returns"):
            preds = np.asarray(model.predict_batch_returns(X), dtype=float)
            return np.nan_to_num(preds, nan=0.0, posinf=0.0, neginf=0.0)
        sym = getattr(model, "_symbol", "EUR/USD")
        tf = getattr(model, "_timeframe", "15m")
        preds = np.array(
            [model.predict(X[i : i + 1], 1.0, "eval", sym, tf).expected_return for i in range(len(X))],
            dtype=float,
        )
        return np.nan_to_num(preds, nan=0.0, posinf=0.0, neginf=0.0)

    def _permutation_importance(
        self,
        model: Any,
        X_val: np.ndarray,
        y_val_return: np.ndarray,
    ) -> np.ndarray:
        """Computes out-of-sample MAE increase per shuffled feature column."""
        X_arr = np.asarray(X_val, dtype=float)
        y_arr = np.nan_to_num(np.asarray(y_val_return, dtype=float), nan=0.0, posinf=0.0, neginf=0.0)
        rng = np.random.default_rng(42)
        base_preds = self._predict_returns(model, X_arr)
        base_mae = float(np.mean(np.abs(y_arr - base_preds)))
        n_features = X_arr.shape[1]
        importances = np.zeros(n_features, dtype=float)

        n_repeats = 2
        for col in range(n_features):
            deltas: List[float] = []
            X_perm = X_arr.copy()
            for _ in range(n_repeats):
                X_perm[:, col] = rng.permutation(X_arr[:, col])
                perm_preds = self._predict_returns(model, X_perm)
                perm_mae = float(np.mean(np.abs(y_arr - perm_preds)))
                deltas.append(max(0.0, perm_mae - base_mae))
            importances[col] = float(np.mean(deltas))
        return importances
