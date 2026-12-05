"""
SignalFlow AI - Reproducible Experiment Tracking & Dataset Versioning
Computes deterministic dataset SHA-256 versions, resolves Git commit hashes,
persists experiment configurations to QuantLabsStorage, and supports optional MLflow logging.
"""

import hashlib
import importlib.util
import logging
import subprocess
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from src.forex_data.base import ForexCandle
from src.quant_labs.storage import QuantLabsStorage

logger = logging.getLogger(__name__)


def get_git_commit_hash() -> Optional[str]:
    """Safely retrieves current short Git commit hash if inside a Git repository."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.strip() or None
    except Exception:
        pass
    return None


def compute_dataset_version(
    symbol: str,
    timeframe: str,
    candles: Sequence[ForexCandle],
    raw_signals: Optional[Sequence[Dict[str, Any]]] = None,
) -> str:
    """
    Produces a deterministic dataset version hash from candle timestamps/closes
    and relevant signal identifiers for strict experiment reproducibility.
    """
    h = hashlib.sha256()
    h.update(f"{symbol}|{timeframe}|{len(candles)}".encode("utf-8"))
    for c in candles:
        h.update(f"|{c.timestamp}:{c.open}:{c.high}:{c.low}:{c.close}".encode("utf-8"))
    sigs = raw_signals or []
    h.update(f"|sigs:{len(sigs)}".encode("utf-8"))
    for s in sigs[:200]:
        h.update(f"|{s.get('id','')}:{s.get('timestamp','')}:{s.get('decider_sentiment','')}".encode("utf-8"))
    return f"ds_{h.hexdigest()[:12]}"


class ExperimentTracker:
    """
    Tracks research experiments, metrics, parameters, dataset versions, and
    model versions in SQLite (QuantLabsStorage), with optional MLflow integration.
    """

    def __init__(self, storage: Optional[QuantLabsStorage] = None):
        self.storage = storage or QuantLabsStorage()
        self.mlflow_available = importlib.util.find_spec("mlflow") is not None

    def log_experiment(
        self,
        experiment_type: str,
        symbol: str,
        timeframe: str,
        model_name: str,
        model_version: str,
        feature_config: str,
        dataset_version: str,
        train_period: str,
        val_period: str,
        test_period: str,
        hyperparameters: Dict[str, Any],
        metrics: Dict[str, Any],
        explainability: Optional[Dict[str, Any]] = None,
        windows: Optional[List[Dict[str, Any]]] = None,
        status: str = "completed",
    ) -> Dict[str, Any]:
        """Persists a complete research experiment record."""
        exp_id = f"exp_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"
        git_commit = get_git_commit_hash()
        record = {
            "experiment_id": exp_id,
            "experiment_type": experiment_type,
            "symbol": symbol,
            "timeframe": timeframe,
            "model_name": model_name,
            "model_version": model_version,
            "feature_config": feature_config,
            "dataset_version": dataset_version,
            "git_commit": git_commit,
            "train_period": train_period,
            "val_period": val_period,
            "test_period": test_period,
            "hyperparameters": hyperparameters,
            "metrics": metrics,
            "explainability": explainability or {},
            "windows": windows or [],
            "status": status,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.storage.save_experiment(record)

        if self.mlflow_available:
            self._log_to_mlflow_safe(record)

        return record

    def _log_to_mlflow_safe(self, record: Dict[str, Any]) -> None:
        """Logs parameters and scalar forecast metrics if MLflow is installed."""
        try:
            import mlflow  # type: ignore

            mlflow.set_experiment(f"SignalFlow-{record['experiment_type']}")
            with mlflow.start_run(run_name=record["experiment_id"]):
                mlflow.log_params({
                    "symbol": record["symbol"],
                    "timeframe": record["timeframe"],
                    "model_name": record["model_name"],
                    "feature_config": record["feature_config"],
                    "dataset_version": record["dataset_version"],
                })
                fmetrics = record.get("metrics", {}).get("forecast_metrics", {})
                for k, v in fmetrics.items():
                    if isinstance(v, (int, float)):
                        mlflow.log_metric(k, float(v))
        except Exception as e:
            logger.debug(f"Optional MLflow logging skipped: {e}")

    def list_experiments(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        experiment_type: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        return self.storage.list_experiments(
            symbol=symbol,
            timeframe=timeframe,
            experiment_type=experiment_type,
            limit=limit,
        )
