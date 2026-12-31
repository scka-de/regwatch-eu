# Changelog

All notable changes to this project will be documented in this file.

## [0.1.1] - 2026-12-31

### Fixed
- Fetch EUR-Lex results in deterministically ordered, bounded pages rather than silently truncating at 200 rows.
- Include the last cached document date in the next update to recover same-day late arrivals without duplicate cache entries.
- Reject incomplete EUR-Lex results before caching when a page fails, overlaps, is malformed, reports partial results, or the 50-page safety bound is reached without exhaustion.

### Notes
- Offset pagination assumes a stable upstream result set; the endpoint does not supply a snapshot. Older late-arriving or historically missed documents require backfill.
- No cache schema, API, ESMA, or EBA changes.

## [0.1.0] - 2026-03-29

### Added
- Monitor 5 EU financial regulations: DORA, MiCA, AI Act, PSD3, AMLD6
- 3 data sources: EUR-Lex (SPARQL), ESMA (RSS), EBA (RSS)
- 3-layer deterministic classifier: CELEX ID match, keyword/EuroVoc scoring, optional LLM fallback
- SQLite cache with schema versioning, upsert, and multi-filter queries
- CLI with `update`, `check`, `status`, and `regulations` commands
- Output formats: table (rich), JSON, CSV
- Optional LLM classification via Claude or OpenAI API
- CI/CD: GitHub Actions for testing (Python 3.10-3.12) and PyPI publishing
- 133 tests covering data layer, classifier, CLI, pipeline, and source error paths
