# Resource classification

Deterministic, rule-based (`data_pipeline/classification`), no AI service. Inputs: title, URL words,
description, keywords, file extension/MIME, adapter hints, the source's category/exam/subject codes.
Outputs: resource type, language, exam codes, subject codes, each with confidence
(high/medium/low/none) and evidence strings, stored in `resource_classifications`.

- Phrases match on word boundaries; spaces match `-`/`_`; Bangla matches as substring (suffixes).
- An exact token prefilter skips regexes whose first word is absent (same results; benchmark below).
- Classification never grants rights and never approves anything. Curated records keep their labels.

Measured (2026-12-10, this machine, `scripts/benchmark_discovery.py --urls 20000 --repeat 3`):
classification ≈1,540 items/s (was ≈588 before the prefilter), sitemap discovery ≈8,700 URLs/s,
fingerprinting ≈59,600/s, CSV export ≈57,700 rows/s. See `docs/benchmarks_discovery_2026-12-11.json`.
