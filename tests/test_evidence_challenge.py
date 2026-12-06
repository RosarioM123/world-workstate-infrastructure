"""Prompt 9 Priority 2, read side: challenged evidence in queries.

Once a challenge is saved, no live conclusion resting on the
challenged evidence may read as settled: provenance support
checks report it as ``evidence_challenged``, the research
challenge report flags it, and the continuation packet carries
the claims and sources a successor needs to see the dispute.
"""

import pytest

from world import (
    AgentState,
    Claim,
    Decision,
    Evidence,
    Source,
    challenge_evidence,
    continuation_packet,
    explain_decision,
    load_state,
    reconstruct_provenance,
    render_packet_text,
    save_state,
    state_diff,
    thesis_challenge_report,
    unsupported_conclusions,
)


def _world_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("WORLD_DIR", str(tmp_path))


def _state() -> AgentState:
    return AgentState(
        objective="Decide the battery supplier",
        sources=[Source(reference="filings/north-q3.pdf", id="src-1", kind="document")],
        evidence=[
            Evidence(claim="North filing says 10M", id="ev-1", source_id="src-1"),
            Evidence(claim="South filing says 9M", id="ev-2"),
        ],
        claims=[
            Claim(text="North revenue is 10M", id="c-1", evidence_ids=["ev-1"]),
            Claim(text="South revenue is 9M", id="c-2", evidence_ids=["ev-2"]),
        ],
        decisions=[
            Decision(text="Shortlist North", id="d-1", claim_ids=["c-1"]),
            Decision(text="Also cite the filing", id="d-2", evidence_ids=["ev-1"]),
            Decision(text="Shortlist South too", id="d-3", claim_ids=["c-2"]),
        ],
    )


def _challenged() -> AgentState:
    new_state, _ = challenge_evidence(
        _state(),
        "ev-1",
        challenge=Evidence(
            claim="Auditor contradicts the North filing",
            id="ev-1-challenge",
            stance="contradicts",
        ),
    )
    return new_state


def test_unsupported_conclusions_flags_challenged_decisions(tmp_path, monkeypatch):
    _world_dir(tmp_path, monkeypatch)
    save_state("job-x1", _state(), actor="agent-a")
    assert unsupported_conclusions("job-x1") == []

    save_state("job-x1", _challenged(), actor="agent-b")
    flagged = unsupported_conclusions("job-x1")
    assert [(row["decision_id"], row["kind"]) for row in flagged] == [
        ("d-1", "evidence_challenged"),
        ("d-2", "evidence_challenged"),
    ]
    assert "ev-1-challenge" in flagged[0]["detail"]
    assert "c-1" in flagged[0]["detail"]


def test_explain_decision_reports_challenged_support(tmp_path, monkeypatch):
    _world_dir(tmp_path, monkeypatch)
    save_state("job-x2", _challenged(), actor="agent-b")
    explained = explain_decision("job-x2", "d-1")
    assert explained["support_status"] == "evidence_challenged"
    clean = explain_decision("job-x2", "d-3")
    assert clean["support_status"] == "supported"


def test_thesis_challenge_report_flags_challenged_decisions():
    report = thesis_challenge_report(_challenged())
    flagged = {
        row["decision_id"]: row["kind"] for row in report["unsupported_decisions"]
    }
    assert flagged == {"d-1": "evidence_challenged", "d-2": "evidence_challenged"}


def test_state_diff_and_provenance_cover_the_new_sections(tmp_path, monkeypatch):
    _world_dir(tmp_path, monkeypatch)
    save_state("job-x3", AgentState(objective="Empty start"), actor="agent-a")
    save_state("job-x3", _state(), actor="agent-a")
    diff = state_diff("job-x3", 1, 2)
    assert [c["id"] for c in diff["claims"]["added"]] == ["c-1", "c-2"]
    assert [s["id"] for s in diff["sources"]["added"]] == ["src-1"]
    provenance = reconstruct_provenance("job-x3")
    assert provenance["claims"]["c-1"]["introduced_seq"] == 2
    assert provenance["sources"]["src-1"]["introduced_by"] == "agent-a"


def test_packet_carries_claims_sources_and_the_dispute(tmp_path, monkeypatch):
    _world_dir(tmp_path, monkeypatch)
    save_state("job-x4", _challenged(), actor="agent-b")
    packet = continuation_packet("job-x4")
    claim = next(c for c in packet["claims"] if c["id"] == "c-1")
    assert claim["status"] == "contested"
    assert claim["verification"] == "disputed"
    assert packet["sources"][0]["reference"] == "filings/north-q3.pdf"
    text = render_packet_text(packet)
    assert "Claims:" in text
    assert "[c-1, contested, confidence medium, verification disputed]" in text
    assert "[contradicts]" in text
    loaded = load_state("job-x4")
    assert loaded.claims[0].status == "contested"
