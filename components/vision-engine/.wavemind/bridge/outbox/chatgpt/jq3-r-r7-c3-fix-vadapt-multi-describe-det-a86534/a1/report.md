# JQ3 R7 C3 — ChatGPT builder attempt a1

## Source evidence

- GitHub repository: `oguirado/vision-engine`; explicit read ref: `bridge/integration`.
- Observed ref commit: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b` (different from task-card dispatch snapshot `6ed757d33f6a2674e58c92c48642cc0832496d14`).
- Bound files actually read from the explicit ref: `vadapt/multi_describe.py`, `tests/test_jq2a_m3_c1_multi_describe_implementation.py`, `tests/test_jq2a_m3_j5_vadapt_multi_describe_determinism.py`, `tests/test_jq2a_m3_j6_vadapt_multi_describe_batch_and_validation.py`. Read `task.md` and `task.json` from the same explicit ref.
- Prompt binding: `PROMPT-ID jq3-r-r7-c3-fix-vadapt-multi-describe-det-a86534 a1 66278ed4aa9b94ac`. The nonce is `66278ed4aa9b94ac`.
- No source reads used the default branch.

## Evidence answers

- E0 (request_index 0; exact UTF-8 file bytes, SHA-256): `9737d4b5404fa9a819332a56e14a116abaaa37eaa992e1776e27f30f24066219`.
- E1 (request_index 1; line 198, leading whitespace preserved):
```python
            "channels": 3, "pixel_format": "rgb24", "storage": "rgb24_raw",
```

## Changes

All writes were on `bridge/jq3-r-r7-c3-fix-vadapt-multi-describe-det-a86534/a1`, branched from observed `bridge/integration` head. One file per commit; no merge.

1. `tests/test_jq2a_m3_j5_vadapt_multi_describe_determinism.py`: import real frozen records, keep other contract dataclasses distinct, use actual reversed bare-tagged batch completions, preserve unrelated-predecessor history, and assert per-target invalid-input errors without submitting jobs.
2. `tests/test_jq2a_m3_j6_vadapt_multi_describe_batch_and_validation.py`: use real frozen records; align harness and owner runners with `_Batch` results; reject F-contiguous non-C arrays; verify typed per-target schema refusals and exception-type-only runner death without retry.
3. `tests/test_jq3_r_r7_c3_fix_vadapt_multi_describe_det_a86534.py`: new independent G-R7-8 test, before-repair double-tag reproduction, structural frame ownership and digest tests, seeded negative input cases, qualified AST site mutation tests for channels and kind, and exact-ID `unittest.TestLoader` replay of every affected original J5 and J6 test method with zero tolerable failures/errors/skips/expected failures.
4. `docs/spec/jq3_r_r7_c3_fix_vadapt_multi_describe_det_a86534.md`: defect boundary, original 25-method inventory, source SHA-256 digests, pre-edit behavior and outcome caveats, mutation controls, test evidence and limitations.
5. `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c3-fix-vadapt-multi-describe-det-a86534/a1/report.md`: this observed evidence report.
6. `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c3-fix-vadapt-multi-describe-det-a86534/a1/result.json`: strict one-line bridge result and evidence answers.

Production `vadapt/multi_describe.py`, inboxes, bridge state/protocol and `main` remain untouched. C1 is inventoried but unchanged because it already used true frozen records and had a correct reverse-completion double.

## Test output observed

Local **synthetic VM** used an in-memory stand-in for `visioncore.pipeline` to check the mutation harness logic (not the genuine sealed core). Exact command and observed outcome:

```
cd /mnt/data/m3_vm
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v \
  tests.test_jq3_r_r7_c3_fix_vadapt_multi_describe_det_a86534.TestR7FixtureAndMutationGate

test_channels_manifest_mutant_killed_at_submission_boundary ... ok
test_failing_before_repair_double_tag_reproduction_and_reverse ... ok
test_identity_membership_mutant_killed_before_submission ... ok
test_live_records_and_structural_frame_ownership ... ok
test_seeded_schema_refusal_before_any_runner_submission ... ok
----------------------------------------------------------------------
Ran 5 tests in 0.025s

OK
```

The complete command was also attempted in the isolated VM containing only the new gate module, not a checkout. The **observed failure** was:

```
python3 -m unittest tests.test_jq3_r_r7_c3_fix_vadapt_multi_describe_det_a86534
FAILED (errors=1)
ImportError: cannot import name 'multi_describe' from 'vadapt'
```

This missing checkout is an **environment blocker**, not a reported passing acceptance test. Corrected gate branch blob confirmed as `d1053fe738c440c8ad499f5a3566a72ece686a56` and fix commit `477c07945c1da862874e450d34b4c0e555c7fd29`; the tested local gate text has the same blob SHA.

## Limitations

- Full acceptance command `python3 -m unittest tests.test_jq3_r_r7_c3_fix_vadapt_multi_describe_det_a86534` **has not reported OK against the complete real checkout**. The orchestrator or repository VM must run it; no assertion of acceptance is made.
- Pre-repair original-method execution and full repaired method replay cannot be asserted as observed VM successes; original test methods are specified for replay by exact ID in the submitted new gate.
- No protected production change was made. If a producer defect is found when the real gate runs, the protected path remains blocked for its external owner.
- A PR collects the implementation for review, not acceptance. This report includes unsuccessful observations rather than hiding them.

## ABSENT

- Passing full real-source acceptance-gate result: **AUSENTE**.
- Pre-repair per-method VM output: **AUSENTE**.
- Real host time, host performance and token/cost measurements: **AUSENTE**.
- Confirmation of merge or final acceptance: **AUSENTE**.
