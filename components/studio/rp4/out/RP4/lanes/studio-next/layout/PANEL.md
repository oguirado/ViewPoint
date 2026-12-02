# SN-C-LAYOUT · Wave C panel handoff

| Packet | Source and scope |
|---|---|
| Original clay | `59bd512853a701fc` replays under current-rule ID `7196150e69d4bf9c`. The source calls its camera `Full-body three-quarter`. Equivalence to `CAM_M` is AUSENTE. Use this pack for the original acting read. [Source receipt](panel/staged/source-receipt.json) |
| Layout replay | `1668a1fc288bae8a` binds the normal-speed hit to `CAM_M`, the frozen `layout_pkg.blend` and the SN-C-PERF proxy assembly. Dark-miss pack `6d3df5a51db4af44` uses the same camera, render settings and clock. Both packs preserve 288 native samples [MEASURED]. [Staging receipt](panel/matched/INPUTS.json) |
| Qualified assembly | The production take requires a digest-pinned Wave B assembly with Astra qualification, retarget calibration and fresh camera-bound hit and dark miss. The preflight returned `joint_prototype_hold`. Replay and panel evidence are AUSENTE. [Preflight receipt](../performance/layout-replay/evidence/qualified_preflight.json) · [Integration contract](../performance/QUALIFIED_REPLAY.md) |

At depth zero, run the original clay panel and the paired layout panel with separate fresh viewers for each promotion.

```bash
bash panel/RUN_AT_DEPTH0.sh --original
bash panel/RUN_AT_DEPTH0.sh
```

`--check-only` verifies handoff hashes and the matched native clock. `--stage-only` verifies the current-rule sample packs in the admitted CPU scope. It accepts `--original` for the original clay. For the matched run, the parent seals the roster, including both movie and sample-manifest digests, camera, scene digest and shared native clock, in `panel/run/matched/receipt.json`. A private seed counterbalances the primaries' opaque first views. Each viewer must report full, normal-speed playback before diagnostic frames. The parent invokes `pair-seals` before opening rubric or judgment tasks and `pair-score` for the final disposition. Unavailable playback propagates `CANNOT_SEE` with rc 1 [TARGET].

A `CANNOT_SEE` receipt supplies an absolute `next_command` with `--retry` and preserves `--original` for the clay. Run it once newly eligible independent viewers can play the full movies. The command creates a fresh `attempts/retry-<id>` under the selected run with new viewer registrations. It reuses the sealed sample packs and leaves the failed seals and previous verdict in place. A partial `HOLD` in that attempt supplies `--attempt=<id>` for resumption. Both operations use the same admission and depth checks.

An independent annotator records the weight-bearing boot and native stance intervals on the pinned movie clock. The measurement receipt binds the annotation and verifies floor gap and slide at most 1 cm [TARGET]. Ask the blind viewers what supported the robot at the stop and what woke the TV. They must see cap contact and hand withdrawal. An account that omits withdrawal fails the hit action match. The control must stay dark. Promotion requires two individually passing primary cards and reserve arbitration on a release split or a 2-point axis spread [TARGET]. Preserve at least 8/10 per axis, 34/40 on the first four, 43/50 overall [TARGET] and no confirmed MAJOR. Repeat with fresh viewers on the qualified assembly. [Review protocol](../review-protocol/USAGE.md)
