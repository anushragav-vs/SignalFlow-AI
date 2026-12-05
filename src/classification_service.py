"""
SignalFlow AI - Classification Service
Orchestrates headline classification through Strands Decider 2B and evaluates policy routing.
"""

from enum import Enum
from typing import Dict, Any, Optional
from dataclasses import dataclass, asdict

from src.decider_client import DeciderClient, DeciderResult
from src.rust_policy_adapter import RustPolicyAdapter, get_rust_policy_adapter
from config import config


class PolicyAction(str, Enum):
    APPROVE = "APPROVE"
    BLOCK_NOISE = "BLOCK_NOISE"
    BLOCK_NEUTRAL = "BLOCK_NEUTRAL"
    REVIEW_QUEUE = "REVIEW_QUEUE"
    ERROR_RETRY = "ERROR_RETRY"


@dataclass
class ClassificationOutput:
    headline: str
    decision: str
    confidence: float
    probabilities: Dict[str, float]
    policy_action: PolicyAction
    policy_reason: str
    decider_latency_ms: float
    model_id: str
    requires_review: bool
    status: str = "success"
    error_message: Optional[str] = None
    policy_backend: str = "python"
    content_hash: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["policy_action"] = self.policy_action.value
        return d


class ClassificationService:
    """
    Applies System One Strands Decider classification and enforces policy routing.
    Delegates deterministic policy routing to RustPolicyAdapter when configured.
    """

    def __init__(
        self,
        decider_client: Optional[DeciderClient] = None,
        min_confidence: Optional[float] = None,
        policy_adapter: Optional[RustPolicyAdapter] = None,
    ):
        self.client = decider_client or DeciderClient()
        self.min_confidence = (
            config.min_confidence_threshold if min_confidence is None else min_confidence
        )
        self.policy_adapter = policy_adapter or get_rust_policy_adapter()

    def classify_headline(self, headline: str) -> ClassificationOutput:
        """
        Classifies headline and determines policy routing action based on calibrated confidence.
        """
        decider_res = self.client.ask(headline)
        evaluated = self.policy_adapter.evaluate_policy(
            headline=headline,
            raw_decision=decider_res.selected_option,
            confidence=decider_res.confidence,
            status=decider_res.status,
            error_message=decider_res.error_message,
            min_confidence=self.min_confidence,
        )

        raw_action = evaluated.get("policy_action", PolicyAction.REVIEW_QUEUE.value)
        try:
            action = PolicyAction(raw_action)
        except ValueError:
            action = PolicyAction.REVIEW_QUEUE

        probs = {} if decider_res.status != "success" else decider_res.probabilities

        return ClassificationOutput(
            headline=headline,
            decision=evaluated["decision"],
            confidence=float(evaluated["confidence"]),
            probabilities=probs,
            policy_action=action,
            policy_reason=evaluated["policy_reason"],
            decider_latency_ms=decider_res.latency_ms,
            model_id=decider_res.model_id,
            requires_review=bool(evaluated["requires_review"]),
            status=evaluated.get("status", decider_res.status),
            error_message=evaluated.get("error_message", decider_res.error_message),
            policy_backend=evaluated.get("policy_backend", "python"),
            content_hash=evaluated.get("content_hash"),
        )
