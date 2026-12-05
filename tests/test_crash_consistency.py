"""Crash-consistency: SIGKILL the writer mid-transaction, then verify.

Each round spawns a subprocess hammering a WORLD with 256KB updates
(widening the BEGIN IMMEDIATE..COMMIT window), kills it with SIGKILL at
a random moment, and asserts the database opens cleanly, verify() is
True, every row parses, and version() is sane. The worker's start/done
markers confirm the kill actually landed inside a transaction.
"""

import glob
import os
import sys
import tempfile

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..", "experiments", "crash-consistency")
)

from crash_test import run_round


def test_crash_round_cleans_up_its_temp_dir():
    # Each round's database holds 256KB-payload rows and run_round
    # used to leave the whole directory behind: a handful of suite
    # runs filled a small /tmp (measured 2026-12-05: 24 leftover
    # crash-* dirs, /tmp at 100%, later runs failing with disk-full
    # errors that look like code failures). A finished round must
    # remove its directory; a failed round reproduces from its seed.
    pattern = os.path.join(tempfile.gettempdir(), "crash-*")
    before = set(glob.glob(pattern))
    res = run_round(seed=20261205, payload_kb=256)
    assert res["rows"] > 0
    assert set(glob.glob(pattern)) == before


def test_sigkill_mid_transaction_leaves_clean_db():
    mids = 0
    for r in range(6):
        res = run_round(seed=20261015 + r, payload_kb=256)
        assert res["rows"] > 0
        mids += res["mid_transaction_kill"]
    # The test is only meaningful if kills actually hit the window.
    assert mids >= 1, "no kill landed mid-transaction; widen the payload"
