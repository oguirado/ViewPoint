# J8 — Holdings abstention and independent corroboration

Status: **offline structural implementation**, not a live Holdings certification.
Owner: `wender/perceive/holdings_abstention.py`; one production module only.

## Public API

- `HoldingsAbstention().evaluate(packet, structure_resolver=None)` maintains only the last **successful** integer frame sequence per `(source.kind, handle.kind, canonical_id, generation, epoch)` lane.
- `corroborate(packet, structure_resolver=None)` is a stateless one-episode convenience wrapper. Consumers performing multiple observations must keep one `HoldingsAbstention` instance to detect replays/gaps.
- `reset_lane(handle=..., epoch=..., source_kind=...)` explicitly resets one lane. A thrown callback resets only its current lane.
- `CorroborationResult.metadata()` is the only approved persistence projection: `verdict`, `failure_code`, `tree_ref`, `frame_ref`, `commit_ref`, `structure_checked`, `telemetry_checked`, `residency_checked`. References are bounded ASCII scalar identifiers or null; no pixels, crops, hook receipts, DOM dumps, checkpoints, telemetry values, or free-form rationale are returned.
- `describe_options()` explicitly disables artifact/frames/raw receipt/tree output. A source adapter must separately guarantee that these controls are enforced; this function does not itself launch a backend.

The packet contains `frame`, `source`, `committed`, `command`, `outcome`, `tree`, `expected_structure`, `telemetry`, `expected_telemetry`, `residency`, `tolerances`, `limits` and `now_tick`. Each independent record carries the handle, epoch, frame sequence, DPR in parts per million, `screen_id` and `query_id`. `frame` owns a RAM-only contiguous uint8 RGB array and SHA-256 integrity digest. `source` declares `cdp` or `ipc` and supplies a **trusted volatile `verify_capture(receipt)` callback**; its boolean provenance label alone is insufficient. The trusted CDP adapter must have actually harvested a frame/tree before returning a positive verifier result. IPC carries distinct verified trusted-stream, ticket and session records. This module cannot authenticate untrusted callbacks itself.

The authored Holdings command uses `{tick, seq, cmd: "pause", args: {}}`. The matching applied outcome uses `{seq, requested_tick, applied_tick, order_seq_id, status, reason, state_sha256}`. The commit binds the outcome, screen/query and frame. Hash equality is an integrity/binding fence, **not** independent corroboration.

## Invariants and closed outcomes

- **INV J8 1 — Binding/provenance:** validate handle kind/id/generation, geometry epoch, increasing frame sequence, DPR, screen/query, committed outcome, bounded references, capture receipt and source-specific policy *before* any UI-tree matching. Unknown/invalid source, missing actual capture attestation, stale/skipped frames, hidden information and unknown geometry abstain. `cdp` cannot be relabeled `ipc` or vice versa.
- **INV J8 2 — Independent structure and telemetry:** independent visible UI-tree roles/boxes are compared with episode-spec nodes using explicitly configured CSS-pixel raw tolerance. Optional `structure_resolver` must attest independently checked structural match and cannot override a failed built-in comparison. Separately observed trusted-hook numeric samples must match independently calibrated episode-spec targets by *name, raw unit and explicitly configured positive absolute tolerance*. Missing telemetry is `ABSTAIN/TELEMETRY_AUSENTE`, never `CORROBORATED`, even if `state_sha256`, `screen_identity` or `same_screen` agree.
- **INV J8 3 — Residency observer coverage:** fresh, verified and complete `procfs`, `cgroup` and `write_spy` evidence is mandatory. Each supplies real numeric measurements, compared with authored explicit upper limits. Missing observer or measurement is `ABSTAIN/RESIDENCIA_NO_OBSERVADA`; measured swap, disk or artifact values exceeding limits give `MISMATCH/RESIDENCIA_DIVERGENTE`. No measured zero is fabricated for missing data.
- **INV J8 4 — Temporal and privacy fencing:** only successful sequence integers enter target/source/epoch lanes; no last-good frame, unknown-geometry substitution, frame/image serialization or free-form exception text survives. A failed callback erases only its own lane. `CORROBORATED` requires all three checks; `MISMATCH` needs contradictory checked evidence; anything absent, unsupported, stale, unmapped or unexpected is closed `ABSTAIN` with a code in `FAILURE_CODES`.

`structure_checked`, `telemetry_checked`, and `residency_checked` indicate executed checks, not global gate acceptance. `failure_code` is always null for `CORROBORATED` and belongs to the closed vocabulary otherwise. Units/tolerances/limits are mandatory, not guessed default values.

## Bound source evidence (`bridge/integration`)

At observed head `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944`:

- `wender/perceive/parallel_perceive.py:19-56` admits structurally supplied Handle/FrameRef/Observation when the pending session registry is absent; J8 imports none of the pending modules.
- `wender/perceive/parallel_perceive.py:90-145` already fences frame handle/epoch/sequence, DPR, ndarray shape, raw SHA-256 and RAM copy; J8 does not treat this as proof of structure/telemetry/residency.
- `wender/perceive/parallel_perceive.py:162-201` computes identity and frame-to-node fusion and resets its own previous frame on error; an `identity` or `fusion` hit alone is not a J8 verdict.
- `wender/perceive/parallel_perceive.py:204-251` validates per-incarnation ordering and preserves independent batch results.
- `wender/perceive/vision_bridge.py:14-39` requires dimensioned RAM `Frame` objects and injects a vision engine, not a screenshot artifact.
- `wender/perceive/vision_bridge.py:42-52` delegates batched observation to the parallel perception source API.
- `wender/perceive/vision_adapter.py:23-40` defines validated RAM-only RGB frame dimensions and bytes; `:43-55` keeps external vision-engine methods behind an adapter boundary.
- `wender/perceive/vision_adapter.py:179-235` checks target/epoch/DPR bindings for region fusion, which cannot replace independent calibrated J8 evidence.
- `tests/test_jq1_a5_vision_bridge_ram_contract.py:95-131` rejects invalid dimensionless frame inputs and propagates injected adapter errors.
- `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py:91-124` exercises incarnation isolation and per-item validation, but not J8 semantic corroboration.

The task-card source commit `ce756868ff7267a4bdc9aac102b50b665fade86a` differs from the observed ref head above; this implementation is branched from the observed head and makes no claim that prior admissions are revision-bound to it.

## Dependency limits and blocked claims

No sibling JQ2-B import; no direct CDP/Godot/process/fs/network import; no runtime scheduler/focus/discovery/driver dependency. Future integrations must inject trusted adapter-produced receipts, independently collected UI-tree records, calibrated game-hook telemetry and verified memory observers. The `FakeCDP`, `FakeBrokeredIPC`, fake clock, procfs/cgroup text and write spy in the new tests are **offline fixtures only**; observed test time is VM time, not host measurement.

Contract pointers, **not local worker-file reads**: `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:447` (§10), `:501` (closed T2), `:509` (UI-tree provenance), `:517` (capture), `:525` (reset/score/replay), `:760` (§14), `:764` and `:780` (carry-over/build). Neither the specification text at those host paths nor real backend observer/harvest claims were accessed here. Conductor admission binding and revision-bound earlier-wave gate receipts are **AUSENTE**; do not infer host acceptance, launch retail migration, or dispatch further live work from this offline unit test. Optional training failures do not block a disabled retail migration.
