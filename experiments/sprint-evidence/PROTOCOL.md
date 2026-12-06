# Evidence Experiment Protocol (Zero-Budget Sprint, Assignment 3)

Preregistered before the run, 2026-12-06. Builds on the Prompt 9
Priority 1 and 2 machinery landed the same night
(`world.handoff` Claim and Source entities, `world.impact`
dependency_graph, impact_of_evidence, impact_of_claim,
challenge_evidence).

## Question

When evidence is challenged, does WORLD identify exactly the claims,
decisions, and tasks that depend on it, and what do the dependency
graph and the invalidation cost as graphs grow?

## Method

Synthetic layered graphs, generated from recorded seeds: evidence
items at the base; each claim cites 1 to 3 evidence items; each
decision cites 1 to 2 claims and sometimes an evidence item directly;
each task serves a decision or a claim, and some tasks depend on an
earlier task. Sizes (evidence count): 100, 500, 1000, 2500, 5000.

Ground truth is computed by the generator itself: it records every
edge it creates and computes the transitive dependents of a challenged
evidence item with its own breadth-first walk over those recorded
edges. The ground truth never calls WORLD's graph code, so a bug in
`dependency_graph` cannot ratify itself.

At each size, 20 evidence items are sampled (seeded) and challenged:

- **Correctness:** the id set returned by `impact_of_evidence` (claims,
  decisions, assumptions, tasks) must equal the ground-truth closure
  exactly. Any mismatch is reported with the differing ids.
- **Challenge behavior:** after `challenge_evidence`, every affected
  live claim must be flagged contested with verification disputed,
  the original evidence item must be present unchanged, and the
  returned impact report must equal the ground-truth closure.
- **Runtime:** mean wall time for `dependency_graph`,
  `impact_of_evidence`, and `challenge_evidence`.
- **Memory:** peak traced allocation (tracemalloc) while building the
  state and its dependency graph.

## Predictions

- Exact set equality at every size. A single mismatch falsifies the
  propagation implementation and will be reported as a failure, not
  rounded away.
- Runtime growth is expected to be superlinear in the worst case
  because `impact_of_evidence` rescans the state sections per call;
  the measured curve, whatever it is, is the result.
