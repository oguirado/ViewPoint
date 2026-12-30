# SN-V-SOUND · GemDroid sound and score

**PASS_TECHNICAL**. The locked H.264 picture is bit-identical at **1920 × 1080, 24 fps and 288 frames [MEASURED]**. Stereo AAC presents **12.000 s at 48 kHz [MEASURED]**. FFmpeg measured **−15.91 LUFS integrated, −2.08 dBTP and −2.44 dBFS sample peak [MEASURED]**, with no digital clipping. Raw AAC decoding exposes **512 tail padding samples [MEASURED]** beyond the declared edit. The labelled **24.000 s [MEASURED]** review has a digitally silent first half. Operator preference is **AUSENTE**. [Take](take.mp4) · [Review](REVIEW.mp4) · [Positive receipt](evidence/check-positive.json)

Decoded onsets measured **0 samples [MEASURED]** from PLAY contact at **frame 215 / 8.916667 s** and CRT ignition at **frame 219 / 9.083333 s [MEASURED]**. Cap bottoming also occurs on **219 [MEASURED]** and has its own seat sound. The evaluated sole trace places the Notice step on **46** and the Approach steps below the crop on **66, 86, 106, 126, 146 and 172 [MEASURED]**. The first antenna rebounds land on **263 and 264** and the hop touches down on **266 [MEASURED]**. The cue sheet records each placement. [Cues](CUES.json) · [Sole trace](evidence/sole-trace.json) · [Face shot map](../face/SHOTS.json) · [Face scene receipt](../face/evidence/scene-positive.json)

| Stem | Sounds | Provenance |
|---|---|---|
| Ambience | Room air, side-wall air, transformer bed, sustained CRT buzz | Filtered seeded noise and sine partials synthesized here |
| Foley | Boot taps and toe taps, Hop landing | Synthesized chirps, resonances and filtered noise |
| Foley | Neck, knee, ankle, wrist and hop servos | Synthesized modulated oscillators and filtered noise |
| Foley | PLAY switch click and cap seat | Synthesized short noise bursts, resonances and chirps |
| Foley | CRT thump, rising flyback whine and static crackle | Synthesized chirps, relay transient and pulsed filtered noise |
| Foley | Antenna boing and answering vibration | Synthesized damped, pitch-bent resonances |
| Music | Muted keys, curious motif, warm major-ninth ignition and reaction chords | Original procedural score using additive and phase-modulated synthesis. The score ducks at PLAY, CRT and landing. |

All delivered sounds originate in `generate.py`. The clay `SN-EF-SHORT` stems `crt.wav`, `door.wav`, `play.wav`, `room.wav` and `steps.wav` were traced to the original procedural short assembly. [Generator](generate.py) · [Clay assembly](../short-assembly/assemble.py) · [Clay provenance](../short-assembly/MANIFEST.json)

Gate exits were **0 positive, 1 negative and 2 invalid [MEASURED]**. The controls independently rejected the **4-frame / 166.67 ms** click shift, the **−6.02 LUFS** mix and the re-encoded video **[MEASURED]**. The scoped CPU jobs satisfied RAM admission. Stub inputs and the `SN-V-SOUND` RP4 registry row are **AUSENTE**. The final source in the supplied context package scopes this delivery. [Gate](check.sh) · [Negative receipt](evidence/check-negative.json) · [Manifest](MANIFEST.json)
