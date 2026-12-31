# Max-concurrency strategy for quality wave Q1 (29 Nov)

The operator asked for maximum concurrency and maximum use of DeepSeek V4.1 Flash, which is very fast, very cheap and capable. The Maestro seat rule of 29 Nov, from the operator via Toro, sets the frame:

| Seat | Model | Cap | Images | Use |
|---|---|---|---|---|
| `vibe-deepseek` / `vibe-deepseek-tools` | DeepSeek V4.1 Flash (Vibe) | 48 [CITED] | No | Context, checks, simple code |
| `oc-deepseek-pay --tools` | DeepSeek V4.1 Flash (OpenCode Go) | 16 [CITED] | Yes | Visual pre-reads of frames |
| `vibe-large-tools` | Mistral Large 4 | 16 [CITED] | No | Second-family context |

Role law, unchanged: DeepSeek never reviews and never gives a verdict. The Carbon unit review, the blind panel primaries (Carbon, Hydrogen), the Astra reserve, Astra strategy and the operator A/B stay as they are.

## The bottleneck

| Stage | Wall time per candidate [MEASURED] | Parallelism today |
|---|---|---|
| Sol writer plus Carbon review | 20-60 min | 1 unit per lane |
| Proxy render, 640x360 | about 4-15 min CPU | 1 |
| Formal blind panel | about 80-100 min | 1 |

The formal panel is the binding constraint. So far every candidate has spent one full panel, and only one cause is tested per panel.

## Plan: wide cheap funnel, narrow expensive gate

1. **Lane A, visual pre-read triage (`oc-deepseek-pay --tools`, up to 16 lanes).**
   - Every candidate movie gets 1-3 neutral, blind DeepSeek frame readings in about 5 min [CITED, other front: 49 frames in 5 min], using the same report sections as the panel's blind accounts.
   - A candidate goes to the formal panel only when its pre-reads describe the intended beat: feet arresting the travel, hand-driven press, screen change after contact.
   - This is triage, not a verdict. The panel still decides.
   - Calibration first: wave `w_ds_preread_cal1` reads the 7 hits with known panel outcomes (Q1B, REACH, STOP, TURN, FOOTFALL, GATHER, RECOIL), blind under opaque labels. The pre-read is admitted as a filter only if it separates FOOTFALL (judge matched weight_stop for 2 viewers) from STOP/TURN/RECOIL (no viewer).
2. **Lane B, variant sweeps per hypothesis.**
   - Sol writes the parameterized scene change once, inside the unit.
   - `vibe-deepseek-tools` lanes generate N parameter variants and run check.sh on each: simple code, no review.
   - Render up to 4 proxy variants at once [TARGET]. The limits are 20 cores [MEASURED], an 8 GiB scope each, the 20 GiB RAM floor and the Toro window.
   - Lane A pre-reads every variant. Only the best 1, by pre-read plus geometry, goes to the formal panel.
   - Expected throughput: about 8-16 variants screened per formal panel, instead of 1.
3. **Lane C, context packs (`vibe-deepseek`, up to 48 lanes).**
   - Distil panel cards, judge outputs, lane RESULT files and logs into the briefs for Sol and Astra.
   - The orchestrator stops reading raw cards itself.
4. **Lane D, checks (`vibe-deepseek-tools`).** Run check.sh positive and negative, gate suites and log triage on every lane after each unit. Return rc plus the failing lines only.
5. **Two formal panels in parallel when two candidates qualify.** They run in disjoint lane directories. Watch the Gemini and AGY quota; hold if the quota reader reports the floor.

## Ramp and safety

- Concurrency ramp on Vibe: 8, then 16, 32, 48 lanes. Step up only after a wave without 429 errors. Report any 429 to Maestro.
- Host admission for every launch: MemAvailable at least 20 GiB, load5 at most 24.
- Renders run only in systemd scopes (MemoryHigh 6G, MemoryMax 8G), with Blender in -b mode.
- 0 paid provider calls during the freeze. The OpenCode Go and Vibe seats are subscriptions.
- One cause per formal comparison still holds. Sweeps vary only the parameter of that one cause.

## Calibration result (w_ds_preread_cal1, 29 Nov 21:40)

- **DeepSeek FAILS as a weight-stop triage filter.** It described a foot-arrested stop on all 7 hits, but the panel confirmed weight_stop only on FOOTFALL. Part of the cause may be the template: section 3 offered "arrested by the feet" as an option, which leads the reader.
- **It is accurate on frame-localized defects.** It found the head press on Q1B and the far foot hidden on REACH, STOP and RECOIL, matching the panel MAJORs. Scene, order and CRT timing are also correct.
- **Wall time is 9-20 min [MEASURED] per 40-frame reading,** not 5. The warm lane runs alone first.
- **Lane A is redefined** as a "defect pre-read". It produces frame-localized defect evidence for unit goals and for Sol briefs. It does NOT gate the formal panel.
- **A neutral, non-leading template (v2)** must be recalibrated before any triage use. The question should be "describe the motion of the feet, pelvis and torso", with no options offered.

## Recalibration v2, neutral template (w_ds_preread_cal2, 29 Nov 22:15)

- With no option offered, no reading uses the word "arrest". FOOTFALL (M05) is NOT singled out: it is described as "feet settle, pelvis at nearly the same height", like the others. **DeepSeek stays a defect pre-reader. It is never a panel gate.**
- **Useful recurring signal across independent readings.**
  - The pelvis sink is read as a "crouch" or "deep squat" on REACH, STOP and GATHER.
  - Two readings see the robot "turn its back to the camera" (STOP, RECOIL).
  - Both match the Carbon and Astra MAJORs.
  - Hypothesis for later units: a sink deeper than about 10 px reads as a crouch, not as a load-bearing catch. The rear three-quarter staging persists.
- Wall time is 526-1002 s [MEASURED] per 40-frame reading.

## Correction 30 Nov 00:20: Vibe DeepSeek DOES see images
Live test `w_vibe_img_test`: `vibe-deepseek-tools`, given `--tools --worker-cwd <frames dir>`, opened two real PNG frames and returned the pixels. Its answers were correct: a near-black screen at f150 and a mint screen at f194, the floor colour, and the arm low vs raised. The earlier "no image input" note was outdated. The plain `vibe-deepseek` seat (no tools) has no file reader, so use the -tools seat for frames.
- The project policy now allows `vibe-deepseek-tools` and `vibe-large-tools` (backup at .swarm/seat_policy.json.bak-1130-vibetools).
- Visual pre-reads should move from `oc-deepseek-pay --tools` (cap 16) to `vibe-deepseek-tools` (cap 48, huge weekly quota). Ramp 8 -> 16 -> 32 -> 48 and report any 429 to Maestro.
- The role law is unchanged: DeepSeek describes defects; it never judges. The weight-stop calibration result (non-discriminative) still holds.
