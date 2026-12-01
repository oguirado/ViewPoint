# Task Report: wa1-jules-store-pins (attempt a1)

## Source evidence
Read repository `oguirado/wender-agent` at ref `bridge/integration` (observed commit `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9`).
PROMPT-ID: `PROMPT-ID wa1-jules-store-pins a1 7afa295eddce4444`

Bound files read at ref `bridge/integration`:
- `llms.txt`
- `AGENTS.md`
- `docs/STATE.md`
- `hyperbooks/HB-WA-a0-arch/book.md`
- `wender/state/schema.py`
- `tests/test_repo_conventions.py`
- `tests/test_layers.py`
- `tools/anchors.py`
- `wender/remember/program_map.py`
- `wender/remember/skills.py`
- `.wavemind/bridge/inbox/jules/wa1-jules-store-pins/a1/task.md`

## Evidence answers
- **E0 (request_index 0)**:
  `def admit(skill):`

## Changes
- `tests/test_wa1_store_pins.py`: Added 11 adversarial pin unit tests verifying all specified attack list items and contract requirements for `wender.remember.store.Store`:
  1. `test_truncated_last_line_without_newline`: Verifies `StoreCorrupt` is raised when loading a file with a truncated record lacking a trailing newline.
  2. `test_empty_file_loads_as_initial_state`: Verifies empty `.jsonl` files load as fresh initial state without crashing or raising errors.
  3. `test_wrong_line_sha256_raises_corrupt`: Verifies `StoreCorrupt` is raised when `line_sha256` digest is invalid.
  4. `test_duplicate_and_non_increasing_seq_raises_corrupt`: Verifies `StoreCorrupt` is raised for duplicate or non-increasing sequence numbers.
  5. `test_storage_law_nested_forbidden_key_3_levels_deep`: Verifies `StoreRefused` is raised when forbidden frame keys are present at deep nesting levels.
  6. `test_storage_law_bytes_inside_list`: Verifies `StoreRefused` is raised when binary types (`bytes`, `bytearray`, `memoryview`) are inside lists.
  7. `test_float_in_body_refused_by_dumps_or_store`: Verifies floats in map or skill bodies are rejected.
  8. `test_unicode_program_names_roundtrip`: Verifies non-ASCII unicode program names roundtrip byte-identically.
  9. `test_compact_interrupted_stray_temp_file_ignored`: Verifies stray temporary compaction files in the store directory are ignored during loading.
  10. `test_two_store_instances_strictly_increasing_seq`: Verifies multiple `Store` instances operating on the same directory maintain strictly increasing sequence numbers.
  11. `test_load_skills_returns_sorted_by_id`: Verifies `load_skills()` returns records sorted by skill ID.

## Test output observed
VM test output for `python3 -m unittest discover -s tests -t .`:
```
....................s...............................
----------------------------------------------------------------------
Ran 68 tests in 0.600s

OK (skipped=1)
```

VM test output for target tests (`python3 -m unittest tests.test_wa1_store_pins tests.test_remember_store tests.test_repo_conventions tests.test_layers`):
```
....................................
----------------------------------------------------------------------
Ran 36 tests in 0.409s

OK
```

Timing labeled as VM per task instructions.

## Limitations
None.

## ABSENT
None.
