# SN-A-REVIEW-PROTOCOL-Q1R5

**Offline viewing gate passed. PERF launch remains blocked at `mandatory_playback`.** The current rule `rp4.viewing.v2-native-frames` uses the supplied native PNGs in chronological order and their presentation times. `pixel_access` reports access to those pixels. `PLAYBACK_UNAVAILABLE` records an optional playback limitation. Media, token, digest, seal, quotation, and leakage checks remain active. [Implementation](rpr_panel.py) · [Protocol](protocol/PROTOCOL.json)

| Verification | Outcome [MEASURED] |
|---|---|
| `./check.sh positive --viewing-only` | Exit 0. The 47/47-frame response sealed as seen with `PLAYBACK_UNAVAILABLE`. Its scripted score held publication and valid card and quote checks passed. |
| `./check.sh negative --viewing-only` | Exit 1. Responses with 46/47 or 0/47 frames gave `CANNOT_SEE`. Bad tokens and digests, a missing PNG, and a changed PNG also gave `CANNOT_SEE`. The gate refused mandatory playback in the preamble, context, and task before dispatch. |
| Preamble and prompt packs | `rp4.viewing-preamble.v2` measured 5,117 o200k tokens and 23,291 bytes. The common prefix was byte-identical across 18 packs, which measured 6,613–8,681 tokens. Leakage hits were 0. |
| Regression checks | Reverified 67 seals and 12 cards in the review lane and both cited PERF receipts. The scripted driver sealed 4 blind responses, accepted 2 cards, and verified 2 judgments. Q1 comparator exits were 0 and 1. |

The cited PERF baseline attempt `retry-ea9ca78df4c9acb1`, pack `7196150e69d4bf9c`, retains its archived preamble and original `VIEWING_UNAVAILABLE` responses. Both cited receipts attest to a record that reported 60 opened frames and `pixel_access: false` [MEASURED]. [Historical recheck](evidence/q1r5/historical-recheck.jsonl)

- `viewer-1`, `carbon-high-read`, `gemini-4-carbon-high`. Receipt SHA-256 `3d89b4f24156841f22c9e081a00c6e9cc01be7b6821ea606a81d3e96b2b1e3e7`. [Response](../performance/baseline/review/attempts/retry-ea9ca78df4c9acb1/panel/7196150e69d4bf9c/blind/segment-01/viewer-1/response.json) · [Receipt](../performance/baseline/review/attempts/retry-ea9ca78df4c9acb1/panel/7196150e69d4bf9c/blind/segment-01/viewer-1/wave-a0/receipts/slot_001.receipt.json)
- `viewer-2`, `hydrogen-read`, `gemini-4-hydrogen-medium`, with `--effort medium`. Receipt SHA-256 `d745c786173063404db90a0ac131ca74d92ce142e0423a714abe6911ff19f915`. [Response](../performance/baseline/review/attempts/retry-ea9ca78df4c9acb1/panel/7196150e69d4bf9c/blind/segment-01/viewer-2/response.json) · [Receipt](../performance/baseline/review/attempts/retry-ea9ca78df4c9acb1/panel/7196150e69d4bf9c/blind/segment-01/viewer-2/wave-a0/receipts/slot_001.receipt.json)

The PERF adapter outside this write surface injects mandatory playback, rewrites `pixel_access`, and requires `VIEWED_1X_COMPLETE` before release. Fresh `baseline` and `layout-replay` launches are blocked by that dependency. New live receipts and full replay-suite results are **AUSENTE**. The focused gate used scripted observers and ran inside the scoped limits during the Toro lease. RAM admission projected 43.58 GiB of headroom [MEASURED]. [PERF adapter](../performance/panel_adapter.py) · [Manifest](MANIFEST.json)
