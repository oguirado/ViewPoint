# SN-A-INCUMBENT · STRATEGY_1127B wave A

Frozen for waves B and C. The archive holds **8 live movies and 2,304 original PNG frames [MEASURED]**, including the earlier damaged control and the post-QLOOP-4 take that finished during capture. It carries each packed SET, live and stage receipts, historical commands, the smooth template and rigid rig, keyed and CMU mocap inputs, and the SET renderer. Each movie has `PASS_LIVE_RENDER` and production admission `WITHHELD` [CITED]. [Manifest](MANIFEST.json)

| Take | Legacy verdict and overall /10 [CITED] | Zero-based damage anchors [CITED] |
|---|---|---|
| `run-infx_1_f` | REJECT, 5 | Foot overlap 48, hover 96, hidden arm 164 |
| `run-0bhjdoq1` | Literal verdict AUSENTE, score 5 in handoff | Hover 96, smooth-weighted armor fold 164 |
| `run-ewu6p9lm` | REJECT, 6 | Hover 96, foreshortening 168, elbow cut 180 |
| `run-67jezr1z` | REJECT, 6 | Foot overlap 48, tip balance 144 and 180, shoulder socket and elbow wedge 180 |
| `run-2w3vbl6k` | REJECT, 5 | Weak weight transfer 48, wrist gap 162, obscured press 180 |
| `run-e6lig4ue` | REJECT, 6 | Gliding approach 96, obscured press 162, wrist gap 180 |
| `run-mck55gvf` | REJECT, 6 | Rocking approach 96, ankle gap 144 and 180, obscured press 170 |
| `run-i58fatf1` | REJECT, 6 | Tip balance 144, elbow cut 152 and 184, obscured press 164, sustained push 180 |

The post-QLOOP-4 movie is `run-i58fatf1`. The replay uses the preceding judged control, `run-mck55gvf`, so the press interval is tied to its archived frame record. [Failure index with one-based SET coordinates](FAILURE_INDEX.json)

`./check.sh positive` returned **0 [MEASURED]** after reopening the packed SET on CPU Eevee with llvmpipe. The fresh replay matched all **24 [MEASURED]** ordered frame identities and the archived MP4 SHA-256 at **640 × 360 and 24 fps [MEASURED]**. On movie frames **156–179 [MEASURED]**, SSIM against the archived take averaged **0.988625 [MEASURED]** with minimum **0.988316 [MEASURED]**. Projected RAM headroom was **28.13 GiB [MEASURED]** and the caller and scoped renderer both ran at nice **0 [MEASURED]**. [CPU proxy](proof/proxy.mp4) · [Fresh replay receipt](evidence/check-positive-round2.json)

The order check hashes decoded RGB pixels and the one-based Blender frame stamp. The reverse, adjacent swap, and identical-pixel swap all returned **1 [MEASURED]** in `negative-order`. A one-byte scene change returned **1 [MEASURED]** in `negative`. Invalid mode returned **2 [MEASURED]**. Repeating `python3 -B capture.py` returned **0 [MEASURED]** each time with byte-identical manifest and sealed outputs. [Order refusals](evidence/check-negative-order.json) · [Scene refusal](evidence/check-negative.json) · [Missing-pin and movie contrasts](evidence/check-pin-contrasts.json)

The original `run-0bhjdoq1` scorecard and the superseded `run-mck55gvf` worker-slot receipt bytes are **AUSENTE**. The handoff and preserved judge card carry their available findings. **4 historical keyed script versions [MEASURED]** are **AUSENTE** for upstream rebuilds of `run-2w3vbl6k` and `run-e6lig4ue`. Their digests and packed SET scenes are frozen. The scoped replay uses the saved scene. [Provenance and historical inputs](MANIFEST.json)
