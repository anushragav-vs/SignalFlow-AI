"""
SignalFlow AI - Controlled Feature-Group Ablation Engine (Experiments A-E)
Evaluates incremental predictive contribution across:
  A: Technical Indicators Only
  B: Technical Indicators + Volatility & Sessions
  C: Technical Indicators + Volatility + News Sentiment
  D: Technical Indicators + News Sentiment + Market Impact
  E: Technical Indicators + News Intelligence + Cross-Currency Features
All groups share identical chronological evaluation windows and model hyperparameters.
"""

from typing import Any, Dict, List, Optional, Sequence
import numpy as np
import pandas as pd

from src.features.feature_pipeline import FeaturePipeline
from src.forex_data.base import ForexCandle, normalize_forex_symbol
from src.forex_data.candle_store import ForexCandleStore
from src.quant_labs.research.experiment_tracker import (
    ExperimentTracker,
    compute_dataset_version,
)
from src.quant_labs.research.models_zoo import build_research_model
from src.quant_labs.research.walk_forward import ResearchWalkForwardEngine

TECH_ONLY_COLS = [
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
    "high_low_ratio",
    "body_to_range_ratio",
    "upper_shadow_ratio",
    "lower_shadow_ratio",
]

VOLATILITY_SESSION_COLS = [
    "atr_pct",
    "bb_width",
    "bb_pct_b",
    "volatility_12",
    "volatility_24",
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

NEWS_SENTIMENT_COLS = [
    "news_decayed_sentiment",
    "news_count_6h",
    "news_count_24h",
    "news_net_sentiment_24h",
    "news_hours_since_last",
]

MARKET_IMPACT_COLS = [
    "news_impact_sum_6h",
    "news_impact_sum_24h",
    "news_max_impact_24h",
    "news_has_critical_event_24h",
]

CROSS_CURRENCY_COLS = [
    "cross_usd_basket_ret_1",
    "cross_usd_basket_ret_4",
    "cross_eur_gbp_ret_1",
    "cross_dispersion_1",
]

FEATURE_GROUPS: Dict[str, Dict[str, Any]] = {
    "A_tech_only": {
        "label": "A: Technical Indicators Only",
        "columns": TECH_ONLY_COLS,
    },
    "B_tech_volatility": {
        "label": "B: Technical + Volatility & Sessions",
        "columns": TECH_ONLY_COLS + VOLATILITY_SESSION_COLS,
    },
    "C_tech_news_sentiment": {
        "label": "C: Technical + News Sentiment",
        "columns": TECH_ONLY_COLS + VOLATILITY_SESSION_COLS + NEWS_SENTIMENT_COLS,
    },
    "D_tech_news_impact": {
        "label": "D: Technical + Sentiment + Market Impact",
        "columns": TECH_ONLY_COLS + VOLATILITY_SESSION_COLS + NEWS_SENTIMENT_COLS + MARKET_IMPACT_COLS,
    },
    "E_tech_news_cross_currency": {
        "label": "E: Technical + News Intel + Cross-Currency",
        "columns": (
            TECH_ONLY_COLS
            + VOLATILITY_SESSION_COLS
            + NEWS_SENTIMENT_COLS
            + MARKET_IMPACT_COLS
            + CROSS_CURRENCY_COLS
        ),
    },
}


class FeatureGroupBuilder:
    """
    Appends strictly zero-lookahead cross-currency features using merge_asof(..., direction='backward')
    from stored peer currency candles without fabricating missing pairs.
    """

    def __init__(self, candle_store: Optional[ForexCandleStore] = None):
        self.candle_store = candle_store

    def enrich_cross_currency(
        self,
        df: pd.DataFrame,
        target_symbol: str,
        timeframe: str,
        peer_candles: Optional[Dict[str, List[ForexCandle]]] = None,
    ) -> Dict[str, Any]:
        out = df.copy()
        for col in CROSS_CURRENCY_COLS:
            out[col] = 0.0

        if out.empty or "timestamp" not in out.columns:
            return {"df": out, "cross_currency_available": False, "peers_used": []}

        norm_target = normalize_forex_symbol(target_symbol)
        from src.market_universe.registry import market_universe_registry
        target_ac = market_universe_registry.get_asset_class(norm_target) or "FOREX"
        if target_ac == "EQUITY":
            candidate_peers = [s for s in market_universe_registry.get_all_supported_symbols(asset_class="EQUITY") if s != norm_target][:4]
        else:
            candidate_peers = [s for s in ("EURUSD", "GBPUSD", "XAUUSD", "XAGUSD") if s != norm_target and market_universe_registry.is_supported(s)]

        peer_data: Dict[str, List[ForexCandle]] = {}
        if peer_candles:
            for sym, clist in peer_candles.items():
                ns = normalize_forex_symbol(sym)
                if ns != norm_target and clist:
                    peer_data[ns] = clist
        elif self.candle_store is not None:
            for sym in candidate_peers:
                clist = self.candle_store.get_candles(sym, timeframe, limit=len(out) + 60)
                if len(clist) >= 15:
                    peer_data[sym] = clist

        if not peer_data:
            return {"df": out, "cross_currency_available": False, "peers_used": []}

        base_ts = pd.to_datetime(out["timestamp"], utc=True)
        out_sorted = out.assign(_ts=base_ts).sort_values("_ts")

        ret1_cols = []
        ret4_cols = []
        for sym, clist in peer_data.items():
            pdf = pd.DataFrame([{"_ts": pd.to_datetime(c.timestamp, utc=True), "close": float(c.close)} for c in clist])
            pdf = pdf.sort_values("_ts").drop_duplicates("_ts")
            pdf[f"r1_{sym}"] = pdf["close"].pct_change(1).fillna(0.0)
            pdf[f"r4_{sym}"] = pdf["close"].pct_change(4).fillna(0.0)

            merged = pd.merge_asof(
                out_sorted[["_ts"]],
                pdf[["_ts", f"r1_{sym}", f"r4_{sym}"]],
                on="_ts",
                direction="backward",
            )
            out_sorted[f"r1_{sym}"] = merged[f"r1_{sym}"].fillna(0.0).values
            out_sorted[f"r4_{sym}"] = merged[f"r4_{sym}"].fillna(0.0).values
            ret1_cols.append(f"r1_{sym}")
            ret4_cols.append(f"r4_{sym}")

        r1_mat = out_sorted[ret1_cols].to_numpy(dtype=float)
        r4_mat = out_sorted[ret4_cols].to_numpy(dtype=float)
        out_sorted["cross_usd_basket_ret_1"] = np.mean(r1_mat, axis=1)
        out_sorted["cross_usd_basket_ret_4"] = np.mean(r4_mat, axis=1)
        out_sorted["cross_dispersion_1"] = np.std(r1_mat, axis=1)

        if "r1_EURUSD" in out_sorted.columns and "r1_GBPUSD" in out_sorted.columns:
            out_sorted["cross_eur_gbp_ret_1"] = out_sorted["r1_EURUSD"] - out_sorted["r1_GBPUSD"]
        elif "r1_EUR/USD" in out_sorted.columns and "r1_GBP/USD" in out_sorted.columns:
            out_sorted["cross_eur_gbp_ret_1"] = out_sorted["r1_EUR/USD"] - out_sorted["r1_GBP/USD"]

        # Restore exact alignment onto original DataFrame index
        for col in CROSS_CURRENCY_COLS:
            out.loc[out_sorted.index, col] = out_sorted[col].to_numpy(dtype=float)

        return {
            "df": out,
            "cross_currency_available": True,
            "peers_used": sorted(peer_data.keys()),
        }


class AblationRunner:
    """
    Executes controlled feature-group experiments (A through E) under identical
    chronological folds and model configuration.
    """

    def __init__(
        self,
        tracker: Optional[ExperimentTracker] = None,
        walk_forward: Optional[ResearchWalkForwardEngine] = None,
        candle_store: Optional[ForexCandleStore] = None,
    ):
        self.tracker = tracker or ExperimentTracker()
        self.walk_forward = walk_forward or ResearchWalkForwardEngine()
        self.pipeline = FeaturePipeline()
        self.group_builder = FeatureGroupBuilder(candle_store=candle_store)

    def run_ablation_suite(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        raw_signals: Optional[List[Dict[str, Any]]] = None,
        model_key: str = "lightgbm",
        peer_candles: Optional[Dict[str, List[ForexCandle]]] = None,
        persist: bool = True,
    ) -> Dict[str, Any]:
        norm_sym = normalize_forex_symbol(symbol)
        signals = raw_signals or []
        dataset_ver = compute_dataset_version(norm_sym, timeframe, candles, signals)

        data = self.pipeline.prepare_training_dataset(
            candles=candles,
            symbol=norm_sym,
            timeframe=timeframe,
            raw_signals=signals,
        )
        base_df = data["df"]
        if base_df.empty:
            return {
                "status": "insufficient_data",
                "symbol": norm_sym,
                "timeframe": timeframe,
                "dataset_version": dataset_ver,
                "experiments": [],
            }

        cross_res = self.group_builder.enrich_cross_currency(
            df=base_df,
            target_symbol=norm_sym,
            timeframe=timeframe,
            peer_candles=peer_candles,
        )
        full_df = cross_res["df"]
        y_return = data["y_return"]
        current_prices = full_df["close"].to_numpy(dtype=float)
        y_future_prices = data["y_price"]
        timestamps = [str(ts) for ts in data["timestamps"]]

        experiments_out: List[Dict[str, Any]] = []
        baseline_mae: Optional[float] = None
        baseline_acc: Optional[float] = None

        for group_key, spec in FEATURE_GROUPS.items():
            cols = spec["columns"]
            X_group = full_df[cols].fillna(0.0).to_numpy(dtype=np.float32)

            res = self.walk_forward.run_backtest(
                X=X_group,
                y_return=y_return,
                current_prices=current_prices,
                y_future_prices=y_future_prices,
                timestamps=timestamps,
                model_factory=lambda: build_research_model(model_key, norm_sym, timeframe),
                symbol=norm_sym,
                timeframe=timeframe,
            )

            if res["status"] != "completed":
                experiments_out.append({
                    "group_key": group_key,
                    "label": spec["label"],
                    "feature_count": len(cols),
                    "status": res["status"],
                    "reason": res.get("reason", "Insufficient data"),
                })
                continue

            f_metrics = res["cv_metrics"]["forecast_metrics"]
            mae_val = f_metrics["mae"]
            acc_val = f_metrics["directional_accuracy"]

            if group_key == "A_tech_only":
                baseline_mae = mae_val
                baseline_acc = acc_val

            mae_delta_pct = (
                round(((baseline_mae - mae_val) / (baseline_mae + 1e-9)) * 100.0, 2)
                if baseline_mae is not None
                else 0.0
            )
            acc_delta_pct = (
                round(acc_val - baseline_acc, 2)
                if baseline_acc is not None
                else 0.0
            )
            improves_over_baseline = (mae_val < baseline_mae or acc_val > baseline_acc) if baseline_mae is not None else False

            metrics_payload = {
                "cv": res["cv_metrics"],
                "holdout": res["holdout_metrics"],
                "forecast_metrics": f_metrics,
                "strategy_metrics_gross": res["cv_metrics"]["strategy_metrics_gross"],
                "delta_vs_tech_only": {
                    "mae_reduction_pct": mae_delta_pct,
                    "directional_accuracy_delta_pct": acc_delta_pct,
                    "improves_over_group_a": improves_over_baseline,
                },
            }

            saved_exp = None
            if persist:
                saved_exp = self.tracker.log_experiment(
                    experiment_type="ablation_study",
                    symbol=norm_sym,
                    timeframe=timeframe,
                    model_name=build_research_model(model_key, norm_sym, timeframe).model_name,
                    model_version="v1-ablation",
                    feature_config=group_key,
                    dataset_version=dataset_ver,
                    train_period=res["train_period"],
                    val_period=res["val_period"],
                    test_period=res["test_period"],
                    hyperparameters={"model_key": model_key, "feature_count": len(cols)},
                    metrics=metrics_payload,
                    windows=res["windows"],
                )

            experiments_out.append({
                "experiment_id": saved_exp["experiment_id"] if saved_exp else None,
                "group_key": group_key,
                "label": spec["label"],
                "feature_count": len(cols),
                "cross_currency_available": cross_res["cross_currency_available"] if group_key == "E_tech_news_cross_currency" else None,
                "status": "completed",
                "metrics": metrics_payload,
            })

        return {
            "status": "completed",
            "symbol": norm_sym,
            "timeframe": timeframe,
            "model_key": model_key,
            "dataset_version": dataset_ver,
            "cross_currency_peers": cross_res["peers_used"],
            "experiments": experiments_out,
        }
