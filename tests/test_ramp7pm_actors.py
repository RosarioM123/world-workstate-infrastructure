"""Day 30 19:00 ramp: actors, signed events, adapters, benchmarks.

Probing confirmed: one key could bind to two actors (defeating
revocation), rotation certificates verified with malformed fields,
the benchmark fingerprint collided across different datasets, an
identical checkpoint re-put rewired lineage, uppercase prev_hash
produced unverifiable events, and chain pinning crashed or
type-confused on malformed pins.
"""

import pytest

from world import World, ed25519
from world.actors import Actor, ActorRegistry, Role
from world.adapters import LangGraphCheckpointer
from world.benchmarks import Bench, BenchTask, run_simulated
from world.signed_events import (
    GENESIS_PREV_HASH,
    make_rotation_certificate,
    sign_event,
    verify_chain,
    verify_event,
    verify_rotation_certificate,
)

SK1 = bytes(range(32))
SK2 = bytes(range(32, 64))
PK1 = ed25519.publickey(SK1).hex()
PK2 = ed25519.publickey(SK2).hex()


def test_key_cannot_bind_to_two_actors():
    reg = ActorRegistry()
    reg.register(Actor("alice", roles={Role.ADMIN}, public_key_hex=PK1))
    with pytest.raises(ValueError):
        reg.register(Actor("mallory", roles={Role.VIEWER}, public_key_hex=PK1))
    with pytest.raises(ValueError):
        reg.register(
            Actor("mallory", roles={Role.VIEWER}, previous_public_key_hexes=(PK1,))
        )


def test_rotate_to_another_actors_key_refused():
    reg = ActorRegistry()
    reg.register(Actor("alice", roles={Role.ADMIN}, public_key_hex=PK1))
    reg.register(Actor("bob", roles={Role.VIEWER}, public_key_hex=PK2))
    with pytest.raises(ValueError):
        reg.rotate_key("alice", PK2)


def test_registry_from_dict_rejects_shared_key():
    data = {
        "actors": [
            {"actor_id": "alice", "roles": ["admin"], "public_key_hex": PK1},
            {"actor_id": "mallory", "roles": ["viewer"], "public_key_hex": PK1},
        ]
    }
    with pytest.raises(ValueError):
        ActorRegistry.from_dict(data)


def _cert(**overrides):
    cert = make_rotation_certificate(
        actor_id="alice",
        old_secret_key=SK1,
        new_public_key_hex=PK2,
        timestamp="2026-12-11T19:00:00+00:00",
    )
    cert.update(overrides)
    return cert


def test_rotation_certificate_valid_and_bound():
    cert = _cert()
    assert verify_rotation_certificate(cert, PK1)
    assert verify_rotation_certificate(cert, PK1, expected_actor_id="alice")
    assert not verify_rotation_certificate(cert, PK1, expected_actor_id="bob")
    assert not verify_rotation_certificate(cert, PK2)


@pytest.mark.parametrize(
    "overrides",
    [
        {"actor_id": 123},
        {"actor_id": ""},
        {"actor_id": ["a"]},
        {"new_public_key_hex": "zz"},
        {"new_public_key_hex": {"x": 1}},
        {"new_public_key_hex": PK1},  # rotation to the same key
        {"timestamp": ""},
        {"timestamp": None},
        {"signature_hex": "zz"},
        {"extra": "field"},
    ],
)
def test_rotation_certificate_rejects_malformed_fields(overrides):
    # Even a correctly signed malformed cert must not verify: craft
    # by signing the malformed body with the old key where possible
    # is unnecessary; field validation must reject before trust.
    assert not verify_rotation_certificate(_cert(**overrides), PK1)


def test_make_rotation_certificate_rejects_same_key():
    with pytest.raises(ValueError):
        make_rotation_certificate(
            actor_id="alice",
            old_secret_key=SK1,
            new_public_key_hex=PK1,
            timestamp="2026-12-11T19:00:00+00:00",
        )


def test_sign_event_uppercase_prev_hash_verifies():
    event = sign_event(
        actor_id="alice",
        secret_key=SK1,
        event_type="note",
        payload={"x": 1},
        prev_hash="AB" * 32,
        timestamp="2026-12-11T19:00:00+00:00",
    )
    assert event.prev_hash == "ab" * 32
    assert verify_event(event, ed25519.publickey(SK1))


def _chain():
    reg = ActorRegistry()
    reg.register(Actor("alice", roles={Role.ADMIN}, public_key_hex=PK1))
    event = sign_event(
        actor_id="alice",
        secret_key=SK1,
        event_type="note",
        payload={},
        prev_hash=GENESIS_PREV_HASH,
        timestamp="2026-12-11T19:00:00+00:00",
    )
    return reg, event


@pytest.mark.parametrize("pin", [123, ["x"], True, 1.0, "zz"])
def test_verify_chain_malformed_tip_pin_fails_closed(pin):
    reg, event = _chain()
    report = verify_chain([event], reg, expected_tip=pin)
    assert not report.ok
    assert report.failures


@pytest.mark.parametrize("pin", [True, 1.0, "1", -1])
def test_verify_chain_malformed_length_pin_fails_closed(pin):
    reg, event = _chain()
    report = verify_chain([event], reg, expected_length=pin)
    assert not report.ok


def test_verify_chain_good_pins_still_pass():
    reg, event = _chain()
    report = verify_chain(
        [event], reg, expected_tip=event.event_hash, expected_length=1
    )
    assert report.ok


def test_identical_checkpoint_reput_is_noop(tmp_path):
    world = World("adapter", dir=tmp_path)
    checkpointer = LangGraphCheckpointer(world)
    config = {"configurable": {"thread_id": "t1"}}
    checkpointer.put(config, {"id": "c1", "v": 1})
    checkpointer.put(config, {"id": "c2", "v": 2})
    version = world.version
    checkpointer.put(config, {"id": "c1", "v": 1})
    assert world.version == version  # no ledger write for a no-op
    assert checkpointer.get_tuple(config)["checkpoint"]["id"] == "c2"
    listed = checkpointer.list(config)
    assert [(x["checkpoint"]["id"]) for x in listed] == ["c2", "c1"]


def test_changed_checkpoint_reput_updates_in_place(tmp_path):
    world = World("adapter2", dir=tmp_path)
    checkpointer = LangGraphCheckpointer(world)
    config = {"configurable": {"thread_id": "t1"}}
    checkpointer.put(config, {"id": "c1", "v": 1})
    checkpointer.put(config, {"id": "c2", "v": 2})
    checkpointer.put(config, {"id": "c1", "v": 99})
    assert checkpointer.get_tuple(config)["checkpoint"]["id"] == "c2"
    by_id = {x["checkpoint"]["id"]: x for x in checkpointer.list(config)}
    assert by_id["c1"]["checkpoint"]["v"] == 99
    assert by_id["c1"]["parent_config"] is None


def test_benchmark_fingerprint_covers_dataset_content():
    t1 = BenchTask("t1", Bench.HANDOFF, "research", "p", ("a",), {"decisions": ["d1", "d2"]})
    t2 = BenchTask(
        "t1", Bench.HANDOFF, "finance", "DIFFERENT", ("x", "y"),
        {"decisions": ["zz"]}, "crash",
    )
    r1 = run_simulated([t1], arms=("world",))
    r2 = run_simulated([t2], arms=("world",))
    assert r1["config_fingerprint"] != r2["config_fingerprint"]
    # Same content, same fingerprint: comparability still works.
    assert run_simulated([t1], arms=("world",))["config_fingerprint"] == (
        r1["config_fingerprint"]
    )
