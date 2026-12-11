"""Framework adapters: LangGraph-style checkpointer, Letta-style blocks.

Neither framework is installed in this environment, so these pin
the duck-typed interface shapes only. They do not prove
compatibility with the real packages; docs say so plainly.
"""

import pytest

from world import World
from world.adapters import LangGraphCheckpointer, LettaMemoryAdapter


@pytest.fixture()
def world(tmp_path):
    return World("adapters", dir=tmp_path)


def _config(thread="t1", checkpoint_id=None):
    configurable = {"thread_id": thread}
    if checkpoint_id:
        configurable["checkpoint_id"] = checkpoint_id
    return {"configurable": configurable}


def test_checkpointer_put_get_round_trip(world):
    saver = LangGraphCheckpointer(world)
    out = saver.put(
        _config(),
        {"id": "cp1", "channel_values": {"step": 1}},
        {"source": "loop"},
    )
    assert out["configurable"]["checkpoint_id"] == "cp1"
    got = saver.get_tuple(_config())
    assert got is not None
    assert got["checkpoint"]["channel_values"] == {"step": 1}
    assert got["metadata"] == {"source": "loop"}


def test_checkpointer_get_latest_and_by_id(world):
    saver = LangGraphCheckpointer(world)
    saver.put(_config(), {"id": "cp1", "v": 1}, {})
    saver.put(_config(), {"id": "cp2", "v": 2}, {})
    assert saver.get_tuple(_config())["checkpoint"]["id"] == "cp2"
    assert saver.get_tuple(_config(checkpoint_id="cp1"))["checkpoint"]["v"] == 1


def test_checkpointer_parent_config_links_previous(world):
    saver = LangGraphCheckpointer(world)
    saver.put(_config(), {"id": "cp1"}, {})
    saver.put(_config(), {"id": "cp2"}, {})
    got = saver.get_tuple(_config())
    assert got["parent_config"]["configurable"]["checkpoint_id"] == "cp1"


def test_checkpointer_list_newest_first_with_limit(world):
    saver = LangGraphCheckpointer(world)
    for i in range(3):
        saver.put(_config(), {"id": f"cp{i}"}, {})
    listed = list(saver.list(_config(), limit=2))
    assert [item["checkpoint"]["id"] for item in listed] == ["cp2", "cp1"]


def test_checkpointer_unknown_thread_is_none_and_empty(world):
    saver = LangGraphCheckpointer(world)
    assert saver.get_tuple(_config(thread="nope")) is None
    assert list(saver.list(_config(thread="nope"))) == []


def test_checkpointer_threads_are_isolated(world):
    saver = LangGraphCheckpointer(world)
    saver.put(_config(thread="a"), {"id": "cp1"}, {})
    saver.put(_config(thread="b"), {"id": "cp1"}, {})
    saver.delete_thread("a")
    assert saver.get_tuple(_config(thread="a")) is None
    assert saver.get_tuple(_config(thread="b")) is not None


def test_checkpointer_generates_id_when_absent(world):
    saver = LangGraphCheckpointer(world)
    out = saver.put(_config(), {"channel_values": {}}, {})
    checkpoint_id = out["configurable"]["checkpoint_id"]
    assert checkpoint_id
    assert saver.get_tuple(_config(checkpoint_id=checkpoint_id)) is not None


def test_checkpointer_survives_world_reopen(tmp_path):
    saver = LangGraphCheckpointer(World("adapters", dir=tmp_path))
    saver.put(_config(), {"id": "cp1", "v": 7}, {})
    reopened = LangGraphCheckpointer(World("adapters", dir=tmp_path))
    assert reopened.get_tuple(_config())["checkpoint"]["v"] == 7


def test_letta_block_round_trip(world):
    memory = LettaMemoryAdapter(world)
    memory.put_block("persona", "I am a diligence agent.", limit=2000)
    block = memory.get_block("persona")
    assert block == {
        "label": "persona",
        "value": "I am a diligence agent.",
        "limit": 2000,
    }


def test_letta_block_over_limit_is_rejected(world):
    memory = LettaMemoryAdapter(world)
    with pytest.raises(ValueError, match="limit"):
        memory.put_block("human", "x" * 11, limit=10)


def test_letta_export_import_round_trip(world, tmp_path):
    memory = LettaMemoryAdapter(world)
    memory.put_block("persona", "p", limit=100)
    memory.put_block("human", "h", limit=100)
    exported = memory.export_blocks()
    other = LettaMemoryAdapter(World("other", dir=tmp_path))
    other.import_blocks(exported)
    assert other.export_blocks() == exported


def test_letta_delete_and_missing_block(world):
    memory = LettaMemoryAdapter(world)
    assert memory.get_block("nope") is None
    memory.put_block("persona", "p")
    memory.delete_block("persona")
    assert memory.get_block("persona") is None
    assert memory.list_blocks() == []
