# Report jq1-a8-store-read-and-merge-adversarial / attempt a1

## Source evidence
- Repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- Prompt ID / evidence: `PROMPT-ID jq1-a8-store-read-and-merge-adversarial a1 94724635066e0c47`
- Bound source files read:
  - `wender/remember/store.py`
  - `wender/remember/program_map.py`
  - `wender/remember/skills.py`
  - `tests/test_remember_store.py`

## Evidence answers
- E0 (request_index 0): `87f79290276f9eaf9c516635b69c6a86d022cbc6cb80274a246884357815fa6c` (SHA-256 of `wender/remember/store.py` at `bridge/integration`)
- E1 (request_index 1): `    def _read(self, filename):` (line 80 of `wender/remember/store.py` at `bridge/integration` without line terminator)

## Changes
- `tests/test_jq1_a8_store_read_and_merge_adversarial.py`:
  - Created unit test suite for deep JSONL integrity boundary testing of `Store._read`, `Store._maps`, `Store._skills`, and `Store._guard`.
  - Added fixture helper `make_record` to generate valid JSONL line strings with fresh `line_sha256` computed from UTF-8 `schema.dumps` of the unsigned record.
  - Test cases:
    1. Varied record keys (extra keys) in `_read` -> raises `StoreCorrupt("program_map.jsonl line 1: record keys")`.
    2. Schema `wender.store/v0` in `_read` -> raises `StoreCorrupt("program_map.jsonl line 1: schema")`.
    3. Disallowed kind `skill` in `program_map.jsonl` in `_read` -> raises `StoreCorrupt("program_map.jsonl line 1: kind/body")`.
    4. Non-dictionary record body in `_read` -> raises `StoreCorrupt("program_map.jsonl line 1: kind/body")`.
    5. Forbidden frame key containing text leak in `_read` -> raises `StoreCorrupt("program_map.jsonl line 1: forbidden body key: frame")`.
    6. Second line failure after a valid first line record -> raises `StoreCorrupt` attributing line 2.
    7. Map node `seen` value equal to -1 in `_maps` -> raises `StoreCorrupt("program_map.jsonl line 2: seen must be a non-negative integer")`.
    8. Map node `wrong:key` identity mismatch in `_maps` -> raises `StoreCorrupt("program_map.jsonl line 1: node key")`.
    9. Map edge missing required `changed` key in `_maps` -> raises `StoreCorrupt("program_map.jsonl line 2: edge fields")`.
    10. Map edge unknown endpoint `z:z` in `_maps` -> raises `StoreCorrupt("program_map.jsonl line 2: 'unknown state z:z'")`.
    11. Skill record with non-string `id` in `_skills` -> raises `StoreCorrupt("skills.jsonl line 1: skill id must be a string")`.
    12. Cyclic dictionary in skill body passed to `append_skill` -> raises `StoreRefused("cyclic body")` before creating file on disk.
- `.wavemind/bridge/outbox/jules/jq1-a8-store-read-and-merge-adversarial/a1/result.json`: Deliverable task result metadata.
- `.wavemind/bridge/outbox/jules/jq1-a8-store-read-and-merge-adversarial/a1/report.md`: Deliverable summary report.

## Test output observed
VM timing: 0.018s for 12 tests in `tests.test_jq1_a8_store_read_and_merge_adversarial`.
Full test suite timing: 1.609s for 195 tests (`python3 -m unittest discover -s tests -t .`).

```
............
----------------------------------------------------------------------
Ran 12 tests in 0.018s

OK
```

```
..............................................s...............xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 195 tests in 1.609s

OK (skipped=10, expected failures=4)
```

## Limitations
None. All 12 boundary unit tests pass cleanly using standard Python standard library without external dependencies.

## ABSENT
Nothing absent. All required evidences and test criteria were established and verified.
