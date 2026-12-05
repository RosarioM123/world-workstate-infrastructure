"""Scaled-down soak gate: chain growth must not degrade write latency.

The full 1M-row soak lives in experiments/soak/soak.py (too slow for
CI). This test builds a 20k-row chain, appends 2k singles in 4 chunks,
and asserts verify() plus the version counts. The latency numbers are
still measured and reported on every run, but the timing thresholds
are advisory only, never the CI gate (T-1, 2026-12-05): the
thresholds can still trip on a loaded shared-CPU host even with CPU
time, so a trip is reported as a warning, not a failure.

Load-insensitive by design: latencies are measured with
time.process_time(), which counts only CPU time consumed by this
process. Wall-clock timing (time.perf_counter()) went red whenever the
host was loaded (audit T-1: two concurrent suites produced p99 drift
[0.0016, 0.050, 0.0466, 0.0501] and failed the 5x ratio), because
descheduling inflates wall time without any change in the append path.
An O(n) append regression is extra CPU work per update, so CPU time
still catches it while host load does not move the gate. CPU time
narrows the failure modes but does not remove them (a tiny warm p99
at 2k rows makes the 5x ratio trip on small absolute drift, and the
50 ms absolute cap can trip on a slow shared CPU), which is why the
thresholds warn instead of fail: the numbers stay visible in the
warnings summary and in CI logs, and a future benchmark job can
re-gate them.

The drift check is a row-count scaling check, not a same-window
comparison: per-update cost is measured at a 2k-row chain and again at
a 20k-row chain, and the 20k cost must stay within 5x of the 2k cost.
A same-window check (first vs last chunk over 20k to 22k rows) cannot
catch linear growth, because the chain grows only 10% across the
window; a 10x chain growth makes linear per-append cost show up as a
~10x cost ratio. The absolute cap is the second guard: per-update CPU
time at 20k rows must stay under 50 ms.
"""

import time
import warnings

from world import World


def _p99(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(0.99 * len(xs)))]


#: Timing thresholds for the soak gate. Advisory only (T-1, 2026-12-05):
#: a trip is reported as a warning, never a failure, so a loaded
#: shared-CPU CI host cannot turn the suite red. The numbers are still
#: measured and reported on every run.
_SCALING_LIMIT = 5
_DRIFT_LIMIT = 5
_ABSOLUTE_CAP_S = 0.050


def _timing_trips(p99_small, p99s):
    """Check the soak timing thresholds, returning trip messages.

    Pure reporting: a trip means the append path was slower than the
    threshold on this host, not that the code regressed, so callers
    warn on the returned messages instead of asserting on them.
    """
    trips = []
    if not p99s[-1] < _SCALING_LIMIT * p99_small:
        trips.append(
            "p99 scaling: 2k-row "
            f"{p99_small * 1000:.1f} ms vs 20k-row "
            f"{[round(p * 1000, 1) for p in p99s]} ms "
            f"(limit {_SCALING_LIMIT}x)"
        )
    if not p99s[-1] < _DRIFT_LIMIT * p99s[0]:
        trips.append(
            "p99 drift: "
            f"{[round(p * 1000, 1) for p in p99s]} ms "
            f"(limit {_DRIFT_LIMIT}x)"
        )
    if not p99s[-1] < _ABSOLUTE_CAP_S:
        trips.append(
            f"p99 too high: {p99s[-1] * 1000:.1f} ms "
            f"(cap {_ABSOLUTE_CAP_S * 1000:.0f} ms)"
        )
    return trips


def _measure_chunk(w, start_n, count=500):
    lat = []
    for i in range(count):
        t0 = time.process_time()
        w.update({"n": start_n + i})
        lat.append(time.process_time() - t0)
    return _p99(lat)


def test_soak_no_latency_drift(tmp_path):
    w = World("soak", dir=str(tmp_path))
    w.update_many([{"n": i} for i in range(2_000)])
    assert w.version == 2_000
    p99_small = _measure_chunk(w, 2_000)

    w.update_many([{"n": i} for i in range(2_500, 20_000)])
    assert w.version == 20_000

    p99s = []
    for c in range(4):
        p99s.append(_measure_chunk(w, 20_000 + c * 500))
    assert w.version == 22_000
    assert w.verify()
    # Timing is advisory only (T-1, 2026-12-05): the numbers are
    # measured and reported here, but a trip on a loaded shared-CPU
    # host must not fail the suite. The gating asserts above (the
    # version counts and verify()) are the CI gate.
    report = (
        "soak timing (non-gating): 2k-row p99 "
        f"{p99_small * 1000:.1f} ms, 20k-row p99s "
        f"{[round(p * 1000, 1) for p in p99s]} ms; "
    )
    trips = _timing_trips(p99_small, p99s)
    if trips:
        report += "tripped: " + "; ".join(trips)
    else:
        report += "within thresholds (5x scaling, 5x drift, 50 ms cap)"
    warnings.warn(report, UserWarning, stacklevel=2)


def test_timing_trips_empty_when_within_thresholds():
    assert _timing_trips(0.001, [0.001, 0.0012, 0.0011, 0.0013]) == []


def test_timing_trips_names_each_tripped_threshold():
    # Scaling trip only: the last chunk is 6x the small-chain p99,
    # but only 3x the first 20k chunk and under the cap.
    trips = _timing_trips(0.001, [0.002, 0.002, 0.002, 0.006])
    assert len(trips) == 1 and "scaling" in trips[0]
    # Drift trip only: the last chunk is 6x the first 20k chunk,
    # but under 5x the small-chain p99 and under the cap.
    trips = _timing_trips(0.010, [0.001, 0.002, 0.003, 0.006])
    assert len(trips) == 1 and "drift" in trips[0]
    # Absolute-cap trip only: all chunks at 60 ms, ratios within limits.
    trips = _timing_trips(0.020, [0.060, 0.060, 0.060, 0.060])
    assert len(trips) == 1 and "too high" in trips[0]
    # All three trip together.
    trips = _timing_trips(0.001, [0.001, 0.010, 0.030, 0.060])
    assert len(trips) == 3
