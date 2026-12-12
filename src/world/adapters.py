"""Framework adapters: LangGraph-style checkpoints, Letta-style blocks.

Prompt 9 Priority 6 (framework interoperability). Neither
langgraph nor letta is installed in this environment and the
budget is $0, so these adapters implement the documented
interface shapes duck-typed over a :class:`world.core.World`,
with no framework dependency:

- :class:`LangGraphCheckpointer` mirrors the checkpointer
  surface LangGraph savers expose (``put``, ``get_tuple``,
  ``list``, ``delete_thread`` with ``{"configurable":
  {"thread_id": ..., "checkpoint_id": ...}}`` configs), storing
  each checkpoint as judged, hash-chained WORLD state instead of
  an opaque blob. It is not a subclass of LangGraph's
  ``BaseCheckpointSaver`` and has not been tested against the
  real package; treat it as shape-compatible until someone runs
  it inside LangGraph.
- :class:`LettaMemoryAdapter` mirrors Letta core-memory blocks
  (label, value, character limit) with export/import in the
  plain dict shape, so blocks can move between a Letta agent and
  WORLD without either side importing the other.

The point of both: framework state lands in the ledger, where
invariants judge it, history records who wrote it, and a
continuation packet can carry it to a different framework or
model. Checkpoint and block payloads must be JSON-serializable
dicts/strings; WORLD rejects anything else at write time.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

from .core import ConflictError, World, _deepcopy_state

__all__ = ["LangGraphCheckpointer", "LettaMemoryAdapter"]

_CHECKPOINT_KEY = "langgraph_checkpoints"
_BLOCK_KEY = "letta_memory_blocks"
_MAX_WRITE_ATTEMPTS = 8


def _coerce_world(world: World | str) -> World:
    return world if isinstance(world, World) else World(world)


def _mutate_section(
    world: World,
    key: str,
    actor: str,
    note: str,
    change: Any,
) -> Any:
    """Read-modify-write one top-level section with OCC retry."""
    last_error: ConflictError | None = None
    for _ in range(_MAX_WRITE_ATTEMPTS):
        doc, version = world.read()
        section = doc.get(key, {})
        if not isinstance(section, dict):
            raise TypeError(f"document key {key!r} is not a mapping")
        new_section, result = change(_deepcopy_state(section))
        if new_section == section:
            # No-op mutation (deleting what is absent, importing
            # identical blocks): writing would add a ledger version
            # that records no change and misleads history readers.
            return result
        new_doc = dict(doc)
        new_doc[key] = new_section
        try:
            world.update(new_doc, actor=actor, note=note, expected_version=version)
        except ConflictError as exc:
            last_error = exc
            continue
        return result
    raise ConflictError(
        f"section {key!r} stayed contended after {_MAX_WRITE_ATTEMPTS} attempts"
    ) from last_error


def _thread_id(config: dict[str, Any]) -> str:
    configurable = config.get("configurable", {}) if isinstance(config, dict) else {}
    thread_id = configurable.get("thread_id")
    if not isinstance(thread_id, str) or not thread_id:
        raise ValueError("config must carry configurable.thread_id")
    return thread_id


class LangGraphCheckpointer:
    """Duck-typed LangGraph checkpointer backed by WORLD state."""

    def __init__(self, world: World | str, *, actor: str = "langgraph-adapter"):
        self._world = _coerce_world(world)
        self._actor = actor

    def put(
        self,
        config: dict[str, Any],
        checkpoint: dict[str, Any],
        metadata: dict[str, Any] | None = None,
        new_versions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        thread_id = _thread_id(config)
        if not isinstance(checkpoint, dict):
            raise TypeError("checkpoint must be a dict")
        if metadata is not None and not isinstance(metadata, dict):
            raise TypeError("metadata must be a dict or None")
        if new_versions is not None and not isinstance(new_versions, dict):
            raise TypeError("new_versions must be a dict or None")
        stored = _deepcopy_state(checkpoint)
        raw_id = stored.get("id")
        if raw_id is not None and (not isinstance(raw_id, str) or not raw_id):
            raise TypeError("checkpoint id must be a nonempty string")
        checkpoint_id = raw_id or uuid.uuid4().hex
        stored["id"] = checkpoint_id
        record = {
            "checkpoint": stored,
            "metadata": _deepcopy_state(metadata or {}),
        }

        def change(section: dict[str, Any]) -> tuple[dict[str, Any], None]:
            records = section.setdefault(thread_id, [])
            for index, existing in enumerate(records):
                if existing["checkpoint"].get("id") == checkpoint_id:
                    # Re-put of an existing id updates in place.
                    # Moving it to the tip regressed latest and
                    # rewired parent lineage on an idempotent
                    # retry; identical content is a no-op the
                    # section guard turns into no ledger write.
                    records[index] = record
                    return section, None
            records.append(record)
            return section, None

        _mutate_section(
            self._world,
            _CHECKPOINT_KEY,
            self._actor,
            f"langgraph checkpoint {checkpoint_id} thread {thread_id}",
            change,
        )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_id": checkpoint_id,
            }
        }

    def _records(self, thread_id: str) -> list[dict[str, Any]]:
        section = self._world.state().get(_CHECKPOINT_KEY, {})
        if not isinstance(section, dict):
            raise TypeError(f"document key {_CHECKPOINT_KEY!r} is not a mapping")
        records = section.get(thread_id, [])
        if not isinstance(records, list):
            raise TypeError(f"checkpoints for thread {thread_id!r} are not a list")
        for record in records:
            if not isinstance(record, dict) or not isinstance(
                record.get("checkpoint"), dict
            ):
                raise TypeError(f"malformed checkpoint record in thread {thread_id!r}")
        return records

    def _tuple(
        self, thread_id: str, records: list[dict[str, Any]], index: int
    ) -> dict[str, Any]:
        record = records[index]
        checkpoint_id = record["checkpoint"].get("id")
        parent_config = None
        if index > 0:
            parent_config = {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_id": records[index - 1]["checkpoint"].get("id"),
                }
            }
        return {
            "config": {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_id": checkpoint_id,
                }
            },
            "checkpoint": _deepcopy_state(record["checkpoint"]),
            "metadata": _deepcopy_state(record.get("metadata", {})),
            "parent_config": parent_config,
        }

    def get_tuple(self, config: dict[str, Any]) -> dict[str, Any] | None:
        thread_id = _thread_id(config)
        records = self._records(thread_id)
        if not records:
            return None
        wanted = config.get("configurable", {}).get("checkpoint_id")
        if wanted is None:
            return self._tuple(thread_id, records, len(records) - 1)
        for index, record in enumerate(records):
            if record["checkpoint"].get("id") == wanted:
                return self._tuple(thread_id, records, index)
        return None

    def list(
        self,
        config: dict[str, Any] | None = None,
        *,
        limit: int | None = None,
    ) -> Iterator[dict[str, Any]]:
        if limit is not None and (
            isinstance(limit, bool) or not isinstance(limit, int) or limit < 0
        ):
            raise TypeError("limit must be a nonnegative int or None")
        if config is None:
            section = self._world.state().get(_CHECKPOINT_KEY, {})
            thread_ids = sorted(section) if isinstance(section, dict) else []
        else:
            thread_ids = [_thread_id(config)]
        emitted = 0
        for thread_id in thread_ids:
            records = self._records(thread_id)
            for index in range(len(records) - 1, -1, -1):
                if limit is not None and emitted >= limit:
                    return
                yield self._tuple(thread_id, records, index)
                emitted += 1

    def delete_thread(self, thread_id: str) -> None:
        def change(section: dict[str, Any]) -> tuple[dict[str, Any], None]:
            section.pop(thread_id, None)
            return section, None

        _mutate_section(
            self._world,
            _CHECKPOINT_KEY,
            self._actor,
            f"langgraph delete thread {thread_id}",
            change,
        )


class LettaMemoryAdapter:
    """Letta-style core-memory blocks backed by WORLD state."""

    def __init__(self, world: World | str, *, actor: str = "letta-adapter"):
        self._world = _coerce_world(world)
        self._actor = actor

    @staticmethod
    def _validate_block(label: Any, value: Any, limit: Any) -> dict[str, Any]:
        if not isinstance(label, str):
            raise TypeError("block label must be a string")
        if not label:
            raise ValueError("block label must be nonempty")
        if not isinstance(value, str):
            raise TypeError("block value must be a string")
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
                raise TypeError("block limit must be a nonnegative int or None")
            if len(value) > limit:
                raise ValueError(
                    f"block {label!r} value length {len(value)} exceeds limit {limit}"
                )
        return {"label": label, "value": value, "limit": limit}

    def put_block(
        self, label: str, value: str, limit: int | None = None
    ) -> dict[str, Any]:
        block = self._validate_block(label, value, limit)

        def change(section: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
            section[label] = block
            return section, dict(block)

        return _mutate_section(
            self._world,
            _BLOCK_KEY,
            self._actor,
            f"letta block {label}",
            change,
        )

    def _section(self) -> dict[str, Any]:
        section = self._world.state().get(_BLOCK_KEY, {})
        if not isinstance(section, dict):
            raise TypeError(f"document key {_BLOCK_KEY!r} is not a mapping")
        for label, block in section.items():
            if not isinstance(block, dict):
                raise TypeError(f"malformed memory block {label!r}")
        return section

    def get_block(self, label: str) -> dict[str, Any] | None:
        block = self._section().get(label)
        return dict(block) if block is not None else None

    def list_blocks(self) -> list[dict[str, Any]]:
        section = self._section()
        return [dict(section[label]) for label in sorted(section)]

    def delete_block(self, label: str) -> None:
        def change(section: dict[str, Any]) -> tuple[dict[str, Any], None]:
            section.pop(label, None)
            return section, None

        _mutate_section(
            self._world, _BLOCK_KEY, self._actor, f"letta delete block {label}", change
        )

    def export_blocks(self) -> list[dict[str, Any]]:
        return self.list_blocks()

    def import_blocks(self, blocks: list[dict[str, Any]]) -> None:
        if not isinstance(blocks, list):
            raise TypeError("blocks must be a list")
        for block in blocks:
            if not isinstance(block, dict):
                raise TypeError("each block must be a dict")
        validated = [
            self._validate_block(
                block.get("label"), block.get("value"), block.get("limit")
            )
            for block in blocks
        ]
        labels = [block["label"] for block in validated]
        if len(set(labels)) != len(labels):
            raise ValueError("import contains duplicate block labels")

        def change(section: dict[str, Any]) -> tuple[dict[str, Any], None]:
            for block in validated:
                section[block["label"]] = block
            return section, None

        _mutate_section(
            self._world, _BLOCK_KEY, self._actor, "letta import blocks", change
        )
