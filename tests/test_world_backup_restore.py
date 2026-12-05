"""Backup and restore of a primitive world by file copy (Prompt 8).

The .db file is the whole world: versions, checkpoints,
idempotency keys, and escrowed field keys live in it. Copying the
file must be a complete backup: a restored copy verifies, serves
the same state and checkpoints, decrypts the same fields, honors
the same idempotency keys, and continues the chain where the
original left off. This pins that guarantee for the primitive
(the SDK ledger has its own copy-based tests).
"""

import shutil
from pathlib import Path

import pytest

from world import InvariantViolation, World
from world.invariants import monotonic

MASTER = b"master-key-32-bytes-for-tests-0000"


def test_file_copy_restore_roundtrip(tmp_path):
    src_dir = tmp_path / "live"
    w = World("ops", dir=str(src_dir), invariants=[monotonic("n")])
    w.update({"n": 1, "plan": "alpha"}, actor="a")
    w.update_encrypted(MASTER, {"n": 2, "plan": "beta", "ssn": "000"}, ["ssn"])
    with pytest.raises(InvariantViolation):
        w.update({"n": 1, "plan": "regress"}, actor="a")  # REJECTED row 3
    w.checkpoint("stable")
    tip_seq = w.update({"n": 3, "plan": "gamma"}, actor="a", idempotency_key="k-1")
    before_state = w.state()
    before_checkpoint = w.state(checkpoint="stable")
    assert w.verify()

    # Backup: copy the file. Restore: fresh directory, original gone.
    backup = tmp_path / "backup.db"
    shutil.copyfile(w.path, backup)
    restored_dir = tmp_path / "restored"
    restored_dir.mkdir()
    shutil.copyfile(backup, restored_dir / "ops.db")
    shutil.rmtree(src_dir)

    r = World("ops", dir=str(restored_dir), invariants=[monotonic("n")])
    assert r.verify()
    assert r.state() == before_state
    assert r.state(checkpoint="stable") == before_checkpoint
    assert r.version == tip_seq
    # Escrowed keys survived: the encrypted field still decrypts.
    decrypted = r.decrypt_fields(MASTER, r.state(version=2))
    assert decrypted["ssn"] == "000"
    # The idempotency key survived: replaying it appends nothing.
    assert (
        r.update({"n": 3, "plan": "gamma"}, actor="a", idempotency_key="k-1")
        == tip_seq
    )
    assert r.version == tip_seq
    # The chain continues from the restored tip, and still verifies.
    new_seq = r.update({"n": 4, "plan": "delta"}, actor="a")
    assert new_seq == tip_seq + 1
    assert r.verify()
    # The REJECTED row is still auditable after the restore.
    assert r.proposal(3)["status"] == "REJECTED"


def test_restore_detects_tampered_backup(tmp_path):
    w = World("ops", dir=str(tmp_path / "live"))
    w.update({"n": 1}, actor="a")
    backup = Path(tmp_path) / "backup.db"
    shutil.copyfile(w.path, backup)
    # Corrupt one byte inside the stored state of the backup.
    data = bytearray(backup.read_bytes())
    idx = data.find(b'"n": 1')
    if idx == -1:
        idx = data.find(b'"n":1')
    assert idx != -1
    data[idx + 5] = ord("9")
    backup.write_bytes(bytes(data))
    restored_dir = tmp_path / "restored"
    restored_dir.mkdir()
    shutil.copyfile(backup, restored_dir / "ops.db")
    r = World("ops", dir=str(restored_dir))
    # The hash chain catches the edit: a backup is only trustworthy
    # after verify() passes on the restored copy.
    assert r.verify() is False
