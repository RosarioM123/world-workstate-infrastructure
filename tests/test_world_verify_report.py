"""verify_report(): the diagnostic form of verify() (Prompt 8).

verify() answers only True/False, so an operator told "hash chain
broken" had no way to learn which row broke or how without writing
their own walker. verify_report() returns the first broken seq and
the failure kind; verify() keeps its bool contract on top of it.
"""

import sqlite3
from contextlib import closing

from world import World


def _tamper(w, seq, column, value):
    with closing(sqlite3.connect(w.path)) as cx:
        cx.execute(f"UPDATE versions SET {column} = ? WHERE seq = ?", (value, seq))
        cx.commit()


def test_verify_report_ok_on_healthy_chain(tmp_path):
    w = World("ops", dir=str(tmp_path))
    w.update({"n": 1}, actor="a")
    w.update({"n": 2}, actor="a")
    assert w.verify_report() == {"ok": True}
    assert w.verify() is True


def test_verify_report_names_row_with_altered_state(tmp_path):
    w = World("ops", dir=str(tmp_path))
    w.update({"n": 1}, actor="a")
    w.update({"n": 2}, actor="a")
    w.update({"n": 3}, actor="a")
    _tamper(w, 2, "state", '{"n": 999}')
    report = w.verify_report()
    assert report["ok"] is False
    assert report["seq"] == 2
    assert report["reason"] == "hash mismatch"
    assert w.verify() is False


def test_verify_report_names_row_after_deleted_row(tmp_path):
    w = World("ops", dir=str(tmp_path))
    for i in range(1, 5):
        w.update({"n": i}, actor="a")
    with closing(sqlite3.connect(w.path)) as cx:
        cx.execute("DELETE FROM versions WHERE seq = 2")
        cx.commit()
    report = w.verify_report()
    assert report["ok"] is False
    # Row 3 is the first row whose recorded prev_hash no longer
    # matches the chain: the deletion is detected at the seam.
    assert report["seq"] == 3
    assert report["reason"] == "prev_hash mismatch"


def test_verify_report_names_row_with_rewritten_prev_hash(tmp_path):
    w = World("ops", dir=str(tmp_path))
    w.update({"n": 1}, actor="a")
    w.update({"n": 2}, actor="a")
    _tamper(w, 2, "prev_hash", "0" * 64)
    report = w.verify_report()
    assert report["ok"] is False
    assert report["seq"] == 2
    assert report["reason"] == "prev_hash mismatch"
