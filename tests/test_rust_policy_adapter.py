"""
Phase 3 Integration Tests for RustPolicyAdapter, Feature Flags, Fallback,
Concurrent Duplicate Gemini Prevention, and API Compatibility.
"""

import gc
import os
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from api import get_config, get_health, update_config, UpdateConfigRequest
from src.classification_service import ClassificationService, PolicyAction
from src.database import SignalFlowDatabase
from src.decider_client import DeciderClient, DeciderResult
from src.gemini_service import GeminiAnalysisResult, GeminiService, StructuredFinancialAnalysis
from src.pipeline import SignalFlowPipeline
from src.rss_service import NormalizedArticle
from src.rust_policy_adapter import RustPolicyAdapter, reset_rust_policy_adapter


class TestRustPolicyAdapterAndFallback(unittest.TestCase):
    def tearDown(self):
        reset_rust_policy_adapter(None)

    def test_python_only_mode_when_feature_flag_disabled(self):
        adapter = RustPolicyAdapter(enabled=False, resolve_rust_module=False)
        info = adapter.active_backend_info()
        self.assertEqual(info["active_backend"], "python")

        res = adapter.evaluate_policy(
            headline="ECB raises rates 25 bps",
            raw_decision="Bullish",
            confidence=0.92,
            min_confidence=0.80,
        )
        self.assertEqual(res["policy_action"], "APPROVE")
        self.assertEqual(res["policy_backend"], "python")
        self.assertFalse(res["requires_review"])

    def test_rust_mode_routes_through_extension_when_enabled(self):
        fake_rust = SimpleNamespace(
            __version__="0.1.0-test",
            normalize_headline=lambda t: f"rust:{t.strip().lower()}",
            canonicalize_url=lambda u: u.strip().lower(),
            extract_published_date=lambda d: "2026-12-05",
            compute_article_fingerprint=lambda *args: "a" * 64,
            evaluate_policy=lambda **kwargs: {
                "policy_action": "APPROVE",
                "decision": "Bullish",
                "confidence": kwargs["confidence"],
                "requires_review": False,
                "policy_reason": "Evaluated in Rust",
                "canonical_headline": "ecb raises rates 25 bps",
                "content_hash": "a" * 64,
                "status": "success",
                "error_message": None,
            },
        )
        adapter = RustPolicyAdapter(enabled=True, rust_module=fake_rust)
        self.assertEqual(adapter.active_backend_info()["active_backend"], "rust")
        self.assertEqual(adapter.normalize_headline("  ECB  "), "rust:ecb")

        mock_client = MagicMock(spec=DeciderClient)
        mock_client.ask.return_value = DeciderResult(
            headline="ECB raises rates 25 bps",
            selected_option="Bullish",
            confidence=0.91,
            probabilities={"Bullish": 0.91},
            latency_ms=11.0,
            model_id="test-decider",
            status="success",
        )
        clf_service = ClassificationService(
            decider_client=mock_client,
            min_confidence=0.80,
            policy_adapter=adapter,
        )
        out = clf_service.classify_headline("ECB raises rates 25 bps")
        self.assertEqual(out.policy_action, PolicyAction.APPROVE)
        self.assertEqual(out.policy_backend, "rust")
        self.assertEqual(out.content_hash, "a" * 64)

    def test_fallback_to_python_when_rust_raises_and_fallback_enabled(self):
        def broken_eval(**kwargs):
            raise RuntimeError("simulated FFI panic")

        broken_rust = SimpleNamespace(evaluate_policy=broken_eval)
        adapter = RustPolicyAdapter(
            enabled=True,
            fallback_to_python=True,
            rust_module=broken_rust,
        )
        res = adapter.evaluate_policy(
            headline="Oil plunges on demand fears",
            raw_decision="Bearish",
            confidence=0.88,
            min_confidence=0.80,
        )
        self.assertEqual(res["policy_action"], "APPROVE")
        self.assertEqual(res["policy_backend"], "python_fallback")

    def test_fail_closed_when_rust_unavailable_and_fallback_disabled(self):
        adapter = RustPolicyAdapter(
            enabled=True,
            fallback_to_python=False,
            rust_module=None,
            resolve_rust_module=False,
        )
        res = adapter.evaluate_policy(
            headline="Oil surges 6%",
            raw_decision="Bullish",
            confidence=0.99,
            min_confidence=0.80,
        )
        self.assertEqual(res["policy_action"], "REVIEW_QUEUE")
        self.assertTrue(res["requires_review"])
        self.assertEqual(res["policy_backend"], "fail_safe")

    def test_nan_inf_and_empty_headline_fail_safely_in_python_adapter(self):
        adapter = RustPolicyAdapter(enabled=False, resolve_rust_module=False)
        for bad_conf in (float("nan"), float("inf"), float("-inf"), None, -0.5, 1.5, True, False):
            res = adapter.evaluate_policy(
                headline="EUR/USD rallies sharply",
                raw_decision="Bullish",
                confidence=bad_conf,
                min_confidence=0.80,
            )
            self.assertEqual(res["policy_action"], "REVIEW_QUEUE")
            self.assertTrue(res["requires_review"])

        empty_res = adapter.evaluate_policy(
            headline="   \t\n ",
            raw_decision="Bullish",
            confidence=0.95,
            min_confidence=0.80,
        )
        self.assertEqual(empty_res["policy_action"], "REVIEW_QUEUE")
        self.assertTrue(empty_res["requires_review"])

    def test_batch_evaluation_order_partial_failure_duplicates_and_limit(self):
        adapter = RustPolicyAdapter(enabled=False, resolve_rust_module=False)

        empty = adapter.evaluate_batch([])
        self.assertEqual(empty["total_items"], 0)
        self.assertEqual(empty["results"], [])
        self.assertEqual(empty["policy_backend"], "python")

        batch = [
            {
                "headline": "Fed delivers 25 bps hike",
                "raw_decision": "Bullish",
                "confidence": 0.92,
                "canonical_url": "https://reuters.com/fed?utm_source=rss",
                "publisher": "Reuters",
            },
            {
                # Partial malformed item missing required 'headline'
                "raw_decision": "Bullish",
                "confidence": 0.95,
            },
            {
                # Duplicate via canonical URL
                "headline": "Fed delivers 25 bps hike",
                "raw_decision": "Bullish",
                "confidence": 0.92,
                "canonical_url": "https://reuters.com/fed",
                "publisher": "Reuters",
            },
            {
                "headline": "Celebrity wedding in Venice",
                "raw_decision": "Noise",
                "confidence": 0.88,
            },
        ]
        summary = adapter.evaluate_batch(batch, min_confidence=0.80, max_batch_size=50)
        self.assertEqual(summary["total_items"], 4)
        self.assertEqual(summary["processed_count"], 3)
        self.assertEqual(summary["error_count"], 1)
        self.assertEqual(summary["approved_count"], 2)
        self.assertEqual(summary["blocked_noise_count"], 1)
        self.assertEqual(summary["duplicate_in_batch_count"], 1)
        self.assertEqual([r["index"] for r in summary["results"]], [0, 1, 2, 3])
        self.assertFalse(summary["results"][1]["ok"])
        self.assertTrue(summary["results"][2]["is_duplicate_in_batch"])
        self.assertEqual(summary["results"][2]["first_seen_index"], 0)

        with self.assertRaises(ValueError):
            adapter.evaluate_batch(batch, max_batch_size=2)

    def test_batch_fail_closed_when_rust_unavailable_and_fallback_disabled(self):
        adapter = RustPolicyAdapter(
            enabled=True,
            fallback_to_python=False,
            rust_module=None,
            resolve_rust_module=False,
        )
        res = adapter.evaluate_batch(
            [{"headline": "NVIDIA surges", "raw_decision": "Bullish", "confidence": 0.95}]
        )
        self.assertEqual(res["policy_backend"], "fail_safe")
        self.assertEqual(res["approved_count"], 0)
        self.assertEqual(res["review_queue_count"], 1)
        self.assertEqual(res["results"][0]["decision"]["policy_action"], "REVIEW_QUEUE")


class TestPipelineConcurrencyAndAPI(unittest.TestCase):
    def test_concurrent_duplicate_article_invokes_gemini_only_once(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "concurrent.db")
            db = SignalFlowDatabase(db_path=db_path)

            mock_decider = MagicMock(spec=DeciderClient)
            mock_decider.ask.return_value = DeciderResult(
                headline="Federal Reserve delivers surprise 50 bps rate hike",
                selected_option="Bullish",
                confidence=0.96,
                probabilities={"Bullish": 0.96},
                latency_ms=10.0,
                model_id="test-decider",
                status="success",
            )
            adapter = RustPolicyAdapter(enabled=False, resolve_rust_module=False)
            classifier = ClassificationService(
                decider_client=mock_decider,
                min_confidence=0.80,
                policy_adapter=adapter,
            )

            mock_gemini = MagicMock(spec=GeminiService)

            def slow_gemini(**kwargs):
                time.sleep(0.05)
                return GeminiAnalysisResult(
                    headline=kwargs["headline"],
                    decision=kwargs["decision"],
                    confidence=kwargs["confidence"],
                    model_id="gemini-3.5-flash-lite",
                    latency_ms=50.0,
                    analysis=StructuredFinancialAnalysis(event_summary="FOMC surprise hike."),
                    total_tokens=150,
                    estimated_cost_usd=0.00002,
                    status="success",
                )

            mock_gemini.analyze_headline.side_effect = slow_gemini
            pipeline = SignalFlowPipeline(
                classification_service=classifier,
                gemini_service=mock_gemini,
                database=db,
            )

            article = NormalizedArticle(
                headline="Federal Reserve delivers surprise 50 bps rate hike",
                normalized_headline="federal reserve delivers surprise 50 bps rate hike",
                canonical_url="https://reuters.com/fomc-surprise",
                publisher="Reuters",
                description="FOMC tightened unexpectedly.",
                published_at="2026-12-05T10:00:00Z",
                dedup_hash="concurrent_test_hash_001",
                is_live=True,
            )

            results = []
            errors = []

            def worker():
                try:
                    results.append(pipeline.process_article(article))
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=worker) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(errors, [])
            self.assertEqual(len(results), 4)
            self.assertEqual(mock_gemini.analyze_headline.call_count, 1)

            with db._get_connection() as conn:
                row_count = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
                self.assertEqual(row_count, 1)

    def test_api_health_and_config_include_policy_engine_metadata(self):
        health = get_health()
        self.assertIn("policy_engine", health)
        self.assertIn("active_backend", health["policy_engine"])

        cfg = get_config()
        self.assertIn("policy_engine", cfg)
        orig_thresh = cfg["min_confidence_threshold"]
        try:
            updated = update_config(UpdateConfigRequest(min_confidence_threshold=0.85))
            self.assertEqual(updated["min_confidence_threshold"], 0.85)
        finally:
            update_config(UpdateConfigRequest(min_confidence_threshold=orig_thresh))

    def test_benchmark_runner_produces_honest_structured_metrics(self):
        from scripts.benchmark_rust_policy import run_all_benchmarks

        report = run_all_benchmarks(iterations=2, warmup=1, include_decider=False)
        self.assertIn("micro_python", report)
        self.assertIn("batch_workloads", report)
        self.assertGreater(report["micro_python"]["normalize_headline"]["records_per_sec"], 0.0)
        if not report["rust_extension_loaded"]:
            self.assertEqual(report["micro_rust"]["status"], "unavailable_not_compiled")


if __name__ == "__main__":
    unittest.main()
