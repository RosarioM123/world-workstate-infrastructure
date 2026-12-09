"""Shipped invariant helpers for the WORLD primitive.

An invariant is a callable ``(old_state, new_state) -> None`` that raises
:class:`~world.core.InvariantViolation` to reject a proposed transition.
These helpers build the common ones; anything else is a plain function.

Path patterns are dot-separated, with ``*`` matching every key (or list
item) at one level: ``"totals.*"``, ``"tasks.0.status"``. With no patterns,
helpers apply to every matching leaf in the document.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Any

from .core import Invariant, InvariantViolation

__all__ = [
    "all_of",
    "finite_numbers",
    "immutable_fields",
    "monotonic",
    "no_negative",
    "require_keys",
    "respect_locks",
    "type_stable",
]


def _resolve(doc: Any, parts: list[str], prefix: str) -> Iterator[tuple[str, Any]]:
    """Yield (dotted_path, value) for a path pattern over ``doc``.

    Iterative (explicit stack, Day 28): the recursive form consumed
    one Python frame per pattern part, so a pattern with thousands of
    parts tripped the recursion limit. Yield order is unchanged:
    depth-first, dict insertion order, list order.
    """
    stack: list[tuple[Any, int, str]] = [(doc, 0, prefix)]
    while stack:
        node, index, pfx = stack.pop()
        if index == len(parts):
            yield pfx, node
            continue
        head = parts[index]
        if head == "*":
            if isinstance(node, dict):
                children: Any = list(node.items())
            elif isinstance(node, list):
                children = list(enumerate(node))
            else:
                children = []
            for key, value in reversed(children):
                child = f"{pfx}.{key}" if pfx else str(key)
                stack.append((value, index + 1, child))
        elif isinstance(node, dict) and head in node:
            child = f"{pfx}.{head}" if pfx else head
            stack.append((node[head], index + 1, child))
        elif isinstance(node, list) and head.isdigit() and int(head) < len(node):
            child = f"{pfx}.{head}" if pfx else head
            stack.append((node[int(head)], index + 1, child))


def _walk_leaves(doc: Any, prefix: str = "") -> Iterator[tuple[str, Any]]:
    """Yield (dotted_path, value) for every leaf in ``doc``.

    Iterative (explicit stack, Day 28): the recursive form consumed
    one Python frame per document level, so judging a state nested
    past the recursion limit raised a raw RecursionError even though
    the state itself parses and stores fine. Yield order is
    unchanged: depth-first, dict insertion order, list order.
    """
    stack: list[tuple[Any, str]] = [(doc, prefix)]
    while stack:
        node, pfx = stack.pop()
        if isinstance(node, dict):
            for key in reversed(list(node.keys())):
                child = f"{pfx}.{key}" if pfx else str(key)
                stack.append((node[key], child))
        elif isinstance(node, list):
            for i in reversed(range(len(node))):
                child = f"{pfx}.{i}" if pfx else str(i)
                stack.append((node[i], child))
        else:
            yield pfx, node


def _targets(new: dict[str, Any], paths: tuple[str, ...]) -> Iterator[tuple[str, Any]]:
    if not paths:
        yield from _walk_leaves(new)
    else:
        for pattern in paths:
            yield from _resolve(new, pattern.split("."), "")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_paths(paths: tuple[Any, ...]) -> tuple[str, ...]:
    for path in paths:
        if not isinstance(path, str):
            raise TypeError(f"path must be a string, got {type(path).__name__}")
        if not path:
            raise ValueError("path must not be empty")
    return paths


def no_negative(*paths: str) -> Invariant:
    """Reject a transition that would leave a numeric field negative."""
    paths = _validate_paths(paths)

    def check(old: dict[str, Any], new: dict[str, Any]) -> None:
        for path, value in _targets(new, paths):
            if _is_number(value) and value < 0:
                raise InvariantViolation(f"no_negative: {path} = {value}")

    return check


def monotonic(*paths: str, strict: bool = False) -> Invariant:
    """Reject a transition that decreases a numeric field.

    With ``strict=False`` (default) the value may stay equal; with
    ``strict=True`` it must strictly increase. Missing old values are
    treated as negative infinity (first write always passes); a field
    removed in the new state is ignored.
    """
    paths = _validate_paths(paths)

    def check(old: dict[str, Any], new: dict[str, Any]) -> None:
        for path, new_value in _targets(new, paths):
            if not _is_number(new_value):
                continue
            hits = list(_resolve(old, path.split("."), ""))
            if not hits:
                continue  # first write always passes
            old_value = hits[0][1]
            if not _is_number(old_value):
                continue  # was not numeric: nothing to compare
            ok = new_value > old_value if strict else new_value >= old_value
            if not ok:
                raise InvariantViolation(
                    f"monotonic: {path} went {old_value} -> {new_value}"
                )

    return check


def type_stable(*paths: str) -> Invariant:
    """Reject a transition that changes the type of a set field.

    The first write of a field fixes its type: ``int``/``float`` are
    treated as one numeric kind (JSON has a single number type), and
    ``bool`` is distinct from numbers. A field removed in the new state
    is ignored; use :func:`immutable_fields` when removal must also fail.
    """
    paths = _validate_paths(paths)

    def check(old: dict[str, Any], new: dict[str, Any]) -> None:
        for path, new_value in _targets(new, paths):
            hits = list(_resolve(old, path.split("."), ""))
            if not hits:
                continue  # first write fixes the type
            old_value = hits[0][1]
            if _kind(new_value) != _kind(old_value):
                raise InvariantViolation(
                    f"type_stable: {path} changed "
                    f"{_kind(old_value)} -> {_kind(new_value)}"
                )

    return check


def _kind(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "dict"
    return "null"


def immutable_fields(*paths: str) -> Invariant:
    """Reject a transition that changes or removes a once-set field.

    Unlike :func:`respect_locks` (dynamic: the lock list lives in the
    document and is itself versioned), the immutable paths are declared
    once at handle construction. A field that is absent in the old state
    may be set exactly once; afterwards its value must be identical.
    """
    paths = _validate_paths(paths)

    def check(old: dict[str, Any], new: dict[str, Any]) -> None:
        for pattern in paths:
            old_vals = dict(_resolve(old, pattern.split("."), ""))
            new_vals = dict(_resolve(new, pattern.split("."), ""))
            for path, old_value in old_vals.items():
                if path not in new_vals:
                    raise InvariantViolation(
                        f"immutable_fields: {path} removed after being set"
                    )
                if new_vals[path] != old_value:
                    raise InvariantViolation(
                        f"immutable_fields: {path} changed after being set"
                    )

    return check


def finite_numbers(*paths: str) -> Invariant:
    """Reject non-finite numbers (inf; NaN is already rejected at the gate)."""
    paths = _validate_paths(paths)

    def check(old: dict[str, Any], new: dict[str, Any]) -> None:
        for path, value in _targets(new, paths):
            if _is_number(value) and not math.isfinite(value):
                raise InvariantViolation(f"finite_numbers: {path} = {value}")

    return check


def require_keys(*paths: str) -> Invariant:
    """Reject a transition missing any of the required paths."""
    paths = _validate_paths(paths)

    def check(old: dict[str, Any], new: dict[str, Any]) -> None:
        for pattern in paths:
            if not any(True for _ in _resolve(new, pattern.split("."), "")):
                raise InvariantViolation(f"require_keys: missing {pattern}")

    return check


def respect_locks(lock_key: str = "_locks") -> Invariant:
    """Reject changes to locked paths.

    Convention: ``old[lock_key]`` is a list of path patterns. A locked path's
    value must be identical in the new state, and locked paths cannot be
    removed. Locking and unlocking are ordinary versioned updates (edit the
    list), so every lock change is itself audited. Missing paths and a
    missing/non-list lock key are ignored.
    """
    if not isinstance(lock_key, str):
        raise TypeError(f"lock_key must be a string, got {type(lock_key).__name__}")
    if not lock_key:
        raise ValueError("lock_key must not be empty")

    def check(old: dict[str, Any], new: dict[str, Any]) -> None:
        locked = old.get(lock_key, [])
        if not isinstance(locked, list):
            return
        for pattern in locked:
            if not isinstance(pattern, str):
                continue
            old_vals = dict(_resolve(old, pattern.split("."), ""))
            new_vals = dict(_resolve(new, pattern.split("."), ""))
            for path, old_value in old_vals.items():
                if path not in new_vals:
                    raise InvariantViolation(
                        f"respect_locks: {path} removed while locked"
                    )
                if new_vals[path] != old_value:
                    raise InvariantViolation(
                        f"respect_locks: {path} changed while locked"
                    )

    return check


def all_of(*invs: Invariant) -> Invariant:
    """Conjunction: reject when any sub-invariant rejects, reporting every reason.

    The engine short-circuits on the first rejecting invariant in the list,
    so a plain list reports only one reason. ``all_of`` evaluates every
    sub-invariant and raises a single :class:`InvariantViolation` joining
    all reasons, so operators see every violated rule at once.

    Verdict-equivalent to listing the sub-invariants separately: the
    COMMITTED/REJECTED outcome is identical, only the reported reason is
    richer (see ``docs/spec/invariant-composition.md``). ``all_of()`` with
    no sub-invariants accepts everything. A crashing sub-invariant (any
    exception other than ``InvariantViolation``) propagates, matching
    engine behavior.
    """
    for inv in invs:
        if not callable(inv):
            raise TypeError(f"invariant must be callable, got {type(inv).__name__}")

    def check(old: dict[str, Any], new: dict[str, Any]) -> None:
        reasons: list[str] = []
        for inv in invs:
            try:
                inv(old, new)
            except InvariantViolation as e:
                reasons.append(e.reason)
        if reasons:
            raise InvariantViolation("; ".join(reasons))

    return check
