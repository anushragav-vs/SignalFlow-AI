use serde::{Deserialize, Serialize};
use tracing::warn;

use crate::deduplication::compute_article_fingerprint;
use crate::errors::PolicyError;
use crate::models::{PolicyDecision, PolicyInput, PolicyRoute, Sentiment};
use crate::normalization::normalize_headline;
use crate::validation::{
    capitalize_choice, sanitize_audit_confidence, validate_confidence, validate_headline,
    validate_threshold, DEFAULT_MAX_HEADLINE_BYTES, DEFAULT_MIN_CONFIDENCE,
};

/// Configurable runtime parameters for the Financial News Policy Gatekeeper.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct PolicyConfig {
    pub min_confidence: f64,
    pub max_headline_bytes: usize,
}

impl Default for PolicyConfig {
    fn default() -> Self {
        Self {
            min_confidence: DEFAULT_MIN_CONFIDENCE,
            max_headline_bytes: DEFAULT_MAX_HEADLINE_BYTES,
        }
    }
}

impl PolicyConfig {
    pub fn new(min_confidence: f64) -> Result<Self, PolicyError> {
        let valid = validate_threshold(min_confidence)?;
        Ok(Self {
            min_confidence: valid,
            max_headline_bytes: DEFAULT_MAX_HEADLINE_BYTES,
        })
    }
}

/// Raw JSON payload accepted by `evaluate_policy_from_json`.
#[derive(Debug, Clone, Deserialize)]
pub struct RawPolicyPayload {
    pub headline: Option<String>,
    pub raw_decision: Option<String>,
    pub confidence: Option<f64>,
    pub status: Option<String>,
    pub error_message: Option<String>,
    pub provider_article_id: Option<String>,
    pub canonical_url: Option<String>,
    pub publisher: Option<String>,
    pub published_at: Option<String>,
}

/// Evaluates deterministic financial news policy routing matching verified Python
/// `ClassificationService.classify_headline` precedence, with fail-closed guards for
/// `NaN`/`+/-inf`, invalid threshold config, and empty/oversized headlines.
///
/// Precedence order:
/// 1. Invalid `PolicyConfig.min_confidence` -> `REVIEW_QUEUE` (fail-closed)
/// 2. `status != "success"` -> `REVIEW_QUEUE` (preserving Decider error status)
/// 3. Empty or oversized headline -> `REVIEW_QUEUE` (never auto-approved)
/// 4. `Noise` -> `BLOCK_NOISE` (no review, cloud skipped)
/// 5. `Neutral` -> `BLOCK_NEUTRAL` (no review, cloud skipped)
/// 6. Invalid/missing/non-finite confidence (`None`, `NaN`, `+/-inf`, `<= 0.0`, `> 1.0`) -> `REVIEW_QUEUE`
/// 7. `confidence < min_confidence` -> `REVIEW_QUEUE` (strict `<`, inclusive approval at `>=`)
/// 8. `Bullish` | `Bearish` -> `APPROVE`
/// 9. Any unknown label -> `REVIEW_QUEUE`
pub fn evaluate_policy(input: &PolicyInput, cfg: &PolicyConfig) -> PolicyDecision {
    let canonical_headline = normalize_headline(&input.headline);
    let content_hash = compute_article_fingerprint(
        input.provider_article_id.as_deref(),
        input.canonical_url.as_deref(),
        &input.headline,
        input.publisher.as_deref().unwrap_or(""),
        input.published_at.as_deref(),
    );

    // 1. Validate threshold config (never approve with corrupted threshold).
    if let Err(err) = validate_threshold(cfg.min_confidence) {
        warn!("Invalid policy threshold configuration: {err}");
        return PolicyDecision {
            route: PolicyRoute::ReviewQueue,
            selected_choice: capitalize_choice(&input.raw_decision),
            sentiment: None,
            confidence: 0.0,
            requires_review: true,
            reason: format!(
                "Policy: Invalid threshold configuration ({}). Routed to review queue.",
                cfg.min_confidence
            ),
            canonical_headline,
            content_hash,
            status: input.status.clone(),
            error_message: Some(err.to_string()),
        };
    }

    // 2. Upstream Decider inference status check.
    if input.status != "success" {
        let err_detail = input.error_message.as_deref().unwrap_or("None");
        return PolicyDecision {
            route: PolicyRoute::ReviewQueue,
            selected_choice: "Error".to_string(),
            sentiment: None,
            confidence: 0.0,
            requires_review: true,
            reason: format!("Decider service failure: {err_detail}. Routed to review queue."),
            canonical_headline,
            content_hash,
            status: input.status.clone(),
            error_message: input.error_message.clone(),
        };
    }

    let decision = capitalize_choice(&input.raw_decision);

    // 3. Headline sanity check (empty/oversized headlines are never approved automatically).
    if let Err(err) = validate_headline(&input.headline, cfg.max_headline_bytes) {
        return PolicyDecision {
            route: PolicyRoute::ReviewQueue,
            selected_choice: decision,
            sentiment: None,
            confidence: sanitize_audit_confidence(input.confidence),
            requires_review: true,
            reason: format!("Policy: {err}. Routed to review queue for verification."),
            canonical_headline,
            content_hash,
            status: input.status.clone(),
            error_message: input.error_message.clone(),
        };
    }

    // 4. Noise: dropped locally (0 ms cloud latency), checked before confidence bounds.
    if decision == Sentiment::Noise.as_str() {
        return PolicyDecision {
            route: PolicyRoute::BlockNoise,
            selected_choice: decision,
            sentiment: Some(Sentiment::Noise),
            confidence: sanitize_audit_confidence(input.confidence),
            requires_review: false,
            reason: "Policy: Dropped locally as non-market noise (0 ms cloud latency, $0.00 cost)."
                .to_string(),
            canonical_headline,
            content_hash,
            status: input.status.clone(),
            error_message: input.error_message.clone(),
        };
    }

    // 5. Neutral: stored locally, cloud skipped, checked before confidence bounds.
    if decision == Sentiment::Neutral.as_str() {
        return PolicyDecision {
            route: PolicyRoute::BlockNeutral,
            selected_choice: decision,
            sentiment: Some(Sentiment::Neutral),
            confidence: sanitize_audit_confidence(input.confidence),
            requires_review: false,
            reason: "Policy: Stored locally as consensus neutral news (cloud analysis skipped)."
                .to_string(),
            canonical_headline,
            content_hash,
            status: input.status.clone(),
            error_message: input.error_message.clone(),
        };
    }

    // 6. Strict confidence validation (catches None, NaN, +/-inf, <= 0.0, > 1.0).
    let valid_conf = match validate_confidence(input.confidence) {
        Ok(c) => c,
        Err(_) => {
            return PolicyDecision {
                route: PolicyRoute::ReviewQueue,
                selected_choice: decision,
                sentiment: Sentiment::parse_strict(&input.raw_decision).ok(),
                confidence: 0.0,
                requires_review: true,
                reason: "Policy: Invalid or unavailable confidence score. Routed to review queue for verification.".to_string(),
                canonical_headline,
                content_hash,
                status: input.status.clone(),
                error_message: input.error_message.clone(),
            };
        }
    };

    // 7. Low confidence below threshold (inclusive approval at valid_conf >= min_confidence).
    if valid_conf < cfg.min_confidence {
        return PolicyDecision {
            route: PolicyRoute::ReviewQueue,
            selected_choice: decision,
            sentiment: Sentiment::parse_strict(&input.raw_decision).ok(),
            confidence: valid_conf,
            requires_review: true,
            reason: format!(
                "Policy: Low-confidence signal ({valid_conf:.3} < threshold {:.2}). Held in review queue.",
                cfg.min_confidence
            ),
            canonical_headline,
            content_hash,
            status: input.status.clone(),
            error_message: input.error_message.clone(),
        };
    }

    // 8. High-conviction directional Bullish / Bearish approval.
    if decision == Sentiment::Bullish.as_str() {
        return PolicyDecision {
            route: PolicyRoute::Approve,
            selected_choice: decision,
            sentiment: Some(Sentiment::Bullish),
            confidence: valid_conf,
            requires_review: false,
            reason: format!(
                "Policy: High-conviction Bullish signal ({valid_conf:.3} >= {:.2}). Approved for cloud research.",
                cfg.min_confidence
            ),
            canonical_headline,
            content_hash,
            status: input.status.clone(),
            error_message: input.error_message.clone(),
        };
    }
    if decision == Sentiment::Bearish.as_str() {
        return PolicyDecision {
            route: PolicyRoute::Approve,
            selected_choice: decision,
            sentiment: Some(Sentiment::Bearish),
            confidence: valid_conf,
            requires_review: false,
            reason: format!(
                "Policy: High-conviction Bearish signal ({valid_conf:.3} >= {:.2}). Approved for cloud research.",
                cfg.min_confidence
            ),
            canonical_headline,
            content_hash,
            status: input.status.clone(),
            error_message: input.error_message.clone(),
        };
    }

    // 9. Unknown sentiment fallback -> fail safely to human review queue.
    PolicyDecision {
        route: PolicyRoute::ReviewQueue,
        selected_choice: decision.clone(),
        sentiment: None,
        confidence: valid_conf,
        requires_review: true,
        reason: format!("Policy: Unknown classification '{decision}'. Held in review queue."),
        canonical_headline,
        content_hash,
        status: input.status.clone(),
        error_message: input.error_message.clone(),
    }
}

/// Parses a JSON payload safely without panicking and evaluates policy routing.
/// Returns `PolicyError::SerializationError` on malformed JSON or `PolicyError::InvalidInput`
/// if mandatory fields (`headline`, `raw_decision`) are absent.
pub fn evaluate_policy_from_json(
    payload_json: &str,
    cfg: &PolicyConfig,
) -> Result<PolicyDecision, PolicyError> {
    let parsed: RawPolicyPayload = serde_json::from_str(payload_json)
        .map_err(|e| PolicyError::SerializationError(e.to_string()))?;

    let headline = parsed.headline.ok_or_else(|| {
        PolicyError::InvalidInput("missing required field 'headline'".to_string())
    })?;
    let raw_decision = parsed.raw_decision.ok_or_else(|| {
        PolicyError::InvalidInput("missing required field 'raw_decision'".to_string())
    })?;

    let input = PolicyInput {
        headline,
        raw_decision,
        confidence: parsed.confidence,
        status: parsed.status.unwrap_or_else(|| "success".to_string()),
        error_message: parsed.error_message,
        provider_article_id: parsed.provider_article_id,
        canonical_url: parsed.canonical_url,
        publisher: parsed.publisher,
        published_at: parsed.published_at,
    };
    Ok(evaluate_policy(&input, cfg))
}
