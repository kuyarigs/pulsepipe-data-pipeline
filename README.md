# PulsePipe — Reproducible Data Engineering Pipeline

[![CI](https://github.com/kuyarigs/pulsepipe-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/kuyarigs/pulsepipe-data-pipeline/actions/workflows/ci.yml)
[![Security](https://github.com/kuyarigs/pulsepipe-data-pipeline/actions/workflows/security.yml/badge.svg)](https://github.com/kuyarigs/pulsepipe-data-pipeline/actions/workflows/security.yml)

PulsePipe is a small, reproducible Python data engineering project. It ingests CSV and JSON records, validates a defined schema, normalizes values, detects duplicates, quarantines invalid records, loads accepted data into DuckDB, and produces a data-quality report.

## Project goals

- Make each batch reproducible and inspectable.
- Keep raw input separate from cleaned analytical output.
- Reject invalid records with explicit reasons instead of silently dropping them.
- Deduplicate deterministically.
- Make repeated runs safe through a stable batch identifier and replaceable batch output.
- Demonstrate automated tests and continuous integration.
- Profile accepted data by date, currency, amount range, average, and source.
- Report missing required fields and quarantine-reason counts.
- Capture stage-level execution timings and input throughput in each batch report.
- Provide a reproducible synthetic benchmark and automated dependency/static security scans.

## Current status

Initial implementation is complete and the test suite has passed on Python 3.10, 3.11, 3.12, and 3.13 in GitHub Actions. The repository is a portfolio demonstration, not a production data platform.

## Data contract

Each input record represents an order event and must contain:

| Field | Type | Rules |
|---|---|---|
| `record_id` | string | Required, non-empty after trimming |
| `customer_id` | string | Required, non-empty after trimming |
| `event_date` | date | Required, ISO format `YYYY-MM-DD` |
| `amount` | decimal | Required, finite, non-negative |
| `currency` | string | Required, normalized to uppercase three-letter code |

Optional `source` is trimmed and normalized to lowercase. Unknown fields are retained in source input but are not loaded into the curated table.

## Quick start

Python 3.10 or newer is required.

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
.venv\Scripts\Activate.ps1

python -m pip install -e ".[dev]"
```

Run the sample batch:

```bash
pulsepipe run --input data/sample_orders.csv --output-dir output --contract config/order-events.json
```

Use `--log-level INFO` to emit structured JSON diagnostic events to stderr. The default `WARNING` level keeps normal command output quiet; the batch report remains JSON on stdout.

The command creates:
- `output/pulsepipe.duckdb` — analytical database.
- `output/report.json` — batch-level quality summary, field-missing counts, quarantine diagnostics, and accepted-data profile.
- `output/quarantine.jsonl` — rejected records with reasons, one JSON object per line.

Run tests and lint checks:

```bash
python -m pytest
python -m ruff check .
python -m ruff format .  # apply the configured formatter
```

## Containerized development

Build and verify the production container:

```bash
docker build -t pulsepipe:local .
docker run --rm pulsepipe:local --help
```

Run the sample batch with the input mounted read-only and output persisted on the host:

```bash
mkdir -p output
docker run --rm \\
  -v "$PWD/data:/data:ro" \\
  -v "$PWD/output:/output" \\
  pulsepipe:local run --input /data/sample_orders.csv --output-dir /output --contract /app/config/order-events.json
```

The repository also includes a VS Code Dev Container definition under `.devcontainer/` for a consistent Python development environment.

## CLI

```text
pulsepipe run --input PATH [--output-dir DIR] [--batch-id ID] [--contract JSON_FILE] [--log-level LEVEL]
```

Supported input formats are `.csv`, `.json`, and `.jsonl`. JSON input may be an object or an array of objects; JSONL input contains one object per non-empty line. The output batch is replaced atomically within the DuckDB transaction for repeatable reruns.

## Configurable contract

The built-in order-event schema remains fixed, while selected validation policies can be overridden with a JSON contract file:

- `allowed_currencies`: non-empty list of unique uppercase three-letter codes.
- `max_record_id_length`: integer from 1 to 128.
- `max_customer_id_length`: integer from 1 to 128.
- `amount_scale`: integer from 0 to 2 decimal places.
- `allow_negative_amounts`: boolean.

Use `config/order-events.json` as the starter example. Run with `--contract config/order-events.json`. Unknown settings and invalid values are rejected before records are processed. This configures validation policy; it does not define arbitrary columns or database tables.


## Execution metrics

Each `report.json` includes an `execution_metrics` object with elapsed milliseconds for contract loading, input reading, validation/deduplication, DuckDB loading, and profiling. It also reports measured processing time and input records per second.

The timing scope deliberately excludes JSON report and quarantine artifact serialization because those artifacts are written after the metrics are assembled. Throughput is a diagnostic measurement for a single local run, not a benchmark or service-level guarantee.

## Architecture

1. **Ingest:** read CSV, JSON array, or JSONL.
2. **Validate:** enforce the data contract and collect field-level rejection reasons.
3. **Normalize:** trim identifiers, normalize currency/source, and parse date and decimal values.
4. **Deduplicate:** retain the first valid occurrence of each `record_id` in source order; later occurrences are quarantined.
5. **Load:** write the accepted batch to DuckDB in a transaction.
6. **Profile:** calculate accepted-record date range, per-currency amount minimum/maximum/average, and source distribution.
7. **Report:** emit counts, totals, field-missing counts, quarantine-reason counts, and data-profile metrics.


## Benchmarking and security checks

Run a local synthetic benchmark after installing the package:

```bash
python scripts/benchmark.py --records 100000
```

The benchmark generates temporary synthetic CSV data, runs the real pipeline, and prints environment details, accepted/quarantined counts, stage timings, and throughput. It does not write benchmark data into the repository. For meaningful comparisons, use similar hardware, Python versions, and record counts; GitHub-hosted runner results are indicative rather than stable performance guarantees.

GitHub Actions also runs:

- **pip-audit** to check installed dependencies for known vulnerabilities.
- **Bandit** to scan application and benchmark Python code for common security issues.
- **Semgrep** for Python static security analysis.

The benchmark workflow is manually triggered from the Actions tab and accepts a record-count input.

## Engineering documentation

- [Architecture and data flow](docs/ARCHITECTURE.md)
- [Data contract and validation rules](docs/DATA_CONTRACT.md)
- [Release and maintenance guide](docs/RELEASE.md)
- [Changelog](CHANGELOG.md)

## Design boundaries

- The pipeline is batch-oriented and runs locally.
- The database is a local DuckDB file; concurrent distributed ingestion is out of scope.
- Quarantine files can contain source values. Treat output directories as data-bearing and do not commit private or regulated data.
- A batch ID identifies one logical run. Reusing it replaces that batch's curated rows, allowing a rerun without duplicate accumulation.
- Amounts are stored as decimal values; no currency conversion is performed.

## Repository layout

```text
.
├── data/
│   └── sample_orders.csv
├── src/pulsepipe/
│   ├── __init__.py
│   ├── cli.py
│   └── pipeline.py
├── tests/
│   └── test_pipeline.py
├── scripts/benchmark.py
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DATA_CONTRACT.md
│   └── RELEASE.md
├── CHANGELOG.md
├── .github/workflows/ci.yml
├── .github/workflows/security.yml
├── .github/workflows/benchmark.yml
├── pyproject.toml
└── README.md
```

## License

No license has been selected. All rights reserved unless and until the owner adds a license.
