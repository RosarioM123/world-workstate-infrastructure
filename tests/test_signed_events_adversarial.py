"""Adversarial signed events: tamper, reorder, impersonate, revoke."""

import dataclasses

import pytest

from world import ed25519
from world.actors import Actor, ActorRegistry, Role
from world.signed_events import (
    GENESIS_PREV_HASH,
    SignedEvent,
    sign_event,
    verify_chain,
    verify_event,
)

SK_A = bytes(range(32))
SK_B = bytes(range(32, 64))
SK_M = bytes(range(64, 96))
PK_A = ed25519.publickey(SK_A)
PK_B = ed25519.publickey(SK_B)


def _registry() -> ActorRegistry:
    reg = ActorRegistry()
    reg.register(Actor("alice", roles={Role.CONTRIBUTOR}, public_key_hex=PK_A.hex()))
    reg.register(Actor("bob", roles={Role.APPROVER}, public_key_hex=PK_B.hex()))
    return reg


def _chain() -> list[SignedEvent]:
    first = sign_event(
        actor_id="alice",
        secret_key=SK_A,
        event_type="decision.proposed",
        payload={"amount": 100},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T13:00:00Z",
    )
    second = sign_event(
        actor_id="bob",
        secret_key=SK_B,
        event_type="decision.approved",
        payload={"amount": 100},
        prev_hash=first.event_hash,
        timestamp="2026-12-11T13:05:00Z",
    )
    return [first, second]


def test_tampered_payload_fails_verification():
    event = dataclasses.replace(_chain()[0], payload={"amount": 100000})
    assert not verify_event(event, PK_A)
    report = verify_chain([event], _registry())
    assert not report.ok
    assert any("signature" in failure for failure in report.failures)


def test_reordered_chain_fails_linkage():
    first, second = _chain()
    report = verify_chain([second, first], _registry())
    assert not report.ok
    assert any("prev_hash" in failure for failure in report.failures)


def test_dropped_middle_event_fails_linkage():
    first, second = _chain()
    third = sign_event(
        actor_id="alice",
        secret_key=SK_A,
        event_type="decision.executed",
        payload={"amount": 100},
        prev_hash=second.event_hash,
        timestamp="2026-12-11T13:10:00Z",
    )
    report = verify_chain([first, third], _registry())
    assert not report.ok


def test_impersonation_with_wrong_key_fails():
    forged = sign_event(
        actor_id="alice",
        secret_key=SK_M,
        event_type="decision.proposed",
        payload={"amount": 100},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T13:00:00Z",
    )
    report = verify_chain([forged], _registry())
    assert not report.ok
    assert any("signature" in failure for failure in report.failures)


def test_unregistered_actor_fails():
    event = sign_event(
        actor_id="mallory",
        secret_key=SK_M,
        event_type="decision.proposed",
        payload={},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T13:00:00Z",
    )
    report = verify_chain([event], _registry())
    assert not report.ok
    assert any("not registered" in failure for failure in report.failures)


def test_revoked_actor_events_are_flagged():
    reg = _registry()
    reg.revoke("bob")
    report = verify_chain(_chain(), reg)
    assert not report.ok
    assert any("revoked" in failure for failure in report.failures)


def test_actor_without_key_cannot_sign_for_chain():
    reg = _registry()
    reg.register(Actor("carol", roles={Role.CONTRIBUTOR}))
    event = sign_event(
        actor_id="carol",
        secret_key=SK_M,
        event_type="note",
        payload={},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T13:00:00Z",
    )
    report = verify_chain([event], reg)
    assert not report.ok
    assert any("no registered public key" in f for f in report.failures)


def test_from_dict_rejects_hash_mismatch():
    record = _chain()[0].to_dict()
    record["payload"] = {"amount": 999}
    with pytest.raises(ValueError, match="hash does not match"):
        SignedEvent.from_dict(record)


def test_garbage_signature_hex_verifies_false_not_raises():
    event = dataclasses.replace(_chain()[0], signature_hex="zz")
    assert not verify_event(event, PK_A)


def test_empty_chain_is_ok():
    report = verify_chain([], _registry())
    assert report.ok and report.checked == 0
