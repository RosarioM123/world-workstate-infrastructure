"""Core primitive micro-benchmarks (Prompt 8, performance factor).

Measures the operations whose cost grows with chain length or state
size: append, verify, state read, history, merkle root, inclusion
proof, blame (worst case: the path was set in the first version and
never changed again, so the walk parses every snapshot), and
checkpoint/resume. Numbers are wall-clock medians of repeated runs
on whatever machine executes the script; they are a local yardstick
for before/after comparisons, not a published performance claim.

Usage: .venv/bin/python experiments/perf/bench_core.py [--sizes 1000,5000,20000]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from world import World


def _doc(i: int) -> dict:
    # A realistic small research-style document, about 1.5 KB canonical.
    return {
        "objective": "evaluate a battery supplier for a small factory",
        "counter": i,
        "items": [
            {"name": f"supplier-{j}", "cost": 8 + j, "days": 5 + j, "note": "x" * 40}
            for j in range(8)
        ],
        "memo": "diligence notes " * 20,
    }


def _median(fn, repeats: int) -> float:
    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        times.append(time.perf_counter() - t0)
    return statistics.median(times)


def bench_size(n: int, tmp: Path) -> dict[str, float]:
    w = World(f"bench-{n}", dir=tmp)
    # Build the chain in batches; per-item judgment is identical to
    # sequential update() calls, only the transaction is shared.
    remaining = n
    i = 0
    while remaining > 0:
        chunk = min(500, remaining)
        w.update_many([_doc(i + k) for k in range(chunk)], actor="bench")
        i += chunk
        remaining -= chunk
    out: dict[str, float] = {}
    out["append_ms"] = _median(lambda: w.update(_doc(10**9), actor="bench"), 15) * 1000
    out["verify_s"] = _median(w.verify, 3)
    out["state_ms"] = _median(w.state, 15) * 1000
    out["history_s"] = _median(w.history, 3)
    out["merkle_root_s"] = _median(w.merkle_root, 3)
    tip = w.version
    out["inclusion_proof_ms"] = _median(lambda: w.inclusion_proof(tip), 5) * 1000
    # blame worst case: "objective" was set in version 1 and never
    # changes value, so the walk parses every snapshot before giving up.
    out["blame_worst_s"] = _median(lambda: w.blame("objective"), 3)
    w.checkpoint("bench-cp")
    out["resume_ms"] = _median(lambda: w.resume("bench-cp"), 5) * 1000
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="1000,5000,20000")
    ap.add_argument(
        "--json",
        action="store_true",
        help="print one JSON object per size row instead of the human table",
    )
    args = ap.parse_args()
    sizes = [int(s) for s in args.sizes.split(",")]
    if not args.json:
        print(f"python {sys.version.split()[0]}")
        doc_bytes = len(json.dumps(_doc(0), sort_keys=True, separators=(",", ":")))
        print(f"state doc: {doc_bytes} bytes canonical")
    with tempfile.TemporaryDirectory(prefix="world-bench-") as td:
        for n in sizes:
            r = bench_size(n, Path(td))
            if args.json:
                print(json.dumps({"rows": n, **r}, sort_keys=True))
                continue
            print(
                f"rows={n:>6} "
                f"append={r['append_ms']:8.2f} ms "
                f"verify={r['verify_s']:7.3f} s "
                f"state={r['state_ms']:7.2f} ms "
                f"history={r['history_s']:6.3f} s "
                f"merkle={r['merkle_root_s']:6.3f} s "
                f"proof={r['inclusion_proof_ms']:8.2f} ms "
                f"blame_worst={r['blame_worst_s']:6.3f} s "
                f"resume={r['resume_ms']:7.2f} ms"
            )


if __name__ == "__main__":
    main()
