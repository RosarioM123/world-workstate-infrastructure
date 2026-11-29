# Prompt 6 research pilot protocol (preregistered 2026-11-29)

Mission Day 18. Phase 4, Prompt 6 of the sequence plan
(`PROMPT_SEQUENCE_2026-11-24.md`): an end-to-end investment
research workflow through the shipped `World` path. This protocol
was written before the demo ran; the measured run is recorded in
`results/run-2026-11-29.json`.

Note on naming: the older `experiments/prompt6/` directory is the
2026-11-05 validation and release-preparation package under a
different prompt numbering, not this prompt. This pilot lives in
`experiments/research-pilot/`.

## Scenario (fictional, all figures illustrative)

Company: Harborline Renewables, Inc. (fictional; no such company
is researched here). Objective: decide whether to initiate
coverage with a buy-equivalent stance. Every figure in the
scenario is illustrative and labeled so in the demo output and
the results file: an illustrative order book of $240mm, 60%
from one customer; an illustrative DCF value of $18 per share
against a $14 price; an illustrative filing. No real company, no
real figure, no real source is used, and nothing in this pilot
is an investment conclusion. What is measured is whether the
workflow mechanics hold: state survival across roles, impact
flagging, and fresh-process resume.

## Roles (scripted, not models)

The three agents are fixed scripts, not language models: the
pilot measures representation and workflow fidelity, not model
skill. A real two-model run is a separate, pending step (the
same gate as Prompt 4).

1. **Collector** (`agent-collector`): starts the project with
   `new_research_project` and saves it (expected seq 1).
2. **Evaluator** (`agent-evaluator`): loads the state, adds
   confirming evidence `ev-confirm`, adds assumption `a-schedule`
   (validated by `ev-confirm`, status `validated`), marks task
   `t-backlog` done, saves (expected seq 2).
3. **Challenger** (`agent-challenger`): loads the state, runs
   `thesis_challenge_report`, finds the thesis unsupported
   (`no_evidence`) and unapproved (`proposed`), and revises it:
   decision `d-thesis-v2` (status `proposed`, supersedes `thesis`,
   evidence `ev-confirm` and `valuation-1`) replaces the thesis;
   the original thesis is marked `superseded`. Saves (expected
   seq 3).
4. **Human approval**: `approve_decision` moves `d-thesis-v2` to
   `accepted`; saved with actor `human-reviewer` (expected
   seq 4). Actor is self-asserted, so this records an approval
   convention, not a verified identity.
5. **New evidence** (`agent-evaluator` again): adds evidence
   `ev-delay` (illustrative filing: the largest customer
   delayed), marks `a-schedule` `invalidated`, adds decision
   `d-delay` (accepted, cites `ev-delay`), adds task `t-remodel`
   (serves `d-delay`) and task `t-redraft` (depends on
   `t-remodel`). Saves (expected seq 5).

## Expected measurements

- `verify()` is True at the end of the run.
- `affected_by_evidence(state, "ev-delay")` returns decisions
  `["d-delay"]`, assumptions `[]`, tasks `["t-remodel",
  "t-redraft"]` (the second task through the dependency link).
- `affected_by_evidence(state, "ev-confirm")` returns decisions
  `["d-thesis-v2"]`, assumptions `["a-schedule"]`, tasks `[]`.
- `thesis_challenge_report` on the final state flags
  `d-thesis-v2` as `weakened_by_invalidated_assumption` (it cites
  `ev-confirm`, which validated `a-schedule`, now invalidated),
  and lists no proposed decisions and no blocked tasks.
- The fresh-process resume (`demo/research_pilot_resume.py`,
  run after the pilot, reading only the world file) reports the
  accepted thesis `d-thesis-v2`, the weakened flag, the
  `ev-delay` impact set, and the next action (the first
  `next_actions` entry, "Price the initiation note against the
  revised thesis", per the packet rule), and `verify()` is True
  there too.
- The final state round-trips through save and load unchanged.

## What this does not show

- No investment conclusion: the company is fictional and the
  figures are illustrative.
- No model behavior: the roles are scripts with fixed content.
- No human-identity verification: the approval actor string is
  self-asserted.
- No valuation correctness: the DCF is a reference to a local
  file that does not exist in the repo; WORLD stores the
  reference, not the artifact.

## Results

`results/run-2026-11-29.json`: seq numbers, the two impact sets,
the challenge report flags, the resume answers, and the
`verify()` results, all read from the world file at runtime.
