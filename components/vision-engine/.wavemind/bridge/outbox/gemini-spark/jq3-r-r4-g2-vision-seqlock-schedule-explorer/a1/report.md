# Task Report: jq3-r-r4-g2-vision-seqlock-schedule-explorer / attempt a1

## Source evidence
- Repository: `oguirado/vision-engine`
- Requested ref: `bridge/integration`
- Observed HEAD commit on `bridge/integration`: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b` (task metadata `observed_source_commit`: `a0aceecae31f92908c73d21623f3c4e09863604f`)
- Evidence binding: `PROMPT-ID jq3-r-r4-g2-vision-seqlock-schedule-explorer a1 e3fc6c80d29890c3`
- Bound files read via GitHub MCP (`get_file_contents`, `list_commits`, `get_commit`) at ref `bridge/integration`:
  - `.wavemind/bridge/inbox/gemini-spark/jq3-r-r4-g2-vision-seqlock-schedule-explorer/a1/task.md` (git blob SHA `4fd859fbf78dca19d64add0fcd6f876e1f035eb7`)
  - `.wavemind/bridge/inbox/gemini-spark/jq3-r-r4-g2-vision-seqlock-schedule-explorer/a1/task.json` (git blob SHA `febc2aaa47146a9b86800b43f98c0bda9c85279e`)
  - `vadapt/rtring.py` (git blob SHA `1ab4c6f158bf5a216bfe25705ada75bf2eea1550`, SHA-256 `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162`)
  - `vadapt/window_stream_bank.py` (git blob SHA `2e7f7f06264c57480605041c93c9a562fefd2734`, SHA-256 `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f`)
  - `tests/test_rtring_props.py` (git blob SHA `ecc1884f0a60ea5464ed7433c89ab248d526fec7`)

## Evidence answers
- `E0` (`request_index = 0`, SHA-256 of `vadapt/window_stream_bank.py` at `bridge/integration`): `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f`
- `E1` (`request_index = 1`, verbatim line 258 of `vadapt/window_stream_bank.py` at `bridge/integration`): `                if raw is None:`

## Changes
- `eval/v2eval/seqlock_schedule_explorer.py`:
  - Implemented deterministic seqlock and ring-buffer schedule explorer (`SeqlockScheduleExplorer`, `run_deterministic_exploration`, `BoundedScheduleTrace`, `ReservationDelta`, `ScheduleStep`, `ExplorationReport`) driving real `vadapt.window_stream_bank`, `vadapt.rtring`, `vadapt.ramws`, and `vadapt.multi_x11_ramcap` APIs.
  - Added file-free `InMemoryRingSeam`, `FakeRamWorkspace`, `FakeRingBacking`, and `FakeMmap` (`bytearray` subclass with native CPython buffer-export `BufferError` enforcement on `close()`) so `rtring.RingWriter`, `rtring.RingReader`, and `WindowStreamBank` execute completely in RAM without creating any mapped pixel file on disk.
  - Added `LocalRingWriterWrapper` and `LocalBankWriterWrapper` to expose writer preemption pauses between `begin`, `payload`, `slot_seal`, `head_update`, and `copied_read_revalidation` without adding keyword arguments to production classes.
  - Preserved the last accepted immutable `FrameRef` per stream in explorer state across `absent`, `torn`, `lapped`, and `stale_epoch` drops while tracking a bounded schedule trace, reproducible seed, and per-target reservation deltas across `open`, `resize`, `close`, retained numpy views, and `retry_cleanup`.
- `tests/test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.py`:
  - Implemented acceptance gate suite `G-R4-2` with an embedded AST mutation harness (`_ScopedAstMutationHarness`), offline I/O guard (`_ForbiddenLiveIOAndMappedPixelGuard`), independent seqlock oracle (`_IndependentSeqlockOracle`), 64-case seeded property loop with counterexample shrinker verification, and 32-schedule multi-threaded concurrency suite.
  - Killed named catalogue mutant `M-vadapt-window-stream-bank-1` (`vadapt/window_stream_bank.py:258`, `WindowStreamBank._staging`, anchor `raw is None`) alongside structural seqlock/ring mutants while verifying strict separation of non-kill outcomes (`FAILED_POSITIVE`, `MISSING_ANCHOR`, `NONUNIQUE_ANCHOR`, `UNRELATED_EXCEPTION`, `EQUIVALENT`, `SURVIVED`).
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r4-g2-vision-seqlock-schedule-explorer/a1/result.json`:
  - Recorded single-line JSON task result with source binding, evidence answers, and changed artifacts.
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r4-g2-vision-seqlock-schedule-explorer/a1/report.md`:
  - Documented source evidence, evidence answers, changes, observed test runs, limitations, and `ABSENT` items.

## Test output observed
- Initial run (`python3 -m unittest -v tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer`):
  - Observed 4 failures on initial draft:
    1. `head_regressed` fault set `HEAD_OFF = 0` on retry 1, causing retry 2 top-of-loop `head == 0` check to return `Drop(..., "absent")` instead of exhausting retries on `head2 < seq_candidate + 1` (`"torn"`). Fixed `explore_bank_preemption` to regress `HEAD_OFF` on the final retry iteration (`after_copy` #8).
    2. `M-vadapt-window-stream-bank-1:invert` raised `StreamError` in positive open setup which escaped the probe as `UNRELATED_EXCEPTION` rather than `AssertionError`. Wrapped the positive open in `try ... except` calling `self.fail(...)`.
    3. `M-wsb-read-odd-seq` (`if seq1 & 1:` -> `False`) survived when only checking final `Drop` because `seq2 & 1` after copy also returned `"torn"`. Strengthened probe to assert `step_hook` is never invoked (`hook_calls == []`) when `seq1` is already odd before `read()`.
    4. `InMemoryRingSeam` originally patched the imported `rtring` module reference rather than `sys.modules["vadapt.rtring"]` during private-module AST mutation of `rtring`. Updated `InMemoryRingSeam` to resolve the active `vadapt.rtring` module dynamically.
- Final gate verification (`python3 -m unittest -v tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer && python3 -m unittest tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer`):
  - Return code: `0`
  - Output:
```text
test_bounded_schedule_trace_and_reproducible_seed_determinism (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_bounded_schedule_trace_and_reproducible_seed_determinism) ... ok
test_canonical_handle_admission_and_single_condition_negatives (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_canonical_handle_admission_and_single_condition_negatives) ... ok
test_close_resize_and_retained_view_accounting_without_mapped_files (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_close_resize_and_retained_view_accounting_without_mapped_files) ... ok
test_concurrency_32_schedules_with_barriers_bounded_joins_and_leak_detection (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_concurrency_32_schedules_with_barriers_bounded_joins_and_leak_detection) ... ok
test_file_free_rtring_seam_and_ramws_invariants (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_file_free_rtring_seam_and_ramws_invariants) ... ok
test_frozen_records_and_api_constants (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_frozen_records_and_api_constants) ... ok
test_kill_named_catalogue_mutant_m_vadapt_window_stream_bank_1_and_seqlock_mutants (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_kill_named_catalogue_mutant_m_vadapt_window_stream_bank_1_and_seqlock_mutants) ... ok
test_mutation_harness_separates_non_kill_outcomes_from_killed_numerator (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_mutation_harness_separates_non_kill_outcomes_from_killed_numerator) ... ok
test_preemption_enumeration_rejects_faults_and_preserves_last_valid_frame (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_preemption_enumeration_rejects_faults_and_preserves_last_valid_frame) ... ok
test_seeded_random_property_loop_64_cases_with_oracle_and_shrinker (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_seeded_random_property_loop_64_cases_with_oracle_and_shrinker) ... ok
test_stale_token_refusal_and_factory_hook_outside_metadata_locks (tests.test_jq3_r_r4_g2_vision_seqlock_schedule_explorer.TestJq3R4G2VisionSeqlockScheduleExplorer.test_stale_token_refusal_and_factory_hook_outside_metadata_locks) ... ok

----------------------------------------------------------------------
Ran 11 tests in 1.718s

OK
...........
----------------------------------------------------------------------
Ran 11 tests in 1.759s

OK
```

## Limitations
- All timings were measured inside the sandbox VM (`timing_env = "VM"`).
- Schedule exploration models Python-level seqlock ordering and CRC revalidation on in-RAM buffers rather than hardware ARM/x86 cache-coherency fences.

## ABSENT
- Bare-metal host timing measurements (`host_timing_ns = "AUSENTE"`).
