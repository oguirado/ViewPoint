# Report jq1-a1-flat-exact-tie-refusal attempt a1

## Source evidence
- Read source at ref `bridge/integration`, commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`.
- Prompt ID: `PROMPT-ID jq1-a1-flat-exact-tie-refusal a1 e617934773e9595c`

## Evidence answers
- E0: `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1: `@_per_call`

## Changes
- `tests/test_jq1_a1_flat_exact_tie_refusal.py`: Unit test pinning non-adjacent exact-score tie refusal independently of identical-frame short circuit.
- `.wavemind/bridge/outbox/jules/jq1-a1-flat-exact-tie-refusal/a1/result.json`: Result deliverable with evidence and task identifiers.
- `.wavemind/bridge/outbox/jules/jq1-a1-flat-exact-tie-refusal/a1/report.md`: Report deliverable describing changes, evidence, and VM test execution.

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a1_flat_exact_tie_refusal`
- Output:
  ```
  .
  ----------------------------------------------------------------------
  Ran 1 test in 0.040s (VM timing)

  OK
  ```

## Limitations
- None.

## ABSENT
- None.
