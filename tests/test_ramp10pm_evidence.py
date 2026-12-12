"""Day 30 22:00 ramp: evidence, handoff, and provenance hardening."""

from datetime import UTC, datetime, timedelta

import pytest

from world import World
from world.freshness import evidence_freshness, reverification_triggers
from world.handoff import (
    AgentState,
    Assumption,
    Claim,
    Decision,
    Evidence,
    Source,
    Task,
    VerificationResult,
    packet_from_state,
    project_state,
    render_packet_text,
    revision_chain,
    save_state,
    validate_state,
)
from world.impact import (
    challenge_evidence,
    impact_of_claim,
    impact_of_evidence,
    impact_of_source,
)
from world.provenance import (
    explain_decision,
    reconstruct_provenance,
    state_diff,
    unsupported_conclusions,
)
from world.research import (
    affected_by_evidence,
    approve_decision,
    new_research_project,
    thesis_challenge_report,
)

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
STALE = (NOW - timedelta(days=30)).isoformat()
FRESH = (NOW - timedelta(hours=1)).isoformat()


@pytest.fixture()
def world(tmp_path):
    return World("ramp10pm-ev", dir=tmp_path)


def _unsupported_kinds(world, state):
    save_state(world, state)
    return {r["decision_id"]: r["kind"] for r in unsupported_conclusions(world)}


# --- validate_state: mutation, challenges, ambiguous serves ---


@pytest.mark.parametrize(
    "mutate",
    [
        lambda s: setattr(s.claims[0], "status", "bogus"),
        lambda s: setattr(s.evidence[0], "observed_at", "garbage"),
        lambda s: setattr(s.decisions[0], "evidence_ids", "e1"),
        lambda s: setattr(s, "claims", [{"text": "x"}]),
        lambda s: setattr(s, "decisions", None),
        lambda s: setattr(s.claims[0], "evidence_ids", [object()]),
        lambda s: setattr(s, "objective", 42),
        lambda s: setattr(s.tasks[0], "serves", "d1"),
    ],
)
def test_validate_state_rejects_post_construction_mutation(mutate):
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[Claim("c", id="c1", evidence_ids=["e1"])],
        decisions=[Decision("d", id="d1", claim_ids=["c1"])],
        tasks=[Task("t", id="t1", serves=["d1"])],
    )
    mutate(state)
    with pytest.raises((ValueError, TypeError)):
        validate_state(state)


def test_save_state_never_commits_unloadable_state(world):
    state = AgentState(objective="o", claims=[Claim("c", id="c1")])
    state.claims[0].status = "bogus"
    with pytest.raises((ValueError, TypeError)):
        save_state(world, state)
    assert world.version == 0


@pytest.mark.parametrize("target", ["missing", "e2", ""])
def test_evidence_challenges_target_must_exist_and_differ(target):
    state = AgentState(
        objective="o",
        evidence=[
            Evidence("x", id="e1"),
            Evidence("not x", id="e2", stance="contradicts", challenges=target),
        ],
    )
    with pytest.raises(ValueError):
        validate_state(state)


def test_ambiguous_serves_id_rejected():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[Claim("c", id="x", evidence_ids=["e1"])],
        decisions=[Decision("d", id="x", evidence_ids=["e1"])],
        tasks=[Task("t", id="t1", serves=["x"])],
    )
    with pytest.raises(ValueError, match="ambiguous"):
        validate_state(state)


def test_attribution_timestamps_validated():
    with pytest.raises(ValueError):
        Source("ref", retrieved_at="garbage")
    with pytest.raises(ValueError):
        Claim("c", asserted_at="2026-12-11")  # no offset
    with pytest.raises(ValueError):
        VerificationResult("c1", "check", "passed", verified_at="soon")
    # Empty stays allowed (unknown attribution time).
    Source("ref")
    Claim("c")
    VerificationResult("c1", "check", "passed")


@pytest.mark.parametrize(
    "claim_kwargs",
    [
        {"verification": "verified"},
        {"verification": "verified", "evidence_ids": ["e2"]},
        {"verification": "verified", "status": "retracted", "evidence_ids": ["e1"]},
        {"verification": "verified", "status": "contested", "evidence_ids": ["e1"]},
    ],
)
def test_verified_claim_must_be_live_with_support(claim_kwargs):
    state = AgentState(
        objective="o",
        evidence=[
            Evidence("x", id="e1"),
            Evidence("not x", id="e2", stance="contradicts"),
        ],
        claims=[Claim("c", id="c1", **claim_kwargs)],
    )
    with pytest.raises(ValueError, match="verified"):
        validate_state(state)


def test_anonymous_successor_rejected():
    state = AgentState(
        objective="o",
        decisions=[
            Decision("old", id="d1", status="superseded"),
            Decision("new", supersedes="d1"),
        ],
    )
    with pytest.raises(ValueError):
        validate_state(state)
    state = AgentState(
        objective="o",
        claims=[
            Claim("old", id="c1", status="superseded"),
            Claim("new", supersedes="c1"),
        ],
    )
    with pytest.raises(ValueError):
        validate_state(state)


# --- support status: provenance and research agree ---


def test_direct_contradictor_cited_by_decision_is_challenged(world):
    state = AgentState(
        objective="o",
        evidence=[
            Evidence("x", id="e1"),
            Evidence("not x", id="e2", stance="contradicts"),
        ],
        decisions=[Decision("d", id="d1", evidence_ids=["e1", "e2"])],
    )
    assert _unsupported_kinds(world, state) == {"d1": "evidence_challenged"}
    report = thesis_challenge_report(state)
    assert report["unsupported_decisions"][0]["kind"] == "evidence_challenged"


@pytest.mark.parametrize(
    "claim_kwargs",
    [{"status": "contested"}, {"verification": "disputed"}],
)
def test_decision_on_contested_or_disputed_claim_flagged(world, claim_kwargs):
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[Claim("c", id="c1", evidence_ids=["e1"], **claim_kwargs)],
        decisions=[Decision("d", id="d1", claim_ids=["c1"])],
    )
    assert _unsupported_kinds(world, state) == {"d1": "evidence_challenged"}
    report = thesis_challenge_report(state)
    assert [r["decision_id"] for r in report["unsupported_decisions"]] == ["d1"]


def test_research_report_matches_provenance_rules(world):
    # Retracted claim basis: research used to read supported.
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[Claim("c", id="c1", status="retracted", evidence_ids=["e1"])],
        decisions=[Decision("d", id="d1", claim_ids=["c1"])],
    )
    assert _unsupported_kinds(world, state) == {"d1": "no_evidence"}
    report = thesis_challenge_report(state)
    assert report["unsupported_decisions"][0]["kind"] == "no_evidence"


# --- freshness ---


def test_freshness_decision_uses_claim_mediated_support():
    state = AgentState(
        objective="o",
        evidence=[
            Evidence("old", id="e1", observed_at=STALE, valid_until=STALE),
            Evidence("new", id="e2", observed_at=FRESH),
        ],
        claims=[Claim("c", id="c1", evidence_ids=["e2"])],
        decisions=[Decision("d", id="d1", evidence_ids=["e1"], claim_ids=["c1"])],
    )
    triggers = reverification_triggers(state, now=NOW)
    assert triggers == []


@pytest.mark.parametrize(
    "claim_kwargs",
    [{"status": "retracted"}, {"verification": "refuted"}],
)
def test_freshness_dead_claim_only_decision_triggers(claim_kwargs):
    state = AgentState(
        objective="o",
        evidence=[Evidence("old", id="e1", observed_at=STALE, valid_until=STALE)],
        claims=[Claim("c", id="c1", evidence_ids=["e1"], **claim_kwargs)],
        decisions=[Decision("d", id="d1", claim_ids=["c1"])],
    )
    triggers = reverification_triggers(state, now=NOW)
    assert [(t["subject_kind"], t["subject_id"]) for t in triggers] == [
        ("decision", "d1")
    ]


def test_freshness_challenged_assumption_triggers():
    state = AgentState(
        objective="o",
        evidence=[
            Evidence("x", id="e1", observed_at=FRESH),
            Evidence(
                "not x",
                id="e2",
                stance="contradicts",
                challenges="e1",
                observed_at=FRESH,
            ),
        ],
        assumptions=[Assumption("a", id="a1", status="validated", validated_by="e1")],
    )
    triggers = reverification_triggers(state, now=NOW)
    assert [(t["subject_kind"], t["subject_id"]) for t in triggers] == [
        ("assumption", "a1")
    ]
    assert "challenged" in triggers[0]["reason"]


def test_freshness_type_errors_are_clean():
    with pytest.raises(TypeError):
        evidence_freshness(None)
    with pytest.raises(TypeError):
        evidence_freshness(AgentState(objective="o"), now="2026-12-11")


# --- impact and research blast radius ---


def test_challenge_leaves_historical_claims_untouched():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[
            Claim("live", id="c1", evidence_ids=["e1"]),
            Claim("old", id="c2", status="superseded", evidence_ids=["e1"]),
            Claim("new", id="c3", supersedes="c2", evidence_ids=["e1"]),
            Claim("gone", id="c4", status="retracted", evidence_ids=["e1"]),
        ],
    )
    out, _ = challenge_evidence(
        state, "e1", challenge=Evidence("not x", id="e2", stance="contradicts")
    )
    by_id = {c.id: c for c in out.claims}
    assert by_id["c1"].evidence_ids == ["e1", "e2"]
    assert by_id["c2"].evidence_ids == ["e1"]
    assert by_id["c4"].evidence_ids == ["e1"]


def test_challenge_preset_target_must_match():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1"), Evidence("y", id="e9")],
    )
    with pytest.raises(ValueError):
        challenge_evidence(
            state,
            "e1",
            challenge=Evidence(
                "not y", id="e2", stance="contradicts", challenges="e9"
            ),
        )


def test_empty_id_queries_raise():
    state = AgentState(
        objective="o",
        evidence=[Evidence("anon")],
        claims=[Claim("anon")],
        sources=[Source("ref")],
    )
    with pytest.raises(KeyError):
        impact_of_evidence(state, "")
    with pytest.raises(KeyError):
        impact_of_claim(state, "")
    with pytest.raises(KeyError):
        impact_of_source(state, "")
    with pytest.raises(KeyError):
        affected_by_evidence(state, "")


def test_affected_by_evidence_sees_claim_mediated_effects():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[Claim("c", id="c1", evidence_ids=["e1"])],
        decisions=[Decision("d", id="d1", claim_ids=["c1"])],
        tasks=[Task("t", id="t1", serves=["c1"])],
    )
    affected = affected_by_evidence(state, "e1")
    assert [d.id for d in affected["decisions"]] == ["d1"]
    assert [t.id for t in affected["tasks"]] == ["t1"]


# --- research lifecycle and builder ---


def test_approve_decision_guards():
    state = AgentState(
        objective="o",
        decisions=[
            Decision("anon", status="proposed"),
            Decision("old", id="d1", status="proposed"),
            Decision("new", id="d2", status="accepted", supersedes="d1"),
        ],
    )
    with pytest.raises(KeyError):
        approve_decision(state, "")
    with pytest.raises(ValueError):
        approve_decision(state, "d1")


def test_new_research_project_copies_tasks_and_validates():
    task = Task("t", id="t1", serves=["thesis"])
    state = new_research_project(
        company="Acme",
        objective="Decide",
        thesis="Buy",
        bull_case="up",
        bear_case="down",
        tasks=[task],
    )
    task.title = "mutated"
    task.serves.append("bull-case")
    assert state.tasks[0].title == "t"
    assert state.tasks[0].serves == ["thesis"]
    with pytest.raises(ValueError):
        new_research_project(
            company="  ",
            objective="Decide",
            thesis="Buy",
            bull_case="up",
            bear_case="down",
        )
    with pytest.raises(ValueError):
        new_research_project(
            company="Acme",
            objective="Decide",
            thesis="",
            bull_case="up",
            bear_case="down",
        )


# --- provenance: diff, reconstruct, explain ---


def test_state_diff_covers_verifications_scalars_and_anonymous_multiset(world):
    s1 = AgentState(
        objective="first",
        evidence=[Evidence("anon finding")],
        open_questions=["q1"],
        next_actions=["a1"],
    )
    s2 = AgentState(
        objective="second",
        evidence=[Evidence("anon finding"), Evidence("anon finding")],
        claims=[Claim("c", id="c1")],
        verifications=[VerificationResult("c1", "linkage", "passed", id="v1")],
        open_questions=["q1", "q2"],
        next_actions=[],
    )
    save_state(world, s1)
    save_state(world, s2)
    diff = state_diff(world, 1, 2)
    assert [v["id"] for v in diff["verifications"]["added"]] == ["v1"]
    assert len(diff["evidence"]["added"]) == 1
    assert diff["evidence"]["removed"] == []
    assert diff["scalars"]["objective"] == {
        "before": "first",
        "after": "second",
        "changed": True,
    }
    assert diff["scalars"]["open_questions"]["after"] == ["q1", "q2"]
    assert diff["scalars"]["next_actions"]["changed"] is True
    prov = reconstruct_provenance(world)
    assert prov["verifications"]["v1"]["introduced_seq"] == 2
    assert prov["scalars"]["objective"]["changed_seqs"] == [2]
    assert prov["scalars"]["next_actions"]["changed_seqs"] == [2]


def test_explain_decision_shows_claim_basis(world):
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1"), Evidence("y", id="e2")],
        claims=[
            Claim("live", id="c1", evidence_ids=["e1"]),
            Claim("dead", id="c2", status="retracted", evidence_ids=["e2"]),
        ],
        decisions=[Decision("d", id="d1", claim_ids=["c1", "c2"])],
    )
    save_state(world, state)
    out = explain_decision(world, "d1")
    assert out["claim_ids"] == ["c1", "c2"]
    by_id = {c["id"]: c for c in out["claims"]}
    assert by_id["c1"]["status"] == "asserted"
    assert by_id["c2"]["status"] == "retracted"
    # Evidence reached only through the retracted claim is not backing.
    assert [e["id"] for e in out["evidence"]] == ["e1"]


def test_explain_decision_distinguishes_missing_claim(world):
    raw = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        decisions=[Decision("d", id="d1", evidence_ids=["e1"], claim_ids=["ghost"])],
    ).to_dict()
    world.update({"handoff": raw}, actor="agent-a")
    out = explain_decision(world, "d1")
    assert out["claims"][0]["id"] == "ghost"
    assert out["claims"][0]["missing"] is True
    assert out["support_status"] == "claim_missing"
    assert "ghost" in out["support_detail"]


# --- packet, rendering, revision chain, projection ---


def _packet_state():
    return AgentState(
        objective="o",
        evidence=[
            Evidence("old", id="e1", observed_at=STALE, valid_until=STALE),
            Evidence("new", id="e2", observed_at=FRESH),
        ],
        claims=[Claim("c", id="c1", evidence_ids=["e1"], supersedes=None)],
        decisions=[Decision("d", id="d1", evidence_ids=["e2"], claim_ids=["c1"])],
        assumptions=[Assumption("a", id="a1", validated_by="e2")],
        tasks=[
            Task("do", id="t1", status="in_progress", serves=["d1"]),
            Task("skip", id="t2", status="dropped", serves=["c1"]),
        ],
        next_actions=["first action", "second action"],
        verifications=[VerificationResult("c1", "linkage", "passed", id="v1")],
    )


def test_packet_carries_verifications_actions_dropped_and_serves():
    packet = packet_from_state(
        _packet_state(),
        state_version=3,
        now=NOW,
        transactions=[{"tx_id": "tx1", "kind": "pay", "status": "observed"}],
    )
    assert [v["id"] for v in packet["verifications"]] == ["v1"]
    assert packet["next_actions"] == ["first action", "second action"]
    assert packet["next_action"] == "first action"
    assert [t["id"] for t in packet["dropped_tasks"]] == ["t2"]
    remaining = {t["id"]: t for t in packet["remaining_tasks"]}
    assert remaining["t1"]["serves"] == ["d1"]
    deps = packet["dependencies"]
    assert deps["task_serves"] == {"t1": ["d1"], "t2": ["c1"]}
    assert deps["decision_claims"] == {"d1": ["c1"]}
    assert deps["claim_evidence"] == {"c1": ["e1"]}
    text = render_packet_text(packet)
    for needle in (
        "Verifications:",
        "v1",
        "Dropped tasks:",
        "t2",
        "Stale evidence:",
        "e1",
        "Reverification triggers:",
        "Transactions:",
        "tx1",
        "Next actions:",
        "second action",
        "serves: d1",
    ):
        assert needle in text, needle


def test_render_packet_text_tolerates_older_packet():
    packet = packet_from_state(_packet_state(), state_version=1, now=NOW)
    for key in (
        "claims",
        "sources",
        "verifications",
        "next_actions",
        "dropped_tasks",
        "stale_evidence",
        "reverification_triggers",
    ):
        packet.pop(key, None)
    packet["dependencies"] = {"decisions": {}}
    text = render_packet_text(packet)
    assert "Objective: o" in text


def test_packet_from_state_type_errors_are_clean():
    with pytest.raises(TypeError):
        packet_from_state(None, state_version=1)


def test_revision_chain_tracks_claim_ids_only_change(world):
    s1 = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[Claim("c", id="c1", evidence_ids=["e1"])],
        decisions=[Decision("d", id="d1", evidence_ids=["e1"])],
    )
    save_state(world, s1)
    s2 = AgentState.from_dict(s1.to_dict())
    s2.decisions[0].claim_ids = ["c1"]
    save_state(world, s2)
    chain = revision_chain(world, "d1")
    assert len(chain) == 2
    assert chain[0]["claim_ids"] == []
    assert chain[1]["claim_ids"] == ["c1"]


def test_projection_keeps_links_and_prunes_dangling():
    state = AgentState(
        objective="o",
        evidence=[
            Evidence("kept", id="e1"),
            Evidence("dropped", id="e2"),
            Evidence("also dropped", id="e3"),
        ],
        claims=[Claim("c", id="c1", evidence_ids=["e1"])],
        decisions=[
            Decision("old", id="d1", status="superseded", claim_ids=["c1"]),
            Decision("new", id="d2", supersedes="d1", evidence_ids=["e1"]),
        ],
        assumptions=[
            Assumption("bad", id="a1", status="invalidated", validated_by="e2")
        ],
        tasks=[Task("done task", id="t1", status="done", serves=["d2"])],
        verifications=[
            VerificationResult(
                "e3", "hash", "passed", id="v1", subject_kind="evidence"
            ),
            VerificationResult("c1", "linkage", "passed", id="v2"),
        ],
    )
    projected = project_state(state)
    assert projected.decisions[0].claim_ids == ["c1"]
    assert projected.tasks[0].serves == ["d2"]
    assert projected.assumptions[0].validated_by is None
    assert [v.id for v in projected.verifications] == ["v2"]
    assert [e.id for e in projected.evidence] == ["e1"]
