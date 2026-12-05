"""Prompt 8 invariant factory argument validation tests.

Invariant helpers take dot-separated path patterns. A non-string or
empty pattern used to be accepted at construction and then either
crash with ``AttributeError`` when the invariant was first judged or
silently match nothing. Factories now reject bad patterns up front.
"""

import pytest

from world.invariants import (
    finite_numbers,
    immutable_fields,
    monotonic,
    no_negative,
    require_keys,
    type_stable,
)

PATH_FACTORIES = [
    no_negative,
    monotonic,
    type_stable,
    immutable_fields,
    finite_numbers,
    require_keys,
]


@pytest.mark.parametrize("factory", PATH_FACTORIES)
@pytest.mark.parametrize("bad_path", [3, None, b"field", ["field"]])
def test_path_factories_reject_non_string_paths(factory, bad_path):
    with pytest.raises(TypeError, match="path must be a string"):
        factory(bad_path)


@pytest.mark.parametrize("factory", PATH_FACTORIES)
def test_path_factories_reject_empty_paths(factory):
    with pytest.raises(ValueError, match="path must not be empty"):
        factory("")
