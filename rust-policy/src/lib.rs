pub mod deduplication;
pub mod errors;
pub mod models;
pub mod normalization;
pub mod pipeline;
pub mod policy;
pub mod validation;

pub use deduplication::{build_article_identity, compute_article_fingerprint, sha256_hex};
pub use errors::PolicyError;
pub use models::{ArticleIdentity, PolicyDecision, PolicyInput, PolicyRoute, Sentiment};
pub use normalization::{canonicalize_url, extract_published_date, normalize_headline};
pub use pipeline::{
    evaluate_batch, evaluate_batch_from_json, evaluate_batch_inputs, BatchConfig, BatchInputItem,
    BatchItemOutcome, BatchPolicySummary, DEFAULT_MAX_BATCH_SIZE, MAX_BATCH_WORKERS,
};
pub use policy::{evaluate_policy, evaluate_policy_from_json, PolicyConfig, RawPolicyPayload};
pub use validation::{
    capitalize_choice, validate_confidence, validate_headline, validate_sentiment,
    validate_threshold, DEFAULT_MAX_HEADLINE_BYTES, DEFAULT_MIN_CONFIDENCE,
};

#[cfg(feature = "python")]
mod py_bindings {
    use pyo3::exceptions::PyValueError;
    use pyo3::prelude::*;
    use pyo3::types::{PyAny, PyBool, PyDict, PyList};

    use crate::models::{PolicyDecision, PolicyInput};
    use crate::pipeline::{
        evaluate_batch_from_json, evaluate_batch_inputs, BatchConfig, BatchInputItem,
        BatchPolicySummary, DEFAULT_MAX_BATCH_SIZE,
    };
    use crate::policy::{evaluate_policy, evaluate_policy_from_json, PolicyConfig};
    use crate::validation::{DEFAULT_MAX_HEADLINE_BYTES, DEFAULT_MIN_CONFIDENCE};

    fn decision_to_pydict<'py>(
        py: Python<'py>,
        dec: &PolicyDecision,
    ) -> PyResult<Bound<'py, PyDict>> {
        let dict = PyDict::new(py);
        dict.set_item("policy_action", dec.route.as_str())?;
        dict.set_item("decision", &dec.selected_choice)?;
        dict.set_item("confidence", dec.confidence)?;
        dict.set_item("requires_review", dec.requires_review)?;
        dict.set_item("policy_reason", &dec.reason)?;
        dict.set_item("canonical_headline", &dec.canonical_headline)?;
        dict.set_item("content_hash", &dec.content_hash)?;
        dict.set_item("status", &dec.status)?;
        dict.set_item("error_message", dec.error_message.as_deref())?;
        Ok(dict)
    }

    fn summary_to_pydict<'py>(
        py: Python<'py>,
        summary: &BatchPolicySummary,
    ) -> PyResult<Bound<'py, PyDict>> {
        let out = PyDict::new(py);
        out.set_item("total_items", summary.total_items)?;
        out.set_item("processed_count", summary.processed_count)?;
        out.set_item("error_count", summary.error_count)?;
        out.set_item("approved_count", summary.approved_count)?;
        out.set_item("review_queue_count", summary.review_queue_count)?;
        out.set_item("blocked_noise_count", summary.blocked_noise_count)?;
        out.set_item("blocked_neutral_count", summary.blocked_neutral_count)?;
        out.set_item("duplicate_in_batch_count", summary.duplicate_in_batch_count)?;

        let results = PyList::empty(py);
        for item in &summary.results {
            let entry = PyDict::new(py);
            entry.set_item("index", item.index)?;
            entry.set_item("ok", item.ok)?;
            entry.set_item("is_duplicate_in_batch", item.is_duplicate_in_batch)?;
            entry.set_item("first_seen_index", item.first_seen_index)?;
            entry.set_item("error", item.error.as_deref())?;
            match &item.decision {
                Some(dec) => entry.set_item("decision", decision_to_pydict(py, dec)?)?,
                None => entry.set_item("decision", py.None())?,
            }
            results.append(entry)?;
        }
        out.set_item("results", results)?;
        Ok(out)
    }

    fn extract_optional_str(dict: &Bound<'_, PyDict>, key: &str) -> Result<Option<String>, String> {
        match dict.get_item(key) {
            Ok(Some(v)) if !v.is_none() => v
                .extract::<String>()
                .map(Some)
                .map_err(|e| format!("field '{key}' must be str: {e}")),
            Ok(_) => Ok(None),
            Err(e) => Err(format!("failed reading '{key}': {e}")),
        }
    }

    fn extract_optional_f64(dict: &Bound<'_, PyDict>, key: &str) -> Result<Option<f64>, String> {
        match dict.get_item(key) {
            Ok(Some(v)) if !v.is_none() => {
                if v.is_instance_of::<PyBool>() {
                    return Err(format!("field '{key}' must be float, not bool"));
                }
                v.extract::<f64>()
                    .map(Some)
                    .map_err(|e| format!("field '{key}' must be float: {e}"))
            }
            Ok(_) => Ok(None),
            Err(e) => Err(format!("failed reading '{key}': {e}")),
        }
    }

    #[pyfunction]
    #[pyo3(name = "normalize_headline")]
    fn py_normalize_headline(text: &str) -> String {
        crate::normalization::normalize_headline(text)
    }

    #[pyfunction]
    #[pyo3(name = "canonicalize_url")]
    fn py_canonicalize_url(url: &str) -> String {
        crate::normalization::canonicalize_url(url)
    }

    #[pyfunction]
    #[pyo3(name = "extract_published_date", signature = (published_at=None))]
    fn py_extract_published_date(published_at: Option<&str>) -> String {
        crate::normalization::extract_published_date(published_at)
    }

    #[pyfunction]
    #[pyo3(name = "sha256_hex")]
    fn py_sha256_hex(text: &str) -> String {
        crate::deduplication::sha256_hex(text)
    }

    #[pyfunction]
    #[pyo3(
        name = "compute_article_fingerprint",
        signature = (
            provider_article_id=None,
            canonical_url=None,
            headline="",
            publisher="",
            published_at=None
        )
    )]
    fn py_compute_article_fingerprint(
        provider_article_id: Option<&str>,
        canonical_url: Option<&str>,
        headline: &str,
        publisher: &str,
        published_at: Option<&str>,
    ) -> String {
        crate::deduplication::compute_article_fingerprint(
            provider_article_id,
            canonical_url,
            headline,
            publisher,
            published_at,
        )
    }

    #[pyfunction]
    #[pyo3(
        name = "evaluate_policy",
        signature = (
            headline,
            raw_decision,
            confidence=None,
            status="success",
            error_message=None,
            min_confidence=DEFAULT_MIN_CONFIDENCE,
            provider_article_id=None,
            canonical_url=None,
            publisher=None,
            published_at=None
        )
    )]
    #[allow(clippy::too_many_arguments)]
    fn py_evaluate_policy<'py>(
        py: Python<'py>,
        headline: &str,
        raw_decision: &str,
        confidence: Option<&Bound<'py, PyAny>>,
        status: &str,
        error_message: Option<&str>,
        min_confidence: f64,
        provider_article_id: Option<&str>,
        canonical_url: Option<&str>,
        publisher: Option<&str>,
        published_at: Option<&str>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let parsed_confidence = match confidence {
            None => None,
            Some(v) if v.is_none() => None,
            Some(v) => {
                if v.is_instance_of::<PyBool>() {
                    None
                } else {
                    Some(v.extract::<f64>().map_err(|e| {
                        PyValueError::new_err(format!("confidence must be float: {e}"))
                    })?)
                }
            }
        };
        let input = PolicyInput {
            headline: headline.to_string(),
            raw_decision: raw_decision.to_string(),
            confidence: parsed_confidence,
            status: status.to_string(),
            error_message: error_message.map(str::to_string),
            provider_article_id: provider_article_id.map(str::to_string),
            canonical_url: canonical_url.map(str::to_string),
            publisher: publisher.map(str::to_string),
            published_at: published_at.map(str::to_string),
        };
        let cfg = PolicyConfig {
            min_confidence,
            max_headline_bytes: DEFAULT_MAX_HEADLINE_BYTES,
        };
        let dec = evaluate_policy(&input, &cfg);
        decision_to_pydict(py, &dec)
    }

    #[pyfunction]
    #[pyo3(name = "evaluate_policy_json", signature = (payload_json, min_confidence=DEFAULT_MIN_CONFIDENCE))]
    fn py_evaluate_policy_json(payload_json: &str, min_confidence: f64) -> PyResult<String> {
        let cfg = PolicyConfig {
            min_confidence,
            max_headline_bytes: DEFAULT_MAX_HEADLINE_BYTES,
        };
        let dec = evaluate_policy_from_json(payload_json, &cfg)
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        serde_json::to_string(&dec).map_err(|e| PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(
        name = "evaluate_batch",
        signature = (
            items,
            min_confidence=DEFAULT_MIN_CONFIDENCE,
            max_batch_size=DEFAULT_MAX_BATCH_SIZE,
            max_concurrency=4
        )
    )]
    fn py_evaluate_batch<'py>(
        py: Python<'py>,
        items: &Bound<'py, PyList>,
        min_confidence: f64,
        max_batch_size: usize,
        max_concurrency: usize,
    ) -> PyResult<Bound<'py, PyDict>> {
        if max_batch_size == 0 || items.len() > max_batch_size {
            return Err(PyValueError::new_err(format!(
                "Batch size {} exceeds maximum allowed limit {}",
                items.len(),
                max_batch_size
            )));
        }

        let mut rust_items: Vec<BatchInputItem> = Vec::with_capacity(items.len());
        for obj in items.iter() {
            let Ok(dict) = obj.cast::<PyDict>() else {
                rust_items.push(BatchInputItem::Invalid(
                    "batch item must be a dict".to_string(),
                ));
                continue;
            };

            let headline = match extract_optional_str(dict, "headline") {
                Ok(Some(v)) => v,
                Ok(None) => {
                    rust_items.push(BatchInputItem::Invalid(
                        "missing required field 'headline'".to_string(),
                    ));
                    continue;
                }
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };

            let raw_decision = match extract_optional_str(dict, "raw_decision") {
                Ok(Some(v)) => v,
                Ok(None) => {
                    rust_items.push(BatchInputItem::Invalid(
                        "missing required field 'raw_decision'".to_string(),
                    ));
                    continue;
                }
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };

            let confidence = match extract_optional_f64(dict, "confidence") {
                Ok(v) => v,
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };

            let status = match extract_optional_str(dict, "status") {
                Ok(v) => v.unwrap_or_else(|| "success".to_string()),
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };
            let error_message = match extract_optional_str(dict, "error_message") {
                Ok(v) => v,
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };
            let provider_article_id = match extract_optional_str(dict, "provider_article_id") {
                Ok(v) => v,
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };
            let canonical_url = match extract_optional_str(dict, "canonical_url") {
                Ok(v) => v,
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };
            let publisher = match extract_optional_str(dict, "publisher") {
                Ok(v) => v,
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };
            let published_at = match extract_optional_str(dict, "published_at") {
                Ok(v) => v,
                Err(msg) => {
                    rust_items.push(BatchInputItem::Invalid(msg));
                    continue;
                }
            };

            rust_items.push(BatchInputItem::Valid(PolicyInput {
                headline,
                raw_decision,
                confidence,
                status,
                error_message,
                provider_article_id,
                canonical_url,
                publisher,
                published_at,
            }));
        }

        let cfg = BatchConfig {
            policy: PolicyConfig {
                min_confidence,
                max_headline_bytes: DEFAULT_MAX_HEADLINE_BYTES,
            },
            max_batch_size,
            max_concurrency,
        };

        let summary = py
            .allow_threads(|| evaluate_batch_inputs(&rust_items, &cfg))
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        summary_to_pydict(py, &summary)
    }

    #[pyfunction]
    #[pyo3(
        name = "evaluate_batch_json",
        signature = (
            payload_json,
            min_confidence=DEFAULT_MIN_CONFIDENCE,
            max_batch_size=DEFAULT_MAX_BATCH_SIZE,
            max_concurrency=4
        )
    )]
    fn py_evaluate_batch_json(
        py: Python<'_>,
        payload_json: &str,
        min_confidence: f64,
        max_batch_size: usize,
        max_concurrency: usize,
    ) -> PyResult<String> {
        let cfg = BatchConfig {
            policy: PolicyConfig {
                min_confidence,
                max_headline_bytes: DEFAULT_MAX_HEADLINE_BYTES,
            },
            max_batch_size,
            max_concurrency,
        };
        let summary = py
            .allow_threads(|| evaluate_batch_from_json(payload_json, &cfg))
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        serde_json::to_string(&summary).map_err(|e| PyValueError::new_err(e.to_string()))
    }

    #[pymodule]
    pub fn signalflow_rust_policy(m: &Bound<'_, PyModule>) -> PyResult<()> {
        m.add("__version__", env!("CARGO_PKG_VERSION"))?;
        m.add_function(wrap_pyfunction!(py_normalize_headline, m)?)?;
        m.add_function(wrap_pyfunction!(py_canonicalize_url, m)?)?;
        m.add_function(wrap_pyfunction!(py_extract_published_date, m)?)?;
        m.add_function(wrap_pyfunction!(py_sha256_hex, m)?)?;
        m.add_function(wrap_pyfunction!(py_compute_article_fingerprint, m)?)?;
        m.add_function(wrap_pyfunction!(py_evaluate_policy, m)?)?;
        m.add_function(wrap_pyfunction!(py_evaluate_policy_json, m)?)?;
        m.add_function(wrap_pyfunction!(py_evaluate_batch, m)?)?;
        m.add_function(wrap_pyfunction!(py_evaluate_batch_json, m)?)?;
        Ok(())
    }
}
