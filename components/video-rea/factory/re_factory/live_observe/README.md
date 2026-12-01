# LV_WORKFLOW_JOIN

The offline fixture pilot reopens owned synthetic video and Electron evidence at independently retained pins. It publishes an occurrence timeline, a visible rebuild specification, a static package graph and the links supported by both modalities.

| Input | Files in the role directory | Verification |
|---|---|---|
| Video | `clip.mkv`, `approval.json`, `clip_receipt.json`, `recording/`, `segmentation.json`, `ui-state-fixture.json`, `annotations.json` | `python3 -m source.obs --verify` receives the independently pinned owner approval and reopens the pinned `rea.obs_clip_receipt/v1` and W1 bundle against the clip at its exact approved path. `python3 -m segment` replays the pinned `rea.segmentation/v1` report against the same recording and fixture scope. Both producer receipts must agree on stream geometry, rational time base, occurrence order, integer PTS and PNG and RGB digests. |
| Package | `package.receipt.json`, `app.asar` | `binary.electron.verify_package_receipt` reopens the `rea.electron.package_receipt/v1` against the pinned ASAR, workflow-member allowlist and any pinned source maps. The pilot retains the producer’s byte spans, partial graph, opaque coverage and unresolved findings. |
| Binding | `binding.receipt.json` | The independently pinned `re.live_observe.fixture_binding/v1` binds the workflow, clip, recording, stream, session and generation to the synthetic build and package digest. |

`re.live_observe.fixture_annotations/v1` supplies synthetic labels, visible-region pixel digests and withheld intervals. The join checks each annotation against the reopened occurrence. Segmentation masks withhold intersecting annotations, and holds and sampling gaps prevent links across unavailable intervals. The deterministic segmentation fixture uses unavailable tessdata and carries the producer’s degradation reasons.

The authored fixture declares placement in the first statement of `workflow.js`. A transition requires a change in label or bounding box between adjacent supported occurrences. A joined link requires both placements, an unambiguous verified literal IPC call in the route member, a compatible handler and the same-build binding. Triggers remain `unknown`. Runtime IPC evidence is `AUSENTE`.

From `components/video-rea`, use `PYTHONPATH=factory:.` to import `ReceiptPin`, `evaluate`, `publish_pilot` and `reopen_pilot` from `re_factory.live_observe`. Each selected role accepts a `ReceiptPin(role_directory, expected_receipt_sha256)` under `video` (segmentation), `package` or `binding`. Video also takes `clip_receipt_sha256`, `recording_sha256`, `fixture_scope_sha256`, `annotations_sha256`, the independently retained `fixture_admission_sha256` for `approval.json` and the independently approved OBS `dependency_pins` as JSON bytes. The pilot receipt binds the approval digest. Package also takes `package_sha256`, `workflow_members` and optional `source_maps` using the Electron reader’s `SourceMapPin` values.

Pass the selected inputs to `publish_pilot(destination, mode, **evidence)` with a fresh destination under the private sink. Use its returned digest and the same evidence pins with `reopen_pilot(destination, expected_receipt_sha256, mode, **evidence)`. The retained `fixture_example/pins.json` identifies the producer inputs and the result under `fixture_example/result/`. Its OBS dependency bytes come from `components/video-rea/source/tests/obs_dependency_pins.json`. A relocated example requires a new owner approval and a new pilot receipt. In another checkout the test issues that synthetic approval in its scratch directory and checks the rebuilt pilot against the retained report bytes.

`video-only` retains the timeline and visible rebuild spec. `code-only` retains the package graph. `joined` returns `INCOMPLETE` when a parent or correspondence is unavailable and retains the verified findings. `live` returns `LIVE_EXECUTION_PARKED` before reading evidence. Pilot reports and receipts carry `origin=private_fixture`, `profile=offline_fixture` and `promotion=false`. Production Maestro handoff, live admission and independent review are `AUSENTE`.

Run from the repository root in the capped scope.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- bash components/video-rea/factory/re_factory/live_observe/run_scoped.sh
```
