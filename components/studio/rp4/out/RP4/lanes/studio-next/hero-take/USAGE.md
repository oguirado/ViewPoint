# SN-D-HERO harness

## Rigid template hero take

Run `./check.sh positive` from the hero lane. It verifies the sealed `take.mp4` and `contact-sheet.png`, checks the template render and actor opacity receipts, decodes the movie to EOF and reproduces the contact sheet. `./check.sh negative` changes one byte in a temporary movie copy and returns **1 [TARGET]** after observing `movie_sha256_mismatch`. A passing positive returns **0 [TARGET]**. Missing inputs, broken lineage and harness errors return **2 [TARGET]**. Read the fallback seal at `evidence/template-take.json` and the commands and hashes in `MANIFEST.json`.

The normal render entry point takes the pipeline lane and admitted run ID as runtime inputs. An offline retry can resume an existing studio LOOK admission and render fresh frames when the render stage has no passing receipt. A new run requires a fresh LOOK review.

```bash
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
/usr/bin/python3 -B "$PIPELINE_LANE/morning.py" reserve
"$PIPELINE_LANE/run_morning.sh" --live --look-mode studio --rig-mode template --resume "$RUN_ID"
```

Require the reserve command to pass before starting the runner. The runner checks RAM again and creates the **8 GiB [TARGET]** scope. Its render stage owns the lane locks and starts Blender in background mode. For offline execution, mount the run and evidence directories writable inside a network-isolated process with the remaining filesystem read-only. Use the successful render receipt's movie pin as input to the contact-sheet command below.

## Articulated preflight

`check.sh preflight` queries `SN-C-PERF` owner admission and returns a JSON refusal with `reason`, `retry_when` and `next_command`. The product implementation of `ARTICULATED_ADAPTER.json` is **AUSENTE**. In a hold handoff before a template seal exists, the positive and negative modes verify the recorded hold and exercise the candidate digest rejection.

## Independent pose oracle

Pass the runtime paths to the sealed pose oracle, joint producer, frozen comparator GLB and pipeline lane, with a fresh output directory. The wrapper verifies the producer and oracle file pins and stages byte-identical evaluator code. It updates the candidate digest in a local copy of the oracle map. The original contract, held-out cameras, registered pose roster and incumbent bindings carry through. With `--pipeline`, the wrapper calls `common.ram(8)` and checks the sealed oracle's own RAM and Toro admission every **2 minutes [TARGET]** for up to **3 hours [TARGET]**. It records the samples in `admission.jsonl` and retries if the oracle loses admission before starting. Blender runs in the oracle's CPU-only **8 GiB [TARGET]** scope with inherited niceness. An accepted comparison exits **0 [TARGET]**, a matched geometry rejection **1 [TARGET]**, and an admission refusal or harness error **2 [TARGET]**.

```bash
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
bwrap --ro-bind / / --dev /dev --bind "$EVIDENCE_DIR" "$EVIDENCE_DIR" --unshare-net -- \
  python3 -IB "$HERO_LANE/qualify.py" \
  --oracle "$ORACLE_LANE" --joint "$JOINT_LANE" --incumbent "$FROZEN_RIG_GLB" \
  --pipeline "$PIPELINE_LANE" --out "$EVIDENCE_DIR/current-rig"
```

For a native revision, append `--candidate "$JOINT_RELATIVE_BLEND"`. Give the `oracle_revision.file` path from the joint producer's manifest. The wrapper verifies the selected bytes against both the producer's revision record and its inventory. A provisional producer can send only its selected revision for independent diagnosis. Production admission still comes from the owner gate. The handoff sealer verifies that the comparison uses the current `oracle_revision.file` and `file_sha256`. Use a fresh output directory if the producer manifest changes during the run.

## Matched replay and independent stance

The owner `SN-C-PERF` check replays the sealed clay hit/miss with packet and digest verification in a read-only network-isolated subprocess. The wrapper derives contact intervals from the evaluated sole geometry without using the author's stance labels. It records the shared stance intervals, per-foot floor error and slide, and the hit/miss CRT outcome. This receipt covers computational stance on the clay pair. A qualified replay still requires independent stance and first-view receipts on the qualified movie digests, through the owner interface.

```bash
python3 -IB replay_check.py \
  --performance "$PERFORMANCE_LANE" --pins CURRENT_PINS.json \
  --out "$EVIDENCE_DIR/clay-replay.json"

./check.sh preflight "$QUALIFIED_BINDING" "$QUALIFIED_BINDING_SHA256"
```

The owner binding and adapter handoff are described in [QUALIFIED_REPLAY.md](../performance/QUALIFIED_REPLAY.md) and [ARTICULATED_ADAPTER.json](ARTICULATED_ADAPTER.json). The full render entry point is [GEM-PIPELINE-PREP/run_morning.sh](../../GEM-PIPELINE-PREP/run_morning.sh). The hold state leaves the production render stage unadmitted.

## Seal a completed hold

From the hero lane, run `python3 -IB seal_handoff.py --round 6 --run "$EVIDENCE_DIR"` for the manifest-selected revision workflow. The run directory must sit under `evidence/`. Capture outer command arguments as NUL-delimited `.argv` files with `printf '%s\0' "${argv[@]}"`, plus the exit codes in `qualification.rc` and `clay-replay.rc`. Keep the oracle output under `current-rig/` and supply `clay-replay.json`, `preflight.json`, `preflight.rc` and `context-pins.json`. After an initial refusal, use `--attempt qualification-retry` with the matching command records and `current-rig-retry/`. The sealer pins the current producer, checks both handoff modes and refreshes `RESULT.md` and `MANIFEST.json`. The positive mode attests to the documented hold and its evidence.

## Contact sheet after render

Supply the sealed MP4 and exact zero-based frame indexes. The default profile is **1920 × 1080, 24 fps, 288 frames [TARGET]**. FFprobe verifies the full native presentation timestamp sequence. FFmpeg decodes to EOF and extracts the exact samples with CPU decoding. The receipt binds the movie, sheet and each sampled pixel digest. Pass `--raster 640 360` for the clay control. Both output names must be fresh. Dependencies are Python, Pillow, FFmpeg and FFprobe.

```bash
python3 -IB contact_sheet.py --movie "$TAKE_MP4" --sha256 "$TAKE_SHA256" \
  --indexes 0 38 72 100 124 145 152 161 168 170 179 287 \
  --out "$DELIVERY_DIR/contact-sheet.png" --receipt "$EVIDENCE_DIR/contact-sheet.json"
```
