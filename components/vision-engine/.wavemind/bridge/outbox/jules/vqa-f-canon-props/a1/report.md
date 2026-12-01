# Report for Task vqa-f-canon-props / Attempt a1

## Source evidence
Read source file `visioncore/canon.py` at ref `bridge/integration` (observed commit `af479f741c52132449ad4ae67488d05db2c8fca4`).
PROMPT-ID: `PROMPT-ID vqa-f-canon-props a1 fcfb76c16c1a51f1`

## Evidence answers
- E0 (request_index 0): `43d6d0ff79641a4f524a82e799c0b14f5c68c01f9359acbff9324c73bbcd4107`
- E1 (request_index 1): `def is_canonical(text):`

## Changes
- `tests/test_canon_props.py`: Created unit tests for all canonical JSON and hashing helper functions in `visioncore/canon.py` (`dumps`, `loads`, `is_canonical`, `sha256_bytes`, `sha256_obj`, `write_atomic`, `load_schema`). Included fuzz testing over seeds 0..19, key order hash invariance, rejection of floats and malformed input with exact error code assertions, staging file cleanup checks for `write_atomic`, and valid/invalid schema loading.

## Test output observed
```
$ python3 -m unittest tests.test_canon_props
..................
----------------------------------------------------------------------
Ran 18 tests in 0.009s (VM)

OK

$ python3 -m unittest tests.test_registry
.......................
----------------------------------------------------------------------
Ran 23 tests in 0.020s (VM)

OK
```

## Limitations
None encountered.

## ABSENT
Nothing. All required items established successfully.
