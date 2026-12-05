"""
SignalFlow AI - Rust Policy & Deduplication Adapter
Provides a controlled feature-flagged bridge (`RUST_POLICY_ENABLED`) between Python services
and the PyO3 Rust native extension (`signalflow_rust_policy`) while preserving full Python
parity, runtime logging of the active implementation, and fail-closed safety guarantees.
"""

import hashlib
import logging
import math
import re
from typing import Any, Dict, List, Optional, Sequence

from config import config

logger = logging.getLogger(__name__)

_IGNORED_PROVIDER_IDS = ("manual-input", "none", "null", "undefined")
_MAX_HEADLINE_BYTES = 32 * 1024
_UNICODE_PUNCT_TRANS = str.maketrans(
    {
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "—": "-",
        "–": "-",
        "−": "-",
        "…": "...",
    }
)
_NON_WORD_SPACE_RE = re.compile(r"[^\w\s]")
_ISO_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def py_normalize_headline(text: str) -> str:
    """Pure Python reference implementation of headline normalization."""
    if not text:
        return ""

    t = text.translate(_UNICODE_PUNCT_TRANS).lower()
    clean = _NON_WORD_SPACE_RE.sub("", t)
    return " ".join(clean.split())


def py_canonicalize_url(url: str) -> str:
    """Pure Python reference implementation of URL canonicalization."""
    if not url or not isinstance(url, str):
        return ""

    url_str = url.strip()
    if not url_str or url_str.startswith("manual://"):
        return url_str

    clean = url_str.split("?")[0].split("#")[0].strip().rstrip("/")
    return clean.lower()


def py_extract_published_date(published_at: Optional[str]) -> str:
    """Pure Python reference implementation of YYYY-MM-DD publication date extraction."""
    if not published_at or not isinstance(published_at, str):
        return ""

    s = published_at.strip()
    match = _ISO_DATE_RE.search(s)
    if match:
        return match.group(1)

    try:
        from email.utils import parsedate_to_datetime

        dt = parsedate_to_datetime(s)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        pass

    return s[:10]


def py_compute_article_fingerprint(
    provider_article_id: Optional[str] = None,
    canonical_url: Optional[str] = None,
    headline: str = "",
    publisher: str = "",
    published_at: Optional[str] = None,
) -> str:
    """Pure Python reference implementation of 3-tier SHA-256 identity hashing."""
    if provider_article_id and isinstance(provider_article_id, str):
        pid = provider_article_id.strip()
        if pid and pid not in _IGNORED_PROVIDER_IDS:
            content = f"PID:{pid}"
            return hashlib.sha256(content.encode("utf-8")).hexdigest()

    can_url = py_canonicalize_url(canonical_url or "")
    if can_url and can_url.startswith(("http://", "https://")):
        content = f"URL:{can_url}"
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    norm_h = py_normalize_headline(headline)
    norm_pub = (publisher or "unknown").strip().lower()
    date_str = py_extract_published_date(published_at)

    content = f"FALLBACK:{norm_pub}|{date_str}|{norm_h}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _sanitize_audit_confidence(confidence: Optional[float]) -> float:
    if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
        val = float(confidence)
        if math.isfinite(val) and 0.0 <= val <= 1.0:
            return val
    return 0.0


def evaluate_policy_python(
    headline: str,
    raw_decision: str,
    confidence: Optional[float],
    status: str = "success",
    error_message: Optional[str] = None,
    min_confidence: float = 0.80,
    provider_article_id: Optional[str] = None,
    canonical_url: Optional[str] = None,
    publisher: Optional[str] = None,
    published_at: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Validated Python policy evaluation matching verified production rules
    plus explicit NaN / +/-inf / empty-headline / bad-threshold fail-safe guards.
    """
    canonical_headline = py_normalize_headline(headline)
    content_hash = py_compute_article_fingerprint(
        provider_article_id=provider_article_id,
        canonical_url=canonical_url,
        headline=headline,
        publisher=publisher or "",
        published_at=published_at,
    )

    if (
        not isinstance(min_confidence, (int, float))
        or isinstance(min_confidence, bool)
        or not math.isfinite(float(min_confidence))
        or float(min_confidence) < 0.0
        or float(min_confidence) > 1.0
    ):
        return {
            "policy_action": "REVIEW_QUEUE",
            "decision": (raw_decision or "").strip().capitalize(),
            "confidence": 0.0,
            "requires_review": True,
            "policy_reason": (
                f"Policy: Invalid threshold configuration ({min_confidence}). "
                "Routed to review queue."
            ),
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    threshold = float(min_confidence)

    if status != "success":
        return {
            "policy_action": "REVIEW_QUEUE",
            "decision": "Error",
            "confidence": 0.0,
            "requires_review": True,
            "policy_reason": f"Decider service failure: {error_message}. Routed to review queue.",
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    decision = (raw_decision or "").strip().capitalize()

    if not isinstance(headline, str) or not headline.strip():
        return {
            "policy_action": "REVIEW_QUEUE",
            "decision": decision,
            "confidence": _sanitize_audit_confidence(confidence),
            "requires_review": True,
            "policy_reason": (
                "Policy: Invalid headline input: headline must not be empty or whitespace-only. "
                "Routed to review queue for verification."
            ),
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    if len(headline.encode("utf-8")) > _MAX_HEADLINE_BYTES:
        return {
            "policy_action": "REVIEW_QUEUE",
            "decision": decision,
            "confidence": _sanitize_audit_confidence(confidence),
            "requires_review": True,
            "policy_reason": (
                "Policy: Invalid headline input: headline size exceeds limit. "
                "Routed to review queue for verification."
            ),
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    if decision == "Noise":
        return {
            "policy_action": "BLOCK_NOISE",
            "decision": decision,
            "confidence": _sanitize_audit_confidence(confidence),
            "requires_review": False,
            "policy_reason": "Policy: Dropped locally as non-market noise (0 ms cloud latency, $0.00 cost).",
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    if decision == "Neutral":
        return {
            "policy_action": "BLOCK_NEUTRAL",
            "decision": decision,
            "confidence": _sanitize_audit_confidence(confidence),
            "requires_review": False,
            "policy_reason": "Policy: Stored locally as consensus neutral news (cloud analysis skipped).",
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    if (
        confidence is None
        or isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(float(confidence))
        or float(confidence) <= 0.0
        or float(confidence) > 1.0
    ):
        return {
            "policy_action": "REVIEW_QUEUE",
            "decision": decision,
            "confidence": 0.0,
            "requires_review": True,
            "policy_reason": "Policy: Invalid or unavailable confidence score. Routed to review queue for verification.",
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    conf = float(confidence)

    if conf < threshold:
        return {
            "policy_action": "REVIEW_QUEUE",
            "decision": decision,
            "confidence": conf,
            "requires_review": True,
            "policy_reason": (
                f"Policy: Low-confidence signal ({conf:.3f} < threshold {threshold:.2f}). "
                "Held in review queue."
            ),
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    if decision in ("Bullish", "Bearish"):
        return {
            "policy_action": "APPROVE",
            "decision": decision,
            "confidence": conf,
            "requires_review": False,
            "policy_reason": (
                f"Policy: High-conviction {decision} signal ({conf:.3f} >= {threshold:.2f}). "
                "Approved for cloud research."
            ),
            "canonical_headline": canonical_headline,
            "content_hash": content_hash,
            "status": status,
            "error_message": error_message,
        }

    return {
        "policy_action": "REVIEW_QUEUE",
        "decision": decision,
        "confidence": conf,
        "requires_review": True,
        "policy_reason": f"Policy: Unknown classification '{decision}'. Held in review queue.",
        "canonical_headline": canonical_headline,
        "content_hash": content_hash,
        "status": status,
        "error_message": error_message,
    }


def evaluate_batch_python(
    items: Sequence[Any],
    min_confidence: float = 0.80,
    max_batch_size: int = 500,
) -> Dict[str, Any]:
    """
    Pure Python reference implementation of batch policy evaluation matching Rust
    `pipeline::evaluate_batch_inputs` semantics (order preservation, partial item error
    isolation, batch limits, and deterministic in-batch SHA-256 duplicate tagging).
    """
    if max_batch_size <= 0 or len(items) > max_batch_size:
        raise ValueError(
            f"Batch size {len(items)} exceeds maximum allowed limit {max_batch_size}"
        )

    results: List[Dict[str, Any]] = []
    seen_hashes: Dict[str, int] = {}
    processed_count = 0
    error_count = 0
    approved_count = 0
    review_queue_count = 0
    blocked_noise_count = 0
    blocked_neutral_count = 0
    duplicate_in_batch_count = 0

    for idx, raw_item in enumerate(items):
        if not isinstance(raw_item, dict):
            error_count += 1
            results.append(
                {
                    "index": idx,
                    "ok": False,
                    "is_duplicate_in_batch": False,
                    "first_seen_index": None,
                    "error": "batch item must be a dict",
                    "decision": None,
                }
            )
            continue

        headline = raw_item.get("headline")
        raw_decision = raw_item.get("raw_decision")
        if not isinstance(headline, str):
            error_count += 1
            results.append(
                {
                    "index": idx,
                    "ok": False,
                    "is_duplicate_in_batch": False,
                    "first_seen_index": None,
                    "error": "missing or non-string required field 'headline'",
                    "decision": None,
                }
            )
            continue
        if not isinstance(raw_decision, str):
            error_count += 1
            results.append(
                {
                    "index": idx,
                    "ok": False,
                    "is_duplicate_in_batch": False,
                    "first_seen_index": None,
                    "error": "missing or non-string required field 'raw_decision'",
                    "decision": None,
                }
            )
            continue

        raw_conf = raw_item.get("confidence")
        if raw_conf is not None and (
            isinstance(raw_conf, bool) or not isinstance(raw_conf, (int, float))
        ):
            error_count += 1
            results.append(
                {
                    "index": idx,
                    "ok": False,
                    "is_duplicate_in_batch": False,
                    "first_seen_index": None,
                    "error": "field 'confidence' must be numeric",
                    "decision": None,
                }
            )
            continue

        opt_str_error: Optional[str] = None
        for opt_key in (
            "status",
            "error_message",
            "provider_article_id",
            "canonical_url",
            "publisher",
            "published_at",
        ):
            opt_val = raw_item.get(opt_key)
            if opt_val is not None and not isinstance(opt_val, str):
                opt_str_error = f"field '{opt_key}' must be str"
                break
        if opt_str_error is not None:
            error_count += 1
            results.append(
                {
                    "index": idx,
                    "ok": False,
                    "is_duplicate_in_batch": False,
                    "first_seen_index": None,
                    "error": opt_str_error,
                    "decision": None,
                }
            )
            continue

        dec = evaluate_policy_python(
            headline=headline,
            raw_decision=raw_decision,
            confidence=None if raw_conf is None else float(raw_conf),
            status=raw_item.get("status") or "success",
            error_message=raw_item.get("error_message"),
            min_confidence=min_confidence,
            provider_article_id=raw_item.get("provider_article_id"),
            canonical_url=raw_item.get("canonical_url"),
            publisher=raw_item.get("publisher"),
            published_at=raw_item.get("published_at"),
        )

        processed_count += 1
        action = dec["policy_action"]
        if action == "APPROVE":
            approved_count += 1
        elif action == "REVIEW_QUEUE":
            review_queue_count += 1
        elif action == "BLOCK_NOISE":
            blocked_noise_count += 1
        elif action == "BLOCK_NEUTRAL":
            blocked_neutral_count += 1

        content_hash = dec.get("content_hash") or ""
        is_dup = False
        first_seen: Optional[int] = None
        if content_hash:
            if content_hash in seen_hashes:
                is_dup = True
                first_seen = seen_hashes[content_hash]
                duplicate_in_batch_count += 1
            else:
                seen_hashes[content_hash] = idx

        results.append(
            {
                "index": idx,
                "ok": True,
                "is_duplicate_in_batch": is_dup,
                "first_seen_index": first_seen,
                "error": None,
                "decision": dec,
            }
        )

    return {
        "total_items": len(items),
        "processed_count": processed_count,
        "error_count": error_count,
        "approved_count": approved_count,
        "review_queue_count": review_queue_count,
        "blocked_noise_count": blocked_noise_count,
        "blocked_neutral_count": blocked_neutral_count,
        "duplicate_in_batch_count": duplicate_in_batch_count,
        "results": results,
    }


def _try_import_rust_module() -> Optional[Any]:
    try:
        import signalflow_rust_policy  # type: ignore

        return signalflow_rust_policy
    except ImportError:
        return None


class RustPolicyAdapter:
    """
    Coordinates deterministic policy routing and normalization/hashing between
    the PyO3 Rust native extension and the validated Python implementation.
    """

    def __init__(
        self,
        enabled: Optional[bool] = None,
        fallback_to_python: Optional[bool] = None,
        rust_module: Optional[Any] = None,
        resolve_rust_module: bool = True,
    ):
        self.enabled = config.rust_policy_enabled if enabled is None else bool(enabled)
        self.fallback_to_python = (
            config.rust_policy_fallback_to_python
            if fallback_to_python is None
            else bool(fallback_to_python)
        )
        if rust_module is not None:
            self._rust_module = rust_module
        elif resolve_rust_module:
            self._rust_module = _try_import_rust_module()
        else:
            self._rust_module = None

    @property
    def rust_available(self) -> bool:
        return self._rust_module is not None

    def active_backend_info(self) -> Dict[str, Any]:
        if not self.enabled:
            mode = "python"
        elif self._rust_module is not None:
            mode = "rust"
        elif self.fallback_to_python:
            mode = "python_fallback"
        else:
            mode = "unavailable_fail_closed"

        return {
            "rust_enabled": self.enabled,
            "rust_extension_available": self.rust_available,
            "fallback_to_python": self.fallback_to_python,
            "active_backend": mode,
            "extension_version": getattr(self._rust_module, "__version__", None),
        }

    def normalize_headline(self, text: str) -> str:
        if not text:
            return ""
        if self.enabled:
            if self._rust_module is not None:
                try:
                    return str(self._rust_module.normalize_headline(text))
                except Exception as exc:
                    logger.warning(
                        "Rust normalize_headline failed (%s); fallback_to_python=%s",
                        type(exc).__name__,
                        self.fallback_to_python,
                    )
                    if not self.fallback_to_python:
                        raise
            else:
                logger.warning(
                    "RUST_POLICY_ENABLED=true but signalflow_rust_policy unavailable for normalize_headline; "
                    "fallback_to_python=%s",
                    self.fallback_to_python,
                )
                if not self.fallback_to_python:
                    raise RuntimeError("Rust policy extension unavailable and fallback disabled")
        return py_normalize_headline(text)

    def canonicalize_url(self, url: str) -> str:
        if not url or not isinstance(url, str):
            return ""
        if self.enabled:
            if self._rust_module is not None:
                try:
                    return str(self._rust_module.canonicalize_url(url))
                except Exception as exc:
                    logger.warning(
                        "Rust canonicalize_url failed (%s); fallback_to_python=%s",
                        type(exc).__name__,
                        self.fallback_to_python,
                    )
                    if not self.fallback_to_python:
                        raise
            elif not self.fallback_to_python:
                raise RuntimeError("Rust policy extension unavailable and fallback disabled")
        return py_canonicalize_url(url)

    def extract_published_date(self, published_at: Optional[str]) -> str:
        if not published_at or not isinstance(published_at, str):
            return ""
        if self.enabled:
            if self._rust_module is not None:
                try:
                    return str(self._rust_module.extract_published_date(published_at))
                except Exception as exc:
                    logger.warning(
                        "Rust extract_published_date failed (%s); fallback_to_python=%s",
                        type(exc).__name__,
                        self.fallback_to_python,
                    )
                    if not self.fallback_to_python:
                        raise
            elif not self.fallback_to_python:
                raise RuntimeError("Rust policy extension unavailable and fallback disabled")
        return py_extract_published_date(published_at)

    def compute_article_fingerprint(
        self,
        provider_article_id: Optional[str] = None,
        canonical_url: Optional[str] = None,
        headline: str = "",
        publisher: str = "",
        published_at: Optional[str] = None,
    ) -> str:
        if self.enabled:
            if self._rust_module is not None:
                try:
                    return str(
                        self._rust_module.compute_article_fingerprint(
                            provider_article_id,
                            canonical_url,
                            headline,
                            publisher or "",
                            published_at,
                        )
                    )
                except Exception as exc:
                    logger.warning(
                        "Rust compute_article_fingerprint failed (%s); fallback_to_python=%s",
                        type(exc).__name__,
                        self.fallback_to_python,
                    )
                    if not self.fallback_to_python:
                        raise
            else:
                logger.warning(
                    "RUST_POLICY_ENABLED=true but signalflow_rust_policy unavailable for hashing; "
                    "fallback_to_python=%s",
                    self.fallback_to_python,
                )
                if not self.fallback_to_python:
                    raise RuntimeError("Rust policy extension unavailable and fallback disabled")
        return py_compute_article_fingerprint(
            provider_article_id=provider_article_id,
            canonical_url=canonical_url,
            headline=headline,
            publisher=publisher or "",
            published_at=published_at,
        )

    def evaluate_policy(
        self,
        headline: str,
        raw_decision: str,
        confidence: Optional[float],
        status: str = "success",
        error_message: Optional[str] = None,
        min_confidence: Optional[float] = None,
        provider_article_id: Optional[str] = None,
        canonical_url: Optional[str] = None,
        publisher: Optional[str] = None,
        published_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        threshold = config.min_confidence_threshold if min_confidence is None else min_confidence

        if self.enabled:
            if self._rust_module is not None:
                try:
                    res = dict(
                        self._rust_module.evaluate_policy(
                            headline=headline,
                            raw_decision=raw_decision,
                            confidence=confidence,
                            status=status,
                            error_message=error_message,
                            min_confidence=threshold,
                            provider_article_id=provider_article_id,
                            canonical_url=canonical_url,
                            publisher=publisher,
                            published_at=published_at,
                        )
                    )
                    res["policy_backend"] = "rust"
                    logger.debug(
                        "Policy evaluated by backend=rust action=%s",
                        res.get("policy_action"),
                    )
                    return res
                except Exception as exc:
                    logger.warning(
                        "Rust policy evaluation failed (%s); fallback_to_python=%s",
                        type(exc).__name__,
                        self.fallback_to_python,
                    )
                    if not self.fallback_to_python:
                        return self._fail_closed_result(
                            headline=headline,
                            raw_decision=raw_decision,
                            error_detail=f"Rust policy execution failed: {type(exc).__name__}",
                        )
            else:
                logger.warning(
                    "RUST_POLICY_ENABLED=true but signalflow_rust_policy is not available; "
                    "fallback_to_python=%s",
                    self.fallback_to_python,
                )
                if not self.fallback_to_python:
                    return self._fail_closed_result(
                        headline=headline,
                        raw_decision=raw_decision,
                        error_detail="Rust policy extension unavailable and fallback disabled",
                    )

            res = evaluate_policy_python(
                headline=headline,
                raw_decision=raw_decision,
                confidence=confidence,
                status=status,
                error_message=error_message,
                min_confidence=threshold,
                provider_article_id=provider_article_id,
                canonical_url=canonical_url,
                publisher=publisher,
                published_at=published_at,
            )
            res["policy_backend"] = "python_fallback"
            return res

        res = evaluate_policy_python(
            headline=headline,
            raw_decision=raw_decision,
            confidence=confidence,
            status=status,
            error_message=error_message,
            min_confidence=threshold,
            provider_article_id=provider_article_id,
            canonical_url=canonical_url,
            publisher=publisher,
            published_at=published_at,
        )
        res["policy_backend"] = "python"
        logger.debug("Policy evaluated by backend=python action=%s", res.get("policy_action"))
        return res

    def evaluate_batch(
        self,
        items: Sequence[Any],
        min_confidence: Optional[float] = None,
        max_batch_size: Optional[int] = None,
        max_concurrency: Optional[int] = None,
    ) -> Dict[str, Any]:
        threshold = config.min_confidence_threshold if min_confidence is None else min_confidence
        batch_limit = config.rust_policy_max_batch_size if max_batch_size is None else max_batch_size
        concurrency = (
            config.rust_policy_max_concurrency if max_concurrency is None else max_concurrency
        )

        if self.enabled:
            if self._rust_module is not None:
                try:
                    res = dict(
                        self._rust_module.evaluate_batch(
                            list(items),
                            min_confidence=threshold,
                            max_batch_size=batch_limit,
                            max_concurrency=concurrency,
                        )
                    )
                    res["policy_backend"] = "rust"
                    return res
                except ValueError:
                    # Preserve explicit batch validation errors (e.g. batch size limit exceeded).
                    raise
                except Exception as exc:
                    logger.warning(
                        "Rust batch policy evaluation failed (%s); fallback_to_python=%s",
                        type(exc).__name__,
                        self.fallback_to_python,
                    )
                    if not self.fallback_to_python:
                        return self._fail_closed_batch_result(
                            items,
                            f"Rust batch policy execution failed: {type(exc).__name__}",
                        )
            else:
                logger.warning(
                    "RUST_POLICY_ENABLED=true but signalflow_rust_policy unavailable for batch; "
                    "fallback_to_python=%s",
                    self.fallback_to_python,
                )
                if not self.fallback_to_python:
                    return self._fail_closed_batch_result(
                        items,
                        "Rust policy extension unavailable and fallback disabled",
                    )

            res = evaluate_batch_python(
                items=items,
                min_confidence=threshold,
                max_batch_size=batch_limit,
            )
            res["policy_backend"] = "python_fallback"
            return res

        res = evaluate_batch_python(
            items=items,
            min_confidence=threshold,
            max_batch_size=batch_limit,
        )
        res["policy_backend"] = "python"
        return res

    @staticmethod
    def _fail_closed_batch_result(items: Sequence[Any], error_detail: str) -> Dict[str, Any]:
        results = []
        for idx, item in enumerate(items):
            headline = item.get("headline", "") if isinstance(item, dict) else ""
            raw_dec = item.get("raw_decision", "Error") if isinstance(item, dict) else "Error"
            dec = RustPolicyAdapter._fail_closed_result(
                headline=str(headline),
                raw_decision=str(raw_dec),
                error_detail=error_detail,
            )
            results.append(
                {
                    "index": idx,
                    "ok": False,
                    "is_duplicate_in_batch": False,
                    "first_seen_index": None,
                    "error": error_detail,
                    "decision": dec,
                }
            )
        return {
            "total_items": len(items),
            "processed_count": 0,
            "error_count": len(items),
            "approved_count": 0,
            "review_queue_count": len(items),
            "blocked_noise_count": 0,
            "blocked_neutral_count": 0,
            "duplicate_in_batch_count": 0,
            "results": results,
            "policy_backend": "fail_safe",
        }

    @staticmethod
    def _fail_closed_result(headline: str, raw_decision: str, error_detail: str) -> Dict[str, Any]:
        return {
            "policy_action": "REVIEW_QUEUE",
            "decision": (raw_decision or "Error").strip().capitalize() or "Error",
            "confidence": 0.0,
            "requires_review": True,
            "policy_reason": f"Policy fail-closed: {error_detail}. Routed to review queue.",
            "canonical_headline": py_normalize_headline(headline or ""),
            "content_hash": None,
            "status": "error_rust_policy",
            "error_message": error_detail,
            "policy_backend": "fail_safe",
        }


_default_adapter: Optional[RustPolicyAdapter] = None


def get_rust_policy_adapter() -> RustPolicyAdapter:
    global _default_adapter
    if _default_adapter is None:
        _default_adapter = RustPolicyAdapter()
        info = _default_adapter.active_backend_info()
        logger.info("Initialized RustPolicyAdapter: %s", info)
    return _default_adapter


def reset_rust_policy_adapter(adapter: Optional[RustPolicyAdapter] = None) -> RustPolicyAdapter:
    global _default_adapter
    _default_adapter = adapter
    return get_rust_policy_adapter()
