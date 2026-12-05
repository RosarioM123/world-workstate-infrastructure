"""Prompt 8 handoff type validation tests.

The handoff dataclasses are the cross-model contract: a malformed
packet should fail at construction with a clear type error, not be
silently reinterpreted. ``Task.from_dict`` used to coerce every field
with ``str()`` (an int id became a string id) and iterate a bare
string ``depends_on`` character by character.
"""

import pytest

from world.handoff import Assumption, Decision, Evidence, Task


def test_task_rejects_non_string_id_and_title():
    with pytest.raises(TypeError, match="id must be a string"):
        Task(title="x", id=3)
    with pytest.raises(TypeError, match="title must be a string"):
        Task(title=None)


def test_task_rejects_bare_string_depends_and_serves():
    with pytest.raises(TypeError, match="depends_on must be a list or tuple"):
        Task(title="x", depends_on="t0")
    with pytest.raises(TypeError, match="serves must be a list or tuple"):
        Task(title="x", serves="d1")


def test_task_rejects_non_string_depends_and_serves_entries():
    with pytest.raises(TypeError, match="depends_on entries must be strings"):
        Task(title="x", depends_on=[1])
    with pytest.raises(TypeError, match="serves entries must be strings"):
        Task(title="x", serves=[None])


def test_task_rejects_non_string_owner_and_parent():
    with pytest.raises(TypeError, match="owner must be a string"):
        Task(title="x", owner=3)
    with pytest.raises(TypeError, match="parent_id must be a string or None"):
        Task(title="x", parent_id=3)


def test_task_accepts_tuple_depends_and_serves():
    task = Task(title="x", depends_on=("t0",), serves=("d1",))
    assert task.depends_on == ["t0"]
    assert task.serves == ["d1"]


def test_task_from_dict_rejects_coerced_and_bare_string_fields():
    with pytest.raises(TypeError, match="id must be a string"):
        Task.from_dict({"title": "x", "id": 3})
    with pytest.raises(TypeError, match="depends_on must be a list or tuple"):
        Task.from_dict({"title": "x", "depends_on": "t0"})
    with pytest.raises(TypeError, match="title must be a string"):
        Task.from_dict({"title": None})


def test_decision_rejects_non_string_fields():
    with pytest.raises(TypeError, match="text must be a string"):
        Decision(text=3)
    with pytest.raises(TypeError, match="evidence_ids must be a list or tuple"):
        Decision(text="x", evidence_ids="e1")
    with pytest.raises(TypeError, match="supersedes must be a string or None"):
        Decision(text="x", supersedes=3)
    with pytest.raises(TypeError, match="id must be a string"):
        Decision.from_dict({"text": "x", "id": 3})


def test_evidence_rejects_non_string_fields():
    with pytest.raises(TypeError, match="claim must be a string"):
        Evidence(claim=None)
    with pytest.raises(TypeError, match="kind must be a string"):
        Evidence.from_dict({"claim": "x", "kind": 3})


def test_assumption_rejects_non_string_fields():
    with pytest.raises(TypeError, match="text must be a string"):
        Assumption(text=3)
    with pytest.raises(TypeError, match="validated_by must be a string or None"):
        Assumption(text="x", validated_by=3)
    with pytest.raises(TypeError, match="confidence must be a string"):
        Assumption.from_dict({"text": "x", "confidence": 3})
