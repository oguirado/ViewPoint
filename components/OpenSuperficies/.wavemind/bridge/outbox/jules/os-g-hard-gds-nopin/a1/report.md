# Report: os-g-hard-gds-nopin / attempt a1

## Task Information
- **Task ID**: `os-g-hard-gds-nopin`
- **Attempt ID**: `a1`
- **Thread**: `f-os-g-hard-gds-nopin`
- **Agent**: `jules`
- **Worker**: `jules-f`

## Source evidence
Read repository `oguirado/OpenSuperficies` at ref `bridge/integration`, commit `c903311459dbefd32790f262377408ad4ea326b4`.
PROMPT-ID: `PROMPT-ID os-g-hard-gds-nopin a1 01c60ffd102e2fd2`

## Evidence answers
- **E0 (request_index 0)**: `71679784defb205d9783b2b7f6def055601cbb32828e5f413584fe2886ee8d6b`
- **E1 (request_index 1)**: `    argv = [a for a in argv if a != "--no-pin"]  # ADC2-W6A-04: --no-pin anywhere in argv (the import guard above already honours it anywhere)`

## Changes
- `scripts/cu/tests/test_g_disk_size_argv.py`: Added standard library unit tests checking `--no-pin` position variations, out dir size boundary enforcement, vision non-import via throwing fixture in `PYTHONPATH`, and JSON mutant proposal structure assertions.
- `scripts/cu/mutants_proposed/os-g-hard-gds-nopin.json`: Added 3 proposed mutants targeting `--no-pin` guard and `argv` stripping logic in `scripts/cu/g_disk_size.py`.
- `.wavemind/bridge/outbox/jules/os-g-hard-gds-nopin/a1/result.json`: Deliverable result file.
- `.wavemind/bridge/outbox/jules/os-g-hard-gds-nopin/a1/report.md`: Deliverable report file.

## Test output observed
All tests pass cleanly on unmutated codebase:
```
python3 -B -m unittest scripts.cu.tests.test_g_disk_size_argv scripts.cu.tests.test_g_disk_size_nopin
.......
----------------------------------------------------------------------
Ran 7 tests in 0.763s

OK (rc=0)
```

### Mutant Verification Output

1. **Mutant `prop.gds-nopin.import_guard_slice`**
```
Precheck rc: 0
Oracle rc: 1
Oracle output:
F..F.FF
======================================================================
FAIL: test_no_pin_positions (scripts.cu.tests.test_g_disk_size_argv.ArgvAndCapTests.test_no_pin_positions)
AssertionError: 5 != 0
======================================================================
FAIL: test_mutants_proposed_json_structure (scripts.cu.tests.test_g_disk_size_argv.ProposedMutantsStructureTests.test_mutants_proposed_json_structure)
AssertionError: 0 != 1 : Mutant prop.gds-nopin.import_guard_slice find string must occur exactly once in scripts/cu/g_disk_size.py, found 0
======================================================================
FAIL: test_no_pin_any_position (scripts.cu.tests.test_g_disk_size_nopin.NoPin.test_no_pin_any_position)
AssertionError: 5 != 0
======================================================================
FAIL: test_usage_still_rc2 (scripts.cu.tests.test_g_disk_size_nopin.NoPin.test_usage_still_rc2)
AssertionError: 5 != 2
Ran 7 tests in 0.645s
FAILED (failures=4)
```

2. **Mutant `prop.gds-nopin.argv_strip_noop`**
```
Precheck rc: 0
Oracle rc: 1
Oracle output:
FFFFFF.
======================================================================
FAIL: test_no_pin_positions (scripts.cu.tests.test_g_disk_size_argv.ArgvAndCapTests.test_no_pin_positions)
AssertionError: 2 != 0
======================================================================
FAIL: test_no_pin_skips_vision_import (scripts.cu.tests.test_g_disk_size_argv.ArgvAndCapTests.test_no_pin_skips_vision_import)
AssertionError: 2 != 0
======================================================================
FAIL: test_out_dir_boundaries (scripts.cu.tests.test_g_disk_size_argv.ArgvAndCapTests.test_out_dir_boundaries)
AssertionError: 2 != 0
======================================================================
FAIL: test_mutants_proposed_json_structure (scripts.cu.tests.test_g_disk_size_argv.ProposedMutantsStructureTests.test_mutants_proposed_json_structure)
AssertionError: 0 != 1 : Mutant prop.gds-nopin.argv_strip_noop find string must occur exactly once in scripts/cu/g_disk_size.py, found 0
======================================================================
FAIL: test_breach_still_rc5 (scripts.cu.tests.test_g_disk_size_nopin.NoPin.test_breach_still_rc5)
AssertionError: 2 != 5
======================================================================
FAIL: test_no_pin_any_position (scripts.cu.tests.test_g_disk_size_nopin.NoPin.test_no_pin_any_position)
AssertionError: 2 != 0
Ran 7 tests in 0.344s
FAILED (failures=6)
```

3. **Mutant `prop.gds-nopin.argv_strip_startswith`**
```
Precheck rc: 0
Oracle rc: 1
Oracle output:
F..F...
======================================================================
FAIL: test_no_pin_positions (scripts.cu.tests.test_g_disk_size_argv.ArgvAndCapTests.test_no_pin_positions)
AssertionError: 0 != 2
======================================================================
FAIL: test_mutants_proposed_json_structure (scripts.cu.tests.test_g_disk_size_argv.ProposedMutantsStructureTests.test_mutants_proposed_json_structure)
AssertionError: 0 != 1 : Mutant prop.gds-nopin.argv_strip_noop find string must occur exactly once in scripts/cu/g_disk_size.py, found 0
Ran 7 tests in 0.717s
FAILED (failures=2)
```

## Limitations
None.

## ABSENT
Nothing could not be established.
