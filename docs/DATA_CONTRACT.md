# Data Contract — Order Events

## Record grain

One record represents one order event. `record_id` is the unique identifier within a single batch.

## Required fields

| Field | Input representation | Normalized form | Validation |
|---|---|---|---|
| `record_id` | String | Trimmed string | Required, 1–128 characters |
| `customer_id` | String | Trimmed string | Required, 1–128 characters |
| `event_date` | ISO date string | Python date / DuckDB DATE | Required, exact `YYYY-MM-DD` |
| `amount` | Decimal-compatible value | Decimal / DECIMAL(18,2) | Finite, non-negative, max 2 decimal places |
| `currency` | String | Uppercase string | One of USD, PHP, EUR, GBP, JPY, CAD, AUD, SGD |

Optional:
- `source`: trimmed and lowercased; blank values become null.

Unknown input fields are ignored by the curated schema. The original record is preserved in quarantine if the record fails validation.

## Duplicate policy

The first valid occurrence of a normalized `record_id` is retained. Later valid records with the same ID in the same input batch are quarantined as duplicates. Invalid records do not reserve an ID.

The same `record_id` may appear in separate batch IDs. Cross-batch business-key reconciliation is intentionally outside this project's current scope.

## Numeric precision

Amounts with more than two decimal places are rejected rather than rounded. Negative, infinite, NaN, non-numeric, and values outside DECIMAL(18,2) range are rejected.

## Currency totals

Amounts are grouped by currency. PulsePipe does not convert or sum different currencies into a common unit.
