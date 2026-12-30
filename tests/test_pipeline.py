import json
from pathlib import Path

import duckdb
import pytest

from pulsepipe.pipeline import InputFormatError, read_records, run_pipeline


def write_csv(path: Path, rows: str) -> Path:
    path.write_text(
        "record_id,customer_id,event_date,amount,currency,source\n" + rows,
        encoding="utf-8",
    )
    return path


def test_pipeline_accepts_valid_records_and_quarantines_invalid_and_duplicate(tmp_path):
    source = write_csv(
        tmp_path / "orders.csv",
        "r1,c1,2026-01-01,10.25,php, Web \n"
        "r1,c1,2026-01-01,10.25,php, Web \n"
        "r2,c2,bad-date,5.00,PHP,web\n"
        "r3,c3,2026-01-03,-1,PHP,web\n",
    )
    report = run_pipeline(source, tmp_path / "out", "batch-test")

    assert report["input_records"] == 4
    assert report["accepted_records"] == 1
    assert report["quarantined_records"] == 3
    assert report["duplicate_records"] == 1
    assert report["quality_rate"] == 25.0
    assert report["totals_by_currency"] == [
        {"currency": "PHP", "amount": "10.25", "records": 1}
    ]

    quarantine_lines = (tmp_path / "out" / "quarantine.jsonl").read_text().splitlines()
    quarantine = [json.loads(line) for line in quarantine_lines]
    assert len(quarantine) == 3


def test_rerunning_same_batch_replaces_rows_without_accumulating(tmp_path):
    source = write_csv(tmp_path / "orders.csv", "r1,c1,2026-01-01,10.00,PHP,web\n")
    output = tmp_path / "out"
    run_pipeline(source, output, "stable-batch")
    report = run_pipeline(source, output, "stable-batch")

    connection = duckdb.connect(str(output / "pulsepipe.duckdb"), read_only=True)
    try:
        count = connection.execute(
            "SELECT COUNT(*) FROM curated_orders WHERE batch_id = ?", ["stable-batch"]
        ).fetchone()[0]
    finally:
        connection.close()
    assert count == 1
    assert report["accepted_records"] == 1


def test_json_array_input(tmp_path):
    source = tmp_path / "orders.json"
    source.write_text(
        json.dumps([{
            "record_id": "j1", "customer_id": "c1", "event_date": "2026-01-01",
            "amount": "2.50", "currency": "USD"
        }]),
        encoding="utf-8",
    )
    assert len(read_records(source)) == 1
    assert run_pipeline(source, tmp_path / "out")["accepted_records"] == 1


def test_json_lines_input(tmp_path):
    source = tmp_path / "orders.json"
    source.write_text(
        '{"record_id":"j1","customer_id":"c1","event_date":"2026-01-01","amount":"2.50","currency":"USD"}\n'
        '{"record_id":"j2","customer_id":"c2","event_date":"2026-01-02","amount":"3.50","currency":"USD"}\n',
        encoding="utf-8",
    )
    assert len(read_records(source)) == 2


def test_jsonl_extension_is_supported(tmp_path):
    source = tmp_path / "orders.jsonl"
    source.write_text(
        '{"record_id":"j1","customer_id":"c1","event_date":"2026-01-01","amount":"2.50","currency":"USD"}\\n',
        encoding="utf-8",
    )
    assert len(read_records(source)) == 1


def test_non_object_json_record_is_rejected(tmp_path):
    source = tmp_path / "orders.json"
    source.write_text('[{"record_id":"x"}, 4]', encoding="utf-8")
    with pytest.raises(InputFormatError):
        read_records(source)


def test_unsupported_extension_is_rejected(tmp_path):
    source = tmp_path / "orders.txt"
    source.write_text("hello", encoding="utf-8")
    with pytest.raises(InputFormatError):
        read_records(source)


def test_same_record_id_with_whitespace_is_duplicate(tmp_path):
    source = write_csv(
        tmp_path / "orders.csv",
        " r1 ,c1,2026-01-01,1.00,PHP,web\nr1,c2,2026-01-02,2.00,PHP,web\n",
    )
    report = run_pipeline(source, tmp_path / "out")
    assert report["accepted_records"] == 1
    assert report["duplicate_records"] == 1
