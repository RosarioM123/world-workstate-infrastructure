"""Failure-injection: crash recovery across the transaction stack.

Simulated external system (labeled simulated; no real external
service): it honors idempotency keys through a SqliteReceiptStore
and counts how many times the action actually ran. The property
under test is the O1 claim: after an executor crash at any point,
reconciliation by a successor never causes a second execution.
"""

from __future__ import annotations

import pytest

from world import World
from world import transactions as tx
from world.receipts import SqliteReceiptStore


class SimulatedExternal:
    """External system double: dedups by idempotency key via receipts."""

    def __init__(self, store):
        self.store = store
        self.executions = 0

    def perform(self, idempotency_key, amount):
        existing = self.store.get(idempotency_key)
        if existing is not None:
            return existing
        self.executions += 1
        return self.store.record(
            {"idempotency_key": idempotency_key, "status": "done", "amount": amount}
        )


@pytest.fixture()
def rig(tmp_path):
    world = World("crash-tx", dir=tmp_path)
    store = SqliteReceiptStore(tmp_path / "receipts.db")
    external = SimulatedExternal(store)
    yield world, store, external
    store.close()


def _executing(world, tx_id="pay-1"):
    tx.propose(world, tx_id, "pay", {"amount": 50}, actor="agent-a")
    tx.authorize(world, tx_id, actor="agent-a")
    return tx.begin_execution(world, tx_id, actor="agent-a")


def test_crash_after_external_action_reconciles_without_duplicate(rig):
    world, store, external = rig
    key = _executing(world)
    external.perform(key, 50)
    # Executor crashes here: no observation recorded.
    report = tx.reconcile_all(world, store.lookup, actor="agent-b")
    assert report["observed"] == ["pay-1"]
    assert external.executions == 1
    rec = tx.get_transaction(world, "pay-1")
    assert rec["receipt"]["amount"] == 50
    tx.verify(world, "pay-1", lambda r, p: r["amount"] == p["amount"], actor="agent-b")
    tx.commit(world, "pay-1", actor="agent-b")
    assert external.executions == 1


def test_crash_before_external_action_retries_exactly_once(rig):
    world, store, external = rig
    _executing(world)
    # Executor crashes before calling the external system.
    report = tx.reconcile_all(world, store.lookup, actor="agent-b")
    assert report["retryable"] == ["pay-1"]
    key = tx.begin_execution(world, "pay-1", actor="agent-b")
    receipt = external.perform(key, 50)
    tx.record_observation(world, "pay-1", receipt, actor="agent-b")
    assert external.executions == 1
    assert tx.get_transaction(world, "pay-1")["attempts"] == 2


def test_unreachable_receipt_store_never_authorizes_retry(rig):
    world, _store, external = rig
    key = _executing(world)
    external.perform(key, 50)

    def down(_key):
        raise ConnectionError("receipt store unreachable")

    report = tx.reconcile_all(world, down, actor="agent-b")
    assert report["unknown"] == ["pay-1"]
    assert tx.get_transaction(world, "pay-1")["status"] == tx.NEEDS_REVIEW
    with pytest.raises(tx.TransactionError):
        tx.begin_execution(world, "pay-1", actor="agent-b")
    assert external.executions == 1
