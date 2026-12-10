"""Prompt 8 transcript producer entry-point validation tests.

``import_transcript`` used to fail on wrong argument types with an
``AttributeError`` deep inside the legacy parser (``text.encode``)
or on the world handle. It now validates both arguments up front.
"""

import pytest

from world import World
from world.producers.transcript import import_transcript


def test_import_transcript_rejects_non_world(tmp_path):
    with pytest.raises(TypeError, match="work must be a World"):
        import_transcript("not-a-world", "hello")
    with pytest.raises(TypeError, match="work must be a World"):
        import_transcript(None, "hello")


def test_import_transcript_rejects_non_string_text(tmp_path):
    w = World("t", dir=str(tmp_path))
    for bad in (3, None, b"bytes", ["lines"]):
        with pytest.raises(TypeError, match="text must be a string"):
            import_transcript(w, bad)
    assert w.version == 0


def test_merge_items_deep_state_no_recursion():
    # Day 29 13:00: _merge_items copied the current state with
    # copy.deepcopy, so importing a transcript into a world holding
    # a 1200-deep state raised a raw RecursionError. The merge is a
    # pure function of the state dict, so this runs on every
    # interpreter with no JSON involved.
    from world.producers.transcript import _merge_items

    doc = {"v": 1}
    for _ in range(1200):
        doc = {"a": doc}
    merged = _merge_items(doc, [{"kind": "DECISION", "speaker": "R", "text": "ship"}])
    assert merged["transcript"]["decisions"] == [{"speaker": "R", "text": "ship"}]
    node = merged
    for _ in range(1200):
        node = node["a"]
    assert node == {"v": 1}
    assert "transcript" not in doc
