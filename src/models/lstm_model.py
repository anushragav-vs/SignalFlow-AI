"""
SignalFlow AI - PyTorch CPU Neural Forecaster
Provides deep representation learning with dual classification and regression heads.
Optimized for low-latency CPU inference without requiring GPU hardware.
"""

import logging
from typing import Dict, Tuple, Optional
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim

logger = logging.getLogger(__name__)

LABEL_TO_IDX = {-1: 0, 0: 1, 1: 2}


class ForexNet(nn.Module):
    """Dual-head neural network for joint direction and return estimation."""

    def __init__(self, input_dim: int = 40, hidden_dim: int = 64):
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.ReLU(),
            nn.Dropout(0.15),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.LayerNorm(hidden_dim // 2),
            nn.ReLU(),
        )
        # Head 1: 3-class direction classifier
        self.classifier_head = nn.Linear(hidden_dim // 2, 3)
        # Head 2: Scalar percentage return regressor
        self.regressor_head = nn.Linear(hidden_dim // 2, 1)

    def forward(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        features = self.encoder(x)
        logits = self.classifier_head(features)
        ret = self.regressor_head(features)
        return logits, ret


class PyTorchForecaster:
    """CPU-optimized neural forecaster training pipeline."""

    def __init__(self, input_dim: int = 40, hidden_dim: int = 64, epochs: int = 35, lr: float = 0.003):
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.epochs = epochs
        self.lr = lr
        self.model = ForexNet(input_dim=self.input_dim, hidden_dim=self.hidden_dim)
        self.is_fitted = False
        self.mean = None
        self.std = None

    def fit(self, X: np.ndarray, y_return: np.ndarray, y_direction: np.ndarray) -> "PyTorchForecaster":
        if len(X) < 10:
            return self

        # Feature standardization
        self.mean = np.mean(X, axis=0, keepdims=True)
        self.std = np.std(X, axis=0, keepdims=True) + 1e-6
        X_norm = (X - self.mean) / self.std

        y_cls = np.array([LABEL_TO_IDX.get(int(v), 1) for v in y_direction], dtype=np.int64)

        x_t = torch.tensor(X_norm, dtype=torch.float32)
        y_ret_t = torch.tensor(y_return, dtype=torch.float32).unsqueeze(1)
        y_cls_t = torch.tensor(y_cls, dtype=torch.long)

        criterion_cls = nn.CrossEntropyLoss()
        criterion_reg = nn.MSELoss()
        optimizer = optim.Adam(self.model.parameters(), lr=self.lr, weight_decay=1e-4)

        self.model.train()
        for epoch in range(self.epochs):
            optimizer.zero_grad()
            logits, ret_pred = self.model(x_t)
            loss_cls = criterion_cls(logits, y_cls_t)
            loss_reg = criterion_reg(ret_pred, y_ret_t)
            total_loss = loss_cls + (100.0 * loss_reg)
            total_loss.backward()
            optimizer.step()

        self.model.eval()
        self.is_fitted = True
        return self

    def predict(self, x: np.ndarray) -> Tuple[Dict[str, float], float]:
        """Returns (probabilities_dict, expected_return)."""
        if not self.is_fitted:
            return {"Bullish": 0.333, "Bearish": 0.333, "Sideways": 0.334}, 0.0

        if x.ndim == 1:
            x = x.reshape(1, -1)

        x_norm = (x - self.mean) / self.std
        x_t = torch.tensor(x_norm, dtype=torch.float32)

        self.model.eval()
        with torch.no_grad():
            logits, ret_pred = self.model(x_t)
            probs = torch.softmax(logits, dim=-1)[0].numpy()
            pred_return = float(ret_pred[0, 0].item())

        return {
            "Bearish": round(float(probs[0]), 4),
            "Sideways": round(float(probs[1]), 4),
            "Bullish": round(float(probs[2]), 4),
        }, round(pred_return, 6)
