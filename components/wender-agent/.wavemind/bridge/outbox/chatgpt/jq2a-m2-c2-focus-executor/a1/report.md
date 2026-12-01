# jq2a-m2-c2-focus-executor / a1 — builder report

## Source evidence

- Repository: `oguirado/wender-agent`; read with the GitHub connector via explicit `ref=bridge/integration`.
- Resolved branch commit before any write:
  `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`.
- Task card and metadata read at
  `.wavemind/bridge/inbox/chatgpt/jq2a-m2-c2-focus-executor/a1/task.md`
  and `task.json`, both at `bridge/integration`. They reference the
  earlier historical source commit
  `596ab8cc2d9eb822e7bd2e79749ce4198549f89a`;
  this delivery is based on the actually resolved live ref.
- All 19 specified bound sources were fetched with the explicit
  `bridge/integration` ref: `actor.py`, `cdp_executor.py`,
  `coordinates.py`, `api_path.py`, two JQ1 A7 specifications, and
  the 13 bound regression test modules.
- Additional provider reads at this same ref:
  `wender/perceive/session_registry.py` and
  `wender/act/target_lock_registry.py`: both GitHub 404 (AUSENTE).
- Evidence SHA-256 values below were computed over the exact
  ASCII contents obtained from GitHub's UTF-8 file-content API,
  using a SHA-256 implementation checked against the standard
  `abc` test vector. No line endings or source text were edited
  before hashing. The observed Git blob IDs were
  `18162d8073338ed1ecebc84c0baad1b865b29763` for actor and
  `99ed2a7589d3458aeeaa220d7d0804d34e43d5f0` for the
  original CDP executor.

## Evidence answers

- **E0 (request_index 0; SHA-256 actor.py):**
  `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`
- **E1 (request_index 1; actor.py line 1, verbatim, no terminator):**

      # @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}

- **E2 (request_index 2; SHA-256 cdp_executor.py):**
  `cbe70dd2a7ab9028b5de525b6587a973c5fd74a6faaa9a022386f573c8e29e33`
- **E3 (request_index 3; cdp_executor.py line 241, verbatim, no terminator):**

          if "object" in res and res["object"] is None:

## Changes

1. `wender/act/focus_policy.py` — added `FocusPolicy`,
   `FocusClass`, typed refusal and fallback immutable values
   allowed only while provider modules are absent. Validates
   registry-backed live target/epoch, nonce-bound ownership, explicit
   focus/modal ownership, single-use grants; does not auto-focus.
2. `wender/act/cdp_executor.py` — retained all original parameters
   and behavior for legacy calls; added keyword-only authority
   parameters and a separate fail-closed target-aware route.
   Checks observation/frame/record freshness and session, fresh unique
   L0/L1 backend, focus token, nonblocking writer fence, single-send
   retry discipline, same-target coordinate planning, and ambiguous
   outcome quarantine.
3. `tests/test_jq2a_m2_c2_focus_executor_implementation.py`
   — 14 offline production-path tests covering positive grants,
   positive fresh backend, positive pointer route, modal, wrong
   target, forged/expired/consumed token, stale observation/viewport,
   missing focused element, StopIteration, tie, busy fence, and
   irreversible partial-send quarantine. Tests import production
   public APIs, not a local policy substitution.
4. `docs/spec/jq2a_m2_c2_focus_executor.md` — documented interface,
   source coordinates, invariant boundaries, required providers,
   upstream prerequisites and AUSENTE limits.
5. This `report.md` and sibling `result.json` — collection evidence.

All four implementation files were read back with an explicit
`ref=bridge/jq2a-m2-c2-focus-executor/a1` and checked for expected
implementation markers, as well as nonempty Git blob IDs. The
two evidence deliverables are to be read back after their writes.

## Test output observed

The VM does not contain a checkout of the full private repository.
An isolated local harness was assembled with **the newly authored
FocusPolicy and target-aware executor helper** plus narrowly scoped
stand-ins for original AX matching, CDP legacy dispatch, state
serialization and the coordinate planner. This harness is explicitly
**not** the full repository and is **not** a substitute for the
orchestrator's acceptance gate.

Observed VM command, from the isolated harness directory:

    python3 -m unittest tests.test_jq2a_m2_c2_focus_executor_implementation -v

Observed output: `Ran 14 tests in 0.003s — OK` (VM,
harness-dependent). Python syntax compilation of the new FocusPolicy,
target-aware helper and tests also succeeded in this harness.

**Not observed on the full repo:** the requested production test gate
and the existing full offline regression modules. No tests were run
with a live browser, CDP host, X server, Godot executable, network
service or frames on disk. No host speed assertion is made; the
orchestrator must run and evaluate the acceptance gate and regressions
against the collected PR.

## Limitations

- All metadata authority providers are injected via structural
  interfaces; typed fakes prove only local call behavior. A real
  `registry.validate_observation` and `locks.owns` must enforce
  issue/nonce/generation/freshness; the writer fence must coordinate
  all competing TARGET paths, quarantine on incomplete acknowledgment,
  and manage capsule-child aliases.
- Successful CDP `send` plus a changed AX tree cannot prove application
  acceptance, remote cancel, or transport completion after expiry.
- Session-scoped focus waiver is intentionally not enabled without
  authenticated positive backend evidence; TARGET-aware AX also
  requires explicit focus.
- Legacy `run_ax_action` callers without target-aware authority retain
  the previous code path and are **not** claimed as M2-compliant.
  Legacy actor lock error types / bare-string path handling in
  `actor.py` lie outside this task's exclusive write paths.

## ABSENT

At `bridge/integration`: canonical `session_registry.py`,
`target_lock_registry.py`, issued authoritative observation/lock
evidence, a shared target-writer fence, cross-API/Godot/capsule
coordination, upstream identity/stream/readiness gates and host CI
acceptance remain **AUSENTE** in the inspected scope.
No no-op success was substituted for a missing provider.
