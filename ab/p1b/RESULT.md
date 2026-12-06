# P1B · Integrated playback

`PASS_P1B` for technical playback. Reaction and Approach completed cold and warm Studio finals and previews. The blind pairs are staged and held. REA quick returned `unknown` / `full_required`, and operator judgment remains `PENDING_OPERATOR_BLIND`.

## Bound source and dispatch

The product entry point is `components/studio/production/bin/viewpoint-studio --episode --shot … --profile prod-gpu`. The public capability probe passed on `prodgpu/a2-ab`, HEAD `4faa2bab6defa2e2d76b3520d9694f30dfedb618` [MEASURED]. S1 `d735024240` supplies the product renderer and reopen tolerance. S1B `24cfc31ad0` resealed the launcher and enrolled public retained-shot dispatch after P1's `HOLD_PRODUCT_DISPATCH`. T1 `4faa2bab6d` supplies the optional temporal screen. The checker accepts the intervening `e39b32267d` P1B evidence commit [MEASURED] by verifying the pinned commit is an ancestor and comparing the checkout and index outside `ab/p1b/` to the product tree used for the runs. [S1](../s1/RESULT.md) · [P1](../p1/RESULT.md) · [S1B command](../s1b/RESULT.md) · [Studio capabilities](runs/capabilities.json) · [T1](../../temporal/RESULT.md) · [Checkout gate](common.py)

| Shot | Source frames [CITED] | Binding SHA-256 [MEASURED] |
|---|---:|---|
| `CINE E · Reaction` | 241–278 | `653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f` · [ab/shot.json](../shot.json) |
| `CINE B · Approach` | 171–201 | `ce4163423af9bf56f9a0c9e6959b83da5e4b88f0b50a8d98c11bd2ac8211caa2` · [shot_fast.json](shot_fast.json) |

Both bind `E2E-SET` at `~/Documentos/vp3d-pilot/pilot/evidence/u3/out/replay-1202b/cold-a/baseline.blend`, SHA-256 `1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68` [CITED]. P1 ranked **3,300 [MEASURED]** single-cut windows of **24–48 frames [CITED]**, excluding Reaction. It ranked the larger of mean camera-only and subject-only RMS screen travel of evaluated Armature joint heads, using anchors visible in all **3 projections [CITED]** and requiring at least **3 anchors [CITED]** per frame transition. Ties used the earliest start and then earliest end. Approach measured **14.8546 px/frame [CITED]** of subject motion and **4.4486 px/frame [CITED]** of camera motion. P1B carries the frozen binding byte-for-byte. [P1 selection and replay](../p1/RESULT.md)

## Verification protocol

- Use full-shot **256-sample [TARGET]** undenoised Cycles CUDA reference media. Require **5 [TARGET]** independent scoped renders per shot, compare all pairs on a frozen contiguous roster and subtract **0.12 [CITED]** from the observed minimum per-frame decoded SSIM. `ab/p1/prereg.json` held both floors at null under `HOLD_PRODUCT_DISPATCH`. P1B carries over its derivation and tile rules. It uses frames **253–260 [TARGET]** for the Reaction replay comparisons to include the first rebound peaks. It uses the centered **183–190 [TARGET]** window for Approach. Pin the floor before starting public candidate dispatch or any candidate metric. [P1 preregistration](../p1/prereg.json) · [Reference runner](reference.py) · [Floor derivation](calibrate.py)
- The inherited A5D Reaction receipts are `24902f301bce7ea34f3c5a02dbacfd3d3532909863bb8a3d2e4e0f71a4289236`, `d6ef0f5b691e083972e793317c3b330ec8234f9d2bee66ec002febaf5111f02d` and `669c43e94259051c43a6cda78eb5624eab3f921334b1eddd993083c0d4136595` [CITED]. P1B measures two additional independent Reaction captures and five fast captures. Each replay uses a distinct cache and captures a cgroup, ordered frame and media digests, source identity and sample readback. [A5D result](../a5d/RESULT.md)
- Render public final with S1's default **8 samples [CITED]**, preview with `eevee-egl`, and an additional **4-sample [TARGET]** Reaction warm final for matched-sample comparison against A5's published `41.21368540156829` wall s / footage s [MEASURED]. Compare A5 to the equivalent render-and-encode interval. Report end-to-end wall including decode and fresh reopen separately. Reopen the first, midpoint and last frame in a fresh Blender process. Cycle caches between independent processes and retain every frame's device readback. [A5 arm receipt](../a5/runs/reaction/cuda-4/warm/receipt.json) · [Public execution and readback](takes.py)
- Screen decoded RGB8 for unexpected black and firefly tiles and validate the gross-defect SSIM floor. The in-process product renderer validates finite float inputs and filtered OIDN output. Each take also runs the T1 algorithm with the shot-specific calibration and the registered Studio hook with its historical Reaction envelope. [T1 hook](../../components/studio/production/adapter/final_composite.py) · [Screen runner](screening.py)
- Prepare two neutral excerpt pairs using fixed-rate H.264 and one common audio stream per pair. REA ordinals **1–31 [TARGET]** map directly to source frames **171–201 [CITED]**. REA runs offline quick at commit `faacc4959d83f88d1e58c45f1ac8501ed88b2312` [CITED]. The accepted tree is copied from local Git objects because the upstream worktree has diverged. The CLI launcher SHA-256 is `faf13393d2c3eb6c9263a36f220455fd293ae417e5e78715ddccac6fa6ab7b92` [MEASURED]. Its synthetic preflight returned `incomplete` / `unknown` / `full_required`, rc **3 [MEASURED]**, and bound all **31 frame ordinals [MEASURED]**. [REA handoff](~/Documentos/construct-rescate/build/rea/out/fb3d-cli-smoke-1205/HANDOFF_3D_CLI.md) · [REA preflight](runs/rea-preflight.json) · [Blind staging](blind.py)

The local ignore entry is `/runs/` in `ab/p1b/.gitignore`. Its repository-root equivalent is `ab/p1b/runs/`. The private mappings are in the operator's state directory outside the worktree. The active mapping is verified at mode `0600` in a `0700` directory [MEASURED]. The previous in-worktree copy was removed after its digest was verified at the new location. [Custody gate](blind.py)

## Replay

```bash
ab/p1b/run.sh reference reaction
ab/p1b/run.sh reference fast
ab/p1b/playback.sh
ab/p1b/check.sh positive
```

## Frozen calibration

`ab/p1b/prereg.json` was sealed before candidate dispatch at SHA-256 `439b9549252f614d1391b53580125b09255d8225ccc74f151d25abd8a9429209` [MEASURED]. Each roster has **5 [MEASURED]** independent scoped **256-sample [MEASURED]** captures and **10 [MEASURED]** paired comparisons. The checker verifies the reference jobs, sample readbacks, render and encode scopes and the pre-dispatch timestamps. The earliest candidate dispatch began **0.192 s [MEASURED]** after the recorded freeze. The fix reused these frozen references and Studio takes. [Preregistration](prereg.json) · [Registered T1 calibration](runs/temporal-t1-envelope.json) · [Reference checks](calibrate.py)

| Shot | Common frames [MEASURED] | A/A minimum SSIM [MEASURED] | Gross-defect floor [MEASURED] |
|---|---:|---:|---:|
| Reaction | 253–260 | 0.985250 | 0.865250 |
| Approach | 183–190 | 0.990956 | 0.870956 |

| Added reference receipt | SHA-256 [MEASURED] |
|---|---|
| [Reaction replay 04](runs/references/reaction/04/cold/receipt.json) | `1174ccefcd688c109502b07b22df878a478d4ac768234265bbe7d1e5aa735778` |
| [Reaction replay 05](runs/references/reaction/05/cold/receipt.json) | `7707f2ff2ccf3b4c238725d9c89e6ebaaf466e6a62477aca203e538d5ee7448c` |
| [Approach replay 01, full reference](runs/references/fast/01/cold/receipt.json) | `2f0913a4dcc329f110bd000101e3cacad6ffde1e2d626f3928eadf549a2bd572` |
| [Approach replay 02](runs/references/fast/02/cold/receipt.json) | `3716ed023c252b0193db9ea80d9627564a4cdd70bec2be12cb685c62633b1621` |
| [Approach replay 03](runs/references/fast/03/cold/receipt.json) | `3cef3a4ba4da552fc45eff36a2a56f04cec7439f273f90e1baae4818c1e3f877` |
| [Approach replay 04](runs/references/fast/04/cold/receipt.json) | `8c227427eead78c40ca3e20dde4862b26395cdcd5b6cb00291d35e02b95b1d7e` |
| [Approach replay 05](runs/references/fast/05/cold/receipt.json) | `c695b4e39f08d199791ecea1dd55626294157e1b0f774cf723f40aca7c8b474a` |

## Studio playback

These are public Studio retained-shot receipts. Final render and fresh reopen read back Cycles CUDA and guided in-process OIDN CUDA on the NVIDIA GB10 on every sampled frame. Preview read back NVIDIA EGL with denoise off. The checker verifies native frame logs against the receipts, the child environment, headless scope and cache lineage. Production child environments contained no display variables, llvmpipe or `OMP_NUM_THREADS=1`. The verified scopes had MemoryHigh **14 GiB**, MemoryMax **16 GiB**, swap **0** and affinity **0–15 [MEASURED]**. All encodes used `h264_nvenc` [MEASURED]. Every take verified the complete decoded video and its audio digest. [Timing and readback checker](takes.py)

Render is the sum of per-frame rendering. Denoise is the sum of in-process filter calls. Encode, reopen and decode are child-stage wall durations. Both footage-normalized columns include the worker overhead in their respective intervals. Total also includes fresh reopen and decode. Stage times are seconds. All values in this table are [MEASURED].

| Shot, mode and cache | Render | Denoise | Encode | Reopen | Decode | Through encode s / footage s | Total s / footage s |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Reaction final cold](runs/candidates/reaction/final/cold/receipt.json) | 258.495 | 1.669 | 2.522 | 8.037 | 0.969 | 190.062 | 195.868 |
| [Reaction final warm](runs/candidates/reaction/final/warm/receipt.json) | 32.981 | 1.249 | 2.693 | 7.605 | 1.017 | 33.668 | 39.231 |
| [Reaction preview cold](runs/candidates/reaction/preview/cold/receipt.json) | 42.496 | 0.000 | 2.471 | 5.479 | 0.918 | 32.802 | 36.938 |
| [Reaction preview warm](runs/candidates/reaction/preview/warm/receipt.json) | 35.638 | 0.000 | 2.471 | 5.878 | 0.867 | 28.499 | 32.882 |
| [Approach final cold](runs/candidates/fast/final/cold/receipt.json) | 180.912 | 1.311 | 2.420 | 8.149 | 0.816 | 157.592 | 164.647 |
| [Approach final warm](runs/candidates/fast/final/warm/receipt.json) | 31.568 | 1.214 | 2.522 | 9.228 | 1.224 | 48.963 | 57.242 |
| [Approach preview cold](runs/candidates/fast/preview/cold/receipt.json) | 35.981 | 0.000 | 2.369 | 5.582 | 0.866 | 34.132 | 39.268 |
| [Approach preview warm](runs/candidates/fast/preview/warm/receipt.json) | 29.947 | 0.000 | 2.470 | 6.335 | 1.019 | 29.766 | 35.575 |
| [Reaction matched 4-sample final warm](runs/candidates/reaction/matched/warm/receipt.json) | 24.209 | 1.280 | 2.721 | 7.022 | 1.070 | 28.504 | 33.755 |

The matched **4-sample [MEASURED]** Reaction warm run took **28.504 s / footage s [MEASURED]** through encode versus A5's **41.214 [MEASURED]**, a **30.84% [MEASURED]** reduction in that interval. The in-process filter took **1.280 s [MEASURED]** across the shot. A5's CLI denoise took **31.982 s [MEASURED]**, including CLI launch, device initialization and PFM I/O. The overall comparison includes A5's `libx264` and Studio's NVENC encode. The A5 receipt SHA-256 is `f5ccfaf96e3099a760c212dd5547b03b4651e6b29407ba19e9edb9eb9055c049` [MEASURED]. [A5 warm receipt](../a5/runs/reaction/cuda-4/warm/receipt.json) · [Matched Studio receipt](runs/candidates/reaction/matched/warm/receipt.json)

The final-mode reopen witnesses had minimum SSIM **0.999729 [MEASURED]** and maximum RGB8 MAE **0.019003 [MEASURED]**, including the matched run. All preview takes reopened at **1.0 SSIM and 0 RGB8 MAE [MEASURED]**. S1 admits SSIM of at least **0.865249 [CITED]** and RGB8 MAE at most **3.366725 [CITED]**. [S1 tolerance implementation](../../components/studio/production/lib/viewpoint-studio/viewpoint/episode_local/reopen.py)

## Decoded defect screens

Every take exceeded its frozen SSIM floor and reported **0 [MEASURED]** black or firefly tile flags. The product final verified finite linear inputs and OIDN outputs. The decoded PNG and video paths supplied integer RGB8. The T1 algorithm cleared every take with the corresponding shot's frozen envelope. The registered Studio hook also ran on every take using its registered Reaction calibration [MEASURED].

| Take | Minimum decoded SSIM [MEASURED] | Shot-calibrated T1 [MEASURED] | Registered Studio T1 [MEASURED] |
|---|---:|---|---|
| [Reaction final cold](runs/candidates/reaction/final/cold/screen.json) | 0.960073 | `PASS` | `PASS` |
| [Reaction final warm](runs/candidates/reaction/final/warm/screen.json) | 0.960043 | `PASS` | `PASS` |
| [Reaction preview cold](runs/candidates/reaction/preview/cold/screen.json) | 0.925556 | `PASS` | `PASS` |
| [Reaction preview warm](runs/candidates/reaction/preview/warm/screen.json) | 0.925550 | `PASS` | `PASS` |
| [Approach final cold](runs/candidates/fast/final/cold/screen.json) | 0.972918 | `PASS` | `HOLD_TEMPORAL` |
| [Approach final warm](runs/candidates/fast/final/warm/screen.json) | 0.972921 | `PASS` | `HOLD_TEMPORAL` |
| [Approach preview cold](runs/candidates/fast/preview/cold/screen.json) | 0.939827 | `PASS` | `HOLD_TEMPORAL` |
| [Approach preview warm](runs/candidates/fast/preview/warm/screen.json) | 0.939827 | `PASS` | `HOLD_TEMPORAL` |
| [Reaction matched 4-sample warm](runs/candidates/reaction/matched/warm/screen.json) | 0.957220 | `PASS` | `PASS` |

The registered hook flagged **5 findings [MEASURED]** per Approach final at source frames **198 and 199 [MEASURED]** and **10 findings [MEASURED]** per Approach preview at **185, 198, 199 and 200 [MEASURED]**. Its Reaction-calibrated flicker and transition bounds are **48.242 and 66.196 RGB8 [MEASURED]**. Approach's independent calibration yielded **98.785 and 128.893 RGB8 [MEASURED]** before candidate dispatch. The positive checker validates both report bindings and independently replays the registered `episode_shot.py --temporal-screen` entry point into `final_composite.py` on each retained take. Both calibrations are gross-defect screens. [Approach temporal envelope](runs/temporal-fast-envelope.json) · [Registered final example](runs/candidates/fast/final/warm/temporal-registered.json) · [Registered preview example](runs/candidates/fast/preview/warm/temporal-registered.json)

## Blind staging and REA quick

The staged excerpts are the warm Approach final versus the converged full reference, and the warm Approach final versus the warm preview. Pair order and clip assignments were randomized. Each pair shares one audio stream. The active files have neutral names, distinct SHA-256 hashes within each pair, and identical **24,004,731 video bits/s** and **3,909,315 bytes [MEASURED]** across all clips. Stream checks verify **31 frames [MEASURED]**, BT.709, cadence and neutral metadata. The checker independently reproduces each clip byte for byte from the source named in the sealed mapping. The **24 Mbit/s [TARGET]** x264 encode uses one video thread, HRD CBR and encoder-generated filler. [Blind audit](runs/blind.json) · [Encode and replay](blind.py)

Earlier fixed-rate settings triggered `HOLD_LABEL_EXPOSED` at **12,377,769 versus 12,834,506 video bits/s [MEASURED]**. The subsequent multithreaded CBR clips matched size and bitrate but failed an independent byte replay. The historical pair receipts are retained with SHA-256 `a00014288827e9a160cef3f1a28eb33bde977daee11981c2f32363c6ec509503` and `295536824eb4bc86904ba95a2367662122506dc927c397352bb239393a8b96f4` [MEASURED]. Only the active audit binds the replacement clips to new REA receipts. [Initial bitrate hold](runs/bitrate-hold/diagnosis.txt) · [Historical audit](runs/round1-blind/blind.json)

| Neutral pair | REA receipt SHA-256 [MEASURED] | Request SHA-256 [MEASURED] | Differing decoded frames [MEASURED] | Pixel positions changed [MEASURED] |
|---|---|---|---:|---:|
| [Pair 1 receipt](runs/rea/1.json) | `153e244ef536ce0a305b3031969388083cc1465e122123494f9ee417cfb35f31` | `c34de871cd748fe270733500994ebae2c8f57f4e1c34a8fc96edeab5f375327b` | 31 / 31 | 44,666,625 |
| [Pair 2 receipt](runs/rea/2.json) | `33ff781c5841f0f583f7b7a4a541d67062dcd2b7d387f4febf2cf28563c98ff5` | `6810d99dde601926f05e32592223fc48e682c2a34e5a6e5ed08b866563a2b7a7` | 31 / 31 | 63,878,996 |

Both offline quick receipts returned rc **3 [MEASURED]** with `incomplete` / `unknown` / `full_required`. REA visibility and operator preference are **AUSENTE — no inventar**. Both pairs remain held under `PENDING_OPERATOR_BLIND`. [Neutral question](runs/rea/questions.json) · [REA quick contract](~/Documentos/construct-rescate/build/rea/out/fb3d-cli-smoke-1205/HANDOFF_3D_CLI.md)

## Checker controls

| Invocation | Exit [MEASURED] | Output |
|---|---:|---|
| `check.sh positive` | 0 | `PASS_P1B` |
| `[negative] cpu-substitution` | 1 | `HOLD_DEVICE` |
| `[negative] broken-reopen` | 1 | `HOLD_PAIR` |
| `[negative] wrong-transform` | 1 | `HOLD_COLOR` |
| `[negative] size-leak` | 1 | `HOLD_LABEL_EXPOSED` |
| Bare, unknown or incomplete invocation | 2 | Usage |

Both control invocation forms passed. The bitrate control accepts a same-bitrate pair, then re-encodes one synthetic clip above the **2% threshold [TARGET]** and observes rejection. [Checker](check.sh) · [Fix-round positive receipt](runs/checks/fix/positive.stdout) · [Fix-round control receipts](runs/checks/fix)

## PapersFast application and review handoff

| Rule [CITED] | Application and witness |
|---|---|
| `FA-0030` C2 | Each neutral pair resolves through the private source mapping, a byte-identical encode replay and a fresh REA request digest. [Blind audit](runs/blind.json) |
| `FA-0001` C1, C10 | The original freeze predates dispatch. Technical playback and the pending visual decision retain their own statuses. [Preregistration](prereg.json) |
| `FA-0034` C2–C4 | This fix batch preserves the original control outputs, archives the superseded pair evidence and records fresh checks. [Historical audit](runs/round1-blind/blind.json) · [Fix-round checks](runs/checks/fix) |
| `FA-0006` C3–C8 | The reproduced checkout-pin failure and blind custody and lineage findings have executable checks. [Checkout gate](common.py) · [Blind gate](blind.py) · [Verifier](verify.py) |
| `FA-0019` C1–C5 | The unresolved REA decision holds release of the blind. Both shots retain their verified technical evidence. [REA receipts](runs/rea) · [Studio takes](runs/candidates) |
| `FA-0035` C8 | `INFO` for the `pilot_unit.sh` owner at the next regeneration. Review pack `r_ctx.md`, SHA-256 `27a516ca3fcfa1541037117132e33a88bacf1ee56eebd4090ea30905a7af69c2` [CITED], carried `construct-rescate` strategy rows. Its `Unit files`, `Sequential execution`, `Tests (DeepSeek raw)` and P1B strategy row were **AUSENTE — no inventar**. |
| `FA-0003` C2–C5 | This handoff links the unit source, shots, calibration and receipt evidence directly. The authoritative `vp3d-prodgpu` strategy v3 §4 row and `SEATS.md` are **AUSENTE — no inventar** from the assigned review sources. [Unit scope](../p1/RESULT.md) · [S1B command](../s1b/RESULT.md) |
| `FA-0037` C13, C15 | This table connects the frozen pack to the verifier, preregistration, raw evidence and decisions for the exact repaired candidate. |
