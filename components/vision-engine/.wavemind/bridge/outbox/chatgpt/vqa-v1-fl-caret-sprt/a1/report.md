# Caret SPRT variant — vqa-v1-fl-caret-sprt / a1

PROMPT-ID vqa-v1-fl-caret-sprt a1 7b60e797e4adab31

## Source evidence

Repository: `oguirado/vision-engine`. Requested ref: `bridge/integration`.
Observed source commit: `2817d0bf3147a54da94c605b4753b8badb179ed8`.
Surface: `chatgpt-mcp`; role: `builder`; source-binding mode: `mcp`.

The GitHub connector exposed explicit-ref file reads (`github_fetch_file`),
branch creation from a commit (`github_create_branch`), per-file creation and
updates on an explicit branch (`github_create_file` / `github_update_file`),
and pull-request creation (`github_create_pull_request`) before any write.

I resolved the named integration ref with a connector GET of
`https://api.github.com/repos/oguirado/vision-engine/git/ref/heads/bridge/integration`.
I then read the two task files first, followed by the five bound source files,
passing `ref=bridge/integration` on every file read. I re-read all seven files
at the explicit observed commit and confirmed matching contents and Git blob
SHAs. No default-branch contents or remembered source code were used.

| File read | Observed Git blob SHA |
|---|---|
| `.wavemind/bridge/inbox/chatgpt/vqa-v1-fl-caret-sprt/a1/task.md` | `e9bd17fc039ab884554e22cd7b6b498ca3b21e59` |
| `.wavemind/bridge/inbox/chatgpt/vqa-v1-fl-caret-sprt/a1/task.json` | `ace7c120716b27b96ae3fc9489e85b2865ed7b89` |
| `eval/v2x/README.md` | `f42eceda01cb44ff5e82f2f8e9d133c7aa257a0d` |
| `eval/v2proto_flicker.py` | `0ad03c57bf8014f473d6b2e7853fb37687b9fd35` |
| `eval/v2x/fl_blinkprior.py` | `77d852f26f6b80935a00d60a6bad8cbe2fd9c065` |
| `tests/test_v2x_fl_blinkprior.py` | `961811169d07aaa41dc9c5a016a9b376aa6a6bf8` |
| `eval/v2eval/RESULTS.md` | `2eed3993f102ba6b98a1c28746301b20a04f7d48` |

Source discrepancy: both inbox files record older source commit
`38e3a3cd04b5f42837d076ac477d3d7f30d3904a`. The operator's current instruction
requires resolving and reading `bridge/integration`; I followed that instruction.
The task branch was created from `2817d0bf3147a54da94c605b4753b8badb179ed8`, and its starting
ref was read back and confirmed at that exact commit.

The [fl API contract](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2x/README.md)
defines Morton-ordered integer claim arrays, with state 4 requiring a positive
half period. The [bound results](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2eval/RESULTS.md)
identify held-phase emission and startup as precision/coverage problems. The new
variant therefore claims only currently validated hash transitions.

## Evidence answers

E0 — request_index 0: exact line 135 of `eval/v2proto_flicker.py`, without its
line terminator. The line starts with four ASCII spaces:

```text
    def update(self, hashes):
```

E1 — request_index 1: SHA-256 of the exact bytes of
`eval/v2x/fl_blinkprior.py`:

```text
6f72937854f5c492fc5724855dd42df253efc1bcd288b5d4cccbaf25d46c47e8
```

The connector returned that file with `encoding=base64`; the VM decoded its
8,677 bytes and computed the digest with stdlib `hashlib.sha256`. Computing
the Git blob SHA from those same bytes yielded
`77d852f26f6b80935a00d60a6bad8cbe2fd9c065`, matching the connector metadata.
E0 was extracted from the complete bound source with one-based line numbering.

## Changes

All repository changes are confined to these four exclusive paths on
`bridge/vqa-v1-fl-caret-sprt/a1`, with a separate per-file commit:

| Path | Purpose |
|---|---|
| `eval/v2x/fl_caret_sprt.py` | New `FlickerTracker(n_tiles, max_half=64)` with independent Q10 integer SPRT scores, bounded run history, period estimation, and transition-only claims. |
| `tests/test_v2x_fl_caret_sprt.py` | 24 fixed-seed RAM-only tests covering the required blink and negative sequences, likelihood thresholds, recovery, boundaries and the fl contract. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v1-fl-caret-sprt/a1/result.json` | Exact bridge result schema, supplied identifiers and nonce, both evidence answers, and all four artifact paths with null sha256 fields. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v1-fl-caret-sprt/a1/report.md` | This source, implementation, test and limitation record. |

The fixed-point scale is 1024. With alpha 0.001 and beta 0.1, the outward-rounded
Wald decision thresholds are 6966 and -2357. The explicit Bernoulli model assumes
match probabilities 0.99 under H1 and 0.01 under H0, giving increments +4705 and
-4705. The module docstring provides every formula and integer derivation.

At a transition A -> B -> A, the arriving hash must return to the hash two runs
earlier and the completed B duration must fit the running half period within
+/-1. Every completed run receives a signed increment, including a negative
bootstrap trial. A lower-bound decision resets the score and seeds the period
from observed run lengths. The period uses an integer mean of eight phase slots;
a compatible pair of adjacent durations can seed their midpoint.

Only successful transitions reaching the upper threshold return state 4 and a
positive half period. Held frames and failed transitions return no claim and
period zero. Clean H=30 and H=15 tests first claim at zero-based frame 90 and
frame 45. After an upper decision, the score is capped for continued monitoring,
so stale evidence can be removed by subsequent mismatches. Overlong held runs
expire evidence while preserving an invalid run-duration marker through the
eventual transition.

The implementation and test commits were confirmed by the connector:

- Tracker: `9ac8c0cd79dc7e5c7b03988b891b6902b844fa90`.
- Tests: `d1a12a001b1bd08ec86a4712a0ed9ab99cd49721`.

Both files were then read back using the explicit task branch; their complete
contents matched the final VM-tested local contents.

## Test output observed

All durations below are **VM** unittest diagnostics. They are not host
performance measurements or acceptance decisions.

Required command, with bytecode writing disabled in the environment:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_v2x_fl_caret_sprt tests.test_v2x_fl_blinkprior
```

Initial VM run observed by the test-writing reviewer before two additional
regressions were added, exit 0:

```text
.................................
----------------------------------------------------------------------
Ran 33 tests in 0.414s

OK
```

Parent VM run after those regressions, before a documentation wording correction,
exit 0:

```text
...................................
----------------------------------------------------------------------
Ran 35 tests in 0.465s

OK
```

Final VM run after the documentation correction, exit 0:

```text
...................................
----------------------------------------------------------------------
Ran 35 tests in 0.462s

OK
```

The final suite contains 24 new tests and 11 existing blinkprior tests. It covers
30- and 15-frame blinks, static content, typing, a scrolling Morton grid, a fade
with a new hash each frame, three-state cycles, exact threshold formulas,
completed-run accumulation, lower-bound resets, two mismatches after acceptance,
jitter, asymmetric duty cycles, short runs, third states, stalls, partial first
runs, max-half boundaries, independent tiles, resets, read-only input handling
and valid zero/maximum uint64 hashes. No unittest failures were observed.

Independent VM RAM checks also compared an eight-tile batched tracker against
eight independent trackers over 900 frames, with identical outputs. The reviewer
checked 29/31 and 63/65 jitter and partial-run recovery, and found no correctness
defect. The statistical wording was corrected to describe preservation of the
unrounded decision boundaries, without claiming a classical error guarantee for
the adaptive continuation procedure.

Both staged bound Python files retained their original Git blob SHAs after
testing. Fixtures are generated entirely in RAM from fixed seeds. No frames,
luma planes, pixel buffers or binary fixtures were written to disk or committed.

Other observed command status: a preliminary VM `rg --files` inventory returned
exit 2 while listing available paths; no diagnostic was captured for that
inventory. It was not a repository read or a test run and supplied no source
evidence. All required connector source reads and unittest runs succeeded.

## Limitations

The Bernoulli probabilities are explicit assumptions, not fitted data. Quantized
increments, adaptive period estimates, repeated trials and capped continuation
do not certify an overall false-positive rate of 0.001 or miss rate of 0.1.
A hash collision or content that really alternates can satisfy the same temporal
evidence as a caret; the tracker has no semantic or pixel-level caret detector.

The VM tests establish the stated hash-sequence behavior and fl contract for the
covered cases. They do not establish a leaderboard improvement, corpus-wide
precision/recall, host performance, or orchestrator acceptance. No full V2EVAL2
evaluation or host benchmark was run. The pull request is for collection; the
orchestrator independently runs its gates and determines acceptance.

## ABSENT

- Host performance measurements and host timing evidence.
- New full-corpus V2EVAL2 precision, recall or leaderboard results.
- Empirical calibration of the H1/H0 match probabilities.
- Orchestrator acceptance or a merge decision.

Neither requested source evidence answer is ABSENT.
