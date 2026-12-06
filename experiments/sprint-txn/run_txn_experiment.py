"""Transaction experiment runner (Zero-Budget Sprint, Assignment 2).

Runs the preregistered protocol in PROTOCOL.md: 10,000 seeded failure
scenarios against both the WORLD transaction lifecycle and a naive
retry baseline, plus a 200-scenario concurrency batch for the WORLD
arm. Writes measured results to results/run-2026-12-06.json and
prints a summary. Simulated throughout; no real external action and
no real model is involved.

Usage: .venv/bin/python experiments/sprint-txn/run_txn_experiment.py
"""

from __future__ import annotations

import json
import os
import random
import shutil
import statistics
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(HERE))

from double import (
    FAULT_CRASH_AFTER,
    FAULT_NONE,
    FAULT_TIMEOUT_AFTER,
    FAULT_TIMEOUT_NO_EFFECT,
    AgentCrash,
    CallTimeout,
    SimulatedExternalSystem,
)

from world import World
from world import transactions as tx

MASTER_SEED = 20261206
SCENARIOS = int(os.environ.get("SPRINT_TXN_SCENARIOS", "10000"))
CONCURRENCY_SCENARIOS = int(os.environ.get("SPRINT_TXN_CONCURRENCY", "200"))
AMOUNT = 10

FAULTS = (
    [FAULT_NONE] * 30
    + [FAULT_TIMEOUT_AFTER] * 30
    + [FAULT_CRASH_AFTER] * 20
    + [FAULT_TIMEOUT_NO_EFFECT] * 20
)


def fault_for(index: int) -> str:
    return random.Random(MASTER_SEED + index).choice(FAULTS)


BATCH = 100


def run_world_arm(base: Path) -> dict:
    # A fresh World per batch of scenarios. The ledger stores a full
    # document snapshot per version, so one world holding all 10,000
    # transactions would grow quadratically and measure snapshot size
    # instead of the protocol. Batches of 100 keep each world at a
    # realistic working size; the protocol under test is unchanged.
    duplicates = 0
    dup_scenarios = 0
    lost = 0
    fault_total = 0
    fault_correct = 0
    latencies: list[float] = []
    for batch_start in range(0, SCENARIOS, BATCH):
        batch_dir = base / f"world-batch-{batch_start}"
        batch_dir.mkdir(parents=True, exist_ok=True)
        arm = _run_world_batch(
            batch_dir, batch_start, min(batch_start + BATCH, SCENARIOS)
        )
        # Batch databases are deleted as soon as their metrics are
        # aggregated: 100 retained batch ledgers would need over a
        # gigabyte of snapshot history, which says nothing about the
        # protocol and overflows a small /tmp.
        shutil.rmtree(batch_dir)
        duplicates += arm["duplicate_actions"]
        dup_scenarios += arm["duplicate_scenarios"]
        lost += arm["lost_actions"]
        fault_total += arm["fault_scenarios"]
        fault_correct += arm["fault_correct"]
        latencies.extend(arm["latencies"])
    return {
        "arm": "world",
        "scenarios": SCENARIOS,
        "duplicate_actions": duplicates,
        "duplicate_scenario_rate": dup_scenarios / SCENARIOS,
        "lost_actions": lost,
        "lost_action_rate": lost / SCENARIOS,
        "fault_scenarios": fault_total,
        "recovery_correct_rate": fault_correct / fault_total,
        "mean_latency_ms": statistics.fmean(latencies),
        "median_latency_ms": statistics.median(latencies),
    }


def _run_world_batch(base: Path, start_i: int, end_i: int) -> dict:
    world = World("sprint-txn-world", dir=base)
    double = SimulatedExternalSystem(base / "world-double.db")
    duplicates = 0
    dup_scenarios = 0
    lost = 0
    fault_total = 0
    fault_correct = 0
    latencies: list[float] = []
    try:
        for i in range(start_i, end_i):
            fault = fault_for(i)
            tx_id = f"w{i}"
            start = time.perf_counter()
            before = double.effect_count()
            tx.propose(world, tx_id, "charge", {"amount": AMOUNT}, actor="agent-a")
            tx.authorize(world, tx_id, actor="agent-a")
            key = tx.begin_execution(world, tx_id, actor="agent-a")
            try:
                receipt = double.execute(key, AMOUNT, fault)
                tx.record_observation(world, tx_id, receipt, actor="agent-a")
            except (CallTimeout, AgentCrash):
                outcome = tx.reconcile(world, tx_id, double.lookup, actor="agent-b")
                if outcome == "observed":
                    pass  # receipt already recorded by reconciliation
                elif outcome == "retryable":
                    key = tx.begin_execution(world, tx_id, actor="agent-b")
                    receipt = double.execute(key, AMOUNT, FAULT_NONE)
                    tx.record_observation(world, tx_id, receipt, actor="agent-b")
                else:
                    raise RuntimeError(f"scenario {i}: reconcile -> {outcome}")
            out = tx.verify(
                world,
                tx_id,
                lambda r, p: r["amount"] == p["amount"],
                actor="agent-b",
            )
            if out["status"] == tx.VERIFIED:
                tx.commit(world, tx_id, actor="agent-b")
            effects = double.effect_count() - before
            latencies.append((time.perf_counter() - start) * 1000.0)
            if effects > 1:
                duplicates += effects - 1
                dup_scenarios += 1
            if effects == 0:
                lost += 1
            if fault != FAULT_NONE:
                fault_total += 1
                final = tx.get_transaction(world, tx_id)
                if (
                    final["status"] == tx.COMMITTED
                    and effects == 1
                    and final["receipt"] is not None
                ):
                    fault_correct += 1
    finally:
        double.close()
    return {
        "duplicate_actions": duplicates,
        "duplicate_scenarios": dup_scenarios,
        "lost_actions": lost,
        "fault_scenarios": fault_total,
        "fault_correct": fault_correct,
        "latencies": latencies,
    }


def run_naive_arm(base: Path) -> dict:
    double = SimulatedExternalSystem(base / "naive-double.db")
    duplicates = 0
    dup_scenarios = 0
    lost = 0
    fault_total = 0
    fault_correct = 0
    latencies: list[float] = []
    try:
        for i in range(SCENARIOS):
            fault = fault_for(i)
            start = time.perf_counter()
            before = double.effect_count()
            done = False
            for attempt in range(3):
                key = f"naive-{uuid.uuid4().hex}"
                try:
                    double.execute(key, AMOUNT, fault if attempt == 0 else FAULT_NONE)
                    done = True
                    break
                except (CallTimeout, AgentCrash):
                    continue  # blind retry with a fresh key, no record kept
            effects = double.effect_count() - before
            latencies.append((time.perf_counter() - start) * 1000.0)
            if effects > 1:
                duplicates += effects - 1
                dup_scenarios += 1
            if effects == 0:
                lost += 1
            if fault != FAULT_NONE:
                fault_total += 1
                if effects == 1 and done:
                    fault_correct += 1
    finally:
        double.close()
    return {
        "arm": "naive",
        "scenarios": SCENARIOS,
        "duplicate_actions": duplicates,
        "duplicate_scenario_rate": dup_scenarios / SCENARIOS,
        "lost_actions": lost,
        "lost_action_rate": lost / SCENARIOS,
        "fault_scenarios": fault_total,
        "recovery_correct_rate": fault_correct / fault_total,
        "mean_latency_ms": statistics.fmean(latencies),
        "median_latency_ms": statistics.median(latencies),
    }


def run_concurrency_batch(base: Path) -> dict:
    world = World("sprint-txn-race", dir=base)
    double = SimulatedExternalSystem(base / "race-double.db")
    duplicates = 0
    try:
        for i in range(CONCURRENCY_SCENARIOS):
            tx_id = f"c{i}"
            before = double.effect_count()
            tx.propose(world, tx_id, "charge", {"amount": AMOUNT}, actor="agent-a")
            tx.authorize(world, tx_id, actor="agent-a")
            keys: list[str] = []
            errors: list[Exception] = []

            def worker(tx_id=tx_id, keys=keys, errors=errors) -> None:
                try:
                    k = tx.begin_execution(world, tx_id, actor="agent-x")
                except tx.TransactionError:
                    return
                except Exception as e:  # noqa: BLE001 - re-raised below
                    errors.append(e)
                    return
                keys.append(k)
                try:
                    double.execute(k, AMOUNT, FAULT_NONE)
                except Exception as e:  # noqa: BLE001 - re-raised below
                    errors.append(e)

            threads = [threading.Thread(target=worker) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            if errors:
                raise RuntimeError(f"concurrency scenario {i} failed: {errors!r}")
            if len(keys) != 1:
                raise RuntimeError(
                    f"concurrency scenario {i}: {len(keys)} executors won"
                )
            effects = double.effect_count() - before
            if effects > 1:
                duplicates += effects - 1
    finally:
        double.close()
    return {
        "arm": "world-concurrency",
        "scenarios": CONCURRENCY_SCENARIOS,
        "duplicate_actions": duplicates,
    }


def main() -> int:
    results: dict = {
        "experiment": "sprint-txn",
        "simulated": True,
        "master_seed": MASTER_SEED,
        "date": "2026-12-06",
        "arms": [],
    }
    with tempfile.TemporaryDirectory(prefix="sprint-txn-") as tmp:
        base = Path(tmp)
        for runner in (run_world_arm, run_naive_arm, run_concurrency_batch):
            arm = runner(base)
            results["arms"].append(arm)
            print(json.dumps(arm, indent=2))
    out = HERE / "results" / "run-2026-12-06.json"
    out.write_text(json.dumps(results, indent=2) + "\n")
    print(f"results written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
