# WORLD: Threat Model

## Part A: the `src/world` primitive (current)

This section covers the `World` primitive (`src/world/core.py`): versioned
JSON documents, invariant-judged transitions, hash-chained rows, optimistic
concurrency, checkpoints. Every claim below is pinned by an adversarial
test in `tests/test_redteam.py`: `*_detected` tests prove the guarantee,
`*_undetected_documents_limit` tests prove the limit (each asserts the
attack *succeeds*; if a future change closes one, the test fails and
forces this doc to be updated).

### Attacker model

- **A1: read access to the database file.** Sees everything. There is no
  confidentiality: documents, notes, actors, and rejected attempts are
  cleartext.
- **A2: write access to the database file.** Can run arbitrary SQL,
  bypassing the API entirely. This is the primary adversary below.
- **A3: API-constrained writer.** Can only call the public surface
  (`update`, `resume`, CLI, HTTP). Constrained by invariants and by the
  commit protocol (verified separately in `docs/spec/protocol-verification.md`).
- **A4: host compromise / clock control.** Out of scope for the chain to
  defend: a compromised host owns the process, the file, and the
  verifier. Timestamps come from the host clock and are not trusted time
  (they are, however, covered by the row hash: backdating is *detected*).

### What verify() detects (tested)

`World.verify()` recomputes every hash link over all rows by seq. It
returns False when the attacker:

1. Edits any field of any row in place: state, status, note, actor, or
   timestamp (`test_surgical_*_detected`, `test_timestamp_backdate_detected`).
   Every one of these fields is covered by the row hash.
2. Deletes a middle row (`test_middle_row_deletion_detected`): the next
   row's `prev_hash` no longer matches.
3. Reorders rows (`test_row_reorder_detected`): links no longer line up.

An API-constrained attacker additionally cannot commit an
invariant-violating document: the attempt is appended as REJECTED
evidence and the version does not move
(`test_api_cannot_commit_invariant_violation`). `resume()` of an old
checkpoint appends a new version; it never rewrites the past
(`test_resume_is_append_only`).

### State-integrity guarantees (Prompt 2 adversarial pass, 2026-11-26)

Each guarantee below names its implementation, its test, its failure
behavior, and its limit. Tests live in
`tests/test_world_adversarial.py` unless another file is named.

- **Concurrent duplicates commit exactly once.** Implementation: the
  idempotency dedup check and the append run inside one
  `BEGIN IMMEDIATE` transaction (`World._append_guarded`), so racing
  retries serialize and every submitter after the first gets the
  original seq back. Test:
  `test_concurrent_duplicate_submission_commits_once` (8 threads, one
  key, one row). Failure behavior: no double-apply and no leaked lock
  error; this test initially failed with
  `OperationalError: database is locked` from the WAL mode switch
  when the racing handles opened a *fresh* world, and
  `World._connect` now retries that pragma briefly on locked errors.
  Limit: exactly-once still depends on the idempotency table, which
  is not tamper-evident (see the limits section).
- **Arrival order is chain order.** Implementation: `seq` is
  assigned at append time inside the write transaction; no API
  accepts a caller-chosen position, and `versions.seq` is the
  primary key, so a backdated mid-chain insertion is refused by the
  schema itself. Tests:
  `test_late_arriving_write_appends_at_tip_never_rewrites`,
  `test_mid_chain_insertion_refused_by_schema`. Failure behavior: a
  late unguarded write lands at the tip (last-writer-wins is the
  documented semantics); a late *guarded* write is refused with
  `ConflictError` instead (covered in `test_world_occ.py`). Limit:
  arrival order is not preparation order; a client that needs
  causality must pass `expected_version`.
- **A corrupted checkpoint is refused at serve time.** Implementation:
  the pin recorded at checkpoint creation is compared against the
  pinned row before serving (`World._verify_checkpoint_pin`).
  Tests: `test_checkpoint_pointing_at_deleted_row_is_refused` (the
  pinned tail row was deleted: `verify()` alone still passes on the
  truncated chain, but the checkpoint catches it),
  `test_checkpoint_with_garbled_pin_is_refused`. Failure behavior:
  `InvariantViolation`, nothing served, `resume` appends nothing.
  Limit: unchanged from the limits section; the pin lives in the
  same database, and pre-F3a NULL pins are served unverified.
- **Unauthorized transitions are judged, rejected, and recorded.**
  Implementation: every proposal, from any actor, is judged by the
  world's declared invariants before append; a violation is appended
  as a REJECTED row under the attempt's own actor name and raised as
  `InvariantViolation`. Test:
  `test_locked_field_change_by_another_actor_is_rejected`
  (`respect_locks` via the public `World.update` surface). Failure
  behavior: the committed version and document do not move. Limit:
  the primitive has no actor allowlist; "unauthorized" means
  invariant-forbidden, and HTTP write authentication is a separate
  server-side control (see below).

### What verify() does NOT detect (tested limits)

1. **Tail truncation (rollback).** Deleting the last N rows leaves a
   shorter but internally consistent chain, and `verify()` returns True
   (`test_tail_truncation_undetected_documents_limit`). The version
   silently moves backward. Detection requires pinning the tip hash
   out-of-band.
2. **Full chain rewrite.** The hash is unkeyed (ADR 0002): an attacker
   who recomputes every link with forged history produces a chain that
   verifies cleanly (`test_full_rewrite_undetected_documents_limit`).
   This is the fundamental limit. No better hash function fixes it;
   only a key (signed checkpoints) or an external anchor does.
3. **Checkpoint repointing.** The `checkpoints` table is not covered by
   the hash chain, so `UPDATE checkpoints SET seq = ...` remains
   invisible to `verify()` itself. Since Prompt 3 F3a (2026-11-04) it
   is nevertheless detected at serve time: a checkpoint records the
   pinned row's hash at creation, and `state(checkpoint=...)` and
   `resume()` verify the pin before serving, raising
   `InvariantViolation` on a repoint (`test_checkpoint_repoint_detected`).
   Residual limit, kept honest: the pin lives in the same database, so
   an attacker who also rewrites `pinned_hash` to match the new target
   defeats this check; signed tips remain the out-of-band defense.
   Checkpoints created before F3a carry no pin and are served
   unverified.
4. **Idempotency-table deletion.** Exactly-once per key depends on the
   `idempotency` table, which is not tamper-evident. Deleting a key's
   row lets a retry commit a second time; the chain still verifies
   (`test_idempotency_deletion_enables_double_apply_documents_limit`).
5. **Forks.** Copying the file and extending each copy differently
   yields two chains that both verify; only tip-hash comparison reveals
   the divergence (`test_fork_produces_two_valid_chains_documents_limit`).

### Mitigation ranking

1. **Signed checkpoints** — **BUILT 2026-10-15** (`World.sign_tip` /
   `verify_tip`, HMAC-SHA256, stdlib-only; `tests/test_world_signing.py`).
   A tip signature held out-of-band closes limits (1) and (2) above for
   its holder: truncation and full rewrites are now detected
   (`test_signed_tip_detects_rollback`,
   `test_signed_tip_detects_rewrite`), while honest appends after
   signing keep old tips valid. `verify()` itself is unchanged: the
   unkeyed chain still cannot detect these on its own, which is why the
   red-team `*_undetected` tests remain green as documented.
   **Public-verifiability upgrade BUILT 2026-10-15**:
   `World.sign_tip_ed25519` / `verify_tip_ed25519` (Ed25519 over the same
   `(name, seq, hash)` message; vendored pure-Python backend in
   `src/world/ed25519.py`, stdlib-only, validated against RFC 8032
   section 7.1 vectors; `tests/test_world_signing_ed25519.py`, 13 tests).
   Anyone holding the *public* key verifies; only the private-key holder
   signs. Measured: ~147 signs/s, ~109 verifies/s (pure Python).
   **Key rotation BUILT 2026-10-15**: signed tips carry a `kid` (key
   id, defaulting to the SHA-256 fingerprint of the HMAC key or Ed25519
   public key; a custom label is accepted and the verifier pins it with
   `expected_kid`). `World.rotate_ed25519(old_sk, new_sk)` emits a
   rotation certificate signed by the *old* key binding the new public
   key to the current tip; `verify_rotation_ed25519(old_pk, cert)`
   checks the old key's signature, kid/key consistency (no
   substitution), and that the certified tip is still the chain's
   history. Old tips keep verifying under the old public key after
   rotation; new tips verify under the new one
   (`tests/test_key_rotation.py`, 8 tests). Rotation bounds *future*
   forgeries: it cannot un-compromise signatures made before the old
   key leaked, and a rotation certified before a rollback does not
   validate the rewritten chain. HMAC keys rotate by dual-signing the
   tip with both keys during a transition window (protocol, no new
   API: HMAC has no public key to bind).
2. **Checkpoint table inclusion**: fold checkpoint pins into the hashed
   row (or a parallel chained table). Closes (3) at the `verify()`
   level. Still open in that full form; the serve-time half is
   **BUILT 2026-11-04** (Prompt 3 F3a: pinned row hash stored at
   checkpoint creation, verified by `state()` and `resume()`; see
   limit (3) above for the residual).
3. **WORM / append-only storage** for ledger segments. Closes (1), (2),
   (4) at the storage layer. Still open.
4. **Per-actor identity** on the API (ADR 0006): `actor` is currently
   self-asserted. Still open. Partial mitigation **BUILT 2026-11-04**
   (Prompt 3 F4): a server configured with `actor=...` overrides any
   body-supplied actor on writes, so a dedicated single-purpose
   server's log cannot be made to name someone else. It is one shared
   label, not per-user identity.

### HTTP write authentication (Prompt 3 F2, 2026-11-04)

The `world` HTTP server fails closed: with no API key configured,
write routes (`/v1/update`, `/v1/checkpoint`, `/v1/resume`) return
401 unless unauthenticated writes were explicitly allowed
(`create_app(allow_unauthenticated_writes=True)` or `world serve
--allow-unauthenticated`, intended for local development). The
pre-F2 behavior, a startup warning followed by open writes, is gone:
a missing key no longer silently disables authentication. Read
routes stay open in every mode, as documented in Part A above.
Pinned by `tests/test_world_server_security.py`.

### HTTP abuse surface and the five agent attacks (Prompt 8, 2026-12-01)

Pinned by `tests/test_world_server_abuse.py` (21 tests). Each gap
below was probed live against the shipped server before the fix;
each verdict names its test.

**Abuse surface, fixed:**
- Unbounded write bodies: a 2 MB state committed with 200 before
  the fix. Write bodies are now capped at 1 MiB
  (`create_app(max_body_bytes=...)`, `world serve
  --max-body-bytes`); over the cap is 413 `payload_too_large`
  and nothing is committed. The cap is a parameter, not a
  constant, so a deployment that needs larger states raises it
  explicitly.
- Deeply nested bodies: a 120 KB body nested 20,000 levels deep
  returned 500 (uncaught `RecursionError`) before the fix. The
  body parser now returns 400 for a body nested too deeply, and
  the update route returns 400 when canonicalization hits the
  same limit; nothing is committed in either case.
- Deeply nested stored states: a state committed on another
  interpreter version can be too deep for this one to parse, and
  the read paths raised a raw `RecursionError` while the state,
  proposal, and resume routes returned 500. Stored-state parsing
  now raises a clean `ValueError` (`_loads_state`), and those
  routes return 400 in the app error shape; nothing is appended
  by a failed resume.
- Negative history limit: `GET /v1/history?limit=-5` returned
  the full log before the fix, because SQLite treats a negative
  LIMIT as unlimited. A negative limit is now 400.
- Unrate-limited reads: 70 rapid `GET /v1/verify` calls all
  returned 200 before the fix, while `verify()` costs O(chain
  length) and reads are unauthenticated. Read routes now have
  their own per-IP budget (`read_limit_per_min`, default 300,
  separate from the write budget); over it is 429 with
  `Retry-After: 60`. `/health` stays unlimited as a liveness
  probe. The per-IP table is bounded by the same stale-entry
  eviction as the write limiter.
- Silent denials: 401s and 429s were not logged, and the verdict
  log records proposals only, so abuse left no trace. Every 401
  and 429 is now logged at WARNING with the client IP and route
  path. The response shapes are unchanged (401 keeps the
  `unauthorized` error with a hint; 429 keeps `rate_limited`
  with `Retry-After`).

**The five Prompt 8 agent attacks, with verdicts:**
1. Read another project: IMPOSSIBLE by construction. One server
   process serves one world; a second world in the same storage
   dir is invisible to it (`test_cross_project_read_is_impossible`).
   World names are confined by `_NAME_RE` (letters, digits, `-`,
   `_`): traversal names (`../escape`, `a/b`, `..`) are rejected
   by `World.__init__` (`test_world_name_traversal_is_rejected`).
   Limit: the confinement is per process, not per tenant; two
   tenants sharing one storage dir are separated only by name,
   and there is no per-tenant authentication.
2. Modify unauthorized decisions: an API-constrained writer
   cannot commit an invariant-violating document, whatever actor
   it claims. The attempt is appended as REJECTED evidence and
   the committed version does not move
   (`test_locked_field_change_by_another_actor_is_rejected_over_http`).
   Limit: "unauthorized" means invariant-forbidden; there is no
   per-actor permission model (ADR 0006, still open).
3. Delete or overwrite evidence: there is no delete route
   (DELETE on a read route is 405, `POST /v1/delete` is 404), and
   an update that drops a key from the live document leaves the
   old version retrievable and `verify()` green
   (`test_update_cannot_delete_or_overwrite_evidence`,
   `test_no_delete_route_exists`). Whole-world deletion (file
   removal) has no API and no defined semantics; that is a
   Rosario decision, not an oversight to fix silently.
4. Escalate permissions: there is no permission to escalate to;
   the server has one API key and no roles. A forged `actor`
   field is recorded as claimed when no server actor is
   configured, which is the documented self-asserted-actor limit
   (`test_actor_is_self_asserted_without_server_actor` pins it so
   a future RBAC change must update the test deliberately). With
   a server actor configured (Prompt 3 F4), the body actor is
   ignored entirely.
5. Unintended actions: unknown routes 404, wrong methods 405
   (FastAPI); oversized and deeply nested bodies are clean 400/413
   errors with nothing committed (see the abuse surface above);
   a spoofed `X-Forwarded-For` does not reset the rate-limit
   budget unless the proxy trust opt-in is set (pre-existing,
   pinned in `tests/test_world_cli_server.py`).

**Dependency audit (2026-12-01):** pip-audit 2.10.1 against the
pinned dependencies (fastapi 0.141.1, uvicorn 0.53.0, pytest
9.1.1, pytest-cov 7.1.0, hypothesis 6.168.0, httpx 0.28.1,
setuptools 84.2.1) reported no known vulnerabilities. The audit
ran in a scratch venv and is not part of CI; adding it to CI is
an open follow-up, not claimed here.

**Local CLI surface (Prompt 8, second slice, 2026-12-02):**
pinned by `tests/test_world_cli_abuse.py` (13 tests). The CLI
file-input paths (`update`, `update-many`, `import`,
`import-transcript`, file or stdin) had the same shapes as the
HTTP abuse surface: a 2 MB `update --file` committed, and a
20,000-level JSON file raised an uncaught `RecursionError`.
CLI inputs are now capped at 1 MiB (`--max-input-bytes`,
default 1048576, same default as the server's
`--max-body-bytes`); over the cap exits 1 with a one-line
error and nothing is committed. A JSON input nested too deeply
exits 1 cleanly, and a bad JSONL or import line aborts before
any append. `main()` catches `RecursionError` as a clean error
for paths that run after parsing (for example `world diff` on
a deeply nested committed state). The negative history limit
is now refused at the primitive: `World.history(limit=-5)`
raises `ValueError`, so the CLI and every library caller get
the guard, not only the HTTP route. pip-audit 2.10.1 now runs
in CI (`.github/workflows/ci.yml`, `dependency-audit` job).

**Null checkpoint name (Prompt 8, third slice, 2026-12-03):**
pinned by two tests in `tests/test_world_server_abuse.py`
plus a core test in `tests/test_world_core.py`. A null
checkpoint `name` used to 500 the checkpoint route (the
core name regex got `None` and raised an uncaught
`TypeError`) and silently re-commit the current tip on the
resume route (a `None` checkpoint means "no checkpoint" in
`World.state`, so resume read the tip and appended it as a
phantom version). Both routes now return 400 `name must be a
string` for a null or non-string name, and `World.checkpoint`
and `World.resume` refuse a non-string name with `TypeError`
at the primitive, so every caller gets the guard. A missing
name still 404s as an unknown checkpoint, unchanged.
Verified NOT gaps on the same probe run, no change:
`GET /v1/state` with `version=-1` or `version=999` is 404,
`GET /v1/proposals/-5` is 404, a duplicate checkpoint name
is 400, a missing or empty resume name is 404, an integer
checkpoint name is 400, a list state is 400,
`history?limit=0` returns an empty list.

**Static security scan (Zero-Budget Sprint Assignment 5, 2026-12-06):**
bandit 1.9.2 runs on every push in the `security-scan` CI job
(`bandit -r src/ -ll -s B101`, medium and high only). First run:
zero high, zero medium. The one medium finding was a false positive
(B608 in `src/world_sdk/ledger.py`: the `IN (...)` placeholders are
literal "?" marks and the ids travel as bound parameters), reviewed
and marked with a `# nosec B608` plus an explanatory comment. The
low B101 assert findings in the legacy engine are internal
invariants, not security checks, and are skipped by the job flag;
they are recorded here rather than silently dropped.

**Validation-error shape (Prompt 8, fourth slice, 2026-12-05):**
pinned by three tests in `tests/test_world_server_abuse.py`.
Malformed query and path params (`GET /v1/state?version=abc`,
`GET /v1/history?limit=abc`, `GET /v1/proposals/abc`) used to
return FastAPI's default `{"detail": [...]}` 422 body, while
every app-raised error answers `{"error": ..., "detail": ...}`,
so a client parsing errors uniformly got two shapes.
`create_app` now registers a `RequestValidationError` handler
returning 422 with `{"error": "bad_request", "detail":
"<loc>: <msg>; ..."}`; the status stays 422, only the body
shape unifies. Invariant rejections are explicit JSONResponse
returns, not raised validation errors, so their 422
`{"status": "REJECTED"}` shape is unaffected. Verified NOT gaps
on the same probe run, no change: body shapes are already clean
(a non-dict state, wrong-typed `expected_version` / `note` /
`actor`, empty / invalid / non-object bodies are all 400s);
`world serve` binds 127.0.0.1 by default; no `GET /v1/proposals`
list route exists (docs correctly list only
`/v1/proposals/{seq}`).

**Still open after this slice:** per-actor identity and RBAC
(ADR 0006); requiring authentication on read routes (a product
decision: reads are documented open today); whole-world deletion
semantics. None of these is claimed as done.

---

### Type-validation hardening (Prompt 8 continuation, 2026-12-05)

Day 24b extended the abuse-surface probing from the HTTP routes to
every public entry point. The recurring failure mode was silent
coercion: Python happily turns `bytes(32)` into an all-zero key,
iterates a bare string character by character where a list of ids
belongs, and `str()`-coerces a malformed handoff packet into a
different packet. Each of these is now a `TypeError` raised before
any state is written, at the layer that owns the argument: core
lookup and write arguments, signing and field-encryption keys,
decryption and redaction inputs, the `World` constructor, the
invariant factories, the handoff dataclasses and their
`from_dict` parsers, the provenance and research query functions,
`create_app` configuration (a string rate limit previously turned
every request into a 500), CLI numeric arguments at parse time,
and the transcript producer. `fieldcrypto.decrypt` also now
raises its documented `DecryptionError` for a non-dict envelope
instead of leaking an `AttributeError`. The gated items are
unchanged: per-actor RBAC, auth on read routes, and whole-world
deletion still wait on Rosario's decision.

## Part B: legacy `world_engine` (pre-primitive engine)

*The following predates the `src/world` primitive and describes the
original `world_engine` ledger (`execute_deterministic_transition`,
`state_ledger`, `verify_chain`). Kept for the record; Part A above is
the current threat model.*

This document states plainly what the hash-chained ledger guarantees,
what it does not, and what would have to change for stronger claims.
It is written for a technical reviewer doing diligence, not for
marketing.

## What the ledger guarantees

1. **Append-only by convention.** All writes go through
   `execute_deterministic_transition()`, which only ever INSERTs into
   `state_ledger` and UPDATEs the derived `entities` table on commit.
   No code path UPDATEs or DELETEs ledger rows.
2. **Tamper-evidence for stored history.** Each record's `record_hash`
   (SHA-256) covers its timestamp, entity, action, payload, previous
   hash, and verdict. `verify_chain()` recomputes every link in order.
   - Editing any field of a record breaks its `record_hash`.
   - Deleting a middle record breaks the next record's `previous_hash`
     link.
   - Reordering records breaks the links the same way.
   - In each case `verify_chain()` returns `(False, bad_id)` naming the
     first broken record.
3. **Complete audit trail.** Committed and rejected intents alike are
   appended, including attempts against unknown entities, so an attack
   leaves evidence even when it fails.
4. **Atomic check-then-act.** The read-check-write sequence runs inside
   one `BEGIN IMMEDIATE` transaction, so concurrent writers cannot both
   pass the constraint checks against stale state
   (`tests/test_concurrency.py` proves this with 16 racing threads).
5. **Independent verification.** `tools/ChainVerify` (C#) reimplements
   chain verification with no shared code, so a bug in the Python
   verifier cannot mask a broken chain.

## What it does NOT guarantee

1. **Not immutable against a database writer.** The hash chain is
   unkeyed (ADR 0002). Anyone with write access to the database file can
   rewrite history and recompute a consistent chain that verifies
   cleanly. The chain detects accidental corruption and casual
   tampering; it does not stop a sophisticated adversary holding the
   file. File permissions are currently the only access control.
2. **Only interim authentication.** When `WORLD_API_KEY` is set, the
   write endpoints require it as the `X-API-Key` header and are
   per-IP rate-limited (`src/world_engine/api/auth.py`,
   `src/world_engine/api/middleware.py`). Reads are open, and there is
   still no per-actor identity and no per-entity permission model:
   `actor` remains self-asserted (ADR 0006).
3. **No confidentiality.** Ledger payloads (including intent notes) are
   stored in cleartext. Anyone who can read the database file can read
   every decision, assumption, and note ever imported.
4. **No protection against a compromised host.** If the machine running
   the engine is compromised, all bets are off: the attacker owns the
   process, the file, and the verification function itself.
5. **Timestamps are not trusted time.** Record timestamps come from the
   host clock. A skewed or malicious clock produces misleading ordering
   evidence (the hash links still hold; the wall-clock story may not).

## What a database-write attacker can and cannot do

- CAN: rewrite the full chain consistently (undetectable by
  `verify_chain()`), delete recent history and re-link, backdate
  records by editing timestamps and recomputing hashes.
- CANNOT (without detection): make a *surgical* edit to one record and
  leave the rest of the chain intact. Any partial edit breaks a link
  that `verify_chain()` will name.

## Planned hardening (not yet built)

Note (2026-11-05, Prompt 6): this list is scoped to the legacy
`world_engine` in Part B. Two of its items exist in the primitive
covered by Part A: signed tips (item 1) were built 2026-10-15, and
per-field encryption (item 4) exists as `src/world/fieldcrypto.py`.
See Part A's mitigation ranking for the primitive status of each
item before treating anything here as unbuilt across the repo.

1. **Signed checkpoints.** Periodically sign the tip hash with a
   server-held key (HMAC or ed25519) and publish the signature
   out-of-band. A full rewrite then requires the signing key, not just
   the database file. This is the single highest-value upgrade.
2. **Append-only storage.** Ship ledger segments to WORM storage (or a
   write-once file) so history cannot be rewritten even by a file holder.
3. **Authentication and per-entity authorization** on the API, before
   any multi-tenant deployment. Interim step done: `WORLD_API_KEY`
   gates the write routes and per-IP rate limiting is in place; full
   RBAC per ADR 0006 is still open.
4. **Encrypted notes.** Envelope encryption for sensitive intent notes,
   with key management outside the database.

## Reporting

This is a personal research prototype. If you find a flaw in the
guarantees above, open an issue. Please do not commit exploit code
against the demo data.
