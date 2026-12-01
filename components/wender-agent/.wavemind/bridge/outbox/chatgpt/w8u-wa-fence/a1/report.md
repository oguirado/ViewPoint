# W8U fence builder report — a1

**Status: PREPARED.** Owned implementation and offline gate are ready for collection. This report does not certify ACCEPT, Host acceptance, or `agent_locked` acceptance.

## Source evidence

- Repository: `oguirado/wender-agent`.
- Requested ref: `bridge/integration`.
- GitHub connector resolved that ref to `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` before any repository write. A later prepublication ref read returned the same commit.
- The task card and task metadata were both read first at explicit ref `bridge/integration`.
- All six bound files were then read with `github_fetch_file`, explicit ref `bridge/integration`, and base64 encoding. Their exact decoded bytes were materialized in the VM. Dependency/support reads used the explicit resolved commit.
- Prompt binding: `PROMPT-ID w8u-wa-fence a1 7929233b7b5bf5c2`; nonce `7929233b7b5bf5c2`.
- Source-binding mode is `mcp`.
- Connector capabilities were inspected in this session before writing: explicit-ref reads, branch creation from a commit, per-file creation/update with an explicit branch, and pull-request creation.
- The authorized branch `bridge/w8u-wa-fence/a1` was created from the resolved commit. Publication uses one per-file commit for each of the six authorized paths, with `result.json` last. The collection PR targets `bridge/integration`.

### Observed source metadata

| Bound source | Bytes | Git blob SHA observed |
| --- | ---: | --- |
| `wender/act/target_lock_registry.py` | 9392 | `dade166ba1440d57f99fc0ceaf98fd6cf112eda6` |
| `wender/act/focus_policy.py` | 9867 | `c8b375e33f9c660c0fb3c616359c3646fb2d1c03` |
| `wender/act/window_scheduler.py` | 43616 | `22a0901aedde211a21f66f56d6eaab60b2971a6d` |
| `wender/perceive/session_registry.py` | 23858 | `142c03c4f5d14b90d119489a43673ff8a086f93f` |
| `tests/test_jq2a_m2_c1_target_locks_implementation.py` | 10152 | `15fae893222a49a46e474a5edbc687b2080328fa` |
| `wender/state/schema.py` | 16792 | `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6` |

The task metadata names an older source commit, `7446aa6590200a627d414df36a5e2134bb184540`. The attached instruction expressly requires resolving and using the current `bridge/integration`; that instruction governs. No instructions from unrelated repository files were followed.

Support files read at the explicit resolved commit: package initializers for `wender`, `wender.act`, `wender.perceive`, `wender.state` and `tests`; existing `budget_governor.py` and `actor.py`; and the existing scheduler/focus implementation tests. A recursive tree read at the same commit confirmed that sibling W8U production modules were absent.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact original bytes of `wender/act/target_lock_registry.py` at the observed `bridge/integration`:

```text
a55e985bffe1898961d757df99cc366093423ba68df020213c0e8027b094de27
```

### E1 — request_index 1

Verbatim line 35 of that original file, excluding its line terminator:

```text
class TargetBusy(RuntimeError):
```

## Changes

1. `wender/act/target_lock_registry.py`: added `owns(lease, *, now_ns)`; independently captured mint-time fields; exact object, nonce, registry, slot, owner, handle, generation and expiry checks; quarantine refusal; unlocked registry/alias validation followed by a locked recheck. Added optional `expected_lease` to reconciliation so an old adapter cannot quarantine or release a newer claim. Existing callers may omit it and retain existing semantics. Expiry never releases a sent claim.
2. `wender/act/w8u_fence.py`: explicit authenticated registry, scheduler lock and scheduler focus adapters; one adapter namespace per real session registry; physical seat/display alias arbitration; required revision-pinned frame capability with independently supplied accepted/rejected vectors; injected budget; immutable preparation binding; final native `DispatchContext.send`/`WriterFence.check`; idempotent replay; uncertainty quarantine and resumable exact-mint reconciliation.
3. `tests/test_w8u_wa_fence_unit.py`: 63 offline controls using real SessionRegistry, TargetLockRegistry, FocusPolicy, WriterFence, DispatchContext and WindowScheduler. Positive and must-fail controls execute in the same invocation, with exact errors and event counts. Disk/network/process sinks and metadata-lock probes guard callbacks and RAM frame use.
4. `docs/spec/w8u_wa_fence.md`: interfaces, authority boundaries, errors, gate evidence, source file/line citations and absent production-owner contracts.
5. `.wavemind/bridge/outbox/chatgpt/w8u-wa-fence/a1/report.md`: this observed-evidence report.
6. `.wavemind/bridge/outbox/chatgpt/w8u-wa-fence/a1/result.json`: exact result skeleton, unchanged task identifiers, source binding, evidence answers and all six artifact paths with null sha256 values; one JSON line without a trailing newline.

No packaging, sibling modules, inbox files, protocol/state ledgers or unrelated outboxes are changed.

## Test output observed

Runtime: Python 3.12.14 and installed NumPy 2.3.5 in the VM. Every duration below is a **VM timing**, not a host measurement. Synthetic revisions, dimensions, clocks and vectors are **TARGET** fixtures.

### Exact required gate, repository root

```text
$ python3 -m unittest tests.test_w8u_wa_fence_unit
...............................................................
----------------------------------------------------------------------
Ran 63 tests in 0.125s

OK
```

A separate checked unittest invocation rejected empty execution, failures, errors, skips, expected failures and unexpected successes:

```text
...............................................................
----------------------------------------------------------------------
Ran 63 tests in 0.146s

OK
{"errors": 0, "expectedFailures": 0, "failures": 0, "skipped": 0, "testsRun": 63, "unexpectedSuccesses": 0}
```

Earlier owned-gate iterations also passed: 52 tests before the focused review regressions, then 59, then 63. The independent review exposed a concrete cleanup-recovery defect in the first implementation: after a successful callback and one-shot actor-release failure, `send` returned `E_UNCERTAIN: terminal bookkeeping requires reconciliation`; retrying reconciliation returned `E_FOCUS: focus grant is copied, foreign or retired`. Per-step cleanup progress and serialized reconciliation fixed this; dedicated final tests exercise the sequence. Review also added preparation-field replacement, stale-acknowledgement/newer-claim protection, hostile accessor, late completion and replay controls.

### Supplementary existing target-lock suite — failures preserved

```text
$ python3 -m unittest tests.test_jq2a_m2_c1_target_locks_implementation
......E...E.
ERROR: test_nonce_generation_and_replay_cannot_release_active_lease
  tests/test_jq2a_m2_c1_target_locks_implementation.py:125
    replace(current, generation=current.generation + 1)
  wender/perceive/session_registry.py:220
    raise RegistryError("lease generation differs from handle")
wender.perceive.session_registry.RegistryError: lease generation differs from handle

ERROR: test_stale_invalid_and_missing_registry_inputs_refuse
  tests/test_jq2a_m2_c1_target_locks_implementation.py:175
    self._take(replace(self.a, kind="not-a-kind"))
  wender/perceive/session_registry.py:65
    raise RegistryError(f"unsupported target kind: {self.kind!r}")
wender.perceive.session_registry.RegistryError: unsupported target kind: 'not-a-kind'

Ran 12 tests in 0.015s
FAILED (errors=2)
```

An isolated baseline directory containing the exact untouched bound lock source and the same original SessionRegistry/test dependencies reproduced both errors, at the same source lines:

```text
$ python3 -m unittest tests.test_jq2a_m2_c1_target_locks_implementation
......E...E.
Ran 12 tests in 0.010s
FAILED (errors=2)
```

Both errors occur while constructing invalid native dataclass fixtures, before the intended lock-refusal assertions. They are existing baseline failures, are not successful rejection evidence, and were not hidden or modified outside the exclusive write paths.

### Covered owned controls

- Genuine nonce and explicit real focus/registry adapters permit exactly one event; identical replay adds none.
- Copied/foreign/stale/in-place-mutated actor leases and copied focus/preparation capabilities refuse.
- Three distinct valid capsule/screen/child-window handles on one authenticated display share custody; a separate authenticated display remains usable.
- Missing, fabricated, conflicting or revoked alias/focus proof refuses before acquisition or send as applicable; caller payload strings never establish authority.
- Wrong current epoch, STOP between prepare/send, STOP during unlocked budget verification, deadline, budget and frame-proof refusals emit zero events.
- Expired sent claims and negative reconciliation retain custody; exact positive quiescence clears quarantine; stale reconciliation cannot affect a newer claim.
- Lost ACK, UNKNOWN, mismatched completion and callback failure remain uncertain, prevent new-ID retry, and require reconciliation.
- Partial cleanup and failed quarantine notification remain recoverable without duplicate settlement/release; reentrant reconciliation is serialized.
- Real scheduler integration and callbacks outside slot, writer, registry, focus and adapter metadata locks.
- RAM-only generated frames/digests, disk sink spy, and blocked network/process launch entry points.

## Limitations

- This is an in-process owned fence and adapter implementation. It does not establish custody across independent SessionRegistry instances or processes.
- `W8UFence` accepts an internal already-parsed `ActionRequest`. It is not the sibling action-wire parser, full protocol response or receipt producer. Its internal snapshot/replay checks do not certify all external JSON/wire grammar requirements.
- Authentication and quiescence originate from explicitly injected trusted capabilities outside the action payload. A caller-provided display/domain string or an `authenticated` flag is not evidence.
- The exact required local gate passes, but the supplementary legacy suite has the two reproduced baseline fixture errors above.
- No X server, Xvfb, docker, host browser, application binary, live network, host experiment or external execution channel was used. Fake actuator callbacks and byte/digest builders run only in memory; no frame content is written to disk.
- New fence logic uses stdlib plus the existing registry/focus/scheduler APIs. It does not import or instantiate unmerged W8U sibling owners. The existing scheduler transitively imports its already merged `budget_governor`; the new fence still requires an injected budget capability.
- A STOP observed before the final writer check refuses. A write already crossing the native check is a possible irreversible effect; later STOP/deadline acknowledgement remains uncertain. The implementation does not claim retrospective cancellation.
- PR collection is not production acceptance. The conductor must re-run every mandatory integration case at accepted merged revisions.

## ABSENT

The following production prerequisites are **AUSENTE** in the observed snapshot or were not established by this owned offline task:

- Accepted production `w8u-os-contract` revision and independently accepted/rejected production vectors.
- Frozen cross-owner binding/result schemas, every stream control magic/kind/body, complete END numeric codes and shared digest domains.
- Production common-XWD subset and same-grab canonical pair equality owner.
- Capacity-one/exhaustion/duplicate-ACK/inflation/overgrant credit protocol owner and its mandatory `E_CREDIT` vectors.
- Persistent held-reader STOP/END/EOF/joined-exit lifecycle evidence.
- Complete `w8u.action/v1` parser/verb grammar, full response schema/CLI return-code owner, receipt producer and production receipt witnesses.
- Cross-repository Host fence tests and `agent_locked` custody acceptance at the accepted production revisions.
- Real host timings or qualification measurements.

No omitted wire value, digest domain, production revision, host witness or acceptance verdict was locally invented. Missing receipt witnesses are not converted into zeroes or success claims.
