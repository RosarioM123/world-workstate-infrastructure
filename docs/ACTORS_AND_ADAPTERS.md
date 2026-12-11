# Actors, signed events, and framework adapters

Day 30, 13:00 ramp session (2026-12-11). Build order items 3
and 4 from the approved Strategic Research Sprint report:
LangGraph and Letta adapters, signed events and per-actor RBAC.
Benchmark dataset design (`world.benchmarks`) landed alongside.

## Per-actor RBAC: `world.actors`

`ActorRegistry` holds `Actor` records (id, roles, optional
Ed25519 public key, revocation flag). Roles map to permissions:
viewer reads; contributor proposes; approver approves; executor
executes; verifier verifies; admin holds all. `registry.can`
answers, `registry.require` raises `PermissionDenied` naming the
actor and permission. Revocation strips every permission and is
one-way; reinstatement is a new registration under a new id.

`save_registry` / `load_registry` persist the registry under the
reserved `actors` document key, so registry history is part of
the hash-chained ledger.

Transaction transitions accept an optional `registry=`:
`propose` requires PROPOSE, `authorize` requires APPROVE (for the
approver when one is named), `begin_execution` requires EXECUTE.
Denial writes nothing. Without a registry, actor strings remain
self-asserted exactly as before; that compatibility is pinned by
test and stated here so nobody mistakes the default for a gate.

This is authorization, not authentication. Holding an actor id
proves nothing.

## Signed events: `world.signed_events`

`sign_event` binds actor id, event type, JSON payload, timestamp,
and previous event hash into one Ed25519 signature over a
domain-separated canonical encoding (payload key order does not
matter). `verify_chain(events, registry)` checks linkage,
registration, revocation, registered key, and signature, and
returns a report naming every failure. `append_event` /
`load_events` persist the log under the reserved `signed_events`
key with optimistic-concurrency appends against the current tip.

A valid signature proves the key holder signed exactly this
payload in exactly this chain position. It does not prove the
payload is true, the timestamp is honest (signer-asserted), or
the key was not stolen. Events from revoked actors fail chain
verification by policy: revocation means the key is no longer
trusted, and accepting its events silently would hide that.

## Framework adapters: `world.adapters`

Neither langgraph nor letta is installed here, and the budget is
$0, so both adapters are duck-typed interface shapes with no
framework dependency. They have not been tested against the real
packages; that limitation is the headline, not a footnote.

- `LangGraphCheckpointer` mirrors the checkpointer surface
  (`put`, `get_tuple`, `list`, `delete_thread`, configurable
  thread/checkpoint ids, parent config linkage), storing
  checkpoints as judged WORLD state under
  `langgraph_checkpoints`. It is not a `BaseCheckpointSaver`
  subclass.
- `LettaMemoryAdapter` mirrors core-memory blocks (label, value,
  character limit) with plain-dict export/import under
  `letta_memory_blocks`. Over-limit values and invalid imports
  are rejected atomically.

## Benchmark design: `world.benchmarks`

Preregistered instrument, no results: task schema, 12 seed tasks
(HandoffBench, RecoveryBench, EvidenceBench, DriftBench across
research, finance, software), fair-baseline arms (full history,
summary, structured state, Mem0, Letta, LangGraph checkpointing,
WORLD), dataset validation, and deterministic scoring that
penalizes hallucinated decisions, duplicate execution, and
unsupported citations. Live runs need model credentials that do
not exist in this environment; synthetic scores must be labeled
simulated.

## Measured costs

See `experiments/perf/RESULTS.md`: registry checks are
microseconds; pure-Python Ed25519 signing is about 5.7 ms and
chain verification about 8.8 ms per event; adapter writes are
about 1 to 2 ms at small section sizes and rewrite their section
per write.

## Runnable example

`examples/actors_signed_events.py` exercises all four modules in
one pass and is pinned by `tests/test_example_actors.py`.
