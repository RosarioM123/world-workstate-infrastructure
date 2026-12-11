"""Signed events: per-actor Ed25519 event signing and chain checks."""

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
PK_A = ed25519.publickey(SK_A)
PK_B = ed25519.publickey(SK_B)


def _registry() -> ActorRegistry:
    reg = ActorRegistry()
    reg.register(
        Actor("alice", roles={Role.CONTRIBUTOR}, public_key_hex=PK_A.hex())
    )
    reg.register(
        Actor("bob", roles={Role.APPROVER}, public_key_hex=PK_B.hex())
    )
    return reg


def _chain() -> list[SignedEvent]:
    first = sign_event(
        actor_id="alice",
        secret_key=SK_A,
        event_type="decision.proposed",
        payload={"decision": "use webhooks"},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T13:00:00Z",
    )
    second = sign_event(
        actor_id="bob",
        secret_key=SK_B,
        event_type="decision.approved",
        payload={"decision": "use webhooks"},
        prev_hash=first.event_hash,
        timestamp="2026-12-11T13:05:00Z",
    )
    return [first, second]


def test_signed_event_verifies_with_actor_key():
    event = _chain()[0]
    assert verify_event(event, PK_A)
    assert not verify_event(event, PK_B)


def test_event_hash_is_deterministic():
    assert _chain()[0].event_hash == _chain()[0].event_hash


def test_payload_key_order_does_not_change_signature():
    a = sign_event(
        actor_id="alice",
        secret_key=SK_A,
        event_type="note",
        payload={"x": 1, "y": 2},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T13:00:00Z",
    )
    b = sign_event(
        actor_id="alice",
        secret_key=SK_A,
        event_type="note",
        payload={"y": 2, "x": 1},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T13:00:00Z",
    )
    assert a.event_hash == b.event_hash
    assert a.signature_hex == b.signature_hex


def test_valid_chain_verifies_against_registry():
    report = verify_chain(_chain(), _registry())
    assert report.ok
    assert report.checked == 2
    assert report.failures == []


def test_event_round_trips_through_dict():
    event = _chain()[1]
    clone = SignedEvent.from_dict(event.to_dict())
    assert clone == event
    assert verify_event(clone, PK_B)
