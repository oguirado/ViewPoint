<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Owned workflow fixture

Run the tests from the repository root.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  bash components/video-rea/demo/owned_workflow/run_scoped.sh
```

For a retained fixture run, pass two fresh directories to the same runner.

```bash
unit="$PWD/components/video-rea/demo/owned_workflow"
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  bash "$unit/run_scoped.sh" --out "$unit/evidence" --custody "$unit/verifier-custody"
```

The zipapp emits BGRA pixels on startup and after each input byte. On the Start panel, `1` opens Details and `2` opens Options. The `b` key returns to Start from either panel. The `.` key emits the current panel again. Input EOF ends the run. The renderer requires Pillow `10.2.0` [TARGET].

`capture.json` binds the sealed bytes executed by Python, the run session, the original fixture clock and the digests of the emitted frames. FFmpeg creates `parent.tsv`, `kept.tsv` and `pixels.framehash` from the lossless parent. The fixture uses the existing `source` and `segment` commands to produce W1 and GUI records, then publishes digest-named `vp.live_observe.segment/v1` manifests. The existing `workflow_graph --self-check` reopens them.

The verifier reads `__main__.py` from the archive pinned by the capture witness. `package-facts.json` records literal action declarations with member-relative byte spans and retains the remaining bytes as unsupported ranges. The verifier holds the selected action journal in memory and gives capture only the input bytes. After the producers and graph self-check exit, the verifier compares the title and controls in each reopened W1 frame with its own fixture pixel pins. After verification it writes `action-journal.json` to its private custody directory. The graph preserves occurrences and leaves inferred actions unknown. `receipt.json` pins the verified fixture evidence.

The fixture has `origin=fixture`, `visibility=private` and `promotion=false`. Live admission is AUSENTE. `--live` returns `LIVE_EXECUTION_PARKED`.
