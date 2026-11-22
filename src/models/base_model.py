"""
SignalFlow AI - Quantitative Model Base Definitions & Data Contracts
Standardizes prediction outputs, directional probabilities, numerical targets,
and uncertainty interval representations across all model families.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Any
import numpy as np


@dataclass
class PredictionResult:
    """
    Standardized forecast payload returned by all models.
    Guarantees strict numerical settlement price reconstruction:
    target_price = current_price * (1 + expected_return)
    """
    symbol: str
    timeframe: str
    timestamp: str
    current_price: float
    direction: str                     # 'Bullish', 'Bearish', or 'Sideways'
    direction_probabilities: Dict[str, float]  # {'Bullish': p1, 'Bearish': p2, 'Sideways': p3}
    confidence: float                  # max(p1, p2, p3)
    expected_return: float             # fractional return e.g. 0.0035 (+0.35%)
    expected_return_pct: float         # percentage return e.g. 0.35%
    target_price: float                # predicted settlement price
    quantile_10: float                 # lower bound return (pessimistic)
    quantile_50: float                 # median return
    quantile_90: float                 # upper bound return (optimistic)
    target_price_lower: float          # lower bound settlement price
    target_price_upper: float          # upper bound settlement price
    model_name: str
    is_news_aware: bool = True
    features_count: int = 40
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class BaseForecaster(ABC):
    """
    Abstract interface for quantitative forex forecasting models.
    """

    @property
    @abstractmethod
    def model_name(self) -> str:
        pass

    @abstractmethod
    def fit(
        self,
        X: np.ndarray,
        y_return: np.ndarray,
        y_direction: np.ndarray,
        feature_names: Optional[List[str]] = None,
    ) -> "BaseForecaster":
        """Fits model parameters on historical feature matrix."""
        pass

    @abstractmethod
    def predict(
        self,
        x: np.ndarray,
        current_price: float,
        timestamp: str,
        symbol: str,
        timeframe: str,
    ) -> PredictionResult:
        """Executes real-time inference on a single feature vector."""
        pass
