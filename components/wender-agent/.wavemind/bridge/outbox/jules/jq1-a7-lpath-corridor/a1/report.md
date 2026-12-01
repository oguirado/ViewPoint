# Report jq1-a7-lpath-corridor / a1

## Source evidence
Read source files at ref `bridge/integration` (commit `1c17c27dc996c68a9b287f26694b3d328aeb9bd8`):
- `wender/act/cdp_executor.py`
- `wender/act/coordinates.py`
- `docs/spec/KNOWN_ISSUES_P1_WEB.md`
Prompt evidence: `PROMPT-ID jq1-a7-lpath-corridor a1 2b2ce5b2fa326674`

## Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `            cdp.send(`

## Changes
- `tests/test_jq1_a7_lpath_corridor.py`: Created unit test suite pinning proposed `lpath_click` action and corridor navigation.
  - Implemented inline `FakeCdp` test double recording CDP transport commands and modeling menu state and `checked` attribute update based on pointer movement corridors.
  - Built local pruned-style target node fixture matching all required fields (`id="target"`, `backend_id=101`, `role="button"`, `name="Send"`, `depth=1`, `ancestors=("main",)`, `attrs=()`, `ordinal=0`, `cardinality=1`, `box=[90, 70, 20, 20]`).
  - Added `@unittest.expectedFailure` tests pinning proposed `lpath_click` action for right-opening submenu (origin 20,20), left-opening submenu (origin 180,20), and failed verification on menu closure when vertical-first movement crosses unrelated parent rows.
  - Added nominal control test `test_nominal_node_fixture_and_fake_cdp` outside `@unittest.expectedFailure`.

## Test output observed
VM execution of acceptance gate `python3 -m unittest tests.test_jq1_a7_lpath_corridor`:
```
 xx.x
----------------------------------------------------------------------
Ran 4 tests in 0.002s

OK (expected failures=3)
```

Full test suite execution `python3 -m unittest discover -s tests -t .`:
```
 ..............................................sxx.x...xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 187 tests in 4.005s

OK (skipped=10, expected failures=7)
```

VM timing: VM 4.005s.

## Limitations
- `lpath_click` is a proposed action not yet implemented in `wender/act/cdp_executor.py`; tests are correctly pinned under `@unittest.expectedFailure`.

## ABSENT
- None.
