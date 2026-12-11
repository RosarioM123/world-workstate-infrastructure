"""Signed events: authenticated actors over a hash-linked chain.

Prompt 9 Priority 3. A signed event binds an actor id, an event
type, a JSON payload, a timestamp, and the previous event's hash
into one Ed25519 signature. Verification needs only the actor's
public key from the registry (``world.actors``), so a third party
can check who said what without trusting the server that stored
the events.

What this proves and what it does not:

- Proves: the holder of the actor's secret key signed exactly
  this payload in exactly this chain position. Tampering with
  payload, actor, type, timestamp, or order breaks verification.
- Does not prove: the payload is true, the timestamp is honest
  (it is signer-asserted), or the key was not stolen. A valid
  signature is integrity and attribution evidence, never truth.
- Revoked actors: chain verification flags events from revoked
  actors as failures. That is a policy choice, documented here:
  revocation usually means the key is no longer trusted, and
  silently accepting its events would hide exactly the signal a
  verifier needs. Callers who need historical acceptance can
  verify event by event with ``verify_event``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from . import ed25519
from .actors import ActorRegistry

__all__ = [
    "GENESIS_PREV_HASH",
    "ChainReport",
    "SignedEvent",
    "sign_event",
    "verify_chain",
    "append_event",
    "load_events",
    "verify_event",
]

GENESIS_PREV_HASH = "0" * 64
_DOMAIN = "world.signed_event.v1"


def _canonical_bytes(
    actor_id: str,
    event_type: str,
    payload: dict[str, Any],
    prev_hash: str,
    timestamp: str,
) -> bytes:
    body = {
        "domain": _DOMAIN,
        "actor_id": actor_id,
        "event_type": event_type,
        "payload": payload,
        "prev_hash": prev_hash,
        "timestamp": timestamp,
    }
    return json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


@dataclass(frozen=True)
class SignedEvent:
    actor_id: str
    event_type: str
    payload: dict[str, Any]
    prev_hash: str
    timestamp: str
    signature_hex: str

    @property
    def event_hash(self) -> str:
        digest = hashlib.sha256(
            _canonical_bytes(
                self.actor_id,
                self.event_type,
                self.payload,
                self.prev_hash,
                self.timestamp,
            )
        )
        return digest.hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "event_type": self.event_type,
            "payload": self.payload,
            "prev_hash": self.prev_hash,
            "timestamp": self.timestamp,
            "signature_hex": self.signature_hex,
            "event_hash": self.event_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SignedEvent:
        if not isinstance(data, dict):
            raise ValueError("signed event record must be a dict")
        required = (
            "actor_id",
            "event_type",
            "payload",
            "prev_hash",
            "timestamp",
            "signature_hex",
        )
        missing = [key for key in required if key not in data]
        if missing:
            raise ValueError(f"signed event record missing {missing}")
        event = cls(
            actor_id=data["actor_id"],
            event_type=data["event_type"],
            payload=data["payload"],
            prev_hash=data["prev_hash"],
            timestamp=data["timestamp"],
            signature_hex=data["signature_hex"],
        )
        claimed = data.get("event_hash")
        if claimed is not None and claimed != event.event_hash:
            raise ValueError("signed event hash does not match its contents")
        return event


def sign_event(
    *,
    actor_id: str,
    secret_key: bytes,
    event_type: str,
    payload: dict[str, Any],
    prev_hash: str,
    timestamp: str,
) -> SignedEvent:
    if not isinstance(payload, dict):
        raise ValueError("payload must be a dict")
    message = _canonical_bytes(actor_id, event_type, payload, prev_hash, timestamp)
    public_key = ed25519.publickey(secret_key)
    signature = ed25519.signature(message, secret_key, public_key)
    return SignedEvent(
        actor_id=actor_id,
        event_type=event_type,
        payload=payload,
        prev_hash=prev_hash,
        timestamp=timestamp,
        signature_hex=signature.hex(),
    )


def verify_event(event: SignedEvent, public_key: bytes) -> bool:
    try:
        signature = bytes.fromhex(event.signature_hex)
    except (TypeError, ValueError):
        return False
    message = _canonical_bytes(
        event.actor_id,
        event.event_type,
        event.payload,
        event.prev_hash,
        event.timestamp,
    )
    return ed25519.checkvalid(signature, message, public_key)


@dataclass(frozen=True)
class ChainReport:
    ok: bool
    checked: int
    failures: list[str]


def verify_chain(events: list[SignedEvent], registry: ActorRegistry) -> ChainReport:
    """Verify linkage, attribution, and revocation for a full chain."""
    failures: list[str] = []
    expected_prev = GENESIS_PREV_HASH
    for index, event in enumerate(events):
        label = f"event {index} ({event.actor_id}/{event.event_type})"
        if event.prev_hash != expected_prev:
            failures.append(f"{label}: prev_hash does not link to previous event")
        actor = registry.get(event.actor_id)
        if actor is None:
            failures.append(f"{label}: actor is not registered")
        elif actor.revoked:
            failures.append(f"{label}: actor is revoked")
        elif actor.public_key_hex is None:
            failures.append(f"{label}: actor has no registered public key")
        elif not verify_event(event, bytes.fromhex(actor.public_key_hex)):
            failures.append(f"{label}: signature does not verify")
        expected_prev = event.event_hash
    return ChainReport(ok=not failures, checked=len(events), failures=failures)


EVENTS_KEY = "signed_events"


def load_events(world: Any) -> list[SignedEvent]:
    """Load the persisted signed-event log from WORLD state."""
    raw = world.state().get(EVENTS_KEY, [])
    if not isinstance(raw, list):
        raise ValueError(f"document key {EVENTS_KEY!r} is not a list")
    return [SignedEvent.from_dict(entry) for entry in raw]


def append_event(
    world: Any,
    *,
    actor_id: str,
    secret_key: bytes,
    event_type: str,
    payload: dict[str, Any],
    timestamp: str,
) -> SignedEvent:
    """Sign and append one event to the persisted log.

    The previous hash is read from the current log tip inside the
    same optimistic-concurrency write, so concurrent appends retry
    against the new tip instead of forking the chain silently.
    """
    from .core import ConflictError

    last_error: ConflictError | None = None
    for _ in range(8):
        doc, version = world.read()
        raw = doc.get(EVENTS_KEY, [])
        if not isinstance(raw, list):
            raise ValueError(f"document key {EVENTS_KEY!r} is not a list")
        prev_hash = (
            SignedEvent.from_dict(raw[-1]).event_hash if raw else GENESIS_PREV_HASH
        )
        event = sign_event(
            actor_id=actor_id,
            secret_key=secret_key,
            event_type=event_type,
            payload=payload,
            prev_hash=prev_hash,
            timestamp=timestamp,
        )
        new_doc = dict(doc)
        new_doc[EVENTS_KEY] = [*raw, event.to_dict()]
        try:
            world.update(
                new_doc,
                actor=actor_id,
                note=f"signed event {event_type}",
                expected_version=version,
            )
        except ConflictError as exc:
            last_error = exc
            continue
        return event
    raise ConflictError("signed event log stayed contended") from last_error
