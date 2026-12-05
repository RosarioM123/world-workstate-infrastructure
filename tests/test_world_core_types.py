"""Prompt 8 primitive type and range validation tests.

The public ``World`` methods are typed, but Python callers can still
pass values from decoded JSON or dynamic code with the wrong runtime
type. Those values must fail as clean ``TypeError``/``KeyError``
results, not be silently coerced by SQLite or leak a database
``OverflowError``.
"""

import pytest

from world import World

SQLITE_INT_MAX = 9_223_372_036_854_775_807


@pytest.fixture()
def world(tmp_path):
    w = World("types", dir=str(tmp_path))
    w.update({"field": 1}, actor="setup")
    return w


@pytest.mark.parametrize("bad_version", [True, 1.0, "1"])
def test_state_version_rejects_non_integer_types(world, bad_version):
    with pytest.raises(TypeError, match="version must be an integer"):
        world.state(version=bad_version)


def test_state_version_beyond_sqlite_range_is_unknown(world):
    with pytest.raises(KeyError, match="unknown version"):
        world.state(version=SQLITE_INT_MAX + 1)


@pytest.mark.parametrize("bad_seq", [True, 1.0, "1"])
def test_proposal_rejects_non_integer_types(world, bad_seq):
    with pytest.raises(TypeError, match="seq must be an integer"):
        world.proposal(bad_seq)


def test_proposal_beyond_sqlite_range_is_unknown(world):
    with pytest.raises(KeyError, match="unknown version"):
        world.proposal(SQLITE_INT_MAX + 1)


@pytest.mark.parametrize("bad_limit", [True, 1.5, "2"])
def test_history_limit_rejects_non_integer_types(world, bad_limit):
    with pytest.raises(TypeError, match="limit must be an integer"):
        world.history(limit=bad_limit)


def test_history_limit_beyond_sqlite_range_returns_all_rows(world):
    world.update({"field": 2}, actor="setup")
    assert len(world.history(limit=SQLITE_INT_MAX + 1)) == 2
