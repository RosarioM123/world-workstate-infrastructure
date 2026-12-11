"""Registry and signed-event log persisted inside WORLD state.

Persisting them in the ledger means registry changes and events
are hash-chained history, not side files a server can rewrite
without detection by chain verification plus a signed tip.
"""

from world import World, ed25519
from world.actors import (
    Actor,
    ActorRegistry,
    Permission,
    Role,
    load_registry,
    save_registry,
)
from world.signed_events import append_event, load_events, verify_chain

SK_A = bytes(range(32))


def test_registry_round_trip_through_world(tmp_path):
    world = World("persist", dir=tmp_path)
    registry = ActorRegistry()
    registry.register(Actor("alice", roles={Role.CONTRIBUTOR}))
    save_registry(world, registry, actor="alice")
    loaded = load_registry(world)
    assert loaded is not None
    assert loaded.can("alice", Permission.PROPOSE)


def test_load_registry_absent_is_none(tmp_path):
    world = World("persist", dir=tmp_path)
    assert load_registry(world) is None


def test_append_event_chains_and_verifies(tmp_path):
    world = World("persist", dir=tmp_path)
    registry = ActorRegistry()
    registry.register(
        Actor(
            "alice",
            roles={Role.CONTRIBUTOR},
            public_key_hex=ed25519.publickey(SK_A).hex(),
        )
    )
    save_registry(world, registry, actor="alice")
    first = append_event(
        world,
        actor_id="alice",
        secret_key=SK_A,
        event_type="note",
        payload={"n": 1},
        timestamp="2026-12-11T13:00:00Z",
    )
    second = append_event(
        world,
        actor_id="alice",
        secret_key=SK_A,
        event_type="note",
        payload={"n": 2},
        timestamp="2026-12-11T13:01:00Z",
    )
    assert second.prev_hash == first.event_hash
    events = load_events(world)
    assert [event.payload["n"] for event in events] == [1, 2]
    assert verify_chain(events, load_registry(world)).ok


def test_events_survive_reopen(tmp_path):
    world = World("persist", dir=tmp_path)
    append_event(
        world,
        actor_id="alice",
        secret_key=SK_A,
        event_type="note",
        payload={"n": 1},
        timestamp="2026-12-11T13:00:00Z",
    )
    reopened = World("persist", dir=tmp_path)
    assert len(load_events(reopened)) == 1
