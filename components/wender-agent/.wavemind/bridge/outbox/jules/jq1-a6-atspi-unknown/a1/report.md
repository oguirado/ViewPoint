# Report jq1-a6-atspi-unknown / attempt a1

## Source evidence
Read ref `bridge/integration` at commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`.
Bound source files examined:
- `wender/perceive/atspi.py`
- `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md`

## Evidence answers
- E0 (request_index 0): `c32c8342a5556c2f1193f49e419e326a80b505f39a15a754985958ac1f5bb618`
- E1 (request_index 1): `def _detail(call, address, bus, path, timeout):`

## Changes
- `tests/test_jq1_a6_atspi_unknown.py`: Created adversarial claim-pinning tests for `wender.perceive.atspi.window_summary` (defect S1-F6). The test suite includes 1 healthy control test (PID 102 childless application) that passes normally, and 2 failure case tests (PID 101 malformed/None ChildCount and PID 103 negative ChildCount) decorated with `@unittest.expectedFailure` with comments naming defect S1-F6.
- `.wavemind/bridge/outbox/jules/jq1-a6-atspi-unknown/a1/result.json`: Bridge result metadata.
- `.wavemind/bridge/outbox/jules/jq1-a6-atspi-unknown/a1/report.md`: Task report.

## Test output observed
Command: `python3 -m unittest -v tests.test_jq1_a6_atspi_unknown`
Timing: VM 0.007s

Output:
```
test_negative_parsed_childcount_not_classified_as_tree_true (tests.test_jq1_a6_atspi_unknown.TestJq1A6AtspiUnknown.test_negative_parsed_childcount_not_classified_as_tree_true)
Defect S1-F6: negative parsed ChildCount (n_children is -1) is never classified as tree=True, rung=2. ... expected failure
test_unreadable_childcount_reports_tree_none_unknown (tests.test_jq1_a6_atspi_unknown.TestJq1A6AtspiUnknown.test_unreadable_childcount_reports_tree_none_unknown)
Defect S1-F6: unreadable ChildCount (n_children is None) reports tree=None (unknown) rather than tree=False. ... expected failure
test_verified_childless_app_reports_tree_false_rung_4 (tests.test_jq1_a6_atspi_unknown.TestJq1A6AtspiUnknown.test_verified_childless_app_reports_tree_false_rung_4)
Healthy control: PID 102 (ChildCount=0) reports tree=False, rung=4. ... ok

----------------------------------------------------------------------
Ran 3 tests in 0.007s

OK (expected failures=2)
```

## Limitations
This task only created adversarial claim-pinning tests for defect S1-F6 in `tests/test_jq1_a6_atspi_unknown.py` and decorated failing assertions with `@unittest.expectedFailure`. The defect fix itself in `wender/perceive/atspi.py` was not made in this attempt as `wender/perceive/atspi.py` is outside write_paths.

## ABSENT
Nothing absent regarding the assigned scope or bound files.
