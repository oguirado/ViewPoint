# SN-VIEW-U5 · Contact and polish

**PASS_TECHNICAL.**

The pad seats on PLAY at frame 215 [MEASURED], follows the cap through frame 228 [MEASURED], then peels away. CRT ignition stays at frame 219 [MEASURED]. The final planted gap is 0.543–0.550 mm [MEASURED] and maximum cap-relative slip is 0.013 mm [MEASURED]. Each of the 4 checkpoints [MEASURED] replays with 0 intersecting triangle pairs at 217 sampled times, including 189 subframes [MEASURED].

The antenna tips peak at frames 255 and 257 [MEASURED] and shift 107.5 and 83.1 px in the Reaction camera [MEASURED]. Both are within 0.00038 mm of rest at frame 278 [MEASURED]. The U4 cut predicates replay as continuous, and the incoming wrist travels 48.16 px toward PLAY [MEASURED]. [Layers](LAYERS.json) · [Continuity](evidence/continuity.json)

Against the U4 take, the pad moves by up to 128.5 px and an antenna tip by up to 128.0 px [MEASURED]. [Picture reuse check](evidence/delivery-pose.json)

The U1B visor-to-arm clearance bound over the edit was 192.61 mm [MEASURED], against >50 mm [TARGET]. [Face-axis replay](evidence/face-clearance.json)

The take contains 288 frames at 1920 × 1080 and 24 fps [MEASURED], with 73 new CPU-rendered frames [MEASURED]. All 564 AAC packets [MEASURED] match U4 byte-for-byte, including timestamps. The 4 counterbalanced segments [MEASURED] cover the reach through Reaction. The review is 5.67 MiB [MEASURED]. [Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Blind review](REVIEW_blind.mp4)

`./check.sh positive` returned 0 [MEASURED]. `./check.sh negative` returned 1 [MEASURED]. The bezel, in-between tunnel, sliding polish and rigid antenna controls all triggered their intended rejection. [Positive receipt](evidence/check-positive.json) · [Negative receipt](evidence/check-negative.json)

The host admitted 16 scopes and refused 6 admissions [MEASURED]. Minimum admitted projected headroom was 20.89 GiB [MEASURED]. Commands, failed attempts and scope receipts are indexed in the manifest.

Contract stubs, a matching RP4_UNITS.jsonl row, operator review preference and a formal vision-pool receipt are **AUSENTE**.

The supplied SN-VIEW-U5 corpus scopes this report. [Manifest](MANIFEST.json)
