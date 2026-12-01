# Report: Task os-g-hard-start-dupkeys / Attempt a1

## Task Summary
- **Task ID**: os-g-hard-start-dupkeys
- **Attempt**: a1
- **Agent/Role**: jules (builder)
- **Objective**: Mutant hardening for LOW finding ADC2-W6A-05 (START duplicate key rejection in `bench/oracle/sampler.py`). Add `bench/oracle/tests/test_sampler_start_hard.py` with standard library unittest testing START duplicate key cases, non-blocking FIFOs, symlinks, second hard links, boundary checks, negative `t_us_of` floor division, and structural checks on proposed mutants. Also check `bench/wl/driver.py` marker readers for duplicate key acceptance.

## Source evidence
- **Requested ref**: `bridge/integration`
- **Observed commit**: `c903311459dbefd32790f262377408ad4ea326b4`
- **PROMPT-ID line**: `PROMPT-ID os-g-hard-start-dupkeys a1 9d62f5134b4d0185`

## Evidence answers
- **E0 (request_index 0)**: `fb717a27578c59e7cc57781a94d4c42b044b5592aac6a9c9792338cad8891b12`
- **E1 (request_index 1)**: `def _no_dup_keys(pairs):`

## Changes
1. **`bench/oracle/tests/test_sampler_start_hard.py`**:
   - Implemented `StartDuplicateKeysHardening` test case on temporary run directories:
     - Refusal of duplicate `t0_ns` with equal values.
     - Refusal of duplicate `run_nonce`.
     - Refusal of duplicate `schema`.
     - Refusal of duplicate key inside a nested object.
     - Acceptance of keys differing only by case (`foo` vs `FOO`).
     - Refusal of `t0_ns` booleans (`true` / `false`).
     - Refusal of `t0_ns` floats (`1.0`).
     - Refusal of `run_nonce` invalid formats (lengths 31, 33, uppercase hex).
     - Boundary size tests: START file of 4096 bytes accepted, 4097 bytes refused.
     - Refusal of symlinks.
     - Refusal of non-blocking FIFOs without hanging.
     - Refusal of files with a second hard link (`st_nlink > 1`).
     - Negative offset tests for `t_us_of` floor division (`-1500 // 1000 == -2`).
   - Implemented `ProposedMutantsValidation` test case verifying proposed mutants JSON schema (`os.cu.mutants/v1`), task gate oracle command, ID prefixes, and single-occurrence find strings.

2. **`scripts/cu/mutants_proposed/os-g-hard-start-dupkeys.json`**:
   - Added proposed mutants with schema `os.cu.mutants/v1`:
     - `prop.start-dupkeys.no_dup_keys_last_wins`: Replaces `_no_dup_keys` logic with `dict(pairs)`.
     - `prop.start-dupkeys.case_insensitive_dup_refused`: Replaces exact case key matching with case-folded matching.
     - `prop.start-dupkeys.size_limit_4097`: Changes size limit check from 4096 to 4097 bytes.
     - `prop.start-dupkeys.t0_ns_allow_bool`: Replaces `type(...) is not int` with `not isinstance(..., int)`.
     - `prop.start-dupkeys.t_us_int_div`: Replaces `// 1000` floor division with `int(... / 1000)` float division.

## Findings
- **`bench/wl/driver.py` marker readers**:
  - Line 265 (`r = json.loads(got[0])` in `_analyze_chunk` for READY markers): parses JSON without `object_pairs_hook=_no_dup_keys`. Standard `json.loads` accepts duplicate keys in READY markers (last-wins behavior).
  - Line 336 (`r = json.loads(got[0])` in `_read_start_info` for START markers): parses JSON without `object_pairs_hook=_no_dup_keys`. Standard `json.loads` accepts duplicate keys in START markers read by `driver.py`.
  - As instructed by the task card, duplicate key refusal was NOT tested against `bench/wl/driver.py` marker readers and is recorded here as a finding.

## Test output observed

### Unmutated codebase gate test:
```
python3 -B -m unittest bench.oracle.tests.test_sampler_start_hard bench.oracle.tests.test_sampler
Ran 33 tests in 0.077s
OK
```

### Mutant 1: `prop.start-dupkeys.no_dup_keys_last_wins`
```
FAIL: test_duplicate_nested_key_refused
FAIL: test_duplicate_run_nonce_refused
FAIL: test_duplicate_schema_refused
FAIL: test_duplicate_t0_ns_equal_values_refused
FAIL: test_start_duplicate_keys_refused
Ran 33 tests in 0.077s - FAILED (failures=6)
```

### Mutant 2: `prop.start-dupkeys.case_insensitive_dup_refused`
```
ERROR: test_case_differing_keys_accepted
Ran 33 tests in 0.075s - FAILED (failures=1, errors=1)
```

### Mutant 3: `prop.start-dupkeys.size_limit_4097`
```
FAIL: test_start_file_size_boundary
Ran 33 tests in 0.071s - FAILED (failures=2)
```

### Mutant 4: `prop.start-dupkeys.t0_ns_allow_bool`
```
FAIL: test_t0_ns_bool_refused
Ran 33 tests in 0.073s - FAILED (failures=2)
```

### Mutant 5: `prop.start-dupkeys.t_us_int_div`
```
FAIL: test_t_us_of_floor_division_negative_offsets
Ran 33 tests in 0.073s - FAILED (failures=2)
```

## Limitations
- None.

## ABSENT
- None.
