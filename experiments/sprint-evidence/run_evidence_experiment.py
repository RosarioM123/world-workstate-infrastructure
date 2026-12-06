"""Evidence experiment runner (Zero-Budget Sprint, Assignment 3).

Generates synthetic causal graphs at increasing sizes, challenges
sampled evidence items, and compares WORLD's impact propagation
against an independent ground-truth closure computed from the
generator's own recorded edges. Measures correctness, runtime, and
memory. Protocol: PROTOCOL.md. Results: results/run-2026-12-06.json.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "src"))

from world.handoff import AgentState, Claim, Decision, Evidence, Task
from world.impact import (
    challenge_evidence,
    dependency_graph,
    impact_of_evidence,
)

MASTER_SEED = 20261206
SIZES = [100, 500, 1000, 2500, 5000]
SAMPLES = 20


def generate(n_evidence: int, seed: int):
    """Build a state plus the generator's own edge record."""
    rng = random.Random(seed)
    edges: dict[str, set[str]] = {}

    def add(dependency: str, dependent: str) -> None:
        edges.setdefault(dependency, set()).add(dependent)

    evidence = [
        Evidence(claim=f"evidence text {i}", id=f"ev{i}", source=f"src{i}")
        for i in range(n_evidence)
    ]
    claims = []
    n_claims = n_evidence // 2
    for i in range(n_claims):
        cited = rng.sample(evidence, rng.randint(1, 3))
        claim = Claim(
            text=f"claim {i}",
            id=f"c{i}",
            evidence_ids=[e.id for e in cited],
        )
        claims.append(claim)
        for e in cited:
            add(e.id, claim.id)
    decisions = []
    n_decisions = n_evidence // 4
    for i in range(n_decisions):
        cited_claims = rng.sample(claims, rng.randint(1, 2))
        decision = Decision(
            text=f"decision {i}",
            id=f"d{i}",
            claim_ids=[c.id for c in cited_claims],
        )
        if rng.random() < 0.3:
            direct = rng.choice(evidence)
            decision.evidence_ids = [direct.id]
            add(direct.id, decision.id)
        decisions.append(decision)
        for c in cited_claims:
            add(c.id, decision.id)
    tasks: list[Task] = []
    served_pool: list[Decision | Claim] = [*decisions, *claims]
    n_tasks = n_evidence // 4
    for i in range(n_tasks):
        served = rng.choice(served_pool)
        task = Task(title=f"task {i}", id=f"t{i}", serves=[served.id])
        add(served.id, task.id)
        if tasks and rng.random() < 0.2:
            parent = rng.choice(tasks)
            task.depends_on = [parent.id]
            add(parent.id, task.id)
        tasks.append(task)
    state = AgentState(
        objective="synthetic evidence graph",
        evidence=evidence,
        claims=claims,
        decisions=decisions,
        tasks=tasks,
    )
    return state, edges


def ground_truth_closure(edges: dict[str, set[str]], start: str) -> set[str]:
    reached: set[str] = set()
    stack = [start]
    while stack:
        current = stack.pop()
        for dependent in edges.get(current, ()):
            if dependent not in reached:
                reached.add(dependent)
                stack.append(dependent)
    return reached


def impact_id_set(report: dict) -> set[str]:
    ids: set[str] = set()
    for section in ("claims", "decisions", "assumptions", "tasks"):
        ids.update(item.id for item in report[section])
    return ids


def run_size(n_evidence: int) -> dict:
    seed = MASTER_SEED + n_evidence
    tracemalloc.start()
    t0 = time.perf_counter()
    state, edges = generate(n_evidence, seed)
    build_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    graph = dependency_graph(state)
    graph_s = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    rng = random.Random(seed + 1)
    sampled = rng.sample(state.evidence, min(SAMPLES, len(state.evidence)))
    mismatches: list[dict] = []
    impact_times: list[float] = []
    challenge_times: list[float] = []
    challenge_failures: list[str] = []
    for ev in sampled:
        truth = ground_truth_closure(edges, ev.id)
        t0 = time.perf_counter()
        report = impact_of_evidence(state, ev.id)
        impact_times.append((time.perf_counter() - t0) * 1000.0)
        got = impact_id_set(report)
        if got != truth:
            mismatches.append(
                {
                    "evidence": ev.id,
                    "missing": sorted(truth - got)[:10],
                    "extra": sorted(got - truth)[:10],
                }
            )
        challenge = Evidence(
            claim=f"contradiction of {ev.id}",
            id=f"ch-{ev.id}",
            stance="contradicts",
        )
        t0 = time.perf_counter()
        new_state, ch_report = challenge_evidence(state, ev.id, challenge=challenge)
        challenge_times.append((time.perf_counter() - t0) * 1000.0)
        if impact_id_set(ch_report) != truth:
            challenge_failures.append(f"{ev.id}: impact report mismatch")
        original = next(e for e in new_state.evidence if e.id == ev.id)
        if original.claim != ev.claim or original.source != ev.source:
            challenge_failures.append(f"{ev.id}: original evidence mutated")
        for claim in new_state.claims:
            if claim.id in truth and claim.status == "asserted":
                challenge_failures.append(
                    f"{ev.id}: claim {claim.id} left silently asserted"
                )
    entities = (
        len(state.evidence)
        + len(state.claims)
        + len(state.decisions)
        + len(state.tasks)
    )
    return {
        "evidence_count": n_evidence,
        "entities": entities,
        "graph_edges": sum(len(v) for v in graph.values()),
        "sampled_challenges": len(sampled),
        "impact_mismatches": mismatches,
        "challenge_failures": challenge_failures,
        "build_s": build_s,
        "dependency_graph_s": graph_s,
        "impact_mean_ms": statistics.fmean(impact_times),
        "challenge_mean_ms": statistics.fmean(challenge_times),
        "peak_memory_mb": peak / (1024 * 1024),
    }


def main() -> int:
    results: dict[str, Any] = {
        "experiment": "sprint-evidence",
        "simulated": True,
        "master_seed": MASTER_SEED,
        "date": "2026-12-06",
        "sizes": [],
    }
    for size in SIZES:
        row = run_size(size)
        results["sizes"].append(row)
        print(json.dumps(row, indent=2))
    out = HERE / "results" / "run-2026-12-06.json"
    out.write_text(json.dumps(results, indent=2) + "\n")
    print(f"results written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
