"""Command-line interface for PulsePipe."""
from __future__ import annotations

import argparse
import json
import logging
import sys

import duckdb

from pulsepipe.pipeline import InputFormatError, run_pipeline


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "event": record.getMessage(),
        }
        for key in ("input_records", "input_file", "accepted_records", "quarantined_records", "database", "batch_id", "quality_rate", "error_type", "error_message"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pulsepipe", description="Run a reproducible data-quality batch.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run", help="ingest, validate, deduplicate, and load a batch")
    run.add_argument("--input", required=True, help="CSV or JSON/JSONL input path")
    run.add_argument("--output-dir", default="output", help="directory for DuckDB and reports")
    run.add_argument("--batch-id", help="stable batch identifier; defaults to an input-content hash")
    run.add_argument("--contract", help="optional JSON file overriding built-in order-event validation rules")
    run.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="WARNING", help="structured diagnostic logging level (logs go to stderr)")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLogFormatter())
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, args.log_level))
    try:
        report = run_pipeline(args.input, args.output_dir, args.batch_id, args.contract)
    except (InputFormatError, ValueError, OSError, duckdb.Error) as exc:
        logging.getLogger(__name__).error(
            "pipeline_failed",
            extra={"error_type": type(exc).__name__, "error_message": str(exc)},
        )
        print(f"pulsepipe: error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
