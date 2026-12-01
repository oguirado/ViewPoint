# Report for task fx2-f1-j1-wait-done-adversarial / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- PROMPT-ID: `PROMPT-ID fx2-f1-j1-wait-done-adversarial a1 1451df134e483bec`
- Nonce copied into source_binding.evidence: `1451df134e483bec`

## Evidence answers
- E0 (request_index 0): `96a1d6732ab7207d84d345134fef2834acccd18e3a23a4818a32c8be0c7a7db5`
- E1 (request_index 1): `# JQ1 A6: proposed perception primitives`

## Changes
- `tests/test_fx2_f1_j1_wait_done_adversarial.py`: Created adversarial test suite for `wender.perceive.wait.wait_done`. Includes 3 healthy control tests (single-root AX tree construction, flat record permutation, fake clock/tracking reader) and 6 expected failures testing production contracts:
  1. `test_production_wait_done_success_sequence_exact_polling_and_quiet_confirmation`: Progress poll + quiet snapshot run confirming at max_polls=4 with exact polls=4, reads=4, sleeps=3.
  2. `test_production_wait_done_paired_timeout_sequence_omitting_assistant_copy`: Paired sequence omitting assistant copy button resulting in timeout at max_polls=4 with exact polls=4, reads=4, sleeps=3.
  3. `test_production_wait_done_flat_record_permutation_preserves_confirmation`: Permuted flat record ordering preserving document tree and confirmation.
  4. `test_production_wait_done_rejects_malformed_selector_before_reader_or_clock`: Rejection of malformed selector before reader call or clock advancement.
  5. `test_production_wait_done_rejects_stale_copy_mutant_before_anchor`: Stale user copy button preceding anchor cannot satisfy assistant copy condition.
  6. `test_production_wait_done_rejects_missing_quiet_reset_mutant`: Resetting quiet snapshot counter when snapshot content changes.
- `.wavemind/bridge/outbox/jules/fx2-f1-j1-wait-done-adversarial/a1/result.json`: Bridge result payload.
- `.wavemind/bridge/outbox/jules/fx2-f1-j1-wait-done-adversarial/a1/report.md`: Task report.

## Test output observed
Acceptance gate execution:
```
python3 -m unittest tests.test_fx2_f1_j1_wait_done_adversarial
...xxxxxx
----------------------------------------------------------------------
Ran 9 tests in 0.003s

OK (expected failures=6)
```
VM timing: 0.003s.

## Limitations
- Production primitive `wender.perceive.wait.wait_done` is AUSENTE on `bridge/integration` branch; tests verify production contract via local import decorated with `@unittest.expectedFailure`.

## ABSENT
- No files or evidence requests were absent.
