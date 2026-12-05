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
