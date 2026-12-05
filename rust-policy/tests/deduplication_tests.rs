use signalflow_rust_policy::{build_article_identity, compute_article_fingerprint, sha256_hex};

#[test]
fn test_sha256_known_vector() {
    assert_eq!(
        sha256_hex("abc"),
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    );
}

#[test]
fn test_provider_id_takes_priority() {
    let fp1 = compute_article_fingerprint(
        Some("BBG-12345"),
        Some("https://bloomberg.com/1"),
        "Fed Hikes",
        "Bloomberg",
        None,
    );
    let fp2 = compute_article_fingerprint(
        Some("  BBG-12345  "),
        Some("https://reuters.com/syndicated"),
        "Fed Hikes Rates Higher",
        "Reuters",
        Some("2026-10-18"),
    );
    assert_eq!(fp1, fp2);
}

#[test]
fn test_generic_provider_id_falls_through_to_url() {
    let fp1 = compute_article_fingerprint(
        Some("manual-input"),
        Some("https://reuters.com/markets/fed-hike?utm_campaign=daily"),
        "Headline Variant A",
        "Reuters",
        None,
    );
    let fp2 = compute_article_fingerprint(
        None,
        Some("https://reuters.com/markets/fed-hike"),
        "Headline Variant B",
        "Reuters",
        None,
    );
    assert_eq!(fp1, fp2);
}

#[test]
fn test_fallback_uses_normalized_headline_publisher_and_date() {
    let fp1 = compute_article_fingerprint(
        None,
        None,
        "Tesla Q3 Earnings: Margins Surge to 19.8%!!",
        "Bloomberg Markets",
        Some("2026-10-18T10:00:00Z"),
    );
    let fp2 = compute_article_fingerprint(
        Some("none"),
        Some("manual://direct-input"),
        "  tesla q3 earnings margins surge to 198 ",
        "  bloomberg markets ",
        Some("Sun, 18 Oct 2026 23:00:00 +0000"),
    );
    assert_eq!(fp1, fp2);
}

#[test]
fn test_different_publishers_or_dates_produce_distinct_hashes() {
    let fp1 = compute_article_fingerprint(
        None,
        None,
        "Gold prices settle lower amid dollar strength",
        "Bloomberg",
        Some("2026-10-15T10:00:00Z"),
    );
    let fp2 = compute_article_fingerprint(
        None,
        None,
        "Gold prices settle lower amid dollar strength",
        "Reuters",
        Some("2026-10-18T10:00:00Z"),
    );
    assert_ne!(fp1, fp2);
}

#[test]
fn test_build_article_identity_empty_and_large_input() {
    let empty_id = build_article_identity(None, None, "", "", None);
    assert_eq!(empty_id.canonical_headline, "");
    assert_eq!(empty_id.content_hash.len(), 64);

    let big = "Fed raises rates ".repeat(2000);
    let big_id = build_article_identity(None, None, &big, "Wire", Some("2026-12-05"));
    assert_eq!(big_id.content_hash.len(), 64);
    assert!(!big_id.canonical_headline.is_empty());
}
