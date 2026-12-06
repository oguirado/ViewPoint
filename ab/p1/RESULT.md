# P1 · Integrated playback

**HOLD_PRODUCT_DISPATCH.** Both public Studio launch modes returned `registry_stale`, rc **1 [MEASURED]**, at release admission. The exact detail was “installed payload file set does not match the release seal.” Dispatch stopped before a shot request or Blender worker could run. The observed `prodgpu/a2-ab` HEAD is `4d040c2fd6ae32814ff91637ed0376134024970b` [MEASURED]. Its Studio production tree matches the accepted S1 commit `d735024240a1c3e32e6024953aa94f980eb6cab7` [MEASURED]. [Scoped readback](runs/dispatch-probe.json) · [Default launcher result](runs/studio-default.json) · [Episode launcher result](runs/studio-release.json)

`components/studio/production/bin/viewpoint-studio --list-capabilities` and `components/studio/production/bin/viewpoint-studio --episode --list-capabilities` reproduced the same refusal bytes in the scoped probe and the checker [MEASURED]. The probe records **14 GiB MemoryHigh**, **16 GiB MemoryMax**, **0 swap**, CPU affinity **0–15**, and admission above **20 GiB MemAvailable** [MEASURED]. Its SHA-256 is `b5cb30003a6737f48113a4a153cefdc73b48f5a994ab5438b45b9e9bcce4dacb` [MEASURED]. The previous probe, SHA-256 `7febeea23c2e48ba815aac871e5755c9c4179766a7cc09cb3ba12baa4e1cb74c` [MEASURED], records **55,301,592 KiB MemAvailable [MEASURED]**. [Prior probe](runs/dispatch-probe.round1.json) · [Default repeat](runs/studio-default-replay.json) · [Episode repeat](runs/studio-release-replay.json)

The tracked payload contains these files outside the seal inventory [MEASURED]. This alone is sufficient to trigger the file-set check.

- `viewpoint/episode_local/drive_gpu.py`
- `viewpoint/episode_local/gpu.py`
- `viewpoint/episode_local/media.py`
- `viewpoint/episode_local/oidn.py`
- `viewpoint/episode_local/reopen.py`

The paths are relative to `components/studio/production/lib/viewpoint-studio`. The preregistration pins the launcher SHA-256 `f8e1b3fe2e62af52994f413965a86708595e021702efc3ef9ff7bbeecfccd067`, release seal SHA-256 `c9c8e1d307c8c7126991e0acb77d3815e29e1f3172520fbdb01907a9391245d3`, and payload inventory SHA-256 `9801f1e604b81f939e17dcfc785d3d7e76ef17b78be5049b5eddf2fccd719b48` [MEASURED]. The inventory encodes sorted relative file paths and their byte digests as JSON. The checker verifies the enrolled surface before launch, rechecks it afterward, and requires exact matching refusal bytes and all pinned receipts. Changed surface pins or missing receipts yield `HOLD_PAIR`. [Preregistration](prereg.json) · [Launcher](../../components/studio/production/bin/viewpoint-studio) · [Release seal](../../components/studio/production/lib/viewpoint-studio/release-seal.json) · [Seal gate](../../components/studio/production/lib/viewpoint-studio/studio.py#L37)

F1 requires an upstream Studio unit to refresh the release registry and seal. S1 used the retained-shot module for its source-product proof. The public episode request binds a `viewpoint.episode-recipe/v1` with separate clip and static-camera descriptors. The retained-shot module consumes `vp3d.ab-shot/v1`. Public dispatch of the retained source binding is AUSENTE and needs a witness after admission succeeds. [Episode binding](../../components/studio/production/lib/viewpoint-studio/viewpoint/episode_local/episode.py) · [S1 result](../s1/RESULT.md)

## Frozen shots

| Shot | Source frames | Binding SHA-256 [MEASURED] |
|---|---|---|
| `CINE E · Reaction` | **241–278 [CITED]** | `653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f` · [ab/shot.json](../shot.json) |
| `CINE B · Approach` | **171–201 [MEASURED]** | `ce4163423af9bf56f9a0c9e6959b83da5e4b88f0b50a8d98c11bd2ac8211caa2` · [shot_fast.json](shot_fast.json) |

Both bind `E2E-SET` in `pilot/evidence/u3/out/replay-1202b/cold-a/baseline.blend`, SHA-256 `1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68` [MEASURED]. The fast selection searched **3,300 eligible windows [MEASURED]** spanning **24–48 frames [TARGET]**. It excluded Reaction overlap and camera cuts. At each transition it projected evaluated Armature joint heads through the previous and current cameras. A projected anchor had to be on-screen in all **3 projections [TARGET]**, with at least **3 anchors [TARGET]** per transition. The score was the greater of the mean camera-only and subject-only RMS screen travel. Ties used earliest start, then earliest end. Approach won with **14.8546 px/frame** of subject motion and **4.4486 px/frame** of camera motion [MEASURED]. The selection replay produced the frozen bytes again [MEASURED]. [Selection script](runs/select_fast.py) · [Selection replay](runs/shot_fast.replay.json)

## Evidence at the hold

| Obligation | Result |
|---|---|
| Cold and warm final and preview for both shots | AUSENTE — product launcher held before render, denoise, encode, reopen and decode. Device and child-environment readbacks are AUSENTE for P1. |
| R6a–d and preregistration | The derivation and tile rules are recorded. Fresh P1 references, replay envelopes and numerical SSIM floors are AUSENTE. The preregistration holds both floors as null and records that candidate metrics have not started. [prereg.json](prereg.json) |
| Per-stage timing and A5 comparison | P1 timings and in-process gain are AUSENTE. A5 reported **41.21 wall s / footage s** at **4 samples [CITED]** with CLI OIDN. For context, S1 separately reported **34.85** at **4 samples** and **51.32** at its default **8 samples [CITED]** with in-process OIDN, on its retained-shot path. [A5 receipt](../a5/runs/reaction/cuda-4/warm/receipt.json) · [S1 matched-sample receipt](../s1/runs/round2/optimized-warm-4-retry/receipt.json) · [S1 default receipt](../s1/runs/round2/optimized-warm/receipt.json) |
| Fast final/reference and fast final/preview blinds | Both pairs and their keys are AUSENTE. Their visual verdicts are `PENDING_OPERATOR_BLIND`. |
| REA quick | P1 receipts are AUSENTE. The handoff pins `RV_FB3D_VISDIFF_CLI` at `faacc4959d83f88d1e58c45f1ac8501ed88b2312` [MEASURED]. Quick returns pixel evidence with `incomplete` / `unknown` / `full_required`, rc **3 [CITED]**. The current REA worktree differs within the review subtree from that commit [MEASURED]. [HANDOFF_3D_CLI.md](~/Documentos/construct-rescate/build/rea/out/fb3d-cli-smoke-1205/HANDOFF_3D_CLI.md) |

The earlier A5D Reaction envelope `f4437c81d503b10208be16805219c344465e3347e86987ed77852b0aa73ab4f0` [MEASURED] binds **3 independent 256-sample replays [CITED]** on their common frames **252–269 [CITED]**. Its receipts are `24902f301bce7ea34f3c5a02dbacfd3d3532909863bb8a3d2e4e0f71a4289236`, `d6ef0f5b691e083972e793317c3b330ec8234f9d2bee66ec002febaf5111f02d`, and `669c43e94259051c43a6dca78eb5624eab3f921334b1eddd993083c0d4136595` [MEASURED]. It supplies historical Reaction evidence and the P1 screening method. P1 requires **5 replays per short shot [TARGET]**. [A5D result](../a5d/RESULT.md) · [A5D envelope](../a5d/runs/envelope.json)

## Check results

| Invocation | rc [MEASURED] | Output |
|---|---:|---|
| `check.sh positive` | 1 | `HOLD_PRODUCT_DISPATCH` |
| `check.sh [negative] cpu-substitution` | 1 | `HOLD_DEVICE` |
| `check.sh [negative] broken-reopen` | 1 | `HOLD_PAIR` |
| `check.sh [negative] wrong-transform` | 1 | `HOLD_COLOR` |
| `check.sh [negative] size-leak` | 1 | `HOLD_LABEL_EXPOSED` |
| Bare `check.sh`, invalid mode, missing negative or `negative positive` | 2 | Usage |
| Forced rejection of the equal-bitrate control | 2 | `INTERNAL_EQUAL_BITRATE_REJECTED` |
| Changed HEAD, launcher, seal or payload pin, or missing probe | 1 | `HOLD_PAIR` |

Both negative invocation forms returned the expected tokens. The bitrate control uses synthetic FFmpeg clips and FFprobe stream bitrates. Only the valid skewed pair above the **2% threshold [TARGET]** yields `HOLD_LABEL_EXPOSED` in the fixture. The mutated `HOLD_PAIR` cases exercised the Python gate directly. A simulated `READY` run with both live capability responses successful also passed the dispatch gate without archived hold receipts. Positive acceptance with real Studio media and the independently dispatched fixture seat remain AUSENTE. The local fixture runs are recorded in the verification receipt, SHA-256 `f1959d1ff8b3bbd0f926624008a981e721535e455084e876e37cd0475ba76c3a` [MEASURED]. [Checker](check.sh) · [Fix verification](runs/fix-verification.json)

The positive branch checks **at least 5** independent replays per shot at **256 samples or above [TARGET]**, freeze chronology, prod-gpu scope and environment, per-frame device readbacks, reopen tolerances, paired media hashes and the REA commit. Its evidence layout is `runs/{reaction,fast}/{final,preview}/{cold,warm}/dispatch.json`. Pair files use neutral identifiers and `A.mp4` / `B.mp4`. `runs/blind/audit.json` records an absolute `key_path` outside the checkout for the private key with mode `0600` [TARGET].

The documented repository-root ignore entry is `ab/p1/runs/`. The unlisted unit `.gitignore` was removed. The current repository has no active matching ignore rule, so `ab/p1/runs/` appears as untracked. The held runs directory contains no generated blind media or keys.

## Carbon review input

F2 requires the `pilot_unit.sh` owner to regenerate `r_ctx.md`. The previous pack SHA-256 was `20f08bd1a00996ff2e618fe914b13739bc4e862cab16c1cc4009c2b0e18bf513` [CITED]. The replacement input includes the owned files and dispatch witnesses with byte digests. The authoritative `SEATS.md` and `vp3d-prodgpu` strategy v3 §4 wave A row are AUSENTE from the assigned source files. The handoff identifies the `INTEGRATED_PLAYBACK` assignment from the writer brief. Carbon dispatch and envelope clearance remain AUSENTE. [Review input](runs/review-unit-files.md)

| Frozen PapersFast rule [CITED] | Application in this round |
|---|---|
| FA-0030 C2 | Live public launcher results and exact payload evidence bind the refusal to the checkout. |
| FA-0001 C1 | Keep integrated playback as the acceptance obligation and report the current hold. |
| FA-0034 | Preserve the prior probe and record command and fixture outputs. |
| FA-0006 C3, C8 | Bind findings and replay evidence to the exact candidate and keep F1 open. |
| FA-0019 C1 | Continue independent checker fixes under the product dispatch hold. |
| FA-0035 C8 | Identify the pack inputs that require regeneration and Carbon envelope preflight. |
| FA-0003 C2 | Include actual unit sources in the review input and flag missing authoritative sources. |
| FA-0037 C13, C15 | Record each cited production rule against the implementation or test that applies it. |

The repository route check returned `E_STALE_INDEX` for pre-existing A/B reports. This round used the direct, pinned Studio and P1 sources to verify the hold.
