# Transaction Experiment Results (Zero-Budget Sprint, Assignment 2)

Run 2026-12-06, on this VM (Python 3.12.3). Protocol: PROTOCOL.md,
preregistered before the run. Raw results:
`results/run-2026-12-06.json`. Master seed 20261206. **Everything here
is simulated**: the external system is a local SQLite test double, the
agents are deterministic scripts, and no real action, model, or
service was involved.

## Measured results

| Metric | WORLD arm | Naive baseline |
|---|---|---|
| Scenarios | 10,000 | 10,000 |
| Fault scenarios (same seeded stream) | 6,974 | 6,974 |
| Duplicate actions | **0** | **4,964** |
| Duplicate scenario rate | **0.0** | **0.4964** |
| Lost actions | 0 | 0 |
| Recovery correct rate (fault scenarios) | **1.0** | **0.2882** |
| Mean latency per scenario | 11.64 ms | 0.21 ms |
| Median latency per scenario | 11.18 ms | 0.19 ms |

Concurrency batch (WORLD arm only): 200 scenarios, two executor
threads racing the same transaction, **0 duplicate actions**, exactly
one winning executor per scenario (asserted in the runner).

The preregistered predictions held: the naive duplicate rate (0.4964)
matches the predicted share of effected-but-unseen faults
(timeout_after_effect 0.30 plus crash_after_effect 0.20, realized
0.4964 under the seed stream), and WORLD recovery was correct on every
fault scenario. The cost is also as predicted: the WORLD arm is about
56x slower per scenario than the naive arm (11.64 ms vs 0.21 ms),
because every transition is a durable, hash-chained write. That is
the measured price of the guarantee in this environment, stated
rather than hidden.

## What this does and does not show

It shows that, against a cooperating external system (one that honors
idempotency keys and keeps a durable receipt record), a durable
transaction lifecycle with reconciliation eliminates the duplicate
actions that blind retry produces under timeouts and crashes, in this
simulation, at these fault rates.

It does not show anything about real external APIs. A system that
ignores idempotency keys or cannot be queried for receipts removes
the precondition, and no result here applies to it. Exactly-once
execution across arbitrary external systems is not claimed, here or
anywhere in WORLD. A receipt proves the double recorded an outcome;
it does not prove the outcome is true in the world.

## Failures encountered while building the experiment

Two real failures, both in the harness, both instructive:

1. The first concurrency probe silently counted a thread error as
   success: the double's SQLite connection was not thread-safe, a
   worker thread died inside `execute`, and the batch reported 0
   duplicates for the wrong reason. Fixed by making the double
   thread-safe with a lock and by making the runner fail loudly on
   any worker error or on a scenario with other than exactly one
   winning executor.
2. A single World holding all 10,000 transactions grows
   quadratically: the ledger stores a full document snapshot per
   version, and a 1,000-scenario probe filled the 512 MB /tmp
   (`database or disk is full`). The run therefore uses a fresh World
   per 100-scenario batch and deletes batch databases after
   aggregation. This is a genuine architectural finding about WORLD
   itself, recorded in the audit refresh: snapshot-per-version
   storage bounds how much history one world should carry, and a
   compaction or delta-storage design is future work, not a detail.

## Reproduce

```bash
.venv/bin/python experiments/sprint-txn/run_txn_experiment.py
```

Writes `results/run-2026-12-06.json`. Reduced runs for smoke tests:
`SPRINT_TXN_SCENARIOS=200 SPRINT_TXN_CONCURRENCY=20` (scenario stream
is a prefix of the full stream, same seeds).
