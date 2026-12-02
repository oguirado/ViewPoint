# SN-C-LAYOUT-CAM blind handoff · HOLD

Run at depth **0 [TARGET]**. The launcher evaluates the technical gate before dispatch. The no-dispatch readback returned **1 [MEASURED]** with `camera_acceptance_floors_unmet`.

```bash
cd /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/layout
./run-panel.sh layout-replay --retry initial
```

The local layout-replay receipt is `HOLD`. Its SHA-256 is `0e2f1a3fb5fbd71d00d7b5458a830cdae88a2e222fbcb2b499c0eafec04f67c9` [MEASURED]. The staged attempt `retry-d9886aadf835ef6e` has SHA-256 `db450b0bc005c28b12c9827868e08014fd6af8dd5335629a770ca669c9fea159` [MEASURED]. It pins fresh slots with counterbalanced order, the native sampling windows and the exact viewing-context bytes. [Paired receipt](stop-camera/review/receipt.json) · [Staged attempt](stop-camera/review/attempts/retry-d9886aadf835ef6e/attempt.json) · [Registration](stop-camera/evidence/registration.json)

| Role | Opaque pack | Movie SHA-256 [MEASURED] | Runner readback |
|---|---|---|---|
| Hit | `b93f35e85bd2b37f` | `f65f8fc28121e71a91bcb764f44bbb8a38f9fb748f7ce79c5da17cda23b78319` | `REGISTERED`, `VERIFIED`, `REPLAY_IDENTICAL` |
| Dark miss | `c6bedbe8c571585a` | `5ece738a882bab3af82a3218729587add277145f42ecf9d5d0589cc2835e9dd3` | `REGISTERED`, `VERIFIED`, `REPLAY_IDENTICAL` |

Both clips use **640 × 360, 288 frames at 24 fps [MEASURED]** and the STOP contact plan. The bound technical verdict is `HOLD`. Blind seals, independent stance and candidate scores are **AUSENTE — no inventar**. [Gate](stop-camera/evidence/check-positive.json) · [Review protocol](../review-protocol/USAGE.md)

The original `CAM_M` packs are `58447d99f3bea0d2` and `9dcfecd3103db61c`, with archived review `HOLD` / `reserve_required` at `retry-fa245ca07eb52014`. Hydrogen scored **44**, Astra **38**, and Carbon **29 [CITED]**. The STOP registration receipt has SHA-256 `d97f0a7634a0e85ec292fa615776470af81bac4451d15128291785c319dc6271` [MEASURED]. TURN `ccbf3d5a487e9cc5` / `b0603d21f7783dc1` and retry `retry-fc1a586f37cdf0b4` supply the original layout-replay pattern. The performance lane advanced its active layout-replay receipt during this round. [STOP receipt](../performance/stop/panel-stage/receipt.json) · [STOP score](../performance/stop/panel-stage/attempts/retry-fa245ca07eb52014/run/score.json) · [TURN receipt](../performance/turn/panel-stage/receipt.json) · [Performance active receipt](../performance/layout-replay/review/receipt.json)
