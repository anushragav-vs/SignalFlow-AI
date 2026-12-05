"""
SignalFlow AI - Centralized News Article Deduplication & Identity Engine
Implements strict 3-tier identity priority:
  Tier 1: Original provider article ID (when available)
  Tier 2: Canonicalized original article URL (when available)
  Tier 3: Fallback fingerprint (normalized headline + source/publisher + publication date)
"""

from typing import Optional

from src.rust_policy_adapter import (
    get_rust_policy_adapter,
    py_canonicalize_url,
    py_compute_article_fingerprint,
    py_extract_published_date,
    py_normalize_headline,
)


def normalize_headline(text: str) -> str:
    """
    Normalizes news headline by trimming whitespace, lowercasing,
    collapsing multiple spaces, and removing punctuation differences.
    Routes through the Rust extension when RUST_POLICY_ENABLED=true.
    """
    return get_rust_policy_adapter().normalize_headline(text)


def canonicalize_url(url: str) -> str:
    """
    Strips query parameters (tracking, sessions, ids) and fragments from URLs,
    normalizing scheme and host to lowercase and stripping trailing slashes.
    Routes through the Rust extension when RUST_POLICY_ENABLED=true.
    """
    return get_rust_policy_adapter().canonicalize_url(url)


def extract_published_date(published_at: Optional[str]) -> str:
    """
    Extracts standard YYYY-MM-DD date string from date strings to prevent
    minor timestamp or timezone differences from splitting the same article.
    Routes through the Rust extension when RUST_POLICY_ENABLED=true.
    """
    return get_rust_policy_adapter().extract_published_date(published_at)


def compute_article_fingerprint(
    provider_article_id: Optional[str] = None,
    canonical_url: Optional[str] = None,
    headline: str = "",
    publisher: str = "",
    published_at: Optional[str] = None,
) -> str:
    """
    Computes a deterministic SHA-256 identity fingerprint following priority:
    1. Provider article ID (when valid and non-generic)
    2. Canonical URL (when valid http/https)
    3. Fallback: Normalized Headline + Publisher + Publication Date (YYYY-MM-DD)
    Routes through the Rust extension when RUST_POLICY_ENABLED=true.
    """
    return get_rust_policy_adapter().compute_article_fingerprint(
        provider_article_id=provider_article_id,
        canonical_url=canonical_url,
        headline=headline,
        publisher=publisher,
        published_at=published_at,
    )
