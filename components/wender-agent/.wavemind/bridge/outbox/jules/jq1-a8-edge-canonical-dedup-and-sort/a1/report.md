# Report: jq1-a8-edge-canonical-dedup-and-sort / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- Nonce: `78785688bbcea26f`

## Evidence answers
- E0 (request_index 0): `50afaa71076ce3999cc80ea61701b0cb08fd92b55cc37dff7ac5183ddd75802e`
- E1 (request_index 1): `    def add_edge(self, pre, action, post, changed=None):`

## Changes
- `tests/test_jq1_a8_edge_canonical_dedup_and_sort.py`: Created unit test module with:
  - `test_passing_controls_dumps_distinguishes_bool_int`: Passing control confirming `schema.dumps` distinguishes boolean `True` from integer `1` in action dicts.
  - `test_passing_controls_edge_multiset_order_independence`: Passing control confirming canonical edge multiset sorting produces equal serialization regardless of insertion order for distinct actions.
  - `test_d_a8_03_boolean_integer_deduplication`: `@unittest.expectedFailure` method for D-A8-03 testing deduplication with boolean/integer flag actions.
  - `test_d_a8_04_changed_tie_breaking`: `@unittest.expectedFailure` method for D-A8-04 testing serialization tie-breaking for edges differing only in `changed` summaries.

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a8_edge_canonical_dedup_and_sort`
- Output:
```
 xx..
----------------------------------------------------------------------
Ran 4 tests in 0.002s

OK (expected failures=2)
```

## VM Timings
- Execution time: 0.002s (VM)

## Limitations
- No source code modifications outside designated write_paths.

## ABSENT
- None.
