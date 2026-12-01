# Report for jq1-a8-schema-no-float-dict-keys (attempt a1)

## Source evidence
- Read source files at ref `bridge/integration` (observed commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`).
- PROMPT-ID nonce `04d882cdd9e1121b`.

## Evidence answers
- **E0 (request_index 0)**: `3f97bf979a649313c48ab5e9bc7a5474c60c75a9ae53155a31e23deb6239994f`
- **E1 (request_index 1)**: `def _no_float(o, path="$"):`

## Changes
- `tests/test_jq1_a8_schema_no_float_dict_keys.py`:
  - Created integer-only serialization boundary unittest tests for D-A8-06 in `schema.dumps` and `_no_float`.
  - Added passing controls:
    - Rejection of nested float value under `a`, sequence index `0`, `b` raising `StateError` identifying `$.a[0].b`.
    - Rejection of `inf`, `-inf`, and `nan` float values raising `StateError`.
  - Added separate expected-failure test methods (marked `@unittest.expectedFailure` with defect comment D-A8-06):
    - Rejection of top-level float key `1.5` requiring `StateError`.
    - Rejection of nested float key `0.25` under `"outer"` requiring `StateError`.
    - Rejection of float-key dictionary inside a list requiring `StateError`.
    - Rejection of mixed float/string keys requiring `StateError` (preventing raw `TypeError` leak or float key stringification).
- `.wavemind/bridge/outbox/jules/jq1-a8-schema-no-float-dict-keys/a1/result.json`: Bridge result metadata file.
- `.wavemind/bridge/outbox/jules/jq1-a8-schema-no-float-dict-keys/a1/report.md`: Bridge report file.

## Test output observed
Running `python3 -m unittest -v tests.test_jq1_a8_schema_no_float_dict_keys`:
```
test_float_key_in_list_rejected (tests.test_jq1_a8_schema_no_float_dict_keys.TestSchemaNoFloatDictKeys.test_float_key_in_list_rejected) ... expected failure
test_infinity_and_nan_values_rejected (tests.test_jq1_a8_schema_no_float_dict_keys.TestSchemaNoFloatDictKeys.test_infinity_and_nan_values_rejected)
Passing control: infinity and NaN float values raise StateError. ... ok
test_mixed_float_string_keys_rejected (tests.test_jq1_a8_schema_no_float_dict_keys.TestSchemaNoFloatDictKeys.test_mixed_float_string_keys_rejected) ... expected failure
test_nested_float_key_rejected (tests.test_jq1_a8_schema_no_float_dict_keys.TestSchemaNoFloatDictKeys.test_nested_float_key_rejected) ... expected failure
test_nested_float_value_rejected_with_exact_path (tests.test_jq1_a8_schema_no_float_dict_keys.TestSchemaNoFloatDictKeys.test_nested_float_value_rejected_with_exact_path)
Passing control: nested float value under a, sequence index zero, b ... ok
test_top_level_float_key_rejected (tests.test_jq1_a8_schema_no_float_dict_keys.TestSchemaNoFloatDictKeys.test_top_level_float_key_rejected) ... expected failure

----------------------------------------------------------------------
Ran 6 tests in 0.002s

OK (expected failures=4)
```

## Limitations
None.

## ABSENT
None.
