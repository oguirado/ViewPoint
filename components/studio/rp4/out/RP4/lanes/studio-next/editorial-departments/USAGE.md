<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Editorial departments

Run from this directory with Python 3.11 or later, NumPy, Pillow, and FFmpeg/FFprobe with FFV1, libx264, AAC and mov_text. The optional dialogue example uses FFmpeg's Flite filter. The clay renderer uses the CPU.

```sh
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC
python3 -B editorial.py discover
python3 -B editorial.py execute --project fixture --request fixture/request.json --out review-build
```

`editorial.py execute` checks every project document against the request digests and returns a JSON receipt with the request ID and resolved output digests. Use an unused output directory for each request. A semantically invalid request exits `1` with `reason`, `retry_when` and `next_command`. Command and runtime errors exit `2` and include `detail` on stderr.

Edit `brief.json` for the set, shot order and action timing. Edit `blocking-plan.json` for actor placement, look targets and per-shot cast. `clay-proxies.json` contains the shapes and bindings. Select camera and lighting presets per shot from `cameras.json` and `lighting.json`. Keep both actors bound across the cut and keep camera placement on the same side. Update `cue-sheet.json` when action marks move. `schemas.json` describes the document shapes. The commands enforce cross-document constraints and media timing.

```sh
python3 -B blocking.py --project fixture --out blocking-review
python3 -B board.py --project fixture --out board-review
python3 -B sound.py --project fixture --out sound-review
python3 -B editorial.py build --project fixture --out authored-revision
python3 -B editorial.py build --project fixture --out dialogue-review --dialogue
```

Use `build` for authoring. To submit the revised project with `execute`, assign a fresh `request_id` and replace each request digest with the SHA-256 of its revised file. The dialogue option adds a separate stem and an English speaker caption for the reply. The delivered fixture uses effects and English SDH.

## Edit and conform

`delivery/timeline.json` carries the per-shot lossless source, handles, cast, camera and light, plus the WAV, stems and SRT. Source ranges are one-based inclusive. Edit and cue ranges are zero-based half-open. Move a cut within the available handles by updating both adjoining edit ranges, source cuts and handle counts. When the overall duration or cue marks change, regenerate the mix and subtitles. Save the revised timeline beside the original so its relative media references remain valid.

```sh
python3 -B conform.py --timeline delivery/timeline.json --out conform-review
python3 -B check.py inspect --project fixture --bundle delivery
./check.sh positive
./check.sh negative
```

The positive gate checks a byte-identical rebuild, a new conform with the cut moved, and a separate dialogue render. The negative gate exits `1` after the expected refusals and exits `2` if the harness fails.

## Blind playback

```sh
python3 -B panel.py prepare --bundle delivery --out blind-job
python3 -B panel.py judge --packet blind-job --card observation.json
```

Share the prepared packet through an authorized review surface. The packet contains the movie and questions. Ask the observer for a `rp4.editorial-observation/v1` card with the packet digest, observer identifier, notes and one response per question. Open the MP4 at normal speed with audio and English captions enabled.

## Adapter inputs

`fixture/upstream.json` records the accepted lane inputs and review digests. The fixture applies the `story-edit` stem roles and action anchors, `episode-adapter` source/edit clock conventions, `unattended-production` request pinning and CC0-1.0 Signal Cart primitives, `layout` lens presets and `performance` clay proportions and stop-before-contact rule. Pin's appearance, the relay set, action, captions and effects were authored for this fixture. The camera conversion uses a clay projection. The native ViewPoint and Blender providers can use the output contract as an adapter example.

Code and schemas are AGPL-3.0-only under [LICENSE](LICENSE). Fixture inputs and generated media are CC0-1.0. The product entry points resolve inputs and output paths locally. The upstream references identify the campaign sources for audit.
