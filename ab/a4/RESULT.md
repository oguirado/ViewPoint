# A4 · EEVEE_GPU_SAME_ENGINE

**`HOLD_QUALITY`.** From launch to encode, the fresh llvmpipe replays took **20.514× as long cold and 21.693× as long warm [MEASURED]** as the GB10 runs. Decoded pixels differed on all **38 frames [MEASURED]** in both comparisons. The frozen A/A-derived criteria required exact replay. No blind was staged. REA visibility and operator preference are **AUSENTE — no inventar**. [Comparison receipt](runs/reaction/comparison.json)

## Scope and provenance

The comparison uses the unchanged [A2 shot binding](../shot.json) (SHA-256 `653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f` [MEASURED]) and source scene `1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68` [MEASURED] from `PASS_U3_REPLAY` receipt `47f40d9e09a51b65461c500299619b1fa9b62d5feacb6fa0a55b97e9e4680888` [CITED]. Both arms use Blender **4.0.2**, `BLENDER_EEVEE`, **24 render samples**, inherited GTAO and shadows, AgX/sRGB, the **1920 × 1080** Reaction camera at **24 fps**, source frames **241–278**, and the A2 H.264/AAC encode [MEASURED]. The GPU passes used headless NVIDIA EGL/OpenGL. A2 measured a Cycles CUDA production candidate. A3's EEVEE sweep also used Cycles as its comparison reference and closed `HOLD_QUALITY`. [A2 RESULT.md](../RESULT.md) · [A3 RESULT.md](../a3/RESULT.md)

The preregistration binds the original CPU A/A floor to the two retained A2 captures. Each A2 receipt carried a single llvmpipe readback for its render session. The fresh A4 CPU replays logged llvmpipe immediately after each of their **38 renders per phase [MEASURED]**. Their ordered PNGs, decoded frames, and movie bytes match the original operands. Both GPU receipts bind a direct GB10 readback to every frame. The replay receipt binds the fresh captures to the preregistration and original comparison by SHA-256. [Retained CPU cold](../runs/reaction/gate-det/cold/receipt.json) · [Retained CPU warm](../runs/reaction/gate-det/warm/receipt.json) · [Fresh CPU cold](runs/reaction/cpu-replay/cpu/cold/receipt.json) · [Fresh CPU warm](runs/reaction/cpu-replay/cpu/warm/receipt.json) · [GPU cold](runs/reaction/gpu/cold/receipt.json) · [GPU warm](runs/reaction/gpu/warm/receipt.json) · [CPU replay receipt](runs/reaction/cpu-replay/replay.json)

Every A4 render, encode and test used a systemd user scope with `MemoryHigh=6G`, `MemoryMax=8G`, `MemorySwapMax=0`, CPU affinity **0–15**, and admission at **20 GiB MemAvailable [TARGET]**. The media commands ran with unshared networking. The CPU profile preserves A2's software shader-cache policy. The GPU warm run reused its shader cache in a fresh Blender process. The CPU and GPU cost observations came from different launch intervals and host loads. [CPU context scope](runs/reaction/context/cpu/cold/receipt.json) · [GPU scopes](runs/reaction/gpu/warm/receipt.json)

## Frozen floor and comparison

Each within-device A/A covered **38 decoded frames [MEASURED]**, with SSIM minimum and mean **1.0 [MEASURED]** and RGB8 and temporal MAE maximum and mean **0.0 [MEASURED]**. The preregistration took the worse A/A value for each metric without a margin. The floor receipt preceded the read-only preregistration, and its hash was recorded before the first CPU-versus-GPU metric. A/A floor SHA-256 `29fad5974fa5c2df51a71052596a5119986189c43268ff34445ab22ba02c3a45`, preregistration `2275dac1a28e1b00d8c49dc49fef46589304210831b1e0c7da56c54af9b58c12`, start `db151c3081a83c066fa0c020ea1ddffa958a7afc65879e965462b2904c7913d9`, comparison `2c63740de3f117ba787f43683cd2824d652ae5851b2ca78b8f955b020add8c7d` [MEASURED]. [A/A floor](runs/reaction/aa-floor.json) · [Preregistration](prereg.json) · [Comparison start](runs/reaction/comparison-start.json) · [Comparison receipt](runs/reaction/comparison.json)

The supplemental CPU replay receipt has SHA-256 `ecad61a8d9d37c5bfad983d7b09789a6ee1372bef7e95981712864cbd40c1b1a` [MEASURED]. Its fresh cold and warm operand digests are `9a02d6df49c1fb1b548c212136c2fc74254db0ab771af01bad750b70cded71f5` and `0f3ea5d076408898f355d33883d890f7834c1db54c6ff22e6af058ee1d69d822` [MEASURED]. [CPU replay receipt](runs/reaction/cpu-replay/replay.json)

| Cross-device pair | SSIM min / mean | RGB8 MAE max / mean | Temporal RGB8 MAE max / mean |
|---|---:|---:|---:|
| Cold [MEASURED] | 0.995839 / 0.996575 | 0.661849 / 0.586944 | 1.022168 / 0.906936 |
| Warm [MEASURED] | 0.995839 / 0.996575 | 0.661849 / 0.586944 | 1.022168 / 0.906936 |
| Required [TARGET] | 1.0 / 1.0 | 0.0 / 0.0 | 0.0 / 0.0 |

The largest spatial and temporal frame means occur at source frame **261**, clip timecode **00:00:00:20** and source timecode **00:00:10:20 [MEASURED]**. The highest-error tile for both metrics is **x ∈ [720,960), y ∈ [720,900) [MEASURED]** in top-left-origin delivery pixels. Spatial tile MAE is **1.209 [MEASURED]** and temporal tile MAE is **1.827 [MEASURED]**. The receipt gives the top three nonzero tiles [TARGET] per metric for each frame. The first frame has no temporal predecessor. [Frame and region rows](runs/reaction/comparison.json)

The cold and warm pairs have identical measured region rows. Each box gives `[x_min, y_min, x_max, y_max]` in delivery pixels with exclusive upper bounds.

| Source frame [MEASURED] | Highest spatial MAE box [MEASURED] | Highest temporal MAE box [MEASURED] |
|---:|---|---|
| 241 | `[720,900,960,1080]` | No predecessor |
| 242 | `[720,900,960,1080]` | `[720,900,960,1080]` |
| 243 | `[720,900,960,1080]` | `[720,900,960,1080]` |
| 244 | `[1680,720,1920,900]` | `[1680,720,1920,900]` |
| 245 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 246 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 247 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 248 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 249 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 250 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 251 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 252 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 253 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 254 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 255 | `[720,720,960,900]` | `[960,900,1200,1080]` |
| 256 | `[720,720,960,900]` | `[720,720,960,900]` |
| 257 | `[720,720,960,900]` | `[720,720,960,900]` |
| 258 | `[720,720,960,900]` | `[720,720,960,900]` |
| 259 | `[720,720,960,900]` | `[720,720,960,900]` |
| 260 | `[720,720,960,900]` | `[720,720,960,900]` |
| 261 | `[720,720,960,900]` | `[720,720,960,900]` |
| 262 | `[720,720,960,900]` | `[720,720,960,900]` |
| 263 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 264 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 265 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 266 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 267 | `[960,900,1200,1080]` | `[240,900,480,1080]` |
| 268 | `[240,900,480,1080]` | `[240,900,480,1080]` |
| 269 | `[1680,720,1920,900]` | `[240,900,480,1080]` |
| 270 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 271 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 272 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 273 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 274 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 275 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 276 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 277 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |
| 278 | `[960,900,1200,1080]` | `[960,900,1200,1080]` |

## Cost

| Arm [MEASURED] | Launch-to-encode wall s | Wall s / decoded s | Peak RSS KiB | Load average (1m / 5m / 15m), start → end |
|---|---:|---:|---:|---|
| A4 CPU cold | 1214.991 | 767.363 | 2,215,536 | 9.50 / 14.60 / 19.16 → 38.19 / 36.97 / 29.27 |
| A4 CPU warm | 1373.325 | 867.363 | 2,209,352 | 38.19 / 36.97 / 29.27 → 33.12 / 34.83 / 33.33 |
| A2 CPU cold | 1436.444 | 907.228 | 2,163,168 | Exact endpoints AUSENTE. Nearest archive samples 24.73 / 27.42 / 27.12 → 37.29 / 33.93 / 32.34 |
| A2 CPU warm | 1317.237 | 831.939 | 2,218,600 | Exact endpoints AUSENTE. Nearest archive samples 37.29 / 33.93 / 32.34 → 166.07 / 123.86 / 73.65 |
| A4 GPU cold | 59.227 | 37.406 | 1,258,260 | 21.60 / 16.08 / 16.74 → 33.12 / 20.09 / 18.07 |
| A4 GPU warm | 63.306 | 39.983 | 1,149,436 | 33.59 / 20.41 / 18.18 → 41.61 / 24.74 / 19.79 |

The retained A2 receipts lack contemporaneous endpoint measurements. Their nearest host sysstat samples are from local **16:40:03**, **17:10:00** and **17:30:00 [MEASURED]**. The fresh CPU receipts record load at launch and after encoding. Each decoded clip runs **1.583333 s [MEASURED]**. [A2 timings](../RESULT.md) · [CPU replay timings](runs/reaction/cpu-replay/replay.json) · [GPU cold timing](runs/reaction/gpu/cold/receipt.json) · [GPU warm timing](runs/reaction/gpu/warm/receipt.json) · [Host sysstat archive](/var/log/sysstat/sa05)

## Verification

`check.sh positive` verifies both fresh CPU runs against the original operands, checks the receipt pins and timestamp order, reopens the A/A and cross-device clips, then renders a three-frame smoke [TARGET] on both devices. A full CPU receipt is required for each phase. A verified `HOLD_QUALITY` is a valid measurement outcome. The pair publisher uses a randomized order and a sealed `0600` key [TARGET] when quality passes. [Runner](run.py) · [Check](check.sh)

| Invocation or control | Exit [MEASURED] | Diagnostic |
|---|---:|---|
| `positive` with both CPU replay receipts | 0 | `PASS_A4_CHECK HOLD_QUALITY`. Both smoke arms rendered three frames and the check completed in 129 s [MEASURED]. |
| `positive` while either full CPU replay receipt was absent | 1 | `HOLD_DEVICE`. Verified once before the cold receipt and once after the cold receipt but before the warm receipt. |
| `negative prereg-after` | 1 | `HOLD_PREREG` |
| `negative cpu-labelled-gpu` | 1 | `HOLD_DEVICE` |
| `negative settings-drift` | 1 | `HOLD_PAIR` |
| `negative label-leak` | 1 | `HOLD_LABEL_EXPOSED` |
| Invalid usage | 2 | Usage |
| `ab/check.sh positive` | 0 | `PASS_AB_GPU reaction and paired smoke` in 275 s [MEASURED]. |
| `ab/a3/check.sh positive` | 1 | Reproduced the recorded A3 `HOLD_QUALITY` baseline in 1 s [MEASURED]. |

An isolated publisher fixture verified neutral filenames, private-key mode, byte binding and rejection of a staged pair under `HOLD_QUALITY`. [Publisher fixture](runs/checks/positive.txt) · [Positive check log](runs/checks/fix-round/final-a4-positive.txt) · [Missing cold receipt](runs/checks/fix-round/missing-full-cpu.txt) · [Missing warm receipt](runs/checks/fix-round/missing-warm-cpu.txt)

The A3 baseline already records exit `1` for `HOLD_QUALITY`. Carbon's requested exit `0` conflicts with preserving that baseline. The Git comparison against the A3 revision verified the shared renderer and measurement code, the shot binding, both predecessor checks, and the ignore rules. [A2 regression log](runs/checks/fix-round/final-a2-positive.txt) · [A3 regression log](runs/checks/fix-round/final-a3-positive.txt) · [Recorded A3 baseline](../a3/RESULT.md)

## Review controls

| PapersFast rule | A4 decision and check |
|---|---|
| R1 · FA-0001 C1, C10 and FA-0030 C2 | Acceptance is the same-shot device comparison. The positive check reopens the frozen operands and verifies the recorded quality disposition. |
| R2 · FA-0006 C3–C8 and FA-0034 | Carbon's blocking findings are handled in this fix round against the unchanged preregistration. `prereg-after` rejects a comparison that starts too early. |
| R3 · FA-0019 C1 and FA-0030 C2 | Quality holds blind staging. The recorded timing and per-frame differences remain available, and `label-leak` rejects an exposed mapping. |
| R4 · FA-0003 C2–C5, FA-0004 and FA-0037 C15 | The replay check binds direct device and timing evidence to the exact preregistered PNGs and movie digests. The settings and device drills exercise these obligations. |
| R5 · FA-0035 C8 | The Carbon envelope check belongs to `pilot_unit.sh`. The current dispatch pack omitted the unit file bodies and prior regression logs. |

The `/runs/` line in [`.gitignore`](.gitignore) excludes captures, logs, receipts, and any private blind artifacts.
