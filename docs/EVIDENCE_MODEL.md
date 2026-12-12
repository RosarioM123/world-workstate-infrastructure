# The Evidence Model (Prompt 9, Priorities 1 and 2)

Status: implemented 2026-12-05 (Mission Day 25). Code:
`src/world/handoff.py` (entities), `src/world/impact.py`
(propagation), `src/world/provenance.py` (support queries).
Tests: `tests/test_evidence_model.py`, `tests/test_impact.py`,
`tests/test_evidence_challenge.py`.

## Why

Before Prompt 9, a claim existed only as the free-text `claim`
field inside an evidence item. Nothing could link to a claim,
contest it, revise it, or ask what rests on it; a source was a
free-text string with no integrity check; and contradicting
evidence had no representation, so a challenged conclusion kept
reading as settled. The evidence model makes claims, sources,
artifacts, and verification outcomes first-class, linkable
objects, and makes invalidation propagate deterministically.

## The entities

All four are additive `AgentState` sections. States saved before
they existed load with the sections empty; no stored format that
loaded before fails after (pinned by
`test_old_format_state_without_new_sections_still_loads`).

- **Source** (`reference`, `id`, `title`, `kind`,
  `content_hash`, `retrieved_by`, `retrieved_at`). The reference
  is a citation; WORLD stores the reference, not the content.
  `content_hash` is the SHA-256 of the content as recorded
  (`world.content_hash_for` computes it); a non-empty value must
  be a well-formed lowercase digest. `retrieved_by` and
  `retrieved_at` are attribution.
- **Claim** (`text`, `id`, `status`, `confidence`,
  `verification`, `evidence_ids`, `supersedes`, `asserted_by`,
  `asserted_at`). Status is one of `asserted`, `contested`,
  `superseded`, `retracted`; `supersedes` gives revision history
  under the same rules decisions use (target exists, no cycles,
  a superseded claim has exactly one successor). Confidence uses
  the assumption scale (`low`, `medium`, `high`).
- **Evidence** gained two fields, both defaulted so old items
  keep their meaning: `source_id` (optional link to a Source)
  and `stance`: `supports` (default), `contradicts`, or
  `context`. The stance is how the item bears on the claims that
  cite it.
- **Decision** gained `claim_ids`: the claims the decision rests
  on, beside the `evidence_ids` it already had. A decision's
  support now runs through its claims as well as its direct
  evidence.
- **Artifact** (`location`, `id`, `kind`, `title`,
  `produced_by`, `content_hash`): the Prompt 3 proposal section
  8.2 field set plus a content hash. `produced_by` names a task
  id. WORLD stores the reference, never the bytes.
- **VerificationResult** (`subject_id`, `check`, `outcome`,
  `id`, `subject_kind`, `detail`, `verified_by`,
  `verified_at`): the recorded outcome of one deterministic
  check over one entity. `validate_state` requires the subject
  to resolve in the section `subject_kind` names.

`validate_state` also grew the graph rules for the new sections:
unique ids per section, every link resolves, tasks may now serve
claims as well as decisions and assumptions.

Attribution caveat, unchanged from the rest of WORLD: actor
strings (`asserted_by`, `retrieved_by`, `verified_by`, task
owners) are self-asserted. They record who was named, never a
verified identity. Signed events and authenticated actors are
Prompt 9 Priority 3, a later session.

## Integrity is not truth

Two sentences that govern every field above:

- A `content_hash` match proves the content a reader holds is
  the content that was recorded. It says nothing about whether
  the content is correct.
- A claim's `verification` field (`unverified`, `verified`,
  `disputed`, `refuted`) and a VerificationResult's `passed`
  outcome record the state of deterministic checks over the
  record: hashes match, links resolve, nothing cited is
  contradicted. They never assert the claim is factually true.
  WORLD verifies the integrity of the work record; the truth of
  the work is the agents' and reviewers' problem, and the model
  keeps the two visibly separate so no reader confuses them.

## Invalidation and propagation (Priority 2)

`world.impact.dependency_graph` exposes the dependency structure
the state records. `impact_of_evidence`, `impact_of_claim`, and
`impact_of_source` compute the transitive blast radius in state
order over a section-typed graph, so an evidence item and a claim
sharing an id do not merge into one node: evidence, claims,
decisions (directly, through claims, and through supersession),
assumptions, and tasks (through `serves`, `depends_on`, and
parent links). Freshness triggers are stance-aware (a fresh
contradiction does not refresh stale support) and cover live
claims, decisions citing evidence directly, and assumptions
validated by it. Retracted, superseded, or refuted claims do not
count as decision support, and stored records reject unknown
keys instead of silently dropping links to typos.

`challenge_evidence(state, evidence_id, challenge=...)` records
a contradiction:

1. The original evidence item is preserved byte for byte.
   Challenges never edit or delete what was recorded.
2. The challenge item (stance `contradicts`, its own id) is
   appended with its `challenges` field naming the disputed
   item, and linked into every claim that cited it. The explicit
   target means a decision or assumption citing the challenged
   evidence directly is flagged even when no claim links the
   pair.
3. Each affected live claim is flagged: status `contested`,
   verification `disputed` (a recorded `refuted` is kept).
4. Decisions are not status-changed by the challenge; decision
   status changes are deliberate recorded acts. Instead, every
   support query flags them: `unsupported_conclusions` and
   `thesis_challenge_report` report live decisions resting on
   challenged evidence with kind `evidence_challenged`, and
   `explain_decision` reports the same support status. From the
   moment a challenge is saved, no conclusion in the blast
   radius reads as silently verified.

The continuation packet carries `claims` and `sources` verbatim
(so a successor sees confidence, verification status, stances,
and hashes), renders contested claims and contradicting evidence
visibly, and lists real Artifact entities when a state has them.

## Limitations

- One stance per evidence item. An item that supports one claim
  and contradicts another must be recorded as two items, or with
  stance `context` and the nuance in its text. Per-link stances
  are a possible later refinement, not implemented.
- `verification` and VerificationResult are records, not an
  engine: nothing in this layer runs the checks automatically.
  Callers run deterministic checks (hash recomputation, link
  resolution, support queries) and record outcomes. Automating
  check execution belongs with Priority 3 and 4.
- Challenge flagging is structural: it reads recorded stances
  and links. It does not judge which side of a contradiction is
  right, and a claim with no contradicting item recorded is
  untouched no matter what the outside world knows.
- The Prompt 6 pilot function `research.affected_by_evidence`
  predates claims and cannot see claim-mediated effects; it is
  kept for the pilot's API. `world.impact` is the general
  mechanism.
- Per-entity provenance fields inside entities (proposal
  section 8.5) remain unimplemented by design: provenance is
  derived from the version log (`reconstruct_provenance` now
  covers sources, claims, and artifacts), so the two records
  cannot diverge.
