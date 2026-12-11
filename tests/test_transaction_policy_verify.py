"""RBAC gate on verify and commit transitions."""

import pytest

from world import World
from world.actors import Actor, ActorRegistry, PermissionDenied, Role
from world.transactions import (
    authorize,
    begin_execution,
    commit,
    propose,
    record_observation,
    verify,
)


@pytest.fixture()
def world(tmp_path):
    return World("policy-verify", dir=tmp_path)


@pytest.fixture()
def registry():
    reg = ActorRegistry()
    reg.register(Actor("alice", roles={Role.CONTRIBUTOR}))
    reg.register(Actor("bob", roles={Role.APPROVER}))
    reg.register(Actor("carol", roles={Role.EXECUTOR}))
    reg.register(Actor("vera", roles={Role.VERIFIER}))
    return reg


def _observed(world, registry):
    propose(world, "tx1", "pay", {"amount": 5}, actor="alice", registry=registry)
    authorize(world, "tx1", actor="bob", registry=registry)
    key = begin_execution(world, "tx1", actor="carol", registry=registry)
    record_observation(
        world,
        "tx1",
        {"idempotency_key": key, "amount": 5},
        actor="carol",
    )


def test_executor_cannot_verify_own_work(world, registry):
    _observed(world, registry)
    with pytest.raises(PermissionDenied):
        verify(
            world,
            "tx1",
            lambda receipt, payload: True,
            actor="carol",
            registry=registry,
        )


def test_verifier_verifies_executor_commits(world, registry):
    _observed(world, registry)
    verify(
        world,
        "tx1",
        lambda receipt, payload: receipt["amount"] == payload["amount"],
        actor="vera",
        registry=registry,
    )
    record = commit(world, "tx1", actor="carol", registry=registry)
    assert record["status"] == "committed"


def test_verifier_cannot_commit(world, registry):
    _observed(world, registry)
    verify(world, "tx1", lambda r, p: True, actor="vera", registry=registry)
    with pytest.raises(PermissionDenied):
        commit(world, "tx1", actor="vera", registry=registry)
