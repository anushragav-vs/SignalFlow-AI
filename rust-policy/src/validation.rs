use crate::errors::PolicyError;
use crate::models::Sentiment;

/// Default production confidence threshold matching `config.min_confidence_threshold`.
pub const DEFAULT_MIN_CONFIDENCE: f64 = 0.80;

/// Default maximum headline byte length guard against oversized malformed payloads.
pub const DEFAULT_MAX_HEADLINE_BYTES: usize = 32 * 1024;

/// Python `str.capitalize()` parity helper: uppercases the first Unicode scalar and
/// lowercases all subsequent characters after trimming outer whitespace.
pub fn capitalize_choice(raw: &str) -> String {
    let trimmed = raw.trim();
    let mut chars = trimmed.chars();
    let Some(first) = chars.next() else {
        return String::new();
    };
    let mut out = String::with_capacity(trimmed.len());
    for c in first.to_uppercase() {
        out.push(c);
    }
    for rest in chars {
        for lc in rest.to_lowercase() {
            out.push(lc);
        }
    }
    out
}

/// Strictly validates a sentiment label without silently coercing unknown labels.
pub fn validate_sentiment(raw: &str) -> Result<Sentiment, PolicyError> {
    Sentiment::parse_strict(raw)
}

/// Validates that a confidence score is present, finite, strictly positive, and <= 1.0.
/// Matches Python `(0.0, 1.0]` validity range while additionally guarding `NaN`/`+/-inf`.
pub fn validate_confidence(confidence: Option<f64>) -> Result<f64, PolicyError> {
    let Some(val) = confidence else {
        return Err(PolicyError::InvalidConfidence(f64::NAN));
    };
    if !val.is_finite() || val <= 0.0 || val > 1.0 {
        return Err(PolicyError::InvalidConfidence(val));
    }
    Ok(val)
}

/// Validates a policy confidence threshold in `[0.0, 1.0]`.
pub fn validate_threshold(min_confidence: f64) -> Result<f64, PolicyError> {
    if !min_confidence.is_finite() || !(0.0..=1.0).contains(&min_confidence) {
        return Err(PolicyError::InvalidThreshold(min_confidence));
    }
    Ok(min_confidence)
}

/// Validates that a headline is non-empty and within configured size bounds.
pub fn validate_headline(headline: &str, max_bytes: usize) -> Result<(), PolicyError> {
    if headline.trim().is_empty() {
        return Err(PolicyError::InvalidHeadline(
            "headline must not be empty or whitespace-only".to_string(),
        ));
    }
    if headline.len() > max_bytes {
        return Err(PolicyError::InvalidHeadline(format!(
            "headline size {} bytes exceeds maximum allowed {} bytes",
            headline.len(),
            max_bytes
        )));
    }
    Ok(())
}

/// Sanitizes non-finite or out-of-range confidence scores to `0.0` for audit logging
/// on routes evaluated prior to strict directional confidence checks (`Noise`/`Neutral`).
pub fn sanitize_audit_confidence(confidence: Option<f64>) -> f64 {
    match confidence {
        Some(v) if v.is_finite() && (0.0..=1.0).contains(&v) => v,
        _ => 0.0,
    }
}
