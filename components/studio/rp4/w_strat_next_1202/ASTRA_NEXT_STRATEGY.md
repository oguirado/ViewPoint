# ViewPoint next phase · Cut to the face, then let the CRT answer

**Make the Reaction close-up the first new candidate.** GemDroid’s weighted walk earned an operator preference, but the braking pass earned “No veo diferencias sinceramente” even though its timing checks passed. A cut from the hand on PLAY to a face large enough to read changes what the viewer sees at normal speed. It also gives the next eye performance a fair test while keeping the animation, set and sound fixed for the camera comparison.

## Evidence and queued blinds

The operator preferred the newer take in X/Y `6–9` [CITED]. X/Y `10` [CITED] tied, so `U6` remains incumbent and `U7` is dropped. `U8` was built on `U7`. Use its port `U8B` for review. The factory recorded `PASS_TECHNICAL` for `U6`, `U7`, `U8`, `U8B` and `U9` [CITED]. The subsequent phase record gives `U8B` and `U9` Muse Wonder `ACCEPT` [CITED]. Their REA receipts and operator preferences are **AUSENTE — no inventar**.

| Blind | Exact pair and deciding question | Release decision |
|---|---|---|
| X/Y `11` [TARGET] | `U6` vs `U8B`. **Which take shows the CRT lighting GemDroid’s hand and visor when it switches on?** | Send the existing blind to REA first. Only a valid `visible_difference` verdict confirming a visible change releases this pair to the operator. |
| X/Y `12` [TARGET] | `U8B` vs `U9`. **Which take shows GemDroid recoil from the screen, then lean back toward it?** | If the operator retains `U8B`, send this exact pair to REA, then to the operator on a visibility pass. If `U6` survives, port only the `U9` acting onto `U6`, regenerate the blind and repeat every gate against `U6`. While the lighting decision is unresolved, hold the dependent comparison. |

**REA is the visibility gate for every row, including the queue.** Use `rea review` with `visible_difference` on the exact `REVIEW_blind.mp4`, at delivery crop and speed, with `KEY_operator.json` withheld. The specified review uses DeepSeek V4.1 Flash for five blind evidence reads and Gemini 4 Carbon high for the verdict [CITED]. Availability was estimated for the morning of 2 December [CITED]. Record the verdict, the visible beat and the reviewed media hash. A visible difference confined to an encoding glitch or unrelated cut sends the candidate back to production.

- **No difference:** withhold the pair, retain the incumbent and either enlarge the intended change or retire it. A revised render needs a fresh review.
- **Unknown, unavailable or invalid receipt:** hold the pair. Check playback and receipt identity, then retry REA. Persistent uncertainty keeps the pair out of the operator queue.
- **Visible:** release the exact blind. Only operator preference promotes the candidate. A tie keeps the incumbent. Pixel MAE was `1.37` for the visibly different `U4/U5` pair and `2.26` for the indistinguishable `U6/U7` pair [CITED]. Use pixel differences to locate unintended edits.

## Production units in blind-review order

All new unit and blind identifiers below are [TARGET]. Each unit consumes the latest operator-retained take. If a predecessor loses, build on the surviving take and verify that the proposed action reads in its framing.

| Unit and blind | Owns / consumes | Visible target and operator question | Factory method and positive gate | Negative controls that must fail |
|---|---|---|---|---|
| **`U10` · Reaction close-up · X/Y `13`** | Owns the Reaction camera. Consumes the retained acting, Contact exit, CRT direction and locked audio. | **Which cut lets you see what GemDroid feels immediately after pressing PLAY?** Keep the visor and enough shoulder in frame to read the response. | Reframe the existing Reaction shot at its existing cut. Verify a larger projected visor, readable eyes through the pose extrema and an eyeline back toward the CRT. Pin pose, lighting and cut timing. | Restore the incumbent framing to fail the shot-scale check. Cross the CRT eyeline while preserving face size to fail screen direction. |
| **`U11` · The eyes find the screen · X/Y `14`** | Owns Reaction eye animation. Consumes the retained framing, head movement and ignition cue. | **Which GemDroid visibly finds the lit screen and holds its gaze there?** | Key a broad eye change from the hand region toward the CRT, then hold through the body settle. Check projected eye travel, target direction and eye-to-visor separation in the delivered shot. | Freeze the eyes while retaining head motion. Reverse their destination while preserving travel and timing. |
| **`U12` · PLAY gets an answer · X/Y `15`** | Owns CRT phosphor content after ignition. Consumes the existing PLAY press, CRT glass and retained camera. | **Which press produces an answer you can recognize on the screen?** | Animate a large PLAY triangle emerging on the existing glass after contact. Verify its outline is legible in the delivered crop before the cut and preserve the retained ignition spill. If the screen has insufficient visible time or area, hold this unit. | Replace the triangle with equal-brightness uniform phosphor. Separately show the intact symbol before contact. |
| **`U13` · Reach again, then reconsider · X/Y `16`** | Owns a closing hand-and-torso phrase. Consumes the retained press, release, Reaction and final hold. | **Which ending makes you expect another press, then shows GemDroid change its mind?** | Use the closing hold for a visible reach toward PLAY, a pause short of contact and a withdrawal. Keep paired runtimes and audio matched. Verify the hand separates from the torso, reverses before the cap and settles without another click. | Hide the reach behind the torso while preserving world-space motion. Separately let the hand depress PLAY again. |

The camera offers the largest **expected** immediate jump because it changes face scale across the whole Reaction shot. Eye acting depends on that scale. The existing CRT offers a recognizable prop interaction without introducing another rig. A longer acting phrase earns its place once the press and response read clearly. A second character, environment rebuild and the parked per-asset physics mass contract can wait beyond this phase.

## Factory and acceptance

Sol 6.2 xhigh writes and Muse Wonder high reviews [CITED]. Run the factory build → render → diff loop through [`unit_chain2.sh`](/home/OPERATOR/Documentos/construct-rescate/build/rp4/tools/unit_chain2.sh). Require a successful `evidence/factory-receipt.json` for the exact candidate. Keep accepted lanes read-only. Replay the inherited face, gaze, cut, contact, ignition and sound predicates. Calibrate each new threshold against the incumbent and its named control before judging the candidate. New thresholds and receipts are **AUSENTE — no inventar**.

Require `./check.sh positive` → `0`, `./check.sh negative` → `1` with each control rejected for its intended reason, and invalid input → `2` [TARGET]. Deliver counterbalanced `REVIEW_blind.mp4` and sealed `KEY_operator.json` with matched playback and audio. Keep the key closed until the operator records preference or tie and the deciding beat.

Use CPU `blender -b`, an `8 GiB` scope and a `20 GiB` host floor [TARGET]. Pause renders during `00:10–08:45` Europe/Madrid [CITED]. Reuse existing assets. Any new generation uses local models only, with CC0 or Apache-licensed assets and no non-commercial weights.