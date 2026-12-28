# Local unattended episode production

The factory's local `viewpoint.handlers` module exposes `af.episode` and `af.episode.status`. The profile opens a supplied native Blender scene, applies the supplied clip and selects the pinned camera for each shot. It renders the source range, conforms the editorial ranges, muxes effects and English timed captions, and restores the private archive into a separately provisioned root. The restored edit includes native shot files, source PNGs, a frame-mapped JSON timeline, WAV, SRT and MP4.

## Install and discover

Use Linux with Python 3.11+, Blender 4.0, FFmpeg and FFprobe, bubblewrap and a running user systemd manager. The package contains the pinned factory CLI modules, the episode extension and an original procedural fixture. Extract `local-episode.tar.gz` into a fresh directory. To build from source against the pinned factory checkout, run:

```bash
python3 -B install.py --factory-root "$FACTORY_SOURCE" --target "$NEW_INSTALL"
```

From the extracted or installed root, discover the available operations:

```bash
python3 -EB -m viewpoint.handlers --list-capabilities
```

The new entries report `local_execution`. The `--dry-run` mode and `af.publish` authority remain governed by the upstream factory. This profile is for private local delivery.

## Provision, submit and resume

Provide four distinct, pre-existing directories for read-only assets, writable checkpoint state, the authorized private archive and a fresh restore root. The operator separately supplies a pinned `viewpoint.episode-policy/v1` that declares the exact scene, clip and camera reference for each shot, rights and effects, a render ceiling and the authorized destination. The operator's policy digest is a deployment input. The request cannot select output paths or change those grants. `viewpoint.episode_fixture.make` generates the runnable Signal Cart example and its policy.

The `viewpoint.episode-recipe/v1` document contains a frame rate, pixel dimensions, an ordered shot list and the effects/caption cues. Each shot supplies `id`, pinned `scene`, `clip` and `camera` objects of the form `{"path":"relative/path","sha256":"…"}`, a one-based inclusive `source` range and an inclusive `cut` range inside it. Each clip supplies native object names and the position and signal state at ordered frame keys. Each camera document pins the native object name, lens, sensor width, camera location and aim. Effects and captions use zero-based edit frames.

Create one request with a new `request_id` and the SHA-256 of the recipe bytes:

```json
{
  "schema": "viewpoint.episode-request/v1",
  "request_id": "signal-cart",
  "op": "af.episode",
  "args": {"recipe": "recipe.json", "sha256": "<recipe SHA-256>"}
}
```

Call the installed factory from its root:

```bash
python3 -EB -m viewpoint.handlers --execute \
  --artifact-root "$EPISODE_INPUTS" \
  --episode-state-root "$EPISODE_STATE" \
  --episode-archive-root "$EPISODE_ARCHIVE" \
  --episode-restore-root "$EPISODE_RESTORE" \
  --episode-policy "$EPISODE_POLICY" \
  --episode-policy-sha256 "$EPISODE_POLICY_SHA256" < request.json
```

Exit `0` returns `RESTORED` with the durable receipt. For a status lookup, set only `op` to `af.episode.status`. An interrupted run returns `READY_TO_RESUME` and committed events. After a lost response, resubmit the identical request. The provider reuses verified shot commits and the immutable archive object, and publishes the archive index and restore only once per request. After a render interruption, it restarts the uncommitted shot at the beginning of its range. Preserve the original artefacts, policy, runtime and destination roots for retries. A deliberate input change requires a new request ID and appropriate authorization.

Exit `1` returns `reason`, `retry_when` and `next_command`. A harness can retry `render_interrupted` with the identical request within its budget. The conformance-only `archive_ack_lost` follows the same retry contract. Resource holds require a fresh admission check. Treat camera, rights and identity refusals as terminal for that submission. Exit `2` reports launch, parser or infrastructure errors. Never enable `--conformance-faults` for a production request.

Blender and FFmpeg run with an effective user scope, inherited niceness with a floor of 15, CPUs 0–15, no swap, software rendering and an isolated network namespace. The standard `8G` profile reserves RAM against live scopes. The lane accepts the explicit `VP_EPISODE_MEMORY_MAX=16G` alternative only when subtracting 16 GiB leaves at least 20 GiB of available memory. Both profiles honor the Toro window and RAM checkpoints. Locale and child time zone are pinned to `C.UTF-8` and `UTC`.

## Verify

From this lane run `./check.sh positive` and `./check.sh negative`. From an extracted package run `python3 -EB -m viewpoint.episode_fixture.conformance positive --output "$NEW_EVIDENCE_DIR"` or replace `positive` with `negative`. The positive gate should exit 0. The negative gate should exit 1 after the expected refusal. The gate uses code licensed under AGPL-3.0-only and generates the original Signal Cart fixture content under CC0-1.0.
