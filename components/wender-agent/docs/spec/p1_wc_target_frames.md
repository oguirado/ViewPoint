# P1 WC target frames — C-lane and actor-boundary design

## Source and contract

Reviewed `oguirado/wender-agent` at `bridge/integration`, observed head
`9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7` on 2026-10-21.
The task metadata cites an earlier `60fdf74177f9c366b40f29e65585b0dc01e316b9`;
the worker branch was created from the **observed** integration head.
The original Godot target already had `GodotMetadataObservation`
(`wender/perceive/godot_window_target.py:55-79`) and a status-only return
(`wender/perceive/godot_window_target.py:304-308` in the bound source).
We retain that path; metadata cannot be an `Observation` with `frame=None`.

Source citations, all to the observed integration revision:
- `wender/perceive/session_registry.py:58-69`: structural Handle with
  `kind, canonical_id, generation`, positive generation; `:120-169`:
  `FrameRef(handle, epoch, frame_seq, width, height, rgb, digest)` and
  `Observation(handle, epoch, frame_seq, dpr_ppm, state, frame)`; immutable
  bytes-owned RGB24 and content SHA-256.
- `wender/perceive/session_registry.py:389-502`: live registration,
  `resolve`, independent frame admission and Observation admission.
  `:521-589`: tombstone, close, STOP quarantine and explicit cleanup
  acknowledgement.
- `wender/perceive/godot_window_target.py:152-205,251-328`: bind,
  original perception, result pairing and actor-dispatch boundary.
- `wender/perceive/godot.py:65-78,922-961,1041-1114`: exact outcome
  envelope, inbox validation, T2 client with paired virtual endpoints and
  injected codecs/sink. There is no `server_url` parameter.
- `wender/act/godot_executor.py:361-425,561-572,638-658,777-779`:
  strict executor constructor, unchanged `dispatch(record, committed_tick,
  basis_sha256)`, transport checks and confirmation rejection semantics.

## Public target interface

`GodotWindowTarget.bind(handle, client, executor, *, registries)` requires
a **real active SessionRegistry** under `registries["session_registry"]`.
The handle is structurally validated with generation >= 1; its exact
generation and epoch must match `SessionRegistry.resolve(handle)`.
An optional `registries["epoch"]` must equal the registered epoch.
The existing `GodotT2Client` and executor are passed unchanged and must
expose their strict current interfaces.

`perceive(data, *, frame=None)` always returns metadata-only evidence if
validated base/sidecar data is present and no frame was supplied. The optional
frame must be a real, contiguous RGB24 capture (H x W x 3 uint8), with
independently correct SHA-256, matching handle/epoch, and strictly advancing
frame_seq. It is copied to independent read-only RAM before publication,
then passed through the real registry's `admit_frame` and
`admit_observation` gates. The only successful pixel result is a registry
`Observation` with an actual immutable `FrameRef`.
`snapshot(require_pixels=True)` refuses without a current pixel result;
`snapshot()` preserves status-only evidence as metadata.

`dispatch(record, *, action_id, prerequisite_gate=None)` requires a
registered, current, unretired target, unbackpressured authoritative tick and
basis, a current pixel Observation corroborated by the injected
`frame_evidence(frame) == (committed_tick, basis_sha256)` hook, and the
upstream prerequisite gate. It checks identity **again after the gate**, and
immediately before invoking the unchanged executor; no lease is injected into
the executor's public signature.

`close()` tombstones this target and invokes registered target-scoped
cleanup; `stop()` tombstones and retains the registry's quarantine until
external acknowledgement. `rebind(handle, client, executor, *, registries)`
retires the old instance and returns a separately bound instance, provided
the new generation was already explicitly registered. The old instance
always refuses further perception or actor dispatch.

## Refusals and independent evidence

- Missing frame: `GodotMetadataObservation` only; no frame-sequence
  advance, no successful pixel snapshot, no action dispatch.
- Invalid digest, geometry, repeated sequence, foreign generation/handle or
  old epoch: typed refusal before consuming incoming bytes or publishing.
- Session close/STOP, epoch change or closure inside a prerequisite gate:
  typed refusal before actor send; registry tombstone/quarantine is observable.
- A T2 `admitted` result is a **local reservation**, not an engine-applied
  outcome. Only an actual matching outcome with current epoch, admitted
  basis SHA, sequence and requested/applied ticks, and final
  `accepted`/`rejected` status can produce a receipt.
  `proposed` and uncorrelated/wrong-basis evidence do not settle.
- RAM sink counters, executor next sequence, registry last frame sequence,
  target publications and tombstone evidence are independently checked by
  focused tests, with deterministic NumPy RGB captures and SHA-256 oracles
  outside the target module.
- Target-local lock plus revalidation fences synchronous closure between
  prerequisite evaluation and dispatch. **Unresolved owner guarantee**:
  registry closure from a separate thread between the final `resolve`
  and the unchanged executor's effect is not serialized by a shared registry
  transaction. Production atomicity across that external boundary needs
  an owner-provided actor-fence API; do not claim a stronger guarantee.

## Offline/host separation and gate

All external codec/transport doubles use RAM endpoints and count payload
bytes and commands. No X, Docker, network, native capture or frame bytes on
disk. The four 640 x 360 windows in the focused test are **TARGET fixtures**.
The separate host targets (all **TARGET**, not measured) are: p95
capture-to-description 50 ms; mean CPU service 8 ms per window; scheduler
p95 1 ms per round; offline-transport p95 100 ms per round. Queue wait,
real CPU service, provider time and app-outcome latency must be measured
separately; empty sample populations refuse, not report zeros.

Exact gate: `python3 -m unittest tests.test_p1_wc_target_frames_unit`.
The local sandbox did not contain a repository checkout: direct execution
failed at import (`ModuleNotFoundError: No module named 'tests'`), running
**zero** substantive tests. That failure is not a semantic mutant kill or a
passing gate. GitHub Actions `bridge-gate` subsequently ran the exact gate
against the pull request merge in a full GitHub-hosted CI checkout:
`Ran 9 tests in 0.252s\nOK`, **success**, 2026-10-21, commit
`a5780e314554f702e02b6690d5590638789017d3`,
https://github.com/oguirado/wender-agent/actions/runs/39588904758 .
This is a **CI VM test result**, not a host performance measurement or
the conductor's authoritative acceptance. Mutation score and host
measurements remain **AUSENTE**.

Unresolved evidence owners: the conductor owns acceptance and host
performance; task producers own cross-thread atomic executor/registry
fencing and live source authentication. These offline tests cannot certify
live UI images, a host profile/capsule, network quotas or measured SLOs.
