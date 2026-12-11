"""Receipt and saga hardening (Day 30 16:00 ramp).

Probed gaps: the in-memory receipt store accepts receipts SQLite
coerces or rejects (int keys, NaN), so parity between the two
stores is false; prune_before(NaN) silently deletes nothing;
saga step payloads carrying saga_id/step_index are silently
clobbered; a saga whose completed steps are all uncompensatable
stays needs_compensation forever with no blocked signal.
"""

import pytest

from world import transactions as tx
from world.core import World
from world.receipts import InMemoryReceiptStore, SqliteReceiptStore
from world.sagas import begin_compensation, create_saga, plan_compensation, saga_status


def _stores(tmp_path):
    return [InMemoryReceiptStore(), SqliteReceiptStore(tmp_path / "r.db")]


@pytest.mark.parametrize(
    "receipt",
    [
        {"idempotency_key": "k", 1: "int key"},
        {"idempotency_key": "k", "amount": float("nan")},
        {"idempotency_key": "k", "amount": float("inf")},
        {"idempotency_key": "k", "blob": b"bytes"},
        {"idempotency_key": "k", "nested": {2: "x"}},
    ],
)
def test_both_stores_reject_non_json_receipts(tmp_path, receipt):
    for store in _stores(tmp_path):
        with pytest.raises((TypeError, ValueError)):
            store.record(receipt)
        assert len(store) == 0


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), True, "now", None])
def test_prune_before_validates_timestamp(tmp_path, bad):
    for store in _stores(tmp_path):
        with pytest.raises((TypeError, ValueError)):
            store.prune_before(bad)


def test_get_rejects_non_string_key(tmp_path):
    for store in _stores(tmp_path):
        with pytest.raises((TypeError, ValueError)):
            store.get(7)  # type: ignore[arg-type]


def test_saga_payload_reserved_keys_not_silently_clobbered(tmp_path):
    world = World("t", dir=str(tmp_path))
    with pytest.raises((TypeError, ValueError)):
        create_saga(
            world,
            "s-1",
            [
                {
                    "tx_id": "t-1",
                    "kind": "pay",
                    "payload": {"saga_id": "someone-else"},
                }
            ],
            actor="alice",
        )
    assert tx.list_transactions(world) == []


def _complete(world, tx_id):
    tx.authorize(world, tx_id, actor="alice")
    key = tx.begin_execution(world, tx_id, actor="alice")
    tx.record_observation(
        world,
        tx_id,
        {"idempotency_key": key, "outcome": "done"},
        actor="alice",
    )
    tx.verify(world, tx_id, lambda receipt, payload: True, actor="alice")
    tx.commit(world, tx_id, actor="alice")


def test_uncompensatable_saga_reports_blocked_not_endless_need(tmp_path):
    world = World("t", dir=str(tmp_path))
    create_saga(
        world,
        "s-1",
        [
            {"tx_id": "t-1", "kind": "pay", "payload": {}},
            {
                "tx_id": "t-2",
                "kind": "pay",
                "payload": {},
                "compensation": {"kind": "refund", "payload": {}},
            },
        ],
        actor="alice",
    )
    _complete(world, "t-1")
    tx.abort(world, "t-2", actor="alice", reason="failed")
    plan = plan_compensation(world, "s-1")
    assert plan["plan"] == []
    assert plan["uncompensatable"] == ["t-1"]
    assert begin_compensation(world, "s-1", actor="alice") == []
    status = saga_status(world, "s-1")
    assert status["overall"] == "compensation_blocked"
    assert status["uncompensatable"] == ["t-1"]
