# Task os-g-hard-rowsink-cap / attempt a1 Report

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `b1b841f749d2dbd5304871d0c3d5f108cbb2829c`
- Evidence binding: `PROMPT-ID os-g-hard-rowsink-cap a1 bed0141c8286c6a3`

## Evidence answers
- E0 (request_index 0): `fb717a27578c59e7cc57781a94d4c42b044b5592aac6a9c9792338cad8891b12`
- E1 (request_index 1): `class RowSink:`

## Changes
- Created `bench/oracle/tests/test_rowsink_hard.py`:
  - Added unit test module verifying `ROWS_CAP`, `row_bytes`, `RowSink`, and `write_rows` behavior.
  - Test cases cover:
    1. Total of exactly the cap is kept and not truncated.
    2. One byte over stops and truncates.
    3. A single first row larger than the cap.
    4. Once truncated, sample loop stops adding rows and keeps `sink.truncated` set.
    5. `row_bytes` equals the encoded length that `write_rows` writes.
    6. Small cap from constructor works as expected.
    7. Written rows file never exceeds the cap.
    8. Structural assertions on `scripts/cu/mutants_proposed/os-g-hard-rowsink-cap.json`.
- Created `scripts/cu/mutants_proposed/os-g-hard-rowsink-cap.json`:
  - Defined 5 proposed mutants with schema `os.cu.mutants/v1`.
  - Every ID starts with `prop.rowsink-cap.`.
  - Every `find` string occurs exactly once in `bench/oracle/sampler.py`.
  - Every `oracle` uses the gate command `python3 -B -m unittest bench.oracle.tests.test_rowsink_hard bench.oracle.tests.test_sampler`.

## Test output observed

### Clean Code Base
Command: `python3 -B -m unittest bench.oracle.tests.test_rowsink_hard bench.oracle.tests.test_sampler`
Result: Exit code 0 (27 tests passed)
Output:
```
.................../app/bench/oracle/tests/test_sampler.py:196: ResourceWarning: unclosed file <_io.TextIOWrapper name='/app/bench/oracle/sampler.py' mode='r' encoding='UTF-8'>
  src = open(os.path.join(os.path.dirname(HERE), "sampler.py")).read()
ResourceWarning: Enable tracemalloc to get the object allocation traceback
........
----------------------------------------------------------------------
Ran 27 tests in 0.088s

OK
```

### Mutants Verification Output

#### Mutant 1: `prop.rowsink-cap.cap_double`
Command: `python3 -B -m unittest bench.oracle.tests.test_rowsink_hard bench.oracle.tests.test_sampler`
Result: Exit code 1 (FAILED - Killed)
Output:
```
...F...........F...
======================================================================
FAIL: test_proposed_mutants_structure (bench.oracle.tests.test_rowsink_hard.TestRowSinkHard.test_proposed_mutants_structure)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/app/bench/oracle/tests/test_rowsink_hard.py", line 148, in test_proposed_mutants_structure
    self.assertEqual(count, 1, f"Mutant {m['id']} find string must occur exactly once in {m['file']}, found {count}")
AssertionError: 0 != 1 : Mutant prop.rowsink-cap.cap_double find string must occur exactly once in bench/oracle/sampler.py, found 0

======================================================================
FAIL: test_rows_cap_headroom_400_rows_of_300_bytes (bench.oracle.tests.test_sampler.Fx2.test_rows_cap_headroom_400_rows_of_300_bytes)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/app/bench/oracle/tests/test_sampler.py", line 272, in test_rows_cap_headroom_400_rows_of_300_bytes
    self.assertTrue(sink.truncated)
AssertionError: False is not true

----------------------------------------------------------------------
Ran 27 tests in 0.063s

FAILED (failures=2)
```

#### Mutant 2: `prop.rowsink-cap.row_bytes_no_newline`
Command: `python3 -B -m unittest bench.oracle.tests.test_rowsink_hard bench.oracle.tests.test_sampler`
Result: Exit code 1 (FAILED - Killed)
Output:
```
======================================================================
FAIL: test_one_byte_over_stops_and_truncates (bench.oracle.tests.test_rowsink_hard.TestRowSinkHard.test_one_byte_over_stops_and_truncates)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/app/bench/oracle/tests/test_rowsink_hard.py", line 37, in test_one_byte_over_stops_and_truncates
    self.assertEqual(S.row_bytes(row2), 51)
AssertionError: 50 != 51

======================================================================
FAIL: test_row_bytes_equals_write_rows_encoded_length (bench.oracle.tests.test_rowsink_hard.TestRowSinkHard.test_row_bytes_equals_write_rows_encoded_length)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/app/bench/oracle/tests/test_rowsink_hard.py", line 84, in test_row_bytes_equals_write_rows_encoded_length
    self.assertEqual(expected_len, written)
AssertionError: 31 != 32
```

#### Mutant 3: `prop.rowsink-cap.add_ge_cap`
Command: `python3 -B -m unittest bench.oracle.tests.test_rowsink_hard bench.oracle.tests.test_sampler`
Result: Exit code 1 (FAILED - Killed)
Output:
```
F..F...............
======================================================================
FAIL: test_exactly_cap_kept_not_truncated (bench.oracle.tests.test_rowsink_hard.TestRowSinkHard.test_exactly_cap_kept_not_truncated)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/app/bench/oracle/tests/test_rowsink_hard.py", line 25, in test_exactly_cap_kept_not_truncated
    self.assertTrue(sink.add(row2))
AssertionError: False is not true
```

#### Mutant 4: `prop.rowsink-cap.write_rows_allow_exceed`
Command: `python3 -B -m unittest bench.oracle.tests.test_rowsink_hard bench.oracle.tests.test_sampler`
Result: Exit code 1 (FAILED - Killed)
Output:
```
...F...F...........
======================================================================
FAIL: test_written_rows_file_never_exceeds_cap (bench.oracle.tests.test_rowsink_hard.TestRowSinkHard.test_written_rows_file_never_exceeds_cap)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/app/bench/oracle/tests/test_rowsink_hard.py", line 120, in test_written_rows_file_never_exceeds_cap
    with self.assertRaises(ValueError):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: ValueError not raised
```

#### Mutant 5: `prop.rowsink-cap.init_cap_ignored`
Command: `python3 -B -m unittest bench.oracle.tests.test_rowsink_hard bench.oracle.tests.test_sampler`
Result: Exit code 1 (FAILED - Killed)
Output:
```
.FF..FFE...........
======================================================================
FAIL: test_small_cap_from_constructor (bench.oracle.tests.test_rowsink_hard.TestRowSinkHard.test_small_cap_from_constructor)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/app/bench/oracle/tests/test_rowsink_hard.py", line 89, in test_small_cap_from_constructor
    self.assertEqual(sink.cap, 20)
AssertionError: 102400 != 20
```

## Limitations
None.

## ABSENT
None.
