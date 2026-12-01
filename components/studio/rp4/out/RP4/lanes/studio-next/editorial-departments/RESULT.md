<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# PS-D-EDITORIAL · PASS_EDITORIAL_FIXTURE

**Across the Bench** follows Pin (`pin`, planted swivel rig) and Signal Cart (`signal-cart`, wheeled tilt rig) through the relay press and reply. The editable bundle includes storyboard PNGs, blocking and light data, handled lossless sources, a JSON timeline, WAV stems, English SRT and the conformed MP4. [Master](delivery/master.mp4) · [Timeline](delivery/timeline.json) · [Build receipt](delivery/receipt.json) · [Harness usage](USAGE.md)

| Verification | Result [MEASURED] |
|---|---|
| Default playback | 2 actors, 2 shots, 640 × 360, 24 fps, 96 decoded frames, 4.00 s. Cut at frame 42. The editable sources carry 8 handle frames. |
| Continuity and sound | Relay illumination and the switch and signal stems begin at frame 58. Four PCM stems at 48 kHz. Captions decode at edit intervals [15, 33) and [58, 73). |
| Replay and edit | 16 output files rebuilt byte-for-byte. Moving the cut to frame 44 reused the rendered sources and decoded all 96 frames. |
| Optional dialogue | Separate playback test decoded speech from frame 75 and a third caption spanning [75, 96). |
| Gates | Positive rc 0, negative rc 1, invalid mode rc 2. The eight controls covered actor substitution, flipped eyeline, early cues, stale cues or request pins, early muxed audio, stale muxed subtitles and a `cannot_see` observation. |

[Positive receipt](evidence/check-positive.json) · [Negative receipt](evidence/check-negative.json) · [Manifest](MANIFEST.json)

The fixture reuses the bounded `ACCEPT` records for `SN-C-STORY`, `SN-C-EPISODE`, `PS-B-UNATTENDED`, `SN-C-LAYOUT` and `SN-C-PERF`. The clay projection is the preview adapter. Native two-actor Blender conformance, an independent Wave D observation card, and a `PS-D-EDITORIAL` row in `RP4_UNITS.jsonl` are **AUSENTE**. The blind packet is `READY_FOR_DEPTH_0`. [Upstream pins](fixture/upstream.json) · [Blind job](review/job.json)
