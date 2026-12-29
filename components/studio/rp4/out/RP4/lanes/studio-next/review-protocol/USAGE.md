# Pinned review runner · usage

Entry point: `python3 -I rp_review.py <verb>`. Exit 0 means accepted or verified, 1 means refused or held with one
JSON line (`reason`, `retry_when`, `next_command`), 2 means the check could not run as specified.

## Review a candidate take

1. Pin the movie by digest: `sha256sum take.mp4`. A directory or a modification time never selects a movie.
2. Declare the contact plan from the take's own records, before anyone looks at pixels:
   - `declared --movie-sha H --set SET.json --motion-report motion-report.json --out declared.json`.
     Stance ranges of the motion report are zero-based and half-open; `last_index` is inclusive. The set
     registration and the motion report must declare the same press window. The declared camera travels with the plan.
   - or `declared --movie-sha H --contacts contacts.json --out declared.json` for an `rp4.e2e-vision.v1` contact plan.
3. `pack-id --sha256 H` prints the opaque pack id, then
   `build --movie take.mp4 --sha256 H --declared declared.json --pack packs/<id>`.
4. `verify --pack packs/<id> --movie take.mp4 --sha256 H`, then `replay --pack packs/<id>`.
5. `register --pack packs/<id>`, then, before any viewing context exists,
   `brief --pack … --text intended_action.txt --contract contract.json --source …`, then
   `technical --pack … --receipt render/receipt.json`.
6. From a depth-0 shell: `jobs`, `drive` the blind list, `jobs`, `drive` the card list and the judgment list, `reserve`,
   `score` or `calibrate`. `bash panel/RUN_AT_DEPTH0.sh` chains all of it for the registered packs.

## Verbs

| Verb | Does | Refuses |
|---|---|---|
| `declared` | derives the contact plan, camera included, from pinned take records | `declared_sources_disagree`, `declared_camera` |
| `build` | stages the movie by digest and writes the sample pack, read-only | `movie_hash_missing`, `movie_hash_mismatch`, `declared_movie_mismatch`, `declared_range` |
| `verify` | re-decodes the movie; checks timing catalog, rule, declared plan, time column, links, PNG digests and pixels | `movie_hash_mismatch`, `stale_pts`, `manifest_rule_diverged`, `pack_file_linked`, `sample_digest_mismatch`, `sample_pixels_mismatch` |
| `replay` | rebuilds the manifest and requires identical bytes | `replay_diverged` |
| `restore` | rebuilds from the pinned movie and swaps the directory entry of every drifted or linked file | `movie_hash_mismatch`, `replay_diverged`, `pack_boundary` |
| `register` | creates the two preregistered primary slots; the command line has no seat option | `panel_not_independent`, `pack_rule_superseded`, `slot_seat_changed` |
| `brief`, `technical` | bind, once, the intended action with its contract, and the technical verdict with the camera confirmation | `brief_already_set`, `technical_receipt_mismatch` |
| `blind-ctx`, `seal` | write a first-viewing context; seal a response against it and against the observer records | `brief_unbound`, `disclosed_brief`, `modified_brief`, `response_binding_mismatch`, `evidence_mismatch`, `already_sealed`, `receipt_*` |
| `card-ctx`, `accept` | release the rubric after the seal; accept a card bound to it | `unsealed_blind`, `copied_card`, `stale_pts`, `card_binding_mismatch`, `stale_card_brief`, `response_shape` |
| `judge` | accept the judgment of the independent judge over a sealed account | `unsealed_blind`, `action_contract_unbound`, `response_binding_mismatch`, `quote_not_verbatim`, `quote_negated`, `quote_too_short`, `quote_field_invalid`, `judgment_shape` |
| `score` | verifies every seal, card and judgment again; thresholds, MAJOR veto, quorum, agreement, action match | exit 1 with `HOLD` or `CANNOT_SEE` and reasons |
| `jobs`, `reserve`, `drive` | list open blind, card and judgment jobs; list the reserve on a split; run them | `recursion_obrero_vetada` at worker depth |
| `calibrate` | writes canonical axis scores, or AUSENTE with what is on record | `calibration_incomplete` |
| `containment`, `admission`, `checkpoint` | read back the scope, affinity and niceness; the RAM admission figure; the between-stage checkpoint | `--require`: `not_contained`; `ram_admission_hold`; `ram_checkpoint_hold` |

## Sampling rule in force

`rp4.sampling.v2-full-contact`: the 4 fps clock grid and the final frame, plus every native frame of each declared
foot-plant and hand-button interval, the approach, release and recovery, with a two-frame pad. Two declared stances of
the legacy anchors run to the last frame, so each anchor is sampled on all 288 frames.

Packs built under the retired landing-only rule keep their id and still verify. The panel refuses them for new reviews
with `contact_window_landing_only`.

## Viewing rule in force

`rp4.viewing.v2-native-frames` requires opening every supplied native frame of the segment in chronological order.
The index and presentation-time column support claims about speed, holds, and timing. `pixel_access` reports access
to frame pixels. Continuous movie viewing is optional. Record `PLAYBACK_UNAVAILABLE` in `unclear` when playback
is unavailable. Missing or incomplete frame access gives `CANNOT_SEE`. Frame-token and digest mismatches also
give `CANNOT_SEE` and prevent sealing.

Each new context pins `rp4.viewing-preamble.v2` and its digest. Existing sealed attempts verify against their
historical context layout and guide. Run `./check.sh positive --viewing-only` and
`./check.sh negative --viewing-only` for the small offline viewing gate.

## What a panel result needs

Every axis at least 8, the first four at least 34, the total at least 43, no MAJOR defect, pixels seen. All eights give
32/40 and 40/50 and fail. Beyond each card:

- both preregistered primaries, `viewer-1` on `carbon-high-read` and `viewer-2` on `hydrogen-read`; one primary alone leaves `HOLD`;
- every seal and card re-verified: context regenerated byte for byte, response and card hashes, the complete sealed
  account, and the swarm records of each call (wave receipt, prompt pack, seat registry, central ledger);
- a judgment of each primary account by the judge seat whose quotations are in the sealed account;
- technical `PASS` on the same bytes.

If the primaries differ by 2 or more points on an axis or split on release, the reserve is listed and the pack stays
`HOLD` until `astra-read` arbitrates. A scripted adapter can drive the whole flow in tests and always leaves `HOLD`.

The PERF launcher currently adds mandatory playback through `../performance/panel_adapter.py`. A new context
with those instructions receives `mandatory_playback` before dispatch.

## Paired clay adoption

From the sibling `performance/` directory at orchestrator depth **0 [TARGET]**, launch the registered STOP–SETTLE comparison:

```bash
./run-panel.sh paired-settle
```

Use `./run-panel.sh paired --reference <take> --candidate <take>` to select other registered pairs with a common native frame clock and dimensions. The runner stages both complete hits and both matched misses under opaque IDs, then derives a lossless excerpt from reference frame indices **144–203 [TARGET]**. It verifies the excerpt's pixels and presentation times against the reference and assigns identical excerpt bytes to both tie labels. The primary orders are exact reverses. Keep the role map and input pins with the orchestrator.

Each presentation uses `rp4.viewing.v2-native-frames`. Open every listed PNG in order and use its presentation time. View the movie at native speed when available. Seal the unaided account for every segment of the current movie before advancing. The card reveals the beat after all active viewers finish their blind accounts. Each card scores all five canonical axes for all six presentations. Each independent text-only match receives a single movie's sealed accounts. The `weight_stop` anchor requires a verbatim observation of a planted foot visibly arresting continuing forward motion.

`animation_readability` is the preregistered gain axis. The candidate must gain at least 1 point on that axis and clear 8 per non-texture axis, 26/30 for silhouette, animation and contact, and 35/40 including technical artefacts [TARGET]. The two subtotal floors preserve the original proportions, rounded up to whole points. The card reports raw textures against a shared clay frame. Proxy gain, floors, and axis-spread calculations use the other four axes. The identical-excerpt check uses all five. A loss on any scored non-texture axis holds the result, with same-index evidence retained where the viewer provided it.

A preference or qualification split, or a spread of at least **2 points [TARGET]** across non-texture hit scores or deltas, calls a fresh `astra-read` reserve. The reserve must corroborate adoption if called. An artistic `MAJOR` veto requires a frame-cited defect on a complete hit. The miss gate validates scene reach, hand clearance and cap rest, and the decoded CRT stays dark. The independent matcher verifies the viewer's sealed distinction between each miss and its hit's causal press. Lit misses, false contact, unreadable outcomes, tie failure, unresolved regression, `CANNOT_SEE` and missing quorum hold adoption.

After an initial `CANNOT_SEE`, restore access and append `--retry initial` to the comparison command. The fresh slate retains the pinned inputs under `visibility-retry/`. The launcher prints the verdict and the digest of `score.json`. `./run-panel.sh paired-q1r6` reads the archived FOOTFALL–STOP score in `performance/paired-q1r6/`.

Use `performance/check.sh settle protocol` for the corrected offline miss checks and `q1r6/check.sh` for the split-match fixtures. [Historical pins](q1r6/PINS.json) · [Paired matcher contract](q1r6/MATCHER_PAIRED.json)
