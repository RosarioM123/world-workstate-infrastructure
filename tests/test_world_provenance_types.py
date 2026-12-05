"""Prompt 8 provenance entry-point validation tests.

The provenance queries take ids, sources, and version numbers from
callers (often another agent). Wrong types used to surface as
confusing comparison or attribute errors deep inside a query, or
silently coerce (``version=True`` behaved as version 1). Entry points
now validate argument types first.
"""

import pytest

from world import World
from world.provenance import (
    classify_evidence,
    decisions_for_evidence,
    decisions_for_source,
    evidence_for_assumption,
    explain_decision,
    reconstruct_provenance,
    state_diff,
    unsupported_conclusions,
)


@pytest.fixture
def world(tmp_path):
    return World("prov", dir=str(tmp_path))


def test_classify_evidence_rejects_non_evidence():
    for bad in ("measurement", None, {"kind": "measurement"}):
        with pytest.raises(TypeError, match="evidence must be an Evidence"):
            classify_evidence(bad)


def test_id_arguments_reject_non_strings(world):
    with pytest.raises(TypeError, match="decision_id must be a string"):
        explain_decision(world, 3)
    with pytest.raises(TypeError, match="assumption_id must be a string"):
        evidence_for_assumption(world, None)
    with pytest.raises(TypeError, match="evidence_id must be a string"):
        decisions_for_evidence(world, 3)
    with pytest.raises(TypeError, match="source must be a string"):
        decisions_for_source(world, b"teardown")


@pytest.mark.parametrize("bad_version", ["1", 1.5, True])
def test_version_arguments_reject_non_ints(world, bad_version):
    with pytest.raises(TypeError, match="version must be an int or None"):
        reconstruct_provenance(world, version=bad_version)
    with pytest.raises(TypeError, match="version must be an int or None"):
        explain_decision(world, "D1", version=bad_version)
    with pytest.raises(TypeError, match="version must be an int or None"):
        unsupported_conclusions(world, version=bad_version)


def test_state_diff_rejects_non_int_versions(world):
    with pytest.raises(TypeError, match="from_version must be an int"):
        state_diff(world, "1", 2)
    with pytest.raises(TypeError, match="to_version must be an int"):
        state_diff(world, 1, "2")
    with pytest.raises(TypeError, match="from_version must be an int"):
        state_diff(world, True, 2)
