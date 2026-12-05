"""
SignalFlow AI - Quant Research Lab Package
Provides controlled model comparison, ablation studies (Groups A-E),
chronological walk-forward backtesting with purge/embargo, explainability,
and reproducible SQLite experiment tracking isolated from production models.
"""

from src.quant_labs.research.experiment_tracker import ExperimentTracker
from src.quant_labs.research.ablation_engine import (
    FEATURE_GROUPS,
    FeatureGroupBuilder,
    AblationRunner,
)
from src.quant_labs.research.walk_forward import ResearchWalkForwardEngine
from src.quant_labs.research.explainability import FeatureExplainabilityEngine
from src.quant_labs.research.models_zoo import (
    ModelComparisonRunner,
    build_research_model,
    SUPPORTED_RESEARCH_MODELS,
)

__all__ = [
    "ExperimentTracker",
    "FEATURE_GROUPS",
    "FeatureGroupBuilder",
    "AblationRunner",
    "ResearchWalkForwardEngine",
    "FeatureExplainabilityEngine",
    "ModelComparisonRunner",
    "build_research_model",
    "SUPPORTED_RESEARCH_MODELS",
]
