# jq3-r-r7-c1-fix-parallel-perceive-and-vis-a50174 / a2 — collection report

## Source evidence

- Repository: `oguirado/wender-agent`.
- Requested ref: `bridge/integration`; observed and rechecked commit: `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`.
- Source mode: `mcp`, using this session's GitHub connector.
- Prompt binding: `PROMPT-ID jq3-r-r7-c1-fix-parallel-perceive-and-vis-a50174 a2 0df084de69d0fde6`.
- Read the specified task.md and task.json first at the explicit integration ref, then all six bound sources. Re-read all initial source/test files at the resolved commit and confirmed identical blob SHAs and content. Runtime closure also included `session_registry.py`, `vision_engine_real.py`, `vision_bridge.py`, `multiwin_perception_audit.py`, `wender/state/schema.py`, package initializers, and the four protected later suites. Every repository read supplied an explicit ref/commit.
- The source card names an older commit; the current-ref instruction was followed. The wrapper's OpenSuperficies link conflicts with the attached task's explicit wender-agent repository; the task card and metadata both confirm wender-agent. The a2 conductor note explicitly authorizes the three production paths despite earlier generic protected-source language.
- Connector capabilities were checked before writes: explicit-ref file read, branch creation from a commit, explicit-branch create/update, and pull-request creation. The intended branch was absent before creation. The branch is `bridge/jq3-r-r7-c1-fix-parallel-perceive-and-vis-a50174/a2`, based on the observed integration commit; target is `bridge/integration`.

## Evidence answers

E0 (request_index 0), SHA-256 of the exact original `wender/perceive/parallel_perceive.py` bytes:

```text
181702a905799c1b467a80ce3f87ca4c14724b21f8e1b1583b39266a704e74f6
```

E1 (request_index 1), verbatim original line 140 without its line terminator:

```python
    if (not isinstance(digest, str) or len(digest) != 64
```

## Changes

- `tests/test_jq2a_m3_j1_describe_many_windows_batch.py`: Replace obsolete fallback/expected-failure fixtures and nonexistent describe_windows/adapter.perceive calls with the landed perceive_many protocol; use issued observations, immutable uint8 RGB, real digests, real descriptor bytes, and an injected offline window runner. Preserve original method IDs and assertion intent.
- `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py`: Bind fixtures to issued handles, current epochs, admitted RGB and per-window DPR; provide the required fusion envelope and an offline real-adapter collaborator.
- `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py`: Issue valid fixtures through SessionRegistry and model malformed external inputs structurally. Mutate the actual external input buffer during runner execution so the original pre-dispatch ownership assertion remains meaningful.
- `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py`: Keep FakePersistentRunner explicitly local; remove absence-based expected failures, send malformed probes through the intended structural boundary, implement its landed describe_window adapter hook, and verify production PerceptionResult success, full digest, and runner reuse.
- `tests/test_jq3_r_r7_c1_fix_parallel_perceive_and_vis_a50174.py`: Add the complete isolated AST prove harness, both catalogue obligations, deterministic properties, controlled completion schedules, strict receipt and runner-binding regressions, and exact-ID execution of all 37 original methods against the pre-edit inventory.
- `docs/spec/jq3_r_r7_c1_fix_parallel_perceive_and_vis_a50174.md`: Record design boundaries, source coordinates, reproduction, mutation dispositions, seeds, original digests/decorators/outcomes, and changed-helper reconciliation.
- `wender/perceive/parallel_perceive.py`: Bind each runner completion to an admitted index and its target/frame/epoch/sequence/DPR/digest metadata; turn omitted or invalid completions into RUNNER_ERROR receipts while retaining valid prior completions. Report malformed input with an attributable or explicitly unbound error receipt.
- `wender/perceive/session_registry.py`: Allow PerceptionResult.handle=None only for a nonempty string error with no observation. Retain canonical validation of every supplied handle and leave Handle, FrameRef and Observation constructors unchanged.
- `wender/perceive/vision_engine_real.py`: Use complete SHA-256 content digests in all three FrameRef result paths, validate typed runner output bindings, reject omitted results, and produce safe error receipts for unidentifiable input.
- `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c1-fix-parallel-perceive-and-vis-a50174/a2/result.json`: Provide the exact bridge-result-v1 identifiers, nonce, explicit-ref source binding, evidence answers, and all changed artifact paths with null sha256 fields.
- `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c1-fix-parallel-perceive-and-vis-a50174/a2/report.md`: Preserve observed baseline/intermediate failures, the final exact gate output, changes, source evidence, limitations and ABSENT declarations for collection.

The design note contains original method IDs, file/method/helper SHA-256 evidence, conditional failure decorators, pre-repair outcomes, source coordinates and changed-helper reconciliation. All four protected test files and other unowned retrieved source files remain byte-identical. All 18 protected source anchor lines remain unchanged at their original coordinates. No a1 source or pending sibling implementation was imported.

## Test output observed

All times below are measured VM unittest times.

| Stage | Observed result |
| --- | --- |
| Untouched eight-module baseline | 97 tests in 1.861s; 81 passed, 14 errors, 2 expected failures |
| Protected later suites after initial production repair | 60 tests in 1.531s; OK |
| Intermediate sweep while J3/J4 fixtures were still being repaired | 97 tests in 1.798s; FAILED (errors=6) |
| Final four legacy suites | 37 tests in 0.064s; OK |
| Final standalone new gate | 13 outer tests in 0.490s; OK, including all 37 original methods internally |
| Exact required combined gate | 110 outer tests in 2.215s; OK, plus the 37 original internal executions |

Exact required command:

```sh
python3 -m unittest tests.test_jq3_r_r7_c1_fix_parallel_perceive_and_vis_a50174 tests.test_jq2a_m3_c2_parallel_perceive_implementation tests.test_jq2a_m3_j1_describe_many_windows_batch tests.test_jq2a_m3_j3_inprocess_vision_worker_pool tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align tests.test_jq3_r_r1_j06_mutkill_parallel_perceive tests.test_jq3_r_r1_j11_mutkill_session_registry tests.test_jq3_r_r4_j03_session_registry_concurrent_f1945f tests.test_jq3_r_r5_g1_multiwin_perception_audit
```

Exact final observed output:

```text
..............................................................................................................
----------------------------------------------------------------------
Ran 110 tests in 2.215s

OK
```

The final gate has zero failures, errors, skips, expected failures and unexpected successes. It measures three 64-case property domains (seeds 10813812/13/14), 32 controlled delivery schedules (seed 10813815 plus index; two workers, two-second waits), and 64 symmetric-equivalence pairs (seed 10813816). Domain shrink attempts were zero because all domain cases passed. Synthetic shrink controls separately test fixed-point interaction and budget exhaustion.

Catalogue outcomes are two real-source controls passed and two semantic kills. The symmetric pixel swap is separately EQUIVALENT, not a kill. No catalogue survivor, compile/import/runtime error, timeout, anchor error or failed control occurred. Synthetic harness self-tests intentionally exercise non-kill statuses; those are not catalogue results. Review also reproduced two false-kill classifier defects in the first harness version; the corrected production-assertion and swallowed-timeout probes now classify RUNTIME_ERROR and TIMEOUT. No observed failure is being presented as a pass. An evidence-packaging scan initially mistook the preserved unittest traceback separators (equals-sign lines) for conflict markers; inspection identified these as log data. The corrected scan is restricted to Python source, and artifact/schema verification is recorded separately from the acceptance gate.

### Intermediate failure output retained

The intermediate six errors were the unrepaired J3 invalid-DPR constructor and uninjected real-engine fixture, plus J4's missing fusion envelope, raw-byte frame fixtures, and Frame-as-array fixture. The exact output follows:

```text
....................E...E....EEEE................................................................
======================================================================
ERROR: test_inv_m3_1_validation_contiguous_uint8_rgb_and_dpr (tests.test_jq2a_m3_j3_inprocess_vision_worker_pool.TestInprocessVisionWorkerPool.test_inv_m3_1_validation_contiguous_uint8_rgb_and_dpr)
INV-M3-1: Validate contiguous uint8 RGB and positive per-target DPR before work.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py", line 470, in test_inv_m3_1_validation_contiguous_uint8_rgb_and_dpr
    wf_bad_dpr = WindowFrames(h, 1, (make_valid_rgb(),), (0,), 0)
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 8, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 313, in __post_init__
    _integer(self.dpr_ppm, "dpr_ppm", minimum=1)
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 47, in _integer
    raise RegistryError(f"{name} must be an integer >= {minimum}")
wender.perceive.session_registry.RegistryError: dpr_ppm must be an integer >= 1

======================================================================
ERROR: test_production_real_vision_engine_describe_many (tests.test_jq2a_m3_j3_inprocess_vision_worker_pool.TestInprocessVisionWorkerPool.test_production_real_vision_engine_describe_many)
Production RealVisionEngine supports describe_many with persistent runner injection.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py", line 523, in test_production_real_vision_engine_describe_many
    engine = RealVisionEngine()
             ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/vision_engine_real.py", line 400, in __init__
    raise FileNotFoundError(
FileNotFoundError: VISION_ENGINE_ROOT missing engine source: /home/OPERATOR/Documentos/vision-engine/visioncore/pipeline.py

======================================================================
ERROR: test_contract_fuse_regions_handle_epoch_and_stale_refusal (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_fuse_regions_handle_epoch_and_stale_refusal)
Contract: fuse_regions accepts handle and epoch keyword args and refuses stale epochs.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py", line 381, in test_contract_fuse_regions_handle_epoch_and_stale_refusal
    res = fuse_regions(
          ^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/vision_adapter.py", line 206, in fuse_regions
    raise ValueError("fusion AX namespace differs from target handle")
ValueError: fusion AX namespace differs from target handle

======================================================================
ERROR: test_contract_perceive_many_per_target_dpr_and_affordance_alignment (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_perceive_many_per_target_dpr_and_affordance_alignment)
Contract: perceive_many executes multi-window perception using each target's DPR and AX namespace.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py", line 304, in test_contract_perceive_many_per_target_dpr_and_affordance_alignment
    ref_a = FrameRef(
            ^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8

======================================================================
ERROR: test_contract_real_vision_engine_describe_many_invariants (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_real_vision_engine_describe_many_invariants)
Contract: RealVisionEngine.describe_many enforces per-target DPR and window frames invariants.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py", line 421, in test_contract_real_vision_engine_describe_many_invariants
    wf_a = WindowFrames(
           ^^^^^^^^^^^^^
  File "<string>", line 8, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 329, in __post_init__
    frozen_frames.append(_owned_array(f, rgb=True))
                         ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 90, in _owned_array
    raise FrameValidationError("object arrays cannot be admitted")
wender.perceive.session_registry.FrameValidationError: object arrays cannot be admitted

======================================================================
ERROR: test_contract_vision_bridge_screen_identities_delegation (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_vision_bridge_screen_identities_delegation)
Contract: vision_bridge.screen_identities delegates to perceive_many for multi-window observation sequences.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py", line 354, in test_contract_vision_bridge_screen_identities_delegation
    ref_a = FrameRef(
            ^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8

----------------------------------------------------------------------
Ran 97 tests in 1.798s

FAILED (errors=6)
```

### Untouched baseline failure output retained

The following exact IDs and tracebacks are from the pre-edit baseline, before repairs:



All non-passing baseline methods are retained below. These observations precede the repair.

### `tests.test_jq2a_m3_c2_parallel_perceive_implementation.TestParallelPerceive.test_invalid_pixels_dpr_digest_and_sequences_are_typed_partial_errors`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_c2_parallel_perceive_implementation.py", line 110, in test_invalid_pixels_dpr_digest_and_sequences_are_typed_partial_errors
    wrong_dpr = observation("bad", 1, 0, dpr=0)
                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_c2_parallel_perceive_implementation.py", line 54, in observation
    return Observation(handle, epoch, seq, dpr, state, frame_ref)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 9, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 164, in __post_init__
    _integer(self.dpr_ppm, "dpr_ppm", minimum=1)
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 47, in _integer
    raise RegistryError(f"{name} must be an integer >= {minimum}")
wender.perceive.session_registry.RegistryError: dpr_ppm must be an integer >= 1
```

### `tests.test_jq2a_m3_c2_parallel_perceive_implementation.TestParallelPerceive.test_pixels_are_owned_before_runner_executes`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_c2_parallel_perceive_implementation.py", line 131, in test_pixels_are_owned_before_runner_executes
    self.assertEqual(view(baseline[0])["screen_identity"], view(result)["screen_identity"])
                                                           ^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_c2_parallel_perceive_implementation.py", line 58, in view
    return result.observation.state["_perception"]
           ^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'state'
```

### `tests.test_jq2a_m3_j1_describe_many_windows_batch.TestJq2aM3J1DescribeManyWindowsBatch.test_describe_windows_batch_identities_and_serial_bytes_agree`

EXPECTED_FAILURE

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j1_describe_many_windows_batch.py", line 305, in test_describe_windows_batch_identities_and_serial_bytes_agree
    from wender.perceive.parallel_perceive import describe_windows
ImportError: cannot import name 'describe_windows' from 'wender.perceive.parallel_perceive' (/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/parallel_perceive.py)
```

### `tests.test_jq2a_m3_j1_describe_many_windows_batch.TestJq2aM3J1DescribeManyWindowsBatch.test_healthy_control_dataclass_field_order_and_immutability`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j1_describe_many_windows_batch.py", line 215, in test_healthy_control_dataclass_field_order_and_immutability
    fr = FrameRef(h, 1, 100, 10, 10, rgb, "digest123")
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8
```

### `tests.test_jq2a_m3_j1_describe_many_windows_batch.TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_1_validate_contiguous_uint8_rgb_and_positive_dpr`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j1_describe_many_windows_batch.py", line 362, in test_inv_m3_1_validate_contiguous_uint8_rgb_and_positive_dpr
    fr_bad_dpr = FrameRef(h1, 1, 1, 10, 10, create_valid_rgb(10, 10), "d")
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8
```

### `tests.test_jq2a_m3_j1_describe_many_windows_batch.TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_2_temporal_sequence_target_isolation`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j1_describe_many_windows_batch.py", line 376, in test_inv_m3_2_temporal_sequence_target_isolation
    fr1 = FrameRef(h1, 1, 1, 10, 10, create_valid_rgb(10, 10, 100), "digest_a")
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8
```

### `tests.test_jq2a_m3_j1_describe_many_windows_batch.TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_3_worker_count_variation_preserves_descriptors`

EXPECTED_FAILURE

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j1_describe_many_windows_batch.py", line 397, in test_inv_m3_3_worker_count_variation_preserves_descriptors
    from wender.perceive.parallel_perceive import describe_windows
ImportError: cannot import name 'describe_windows' from 'wender.perceive.parallel_perceive' (/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/parallel_perceive.py)
```

### `tests.test_jq2a_m3_j1_describe_many_windows_batch.TestJq2aM3J1DescribeManyWindowsBatch.test_perceive_many_reverse_completion_mixed_success`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j1_describe_many_windows_batch.py", line 274, in test_perceive_many_reverse_completion_mixed_success
    f1 = FrameRef(h1, 1, 1, 10, 10, create_valid_rgb(10, 10, 10), "d1")
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8
```

### `tests.test_jq2a_m3_j1_describe_many_windows_batch.TestJq2aM3J1DescribeManyWindowsBatch.test_real_vision_engine_describe_many`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j1_describe_many_windows_batch.py", line 334, in test_real_vision_engine_describe_many
    wf1 = WindowFrames(h1, 1, (create_valid_rgb(10, 10, 10),), (1,), 96)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 8, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 329, in __post_init__
    frozen_frames.append(_owned_array(f, rgb=True))
                         ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8
```

### `tests.test_jq2a_m3_j1_describe_many_windows_batch.TestJq2aM3J1DescribeManyWindowsBatch.test_vision_bridge_screen_identities_delegates`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j1_describe_many_windows_batch.py", line 346, in test_vision_bridge_screen_identities_delegates
    fr1 = FrameRef(h1, 1, 1, 10, 10, create_valid_rgb(10, 10, 0), "d0")
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8
```

### `tests.test_jq2a_m3_j3_inprocess_vision_worker_pool.TestInprocessVisionWorkerPool.test_inv_m3_1_validation_contiguous_uint8_rgb_and_dpr`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py", line 470, in test_inv_m3_1_validation_contiguous_uint8_rgb_and_dpr
    wf_bad_dpr = WindowFrames(h, 1, (make_valid_rgb(),), (0,), 0)
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 8, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 313, in __post_init__
    _integer(self.dpr_ppm, "dpr_ppm", minimum=1)
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 47, in _integer
    raise RegistryError(f"{name} must be an integer >= {minimum}")
wender.perceive.session_registry.RegistryError: dpr_ppm must be an integer >= 1
```

### `tests.test_jq2a_m3_j3_inprocess_vision_worker_pool.TestInprocessVisionWorkerPool.test_production_real_vision_engine_describe_many`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py", line 523, in test_production_real_vision_engine_describe_many
    engine = RealVisionEngine()
             ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/vision_engine_real.py", line 400, in __init__
    raise FileNotFoundError(
FileNotFoundError: VISION_ENGINE_ROOT missing engine source: /home/OPERATOR/Documentos/vision-engine/visioncore/pipeline.py
```

### `tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_fuse_regions_handle_epoch_and_stale_refusal`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py", line 381, in test_contract_fuse_regions_handle_epoch_and_stale_refusal
    res = fuse_regions(
          ^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/vision_adapter.py", line 206, in fuse_regions
    raise ValueError("fusion AX namespace differs from target handle")
ValueError: fusion AX namespace differs from target handle
```

### `tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_perceive_many_per_target_dpr_and_affordance_alignment`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py", line 304, in test_contract_perceive_many_per_target_dpr_and_affordance_alignment
    ref_a = FrameRef(
            ^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8
```

### `tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_real_vision_engine_describe_many_invariants`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py", line 421, in test_contract_real_vision_engine_describe_many_invariants
    wf_a = WindowFrames(
           ^^^^^^^^^^^^^
  File "<string>", line 8, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 329, in __post_init__
    frozen_frames.append(_owned_array(f, rgb=True))
                         ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 90, in _owned_array
    raise FrameValidationError("object arrays cannot be admitted")
wender.perceive.session_registry.FrameValidationError: object arrays cannot be admitted
```

### `tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_vision_bridge_screen_identities_delegation`

ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/ce26cd48cdee/wender-agent/tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py", line 354, in test_contract_vision_bridge_screen_identities_delegation
    ref_a = FrameRef(
            ^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 135, in __post_init__
    arr = _owned_array(self.rgb, rgb=True)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/ce26cd48cdee/wender-agent/wender/perceive/session_registry.py", line 92, in _owned_array
    raise FrameValidationError("RGB must be H x W x 3 uint8")
wender.perceive.session_registry.FrameValidationError: RGB must be H x W x 3 uint8
```

## Limitations

Verification is limited to the exact required offline VM gate, its focused in-memory controls, and the unchanged source checks. The external vision-engine checkout and live application transports were not exercised; RealVisionEngine uses an explicitly injected local fake in these tests. The persistent pool model in J3 is FakePersistentRunner, not a landed production pool class. No production cancellation or drain API is assumed. Controlled delivery-order schedules do not establish exhaustive race coverage. The mutation timeout mechanism uses the VM's POSIX signal support.

The pull request is for collection, not certification of acceptance. The orchestrator's host-side verification and acceptance remain outside this worker's observations. No source changes were made after the passing combined gate; subsequent work records evidence and publishes the verified file contents.

## ABSENT

- No named pending sibling implementation was required, imported or fabricated.
- No production persistent worker-pool class, cancellation API, or drain API was established; the owned fixtures retain the documented local fake.
- No live external vision-engine pipeline result or live application behavior was established by this offline task.
- Host-side orchestrator collection/acceptance is not observed.
- No unresolved required-gate failure, external-owner blocker, or SPEC_BUG remains in the observed VM result.
