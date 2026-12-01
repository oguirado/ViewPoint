# Offline REA workflow graph

Run from `components/video-rea`. Pass each committed `vp.live_observe.segment/v1` manifest at its retained SHA-256 filename, or supply one independent `--pin` for each manifest in argument order.

```bash
python3 -B -m workflow_graph "${PINNED_MANIFESTS[@]}" --out "$GRAPH_DIR"
python3 -B -m workflow_graph "${PINNED_MANIFESTS[@]}" --out "$GRAPH_DIR" --self-check
```

`workflow_graph.json` is a private `rea.workflow_graph/v1` record with `promotion=false`. Repeating a build against the same destination verifies the existing bytes. Self-check reopens the inputs and verifies the saved graph without writing it. The CLI returns `LIVE_EXECUTION_PARKED` for `--live` and for evidence outside the private fixture profile.

## Cut layout

Each cut has its own directory. Cuts from the same normalized fixture share the clock files in their parent directory.

```text
parent.tsv
kept.tsv
pixels.framehash
CUT/
  SHA256.json
  w1/
    frames.manifest.json
    frames.json
    clock.json
    keyframes.json
    video_source.json
    refs.json
    artifacts/
    ui-state-fixture.json
  gui/
    segmentation.json
```

Use the W1 directory emitted by `python3 -m source`. Use `python3 -m segment` with the independent `--fixture-scope-sha256` to publish the GUI report. The committed cut binds the report's receipt digest. List every retained sample of the cut once, in W1 frame order.

| Manifest field | Value |
|---|---|
| `schema`, `origin`, `visibility`, `promotion` | `vp.live_observe.segment/v1`, `fixture`, `private`, `false` |
| `session`, `epoch`, `ordinal`, `id` | Session, nonnegative epoch, zero-based cut ordinal and durable segment ID |
| `inventory` | `af://sha256/` locator from the `segmentation.json` receipt |
| `clock` | Map from each of the three shared clock filenames to its retained SHA-256 |
| `samples` | Ordered sample records with `id`, `state`, `prev`, `parent_ordinal`, integer `pts`, rational `time_base` and `witness` |

The shared clock files are the Phase 0 encoder-order `{n} {ni} {ptsi} {tbi}` rows for the parent and selected frames, and FFmpeg's SHA-256 BGRA `framehash` for the selected frames. Each `witness` is an object with the cut ID in `segment` and the cut-local W1 index in `frame`. Hashes use the W1 canonical JSON encoding. A `state` is the digest of the canonical array `[session, epoch, masks, [width, height], masked_bgra_sha256]` using the segmentation fixture's privacy boxes. `prev` names the preceding verified occurrence in the epoch, with null at its start and at recorded gaps.

The graph retains the native inventories and their pins, exact visual states, screen records and distinct occurrence IDs. An edge cites the PNG digest of each endpoint and the native boundary digest where REA detected a screen boundary. The action stays `unknown`. A later standalone cut opens a snapshot at its first visible occurrence. Multiple cuts in one epoch must be consecutive in both cut ordinal and the retained clock. If the original PTS interval at a cut boundary exceeds either cut's pinned W1 sampling period, a non-null predecessor is refused. A null predecessor at a cut boundary starts a new chain and preserves both inventories, with no edge across the break.

## Retained Phase 0 fixture

Run this example from `components/video-rea`. The manifest paths and external SHA-256 pins are in cut order. The subshell removes the temporary output after self-check and the read-only lookups.

```bash
(
  set -e
  fixture=workflow_graph/tests/fixtures/lointake
  out=$(mktemp -d "$PWD/workflow_graph/.lointake-XXXXXX")
  trap 'rm -rf -- "$out"' EXIT
  args=(
    "$fixture/cut-0/segment.json"
    "$fixture/cut-1/segment.json"
    "$fixture/cut-2/segment.json"
    --pin 90e6fe9e16bd2efbb2f79cbf606b2d75d1642c8c746a4d9edc1003a17cb72717
    --pin 110c6e011618168b3a252d334043f89f7166582ebd404bf4a3e3c13b4d223ef5
    --pin 39146786ce36d611586ea80fdb6aa5dafeddbf3371950c57f2e70c9e7754697e
    --out "$out"
  )
  python3 -B -m workflow_graph "${args[@]}"
  python3 -B -m workflow_graph "${args[@]}" --self-check
  python3 -B -m workflow_graph "${args[@]}" --timeline
  python3 -B -m workflow_graph "${args[@]}" --screens
  python3 -B -m workflow_graph "${args[@]}" --elements
  python3 -B -m workflow_graph "${args[@]}" --occurrence sample-4
)
```

Each `cut.mkv` is a lossless FFV1 cut from FFmpeg lavfi `testsrc`. The synthetic source clones and flips frames and selects every other parent frame. Each `w1/ui-state-fixture.json` binds the cut's own W1 export and the shared synthetic privacy mask. The sealed `gui/segmentation.json` records `tessdata_absent`. The graph preserves repeated occurrences, records the observed transitions with `action=unknown`, and starts a new chain at the planted sampling gap between `cut-0` and `cut-1`.

## Frozen timeline annotation

`workflow_graph/tests/fixtures/lointake/timeline.json` is the independently authored expected timeline of that fixture: a canonical `rea.timeline_annotation/v1` record of at most 4 KB [TARGET]. It names its committed sources by SHA-256 and records each retained occurrence (ID, segment ordinal, frame, parent ordinal, integer `pts`, frame identity and screen id), the transitions between changing frames, the equal-pixel repeat, the retained gap and the OCR degradation. It was derived from the committed manifests, sealed reports, PNG artifacts and clock files alone, never from `workflow_graph.json`.

`workflow_graph/tests/test_timeline_annotation.py` reopens every annotated coordinate against those sources with its own standard-library verifier. It never loads `workflow_graph.json` or imports `workflow_graph`. A bank that moves an occurrence while leaving its pixels identical is refused by coordinate name, even when every carrier was re-pinned consistently. The annotation is frozen: its SHA-256 and the accepting commit are recorded outside this tree, and a readback must verify that pin before it compares a saved graph.

## Browse screens and occurrences

Pass the same manifests, pins and existing `--out` directory used to publish the graph.

`--screens` replays the pinned manifests, clock and GUI reports and compares the saved `workflow_graph.json` byte for byte before emitting the inventory. Each row in `screens` contains the cut-local `screen_id`, the canonical screen record's `sha256` and its `occurrence_ids` in replay order. Rows follow the first occurrence of each distinct digest. Identical screen IDs or pixels can come from different screen records.

Each row's `manifest` binds the first occurrence to its manifest path and pin. Its `inventory` identifies the sealed `gui/segmentation.json` by path, `af://sha256/` reference and JSON pointer to the screen record. Pass any listed ID to `--occurrence` to reopen that occurrence's screen and elements. The first ID reopens the row's manifest and report and returns the enclosing frame pointer. Append `/screen` to match the inventory pointer.

`sample-4` and `sample-5` reopen separately despite equal pixels. `--timeline` supplies the verified transitions and chain starts, including the start at `sample-4`. Screen inventory output carries `origin=fixture`, `visibility=private`, `promotion=false` and `action=unknown`.

The B12 unit receipt is under `successor_receipts.LOINTAKE_SCREEN_INVENTORY_B12` in
`UNIT_RESULT.json`. Omitting `successor_receipts` recovers the accepted B11 receipt,
including its full prior history.

## Browse elements

`--elements` reopens the committed cut manifests, `pixels.framehash` and sealed
`gui/segmentation.json` reports and verifies the saved `workflow_graph.json`
byte for byte. The lookup requires an existing graph and returns its
`graph_sha256`.

Each row in `occurrences` contains the `occurrence_id` in its `session` and
`epoch`, the manifest path and SHA-256 pin, and the inventory path,
`af://sha256/` reference and JSON pointer to the frame. Rows follow graph
occurrence order. Each row's `elements` array follows report order. Its entries
carry the reported `bbox` (x, y, width, height), `kind`, `text`,
`degraded_reason` and `ocr_reason`, and a JSON pointer to the exact element
in the sealed report, such as `/frames/0/elements/0`.

An empty report inventory still has an occurrence row with an empty
`elements` array and the frame's `degraded_reasons`. Equal-pixel occurrences
such as `sample-4` and `sample-5` retain separate rows and pointers. Reopen
either ID with `--occurrence` to inspect its native elements. The output
carries `origin=fixture`, `visibility=private`, `action=unknown` and
`promotion=false`. Live requests return `LIVE_EXECUTION_PARKED`.

The B13 unit receipt is under `successor_receipts.LOINTAKE_ELEMENT_INVENTORY_B13`
in `UNIT_RESULT.json`.

## Publish private recording controls from closed W1 cuts

Run from `components/video-rea` with an offline fixture bank containing
`parent.tsv`, `kept.tsv`, `pixels.framehash` and each designated `CUT/w1/`
directory. The cut clip digest is checked against the pinned W1 source
provenance. The writer verifies the sealed PNGs and their presentation order
against the retained clock.

```bash
python3 -B -m workflow_graph.recording_policy "$CLOSED_BANK" \
  --designation "$OWNER_DESIGNATION" --designation-sha256 "$DESIGNATION_SHA256" \
  --current-state "$OWNER_CURRENT_STATE" --out "$CONTROL_DIR"
```

Supply an owner-controlled canonical JSON designation independently of the
media. Use sorted keys, compact separators, UTF-8 and a terminal newline.
The designation has these fields.

| Field | Value |
|---|---|
| `scope` | `owner_designated_private_file` for the sealed file evidence or `owned_synthetic_fixture` for the synthetic fixture profile |
| `origin`, `visibility`, `promotion` | `recording`, `private`, `false` |
| `private_root` | Canonical absolute path of the owner-only root containing the bank and the output parent |
| `session`, `privacy_epoch`, `masks` | Owner's session ID, current epoch and list of pixel rectangles `[x, y, width, height]` |
| `clock` | Expected SHA-256 for each of `parent.tsv`, `kept.tsv` and `pixels.framehash` |
| `cuts` | Ordered records with unique `id`, `clip_sha256`, `refs_sha256`, half-open `first` and `stop` row indices in `kept.tsv`, and boolean `gap_before` |

Keep the designation and the owner's current privacy state outside the closed
bank. The current state is a canonical JSON object with only `privacy_epoch`.
Its epoch must match the designation. The cut intervals must tile the retained
clock in order. The output must be a fresh directory outside the closed bank.

The command publishes `recording_policy.json`, `privacy_state.json` and
`pins.json` together in an owner-only directory. It validates the staged policy
and state snapshot before publication and reopens the published policy with the
accepted reader. Stdout contains the same canonical record as `pins.json`.
Pass the emitted policy, `recording_policy_sha256` and `OWNER_CURRENT_STATE` as
`--recording-policy`, `--policy-sha256` and `--privacy-state` to the downstream
commands. Rotating `OWNER_CURRENT_STATE` revokes the policy, including when
rotation coincides with publication. The emitted `privacy_state.json` is a
snapshot of the approved epoch, pinned by `privacy_state_sha256`. An epoch that
becomes stale at the rename boundary leaves a complete directory whose policy
the reader refuses. An existing destination causes refusal. Live requests
return `LIVE_EXECUTION_PARKED`.

Run the scoped suite from the repository root.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  -- env -u RF_V_PUBLIC_EVIDENCE bash components/video-rea/workflow_graph/tests/run_scoped.sh
```
