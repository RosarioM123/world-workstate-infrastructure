"""Prompt 9 Priority 1: evidence-backed state entities.

Acceptance tests for the first-class Source, Claim, Artifact, and
VerificationResult objects (docs/EVIDENCE_MODEL.md). Claims stop
being free text inside evidence items: they are linkable,
contestable, revisable objects resting on evidence that can
support or contradict them, from sources whose content is
hash-pinned. States stored before these entities existed must
still load, with the new sections empty.
"""

import pytest

from world import (
    AgentState,
    Artifact,
    Claim,
    Decision,
    Evidence,
    Source,
    Task,
    VerificationResult,
    World,
    content_hash_for,
    load_state,
    save_state,
)
from world.handoff import HANDOFF_KEY, validate_state

ABC_SHA256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def _world_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("WORLD_DIR", str(tmp_path))


def _rich_state() -> AgentState:
    return AgentState(
        objective="Evaluate the battery supplier claims",
        sources=[
            Source(
                reference="filings/north-q3.pdf",
                id="src-north",
                title="North Q3 filing",
                kind="document",
                content_hash=content_hash_for("north revenue 10M"),
                retrieved_by="agent-a",
                retrieved_at="2026-12-01T09:00:00Z",
            )
        ],
        evidence=[
            Evidence(
                claim="North reported 10M revenue in Q3",
                source="filings/north-q3.pdf",
                id="ev-north",
                kind="document",
                source_id="src-north",
            ),
            Evidence(
                claim="A trade blog says North revenue was 8M",
                source="blog.example/north",
                id="ev-blog",
                kind="document",
                stance="contradicts",
            ),
        ],
        claims=[
            Claim(
                text="North generates about 10M per quarter",
                id="c-revenue",
                confidence="high",
                verification="verified",
                evidence_ids=["ev-north", "ev-blog"],
                asserted_by="agent-a",
                asserted_at="2026-12-01T09:05:00Z",
            )
        ],
        decisions=[
            Decision(
                text="Shortlist North",
                rationale="Revenue claim is evidenced",
                id="d-shortlist",
                evidence_ids=["ev-north"],
                claim_ids=["c-revenue"],
            )
        ],
        tasks=[Task(title="Call North", id="t-call")],
        artifacts=[
            Artifact(
                location="reports/north-memo.md",
                id="art-memo",
                kind="memo",
                title="North memo",
                produced_by="t-call",
                content_hash=content_hash_for("memo body"),
            )
        ],
        verifications=[
            VerificationResult(
                subject_id="src-north",
                subject_kind="source",
                check="content_hash",
                outcome="passed",
                id="v-1",
                verified_by="agent-b",
                verified_at="2026-12-01T10:00:00Z",
            )
        ],
    )


def test_content_hash_for_known_vector_and_types():
    assert content_hash_for("abc") == ABC_SHA256
    assert content_hash_for(b"abc") == ABC_SHA256
    with pytest.raises(TypeError):
        content_hash_for(123)


def test_new_entities_roundtrip_through_save_and_load(tmp_path, monkeypatch):
    _world_dir(tmp_path, monkeypatch)
    saved = _rich_state()
    assert save_state("job-e1", saved, actor="agent-a") == 1
    loaded = load_state("job-e1")
    assert loaded == saved
    assert loaded.sources[0].content_hash == content_hash_for("north revenue 10M")
    assert loaded.claims[0].evidence_ids == ["ev-north", "ev-blog"]
    assert loaded.evidence[1].stance == "contradicts"
    assert loaded.decisions[0].claim_ids == ["c-revenue"]
    assert loaded.artifacts[0].produced_by == "t-call"
    assert loaded.verifications[0].outcome == "passed"


def test_old_format_state_without_new_sections_still_loads(tmp_path, monkeypatch):
    _world_dir(tmp_path, monkeypatch)
    old = {
        "objective": "Legacy job",
        "decisions": [{"text": "Old decision", "id": "d-old"}],
        "evidence": [{"claim": "Old finding", "id": "e-old"}],
        "open_questions": [],
        "next_actions": [],
        "assumptions": [],
        "tasks": [],
    }
    world = World("job-e2")
    world.update({HANDOFF_KEY: old}, actor="agent-a")
    loaded = load_state("job-e2")
    assert loaded.sources == []
    assert loaded.claims == []
    assert loaded.artifacts == []
    assert loaded.verifications == []
    # Pre-Prompt 9 evidence means "supports" with no typed source.
    assert loaded.evidence[0].stance == "supports"
    assert loaded.evidence[0].source_id is None
    assert loaded.decisions[0].claim_ids == []


def test_source_content_hash_must_be_a_sha256_digest():
    with pytest.raises(ValueError, match="content_hash"):
        Source(reference="x", content_hash="not-a-hash")
    with pytest.raises(ValueError, match="content_hash"):
        Artifact(location="x", content_hash="ABCD")
    Source(reference="x", content_hash="")
    Source(reference="x", content_hash=ABC_SHA256)


def test_claim_field_validation():
    with pytest.raises(ValueError, match="claim status"):
        Claim(text="x", status="proven")
    with pytest.raises(ValueError, match="claim confidence"):
        Claim(text="x", confidence="certain")
    with pytest.raises(ValueError, match="claim verification"):
        Claim(text="x", verification="true")
    with pytest.raises(TypeError):
        Claim(text="x", evidence_ids="ev-1")


def test_evidence_stance_validation_and_defaults():
    with pytest.raises(ValueError, match="stance"):
        Evidence(claim="x", stance="refutes")
    item = Evidence(claim="x")
    assert item.stance == "supports"
    assert item.source_id is None


def test_verification_result_validation():
    with pytest.raises(ValueError, match="outcome"):
        VerificationResult(subject_id="c1", check="content_hash", outcome="ok")
    with pytest.raises(ValueError, match="subject kind"):
        VerificationResult(
            subject_id="c1",
            check="content_hash",
            outcome="passed",
            subject_kind="planet",
        )


def test_validation_duplicate_ids_rejected():
    state = _rich_state()
    state.sources.append(Source(reference="other", id="src-north"))
    with pytest.raises(ValueError, match="duplicate source id"):
        validate_state(state)
    state = _rich_state()
    state.claims.append(Claim(text="dupe", id="c-revenue"))
    with pytest.raises(ValueError, match="duplicate claim id"):
        validate_state(state)


def test_validation_claim_links_must_resolve():
    state = _rich_state()
    state.claims[0].evidence_ids = ["ev-missing"]
    with pytest.raises(ValueError, match="unknown evidence id"):
        validate_state(state)
    state = _rich_state()
    state.decisions[0].claim_ids = ["c-missing"]
    with pytest.raises(ValueError, match="unknown claim id"):
        validate_state(state)
    state = _rich_state()
    state.evidence[0].source_id = "src-missing"
    with pytest.raises(ValueError, match="unknown source id"):
        validate_state(state)


def test_validation_claim_supersession_rules():
    def two_claims(first_status, second_supersedes):
        return AgentState(
            objective="x",
            claims=[
                Claim(text="v1", id="c1", status=first_status),
                Claim(text="v2", id="c2", supersedes=second_supersedes),
            ],
        )

    validate_state(two_claims("superseded", "c1"))
    with pytest.raises(ValueError, match="exactly one"):
        validate_state(two_claims("superseded", None))
    with pytest.raises(ValueError, match="supersedes itself"):
        validate_state(
            AgentState(
                objective="x",
                claims=[Claim(text="v1", id="c1", supersedes="c1")],
            )
        )
    with pytest.raises(ValueError, match="cycle"):
        validate_state(
            AgentState(
                objective="x",
                claims=[
                    Claim(text="v1", id="c1", supersedes="c2"),
                    Claim(text="v2", id="c2", supersedes="c1"),
                ],
            )
        )


def test_validation_artifact_and_verification_subjects():
    state = _rich_state()
    state.artifacts[0].produced_by = "t-missing"
    with pytest.raises(ValueError, match="produced_by unknown task"):
        validate_state(state)
    state = _rich_state()
    state.verifications[0].subject_id = "src-missing"
    with pytest.raises(ValueError, match="unknown source id"):
        validate_state(state)


def test_task_can_serve_a_claim():
    state = _rich_state()
    state.tasks[0].serves = ["c-revenue"]
    validate_state(state)
    state.tasks[0].serves = ["c-missing"]
    with pytest.raises(ValueError, match="serves unknown"):
        validate_state(state)


def test_save_state_rejects_a_broken_new_graph(tmp_path, monkeypatch):
    _world_dir(tmp_path, monkeypatch)
    state = _rich_state()
    state.claims[0].evidence_ids = ["ev-missing"]
    with pytest.raises(ValueError, match="unknown evidence id"):
        save_state("job-e3", state, actor="agent-a")
    with pytest.raises(KeyError):
        load_state("job-e3")
