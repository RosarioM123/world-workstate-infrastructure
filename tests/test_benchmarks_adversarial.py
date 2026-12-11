"""Benchmark scoring edge cases: empty sets, drift, bad inputs."""

import pytest

from world.benchmarks import score_drift, score_handoff, score_recovery


def test_drift_identical_sets_is_zero():
    score = score_drift({"a", "b"}, {"a", "b"})
    assert score["drift"] == 0.0
    assert score["added"] == [] and score["removed"] == []


def test_drift_disjoint_sets_is_one():
    score = score_drift({"a"}, {"b"})
    assert score["drift"] == 1.0
    assert score["added"] == ["b"] and score["removed"] == ["a"]


def test_drift_empty_sets_is_zero_not_division_error():
    assert score_drift(set(), set())["drift"] == 0.0


def test_handoff_names_hallucinated_and_lost():
    score = score_handoff({"d1", "d2"}, {"d1", "invented"})
    assert score["hallucinated"] == ["invented"]
    assert score["lost"] == ["d2"]


def test_recovery_negative_duplicates_rejected():
    with pytest.raises(ValueError):
        score_recovery(completed=set(), expected={"a"}, duplicates=-1)


def test_recovery_score_floors_at_zero():
    score = score_recovery(completed={"a"}, expected={"a"}, duplicates=5)
    assert score["score"] == 0.0
