"""Input ingestion, data-contract validation, deduplication, and DuckDB loading."""
from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import tempfile
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import duckdb


logger = logging.getLogger(__name__)

REQUIRED_FIELDS = ("record_id", "customer_id", "event_date", "amount", "currency")
CURRENCIES = {"USD", "PHP", "EUR", "GBP", "JPY", "CAD", "AUD", "SGD"}
DEFAULT_CONTRACT = {
    "allowed_currencies": sorted(CURRENCIES),
    "max_record_id_length": 128,
    "max_customer_id_length": 128,
    "amount_scale": 2,
    "allow_negative_amounts": False,
}
CONTRACT_KEYS = set(DEFAULT_CONTRACT)
TABLE_SQL = """
CREATE TABLE IF NOT EXISTS curated_orders (
    batch_id VARCHAR NOT NULL,
    record_id VARCHAR NOT NULL,
    customer_id VARCHAR NOT NULL,
    event_date DATE NOT NULL,
    amount DECIMAL(18, 2) NOT NULL,
    currency VARCHAR NOT NULL,
    source VARCHAR
)
"""


class InputFormatError(ValueError):
    """Raised when an input file cannot be parsed as a supported record collection."""


def read_records(path: Path) -> list[dict[str, Any]]:
    """Read CSV, JSON array, or JSON Lines as a list of objects."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                return [dict(row) for row in csv.DictReader(handle)]
        if suffix in {".json", ".jsonl"}:
            text = path.read_text(encoding="utf-8")
            if not text.strip():
                return []
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                records = []
                for line_number, line in enumerate(text.splitlines(), start=1):
                    if not line.strip():
                        continue
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError as exc:
                        raise InputFormatError(
                            f"Invalid JSON on line {line_number}: {exc.msg}"
                        ) from exc
                payload = records
            if isinstance(payload, dict):
                payload = [payload]
            if not isinstance(payload, list):
                raise InputFormatError("JSON input must be an object, array, or JSONL records.")
            if any(not isinstance(item, dict) for item in payload):
                raise InputFormatError("Every JSON record must be an object.")
            return payload
    except UnicodeDecodeError as exc:
        raise InputFormatError("Input must be UTF-8 encoded.") from exc
    except OSError as exc:
        raise InputFormatError(f"Cannot read input file: {exc}") from exc
    raise InputFormatError("Unsupported input extension; use .csv, .json, or .jsonl.")


def load_contract(path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate optional JSON rules for the built-in order-event contract."""
    contract = dict(DEFAULT_CONTRACT)
    if path is not None:
        contract_path = Path(path)
        try:
            supplied = json.loads(contract_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise InputFormatError(f"Cannot load contract file: {exc}") from exc
        if not isinstance(supplied, dict):
            raise InputFormatError("Contract configuration must be a JSON object.")
        unknown = set(supplied) - CONTRACT_KEYS
        if unknown:
            raise InputFormatError(f"Unknown contract setting(s): {', '.join(sorted(unknown))}")
        contract.update(supplied)

    currencies = contract["allowed_currencies"]
    if (
        not isinstance(currencies, list)
        or not currencies
        or any(not isinstance(item, str) or len(item) != 3 or not item.isalpha() or item != item.upper()
               for item in currencies)
        or len(set(currencies)) != len(currencies)
    ):
        raise InputFormatError("allowed_currencies must be a non-empty list of unique uppercase three-letter codes.")
    for key in ("max_record_id_length", "max_customer_id_length"):
        value = contract[key]
        if type(value) is not int or not 1 <= value <= 128:
            raise InputFormatError(f"{key} must be an integer between 1 and 128.")
    scale = contract["amount_scale"]
    if type(scale) is not int or not 0 <= scale <= 2:
        raise InputFormatError("amount_scale must be an integer between 0 and 2.")
    if type(contract["allow_negative_amounts"]) is not bool:
        raise InputFormatError("allow_negative_amounts must be true or false.")
    return contract


def _normalize_record(
    raw: dict[str, Any], contract: dict[str, Any]
) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    for field in REQUIRED_FIELDS:
        if field not in raw or raw[field] is None or str(raw[field]).strip() == "":
            errors.append(f"{field}: required")

    if errors:
        return None, errors

    record_id = str(raw["record_id"]).strip()
    customer_id = str(raw["customer_id"]).strip()
    currency = str(raw["currency"]).strip().upper()
    source_value = raw.get("source")
    source = str(source_value).strip().lower() if source_value not in (None, "") else None

    if len(record_id) > contract["max_record_id_length"]:
        errors.append(f"record_id: must be at most {contract['max_record_id_length']} characters")
    if len(customer_id) > contract["max_customer_id_length"]:
        errors.append(f"customer_id: must be at most {contract['max_customer_id_length']} characters")
    if len(currency) != 3 or not currency.isalpha() or currency not in contract["allowed_currencies"]:
        errors.append("currency: unsupported three-letter currency code")

    try:
        date_text = str(raw["event_date"]).strip()
        event_date = date.fromisoformat(date_text)
        if event_date.isoformat() != date_text:
            raise ValueError("date must use YYYY-MM-DD")
    except (ValueError, TypeError):
        event_date = None
        errors.append("event_date: must be a valid ISO date (YYYY-MM-DD)")

    try:
        amount = Decimal(str(raw["amount"]).strip())
        if not amount.is_finite():
            raise InvalidOperation
        if amount < 0 and not contract["allow_negative_amounts"]:
            errors.append("amount: must be non-negative")
        if amount.as_tuple().exponent < -contract["amount_scale"]:
            errors.append(f"amount: supports at most {contract['amount_scale']} decimal place(s)")
        decimal_limit = Decimal("9999999999999999.99")
        if amount > decimal_limit or amount < -decimal_limit:
            errors.append("amount: exceeds DECIMAL(18,2) range")
    except (InvalidOperation, ValueError, TypeError):
        amount = None
        errors.append("amount: must be a finite decimal number")

    if errors:
        return None, errors

    return {
        "record_id": record_id,
        "customer_id": customer_id,
        "event_date": event_date,
        "amount": amount,
        "currency": currency,
        "source": source,
    }, []


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(payload, handle, indent=2, default=str, sort_keys=True)
            handle.write("\n")
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()



def _atomic_write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as handle:
            temporary_path = Path(handle.name)
            for record in records:
                handle.write(json.dumps(record, default=str, sort_keys=True) + "\n")
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def run_pipeline(
    input_path: str | Path,
    output_dir: str | Path,
    batch_id: str | None = None,
    contract_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run one deterministic batch and return its quality report."""
    pipeline_started = time.perf_counter()
    source_path = Path(input_path)
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    contract_started = time.perf_counter()
    contract = load_contract(contract_path)
    contract_load_ms = (time.perf_counter() - contract_started) * 1000

    input_started = time.perf_counter()
    raw_bytes = source_path.read_bytes()
    effective_batch_id = batch_id or hashlib.sha256(raw_bytes).hexdigest()[:16]
    if not effective_batch_id.strip() or len(effective_batch_id) > 128:
        raise ValueError("batch_id must contain 1 to 128 non-whitespace characters")

    raw_records = read_records(source_path)
    logger.info("input_loaded", extra={"input_records": len(raw_records), "input_file": source_path.name})
    input_read_ms = (time.perf_counter() - input_started) * 1000

    validation_started = time.perf_counter()
    accepted: list[dict[str, Any]] = []
    quarantine: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for index, raw in enumerate(raw_records, start=1):
        normalized, errors = _normalize_record(raw, contract)
        if errors:
            quarantine.append({"row_number": index, "record": raw, "errors": errors})
            continue
        assert normalized is not None
        record_id = normalized["record_id"]
        if record_id in seen_ids:
            quarantine.append({
                "row_number": index,
                "record": raw,
                "errors": [f"record_id: duplicate within batch ({record_id})"],
            })
            continue
        seen_ids.add(record_id)
        accepted.append(normalized)
    validation_dedup_ms = (time.perf_counter() - validation_started) * 1000
    logger.info("validation_completed", extra={"accepted_records": len(accepted), "quarantined_records": len(quarantine)})

    database_path = target_dir / "pulsepipe.duckdb"
    database_started = time.perf_counter()
    connection = duckdb.connect(str(database_path))
    try:
        connection.execute(TABLE_SQL)
        connection.execute("BEGIN TRANSACTION")
        try:
            connection.execute("DELETE FROM curated_orders WHERE batch_id = ?", [effective_batch_id])
            if accepted:
                connection.executemany(
                    """INSERT INTO curated_orders
                    (batch_id, record_id, customer_id, event_date, amount, currency, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    [
                        (
                            effective_batch_id,
                            row["record_id"],
                            row["customer_id"],
                            row["event_date"],
                            row["amount"],
                            row["currency"],
                            row["source"],
                        )
                        for row in accepted
                    ],
                )
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        totals = connection.execute(
            "SELECT currency, CAST(SUM(amount) AS VARCHAR), COUNT(*) "
            "FROM curated_orders WHERE batch_id = ? GROUP BY currency ORDER BY currency",
            [effective_batch_id],
        ).fetchall()
    finally:
        connection.close()
    database_load_ms = (time.perf_counter() - database_started) * 1000
    logger.info("database_load_completed", extra={"database": database_path.name, "batch_id": effective_batch_id})

    profiling_started = time.perf_counter()
    duplicate_records = sum(
        any("duplicate within batch" in reason for reason in item["errors"])
        for item in quarantine
    )
    missing_fields = {
        field: sum(
            1 for record in raw_records
            if field not in record or record[field] is None or str(record[field]).strip() == ""
        )
        for field in REQUIRED_FIELDS
    }
    reason_counts: dict[str, int] = {}
    for item in quarantine:
        for reason in item["errors"]:
            category = reason.split(":", 1)[0]
            reason_counts[category] = reason_counts.get(category, 0) + 1

    amount_profiles: dict[str, dict[str, Any]] = {}
    for currency in sorted({row["currency"] for row in accepted}):
        values = [row["amount"] for row in accepted if row["currency"] == currency]
        amount_profiles[currency] = {
            "records": len(values),
            "minimum": format(min(values), ".2f"),
            "maximum": format(max(values), ".2f"),
            "average": format(sum(values) / len(values), ".2f"),
        }

    source_counts: dict[str, int] = {}
    for row in accepted:
        source_name = row["source"] if row["source"] is not None else "(missing)"
        source_counts[source_name] = source_counts.get(source_name, 0) + 1

    profiling_ms = (time.perf_counter() - profiling_started) * 1000
    measured_processing_ms = (contract_load_ms + input_read_ms + validation_dedup_ms + database_load_ms + profiling_ms)
    report = {
        "batch_id": effective_batch_id,
        "execution_metrics": {
            "contract_load_ms": round(contract_load_ms, 3),
            "input_read_ms": round(input_read_ms, 3),
            "validation_dedup_ms": round(validation_dedup_ms, 3),
            "database_load_ms": round(database_load_ms, 3),
            "profiling_ms": round(profiling_ms, 3),
            "measured_processing_ms": round(measured_processing_ms, 3),
            "input_records_per_second": round(len(raw_records) / (measured_processing_ms / 1000), 2) if measured_processing_ms > 0 else 0.0,
            "timing_scope": "Measured stages exclude JSON report and quarantine artifact serialization.",
        },
        "contract": contract,
        "input_file": source_path.name,
        "input_records": len(raw_records),
        "accepted_records": len(accepted),
        "quarantined_records": len(quarantine),
        "duplicate_records": duplicate_records,
        "quality_rate": round((len(accepted) / len(raw_records)) * 100, 2) if raw_records else 100.0,
        "field_missing_counts": missing_fields,
        "quarantine_reason_counts": dict(sorted(reason_counts.items())),
        "profile": {
            "event_date_min": min((row["event_date"] for row in accepted), default=None).isoformat() if accepted else None,
            "event_date_max": max((row["event_date"] for row in accepted), default=None).isoformat() if accepted else None,
            "amounts_by_currency": amount_profiles,
            "records_by_source": dict(sorted(source_counts.items())),
        },
        "totals_by_currency": [
            {"currency": row[0], "amount": row[1], "records": row[2]} for row in totals
        ],
        "database": database_path.name,
    }
    _atomic_write_json(target_dir / "report.json", report)
    _atomic_write_jsonl(target_dir / "quarantine.jsonl", quarantine)
    logger.info("batch_completed", extra={"batch_id": effective_batch_id, "accepted_records": len(accepted), "quarantined_records": len(quarantine), "quality_rate": report["quality_rate"]})
    return report
