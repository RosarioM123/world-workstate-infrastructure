"""Sagas: multi-step external actions with compensation.

A saga is an ordered set of transactions (see
:mod:`world.transactions`), each step optionally declaring the
compensating action that undoes it. The saga record lives under the
reserved ``"sagas"`` document key; each step is a normal transaction,
so every step keeps the full lifecycle, idempotency, and
reconciliation semantics.

When a step fails (aborted or needs_review) after earlier steps
completed, :func:`plan_compensation` lists the compensations for the
completed steps in reverse order, and :func:`begin_compensation`
proposes them as ordinary transactions. Compensation is never
executed by this module: a compensation is an external action like
any other and goes through authorization and execution explicitly.
A completed step with no declared compensation is reported as
uncompensatable, never silently skipped: some actions cannot be
undone, and the record says so.

Limits: steps are proposed sequentially, not atomically; a crash
mid-creation can leave some step transactions proposed without a
saga record. Step tx_ids are checked for collisions before any
proposal, and the saga record is written last, so a partial creation
is detectable (step payloads carry the saga_id) and safe to retry
under a new saga_id after aborting the orphaned steps.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from . import transactions as tx
from .actors import ActorRegistry, Permission
from .core import ConflictError, World, _deepcopy_state

SAGA_KEY = "sagas"

_COMPLETED = frozenset({tx.OBSERVED, tx.VERIFIED, tx.COMMITTED})
_FAILED = frozenset({tx.ABORTED, tx.NEEDS_REVIEW})


class SagaError(Exception):
    """A saga definition or operation was rejected."""


def _require_canonical(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be a nonempty string without surrounding whitespace")
    return value


def _records(doc: dict[str, Any]) -> dict[str, Any]:
    raw = doc.get(SAGA_KEY, {})
    if not isinstance(raw, dict):
        raise SagaError(f"document key {SAGA_KEY!r} is not a mapping")
    return raw


def _validate_steps(steps: Any) -> list[dict[str, Any]]:
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps must be a non-empty list")
    seen: set[str] = set()
    clean: list[dict[str, Any]] = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            raise TypeError(f"step {i} must be a dict")
        tx_id, kind, payload = step.get("tx_id"), step.get("kind"), step.get("payload")
        tx_id = _require_canonical(tx_id, f"step {i} tx_id")
        if tx_id in seen:
            raise ValueError(f"duplicate step tx_id {tx_id!r}")
        seen.add(tx_id)
        kind = _require_canonical(kind, f"step {i} kind")
        if not isinstance(payload, dict):
            raise TypeError(f"step {i} payload must be a dict")
        # Strict JSON upfront for every step and compensation, so
        # an invalid later payload cannot orphan earlier steps.
        payload = tx._strict_json_copy(payload, f"step {i} payload")
        reserved = {"saga_id", "step_index"} & set(payload)
        if reserved:
            raise ValueError(
                f"step {i} payload uses reserved keys {sorted(reserved)}; "
                "they are set by create_saga and must not be clobbered"
            )
        compensation = step.get("compensation")
        if compensation is not None:
            if not isinstance(compensation, dict):
                raise TypeError(f"step {i} compensation must be a dict or None")
            _require_canonical(
                compensation.get("kind"), f"step {i} compensation kind"
            )
            if not isinstance(compensation.get("payload"), dict):
                raise TypeError(f"step {i} compensation payload must be a dict")
            compensation = {
                "kind": compensation["kind"],
                "payload": tx._strict_json_copy(
                    compensation["payload"], f"step {i} compensation payload"
                ),
            }
            reserved = {"saga_id", "compensates"} & set(compensation["payload"])
            if reserved:
                raise ValueError(
                    f"step {i} compensation payload uses reserved keys "
                    f"{sorted(reserved)}"
                )
        clean.append(
            {
                "tx_id": tx_id,
                "kind": kind,
                "payload": _deepcopy_state(payload),
                "compensation": _deepcopy_state(compensation),
            }
        )
    return clean


def create_saga(
    world: World | str,
    saga_id: str,
    steps: list[dict[str, Any]],
    *,
    actor: str,
    registry: ActorRegistry | None = None,
) -> dict[str, Any]:
    """Propose every step transaction and record the saga."""
    _require_canonical(actor, "actor")
    if registry is not None:
        registry.require(actor, Permission.PROPOSE)
    saga_id = _require_canonical(saga_id, "saga_id")
    clean = _validate_steps(steps)
    w = world if isinstance(world, World) else World(world)
    if saga_id in _records(w.state()):
        raise SagaError(f"saga {saga_id!r} already exists")
    existing = {r["tx_id"] for r in tx.list_transactions(w)}
    collisions = [s["tx_id"] for s in clean if s["tx_id"] in existing]
    if collisions:
        raise SagaError(f"step transactions already exist: {collisions}")
    for i, step in enumerate(clean):
        payload = dict(step["payload"])
        payload["saga_id"] = saga_id
        payload["step_index"] = i
        tx.propose(
            w, step["tx_id"], step["kind"], payload, actor=actor, registry=registry
        )
    record: dict[str, Any] = {
        "saga_id": saga_id,
        "actor": actor,
        "steps": clean,
        "created_at": time.time(),
        "compensating": False,
    }
    key_override: str | None = None
    for _ in range(8):
        doc, version = w.read()
        records = _records(doc)
        if saga_id in records:
            raise SagaError(f"saga {saga_id!r} already exists")
        new_doc = dict(doc)
        new_doc[SAGA_KEY] = {**records, saga_id: record}
        try:
            seq = w.update(
                new_doc,
                actor=actor,
                note=f"create saga {saga_id}",
                expected_version=version,
                idempotency_key=key_override or f"saga:{saga_id}:created",
            )
        except ConflictError:
            continue
        if seq <= version:
            # Deterministic-key replay whose record is not in the
            # document (wipe or squat): retry incarnation-unique
            # instead of reporting a creation that never landed.
            if _records(w.state()).get(saga_id) == record:
                return _deepcopy_state(record)
            key_override = f"saga:{saga_id}:created:retry:{uuid.uuid4().hex}"
            continue
        return _deepcopy_state(record)
    raise SagaError(f"saga {saga_id!r} stayed contended")


def get_saga(world: World | str, saga_id: str) -> dict[str, Any]:
    """Return a copy of one saga record. KeyError if unknown."""
    w = world if isinstance(world, World) else World(world)
    records = _records(w.state())
    try:
        return _deepcopy_state(records[saga_id])
    except KeyError:
        raise KeyError(f"unknown saga {saga_id!r}") from None


def saga_status(world: World | str, saga_id: str) -> dict[str, Any]:
    """Derive saga state from its step transactions' live statuses."""
    w = world if isinstance(world, World) else World(world)
    saga = get_saga(w, saga_id)
    completed, failed, pending = [], [], []
    for step in saga["steps"]:
        status = tx.get_transaction(w, step["tx_id"])["status"]
        if status == tx.COMMITTED:
            completed.append(step["tx_id"])
        elif status in _FAILED:
            failed.append(step["tx_id"])
        else:
            pending.append(step["tx_id"])
    statuses = {
        step["tx_id"]: tx.get_transaction(w, step["tx_id"])["status"]
        for step in saga["steps"]
    }
    uncompensatable = [
        step["tx_id"]
        for step in saga["steps"]
        if statuses[step["tx_id"]] in _COMPLETED and step.get("compensation") is None
    ]
    needs_undo = any(status in _COMPLETED for status in statuses.values())
    if len(completed) == len(saga["steps"]):
        # Every step committed, including a step that failed,
        # triggered compensation, and later succeeded. Resolve to
        # a terminal state instead of compensating forever, unless
        # a valid compensation is still in flight.
        inflight, committed_comp = _compensation_activity(w, saga)
        if inflight:
            overall = "compensating"
        elif committed_comp:
            overall = "compensated"
        else:
            overall = "completed"
    elif failed and needs_undo and _compensation_done(w, saga, statuses):
        # Derive from the compensation transactions themselves: a
        # correct compensation committed manually (flag never set,
        # begin_compensation a no-op) is compensated, not
        # needs_compensation forever.
        overall = "compensated"
    elif saga.get("compensating") or (
        failed and needs_undo and any(_compensation_activity(w, saga))
    ):
        overall = "compensating"
    elif (
        failed
        and needs_undo
        and len(uncompensatable)
        == sum(1 for status in statuses.values() if status in _COMPLETED)
    ):
        # Every completed step is uncompensatable: no compensation
        # transaction can ever be proposed, so needs_compensation
        # would be a permanent false promise. Name it blocked.
        overall = "compensation_blocked"
    elif failed and needs_undo:
        overall = "needs_compensation"
    elif failed:
        overall = "failed"
    else:
        overall = "active"
    return {
        "saga_id": saga_id,
        "overall": overall,
        "completed": completed,
        "failed": failed,
        "pending": pending,
        "uncompensatable": uncompensatable if failed else [],
    }


def _compensation_records(
    world: World, saga_id: str, step: dict[str, Any]
) -> list[dict[str, Any]]:
    """Valid compensations for one step: markers AND declared kind.

    A transaction that merely carries the saga markers with an
    unrelated kind is a squat, not a compensation; counting it
    blocked compensation forever. Squats are reported separately
    by :func:`_squatted_compensations`.
    """
    compensation = step.get("compensation")
    if compensation is None:
        return []
    declared = {
        **compensation.get("payload", {}),
        "saga_id": saga_id,
        "compensates": step["tx_id"],
    }
    out = []
    for record in _marker_records(world, saga_id, step["tx_id"]):
        if record.get("kind") != compensation.get("kind"):
            continue
        payload = record.get("payload")
        # Payload minus markers must equal the declared payload:
        # a same-kind squat refunding $1 for a declared $100 is
        # not a compensation and must not block the real one.
        # Canonical JSON keeps 1, True, and 1.0 distinct.
        if isinstance(payload, dict) and tx._canonical_json(
            payload
        ) == tx._canonical_json(declared):
            out.append(record)
    return out


def _marker_records(
    world: World, saga_id: str, step_tx_id: str
) -> list[dict[str, Any]]:
    out = []
    for record in tx.list_transactions(world):
        if not isinstance(record, dict):
            continue
        payload = record.get("payload")
        if (
            isinstance(payload, dict)
            and payload.get("saga_id") == saga_id
            and payload.get("compensates") == step_tx_id
        ):
            out.append(record)
    return out


def _squatted_compensations(
    world: World, saga_id: str, step: dict[str, Any]
) -> list[dict[str, Any]]:
    compensation = step.get("compensation")
    if compensation is None:
        return []
    valid_tx_ids = {
        record.get("tx_id")
        for record in _compensation_records(world, saga_id, step)
    }
    return [
        record
        for record in _marker_records(world, saga_id, step["tx_id"])
        if record.get("tx_id") not in valid_tx_ids
    ]


def _compensation_activity(world: World, saga: dict[str, Any]) -> tuple[bool, bool]:
    """(any valid compensation in flight, any committed)."""
    inflight = False
    committed = False
    for step in saga["steps"]:
        for record in _compensation_records(world, saga["saga_id"], step):
            if record.get("status") == tx.COMMITTED:
                committed = True
            elif record.get("status") != tx.ABORTED:
                inflight = True
    return inflight, committed


def _compensation_done(
    world: World, saga: dict[str, Any], statuses: dict[str, str]
) -> bool:
    """Every completed compensatable step has a committed compensation."""
    done_any = False
    for step in saga["steps"]:
        if statuses[step["tx_id"]] not in _COMPLETED:
            continue
        if step.get("compensation") is None:
            continue
        comps = _compensation_records(world, saga["saga_id"], step)
        if not any(c.get("status") == tx.COMMITTED for c in comps):
            return False
        done_any = True
    return done_any


def _fresh_compensation_id(world: World, step_tx_id: str) -> str:
    existing = {r["tx_id"] for r in tx.list_transactions(world) if isinstance(r, dict)}
    base = f"{step_tx_id}:compensate"
    if base not in existing:
        return base
    n = 2
    while f"{base}:{n}" in existing:
        n += 1
    return f"{base}:{n}"


def plan_compensation(world: World | str, saga_id: str) -> dict[str, Any]:
    """Reverse-order compensation plan for completed steps.

    Compensation exists to undo a failure: with no failed step
    (aborted or needs_review) the plan is empty, so a completed or
    still-active saga never plans to undo itself. Steps whose
    external action happened (observed, verified, or committed)
    need undoing; steps that never executed do not. A completed
    step without a declared compensation is named in
    ``uncompensatable``. A step whose compensation transaction is
    already in flight or committed is excluded, so the plan is
    safe to recompute; a compensation that was itself aborted, or
    whose conventional id was squatted by an unrelated transaction,
    is replanned under a fresh id instead of blocking forever.
    """
    w = world if isinstance(world, World) else World(world)
    saga = get_saga(w, saga_id)
    statuses = {
        step["tx_id"]: tx.get_transaction(w, step["tx_id"])["status"]
        for step in saga["steps"]
    }
    if not any(status in _FAILED for status in statuses.values()):
        return {"plan": [], "uncompensatable": [], "blocked": []}
    plan: list[dict[str, Any]] = []
    uncompensatable: list[str] = []
    blocked: list[str] = []
    for step in reversed(saga["steps"]):
        if statuses[step["tx_id"]] not in _COMPLETED:
            continue
        compensation = step.get("compensation")
        if compensation is None:
            uncompensatable.append(step["tx_id"])
            continue
        if _squatted_compensations(w, saga_id, step):
            # Marker squat by an unrelated transaction: name it
            # blocked and still plan the real compensation under
            # a fresh id below.
            blocked.append(step["tx_id"])
        comps = _compensation_records(w, saga_id, step)
        if any(c.get("status") != tx.ABORTED for c in comps):
            continue  # in flight or done; recomputing stays a no-op
        plan.append(
            {
                "for_tx_id": step["tx_id"],
                "compensation_tx_id": _fresh_compensation_id(w, step["tx_id"]),
                "kind": compensation["kind"],
                "payload": _deepcopy_state(compensation["payload"]),
            }
        )
    return {"plan": plan, "uncompensatable": uncompensatable, "blocked": blocked}


def begin_compensation(
    world: World | str,
    saga_id: str,
    *,
    actor: str,
    registry: ActorRegistry | None = None,
) -> list[str]:
    """Propose compensation transactions in plan order; return new ids.

    Refused when no step has failed: compensating a completed or
    still-active saga would undo work nobody asked to undo.
    Idempotent: a second call proposes nothing new, because the
    plan excludes steps whose compensation is already in flight.
    """
    _require_canonical(actor, "actor")
    if registry is not None:
        registry.require(actor, Permission.PROPOSE)
    w = world if isinstance(world, World) else World(world)
    saga = get_saga(w, saga_id)
    statuses = [
        tx.get_transaction(w, step["tx_id"])["status"] for step in saga["steps"]
    ]
    if not any(status in _FAILED for status in statuses):
        raise SagaError(f"saga {saga_id!r} has no failed step; nothing to compensate")
    plan = plan_compensation(w, saga_id)["plan"]
    created: list[str] = []
    for entry in plan:
        payload = dict(entry["payload"])
        payload["saga_id"] = saga_id
        payload["compensates"] = entry["for_tx_id"]
        tx.propose(
            w,
            entry["compensation_tx_id"],
            entry["kind"],
            payload,
            actor=actor,
            registry=registry,
        )
        created.append(entry["compensation_tx_id"])
    # Set the flag also when compensation transactions already
    # exist (crash after proposing, before the flag write): a
    # second begin proposes nothing, but the flag must still land.
    has_activity = any(
        _compensation_records(w, saga_id, step) for step in saga["steps"]
    )
    if created or has_activity:
        key_override = None
        for _ in range(8):
            doc, version = w.read()
            records = _records(doc)
            if saga_id not in records:
                raise SagaError(f"saga {saga_id!r} disappeared")
            record = _deepcopy_state(records[saga_id])
            if record.get("compensating") is True and not created:
                break
            record["compensating"] = True
            new_doc = dict(doc)
            new_doc[SAGA_KEY] = {**records, saga_id: record}
            try:
                seq = w.update(
                    new_doc,
                    actor=actor,
                    note=f"begin compensation for saga {saga_id}",
                    expected_version=version,
                    idempotency_key=key_override
                    or f"saga:{saga_id}:compensating",
                )
            except ConflictError:
                continue
            if seq <= version:
                stored = _records(w.state()).get(saga_id)
                if isinstance(stored, dict) and stored.get("compensating") is True:
                    break
                key_override = (
                    f"saga:{saga_id}:compensating:retry:{uuid.uuid4().hex}"
                )
                continue
            break
    return created
