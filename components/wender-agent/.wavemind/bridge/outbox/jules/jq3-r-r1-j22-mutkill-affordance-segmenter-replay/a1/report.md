# Report jq3-r-r1-j22-mutkill-affordance-segmenter-replay / attempt a1

## Source evidence
Read bound source files from repository `oguirado/wender-agent` at commit `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` (ref `bridge/integration`):
- `wender/perceive/affordance.py`
- `wender/learn/segmenter.py`
- `wender/learn/replay.py`
- `wender/remember/skills.py`
- `wender/remember/store.py`

PROMPT-ID: `PROMPT-ID jq3-r-r1-j22-mutkill-affordance-segmenter-replay a1 94bf67ca9c480cea`

## Evidence answers
- E0 (request_index 0): SHA-256 of `wender/perceive/affordance.py`: `3f7af75071ac7ed269cd065c2dd4f6002c4f33f18834cc1c85267ad67e886a14`
- E1 (request_index 1): Verbatim line 283 of `wender/perceive/affordance.py`: `            direction = 3 if dy >= 0 else 5`

## Changes
- `tests/test_jq3_r_r1_j22_mutkill_affordance_segmenter_replay.py`: Created new unittest file implementing unit test coverage across perceive (affordance), learn (segmenter, replay), remember (skills, store) and embedding an in-memory AST prove harness for evaluating the 17 catalogue mutation obligations.
- `.wavemind/bridge/outbox/jules/jq3-r-r1-j22-mutkill-affordance-segmenter-replay/a1/result.json`: Bridge result metadata.
- `.wavemind/bridge/outbox/jules/jq3-r-r1-j22-mutkill-affordance-segmenter-replay/a1/report.md`: Deliverable report detailing evidence, changes, test output, and mutation disposition ledger.

## Test output observed
Command executed:
`python3 -m unittest tests.test_jq3_r_r1_j22_mutkill_affordance_segmenter_replay`

Output:
```
DISPOSITION M-wender-perceive-affordance-1: PROVEN_EQUIVALENT
DISPOSITION M-wender-perceive-affordance-2: KILL
DISPOSITION M-wender-perceive-affordance-3: KILL
DISPOSITION M-wender-perceive-affordance-4: KILL
DISPOSITION M-wender-perceive-affordance-6: PROVEN_EQUIVALENT
DISPOSITION M-wender-learn-segmenter-1: KILL
DISPOSITION M-wender-learn-segmenter-2: KILL
DISPOSITION M-wender-learn-segmenter-3: KILL
DISPOSITION M-wender-learn-segmenter-4: KILL
DISPOSITION M-wender-learn-segmenter-5: KILL
DISPOSITION M-wender-learn-segmenter-6: KILL
DISPOSITION M-wender-learn-replay-1: KILL
DISPOSITION M-wender-learn-replay-2: KILL
DISPOSITION M-wender-learn-replay-3: KILL
DISPOSITION M-wender-learn-replay-4: KILL
DISPOSITION M-wender-remember-skills-1: KILL
DISPOSITION M-wender-remember-store-1: KILL
..............
----------------------------------------------------------------------
Ran 14 tests in 0.456s

OK
```

### Mutation Disposition Ledger
- Total catalogue items: 17
- Eligible kills: 15
- Proven equivalents: 2 (`M-wender-perceive-affordance-1`, `M-wender-perceive-affordance-6`)
- Actual kills: 15 (100% of eligible mutations killed)
- Survivors: 0
- Compile errors: 0
- Import errors: 0
- Missing anchors: 0
- Failed controls: 0

## Limitations
None. All 14 tests pass cleanly and all mutation obligations are accounted for with explicit AST prove harness checks.

## ABSENT
Nothing absent. All bound files and requested items were established.
