"""
SignalFlow AI - Research Model Zoo & Model Comparison Engine
Reuses existing LightGBM/GBM forecasting components and wraps Naive Baseline,
XGBoost, Random Forest, and conditional PyTorch LSTM under unified BaseForecaster
interfaces for controlled, reproducible benchmarking.
"""

from typing import Any, Dict, List, Optional, Sequence
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

from src.features.feature_pipeline import FULL_FEATURE_COLS, FeaturePipeline
from src.features.targets import TIMEFRAME_DIRECTION_THRESHOLDS
from src.forex_data.base import ForexCandle, normalize_forex_symbol
from src.models.base_model import BaseForecaster, PredictionResult
from src.models.direction_classifier import DirectionClassifier
from src.models.quantile_regressor import QuantileIntervalRegressor
from src.models.return_regressor import ReturnRegressor
from src.quant_labs.research.experiment_tracker import (
    ExperimentTracker,
    compute_dataset_version,
)
from src.quant_labs.research.explainability import FeatureExplainabilityEngine
from src.quant_labs.research.walk_forward import ResearchWalkForwardEngine

try:
    from xgboost import XGBClassifier, XGBRegressor
    HAS_XGB = True
except ImportError:
    HAS_XGB = False

SUPPORTED_RESEARCH_MODELS = [
    "naive_baseline",
    "lightgbm",
    "xgboost",
    "random_forest",
    "lstm",
]

LABEL_TO_IDX = {-1: 0, 0: 1, 1: 2}
IDX_TO_LABEL = {0: "Bearish", 1: "Sideways", 2: "Bullish"}


def _apply_return_direction_rule(
    probs: Dict[str, float],
    expected_return: float,
    symbol: str,
    timeframe: str,
) -> str:
    tau = TIMEFRAME_DIRECTION_THRESHOLDS.get(timeframe, 0.00025)
    norm_sym = normalize_forex_symbol(symbol)
    if norm_sym in ("XAUUSD", "XAGUSD"):
        tau *= 1.5
    elif norm_sym not in ("EURUSD", "GBPUSD"):
        # Equities have wider intraday return dispersion than FX majors
        tau *= 3.0
    p_bull = probs.get("Bullish", 0.33)
    p_bear = probs.get("Bearish", 0.33)
    if expected_return > tau and p_bull >= p_bear:
        return "Bullish"
    if expected_return < -tau and p_bear >= p_bull:
        return "Bearish"
    if abs(expected_return) <= tau:
        return "Sideways"
    return max(probs.keys(), key=lambda k: probs[k])


def _digits_for(symbol: str) -> int:
    norm_sym = normalize_forex_symbol(symbol)
    if norm_sym in ("EURUSD", "GBPUSD"):
        return 5
    return 2


class NaiveBaselineForecaster(BaseForecaster):
    """Random-walk zero-drift baseline with empirical class prior and return quantiles."""

    def __init__(self, symbol: str = "EURUSD", timeframe: str = "15m"):
        self._symbol = symbol
        self._timeframe = timeframe
        self.version = "v1-naive"
        self.is_fitted = False
        self.priors = {"Bearish": 0.333, "Sideways": 0.334, "Bullish": 0.333}
        self.q10, self.q50, self.q90 = -0.001, 0.0, 0.001
        self.hyperparameters = {"strategy": "random_walk_zero_drift"}

    @property
    def model_name(self) -> str:
        return "NaiveBaseline"

    def fit(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        y_direction: np.ndarray,
        feature_names: Optional[List[str]] = None,
    ) -> "NaiveBaselineForecaster":
        n = max(len(y_direction), 1)
        p_bear = float(np.sum(y_direction == -1) / n)
        p_side = float(np.sum(y_direction == 0) / n)
        p_bull = float(np.sum(y_direction == 1) / n)
        tot = (p_bear + p_side + p_bull) or 1.0
        self.priors = {
            "Bearish": round(p_bear / tot, 4),
            "Sideways": round(p_side / tot, 4),
            "Bullish": round(p_bull / tot, 4),
        }
        if len(y_return) >= 3:
            self.q10 = round(float(np.quantile(y_return, 0.10)), 6)
            self.q50 = round(float(np.quantile(y_return, 0.50)), 6)
            self.q90 = round(float(np.quantile(y_return, 0.90)), 6)
        self.is_fitted = True
        return self

    def predict(
        self,
        x: np.ndarray,
        current_price: float,
        timestamp: str,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> PredictionResult:
        sym = symbol or self._symbol
        tf = timeframe or self._timeframe
        digits = _digits_for(sym)
        dominant = max(self.priors.keys(), key=lambda k: self.priors[k])
        expected_ret = 0.0
        return PredictionResult(
            symbol=sym,
            timeframe=tf,
            timestamp=timestamp,
            current_price=round(current_price, digits),
            direction=dominant,
            direction_probabilities=self.priors,
            confidence=round(self.priors[dominant], 4),
            expected_return=expected_ret,
            expected_return_pct=0.0,
            target_price=round(current_price, digits),
            quantile_10=self.q10,
            quantile_50=self.q50,
            quantile_90=self.q90,
            target_price_lower=round(current_price * (1.0 + self.q10), digits),
            target_price_upper=round(current_price * (1.0 + self.q90), digits),
            model_name=self.model_name,
            features_count=x.shape[1] if x.ndim > 1 else len(x),
        )


class LightGBMResearchForecaster(BaseForecaster):
    """Research wrapper reusing production LightGBM classifier, regressor, and quantile models."""

    def __init__(self, symbol: str = "EURUSD", timeframe: str = "15m", n_estimators: int = 50):
        self._symbol = symbol
        self._timeframe = timeframe
        self.version = "v1-lgbm-research"
        self.classifier = DirectionClassifier(n_estimators=n_estimators, random_state=42)
        self.regressor = ReturnRegressor(n_estimators=n_estimators, random_state=42)
        self.quantiles = QuantileIntervalRegressor(n_estimators=n_estimators, random_state=42)
        self.is_fitted = False
        self.hyperparameters = {"n_estimators": n_estimators, "max_depth": 4, "learning_rate": 0.05}

    @property
    def model_name(self) -> str:
        return "LightGBM"

    def fit(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        y_direction: np.ndarray,
        feature_names: Optional[List[str]] = None,
    ) -> "LightGBMResearchForecaster":
        self.classifier.fit(X, y_direction)
        self.regressor.fit(X, y_return)
        self.quantiles.fit(X, y_return)
        self.is_fitted = True
        return self

    importance_method_name = "lightgbm_split_importance"

    def get_feature_importances(self) -> Optional[np.ndarray]:
        reg_imp = getattr(self.regressor.model, "feature_importances_", None)
        if reg_imp is not None and float(np.sum(np.abs(reg_imp))) > 0.0:
            return np.asarray(reg_imp, dtype=float)
        clf_imp = getattr(self.classifier.model, "feature_importances_", None)
        if clf_imp is not None:
            return np.asarray(clf_imp, dtype=float)
        return None

    def predict(
        self,
        x: np.ndarray,
        current_price: float,
        timestamp: str,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> PredictionResult:
        sym = symbol or self._symbol
        tf = timeframe or self._timeframe
        digits = _digits_for(sym)
        if x.ndim == 1:
            x = x.reshape(1, -1)

        _, _, probs = self.classifier.predict_direction(x)
        exp_ret = self.regressor.predict_return(x)
        q10, q50, q90 = self.quantiles.predict_quantiles(x)
        label = _apply_return_direction_rule(probs, exp_ret, sym, tf)
        conf = probs.get(label, max(probs.values()))

        return PredictionResult(
            symbol=sym,
            timeframe=tf,
            timestamp=timestamp,
            current_price=round(current_price, digits),
            direction=label,
            direction_probabilities=probs,
            confidence=round(conf, 4),
            expected_return=round(exp_ret, 6),
            expected_return_pct=round(exp_ret * 100.0, 4),
            target_price=round(current_price * (1.0 + exp_ret), digits),
            quantile_10=q10,
            quantile_50=q50,
            quantile_90=q90,
            target_price_lower=round(current_price * (1.0 + q10), digits),
            target_price_upper=round(current_price * (1.0 + q90), digits),
            model_name=self.model_name,
            features_count=x.shape[1],
        )


class XGBoostResearchForecaster(BaseForecaster):
    """XGBoost multi-class + return regressor with empirical residual quantile bounds."""

    def __init__(self, symbol: str = "EURUSD", timeframe: str = "15m", n_estimators: int = 50):
        if not HAS_XGB:
            raise ImportError("xgboost is required for XGBoostResearchForecaster")
        self._symbol = symbol
        self._timeframe = timeframe
        self.version = "v1-xgb-research"
        self.n_estimators = n_estimators
        self.clf = XGBClassifier(
            n_estimators=n_estimators,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.9,
            eval_metric="mlogloss",
            random_state=42,
            n_jobs=1,
        )
        self.reg = XGBRegressor(
            n_estimators=n_estimators,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.9,
            random_state=42,
            n_jobs=1,
        )
        self._present_classes: List[int] = [0, 1, 2]
        self._resid_q10 = -0.001
        self._resid_q50 = 0.0
        self._resid_q90 = 0.001
        self.is_fitted = False
        self.hyperparameters = {"n_estimators": n_estimators, "max_depth": 3, "learning_rate": 0.05}

    @property
    def model_name(self) -> str:
        return "XGBoost"

    def fit(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        y_direction: np.ndarray,
        feature_names: Optional[List[str]] = None,
    ) -> "XGBoostResearchForecaster":
        y_raw = np.array([LABEL_TO_IDX.get(int(v), 1) for v in y_direction], dtype=int)
        unique_cls = sorted(np.unique(y_raw).tolist())
        if len(unique_cls) < 2:
            # Handle single-class degenerate training fold gracefully
            self._present_classes = unique_cls
            self._single_class_mode = True
        else:
            self._single_class_mode = False
            self._present_classes = unique_cls
            remapped = np.array([unique_cls.index(v) for v in y_raw], dtype=int)
            self.clf.fit(X, remapped)

        self.reg.fit(X, y_return)
        train_preds = self.reg.predict(X)
        resids = y_return - train_preds
        if len(resids) >= 3:
            self._resid_q10 = float(np.quantile(resids, 0.10))
            self._resid_q50 = float(np.quantile(resids, 0.50))
            self._resid_q90 = float(np.quantile(resids, 0.90))
        self.is_fitted = True
        return self

    importance_method_name = "xgboost_gain_importance"

    def get_feature_importances(self) -> Optional[np.ndarray]:
        reg_imp = getattr(self.reg, "feature_importances_", None)
        if reg_imp is not None and float(np.sum(np.abs(reg_imp))) > 0.0:
            return np.asarray(reg_imp, dtype=float)
        if not getattr(self, "_single_class_mode", False):
            clf_imp = getattr(self.clf, "feature_importances_", None)
            if clf_imp is not None:
                return np.asarray(clf_imp, dtype=float)
        return None

    def predict(
        self,
        x: np.ndarray,
        current_price: float,
        timestamp: str,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> PredictionResult:
        sym = symbol or self._symbol
        tf = timeframe or self._timeframe
        digits = _digits_for(sym)
        if x.ndim == 1:
            x = x.reshape(1, -1)

        probs = {"Bearish": 0.0, "Sideways": 0.0, "Bullish": 0.0}
        if getattr(self, "_single_class_mode", False):
            cls_name = IDX_TO_LABEL[self._present_classes[0]]
            probs[cls_name] = 1.0
        else:
            raw_p = self.clf.predict_proba(x)[0]
            for local_i, orig_cls in enumerate(self._present_classes):
                probs[IDX_TO_LABEL[orig_cls]] = round(float(raw_p[local_i]), 4)
            tot = sum(probs.values()) or 1.0
            probs = {k: round(v / tot, 4) for k, v in probs.items()}

        exp_ret = float(self.reg.predict(x)[0])
        qs = sorted([exp_ret + self._resid_q10, exp_ret + self._resid_q50, exp_ret + self._resid_q90])
        q10, q50, q90 = round(qs[0], 6), round(qs[1], 6), round(qs[2], 6)
        label = _apply_return_direction_rule(probs, exp_ret, sym, tf)
        conf = probs.get(label, max(probs.values()))

        return PredictionResult(
            symbol=sym,
            timeframe=tf,
            timestamp=timestamp,
            current_price=round(current_price, digits),
            direction=label,
            direction_probabilities=probs,
            confidence=round(conf, 4),
            expected_return=round(exp_ret, 6),
            expected_return_pct=round(exp_ret * 100.0, 4),
            target_price=round(current_price * (1.0 + exp_ret), digits),
            quantile_10=q10,
            quantile_50=q50,
            quantile_90=q90,
            target_price_lower=round(current_price * (1.0 + q10), digits),
            target_price_upper=round(current_price * (1.0 + q90), digits),
            model_name=self.model_name,
            features_count=x.shape[1],
        )


class RandomForestResearchForecaster(BaseForecaster):
    """Random Forest classifier & regressor with tree-distribution quantile intervals."""

    def __init__(self, symbol: str = "EURUSD", timeframe: str = "15m", n_estimators: int = 50):
        self._symbol = symbol
        self._timeframe = timeframe
        self.version = "v1-rf-research"
        self.clf = RandomForestClassifier(
            n_estimators=n_estimators,
            max_depth=5,
            min_samples_leaf=3,
            random_state=42,
            n_jobs=1,
        )
        self.reg = RandomForestRegressor(
            n_estimators=n_estimators,
            max_depth=5,
            min_samples_leaf=3,
            random_state=42,
            n_jobs=1,
        )
        self.is_fitted = False
        self.hyperparameters = {"n_estimators": n_estimators, "max_depth": 5, "min_samples_leaf": 3}

    @property
    def model_name(self) -> str:
        return "RandomForest"

    def fit(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        y_direction: np.ndarray,
        feature_names: Optional[List[str]] = None,
    ) -> "RandomForestResearchForecaster":
        y_idx = np.array([LABEL_TO_IDX.get(int(v), 1) for v in y_direction], dtype=int)
        self.clf.fit(X, y_idx)
        self.reg.fit(X, y_return)
        self.is_fitted = True
        return self

    importance_method_name = "random_forest_impurity_importance"

    def get_feature_importances(self) -> Optional[np.ndarray]:
        reg_imp = getattr(self.reg, "feature_importances_", None)
        if reg_imp is not None and float(np.sum(np.abs(reg_imp))) > 0.0:
            return np.asarray(reg_imp, dtype=float)
        clf_imp = getattr(self.clf, "feature_importances_", None)
        if clf_imp is not None:
            return np.asarray(clf_imp, dtype=float)
        return None

    def predict(
        self,
        x: np.ndarray,
        current_price: float,
        timestamp: str,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> PredictionResult:
        sym = symbol or self._symbol
        tf = timeframe or self._timeframe
        digits = _digits_for(sym)
        if x.ndim == 1:
            x = x.reshape(1, -1)

        probs = {"Bearish": 0.0, "Sideways": 0.0, "Bullish": 0.0}
        raw_p = self.clf.predict_proba(x)[0]
        for idx_pos, cls_id in enumerate(self.clf.classes_):
            probs[IDX_TO_LABEL[int(cls_id)]] = round(float(raw_p[idx_pos]), 4)
        tot = sum(probs.values()) or 1.0
        probs = {k: round(v / tot, 4) for k, v in probs.items()}

        tree_preds = np.array([est.predict(x)[0] for est in self.reg.estimators_], dtype=float)
        exp_ret = float(np.mean(tree_preds))
        q10 = round(float(np.quantile(tree_preds, 0.10)), 6)
        q50 = round(float(np.quantile(tree_preds, 0.50)), 6)
        q90 = round(float(np.quantile(tree_preds, 0.90)), 6)
        label = _apply_return_direction_rule(probs, exp_ret, sym, tf)
        conf = probs.get(label, max(probs.values()))

        return PredictionResult(
            symbol=sym,
            timeframe=tf,
            timestamp=timestamp,
            current_price=round(current_price, digits),
            direction=label,
            direction_probabilities=probs,
            confidence=round(conf, 4),
            expected_return=round(exp_ret, 6),
            expected_return_pct=round(exp_ret * 100.0, 4),
            target_price=round(current_price * (1.0 + exp_ret), digits),
            quantile_10=q10,
            quantile_50=q50,
            quantile_90=q90,
            target_price_lower=round(current_price * (1.0 + q10), digits),
            target_price_upper=round(current_price * (1.0 + q90), digits),
            model_name=self.model_name,
            features_count=x.shape[1],
        )


class _LSTMNet(nn.Module):
    def __init__(self, input_dim: int, hidden_dim: int = 32):
        super().__init__()
        self.lstm = nn.LSTM(input_dim, hidden_dim, batch_first=True)
        self.cls_head = nn.Linear(hidden_dim, 3)
        self.reg_head = nn.Linear(hidden_dim, 1)

    def forward(self, x_seq: torch.Tensor):
        out, _ = self.lstm(x_seq)
        last_h = out[:, -1, :]
        return self.cls_head(last_h), self.reg_head(last_h)


class SequenceLSTMForecaster(BaseForecaster):
    """
    PyTorch CPU LSTM forecaster. Enforces `min_required_samples = 60` so experiments
    only run LSTM when sufficient chronological depth exists to justify sequence learning.
    """

    min_required_samples = 60

    def __init__(
        self,
        symbol: str = "EURUSD",
        timeframe: str = "15m",
        seq_len: int = 6,
        epochs: int = 20,
    ):
        self._symbol = symbol
        self._timeframe = timeframe
        self.version = "v1-lstm-research"
        self.seq_len = seq_len
        self.epochs = epochs
        self.net: Optional[_LSTMNet] = None
        self.resid_q10, self.resid_q90 = -0.001, 0.001
        self.is_fitted = False
        self.hyperparameters = {"seq_len": seq_len, "hidden_dim": 32, "epochs": epochs}

    @property
    def model_name(self) -> str:
        return "LSTM"

    def fit(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        y_direction: np.ndarray,
        feature_names: Optional[List[str]] = None,
    ) -> "SequenceLSTMForecaster":
        if len(X) < self.min_required_samples:
            raise ValueError(
                f"LSTM requires >= {self.min_required_samples} samples, got {len(X)}"
            )
        torch.manual_seed(42)
        seqs, tgt_r, tgt_c = [], [], []
        for i in range(self.seq_len - 1, len(X)):
            seqs.append(X[i - self.seq_len + 1 : i + 1])
            tgt_r.append(y_return[i])
            tgt_c.append(LABEL_TO_IDX.get(int(y_direction[i]), 1))

        x_t = torch.tensor(np.asarray(seqs), dtype=torch.float32)
        y_r_t = torch.tensor(np.asarray(tgt_r), dtype=torch.float32).unsqueeze(1)
        y_c_t = torch.tensor(np.asarray(tgt_c), dtype=torch.long)

        self.net = _LSTMNet(input_dim=X.shape[1], hidden_dim=32)
        opt = optim.Adam(self.net.parameters(), lr=0.004)
        cls_loss = nn.CrossEntropyLoss()
        reg_loss = nn.MSELoss()

        self.net.train()
        for _ in range(self.epochs):
            opt.zero_grad()
            logits, ret_out = self.net(x_t)
            loss = cls_loss(logits, y_c_t) + 100.0 * reg_loss(ret_out, y_r_t)
            loss.backward()
            opt.step()

        self.net.eval()
        with torch.no_grad():
            _, pred_r = self.net(x_t)
            resids = np.asarray(tgt_r) - pred_r.squeeze(1).numpy()
            if len(resids) >= 3:
                self.resid_q10 = float(np.quantile(resids, 0.10))
                self.resid_q90 = float(np.quantile(resids, 0.90))
        self.is_fitted = True
        return self

    def predict_batch_returns(self, X: np.ndarray) -> np.ndarray:
        """Vectorized expected-return inference for permutation explainability."""
        arr = np.asarray(X, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        seq = np.repeat(arr[:, np.newaxis, :], self.seq_len, axis=1)
        x_t = torch.tensor(seq, dtype=torch.float32)
        assert self.net is not None
        self.net.eval()
        with torch.no_grad():
            _, ret_out = self.net(x_t)
            return ret_out.squeeze(-1).numpy().astype(float)

    def predict(
        self,
        x: np.ndarray,
        current_price: float,
        timestamp: str,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> PredictionResult:
        sym = symbol or self._symbol
        tf = timeframe or self._timeframe
        digits = _digits_for(sym)
        if x.ndim == 1:
            x = x.reshape(1, -1)
        # Repeat feature step across sequence length when invoked on single-step row
        seq = np.repeat(x[:, np.newaxis, :], self.seq_len, axis=1)
        x_t = torch.tensor(seq, dtype=torch.float32)

        assert self.net is not None
        self.net.eval()
        with torch.no_grad():
            logits, ret_out = self.net(x_t)
            p_vec = torch.softmax(logits, dim=-1)[0].numpy()
            exp_ret = float(ret_out[0, 0].item())

        probs = {
            "Bearish": round(float(p_vec[0]), 4),
            "Sideways": round(float(p_vec[1]), 4),
            "Bullish": round(float(p_vec[2]), 4),
        }
        qs = sorted([exp_ret + self.resid_q10, exp_ret, exp_ret + self.resid_q90])
        q10, q50, q90 = round(qs[0], 6), round(qs[1], 6), round(qs[2], 6)
        label = _apply_return_direction_rule(probs, exp_ret, sym, tf)
        conf = probs.get(label, max(probs.values()))

        return PredictionResult(
            symbol=sym,
            timeframe=tf,
            timestamp=timestamp,
            current_price=round(current_price, digits),
            direction=label,
            direction_probabilities=probs,
            confidence=round(conf, 4),
            expected_return=round(exp_ret, 6),
            expected_return_pct=round(exp_ret * 100.0, 4),
            target_price=round(current_price * (1.0 + exp_ret), digits),
            quantile_10=q10,
            quantile_50=q50,
            quantile_90=q90,
            target_price_lower=round(current_price * (1.0 + q10), digits),
            target_price_upper=round(current_price * (1.0 + q90), digits),
            model_name=self.model_name,
            features_count=x.shape[1],
        )


def build_research_model(
    model_key: str,
    symbol: str,
    timeframe: str,
    n_estimators: int = 40,
) -> BaseForecaster:
    key = model_key.lower().strip()
    if key == "naive_baseline":
        return NaiveBaselineForecaster(symbol=symbol, timeframe=timeframe)
    if key == "lightgbm":
        return LightGBMResearchForecaster(symbol=symbol, timeframe=timeframe, n_estimators=n_estimators)
    if key == "xgboost":
        return XGBoostResearchForecaster(symbol=symbol, timeframe=timeframe, n_estimators=n_estimators)
    if key == "random_forest":
        return RandomForestResearchForecaster(symbol=symbol, timeframe=timeframe, n_estimators=n_estimators)
    if key == "lstm":
        return SequenceLSTMForecaster(symbol=symbol, timeframe=timeframe)
    raise ValueError(f"Unsupported research model '{model_key}'. Choose from {SUPPORTED_RESEARCH_MODELS}")


class ModelComparisonRunner:
    """
    Compares candidate model families on identical chronological folds, dataset versions,
    and feature sets, logging every run reproducibly via ExperimentTracker.
    """

    def __init__(
        self,
        tracker: Optional[ExperimentTracker] = None,
        walk_forward: Optional[ResearchWalkForwardEngine] = None,
        explainer: Optional[FeatureExplainabilityEngine] = None,
    ):
        self.tracker = tracker or ExperimentTracker()
        self.walk_forward = walk_forward or ResearchWalkForwardEngine()
        self.explainer = explainer or FeatureExplainabilityEngine()
        self.pipeline = FeaturePipeline()

    def run_comparison(
        self,
        candles: List[ForexCandle],
        symbol: str,
        timeframe: str,
        raw_signals: Optional[List[Dict[str, Any]]] = None,
        model_keys: Optional[Sequence[str]] = None,
        feature_cols: Optional[List[str]] = None,
        feature_config_name: str = "full_40_features",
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
        df = data["df"]
        if df.empty:
            return {
                "status": "insufficient_data",
                "symbol": norm_sym,
                "timeframe": timeframe,
                "dataset_version": dataset_ver,
                "comparisons": [],
            }

        cols = feature_cols or FULL_FEATURE_COLS
        X = df[cols].fillna(0.0).to_numpy(dtype=np.float32)
        y_return = data["y_return"]
        current_prices = df["close"].to_numpy(dtype=float)
        y_future_prices = data["y_price"]
        timestamps = [str(ts) for ts in data["timestamps"]]

        models_to_run = list(model_keys or SUPPORTED_RESEARCH_MODELS)
        comparisons: List[Dict[str, Any]] = []

        for m_key in models_to_run:
            prototype = build_research_model(m_key, norm_sym, timeframe)
            res = self.walk_forward.run_backtest(
                X=X,
                y_return=y_return,
                current_prices=current_prices,
                y_future_prices=y_future_prices,
                timestamps=timestamps,
                model_factory=lambda mk=m_key: build_research_model(mk, norm_sym, timeframe),
                symbol=norm_sym,
                timeframe=timeframe,
            )

            if res["status"] != "completed":
                record = {
                    "model_key": m_key,
                    "model_name": prototype.model_name,
                    "model_version": getattr(prototype, "version", "v1-research"),
                    "status": res["status"],
                    "reason": res.get("reason", "Insufficient data"),
                    "dataset_version": dataset_ver,
                }
                comparisons.append(record)
                continue

            explain_model = res.get("cv_fitted_model") or res.get("fitted_model")
            explain = self.explainer.explain_model(
                explain_model,
                cols,
                X_val=res.get("cv_val_X"),
                y_val_return=res.get("cv_val_y_return"),
                model_name=prototype.model_name,
                dataset_version=dataset_ver,
            )

            metrics_payload = {
                "cv": res["cv_metrics"],
                "holdout": res["holdout_metrics"],
                "forecast_metrics": res["cv_metrics"]["forecast_metrics"],
                "strategy_metrics_gross": res["cv_metrics"]["strategy_metrics_gross"],
            }

            saved_exp = None
            if persist:
                saved_exp = self.tracker.log_experiment(
                    experiment_type="model_comparison",
                    symbol=norm_sym,
                    timeframe=timeframe,
                    model_name=prototype.model_name,
                    model_version=getattr(prototype, "version", "v1-research"),
                    feature_config=feature_config_name,
                    dataset_version=dataset_ver,
                    train_period=res["train_period"],
                    val_period=res["val_period"],
                    test_period=res["test_period"],
                    hyperparameters=getattr(prototype, "hyperparameters", {}),
                    metrics=metrics_payload,
                    explainability=explain,
                    windows=res["windows"],
                )

            comparisons.append({
                "experiment_id": saved_exp["experiment_id"] if saved_exp else None,
                "model_key": m_key,
                "model_name": prototype.model_name,
                "model_version": getattr(prototype, "version", "v1-research"),
                "status": "completed",
                "dataset_version": dataset_ver,
                "feature_config": feature_config_name,
                "train_period": res["train_period"],
                "val_period": res["val_period"],
                "test_period": res["test_period"],
                "metrics": metrics_payload,
                "explainability": explain,
                "windows": res["windows"],
            })

        return {
            "status": "completed",
            "symbol": norm_sym,
            "timeframe": timeframe,
            "dataset_version": dataset_ver,
            "samples_total": len(X),
            "feature_config": feature_config_name,
            "comparisons": comparisons,
        }
