# W4 C2/F1 offline acceptance

**Fixture acceptance passed.** The offline entry point is
`engine.upstream.f1_b5_adapters.replay_fixture`. It accepts a registered cell,
a public face, the original fixture bytes and an independently retained
SHA-256 pin. Each fixture binds evidence to the scheduled assignment and the
original run. `ATA-A2` remains `STANDBY`. `C01` and installed `G02/T20`
remain `HOLD`. ATA-B live acceptance is **ABSENT**.

Inputs were `ctx/briefs/U-COV-W4.md`, `ctx/cov/PACK-B1.md`,
`ctx/cov/FIX-W4.md`, `ctx/cov/STRAT_C2.md`, and
`recovery/COVERAGE_STRATEGY.md`. The workspace HEAD at implementation start
was `0100f825924379ae3d4f16d135973a15851ea7ac` [MEASURED].
The disk copies of `FIX-W4.md` and `STRAT_C2.md` each have one additional
trailing LF [MEASURED]. Their supplied-length prefixes match the context
package digests.

## Acceptance

All measurements below are from synthetic fixture operands, except the
historical headroom inputs identified as cited.

| Registered cell | CLI and MCP fixture results [MEASURED] |
|---|---|
| Admission and usable open | Separate CLI and MCP fixtures each took 20 ns from scheduled offer to verified note bytes, with 2 ns offer lag and 16 ns dispatch-to-usable. Each had one birth and one debit. `CAPACITY_BELOW_FLOOR` produced zero births, debits, refunds and effect credit on both faces. Changed arguments on the same request required `REQUEST_ID_CONFLICT`. A changed replay census was rejected. |
| Use, freshness and saved effect | `document-save-marker` earned one effect credit per face. Focus-to-delivery was 2 ns and delivery-to-readback was 6 ns. `stale-frame`, `filename-only-marker`, wrong note bytes and changed bytes under an unchanged digest earned zero effect credit. Retirement remained independently provable in these cases. |
| SDK transport and decode | Correlated cold and reused exchanges on both faces took 7 ns per fixture. A missing correlated reply stayed unresolved at the registered deadline. An encoded frame one byte over its cap, including LF, failed at framing. An incomplete frame failed separately. |
| Verified retirement and recovery | Both faces reached one birth, one debit and one original-grant refund of 8,589,934,592 B, with 5 ns from stop to verified terminal. Identical replay preserved the census. A retained descriptor, stale invocation or short refund gave no retirement and no refund credit, leaving 8,589,934,592 B held in each case. The timed-out public reply fixture retained its timeout and independently settled the original grant. |
| Installed G02/T20 fixture contract | Synthetic take and release each settled in 1 ns. Resumed saved effect was witnessed 3 ns after agent authority returned. The human-held action gave zero effect credit. Missing `policy_denied`, changed saved bytes despite `CONTROL_REVOKED`, and a reused post-release frame each failed. |
| Sustained load and leaks | Each face replayed 24 warm-up and 20 measured cycles. The synthetic `touched-private-growth` yielded 1,048,576 B/cycle in both `RssAnon` and tree Pss, clearing the 524,288 B/cycle sensitivity target [TARGET]. The `clean-drain-sham` yielded 0 B/cycle. Dropped or incomplete samples withheld the result. The retained map failed the resource census. |

The full roster test returned a verified-open fraction of 1/3 and a null
assigned p95 [MEASURED] with a timely open, a refusal and a late open.
The late readback retained its witness.
The first fix round killed 13 weakened rules [MEASURED], including rules for
preflight birth, stale occurrence, SDK cap, retained holder, role denial and
incomplete census.

## Recorded fixtures

| Face | Public routes | Fixture SHA-256 [MEASURED] |
|---|---|---|
| CLI | `mvctl capsule`, `mvctl guest`, `mvctl capture` | `caaf67d36651dad49563263655fd5cdbc82395eded73c5555a7bec69e2039586` |
| MCP | `vp_capsule_call`, `vp_guest_call`, `vp_capture_call` | `33b0a652efe4d2f63a7da62fb264023d4a7f985a3d375c5bbb2a982c497c371a` |

Both fixture files were read again with the pins in
`recovery/units/COV-C2-F1/fixture_receipts.json`. Both result vectors and
refunds matched [MEASURED]. That manifest retains the separate note,
`vp.reap_witness/v1` and `vp.slot_release_receipt/v1` digests.

The public join binds `notepad-vm`, `qemu-desk`, `open_desk`,
`stop_desk`, `vp.control.req/v1`, `vp.control.reply/v1`,
`vp.active_desk_incarnation/v1` and `registry_sha256`
`0529f9d7f46b70c103f45a8f141df84dfa8a61e950be43ac2edff9c13b166b1c`
[CITED]. MCP checks `result.isError` and
`result._meta["viewpoint/r34_refusal"]` separately from JSON-RPC errors.

Custody reopens the fixture projections of `LIVE_LINES.jsonl` `START`,
`desk-<run_id>/grant.json`, `attempt.json`,
`launch-intent.json` (`vp.desk_launch_intent_receipt/v1`), `launch.json`
(`vp.desk_launch_receipt/v1`), `terminal-open.json`, `launch.id`,
`evidence_root/<launch id>.json`, `stop-request.json`, `closure.json`,
`witness.json` (`vp.reap_witness/v1`), `release.json`
(`vp.slot_release_receipt/v1`), `LIVE_LINES.jsonl` `END`, and
`terminal-stop.json`. The census and `proof_ref` must resolve to the original
invocation and `ram_reservation_bytes`.

## Historical receipt references

`PACK-B1.md` cites the B5 product object
`ebfcf9bbefe36c84f2459cf48069f7aca95dc713` and the private TEST report Core
`25ddd1e79fe89fc09c2dff034ef09b541d6ab4ac`. These identities and receipt
digests are [CITED]. The synthetic fixture receipts above have their own
identity.

| Private case | Cited outcome and receipt digests |
|---|---|
| CLI `6180d54bf6da5003e01f3689d688913d`, `ATALAYA MAPLE` | `note.txt` absent. Release `37fd0ff573fa4960d4972da988a3c43123b4266144d8b61fd9eeee8c5750acca`. Witness `24b43a90f0ba16de71337230c0fdd14a7f3dc7f599f5bb59c090a64b12586148`. `publish/b5-private-stack/receipts/g02-guestagent/attempt-1/steps.jsonl`. |
| MCP `03a8cbc2e952803c78fe72f686e6d895`, `ATALAYA CEDAR` | `PASS` under emulated takeover, with `CONTROL_REVOKED` and restored `ATALAYA CEDAR AFTER`. Release `edec50117bc7d2fb2aff58485b9fd37f234e9a432eec5f1e40fb3cfbc7577f3e`. Witness `149f55fef3a012a5b2f75dd0bf364a4295270aae1c2d68deb5bedad2d0cb0596`. `publish/b5-private-stack/receipts/g02-guestagent/attempt-2/steps.jsonl`. |
| CLI `a359659178eeed0d4fada62f3d815ba3`, `ATALAYA BIRCH` | `DESK_STALE_OPEN`. Release `4b256d9fc459b9825ba1223f1654963673eb02a4b414e23beec6f2d18f6b8f36`. Witness `d5b7ceceb3e980359d46d0eddb85717822565720eeb8bc5c4e995b5d41f0372d`. `publish/b5-private-stack/receipts/g02-guestagent/attempt-3/steps.jsonl`. |

Source report `publish/vpmain-campaign/ctx/rev/W-B5-G02-GUESTAGENT.md`.

## Test receipt

Run from the workspace root.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 --expand-environment=no bash -c '
  set -eu
  scope_path=$(cut -d: -f3 /proc/self/cgroup)
  cat "/sys/fs/cgroup$scope_path/memory.high" "/sys/fs/cgroup$scope_path/memory.max" "/sys/fs/cgroup$scope_path/memory.swap.max"
  test "$(cat "/sys/fs/cgroup$scope_path/memory.high")" = 6442450944
  test "$(cat "/sys/fs/cgroup$scope_path/memory.max")" = 8589934592
  test "$(cat "/sys/fs/cgroup$scope_path/memory.swap.max")" = 0
  exec "$@"
' bash env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=engine-repo .venv/bin/python -m pytest -q -p no:cacheprovider engine-repo/engine/agent/test_f1_qemu_desk.py engine-repo/engine/upstream/test_f1_b5_adapters.py
```

The original run recorded 71 passed, 0 failed, 0 skipped in 0.36 s [MEASURED].
Fix round 1 recorded 147 passed, 0 failed, 0 skipped [MEASURED],
including 13 killed mutants and both pinned fixture reopens [MEASURED].
The baseline for fix round 3 recorded 304 passed [MEASURED].
Fix round 3 recorded 479 passed, 0 failed, 0 skipped, 81 killed mutants,
and both pinned fixture reopens [MEASURED]. The assigned nearest-rank p95
was 19 ns for 20 assigned offers under a common deadline horizon [MEASURED].
A mixed horizon withheld the summary. Duplicate holders invalidated the soak
census. Post-stop refusal or malformed retirement evidence withheld refund
credit for the original grant.
Fix round 4 recorded 780 passed, 0 failed, 0 skipped, 156 killed mutants,
and both pinned fixture reopens [MEASURED]. The new mutation cases killed
75 weakened rules [MEASURED]. A selected regression run against the original
implementation produced 56 failures and 4 passes [MEASURED].
Stop evidence is checked through the closure record before crediting saved
bytes. The retained-holder control still withholds the original grant refund.
Timeouts outside the causal window, uncharged birth or effect timestamps,
and pre-takeover frame reuse are rejected.
The scope reported 6,442,450,944 B `memory.high`, 8,589,934,592 B
`memory.max`, and 0 B `memory.swap.max` [MEASURED].

## Open evidence

- The fixture uses projected public envelopes and SHA-256-linked custody rows.
  Evidence for the installed provider signer, verified signatures, independent
  guest file reader, actual human gestures, and process/kernel census is
  **ABSENT**. `fcbootl-next/signer.pub.pem` is the historical signer reference
  [CITED]. The pinned B5 product checkout named in `PACK-B1.md` was unavailable
  at its cited path during this unit. The contract projection follows that
  pack's cited records.
- `B5-LAYER-BUILT` is an image-layer acceptance. The installed qualification
  is **ABSENT**. `publish/vpmain-campaign/waves/ACC/B5-LAYER-BUILT_ACCEPTANCE.json`
  is the cited build receipt.
- `ATA-A2` headroom figures were 41,299,390,464 B on CLI and 41,287,008,256 B
  on MCP versus 42,949,672,960 B required [CITED].
  `publish/vpmain-campaign/ctx/rev/ATA_A2_STANDBY_1203.md` records the standby
  position. The fixture refusals preserve the offered denominator.
- The matched live A/A floor, installed setup cost, saturation point, physical
  latency and comparative gain are **ABSENT**. This replay measures the
  configured fixture clock. No comparative minimum-gain threshold was used.

This report is scoped to the supplied W4 corpus and the offline fixtures on
the assigned write surface.
