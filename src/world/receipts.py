"""Durable receipt store: the external system's side of idempotency.

WORLD's transaction lifecycle (see :mod:`world.transactions`) assumes
the external system honors an idempotency key and keeps a durable
receipt record that reconciliation can consult after a crash. This
module provides that record as a first-class component, for systems
WORLD itself operates and as a reference implementation of the
contract an external system must meet:

- The first receipt recorded for an idempotency key wins.
- Replaying an identical receipt returns the stored one (idempotent).
- A different receipt for the same key raises
  :class:`ReceiptConflictError` and the original is preserved.
  Conflicting evidence is never silently overwritten.
- Receipts are copied in and out; callers cannot alias stored state.

A receipt is evidence an external system reported an outcome. Storing
it durably makes the report checkable later; it does not make the
reported outcome true in the world.

Retention is the caller's explicit policy: pruning a receipt removes
the deduplication evidence for that key, so a later replay of the
action would no longer be recognized as a duplicate. Prune only keys
whose transactions are terminal and past the dispute window.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Protocol

from .core import _deepcopy_state


class ReceiptConflictError(Exception):
    """A different receipt already exists for this idempotency key."""


def _validate_receipt(receipt: Any) -> str:
    if not isinstance(receipt, dict):
        raise TypeError(f"receipt must be a dict, got {type(receipt).__name__}")
    key = receipt.get("idempotency_key")
    if not isinstance(key, str) or isinstance(key, bool):
        raise TypeError("receipt idempotency_key must be a string")
    if not key:
        raise ValueError("receipt idempotency_key must not be empty")
    return key


class ReceiptStore(Protocol):
    """The contract reconciliation relies on."""

    def record(self, receipt: dict[str, Any]) -> dict[str, Any]:
        """Store a receipt; return the stored copy for its key."""
        ...

    def get(self, idempotency_key: str) -> dict[str, Any] | None:
        """Return a copy of the receipt for a key, or None if absent."""
        ...

    def lookup(self, idempotency_key: str) -> dict[str, Any] | None:
        """Alias of get, shaped for transactions.reconcile."""
        ...


class InMemoryReceiptStore:
    """Process-local receipt store. Not durable across restarts."""

    def __init__(self) -> None:
        self._receipts: dict[str, tuple[dict[str, Any], float]] = {}
        self._lock = threading.Lock()

    def record(self, receipt: dict[str, Any]) -> dict[str, Any]:
        key = _validate_receipt(receipt)
        with self._lock:
            existing = self._receipts.get(key)
            if existing is not None:
                if existing[0] != receipt:
                    raise ReceiptConflictError(
                        f"conflicting receipt for idempotency key {key!r}; "
                        "original preserved"
                    )
                return _deepcopy_state(existing[0])
            stored = _deepcopy_state(receipt)
            self._receipts[key] = (stored, time.time())
            return _deepcopy_state(stored)

    def get(self, idempotency_key: str) -> dict[str, Any] | None:
        with self._lock:
            existing = self._receipts.get(idempotency_key)
            return _deepcopy_state(existing[0]) if existing else None

    def lookup(self, idempotency_key: str) -> dict[str, Any] | None:
        return self.get(idempotency_key)

    def prune_before(self, timestamp: float) -> int:
        """Delete receipts recorded before ``timestamp``; return count.

        Explicit retention policy only: see the module docstring for
        why pruning removes deduplication evidence.
        """
        with self._lock:
            stale = [k for k, (_, ts) in self._receipts.items() if ts < timestamp]
            for k in stale:
                del self._receipts[k]
            return len(stale)

    def __len__(self) -> int:
        with self._lock:
            return len(self._receipts)


class SqliteReceiptStore:
    """Receipt store durable on disk (SQLite, standard library only).

    One row per idempotency key, primary-key enforced, so concurrent
    writers racing the same key serialize in the database and exactly
    one receipt wins. The receipt body is stored as canonical JSON;
    a receipt that is not JSON-serializable is rejected before any
    write. Safe to share one instance across threads.
    """

    def __init__(self, path: Any) -> None:
        import sqlite3
        from pathlib import Path

        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # RLock: record() re-enters get() on the conflict path.
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS receipts ("
            "idempotency_key TEXT PRIMARY KEY, "
            "receipt_json TEXT NOT NULL, "
            "recorded_at REAL NOT NULL)"
        )
        self._conn.commit()

    def record(self, receipt: dict[str, Any]) -> dict[str, Any]:
        import json
        import sqlite3

        key = _validate_receipt(receipt)
        body = json.dumps(receipt, sort_keys=True, separators=(",", ":"))
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO receipts VALUES (?, ?, ?)",
                    (key, body, time.time()),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                self._conn.rollback()
                existing = self.get(key)
                if existing != receipt:
                    raise ReceiptConflictError(
                        f"conflicting receipt for idempotency key {key!r}; "
                        "original preserved"
                    ) from None
                return existing  # type: ignore[return-value]
            return _deepcopy_state(receipt)

    def get(self, idempotency_key: str) -> dict[str, Any] | None:
        import json

        with self._lock:
            row = self._conn.execute(
                "SELECT receipt_json FROM receipts WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def lookup(self, idempotency_key: str) -> dict[str, Any] | None:
        return self.get(idempotency_key)

    def prune_before(self, timestamp: float) -> int:
        """Delete receipts recorded before ``timestamp``; return count."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM receipts WHERE recorded_at < ?", (timestamp,)
            )
            self._conn.commit()
            return cur.rowcount

    def __len__(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) FROM receipts").fetchone()
        return int(row[0])

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> SqliteReceiptStore:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
