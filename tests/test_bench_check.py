"""Tests for the benchmark regression checker (Assignment 5).

The checker is the gate in the benchmark CI job: it must pass current
numbers, fail a real regression, fail when a size or metric has no
baseline (so a renamed metric can never silently pass), and pass a
metric sitting exactly at the tolerance boundary.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PERF = ROOT / "experiments" / "perf"


def _load(name, path):
    """Import a script module by file path (scripts are not packages)."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check_mod = _load("bench_check_regression", PERF / "check_regression.py")


def _baseline() -> dict:
    return json.loads((PERF / "baseline.json").read_text())


def _rows() -> list[dict]:
    baseline = _baseline()
    return [
        {"rows": 1000, **baseline["sizes"]["1000"]},
        {"rows": 5000, **baseline["sizes"]["5000"]},
    ]


def test_current_numbers_pass():
    baseline = _baseline()
    rows = [
        {"rows": 1000, **baseline["sizes"]["1000"]},
        {"rows": 5000, **baseline["sizes"]["5000"]},
    ]
    assert check_mod.compare(baseline, rows, float(baseline["tolerance"])) == []


def test_regression_breaches():
    baseline = _baseline()
    rows = _rows()
    rows[0]["append_ms"] = baseline["sizes"]["1000"]["append_ms"] * 6.0
    breaches = check_mod.compare(baseline, rows, float(baseline["tolerance"]))
    assert len(breaches) == 1
    assert "append_ms" in breaches[0] and "1000" in breaches[0]


def test_runner_variance_within_tolerance():
    # GitHub runners measured append up to ~3.4x this VM's baseline
    # on Dec 8 (two CI runs, write path only, local bench at
    # baseline), so the gate must not trip on that factor. A 3.5x
    # row passes; a real regression (6x, above) still breaches.
    baseline = _baseline()
    rows = _rows()
    rows[0]["append_ms"] = baseline["sizes"]["1000"]["append_ms"] * 3.5
    rows[1]["append_ms"] = baseline["sizes"]["5000"]["append_ms"] * 3.5
    assert check_mod.compare(baseline, rows, float(baseline["tolerance"])) == []


def test_exactly_at_tolerance_passes():
    baseline = _baseline()
    rows = _rows()
    rows[1]["verify_s"] = baseline["sizes"]["5000"]["verify_s"] * float(
        baseline["tolerance"]
    )
    assert check_mod.compare(baseline, rows, float(baseline["tolerance"])) == []


def test_missing_size_breaches():
    baseline = _baseline()
    rows = [{"rows": 20000, "append_ms": 0.5}]
    breaches = check_mod.compare(baseline, rows, float(baseline["tolerance"]))
    assert breaches == ["rows=20000: no baseline entry"]


def test_missing_metric_breaches():
    baseline = _baseline()
    rows = [{"rows": 1000, "append_ms": 0.5}]
    breaches = check_mod.compare(baseline, rows, float(baseline["tolerance"]))
    assert breaches[0] == "rows=1000: missing metric blame_worst_s"
    assert len(breaches) == len(baseline["sizes"]["1000"]) - 1


def test_main_exit_codes(tmp_path):
    bench = tmp_path / "bench.jsonl"
    bench.write_text(json.dumps({"rows": 1000, **_baseline()["sizes"]["1000"]}) + "\n")
    assert check_mod.main([str(bench)]) == 0
    bad = tmp_path / "bad.jsonl"
    row = {"rows": 1000, **_baseline()["sizes"]["1000"]}
    row["verify_s"] = row["verify_s"] * 10.0
    bad.write_text(json.dumps(row) + "\n")
    assert check_mod.main([str(bad)]) == 1


def test_bench_json_shape(tmp_path):
    """bench_core.py --json emits one parseable object per size row."""
    bench_mod = _load("bench_core_json", PERF / "bench_core.py")
    out = tmp_path / "bench.jsonl"
    out.write_text("")
    rows = bench_mod.bench_size(100, tmp_path)
    assert set(rows) == {
        "append_ms",
        "verify_s",
        "state_ms",
        "history_s",
        "merkle_root_s",
        "inclusion_proof_ms",
        "blame_worst_s",
        "resume_ms",
    }
    assert all(v >= 0 for v in rows.values())
