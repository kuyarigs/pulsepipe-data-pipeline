"""Command-line interface for PulsePipe."""
from __future__ import annotations

import argparse
import json
import sys

from pulsepipe.pipeline import InputFormatError, run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pulsepipe", description="Run a reproducible data-quality batch.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run", help="ingest, validate, deduplicate, and load a batch")
    run.add_argument("--input", required=True, help="CSV or JSON/JSONL input path")
    run.add_argument("--output-dir", default="output", help="directory for DuckDB and reports")
    run.add_argument("--batch-id", help="stable batch identifier; defaults to an input-content hash")
    run.add_argument("--contract", help="optional JSON file overriding built-in order-event validation rules")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        report = run_pipeline(args.input, args.output_dir, args.batch_id, args.contract)
    except (InputFormatError, ValueError, OSError) as exc:
        print(f"pulsepipe: error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
