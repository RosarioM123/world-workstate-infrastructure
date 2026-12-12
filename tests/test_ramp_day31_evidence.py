"""Day 31 07:00 ramp: evidence-area probe regressions.

Each test pins one confirmed failure mode: two live revisions in
one supersession chain, revision history hiding removal and
reappearance, reports aliasing live state, dead claims carrying
challenges or decision routes, missing-claim citations reading as
covered, duplicate citations duplicating trigger rows, provenance
hiding removals and dating validation to a stale first match,
research builder and approval ambiguity, and transcript merge
silently discarding or crashing on a malformed existing bucket.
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
    revision_chain,
    save_state,
    validate_state,
)
from world.impact import challenge_evidence, dependency_graph, impact_of_evidence
from world.producers.transcript import _merge_items
from world.provenance import (
    decisions_for_evidence,
    decisions_for_source,
    evidence_for_assumption,
    reconstruct_provenance,
    unsupported_conclusions,
)
from world.research import approve_decision, new_research_project

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
FRESH = (NOW - timedelta(hours=1)).isoformat()
STALE = (NOW - timedelta(days=30)).isoformat()


@pytest.fixture()
def world(tmp_path):
    return World("day31-evidence", dir=tmp_path)


# --- handoff validation: one live revision per chain ---


def test_accepted_successor_requires_predecessor_retired():
    for predecessor_status in ("accepted", "proposed"):
        state = AgentState(
            objective="o",
            decisions=[
                Decision("old", id="d1", status=predecessor_status),
                Decision("new", id="d2", status="accepted", supersedes="d1"),
            ],
        )
        with pytest.raises(ValueError, match="still"):
            validate_state(state)
    # A proposed successor is a draft: the accepted predecessor
    # stays live until the successor is accepted.
    validate_state(
        AgentState(
            objective="o",
            decisions=[
                Decision("old", id="d1", status="accepted"),
                Decision("new", id="d2", status="proposed", supersedes="d1"),
            ],
        )
    )
    # Reversed is terminal history a successor may replace.
    validate_state(
        AgentState(
            objective="o",
            decisions=[
                Decision("old", id="d1", status="reversed"),
                Decision("new", id="d2", status="accepted", supersedes="d1"),
            ],
        )
    )


def test_live_claim_successor_requires_predecessor_retired():
    state = AgentState(
        objective="o",
        claims=[
            Claim("old", id="c1", status="asserted"),
            Claim("new", id="c2", status="asserted", supersedes="c1"),
        ],
    )
    with pytest.raises(ValueError, match="still"):
        validate_state(state)
    validate_state(
        AgentState(
            objective="o",
            claims=[
                Claim("old", id="c1", status="retracted"),
                Claim("new", id="c2", status="asserted", supersedes="c1"),
            ],
        )
    )


def test_revision_chain_empty_id_does_not_match_anonymous(world):
    save_state(world, AgentState(objective="o", decisions=[Decision("anon")]))
    with pytest.raises(KeyError):
        revision_chain(world, "")


def test_revision_chain_records_removal_and_identical_reappearance(world):
    state = AgentState(
        objective="o", decisions=[Decision("keep", id="d1", status="accepted")]
    )
    save_state(world, state)
    save_state(world, AgentState(objective="o"))
    save_state(world, state)
    chain = revision_chain(world, "d1")
    assert [entry["seq"] for entry in chain] == [1, 2, 3]
    assert chain[1]["status"] == "removed"
    assert chain[2]["text"] == "keep"


def test_packet_transactions_are_copies_not_aliases():
    transactions = [{"tx_id": "t1", "payload": {"amount": 1}}]
    packet = packet_from_state(
        AgentState(objective="o"), state_version=1, transactions=transactions
    )
    packet["transactions"][0]["payload"]["amount"] = 99
    assert transactions[0]["payload"]["amount"] == 1


# --- impact: copies, identity, source edges ---


def test_impact_report_entities_are_copies():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[Claim("c", id="c1", evidence_ids=["e1"])],
    )
    impact = impact_of_evidence(state, "e1")
    impact["claims"][0].text = "mutated"
    impact["claims"][0].evidence_ids.append("e2")
    assert state.claims[0].text == "c"
    assert state.claims[0].evidence_ids == ["e1"]


def test_challenge_flags_only_the_citing_anonymous_claim():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1")],
        claims=[
            Claim("citing", evidence_ids=["e1"]),
            Claim("unrelated"),
        ],
    )
    out, _impact = challenge_evidence(
        state, "e1", challenge=Evidence("no", id="e2", stance="contradicts")
    )
    assert out.claims[0].status == "contested"
    assert out.claims[0].evidence_ids == ["e1", "e2"]
    assert out.claims[1].status == "asserted"
    assert out.claims[1].evidence_ids == []


def test_dependency_graph_includes_source_edges():
    state = AgentState(
        objective="o",
        sources=[Source("filing.pdf", id="s1")],
        evidence=[Evidence("x", id="e1", source_id="s1")],
    )
    assert dependency_graph(state)["s1"] == ["e1"]


# --- freshness: missing claims and duplicate citations ---


def test_freshness_decision_citing_missing_claim_triggers():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1", observed_at=FRESH)],
        decisions=[
            Decision("d", id="d1", evidence_ids=["e1"], claim_ids=["gone"])
        ],
    )
    triggers = reverification_triggers(state, now=NOW)
    decision_triggers = [t for t in triggers if t["subject_kind"] == "decision"]
    assert len(decision_triggers) == 1
    assert decision_triggers[0]["missing_claim_ids"] == ["gone"]


def test_freshness_duplicate_citations_do_not_duplicate_trigger_ids():
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1", observed_at=STALE)],
        claims=[Claim("c", id="c1", evidence_ids=["e1", "e1", "gone", "gone"])],
    )
    triggers = reverification_triggers(state, now=NOW)
    assert triggers[0]["evidence_ids"] == ["e1"]
    assert triggers[0]["missing_evidence_ids"] == ["gone"]


# --- provenance: dead claims, removals, validation dating ---


def test_dead_claim_cocitation_does_not_challenge_live_decision(world):
    state = AgentState(
        objective="o",
        evidence=[
            Evidence("x", id="e1", source="filing"),
            Evidence("no", id="e2", stance="contradicts"),
        ],
        claims=[
            Claim("dead", id="c1", status="retracted", evidence_ids=["e1", "e2"])
        ],
        decisions=[Decision("d", id="d1", evidence_ids=["e1"])],
    )
    save_state(world, state)
    assert unsupported_conclusions(world) == []


def test_decisions_for_evidence_ignores_dead_claim_route(world):
    state = AgentState(
        objective="o",
        evidence=[Evidence("x", id="e1", source="filing")],
        claims=[Claim("dead", id="c1", status="retracted", evidence_ids=["e1"])],
        decisions=[Decision("d", id="d1", claim_ids=["c1"])],
    )
    save_state(world, state)
    assert decisions_for_evidence(world, "e1") == []
    assert decisions_for_source(world, "filing") == []


def test_provenance_records_removal_and_identical_readd(world):
    state = AgentState(
        objective="o", decisions=[Decision("keep", id="d1", status="accepted")]
    )
    save_state(world, state, actor="a")
    save_state(world, AgentState(objective="o"), actor="b")
    save_state(world, state, actor="c")
    record = reconstruct_provenance(world)["decisions"]["d1"]
    assert record["removed_seqs"] == [2]
    assert record["reintroduced_seqs"] == [3]
    assert record["present"] is True
    pinned = reconstruct_provenance(world, version=2)["decisions"]["d1"]
    assert pinned["present"] is False


def test_validated_at_dates_latest_contiguous_link(world):
    def state_with(validated_by):
        return AgentState(
            objective="o",
            evidence=[Evidence("x", id="e1"), Evidence("y", id="e2")],
            assumptions=[Assumption("a", id="a1", validated_by=validated_by)],
        )

    save_state(world, state_with("e1"), actor="first")
    save_state(world, state_with("e2"), actor="second")
    save_state(world, state_with("e1"), actor="third")
    out = evidence_for_assumption(world, "a1")
    assert out["validated_at"]["introduced_seq"] == 3
    assert out["validated_at"]["introduced_by"] == "third"



# --- research: builder strictness and approval ambiguity ---


def test_new_research_project_rejects_empty_fields_and_id_collisions():
    base = {
        "company": "Acme",
        "objective": "Decide",
        "thesis": "Buy",
        "bull_case": "up",
        "bear_case": "down",
    }
    for field_name in ("objective", "bull_case", "bear_case"):
        with pytest.raises(ValueError, match=field_name):
            new_research_project(**{**base, field_name: "  "})
    with pytest.raises(ValueError, match="valuation"):
        new_research_project(**base, valuation=("", "model.xlsx"))
    with pytest.raises(ValueError, match="valuation"):
        new_research_project(**base, valuation=("worth 10", " "))
    with pytest.raises(ValueError, match="duplicate|collides"):
        new_research_project(
            **base, tasks=[Task("t", id="thesis"), Task("u", id="thesis")]
        )
    with pytest.raises(ValueError, match="duplicate|collides"):
        new_research_project(**base, tasks=[Task("t", id="bull-case")])


def test_approve_decision_rejects_duplicate_ids():
    state = AgentState(
        objective="o",
        decisions=[
            Decision("one", id="d1", status="proposed"),
            Decision("two", id="d1", status="proposed"),
        ],
    )
    with pytest.raises(ValueError, match="duplicate"):
        approve_decision(state, "d1")


# --- producers: malformed existing bucket ---


def test_merge_items_rejects_malformed_existing_bucket():
    item = {"kind": "DECISION", "speaker": "R", "text": "ship"}
    with pytest.raises(ValueError, match="transcript"):
        _merge_items({"transcript": "legacy text"}, [item])
    with pytest.raises(ValueError, match="transcript"):
        _merge_items({"transcript": {"decisions": "not a list"}}, [item])
    with pytest.raises(ValueError, match="transcript"):
        _merge_items({"transcript": {"decisions": [{"text": "old"}, 3]}}, [item])
