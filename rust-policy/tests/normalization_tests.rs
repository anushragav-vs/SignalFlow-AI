use signalflow_rust_policy::{canonicalize_url, extract_published_date, normalize_headline};

#[test]
fn test_headline_normalization_punctuation_and_whitespace() {
    let h1 = "  Federal Reserve: Announces 50 Bps Rate Hike!  ";
    let h2 = "federal reserve announces 50 bps rate hike";
    assert_eq!(normalize_headline(h1), normalize_headline(h2));
    assert_eq!(
        normalize_headline(h1),
        "federal reserve announces 50 bps rate hike"
    );
}

#[test]
fn test_headline_normalization_unicode_quotes_dashes_ellipses() {
    let h1 = "“ECB Holds Rates” — Lagarde Signals Neutral Stance…";
    let h2 = "\"ecb holds rates\" - lagarde signals neutral stance...";
    assert_eq!(normalize_headline(h1), normalize_headline(h2));
    assert_eq!(
        normalize_headline(h1),
        "ecb holds rates lagarde signals neutral stance"
    );
}

#[test]
fn test_headline_normalization_newlines_tabs_and_empty() {
    assert_eq!(normalize_headline(""), "");
    assert_eq!(normalize_headline("   \n\t  "), "");
    assert_eq!(
        normalize_headline("NVIDIA\tsecures\n\nmulti-billion AI_contract!!"),
        "nvidia secures multibillion ai_contract"
    );
}

#[test]
fn test_headline_normalization_preserves_unicode_letters() {
    assert_eq!(
        normalize_headline("Société Générale: €500M Green Bond!"),
        "société générale 500m green bond"
    );
}

#[test]
fn test_canonicalize_url_strips_tracking_and_trailing_slashes() {
    let u1 = "https://www.bloomberg.com/markets/rates?utm_source=rss&utm_medium=feed&ref=home#top";
    let u2 = "https://www.bloomberg.com/markets/rates/";
    assert_eq!(
        canonicalize_url(u1),
        "https://www.bloomberg.com/markets/rates"
    );
    assert_eq!(canonicalize_url(u1), canonicalize_url(u2));
}

#[test]
fn test_canonicalize_url_preserves_manual_scheme() {
    assert_eq!(
        canonicalize_url("  manual://Direct-Input "),
        "manual://Direct-Input"
    );
    assert_eq!(canonicalize_url(""), "");
}

#[test]
fn test_extract_published_date_formats() {
    assert_eq!(extract_published_date(None), "");
    assert_eq!(extract_published_date(Some("")), "");
    assert_eq!(
        extract_published_date(Some("2026-10-18T14:30:00Z")),
        "2026-10-18"
    );
    assert_eq!(
        extract_published_date(Some("Mon, 18 Oct 2026 12:00:00 +0000")),
        "2026-10-18"
    );
    assert_eq!(
        extract_published_date(Some("18 Oct 2026 12:00:00")),
        "2026-10-18"
    );
    assert_eq!(
        extract_published_date(Some("short-date-text")),
        "short-date"
    );
}
