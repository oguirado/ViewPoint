# Report jq2a-m5-j4-def-a2-02-03-04-shadow-guards / a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `e7bc08675995c29a68ef8b5e05eb893cf534a057`
- Mode: `vm_clone`
- Prompt Nonce: `ad65990cf0101133`
- Evidence string: `PROMPT-ID jq2a-m5-j4-def-a2-02-03-04-shadow-guards a1 ad65990cf0101133; cloned e7bc08675995c29a68ef8b5e05eb893cf534a057 at ref bridge/integration`

## Evidence answers
- E0 (request_index 0): `4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe` (SHA-256 of `eval/v2x/gm_bands_hv.py`)
- E1 (request_index 1): `"""Deterministic v2.1 integer global motion and whole-real-tile consensus.` (Line 1 of `eval/v2x/gm_bands_hv.py`)
- E2 (request_index 2): `8f6ebc768b24c89926a903a35283a7176e996ac05883693d096da8173199ee2a` (SHA-256 of `eval/v2x/fl_v3.py`)
- E3 (request_index 3): `89b21523d756deefc3619e4ba5665a95d2a4d31b3dfc72ef96fb8e39b63df805` (SHA-256 of `eval/v2eval/postpass.py`)

## Changes
- Created `tests/test_jq2a_m5_j4_def_a2_02_03_04_shadow_guards.py`:
  - Implements Gate G M5 4 contract harness for motion/chroma/eager hash preservation.
  - Probes owner `eval.v2x.per_window_detector.PerWindowDetector` dynamically with scoped `@unittest.expectedFailure` wrappers.
  - Tests negative mutants (lazy zero hash reuse, mask all motion) and positive control (baseline blink vetoed, moving RGB patch retained).
  - Tests proposed frozen dataclasses and fields contract.
- Created `.wavemind/bridge/outbox/jules/jq2a-m5-j4-def-a2-02-03-04-shadow-guards/a1/result.json`
- Created `.wavemind/bridge/outbox/jules/jq2a-m5-j4-def-a2-02-03-04-shadow-guards/a1/report.md`

## Test output observed
Command: `python3 -m unittest tests.test_jq2a_m5_j4_def_a2_02_03_04_shadow_guards`
Output:
```
 xx....
----------------------------------------------------------------------
Ran 6 tests in 0.006s

OK (expected failures=2)
```

VM timing label: VM (never MEASURED).

## Limitations
- Owner module `eval.v2x.per_window_detector` has not landed yet on `bridge/integration`, so owner tests are expected failures until `jq2a-m5-c1-detector-contexts` merges.

## ABSENT
- None
