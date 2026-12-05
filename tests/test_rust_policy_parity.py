"""
Phase 1 & 2 Python-Rust Behavioral Parity Tests for SignalFlow AI.
Compares Python (`src.deduplication`, `src.classification_service`) directly against
compiled Rust PyO3 bindings (`signalflow_rust_policy`) over identical inputs.
"""

import json
import math
import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from src.classification_service import ClassificationService, PolicyAction
from src.decider_client import DeciderClient, DeciderResult
from src.deduplication import (
    canonicalize_url,
    compute_article_fingerprint,
    extract_published_date,
    normalize_headline,
)
from src.rust_policy_adapter import evaluate_batch_python

try:
    import signalflow_rust_policy as rust_policy
except ImportError:
    rust_policy = None

SAMPLE_HEADLINES_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_headlines.json"


@unittest.skipIf(
    rust_policy is None and os.environ.get("REQUIRE_RUST_EXTENSION") != "1",
    "signalflow_rust_policy PyO3 extension is not installed in current Python environment",
)
class TestNormalizationAndHashingParity(unittest.TestCase):
    def test_extension_loaded(self):
        self.assertIsNotNone(rust_policy)

    def test_headline_normalization_parity(self):
        cases = [
            "",
            "   \n\t  ",
            "  Federal Reserve: Announces 50 Bps Rate Hike!  ",
            "“ECB Holds Rates” — Lagarde Signals Neutral Stance…",
            "‘BoJ’ keeps yield-curve target −0.10% — MarketWatch",
            "Tesla reports Q3 net income surges 17% beating Wall Street estimates as automotive margins expand to 19.8%.",
            "NVIDIA_AI_2026: multi-billion $ contract & Q4 delivery!!",
            "Société Générale issues €500M green bond; Zürich FX steady",
            "EUR/USD jumps +1.25% after U.S. CPI cools to 2.4% YoY (vs. 2.6% est.)",
        ]
        for raw in cases:
            with self.subTest(headline=raw):
                self.assertEqual(
                    rust_policy.normalize_headline(raw),
                    normalize_headline(raw),
                )

    def test_sample_headlines_fixture_normalization_parity(self):
        if SAMPLE_HEADLINES_PATH.exists():
            items = json.loads(SAMPLE_HEADLINES_PATH.read_text(encoding="utf-8"))
            for item in items:
                h = item["headline"]
                pub = item.get("source", "")
                with self.subTest(id=item.get("id")):
                    self.assertEqual(rust_policy.normalize_headline(h), normalize_headline(h))
                    self.assertEqual(
                        rust_policy.compute_article_fingerprint(
                            None, None, h, pub, "2026-12-05T10:00:00Z"
                        ),
                        compute_article_fingerprint(
                            None, None, h, pub, "2026-12-05T10:00:00Z"
                        ),
                    )

    def test_canonicalize_url_parity(self):
        urls = [
            "",
            "   ",
            "manual://Direct-Input",
            "  manual://Direct-Input  ",
            "https://www.bloomberg.com/markets/rates?utm_source=rss&ref=home#top",
            "HTTPS://FINANCE.YAHOO.COM/news/article.html///",
            "http://example.com/news#section?x=1",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(rust_policy.canonicalize_url(url), canonicalize_url(url))

    def test_extract_published_date_parity(self):
        dates = [
            None,
            "",
            "   ",
            "2026-10-18T14:30:00Z",
            "2026-12-05 09:15:00+00:00",
            "Mon, 18 Oct 2026 12:00:00 +0000",
            "18 Oct 2026 12:00:00 GMT",
            "unrecognized-long-timestamp",
        ]
        for dt in dates:
            with self.subTest(published_at=dt):
                self.assertEqual(
                    rust_policy.extract_published_date(dt),
                    extract_published_date(dt),
                )

    def test_compute_article_fingerprint_parity(self):
        vectors = [
            ("BBG-12345", "https://bloomberg.com/1", "Fed Hikes", "Bloomberg", None),
            ("  BBG-12345  ", "https://reuters.com/2", "Different", "Reuters", "2026-10-18"),
            ("manual-input", "https://reuters.com/markets/fed?utm_source=rss", "Fed", "Reuters", None),
            ("none", "manual://direct-input", "Apple unveils M4!", "Manual Input", "2026-12-05T08:00:00Z"),
            (None, None, "Gold drops 2.1%!", "", "2026-10-15T10:00:00Z"),
            (None, None, "", "   ", None),
            ("null", "", "ECB Holds Rates — Lagarde", "FT", "Mon, 18 Oct 2026 12:00:00 +0000"),
        ]
        for pid, url, headline, pub, pub_at in vectors:
            with self.subTest(pid=pid, url=url, headline=headline):
                self.assertEqual(
                    rust_policy.compute_article_fingerprint(pid, url, headline, pub, pub_at),
                    compute_article_fingerprint(pid, url, headline, pub, pub_at),
                )


@unittest.skipIf(
    rust_policy is None and os.environ.get("REQUIRE_RUST_EXTENSION") != "1",
    "signalflow_rust_policy PyO3 extension is not installed in current Python environment",
)
class TestPolicyRoutingParity(unittest.TestCase):
    def _eval_python(self, headline, selected_option, confidence, status="success", error_message=None, min_conf=0.80):
        mock_client = MagicMock(spec=DeciderClient)
        mock_client.ask.return_value = DeciderResult(
            headline=headline,
            selected_option=selected_option,
            confidence=confidence,
            probabilities={},
            latency_ms=10.0,
            model_id="parity-model",
            status=status,
            error_message=error_message,
        )
        svc = ClassificationService(decider_client=mock_client, min_confidence=min_conf)
        return svc.classify_headline(headline)

    def test_standard_routing_and_boundaries_parity(self):
        cases = [
            ("Celebrity gala in Paris", "Noise", 0.95, "success", None, 0.80),
            ("Fed holds rates unchanged", "Neutral", 0.45, "success", None, 0.80),
            ("Tesla Q3 margin jumps", "Bullish", 0.00, "success", None, 0.80),
            ("Oil falls on supply glut", "Bearish", 0.50, "success", None, 0.80),
            ("Rumor on acquisition", "Bullish", 0.79, "success", None, 0.80),
            ("ECB hikes 25 bps", "Bullish", 0.80, "success", None, 0.80),
            ("Retail sales beat forecast", "Bullish", 0.81, "success", None, 0.80),
            ("Bank defaults on debt", "Bearish", 1.00, "success", None, 0.80),
            ("Negative confidence check", "Bullish", -0.20, "success", None, 0.80),
            ("Above 1.0 check", "Bearish", 1.25, "success", None, 0.80),
            ("Unknown sentiment label", "Unclear", 0.92, "success", None, 0.80),
            ("Decider failure", "Unknown", 0.0, "error_connection", "HTTP 500", 0.80),
        ]
        for headline, opt, conf, status, err, thresh in cases:
            with self.subTest(opt=opt, conf=conf, status=status):
                py_res = self._eval_python(headline, opt, conf, status=status, error_message=err, min_conf=thresh)
                rs_res = rust_policy.evaluate_policy(
                    headline=headline,
                    raw_decision=opt,
                    confidence=conf,
                    status=status,
                    error_message=err,
                    min_confidence=thresh,
                )
                self.assertEqual(rs_res["policy_action"], py_res.policy_action.value)
                self.assertEqual(rs_res["decision"], py_res.decision)
                self.assertEqual(rs_res["requires_review"], py_res.requires_review)
                self.assertEqual(rs_res["policy_reason"], py_res.policy_reason)
                self.assertAlmostEqual(rs_res["confidence"], py_res.confidence, places=12)

    def test_rust_guards_nan_inf_and_empty_headlines(self):
        # Safety checks mandated by Rust gatekeeper contract
        for bad_conf in (float("nan"), float("inf"), float("-inf"), None, True, False):
            rs_res = rust_policy.evaluate_policy("EUR/USD jumps", "Bullish", bad_conf)
            self.assertEqual(rs_res["policy_action"], PolicyAction.REVIEW_QUEUE.value)
            self.assertTrue(rs_res["requires_review"])
            self.assertTrue(math.isfinite(rs_res["confidence"]))

        empty_res = rust_policy.evaluate_policy("   ", "Bullish", 0.99)
        self.assertEqual(empty_res["policy_action"], PolicyAction.REVIEW_QUEUE.value)
        self.assertTrue(empty_res["requires_review"])


@unittest.skipIf(
    rust_policy is None and os.environ.get("REQUIRE_RUST_EXTENSION") != "1",
    "signalflow_rust_policy PyO3 extension is not installed in current Python environment",
)
class TestBatchEvaluationParity(unittest.TestCase):
    def test_batch_parity_order_partial_errors_and_duplicates(self):
        items = [
            {
                "headline": "Tesla reports Q3 margin beat",
                "raw_decision": "Bullish",
                "confidence": 0.94,
                "canonical_url": "https://bloomberg.com/tsla?utm_source=feed",
                "publisher": "Bloomberg",
            },
            {"raw_decision": "Bullish", "confidence": 0.90},
            {
                "headline": "Tesla reports Q3 margin beat",
                "raw_decision": "Bullish",
                "confidence": 0.94,
                "canonical_url": "https://bloomberg.com/tsla",
                "publisher": "Bloomberg",
            },
            {"headline": "Fed holds rates", "raw_decision": "Neutral", "confidence": 0.65},
            {"headline": "Gossip headline", "raw_decision": "Noise", "confidence": 0.91},
            {"headline": "M&A rumor", "raw_decision": "Bearish", "confidence": 0.72},
        ]
        py_sum = evaluate_batch_python(items, min_confidence=0.80, max_batch_size=50)
        rs_sum = rust_policy.evaluate_batch(
            items, min_confidence=0.80, max_batch_size=50, max_concurrency=4
        )
        for key in (
            "total_items",
            "processed_count",
            "error_count",
            "approved_count",
            "review_queue_count",
            "blocked_noise_count",
            "blocked_neutral_count",
            "duplicate_in_batch_count",
        ):
            self.assertEqual(rs_sum[key], py_sum[key])

        for p_row, r_row in zip(py_sum["results"], rs_sum["results"]):
            self.assertEqual(r_row["index"], p_row["index"])
            self.assertEqual(r_row["ok"], p_row["ok"])
            self.assertEqual(r_row["is_duplicate_in_batch"], p_row["is_duplicate_in_batch"])
            self.assertEqual(r_row["first_seen_index"], p_row["first_seen_index"])
            if p_row["ok"]:
                self.assertEqual(
                    r_row["decision"]["policy_action"],
                    p_row["decision"]["policy_action"],
                )
                self.assertEqual(
                    r_row["decision"]["content_hash"],
                    p_row["decision"]["content_hash"],
                )


if __name__ == "__main__":
    unittest.main()
