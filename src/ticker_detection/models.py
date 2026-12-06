"""
SignalFlow AI - Smart Ticker Detection Data Models
Pydantic models ensuring strict schema validation and zero hallucinated symbols.
"""

from datetime import datetime, timezone
from typing import List, Optional, Literal, Dict, Any
from pydantic import BaseModel, Field

RelationshipType = Literal["direct", "indirect", "potential"]
MentionType = Literal["explicit", "implicit", "contextual"]
EntityType = Literal["forex_pair", "currency", "central_bank", "economic_indicator", "commodity", "equity"]


class DetectedEntity(BaseModel):
    """Represents a financial entity detected in news text."""

    name: str = Field(..., description="Canonical name e.g. Federal Reserve, USD, XAUUSD, AAPL")
    entity_type: EntityType = Field(..., description="Category of entity")
    mention_type: MentionType = Field(default="explicit", description="How it appeared in text")
    raw_match: Optional[str] = Field(default=None, description="Exact substring matched in text")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class AffectedInstrument(BaseModel):
    """Represents a supported market instrument impacted by the news event."""

    symbol: str = Field(..., description="Canonical supported symbol e.g. XAUUSD, XAGUSD, EURUSD, GBPUSD, AAPL")
    relationship: RelationshipType = Field(..., description="direct, indirect, or potential")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Relevance confidence score")
    reason: str = Field(..., description="Human-readable explanation of economic/company impact")
    mentioned_explicitly: bool = Field(default=False, description="True if instrument was explicitly named")


class TickerDetectionResult(BaseModel):
    """Complete structured output from the Smart Ticker Detector."""

    article_id: str = Field(default="", description="Signal/article identifier")
    detected_entities: List[DetectedEntity] = Field(default_factory=list)
    affected_instruments: List[AffectedInstrument] = Field(default_factory=list)
    currencies: List[str] = Field(default_factory=list)
    economic_events: List[str] = Field(default_factory=list)
    detection_timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()
