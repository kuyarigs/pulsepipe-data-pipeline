# Changelog

All notable changes to PulsePipe are documented here.

This project uses a simple versioning approach. Versions before 1.0.0 may change behavior as the portfolio project evolves.

## [0.1.0] - 2026-12-31

Initial portfolio release.

### Added
- CSV, JSON, and JSONL ingestion for order-event records.
- Required-field validation and normalization for identifiers, dates, decimal amounts, currency, and optional source, including positive and negative DECIMAL(18,2) boundary checks.
- Configurable validation policies through a JSON contract file.
- Deterministic within-batch deduplication and explicit quarantine records with rejection reasons.
- Transactional batch replacement in a local DuckDB database.
- Data-quality reports with accepted/rejected counts, missing-field counts, quarantine-reason counts, and accepted-data profiles.
- Stage-level execution timings and diagnostic input throughput.
- Structured JSON diagnostic logging with configurable CLI log levels.
- Synthetic benchmark script and manually triggered benchmark workflow.
- Automated tests across supported Python versions, package build/install verification, and dependency/static security scans.
- Architecture and data-contract documentation.

### Scope
- Portfolio demonstration; not represented as a production-ready distributed data platform.
- No cloud deployment, distributed concurrency coordination, encryption-at-rest feature, currency conversion, or dynamic schema definitions.
- No open-source license has been selected; all rights remain reserved by the owner.
