"""Prompt 8 CLI numeric argument validation tests.

``world serve --port`` accepted any integer: an out-of-range port
reached uvicorn and failed with a traceback-grade error instead of
an argparse usage error. ``--max-input-bytes`` accepted zero and
negatives, which made the input cap message nonsensical (a negative
read size reads the whole input in Python). Both are now validated
at parse time, exiting 2 with a usage error.
"""

import pytest

from world.cli import build_parser


@pytest.mark.parametrize("bad_port", ["0", "65536", "-1", "99999"])
def test_serve_port_rejects_out_of_range(bad_port):
    with pytest.raises(SystemExit) as excinfo:
        build_parser().parse_args(["serve", "w", "--port", bad_port])
    assert excinfo.value.code == 2


def test_serve_port_accepts_valid_range():
    args = build_parser().parse_args(["serve", "w", "--port", "8000"])
    assert args.port == 8000
    args = build_parser().parse_args(["serve", "w", "--port", "65535"])
    assert args.port == 65535


@pytest.mark.parametrize("bad", ["0", "-1"])
def test_max_input_bytes_rejects_non_positive(bad):
    with pytest.raises(SystemExit) as excinfo:
        build_parser().parse_args(["--max-input-bytes", bad, "list"])
    assert excinfo.value.code == 2


@pytest.mark.parametrize("bad", ["-1", "-100"])
@pytest.mark.parametrize(
    "flag", ["--rate-limit", "--read-rate-limit", "--max-body-bytes"]
)
def test_serve_limits_reject_negatives_at_parse_time(bad, flag):
    with pytest.raises(SystemExit) as excinfo:
        build_parser().parse_args(["serve", "w", flag, bad])
    assert excinfo.value.code == 2
