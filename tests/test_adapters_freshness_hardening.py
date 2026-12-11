"""Adapter and freshness hardening (Day 30 16:00 ramp).

Probed gaps: no-op deletes write new ledger versions; checkpoint
ids of any type are stored; list(limit=-1) silently yields nothing;
duplicate Letta import labels silently last-win; malformed stored
records crash with raw KeyError/TypeError; a claim citing missing
evidence gets no re-verification trigger; max_age_seconds accepts
NaN, infinity, and bool.
"""

from datetime import UTC, datetime

import pytest

from world.adapters import LangGraphCheckpointer, LettaMemoryAdapter
from world.core import World
from world.freshness import evidence_freshness, reverification_triggers
from world.handoff import AgentState


def _world(tmp_path):
    return World("t", dir=str(tmp_path))


def _cfg(thread="th-1", checkpoint=None):
    configurable = {"thread_id": thread}
    if checkpoint is not None:
        configurable["checkpoint_id"] = checkpoint
    return {"configurable": configurable}


def test_noop_deletes_write_no_new_version(tmp_path):
    world = _world(tmp_path)
    checkpointer = LangGraphCheckpointer(world)
    letta = LettaMemoryAdapter(world)
    _, before = world.read()
    checkpointer.delete_thread("missing")
    letta.delete_block("missing")
    _, after = world.read()
    assert after == before


def test_real_delete_still_writes(tmp_path):
    world = _world(tmp_path)
    letta = LettaMemoryAdapter(world)
    letta.put_block("persona", "hi")
    _, before = world.read()
    letta.delete_block("persona")
    _, after = world.read()
    assert after == before + 1
    assert letta.get_block("persona") is None


@pytest.mark.parametrize("checkpoint", [{"id": 7}, {"id": ""}, {"id": None, "x": 1}])
def test_checkpoint_id_must_be_nonempty_string_when_present(tmp_path, checkpoint):
    checkpointer = LangGraphCheckpointer(_world(tmp_path))
    if checkpoint.get("id") is None:
        result = checkpointer.put(_cfg(), checkpoint)
        assert result["configurable"]["checkpoint_id"]
    else:
        with pytest.raises((TypeError, ValueError)):
            checkpointer.put(_cfg(), checkpoint)


def test_put_metadata_must_be_dict(tmp_path):
    checkpointer = LangGraphCheckpointer(_world(tmp_path))
    with pytest.raises((TypeError, ValueError)):
        checkpointer.put(_cfg(), {"id": "c1"}, metadata="nope")  # type: ignore[arg-type]


@pytest.mark.parametrize("limit", [-1, True, 1.5, "2"])
def test_list_limit_validation(tmp_path, limit):
    checkpointer = LangGraphCheckpointer(_world(tmp_path))
    checkpointer.put(_cfg(), {"id": "c1"})
    with pytest.raises((TypeError, ValueError)):
        list(checkpointer.list(_cfg(), limit=limit))


def test_import_blocks_rejects_duplicates_and_bad_shapes(tmp_path):
    letta = LettaMemoryAdapter(_world(tmp_path))
    with pytest.raises((TypeError, ValueError)):
        letta.import_blocks(
            [
                {"label": "a", "value": "1"},
                {"label": "a", "value": "2"},
            ]
        )
    with pytest.raises((TypeError, ValueError)):
        letta.import_blocks("nope")  # type: ignore[arg-type]
    with pytest.raises((TypeError, ValueError)):
        letta.import_blocks(["nope"])  # type: ignore[list-item]
    assert letta.list_blocks() == []


def test_malformed_stored_records_raise_clean_errors(tmp_path):
    world = _world(tmp_path)
    world.update(
        {"langgraph_checkpoints": {"th-1": [{"nope": 1}]}},
        actor="seed",
        note="seed malformed",
    )
    checkpointer = LangGraphCheckpointer(world)
    with pytest.raises((TypeError, ValueError)):
        checkpointer.get_tuple(_cfg())
    world.update(
        {"letta_memory_blocks": {"a": "not-a-dict"}},
        actor="seed",
        note="seed malformed blocks",
    )
    letta = LettaMemoryAdapter(world)
    with pytest.raises((TypeError, ValueError)):
        letta.list_blocks()
    with pytest.raises((TypeError, ValueError)):
        letta.get_block("a")


def _state():
    return AgentState.from_dict(
        {
            "claims": [
                {"id": "c-missing", "text": "x", "evidence_ids": ["e-gone"]},
                {"id": "c-none", "text": "y", "evidence_ids": []},
                {"id": "c-fresh", "text": "z", "evidence_ids": ["e-1"]},
            ],
            "evidence": [
                {
                    "id": "e-1",
                    "source": "filing",
                    "observed_at": "2026-12-11T15:00:00Z",
                }
            ],
            "decisions": [
                {"id": "d-1", "text": "act", "claim_ids": ["c-missing"]}
            ],
        }
    )


def test_claim_citing_missing_evidence_triggers_reverification():
    triggers = reverification_triggers(
        _state(), now=datetime(2026, 12, 11, 16, tzinfo=UTC)
    )
    by_claim = {t["claim_id"]: t for t in triggers}
    assert "c-missing" in by_claim
    assert "missing" in by_claim["c-missing"]["reason"]
    assert by_claim["c-missing"]["decision_ids"] == ["d-1"]
    assert "c-fresh" not in by_claim


@pytest.mark.parametrize("max_age", [float("nan"), float("inf"), True, "60"])
def test_max_age_validation(max_age):
    with pytest.raises((TypeError, ValueError)):
        evidence_freshness(_state(), max_age_seconds=max_age)
