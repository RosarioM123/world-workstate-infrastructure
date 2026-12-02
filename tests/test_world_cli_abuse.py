"""Tests for CLI input abuse guards (Prompt 8, 2026-12-02).

Day 20 hardened the HTTP boundary (body cap, deep-nesting 400,
negative history limit, read rate limit). The local CLI surface
had the same shapes: unbounded file reads, uncaught RecursionError
on deeply nested input, and a negative history limit passed
straight to SQLite. Each test below failed (traceback, commit, or
full-log return) before the fix.
"""

import io
import json

import pytest

from world import World
from world.cli import main


@pytest.fixture()
def store(tmp_path):
    return str(tmp_path)


def cli(store, *argv):
    return main(["--dir", store, *argv])


def _deep_dict(depth):
    """A dict nested ``depth`` levels deep (parses and canonicalizes)."""
    d: dict = {}
    cur = d
    for _ in range(depth):
        cur["a"] = {}
        cur = cur["a"]
    return d


def _history_len(store, name):
    return len(World(name, dir=store).history())


def test_cli_update_oversized_file_is_rejected(store, tmp_path, capsys):
    _update = World("d", dir=store).update({"n": 1})
    assert _update == 1
    big = tmp_path / "big.json"
    big.write_text(json.dumps({"x": "y" * 2_000_000}))
    assert cli(store, "update", "d", "--file", str(big)) == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
    assert _history_len(store, "d") == 1  # nothing committed


def test_cli_update_deeply_nested_file_is_clean_error(store, tmp_path, capsys):
    World("d", dir=store).update({"n": 1})
    deep = tmp_path / "deep.json"
    deep.write_text("[" * 20000 + "]" * 20000)
    assert cli(store, "update", "d", "--file", str(deep)) == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
    assert _history_len(store, "d") == 1  # nothing committed


def test_cli_update_stdin_over_cap_is_rejected(store, capsys, monkeypatch):
    World("d", dir=store).update({"n": 1})
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(b'{"x": "' + b"y" * 2_000_000 + b'"}'))
    )
    assert cli(store, "update", "d", "--file", "-") == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
    assert _history_len(store, "d") == 1


def test_cli_update_many_oversized_file_is_rejected(store, tmp_path, capsys):
    World("d", dir=store).update({"n": 1})
    big = tmp_path / "big.jsonl"
    big.write_text("\n".join(json.dumps({"x": i}) for i in range(200_000)) + "\n")
    assert cli(store, "update-many", "d", "--file", str(big)) == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
    assert _history_len(store, "d") == 1


def test_cli_update_many_deeply_nested_line_aborts_before_append(
    store, tmp_path, capsys
):
    World("d", dir=store).update({"n": 1})
    lines = tmp_path / "lines.jsonl"
    lines.write_text(json.dumps({"x": 1}) + "\n" + "[" * 20000 + "]" * 20000 + "\n")
    assert cli(store, "update-many", "d", "--file", str(lines)) == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
    assert _history_len(store, "d") == 1  # the good line was not appended either


def test_cli_import_oversized_file_is_rejected(store, tmp_path, capsys):
    World("d", dir=store).update({"n": 1})
    big = tmp_path / "dump.jsonl"
    big.write_text('{"state": {"x": 1}, "status": "COMMITTED"}\n' * 40_000)
    assert cli(store, "import", "d", "--file", str(big)) == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
    assert _history_len(store, "d") == 1


def test_cli_import_deeply_nested_line_is_clean_error(store, tmp_path, capsys):
    World("d", dir=store).update({"n": 1})
    lines = tmp_path / "dump.jsonl"
    lines.write_text("[" * 20000 + "]" * 20000 + "\n")
    assert cli(store, "import", "d", "--file", str(lines)) == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
    assert _history_len(store, "d") == 1


def test_cli_import_transcript_oversized_file_is_rejected(store, tmp_path, capsys):
    big = tmp_path / "t.txt"
    big.write_text("Rosario: hello.\n" * 200_000)
    assert cli(store, "import-transcript", "d", "--file", str(big)) == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err


def test_cli_history_negative_limit_is_clean_error(store, capsys):
    World("d", dir=store).update({"n": 1})
    assert cli(store, "history", "d", "--limit", "-5") == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err


def test_world_history_negative_limit_raises(store):
    w = World("d", dir=store)
    w.update({"n": 1})
    with pytest.raises(ValueError, match="negative"):
        w.history(limit=-5)
    with pytest.raises(ValueError, match="negative"):
        w.history(limit=-1)
    assert len(w.history(limit=0)) == 0
    assert len(w.history(limit=1)) == 1


def test_cli_max_input_bytes_flag_raises_the_cap(store, tmp_path, capsys):
    World("d", dir=store).update({"n": 1})
    small = tmp_path / "small.json"
    small.write_text(json.dumps({"x": "y" * 100}))
    assert (
        cli(store, "--max-input-bytes", "100", "update", "d", "--file", str(small)) == 1
    )
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert _history_len(store, "d") == 1


def test_cli_max_input_bytes_flag_boundary_passes(store, tmp_path, capsys):
    World("d", dir=store).update({"n": 1})
    small = tmp_path / "small.json"
    text = json.dumps({"x": 1})
    small.write_text(text)
    assert (
        cli(
            store,
            "--max-input-bytes",
            str(len(text)),
            "update",
            "d",
            "--file",
            str(small),
        )
        == 0
    )
    assert capsys.readouterr().out.strip() == "2"
    assert _history_len(store, "d") == 2


def test_cli_diff_deeply_nested_state_is_clean_error(store, capsys):
    w = World("d", dir=store)
    w.update({"n": 1})
    w.update(_deep_dict(1500))
    assert cli(store, "diff", "d", "--from", "1", "--to", "2") == 1
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
