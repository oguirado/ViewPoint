# Report for vqa-f-ramws-helpers-unit / a1

## Source evidence
Read source from ref `bridge/integration` (commit `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`).

## Evidence answers
- E0 (request_index 0): `673e98915d60173d5dec86450b5cf88808dc8b03f0c5cad7e3300a8c5eec436e`
- E1 (request_index 1): `def _unesc(s):`

## Changes
- `tests/test_ramws_helpers_unit.py`: Added unit tests covering all 8 private helper functions in `vadapt/ramws.py`:
  - `_unesc`: Decodes octal escapes from `/proc/mounts` fields and handles plain text without escapes.
  - `is_ram_fs`: Verifies mountinfo parsing for `tmpfs` and `ramfs` as well as non-ramfs mounts and longest prefix matching.
  - `_name`: Asserts acceptance of valid names and rejection of invalid names (`.`, `..`, empty, leading dots, slashes, overlong, non-string types) with exact error `E_RAM_ESCAPE`.
  - `_tree_bytes`: Measures block byte totals without following symlinks and handles non-existent paths.
  - `_owner`: Validates parsing `owner.json` for current owner and returns `None` for missing files, directories, invalid JSON, or wrong UID.
  - `_try_lock`: Asserts behavior for missing lock file, free lock, and held lock.
  - `_rollback`: Confirms removal of run directory and empty parent directories up to two levels without deleting non-empty parent directories.
  - `_int_id`: Asserts valid positive integers / `None` and rejection of booleans, negatives, floats, overlong ints, and strings with exact error `E_RAM_SHARE`.

## Test output observed
- `python3 -m unittest tests.test_ramws_helpers_unit`:
  Return code: 0
  15 tests passed cleanly.
- `python3 -m unittest tests.test_ramws tests.test_ramws_share`:
  Return code: 1
  Observed failures due to environment limitations (missing `build` directory in repo root for `test_ramws` and missing system `setfacl` binary in VM for `test_ramws_share` ACL tests).

## Limitations
- VM environment lacks system binary `setfacl`, which causes ACL tests in `test_ramws_share.py` to fail as expected when setfacl is absent.
- No files modified outside designated exclusive paths.

## ABSENT
- None.
