# Report for jq1-a5-ambiguity-floor-test-a (attempt a1)

## Source evidence
Read source at requested ref `bridge/integration`, observed commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`.
PROMPT-ID: `PROMPT-ID jq1-a5-ambiguity-floor-test-a a1 be23d78b5fe08d64`

## Evidence answers
- **E0 (request_index 0)**: `b00888bc44e501004b6f36dbec231c0fb741a246dd04e34f364df8dad6a1c03c`
- **E1 (request_index 1)**: `            "actionable": n["role"] in actionable_roles and dict(n["attrs"]).get("disabled") != "true",`
- **E2 (request_index 2)**: `def snapshot_sha(nodes, with_state=True):`

## Changes
- `tests/test_jq1_a5_ambiguity_floor_test_a.py`: Created unit test proving enabled-versus-disabled pixel ambiguity floor using `FakeVisionEngine`, `Frame`, `ax.prune`, `schema.build_state`, and `fuse_regions`.

## Test output observed
```
.
----------------------------------------------------------------------
Ran 1 test in 0.015s

OK
```

All 184 tests across the repository pass cleanly:
```
Ran 184 tests in 4.205s

OK (skipped=10, expected failures=4)
```

## Limitations
None. All requirements met using stdlib only.

## ABSENT
None.
