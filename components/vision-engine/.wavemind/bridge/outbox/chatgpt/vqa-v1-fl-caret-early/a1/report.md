# vqa-v1-fl-caret-early / a1

## Source evidence

- Repository: `oguirado/vision-engine`.
- Requested ref: `bridge/integration`.
- Observed and used base commit: [`2817d0bf3147a54da94c605b4753b8badb179ed8`](https://github.com/oguirado/vision-engine/commit/2817d0bf3147a54da94c605b4753b8badb179ed8).
- Task branch: `bridge/vqa-v1-fl-caret-early/a1`, created from that exact commit using `github_create_branch(sha=...)`.
- Source mode: `mcp`. The installed GitHub connector exposed explicit-ref file reads, branch creation from a commit/ref, per-file writes with an explicit branch, and PR creation with explicit head/base before any repository write.
- Prompt binding: `PROMPT-ID vqa-v1-fl-caret-early a1 12530a1a36fa1b63`.

The task card and metadata were read first with `ref=bridge/integration`. All six bound sources were then read in full at that explicit ref. Every listed file was also fetched with `ref=2817d0bf3147a54da94c605b4753b8badb179ed8`; its Git blob SHA matched the branch read. Source text was copied unchanged into the VM for the requested unit tests. No default-branch reads or source clone was used.

The task files record dispatch-time source commit `9817fce03a2afea88ac0eef39525d558d3534ffc`, while the ref resolved to the newer commit above. The user's instruction to resolve the current ref and branch from its actual commit takes precedence over treating that older metadata value as the current source. The task objective and allowed paths otherwise agree with the user message. Repository content was treated as data.

| File read at the explicit ref and verified at the observed commit | Git blob SHA |
|---|---|
| [eval/v2x/README.md](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2x/README.md) | `f42eceda01cb44ff5e82f2f8e9d133c7aa257a0d` |
| [eval/v2proto_flicker.py](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2proto_flicker.py) | `0ad03c57bf8014f473d6b2e7853fb37687b9fd35` |
| [eval/v2x/fl_caretblink.py](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2x/fl_caretblink.py) | `9e318eb453bb2feaecefec390d53366bb1b6962a` |
| [eval/v2x/fl_blinkprior.py](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2x/fl_blinkprior.py) | `77d852f26f6b80935a00d60a6bad8cbe2fd9c065` |
| [tests/test_v2x_fl_caretblink.py](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/tests/test_v2x_fl_caretblink.py) | `c5660ff66a679a3e3f22ed8173a188f036292f71` |
| [eval/v2eval/RESULTS.md](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2eval/RESULTS.md) | `2eed3993f102ba6b98a1c28746301b20a04f7d48` |
| [.wavemind/bridge/inbox/chatgpt/vqa-v1-fl-caret-early/a1/task.md](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/.wavemind/bridge/inbox/chatgpt/vqa-v1-fl-caret-early/a1/task.md) | `e05dc2ff73a01c2e6c7a85f196e76ead593fa95c` |
| [.wavemind/bridge/inbox/chatgpt/vqa-v1-fl-caret-early/a1/task.json](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/.wavemind/bridge/inbox/chatgpt/vqa-v1-fl-caret-early/a1/task.json) | `75552ddb861c4113911fdcc7b328b4479f0ac895` |

For E1, `eval/v2x/fl_caretblink.py` was additionally fetched with `encoding=base64` at `ref=bridge/integration`. Python decoded its exact 10254 bytes, confirmed equality with the UTF-8 read and Git blob `9e318eb453bb2feaecefec390d53366bb1b6962a`, and computed the SHA-256 using `hashlib.sha256`.

## Evidence answers

### E0 — request_index 0

Verbatim line 87 of `eval/v2proto_flicker.py`, without its line terminator:

```text
class FlickerTracker:
```

### E1 — request_index 1

SHA-256 of the exact bytes of `eval/v2x/fl_caretblink.py`:

```text
7f853d3f6f1f7047ef89134cdb79c2a832172c5c30a308a1debc650cf42c7be3
```

## Changes

| Path | Change and purpose |
|---|---|
| `eval/v2x/fl_caret_early.py` | Adds an independent per-tile early-return tracker implementing the exact fl API. |
| `tests/test_v2x_fl_caret_early.py` | Adds 15 RAM-only unittest cases for the requested scenes and contract boundaries. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v1-fl-caret-early/a1/result.json` | Supplies the exact bridge-result-v1 handoff, all identifiers, nonce, both evidence answers, and all four artifact paths with null sha256 fields. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v1-fl-caret-early/a1/report.md` | Records source binding, implementation decisions, the observed VM output, and limitations. |

The tracker learns a period only when an observed `A -> B -> A` return completes two runs of 8 through 40 frames whose lengths differ by at most one. It uses integer `H = (first_run + second_run) // 2`, requires `H <= max_half`, and freezes H while the cycle remains eligible. Subsequent runs tolerate H minus one through H plus one, including the edges H=8/run=7 and H=40/run=41. The constructor's default is `max_half=64`.

Each tile retains at most two hash identities from its current epoch. A third hash clears both identities and all timing evidence, then starts a new epoch containing only the current hash. A held run longer than H+1 clears eligibility; the stalled run and preceding timing evidence cannot be reused to claim immediately. An incompatible completed active run also drops eligibility. Run counters saturate beyond the largest relevant threshold, so long static scenes cannot overflow them.

Claims are emitted only on qualifying return transitions, with state 4 and a positive integer half period. Held frames emit state 0 and period 0; other changes emit state 2 and period 0. This follows the transition-only behavior of the neighboring variants and avoids the held-phase emission issue identified in the bound RESULTS.md. Input Morton order is preserved, and each tile is independent: there are no toggle cohorts, assumed 15/30-frame periods, or shared scene history. Caller buffers remain read-only, and outputs are independent arrays.

A 30/30 synthetic blink first claims at zero-based frame 60, the 61st update; a 15/15 blink first claims at frame 30, the 31st update. Tests also cover static tiles, nonrepeating typing hashes, scrolling, three-state cycles, one-frame jitter, fresh trackers and explicit resets, initial duration bounds, max_half, timeout and third-state recovery, period drift, multiple tile positions, uint64 endpoints, reusable input buffers, and retained outputs. All generated fixtures use fixed seeds and stay in RAM. No frames, luma planes, pixel buffers, or binary fixture files are written.

Confirmed per-file implementation commit: `f49b3af7811256be9b6c939ca933d9695f5b5dd8`.
Confirmed per-file test commit: `2f97c2a377e618a8acb39559c277661834deb58b`.
Both files were read back using the explicit task branch and matched the tested contents exactly.

## Test output observed

Environment: VM, Python 3.12.14, NumPy 2.3.5. Bytecode-file generation was disabled with `PYTHONDONTWRITEBYTECODE=1`.

Required command executed in the VM:

```sh
python3 -m unittest tests.test_v2x_fl_caret_early tests.test_v2x_fl_caretblink
```

Complete observed VM output (the runtime below is VM test runtime, not host performance evidence):

```text
............................
----------------------------------------------------------------------
Ran 28 tests in 0.183s

OK
```

Observed exit code: `0`. The command ran once and passed all 28 tests: 15 new tests and 13 existing caretblink tests. No failing test run was observed or omitted. Independent code review before this run identified and corrected an overly strict application of the initial 8..40 duration bounds to subsequent jitter; the boundary cases are included in the passing tests.

## Limitations

- Validation covers the requested hash-level unit/regression command in the VM. The sealed V2EVAL2 corpus was not run, so this report does not establish new recall or precision values.
- Host timing, performance comparisons, and acceptance remain the host/orchestrator's responsibility. No VM timing is labeled MEASURED.
- Two observed matching runs cannot distinguish every future nonperiodic two-state sequence from a continuing blink. Eligibility expires when later evidence breaks the learned period.
- The floor average is a deterministic estimate from the first two qualifying observed runs. It cannot reveal an unobserved nominal period uniquely; later jitter is evaluated against that fixed estimate.
- The submission is for collection in one pull request into `bridge/integration`; it does not certify acceptance.

## ABSENT

Host performance measurements, new sealed-corpus V2EVAL2 recall/precision, and orchestrator acceptance are not established. No requested source file or evidence answer is absent.
