"""
SignalFlow AI - Context-Aware Economic Transmission Relationship Engine
Maps detected macro entities and fixed non-stock/equity detections strictly onto
active instruments in the centralized 24-instrument universe (XAUUSD, XAGUSD, EURUSD,
GBPUSD + Top-20 US Equities).
"""

from typing import Dict, List, Any, Set

from src.ticker_detection.models import AffectedInstrument
from src.ticker_detection.registry import InstrumentRegistry, instrument_registry

# Direct / Indirect monetary policy transmission paths constrained strictly to the 4 fixed instruments
PRIMARY_CURRENCY_PAIRS: Dict[str, List[str]] = {
    "USD": ["EURUSD", "GBPUSD"],
    "EUR": ["EURUSD"],
    "GBP": ["GBPUSD"],
    "XAU": ["XAUUSD"],
    "XAG": ["XAGUSD"],
}

SECONDARY_CURRENCY_PAIRS: Dict[str, List[str]] = {
    "USD": ["XAUUSD", "XAGUSD"],
    "XAU": ["XAGUSD"],
    "XAG": ["XAUUSD"],
}

MONETARY_POLICY_EVENTS: Set[str] = {
    "interest_rate_decision",
    "cpi_release",
    "ppi_release",
    "nfp_release",
    "gdp_release",
    "inflation_overview",
}


class EconomicRelationshipEngine:
    """
    Applies structured relationship scoring (direct, indirect, potential) strictly
    within the active MarketUniverseRegistry.
    """

    def __init__(self, registry: InstrumentRegistry = None):
        self.registry = registry or instrument_registry

    def evaluate_relationships(
        self,
        text: str,
        match_result: Dict[str, Any],
    ) -> List[AffectedInstrument]:
        explicit_instruments: List[str] = match_result.get("explicit_instruments", [])
        currencies: List[str] = match_result.get("currencies", [])
        central_banks: List[Dict[str, Any]] = match_result.get("central_banks", [])
        economic_events: List[str] = match_result.get("economic_events", [])

        has_monetary_policy_event = any(ev in MONETARY_POLICY_EVENTS for ev in economic_events)

        affected_list: List[AffectedInstrument] = []
        assigned_symbols: Set[str] = set()

        # 1. Explicit Instruments -> DIRECT (0.98)
        for sym in explicit_instruments:
            norm_sym = self.registry.normalize_symbol(sym)
            if not norm_sym or norm_sym in assigned_symbols:
                continue
            inst_def = self.registry.get_instrument(norm_sym)
            if not inst_def:
                continue

            if inst_def.asset_class == "EQUITY":
                reason = f"Explicitly referenced equity '{inst_def.name}' ({norm_sym}) in headline/body."
            elif inst_def.asset_class == "METAL":
                reason = f"Explicitly referenced precious metal '{norm_sym}' in headline/body."
            else:
                reason = f"Explicitly referenced forex pair '{norm_sym}' in headline/body."

            affected_list.append(
                AffectedInstrument(
                    symbol=norm_sym,
                    relationship="direct",
                    confidence=0.98,
                    reason=reason,
                    mentioned_explicitly=True,
                )
            )
            assigned_symbols.add(norm_sym)

        # 2. Central Bank Monetary Policy Transmission -> INDIRECT / POTENTIAL
        for cb in central_banks:
            cb_name = cb["name"]
            cb_currency = cb["primary_currency"]

            for pair in PRIMARY_CURRENCY_PAIRS.get(cb_currency, []):
                if pair in assigned_symbols or not self.registry.is_supported(pair):
                    continue

                if has_monetary_policy_event:
                    conf = 0.89
                    reason = (
                        f"{cb_name} monetary policy & macro rate expectations directly impact "
                        f"{cb_currency} liquidity and bond yield differentials against {pair}."
                    )
                else:
                    conf = 0.82
                    reason = (
                        f"Indirect institutional transmission from {cb_name} announcements to "
                        f"primary {cb_currency} instrument {pair}."
                    )

                affected_list.append(
                    AffectedInstrument(
                        symbol=pair,
                        relationship="indirect",
                        confidence=conf,
                        reason=reason,
                        mentioned_explicitly=False,
                    )
                )
                assigned_symbols.add(pair)

            # USD central bank policy -> Potential impact on Gold & Silver real yields
            if cb_currency == "USD":
                for metal_sym, metal_name in (("XAUUSD", "Gold"), ("XAGUSD", "Silver")):
                    if metal_sym not in assigned_symbols and self.registry.is_supported(metal_sym):
                        affected_list.append(
                            AffectedInstrument(
                                symbol=metal_sym,
                                relationship="potential",
                                confidence=0.74,
                                reason=(
                                    f"Potential impact: {cb_name} policy & USD real yields drive non-yielding "
                                    f"precious metal valuation for {metal_name}."
                                ),
                                mentioned_explicitly=False,
                            )
                        )
                        assigned_symbols.add(metal_sym)

        # 3. Currency / Precious Metal Macro Mentions without Explicit Central Bank
        for curr in currencies:
            if not central_banks and (has_monetary_policy_event or curr in ("XAU", "XAG")):
                for pair in PRIMARY_CURRENCY_PAIRS.get(curr, []):
                    if pair in assigned_symbols or not self.registry.is_supported(pair):
                        continue
                    rel = "indirect"
                    conf = 0.85 if curr in ("XAU", "XAG") else 0.84
                    affected_list.append(
                        AffectedInstrument(
                            symbol=pair,
                            relationship=rel,
                            confidence=conf,
                            reason=f"Macro/commodity driver associated with {curr} transmits to {pair}.",
                            mentioned_explicitly=False,
                        )
                    )
                    assigned_symbols.add(pair)

        # 4. Secondary / Cross-Metal Correlations -> POTENTIAL (0.68)
        for curr in currencies:
            for pair in SECONDARY_CURRENCY_PAIRS.get(curr, []):
                if pair in assigned_symbols or not self.registry.is_supported(pair):
                    continue
                is_cb_driven = any(cb["primary_currency"] == curr for cb in central_banks)
                if is_cb_driven or curr in ("XAU", "XAG"):
                    affected_list.append(
                        AffectedInstrument(
                            symbol=pair,
                            relationship="potential",
                            confidence=0.68,
                            reason=f"Potential secondary cross-asset correlation triggered by {curr} dynamics.",
                            mentioned_explicitly=False,
                        )
                    )
                    assigned_symbols.add(pair)

        relationship_order = {"direct": 0, "indirect": 1, "potential": 2}
        affected_list.sort(key=lambda x: (relationship_order.get(x.relationship, 99), -x.confidence, x.symbol))
        return affected_list
