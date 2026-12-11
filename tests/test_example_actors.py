"""The actors/signed-events/adapters example runs unaided."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_actors_signed_events_example_runs(tmp_path):
    env = dict(os.environ)
    env["WORLD_DIR"] = str(tmp_path / "worlds")
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    run = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "actors_signed_events.py")],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert "alice can approve: False" in run.stdout
    assert "signed chain ok: True" in run.stdout
    assert "checkpoint step: 1" in run.stdout
    assert "chain valid: True" in run.stdout
    assert "rotation certificate ok: True" in run.stdout
    assert "chain ok after rotation: True" in run.stdout
    assert "truncated chain detected: True" in run.stdout
    assert "benchmark simulated: True" in run.stdout
