# Report: os-g-hard-labels-rows (Attempt a3)

## Source evidence
- Observed commit: `7921973c89e307b785e7464ddc4036d919d9ee68` (ref `bridge/integration`, task specified `328d3d04960d2a0b0294ee75b8b4db3b9222b3e8`)
- Mode: `vm_clone`
- Prompt ID: `PROMPT-ID os-g-hard-labels-rows a3 aeb786fb5bab8e73`

## Evidence answers
- E0 (request_index 0): `84f6e676f88c95dca2ec177b90268803818f8b2f87711cd06f47fbaf3dac22d2`
- E1 (request_index 1): `        if not isinstance(r["nodes"], list) or not all(isinstance(n, list) and len(n) >= 7 and all(_isint(v) for v in n[1:5]) for n in r["nodes"]):`

## Changes
- `bench/oracle/tests/test_labels_rows_hard.py`: Added new unit test suite testing structural rules for proposed mutants in `scripts/cu/mutants_proposed/os-g-hard-labels-rows.json`, node row length and geometry boundary cases, label rect validation, and CLI `--caret-rect` / node row option parsing via subprocess with a 30s timeout.
- `scripts/cu/mutants_proposed/os-g-hard-labels-rows.json`: Proposed 5 mutants under schema `os.cu.mutants/v1` targeting rect check at line 95, node row check at line 141, and caret rect check at line 313 in `bench/oracle/labels_oracle.py`.
- `.wavemind/bridge/outbox/jules/os-g-hard-labels-rows/a3/report.md`: Builder execution report.
- `.wavemind/bridge/outbox/jules/os-g-hard-labels-rows/a3/result.json`: Bridge result manifest.

## Test output observed
Commands run:
1. Gate test command: `python3 -B -m unittest bench.oracle.tests.test_labels_rows_hard bench.oracle.tests.test_labels_oracle`
   - Exit code: 0
   - Output: 41 tests OK.

2. Mutant verification output:
- `prop.labels-rows.rect_len_ge4`: rc=1 (failures=2)
  Output:
  FAIL: test_proposed_mutants_schema_and_rules
  FAIL: test_rect_ok_and_validate_label (AssertionError: True is not false : _rect_ok accepted bad rect [10, 10, 100, 100, 50])

- `prop.labels-rows.rect_isint_skip`: rc=1 (failures=3)
  Output:
  FAIL: test_proposed_mutants_schema_and_rules
  FAIL: test_rect_ok_and_validate_label (AssertionError: True is not false : _rect_ok accepted bad rect [10, 10, True, 100])
  FAIL: test_integer_only

- `prop.labels-rows.node_row_len6`: rc=1 (failures=1, errors=2)
  Output:
  ERROR: test_node_row_length_6_and_7 (IndexError: list index out of range)
  ERROR: test_short_node_row_rc2 (IndexError: list index out of range)
  FAIL: test_proposed_mutants_schema_and_rules

- `prop.labels-rows.node_geom_isint_skip`: rc=1 (failures=4)
  Output:
  FAIL: test_cli_bad_node_rows (AssertionError: 0 != 2 : Expected rc 2 for bad nodes [[9, True, 10, 100, 100, 1, 'sha']], got 0)
  FAIL: test_proposed_mutants_schema_and_rules
  FAIL: test_node_row_geometry_types
  FAIL: test_short_node_row_rc2

- `prop.labels-rows.caret_rect_len_check`: rc=1 (failures=3)
  Output:
  FAIL: test_caret_rect_cli_boundary_cases (AssertionError: 0 != 2)
  FAIL: test_proposed_mutants_schema_and_rules
  FAIL: test_caret_rect_not_four_ints_rc2

## Limitations
None.

## ABSENT
None.
