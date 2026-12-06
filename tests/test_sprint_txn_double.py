"""Regression tests for the sprint-txn simulated external system.

The experiment is only as trustworthy as its test double, so the
double's contract is pinned here: idempotent execution, durable
receipts, and the fault behaviors the protocol relies on.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

DOUBLE_PATH = (
    Path(__file__).resolve().parents[1] / "experiments" / "sprint-txn" / "double.py"
)
spec = importlib.util.spec_from_file_location("sprint_txn_double", DOUBLE_PATH)
double_mod = importlib.util.module_from_spec(spec)
sys.modules["sprint_txn_double"] = double_mod
spec.loader.exec_module(double_mod)


@pytest.fixture()
def double(tmp_path):
    d = double_mod.SimulatedExternalSystem(tmp_path / "double.db")
    yield d
    d.close()


def test_execute_is_idempotent_per_key(double):
    first = double.execute("k1", 10)
    second = double.execute("k1", 10)
    assert first == second
    assert double.effect_count() == 1


def test_distinct_keys_apply_distinct_effects(double):
    double.execute("k1", 10)
    double.execute("k2", 10)
    assert double.effect_count() == 2


def test_timeout_after_effect_records_receipt(double):
    with pytest.raises(double_mod.CallTimeout):
        double.execute("k1", 10, double_mod.FAULT_TIMEOUT_AFTER)
    assert double.effect_count() == 1
    receipt = double.lookup("k1")
    assert receipt is not None
    assert receipt["amount"] == 10


def test_timeout_no_effect_records_nothing(double):
    with pytest.raises(double_mod.CallTimeout):
        double.execute("k1", 10, double_mod.FAULT_TIMEOUT_NO_EFFECT)
    assert double.effect_count() == 0
    assert double.lookup("k1") is None


def test_crash_after_effect_records_receipt(double):
    with pytest.raises(double_mod.AgentCrash):
        double.execute("k1", 10, double_mod.FAULT_CRASH_AFTER)
    assert double.effect_count() == 1
    assert double.lookup("k1") is not None


def test_lookup_unknown_key_is_none(double):
    assert double.lookup("never-seen") is None
