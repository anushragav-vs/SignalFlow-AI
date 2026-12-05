use sha2::{Digest, Sha256};

use crate::models::ArticleIdentity;
use crate::normalization::{canonicalize_url, extract_published_date, normalize_headline};

const IGNORED_PROVIDER_IDS: &[&str] = &["manual-input", "none", "null", "undefined"];

/// Computes a lowercase hexadecimal SHA-256 digest of UTF-8 text.
pub fn sha256_hex(input: &str) -> String {
    let digest = Sha256::digest(input.as_bytes());
    let mut out = String::with_capacity(64);
    const HEX_DIGITS: &[u8; 16] = b"0123456789abcdef";
    for byte in digest {
        out.push(HEX_DIGITS[(byte >> 4) as usize] as char);
        out.push(HEX_DIGITS[(byte & 0x0f) as usize] as char);
    }
    out
}

/// Computes a deterministic 3-tier SHA-256 article identity fingerprint matching
/// Python `src.deduplication.compute_article_fingerprint`.
///
/// Priority:
/// 1. Non-generic `provider_article_id` -> `sha256("PID:{pid}")`
/// 2. Canonical HTTP/HTTPS URL -> `sha256("URL:{canonical_url}")`
/// 3. Fallback -> `sha256("FALLBACK:{norm_pub}|{date_str}|{norm_headline}")`
pub fn compute_article_fingerprint(
    provider_article_id: Option<&str>,
    canonical_url: Option<&str>,
    headline: &str,
    publisher: &str,
    published_at: Option<&str>,
) -> String {
    // Tier 1: Provider Article ID
    if let Some(raw_pid) = provider_article_id {
        let pid = raw_pid.trim();
        if !pid.is_empty() && !IGNORED_PROVIDER_IDS.contains(&pid) {
            let content = format!("PID:{pid}");
            return sha256_hex(&content);
        }
    }

    // Tier 2: Canonical URL
    let can_url = canonicalize_url(canonical_url.unwrap_or(""));
    if can_url.starts_with("http://") || can_url.starts_with("https://") {
        let content = format!("URL:{can_url}");
        return sha256_hex(&content);
    }

    // Tier 3: Normalized Headline + Publisher + Publication Date
    let norm_h = normalize_headline(headline);
    let raw_pub = if publisher.is_empty() {
        "unknown"
    } else {
        publisher
    };
    let norm_pub = raw_pub.trim().to_lowercase();
    let date_str = extract_published_date(published_at);

    let content = format!("FALLBACK:{norm_pub}|{date_str}|{norm_h}");
    sha256_hex(&content)
}

/// Normalizes headline/URL/date and computes SHA-256 fingerprint in a single call.
pub fn build_article_identity(
    provider_article_id: Option<&str>,
    canonical_url: Option<&str>,
    headline: &str,
    publisher: &str,
    published_at: Option<&str>,
) -> ArticleIdentity {
    let canonical_headline = normalize_headline(headline);
    let clean_url = canonicalize_url(canonical_url.unwrap_or(""));
    let published_date = extract_published_date(published_at);
    let content_hash = compute_article_fingerprint(
        provider_article_id,
        canonical_url,
        headline,
        publisher,
        published_at,
    );
    ArticleIdentity {
        canonical_headline,
        canonical_url: clean_url,
        published_date,
        content_hash,
    }
}
