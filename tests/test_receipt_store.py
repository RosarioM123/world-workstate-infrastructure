"""Tests for world.receipts: the durable receipt store (Bet 1, O1).

The store models the external system's side of the idempotency
contract: first receipt for a key wins, an identical replay returns
the stored receipt, and a conflicting receipt for the same key is
rejected loudly instead of overwriting evidence.
"""

from __future__ import annotations

import pytest

from world import transactions as tx
from world.receipts import InMemoryReceiptStore, ReceiptConflictError


def _receipt(key="txkey-t1", amount=10):
    return {"idempotency_key": key, "status": "done", "amount": amount}


def test_record_and_get_roundtrip():
    store = InMemoryReceiptStore()
    stored = store.record(_receipt())
    assert stored == _receipt()
    assert store.get("txkey-t1") == _receipt()
    assert store.get("txkey-missing") is None
    assert len(store) == 1


def test_identical_replay_is_idempotent():
    store = InMemoryReceiptStore()
    store.record(_receipt())
    again = store.record(_receipt())
    assert again == _receipt()
    assert len(store) == 1


def test_conflicting_receipt_for_same_key_rejected_original_kept():
    store = InMemoryReceiptStore()
    store.record(_receipt(amount=10))
    with pytest.raises(ReceiptConflictError):
        store.record(_receipt(amount=999))
    assert store.get("txkey-t1")["amount"] == 10


def test_recorded_receipt_is_copied_not_aliased():
    store = InMemoryReceiptStore()
    receipt = _receipt()
    store.record(receipt)
    receipt["amount"] = 999
    assert store.get("txkey-t1")["amount"] == 10
    fetched = store.get("txkey-t1")
    fetched["amount"] = 555
    assert store.get("txkey-t1")["amount"] == 10


@pytest.mark.parametrize(
    "bad",
    [None, "receipt", [], {}, {"idempotency_key": ""}, {"idempotency_key": 7}],
)
def test_malformed_receipt_rejected(bad):
    store = InMemoryReceiptStore()
    with pytest.raises((TypeError, ValueError)):
        store.record(bad)
    assert len(store) == 0


def test_store_lookup_drives_reconcile(tmp_path):
    # End to end: executor crashes after the external action; the
    # receipt store is the lookup a successor reconciles against.
    from world import World

    world = World("receipt-e2e", dir=tmp_path)
    tx.propose(world, "t1", "pay", {"amount": 10}, actor="agent-a")
    tx.authorize(world, "t1", actor="agent-a")
    key = tx.begin_execution(world, "t1", actor="agent-a")
    store = InMemoryReceiptStore()
    store.record(_receipt(key))
    assert tx.reconcile(world, "t1", store.lookup, actor="agent-b") == "observed"
    assert tx.get_transaction(world, "t1")["receipt"]["amount"] == 10
