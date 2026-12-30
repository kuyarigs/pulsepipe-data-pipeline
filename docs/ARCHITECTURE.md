# Architecture and Data Flow

## Scope

PulsePipe is a local, batch-oriented data pipeline. It demonstrates a repeatable ingestion-to-analytics flow without requiring a hosted service.

## Components

- **CLI (`pulsepipe.cli`)** parses arguments, invokes the pipeline, prints a JSON summary, and returns a non-zero exit code for invalid input or configuration.
- **Reader (`read_records`)** loads CSV, JSON objects/arrays, or JSON Lines as Python dictionaries.
- **Validator/normalizer (`_normalize_record`)** applies required-field, length, date, decimal, and currency rules. It returns normalized values or explicit rejection reasons.
- **Deduplicator** keeps the first valid occurrence of each normalized `record_id` in source order.
- **DuckDB writer** replaces one batch's curated rows inside a transaction. Parameterized statements are used for data values.
- **Profiler** computes accepted-record date bounds, per-currency amount minimum/maximum/average, and normalized source counts. It also counts missing required fields and quarantine reasons.
- **Execution metrics** capture elapsed time for contract loading, input reading, validation/deduplication, DuckDB loading, and profiling, plus measured processing time and input throughput. Artifact serialization is explicitly excluded from this timing scope.
- **Report writer** atomically replaces JSON report and JSONL quarantine files.

## Data flow

```text
CSV / JSON / JSONL
        |
        v
  Record ingestion
        |
        v
 Schema validation + normalization
       / \
      /   \
 invalid   valid
   |        |
   v        v
Quarantine  Deduplicate by record_id
              |
              v
         DuckDB transaction
              |
              v
      Quality report + totals
```

## Idempotency

If a caller supplies a stable batch ID, rerunning the same logical batch deletes and reloads only that batch's rows in one DuckDB transaction. If no batch ID is supplied, PulsePipe derives one from the SHA-256 hash of the raw input bytes.

This makes identical input bytes resolve to the same default batch ID. It does not provide distributed locking or concurrent-writer coordination.

## Failure handling

- Invalid records are quarantined with source row number and one or more validation reasons.
- A duplicate is quarantined rather than silently discarded.
- A database insertion failure rolls back the batch transaction.
- Report and quarantine files are written to temporary files and replaced after serialization succeeds.
- Input decoding and format errors are surfaced as clear CLI errors.

## Operational boundaries

- The DuckDB database and reports are local files.
- Data is not encrypted at rest by the application.
- No scheduler, queue, distributed worker, or cloud object store is included.
- The application does not infer currency exchange rates or combine totals across currencies.
- Production use would require access controls, backup/retention policies, observability, and concurrency design.
