# WORLD Strategic Research Sprint Report

**Date:** 2026-12-08 (Mission Day 27, 07:00 session)
**Status:** For Rosario's review. No build order changes until she reviews it.
**Issue:** #38 (Strategic Research Sprint report, five tracks, one comprehensive report)
**Evidence base:** Zero-Budget Sprint Assignments 1 to 5 (2026-12-05 to 2026-12-06),
Prompt 9 Priorities 1 and 2, the Assignment 1 audit refresh
(`docs/AUDIT_REFRESH_2026-12-06.md`), and the experiment artifacts on disk.
**Suite at report time:** 912 passed, 2 warnings (baseline 2026-12-08, before this docs-only change).

**Reading rule.** Every number in this report traces to an artifact on disk or to a
source checked on 2026-12-08. Numbers from the three sprint experiments are
simulated or scripted, and are labeled as such wherever they appear. Competitor
capabilities are stated only as their makers document them; anything this session
did not check is labeled unconfirmed, never asserted. No novelty claim appears
without literature support. No speculative feature is described as implemented.

## Executive summary

WORLD is a system of record for autonomous work: durable, accountable,
recoverable, independently verifiable state for agent work, distinct from what an
agent says it did, what it attempted, what actually happened, and what has been
independently verified. The December 6 experiments measured three of its
foundations against fair baselines, and all three held:

- **Transactions (Assignment 2):** over 10,000 seeded failure scenarios, the
  WORLD arm produced 0 duplicate external actions and recovered correctly in
  every fault scenario, against a naive blind-retry baseline at 0.4964 duplicate
  rate and 0.2882 recovery. The measured price is about 56x latency per action
  (11.64 ms vs 0.21 ms), because every transition is a durable hash-chained
  write. The guarantee holds only against a cooperating external system (one
  that honors idempotency keys and keeps receipts). Exactly-once execution
  across arbitrary external systems is not claimed.
- **Evidence (Assignment 3):** invalidation propagation matched ground truth
  exactly in 100 of 100 seeded challenges at sizes from 200 to 10,000 entities,
  with no conclusion left silently asserted. Impact queries scale near-linearly
  (5.14 ms at 10,000 entities). The challenge operation is the first measured
  bottleneck: 146.8 ms at 10,000 entities, because it deep-copies and
  revalidates the whole state.
- **Continuity (Assignment 4):** the continuation packet scored Verified
  Continuity Rate 1.0 on all 18 required elements in all 15 scripted handoffs
  after the one measured hole (in-flight transactions were not carried) was
  fixed and re-measured. Lossy summary scored 0.4722 and prose journal 0.6667
  on the same elements. Scripted readers measure representation
  extractability, not model behavior; no live-model result is claimed.

**Recommendation (detailed in section 15):** build Bet 1 first, the transaction
lifecycle, hardened into a receipt store, a reconciliation procedure, and a
saga/compensation design, with the snapshot-growth and challenge-cost findings
fixed alongside it. Then the framework adapters (integrate, do not compete),
then signed events and per-actor auth once Rosario decides the RBAC gate.
Prompt 9 Priorities 3 to 9 stay paused behind this report except Priority 7,
absorbed into the benchmark program in section 12.

## 1. Existing architecture audit (summary of the Assignment 1 refresh)

The full refresh is `docs/AUDIT_REFRESH_2026-12-06.md` (suite 841 at audit time;
912 at report time). What exists, verified by code inspection:

- **Kernel (`src/world/`, stdlib only, no runtime dependencies):** `World`, a
  named JSON document in SQLite with judged, hash-chained versions; optimistic
  concurrency; named checkpoints and resume; full history; per-path blame;
  `verify()` and `verify_report()`; Merkle root with inclusion proofs; HMAC and
  Ed25519 tip signing with key rotation; field-level encryption with redaction;
  an idempotency table on `update`. Typed agent state (`handoff.py`:
  Decision, Evidence, Assumption, Task, plus Source, Claim, Artifact,
  VerificationResult from Prompt 9 Priority 1); provenance queries
  (`provenance.py`); the research pilot (`research.py`); composable write-time
  invariants (`invariants.py`); HTTP API and CLI with Prompt 8 abuse hardening.
- **New since the refresh:** `src/world/transactions.py` (transaction lifecycle
  for external actions, Issue #35), `src/world/impact.py` (dependency graph,
  blast radius, challenge operation, Priority 2), continuation packets that
  carry non-terminal transactions at the pinned version (Issue #36), four named
  CI jobs (property, adversarial, security-scan, benchmark; Issue #37).
- **Formal and experimental assets:** TLA+ spec and exhaustive model checker
  (`spec/`), independent C# chain verifiers (`tools/`), crash-consistency and
  soak drivers, perf benches, the Prompt 4 handoff harness, and the three
  sprint experiments.
- **Legacy layers:** `src/world_engine/` and `src/world_sdk/` still ship; their
  fate is Rosario's open decision (audit items L-1/L-2/L-3). Nothing in the
  sprint depends on them.
- **Test coverage:** 912 tests passing locally; CI gate 85% coverage (93.45%
  measured 2026-12-06 with the CI command). Property-based (Hypothesis),
  adversarial, redteam, fuzz, crash, concurrency, soak, and linearizability
  coverage exist.

**Gaps that still stand (from the refresh, unchanged except where noted):**
transaction lifecycle for external actions (now built in its smallest form,
needs hardening); signed events and per-actor auth (Priority 3, gated on
Rosario's RBAC decision); versioned policy with approval requirements and
role permissions (Priority 4); externally anchored checkpoints and rollback
detection; provider and framework adapters (Priorities 5 and 6, nothing
exists); the 30 to 50 task benchmark dataset and VCR scoring implementation
(Priority 7, now designed in section 12, not built); evidence freshness and
revalidation metadata (Direction D4, nothing exists).

**New findings since the refresh (from the experiments):** snapshot-per-version
storage grows quadratically (a 1,000-scenario probe filled the 512 MB /tmp);
`challenge_evidence` deep-copies and revalidates the whole state on every call
(146.8 ms at 10,000 entities); the idempotency table sits outside the hash
chain (open item F3b: binding keys into the row hash would break verification
of existing databases); CI on main is red since 2026-12-03 with one test job
failing per run and the failing test still unconfirmed (narrowed: not in the
property or adversarial subsets, not lint, not reproducible locally with or
without coverage on 3.12); the Pages deploy workflow fails on every tip at
`actions/configure-pages@v5` (cause on file: Pages not enabled in repo
settings, Rosario's manual toggle).

## 2. Measured evidence (what the experiments actually showed)

All three experiments were preregistered (PROTOCOL.md in each experiment
directory) before their runs, on this VM, Python 3.12.3, master seed
20261206 unless noted. Raw results are in each `results/` directory.

### 2.1 Transaction experiment (`experiments/sprint-txn`)

Simulated external system (local SQLite test double), deterministic scripted
agents, no real action, model, or service involved.

| Metric | WORLD arm | Naive baseline |
|---|---|---|
| Scenarios | 10,000 | 10,000 |
| Fault scenarios (same seeded stream) | 6,974 | 6,974 |
| Duplicate actions | 0 | 4,964 |
| Duplicate scenario rate | 0.0 | 0.4964 |
| Lost actions | 0 | 0 |
| Recovery correct rate (fault scenarios) | 1.0 | 0.2882 |
| Mean latency per scenario | 11.64 ms | 0.21 ms |
| Median latency per scenario | 11.18 ms | 0.19 ms |

Concurrency batch (WORLD arm only): 200 scenarios, two executor threads
racing the same transaction, 0 duplicate actions, exactly one winning executor
per scenario. The preregistered predictions held: the naive duplicate rate
matches the predicted share of effected-but-unseen faults, and WORLD recovery
was correct on every fault scenario. Two harness failures were found and fixed
during the build (a thread-unsafe double silently counted a dead worker as
success; the quadratic storage growth above), both recorded in the experiment
RESULTS.md.

**What it does not show:** anything about real external APIs. A system that
ignores idempotency keys or cannot be queried for receipts removes the
precondition, and no result here applies to it. A receipt proves the double
recorded an outcome; it does not prove the outcome is true in the world.

### 2.2 Evidence experiment (`experiments/sprint-evidence`)

Synthetic layered sparse graphs only; ground truth from the generator's own
recorded edges with an independent breadth-first closure, never from WORLD's
graph code. 20 seeded challenges per size, 100 total.

| Entities | Edges | Impact mismatches | Challenge failures | Impact mean | Challenge mean | Peak memory |
|---|---|---|---|---|---|---|
| 200 | 166 | 0 | 0 | 0.10 ms | 2.6 ms | 0.11 MB |
| 1,000 | 879 | 0 | 0 | 0.41 ms | 12.0 ms | 0.49 MB |
| 2,000 | 1,731 | 0 | 0 | 1.01 ms | 27.1 ms | 0.96 MB |
| 5,000 | 4,382 | 0 | 0 | 2.46 ms | 65.7 ms | 2.54 MB |
| 10,000 | 8,696 | 0 | 0 | 5.14 ms | 146.8 ms | 5.08 MB |

Correctness is exact at every size. Impact queries scale near-linearly.
Challenge cost is the named bottleneck (about 29x the impact query at the same
size). Memory is about 0.5 KB of traced peak allocation per entity. Limits:
synthetic graphs have no hubs and no supersession chains, so hub-heavy scaling
is unmeasured; correctness is verified against the generator's edge semantics,
which mirror the documented `dependency_graph` semantics.

### 2.3 Cross-model experiment (`experiments/sprint-crossmodel`)

Scripted agents only; no real model, action, or document. 15 scenarios (5
seeds x 3 families: research diligence, finance memo, software task) x 3
conditions (WORLD packet, lossy summary, prose journal), 45 handoffs per
phase, scored by an independent evaluator over 18 required elements (VCR: 1
full, 0.5 partial, 0 miss). The double is the Assignment 2 simulated external
system, reused unchanged.

| Condition | Phase A VCR | Phase B VCR | Duplicate rate | Stale rate | Bundle (words) |
|---|---|---|---|---|---|
| WORLD packet | 0.8889 | 1.0 | 0.0 | 0.0 | 548.2 / 580.9 |
| Summary | 0.4722 | 0.4722 | 0.0 | 0.0 | 114.1 |
| Journal | 0.6667 | 0.6667 | 0.0 | 0.0 | 203.1 |

Phase A: packet 1.0 on every state element, 0.0 on the two transaction
elements, exactly as preregistered, because the shipped packet carried no
in-flight transactions while both prose conditions named the interrupted
transaction and its idempotency key. The fix (packets carry non-terminal
transactions at the pinned version) cost 32.7 words per packet on average.
Phase B: packet 1.0 on all 18 elements in all 15 scenarios; max effect count 1
everywhere, so no interrupted action was ever re-executed. The ordering
matches Prompt 4 (packet 1.00, journal 0.65, summary 0.30 on its 10 items).
The packet's edge is structure, not facts: information parity held, and the
packet wins where prose has no field for the fact (ids, supersession links,
confidence and status metadata, state version, transaction record). The
journal ties the packet on 6 of 18 elements. Duplicate and stale-claim rates
are 0 in all conditions because fixed readers lose items instead of getting
them wrong; those metrics only become informative with a real model reader.

**Ollama investigation (2026-12-06, after the scripted run):** Ollama 0.40.21
is installed and serving on 127.0.0.1:11434, but no model could be pulled (the
registry endpoint does not answer from this VM; two pull attempts failed).
No real-model run is claimed. A real-model run still needs a pulled model plus
a model-reader prompt and free-text answer parsing in the harness.

## 3. Track 1: Distributed systems

**Question:** what does durable agent execution actually guarantee, and where
does WORLD sit relative to it?

**Established practice (checked 2026-12-08).** Temporal is the canonical
durable execution system. Its own documentation states the guarantee
precisely: for an activity with a retry policy, Temporal guarantees the
activity will be observed as completed exactly once, but the activity may be
executed multiple times and may even partially complete more than once. Its
docs recommend activities be idempotent, note that idempotency keys are
enforced by the external service rather than by the activity, and warn that a
workflow retry or reset starts a new run that mints fresh keys unless the
workflow is keyed by a business ID (Temporal docs, activity definition;
temporal.io blog on idempotent workflows, both checked 2026-12-08). The
split is the core mental model: transport and workers are at-least-once;
committed durable history is exactly-once per durable identifier. WORLD's
transaction experiment reproduces that split at agent scope: the ledger
guarantees the record; the external system must cooperate for the effect.

**What WORLD adds to the pattern.** Temporal persists execution state (where
the program is) for one workflow system. WORLD persists work state (what was
decided, assumed, and left open, and why) in a form a different model in a
different tool can read, with the transaction lifecycle (Proposed, Authorized,
Executing, Observed, Verified, Committed) as the record of an external action
rather than of a program counter. The two layers are composable, not
substitutes: a serious deployment would plausibly use both, with Temporal (or
a LangGraph checkpointer) resuming the run and WORLD briefing the next
participant.

**Deliverables for this track:** (a) architecture proposal: the transaction
lifecycle as the durable record, with the receipt store and reconciliation
procedure as first-class components (section 9, opportunity O1); (b)
competitor implementations: Temporal's activity/retry model and LangGraph's
checkpointers, as documented above; (c) failure-mode analysis: timeout after
effect, crash after effect, duplicate start, concurrent executors, receipt
loss, non-cooperating external system, key minted per run instead of per
business action (section 13); (d) protocol spec: the lifecycle states and
transitions already implemented in `src/world/transactions.py`, extended by
the receipt and reconciliation design in O1; (e) complexity: the lifecycle is
one module over the existing ledger and idempotency table, no new storage
engine; the expensive parts are the receipt store's retention policy and the
reconciliation procedure's escalation rules, both policy decisions rather than
code volume; (f) novelty: none claimed. Durable execution, idempotency keys,
sagas, and reconciliation are established practice. WORLD's claim is narrower:
the lifecycle record is part of the same verifiable work state as the
decisions and evidence, so one audit answers what was decided, what was
attempted, and what happened.

**Open items for this track:** the saga/compensation design (multi-step
actions with partial effects) is unbuilt; fencing tokens and optimistic
concurrency across processes are unmeasured; the F3b question (binding
idempotency keys into the row hash) is undecided because it breaks
verification of existing databases.

## 4. Track 2: AI research (literature review)

**Question:** what is known about long-horizon agent memory, handoffs, and
reliability, and what would have to be true for WORLD to be new?

**Reviewed literature (citations this project can stand behind).**

- **MemGPT (Packer et al., 2023), "MemGPT: Towards LLMs as Operating
  Systems."** The reference design for agent-managed memory: the context
  window as a memory hierarchy the model itself pages in and out of, with
  core memory, archival memory, and recall memory. Letta is the productized
  successor. WORLD does not implement this hierarchy and claims no advance on
  it; WORLD's state is written by explicit typed writes and judged by
  invariants, not paged by the model.
- **Generative Agents (Park et al., UIST 2023).** Memory streams plus
  reflection for believable simulated agents. Its memory serves behavior, not
  verifiable shared work state. Adjacent landmark only.
- **W3C PROV (PROV-DM, W3C Recommendation 2013, checked 2026-12-08).** The
  standard provenance model: entities, activities, and agents, joined by
  wasGeneratedBy, used, wasDerivedFrom, wasAssociatedWith, wasAttributedTo.
  PROV describes provenance as asserted: it captures someone's account of what
  happened, not absolute truth. That distinction is the same one WORLD draws
  between integrity verification (the hash chain) and factual truth
  verification (which WORLD does not perform). PROV is the natural export
  vocabulary for WORLD's evidence graph (opportunity O5, section 9), and no
  PROV export exists today.
- **Memory systems as documented by their makers (checked 2026-12-08).**
  Mem0 is a memory layer: an LLM extracts facts from conversations, stores
  them under user, agent, or run scope, and retrieves them by hybrid search
  (semantic, BM25, entity). Its v3 line is single-pass ADD-only extraction;
  graph memory is a managed Platform feature in v3, not in the open-source
  SDK. Letta is a stateful agent server: PostgreSQL-backed, memory blocks
  (persona, human) always in context, archival memory in a vector store,
  conversation history compacted over time; the server owns all state and the
  agent edits its own memory through tools. LangGraph checkpointers snapshot
  graph state per super-step, keyed by thread_id, with time travel, branching,
  and resume after interrupt; PostgresSaver is the production backend.

**What the literature does not settle (open research gaps, from
`research/RELATED_WORK.md` and this sprint):** revision chains (structured
state failed to transmit revision history in Experiment #002; Experiment #003
could not discriminate; still unresolved); cross-model handoffs (all handoff
evidence here is same-model-family; scripted readers only); summary parity at
scale (one strong summary nearly matched structured state at n=1; no powered
comparison exists in this repo or, as far as verified, as a public benchmark);
human auditability (no study measures whether a human traces a decision to its
evidence faster from structured state than from a transcript); ontology
generality (the schema has been exercised on investment-research tasks only);
verification in practice (whether any real workflow would ever check the hash
chain is a behavioral question no benchmark here answers); write-side behavior
(whether being judged by invariants changes what agents record is untested).

**Formal hypothesis (track 2 deliverable, stated with falsifiability):**
H1: a typed continuation packet preserves strictly more required work-state
elements across a model change than a lossy summary or prose journal of the
same facts, measured by VCR over preregistered elements. Falsified if, on the
benchmark in section 12 with live-model readers, the packet does not beat both
baselines on VCR with a confidence interval excluding zero. H2: invalidation
propagation over the evidence graph identifies every dependent conclusion
needing revision (exact match to ground truth) at diligence scale. Falsified
by any sampled challenge that misses a dependent conclusion or flags a
conclusion that ground truth clears. H3: a durable transaction lifecycle with
receipt reconciliation eliminates duplicate external actions under timeout and
crash faults against cooperating systems. Falsified by any duplicate in the
WORLD arm of the transaction experiment at the benchmark fault rates.

**Experimental design:** section 12. **Ablation plan:** packet without
transactions vs with; packet without confidence/status metadata vs with;
invariants on vs off (does judged writing change what successors recover);
summary written by a strong model vs by a fixed template. **Existing
benchmarks:** none found in this session that measure cross-model work-state
continuity with preregistered elements and blinded grading; the benchmark
program in section 12 is the proposal to build one. That absence is stated as
an absence, not as a novelty claim: the literature search for this report was
bounded to the sources above, and a wider search is open work.

## 5. Track 3: Causal provenance

**Question:** how should a claim, its evidence, and everything downstream be
represented so that a contradiction propagates exactly?

**Graph schema (as built, Prompt 9 Priorities 1 and 2).** Nodes: Source
(content hash, attribution), Claim (confidence, verification status that
records integrity checks only, never factual truth), Artifact (content hash),
VerificationResult, Evidence (stance: supports, contradicts, or neutral, and a
link to a typed Source), Decision (evidence links and claim links),
Assumption, Task (may serve claim ids). Edges: evidence bears on claims;
claims support or are contradicted by evidence; decisions cite evidence and
claims; tasks serve claims and decisions; supersession links connect old and
new decisions. One stance per evidence item is a recorded limitation.
Verification records are not an automatic check engine; challenge flagging is
structural only. See `docs/EVIDENCE_MODEL.md`.

**Dependency model and invalidation algorithm.** `src/world/impact.py`
builds a deterministic dependency graph and computes transitive blast radius:
evidence to claims to decisions, assumptions, and tasks. `challenge_evidence`
preserves the original item byte for byte, appends the contradicting item,
flags affected claims contested or disputed, and returns the impact report.
Provenance support status learns `evidence_challenged`, so no challenged
conclusion stays silently verified. Measured: exact propagation in 100 of 100
seeded challenges; impact queries near-linear to 10,000 entities.

**Complexity analysis.** Graph build is linear in entities plus edges at the
measured sizes (17.5 ms at 10,000 entities). Impact query cost is proportional
to the reached set plus a section rescan. Challenge cost is the outlier:
whole-state deep copy plus whole-graph revalidation on every call, 146.8 ms at
10,000 entities, about 29x the impact query. The named fix is incremental
validation (validate only the affected subgraph), not a hidden one. Memory is
about 0.5 KB per entity for state plus graph construction. Unmeasured:
hub-heavy graphs (one source cited by hundreds of claims) and supersession
chains, which the synthetic generator does not produce.

**Correctness tests.** The evidence experiment verifies against generator
ground truth with an independent breadth-first closure; the unit suite pins
challenge preservation, flagging, and report equality. What the tests do not
cover: semantic disagreement between the documented graph semantics and a
future reader's expectation, and any claim about real documents (the
experiment is synthetic only).

**Deliverables for this track:** the schema above (built), the dependency
model and invalidation algorithm (built and measured), the complexity analysis
above, and the correctness tests (built). Remaining: incremental validation,
hub-heavy scaling measurement, evidence freshness metadata (Direction D4),
and a PROV export.

## 6. Track 4: Quantitative reliability

**Question:** how does agent work degrade as workflows get more complex, and
does WORLD change the failure curve?

**Metrics (defined in the adopted sprint doc, applied here).**

- **Verified Continuity Rate (VCR):** required state elements correctly
  preserved over total required. Guard against gaming by preserving
  irrelevant information: elements are preregistered per scenario and scored
  by an independent evaluator against generator-recorded ground truth; bundle
  size is reported alongside VCR so a bigger bundle does not win for free.
- **Risk-weighted loss:** L = a*L_decision + b*L_evidence + c*L_constraint +
  d*L_action + e*L_staleness; reliability R = 1 - L/L_max. Weights are a
  policy choice and must be published with any reported R; this report does
  not fix them, because no measured basis for the weights exists yet.
- **Decision fidelity, evidence coverage, constraint preservation, state
  divergence, recovery cost, duplicate action rate, verified completion rate:**
  all defined per scenario in the benchmark design (section 12).

**Measured reliability numbers (this sprint, simulated/scripted only):**
transaction recovery 1.0 vs naive 0.2882; duplicate rate 0.0 vs 0.4964;
evidence propagation exact at 5 scales; packet VCR 1.0 vs summary 0.4722 and
journal 0.6667. **What is not measured:** the failure curve itself. The core
experiment the sprint doc names, at what workflow complexity ordinary agent
memory becomes unreliable and whether WORLD changes that curve, has not been
run: all three experiments use fixed scenario shapes with variation in slot
values, not in workflow complexity. The benchmark design in section 12 is the
proposal to run it.

**Fault injection at scale (done and to do).** Done: crashes, timeouts,
concurrency, duplicates, stale evidence (superseded decisions, invalidated
assumptions, challenged claims), model change simulated by scripted reader
variation (not a real model change). Not done: context truncation, partial
database failures, malicious inputs beyond the Prompt 8 abuse surface, and any
real-model fault. The transaction experiment's fault stream (timeout after
effect 0.30, crash after effect 0.20, plus the remaining seeded faults) is the
reproducible fault model to extend.

**Metrics that cannot be gamed (design constraints for section 12):**
preregistered required elements; independent evaluator with no shared code
with the readers; ground truth recorded by the generator, not by the system
under test; duplicate and stale rates measured from the external double's
effect log, not from self-report; bundle size and token cost reported with
every VCR; confidence intervals and effect sizes, not point estimates; failure
cases published alongside successes.

## 7. Track 5: Big tech infrastructure strategy

**Question:** what is the smallest indispensable component, and what makes
WORLD unremovable rather than another memory tool?

**Missing primitives (from the wedge outward).** Agent work today has no
standard record for: an external action that was attempted but whose outcome
is unknown; a decision whose evidence was later contradicted; a handoff that
a different model can verify rather than trust. Frameworks persist execution
state (LangGraph checkpointers, Temporal workflows); memory layers persist
recallable facts (Mem0, Letta); neither persists the work record with
judgment, provenance, and verification in one object. That is the gap WORLD
occupies. It is a gap in the record, not a gap in any single competitor's
feature list, and it is stated that way deliberately: no competitor limitation
is claimed beyond what section 8 documents.

**Build vs delegate.** Delegate: execution scheduling, retries, timers, and
exactly-once activity execution (Temporal, LangGraph); fact extraction and
retrieval (Mem0, Letta); model hosting; storage engines beyond SQLite at this
scale. Build: the work-state ontology and its validation; the transaction
lifecycle record and reconciliation procedure; the evidence graph and
invalidation propagation; the continuation packet and its independent
verification; the benchmark that measures all of it. The strategy amendment
already adopted this split ("integrate, do not compete"): adapters for
LangGraph, Letta, and other widely used systems so WORLD sits alongside them
as the verification layer, queued after the Prompt 9 benchmark and before the
Prompt 11 dossier.

**API shape (smallest indispensable component).** A world is a named,
hash-chained, judged document; a transaction is a durable lifecycle record
with an idempotency key and a receipt; a packet is a version-pinned,
self-describing handoff bundle; verification is a third-party-checkable
function over the log. Everything else (server, CLI, SDK, adapters) is a
shell over those four objects. If only one component survives, it is the
judged, hash-chained log with the transaction lifecycle, because that is the
object no memory layer or orchestrator currently produces.

**What makes WORLD unremovable (compounding advantages, stated as
hypotheses to test, not as facts):** every handoff through WORLD adds to the
same auditable record, so the record gets more valuable the longer a project
runs; the benchmark program, if it becomes the reference measurement for
continuity, makes WORLD the thing other systems are measured against; the
wedge (financial research and diligence) is a domain where an audit trail is
itself the deliverable, so the record is not overhead. Each of these is a
claim about the future, not a measured result, and each has a falsifier in
section 11.

**Wedge market (unchanged from the strategy amendment):** financial research
and investment diligence first (matches Rosario's Willett, DCA, and Ardinall
work). Later candidates: legal research, healthcare administration,
cybersecurity incident response, compliance and audit, software incident
management. No customer evidence exists for any wedge beyond Rosario's own
workflows; no customer feedback is claimed.

## 8. Competitor capability comparison

**Method.** Each row states what the maker documents, checked 2026-12-08
(sources named per row), and what WORLD measured about itself. "Not documented"
means this session did not find it in the checked sources, not that it does
not exist. Nothing in this table is a claim about a competitor's roadmap,
pricing, or enterprise tier except where the checked source states it.

| Capability | Mem0 | Letta | LangGraph | Temporal | WORLD (measured) |
|---|---|---|---|---|---|
| Recall facts across sessions | Yes: LLM-extracted facts, hybrid retrieval, scoped by user/agent/run (public docs, checked 2026-12-08) | Yes: core memory blocks plus archival vector memory and recall history (public docs, checked 2026-12-08) | Partial: store for cross-thread facts; checkpointer for thread state (LangChain docs, checked 2026-12-08) | No: execution state, not memory | No retrieval layer; not a memory product |
| Typed work ontology (decisions, assumptions, supersession, constraints, open questions) | Not documented | Not documented | Not documented | Not documented | Yes, with validation and verdict history (built, 912 tests) |
| Write-time judgment (invariants, rejections preserved) | Not documented | Not documented | Not documented (human-in-the-loop interrupts are a pause, not a judgment) | Not documented | Yes: invariants, REJECTED verdicts logged (built) |
| Hash-chained verifiable history | Not documented | Not documented | Not documented | Event history is durable and replayable; not a hash chain WORLD can verify independently | Yes: verify(), verify_report(), Merkle proofs, independent C# verifier (built) |
| Transaction lifecycle with idempotency and receipts | Not documented | Not documented | Task results checkpointed; no external-action lifecycle | Activities at-least-once; idempotency keys enforced by the external service; observed-once completion (docs, checked 2026-12-08) | Yes, smallest form: 0 duplicates over 10,000 seeded scenarios vs a cooperating double (measured, simulated) |
| Evidence graph with invalidation propagation | Not documented (graph memory is a Platform feature in v3) | Not documented | Not documented | Not documented | Yes: exact propagation in 100/100 seeded challenges (measured, synthetic) |
| Cross-model handoff bundle | Not documented | Portable agent files (.af) move an agent between hosts (public docs, checked 2026-12-08) | Thread state is portable within LangGraph | Workflow state is portable within Temporal | Yes: version-pinned packet, VCR 1.0 scripted (measured) |
| Independent verification by a third party | Not documented | Not documented | Not documented | Not documented | Yes: verify_report, C# verifier, packet scoring by an independent evaluator (built) |

**Also considered, not tabulated in detail:** Zep (temporal knowledge graph
memory), Cognee (knowledge graphs from documents), Supermemory, RAG/vector
memory, Git, relational databases with audit logs, MCP. The repo's own
`research/comparisons.md` covers those in the same discipline (what each
solves, what it does not, what WORLD would have to add), and this report does
not repeat it. Their specifics were not re-checked this session and are not
re-asserted here.

**Honest summary (unchanged from the repo's own comparison):** WORLD's
defensible territory is narrow: a canonical, model-agnostic ontology for work
state plus a handoff protocol, likely exposed over MCP-shaped interfaces,
persisted with event-sourced mechanics. Everything else is borrowed or out of
scope. If a live-model benchmark shows a strong-model summary matching
structured state on retention, even that territory is in question; the kill
criteria in `docs/experiment-handoff.md` still apply.

## 9. Five unexplored opportunities (ranked)

Ranked by the six required criteria: technical differentiation, customer pain,
research novelty, feasibility, defensibility, time to first demonstration.
Rank 1 is the recommendation. Each opportunity names its falsifier.

**O1. Transaction lifecycle hardening: receipt store, reconciliation, sagas
(rank 1).** Finish Bet 1: a durable receipt store with a retention policy, a
reconciliation procedure a second agent runs after a crash (inspect, resume,
reconcile, or escalate), and a saga design for multi-step actions with partial
effects. Differentiation: high (no memory layer or orchestrator ships the
lifecycle record as part of the work state). Pain: high (every agent that
touches money, bookings, or external systems hits the timeout-after-effect
problem; the naive baseline duplicates half the faulted actions). Novelty:
low (durable execution is established practice; the combination with the work
record is the claim, not the mechanism). Feasibility: high (one module over
the existing ledger and idempotency table; the experiment already measures
it). Defensibility: medium (the record format and benchmark are the moat, not
the code). Time to first demonstration: days (the experiment is the demo;
harden it into the shipped module). Falsifier: a duplicate in the WORLD arm
under the benchmark fault rates, or a real external system that cannot honor
idempotency keys in the wedge domain.

**O2. Evidence freshness and revalidation (Direction D4, rank 2).**
Observation time, publication time, last verification, expiration and review
policy, source version, revocation status, dependencies, and revalidation
triggers on every evidence item, with stale-evidence flagging. Differentiation:
medium (PROV has the vocabulary; no agent memory product ships freshness as
a first-class state). Pain: high in the wedge (diligence conclusions rot when
a filing is superseded or a source is retracted, and nothing flags it today).
Novelty: low to medium. Feasibility: high (additive fields on Evidence plus a
revalidation pass over the graph). Defensibility: low to medium. Time to first
demonstration: days to a week. Falsifier: wedge users do not act on stale
flags, or freshness metadata adds noise without changing any decision.

**O3. Signed events and per-actor authentication (Priority 3, rank 3).**
End-to-end signed events, authenticated actors, externally anchored
checkpoints, and rollback detection. Differentiation: high (the trust layer
claim depends on it: an unsigned log with self-asserted actors is a record,
not an accountable one). Pain: medium (matters when more than one human or
agent writes the same world; single-author use does not feel it). Novelty:
low. Feasibility: medium (tip signing exists; per-event signing and key
management are new; the RBAC design is Rosario's decision, ADR 0006).
Defensibility: high (authenticated history is hard to retrofit onto a memory
product). Time to first demonstration: one to two weeks after the RBAC
decision. Falsifier: Rosario declines the RBAC design, or signed events cost
more latency than the wedge tolerates. Gated: do not build before her review.

**O4. Framework adapters: LangGraph and Letta (rank 4).** WORLD as the
verification layer alongside widely used systems: a LangGraph checkpointer
that writes WORLD versions, a Letta adapter that records memory-block edits
as judged WORLD writes, and a packet export any framework can consume.
Differentiation: medium (the adapter is the distribution, not the invention).
Pain: medium (teams already on LangGraph or Letta cannot adopt WORLD without
rewriting their stack). Novelty: low. Feasibility: medium (adapter surface is
small; each framework's storage semantics must be respected, not fought).
Defensibility: medium (adapters make WORLD unremovable inside an existing
stack). Time to first demonstration: one to two weeks per adapter. Falsifier:
the adapter changes nothing measurable in the benchmark (VCR, duplicate rate)
for users of that framework, or the framework's own checkpointing already
answers the wedge's audit need.

**O5. Drift detection and reconciliation reports (Direction D3, rank 5).**
Formal state S_t = (goals, evidence, constraints, decisions); drift types
(goal, evidence, decision, constraint, dependency); an independent state
verifier that produces a reconciliation report; deterministic checks first,
statistical checks only where necessary. Differentiation: high (this is
Rosario's handoff-drift research thread, formalized; no checked competitor
ships a drift report). Pain: medium (drift matters most on long, multi-agent
projects; short tasks do not feel it). Novelty: medium (the drift taxonomy and
the deterministic-first verifier are the claim). Feasibility: low to medium
(the verifier needs the benchmark dataset first; statistical drift detection
is genuinely hard). Defensibility: high (a reference drift benchmark is a
research asset). Time to first demonstration: weeks (needs the benchmark
program in section 12 first). Falsifier: drift types do not separate in
practice, or the verifier's reports do not change what a successor agent does.

**Not ranked (deliberately excluded):** a retrieval layer with embeddings
(WORLD answers a different question; delegate to Mem0 or Letta); a model
hosting or orchestration runtime (delegate to Temporal or LangGraph); a
managed cloud service (out of scope at $0 budget and unrequested).

## 10. Three architecture directions

**Direction A: Transactional execution layer first (recommended).** Build O1,
then O2 alongside it (freshness rides the same graph), then O3 after the RBAC
decision, then O4. WORLD becomes the record of what agents did, with the
evidence graph as the record of why. The wedge (diligence) gets the two things
it pays for: no duplicated external actions and no silently rotten
conclusions. Cost: one module hardened, one graph pass, one auth decision.
Risk: the wedge may not have enough external actions to feel the transaction
value; the falsifier in O1 covers it.

**Direction B: Evidence graph as the product core.** Build O2 first, then O5
(drift), then O1. WORLD becomes the system that knows when its own conclusions
are stale, with transactions as a supporting record. Cost: the freshness and
drift work is genuinely new (statistical drift detection, revalidation
triggers), and it needs the benchmark dataset before it can be measured.
Risk: drift detection is the hardest item on the list and the easiest to
overclaim; the report would be built on unmeasured ground.

**Direction C: Continuity protocol as infrastructure.** Build O4 first (adapters
and packet standard), then O3 (signed events so the packet is trustworthy
across hosts), then O1. WORLD becomes the interchange format for agent work
state, distributed through other people's runtimes. Cost: adapter maintenance
across frameworks that move fast, and the packet standard needs the benchmark
to prove its worth before anyone adopts it. Risk: building distribution before
the differentiated core is measured is the classic way to ship a standard
nobody uses.

**Comparison.** A is the only direction whose first step is already measured
(the transaction experiment) and whose falsifier can be tested in days. B
leads with the hardest research. C leads with distribution of an unproven
core. The report recommends A.

## 11. Formal hypotheses

- **H1 (continuity):** a typed continuation packet preserves strictly more
  required work-state elements across a model change than a lossy summary or
  prose journal of the same facts, measured by VCR over preregistered
  elements. Falsified if, on the section 12 benchmark with live-model
  readers, the packet does not beat both baselines on VCR with a confidence
  interval excluding zero.
- **H2 (invalidation):** invalidation propagation over the evidence graph
  identifies every dependent conclusion needing revision (exact match to
  ground truth) at diligence scale. Falsified by any sampled challenge that
  misses a dependent conclusion or flags one ground truth clears. (Holds so
  far on synthetic graphs; untested on hub-heavy or real-document graphs.)
- **H3 (transactions):** a durable transaction lifecycle with receipt
  reconciliation eliminates duplicate external actions under timeout and
  crash faults against cooperating systems. Falsified by any duplicate in the
  WORLD arm at the benchmark fault rates. (Holds so far in simulation;
  untested against real APIs.)
- **H4 (judged writing):** requiring agents to write state in the schema and
  be judged by invariants changes what they record, for the better, measured
  by fewer unsupported conclusions in successor reconstructions. Falsified if
  the invariants-on arm does not beat the invariants-off arm on unsupported
  conclusions. (Untested; needs the benchmark.)
- **H5 (drift):** goal, evidence, decision, constraint, and dependency drift
  are separable types with distinct signatures a deterministic verifier can
  detect. Falsified if the drift types do not separate in the benchmark
  scenarios. (Untested; needs the benchmark dataset.)

## 12. Benchmark design (HandoffBench, RecoveryBench, EvidenceBench, DriftBench)

**Purpose.** Measure cross-model work-state continuity with preregistered
elements, blinded grading, and published failures, so that WORLD, summaries,
journals, and competitor arms are compared on the same tasks. This absorbs and
extends Prompt 9 Priority 7.

**Families.**

- **HandoffBench:** Agent A works a multi-step task, an adversarial
  transition terminates it (model change, changed facts, invalidated source,
  timed-out action, conflicting update), Agent B continues from available
  state only. Scored against ground truth including provenance, unsupported
  conclusions, duplicates, recovery time and cost.
- **RecoveryBench:** crash and timeout faults during external actions;
  duplicate action rate, recovery correctness, recovery time, reconciliation
  cost. Extends the transaction experiment with real-model readers and more
  fault types (partial database failure, receipt loss, non-cooperating system
  as a labeled arm).
- **EvidenceBench:** contradictory evidence introduced mid-task; exactness of
  the dependent set, stale conclusions left asserted, challenge cost and
  memory at increasing graph sizes, hub-heavy graphs and supersession chains
  (the unmeasured shapes from Assignment 3).
- **DriftBench:** scenarios that inject one drift type at a time (goal,
  evidence, decision, constraint, dependency) and measure whether the
  successor detects it, and whether a verifier report changes what the
  successor does.

**Arms (Prompt 9 A/B/C/D plus competitor arms where feasible):** conversation
history, lossy summary, prose journal, WORLD packet (with and without the
transaction section as an ablation), and Mem0, Letta, and LangGraph arms where
their documented capabilities allow a fair configuration. Competitor arms need
their own setup work and must be honestly labeled; arms needing API keys stay
gated on credentials and are never claimed from substitutes. Scripted or local
arms are labeled scripted or local.

**Task generation and scoring.** Controlled randomized task generation; 30 to
50 multi-stage tasks (Prompt 9 Priority 7) across at least the three families
already used (research diligence, finance memo, software task) plus one
operations family; multiple seeds and model configs; preregistered required
elements per scenario; an independent evaluator with no shared code with the
readers; ground truth recorded by the generator; blinded evaluation where the
grader does not know which arm produced the reconstruction; confidence
intervals and effect sizes, not point estimates; published failure cases;
independent reproducibility (seed, protocol, and raw results on disk).

**Metrics.** VCR (primary), duplicate action rate, stale-claim rate,
unsupported-conclusion rate, recovery time and cost, bundle size and token
cost, constraint preservation, state divergence. Risk-weighted loss L and
reliability R as defined in section 6, with weights published alongside any
reported R.

**The core experiment.** At what workflow complexity does ordinary agent
memory become unreliable, and does WORLD change the failure curve? Run the
same task families at increasing complexity (more decisions, more evidence,
more supersessions, more concurrent actions) and plot VCR and duplicate rate
per arm against complexity. That curve is the benchmark's headline result, and
it has not been measured yet.

**What is not built yet.** The 30 to 50 task dataset, the live-model readers,
the competitor arms, the drift scenarios, and the curve. The three sprint
experiments are the pilot: their harnesses, protocols, and scorers are the
seed the benchmark grows from.

## 13. Security and failure-mode analysis

**What is built (Prompt 8, tested):** HTTP abuse surface (1 MiB body cap,
deep-nesting clean 400s, negative-limit rejection, per-IP read and write rate
limits, denial logging); CLI input caps and clean errors; null checkpoint and
resume names rejected; the five agent attacks have verdicts (cross-project
read impossible, actor forgery recorded as claimed when no server actor is
configured, update cannot delete or overwrite evidence, no delete route,
locked-field change by another actor rejected over HTTP); dependency audit in
CI (pip-audit, clean 2026-12-01); bandit security scan in CI (0 medium, 0
high at the Assignment 5 landing, one reviewed false positive).

**Open security items (Rosario's decisions, not implemented):** per-actor
RBAC (ADR 0006); requiring auth on read routes; whole-world deletion
semantics. Server auth is a single shared key; `actor` is self-asserted.
Whole-world deletion is unimplemented by design pending her decision.

**Failure modes (measured or named, with status).**

- Timeout after effect / crash after effect: measured, WORLD arm 0 duplicates
  over 10,000 seeded scenarios (simulated, cooperating double).
- Non-cooperating external system (ignores idempotency keys, no receipts):
  unmeasured and unhandled by design; the guarantee explicitly does not cover
  it. This is the most important boundary in the report.
- Duplicate start / concurrent executors: measured, 200 scenarios, 0
  duplicates, exactly one winner per scenario.
- Receipt loss: the reconciliation procedure does not exist yet (O1); a lost
  receipt today leaves the transaction in an unknown state with no escalation
  rule.
- Stale evidence / contradicted claim: measured, exact propagation, no
  conclusion left silently asserted (synthetic graphs).
- Evidence freshness rot: unbuilt (O2); nothing flags a superseded filing or
  a retracted source today.
- Hash chain vs truth: the chain verifies integrity, never factual truth.
  A valid hash on a false claim is still a false claim. This is a standing
  non-negotiable, not a bug.
- Snapshot-per-version storage growth: measured (quadratic; 1,000-scenario
  probe filled 512 MB /tmp). Bounds how much history one world should carry;
  compaction or delta storage is future work.
- Challenge cost: measured (146.8 ms at 10,000 entities). Incremental
  validation is the named fix.
- Packet payload sensitivity: the packet carries transaction payloads
  verbatim; a deployment that redacts state must redact payloads too.
- CI red since 2026-12-03: one test job fails per run, version rotating,
  failing test unconfirmed; narrowed to outside the property and adversarial
  subsets. The named jobs bound the search; the failure is not in the shipped
  code paths those jobs cover.
- Pages deploy failure: separate workflow, fails at `actions/configure-pages`
  on every tip; cause on file is Pages not enabled in repo settings.

**Threat model (stated, not assumed):** WORLD assumes the writer may be
faulty or forgetful, not malicious. A malicious writer with write access can
append false claims that verify cleanly, because the chain checks integrity,
not truth. Per-actor auth (O3) narrows who can write; it does not make written
claims true. Any deployment that needs truth verification needs an independent
verification step (VerificationResult is the schema for it; the check engine
does not exist yet).

## 14. Complexity and dependencies

**Direction A (recommended) cost.** O1: one hardened module (receipt store,
reconciliation procedure, saga design) over the existing ledger; the main cost
is policy (retention, escalation rules), not code. O2: additive fields plus a
revalidation pass; the main cost is defining the freshness policy per source
type. O3: per-event signing and key management, gated on the RBAC decision;
the main cost is the decision itself. O4: one adapter per framework; the main
cost is tracking framework changes. Total: weeks, not months, at the current
session pace, with no new storage engine, no paid service, and no new runtime
dependency (the kernel stays stdlib-only).

**Dependencies.** O1 needs nothing external. O2 needs a freshness policy per
source type (Rosario or the wedge domain decides). O3 needs Rosario's RBAC
decision (ADR 0006). O4 needs the frameworks' documented APIs (LangGraph
checkpointer interface, Letta server API) and a decision about which framework
first. O5 and the benchmark need the 30 to 50 task dataset and live-model
readers, which need either Ollama models pulled (registry unreachable from
this VM; retry or fetch blobs another way) or API credentials (none exist).
The benchmark is the long pole: it gates H1, H4, and H5.

**What does not change.** No rewrite of the kernel, no new storage engine, no
breaking interface change without a documented migration, no paid dependency.
The legacy stack decision (L-1/L-2/L-3) stays open and does not block any of
the five opportunities.

## 15. Recommended strategic direction

**Build Bet 1 first (Direction A).** Harden the transaction lifecycle into
the shipped module: receipt store with a retention policy, reconciliation
procedure with escalation rules, and a saga design for multi-step actions.
Fix the two measured findings alongside it: snapshot-per-version storage
growth (compaction or delta storage design, at least a documented bound and a
guard) and the challenge-evidence cost (incremental validation). Then build
evidence freshness (O2), because it rides the same graph and the wedge feels
it daily. Then framework adapters (O4), because distribution follows a
measured core. Then signed events and per-actor auth (O3) once Rosario decides
the RBAC gate; it is strategically central but must not be built before she
decides it.

**After this report, the build order is re-decided from its recommendations.**
Concretely, the next sessions should: (1) close Issue #38 with this report
and Rosario's review; (2) open the O1 implementation issue (receipt store,
reconciliation, sagas) and work it issue-first per the mandate; (3) run the
benchmark dataset design (30 to 50 tasks) as the parallel track, since it gates
H1, H4, and H5; (4) retry the Ollama model pull or fetch model blobs another
way, so the live-model reader step unblocks; (5) keep naming the CI test
failure with each push, using the named jobs to bound the search.

**What Rosario is being asked to decide.** The report itself (approve, amend,
or redirect); the RBAC design (ADR 0006) when O3 comes up; the freshness
policy per source type when O2 comes up; which framework gets the first adapter
when O4 comes up. Nothing in this report is built before she reviews it.

## 16. What this report does not claim

- No live-model result. Every continuity number is scripted; every transaction
  number is simulated. The Ollama investigation is recorded, not overcome.
- No competitor limitation beyond the checked sources in section 8. Zep,
  Cognee, Supermemory, and the enterprise tiers of the tabulated systems were
  not re-checked this session and are not characterized here.
- No novelty claim. Durable execution, idempotency, event sourcing,
  provenance graphs, and agent memory hierarchies are established practice
  with the citations in section 4. WORLD's claim is the combination (a
  canonical, verifiable work record with transactions, evidence, and handoff
  in one object) and its measured behavior, not any single mechanism.
- No customer evidence. The wedge is Rosario's own workflows; no design
  partner has been contacted (per-contact approval still required).
- No benchmark yet. The failure curve (section 6) and the benchmark program
  (section 12) are designs, not results.
- No fabricated metrics. Every number traces to an artifact listed in the
  appendix; illustrative numbers from the source strategy memo were never
  treated as results.

## Appendix: traceability

| Claim in this report | Source artifact |
|---|---|
| Suite 912 passed, 2 warnings | Baseline run 2026-12-08, this session, 83.84 s |
| Transaction results (0 vs 4,964 duplicates; recovery 1.0 vs 0.2882; 11.64 vs 0.21 ms) | `experiments/sprint-txn/RESULTS.md`, raw `results/run-2026-12-06.json`, protocol `PROTOCOL.md` |
| Evidence results (100/100 exact; 146.8 ms challenge at 10,000 entities) | `experiments/sprint-evidence/RESULTS.md`, raw `results/run-2026-12-06.json` |
| Cross-model results (packet VCR 1.0 Phase B; summary 0.4722; journal 0.6667) | `experiments/sprint-crossmodel/RESULTS.md`, raw phase A/B JSON |
| Ollama 0.40.21 serving, no model pulled | `experiments/sprint-crossmodel/RESULTS.md`, Ollama investigation section |
| Audit refresh, architecture, gaps | `docs/AUDIT_REFRESH_2026-12-06.md` |
| Prompt 9 Priorities 1 and 2 | `docs/EVIDENCE_MODEL.md`, `src/world/handoff.py`, `src/world/impact.py` |
| CI: lint green, test job rotating failure unconfirmed, named jobs green | PROMPT_SEQUENCE_LOG.md Day 26 13:00 entry; CI run 47687978117 on remote tip 9897660 |
| Mem0 capabilities (ADD-only v3, hybrid retrieval, graph as Platform feature) | Public docs and secondary summaries checked 2026-12-08 (see section 8 method note) |
| Letta capabilities (memory blocks, archival memory, server owns state) | Public docs checked 2026-12-08 |
| LangGraph checkpointers (super-step snapshots, thread_id, time travel) | LangChain docs, functional API and persistence pages, checked 2026-12-08 |
| Temporal exactly-once semantics | Temporal docs (activity definition) and temporal.io blog, checked 2026-12-08 |
| W3C PROV model | W3C PROV-DM / PROV-O, checked 2026-12-08 |
| MemGPT, Generative Agents | `research/RELATED_WORK.md` (Packer et al. 2023; Park et al. 2023) |
| Competitor comparison discipline | `research/comparisons.md` |
| Positioning, three bets, five tracks | `STRATEGIC_RESEARCH_SPRINT_2026-12-05.md`, `STRATEGY_AMENDMENT_2026-12-05.md` |

**Method note on competitor sources.** Competitor rows in section 8 rest on
the makers' public documentation as returned by search and read on
2026-12-08, plus the repo's own `research/comparisons.md` and
`research/RELATED_WORK.md`. Where a capability is marked "not documented", the
session did not find it in the checked sources; that is a statement about the
search, not about the product. Before this report is published externally, the
Mem0, Letta, and LangGraph rows should be re-verified against the makers'
current docs, and the Zep, Cognee, and Supermemory rows should be checked
rather than carried from the repo's earlier survey.
