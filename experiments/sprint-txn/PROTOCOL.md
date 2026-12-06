# Transaction Experiment Protocol (Zero-Budget Sprint, Assignment 2)

Preregistered before the run, 2026-12-06. Issue:
https://github.com/RosarioM123/world-workstate-infrastructure/issues/35

## Question

Under crashes, timeouts, retries, and duplicate requests, does a
durable transaction lifecycle with idempotency keys and reconciliation
reduce duplicate external actions and improve recovery correctness,
compared with a naive agent that simply retries?

## Environment

A simulated external system (a local test double) backed by its own
SQLite file with two tables: `effects` (one row per real side effect)
and `receipts` (keyed by idempotency key). The double cooperates the
way a well-built real API does: presenting the same idempotency key
twice returns the original receipt and applies no second effect. This
cooperation is a stated precondition of the WORLD arm's guarantee, not
a hidden favor: the naive arm is free to use the same double and fails
only because it presents a fresh key on every attempt, which is what
retry-without-idempotency means.

Everything is simulated and local. No real external system, no real
model, no real action is involved. Results describe this simulation
only.

## Arms

- **WORLD arm.** Each scenario: propose, authorize, begin execution
  (obtaining the transaction idempotency key), call the double with
  that key. On timeout or crash, reconcile against the double's
  receipt record before doing anything else: receipt found means
  record the observation from the receipt; definitive absence means
  return to authorized and execute again with the same key. Then
  verify (receipt amount equals intended amount) and commit.
- **Naive arm.** The agent keeps only an in-memory note. It calls the
  double with a fresh random key per attempt. On timeout or crash it
  retries blindly, up to 3 attempts. It never reconciles.

## Fault model (seeded, identical scenario stream for both arms)

Per scenario, drawn from `random.Random(MASTER_SEED + i)`:

- `none` (0.30): the call succeeds cleanly.
- `timeout_after_effect` (0.30): the double applies the effect and
  records the receipt, then the caller sees a timeout.
- `crash_after_effect` (0.20): the double applies the effect, then the
  agent process "crashes" (its in-memory state is discarded) before
  learning the outcome.
- `timeout_no_effect` (0.20): the caller sees a timeout and no effect
  was applied.

Faults are injected on the first attempt only; a retry runs clean.
This models transient faults, not a permanently broken service.

## Scenarios

Implementation note added during the first probe run, before the full
run: the WORLD arm uses a fresh World per batch of 100 scenarios. The
ledger stores a full document snapshot per version, so a single world
holding all 10,000 transactions grows quadratically (a 1,000-scenario
probe filled the 512 MB /tmp with snapshot history). Batching keeps
each world at a realistic working size; the protocol, fault stream,
and metrics are unchanged, and latencies are reported per scenario
across all batches.

10,000 scenarios per arm, scenario indices 0..9999, MASTER_SEED
20261206. Plus a concurrency batch for the WORLD arm: 200 scenarios
where two executor threads race `begin_execution` on the same
transaction against a clean call; a duplicate effect there would mean
the concurrency control failed.

## Metrics (both arms, measured, not estimated)

- `duplicate_actions`: total effects beyond the first, summed over
  scenarios (each scenario intends exactly one action).
- `duplicate_scenario_rate`: share of scenarios ending with more than
  one effect.
- `recovery_correct_rate`: share of fault scenarios resolved
  correctly. WORLD arm: final status committed, exactly one effect,
  receipt verified. Naive arm: exactly one effect (the naive agent has
  no verification, so correctness is judged on effects alone, which
  favors the naive arm).
- `lost_action_rate`: share of scenarios ending with zero effects
  (the intended action never happened).
- `mean_latency_ms`: wall time per scenario, mean over the arm.

## Predictions (registered before running)

- WORLD duplicate_scenario_rate: 0. Naive: approximately the share of
  timeout_after_effect plus crash_after_effect scenarios (0.50 of all
  scenarios, 5/7 of fault scenarios), because every blind retry after
  an effected-but-unseen call duplicates.
- WORLD recovery_correct_rate: 1.0 on fault scenarios. Any miss is a
  bug in the lifecycle or the harness and will be reported as such.
- WORLD mean latency will exceed naive latency (more durable writes);
  the size of the gap is a measured result, not a target.
