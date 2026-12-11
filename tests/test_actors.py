"""Per-actor RBAC: registry, roles, permissions, revocation."""

import pytest

from world.actors import (
    Actor,
    ActorRegistry,
    Permission,
    PermissionDenied,
    Role,
)


def _registry() -> ActorRegistry:
    reg = ActorRegistry()
    reg.register(Actor("alice", roles={Role.CONTRIBUTOR}))
    reg.register(Actor("bob", roles={Role.APPROVER}))
    reg.register(Actor("root", roles={Role.ADMIN}))
    reg.register(Actor("eve", roles={Role.VIEWER}))
    return reg


def test_contributor_can_propose_not_approve():
    reg = _registry()
    assert reg.can("alice", Permission.PROPOSE)
    assert reg.can("alice", Permission.READ)
    assert not reg.can("alice", Permission.APPROVE)


def test_approver_can_approve_not_execute():
    reg = _registry()
    assert reg.can("bob", Permission.APPROVE)
    assert not reg.can("bob", Permission.EXECUTE)


def test_admin_has_every_permission():
    reg = _registry()
    for perm in Permission:
        assert reg.can("root", perm), perm


def test_viewer_is_read_only():
    reg = _registry()
    assert reg.can("eve", Permission.READ)
    for perm in Permission:
        if perm is not Permission.READ:
            assert not reg.can("eve", perm), perm


def test_unknown_actor_has_no_permissions():
    reg = _registry()
    assert not reg.can("mallory", Permission.READ)
    with pytest.raises(PermissionDenied):
        reg.require("mallory", Permission.READ)


def test_require_raises_with_actor_and_permission_named():
    reg = _registry()
    with pytest.raises(PermissionDenied, match="alice.*approve"):
        reg.require("alice", Permission.APPROVE)


def test_revoked_actor_loses_all_permissions():
    reg = _registry()
    reg.revoke("root")
    for perm in Permission:
        assert not reg.can("root", perm), perm
    with pytest.raises(PermissionDenied, match="revoked"):
        reg.require("root", Permission.READ)


def test_duplicate_registration_is_rejected():
    reg = _registry()
    with pytest.raises(ValueError, match="already registered"):
        reg.register(Actor("alice", roles={Role.ADMIN}))


def test_actor_id_must_be_nonempty_string():
    with pytest.raises(ValueError):
        Actor("", roles={Role.VIEWER})
    with pytest.raises(ValueError):
        Actor(123, roles={Role.VIEWER})  # type: ignore[arg-type]


def test_actor_with_no_roles_can_do_nothing():
    reg = ActorRegistry()
    reg.register(Actor("nobody"))
    assert not reg.can("nobody", Permission.READ)


def test_multiple_roles_union_permissions():
    reg = ActorRegistry()
    reg.register(Actor("sam", roles={Role.CONTRIBUTOR, Role.EXECUTOR}))
    assert reg.can("sam", Permission.PROPOSE)
    assert reg.can("sam", Permission.EXECUTE)
    assert not reg.can("sam", Permission.APPROVE)


def test_registry_round_trips_through_dict():
    reg = _registry()
    reg.revoke("eve")
    clone = ActorRegistry.from_dict(reg.to_dict())
    assert clone.can("alice", Permission.PROPOSE)
    assert not clone.can("eve", Permission.READ)
    assert clone.get("bob").roles == frozenset({Role.APPROVER})
