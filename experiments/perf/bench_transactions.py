"""Measure receipt-store and reconciliation costs (Bet 1, O1).

Local yardstick only: shared-CPU VM numbers, not a published claim.
Run: .venv/bin/python experiments/perf/bench_transactions.py
"""

from __future__ import annotations

import statistics
import tempfile
import time
from pathlib import Path

from world import World
from world import transactions as tx
from world.receipts import InMemoryReceiptStore, SqliteReceiptStore


def _median_ms(fn, repeats=5):
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000)
    return statistics.median(samples)


def main() -> None:
    n = 1000
    memory = InMemoryReceiptStore()
    counter = iter(range(10**9))

    def record_memory():
        i = next(counter)
        memory.record({"idempotency_key": f"k-{i}", "status": "done", "n": i})

    print(
        f"memory record x{n}: {_median_ms(lambda: [record_memory() for _ in range(n)]):.1f} ms"
    )
    print(
        f"memory get x{n}: {_median_ms(lambda: [memory.get('k-1') for _ in range(n)]):.1f} ms"
    )

    with tempfile.TemporaryDirectory() as tmp:
        sqlite_store = SqliteReceiptStore(Path(tmp) / "receipts.db")
        counter2 = iter(range(10**9))

        def record_sqlite():
            i = next(counter2)
            sqlite_store.record({"idempotency_key": f"k-{i}", "status": "done", "n": i})

        print(
            f"sqlite record x{n}: {_median_ms(lambda: [record_sqlite() for _ in range(n)]):.1f} ms"
        )
        print(
            f"sqlite get x{n}: {_median_ms(lambda: [sqlite_store.get('k-1') for _ in range(n)]):.1f} ms"
        )
        sqlite_store.close()

        world = World("bench-tx", dir=Path(tmp))
        for i in range(100):
            tx.propose(world, f"t-{i}", "pay", {"amount": i}, actor="bench")
            tx.authorize(world, f"t-{i}", actor="bench")
            tx.begin_execution(world, f"t-{i}", actor="bench")
        start = time.perf_counter()
        report = tx.reconcile_all(world, lambda key: None, actor="bench")
        elapsed = (time.perf_counter() - start) * 1000
        print(
            f"reconcile_all 100 executing (absent): {elapsed:.1f} ms, retryable={len(report['retryable'])}"
        )


if __name__ == "__main__":
    main()
