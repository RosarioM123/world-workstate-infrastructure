"""Actors, RBAC, signed events, and adapters in one runnable pass.

Run: PYTHONPATH=src python3 examples/actors_signed_events.py
"""

import os
import tempfile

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
from world.transactions import authorize, begin_execution, propose


def main() -> None:
    world_dir = os.environ.get("WORLD_DIR") or tempfile.mkdtemp()
    world = World("actors-demo", dir=world_dir)

    alice_sk = bytes(range(32))
    bob_sk = bytes(range(32, 64))
    registry = ActorRegistry()
    registry.register(
        Actor(
            "alice",
            roles={Role.CONTRIBUTOR},
            public_key_hex=ed25519.publickey(alice_sk).hex(),
        )
    )
    registry.register(
        Actor(
            "bob",
            roles={Role.APPROVER, Role.EXECUTOR},
            public_key_hex=ed25519.publickey(bob_sk).hex(),
        )
    )
    print("alice can approve:", registry.can("alice", Permission.APPROVE))

    propose(
        world,
        "pay-1",
        "payment",
        {"requires_approval": True, "amount": 100},
        actor="alice",
        registry=registry,
    )
    authorize(world, "pay-1", actor="bob", approver="bob", registry=registry)
    key = begin_execution(world, "pay-1", actor="bob", registry=registry)
    print("executing with idempotency key:", key)

    first = sign_event(
        actor_id="alice",
        secret_key=alice_sk,
        event_type="payment.proposed",
        payload={"tx": "pay-1", "amount": 100},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T13:00:00Z",
    )
    second = sign_event(
        actor_id="bob",
        secret_key=bob_sk,
        event_type="payment.approved",
        payload={"tx": "pay-1", "amount": 100},
        prev_hash=first.event_hash,
        timestamp="2026-12-11T13:05:00Z",
    )
    report = verify_chain([first, second], registry)
    print("signed chain ok:", report.ok, "checked:", report.checked)

    # Rotate alice to a new key, authorized by a certificate the
    # old key signs. History signed with the old key still
    # verifies; a truncated chain fails against the pinned tip.
    alice_new_sk = bytes(range(64, 96))
    alice_new_pk = ed25519.publickey(alice_new_sk).hex()
    certificate = make_rotation_certificate(
        actor_id="alice",
        old_secret_key=alice_sk,
        new_public_key_hex=alice_new_pk,
        timestamp="2026-12-11T16:00:00Z",
    )
    old_pk = ed25519.publickey(alice_sk).hex()
    print(
        "rotation certificate ok:",
        verify_rotation_certificate(certificate, old_pk),
    )
    registry.rotate_key("alice", alice_new_pk)
    third = sign_event(
        actor_id="alice",
        secret_key=alice_new_sk,
        event_type="payment.note",
        payload={"tx": "pay-1", "note": "rotated"},
        prev_hash=second.event_hash,
        timestamp="2026-12-11T16:01:00Z",
    )
    chain = [first, second, third]
    print(
        "chain ok after rotation:",
        verify_chain(chain, registry, expected_tip=third.event_hash).ok,
    )
    print(
        "truncated chain detected:",
        not verify_chain(chain[:2], registry, expected_tip=third.event_hash).ok,
    )

    # Simulated benchmark instrument check: no model runs, and the
    # report says so.
    bench = run_simulated(seed_tasks(), arms=("world", "summary"))
    print("benchmark simulated:", bench["simulated"])

    saver = LangGraphCheckpointer(world)
    saver.put(
        {"configurable": {"thread_id": "demo"}},
        {"id": "cp1", "channel_values": {"step": 1}},
        {"source": "example"},
    )
    got = saver.get_tuple({"configurable": {"thread_id": "demo"}})
    print("checkpoint step:", got["checkpoint"]["channel_values"]["step"])

    memory = LettaMemoryAdapter(world)
    memory.put_block("persona", "I am a diligence agent.", limit=2000)
    print("persona block:", memory.get_block("persona")["value"])
    print("chain valid:", world.verify())


if __name__ == "__main__":
    main()
