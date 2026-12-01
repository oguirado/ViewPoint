# FX2-F7 collection report

Task `fx2-f7-rtring-ramws-retry-and-release`, attempt `a1`, worker `chatgpt-f`.

The scoped candidate repairs mismatched ring-header classification and special-node workspace release. The exact replacement gate passed in the VM: **68 tests in 0.109 s, exit 0, no skips or expected failures**. Baseline failures and warnings are retained below. This report supplies collection evidence; it does not certify orchestrator acceptance.

## Source evidence

PROMPT-ID fx2-f7-rtring-ramws-retry-and-release a1 c6f600ee5b2aa620

- Repository: `oguirado/vision-engine`.
- Requested ref: `bridge/integration`.
- Observed source commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`.
- Surface and source mode: `chatgpt-mcp`, `mcp`.
- Branch: `bridge/fx2-f7-rtring-ramws-retry-and-release/a1`, created from the observed commit; the initial branch ref was read back and matched it.
- The connector exposed explicit-ref file reads, branch creation from a SHA/ref, per-file create/update with an explicit branch, and pull-request creation before any remote write.

The task card `.wavemind/bridge/inbox/chatgpt/fx2-f7-rtring-ramws-retry-and-release/a1/task.md` and metadata `task.json` were read first using `github_fetch_file` with `ref="bridge/integration"`. Every bound source below was then read with the same explicit ref. The integration ref was resolved before the task/source reads and checked again afterward; it was unchanged. The production files used base64 retrieval and exact byte decoding. Git blob hashes were recomputed for every fetched bound file and matched the connector's returned blob SHA before local use.

The card and metadata name source commit `0982a56086f33a9b1e36fa5c7baef5bac49f5ef3`. This differs from the observed current ref. Following the user's higher-priority instruction, this work uses the resolved `bridge/integration` commit `f4cf3965493a052afbb7b704f94e531c98b84d30`; the older value is not substituted into source evidence.

| Bound source read at explicit `bridge/integration` | Verified Git blob SHA |
| --- | --- |
| `vadapt/rtring.py` | `6ec5f595818325139799fcf2b0ac5d5d53c05cc5` |
| `vadapt/ramws.py` | `1e703d2fbe0abf4c7049f9c7fbc0f70a39521e09` |
| `tests/test_adv_rtring_stale_seq.py` | `3da89cbe9cecbaa225530f8f431c6052f0f3395e` |
| `tests/test_jq1_a3_ramws_special_nodes.py` | `0bfeee23b3e2a4896a7ae5b3ad6ac3b69986e7a5` |
| `tests/test_rt1_ring.py` | `966d729f39a40a5e6aae208b3d4b33818ce4af1f` |
| `tests/test_rtring_props.py` | `ecc1884f0a60ea5464ed7433c89ab248d526fec7` |
| `tests/test_ramws.py` | `7dc34f822eeb5678216d7b7d1cd4f3b6fb05f78a` |
| `tests/test_ramws_helpers_unit.py` | `5d86ae398ecb9af681ef45e1d3d634744a67c975` |
| `tests/test_ramws_share.py` | `5857ad6864d7f8f996c49317fb9667d59692ff50` |
| `tests/test_adv_ramws_escape.py` | `d61481ecd9cbd8136126b6b25e9a0a21521d42be` |
| `tests/test_jq1_a3_ramws_janitor_quota_edges.py` | `74b8c8b558e9a25c02c509dfb5812af35a060521` |
| `tests/test_jq1_a3_ramws_share_and_disk_guards.py` | `022829bb06d232b5c1fd9913379306e9a3e44023` |
| `docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md` | `9be91946f6f20537cb8f5d80691d0757302232ae` |

The package support files `tests/__init__.py` (empty blob `e69de29bb2d1d6434b8b29ae775ad8c2e48c5391`) and `vadapt/__init__.py` (blob `5d8a2a3c0d1818005d600b629a0b87adffbe65c9`) were additionally read at explicit `bridge/integration` to execute the gate locally. Neither was modified. No default-branch source read was used.

## Evidence answers

The values below are derived only from the bound source bytes at the observed integration ref, before edits. Leading spaces in the quoted lines are significant; the line terminators are excluded.

- E0 / request_index 0 / SHA-256 of `vadapt/rtring.py`: `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`.
- E1 / request_index 1 / SHA-256 of `vadapt/ramws.py`: `46d8e3060b0414f31aad06ce39d922c64f3f7f0f19d9a4b651b2d8fe5db59a17`.

E2 / request_index 2 / verbatim `vadapt/rtring.py:241`:

```text
    def _try(self, r, retries):
```

E3 / request_index 3 / verbatim `vadapt/ramws.py:182`:

```text
    def release(self, p):
```

## Changes

Exactly seven paths form the collection scope, with one per-file commit on the explicit task branch:

| Path | Change and purpose |
| --- | --- |
| `vadapt/rtring.py` | Add a `(seq, render_index)` confirmation in `_try` after the existing second sequence comparison and before a mismatched-index verdict. An incoherent confirmation retries within the unchanged budget. The requested-frame, CRC, zero-copy, writer and counter logic remain unchanged. |
| `vadapt/ramws.py` | Classify the terminal release node using `lstat`. Missing targets return zero; directories retain recursive removal; all nondirectories use their own allocated blocks and `unlink`, without opening or following them. Credit follows successful deletion only. |
| `tests/test_adv_rtring_stale_seq.py` | Repair both stale-sequence observation fixtures, retain actual mmap buffers, and promote only the two named stale pins after substantive before/after runs. Add tiny verified-RAM controls for coherent classifications, retry budgets/recovery, CRC, zero-copy/read-only views, validity, counters and live-view quota retention. |
| `tests/test_jq1_a3_ramws_special_nodes.py` | Promote the named FIFO pin after the original assertion passes. Require child assertion completion, remove the queue-empty false-pass path, and add no-open/no-follow, positive block accounting, idempotence, sentinel and unlink-failure controls. Use inert metadata in RAM. |
| `docs/spec/fx2_f7_rtring_ramws_note.md` | Record source/candidate coordinates, invariants, fixture correction, VM measurements, unchanged interfaces, and limits. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f7-rtring-ramws-retry-and-release/a1/report.md` | Preserve source binding, exact answers, changes, observed failures/pass output, and limitations in this report. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f7-rtring-ramws-retry-and-release/a1/result.json` | Supply the exact requested one-line result schema, identifiers, nonce, evidence answers and all seven artifact paths with null SHA-256 fields. |

Production source coordinates and corresponding candidate coordinates are in the owned design note. The source ring change is limited to the mismatched-index branch at `vadapt/rtring.py:252-255` (candidate `252-260`). The source release dispatch at `vadapt/ramws.py:193-200` becomes candidate `193-205`. Independent review of both production diffs and owned fixtures found no blocking findings.

The source absent pin did not exercise the advertised mismatch: requested index and observed index were both 1, and its proxy was not a buffer. Its unrelated `TypeError` is preserved below. The repaired absent pin requests 3 while the same slot contains in-flight index 1. Repaired pins were first run against original production and failed with the intended `lapped`/`absent` versus `torn` assertions, then passed against the fix before promotion.

## Test output observed

All durations in this section are **VM unittest durations**, not host measurements or performance acceptance. Environment observed: Python 3.12.14, NumPy 2.3.5, Linux x86_64. Tests use tiny RAM frame rings or inert filesystem metadata, require no services, and do not write persistent frame files.

| Stage | Result | Duration |
| --- | --- | --- |
| Original exact replacement gate | 57 tests; OK with 3 expected failures; exit 0 | VM 0.104 s |
| Original named ring pins, expectation disabled in memory | 1 failure and 1 TypeError error; wrapper shell exit 0 was masked by a trailing `cat`, not a passing test result | VM 0.002 s |
| Repaired named ring pins against original production | 2 intended assertion failures; Python exit 1 | VM 0.006 s |
| Repaired named ring pins after fix and before promotion | 2 passed; exit 0 | VM 0.006 s |
| Original named FIFO pin against original production, expectation disabled in memory | 1 assertion failure: FIFO remained | VM 0.024 s |
| Same original FIFO assertion after fix and before promotion | 1 passed | VM 0.021 s |
| Final ring module | 12 passed; exit 0 | VM 0.024 s |
| Final special-node module | 6 passed; exit 0 | VM 0.038 s |
| Combined exact replacement gate | 68 passed; exit 0; no skips or expected failures | VM 0.109 s |

The baseline and combined replacement gate used this invocation verbatim:

```sh
python3 -m unittest tests.test_adv_rtring_stale_seq tests.test_jq1_a3_ramws_special_nodes tests.test_rtring_props tests.test_ramws_helpers_unit tests.test_adv_ramws_escape tests.test_jq1_a3_ramws_janitor_quota_edges tests.test_jq1_a3_ramws_share_and_disk_guards
```

The focused final module commands were:

```sh
python3 -m unittest -v tests.test_adv_rtring_stale_seq
python3 -B -m unittest -v tests.test_jq1_a3_ramws_special_nodes
```

The original-pin and pre-promotion checks used in-memory unittest runners for the exact named methods, disabling only their expectation attributes for those checks. The retained logs below are the observed output, including failures. Paths and line numbers in baseline tracebacks refer to the files as they existed during that run, before the later fixture changes.

### VM: original exact replacement gate

```text
xxdrop render_index 0 (torn)
.ring closed with live numpy views; unmap deferred to GC
...x........ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
..........................................
----------------------------------------------------------------------
Ran 57 tests in 0.104s

OK (expected failures=3)
```

### VM: original named ring pins without expectation masking

```text
test_f02_stale_second_seq_load_reordering_lapped (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_lapped)
F-02: reader fence defect on aarch64 causes new render_index > r with stale seq to return lapped without retry. ... FAIL
test_f02_stale_second_seq_load_reordering_absent (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_absent)
F-02: reader fence defect on aarch64 causes render_index < r with stale seq to return absent without retry. ... ERROR

======================================================================
ERROR: test_f02_stale_second_seq_load_reordering_absent (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_absent)
F-02: reader fence defect on aarch64 causes render_index < r with stale seq to return absent without retry.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/96ca7d73894a/vision-engine/tests/test_adv_rtring_stale_seq.py", line 133, in test_f02_stale_second_seq_load_reordering_absent
    f, status = rd._try(1, retries=4)
                ^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/96ca7d73894a/vision-engine/vadapt/rtring.py", line 256, in _try
    v = np.frombuffer(self._mm, dtype=np.uint8, count=self.slot_bytes,
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: a bytes-like object is required, not 'StaleSeqView'

======================================================================
FAIL: test_f02_stale_second_seq_load_reordering_lapped (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_lapped)
F-02: reader fence defect on aarch64 causes new render_index > r with stale seq to return lapped without retry.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/96ca7d73894a/vision-engine/tests/test_adv_rtring_stale_seq.py", line 111, in test_f02_stale_second_seq_load_reordering_lapped
    self.assertGreater(view.seq_read_count, 2)
AssertionError: 2 not greater than 2

----------------------------------------------------------------------
Ran 2 tests in 0.002s

FAILED (failures=1, errors=1)
VM original pins; failures=1 errors=1
```

### VM: repaired ring pins against original production

```text
test_f02_stale_second_seq_load_reordering_lapped (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_lapped)
Two stale scalar seq loads cannot justify an incoherent ri > r. ... FAIL
test_f02_stale_second_seq_load_reordering_absent (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_absent)
Use an actual ri < r mismatch, not a non-buffer proxy TypeError. ... FAIL

======================================================================
FAIL: test_f02_stale_second_seq_load_reordering_lapped (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_lapped)
Two stale scalar seq loads cannot justify an incoherent ri > r.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/96ca7d73894a/vision-engine/tests/test_adv_rtring_stale_seq.py", line 100, in test_f02_stale_second_seq_load_reordering_lapped
    self.assertEqual(status, "torn")
AssertionError: 'lapped' != 'torn'
- lapped
+ torn


======================================================================
FAIL: test_f02_stale_second_seq_load_reordering_absent (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_absent)
Use an actual ri < r mismatch, not a non-buffer proxy TypeError.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/96ca7d73894a/vision-engine/tests/test_adv_rtring_stale_seq.py", line 113, in test_f02_stale_second_seq_load_reordering_absent
    self.assertEqual(status, "torn")
AssertionError: 'absent' != 'torn'
- absent
+ torn


----------------------------------------------------------------------
Ran 2 tests in 0.006s

FAILED (failures=2)
VM repaired fixtures before production change; failures=2 errors=0
```

### VM: repaired ring pins after fix, before promotion

```text
test_f02_stale_second_seq_load_reordering_lapped (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_lapped)
Two stale scalar seq loads cannot justify an incoherent ri > r. ... ok
test_f02_stale_second_seq_load_reordering_absent (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_absent)
Use an actual ri < r mismatch, not a non-buffer proxy TypeError. ... ok

----------------------------------------------------------------------
Ran 2 tests in 0.006s

OK
VM repaired fixtures after production change; failures=0 errors=0
```

### VM: original FIFO assertion against original production

```text
VM baseline; FIFO expectedFailure disabled in memory only
test_release_fifo_special_node_removal_defect (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_release_fifo_special_node_removal_defect) ... FAIL

======================================================================
FAIL: test_release_fifo_special_node_removal_defect (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_release_fifo_special_node_removal_defect)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/96ca7d73894a/vision-engine/tests/test_jq1_a3_ramws_special_nodes.py", line 121, in test_release_fifo_special_node_removal_defect
    _run_in_child_with_timeout(_target, timeout=5.0)
  File "/workspace/scratch/96ca7d73894a/vision-engine/tests/test_jq1_a3_ramws_special_nodes.py", line 51, in _run_in_child_with_timeout
    raise val
AssertionError: True is not false : B12/B13-FIFO: release failed to remove FIFO node

----------------------------------------------------------------------
Ran 1 test in 0.024s

FAILED (failures=1)
```

### VM: original FIFO assertion after fix, before promotion

```text
VM fixed production; original FIFO expectedFailure disabled in memory only
test_release_fifo_special_node_removal_defect (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_release_fifo_special_node_removal_defect) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.021s

OK
```

### VM: final owned ring tests

```text
test_changed_index_observation_retries_and_recovers_frame (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_changed_index_observation_retries_and_recovers_frame) ... ok
test_coherent_empty_and_skipped_publication_are_absent (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_coherent_empty_and_skipped_publication_are_absent) ... ok
test_coherent_lapped_and_absent_keep_classification_and_counters (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_coherent_lapped_and_absent_keep_classification_and_counters) ... ok
test_f02_stale_second_seq_load_reordering_absent (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_absent)
Use an actual ri < r mismatch, not a non-buffer proxy TypeError. ... ok
test_f02_stale_second_seq_load_reordering_lapped (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_f02_stale_second_seq_load_reordering_lapped)
Two stale scalar seq loads cannot justify an incoherent ri > r. ... ok
test_guarantee_crc_mismatch_never_returned_as_frame (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_guarantee_crc_mismatch_never_returned_as_frame) ... drop render_index 0 (torn)
ok
test_guarantee_frame_valid_turns_false_after_later_commit (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_guarantee_frame_valid_turns_false_after_later_commit) ... ok
test_live_writer_view_keeps_reservation_until_released (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_live_writer_view_keeps_reservation_until_released) ... ring closed with live numpy views; file and quota kept until they drop
ok
test_matching_index_sequence_change_retries_then_succeeds (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_matching_index_sequence_change_retries_then_succeeds) ... ok
test_odd_and_zero_budget_never_extend_attempts (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_odd_and_zero_budget_never_extend_attempts) ... drop render_index 0 (torn)
ok
test_poll_order_lapped_and_absent_accounting (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_poll_order_lapped_and_absent_accounting) ... ok
test_stale_paired_confirmation_consumes_existing_attempt_budget (tests.test_adv_rtring_stale_seq.TestAdvRtringStaleSeq.test_stale_paired_confirmation_consumes_existing_attempt_budget) ... ok

----------------------------------------------------------------------
Ran 12 tests in 0.024s

OK
```

### VM: final owned workspace tests

```text
VM focused workspace verification
Command: python3 -B -m unittest -v tests.test_jq1_a3_ramws_special_nodes
test_keep_frames_run_id_escape (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_keep_frames_run_id_escape) ... ok
test_keep_frames_special_nodes (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_keep_frames_special_nodes) ... ok
test_release_fifo_special_node_removal_defect (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_release_fifo_special_node_removal_defect) ... ok
test_release_regular_metadata_and_directory_accounting (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_release_regular_metadata_and_directory_accounting) ... ok
test_release_terminal_symlinks_never_follows_targets (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_release_terminal_symlinks_never_follows_targets) ... ok
test_release_unlink_failure_keeps_accounting_and_node (tests.test_jq1_a3_ramws_special_nodes.TestRamwsSpecialNodes.test_release_unlink_failure_keeps_accounting_and_node) ... ok

----------------------------------------------------------------------
Ran 6 tests in 0.038s

OK

Exit code: 0
```

### VM: final combined replacement gate

```text
.....drop render_index 0 (torn)
..ring closed with live numpy views; file and quota kept until they drop
..drop render_index 0 (torn)
.................ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
..........................................
----------------------------------------------------------------------
Ran 68 tests in 0.109s

OK
```

The final gate's torn-drop logs correspond to explicit refusal controls. The live-view warning is intentional in the new quota-retention control and is also emitted by the unchanged property suite. These warnings are retained as observed; they are not suppressed or represented as failures.

## Limitations

- This is Python observation-model evidence only. The adjacent `_QQ` read is neither an atomic hardware snapshot nor an acquire/release fence. Repeated internally coherent stale observations are not distinguishable by the model. No native/ARM memory-ordering guarantee is claimed.
- The ring's requested-frame/CRC path and existing `verify=False` opt-out are unchanged. This task does not certify additional concurrency guarantees for that path.
- Release retains existing path-based parent canonicalization and containment checks. No descriptor-anchored protection against arbitrary concurrent parent-directory replacement was introduced or certified.
- Actual filesystem controls cover FIFOs, file/directory/broken symlinks, regular inert metadata and directories. The common nondirectory branch covers sockets/devices by code inspection; no service/socket or device-node fixture was run.
- The full `tests.test_rt1_ring` benchmark and full `tests.test_ramws` battery were not executed, as instructed. Those are separate host checks requiring resources or persistent copies. `tests.test_ramws_share` was read but not run; the replacement gate's `tests.test_jq1_a3_ramws_share_and_disk_guards` did run.
- No independently owned later Jules files, shared protocol/state, inboxes, other outboxes, default branch or integration branch files are in the write scope. No merge or protection change is part of this task.
- The PR is collection, not acceptance. Host gates and orchestrator checks remain separate.

## ABSENT

- No requested source evidence answer is ABSENT: all four were computed from verified bound bytes.
- Native/ARM acquire-release correctness, hardware stress results, and host benchmark/performance acceptance are ABSENT.
- Full host `test_rt1_ring`, full host `test_ramws` and separate `test_ramws_share` execution evidence are ABSENT in this worker.
- Device-node/socket runtime validation and arbitrary concurrent path-swap hardening evidence are ABSENT.
- Orchestrator acceptance is ABSENT; this worker supplies readiness for collection only.
