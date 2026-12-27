# SN-C-PERF-SETTLE · TECHNICAL_PASS

The final L boot plants at scene frame **148 [MEASURED]**. The pelvis advances **5.64 px [MEASURED]** and then drops **4.49 px [MEASURED]** before the reach. The sole slides **0.00 mm [MEASURED]** with **221.47 cm² [MEASURED]** of tread support. Each movie has **264 decoded frames [MEASURED]** identical to STOP outside scene frames **144–167 [MEASURED]**. Hit contact, cap travel and CRT onset stay at **191/192/195 [MEASURED]**. The miss peaks at **47.45 grey levels [MEASURED]**.

SETTLE is `READY_FOR_DEPTH_0` with hit `86466c2b55090a98` and matched miss `27ee20864f4a1269`. Minimum admitted headroom was **25.66 GiB [MEASURED]**. [Registration](settle/panel-stage/receipt.json) · [Technical proof](settle/evidence/technical.json)

`./check.sh positive` exited **0 [MEASURED]** and `./check.sh negative` exited **1 [MEASURED]**. The negative gate rejected a sliding sole, the original STOP trajectory, a lit miss, false contact and unreadable misses. Offline controls verified a dark miss with a `MAJOR` annotation can pass and a full hit with a frame-cited `MAJOR` holds. [Negative gate](settle/evidence/check-negative.json) · [Protocol gate](settle/evidence/check-protocol.json)

The historical `HOLD_MAJOR` score and cited attempt receipts retain their pins. Live paired judgment, independent stance and operator preference are **AUSENTE**. Provider calls and live-panel launches were **0 [MEASURED]**. [Historical score](paired-q1r6/score.json) · [Panel handoff](PANEL_HANDOFF.md) · [Manifest](MANIFEST.json)

The evidence here covers the supplied STOP and clay-proxy comparison only.
