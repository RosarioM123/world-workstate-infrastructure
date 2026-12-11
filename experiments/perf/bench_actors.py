"""Measure actor/RBAC, signed-event, and adapter costs.

Run: PYTHONPATH=src python3 experiments/perf/bench_actors.py
Pure-Python Ed25519 dominates signing; numbers are local and
machine-dependent, recorded in RESULTS.md with that caveat.
"""

import statistics
import tempfile
import time

from world import World, ed25519
from world.actors import Actor, ActorRegistry, Permission, Role
from world.adapters import LangGraphCheckpointer, LettaMemoryAdapter
from world.benchmarks import run_simulated, seed_tasks
from world.signed_events import (
    GENESIS_PREV_HASH,
    make_rotation_certificate,
    sign_event,
    verify_chain,
    verify_rotation_certificate,
)


def _time(label, fn, reps):
    samples = []
    for _ in range(reps):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000)
    print(f"{label}: median {statistics.median(samples):.3f} ms over {reps}")


def main() -> None:
    registry = ActorRegistry()
    for i in range(100):
        registry.register(Actor(f"actor-{i}", roles={Role.CONTRIBUTOR}))
    _time(
        "registry.can (100 actors)",
        lambda: registry.can("actor-99", Permission.PROPOSE),
        1000,
    )

    sk = bytes(range(32))
    pk = ed25519.publickey(sk)
    registry.register(Actor("alice", roles={Role.CONTRIBUTOR}, public_key_hex=pk.hex()))
    _time(
        "sign_event",
        lambda: sign_event(
            actor_id="alice",
            secret_key=sk,
            event_type="note",
            payload={"n": 1},
            prev_hash=GENESIS_PREV_HASH,
            timestamp="2026-12-11T13:00:00Z",
        ),
        20,
    )
    events = []
    prev = GENESIS_PREV_HASH
    for i in range(10):
        event = sign_event(
            actor_id="alice",
            secret_key=sk,
            event_type="note",
            payload={"n": i},
            prev_hash=prev,
            timestamp="2026-12-11T13:00:00Z",
        )
        events.append(event)
        prev = event.event_hash
    _time("verify_chain (10 events)", lambda: verify_chain(events, registry), 10)

    # Rotation: certificate sign/verify, and chain verification
    # when the signer has retired keys on record (each event tries
    # the current key first, then retired keys).
    new_sk = bytes(range(32, 64))
    new_pk = ed25519.publickey(new_sk).hex()
    _time(
        "make_rotation_certificate",
        lambda: make_rotation_certificate(
            actor_id="alice",
            old_secret_key=sk,
            new_public_key_hex=new_pk,
            timestamp="2026-12-11T16:00:00Z",
        ),
        20,
    )
    certificate = make_rotation_certificate(
        actor_id="alice",
        old_secret_key=sk,
        new_public_key_hex=new_pk,
        timestamp="2026-12-11T16:00:00Z",
    )
    _time(
        "verify_rotation_certificate",
        lambda: verify_rotation_certificate(certificate, pk.hex()),
        20,
    )
    registry.rotate_key("alice", new_pk)
    _time(
        "verify_chain (10 events, 1 retired key)",
        lambda: verify_chain(events, registry),
        10,
    )
    _time(
        "run_simulated (12 seed tasks, 7 arms)",
        lambda: run_simulated(seed_tasks()),
        50,
    )

    with tempfile.TemporaryDirectory() as tmp:
        world = World("bench", dir=tmp)
        saver = LangGraphCheckpointer(world)
        counter = {"n": 0}

        def put_checkpoint():
            counter["n"] += 1
            saver.put(
                {"configurable": {"thread_id": "t"}},
                {"id": f"cp{counter['n']}", "channel_values": {"n": counter["n"]}},
                {},
            )

        _time("checkpointer.put (growing thread)", put_checkpoint, 50)
        _time(
            "checkpointer.get_tuple latest",
            lambda: saver.get_tuple({"configurable": {"thread_id": "t"}}),
            100,
        )
        memory = LettaMemoryAdapter(world)
        _time(
            "letta put_block",
            lambda: memory.put_block("persona", "x" * 500, limit=2000),
            50,
        )


if __name__ == "__main__":
    main()
