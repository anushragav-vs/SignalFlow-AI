use std::collections::HashMap;

use rayon::prelude::*;
use rayon::ThreadPoolBuilder;
use serde::{Deserialize, Serialize};

use crate::errors::PolicyError;
use crate::models::{PolicyDecision, PolicyInput, PolicyRoute};
use crate::policy::{evaluate_policy, evaluate_policy_from_json, PolicyConfig, RawPolicyPayload};

/// Hard ceiling on worker threads spawned by a single batch pool invocation.
pub const MAX_BATCH_WORKERS: usize = 16;

/// Default batch size upper bound (matches Python `RUST_POLICY_MAX_BATCH_SIZE`).
pub const DEFAULT_MAX_BATCH_SIZE: usize = 500;

/// Per-item wrapper supporting partial failure reporting inside a batch.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct BatchItemOutcome {
    pub index: usize,
    pub ok: bool,
    pub decision: Option<PolicyDecision>,
    pub is_duplicate_in_batch: bool,
    pub first_seen_index: Option<usize>,
    pub error: Option<String>,
}

/// Summary and ordered item results produced by `evaluate_batch`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct BatchPolicySummary {
    pub total_items: usize,
    pub processed_count: usize,
    pub error_count: usize,
    pub approved_count: usize,
    pub review_queue_count: usize,
    pub blocked_noise_count: usize,
    pub blocked_neutral_count: usize,
    pub duplicate_in_batch_count: usize,
    pub results: Vec<BatchItemOutcome>,
}

/// Configuration for bounded parallel batch execution.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct BatchConfig {
    pub policy: PolicyConfig,
    pub max_batch_size: usize,
    pub max_concurrency: usize,
}

impl Default for BatchConfig {
    fn default() -> Self {
        Self {
            policy: PolicyConfig::default(),
            max_batch_size: DEFAULT_MAX_BATCH_SIZE,
            max_concurrency: 4,
        }
    }
}

/// Item accepted in `evaluate_batch_inputs` (either typed `PolicyInput` or pre-marked error).
#[derive(Debug, Clone)]
pub enum BatchInputItem {
    Valid(PolicyInput),
    Invalid(String),
}

fn build_bounded_pool(max_concurrency: usize) -> Result<rayon::ThreadPool, PolicyError> {
    let threads = max_concurrency.clamp(1, MAX_BATCH_WORKERS);
    ThreadPoolBuilder::new()
        .num_threads(threads)
        .build()
        .map_err(|e| PolicyError::InvalidInput(format!("failed to create thread pool: {e}")))
}

fn finalize_batch_outcomes(mut outcomes: Vec<BatchItemOutcome>) -> BatchPolicySummary {
    let mut seen_hashes: HashMap<String, usize> = HashMap::with_capacity(outcomes.len());
    let mut processed_count = 0usize;
    let mut error_count = 0usize;
    let mut approved_count = 0usize;
    let mut review_queue_count = 0usize;
    let mut blocked_noise_count = 0usize;
    let mut blocked_neutral_count = 0usize;
    let mut duplicate_in_batch_count = 0usize;

    // Deterministic sequential pass over ordered outcomes guarantees first-seen index
    // attribution never varies under parallel scheduling.
    for item in &mut outcomes {
        if let Some(dec) = &item.decision {
            processed_count += 1;
            match dec.route {
                PolicyRoute::Approve => approved_count += 1,
                PolicyRoute::ReviewQueue => review_queue_count += 1,
                PolicyRoute::BlockNoise => blocked_noise_count += 1,
                PolicyRoute::BlockNeutral => blocked_neutral_count += 1,
            }

            if !dec.content_hash.is_empty() {
                if let Some(&first_idx) = seen_hashes.get(&dec.content_hash) {
                    item.is_duplicate_in_batch = true;
                    item.first_seen_index = Some(first_idx);
                    duplicate_in_batch_count += 1;
                } else {
                    seen_hashes.insert(dec.content_hash.clone(), item.index);
                }
            }
        } else {
            error_count += 1;
        }
    }

    BatchPolicySummary {
        total_items: outcomes.len(),
        processed_count,
        error_count,
        approved_count,
        review_queue_count,
        blocked_noise_count,
        blocked_neutral_count,
        duplicate_in_batch_count,
        results: outcomes,
    }
}

/// Evaluates a batch of strongly-typed `PolicyInput` records with bounded concurrency,
/// deterministic input-order preservation, partial failure isolation, and in-batch
/// SHA-256 duplicate tagging.
pub fn evaluate_batch_inputs(
    items: &[BatchInputItem],
    cfg: &BatchConfig,
) -> Result<BatchPolicySummary, PolicyError> {
    if cfg.max_batch_size == 0 || items.len() > cfg.max_batch_size {
        return Err(PolicyError::BatchLimitExceeded {
            actual: items.len(),
            limit: cfg.max_batch_size,
        });
    }

    if items.is_empty() {
        return Ok(finalize_batch_outcomes(Vec::new()));
    }

    // For tiny batches, avoid thread-pool setup overhead; use bounded pool for larger sets.
    let outcomes: Vec<BatchItemOutcome> = if items.len() < 16 || cfg.max_concurrency <= 1 {
        items
            .iter()
            .enumerate()
            .map(|(idx, item)| match item {
                BatchInputItem::Valid(inp) => BatchItemOutcome {
                    index: idx,
                    ok: true,
                    decision: Some(evaluate_policy(inp, &cfg.policy)),
                    is_duplicate_in_batch: false,
                    first_seen_index: None,
                    error: None,
                },
                BatchInputItem::Invalid(err_msg) => BatchItemOutcome {
                    index: idx,
                    ok: false,
                    decision: None,
                    is_duplicate_in_batch: false,
                    first_seen_index: None,
                    error: Some(err_msg.clone()),
                },
            })
            .collect()
    } else {
        let pool = build_bounded_pool(cfg.max_concurrency)?;
        pool.install(|| {
            items
                .par_iter()
                .enumerate()
                .map(|(idx, item)| match item {
                    BatchInputItem::Valid(inp) => BatchItemOutcome {
                        index: idx,
                        ok: true,
                        decision: Some(evaluate_policy(inp, &cfg.policy)),
                        is_duplicate_in_batch: false,
                        first_seen_index: None,
                        error: None,
                    },
                    BatchInputItem::Invalid(err_msg) => BatchItemOutcome {
                        index: idx,
                        ok: false,
                        decision: None,
                        is_duplicate_in_batch: false,
                        first_seen_index: None,
                        error: Some(err_msg.clone()),
                    },
                })
                .collect()
        })
    };

    Ok(finalize_batch_outcomes(outcomes))
}

/// Convenience wrapper for evaluating uniform `PolicyInput` slices.
pub fn evaluate_batch(
    inputs: &[PolicyInput],
    cfg: &BatchConfig,
) -> Result<BatchPolicySummary, PolicyError> {
    if cfg.max_batch_size == 0 || inputs.len() > cfg.max_batch_size {
        return Err(PolicyError::BatchLimitExceeded {
            actual: inputs.len(),
            limit: cfg.max_batch_size,
        });
    }
    let wrapped: Vec<BatchInputItem> = inputs.iter().cloned().map(BatchInputItem::Valid).collect();
    evaluate_batch_inputs(&wrapped, cfg)
}

/// Evaluates a JSON array of records while isolating per-item schema or type failures
/// rather than failing the entire batch.
pub fn evaluate_batch_from_json(
    payload_json: &str,
    cfg: &BatchConfig,
) -> Result<BatchPolicySummary, PolicyError> {
    let raw_items: Vec<serde_json::Value> = serde_json::from_str(payload_json)
        .map_err(|e| PolicyError::SerializationError(e.to_string()))?;

    if cfg.max_batch_size == 0 || raw_items.len() > cfg.max_batch_size {
        return Err(PolicyError::BatchLimitExceeded {
            actual: raw_items.len(),
            limit: cfg.max_batch_size,
        });
    }

    if raw_items.is_empty() {
        return Ok(finalize_batch_outcomes(Vec::new()));
    }

    let evaluate_value = |idx: usize, val: &serde_json::Value| -> BatchItemOutcome {
        let item_json = val.to_string();
        match serde_json::from_str::<RawPolicyPayload>(&item_json) {
            Ok(_) => match evaluate_policy_from_json(&item_json, &cfg.policy) {
                Ok(dec) => BatchItemOutcome {
                    index: idx,
                    ok: true,
                    decision: Some(dec),
                    is_duplicate_in_batch: false,
                    first_seen_index: None,
                    error: None,
                },
                Err(err) => BatchItemOutcome {
                    index: idx,
                    ok: false,
                    decision: None,
                    is_duplicate_in_batch: false,
                    first_seen_index: None,
                    error: Some(err.to_string()),
                },
            },
            Err(err) => BatchItemOutcome {
                index: idx,
                ok: false,
                decision: None,
                is_duplicate_in_batch: false,
                first_seen_index: None,
                error: Some(PolicyError::SerializationError(err.to_string()).to_string()),
            },
        }
    };

    let outcomes: Vec<BatchItemOutcome> = if raw_items.len() < 16 || cfg.max_concurrency <= 1 {
        raw_items
            .iter()
            .enumerate()
            .map(|(idx, val)| evaluate_value(idx, val))
            .collect()
    } else {
        let pool = build_bounded_pool(cfg.max_concurrency)?;
        pool.install(|| {
            raw_items
                .par_iter()
                .enumerate()
                .map(|(idx, val)| evaluate_value(idx, val))
                .collect()
        })
    };

    Ok(finalize_batch_outcomes(outcomes))
}
