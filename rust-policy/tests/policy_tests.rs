use signalflow_rust_policy::{
    evaluate_policy, evaluate_policy_from_json, validate_confidence, validate_sentiment,
    PolicyConfig, PolicyError, PolicyInput, PolicyRoute, Sentiment,
};

fn mk_input(headline: &str, decision: &str, conf: Option<f64>) -> PolicyInput {
    PolicyInput {
        headline: headline.to_string(),
        raw_decision: decision.to_string(),
        confidence: conf,
        status: "success".to_string(),
        error_message: None,
        provider_article_id: None,
        canonical_url: None,
        publisher: Some("Reuters".to_string()),
        published_at: Some("2026-12-05T10:00:00Z".to_string()),
    }
}

#[test]
fn test_noise_and_neutral_block_precedence() {
    let cfg = PolicyConfig::default();

    let noise = evaluate_policy(
        &mk_input("Celebrity gala in Paris", "Noise", Some(0.95)),
        &cfg,
    );
    assert_eq!(noise.route, PolicyRoute::BlockNoise);
    assert!(!noise.requires_review);
    assert_eq!(noise.sentiment, Some(Sentiment::Noise));

    // Uncertain Neutral follows verified Python policy (BLOCK_NEUTRAL, not escalated)
    let neutral_low = evaluate_policy(
        &mk_input("Fed leaves rates unchanged", "Neutral", Some(0.45)),
        &cfg,
    );
    assert_eq!(neutral_low.route, PolicyRoute::BlockNeutral);
    assert!(!neutral_low.requires_review);
    assert_eq!(neutral_low.sentiment, Some(Sentiment::Neutral));
}

#[test]
fn test_confidence_boundary_matrix_at_080() {
    let cfg = PolicyConfig::new(0.80).unwrap();

    // 0.00 is rejected as non-positive invalid confidence -> REVIEW_QUEUE
    let d_000 = evaluate_policy(&mk_input("Headline 000", "Bullish", Some(0.00)), &cfg);
    assert_eq!(d_000.route, PolicyRoute::ReviewQueue);
    assert!(d_000.requires_review);
    assert_eq!(d_000.confidence, 0.0);

    // 0.50 -> REVIEW_QUEUE
    let d_050 = evaluate_policy(&mk_input("Headline 050", "Bearish", Some(0.50)), &cfg);
    assert_eq!(d_050.route, PolicyRoute::ReviewQueue);
    assert!(d_050.requires_review);

    // 0.79 -> REVIEW_QUEUE (< 0.80)
    let d_079 = evaluate_policy(&mk_input("Headline 079", "Bullish", Some(0.79)), &cfg);
    assert_eq!(d_079.route, PolicyRoute::ReviewQueue);
    assert!(d_079.requires_review);

    // 0.80 -> APPROVE (inclusive >= 0.80)
    let d_080 = evaluate_policy(&mk_input("Headline 080", "Bullish", Some(0.80)), &cfg);
    assert_eq!(d_080.route, PolicyRoute::Approve);
    assert!(!d_080.requires_review);

    // 0.81 -> APPROVE
    let d_081 = evaluate_policy(&mk_input("Headline 081", "Bearish", Some(0.81)), &cfg);
    assert_eq!(d_081.route, PolicyRoute::Approve);
    assert!(!d_081.requires_review);

    // 1.00 -> APPROVE
    let d_100 = evaluate_policy(&mk_input("Headline 100", "Bullish", Some(1.00)), &cfg);
    assert_eq!(d_100.route, PolicyRoute::Approve);
    assert!(!d_100.requires_review);
}

#[test]
fn test_invalid_confidences_never_approve() {
    let cfg = PolicyConfig::default();
    let bad_vals = [
        None,
        Some(f64::NAN),
        Some(f64::INFINITY),
        Some(f64::NEG_INFINITY),
        Some(-0.01),
        Some(1.0001),
    ];
    for bad in bad_vals {
        let dec = evaluate_policy(&mk_input("EUR/USD surges", "Bullish", bad), &cfg);
        assert_eq!(dec.route, PolicyRoute::ReviewQueue);
        assert!(dec.requires_review);
        assert_eq!(dec.confidence, 0.0);
    }
}

#[test]
fn test_unknown_label_and_decider_error_escalation() {
    let cfg = PolicyConfig::default();

    assert!(matches!(
        validate_sentiment("MixedOpinion"),
        Err(PolicyError::UnknownSentiment(_))
    ));
    let unknown = evaluate_policy(
        &mk_input("Bank issues mixed outlook", "MixedOpinion", Some(0.95)),
        &cfg,
    );
    assert_eq!(unknown.route, PolicyRoute::ReviewQueue);
    assert!(unknown.requires_review);
    assert_eq!(unknown.sentiment, None);

    let mut err_input = mk_input("ECB rate update", "Unknown", Some(0.0));
    err_input.status = "error_connection".to_string();
    err_input.error_message = Some("HTTP 500 Connection Refused".to_string());
    let err_dec = evaluate_policy(&err_input, &cfg);
    assert_eq!(err_dec.route, PolicyRoute::ReviewQueue);
    assert_eq!(err_dec.selected_choice, "Error");
    assert_eq!(err_dec.status, "error_connection");
    assert!(err_dec.requires_review);
}

#[test]
fn test_empty_and_oversized_headlines_fail_safely() {
    let cfg = PolicyConfig::default();
    let empty_dec = evaluate_policy(&mk_input("   \n\t ", "Bullish", Some(0.99)), &cfg);
    assert_eq!(empty_dec.route, PolicyRoute::ReviewQueue);
    assert!(empty_dec.requires_review);

    let big_headline = "Fed raises rates ".repeat(3000);
    let big_dec = evaluate_policy(&mk_input(&big_headline, "Bullish", Some(0.99)), &cfg);
    assert_eq!(big_dec.route, PolicyRoute::ReviewQueue);
    assert!(big_dec.requires_review);
}

#[test]
fn test_configurable_threshold_and_corrupted_threshold_fail_closed() {
    let high_cfg = PolicyConfig::new(0.90).unwrap();
    let dec = evaluate_policy(&mk_input("Oil jumps 5%", "Bullish", Some(0.85)), &high_cfg);
    assert_eq!(dec.route, PolicyRoute::ReviewQueue);

    let bad_cfg = PolicyConfig {
        min_confidence: f64::NAN,
        max_headline_bytes: 32 * 1024,
    };
    let fail_closed = evaluate_policy(&mk_input("Oil jumps 5%", "Bullish", Some(0.99)), &bad_cfg);
    assert_eq!(fail_closed.route, PolicyRoute::ReviewQueue);
    assert!(fail_closed.requires_review);
}

#[test]
fn test_malformed_json_and_validate_confidence_helpers() {
    let cfg = PolicyConfig::default();
    assert!(matches!(
        evaluate_policy_from_json("{not valid json", &cfg),
        Err(PolicyError::SerializationError(_))
    ));
    assert!(matches!(
        evaluate_policy_from_json(r#"{"headline": "Test"}"#, &cfg),
        Err(PolicyError::InvalidInput(_))
    ));
    assert!(validate_confidence(Some(0.80)).is_ok());
    assert!(validate_confidence(Some(f64::NAN)).is_err());
}
