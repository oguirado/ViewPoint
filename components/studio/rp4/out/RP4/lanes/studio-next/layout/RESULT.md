# SN-C-LAYOUT-CAM · HOLD

`CAM_A1` preserved full-body framing on every frame and gave the largest frame margin, weaker-sole area and cap displacement of the shortlisted angles. The left sole measured **37 px** at scene frame **154**, and the pelvis sank **10.81 px** at that frame [MEASURED]. The cap moved **3.78 px** at full travel, with **3.46 px** before CRT activation and at least **4/6** cap-face samples visible during the press [MEASURED].

| Camera | Minimum body margin | Minimum separate soles L/R | Vertical pelvis sink | Cap stroke |
|---|---:|---:|---:|---:|
| `CAM_A1` | 73.60 px | 37/102 px | 10.81 px | 3.78 px |
| `CAM_M` | 68.68 px | 36/115 px | 11.08 px | 3.71 px |
| `CAM_A2` | 66.39 px | 25/108 px | 10.95 px | 3.45 px |

Table values are [MEASURED]. Both selected clips miss the **60 px per sole** and **14 px sink [TARGET]** floors. The hit misses the **40 px cap-stroke [TARGET]** floor. The prior layout results and strategy cite **40 px [CITED]** for anticipation clearance. This round applies the task's explicit stroke criterion to the cap's displacement at proxy resolution. [Prior layout result](stop-camera/prior/RESULT.md) · [Strategy](../ctx-1128q/STRATEGY_QUALITY_1128.md)

Both clips decode through **288 frames at 640 × 360, 24 fps and 12.00 s [MEASURED]** on identical presentation clocks. The camera-independent scene readback matches the copied STOP sources for every frame. The hit first lights at scene frame **195 [MEASURED]**. The miss stays dark throughout, with peak luma **47.60 [MEASURED]**. CPU proxy render wall time was **967.23 s** with **35.81 GiB** projected RAM headroom and inherited niceness **0 [MEASURED]**. [Hit](stop-camera/take.mp4) · [Dark miss](stop-camera/matched-miss.mp4) · [Scope](stop-camera/evidence/scope_render.json)

`./check.sh positive` returned **1 (`HOLD`)**. Negative returned **1 (`REJECTED_AS_EXPECTED`)** after detecting the lit miss at scene frame **195**. Invalid usage returned **2 [MEASURED]**. The packs `b93f35e85bd2b37f` and `c6bedbe8c571585a` are `REGISTERED`, `VERIFIED` and `REPLAY_IDENTICAL`. The archived STOP `58447d99f3bea0d2` / `9dcfecd3103db61c` review retains `HOLD` / `reserve_required`. [Technical gate](stop-camera/evidence/check-positive.json) · [Lit control](stop-camera/evidence/check-negative.json) · [Archived STOP review](../performance/stop/panel-stage/attempts/retry-fa245ca07eb52014/run/score.json)

Run the staged command at depth **0 [TARGET]** from the layout directory. It returns `HOLD` on this pair's technical evidence.

```bash
cd /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/layout
./run-panel.sh layout-replay --retry initial
```

Observer launches, GPU jobs and paid provider calls were **0 [MEASURED]**. Blind acceptance, independent stance, Astra qualification and operator preference for `CAM_A1` are **AUSENTE — no inventar**. Promotion is `HOLD`. [Panel handoff](PANEL_HANDOFF.md) · [Manifest](MANIFEST.json)
