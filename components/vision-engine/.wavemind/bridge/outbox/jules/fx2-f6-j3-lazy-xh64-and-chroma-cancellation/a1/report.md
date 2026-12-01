# Report for fx2-f6-j3-lazy-xh64-and-chroma-cancellation attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- PROMPT-ID: PROMPT-ID fx2-f6-j3-lazy-xh64-and-chroma-cancellation a1 45f45b0ccf407d22
- Nonce: `45f45b0ccf407d22`

Bound source files read:
- `visioncore/desc.py`
- `visioncore/change.py`
- `tests/test_jq1_a2_lazy_xh64_history_provenance.py`
- `tests/test_jq1_a2_canvas_chroma_cancellation_flicker.py`
- `docs/spec/CANVAS_ANIM_FALSE_FLICKER.md`

## Evidence answers
- E0 (request_index 0): `ab9d88f420e302aa2996842a2919a098b5e55a02b06bb3944742318734428a88`
- E1 (request_index 1): `def fill_xh64(out, padded, grid, prev_xh64=None, hash_all=False):  # @anchor:vc.s1.fill_xh64`

## Changes
- `tests/test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.py`: Created new test module covering multi-tile deterministic RAM sequences, eager/lazy lifecycle driving, non-aliasing of caller buffers, JITTER hash copying vs content-history digest freshness, chroma-cancelled nonreturning redraw sequences, paired exact-byte-return control, independent integer oracles, fixture assertions outside `@unittest.expectedFailure`, and contract tests annotated with `@unittest.expectedFailure` with comment `# fx2-f6-s2-flicker-veto-and-fl-v3`.
- `.wavemind/bridge/outbox/jules/fx2-f6-j3-lazy-xh64-and-chroma-cancellation/a1/result.json`: Deliverable result JSON file.
- `.wavemind/bridge/outbox/jules/fx2-f6-j3-lazy-xh64-and-chroma-cancellation/a1/report.md`: Deliverable report Markdown file.

## Test output observed
VM execution timing: VM timing (0.021s).

Command: `python3 -m unittest -v tests/test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.py`

Output:
```text
test_chroma_cancelled_redraw_sequences_oracle_preconditions (tests.test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.TestFx2F6J3LazyXh64AndChromaCancellation.test_chroma_cancelled_redraw_sequences_oracle_preconditions)
Nonreturning chroma-cancelled redraw sequences: distinct eager hashes, r1 > t_enter, r2 <= t_exit. ... ok
test_contract_chroma_cancellation_nonreturning_redraw_changed (tests.test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.TestFx2F6J3LazyXh64AndChromaCancellation.test_contract_chroma_cancellation_nonreturning_redraw_changed)
Contract: Nonreturning chroma-cancelled redraw sequence with distinct hashes must be classified as CHANGED, not FLICKER. ... expected failure
test_contract_lazy_xh64_history_provenance (tests.test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.TestFx2F6J3LazyXh64AndChromaCancellation.test_contract_lazy_xh64_history_provenance)
Contract: In lazy mode, ClassState history (prev1, prev2) holds true tile content digests across frames. ... expected failure
test_exact_byte_return_control_retains_flicker (tests.test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.TestFx2F6J3LazyXh64AndChromaCancellation.test_exact_byte_return_control_retains_flicker)
Paired exact-byte-return control (A-B-A with exact byte identity) retains FLICKER. ... ok
test_fixture_precondition_pixel_change_modifies_xh64 (tests.test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.TestFx2F6J3LazyXh64AndChromaCancellation.test_fixture_precondition_pixel_change_modifies_xh64)
Fixture assertion outside expectedFailure proving a changed pixel changes xh64_of digest. ... ok
test_multi_tile_eager_vs_lazy_lifecycle_and_non_aliasing (tests.test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.TestFx2F6J3LazyXh64AndChromaCancellation.test_multi_tile_eager_vs_lazy_lifecycle_and_non_aliasing)
Drive multi-tile lifecycle in eager and lazy modes, verify independent xh64_of, and prove no buffer aliasing. ... ok

----------------------------------------------------------------------
Ran 6 tests in 0.021s

OK (expected failures=2)
```

## Limitations
None.

## ABSENT
No missing required files or information.
