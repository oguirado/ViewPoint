# SN-C-PERF-LOOK blind handoff

Run from the performance directory at depth **0 [TARGET]**.

```bash
./run-panel.sh layout-replay --retry initial
```

The active receipt is `READY_FOR_DEPTH_0`, SHA-256 `6be4d6c9ac58d8918ac4ae3b694f94b1393427c2cea2eb6f296b6b2678e49ffd` [MEASURED]. It resolves to `retry-1d09ee2c34a62375` under `rp4.viewing.v2-native-frames` with counterbalanced primary order. [Active receipt](layout-replay/review/receipt.json) · [Detached receipt](look/panel-stage/receipt.json) · [Attempt receipt](look/panel-stage/attempts/retry-1d09ee2c34a62375/attempt.json)

| Role | Opaque pack | Movie SHA-256 [MEASURED] | Readback |
|---|---|---|---|
| Hit | `93d5d2d777aa0191` | `2ade7062a89ea02066c8f04c6002908d49c3880d4bb6e9d6bf46150b759ddedd` | `REGISTERED`, `VERIFIED`, `REPLAY_IDENTICAL` |
| Dark miss | `c806709a19d36708` | `8f1e466c34f98bc06e7014549f3035374986f974ef4dfaa7df2ab8d362525f6c` | `REGISTERED`, `VERIFIED`, `REPLAY_IDENTICAL` |

Each pack delivers **288 native 640 × 360 PNGs at 24 fps [MEASURED]**. The largest first-view context plus task is **7,940 bytes [MEASURED]**. The existing `weight_stop` action match and dark-miss control still apply. Blind acceptance and independent stance for LOOK are **AUSENTE**. [Technical receipt](look/evidence/technical.json) · [Native packs](look/evidence/native-packs.json) · [Panel route](look/evidence/check-panel-route.json)

GATHER is retained as `HOLD / reserve_required` with hit `374ebbcb9fb6ee19` and dark miss `2cd24d127f0b1c27`. Carbon viewer-1 and the Astra reserve confirmed the action order and causal press [CITED]. Their remaining `MAJOR` concerned the reaction toward the CRT [CITED]. [GATHER receipt](gather/panel-stage/receipt.json) · [GATHER attempt](gather/panel-stage/attempts/retry-d20bbb35d62e04da/attempt.json) · [GATHER score](gather/panel-stage/attempts/retry-d20bbb35d62e04da/run/score.json) · [Previous handoff snapshot](look/evidence/prior/PANEL_HANDOFF.md)

## Paired FOOTFALL–STOP adoption · SN-A-PAIRED-Q1R6

From this directory at orchestrator depth zero, `./run-panel.sh paired-q1r6` reads the archived `HOLD_MAJOR` score. The historical comparison used FOOTFALL hit `c3404f0ed5e80e79` and dark miss `cba2762a837a6125`, and STOP hit `58447d99f3bea0d2` and dark miss `9dcfecd3103db61c`. A fresh run under the corrected rule uses `./run-panel.sh paired --reference stop --candidate footfall`. [Historical score](paired-q1r6/score.json) · [Pins](../review-protocol/q1r6/PINS.json) · [Offline results](../review-protocol/RESULT.md)

## STOP versus STOP+SETTLE · SN-C-PERF-SETTLE

At orchestrator depth **0 [TARGET]**, run this command from `performance/` after `settle/panel-stage/receipt.json` records `READY_FOR_DEPTH_0`.

```bash
./run-panel.sh paired-settle
```

STOP is the reference, with hit `58447d99f3bea0d2` and matched miss `9dcfecd3103db61c`. The SETTLE pack IDs and movie hashes are recorded in its receipt. Fresh primaries get opposite anonymous orders of both complete hits, both complete matched misses and the same lossless STOP excerpt under duplicate labels. Each movie's unaided account is sealed before the next. The independent matcher receives one movie's sealed observations per call. [STOP receipt](stop/panel-stage/receipt.json) · [SETTLE receipt](settle/panel-stage/receipt.json)

Require **2 agreeing deciding cards [TARGET]** that recognize the catch unaided, prefer SETTLE on the catch and award **at least +1 animation-readability point [TARGET]** without a credible regression. The tied excerpts must pass their consistency control. Frame-cited artistic `MAJOR` defects on complete hits hold. Each matched miss must independently show a readable reach, visible clearance from an undepressed cap and a dark CRT. The independent matcher must verify the sealed distinction between each miss and its hit's press and activation. Lit misses, false contact and unreadable outcomes hold.

The new score goes under `paired-settle/`. After a visibility hold, use `./run-panel.sh paired-settle --retry initial`. For other registered pairs with the same native frame clock and dimensions, use `./run-panel.sh paired --reference <take> --candidate <take>`. The earlier `paired-q1r6` command reads the archived score. [Historical score](paired-q1r6/score.json) · [Paired runner](../review-protocol/q1r6/panel.py)
