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
    assert report["field_missing_counts"]["record_id"] == 0
    assert report["quarantine_reason_counts"] == {"amount": 1, "event_date": 1, "record_id": 1}
    assert report["profile"]["event_date_min"] == "2026-01-01"
    assert report["profile"]["event_date_max"] == "2026-01-01"
    assert report["profile"]["amounts_by_currency"]["PHP"] == {
        "records": 1, "minimum": "10.25", "maximum": "10.25", "average": "10.25"
    }
    assert report["profile"]["records_by_source"] == {"web": 1}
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
        '{"record_id":"j1","customer_id":"c1","event_date":"2026-01-01","amount":"2.50","currency":"USD"}\n',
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



def test_profile_groups_amounts_by_currency_and_source(tmp_path):
    source = write_csv(
        tmp_path / "orders.csv",
        "r1,c1,2026-01-01,10.00,PHP,Web\n"
        "r2,c2,2026-01-02,20.00,PHP,Mobile\n"
        "r3,c3,2026-01-03,5.00,USD,\n",
    )
    report = run_pipeline(source, tmp_path / "out")

    assert report["profile"]["amounts_by_currency"]["PHP"] == {
        "records": 2, "minimum": "10.00", "maximum": "20.00", "average": "15.00"
    }
    assert report["profile"]["amounts_by_currency"]["USD"] == {
        "records": 1, "minimum": "5.00", "maximum": "5.00", "average": "5.00"
    }
    assert report["profile"]["records_by_source"] == {
        "(missing)": 1, "mobile": 1, "web": 1
    }


def test_empty_input_has_complete_quality_rate_and_empty_profile(tmp_path):
    source = write_csv(tmp_path / "orders.csv", "")
    report = run_pipeline(source, tmp_path / "out")

    assert report["input_records"] == 0
    assert report["quality_rate"] == 100.0
    assert report["profile"]["amounts_by_currency"] == {}
    assert report["profile"]["records_by_source"] == {}



def test_custom_contract_controls_currency_scale_and_negative_amounts(tmp_path):
    source = write_csv(
        tmp_path / "orders.csv",
        "r1,c1,2026-01-01,10,PHP,web\n"
        "r2,c2,2026-01-02,-2,PHP,web\n"
        "r3,c3,2026-01-03,1.25,PHP,web\n",
    )
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({
        "allowed_currencies": ["PHP"],
        "amount_scale": 0,
        "allow_negative_amounts": True,
        "max_record_id_length": 12,
        "max_customer_id_length": 12,
    }), encoding="utf-8")

    report = run_pipeline(source, tmp_path / "out", contract_path=contract)
    assert report["accepted_records"] == 2
    assert report["quarantined_records"] == 1
    assert report["contract"]["amount_scale"] == 0
    assert report["contract"]["allow_negative_amounts"] is True
    assert report["quarantine_reason_counts"] == {"amount": 1}
    quarantined = json.loads((tmp_path / "out" / "quarantine.jsonl").read_text().splitlines()[0])
    assert "supports at most 0 decimal place(s)" in quarantined["errors"][0]


def test_invalid_contract_setting_is_rejected(tmp_path):
    source = write_csv(tmp_path / "orders.csv", "r1,c1,2026-01-01,10,PHP,web\n")
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"amount_scale": 3}), encoding="utf-8")

    with pytest.raises(InputFormatError, match="amount_scale"):
        run_pipeline(source, tmp_path / "out", contract_path=contract)


def test_unknown_contract_setting_is_rejected(tmp_path):
    source = write_csv(tmp_path / "orders.csv", "r1,c1,2026-01-01,10,PHP,web\n")
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"allow_any_currency": True}), encoding="utf-8")

    with pytest.raises(InputFormatError, match="Unknown contract setting"):
        run_pipeline(source, tmp_path / "out", contract_path=contract)



def test_execution_metrics_include_stage_timings_and_throughput(tmp_path):
    source = write_csv(
        tmp_path / "orders.csv",
        "r1,c1,2026-01-01,10.00,PHP,web\n"
        "r2,c2,2026-01-02,20.00,PHP,web\n",
    )
    report = run_pipeline(source, tmp_path / "out")
    metrics = report["execution_metrics"]

    expected_stages = (
        "contract_load_ms",
        "input_read_ms",
        "validation_dedup_ms",
        "database_load_ms",
        "profiling_ms",
        "measured_processing_ms",
    )
    for stage in expected_stages:
        assert isinstance(metrics[stage], (int, float))
        assert metrics[stage] >= 0

    assert metrics["measured_processing_ms"] >= sum(
        metrics[key] for key in expected_stages[:-1]
    ) - 0.01
    assert metrics["input_records_per_second"] > 0
    assert "exclude JSON report" in metrics["timing_scope"]


def test_execution_metrics_handle_empty_input(tmp_path):
    source = write_csv(tmp_path / "orders.csv", "")
    report = run_pipeline(source, tmp_path / "out")

    assert report["execution_metrics"]["input_records_per_second"] == 0.0



def test_cli_emits_structured_logs_to_stderr_and_json_report_to_stdout(tmp_path, monkeypatch, capsys):
    from pulsepipe.cli import main

    source = write_csv(tmp_path / "orders.csv", "r1,c1,2026-01-01,10.00,PHP,web\n")
    monkeypatch.setattr(
        "sys.argv",
        ["pulsepipe", "run", "--input", str(source), "--output-dir", str(tmp_path / "out"), "--log-level", "INFO"],
    )

    assert main() == 0
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    log_events = [json.loads(line) for line in captured.err.splitlines()]

    assert report["accepted_records"] == 1
    assert any(event["event"] == "input_loaded" for event in log_events)
    assert any(event["event"] == "batch_completed" for event in log_events)
    assert all("level" in event and "timestamp" in event for event in log_events)


def test_cli_defaults_to_quiet_logs(tmp_path, monkeypatch, capsys):
    from pulsepipe.cli import main

    source = write_csv(tmp_path / "orders.csv", "r1,c1,2026-01-01,10.00,PHP,web\n")
    monkeypatch.setattr(
        "sys.argv",
        ["pulsepipe", "run", "--input", str(source), "--output-dir", str(tmp_path / "out")],
    )

    assert main() == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["accepted_records"] == 1



def test_cli_reports_database_errors_as_structured_failures(tmp_path, monkeypatch, capsys):
    from pulsepipe.cli import main
    import pulsepipe.pipeline as pipeline

    source = write_csv(tmp_path / "orders.csv", "r1,c1,2026-01-01,10.00,PHP,web\n")
    monkeypatch.setattr(
        "sys.argv",
        ["pulsepipe", "run", "--input", str(source), "--output-dir", str(tmp_path / "out")],
    )

    def fail_database_connection(*args, **kwargs):
        raise duckdb.IOException("database unavailable")

    monkeypatch.setattr(pipeline.duckdb, "connect", fail_database_connection)

    assert main() == 2
    captured = capsys.readouterr()
    assert "pulsepipe: error: database unavailable" in captured.err
    log_events = [json.loads(line) for line in captured.err.splitlines() if line.startswith("{")]
    assert log_events[-1]["event"] == "pipeline_failed"
    assert log_events[-1]["level"] == "ERROR"
    assert log_events[-1]["error_type"] == "IOException"

def test_negative_amount_outside_decimal_range_is_quarantined(tmp_path):
    source = write_csv(
        tmp_path / "orders.csv",
        "r1,c1,2026-01-01,-10.00,PHP,web\n"
        "r2,c2,2026-01-02,-10000000000000000.00,PHP,web\n",
    )
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"allow_negative_amounts": True}), encoding="utf-8")

    report = run_pipeline(source, tmp_path / "out", contract_path=contract)

    assert report["accepted_records"] == 1
    assert report["quarantined_records"] == 1
    assert report["quarantine_reason_counts"] == {"amount": 1}
    assert report["totals_by_currency"] == [
        {"currency": "PHP", "amount": "-10.00", "records": 1}
    ]



def test_json_object_input_is_accepted(tmp_path):
    source = tmp_path / "single.json"
    source.write_text(
        json.dumps({
            "record_id": "single-1",
            "customer_id": "customer-1",
            "event_date": "2026-02-01",
            "amount": "12.50",
            "currency": "PHP",
        }),
        encoding="utf-8",
    )

    report = run_pipeline(source, tmp_path / "out", batch_id="json-object")

    assert report["input_records"] == 1
    assert report["accepted_records"] == 1
    assert report["quarantined_records"] == 0


def test_malformed_jsonl_reports_the_correct_line_number(tmp_path):
    source = tmp_path / "orders.jsonl"
    source.write_text(
        '{"record_id":"j1","customer_id":"c1","event_date":"2026-01-01","amount":"1.00","currency":"PHP"}\\n'
        '{"record_id": "j2", invalid json}\\n',
        encoding="utf-8",
    )

    with pytest.raises(InputFormatError, match="Invalid JSON on line 2"):
        read_records(source)


def test_batches_are_isolated_in_the_same_database(tmp_path):
    first = write_csv(
        tmp_path / "first.csv",
        "r1,c1,2026-01-01,10.00,PHP,web\\n",
    )
    second = write_csv(
        tmp_path / "second.csv",
        "r2,c2,2026-01-02,20.00,PHP,mobile\\n",
    )
    output = tmp_path / "out"

    run_pipeline(first, output, "batch-one")
    run_pipeline(second, output, "batch-two")

    connection = duckdb.connect(str(output / "pulsepipe.duckdb"), read_only=True)
    try:
        rows = connection.execute(
            "SELECT batch_id, record_id FROM curated_orders ORDER BY batch_id"
        ).fetchall()
    finally:
        connection.close()

    assert rows == [("batch-one", "r1"), ("batch-two", "r2")]
