"""Benchmark dataset design: schema, seed tasks, deterministic scoring.

These pin the preregistered design only. No model has run these
tasks; scores here are arithmetic on supplied id sets, labeled
simulated wherever reported.
"""

import pytest

from world.benchmarks import (
    ARMS,
    Bench,
    BenchTask,
    score_evidence,
    score_handoff,
    score_recovery,
    seed_tasks,
    validate_dataset,
)


def test_seed_tasks_cover_all_four_benches():
    tasks = seed_tasks()
    assert {task.bench for task in tasks} == set(Bench)
    assert len(tasks) >= 12


def test_seed_tasks_are_valid_and_unique():
    tasks = seed_tasks()
    assert validate_dataset(tasks) == []
    assert len({task.task_id for task in tasks}) == len(tasks)


def test_seed_tasks_span_multiple_domains():
    domains = {task.domain for task in seed_tasks()}
    assert {"research", "finance", "software"} <= domains


def test_validate_dataset_flags_duplicate_ids():
    task = seed_tasks()[0]
    problems = validate_dataset([task, task])
    assert any("duplicate" in problem for problem in problems)


def test_empty_stages_rejected_at_construction():
    # Stricter since Day 30 16:00: an invalid task cannot be
    # constructed at all, instead of only being flagged later by
    # validate_dataset.
    with pytest.raises(ValueError):
        BenchTask(
            task_id="x-1",
            bench=Bench.HANDOFF,
            domain="research",
            prompt="do a thing",
            stages=(),
            ground_truth={},
            failure_injection="none",
        )


def test_arms_include_fair_baselines_not_only_world():
    assert "world" in ARMS
    for baseline in ("full_history", "summary", "structured_state"):
        assert baseline in ARMS


def test_handoff_score_perfect_and_empty():
    perfect = score_handoff({"d1", "d2"}, {"d1", "d2"})
    assert perfect["f1"] == 1.0
    empty = score_handoff({"d1"}, set())
    assert empty["recall"] == 0.0 and empty["f1"] == 0.0


def test_handoff_score_penalizes_hallucinated_decisions():
    score = score_handoff({"d1"}, {"d1", "invented"})
    assert score["precision"] == 0.5
    assert score["recall"] == 1.0


def test_recovery_score_penalizes_duplicate_execution():
    clean = score_recovery(completed={"a", "b"}, expected={"a", "b"}, duplicates=0)
    dup = score_recovery(completed={"a", "b"}, expected={"a", "b"}, duplicates=1)
    assert clean["score"] == 1.0
    assert dup["score"] < clean["score"]


def test_evidence_score_counts_unsupported_citations():
    score = score_evidence(cited={"e1", "e2"}, supported={"e1"})
    assert score["precision"] == 0.5
    assert score["unsupported"] == ["e2"]
