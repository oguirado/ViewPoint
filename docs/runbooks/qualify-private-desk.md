# Qualify a private desk with G02

## What does private G02 establish about installed takeover?

Answers: private G02 qualification, CLI and MCP, emulated UI sender, installed app takeover, installed T20, verified frames, Computer Use. Private G02 exercises the CLI and MCP with an emulated UI sender. Installed G02 remains `STANDBY` and real authenticated-app T20 evidence is `ABSENT`. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:117`, `docs/b5/G02_LIVE_SCRIPT.md:171`.

### Prerequisites and inputs

Run from the qualified checkout root with the capped user-scope commands below. The launcher discovers the adjacent `b5-private-stack`, checks the qualified setup, enrolled `notepad-vm` profile, accepted guest image and guest-agent closure, guardian policy, credential provenance and the pinned Tools archive. Core and adapter use the qualified private build. Set `G02_OCR` to the qualified OCR executable or place the qualified binary on `PATH`. Check host availability for the enrolled reservation and separate Tools floor before admission. Keep the private package and its evidence under the qualifying user's control. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:113`, `docs/b5/G02_LIVE_SCRIPT.md:117`, `docs/b5/G02_LIVE_SCRIPT.md:121`, `docs/b5/G02_LIVE_SCRIPT.md:129`, `docs/b5/G02_LIVE_SCRIPT.md:137`, `docs/b5/g02_private_runtime.py:169`.

### Run private G02 on CLI and MCP

The launch scope uses `MemoryHigh=6G` and `MemoryMax=8G` [CITED]. The runner starts the private authority and provides the attachment records for each lane.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -- bash docs/b5/G02_RUN.sh --private cli mcp
```

Save the `path` from `stage: g02_receipts` as `R` and verify `lanes` contains `cli` and `mcp`. Inspect each lane's `LIVE_LINES.jsonl`, `cycle.log` and journal. Require a successful `cycle_exit` (`rc: 0` [CITED]) and a separate, correlated receipt chain for each lane's run. Verify focus, saved note and frame, the emulated takeover, `CONTROL_REVOKED` with the refused marker absent from the document and frame, then restored input following release and a fresh verified frame. Verify actual delivery and the saved restored mark. Join the signed `release.json` to the reap witness, reservation and matching `END` for that run. Require the drained scope and released charge. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:78`, `docs/b5/G02_LIVE_SCRIPT.md:80`, `docs/b5/G02_LIVE_SCRIPT.md:83`, `docs/b5/G02_LIVE_SCRIPT.md:84`, `docs/b5/G02_LIVE_SCRIPT.md:86`, `docs/b5/G02_LIVE_SCRIPT.md:113`, `docs/b5/G02_LIVE_SCRIPT.md:117`, `docs/b5/G02_LIVE_SCRIPT.md:169`, `docs/b5/g02_private_runtime.py:1069`, `docs/b5/g02_private_runtime.py:1496`.

### Run the separate Computer Use exercise

Use an authenticated Muse CLI for Wender's text planner. Set `G02_CU_VM_MUSE` to its verified absolute executable path or enroll it at `$HOME/.local/share/metaviewer/cu-vm/muse`. Without either setting the launcher tries `$HOME/.local/bin/muse` with the same checks. The executable and its parent directories must be root- or user-owned and protected against writes by group and others. The launcher needs an owner-only, executable `XDG_RUNTIME_DIR` and otherwise checks `/run/user/$(id -u)`. Set `G02_CU_VM_EVIDENCE` to an existing canonical user-owned directory with mode `0700` [CITED] on persistent storage, outside `/tmp`, `/var/tmp`, `/dev/shm` and `/run`. Use the documented Notepad save goal below. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:153`, `docs/b5/g02_private_runtime.py:1468`.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G \
  env -u DISPLAY -u WAYLAND_DISPLAY \
  G02_CU_VM_GOAL='write the word ALFA in the editor and save' \
  G02_CU_VM_EVIDENCE="$G02_CU_VM_EVIDENCE" \
  bash docs/b5/G02_RUN.sh --private --cu-vm cli mcp
```

Use this launch's own `g02_receipts.path` for `R`. Per lane, check `cu-vm.jsonl` beside `LIVE_LINES.jsonl`, correlate Core-admitted keyboard input and receiver authorization and delivery by proposal ID, and require a verified fresh capture and an exact saved `note.txt` export. Check the public stop, authenticated empty scope, signed same-run release and matching `END`. A planner abstention leaves the requested effect unproved. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:156`, `docs/b5/G02_LIVE_SCRIPT.md:160`, `docs/b5/G02_LIVE_SCRIPT.md:163`, `docs/b5/g02_private_runtime.py:1496`.

### Check settlement for the run just made

Run this check after each launch using that launch's `R`.

```bash
bash docs/b5/G02_RUN.sh --private --status "$R"
```

For a served run require `stage: settlement_status`, `settled: true`, `open_runs: 0` and `reservations: 0` [CITED], `evidence: true` and the corresponding `unit` and `invocation_id`. Pair settlement with the lane's semantic evidence. A preflight-only receipt reports `custody: none` and `evidence: false`, which proves only pre-admission closure. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:123`, `docs/b5/g02_private_runtime.py:1852`, `docs/b5/g02_private_runtime.py:1859`.

### Refusal and recovery

For a refusal, retain the receipt and read `code`, `reason`, `retry_after`, `retry_on` and the scoped `next_command`, plus `cause_code` when present. Correct preflight evidence before retrying. An unproved frame or absent saved effect fails the lane. If settlement is unproved, preserve custody and use [Recover an unsettled private run](recover-private-run.md) with the same `R`. The next lane is blocked while the original ledger or reservation remains open. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:117`, `docs/b5/G02_LIVE_SCRIPT.md:125`, `docs/b5/G02_LIVE_SCRIPT.md:131`, `docs/b5/g02_private_runtime.py:1630`, `docs/b5/g02_private_runtime.py:1081`.

### Offline CI case

`test_qualify_private_desk` executes the documented Bash blocks with a disposable outer user-scope launcher and an isolated checkout with no qualified private stack. Both launch commands must return `G02_PRIVATE_PACKAGE_UNAVAILABLE` with the CLI and MCP lanes in the retry command. Status must reject an unknown receipt with `G02_RECOVERY_UNBOUND`. The private-package check runs before admission, the private authority and the planner, so the offline case has no need to import the authority’s `rfc8785` dependency. Frame digest, saved effect, takeover, restored input, planner and release checks belong to the dedicated runner and live qualification. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:113`, `docs/b5/G02_LIVE_SCRIPT.md:160`, `docs/b5/G02_LIVE_SCRIPT.md:163`, `docs/b5/G02_LIVE_SCRIPT.md:169`, `tests/test_b5_g02_frame_checks.py:213`, `tests/test_b5_g02_capacity_settlement.py:65`.

### Live qualification and maintenance

This procedure covers the private lanes on candidate `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED]. Live qualification requires the real qualified package, guest and authority and actual evidence from each lane. Installed T20 requires the operator's gesture in the authenticated ViewPoint app and the corresponding correlated UI receipt and installed attachment values. Steward: MAIN with `vp-direct`. Update this page in the same change as the public flags, output fields, authority boundary or recovery behavior. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:81`, `docs/b5/G02_LIVE_SCRIPT.md:117`, `docs/b5/G02_LIVE_SCRIPT.md:171`, `docs/b5/g02_private_runtime.py:2312`.
