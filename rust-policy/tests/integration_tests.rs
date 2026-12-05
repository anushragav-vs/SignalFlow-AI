use signalflow_rust_policy::{
    evaluate_batch, evaluate_batch_from_json, BatchConfig, PolicyError, PolicyInput, PolicyRoute,
};

fn item(headline: &str, decision: &str, confidence: Option<f64>, url: Option<&str>) -> PolicyInput {
    PolicyInput {
        headline: headline.to_string(),
        raw_decision: decision.to_string(),
        confidence,
        status: "success".to_string(),
        error_message: None,
        provider_article_id: None,
        canonical_url: url.map(str::to_string),
        publisher: Some("Reuters".to_string()),
        published_at: Some("2026-12-05T10:00:00Z".to_string()),
    }
}

#[test]
fn test_empty_batch_returns_zero_counts() {
    let cfg = BatchConfig::default();
    let res = evaluate_batch(&[], &cfg).expect("empty batch should succeed cleanly");
    assert_eq!(res.total_items, 0);
    assert_eq!(res.processed_count, 0);
    assert_eq!(res.error_count, 0);
    assert!(res.results.is_empty());
}

#[test]
fn test_batch_preserves_order_counts_and_duplicates_under_bounded_concurrency() {
    let mut inputs = Vec::new();
    for i in 0..32 {
        let decision = match i % 4 {
            0 => "Bullish",
            1 => "Bearish",
            2 => "Neutral",
            _ => "Noise",
        };
        let conf = if i % 8 == 0 { Some(0.65) } else { Some(0.92) };
        let headline = if i == 25 {
            "Headline 0".to_string()
        } else {
            format!("Headline {i}")
        };
        let url = if i == 25 {
            Some("https://reuters.com/story-0")
        } else {
            None
        };
        let url_final = if i == 0 {
            Some("https://reuters.com/story-0?utm_source=rss")
        } else {
            url
        };
        inputs.push(item(&headline, decision, conf, url_final));
    }

    let cfg = BatchConfig {
        max_concurrency: 4,
        ..BatchConfig::default()
    };
    let summary = evaluate_batch(&inputs, &cfg).expect("batch should evaluate cleanly");
    assert_eq!(summary.total_items, 32);
    assert_eq!(summary.processed_count, 32);
    assert_eq!(summary.error_count, 0);
    assert_eq!(summary.duplicate_in_batch_count, 1);

    for (idx, row) in summary.results.iter().enumerate() {
        assert_eq!(row.index, idx);
        assert!(row.ok);
    }

    assert!(!summary.results[0].is_duplicate_in_batch);
    assert!(summary.results[25].is_duplicate_in_batch);
    assert_eq!(summary.results[25].first_seen_index, Some(0));
}

#[test]
fn test_batch_isolates_partial_json_item_failures() {
    let payload = r#"[
        {"headline": "Fed delivers 25 bps hike", "raw_decision": "Bullish", "confidence": 0.91},
        {"raw_decision": "Bullish", "confidence": 0.95},
        {"headline": "Celebrity wedding in Milan", "raw_decision": "Noise", "confidence": 0.88}
    ]"#;
    let cfg = BatchConfig::default();
    let summary = evaluate_batch_from_json(payload, &cfg).expect("batch JSON should parse");
    assert_eq!(summary.total_items, 3);
    assert_eq!(summary.processed_count, 2);
    assert_eq!(summary.error_count, 1);

    assert!(summary.results[0].ok);
    assert_eq!(
        summary.results[0].decision.as_ref().unwrap().route,
        PolicyRoute::Approve
    );

    assert!(!summary.results[1].ok);
    assert!(summary.results[1].decision.is_none());
    assert!(summary.results[1]
        .error
        .as_ref()
        .unwrap()
        .contains("headline"));

    assert!(summary.results[2].ok);
    assert_eq!(
        summary.results[2].decision.as_ref().unwrap().route,
        PolicyRoute::BlockNoise
    );
}

#[test]
fn test_batch_rejects_excessive_batch_size() {
    let inputs = vec![
        item("Headline A", "Bullish", Some(0.95), None),
        item("Headline B", "Bearish", Some(0.90), None),
        item("Headline C", "Neutral", Some(0.85), None),
    ];
    let cfg = BatchConfig {
        max_batch_size: 2,
        ..BatchConfig::default()
    };
    let err = evaluate_batch(&inputs, &cfg).unwrap_err();
    assert!(matches!(
        err,
        PolicyError::BatchLimitExceeded {
            actual: 3,
            limit: 2
        }
    ));
}
