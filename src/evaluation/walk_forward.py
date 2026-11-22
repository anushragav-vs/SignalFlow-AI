"""
SignalFlow AI - Walk-Forward Time-Series Backtesting Engine
Executes chronological out-of-sample expanding-window evaluation
comparing News-Aware models against Market-Only baselines (zero lookahead).
"""

import logging
from typing import Dict, List, Optional, Any, Tuple
import numpy as np
from sklearn.model_selection import TimeSeriesSplit

from src.models.ensemble import ForexPredictionEnsemble
from src.evaluation.metrics import (
    calculate_regression_metrics,
    calculate_classification_metrics,
    calculate_brier_score,
    calculate_interval_coverage,
)

logger = logging.getLogger(__name__)


class WalkForwardEvaluator:
    """
    Chronological out-of-sample backtester for forex prediction models.
    """

    def __init__(self, n_splits: int = 2):
        self.n_splits = n_splits

    def evaluate_ablation(
        self,
        X_full: np.ndarray,
        X_market: np.ndarray,
        y_return: np.ndarray,
        y_direction: np.ndarray,
        y_price: np.ndarray,
        current_prices: np.ndarray,
        symbol: str,
        timeframe: str,
        n_estimators: int = 25,
    ) -> Dict[str, Any]:
        """
        Runs parallel walk-forward backtests on News-Aware and Market-Only feature sets.
        Computes out-of-sample metrics and quantitative alpha lift.
        """
        n_samples = len(X_full)
        if n_samples < 25:
            # Train/test 70/30 split for smaller datasets
            split_idx = int(n_samples * 0.70)
            splits = [(np.arange(split_idx), np.arange(split_idx, n_samples))]
        else:
            tscv = TimeSeriesSplit(n_splits=self.n_splits)
            splits = list(tscv.split(X_full))

        # Containers for out-of-sample predictions
        news_preds_ret, news_preds_dir, news_probs = [], [], []
        market_preds_ret, market_preds_dir, market_probs = [], [], []
        news_low_p, news_high_p = [], []
        actual_ret, actual_dir, actual_prices = [], [], []

        label_to_idx = {"Bearish": 0, "Sideways": 1, "Bullish": 2}

        for train_idx, test_idx in splits:
            if len(train_idx) < 10 or len(test_idx) == 0:
                continue

            # 1. Fit & Evaluate News-Aware Model
            model_news = ForexPredictionEnsemble(
                symbol=symbol,
                timeframe=timeframe,
                is_news_aware=True,
                use_neural_head=False,
                n_estimators=n_estimators,
            )
            model_news.fit(X_full[train_idx], y_return[train_idx], y_direction[train_idx])

            # 2. Fit & Evaluate Market-Only Model
            model_market = ForexPredictionEnsemble(
                symbol=symbol,
                timeframe=timeframe,
                is_news_aware=False,
                use_neural_head=False,
                n_estimators=n_estimators,
            )
            model_market.fit(X_market[train_idx], y_return[train_idx], y_direction[train_idx])

            for idx in test_idx:
                curr_p = float(current_prices[idx])
                ts = "eval"

                # News prediction
                res_n = model_news.predict(X_full[idx], current_price=curr_p, timestamp=ts)
                news_preds_ret.append(res_n.expected_return)
                dir_n_num = 1 if res_n.direction == "Bullish" else (-1 if res_n.direction == "Bearish" else 0)
                news_preds_dir.append(dir_n_num)
                news_probs.append([res_n.direction_probabilities["Bearish"], res_n.direction_probabilities["Sideways"], res_n.direction_probabilities["Bullish"]])
                news_low_p.append(res_n.target_price_lower)
                news_high_p.append(res_n.target_price_upper)

                # Market prediction
                res_m = model_market.predict(X_market[idx], current_price=curr_p, timestamp=ts)
                market_preds_ret.append(res_m.expected_return)
                dir_m_num = 1 if res_m.direction == "Bullish" else (-1 if res_m.direction == "Bearish" else 0)
                market_preds_dir.append(dir_m_num)
                market_probs.append([res_m.direction_probabilities["Bearish"], res_m.direction_probabilities["Sideways"], res_m.direction_probabilities["Bullish"]])

                actual_ret.append(float(y_return[idx]))
                actual_dir.append(int(y_direction[idx]))
                actual_prices.append(float(y_price[idx]))

        if not actual_ret:
            return {"status": "insufficient_data", "samples_evaluated": 0}

        y_true_ret = np.array(actual_ret)
        y_true_dir = np.array(actual_dir)
        y_true_p = np.array(actual_prices)

        # Target classes to index (0, 1, 2)
        y_true_idx = np.array([label_to_idx.get("Bullish" if v == 1 else ("Bearish" if v == -1 else "Sideways"), 1) for v in y_true_dir])

        # Compute News-Aware Metrics
        news_reg = calculate_regression_metrics(y_true_ret, np.array(news_preds_ret))
        news_cls = calculate_classification_metrics(y_true_dir, np.array(news_preds_dir))
        news_brier = calculate_brier_score(y_true_idx, np.array(news_probs))
        news_int = calculate_interval_coverage(y_true_p, np.array(news_low_p), np.array(news_high_p))

        # Compute Market-Only Metrics
        market_reg = calculate_regression_metrics(y_true_ret, np.array(market_preds_ret))
        market_cls = calculate_classification_metrics(y_true_dir, np.array(market_preds_dir))
        market_brier = calculate_brier_score(y_true_idx, np.array(market_probs))

        # Calculate Comparative Lift
        acc_lift = round(news_cls["directional_accuracy"] - market_cls["directional_accuracy"], 2)
        mae_reduct = round(((market_reg["mae"] - news_reg["mae"]) / (market_reg["mae"] + 1e-8)) * 100.0, 2)
        ic_lift = round(news_reg["correlation"] - market_reg["correlation"], 4)
        brier_imprv = round(market_brier - news_brier, 4)

        return {
            "status": "success",
            "symbol": symbol,
            "timeframe": timeframe,
            "samples_evaluated": len(actual_ret),
            "news_aware": {
                **news_reg,
                **news_cls,
                "brier_score": news_brier,
                **news_int,
            },
            "market_only": {
                **market_reg,
                **market_cls,
                "brier_score": market_brier,
            },
            "comparative_lift": {
                "directional_accuracy_lift_pct": acc_lift,
                "mae_reduction_pct": mae_reduct,
                "information_coefficient_lift": ic_lift,
                "brier_score_improvement": brier_imprv,
                "sentiment_alpha_confirmed": acc_lift >= 0,
            },
        }
