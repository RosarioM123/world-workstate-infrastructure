"""Day 31 second-pass evidence regressions (probe 1 leftovers)."""

from datetime import UTC, datetime

import pytest

from world.freshness import evidence_freshness, reverification_triggers
from world.handoff import (
    AgentState,
    Assumption,
    Claim,
    Decision,
    Evidence,
    packet_from_state,
    render_packet_text,
    validate_state,
)
from world.impact import challenge_evidence, impact_of_evidence
from world.provenance import _support_status
from world.research import approve_decision, thesis_challenge_report

NOW = datetime(2026, 12, 12, tzinfo=UTC)


def test_anonymous_challenger_rejected_and_never_inert():
    s = AgentState(
        objective="o",
        evidence=[
            Evidence(claim="x", id="e1", observed_at="2026-12-11T00:00:00+00:00"),
            Evidence(claim="no", stance="contradicts", challenges="e1"),
        ],
        decisions=[Decision(text="d", id="d1", evidence_ids=["e1"])],
        assumptions=[Assumption(text="a", id="a1", validated_by="e1")],
    )
    with pytest.raises(ValueError, match="challenger.*id|id.*challeng"):
        validate_state(s)
    # Even unvalidated, support must not read settled.
    assert _support_status(s, s.decisions[0])[0] == "evidence_challenged"
    triggers = reverification_triggers(s, now=NOW)
    assert any(t["subject_kind"] == "assumption" for t in triggers)


def test_impact_of_challenger_reaches_challenged_dependents():
    s = AgentState(
        objective="o",
        evidence=[Evidence(claim="x", id="e1")],
        decisions=[Decision(text="d", id="d1", evidence_ids=["e1"])],
        assumptions=[Assumption(text="a", id="a1", validated_by="e1")],
    )
    out, _ = challenge_evidence(
        s, "e1", challenge=Evidence(claim="no", id="e2", stance="contradicts")
    )
    imp = impact_of_evidence(out, "e2")
    assert [d.id for d in imp["decisions"]] == ["d1"]
    assert [a.id for a in imp["assumptions"]] == ["a1"]


def test_approve_decision_checks_transitive_successors():
    s = AgentState(
        objective="o",
        decisions=[
            Decision(text="v1", id="d1", status="proposed"),
            Decision(text="v2", id="d2", status="superseded", supersedes="d1"),
            Decision(text="v3", id="d3", status="accepted", supersedes="d2"),
        ],
    )
    with pytest.raises(ValueError, match="accepted"):
        approve_decision(s, "d1")


def test_branching_supersession_rejected():
    s = AgentState(
        objective="o",
        decisions=[
            Decision(text="v1", id="d1", status="accepted"),
            Decision(text="v2", id="d2", status="proposed", supersedes="d1"),
            Decision(text="v2b", id="d3", status="proposed", supersedes="d1"),
        ],
    )
    with pytest.raises(ValueError, match="successor"):
        validate_state(s)
    s2 = AgentState(
        objective="o",
        claims=[
            Claim(text="v1", id="c1", status="retracted"),
            Claim(text="v2", id="c2", supersedes="c1"),
            Claim(text="v2b", id="c3", supersedes="c1"),
        ],
    )
    with pytest.raises(ValueError, match="successor"):
        validate_state(s2)


def test_freshness_duplicate_evidence_ids_rejected():
    s = AgentState(
        objective="o",
        evidence=[
            Evidence(claim="x", id="e1", observed_at="2020-01-01T00:00:00+00:00"),
            Evidence(claim="y", id="e1", observed_at="2026-12-11T00:00:00+00:00"),
        ],
        claims=[Claim(text="c", id="c1", evidence_ids=["e1"])],
    )
    with pytest.raises(ValueError, match="duplicate evidence id"):
        reverification_triggers(s, now=NOW, max_age_seconds=86400 * 30)
    with pytest.raises(ValueError, match="duplicate evidence id"):
        evidence_freshness(s, now=NOW)


def test_validated_assumption_requires_supporting_evidence():
    with pytest.raises(ValueError, match="validated"):
        validate_state(
            AgentState(
                objective="o",
                assumptions=[Assumption(text="b", id="a2", status="validated")],
            )
        )
    with pytest.raises(ValueError, match="validated"):
        validate_state(
            AgentState(
                objective="o",
                evidence=[Evidence(claim="no", id="e1", stance="contradicts")],
                assumptions=[
                    Assumption(
                        text="c", id="a3", status="validated", validated_by="e1"
                    )
                ],
            )
        )


def test_stale_assumption_surfaces():
    s = AgentState(
        objective="o",
        assumptions=[Assumption(text="a", id="a1", status="stale")],
    )
    report = thesis_challenge_report(s)
    assert report["stale_assumptions"] == ["a1"]
    triggers = reverification_triggers(s, now=NOW)
    assert any(
        t["subject_kind"] == "assumption" and "stale" in t["reason"]
        for t in triggers
    )


def test_packet_rejects_malformed_inputs():
    s = AgentState(objective="o")
    with pytest.raises((TypeError, ValueError)):
        packet_from_state(s, state_version=1, rejected=[{"actor": "a"}])
    with pytest.raises((TypeError, ValueError)):
        packet_from_state(s, state_version=1, rejected="abc")
    with pytest.raises((TypeError, ValueError)):
        packet_from_state(s, state_version=1, transactions=["abc"])
    with pytest.raises((TypeError, ValueError)):
        packet_from_state(s, state_version=-5)
    with pytest.raises((TypeError, ValueError)):
        packet_from_state(s, state_version=True)


def test_render_packet_rejects_malformed():
    with pytest.raises((TypeError, ValueError)):
        render_packet_text({"completed_work": ["oops"]})
    with pytest.raises((TypeError, ValueError)):
        render_packet_text(
            {"remaining_tasks": [{"id": "t", "depends_on": "ab", "serves": "cd"}]}
        )
    with pytest.raises((TypeError, ValueError)):
        render_packet_text("not a dict")


def test_from_dict_non_string_keys_clean_error():
    with pytest.raises(ValueError, match="unknown keys"):
        AgentState.from_dict({"objective": "o", 1: "x", "zz": "y"})


def test_freshness_huge_max_age_no_overflow():
    report = evidence_freshness(AgentState(objective="o"), max_age_seconds=10**400)
    assert report == []
    with pytest.raises(ValueError):
        evidence_freshness(AgentState(objective="o"), max_age_seconds=float("inf"))


def test_freshness_mutated_timestamp_labeled():
    s = AgentState(objective="o", evidence=[Evidence(claim="x", id="e1")])
    s.evidence[0].observed_at = 123
    with pytest.raises((TypeError, ValueError), match="observed_at"):
        evidence_freshness(s, now=NOW)
