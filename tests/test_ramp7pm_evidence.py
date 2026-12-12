"""Day 30 19:00 ramp: evidence graph hardening.

Probing confirmed: freshness triggers were stance-blind and
claim-only, challenges to decision/assumption-cited evidence were
orphaned, retracted claims counted as decision support, projection
dropped claim-only evidence, cross-section id collisions corrupted
impact, and from_dict silently dropped mistyped keys.
"""

from datetime import UTC, datetime, timedelta

import pytest

from world import World
from world.freshness import reverification_triggers
from world.handoff import (
    AgentState,
    Assumption,
    Claim,
    Decision,
    Evidence,
    Source,
    Task,
    packet_from_state,
    project_state,
    save_state,
)
from world.impact import challenge_evidence, impact_of_evidence, impact_of_source
from world.provenance import (
    decisions_for_evidence,
    decisions_for_source,
    explain_decision,
    unsupported_conclusions,
)

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
STALE = (NOW - timedelta(days=30)).isoformat()
FRESH = (NOW - timedelta(hours=1)).isoformat()


@pytest.fixture()
def world(tmp_path):
    return World("ramp7pm-ev", dir=tmp_path)


def _subjects(triggers):
    return {(t.get("subject_kind"), t.get("subject_id")) for t in triggers}


def test_freshness_stance_aware_and_beyond_claims():
    state = AgentState(
        objective="o",
        evidence=[
            Evidence("old", id="E1", observed_at=STALE, valid_until=STALE),
            Evidence("no", id="E2", stance="contradicts", observed_at=FRESH),
            Evidence("ctx", id="E3", stance="context", observed_at=FRESH),
        ],
        claims=[
            Claim("c1", id="C1", evidence_ids=["E1", "E2"]),
            Claim("c2", id="C2", evidence_ids=["E2"]),
            Claim("c3", id="C3", evidence_ids=["E3"]),
            Claim("c4", id="C4", evidence_ids=[]),
            Claim("dead", id="C5", status="retracted", evidence_ids=["E1"]),
        ],
        decisions=[Decision("d", id="D1", evidence_ids=["E1"])],
        assumptions=[
            Assumption("a", id="A1", status="validated", validated_by="E1")
        ],
    )
    triggers = reverification_triggers(state, now=NOW)
    subjects = _subjects(triggers)
    assert ("claim", "C1") in subjects  # fresh contradiction masks nothing
    assert ("claim", "C2") in subjects  # contradicts-only is not support
    assert ("claim", "C3") in subjects  # context-only is not support
    assert ("claim", "C4") in subjects  # no evidence at all
    assert ("claim", "C5") not in subjects  # retracted claim is history
    assert ("decision", "D1") in subjects  # direct stale citation
    assert ("assumption", "A1") in subjects  # stale validation
    by_subject = {(t["subject_kind"], t["subject_id"]): t for t in triggers}
    assert by_subject[("claim", "C1")]["reason"] == "all supporting evidence stale"
    assert by_subject[("claim", "C2")]["reason"] == "no supporting evidence"
    # Claim triggers keep their established shape for packet consumers.
    assert by_subject[("claim", "C1")]["claim_id"] == "C1"


def test_challenge_reaches_decision_and_assumption_without_claim(world):
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="E1")],
        decisions=[Decision("d", id="D1", evidence_ids=["E1"])],
        assumptions=[
            Assumption("a", id="A1", status="validated", validated_by="E1")
        ],
    )
    out, impact = challenge_evidence(
        state, "E1", challenge=Evidence("not x", id="E2", stance="contradicts")
    )
    assert [d.id for d in impact["decisions"]] == ["D1"]
    save_state(world, out)
    rows = unsupported_conclusions(world)
    assert [(r["decision_id"], r["kind"]) for r in rows] == [
        ("D1", "evidence_challenged")
    ]
    # The challenge records what it challenges, durably.
    stored = {e.id: e for e in out.evidence}
    assert stored["E2"].challenges == "E1"
    assert Evidence.from_dict(stored["E2"].to_dict()).challenges == "E1"


@pytest.mark.parametrize(
    "claim_kwargs",
    [
        {"status": "retracted", "verification": "refuted"},
        {"status": "superseded"},
        {"status": "contested", "verification": "refuted"},
    ],
)
def test_dead_claim_is_not_decision_support(world, claim_kwargs):
    claims = [Claim("c", id="C1", evidence_ids=["E1"], **claim_kwargs)]
    if claim_kwargs.get("status") == "superseded":
        claims.append(Claim("c2", id="C2", supersedes="C1", evidence_ids=["E1"]))
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="E1")],
        claims=claims,
        decisions=[Decision("d", id="D1", claim_ids=["C1"])],
    )
    save_state(world, state)
    rows = unsupported_conclusions(world)
    assert [r["decision_id"] for r in rows] == ["D1"]


def test_invalidated_assumption_weakens_through_claim(world):
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="E1")],
        claims=[Claim("c", id="C1", evidence_ids=["E1"])],
        decisions=[Decision("d", id="D1", claim_ids=["C1"])],
        assumptions=[
            Assumption("a", id="A1", status="invalidated", validated_by="E1")
        ],
    )
    save_state(world, state)
    rows = unsupported_conclusions(world)
    assert [(r["decision_id"], r["kind"]) for r in rows] == [
        ("D1", "weakened_by_invalidated_assumption")
    ]


def test_contradicts_only_citation_is_not_support(world):
    state = AgentState(
        objective="o",
        evidence=[Evidence("no", id="E1", stance="contradicts")],
        decisions=[Decision("d", id="D1", evidence_ids=["E1"])],
    )
    save_state(world, state)
    assert [r["decision_id"] for r in unsupported_conclusions(world)] == ["D1"]


def test_projection_keeps_claim_evidence():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="E1", observed_at=FRESH)],
        claims=[Claim("c", id="C1", evidence_ids=["E1"])],
        decisions=[Decision("d", id="D1", claim_ids=["C1"])],
    )
    projected = project_state(state)
    assert [e.id for e in projected.evidence] == ["E1"]
    packet = packet_from_state(projected, state_version=1, now=NOW)
    assert packet["reverification_triggers"] == []


def test_cross_section_id_collision_does_not_corrupt_impact():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="X"), Evidence("y", id="E2")],
        claims=[
            Claim("cX", id="X", evidence_ids=["E2"]),
            Claim("c2", id="C2", evidence_ids=["X"]),
        ],
        decisions=[Decision("d", id="D1", claim_ids=["X"])],
        tasks=[Task("t", id="T1", serves=["X"])],
    )
    impact = impact_of_evidence(state, "X")
    assert [c.id for c in impact["claims"]] == ["C2"]
    assert impact["decisions"] == []
    assert impact["tasks"] == []


def test_impact_of_source():
    state = AgentState(
        objective="o",
        sources=[Source("filing.pdf", id="S1")],
        evidence=[Evidence("x", id="E1", source_id="S1")],
        claims=[Claim("c", id="C1", evidence_ids=["E1"])],
        decisions=[Decision("d", id="D1", claim_ids=["C1"])],
    )
    impact = impact_of_source(state, "S1")
    assert [e.id for e in impact["evidence"]] == ["E1"]
    assert [c.id for c in impact["claims"]] == ["C1"]
    assert [d.id for d in impact["decisions"]] == ["D1"]
    with pytest.raises(KeyError):
        impact_of_source(state, "nope")


def test_from_dict_rejects_unknown_and_missing_keys_cleanly():
    with pytest.raises(ValueError):
        Claim.from_dict({"text": "c", "id": "C1", "evidence_id": ["E1"]})
    with pytest.raises(ValueError):
        Evidence.from_dict({"claim": "x", "stances": "contradicts"})
    with pytest.raises(ValueError):
        AgentState.from_dict({"objective": "o", "claimz": []})
    with pytest.raises(ValueError):
        Claim.from_dict({"id": "C1"})
    with pytest.raises(ValueError):
        AgentState.from_dict({"objective": "o", "evidence": [{"id": "E1"}]})


def test_provenance_queries_walk_through_claims(world):
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="E1", source="filing")],
        claims=[Claim("c", id="C1", evidence_ids=["E1"])],
        decisions=[Decision("d", id="D1", claim_ids=["C1"])],
    )
    save_state(world, state)
    assert [d["id"] for d in decisions_for_evidence(world, "E1")] == ["D1"]
    assert [d["id"] for d in decisions_for_source(world, "filing")] == ["D1"]
    explained = explain_decision(world, "D1")
    assert [e["id"] for e in explained["evidence"]] == ["E1"]
    assert explained["evidence"][0]["via_claim_id"] == "C1"
