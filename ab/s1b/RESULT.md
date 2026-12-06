# S1B · Studio release reseal and retained-shot dispatch

The existing `build_registry.py` generator enrolled the S1 modules `drive_gpu.py`, `gpu.py`, `media.py`, `oidn.py` and `reopen.py` from commit `d735024240` [CITED]. It refreshed the digests for `episode_cli.py` and `viewpoint/episode_local/episode.py` and wrote the matching `RELEASE_SEAL_SHA256` in `studio.py`. The generator ran in an isolated copy. The regenerated registry, MCP manifest and slot contracts matched the checkout byte for byte. A second generation reproduced the complete resealed payload [MEASURED]. [Generator](../../components/studio/production/build_registry.py) · [Seal](../../components/studio/production/lib/viewpoint-studio/release-seal.json) · [P1 HOLD_PRODUCT_DISPATCH](../p1/RESULT.md)

| Release identity | SHA-256 [MEASURED] |
|---|---|
| Payload seal | `4dcb3883f0d3b8ee4b0a05e5811b827dbddc43d2513e2816c65a251236da47a7` |
| Harness registry pin for `--expect-registry` | `9d422bd7d9bbc1dbbd3efeab2074aec89babd1e777beca830009816fef7eb3b1` |
| Launcher pin in the seal | `f8e1b3fe2e62af52994f413965a86708595e021702efc3ef9ff7bbeecfccd067` |
| MCP manifest | `30e27ef4c35107a643679ef801cbff6b207712b5a92d62abd15390b6fd8d69fa` |

## Public command

From the checkout root, use a fresh output directory under the unit's ignored `runs/` directory. The explicit frame range selects an inclusive window within `ab/shot.json` while the receipt binds the original JSON bytes. Omit `--frames` to render the full bound excerpt. The launcher prints the receipt path and digest when rendering, encoding, decoding and the fresh reopen have passed. [Shot binding](../shot.json) · [Public route](../../components/studio/production/lib/viewpoint-studio/episode_cli.py) · [S1 renderer](../s1/RESULT.md)

```bash
awk '/^MemAvailable:/ && $3 == "kB" && $2 >= 20 * 1024 * 1024 { ok = 1 }
     END { exit !ok }' /proc/meminfo &&
systemd-run --user --scope --quiet --collect --expand-environment=no \
  -p MemoryHigh=14G -p MemoryMax=16G -p MemorySwapMax=0 \
  -- nice -n 15 taskset -c 0-15 \
  components/studio/production/bin/viewpoint-studio --episode \
  --shot ab/shot.json --binding-root "$PWD" --source-root ~/Documentos/vp3d-pilot \
  --profile prod-gpu --frames 241 244 --witness-frame 241 --out ab/s1b/runs/manual-prod-gpu
```

`--episode --shot ab/shot.json --help` lists the retained-shot options. The existing `viewpoint.episode-recipe/v1` dispatch still uses the `af.episode` and `af.episode.status` handlers. For the deterministic replay, use `--profile gate-det`, `MemoryHigh=6G`, `MemoryMax=8G` and a separate output directory [TARGET]. The check compares the unencoded PNG digests with A2 and verifies the smoke MP4's own decode and cadence. A2's published MP4 covers the full Reaction excerpt. [Checker](check.sh) · [A2 receipt](../runs/reaction/gate-det/cold/receipt.json)

## Live witnesses

Both public capability commands exited **0 [MEASURED]**. The first accepted the harness registry pin. The second returned the episode capability roster. [Studio capabilities](runs/positive.79mMOCdE/default.json) · [Episode capabilities](runs/positive.79mMOCdE/episode.json)

The production run rendered frames **241–244 [MEASURED]** through Cycles CUDA with in-process OIDN CUDA readbacks, encoded with `h264_nvenc` and passed the fresh reopen of frame **241 [MEASURED]**. The reopen measured **0.999727 SSIM and 0.018018 RGB8 MAE [MEASURED]** against S1's minimum **0.865249 SSIM** and maximum **3.366725 RGB8 MAE [CITED]**. The public response binds receipt SHA-256 `51ae9c4f34e5a014e3640aba2555c0a2bb088fe1ec1896a1f32e6f2dcecbdeb7` [MEASURED]. [Production response](runs/positive.79mMOCdE/prod-gpu.json) · [Production receipt](runs/positive.79mMOCdE/prod-gpu/receipt.json) · [A5D envelope](../a5d/runs/envelope.json)

The first cold invocation returned `HOLD_DEVICE` when OIDN CUDA device commit exhausted its allocation retry. The successful invocation reused the kernel compiled by that run and started a fresh Blender process. The checker allows one fresh-process retry [TARGET] for this specific allocation error and keeps the failed dispatch and its logs. [First refusal](runs/positive.shFUZfON/prod-gpu.json) · [First scope receipt](runs/positive.shFUZfON/prod-gpu/scope.json)

The public gate-det render reproduced the A2 Reaction PNG bytes exactly and reopened frame **241 [MEASURED]** to the same digest. The public response binds receipt SHA-256 `5333b67c10c9b0ad8c2eea5775ca2eea6db9c1738c9f087b9e05466b421eda3e` [MEASURED]. The A2 receipt SHA-256 is `f8a64b99b7bb0248b075e980e8dfbaec02e5c24a046b5a3a7e92d20af2043598` [MEASURED]. [Gate-det response](runs/positive.79mMOCdE/gate-det.json) · [Gate-det receipt](runs/positive.79mMOCdE/gate-det/receipt.json) · [Verification](runs/positive.79mMOCdE/verified.json) · [A2 receipt](../runs/reaction/gate-det/cold/receipt.json)

| Frame [MEASURED] | A2 and gate-det PNG SHA-256 [MEASURED] |
|---|---|
| 241 | `cf6515bc9ddc4451fcef12304230aa487f8082a6707d8b713161b9be3294ff13` |
| 242 | `80a904357207fefd1686646339f4a0cb227c3b8511ca7f2c32a4d08120efe607` |
| 243 | `3db7b7d65dbed4635bba96eadb0f96941e9f92d9c67c72ca8e5f74fc9780ec53` |
| 244 | `75145131719e17606323213b3b167563948f9f1e791300cb1f1c89b31bea7610` |

## Check results

| Invocation | Exit [MEASURED] | Result |
|---|---:|---|
| `check.sh positive` | 0 | `PASS_S1B`. Seal and registry pins verified, both capability commands admitted, both smoke dispatches passed, and all **26 Studio tests [MEASURED]** passed. |
| `check.sh [negative] unsealed-file` | 1 | `HOLD_SEAL`. Both launch modes returned `registry_stale` for the extra payload file. |
| `check.sh [negative] stale-pin` | 1 | `HOLD_SEAL`. Both launch modes returned `registry_stale` for the altered seal bytes. |
| `check.sh [negative] cpu-denoise` | 1 | `HOLD_DEVICE`. The control substituted CPU OIDN on a fixture with valid Cycles CUDA readback. |
| Empty or invalid invocation | 2 | Usage. |

[Checker](check.sh) · [Studio tests](runs/positive.79mMOCdE/studio-tests.log)
