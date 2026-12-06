"""
SignalFlow AI - Historical News Event Builder & Deduplicator
Reads persisted signals non-destructively, resolves strict active universe
instruments, normalizes publication timestamps to UTC, and clusters duplicate
or syndicated headlines so repeated reports never inflate event-study sample sizes.
"""

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from src.database import SignalFlowDatabase
from src.deduplication import extract_published_date, normalize_headline
from src.event_study.models import (
    NormalizedNewsEvent,
    SentimentLabel,
    classify_confidence_bucket,
)
from src.market_universe.registry import MarketUniverseRegistry, market_universe_registry
from src.ticker_detection.detector import SmartTickerDetector
from src.ticker_detection.registry import InstrumentRegistry

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "are", "was",
        "were", "will", "after", "amid", "ahead", "over", "into", "about",
        "says", "report", "reports", "stock", "stocks", "market", "markets",
        "shares", "today", "news", "update",
    }
)


def parse_publication_timestamp(raw_ts: Optional[str]) -> Tuple[Optional[datetime], str]:
    """
    Parses RFC-2822 (RSS pubDate) or ISO-8601 timestamps into strict UTC datetimes.
    Returns (utc_datetime, source_tag) so callers know whether an authoritative
    publication time or fallback timestamp was used.
    """
    if not raw_ts or not isinstance(raw_ts, str):
        return None, "missing"
    cleaned = raw_ts.strip()
    if not cleaned:
        return None, "missing"

    # Try ISO-8601 first
    iso_cand = cleaned.replace(" ", "T")
    if iso_cand.endswith("Z"):
        iso_cand = iso_cand[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(iso_cand)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), "published_iso"
    except ValueError:
        pass

    # Try RFC-2822 (e.g. 'Sat, 21 Nov 2026 23:05:00 GMT')
    try:
        dt = parsedate_to_datetime(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), "published_rfc2822"
    except Exception:
        return None, "unparseable"


def _headline_tokens(text: str) -> Set[str]:
    norm = normalize_headline(text or "")
    return {tok for tok in _TOKEN_RE.findall(norm) if tok not in _STOPWORDS}


def _jaccard_similarity(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _normalize_sentiment(raw_label: Optional[str]) -> Optional[SentimentLabel]:
    val = (raw_label or "").strip().lower()
    if val == "bullish":
        return "Bullish"
    if val == "bearish":
        return "Bearish"
    if val == "neutral":
        return "Neutral"
    # Exclude pure 'Noise' / invalid labels cleanly
    return None


class EventStudyBuilder:
    """
    Constructs clean, deduplicated NormalizedNewsEvent records from SignalFlow AI's
    historical news database strictly within the centralized MarketUniverseRegistry.
    """

    def __init__(
        self,
        db: Optional[SignalFlowDatabase] = None,
        registry: Optional[MarketUniverseRegistry] = None,
        ticker_detector: Optional[SmartTickerDetector] = None,
    ):
        self.db = db or SignalFlowDatabase()
        self.registry = registry or market_universe_registry
        self.ticker_detector = ticker_detector

    def _resolve_symbols_for_signal(
        self,
        row: Dict[str, Any],
        include_inferred_tickers: bool = True,
    ) -> List[Tuple[str, str]]:
        """
        Extracts active canonical universe symbols for a signal row.
        Preserves persisted mappings and optionally falls back to read-only
        SmartTickerDetector analysis when historical rows lack saved mappings.
        """
        resolved: List[Tuple[str, str]] = []
        seen: Set[str] = set()

        for json_col in ("affected_instruments_json", "affected_assets_json"):
            raw_val = row.get(json_col)
            if not raw_val:
                continue
            try:
                parsed = json.loads(raw_val) if isinstance(raw_val, str) else raw_val
            except Exception:
                continue
            if not isinstance(parsed, list):
                continue
            for item in parsed:
                sym_raw = item.get("symbol") if isinstance(item, dict) else item
                if not isinstance(sym_raw, str):
                    continue
                norm_sym = self.registry.normalize_symbol(sym_raw)
                if norm_sym and self.registry.is_supported(norm_sym) and norm_sym not in seen:
                    seen.add(norm_sym)
                    resolved.append((norm_sym, "persisted_signal"))

        if not resolved and include_inferred_tickers:
            if self.ticker_detector is None:
                self.ticker_detector = SmartTickerDetector(
                    registry=InstrumentRegistry(universe_registry=self.registry)
                )
            detector = self.ticker_detector
            hl = row.get("headline") or ""
            det = detector.detect(headline=hl, article_id=str(row.get("id") or ""), use_gemini=False)
            for inst in det.affected_instruments:
                norm_sym = self.registry.normalize_symbol(inst.symbol)
                if norm_sym and self.registry.is_supported(norm_sym) and norm_sym not in seen:
                    seen.add(norm_sym)
                    resolved.append((norm_sym, "ticker_detector_readonly"))

        return resolved

    def build_events(
        self,
        symbols: Optional[Sequence[str]] = None,
        sentiments: Optional[Sequence[str]] = None,
        min_confidence: float = 0.0,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        deduplicate: bool = True,
        dedup_overlap_hours: float = 24.0,
        include_inferred_tickers: bool = True,
        limit: int = 500,
    ) -> List[NormalizedNewsEvent]:
        """
        Loads historical signals chronologically (earliest first), filters strictly to
        active universe symbols, parses publication timestamps, and tags duplicates.
        """
        allowed_syms: Optional[Set[str]] = None
        if symbols:
            allowed_syms = set()
            for s in symbols:
                norm = self.registry.normalize_symbol(s)
                if not norm or not self.registry.is_supported(norm):
                    raise ValueError(
                        f"Unsupported instrument '{s}'. Active universe contains only "
                        f"{self.registry.get_all_supported_symbols()}."
                    )
                allowed_syms.add(norm)

        allowed_sentiments: Optional[Set[str]] = None
        if sentiments:
            allowed_sentiments = {
                s_norm for s in sentiments if (s_norm := _normalize_sentiment(s)) is not None
            }

        start_dt, _ = parse_publication_timestamp(start_date) if start_date else (None, "")
        end_dt, _ = parse_publication_timestamp(end_date) if end_date else (None, "")
        if end_date and end_dt is not None and len(end_date.strip()) <= 10:
            # Make inclusive end-of-day when YYYY-MM-DD date string is passed
            end_dt = end_dt.replace(hour=23, minute=59, second=59)

        raw_rows = self.db.get_recent_signals(limit=limit)
        candidates: List[Tuple[datetime, NormalizedNewsEvent]] = []

        for row in raw_rows:
            # Prefer human-corrected label when explicitly reclassified; otherwise Decider sentiment
            effective_raw = row.get("corrected_label") or row.get("decider_sentiment")
            sentiment = _normalize_sentiment(effective_raw)
            if sentiment is None:
                continue
            if allowed_sentiments is not None and sentiment not in allowed_sentiments:
                continue

            conf = float(row.get("decider_confidence") or 0.0)
            if conf < min_confidence:
                continue

            raw_pub = row.get("published_at") or row.get("timestamp")
            pub_dt, ts_source = parse_publication_timestamp(raw_pub)
            if pub_dt is None:
                continue
            if not row.get("published_at") and ts_source == "published_iso":
                # Keep accurate record when source timestamp lacks RFC-2822 RSS header
                ts_source = "published_iso"

            if start_dt is not None and pub_dt < start_dt:
                continue
            if end_dt is not None and pub_dt > end_dt:
                continue

            sym_pairs = self._resolve_symbols_for_signal(
                row,
                include_inferred_tickers=include_inferred_tickers,
            )
            if not sym_pairs:
                continue

            iso_pub = pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            for sym, sym_src in sym_pairs:
                if allowed_syms is not None and sym not in allowed_syms:
                    continue
                inst = self.registry.get_instrument(sym)
                ac = inst.asset_class if inst else "FOREX"
                fp = row.get("article_fingerprint") or ""
                base_group = fp[:16] if fp else hashlib.sha256(
                    f"{sym}:{normalize_headline(row.get('headline') or '')}:{extract_published_date(iso_pub)}".encode("utf-8")
                ).hexdigest()[:16]

                ev = NormalizedNewsEvent(
                    signal_id=int(row["id"]),
                    canonical_symbol=sym,
                    asset_class=ac,
                    headline=str(row.get("headline") or ""),
                    sentiment=sentiment,
                    original_sentiment=str(row.get("decider_sentiment") or ""),
                    corrected_label=row.get("corrected_label"),
                    confidence=round(conf, 4),
                    confidence_bucket=classify_confidence_bucket(conf),
                    published_timestamp=iso_pub,
                    event_timestamp=iso_pub,
                    timestamp_source=ts_source,
                    publisher=str(row.get("publisher") or "Unknown"),
                    data_source="signalflow_sqlite",
                    event_group_id=f"{sym}:{base_group}",
                    is_primary_in_group=True,
                    event_category=row.get("event_category"),
                    article_fingerprint=fp or None,
                    symbol_source=sym_src,
                )
                candidates.append((pub_dt, ev))

        # Sort strictly chronologically (earliest first) for deterministic primary event selection
        candidates.sort(key=lambda item: (item[0], item[1].signal_id, item[1].canonical_symbol))

        if not deduplicate:
            return [ev for _, ev in candidates]

        # Cluster duplicates per symbol: exact fingerprint OR high-overlap headline within overlap_hours
        overlap_sec = float(dedup_overlap_hours) * 3600.0
        clusters_by_sym: Dict[str, List[Dict[str, Any]]] = {}
        final_events: List[NormalizedNewsEvent] = []

        for pub_dt, ev in candidates:
            sym = ev.canonical_symbol
            tokens = _headline_tokens(ev.headline)
            sym_clusters = clusters_by_sym.setdefault(sym, [])
            matched_cluster: Optional[Dict[str, Any]] = None

            for cl in reversed(sym_clusters):
                delta_sec = (pub_dt - cl["last_dt"]).total_seconds()
                if delta_sec > overlap_sec:
                    continue
                same_fp = bool(ev.article_fingerprint and ev.article_fingerprint in cl["fingerprints"])
                sim = _jaccard_similarity(tokens, cl["tokens"])
                if same_fp or (cl["sentiment"] == ev.sentiment and sim >= 0.65):
                    matched_cluster = cl
                    break

            if matched_cluster is not None:
                matched_cluster["last_dt"] = pub_dt
                if ev.article_fingerprint:
                    matched_cluster["fingerprints"].add(ev.article_fingerprint)
                matched_cluster["tokens"] |= tokens
                ev.event_group_id = matched_cluster["group_id"]
                ev.is_primary_in_group = False
            else:
                grp_id = ev.event_group_id
                sym_clusters.append(
                    {
                        "group_id": grp_id,
                        "last_dt": pub_dt,
                        "sentiment": ev.sentiment,
                        "fingerprints": {ev.article_fingerprint} if ev.article_fingerprint else set(),
                        "tokens": set(tokens),
                    }
                )
                ev.is_primary_in_group = True

            final_events.append(ev)

        return final_events
