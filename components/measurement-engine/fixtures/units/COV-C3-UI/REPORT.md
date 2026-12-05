# COV-W7 C3 UI offline qualification

**Fixture qualification passed.** Seven registered cells qualified and all seven benign variants passed, with zero false alarms [MEASURED]. The public entry point is `engine.upstream.c3_ui_adapters.replay_fixture`. It reopens separately pinned canonical registration and capture bytes and checks the capture's registration parent. The exact results and both pins appear in `fixture_receipts.json`. Its SHA-256 is `02991905bb26b42fb09f9c0a209390d70853d80ba1389b10fca8297816a64ee3` [MEASURED]. [Receipt](fixture_receipts.json)

The unit follows `ctx/briefs/U-COV-W7.md`, `ctx/cov/STRAT_C3.md`, `ctx/cov/STRAT_CORE.md`, `ctx/cov/PACK-A3.md` and `ctx/cov/FIX-W7.md` under `recovery/COVERAGE_STRATEGY.md`. The pack cites MetaViewer at `c6f8b1493f61b8f1cc09e39e0aa42bfc26256abb` and OpenSuperficies at `3cb86d752f38457b6730eefd235d4da4c4039721` [CITED]. [Brief](../../../ctx/briefs/U-COV-W7.md) · [C3 strategy](../../../ctx/cov/STRAT_C3.md) · [Pack](../../../ctx/cov/PACK-A3.md) · [Pack corrections](../../../ctx/cov/FIX-W7.md)

## Cell receipts

All numerical results in this table are [MEASURED] on synthetic fixtures.

| Cell | Healthy result | Fault or control result |
|---|---|---|
| `C3-useful-readiness` | Scheduled launch to useful readiness took 349 ms. The trigger-to-verification interval was 99 ms, with a 100 ms upper bound inclusive of uncertainty. | Increasing uncertainty by 1 ns failed the viewport horizon. A wrong generation, wrong viewport and delayed renderer-ready each failed. The fixture with fresh pixels after the separate 30 s launch ceiling also failed. |
| `C3-protected-reader-delivery` | All 8 assigned RGB24 readers verified 24 B in total. The last readback took 17 ns from publish. Queue peak was 8 and the hold census was clear. | A corrupted digest, a withheld receipt and a late last receipt each gave 7 verified of 8 assigned and an undefined all-reader endpoint. Reordering reader receipts preserved the result. |
| `C3-visible-wall-age-and-jank` | 5 visible assignments verified with 0 misses. The assigned p95 was 99 ms. 1 folded offer remained outside the visible denominator. | Prior-occurrence pixels on `wall-1` failed as `stale_or_wrong_pixels` despite a healthy ACK. A black-pixel plant gave 3 misses and a longest run of 2 across a fold cut. One suppressed ACK stayed diagnostic while all valid pixels qualified. |
| `C3-frame-retirement` | Source and display releases occupied separate `EventLedger` records at ticks 11 ns and 14 ns. Their byte ranges reopen to the original lease rows. Full retirement took 5 ns from stop. | Presenting only `SOURCE_RETIRED_REASON` preserved the source release and withheld both display and full-retirement credit for `display-3`. Closing during the seqlock recheck, leaving a holder and reopening an old generation each failed. The deferred release first withheld retirement and then settled at 16 ns. |
| `C3-pty-and-byte-plane-throughput` | Ordered fixture transcript and target readback verified 3 input B and 5 output B. The parked range contributed 1 B of observed pending backlog and was discarded at detach. A stale ACK gained 0 current credit. | Credited stale ACK, altered target bytes and retained child each failed. |
| `C3-long-session-retention-and-saturation` | 24 warm-up and 20 measured cycles completed with 100 ms peak spacing. Clean and freed-before-drain shams returned a settled slope of 0 B/cycle. | The retained private allocation produced 1,048,576 B/cycle for tree `Pss` and `RssAnon`, clearing the sensitivity target of 524,288 B/cycle [TARGET]. A retained FD failed. Truncation withheld slope. |
| `C3-observer-cost-and-evidence-loss` | The matched sham gave 0 ns endpoint delta and 0 lost rows. | The planted detailed-arm delay produced +10 ms for the affected occurrence. Removing an independently assigned collector row with producer counters advancing recorded 1 missing row and withdrew the paired endpoint delta. |

The AC-14 shell profiles reconstructed from the pack cleared an additional synthetic replay. The nominal profile had 25 samples at 5 s spacing through 120 s and a configured exit of 600 s [MEASURED]. Each role cap accepted equality and rejected a one-byte exceedance for main, renderer and tree. Empty and truncated cohorts withheld the peak. The source receipts `metaviewer.perf.rss-receipt/v1` for `clean.json`, `leak-main.json`, `leak-renderer.json`, `leak-tree.json`, `empty.json` and `truncated.json` are cited in the pack. Original pinned product bytes were outside this unit's replay inputs. [AC-14 pack evidence](../../../ctx/cov/PACK-A3.md)

## Native sink and live gates

`read_closed_run` accepts a caller-pinned `CLOSED` manifest and registered component build map. It reopens the manifest and streams read-only, checks exact paths, SHA-256, native schema, row count, run framing, build, sequence and applicable `VP_MEAS_*` bindings. `join_sink_diagnostics` retains censors and reports missing correlation and unjoined observations. The frozen `vp.meas.row.v0` golden run `sink-run` reopened all 12 rows and preserved the `adapter.frames` timeout [MEASURED]. Manifest SHA-256 `7d0b5493705696ed570bc818810991768c20a24e29e17ada4910dd188cbb54d9` [MEASURED]. [Sink contract](../../SINK_CONTRACT.md) · [Golden manifest](../../../tools/sink_fixtures/good/sink-run.manifest.json)

`live_perf_gate` requires `MV_GATE_PERF_LIVE`, `node`, `xvfb-run`, executable Electron and a matching live execution receipt. A wrapper that passes with a `SKIPPED` live probe gives `BLOCKED`, including at exit code 0 [MEASURED]. Nominal execution eligibility leaves physical endpoint qualification at `HOLD`. The tests killed four weakened rules [MEASURED] that substituted the expected pixels, credited source release as display release, missed the planted leak or trusted the perf wrapper exit code.

## Open evidence

- Physical PTY remains `BLOCKED`. The independent ordered transcript and target-readback producer is **ABSENT**. Wayland viewport qualification remains `BLOCKED`. A qualified Wayland readback witness is **ABSENT**.
- Physical viewport qualification and the qualified `srf-fbread` viewer output binding, live A/A and pilot operands, connected soak and saturation plateau, native process extension for GPU, boot identity, `Pss` and `RssAnon`, and absolute zero-observer endpoint cost are **ABSENT**. The C3 codec measures normalized RGB24 fixture crops supplied as evidence. Production XWD capture, decoding and geometry attestation require the qualified independent reader.
- C3 comparative adoption is **ABSENT** pending registered physical inputs. The fixture reducer publishes exact scoped observations. Adjacent regressions exercise `decision_certificate.py`, v5, `stat_certificate.py`, `power_calibration.py`, `tail_metrics.py` and F1 independently. The offline unit adds no minimum-gain threshold.

## Test command

Run from the repository root.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 --expand-environment=no bash -c '
  set -eu
  scope_path=$(cut -d: -f3 /proc/self/cgroup)
  cat "/sys/fs/cgroup$scope_path/memory.high" "/sys/fs/cgroup$scope_path/memory.max" "/sys/fs/cgroup$scope_path/memory.swap.max"
  test "$(cat "/sys/fs/cgroup$scope_path/memory.high")" = 6442450944
  test "$(cat "/sys/fs/cgroup$scope_path/memory.max")" = 8589934592
  test "$(cat "/sys/fs/cgroup$scope_path/memory.swap.max")" = 0
  exec "$@"
' bash env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=engine-repo:. .venv/bin/python -m pytest -q -p no:cacheprovider --tb=short engine-repo/engine/capture/test_ui_c3_cells.py engine-repo/engine/upstream/test_c3_ui_adapters.py
```

The C3 run passed 77 tests with 0 failures and 0 skips in 0.17 s [MEASURED]. The effective scope recorded `memory.high=6442450944`, `memory.max=8589934592`, and `memory.swap.max=0` B [MEASURED].

The expanded run appended the following arguments to the same command. It recorded 828 passed, 4 expected failures, 0 unexpected failures and 0 skips in 51.15 s [MEASURED].

```text
engine-repo/engine/report/test_decision_certificate.py
engine-repo/engine/report/test_decision.py
engine-repo/engine/trials/test_stat_certificate.py
engine-repo/engine/trials/test_power.py
engine-repo/engine/observation/test_tail_metrics.py
engine-repo/engine/upstream/test_f1_b5_adapters.py
```

## Files written

- `engine-repo/engine/capture/ui_c3_cells.py`
- `engine-repo/engine/capture/test_ui_c3_cells.py`
- `engine-repo/engine/upstream/c3_ui_adapters.py`
- `engine-repo/engine/upstream/test_c3_ui_adapters.py`
- `recovery/units/COV-C3-UI/fixture_receipts.json`
- `recovery/units/COV-C3-UI/REPORT.md`

The write surface audit checked 110 canonical path pairs against adjacent COV-W5, COV-W6 and COV-W8 assignments and found 0 overlaps [MEASURED].
