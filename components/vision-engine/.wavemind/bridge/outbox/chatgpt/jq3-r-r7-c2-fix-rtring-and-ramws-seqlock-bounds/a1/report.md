# Builder report: jq3-r-r7-c2-fix-rtring-and-ramws-seqlock-bounds / a1

## Source evidence

PROMPT-ID jq3-r-r7-c2-fix-rtring-and-ramws-seqlock-bounds a1 5096895307c2cd2d

Repository: `oguirado/vision-engine`. Every connector file read explicitly used `bridge/integration`. The ref resolved to `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b` and remained at that commit immediately before the final VM gate. The branch is `bridge/jq3-r-r7-c2-fix-rtring-and-ramws-seqlock-bounds/a1`, based on that observed commit. Source mode: `mcp`.

Before repository writes, the connector exposed explicit-ref file reads, branch creation from a commit, per-file writes to an explicit branch, and pull-request creation. The task card and metadata were read first. Their objective and owned-path boundaries agree with the attachment; the metadata dispatch SHA `5238f83d9b5b3b73b771baf58a4603f511bb50ed` is historical, while the requested current ref resolves as recorded above.

Retrieved base64 source bytes were decoded locally and verified against each Git blob SHA before testing. The VM used those actual source/dependency files, with no substitute production modules. The bound files and additional dependency/fixture reads were:

| Path read at explicit ref | Git blob SHA |
| --- | --- |
| `vadapt/rtring.py` | `1ab4c6f158bf5a216bfe25705ada75bf2eea1550` |
| `vadapt/ramws.py` | `fc04e3a94a2e1666766b813db50e0d26304bd48c` |
| `tests/test_ramws.py` | `7dc34f822eeb5678216d7b7d1cd4f3b6fb05f78a` |
| `vadapt/window_stream_bank.py` | `2e7f7f06264c57480605041c93c9a562fefd2734` |
| `vadapt/multi_x11_ramcap.py` | `ab59f0a455a939328df5c771f5a398939d089e5c` |
| `tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py` | `95675da68a071df31aa191410a24eb6f25a2370c` |
| `tests/test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.py` | `97f28b39ce6b084ad923a9ba2dc7fea0a39c935d` |
| `tests/test_jq2a_m4_j6_stream_bank_canonical_lock_order.py` | `99a1ab2eb3192dde8a624a7515964c5ebc19e2f0` |
| `tests/test_jq2a_m4_j4_zero_torn_concurrent_window_reads.py` | `455c152945a325126ca638d9c7f9180dfdefa31e` |
| `tests/test_jq2a_m4_c1_stream_bank_implementation.py` | `95af395c4a57ffb076982e18589b80115e10e098` |
| `tests/test_jq2a_m4_c2_ram_capture_implementation.py` | `1cfc503735907334188253c13f39118040923050` |
| `vadapt/__init__.py` | `5d8a2a3c0d1818005d600b629a0b87adffbe65c9` |
| `tests/__init__.py` | `e69de29bb2d1d6434b8b29ae775ad8c2e48c5391` |
| `vadapt/xfb.py` | `b8a92fc11ab27489bcd51447dc96a33c791613c6` |

Task card blob: `c928305ef0bb02eba1108591bf41f0971b768c52`. Task metadata blob: `ae34597aaf501961a79a7c828ea093a0278fdc14`. Protected production sources, both C1/C2 reference fixtures, and `tests/test_ramws.py` remained byte-identical to the retrieved snapshot.

## Evidence answers

- E0 (`request_index: 0`): `09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559`
- E1 (`request_index: 1`), exact line 103 without its line terminator:

```python
    return (t - f) * 1024
```

## Changes

| Changed path | Why |
| --- | --- |
| `tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py` | Lifecycle constructor/import/hook/refusal fixtures, physical-byte quota boundary, canonical guard, deterministic zero-ledger cleanup. |
| `tests/test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.py` | Trusted Xvfb source registration, owned CRC rings, supported identity, exact bounds/seqlock refusal, valid-geometry transactional quota fixture. |
| `tests/test_jq2a_m4_j4_zero_torn_concurrent_window_reads.py` | Real stream records and one-phase hooks; explicit owned ring sequence mutations; exact quota accounting and bounded retry assertions. |
| `tests/test_jq2a_m4_j6_stream_bank_canonical_lock_order.py` | Real strict constructors, raising canonical guard, exact ring/shared quotas, epoch zero, hook arity, bounded thread joins and propagated exceptions. |
| `tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py` | Six-test focused gate runs every original affected method by exact ID and embeds two qualified-AST ramws mutation contrasts. |
| `docs/spec/jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.md` | Concrete defects, original file/method/helper digests, pre-edit outcomes/decorators, coverage comparison, repair boundary, verification and mutation evidence. |
| `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c2-fix-rtring-and-ramws-seqlock-bounds/a1/report.md` | Source evidence, exact answers, changes, observed outputs and limitations. |
| `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c2-fix-rtring-and-ramws-seqlock-bounds/a1/result.json` | Required one-line bridge-result-v1 envelope, exact identifiers, nonce, answers, and eight artifact paths with null hashes. |

All original method IDs remain. Shared fixture changes are covered by all 30 exact IDs; no protected failure was removed, decorated, or made passing through a permissive constructor. The AST comparison includes every changed original method/helper and removed fallback scaffold.

## Test output observed

### Original-method baselines, before editing

| Family | PASS | ERROR | FAILURE | Skips / expected failures / unexpected successes |
| --- | ---: | ---: | ---: | --- |
| J1 | 0 | 6 | 0 | 0 / 0 / 0 |
| J2 | 0 | 5 | 0 | 0 / 0 / 0 |
| J4 | 5 | 2 | 1 | 0 / 0 / 0 |
| J6 | 6 | 5 | 0 | 0 / 0 / 0 |

Every exact ID, original digest and baseline error/failure is recorded in `docs/spec/jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.md`. After repair, the individual family runs observed J1+J4: 14 tests in 0.026s, OK; J2: 5 tests in 0.018s, OK; J6: 11 tests in 0.117s, OK. These times are VM-only.

### New regression gate on the original snapshot

The new gate alone was overlaid on the preserved original source snapshot. Command: `python3 -m unittest tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds`. Observed exit code 1, six outer tests, 23 failures: 19 original failing/error results and four aggregate family-completion failures. Both mutation contrasts already passed on the real baseline. Full observed failure output follows.

<details>
<summary>Full observed pre-repair gate output</summary>

```text
..FFFFFFFFFFFFFFFFFFFFFFF
======================================================================
FAIL: test_repaired_concurrent_read_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_concurrent_read_original_methods) (original_method='tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_gate_g_m4_4_step_hook_torn_frame_detected_and_dropped')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j4_zero_torn_concurr[839 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads testMethod=test_gate_g_m4_4_step_hook_torn_frame_detected_and_dropped>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j4_zero_torn_concurrent_window_reads.py", line 216, in test_gate_g_m4_4_step_hook_torn_frame_detected_and_dropped\n    result = bank.read(token, step_hook=corrupting_hook)\n             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 402, in read\n    hook("before_copy")  # never under the metadata lock\n    ^^^^^^^^^^^^^^^^^^^\nTypeError: TestZeroTornConcurrentWindowReads.test_gate_g_m4_4_step_hook_torn_frame_detected_and_dropped.<locals>.corrupting_hook() missing 2 required positional arguments: \'token\' and \'slot_idx\'\n')

Diff is 985 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_gate_g_m4_4_step_hook_torn_frame_detected_and_dropped: errors

======================================================================
FAIL: test_repaired_concurrent_read_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_concurrent_read_original_methods) (original_method='tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_2_transactional_quota_admission_exact_accounting')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j4_zero_torn_concurr[588 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads testMethod=test_inv_m4_2_transactional_quota_admission_exact_accounting>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j4_zero_torn_concurrent_window_reads.py", line 275, in test_inv_m4_2_transactional_quota_admission_exact_accounting\n    with self.assertRaises((ValueError, RuntimeError, MemoryError)):\n         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\nAssertionError: (<class \'ValueError\'>, <class \'RuntimeError\'>, <class \'MemoryError\'>) not raised\n')

Diff is 690 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_2_transactional_quota_admission_exact_accounting: failures

======================================================================
FAIL: test_repaired_concurrent_read_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_concurrent_read_original_methods) (original_method='tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_3_bounded_retries_yield_explicit_drops_no_sleep')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j4_zero_torn_concurr[849 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads testMethod=test_inv_m4_3_bounded_retries_yield_explicit_drops_no_sleep>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j4_zero_torn_concurrent_window_reads.py", line 303, in test_inv_m4_3_bounded_retries_yield_explicit_drops_no_sleep\n    res = bank.read(token, step_hook=infinite_lapped_hook)\n          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 402, in read\n    hook("before_copy")  # never under the metadata lock\n    ^^^^^^^^^^^^^^^^^^^\nTypeError: TestZeroTornConcurrentWindowReads.test_inv_m4_3_bounded_retries_yield_explicit_drops_no_sleep.<locals>.infinite_lapped_hook() missing 2 required positional arguments: \'tok\' and \'slot_idx\'\n')

Diff is 995 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_3_bounded_retries_yield_explicit_drops_no_sleep: errors

======================================================================
FAIL: test_repaired_concurrent_read_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_concurrent_read_original_methods)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 157, in test_repaired_concurrent_read_original_methods
    self._run_original_family("tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads")
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 145, in _run_original_family
    self.assertEqual(completed, list(_exact_ids(module_name)))
AssertionError: Lists differ: ['tes[229 chars]test_inv_m4_1_separate_single_writer_rings_and[438 chars]ity'] != ['tes[229 chars]test_gate_g_m4_4_step_hook_torn_frame_detected[897 chars]ity']

First differing element 1:
'test[86 chars]test_inv_m4_1_separate_single_writer_rings_and_supported_kinds'
'test[86 chars]test_gate_g_m4_4_step_hook_torn_frame_detected_and_dropped'

Second list contains 3 additional elements.
First extra element 5:
'tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_3_bounded_retries_yield_explicit_drops_no_sleep'

Diff is 1206 characters long. Set self.maxDiff to None to see it.

======================================================================
FAIL: test_repaired_crop_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_crop_original_methods) (original_method='tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_valid_crop_byte_exact_per_window_signatures')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j2_multi_x11_per_win[684 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock testMethod=test_valid_crop_byte_exact_per_window_signatures>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.py", line 237, in test_valid_crop_byte_exact_per_window_signatures\n    results = capture_many([spec1, spec2], source=source)\n              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/multi_x11_ramcap.py", line 397, in capture_many\n    raise TypeError("source must expose trusted resolve(handle)")\nTypeError: source must expose trusted resolve(handle)\n')

Diff is 813 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_valid_crop_byte_exact_per_window_signatures: errors

======================================================================
FAIL: test_repaired_crop_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_crop_original_methods) (original_method='tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_negative_and_overflowing_crop_bounds_refused')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j2_multi_x11_per_win[696 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock testMethod=test_negative_and_overflowing_crop_bounds_refused>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.py", line 280, in test_negative_and_overflowing_crop_bounds_refused\n    results = capture_many(out_of_bounds_specs, source=source)\n              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/multi_x11_ramcap.py", line 397, in capture_many\n    raise TypeError("source must expose trusted resolve(handle)")\nTypeError: source must expose trusted resolve(handle)\n')

Diff is 825 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_negative_and_overflowing_crop_bounds_refused: errors

======================================================================
FAIL: test_repaired_crop_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_crop_original_methods) (original_method='tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_odd_and_changing_seqlock_sequence_refused')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j2_multi_x11_per_win[672 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock testMethod=test_odd_and_changing_seqlock_sequence_refused>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.py", line 300, in test_odd_and_changing_seqlock_sequence_refused\n    results = capture_many([odd_spec], source=source)\n              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/multi_x11_ramcap.py", line 397, in capture_many\n    raise TypeError("source must expose trusted resolve(handle)")\nTypeError: source must expose trusted resolve(handle)\n')

Diff is 801 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_odd_and_changing_seqlock_sequence_refused: errors

======================================================================
FAIL: test_repaired_crop_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_crop_original_methods) (original_method='tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_unsupported_source_mode_and_target_kinds_refused')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j2_multi_x11_per_win[840 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock testMethod=test_unsupported_source_mode_and_target_kinds_refused>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.py", line 314, in test_unsupported_source_mode_and_target_kinds_refused\n    unsupported_h = Handle(kind="unsupported_directx", canonical_id="win_dx", generation=1)\n                    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "<string>", line 6, in __init__\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 51, in __post_init__\n    raise StreamError("unsupported target kind or empty canonical_id")\nvadapt.window_stream_bank.StreamError: unsupported target kind or empty canonical_id\n')

Diff is 997 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_unsupported_source_mode_and_target_kinds_refused: errors

======================================================================
FAIL: test_repaired_crop_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_crop_original_methods) (original_method='tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_quota_admission_transactional_rollback')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j2_multi_x11_per_win[674 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock testMethod=test_quota_admission_transactional_rollback>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.py", line 339, in test_quota_admission_transactional_rollback\n    results = capture_many([spec1, spec2], source=source)\n              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/multi_x11_ramcap.py", line 397, in capture_many\n    raise TypeError("source must expose trusted resolve(handle)")\nTypeError: source must expose trusted resolve(handle)\n')

Diff is 803 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_quota_admission_transactional_rollback: errors

======================================================================
FAIL: test_repaired_crop_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_crop_original_methods)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 154, in test_repaired_crop_original_methods
    self._run_original_family("tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock")
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 145, in _run_original_family
    self.assertEqual(completed, list(_exact_ids(module_name)))
AssertionError: Lists differ: [] != ['tests.test_jq2a_m4_j2_multi_x11_per_wind[732 chars]ack']

Second list contains 5 additional elements.
First extra element 0:
'tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_valid_crop_byte_exact_per_window_signatures'

Diff is 799 characters long. Set self.maxDiff to None to see it.

======================================================================
FAIL: test_repaired_lifecycle_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lifecycle_original_methods) (original_method='tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_identical_geometry_different_handles_separate_rings')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j1_window_stream_ban[718 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle testMethod=test_identical_geometry_different_handles_separate_rings>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 73, in test_identical_geometry_different_handles_separate_rings\n    symbols = _import_owner()\n              ^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 25, in _import_owner\n    from vadapt.window_stream_bank import (\nImportError: cannot import name \'TargetRecord\' from \'vadapt.window_stream_bank\' (/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py)\n')

Diff is 857 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_identical_geometry_different_handles_separate_rings: errors

======================================================================
FAIL: test_repaired_lifecycle_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lifecycle_original_methods) (original_method='tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_close_and_respawn_target_and_resize_sibling')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j1_window_stream_ban[703 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle testMethod=test_close_and_respawn_target_and_resize_sibling>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 111, in test_close_and_respawn_target_and_resize_sibling\n    symbols = _import_owner()\n              ^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 25, in _import_owner\n    from vadapt.window_stream_bank import (\nImportError: cannot import name \'TargetRecord\' from \'vadapt.window_stream_bank\' (/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py)\n')

Diff is 842 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_close_and_respawn_target_and_resize_sibling: errors

======================================================================
FAIL: test_repaired_lifecycle_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lifecycle_original_methods) (original_method='tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_gate_g_m4_1_closed_incarnation_negative_mutant_vs_positive_control')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j1_window_stream_ban[749 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle testMethod=test_gate_g_m4_1_closed_incarnation_negative_mutant_vs_positive_control>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 175, in test_gate_g_m4_1_closed_incarnation_negative_mutant_vs_positive_control\n    symbols = _import_owner()\n              ^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 25, in _import_owner\n    from vadapt.window_stream_bank import (\nImportError: cannot import name \'TargetRecord\' from \'vadapt.window_stream_bank\' (/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py)\n')

Diff is 895 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_gate_g_m4_1_closed_incarnation_negative_mutant_vs_positive_control: errors

======================================================================
FAIL: test_repaired_lifecycle_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lifecycle_original_methods) (original_method='tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_transactional_quota_admission_and_rollback')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j1_window_stream_ban[701 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle testMethod=test_transactional_quota_admission_and_rollback>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 222, in test_transactional_quota_admission_and_rollback\n    symbols = _import_owner()\n              ^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 25, in _import_owner\n    from vadapt.window_stream_bank import (\nImportError: cannot import name \'TargetRecord\' from \'vadapt.window_stream_bank\' (/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py)\n')

Diff is 840 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_transactional_quota_admission_and_rollback: errors

======================================================================
FAIL: test_repaired_lifecycle_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lifecycle_original_methods) (original_method='tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_canonical_handle_ordering_for_multi_stream_lock')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j1_window_stream_ban[711 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle testMethod=test_canonical_handle_ordering_for_multi_stream_lock>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 251, in test_canonical_handle_ordering_for_multi_stream_lock\n    symbols = _import_owner()\n              ^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 25, in _import_owner\n    from vadapt.window_stream_bank import (\nImportError: cannot import name \'TargetRecord\' from \'vadapt.window_stream_bank\' (/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py)\n')

Diff is 850 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_canonical_handle_ordering_for_multi_stream_lock: errors

======================================================================
FAIL: test_repaired_lifecycle_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lifecycle_original_methods) (original_method='tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_step_hook_invocation_and_copy_revalidation')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j1_window_stream_ban[701 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle testMethod=test_step_hook_invocation_and_copy_revalidation>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 268, in test_step_hook_invocation_and_copy_revalidation\n    symbols = _import_owner()\n              ^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py", line 25, in _import_owner\n    from vadapt.window_stream_bank import (\nImportError: cannot import name \'TargetRecord\' from \'vadapt.window_stream_bank\' (/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py)\n')

Diff is 840 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_step_hook_invocation_and_copy_revalidation: errors

======================================================================
FAIL: test_repaired_lifecycle_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lifecycle_original_methods)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 151, in test_repaired_lifecycle_original_methods
    self._run_original_family("tests.test_jq2a_m4_j1_window_stream_bank_lifecycle")
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 145, in _run_original_family
    self.assertEqual(completed, list(_exact_ids(module_name)))
AssertionError: Lists differ: [] != ['tests.test_jq2a_m4_j1_window_stream_bank[784 chars]ion']

Second list contains 6 additional elements.
First extra element 0:
'tests.test_jq2a_m4_j1_window_stream_bank_lifecycle.TestWindowStreamBankLifecycle.test_identical_geometry_different_handles_separate_rings'

Diff is 854 characters long. Set self.maxDiff to None to see it.

======================================================================
FAIL: test_repaired_lock_order_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lock_order_original_methods) (original_method='tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_check_lock_order_predicate')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j6_stream_bank_canon[663 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance testMethod=test_prod_check_lock_order_predicate>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j6_stream_bank_canonical_lock_order.py", line 455, in test_prod_check_lock_order_predicate\n    self.assertFalse(check_fn([h2, h1]))\n                     ^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 124, in check_lock_order\n    raise StreamError("stream handles must be unique and in canonical order")\nvadapt.window_stream_bank.StreamError: stream handles must be unique and in canonical order\n')

Diff is 806 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_check_lock_order_predicate: errors

======================================================================
FAIL: test_repaired_lock_order_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lock_order_original_methods) (original_method='tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_stream_bank_group_operations_lock_order')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j6_stream_bank_canon[1039 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance testMethod=test_prod_stream_bank_group_operations_lock_order>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j6_stream_bank_canonical_lock_order.py", line 466, in test_prod_stream_bank_group_operations_lock_order\n    tok1 = bank.open(h1, spec)\n           ^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 304, in open\n    return self.open_many(((handle, spec),))[0]\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 311, in open_many\n    charges = [self._validate_spec(s) for _, s in pairs]\n               ^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 208, in _validate_spec\n    raise QuotaError("ring_bytes exceeds StreamSpec.quota_bytes")\nvadapt.window_stream_bank.QuotaError: ring_bytes exceeds StreamSpec.quota_bytes\n')

Diff is 1245 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_stream_bank_group_operations_lock_order: errors

======================================================================
FAIL: test_repaired_lock_order_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lock_order_original_methods) (original_method='tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_step_hook_invocation_before_and_after_copy')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j6_stream_bank_canon[1041 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance testMethod=test_prod_step_hook_invocation_before_and_after_copy>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j6_stream_bank_canonical_lock_order.py", line 483, in test_prod_step_hook_invocation_before_and_after_copy\n    tok = bank.open(h, spec)\n          ^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 304, in open\n    return self.open_many(((handle, spec),))[0]\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 311, in open_many\n    charges = [self._validate_spec(s) for _, s in pairs]\n               ^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 208, in _validate_spec\n    raise QuotaError("ring_bytes exceeds StreamSpec.quota_bytes")\nvadapt.window_stream_bank.QuotaError: ring_bytes exceeds StreamSpec.quota_bytes\n')

Diff is 1247 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_step_hook_invocation_before_and_after_copy: errors

======================================================================
FAIL: test_repaired_lock_order_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lock_order_original_methods) (original_method='tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_resize_epoch_advancement_and_stale_token_rejection')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j6_stream_bank_canon[1061 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance testMethod=test_prod_resize_epoch_advancement_and_stale_token_rejection>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j6_stream_bank_canonical_lock_order.py", line 502, in test_prod_resize_epoch_advancement_and_stale_token_rejection\n    tok1 = bank.open(h, spec1)\n           ^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 304, in open\n    return self.open_many(((handle, spec),))[0]\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 311, in open_many\n    charges = [self._validate_spec(s) for _, s in pairs]\n               ^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 208, in _validate_spec\n    raise QuotaError("ring_bytes exceeds StreamSpec.quota_bytes")\nvadapt.window_stream_bank.QuotaError: ring_bytes exceeds StreamSpec.quota_bytes\n')

Diff is 1267 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_resize_epoch_advancement_and_stale_token_rejection: errors

======================================================================
FAIL: test_repaired_lock_order_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lock_order_original_methods) (original_method='tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_no_actor_or_focus_locks_acquired')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 137, in _run_original_family
    self.assertEqual(getattr(inner, category), [],
AssertionError: Lists differ: [(<tests.test_jq2a_m4_j6_stream_bank_canon[1021 chars]\n')] != []

First list contains 1 additional elements.
First extra element 0:
(<tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance testMethod=test_prod_no_actor_or_focus_locks_acquired>, 'Traceback (most recent call last):\n  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq2a_m4_j6_stream_bank_canonical_lock_order.py", line 520, in test_prod_no_actor_or_focus_locks_acquired\n    tok = bank.open(h, spec)\n          ^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 304, in open\n    return self.open_many(((handle, spec),))[0]\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 311, in open_many\n    charges = [self._validate_spec(s) for _, s in pairs]\n               ^^^^^^^^^^^^^^^^^^^^^^\n  File "/workspace/scratch/7dd7b9f895d5/original/vadapt/window_stream_bank.py", line 208, in _validate_spec\n    raise QuotaError("ring_bytes exceeds StreamSpec.quota_bytes")\nvadapt.window_stream_bank.QuotaError: ring_bytes exceeds StreamSpec.quota_bytes\n')

Diff is 1227 characters long. Set self.maxDiff to None to see it. : tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_no_actor_or_focus_locks_acquired: errors

======================================================================
FAIL: test_repaired_lock_order_original_methods (tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.RepairedOriginalMethods.test_repaired_lock_order_original_methods)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 160, in test_repaired_lock_order_original_methods
    self._run_original_family("tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order")
  File "/workspace/scratch/7dd7b9f895d5/original/tests/test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds.py", line 145, in _run_original_family
    self.assertEqual(completed, list(_exact_ids(module_name)))
AssertionError: Lists differ: ['tes[815 chars]ence'] != ['tes[815 chars]ence', 'tests.test_jq2a_m4_j6_stream_bank_cano[669 chars]red']

Second list contains 5 additional elements.
First extra element 6:
'tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order.TestProductionStreamBankConformance.test_prod_check_lock_order_predicate'

Diff is 1962 characters long. Set self.maxDiff to None to see it.

----------------------------------------------------------------------
Ran 6 tests in 0.276s

FAILED (failures=23)
{"anchor_count": 1, "case_count": 133, "cleanup": "clean", "mutant_status": "killed", "positive_status": "passed", "replay_seed": 1352042835, "scope": "vadapt.ramws._swap_used", "selector": "_swap_used.return.value.left.op: Sub -> Add", "site": "M-vadapt-ramws-1", "smallest_sampled_counterexample": {"actual_bytes": 2048, "expected_bytes": 0, "free_kib": 1, "total_kib": 1}, "source_sha256": "09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559"}
{"anchor_count": 1, "case_count": 133, "cleanup": "clean", "mutant_status": "killed", "positive_status": "passed", "replay_seed": 1352042835, "scope": "vadapt.ramws._swap_used", "selector": "_swap_used.return.value.right: Constant(1024) -> Constant(1025)", "site": "M-vadapt-ramws-2", "smallest_sampled_counterexample": {"actual_bytes": 1025, "expected_bytes": 1024, "free_kib": 0, "total_kib": 1}, "source_sha256": "09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559"}
```

</details>

### Final exact gate on current integration sources plus owned repairs

Command: `python3 -m unittest tests.test_jq3_r_r7_c2_fix_rtring_and_ramws_seqlock_bounds`. Observed exit code **0**. The exact output is:

```text
......{"anchor_count": 1, "case_count": 133, "cleanup": "clean", "mutant_status": "killed", "positive_status": "passed", "replay_seed": 1352042835, "scope": "vadapt.ramws._swap_used", "selector": "_swap_used.return.value.left.op: Sub -> Add", "site": "M-vadapt-ramws-1", "smallest_sampled_counterexample": {"actual_bytes": 2048, "expected_bytes": 0, "free_kib": 1, "total_kib": 1}, "source_sha256": "09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559"}
{"anchor_count": 1, "case_count": 133, "cleanup": "clean", "mutant_status": "killed", "positive_status": "passed", "replay_seed": 1352042835, "scope": "vadapt.ramws._swap_used", "selector": "_swap_used.return.value.right: Constant(1024) -> Constant(1025)", "site": "M-vadapt-ramws-2", "smallest_sampled_counterexample": {"actual_bytes": 1025, "expected_bytes": 1024, "free_kib": 0, "total_kib": 1}, "source_sha256": "09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559"}
{"expected_failures": 0, "original_methods_passed": 8, "original_module": "tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads", "skips": 0}
{"expected_failures": 0, "original_methods_passed": 5, "original_module": "tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock", "skips": 0}
{"expected_failures": 0, "original_methods_passed": 6, "original_module": "tests.test_jq2a_m4_j1_window_stream_bank_lifecycle", "skips": 0}
{"expected_failures": 0, "original_methods_passed": 11, "original_module": "tests.test_jq2a_m4_j6_stream_bank_canonical_lock_order", "skips": 0}

----------------------------------------------------------------------
Ran 6 tests in 0.295s

OK
```

The six outer tests comprise four exact-ID family replays (30 original methods) and two ramws mutation contrasts. The inner results require all five non-success categories to be empty. Named-site result: 2 killed / 2 eligible real-passing sites; no rtring mutation claim. Each site has one qualified source anchor and clean teardown. Seed: 1352042835. Smallest sampled counterexamples: M-vadapt-ramws-1 (total=1, free=1, expected=0, mutant=2048 bytes); M-vadapt-ramws-2 (total=1, free=0, expected=1024, mutant=1025 bytes).

### Focused harness review observations

Fault injection confirmed that a failed positive prevents mutation, observation AssertionError is not a kill, missing/nonunique anchors remain separate, and import failure restores context. Initial timeout-classification probes identified two reporting defects (private-entry timeouts labeled constructor/import error; mutant-assertion timeouts labeled unrelated assertion error). The gate was corrected before the final run. Final probes observed:

| Probe | Positive status | Mutant status | Context restored |
| --- | --- | --- | --- |
| Private-module entry TimeoutError | passed | timeout | yes |
| Mutant behavioral assertion TimeoutError | passed | timeout | yes |
| Real behavioral assertion TimeoutError | timeout | not_run | yes |

## Limitations

- Scope is fixture conformance and the two named `_swap_used` contrasts. Protected rtring, ramws, stream-bank and capture production code is unchanged.
- No protected production defect was observed by these repaired assertions. Any unresolved protected-path defect remains an external-owner blocker; this gate neither fixes nor certifies it.
- The VM runs are offline, using stdlib, NumPy, fake meminfo streams, bytearray rings and deterministic seams. No live X11/native binaries, network/model calls or frame files were used by the test gate.
- Broad ramws/C1/C2 suites were read as references where needed and were not imported or executed by the new gate.
- The pull request is collection, not acceptance. No merge, branch-protection change, default-branch write, or external acceptance is claimed.

## ABSENT

- Host timings or host performance measurements: **AUSENTE**.
- Live-host/native X11 validation: **AUSENTE**.
- Broader-suite status, remote CI outcome, and orchestrator acceptance: **ABSENT**.
- rtring mutation coverage and acceptance of external-owner production repairs: **ABSENT**.
- Missing requested source evidence or evidence answers: none.
