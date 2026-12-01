# Task Report: jq2a-m7-j4-vision-multiwin-scorecard-metrics (Attempt a1)

## Source evidence
- Bound sources read at ref `bridge/integration` (observed commit `e7bc08675995c29a68ef8b5e05eb893cf534a057`):
  - `eval/v2eval/run.py`
  - `eval/v2eval/chain.py`
  - `eval/v2eval/diagnostic.py`
  - `eval/v2eval/postpass.py`
  - `eval/gui_synth/score.py`
  - `eval/honesty/metrics.py`

## Evidence answers
- **E0 (request_index 0):** `a48781c021ed5df53580356a705146dac2e7eb10d24725c2c455b31de9ade86d`
- **E1 (request_index 1):** `"""Reproduce sealed DEV, then score RAM-only prototype claims; never unseal TEST.`
- **E2 (request_index 2):** `49c4183d14e63b2f48bcf65da5ce1ba519368eac0878be8384c802816235f267`
- **E3 (request_index 3):** `def aggregate(results):`

## Changes
- Created `tests/test_jq2a_m7_j4_vision_multiwin_scorecard_metrics.py`:
  - Implements canonical dataclass records (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`, `Scenario`, `WindowEvidence`, `TrialReport`, `Scorecard`) with exact required field ordering.
  - Implements `FakeClock` fixture.
  - Implements contract reference predicate and negative mutants for Gate G M7 4 (elementwise sum pooling of confusion integer counts vs average ratio mutant, replacing missing null with zero mutant, rejecting missing or mixed seals, duplicate or foreign identities, and absent frame support).
  - Implements owner module prober `@probe_owner_symbol` targeting `eval.v2eval.multiwin_scorecard` (`score_windows`, `canonical_bytes`, `WindowEvidence`, `Scorecard`), applying `unittest.expectedFailure` while absent and verifying owner behavior when present.

## Test output observed
```
python3 -m unittest tests.test_jq2a_m7_j4_vision_multiwin_scorecard_metrics
............xxxxxxx
----------------------------------------------------------------------
Ran 19 tests in 0.003s

OK (expected failures=7)
```

## Limitations
- None.

## ABSENT
- None.
