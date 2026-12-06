"""
SignalFlow AI - High-Speed Deterministic Entity & Alias Matcher
Uses single-pass combined regexes for O(N) scanning across fixed non-stock instruments,
central banks, macro indicators, and dynamically registered top-20 US mega-cap equities.
"""

import json
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from src.ticker_detection.models import DetectedEntity
from src.ticker_detection.registry import InstrumentRegistry, instrument_registry

# Single capital letters or common words that must never trigger on bare tokens
_AMBIGUOUS_SHORT_TICKERS: Set[str] = {
    "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
    "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z",
    "AI", "ALL", "AM", "AN", "AND", "ARE", "AS", "AT", "BE", "BIG", "BOX",
    "CAN", "CAR", "CAT", "CEO", "CFO", "COST", "DO", "FAST", "FOR", "FUN",
    "GO", "GOOD", "HAS", "HE", "HER", "HIM", "HIS", "HOT", "IT", "JOB",
    "KEY", "LOW", "MA", "MAN", "ME", "META", "NEW", "NEXT", "NICE", "NOW",
    "ON", "ONE", "OR", "OUT", "PAY", "PLAY", "REAL", "RUN", "SEE", "SO",
    "TECH", "TRUE", "TWO", "UP", "US", "WAY", "WE", "WELL", "WORK", "YOU",
}

_AMBIGUOUS_COMPANY_WORDS: Set[str] = {
    "apple", "amazon", "alphabet", "visa", "meta", "cost", "target", "oracle",
    "united", "progressive", "ford", "general", "block", "square", "best",
    "home", "southern", "next", "box", "snap", "uber", "lyft", "match",
    "zoom", "slack", "delta", "united", "american", "discovery", "crown",
}

_EQUITY_CONTEXT_RE = re.compile(
    r"\b(?:stock|stocks|share|shares|shareholder|earnings|revenue|profit|margin|"
    r"guidance|dividend|buyback|ipo|sec|nasdaq|nyse|s&p|dow|market cap|"
    r"valuation|quarter|q[1-4]|ceo|cfo|rally|rallies|surge|surges|plunge|"
    r"plunges|slump|slumps|soar|tumble|equity|equities|investor|investors|"
    r"analyst|analysts|wall street|upgrade|downgrade|beat|miss|forecast)\b",
    re.IGNORECASE,
)

_CASHTAG_EXCHANGE_RE = re.compile(
    r"(?:\$(?P<cash>[A-Z]{1,5}(?:[.-][A-Z])?)|"
    r"\((?:(?:NYSE|NASDAQ|AMEX)\s*:\s*)?(?P<paren>[A-Z]{1,5}(?:[.-][A-Z])?)\))(?![A-Za-z0-9_])"
)


class DeterministicEntityMatcher:
    """
    Single-pass deterministic matcher binding static financial ontology from entity_dictionary.json
    together with the active dynamic equity universe from InstrumentRegistry.
    """

    def __init__(
        self,
        dictionary_path: Optional[str] = None,
        registry: Optional[InstrumentRegistry] = None,
    ):
        self.registry = registry or instrument_registry
        if dictionary_path is None:
            dictionary_path = os.path.join(os.path.dirname(__file__), "entity_dictionary.json")
        self.dictionary_path = dictionary_path
        self.dictionary_data = self._load_dictionary(dictionary_path)

        # Lookup maps keyed by exact match string (CS) or lowercase match string (CI)
        self._cs_lookup: Dict[str, List[Dict[str, Any]]] = {}
        self._ci_lookup: Dict[str, List[Dict[str, Any]]] = {}
        self._cs_regex: Optional[re.Pattern] = None
        self._ci_regex: Optional[re.Pattern] = None
        self._active_equities_sig: Tuple[str, ...] = ()

        # Subscribe to centralized universe updates so dynamic Top-20 stock shifts auto-recompile patterns
        self.registry.universe.subscribe(self.refresh_patterns)
        self._compile_patterns()

    def _load_dictionary(self, path: str) -> Dict[str, Any]:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def refresh_patterns(self) -> None:
        """Recompiles lookup tables & combined regexes when dynamic equities update."""
        self._compile_patterns()

    def _register_alias(
        self,
        bucket: Dict[str, List[Dict[str, Any]]],
        key: str,
        meta: Dict[str, Any],
    ) -> None:
        bucket.setdefault(key, []).append(meta)

    def _compile_patterns(self) -> None:
        self._cs_lookup = {}
        self._ci_lookup = {}

        # 1. Fixed Forex & Metal Pairs (explicit instruments)
        forex_aliases = self.dictionary_data.get("forex_pair_aliases", {})
        for canonical_sym, aliases in forex_aliases.items():
            if not self.registry.is_supported(canonical_sym):
                continue
            inst = self.registry.get_instrument(canonical_sym)
            ent_type = "commodity" if (inst and inst.category == "commodity") else "forex_pair"
            meta = {
                "entity_type": ent_type,
                "canonical_name": canonical_sym,
                "symbol": canonical_sym,
                "base_currency": inst.base_currency if inst else None,
                "quote_currency": inst.quote_currency if inst else "USD",
                "confidence": 1.0,
                "kind": "explicit_instrument",
                "requires_equity_context": False,
            }
            for alias in aliases:
                self._register_alias(self._ci_lookup, alias.lower(), meta)

        # 2. Central Banks
        for cb in self.dictionary_data.get("central_banks", []):
            cb_name = cb["name"]
            primary_curr = cb["primary_currency"]
            req_ctx = set(cb.get("requires_context", []))
            meta = {
                "entity_type": "central_bank",
                "canonical_name": cb_name,
                "primary_currency": primary_curr,
                "region": cb.get("region", ""),
                "confidence": 1.0,
                "kind": "central_bank",
                "requires_equity_context": False,
            }
            for alias in cb.get("aliases", []):
                if alias in req_ctx:
                    self._register_alias(self._cs_lookup, alias, meta)
                    self._register_alias(self._cs_lookup, f"The {alias}", meta)
                else:
                    self._register_alias(self._ci_lookup, alias.lower(), meta)

        # 3. Currencies & Metals
        for curr in self.dictionary_data.get("currencies", []):
            code = curr["code"]
            cname = f"{code} ({curr['name']})"
            req_ctx = set(curr.get("requires_context", []))
            meta = {
                "entity_type": "currency",
                "canonical_name": cname,
                "code": code,
                "confidence": 0.98,
                "kind": "currency",
                "requires_equity_context": False,
            }
            # Strict uppercase ISO code (or explicit currency abbreviation)
            self._register_alias(self._cs_lookup, code, meta)
            for alias in curr.get("aliases", []):
                if alias in req_ctx:
                    self._register_alias(self._cs_lookup, alias, meta)
                else:
                    self._register_alias(self._ci_lookup, alias.lower(), meta)

        # 4. Economic Indicators
        for econ in self.dictionary_data.get("economic_entities", []):
            ename = econ["name"]
            ev_type = econ["event_type"]
            req_ctx = set(econ.get("requires_context", []))
            meta = {
                "entity_type": "economic_indicator",
                "canonical_name": ename,
                "event_type": ev_type,
                "category": econ.get("category", "macro"),
                "confidence": 0.95,
                "kind": "economic",
                "requires_equity_context": False,
            }
            for alias in econ.get("aliases", []):
                if alias.isupper() or alias in req_ctx:
                    self._register_alias(self._cs_lookup, alias, meta)
                else:
                    self._register_alias(self._ci_lookup, alias.lower(), meta)

        # 5. Dynamic Top-20 US Mega-Cap Equities from Centralized Registry
        eq_list = self.registry.universe.get_equity_instruments()
        self._active_equities_sig = tuple(eq.symbol for eq in eq_list)
        for eq in eq_list:
            sym = eq.symbol
            cname = eq.company_name or eq.display_name
            base_meta = {
                "entity_type": "equity",
                "canonical_name": f"{sym} ({cname})" if cname and cname != sym else sym,
                "symbol": sym,
                "company_name": cname,
                "confidence": 1.0,
                "kind": "explicit_instrument",
            }
            # Bare uppercase ticker: guard single-letter & ambiguous English word tickers
            bare_needs_ctx = sym in _AMBIGUOUS_SHORT_TICKERS
            # For 1-letter tickers like V, C, F, T, A: require explicit $V or (V) — never bare letter
            if len(sym.replace("-", "")) > 1:
                self._register_alias(
                    self._cs_lookup,
                    sym,
                    {**base_meta, "requires_equity_context": bare_needs_ctx},
                )
                if "-" in sym:
                    self._register_alias(
                        self._cs_lookup,
                        sym.replace("-", "."),
                        {**base_meta, "requires_equity_context": False},
                    )

            for alias in eq.aliases:
                clean_a = alias.strip()
                if not clean_a or clean_a.upper() == sym:
                    continue
                words = clean_a.split()
                if len(words) >= 2:
                    # Multi-word company legal name -> safe case-insensitive match
                    self._register_alias(
                        self._ci_lookup,
                        clean_a.lower(),
                        {**base_meta, "requires_equity_context": False},
                    )
                else:
                    # Single-word company name -> strict capitalized match; ambiguous words require financial context
                    needs_ctx = clean_a.lower() in _AMBIGUOUS_COMPANY_WORDS
                    title_form = clean_a[0].upper() + clean_a[1:]
                    self._register_alias(
                        self._cs_lookup,
                        title_form,
                        {**base_meta, "requires_equity_context": needs_ctx},
                    )
                    if clean_a.isupper() and len(clean_a) >= 3:
                        self._register_alias(
                            self._cs_lookup,
                            clean_a,
                            {**base_meta, "requires_equity_context": needs_ctx},
                        )

        self._cs_regex = self._build_combined_regex(self._cs_lookup.keys(), ignore_case=False)
        self._ci_regex = self._build_combined_regex(self._ci_lookup.keys(), ignore_case=True)

    @staticmethod
    def _build_combined_regex(terms: Any, ignore_case: bool) -> Optional[re.Pattern]:
        unique_terms = sorted(set(terms), key=lambda s: (-len(s), s))
        if not unique_terms:
            return None
        escaped = "|".join(re.escape(t) for t in unique_terms)
        flags = re.IGNORECASE if ignore_case else 0
        return re.compile(rf"(?<!\w)(?:{escaped})(?!\w)", flags)

    def match(self, text: str) -> Dict[str, Any]:
        """
        Executes deterministic single-pass scanning for explicit instruments, currencies,
        central banks, economic indicators, and dynamic US equities.
        """
        if not text or not text.strip():
            return {
                "detected_entities": [],
                "explicit_instruments": [],
                "currencies": [],
                "central_banks": [],
                "economic_events": [],
            }

        # Sync check in case registry changed on another registry wrapper
        curr_eq_sig = tuple(eq.symbol for eq in self.registry.universe.get_equity_instruments())
        if curr_eq_sig != self._active_equities_sig:
            self._compile_patterns()

        detected_entities: List[DetectedEntity] = []
        seen_entity_keys: Set[Tuple[str, str]] = set()
        explicit_instruments: Set[str] = set()
        currencies: Set[str] = set()
        central_banks: List[Dict[str, Any]] = []
        economic_events: Set[str] = set()

        has_equity_ctx: Optional[bool] = None

        def check_equity_context() -> bool:
            nonlocal has_equity_ctx
            if has_equity_ctx is None:
                has_equity_ctx = bool(_EQUITY_CONTEXT_RE.search(text))
            return has_equity_ctx

        def record_meta(raw_match: str, meta: Dict[str, Any], mention_type: str = "explicit") -> None:
            if meta.get("requires_equity_context") and not check_equity_context():
                return

            etype = meta["entity_type"]
            cname = meta["canonical_name"]
            kind = meta["kind"]

            if kind == "explicit_instrument":
                sym = meta["symbol"]
                explicit_instruments.add(sym)
                if meta.get("base_currency"):
                    currencies.add(meta["base_currency"])
                if meta.get("quote_currency") and etype in ("forex_pair", "commodity"):
                    currencies.add(meta["quote_currency"])
            elif kind == "central_bank":
                pcurr = meta["primary_currency"]
                currencies.add(pcurr)
                if not any(c["name"] == cname for c in central_banks):
                    central_banks.append(
                        {
                            "name": cname,
                            "primary_currency": pcurr,
                            "region": meta.get("region", ""),
                        }
                    )
            elif kind == "currency":
                currencies.add(meta["code"])
            elif kind == "economic":
                economic_events.add(meta["event_type"])

            key = (etype, cname)
            if key not in seen_entity_keys:
                seen_entity_keys.add(key)
                detected_entities.append(
                    DetectedEntity(
                        name=cname,
                        entity_type=etype,
                        mention_type=mention_type,
                        raw_match=raw_match,
                        confidence=meta["confidence"],
                    )
                )

        # Scan 1: Explicit cashtags ($AAPL, $V) and parenthesized/exchange tickers ((NYSE: V), (AAPL))
        for m in _CASHTAG_EXCHANGE_RE.finditer(text):
            raw_tok = m.group("cash") or m.group("paren")
            norm_sym = self.registry.normalize_symbol(raw_tok)
            if norm_sym:
                inst = self.registry.get_instrument(norm_sym)
                if inst and inst.asset_class == "EQUITY":
                    cname = inst.company_name or inst.display_name
                    record_meta(
                        m.group(0),
                        {
                            "entity_type": "equity",
                            "canonical_name": f"{norm_sym} ({cname})" if cname and cname != norm_sym else norm_sym,
                            "symbol": norm_sym,
                            "company_name": cname,
                            "confidence": 1.0,
                            "kind": "explicit_instrument",
                            "requires_equity_context": False,
                        },
                    )

        # Scan 2: Single combined Case-Insensitive scan
        if self._ci_regex is not None:
            for m in self._ci_regex.finditer(text):
                raw_str = m.group(0)
                for meta in self._ci_lookup.get(raw_str.lower(), ()):
                    record_meta(raw_str, meta)

        # Scan 3: Single combined Case-Sensitive scan (ISO codes, acronyms, dynamic stock tickers/brands)
        if self._cs_regex is not None:
            for m in self._cs_regex.finditer(text):
                raw_str = m.group(0)
                for meta in self._cs_lookup.get(raw_str, ()):
                    record_meta(raw_str, meta)

        return {
            "detected_entities": detected_entities,
            "explicit_instruments": sorted(list(explicit_instruments)),
            "currencies": sorted(list(currencies)),
            "central_banks": central_banks,
            "economic_events": sorted(list(economic_events)),
        }
