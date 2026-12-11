"""Per-actor role-based access control.

Prompt 9 Priority 4 (policy enforcement) and Priority 3
(authenticated actors): before this module, every WORLD API that
took an ``actor`` string trusted it. Any caller could pass
``actor="admin"`` and authorize or execute a transaction. This
module gives actors an identity record (id, roles, optional
Ed25519 public key, revocation flag) and a registry that answers
permission questions deterministically.

Scope and limits, stated plainly:

- This is an authorization model, not authentication. Holding an
  actor id proves nothing; pair it with signed events
  (``world.signed_events``) so an actor's actions are bound to a
  key only that actor holds.
- The registry is in-memory and serializable to a plain dict so
  it can live inside WORLD state. Persisting it there means the
  hash chain covers registry changes like any other state.
- Revocation is one-way in this API. Reinstating an actor is a
  deliberate new registration under a new id, so audit history
  never has to reinterpret a revoked period.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

__all__ = [
    "REGISTRY_KEY",
    "ROLE_PERMISSIONS",
    "Actor",
    "ActorRegistry",
    "Permission",
    "PermissionDenied",
    "Role",
    "load_registry",
    "save_registry",
]


class Permission(Enum):
    READ = "read"
    PROPOSE = "propose"
    APPROVE = "approve"
    EXECUTE = "execute"
    VERIFY = "verify"
    ADMIN = "admin"


class Role(Enum):
    VIEWER = "viewer"
    CONTRIBUTOR = "contributor"
    APPROVER = "approver"
    EXECUTOR = "executor"
    VERIFIER = "verifier"
    ADMIN = "admin"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.VIEWER: frozenset({Permission.READ}),
    Role.CONTRIBUTOR: frozenset({Permission.READ, Permission.PROPOSE}),
    Role.APPROVER: frozenset({Permission.READ, Permission.APPROVE}),
    Role.EXECUTOR: frozenset({Permission.READ, Permission.EXECUTE}),
    Role.VERIFIER: frozenset({Permission.READ, Permission.VERIFY}),
    Role.ADMIN: frozenset(Permission),
}


class PermissionDenied(Exception):
    """Raised when an actor lacks a required permission."""


@dataclass(frozen=True)
class Actor:
    """One authenticated-actor identity record.

    ``public_key_hex`` is the actor's Ed25519 public key (64 hex
    chars) when the actor signs events; ``None`` for actors that
    only appear in policy checks.
    """

    actor_id: str
    roles: frozenset[Role] = frozenset()
    public_key_hex: str | None = None
    revoked: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.actor_id, str):
            raise TypeError("actor_id must be a string")
        if not self.actor_id.strip():
            raise ValueError("actor_id must be nonempty")
        roles = frozenset(self.roles)
        for role in roles:
            if not isinstance(role, Role):
                raise TypeError(f"roles must be Role values, got {role!r}")
        object.__setattr__(self, "roles", roles)
        if self.public_key_hex is not None:
            try:
                raw = bytes.fromhex(self.public_key_hex)
            except (TypeError, ValueError) as exc:
                raise ValueError("public_key_hex must be hex") from exc
            if len(raw) != 32:
                raise ValueError("public_key_hex must encode 32 bytes")

    @property
    def permissions(self) -> frozenset[Permission]:
        if self.revoked:
            return frozenset()
        granted: set[Permission] = set()
        for role in self.roles:
            granted |= ROLE_PERMISSIONS[role]
        return frozenset(granted)

    def to_dict(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "roles": sorted(role.value for role in self.roles),
            "public_key_hex": self.public_key_hex,
            "revoked": self.revoked,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Actor:
        if not isinstance(data, dict):
            raise TypeError("actor record must be a dict")
        if "actor_id" not in data:
            raise ValueError("actor record is missing actor_id")
        return cls(
            actor_id=data["actor_id"],
            roles=frozenset(Role(value) for value in data.get("roles", [])),
            public_key_hex=data.get("public_key_hex"),
            revoked=bool(data.get("revoked", False)),
        )


@dataclass
class ActorRegistry:
    """Deterministic permission oracle over registered actors."""

    _actors: dict[str, Actor] = field(default_factory=dict)

    def register(self, actor: Actor) -> Actor:
        if actor.actor_id in self._actors:
            raise ValueError(f"actor {actor.actor_id!r} already registered")
        self._actors[actor.actor_id] = actor
        return actor

    def get(self, actor_id: str) -> Actor | None:
        return self._actors.get(actor_id)

    def revoke(self, actor_id: str) -> Actor:
        actor = self._actors.get(actor_id)
        if actor is None:
            raise ValueError(f"unknown actor {actor_id!r}")
        revoked = Actor(
            actor_id=actor.actor_id,
            roles=actor.roles,
            public_key_hex=actor.public_key_hex,
            revoked=True,
        )
        self._actors[actor_id] = revoked
        return revoked

    def can(self, actor_id: str, permission: Permission) -> bool:
        actor = self._actors.get(actor_id)
        if actor is None:
            return False
        return permission in actor.permissions

    def require(self, actor_id: str, permission: Permission) -> Actor:
        actor = self._actors.get(actor_id)
        if actor is None:
            raise PermissionDenied(
                f"actor {actor_id!r} is not registered; "
                f"permission {permission.value!r} denied"
            )
        if actor.revoked:
            raise PermissionDenied(
                f"actor {actor_id!r} is revoked; permission {permission.value!r} denied"
            )
        if permission not in actor.permissions:
            raise PermissionDenied(
                f"actor {actor_id!r} lacks permission {permission.value!r}"
            )
        return actor

    def actor_ids(self) -> list[str]:
        return sorted(self._actors)

    def to_dict(self) -> dict[str, Any]:
        return {
            "actors": [
                self._actors[actor_id].to_dict() for actor_id in self.actor_ids()
            ]
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActorRegistry:
        if not isinstance(data, dict) or not isinstance(data.get("actors"), list):
            raise TypeError("registry record must be {'actors': [...]}")
        registry = cls()
        for entry in data["actors"]:
            registry.register(Actor.from_dict(entry))
        return registry


REGISTRY_KEY = "actors"


def save_registry(world: Any, registry: ActorRegistry, *, actor: str) -> int:
    """Persist the registry under the reserved ``actors`` document key.

    Returns the new WORLD version. The write is judged and
    hash-chained like any other, so registry history is auditable.
    """
    doc, version = world.read()
    new_doc = dict(doc)
    new_doc[REGISTRY_KEY] = registry.to_dict()
    return world.update(
        new_doc, actor=actor, note="save actor registry", expected_version=version
    )


def load_registry(world: Any) -> ActorRegistry | None:
    """Load the persisted registry, or None if none was saved."""
    raw = world.state().get(REGISTRY_KEY)
    if raw is None:
        return None
    return ActorRegistry.from_dict(raw)
