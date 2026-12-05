"""Server behavior when the storage layer fails (Prompt 8).

A world whose database becomes unavailable mid-flight (directory
removed, disk full) raises sqlite3 errors out of the core. Routes
must answer in the app error shape with a 500, not FastAPI's bare
plain-text 500, and the failure must land in the app log so an
operator can see it.
"""

import logging
import shutil

from fastapi.testclient import TestClient

from world.server import create_app
from world import World


def test_read_route_storage_failure_is_shaped_500(tmp_path, caplog):
    w = World("gone", dir=str(tmp_path))
    w.update({"a": 1}, actor="test")
    app = create_app("gone", dir=str(tmp_path))
    shutil.rmtree(tmp_path)
    client = TestClient(app, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR, logger="world.server"):
        r = client.get("/v1/state")
    assert r.status_code == 500
    body = r.json()
    assert body["error"] == "storage_error"
    assert "detail" in body
    assert any("storage" in rec.message for rec in caplog.records)


def test_write_route_storage_failure_is_shaped_500(tmp_path):
    w = World("gone", dir=str(tmp_path))
    w.update({"a": 1}, actor="test")
    app = create_app(
        "gone", dir=str(tmp_path), api_key="k", allow_unauthenticated_writes=False
    )
    shutil.rmtree(tmp_path)
    client = TestClient(app, raise_server_exceptions=False)
    r = client.post(
        "/v1/update", json={"state": {"a": 2}}, headers={"X-API-Key": "k"}
    )
    assert r.status_code == 500
    assert r.json()["error"] == "storage_error"
