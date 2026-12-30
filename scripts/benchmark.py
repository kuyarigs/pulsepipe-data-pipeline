"""Run a reproducible synthetic PulsePipe throughput benchmark.

Usage:
    python scripts/benchmark.py --records 100000
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import tempfile
from datetime import date
from pathlib import Path

from pulsepipe.pipeline import run_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=int, default=100_000)
    args = parser.parse_args()
    if not 1 <= args.records <= 2_000_000:
        parser.error("--records must be between 1 and 2,000,000")

    with tempfile.TemporaryDirectory(prefix="pulsepipe-benchmark-") as temporary:
        root = Path(temporary)
        source = root / "benchmark.csv"
        with source.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                ["record_id", "customer_id", "event_date", "amount", "currency", "source"]
            )
            for index in range(args.records):
                writer.writerow(
                    [
                        f"order-{index:09d}",
                        f"customer-{index % 10000:05d}",
                        date(2026, 1, 1).isoformat(),
                        f"{(index % 100000) / 100:.2f}",
                        "PHP",
                        "benchmark",
                    ]
                )

        report = run_pipeline(source, root / "output", batch_id="benchmark-run")
        result = {
            "benchmark": "pulsepipe-synthetic-csv",
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "requested_records": args.records,
            "accepted_records": report["accepted_records"],
            "quarantined_records": report["quarantined_records"],
            "execution_metrics": report["execution_metrics"],
            "note": "Synthetic local benchmark; compare only under similar hardware and runtime conditions.",
        }
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
