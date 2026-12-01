# Task Report: jq1-a7-fingerprint-gate / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `3fe09b72f4dbe9343d9c159de98274850e7be813` (cloned commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`)
- How source was read: `PROMPT-ID jq1-a7-fingerprint-gate a1 b87c9e5b55dfce51`

## Evidence answers
- **E0 (request_index 0)**: `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- **E1 (request_index 1)**: `    if entry.get("fp_exact") is None:`

## Changes
- `tests/test_jq1_a7_fingerprint_gate.py`: Created test suite reproducing F-ACT-05 defect with real `ax.match` and recording `FakeCdp`. Added expected failures for missing/null `fp_exact` irreversible gate rejection, and a nominal control case with valid exact fingerprint.

## Test output observed
```
xx.
----------------------------------------------------------------------
Ran 3 tests in 0.003s

OK (expected failures=2)
```

Full test suite run:
```
Ran 186 tests in 4.233s

OK (skipped=10, expected failures=6)
```

## Limitations
- VM execution only (label VM applied; no MEASURED timings). No network or real browser used.

## ABSENT
- No live browser interaction, network calls, or GPU usage.
