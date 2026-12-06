# Evidence Experiment Results (Zero-Budget Sprint, Assignment 3)

Run 2026-12-06, on this VM (Python 3.12.3). Protocol: PROTOCOL.md,
preregistered before the run. Raw results:
`results/run-2026-12-06.json`. Synthetic graphs only; no real
documents, claims, or models are involved.

## Measured results

20 seeded evidence challenges per size. Ground truth computed by the
generator's own recorded edges with an independent breadth-first
closure, never by WORLD's graph code.

| Evidence | Entities | Edges | Impact mismatches | Challenge failures | Impact mean | Challenge mean | Graph build | Peak memory |
|---|---|---|---|---|---|---|---|---|
| 100 | 200 | 166 | 0 | 0 | 0.10 ms | 2.6 ms | 0.3 ms | 0.11 MB |
| 500 | 1,000 | 879 | 0 | 0 | 0.41 ms | 12.0 ms | 1.6 ms | 0.49 MB |
| 1,000 | 2,000 | 1,731 | 0 | 0 | 1.01 ms | 27.1 ms | 3.2 ms | 0.96 MB |
| 2,500 | 5,000 | 4,382 | 0 | 0 | 2.46 ms | 65.7 ms | 8.4 ms | 2.54 MB |
| 5,000 | 10,000 | 8,696 | 0 | 0 | 5.14 ms | 146.8 ms | 17.5 ms | 5.08 MB |

## Reading the results

- **Correctness: exact.** At every size, `impact_of_evidence`
  returned precisely the ground-truth dependent set for all 20
  sampled challenges (100 challenges total), and `challenge_evidence`
  preserved the original evidence unchanged, flagged every affected
  live claim contested, and returned an impact report equal to the
  ground truth. No conclusion was left silently asserted in any
  sampled challenge.
- **Impact queries scale linearly** in practice over this range
  (0.10 ms to 5.14 ms for a 50x size increase), because the walk is
  proportional to the reached set plus a section rescan.
- **Challenge is the expensive operation**: 146.8 ms at 10,000
  entities, roughly 29x the impact query at the same size. The cost
  is structural: `challenge_evidence` deep-copies the entire state
  and revalidates the whole graph on every call. At diligence-scale
  states (hundreds of entities) this is single-digit milliseconds;
  at 10,000 entities it is the first measured bottleneck in the
  evidence machinery, and an incremental validation design is the
  named future fix, not a hidden one.
- Memory stays modest: about 0.5 KB of traced peak allocation per
  entity for state plus graph construction.

## Limits

Synthetic graphs are layered and sparse (mean out-degree near 1.7).
Real diligence graphs will have hubs (one source cited by hundreds
of claims) and supersession chains; the generator has neither, so
hub-heavy scaling is unmeasured. Correctness is verified against the
generator's edge semantics, which mirror the documented
`dependency_graph` semantics; a semantic disagreement between the
documentation and a future reader's expectation would not be caught
here.

## Reproduce

```bash
.venv/bin/python experiments/sprint-evidence/run_evidence_experiment.py
```
