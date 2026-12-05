/// Normalizes a news headline to match Python `src.deduplication.normalize_headline`.
///
/// Steps:
/// 1. Empty string returns `""`.
/// 2. Normalizes typographic quotes, dashes, and ellipses.
/// 3. Converts to Unicode lowercase.
/// 4. Strips characters outside Unicode alphanumeric / underscore / whitespace.
/// 5. Collapses consecutive whitespace into a single ASCII space and trims ends.
pub fn normalize_headline(text: &str) -> String {
    if text.is_empty() {
        return String::new();
    }

    let mut replaced = String::with_capacity(text.len());
    for ch in text.chars() {
        match ch {
            '\u{201C}' | '\u{201D}' => replaced.push('"'),
            '\u{2018}' | '\u{2019}' => replaced.push('\''),
            '\u{2014}' | '\u{2013}' | '\u{2212}' => replaced.push('-'),
            '\u{2026}' => replaced.push_str("..."),
            _ => replaced.push(ch),
        }
    }

    let lowered = replaced.to_lowercase();
    let mut cleaned = String::with_capacity(lowered.len());
    for ch in lowered.chars() {
        if ch.is_alphanumeric() || ch == '_' || ch.is_whitespace() {
            cleaned.push(ch);
        }
    }

    let mut out = String::with_capacity(cleaned.len());
    for (idx, word) in cleaned.split_whitespace().enumerate() {
        if idx > 0 {
            out.push(' ');
        }
        out.push_str(word);
    }
    out
}

/// Canonicalizes an article URL matching Python `src.deduplication.canonicalize_url`.
///
/// Strips outer whitespace, keeps `manual://...` URLs intact, removes query parameters
/// and URL fragments, trims trailing slashes, and lowercases the result.
pub fn canonicalize_url(url: &str) -> String {
    let url_str = url.trim();
    if url_str.is_empty() || url_str.starts_with("manual://") {
        return url_str.to_string();
    }

    let before_query = url_str.split('?').next().unwrap_or(url_str);
    let before_fragment = before_query.split('#').next().unwrap_or(before_query);
    before_fragment.trim().trim_end_matches('/').to_lowercase()
}

fn parse_month_abbrev(token: &str) -> Option<u32> {
    match token.to_ascii_lowercase().as_str() {
        "jan" | "january" => Some(1),
        "feb" | "february" => Some(2),
        "mar" | "march" => Some(3),
        "apr" | "april" => Some(4),
        "may" => Some(5),
        "jun" | "june" => Some(6),
        "jul" | "july" => Some(7),
        "aug" | "august" => Some(8),
        "sep" | "sept" | "september" => Some(9),
        "oct" | "october" => Some(10),
        "nov" | "november" => Some(11),
        "dec" | "december" => Some(12),
        _ => None,
    }
}

/// Extracts a `YYYY-MM-DD` publication date matching `src.deduplication.extract_published_date`.
pub fn extract_published_date(published_at: Option<&str>) -> String {
    let Some(raw) = published_at else {
        return String::new();
    };
    if raw.is_empty() {
        return String::new();
    }

    let s = raw.trim();
    if s.is_empty() {
        return String::new();
    }

    // 1. Scan for ISO-style YYYY-MM-DD anywhere in string.
    let bytes = s.as_bytes();
    if bytes.len() >= 10 {
        for i in 0..=bytes.len() - 10 {
            let w = &bytes[i..i + 10];
            if w[0].is_ascii_digit()
                && w[1].is_ascii_digit()
                && w[2].is_ascii_digit()
                && w[3].is_ascii_digit()
                && w[4] == b'-'
                && w[5].is_ascii_digit()
                && w[6].is_ascii_digit()
                && w[7] == b'-'
                && w[8].is_ascii_digit()
                && w[9].is_ascii_digit()
            {
                if let Ok(matched) = std::str::from_utf8(w) {
                    return matched.to_string();
                }
            }
        }
    }

    // 2. Parse common RSS / RFC-2822 dates such as "Mon, 18 Oct 2026 12:00:00 +0000".
    let tokens: Vec<&str> = s
        .split(|c: char| c.is_whitespace() || c == ',')
        .filter(|t| !t.is_empty())
        .collect();
    if tokens.len() >= 3 {
        for idx in 0..=tokens.len() - 3 {
            if let (Ok(day), Some(month), Ok(year)) = (
                tokens[idx].parse::<u32>(),
                parse_month_abbrev(tokens[idx + 1]),
                tokens[idx + 2].parse::<u32>(),
            ) {
                if (1..=31).contains(&day) && (1900..=2999).contains(&year) {
                    return format!("{year:04}-{month:02}-{day:02}");
                }
            }
        }
    }

    // 3. Fallback: first 10 Unicode scalar characters.
    s.chars().take(10).collect()
}
