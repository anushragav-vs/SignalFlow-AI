use serde::{Deserialize, Serialize};
use std::fmt;

use crate::errors::PolicyError;

/// Canonical sentiment categories recognized by Strands Decider 2B and SignalFlow AI.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Sentiment {
    Bullish,
    Bearish,
    Neutral,
    Noise,
}

impl Sentiment {
    /// Parses a sentiment label case-insensitively after trimming surrounding whitespace.
    /// Does not coerce unknown values into valid sentiments.
    pub fn parse_strict(raw: &str) -> Result<Self, PolicyError> {
        let trimmed = raw.trim();
        if trimmed.eq_ignore_ascii_case("bullish") {
            Ok(Self::Bullish)
        } else if trimmed.eq_ignore_ascii_case("bearish") {
            Ok(Self::Bearish)
        } else if trimmed.eq_ignore_ascii_case("neutral") {
            Ok(Self::Neutral)
        } else if trimmed.eq_ignore_ascii_case("noise") {
            Ok(Self::Noise)
        } else {
            Err(PolicyError::UnknownSentiment(trimmed.to_string()))
        }
    }

    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Bullish => "Bullish",
            Self::Bearish => "Bearish",
            Self::Neutral => "Neutral",
            Self::Noise => "Noise",
        }
    }
}

impl fmt::Display for Sentiment {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Deterministic policy actions matching Python `src.classification_service.PolicyAction`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum PolicyRoute {
    #[serde(rename = "APPROVE")]
    Approve,
    #[serde(rename = "BLOCK_NOISE")]
    BlockNoise,
    #[serde(rename = "BLOCK_NEUTRAL")]
    BlockNeutral,
    #[serde(rename = "REVIEW_QUEUE")]
    ReviewQueue,
}

impl PolicyRoute {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Approve => "APPROVE",
            Self::BlockNoise => "BLOCK_NOISE",
            Self::BlockNeutral => "BLOCK_NEUTRAL",
            Self::ReviewQueue => "REVIEW_QUEUE",
        }
    }

    pub fn requires_review(&self) -> bool {
        matches!(self, Self::ReviewQueue)
    }
}

impl fmt::Display for PolicyRoute {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Strongly-typed input submitted to the Rust Financial News Policy Gatekeeper.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct PolicyInput {
    pub headline: String,
    pub raw_decision: String,
    pub confidence: Option<f64>,
    pub status: String,
    pub error_message: Option<String>,
    pub provider_article_id: Option<String>,
    pub canonical_url: Option<String>,
    pub publisher: Option<String>,
    pub published_at: Option<String>,
}

/// Deterministic policy decision emitted by the Rust gatekeeper.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct PolicyDecision {
    pub route: PolicyRoute,
    pub selected_choice: String,
    pub sentiment: Option<Sentiment>,
    pub confidence: f64,
    pub requires_review: bool,
    pub reason: String,
    pub canonical_headline: String,
    pub content_hash: String,
    pub status: String,
    pub error_message: Option<String>,
}

/// Canonical normalized identity fields returned by Phase 1 deduplication helpers.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ArticleIdentity {
    pub canonical_headline: String,
    pub canonical_url: String,
    pub published_date: String,
    pub content_hash: String,
}
