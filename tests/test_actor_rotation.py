"""Actor strictness and key rotation (Day 30 16:00 ramp).

Probed: Actor.from_dict coerces revoked "false" to True and roles
None to a raw TypeError. Rotation did not exist: replacing a key
would break verification of every historical event, because
verify_chain only knew the current key.
"""

import pytest

from world import ed25519
from world.actors import Actor, ActorRegistry, Permission, Role
from world.signed_events import (
    GENESIS_PREV_HASH,
    make_rotation_certificate,
    sign_event,
    verify_chain,
    verify_rotation_certificate,
)

SK_OLD = b"\x01" * 32
SK_NEW = b"\x02" * 32
PK_OLD = ed25519.publickey(SK_OLD).hex()
PK_NEW = ed25519.publickey(SK_NEW).hex()


def _registry():
    registry = ActorRegistry()
    registry.register(
        Actor("alice", frozenset({Role.CONTRIBUTOR}), public_key_hex=PK_OLD)
    )
    return registry


def _event(secret, prev=GENESIS_PREV_HASH, note="hi"):
    return sign_event(
        actor_id="alice",
        secret_key=secret,
        event_type="note",
        payload={"note": note},
        prev_hash=prev,
        timestamp="2026-12-11T16:00:00Z",
    )


@pytest.mark.parametrize("revoked", ["false", "true", 0, 1, None, []])
def test_from_dict_rejects_non_bool_revoked(revoked):
    with pytest.raises((TypeError, ValueError)):
        Actor.from_dict({"actor_id": "a", "revoked": revoked})


@pytest.mark.parametrize("roles", [None, "admin", [1], ["nope"], {"admin": True}])
def test_from_dict_rejects_bad_roles(roles):
    with pytest.raises((TypeError, ValueError)):
        Actor.from_dict({"actor_id": "a", "roles": roles})


def test_from_dict_rejects_unknown_keys():
    with pytest.raises((TypeError, ValueError)):
        Actor.from_dict({"actor_id": "a", "is_admin": True})


def test_public_key_hex_normalized_lowercase():
    actor = Actor("a", public_key_hex=PK_OLD.upper())
    assert actor.public_key_hex == PK_OLD


def test_actor_rejects_non_bool_revoked_and_bad_previous_keys():
    with pytest.raises((TypeError, ValueError)):
        Actor("a", revoked="false")  # type: ignore[arg-type]
    with pytest.raises((TypeError, ValueError)):
        Actor("a", previous_public_key_hexes=("zz",))
    with pytest.raises((TypeError, ValueError)):
        Actor("a", public_key_hex=PK_OLD, previous_public_key_hexes=(PK_OLD,))


def test_registry_rejects_non_actor_and_bad_permission():
    registry = ActorRegistry()
    with pytest.raises((TypeError, ValueError)):
        registry.register({"actor_id": "a"})  # type: ignore[arg-type]
    registry.register(Actor("a", frozenset({Role.VIEWER})))
    with pytest.raises((TypeError, ValueError)):
        registry.can("a", "read")  # type: ignore[arg-type]
    assert registry.can("a", Permission.READ)


def test_rotate_key_keeps_history_verifiable():
    registry = _registry()
    before = _event(SK_OLD)
    rotated = registry.rotate_key("alice", PK_NEW)
    assert rotated.public_key_hex == PK_NEW
    assert rotated.previous_public_key_hexes == (PK_OLD,)
    after = _event(SK_NEW, prev=before.event_hash, note="after")
    report = verify_chain([before, after], registry)
    assert report.ok, report.failures


def test_rotate_key_rejects_same_revoked_unknown_and_bad_key():
    registry = _registry()
    with pytest.raises((TypeError, ValueError)):
        registry.rotate_key("alice", PK_OLD)
    with pytest.raises((TypeError, ValueError)):
        registry.rotate_key("alice", "zz")
    with pytest.raises((TypeError, ValueError)):
        registry.rotate_key("nobody", PK_NEW)
    registry.revoke("alice")
    with pytest.raises((TypeError, ValueError)):
        registry.rotate_key("alice", PK_NEW)


def test_rotation_round_trips_through_dict():
    registry = _registry()
    registry.rotate_key("alice", PK_NEW)
    restored = ActorRegistry.from_dict(registry.to_dict())
    assert restored.get("alice") == registry.get("alice")


def test_old_key_still_flagged_after_revocation():
    registry = _registry()
    before = _event(SK_OLD)
    registry.rotate_key("alice", PK_NEW)
    registry.revoke("alice")
    report = verify_chain([before], registry)
    assert not report.ok
    assert any("revoked" in failure for failure in report.failures)


def test_rotation_certificate_signed_by_old_key():
    cert = make_rotation_certificate(
        actor_id="alice",
        old_secret_key=SK_OLD,
        new_public_key_hex=PK_NEW,
        timestamp="2026-12-11T16:00:00Z",
    )
    assert verify_rotation_certificate(cert, PK_OLD)
    assert not verify_rotation_certificate(cert, PK_NEW)
    tampered = dict(cert, new_public_key_hex=ed25519.publickey(b"\x03" * 32).hex())
    assert not verify_rotation_certificate(tampered, PK_OLD)
    assert not verify_rotation_certificate({"junk": 1}, PK_OLD)
    assert not verify_rotation_certificate(cert, "zz")


def test_chain_tip_pinning_detects_truncation():
    registry = _registry()
    first = _event(SK_OLD)
    second = _event(SK_OLD, prev=first.event_hash, note="two")
    assert verify_chain([first, second], registry, expected_tip=second.event_hash).ok
    truncated = verify_chain([first], registry, expected_tip=second.event_hash)
    assert not truncated.ok
    assert any("tip" in failure for failure in truncated.failures)
    wrong_len = verify_chain([first], registry, expected_length=2)
    assert not wrong_len.ok
    assert verify_chain([], registry, expected_tip=GENESIS_PREV_HASH).ok
