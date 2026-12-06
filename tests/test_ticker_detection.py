"""
SignalFlow AI - Unit Tests for Smart Ticker Detection
Tests deterministic matching, context-aware economic relationship classification,
explicit vs indirect distinctions, manual correction, and centralized registry validation.
"""

import unittest
from unittest.mock import MagicMock
from src.market_universe import MarketUniverseRegistry, UniverseInstrument
from src.ticker_detection.registry import InstrumentRegistry
from src.ticker_detection.matcher import DeterministicEntityMatcher
from src.ticker_detection.relationship_engine import EconomicRelationshipEngine
from src.ticker_detection.gemini_extractor import GeminiEntityExtractor
from src.ticker_detection.detector import SmartTickerDetector


class TestSmartTickerDetection(unittest.TestCase):
    def setUp(self):
        self.universe = MarketUniverseRegistry()
        self.registry = InstrumentRegistry(universe_registry=self.universe)
        self.matcher = DeterministicEntityMatcher(registry=self.registry)
        self.rel_engine = EconomicRelationshipEngine(registry=self.registry)
        self.detector = SmartTickerDetector(registry=self.registry)

    def test_eur_usd_explicit_detection(self):
        text = "EUR/USD edged higher today following European trade balance data."
        res = self.matcher.match(text)
        self.assertIn("EURUSD", res["explicit_instruments"])
        self.assertIn("EUR", res["currencies"])
        self.assertIn("USD", res["currencies"])

    def test_eurusd_alias_detection(self):
        text = "EURUSD rallied 45 pips during the London morning session."
        res = self.matcher.match(text)
        self.assertIn("EURUSD", res["explicit_instruments"])
        self.assertIn("EUR", res["currencies"])
        self.assertIn("USD", res["currencies"])

    def test_euro_dollar_and_fiber_aliases(self):
        text1 = "Euro Dollar holds steady ahead of key rate decision."
        res1 = self.matcher.match(text1)
        self.assertIn("EURUSD", res1["explicit_instruments"])

        text2 = "Fiber tests key resistance at 1.0950."
        res2 = self.matcher.match(text2)
        self.assertIn("EURUSD", res2["explicit_instruments"])

    def test_cable_alias_detection(self):
        text = "Cable slips below 1.3000 as Bank of England signals potential pause."
        res = self.matcher.match(text)
        self.assertIn("GBPUSD", res["explicit_instruments"])
        self.assertIn("GBP", res["currencies"])
        self.assertIn("USD", res["currencies"])
        cb_names = [cb["name"] for cb in res["central_banks"]]
        self.assertIn("Bank of England", cb_names)

    def test_silver_xag_alias_detection(self):
        text = "Spot Silver and XAGUSD surge on industrial demand after Powell remarks."
        res = self.matcher.match(text)
        self.assertIn("XAGUSD", res["explicit_instruments"])
        self.assertIn("XAG", res["currencies"])
        self.assertIn("USD", res["currencies"])

    def test_removed_legacy_pairs_excluded(self):
        text = "Dollar Yen (USD/JPY) and AUD/USD move after Bank of Japan remarks."
        res = self.detector.detect(text)
        syms = {inst.symbol for inst in res.affected_instruments}
        self.assertNotIn("USD/JPY", syms)
        self.assertNotIn("USDJPY", syms)
        self.assertNotIn("AUD/USD", syms)
        self.assertNotIn("AUDUSD", syms)

    def test_central_bank_detection_active_majors(self):
        banks_text = (
            "Federal Reserve and European Central Bank issue joint liquidity guidelines "
            "while the Bank of England monitors Sterling volatility."
        )
        res = self.matcher.match(banks_text)
        cbs = [cb["name"] for cb in res["central_banks"]]
        self.assertIn("Federal Reserve", cbs)
        self.assertIn("European Central Bank", cbs)
        self.assertIn("Bank of England", cbs)

    def test_economic_indicators_detection(self):
        text = "U.S. CPI and Core PPI print higher than expected, while NFP jobs report and Unemployment remain resilient."
        res = self.matcher.match(text)
        self.assertIn("cpi_release", res["economic_events"])
        self.assertIn("ppi_release", res["economic_events"])
        self.assertIn("nfp_release", res["economic_events"])
        self.assertIn("unemployment_rate", res["economic_events"])

    def test_duplicate_entity_removal(self):
        text = "The Federal Reserve Chair Jerome Powell spoke at the FOMC meeting. The Fed will monitor data."
        res = self.matcher.match(text)
        fed_entities = [e for e in res["detected_entities"] if e.name == "Federal Reserve"]
        self.assertEqual(len(fed_entities), 1, "Duplicate entity references must be deduplicated to 1 canonical entity")

    def test_ambiguity_handling_fed_casual_word(self):
        text = "The chef fed the guests at the restaurant event yesterday."
        res = self.matcher.match(text)
        cb_names = [cb["name"] for cb in res["central_banks"]]
        self.assertNotIn("Federal Reserve", cb_names)

    def test_ambiguity_handling_silver_and_common_words(self):
        text = "She won a silver medal and ate an apple after applying for a travel visa."
        res = self.detector.detect(text)
        self.assertEqual(res.affected_instruments, [])

    def test_unsupported_symbol_rejection(self):
        self.assertFalse(self.registry.is_supported("USD/JPY"))
        self.assertFalse(self.registry.is_supported("XYZ/ABC"))
        self.assertFalse(self.registry.is_supported("FABRICATED"))
        self.assertIsNone(self.registry.normalize_symbol("XYZ/ABC"))

    def test_gold_xau_supported(self):
        text = "Spot Gold and XAU/USD surge toward historic highs amid haven demand."
        res = self.matcher.match(text)
        self.assertIn("XAUUSD", res["explicit_instruments"])
        self.assertIn("XAU", res["currencies"])

    def test_fed_rate_hike_indirect_and_potential_relationships(self):
        headline = "Federal Reserve announces a surprise interest rate increase."
        res = self.detector.detect(headline=headline, article_id="art-fed-001")

        self.assertIn("USD", res.currencies)
        self.assertIn("interest_rate_decision", res.economic_events)

        instruments_by_symbol = {inst.symbol: inst for inst in res.affected_instruments}
        self.assertIn("EURUSD", instruments_by_symbol)
        self.assertEqual(instruments_by_symbol["EURUSD"].relationship, "indirect")
        self.assertFalse(instruments_by_symbol["EURUSD"].mentioned_explicitly)

        self.assertIn("GBPUSD", instruments_by_symbol)
        self.assertEqual(instruments_by_symbol["GBPUSD"].relationship, "indirect")

        self.assertIn("XAUUSD", instruments_by_symbol)
        self.assertEqual(instruments_by_symbol["XAUUSD"].relationship, "potential")
        self.assertIn("XAGUSD", instruments_by_symbol)
        self.assertEqual(instruments_by_symbol["XAGUSD"].relationship, "potential")

    def test_direct_vs_indirect_distinction(self):
        headline = "EUR/USD slides to monthly low as Federal Reserve signals hawkish terminal rate."
        res = self.detector.detect(headline=headline, article_id="art-mixed-002")

        instruments = {inst.symbol: inst for inst in res.affected_instruments}
        self.assertIn("EURUSD", instruments)
        self.assertEqual(instruments["EURUSD"].relationship, "direct")
        self.assertTrue(instruments["EURUSD"].mentioned_explicitly)

        self.assertIn("GBPUSD", instruments)
        self.assertEqual(instruments["GBPUSD"].relationship, "indirect")
        self.assertFalse(instruments["GBPUSD"].mentioned_explicitly)

    def test_ecb_monetary_policy_transmission(self):
        headline = "European Central Bank cuts deposit facility rate by 25 basis points amid slowing Eurozone inflation."
        res = self.detector.detect(headline=headline)

        instruments = {inst.symbol: inst for inst in res.affected_instruments}
        self.assertIn("EURUSD", instruments)
        self.assertEqual(instruments["EURUSD"].relationship, "indirect")
        self.assertNotIn("EURGBP", instruments)

    def test_dynamic_equity_recognition_and_false_positive_prevention(self):
        self.universe.update_dynamic_equities([
            UniverseInstrument(
                symbol="AAPL",
                display_name="Apple Inc.",
                asset_class="EQUITY",
                exchange="NASDAQ",
                company_name="Apple Inc.",
                aliases=["AAPL", "Apple Inc.", "Apple"],
                rank=1,
                market_cap=4.0e12,
            ),
            UniverseInstrument(
                symbol="V",
                display_name="Visa Inc.",
                asset_class="EQUITY",
                exchange="NYSE",
                company_name="Visa Inc.",
                aliases=["V", "Visa Inc.", "Visa"],
                rank=2,
                market_cap=7.5e11,
            ),
        ])

        # Ambiguous non-financial text must NOT trigger AAPL or V
        fp = self.detector.detect("Part V discusses eating an apple while waiting for a travel visa approval.")
        self.assertEqual(fp.affected_instruments, [])

        # Clear equity financial headline MUST trigger both
        hit = self.detector.detect("Apple shares and $V jump after strong quarterly earnings and revenue beat.")
        hit_syms = {i.symbol for i in hit.affected_instruments}
        self.assertEqual(hit_syms, {"AAPL", "V"})

    def test_manual_correction_capability(self):
        headline = "Federal Reserve announces a surprise interest rate increase."
        initial = self.detector.detect(headline=headline)

        corrections = {
            "affected_instruments": {
                "XAU/USD": {
                    "relationship": "direct",
                    "confidence": 0.99,
                    "reason": "Trader noted direct gold desk margin calls.",
                    "mentioned_explicitly": True,
                }
            },
            "remove_instruments": ["GBPUSD"],
        }
        corrected = self.detector.apply_manual_correction(initial, corrections)
        corrected_dict = {inst.symbol: inst for inst in corrected.affected_instruments}

        self.assertIn("XAUUSD", corrected_dict)
        self.assertEqual(corrected_dict["XAUUSD"].relationship, "direct")
        self.assertEqual(corrected_dict["XAUUSD"].confidence, 0.99)
        self.assertNotIn("GBPUSD", corrected_dict)

    def test_gemini_assisted_extractor_filters_hallucinated_symbols(self):
        mock_gemini = MagicMock()
        mock_gemini.check_credentials_status.return_value = {"configured": True}
        mock_client = MagicMock()
        mock_gemini._get_client.return_value = mock_client
        mock_gemini.model_id = "gemini-3.5-flash-lite"

        mock_response = MagicMock()
        mock_response.text = '''{
            "detected_entities": [{"name": "Bank of England", "entity_type": "central_bank", "mention_type": "explicit"}],
            "affected_instruments": [
                {"symbol": "GBP/USD", "relationship": "indirect", "confidence": 0.92, "reason": "UK rates affect Cable.", "mentioned_explicitly": false},
                {"symbol": "BTC/USDT", "relationship": "potential", "confidence": 0.50, "reason": "Crypto speculative move.", "mentioned_explicitly": false},
                {"symbol": "FABRICATED/XYZ", "relationship": "indirect", "confidence": 0.70, "reason": "Fake ticker.", "mentioned_explicitly": false}
            ],
            "currencies": ["GBP", "USD"],
            "economic_events": ["interest_rate_decision"]
        }'''
        mock_client.models.generate_content.return_value = mock_response

        extractor = GeminiEntityExtractor(gemini_service=mock_gemini, registry=self.registry)
        result = extractor.extract_with_gemini(headline="BoE unexpected hike")

        self.assertIsNotNone(result)
        symbols = [inst.symbol for inst in result.affected_instruments]
        self.assertIn("GBPUSD", symbols)
        self.assertNotIn("BTC/USDT", symbols)
        self.assertNotIn("FABRICATED/XYZ", symbols)
