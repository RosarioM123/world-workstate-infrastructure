"""Compare bench_core.py JSON output against the recorded baseline.

Fails (exit 1) when any metric exceeds baseline * tolerance, or when a
measured size or metric has no baseline entry, so a renamed metric can
never silently pass. Smaller is better for every metric. The tolerance
is deliberately generous (default 3x, from baseline.json): shared CI
runners vary run to run, so only a real regression trips the gate.

Usage:
  .venv/bin/python experiments/perf/bench_core.py --sizes 1000,5000 --json > /tmp/bench.jsonl
  .venv/bin/python experiments/perf/check_regression.py /tmp/bench.jsonl
  .venv/bin/python experiments/perf/check_regression.py --baseline experiments/perf/baseline.json --tolerance 2.0 /tmp/bench.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_BASELINE = HERE / "baseline.json"


def compare(baseline: dict, rows: list[dict], tolerance: float) -> list[str]:
    """Return breach messages; empty means within tolerance."""
    breaches: list[str] = []
    sizes = baseline.get("sizes", {})
    for row in rows:
        n = row.get("rows")
        expected = sizes.get(str(n))
        if expected is None:
            breaches.append(f"rows={n}: no baseline entry")
            continue
        for metric, base in expected.items():
            if metric not in row:
                breaches.append(f"rows={n}: missing metric {metric}")
                continue
            measured = row[metric]
            limit = base * tolerance
            if measured > limit:
                breaches.append(
                    f"rows={n}: {metric} {measured:.4g} exceeds "
                    f"baseline {base:.4g} x {tolerance} = {limit:.4g}"
                )
    return breaches


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bench_jsonl", help="JSON-lines output of bench_core.py --json")
    ap.add_argument("--baseline", default=str(DEFAULT_BASELINE))
    ap.add_argument("--tolerance", type=float, default=None)
    args = ap.parse_args(argv)
    baseline = json.loads(Path(args.baseline).read_text())
    tolerance = (
        args.tolerance if args.tolerance is not None else float(baseline["tolerance"])
    )
    rows = [
        json.loads(line)
        for line in Path(args.bench_jsonl).read_text().splitlines()
        if line.strip()
    ]
    breaches = compare(baseline, rows, tolerance)
    for row in rows:
        print(
            f"rows={row['rows']}: checked {len(baseline['sizes'].get(str(row['rows']), {}))} metrics"
        )
    if breaches:
        for breach in breaches:
            print(f"REGRESSION: {breach}")
        return 1
    print(f"OK: all metrics within {tolerance}x of baseline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
