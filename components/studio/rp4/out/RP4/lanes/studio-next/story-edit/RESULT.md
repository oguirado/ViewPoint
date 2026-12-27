# SN-C-STORY · PASS_FIXTURE_TECHNICAL

The cold replay rendered the four-shot clay cut at **640 × 360, 24 fps, 30 s and 720 ordered frames [MEASURED]**. Both the MP4 and lossless picture decoded to EOF. Cuts landed at frames **120, 408 and 528 [MEASURED]**. [Animatic](animatic.mp4) · [Lossless picture](picture-lossless.mkv) · [EDL](EDL.json) · [Render receipt](evidence/render.json)

| Shot | Edit frames, inclusive [MEASURED] | Prop continuity |
|---|---:|---|
| `establish` | 0–119 | GemDroid notices the dark CRT. PLAY is up. |
| `approach-press` | 120–407 | Full-body master shows the walk, loaded stop, press and release. |
| `discovery` | 408–527 | Eyeline cut carries the lit CRT and raised cap. The silhouette follows GemDroid. |
| `reaction-end` | 528–719 | GemDroid repeats the gesture and settles. The CRT stays lit. |

Decoded fork contact spans **322–355 [MEASURED]**. PLAY bottoms and the CRT lights at **328 [MEASURED]**. The footfalls begin at **151 [MEASURED]**. The switch and CRT stems begin at **328 [MEASURED]**. The decoded AAC passed cue sync and pre-contact checks, and all **3 captions [MEASURED]** matched the cue sheet. [Cues](inputs/cues.json) · [Captions](captions.en.srt) · [Stems](stems) · [Positive receipt](evidence/check-positive.json)

The standalone gates returned **positive rc 0 and negative rc 1 [MEASURED]** with byte-identical receipts to the replay. The negative gate rejected the early CRT at **300 [MEASURED]**, a bound clip with no visible fork contact, swapped picture segments and a leading mux click. An invalid mode returned **rc 2 [MEASURED]**. [Standalone exits](evidence/standalone-gate-rcs.json) · [Negative receipt](evidence/check-negative.json)

The refreshed panel packets verified at **rc 0 [MEASURED]** against the same render receipt and gate-tested movie hashes. Each movie has **338 diagnostic frames [MEASURED]**. Substituting a gate hash was rejected. [Depth-zero handoff](panel/REVIEW_AFTER_SEAL.md) · [Panel receipt](evidence/panel-check.json) · [Panel control](evidence/panel-stale-gate-control.json)

The task’s alternate **16 GiB [CITED]** scope admitted the replay at **32.07 GiB [MEASURED]** of post-cap headroom. The first alternate attempt exposed a mid-replay niceness change. Each phase now verifies its inherited value. [Admission](evidence/replay-ram-admission.json) · [Astra FIX archive](evidence/astra-review/review.json) · [Manifest](MANIFEST.json)

The local CPU clay backend and edit intent are fixture stubs. The native Blender binder refused the procedural SET with `set_registration_invalid`. The admitted Wave D take, independent viewer receipts, picture lock and `SN-C-STORY` row in `RP4_UNITS.jsonl` are **AUSENTE**. [Native bind](evidence/native-blender-bind.json)
