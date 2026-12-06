# WORLD Repository Audit Refresh (Zero-Budget Sprint, Assignment 1)

**Date:** 2026-12-05 (overnight run, Mission Day 25)
**Baseline tree:** local main at `18b6465` (Day 24c tip, suite 841 passed at last
landing). Inspected read-only while the Prompt 9 Priority 1 and 2 kickoff
session works on `mission/day-25-prompt9`; its in-flight edits to
`src/world/handoff.py` and `src/world/__init__.py` are noted where relevant
and are not audited as landed code.
**Refreshes:** `REPOSITORY_AUDIT.md` (Prompt 1, 2026-11-25, suite 500).
**Scope:** the three Zero-Budget Sprint objectives: (1) transactional
execution and recovery, (2) causal evidence graphs with invalidation
propagation, (3) independently verifiable cross-model continuity.

## 1. Existing functionality (verified by code inspection)

### Kernel: `src/world/` (stdlib only, no runtime dependencies)
- `core.py` (1,775 lines): the `World` primitive. A named JSON document in
  SQLite with judged, hash-chained versions. Append with optimistic
  concurrency (`update`, `update_many`, `_append_guarded`), named
  checkpoints and resume, full history, per-path blame, `verify()` and
  `verify_report()` chain verification, Merkle root with inclusion proofs,
  HMAC tip signing, Ed25519 tip signing with key rotation and rotation
  verification, field-level encryption with redaction, and an
  **idempotency table**: `update` accepts an `idempotency_key`; replaying a
  committed key returns the original seq instead of appending again
  (`_append_guarded` reports `committed_new=False` on a replay).
- `handoff.py` (1,498 lines): typed agent state. `AgentState` with
  `Decision`, `Evidence`, `Assumption`, `Task` (with `serves` links),
  strict validation (`validate_state`), save/load against a `World`,
  projection, decision `revision_chain`, and the provider-neutral
  continuation packet (`packet_from_state`, `continuation_packet`,
  `render_packet_text`). The in-flight kickoff session is adding `Source`,
  `Claim`, `Artifact`, and `VerificationResult` dataclasses with content
  hashes (Prompt 9 Priority 1).
- `provenance.py` (537 lines): decision provenance reconstruction over
  snapshots: `explain_decision`, `evidence_for_assumption`,
  `decisions_for_evidence`, `decisions_for_source`, `state_diff`,
  `unsupported_conclusions`, evidence classification and support status.
  This is a read-only causal query layer over state history.
- `research.py` (309 lines): the investment research pilot workflow,
  including `affected_by_evidence`: given an evidence id, the decisions
  and assumptions that cite it, their supersession successors, serving
  tasks, dependent tasks, and subtasks. This is the existing seed of
  dependency propagation (Prompt 6).
- `invariants.py` (283 lines): composable write-time invariants
  (`no_negative`, `monotonic`, `type_stable`, `immutable_fields`,
  `finite_numbers`, `require_keys`, `respect_locks`, `all_of`). The
  deterministic policy substrate; not yet a versioned policy system with
  approval requirements or role permissions (Prompt 9 Priority 4).
- `fieldcrypto.py`, `ed25519.py`: field encryption and a self-contained
  Ed25519 implementation, both covered by dedicated tests including the
  RFC 8032 vector.
- `server.py` (505 lines) and `cli.py` (793 lines): HTTP API (optional
  shared `api_key`, HMAC-compared; abuse hardening from Prompt 8) and the
  `world` CLI. Server auth is a single shared key, not per-actor
  authentication (Prompt 9 Priority 3, authorized but not yet built).

### Legacy layers (kept working, not the kernel)
- `src/world_engine/` (939-line engine, FastAPI app with its own auth,
  transcript ingestion) and `src/world_sdk/` (739-line ledger, client,
  index), plus root shims `app.py`, `engine.py`, `import_transcript.py`.
  Their fate is Rosario's open legacy decision (audit items L-1/L-2/L-3);
  nothing in the sprint depends on them.

### Formal and experimental assets
- `spec/`: `world.tla` (TLA+ spec), `model_check.py` (exhaustive model
  checker, 1.22M states at Day 1 measurement), `detsim.py`,
  `linearizability.py`.
- `experiments/`: Prompt 4 cross-model handoff harness (scripted result:
  packet 1.00 vs journal 0.65 vs summary 0.30), Prompt 6 research pilot
  with preregistered protocol, crash-consistency and soak drivers,
  lost-update experiment, perf benches.
- `tools/`: independent C# chain verifiers (`ChainVerify`,
  `ChainVerifyWorld`), bench tools, ledger export, guardrail audit.
- `research/`: evidence register, hypothesis, limitations, related work.

## 2. Test coverage
- 73 test files, 684 `def test` functions; suite reported 841 passed at
  the Day 24c landing (count includes parametrized and Hypothesis cases).
- Coverage gate 85% in CI (measured 95.16% at the Prompt 1 audit).
- Property-based testing exists (Hypothesis in `test_chain_properties.py`,
  `test_stateful.py`, `test_verify_fuzz.py`, backend parity).
- Adversarial coverage: `test_world_adversarial.py`, `test_redteam.py`,
  `test_api_security.py`, CLI abuse tests, crash consistency, concurrency,
  linearizability, soak.
- CI (`.github/workflows/ci.yml`): test matrix on Python 3.11/3.12/3.13, a
  C# verifier job that fails if the verifier tests skip, a pip-audit
  dependency job, ruff lint and format, mypy, and a frontend build job.
  CI has been red on main since 2026-12-03 with exactly one test job
  failing per run and the failing Python version rotating; local suite
  green throughout; failing test still unconfirmed because job logs are
  unreachable from this environment (Assignment 5 venue).

## 3. Reusable modules, mapped to the sprint objectives
- **Objective 1 (transactions):** `World.update` idempotency keys are the
  durable intent and dedup substrate; the hash-chained ledger is the
  execution record; checkpoints give named recovery points; invariants
  give the authorization gate shape. Missing: a transaction state machine
  (Proposed, Authorized, Executing, Observed, Verified, Committed) over
  external actions, a receipt store, and a reconciliation procedure. The
  ledger records state writes, not external side effects, so an action
  that timed out has no first-class representation today.
- **Objective 2 (evidence graph):** `provenance.py` queries and
  `research.affected_by_evidence` already compute dependency impact over
  snapshots; the kickoff session's Claim and Source objects complete the
  node set. Missing: a graph-level invalidation operation that walks the
  full claim to decision to task closure and flips verification status,
  and scaling measurements (Assignment 3 measures exactly this).
- **Objective 3 (continuity):** the continuation packet, scripted Prompt 4
  harness, and independent C# verifier are the reusable core. Missing:
  provider adapters and any live model run (credential-gated), and an
  Ollama local-model path (Assignment 4 investigates).

## 4. Missing capabilities (against the sprint and Prompt 9)
1. Transaction lifecycle for external actions (Bet 1; Assignment 2 builds
   the smallest correct version).
2. Signed events and per-actor authentication (Priority 3; the server
   still uses one shared key; tip signing exists but events themselves
   are not signed and actors are self-asserted strings).
3. Versioned policy system with human approval requirements, role-based
   permissions, and violation records (Priority 4; invariants are the
   substrate).
4. Externally anchored checkpoints and rollback detection (Priority 3;
   Merkle inclusion proofs exist, anchoring does not).
5. Provider adapters (OpenAI, Anthropic) and framework adapters
   (LangGraph, Letta) (Priorities 5 and 6; nothing exists).
6. Benchmark dataset of 30 to 50 multi-stage tasks and the VCR scoring
   implementation (Priority 7, absorbed into the benchmark program).
7. Evidence freshness and revalidation metadata (research Direction 4;
   no observation or expiration fields on Evidence today).

## 5. Architectural limitations
- Single-writer SQLite per world: correct and durable, but concurrent
  multi-process throughput is bounded by the WAL and lock behavior already
  hardened in Prompt 8; no sharding story, by design at this scale.
- Provenance and impact queries rescan snapshots; fine at current sizes,
  unmeasured at the synthetic scales Assignment 3 will generate.
- Two parallel stacks (kernel `world` vs legacy `world_engine` and
  `world_sdk`) double the surface a new contributor must understand; the
  split is documented but the legacy fate decision is still open.
- The HTTP server is a thin shell over one shared key; it cannot express
  per-actor authorization, which Priorities 3 and 4 require.
- No external-action boundary: WORLD records what agents wrote, not what
  the outside world did in response. Assignment 2 exists to close this.

## 6. Dependencies and free alternatives
- Runtime: the kernel is stdlib-only. Optional server extra pins FastAPI
  and uvicorn (both free, open source). No commercial database: SQLite.
- Test stack: pytest, pytest-cov, Hypothesis, httpx, all free and pinned.
- Nothing paid is in the dependency tree. The sprint's suggested tools
  are all satisfiable at $0: NetworkX is free but not currently a
  dependency; the evidence graph can be built on stdlib adjacency maps
  first, adding NetworkX only if a measurement justifies it. Ollama is
  free and local; it is not installed in this environment, which
  Assignment 4 must verify before promising local-model runs.
- CI runs on free GitHub Actions minutes for a public repo; the existing
  workflow already covers unit, property-based, adversarial, and security
  scanning jobs (Assignment 5 is refinement, not creation).

## 7. What this refresh changes versus the 2026-11-25 audit
- Suite 500 to 841; test files 51 to 73.
- Prompts 4 to 8 landed since: continuation packet and scripted harness,
  provenance module, research pilot, CLI and docs developer experience,
  and the Prompt 8 hardening program (abuse limits, silent-coercion
  removal, storage error shaping, verify_report).
- New open item since the audit: CI red on main since 2026-12-03,
  failing test unconfirmed.
- Unchanged open decisions: legacy stack fate, whole-world deletion,
  D-8 top-level exports, Prompt 3 proposal section 8 remainder.
