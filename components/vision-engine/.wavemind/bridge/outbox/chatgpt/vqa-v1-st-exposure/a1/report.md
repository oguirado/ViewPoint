# vqa-v1-st-exposure / attempt a1

## Source evidence

PROMPT-ID vqa-v1-st-exposure a1 bed15c2b3c3dcd6d

Repository: `oguirado/vision-engine`. Requested ref: `bridge/integration`.
The GitHub connector's `fetch_commit` call with explicit `commit_sha="bridge/integration"` resolved commit `2817d0bf3147a54da94c605b4753b8badb179ed8`.
The task branch `bridge/vqa-v1-st-exposure/a1` was created from that exact commit using `github_create_branch(sha=...)`.

The first file reads were the task card and metadata, both with explicit ref `bridge/integration`:

- `.wavemind/bridge/inbox/chatgpt/vqa-v1-st-exposure/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/vqa-v1-st-exposure/a1/task.json`

All five bound source files were then read with explicit ref `bridge/integration`. The task files and bound sources were also re-read at the resolved commit; their complete contents and Git blob SHAs matched the ref reads.

| Bound source | Observed Git blob SHA |
|---|---|
| [eval/v2x/README.md](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2x/README.md) | `f42eceda01cb44ff5e82f2f8e9d133c7aa257a0d` |
| [eval/v2proto_subtile.py](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2proto_subtile.py) | `35629a47c60559411eef679c45d5015dbd63a4af` |
| [tests/test_v2proto_subtile.py](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/tests/test_v2proto_subtile.py) | `38c80058bf18532a3b2e6bb0d513d2d334a27c8b` |
| [eval/v2eval/RESULTS.md](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/eval/v2eval/RESULTS.md) | `2eed3993f102ba6b98a1c28746301b20a04f7d48` |
| [visioncore/layout.py](https://github.com/oguirado/vision-engine/blob/2817d0bf3147a54da94c605b4753b8badb179ed8/visioncore/layout.py) | `170fdcd9294f5fb106e64f6c8b09eec3b8aa8eaf` |

The task metadata records dispatch-time source commit `4fba3c9546879de657492707873d134d71346b65`. The user instruction requires resolving the current requested ref, so the observed source binding and branch base use `2817d0bf3147a54da94c605b4753b8badb179ed8`. The older dispatch SHA was read as metadata, not substituted for the observed commit. No conflicting implementation or write-scope instructions were followed.

The unchanged import dependencies `eval/__init__.py`, `eval/v2x/__init__.py`, `tests/__init__.py`, `visioncore/__init__.py`, `visioncore/errors.py`, `visioncore/params.py`, and `visioncore/canon.py` were also fetched at explicit `bridge/integration` and verified against reads at the resolved commit.

Before any repository write, the exposed connector schemas were checked for file reads with an explicit ref, branch creation from a commit or ref, file creation/update with an explicit branch, and pull-request creation with explicit head and base. Every repository write used the task branch explicitly. The source and test files were each written in a separate commit and read back through `github_fetch_file` at explicit `bridge/vqa-v1-st-exposure/a1`; both contents and Git blob SHAs matched the tested local text.

| Source/test file | Confirmed per-file commit |
|---|---|
| `eval/v2x/st_exposure.py` | `1325755f532720cfdb5ce35ccf1d825913fbc8c0` |
| `tests/test_v2x_st_exposure.py` | `d97dcc95532e0115b986464f4d15fa72a27374fb` |

## Evidence answers

### E0 — request_index 0

Verbatim line 62 of `eval/v2proto_subtile.py`, without its line terminator. The four leading spaces below are part of the answer.

```text
    # Uncovered background check: if the target tile has changed pixels,
```

### E1 — request_index 1

SHA-256 of the exact bytes of `eval/v2eval/RESULTS.md`:

```text
fede1651fb37b4d74a944cb1c3faf2735ce130dfb04eeb1851d9eb57cab08ada
```

The connector returned the file with `encoding="base64"` at explicit `bridge/integration`. Python decoded the payload to 4,259 bytes in RAM and computed `hashlib.sha256`. The decoded bytes matched the complete UTF-8 source response, and their computed Git blob SHA matched `2eed3993f102ba6b98a1c28746301b20a04f7d48`.

## Changes

- `eval/v2x/st_exposure.py`: implements the exact `subtile_motion(prev_luma, cur_luma, s, tile_xy, max_d)` variant API. It preserves the prototype's nonzero-vector search order, exact 8x8 comparisons, previous-neighbourhood luma mode, eight-pixel evidence floor, RAM edge padding, and changed-union-block count. A candidate must match every pixel in every changed target block as well as every changed neighbourhood block. At least half of the target's changed pixels must have non-background source pixels under the candidate displacement; the integer comparison is `2 * destination_count >= changed_count`. Explicit tile size controls grid geometry, and target and neighbourhood blocks are clipped to their actual bounds.
- `tests/test_v2x_st_exposure.py`: adds 12 deterministic RAM-only tests. A connected L-shaped glyph demonstrates an actual prototype claim on a mostly exposed tile: 76 changed pixels, only 24 destinations; the variant rejects that tile and retains displacement `(7, 0)` for the receiving tile. Tests also cover a two-pixel caret translated seven pixels at exactly half support, a fully exposed tile, an odd-count below-half case (32 destinations out of 65 changes), stationary content inside a changed block, a seeded textured window drag in both directions, right/bottom/corner partial tiles on a 1000x563 frame at tile sizes 16 and 32, and an unexplained final corner pixel. Identical frames, an unchanged target beside motion, read-only inputs, return types, default tile size, bounds, zero radius, and a missing previous frame are covered.
- `.wavemind/bridge/outbox/chatgpt/vqa-v1-st-exposure/a1/report.md`: records source binding, evidence answers, implementation decisions, observed validation, and limitations.
- `.wavemind/bridge/outbox/chatgpt/vqa-v1-st-exposure/a1/result.json`: supplies the exact requested identifiers, source mode `mcp`, nonce, both evidence answers, all four changed paths, and null `sha256` fields in the requested one-line format without a trailing newline.

Only these four repository paths are changed. The original prototype, its tests, and all source dependencies are unchanged. No binary fixtures are part of the change.

## Test output observed

### Required command — VM

Executed in the local VM validation snapshot with Python 3.12.14 and NumPy 2.3.5:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_v2x_st_exposure tests.test_v2proto_subtile
```

Observed exit code: `0`. Exact unittest output:

```text
.....................
----------------------------------------------------------------------
Ran 21 tests in 0.149s

OK
```

The reported `0.149s` is a **VM diagnostic**, not a host performance result. The 21 passing tests consist of 12 new variant tests and 9 unchanged prototype tests. There were no failed unittest runs.

All fixture frames and derived pixel arrays were generated and used in RAM. Random textures use fixed NumPy seeds. The validation snapshot was assembled from connector-fetched text; the Git blob hashes of all ten staged pristine Python source/dependency files were verified before and after testing. After the test run, the snapshot contained exactly those ten pristine text files and the two allowed new Python files. Bytecode-file creation was disabled for the test command.

### Preparation output retained

A delegated reviewer attempted to read `eval/v2x/README.md` from the minimal local test snapshot, where that documentation file had not been staged. The lookup exited with code `2` and reported:

```text
sed: can't read eval/v2x/README.md: No such file or directory
```

The README had already been successfully read through the GitHub connector at the requested ref and verified at the resolved commit. Its exact API excerpt was supplied to the reviewer, resolving this local lookup. This was not a repository-access failure or a unittest failure.

The initial scratch `rg --files` inventory returned exit code `1` with no output because it contained no matching project files; the pristine validation snapshot was then assembled from the verified connector reads.

## Limitations

The neighbourhood's most frequent luma is a background proxy. It does not establish semantic foreground, and textured or repetitive backgrounds can limit this method's accuracy. The retained requirement that all changed neighbourhood blocks share one exact vector is conservative when unrelated motions occur nearby. The prototype's eight-pixel evidence floor still rejects very small changes. Edge padding retains the prototype's extrapolated source values at frame borders.

Validation covers the requested RAM unit fixtures and unchanged prototype suite. The sealed DEV corpus, precision/recall deltas, host timing, and the full competitive evaluation harness were not run. Historical defect counts in the task and bound RESULTS.md are motivation, not new performance evidence for this variant.

The pull request is a collection vehicle. These observed VM results do not certify orchestrator acceptance, and no merge or branch-protection change is part of this task.

## ABSENT

- Host performance measurements and any claim that this variant meets a host frame budget.
- New sealed-corpus quality scores or a demonstrated reduction of the historical false-MOVED count across the full corpus.
- Independent orchestrator acceptance or post-PR CI results.

All requested bound sources and both evidence answers were established; neither evidence answer is ABSENT.
