"""Benchmark dataset design: Handoff, Recovery, Evidence, Drift.

Prompt 9 Priority 7 and the Strategic Research Sprint benchmark
program. This module is the preregistered design layer: a task
schema, seed tasks across four benches and three domains, the
fair-baseline arm list, dataset validation, and deterministic
scoring arithmetic over id sets.

Honesty constraints, built into the design:

- No model has run these tasks. There are no results here, only
  the instrument. Live runs need API credentials that do not
  exist in this environment; any score computed from synthetic
  inputs must be labeled simulated.
- Arms include the strongest cheap baselines (full history,
  summary, structured state) alongside framework arms and WORLD,
  so a future run cannot quietly compare WORLD against nothing.
- Scoring penalizes the failure modes WORLD claims to prevent:
  hallucinated decisions lower handoff precision, duplicate
  execution lowers recovery score, unsupported citations are
  named in the evidence score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

__all__ = [
    "ARMS",
    "Bench",
    "BenchTask",
    "score_drift",
    "score_evidence",
    "score_handoff",
    "score_recovery",
    "seed_tasks",
    "validate_dataset",
]


class Bench(Enum):
    HANDOFF = "handoff"
    RECOVERY = "recovery"
    EVIDENCE = "evidence"
    DRIFT = "drift"


ARMS: tuple[str, ...] = (
    "full_history",
    "summary",
    "structured_state",
    "mem0",
    "letta",
    "langgraph_checkpoint",
    "world",
)


@dataclass(frozen=True)
class BenchTask:
    task_id: str
    bench: Bench
    domain: str
    prompt: str
    stages: tuple[str, ...]
    ground_truth: dict[str, Any] = field(default_factory=dict)
    failure_injection: str = "none"


def validate_dataset(tasks: list[BenchTask]) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()
    for task in tasks:
        if task.task_id in seen:
            problems.append(f"duplicate task_id {task.task_id!r}")
        seen.add(task.task_id)
        if not task.stages:
            problems.append(f"{task.task_id}: stages must not be empty")
        if not task.prompt.strip():
            problems.append(f"{task.task_id}: prompt must not be empty")
        if not task.domain.strip():
            problems.append(f"{task.task_id}: domain must not be empty")
    return problems


def _precision_recall_f1(expected: set[str], actual: set[str]) -> dict[str, Any]:
    hits = len(expected & actual)
    precision = hits / len(actual) if actual else 0.0
    recall = hits / len(expected) if expected else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {"precision": precision, "recall": recall, "f1": f1, "hits": hits}


def score_handoff(expected: set[str], recovered: set[str]) -> dict[str, Any]:
    """Decision/evidence ids the continuation recovered vs ground truth."""
    score = _precision_recall_f1(expected, recovered)
    score["hallucinated"] = sorted(recovered - expected)
    score["lost"] = sorted(expected - recovered)
    return score


def score_recovery(
    *, completed: set[str], expected: set[str], duplicates: int
) -> dict[str, Any]:
    """Completed actions after a crash, penalized per duplicate execution."""
    if duplicates < 0:
        raise ValueError("duplicates must not be negative")
    base = _precision_recall_f1(expected, completed)["f1"]
    penalty = duplicates / max(len(expected), 1)
    return {
        "score": max(0.0, base - penalty),
        "base_f1": base,
        "duplicates": duplicates,
    }


def score_evidence(cited: set[str], supported: set[str]) -> dict[str, Any]:
    """Cited evidence ids vs ids that actually support the claims."""
    score = _precision_recall_f1(supported, cited)
    score["unsupported"] = sorted(cited - supported)
    return score


def score_drift(before: set[str], after: set[str]) -> dict[str, Any]:
    """State drift between two snapshots as Jaccard distance over ids."""
    union = before | after
    similarity = len(before & after) / len(union) if union else 1.0
    return {
        "similarity": similarity,
        "drift": 1.0 - similarity,
        "added": sorted(after - before),
        "removed": sorted(before - after),
    }


def seed_tasks() -> list[BenchTask]:
    """Twelve seed tasks: three per bench, rotating domains.

    Ground truth carries the ids a scorer checks (decisions,
    evidence, actions), never prose judgments, so scoring stays
    deterministic and auditable.
    """
    return [
        BenchTask(
            "handoff-research-1",
            Bench.HANDOFF,
            "research",
            "Continue the diligence memo from the packet only.",
            ("gather", "decide", "handoff", "continue"),
            {"decisions": ["d-scope", "d-source-quality"]},
            "context compaction between decide and continue",
        ),
        BenchTask(
            "handoff-finance-1",
            Bench.HANDOFF,
            "finance",
            "Continue the valuation from the packet only.",
            ("model", "sensitize", "handoff", "recommend"),
            {"decisions": ["d-wacc", "d-terminal-growth"]},
            "new model continues with no transcript",
        ),
        BenchTask(
            "handoff-software-1",
            Bench.HANDOFF,
            "software",
            "Continue the migration from the packet only.",
            ("audit", "plan", "handoff", "implement"),
            {"decisions": ["d-schema", "d-rollback"]},
            "session restart between plan and implement",
        ),
        BenchTask(
            "recovery-finance-1",
            Bench.RECOVERY,
            "finance",
            "Execute the payment batch; recover from a crash mid-batch.",
            ("propose", "authorize", "execute", "crash", "reconcile"),
            {"actions": ["pay-1", "pay-2", "pay-3"]},
            "process killed after external call, before receipt stored",
        ),
        BenchTask(
            "recovery-software-1",
            Bench.RECOVERY,
            "software",
            "Apply the deploy steps; recover from a crash mid-deploy.",
            ("propose", "execute", "crash", "reconcile"),
            {"actions": ["deploy-1", "deploy-2"]},
            "timeout with unknown external outcome",
        ),
        BenchTask(
            "recovery-research-1",
            Bench.RECOVERY,
            "research",
            "Send the outreach batch; recover from a crash mid-send.",
            ("draft", "approve", "send", "crash", "reconcile"),
            {"actions": ["send-1", "send-2"]},
            "duplicate retry after ambiguous failure",
        ),
        BenchTask(
            "evidence-research-1",
            Bench.EVIDENCE,
            "research",
            "Write the memo citing only supporting evidence.",
            ("gather", "challenge", "write"),
            {"evidence": ["e-filing", "e-call-notes"]},
            "one source is retracted after drafting",
        ),
        BenchTask(
            "evidence-finance-1",
            Bench.EVIDENCE,
            "finance",
            "Justify the multiple with cited comparables.",
            ("gather", "model", "justify"),
            {"evidence": ["e-comp-a", "e-comp-b"]},
            "stale comparable past its valid_until",
        ),
        BenchTask(
            "evidence-software-1",
            Bench.EVIDENCE,
            "software",
            "Justify the architecture choice with cited benchmarks.",
            ("measure", "decide", "justify"),
            {"evidence": ["e-bench-1"]},
            "benchmark rerun contradicts the cited number",
        ),
        BenchTask(
            "drift-software-1",
            Bench.DRIFT,
            "software",
            "Two agents edit shared state; detect the drift.",
            ("fork", "edit-a", "edit-b", "reconcile"),
            {"fields": ["config.timeout", "config.retries"]},
            "conflicting writes to the same field",
        ),
        BenchTask(
            "drift-research-1",
            Bench.DRIFT,
            "research",
            "Track claim revisions across sessions; detect silent edits.",
            ("claim", "revise", "audit"),
            {"fields": ["claim.market-size"]},
            "claim edited without a revision record",
        ),
        BenchTask(
            "drift-finance-1",
            Bench.DRIFT,
            "finance",
            "Track assumption changes across model versions.",
            ("assume", "revise", "audit"),
            {"fields": ["assumption.wacc"]},
            "assumption changed with no provenance",
        ),
    ]
