# Report for Task fx2-f4-j1-program-map-injectivity-and-canonical-edges (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- PROMPT-ID evidence: `PROMPT-ID fx2-f4-j1-program-map-injectivity-and-canonical-edges a1 fd5ac69b35c6e4e9`

Bound files read at ref `bridge/integration`:
- `wender/remember/program_map.py`
- `wender/remember/store.py`
- `docs/spec/jq1_a8_c11_skill_units_and_canonical_map_spec.md`
- `tests/test_jq1_a8_state_key_injectivity.py`
- `tests/test_jq1_a8_edge_canonical_dedup_and_sort.py`
- `tests/test_jq1_a8_program_map_aliasing_and_bounds.py`

## Evidence answers
- E0 (request_index 0): `50afaa71076ce3999cc80ea61701b0cb08fd92b55cc37dff7ac5183ddd75802e`
- E1 (request_index 1): `def state_key(screen_fp, ax_stable_sha):`

## Changes
- `tests/test_fx2_f4_j1_program_map_injectivity_and_canonical_edges.py`: Created test module covering state key injectivity across typed state components, delimiters, control characters, Unicode, and swapped components; nested boolean-vs-integer edge payload deduplication; canonical graph serialization across insertion permutations; nested ownership isolation across access and duplicate insertions; and healthy control tests for missing endpoint rejections, schema dumps, array ordering, and duplicate edge deduplication.
- `.wavemind/bridge/outbox/jules/fx2-f4-j1-program-map-injectivity-and-canonical-edges/a1/result.json`: Bridge task result deliverable.
- `.wavemind/bridge/outbox/jules/fx2-f4-j1-program-map-injectivity-and-canonical-edges/a1/report.md`: Bridge task report deliverable.

## Test output observed
Acceptance gate command executed in VM:
`python3 -m unittest tests.test_fx2_f4_j1_program_map_injectivity_and_canonical_edges`

Observed VM test output and timing:
```text
 xxx...x
----------------------------------------------------------------------
Ran 7 tests in 0.005s

OK (expected failures=4)
```

Timing label: VM (0.005s).
7 tests executed:
- 3 healthy controls passed
- 4 demonstrated defect behaviors marked with `@unittest.expectedFailure` failed as expected

## Limitations
- Production fix for ProgramMap injectivity, canonical sorting, and defensive copying is provided in another batch (`fx2-f4-learn-remember-canonical-skills`). This task creates the specification tests.

## ABSENT
- No external dependencies, frame buffers, or live services were accessed or required.
- No production files were edited outside the designated write paths.
