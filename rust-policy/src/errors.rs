use thiserror::Error;

/// Structured errors returned by the SignalFlow Rust policy and deduplication engine.
#[derive(Debug, Error, Clone, PartialEq)]
pub enum PolicyError {
    #[error("Invalid headline input: {0}")]
    InvalidHeadline(String),

    #[error("Invalid confidence value ({0}): must be finite and within (0.0, 1.0]")]
    InvalidConfidence(f64),

    #[error("Unknown sentiment classification: '{0}'")]
    UnknownSentiment(String),

    #[error("Invalid threshold configuration ({0}): must be finite and within [0.0, 1.0]")]
    InvalidThreshold(f64),

    #[error("Batch size {actual} exceeds maximum allowed limit {limit}")]
    BatchLimitExceeded { actual: usize, limit: usize },

    #[error("Input validation error: {0}")]
    InvalidInput(String),

    #[error("Serialization error: {0}")]
    SerializationError(String),
}
