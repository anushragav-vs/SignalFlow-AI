# Rust Migration of the SignalFlow AI Financial News Policy Gatekeeper

## 1. Overview & Motivation
SignalFlow AI's news pipeline sits between local Strands Decider 2B inference and downstream Google Gemini analysis + SQLite audit persistence. While model inference (~1.96–2.34 s warm CPU on `Qwen/Qwen3.5-2B-Base`) and external API calls dominate single-article wall time, deterministic text normalization, SHA-256 identity hashing, input validation, policy routing, and concurrent batch deduplication benefit from Rust's strict static typing, predictable fail-closed boundary semantics (`NaN`/`+/-inf`/missing/unknown), zero-GC memory predictability, and GIL-free parallel batch processing.

## 2. Responsibility Split

### Owned by Rust (`rust-policy/`)
- Headline normalization (`normalize_headline`) with Unicode typographic punctuation parity
- URL canonicalization (`canonicalize_url`) and publication date extraction (`extract_published_date`)
- 3-tier SHA-256 identity hashing (`compute_article_fingerprint`: `PID:` -> `URL:` -> `FALLBACK:`)
- Strict sentiment validation (`Bullish`, `Bearish`, `Neutral`, `Noise`) with zero silent label coercion
- Safe confidence validation (rejecting `None`, `NaN`, `+inf`, `-inf`, `<= 0.0`, `> 1.0`)
- Configurable confidence threshold (`min_confidence`, default `0.80`, inclusive approval at `>=`)
- Headline size/emptiness validation & malformed JSON handling
- Deterministic policy routing & human-review escalation
- Bounded parallel batch evaluation (`evaluate_batch`, `rayon` thread pool capped at `1..=16` workers) with partial per-item failure isolation and sequential in-batch duplicate tagging

### Remaining in Python (`src/`, `api.py`)
- RSS feed fetching (`RSSIngestionService`)
- Strands Decider 2B model loading & inference (`DeciderClient`)
- Google Gemini contextual analysis (`GeminiService`)
- SQLite persistence & audit ledger (`SignalFlowDatabase`)
- Quantitative forex ML models & Quant Labs (`src/prediction_service.py`, `src/quant_labs/`)
- FastAPI REST API (`api.py`) & React UI (`frontend/`)

## 3. Architecture Choice: PyO3 (`maturin`) vs Axum
- **Selected**: **PyO3 + `maturin` native Python extension** (`signalflow_rust_policy`, built from `rust-policy/`) wrapped by [src/rust_policy_adapter.py](file:///c:/Users/Anush%20Ragav%20VS/OneDrive/Desktop/signalflow-ai/src/rust_policy_adapter.py).
- **Rationale**:
  - FastAPI (`api.py`), Streamlit (`app.py`), CLI (`demo.py`), and `pytest` execute in-process in Python with small feed batches (`max_items` `1..20`).
  - A standalone Axum microservice would introduce TCP loopback, HTTP framing, JSON serialization (~0.3–2 ms), and daemon health/lifecycle complexity that exceeds the sub-50 µs deterministic computation time.
  - PyO3 releases the Python GIL (`py.allow_threads`) during `evaluate_batch` / `evaluate_batch_json` while providing a zero-network fallback path back to Python when disabled (`RUST_POLICY_ENABLED=false`).

## 4. Policy Decision Precedence Rules
1. Invalid `min_confidence` config (`!is_finite()` or outside `[0.0, 1.0]`) -> `REVIEW_QUEUE` (fail closed).
2. `status != "success"` -> `REVIEW_QUEUE` (`decision="Error"`, `confidence=0.0`).
3. Empty/whitespace-only or oversized (`> 32 KB`) headline -> `REVIEW_QUEUE`.
4. `Noise` -> `BLOCK_NOISE` (cloud skipped, no review).
5. `Neutral` -> `BLOCK_NEUTRAL` (cloud skipped, no review).
6. Missing, non-finite (`NaN`/`+/-inf`), `<= 0.0`, or `> 1.0` confidence -> `REVIEW_QUEUE` (`confidence=0.0`).
7. `confidence < min_confidence` -> `REVIEW_QUEUE`.
8. `Bullish` or `Bearish` (with `confidence >= min_confidence`) -> `APPROVE`.
9. Any unrecognized sentiment label -> `REVIEW_QUEUE`.

## 5. Configuration & Feature Flags

| Variable | Default | Purpose |
|---|---|---|
| `RUST_POLICY_ENABLED` | `false` | Routes `ClassificationService` and `src/deduplication.py` through PyO3 `signalflow_rust_policy`. Remains `false` until explicitly approved for production cutover. |
| `RUST_POLICY_FALLBACK_TO_PYTHON` | `true` | Falls back to `evaluate_policy_python` with logged warnings if Rust is unavailable/errors; if `false`, fails closed to `REVIEW_QUEUE` (never auto-approves). |
| `RUST_POLICY_MAX_BATCH_SIZE` | `500` | Maximum items allowed in a single `evaluate_batch` call. |
| `RUST_POLICY_MAX_CONCURRENCY` | `4` | Worker threads for parallel Rust batch execution (clamped `1..=16`). |
| `MIN_CONFIDENCE_THRESHOLD` | `0.80` | Minimum confidence required for `Bullish`/`Bearish` approval; mutable at runtime via `POST /api/config`. |

## 6. Concurrency & Duplicate Gemini Prevention
- `SignalFlowPipeline.process_article()` ([src/pipeline.py](file:///c:/Users/Anush%20Ragav%20VS/OneDrive/Desktop/signalflow-ai/src/pipeline.py)) acquires a lock from a bounded 256-slot striped lock array (`_fingerprint_locks`) keyed by article SHA-256 fingerprint and checks `db.find_existing_signal_id()` prior to invoking `GeminiService.analyze_headline()`. Concurrent duplicate requests serialize on the same stripe and reuse the persisted signal without double-calling Gemini.
- `SignalFlowDatabase._get_connection()` uses `@contextmanager` to deterministically close file-backed SQLite handles on context exit.

## 7. Build & Development Instructions

### Prerequisites
- Rust stable toolchain (`rustup`, `rustc`, `cargo`)
- On Windows: Visual Studio 2022 Build Tools with **Desktop development with C++** (`link.exe` + Windows SDK libraries), or Linux/WSL2
- Python 3.10+ (`maturin>=1.7,<2.0`)

### Commands
```bash
# Format & unit/integration test pure Rust crate (outside Python extension linking)
cargo fmt --manifest-path rust-policy/Cargo.toml --check
cargo test --manifest-path rust-policy/Cargo.toml

# Build and install PyO3 native extension into active virtual environment
maturin develop --manifest-path rust-policy/Cargo.toml --release

# Run Python integration + strict Rust-Python parity suite
pytest tests/test_rust_policy_adapter.py -v
REQUIRE_RUST_EXTENSION=1 pytest tests/test_rust_policy_parity.py -v

# Run reproducible policy & Decider benchmark suite
python scripts/benchmark_rust_policy.py --iterations 40 --warmup 5
```

## 8. Benchmark Methodology & Observed Results
- Tool: [scripts/benchmark_rust_policy.py](file:///c:/Users/Anush%20Ragav%20VS/OneDrive/Desktop/signalflow-ai/scripts/benchmark_rust_policy.py) (`Python 3.14.7`, 14 CPUs).
- **Measured Strands Decider 2B CPU Latency** (`8` sample headlines, in-process `Qwen/Qwen3.5-2B-Base`): `min = 1,964.13 ms`, `p50 = 2,343.16 ms`, `mean = 8,205.34 ms` (cold weight load `max = 49,773.34 ms`).
- **Measured Python Policy Workloads (Post-Optimization `cProfile`-targeted `str.translate` + compiled regex)**:
  - `single_policy_pure_py`: `p50 = 0.0271 ms`, `p95 = 0.0550 ms` (`30,180.0 rec/s`)
  - `medium_batch_100`: `p50 = 2.6467 ms`, `p95 = 6.2103 ms` (`27,844.1 rec/s`, `peak = 94.78 KB`)
  - `large_batch_500`: `p50 = 14.6901 ms`, `p95 = 18.0003 ms` (`33,334.7 rec/s`, `peak = 474.50 KB`)
  - `repeated_duplicates_200`: `p50 = 5.1583 ms`, `p95 = 7.2173 ms` (`35,369.2 rec/s`)
  - `unicode_heavy_200`: `p50 = 4.9238 ms`, `p95 = 6.5082 ms` (`38,680.2 rec/s`)
- **Rust Native PyO3 Extension Status**: `Unavailable / not compiled on current Windows host` due to missing Visual Studio C++ Build Tools (`link.exe`) and Windows Smart App Control policy blocking unsigned GNU binaries (`os error 4551`). Linux CI (`ubuntu-latest`) compiles and verifies `cargo test` + `maturin develop` parity directly.

## 9. Known Limitations
1. Windows hosts without MSVC Build Tools (or with Smart App Control blocking local unsigned binaries) cannot compile/run the `.pyd` locally and must keep `RUST_POLICY_ENABLED=false` (default) or build inside Linux/WSL2/CI.
2. End-to-end single-article latency remains bounded by local Strands Decider 2B inference (~2.0–2.3 s on CPU) and Google Gemini network latency when approved.
