# JQ2A M5 C1 detector contexts — builder collection report

## Source evidence

PROMPT-ID jq2a-m5-c1-detector-contexts a1 c5e11e2f1608745c

At task execution the installed GitHub connector explicitly fetched the GitHub branch endpoint for bridge/integration and observed commit **e7bc08675995c29a68ef8b5e05eb893cf534a057**. The task card and task.json were read with fetch_file(ref="bridge/integration") before other bound files. All 21 exact task-listed production, docs and test files were fetched with ref="bridge/integration" (some were inspected through selected source lines, signatures and tests). The task metadata records older commit 9b46b8f49422e28ab62c54726ba5431e308d0664; it is not substituted for the live ref. The permitted branch bridge/jq2a-m5-c1-detector-contexts/a1 was created from the observed e7bc08675995c29a68ef8b5e05eb893cf534a057 commit. All writes and read-back checks address that branch explicitly, never main.

Evidence hashes below are SHA-256 of the UTF-8 bytes returned by the GitHub fetch_file connector at bridge/integration. The local pure-JavaScript SHA-256 calculator was first verified against the standard abc vector. These are source-file hashes, not modified artifact digests.

## Evidence answers

- **E0** (request_index 0; eval/v2x/gm_bands_hv.py SHA-256): **4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe**
- **E1** (request_index 1; gm_bands_hv.py line 1 verbatim): `"""Deterministic v2.1 integer global motion and whole-real-tile consensus.`
- **E2** (request_index 2; eval/v2x/fl_v3.py SHA-256): **8f6ebc768b24c89926a903a35283a7176e996ac05883693d096da8173199ee2a**
- **E3** (request_index 3; fl_v3.py line 31 verbatim): `def __getattr__(name):`
- **E4** (request_index 4; eval/v2x/fl_blinkprior.py SHA-256): **6f72937854f5c492fc5724855dd42df253efc1bcd288b5d4cccbaf25d46c47e8**

## Changes

- **eval/v2x/per_window_detector.py:** added immutable canonical Handle and ChangeResult, per-handle serial lanes, epoch/gap validation, per-lane tracker/veto, copied RGB, eager hashes and RGB-derived luma, bounded content-keyed GM cache, deterministic GM > FL > baseline claims, conservative settlement and per-call operation envelopes.
- **eval/v2x/fl_blinkprior.py:** replaced shared global OPS increments with context-local ContextVar source charges; added ops_scope token/finally restoration and update_with_ops copied-context helper. Existing tracker state transition predicates and operation charges are preserved.
- **eval/v2x/fl_v3.py:** exported scoped counter plumbing through the existing production FL-v3 entry point, leaving baseline veto rules unchanged.
- **tests/test_jq2a_m5_c1_detector_contexts_implementation.py:** ordinary unittest public-path coverage of handle/epoch and sequence guards, solo/interleaved replay and operation equality, eager hash provenance despite lazy-zero baseline, A/B/A exact return and independent sibling sequence, nonreturning chroma-cancelled canvas veto, real RGB-patch consensus over adversarial FL, reset/settle and missing-evidence refusal, and barrier-synchronized concurrent ContextVar accounting with finally restoration.
- **docs/spec/jq2a_m5_c1_detector_contexts.md:** API, source coordinates, invariant justifications, prerequisites and blocked integration/core limitations.
- **.wavemind/bridge/outbox/chatgpt/jq2a-m5-c1-detector-contexts/a1/report.md:** this collection report.
- **.wavemind/bridge/outbox/chatgpt/jq2a-m5-c1-detector-contexts/a1/result.json:** machine-readable metadata and five required evidence answers.

All seven are permitted paths. No sealed core, inbox, bridge protocol, other worker outbox, branch protection or default branch was modified. Separate explicit-branch contents API commits were confirmed; reading back the five code/test/doc files confirmed expected content and Git object identities. One additional incremental test-file commit added the chroma cancellation control.

## Test output observed

VM environment supplied Python **3.13** and NumPy **2.3.5**, but **did not contain the repository checkout/dependency visioncore**. From the sandbox copy of the newly authored code:

1. `python3 -m py_compile eval/v2x/per_window_detector.py tests/test_jq2a_m5_c1_detector_contexts_implementation.py` → exit 0 (syntax only; not a functional gate).
2. `python3 -m unittest tests.test_jq2a_m5_c1_detector_contexts_implementation` → **FAILED (errors=1)**, `ImportError: Failed to import test module`; root cause `ModuleNotFoundError: No module named 'visioncore'` at test module line 10; `Ran 1 test in 0.000s`. **No production unittest assertion was executed; this is NOT a passing gate.**
3. `python3 smoke_only_not_gate.py` (an uncommitted isolated sandbox dependency-fixture smoke, not a repository file) → `VM isolated dependency-fixture smoke: PASS (4 updates, settled, duplicate rejected); NOT repository unittest gate`. This is not substituted for the repository gate.

The requested existing offline regression modules in the bound source list could not run here because their checked-out files and dependencies were not present in this VM; no passing regression count, host speed or elapsed performance claim is made.

## Limitations

The upstream lifecycle, target registry, stream admission, ownership/focus leases, bounded borrow, action receipts, scheduler and Godot adapter are outside these exclusive paths. Without their prerequisite gates, **integration dispatch is blocked / AUSENTE**; it must not be reported as successful based solely on this eval patch. The sealed core's motion-publication starvation remains outside ownership and is not secretly repaired: absent independently verified motion creates no MOVED claim. Wall-time recency, calibrated thresholds and live hardware performance are not established by frame sequence alone. A per-handle serial lane intentionally retains its lock metadata after reset to avoid a split-lane race; resource-bank reclamation is a separate integration concern.

## ABSENT

- End-to-end repository unittest gate pass and the relevant offline regression suite execution: **AUSENTE in this VM** (missing visioncore/repository checkout).
- Required cross-component prerequisite gates and identity/ownership/ready/scheduling/Godot integration: **AUSENTE**.
- Host measurements, wall-clock observation freshness, real-world CDP/X11/Xvfb/capsule/Godot actuation, source-level core motion-starvation repair, calibration and orchestrator acceptance: **AUSENTE**.

A pull request is submitted for collection, **not acceptance**. READY_FOR_COLLECTION means only that the permitted change and honest evidence are available for review.
