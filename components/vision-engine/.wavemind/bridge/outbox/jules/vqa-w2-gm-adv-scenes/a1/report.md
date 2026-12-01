# Task Report: vqa-w2-gm-adv-scenes (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `05f98d8426c99470ee7af941ae3020c0f0d74d95`
- Read method: VM clone of repository `oguirado/vision-engine` at commit `05f98d8426c99470ee7af941ae3020c0f0d74d95`.

## Evidence answers
- E0 (request_index 0): `3d4adc0a822f41d1c0f50ecd1884c0e1de0d048bb09f8a245cd0549ada2f3d04`
- E1 (request_index 1): `    _ops.set(0)`

## Changes
- `eval/v2x/adv_gm.py`: Implemented targeted adversarial DEV-only scene generator `cases()` and evaluation scorer `score()`, along with CLI support (`python3 -m eval.v2x.adv_gm --variant <module>`). Covers all required adversarial scene kinds (`flat_window_drag`, `two_motions`, `big_scroll_1080p`, `chrome_clock`, `periodic_text`, `bare_caret`).
- `tests/test_v2x_adv_gm.py`: Implemented unit tests verifying determinism, shape/dtype contracts, independent pixel truth checks, toy oracle scoring, wrong vector scoring, and error handling for raising modules. Excludes 1080p lazy scenes by default during unit tests.

## Test output observed
```
python3 -m unittest tests.test_v2x_adv_gm
......
----------------------------------------------------------------------
Ran 6 tests in 0.172s

OK
```

CLI test against `eval.v2x.gm_bands_hv`:
```json
{
  "error": null,
  "kinds": {
    "bare_caret": {
      "exact": 0,
      "pairs": 3,
      "silent": 3,
      "static_relabels": 0,
      "wrong_vectors": 0
    },
    "big_scroll_1080p": {
      "exact": 3,
      "pairs": 4,
      "silent": 1,
      "static_relabels": 0,
      "wrong_vectors": 0
    },
    "chrome_clock": {
      "exact": 0,
      "pairs": 3,
      "silent": 3,
      "static_relabels": 0,
      "wrong_vectors": 0
    },
    "flat_window_drag": {
      "exact": 4,
      "pairs": 4,
      "silent": 0,
      "static_relabels": 0,
      "wrong_vectors": 0
    },
    "periodic_text": {
      "exact": 4,
      "pairs": 4,
      "silent": 0,
      "static_relabels": 0,
      "wrong_vectors": 0
    },
    "two_motions": {
      "exact": 3,
      "pairs": 3,
      "silent": 0,
      "static_relabels": 0,
      "wrong_vectors": 0
    }
  },
  "status": "OK",
  "total": {
    "exact": 14,
    "pairs": 21,
    "silent": 7,
    "static_relabels": 0,
    "wrong_vectors": 0
  }
}
```

## Limitations
- VM timing labelled as VM.

## ABSENT
- None.
