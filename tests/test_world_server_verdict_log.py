"""REJECTED verdicts must be visible in the server log (Prompt 8).

Denials (401/429) have been logged since Day 20, but an invariant
rejection, the audit event this product exists to record, was
returned to the client and written to the verdict log without any
line in the server log: an operator tailing the log could not see
rejections happen. Both routes that can append a REJECTED row
(/v1/update and /v1/resume) log one warning per rejection.
"""

import logging

from fastapi.testclient import TestClient

from world.invariants import monotonic
from world.server import create_app


def _client(tmp_path):
    app = create_app(
        "ops",
        dir=str(tmp_path),
        invariants=[monotonic("n")],
        allow_unauthenticated_writes=True,
    )
    return TestClient(app)


def test_update_rejection_is_logged(tmp_path, caplog):
    client = _client(tmp_path)
    assert client.post("/v1/update", json={"state": {"n": 2}}).status_code == 200
    with caplog.at_level(logging.WARNING, logger="world.server"):
        r = client.post("/v1/update", json={"state": {"n": 1}})
    assert r.status_code == 422
    assert r.json()["status"] == "REJECTED"
    hits = [rec for rec in caplog.records if "rejected" in rec.message]
    assert len(hits) == 1
    assert "/v1/update" in hits[0].message
    assert str(r.json()["seq"]) in hits[0].message


def test_resume_rejection_is_logged(tmp_path, caplog):
    client = _client(tmp_path)
    assert client.post("/v1/update", json={"state": {"n": 1}}).status_code == 200
    assert client.post("/v1/checkpoint", json={"name": "cp"}).status_code == 200
    assert client.post("/v1/update", json={"state": {"n": 5}}).status_code == 200
    with caplog.at_level(logging.WARNING, logger="world.server"):
        r = client.post("/v1/resume", json={"name": "cp"})
    assert r.status_code == 422
    assert r.json()["status"] == "REJECTED"
    hits = [rec for rec in caplog.records if "rejected" in rec.message]
    assert len(hits) == 1
    assert "/v1/resume" in hits[0].message


def test_committed_update_is_not_logged_as_rejected(tmp_path, caplog):
    client = _client(tmp_path)
    with caplog.at_level(logging.WARNING, logger="world.server"):
        r = client.post("/v1/update", json={"state": {"n": 1}})
    assert r.status_code == 200
    assert not [rec for rec in caplog.records if "rejected" in rec.message]
