"""Simulated external execution environment (a local test double).

The double stands in for an external system an agent acts on (a
payment API, a mail service, a publishing endpoint). It is backed by
its own SQLite file with a durable receipt log, and it cooperates the
way a well-built real API does:

- Every execution presents an idempotency key.
- A key that already has a receipt returns that receipt and applies
  no second effect.
- ``lookup(key)`` reads the durable receipt record; this is what a
  reconciling agent consults before deciding whether a retry is safe.

Faults are injected by the caller per scenario: ``timeout_after_effect``
and ``crash_after_effect`` apply the effect and record the receipt,
then raise instead of returning; ``timeout_no_effect`` raises without
applying anything. The double itself is deterministic; the scenario
runner decides the fault from its seeded RNG.

This is a simulation. Effects are rows in a local SQLite table; no
real external action ever happens here.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any


class CallTimeout(Exception):
    """The caller saw a timeout; the effect may or may not exist."""


class AgentCrash(Exception):
    """The agent process died after the call; its memory is gone."""


FAULT_NONE = "none"
FAULT_TIMEOUT_AFTER = "timeout_after_effect"
FAULT_CRASH_AFTER = "crash_after_effect"
FAULT_TIMEOUT_NO_EFFECT = "timeout_no_effect"


class SimulatedExternalSystem:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        self._cx = sqlite3.connect(str(self._path), check_same_thread=False)
        self._cx.executescript(
            """
            CREATE TABLE IF NOT EXISTS effects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                idempotency_key TEXT NOT NULL,
                amount INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS receipts (
                idempotency_key TEXT PRIMARY KEY,
                amount INTEGER NOT NULL,
                status TEXT NOT NULL
            );
            """
        )
        self._cx.commit()

    def close(self) -> None:
        self._cx.close()

    def execute(
        self, idempotency_key: str, amount: int, fault: str = FAULT_NONE
    ) -> dict[str, Any]:
        """Perform the action once per idempotency key; return a receipt."""
        with self._lock:
            return self._execute_locked(idempotency_key, amount, fault)

    def _execute_locked(
        self, idempotency_key: str, amount: int, fault: str
    ) -> dict[str, Any]:
        existing = self.lookup(idempotency_key)
        if existing is not None:
            return existing
        if fault == FAULT_TIMEOUT_NO_EFFECT:
            raise CallTimeout("timed out before the effect was applied")
        self._cx.execute(
            "INSERT INTO effects (idempotency_key, amount) VALUES (?, ?)",
            (idempotency_key, amount),
        )
        self._cx.execute(
            "INSERT INTO receipts (idempotency_key, amount, status) "
            "VALUES (?, ?, 'done')",
            (idempotency_key, amount),
        )
        self._cx.commit()
        receipt = {
            "idempotency_key": idempotency_key,
            "amount": amount,
            "status": "done",
        }
        if fault == FAULT_TIMEOUT_AFTER:
            raise CallTimeout("effect applied, response lost to a timeout")
        if fault == FAULT_CRASH_AFTER:
            raise AgentCrash("agent died after the effect was applied")
        return receipt

    def lookup(self, idempotency_key: str) -> dict[str, Any] | None:
        row = self._cx.execute(
            "SELECT idempotency_key, amount, status FROM receipts "
            "WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if row is None:
            return None
        return {"idempotency_key": row[0], "amount": row[1], "status": row[2]}

    def effect_count(self) -> int:
        return int(self._cx.execute("SELECT COUNT(*) FROM effects").fetchone()[0])
