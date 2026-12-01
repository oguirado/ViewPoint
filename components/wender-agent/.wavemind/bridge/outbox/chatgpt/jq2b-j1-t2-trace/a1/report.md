# JQ2-B J1 T2 trace — builder report / a1

## Source evidence

- Repository `oguirado/wender-agent`; explicit GitHub connector reads at `ref=bridge/integration` of task card, metadata and six bound sources. Ref resolved in-session to commit `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944`; branch is created from that resolved commit, **not** from the repository default branch.
- `wender/act/godot_executor.py` (blob SHA-1 `64a3dc6647687bf56d318f70275e437e170830e2`): local dispatch/admission, proposal without emit and sequence cursor; `wender/perceive/godot.py`: exact command/outcome fields and offline validators; `wender/perceive/browser.py` (blob `ee46971e3c994e9c11b8c0637961844ea3d01cf3`): separate browser session/handle identity; `wender/perceive/ax.py` (blob `c6a654f31ae493a5342b4f08b5f1d7c6c149ddb9`): pruned AX and digest; two bound test files `tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py` and `tests/test_ax.py` read explicitly at the same ref. Source details and line anchors are in the design note.
- **Revision discrepancy:** task card and `task.json` record observed source commit `2e759e95235f0ac164e4ef717ba0f37a91e1e775`; actual `bridge/integration` resolves to `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944`. No claim is made that the two revisions are identical.

## Evidence answers

- **E0 (request_index 0)** — SHA-256 of exact UTF-8 bytes of `wender/act/godot_executor.py` at explicitly read `bridge/integration`: `2dc917d17c36cce1f339031045ef460861e34835edfe541834f2f05b4740d127`. Computed from the GitHub connector's full file content by a SHA-256 implementation independently checked against the standard `abc` vector.
- **E1 (request_index 1)** — verbatim line 72 without terminator: `class _StatusStr(str):`.

## Changes

1. `wender/act/t2_trace.py`: immutable attempt drafts/facts, mandatory bounded policy, structural Receipt and adapter protocol, witnessed emission hashing, trusted per-stream sequence cursor, separate proposal digest, authenticated post-commit joins, idempotent duplicates, distinct phases, incomplete sink halt, bounded audit and no backend import.
2. `tests/test_jq2b_j1_t2_trace_implementation.py`: 24 offline unittest cases invoking production code with fake Godot brokered IPC, fake CDP, fake clock, independent commit proof, in-RAM numpy frames, procfs/cgroup text fixtures, a metadata write spy, phase matrix and explicit negative mutations.
3. `docs/spec/jq2b_j1_t2_trace.md`: chosen API, INV J1 1–4, gate G J1 1 / G J1 4 contrasts, source path:line anchors and integration/AUSENTE limits.
4. `.wavemind/bridge/outbox/chatgpt/jq2b-j1-t2-trace/a1/report.md`: this report.
5. `.wavemind/bridge/outbox/chatgpt/jq2b-j1-t2-trace/a1/result.json`: schema `bridge-result-v1`, unchanged identifiers, explicit ref and observed commit, E0/E1, null hash fields and changed-artifact inventory.

## Test output observed

On an offline VM workspace with only new owned source/test files plus empty package initializers, `python3 -m unittest tests.test_jq2b_j1_t2_trace_implementation -v` produced **24 tests, OK**, 0 failures, 0 errors, 0 skips, 0 expected failures and 0 unexpected successes. The first local run had one **test assertion mistake**: it checked the stream cursor *after a later admitted command* while describing the preceding local refusal; this was fixed to snapshot the cursor immediately after refusal. The corrected run passes. Fixtures include an admitted-but-outcome-less request (not accepted), engine rejection preserved in audit, and local refusal with no cursor burn; named contradictory mutations are detected.

Separate source regression commands attempted in this restricted workspace:

- `python3 -m unittest tests.test_ax`: **ERROR**, `ModuleNotFoundError: No module named 'tests.test_ax'` — source test read over connector but not present in local checkout.
- `python3 -m unittest tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering`: **ERROR**, `ModuleNotFoundError: No module named 'tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering'` — same workspace limitation.

These source-regression failures are **not** counted as successful regression checks. The conductor must run them in a complete checked-out repository. No live-system fixture was run. All VM fixture limits are authored targets, not measured host ceilings.

## Limitations

- No live Godot executable, CDP session, actual Holdings wire codec, authenticated production broker, native engine post-commit state accessor, or working system-level clock was exercised. Adapter provenance and ticket authentication must be supplied by trusted production integrations; a caller's unsupported claim is not accepted as a real commit.
- The `audit()` redacts non-allowlisted args; raw receipts, emitted payloads, frame pixels, tree dumps and checkpoint bytes stay volatile. On uncertain sink delivery, it deliberately halts rather than guessing delivery/sequence status.
- The repo source commit discrepancy and absent offline source test modules prevent claiming revision-bound earlier-wave host gating or a complete repository regression pass. A pull request is collection, **not acceptance**.

## ABSENT

- **AUSENTE:** revision-bound earlier-wave owner gate receipts and conductor admission binding; hold any host dispatch until these are proved.
- **AUSENTE:** live provider implementations for canonical pending JQ2-A session registry / window stream bank, scheduler/focus/discovery/window driver, true native Holdings engine post-commit evidence, live reset/score/replay and capture provenance, host resource/timing measurements. The host HYPERBOOKS specification paths cited by the task were not opened as worker files.
- **AUSENTE:** successful execution of two pre-existing offline source regression suites in the partial VM workspace; both were actually attempted and their errors are preserved above.

Collection request: `READY_FOR_COLLECTION jq2b-j1-t2-trace a1` (not acceptance).
