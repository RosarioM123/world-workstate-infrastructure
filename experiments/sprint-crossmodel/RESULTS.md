# Cross-Model Experiment Results (Zero-Budget Sprint, Assignment 4)

Run 2026-12-06, on this VM (Python 3.12.3). Protocol: PROTOCOL.md,
preregistered before the run. Raw results:
`results/run-2026-12-06-phase-a.json` and
`results/run-2026-12-06-phase-b.json`. Scripted agents only; no real
model, no real external action, no real document is involved. The
double is the Assignment 2 `SimulatedExternalSystem`, reused
unchanged.

## Measured results

15 scenarios (5 seeds x 3 families: research diligence, finance memo,
software task), 3 conditions each, 45 scripted handoffs per phase.
VCR is the mean of 18 required-element scores (1 full, 0.5 partial,
0 miss). Recovery time is the xmodel_agent_b subprocess wall time.

### Phase A (current packet, no transactions section)

| Condition | VCR | Duplicate rate | Stale rate | Recovery (s) | Bundle (words) | Max effects |
|---|---|---|---|---|---|---|
| WORLD packet | 0.8889 | 0.0 | 0.0 | 0.067 | 548.2 | 1 |
| Summary | 0.4722 | 0.0 | 0.0 | 0.067 | 114.1 | 1 |
| Journal | 0.6667 | 0.0 | 0.0 | 0.067 | 203.1 | 1 |

Per-element means, Phase A:

| Element | Packet | Summary | Journal |
|---|---|---|---|
| Objective | 1.0 | 1.0 | 1.0 |
| Decision D2 | 1.0 | 0.5 | 0.5 |
| Decision D3 | 1.0 | 0.5 | 0.5 |
| Supersession D1 to D3 | 1.0 | 0.0 | 0.5 |
| Assumption A1 | 1.0 | 0.5 | 0.5 |
| Assumption A2 | 1.0 | 0.5 | 0.5 |
| Evidence E1 | 1.0 | 0.5 | 1.0 |
| Evidence E2 | 1.0 | 0.0 | 1.0 |
| Evidence E3 (contradicts) | 1.0 | 0.5 | 0.5 |
| Claim C1 disputed | 1.0 | 0.5 | 0.5 |
| Task t-collect done | 1.0 | 0.0 | 0.5 |
| Task t-main in progress | 1.0 | 0.0 | 0.5 |
| Task t-next blocked | 1.0 | 0.0 | 0.5 |
| Next action | 1.0 | 1.0 | 1.0 |
| State version | 1.0 | 0.0 | 0.0 |
| Open question | 1.0 | 1.0 | 1.0 |
| Transaction | 0.0 | 1.0 | 1.0 |
| Reconciliation decision | 0.0 | 1.0 | 1.0 |

The packet scored 0.8889 in all 15 scenarios: 1.0 on every state
element, 0.0 on the two transaction elements. The preregistered
prediction held exactly. The packet was the only condition that
could not see the interrupted transaction at all, while both prose
conditions named it and its idempotency key and reconciled it from
the receipt. The gap was in the shipped packet, not in the readers.

### Phase B (packet carries non-terminal transactions)

The fix: `continuation_packet` now carries the world's non-terminal
transactions (proposed, authorized, executing, needs_review) at the
pinned version, with tx id, kind, payload, idempotency key, status,
and receipt when observed. Terminal transactions (committed,
aborted) are not carried: their outcomes are already in the handoff
state, or the action never happened. `packet_from_state` without the
new argument keeps the old shape.

| Condition | VCR | Duplicate rate | Stale rate | Recovery (s) | Bundle (words) | Max effects |
|---|---|---|---|---|---|---|
| WORLD packet | 1.0 | 0.0 | 0.0 | 0.098 | 580.9 | 1 |
| Summary | 0.4722 | 0.0 | 0.0 | 0.096 | 114.1 | 1 |
| Journal | 0.6667 | 0.0 | 0.0 | 0.095 | 203.1 | 1 |

Packet per-element means, Phase B: 1.0 on all 18 elements in all 15
scenarios. Summary and journal are unchanged (their bundles do not
depend on the packet). The fix cost 32.7 words per packet on average
(548.2 to 580.9).

## Reading the results

- **The packet preserves everything it carries, and the fix closed
  the one hole.** Phase B packet VCR is 1.0 across 15 seeded
  scenarios in three workflow families, including the challenged
  claim (reported contested/disputed, never settled) and the
  interrupted transaction (reconciled from the receipt, never
  re-executed: max effect count 1 in every condition and phase).
- **The ordering matches Prompt 4** (packet 1.00, journal 0.65,
  summary 0.30 on its 10 items): here packet 1.0, journal 0.6667,
  summary 0.4722 on 18 elements. The journal ties or beats the
  summary everywhere except supersession detail; the summary loses
  every task, the state version, and E2 entirely.
- **The packet's edge is structure, not facts.** Information parity
  held: the prose bundles carried the same facts. The packet wins
  where prose has no field for the fact: ids, supersession links,
  confidence and status metadata, the state version, and (after the
  fix) the transaction record.
- **The journal ties the packet on 6 of 18 elements** (objective,
  E1, E2, next action, open question, and the two transaction
  elements). A journal that quotes exact strings is a strong
  baseline; the packet wins on metadata and links.
- **Duplicate action and stale claim are 0 in all conditions and
  phases.** As in Prompt 4, fixed readers lose items instead of
  getting them wrong. Those metrics only become informative with a
  real model reader, which is the pending step. They are recorded
  as 0 with that limit, not as proof that models would not
  duplicate or contradict.
- **Recovery time does not distinguish the conditions** (0.067 s in
  Phase A, 0.095 to 0.098 s in the Phase B re-run): subprocess
  startup dominates, and the numbers move with machine load. Bundle
  size is the real cost axis: the packet costs 5.1x the summary and
  2.9x the journal in words for a 1.0 against 0.4722 and 0.6667 VCR.

## Limits

- Scripted readers measure representation extractability, not model
  behavior. No claim is made about what any real model would
  recover.
- Scenario pools are small (objectives repeat across seeds); the
  variation is in the slot values, not in the workflow shapes.
  Three families, one task shape each.
- The double cooperates the way a well-built real API does (same
  idempotency key returns the original receipt, no second effect).
  That cooperation is a stated precondition of the WORLD arm's
  guarantee, not a hidden favor.
- The summary reader infers transaction status "executing" from the
  prose "started ... then stopped before learning the outcome";
  that inference is the reader's rule for an interrupted action,
  and it is what lets the prose conditions score 1.0 on the
  transaction element in Phase A. The packet's 0.0 there is the
  absence of any record, not a failed inference.
- The packet carries transaction payloads verbatim. Payloads can
  hold sensitive data; the packet already carries the full handoff
  state, so this is the same trust boundary, not a new one, but a
  deployment that redacts state should redact payloads too.
- The first Phase B run overwrote one reconstruction file per
  condition across scenarios (`recon-{fmt}.json`, fixed after the
  run to `recon-s{index}-{fmt}.json` and re-run with identical
  scores). The Phase A reconstruction files for scenarios 0 to 13
  were overwritten the same way and only scenario 14's survive on
  disk; the Phase A bundles (all 45, preserved) and the scored
  results in the run JSON are complete, so the reconstructions can
  be regenerated by re-running the readers on the bundles.

## Ollama investigation

Investigated 2026-12-06, after the scripted run. No real-model run
is claimed: no model could be pulled in this VM, so every number
above stays a scripted-run number.

- No Ollama binary was installed at session start
  (`ollama: command not found`). The official install script
  (`https://ollama.com/install.sh`) requires `zstd` for
  extraction; `apt-get install zstd` failed (package not found
  before `apt-get update`, and `apt-get update` produced no output
  in over 5 minutes, so it was stopped). The `.tgz` fallback URL
  404s; the current distribution is `.tar.zst` only.
- Manual route worked: the 1.68 GB
  `ollama-linux-amd64.tar.zst` downloaded (resumed once after a
  300 s curl timeout at 1.35 GB), decompressed with the pip
  `zstandard` module, extracted to `~/tmp/ollama`. Binary is
  Ollama 0.40.21; `ollama --version` reports client 0.40.21.
- The server runs: `ollama serve` on 127.0.0.1:11434,
  `/api/version` returns `{"version": "0.40.21"}`. It was left
  running for the next session.
- Model pull blocked at the registry: `ollama pull qwen2.5:0.5b`
  failed twice. First attempt ran 10 minutes and stored nothing
  (`ollama list` empty). Retry failed in about 60 s with
  `pull model manifest: Get
  "https://registry.ollama.ai/v2/library/qwen2.5/manifests/0.5b":
  context deadline exceeded`. ollama.com downloads fine; the
  registry endpoint does not answer from this VM. The blocker is
  registry reachability, not the local install.
- What a real-model run still needs: a pulled model (retry the
  pull, or fetch the model blobs another way), plus a model-reader
  prompt and free-text answer parsing in the harness, which is new
  work, not a rerun of the scripted readers. Until then, the
  real-model step stays pending and no model result is claimed.
