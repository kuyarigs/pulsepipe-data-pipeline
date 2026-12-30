# Data Contract — Order Events

## Record grain

One record represents one order event. `record_id` is the unique identifier within a single batch.

## Required fields

| Field | Input representation | Normalized form | Validation |
|---|---|---|---|
| `record_id` | String | Trimmed string | Required, 1–128 characters |
| `customer_id` | String | Trimmed string | Required, 1–128 characters |
| `event_date` | ISO date string | Python date / DuckDB DATE | Required, exact `YYYY-MM-DD` |
| `amount` | Decimal-compatible value | Decimal / DECIMAL(18,2) | Finite, within DECIMAL(18,2) range, precision controlled by `amount_scale`; negative values disabled by default |
| `currency` | String | Uppercase string | One of USD, PHP, EUR, GBP, JPY, CAD, AUD, SGD |

Optional:
- `source`: trimmed and lowercased; blank values become null.

Unknown input fields are ignored by the curated schema. The original record is preserved in quarantine if the record fails validation.

## Duplicate policy

The first valid occurrence of a normalized `record_id` is retained. Later valid records with the same ID in the same input batch are quarantined as duplicates. Invalid records do not reserve an ID.

The same `record_id` may appear in separate batch IDs. Cross-batch business-key reconciliation is intentionally outside this project's current scope.

## Numeric precision

Amounts with more decimal places than the configured `amount_scale` are rejected rather than rounded. The default scale is 2; a contract may reduce it to 0 or 1. Negative amounts are rejected by default and are accepted only when `allow_negative_amounts` is true. Infinite, NaN, non-numeric, and values outside the positive or negative DECIMAL(18,2) range are always rejected.

## Currency totals

Amounts are grouped by currency. PulsePipe does not convert or sum different currencies into a common unit.

## Configurable validation policy

The order-event field layout and DuckDB table remain fixed. An optional JSON contract file can adjust these validation settings:

| Setting | Type | Default | Constraints |
|---|---|---|---|
| `allowed_currencies` | array of strings | USD, PHP, EUR, GBP, JPY, CAD, AUD, SGD | Non-empty, unique uppercase three-letter codes |
| `max_record_id_length` | integer | 128 | 1–128 |
| `max_customer_id_length` | integer | 128 | 1–128 |
| `amount_scale` | integer | 2 | 0–2 decimal places |
| `allow_negative_amounts` | boolean | false | true or false |

Example configuration:

```json
{
  "allowed_currencies": ["PHP", "USD"],
  "max_record_id_length": 64,
  "max_customer_id_length": 64,
  "amount_scale": 2,
  "allow_negative_amounts": false
}
```

Pass the file using `pulsepipe run --input data.csv --contract contract.json`. Unknown keys and invalid values fail with a clear configuration error. These settings customize validation for the existing order-event schema; arbitrary field definitions and dynamic database schemas are not currently supported.