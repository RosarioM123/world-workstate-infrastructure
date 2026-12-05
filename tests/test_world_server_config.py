"""Prompt 8 server configuration validation tests.

``create_app`` numeric and credential configuration used to be
accepted unchecked: a string rate limit crashed requests with a
500 at comparison time, a float limit silently became a fractional
budget, and a negative body cap rejected every request with 413.
Configuration now fails fast at app creation.
"""

import pytest

from world.server import create_app


@pytest.mark.parametrize("bad", ["60", 2.5, True, None])
@pytest.mark.parametrize("param", ["write_limit_per_min", "read_limit_per_min"])
def test_rate_limits_reject_non_ints(tmp_path, param, bad):
    with pytest.raises(TypeError, match=f"{param} must be an int"):
        create_app("cfg", dir=str(tmp_path), **{param: bad})


@pytest.mark.parametrize("param", ["write_limit_per_min", "read_limit_per_min"])
def test_rate_limits_reject_negatives(tmp_path, param):
    with pytest.raises(ValueError, match=f"{param} must be >= 0"):
        create_app("cfg", dir=str(tmp_path), **{param: -1})


@pytest.mark.parametrize("bad", ["1024", 1.5, True, None])
def test_max_body_bytes_rejects_non_ints(tmp_path, bad):
    with pytest.raises(TypeError, match="max_body_bytes must be an int"):
        create_app("cfg", dir=str(tmp_path), max_body_bytes=bad)


@pytest.mark.parametrize("bad", [0, -5])
def test_max_body_bytes_rejects_non_positive(tmp_path, bad):
    with pytest.raises(ValueError, match="max_body_bytes must be >= 1"):
        create_app("cfg", dir=str(tmp_path), max_body_bytes=bad)


def test_api_key_and_actor_reject_non_strings(tmp_path):
    with pytest.raises(TypeError, match="api_key must be a string or None"):
        create_app("cfg", dir=str(tmp_path), api_key=123)
    with pytest.raises(TypeError, match="actor must be a string or None"):
        create_app("cfg", dir=str(tmp_path), actor=3)
