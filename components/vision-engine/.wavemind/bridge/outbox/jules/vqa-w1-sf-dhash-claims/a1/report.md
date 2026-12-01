# Task Report: vqa-w1-sf-dhash-claims (a1)

## Source evidence
- Cloned commit: `9637587da02809d2600a8cef0dc99b596e36a046` on branch `bridge/integration`
- Prompt directive line: `PROMPT-ID vqa-w1-sf-dhash-claims a1 d980e37270b96f7c`
- Bound source files read at ref `bridge/integration`:
  - `eval/v2x/README.md`
  - `eval/gui_synth/scenes.py`
  - `eval/gui_synth/gen.py`
  - `tests/test_adv_v2x_contract.py`

## Evidence answers
- E0 (request_index 0): `e360506f30734bfb1e22c66e59531cc9475b530802c5b446a685db12a853a3ea`
- E1 (request_index 1): `KINDS = ('static_clean','aa_jitter','scroll_small','scroll_large','scroll_page',`

## Changes
- `eval/v2x/sf_dhash.py`: Created new screen-fingerprint module implementing `screen_fingerprint(frame)`, `fingerprint_distance(fp1, fp2)`, `same_screen(fp1, fp2)`, and `SF_THRESHOLD = 30`. Downscales input RGB uint8 frames to a 32x18 luma grid via integer block means with boundary overlap smoothing, calculates horizontal (558 bits) and vertical (544 bits) difference hashes, appends a 64-bit thermometer code for global mean luma, and computes distance as the sum of popcounts of XOR.
- `tests/test_v2x_sf_claims.py`: Created new shared claim unittest suite that dynamically discovers all `sf_*` modules in `eval/v2x` using `pkgutil`. Tests API contract, return types, distance self-zero, distance symmetry, threshold agreement, determinism, frame immutability, and 7 attack cases (caret toggle, 1 tile changed, 4px vertical scroll of text page, +1 code value brightness shift, two window layouts, solid black vs solid white, and 1x1 / 4K edge resolutions).
- `.wavemind/bridge/outbox/jules/vqa-w1-sf-dhash-claims/a1/report.md`: Deliverable task report.
- `.wavemind/bridge/outbox/jules/vqa-w1-sf-dhash-claims/a1/result.json`: Deliverable result JSON structure.

## Test output observed
```
[sf_claims] Discovered 1 screen fingerprint variant(s): ['sf_dhash']
[sf_claims] Reporting sf_ variant: sf_dhash
.....
----------------------------------------------------------------------
Ran 5 tests in 1.338s

OK
```

## Limitations
- Python wall time observed in the VM is labeled as VM, never MEASURED.

## ABSENT
- None.
