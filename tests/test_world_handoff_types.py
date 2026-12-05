"""Prompt 8 handoff type validation tests.

The handoff dataclasses are the cross-model contract: a malformed
packet should fail at construction with a clear type error, not be
silently reinterpreted. ``Task.from_dict`` used to coerce every field
with ``str()`` (an int id became a string id) and iterate a bare
string ``depends_on`` character by character.
"""

import pytest

from world.handoff import (
    AgentState,
    Assumption,
    Decision,
    Evidence,
    Task,
    project_state,
    revision_chain,
    validate_state,
)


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


def test_agent_state_rejects_non_string_objective_and_bad_sections():
    with pytest.raises(TypeError, match="objective must be a string"):
        AgentState(objective=3)
    with pytest.raises(TypeError, match="decisions entries must be Decision"):
        AgentState(objective="x", decisions=["nope"])
    with pytest.raises(TypeError, match="tasks entries must be Task"):
        AgentState(objective="x", tasks=[{"title": "x"}])
    with pytest.raises(TypeError, match="open_questions must be a list or tuple"):
        AgentState(objective="x", open_questions="why?")
    with pytest.raises(TypeError, match="next_actions entries must be strings"):
        AgentState(objective="x", next_actions=[1])


def test_agent_state_from_dict_rejects_bad_containers():
    with pytest.raises(TypeError, match="tasks must be a list or tuple"):
        AgentState.from_dict({"objective": "x", "tasks": "abc"})
    with pytest.raises(TypeError, match="objective must be a string"):
        AgentState.from_dict({"objective": 3})
    with pytest.raises(TypeError, match="open_questions entries must be strings"):
        AgentState.from_dict({"objective": "x", "open_questions": [1]})


def test_validate_state_rejects_non_agent_state():
    with pytest.raises(TypeError, match="state must be an AgentState"):
        validate_state(None)
    with pytest.raises(TypeError, match="state must be an AgentState"):
        validate_state({"objective": "x"})


def test_project_state_rejects_non_agent_state():
    with pytest.raises(TypeError, match="state must be an AgentState"):
        project_state(None)
    with pytest.raises(TypeError, match="state must be an AgentState"):
        project_state({"objective": "x"})


def test_revision_chain_rejects_non_string_decision_id(tmp_path):
    from world import World

    w = World("rc", dir=str(tmp_path))
    with pytest.raises(TypeError, match="decision_id must be a string"):
        revision_chain(w, 3)
