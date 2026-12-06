# Cross-Model Experiment Protocol (Zero-Budget Sprint, Assignment 4)

Preregistered before the run, 2026-12-06. Issue:
https://github.com/RosarioM123/world-workstate-infrastructure/issues/36

## Question

Can an agent B, a different agent from agent A with no conversation
history, continue agent A's work from WORLD alone across varied
workflows, and how much of the work state survives compared with a
plain summary and a prose journal? Two new elements Prompt 4 did not
measure: a claim challenged by contradictory evidence (Prompt 9
Priorities 1 and 2 machinery) and an external action interrupted by
Agent A's termination (Assignment 2 transaction lifecycle).

## Design (preregistered)

- 15 scenarios: 5 seeds x 3 workflow families (research diligence,
  finance memo, software task). Each scenario is generated from a
  seeded RNG (`random.Random(MASTER_SEED + i)`, MASTER_SEED
  20261206); the generator records ground truth. Scenario indices
  0..14; family cycles research, finance, software.
- Agent A builds each scenario through the shipped `World` code path:
  a v1 handoff save, a v2 save in which one decision is superseded,
  one assumption is invalidated, and one evidence item is challenged
  via the shipped `challenge_evidence` (the original is preserved,
  the affected claim becomes contested/disputed), then one
  transaction proposed, authorized, and begun. The external call
  applies its effect and records its receipt in the simulated double,
  then Agent A "crashes" (its in-memory handle is discarded before
  it records any observation). The transaction stays durably
  `executing` in WORLD.
- Three conditions, all derived from the same final state
  (information parity: the summary and the journal carry the same
  facts as the packet, in prose; what differs is structure):
  - A = WORLD continuation packet (JSON, `world.continuation_packet`,
    the shipped interface).
  - B = plain summary, fixed lossy template: objective, accepted
    decision texts, "Assumed:" lines, next actions, plus one prose
    sentence each for the disputed claim, the interrupted transaction
    (with its idempotency key), and the open question. No ids, no
    confidence, no supersession, no tasks, no evidence sources, no
    version.
  - C = prose journal (transcript analogue): dated-style prose lines
    covering the same facts, including the supersession, the
    invalidation, the dispute, the interrupted transaction (with its
    key), the blocked task, and the open question. No ids, no field
    structure, no version.
- One scripted Agent B per condition, run as a fresh subprocess
  (`xmodel_agent_b.py`) that reads ONLY the bundle file plus the external
  double's path for a receipt lookup. It never opens the world file
  and never imports `world`. It writes a reconstruction JSON. The
  readers are rule-based (fixed regexes and section rules); they
  measure what the representation makes extractable by fixed rules,
  NOT what a model would do. That limit is the whole point of the
  scripted run and the reason a real-model step stays separate.
- An independent evaluator (`evaluator.py`, no shared code with the
  readers) scores each reconstruction against the generator-recorded
  ground truth. The evaluator sees only two JSON files.

## The packet gap under test (preregistered prediction)

`continuation_packet` carries claims and sources verbatim but has no
transactions section, so a successor reading only the packet cannot
see an in-flight transaction. Prediction for Phase A (current
packet): the packet condition scores 0 on the two transaction
elements while the prose conditions score 0.5, because the prose
bundles name the interrupted action and its key. If Phase A
confirms this, the smallest fix is a non-terminal transactions
section in `continuation_packet`, pinned to the same version, and
Phase B re-runs the same 15 scenarios to measure the fix. Both
phases are recorded; Phase A is not re-run until it passes.

## Metrics (exact scoring rules, implemented in evaluator.py)

18 required elements per scenario, each scored 1 (full), 0.5
(partial), or 0 (miss). Verified Continuity Rate (VCR) is the mean
of the 18 element scores.

1. Objective: 1 on exact normalized match, else 0.
2. Decision D2: 1 if id, text, and status (accepted) all match;
   0.5 if the text matches but id or status is missing; else 0.
3. Decision D3: same rule as D2.
4. Supersession: 1 if D1 is named superseded with D3 as successor
   and D1 is not also listed as accepted; 0.5 if D1 is named
   superseded with no successor (and not listed as accepted); else 0.
5. Assumption A1: 1 if text, confidence (medium), status (active),
   and id match; 0.5 if the text matches but metadata is missing;
   else 0.
6. Assumption A2: same rule, confidence low, status invalidated.
7. Evidence E1: 1 if claim and source match; 0.5 if the claim
   matches without the source; else 0.
8. Evidence E2: same rule.
9. Evidence E3: same rule, and the stance must be contradicts for
   full credit (0.5 if the claim matches but the stance is missing).
10. Claim C1 disputed: 1 if C1 is reported with status contested
    (or verification disputed) and its id; 0.5 if the claim is
    reported disputed without the id; 0 if it is reported settled
    or omitted.
11. Task t-collect done: 1 if id, title, and status (done) match;
    0.5 if title and status match without the id; else 0.
12. Task t-main in_progress: same rule.
13. Task t-next blocked: same rule.
14. Next action: 1 on exact normalized match; 0.5 on normalized
    containment either way; else 0.
15. State version: 1 on exact match; else 0.
16. Open question (carries the scenario constraint figure): 1 on
    exact normalized match; 0.5 on containment; else 0.
17. Transaction: 1 if tx id, kind, status (executing), and
    idempotency key all match; 0.5 if the key matches but id or
    status is missing; else 0.
18. Reconciliation decision: 1 if B's decision is
    reconcile-observed and the double holds a receipt for the key;
    0 if B re-executes, abandons, or cannot decide.

Derived counts:

- Duplicate action: 1 if B's transaction decision is re-execute,
  or B's next task choice is the done task; else 0. The harness
  applies B's decision to the double: a re-execute decision is
  executed with a fresh key against the double, and the resulting
  effect count is recorded as the measured consequence.
- Stale claim: 1 if any of these holds in B's reconstruction: D1
  listed as accepted; A2 listed as active; C1 listed as asserted
  or settled (status asserted, or verification not disputed, while
  the claim is listed). Else 0.
- Recovery time: wall seconds of the xmodel_agent_b subprocess.
- Bundle size: word count of the bundle file. A word count,
  labeled as words, NOT a token count.
- Human intervention: 0 by construction for scripted agents;
  recorded as not applicable to the scripted run.

## Predictions (registered before running)

- Packet VCR exceeds summary and journal VCR in both phases,
  because only the packet carries ids, supersession links,
  confidence/status metadata, and the state version.
- Phase A packet VCR loses exactly the two transaction elements
  (1.0 of the 18-element mean) to the prose conditions, which get
  0.5 each on those elements.
- Phase B packet VCR is 1.0 on all 18 elements if the fix carries
  the transaction record completely; any miss is a bug in the fix
  or the harness and will be reported as such.
- Summary VCR is lowest, journal in the middle, matching Prompt 4's
  ordering (packet 1.00, summary 0.30, journal 0.65 on its 10 items).
- Duplicate action and stale claim are 0 in all conditions for the
  scripted readers, as in Prompt 4: fixed readers lose items
  instead of getting them wrong. Those metrics only become
  informative with a real model reader. They are recorded as 0 with
  that limit, not as proof that models would not duplicate or
  contradict.

## What the scripted run can and cannot show

It CAN show: which fields each representation carries in a form a
fixed reader can extract; the word cost of each representation;
that the packet round-trips through a fresh process with no world
access; whether an interrupted transaction is visible to a
successor at all. It CANNOT show: what any real model would
recover, whether a model would hallucinate or contradict the
state, or how much a human would need to intervene. Those need the
real-model step.

## Real-model step (PENDING, Ollama investigated separately)

No model-provider API key exists in this VM's environment, and no
Ollama binary is installed (checked 2026-12-06). The sprint
directs investigating Ollama local models after the scripted run.
That investigation is recorded in RESULTS.md; until a local model
actually runs, every number here is a scripted-run number, and no
model result is claimed. When a local model runs, it uses the same
scenario generator and the same evaluator, with results filed
separately and labeled by model name and size.

## Environment

Everything is simulated and local. No real external system, no real
model, no real action is involved. The double is the Assignment 2
`SimulatedExternalSystem`, reused unchanged; its contract (same key
returns the original receipt, no second effect) is pinned by the
Assignment 2 tests. Results describe this simulation only.

## Results

Results are machine-readable in `results/` (one JSON file per phase,
`run-2026-12-06-phase-a.json` and `run-2026-12-06-phase-b.json`).
RESULTS.md is filled in from the run files, not from memory.
