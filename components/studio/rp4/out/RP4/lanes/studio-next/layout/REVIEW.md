# Astra review fixes for SN-C-LAYOUT

The `astra-read` review returned `FIX`. The orchestrator's positive and negative runs each exited **3** [CITED] at `ram_admission_hold`. The archived revision recorded positive **0**, negative **1** [CITED]. Current writer attempts have their own receipts. [Astra review](../../REV-studio-next/layout/review.json) · [Review exits](../../REV-studio-next/layout/check_rc.txt) · [Archived receipts](evidence/review-baseline.json) · [Current verification](verification.json)

| Finding | Change and contrast |
|---|---|
| Anticipation distance | The camera sweep compares every candidate boundary pair without subsampling. The sweep passes a separated 50 px fixture and rejects the 4 px near-cap fixture [MEASURED] at the 40 px floor [TARGET]. The three pinned camera previews also clear that floor with the corrected metric. |
| Fresh Blender runs | Both public modes enforce RAM admission. The fresh scene-bound shadow receipt and intended rejections require admitted runs. See the writer's measured return codes and headroom in RESULT.md. |
| Sealed viewing retry | A `CANNOT_SEE` receipt starts a fresh attempt with the same source packs and a new registration. The local contrast verifies that the old seal still blocks its old slot, the fresh slot has no seal, and the previous seal and movie roster retain their hashes. |
| Report provenance | The camera settings are marked as authored and the orchestrator's RAM receipts are attributed separately from the current writer's attempts. |
| Blind release | The hit requires affirmative hand withdrawal. A sealed-account fixture with stop, press and the causal screen response fails on the missing `release`; the full account matches. |
| Physical contact | The evaluated glove triangles are clipped to the actual cap front boundary. The checked axial tolerance is 1 mm [TARGET]. The lateral miss reaches the same axial depth with no contact inside the cap boundary. Projected silhouette overlap remains a staging check. |
| Fixed cameras | World and projection matrices are evaluated on every native frame for `CAM_M`, `CAM_A1` and `CAM_A2`. The full negative gate checks a keyed lens and an animated parent with both direct action flags false. The local fixture also rejects missing frame coverage. |
| Contact shadows | The positive gate renders fresh CPU probes and verifies a receipt binding the reopened scene SHA-256, camera, frame roster and every image SHA-256. Local contrasts reject the archived unbound log, a wrong scene pin and a swapped probe. |
| Shadow and damage reporting | Shadow values come from bound reports. The damage sentence requires both refusal records with the expected manifest mismatch. The local contrast uses changed shadow values and incomplete receipts. |
| Paired panel | The parent binds both verified packs and their same native clock, verifies seals before scoring and propagates the paired verdict. Local adapter contrasts exercise an absent seal and `CANNOT_SEE` at the seal and scoring stages. |

The local fixtures return rc **0** [MEASURED]. Eligible Blender checks use `./check.sh positive` and `./check.sh negative`. [Fixture receipts](evidence/mask-retry-sealed/fixtures.json) · [Latest gate receipts](verification.json) · [Panel handoff](PANEL.md)
