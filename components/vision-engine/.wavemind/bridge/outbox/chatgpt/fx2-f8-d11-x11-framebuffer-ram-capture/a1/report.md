# FX2 F8 D11 X11 framebuffer RAM capture — builder report

## Source evidence

- Task: `fx2-f8-d11-x11-framebuffer-ram-capture`, attempt `a1`, role `builder`, surface `chatgpt-mcp`.
- Prompt binding: `PROMPT-ID fx2-f8-d11-x11-framebuffer-ram-capture a1 31f71c263059228d`.
- Repository: `oguirado/vision-engine`.
- Requested source ref: `bridge/integration`.
- Observed source commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`.
- Writer branch: `bridge/fx2-f8-d11-x11-framebuffer-ram-capture/a1`, created by the GitHub connector from that exact observed commit.
- Target branch for collection: `bridge/integration`.

The GitHub connector exposed file reads with an explicit ref, branch creation from a commit, per-file create/update with an explicit branch, and pull-request creation. These capabilities were checked in this session before the branch or file writes. All repository mutations use the dedicated writer branch and the per-file contents tools.

The task card and metadata were read first at the explicit `bridge/integration` ref:

- `.wavemind/bridge/inbox/chatgpt/fx2-f8-d11-x11-framebuffer-ram-capture/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/fx2-f8-d11-x11-framebuffer-ram-capture/a1/task.json`

The task metadata records historical dispatch commit `7d5269766ad59d171ea0e9fbc0d528a1f9e25b1a`. The prompt explicitly required resolving and reading the current named ref, so the actual source binding and branch base use the observed `f4cf3965493a052afbb7b704f94e531c98b84d30`. Resolving `bridge/integration` again after the bound reads returned the same commit. The historical metadata commit was not substituted for the ref requested by the prompt.

All ten bound files below were fetched using the GitHub connector with `ref="bridge/integration"` and `encoding="base64"`. Exact bytes were decoded locally and checked against each returned Git blob SHA-1 before computing the requested SHA-256 values or line quotations:

| Bound file | Observed Git blob SHA-1 |
| --- | --- |
| `vadapt/xfb.py` | `727bda7eed6f1e8ecda001573ad8b06d4c01bd57` |
| `tests/test_xfb.py` | `916a500e4845a2359294b8bd361e308bdc4c4c31` |
| `docs/spec/d11_xfb_vectors.json` | `fee36492cfd30c0a31883143c761564c82ea8a53` |
| `vadapt/ramws.py` | `1e703d2fbe0abf4c7049f9c7fbc0f70a39521e09` |
| `vadapt/rtring.py` | `6ec5f595818325139799fcf2b0ac5d5d53c05cc5` |
| `docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md` | `9be91946f6f20537cb8f5d80691d0757302232ae` |
| `tests/test_ramws.py` | `7dc34f822eeb5678216d7b7d1cd4f3b6fb05f78a` |
| `tests/test_rt1_ring.py` | `966d729f39a40a5e6aae208b3d4b33818ce4af1f` |
| `tests/test_rtring_props.py` | `ecc1884f0a60ea5464ed7433c89ab248d526fec7` |
| `tests/test_e16_raw_capture.py` | `72c3bad402ea57d1f9bc42656d216a3add6bc0f8` |

Additional explicit-ref reads retrieved unchanged `vadapt/__init__.py` and `tests/__init__.py` so the local VM test environment used the repository packages. The four newly added implementation/test/spec paths returned `404 Not Found` at the source ref before creation; none was a failed required-source read. No answer was derived from the default branch or prior conversation memory.

## Evidence answers

The following answers refer to the original retrieved source, before any edits.

### E0 — request_index 0

SHA-256 of exact `vadapt/xfb.py` bytes:

```text
0dad5d366e748ce02dc9cc33f19702f4476fba4f6647e0cd75ed28708fdacbb0
```

### E1 — request_index 1

Verbatim line 109 of `vadapt/xfb.py`, without its line terminator:

```text
def read_screen(path, tries=TORN_TRIES):
```

### E2 — request_index 2

SHA-256 of exact `docs/spec/d11_xfb_vectors.json` bytes:

```text
a737817b280623ee5ba53ba950155ca92ca51abb558cbd638af75e685e81f7c3
```

### E3 — request_index 3

Verbatim line 81 of `vadapt/rtring.py`, without its line terminator:

```text
class RingWriter:
```

### E4 — request_index 4

Verbatim line 158 of `vadapt/ramws.py`, without its line terminator; the four leading spaces are part of the answer:

```text
    def reserve(self, n):
```

## Changes

Exactly the six owned implementation/test/spec files plus the two owned outbox deliverables are changed. Each file receives one separate commit.

| File | Change and purpose |
| --- | --- |
| `vadapt/xfb.py` | Reject invalid byte/bitmap order, require exact-integer retry counts and caps, freeze mutable consistency samples, validate cached headers before RGB allocation, and introduce bounded `read_screen_fd`. Use pre-allocation `fstat` and bounded `pread`; reject nonregular sources without blocking. Preserve legacy read argv and canonical conversion. |
| `vadapt/x11_ramcap.py` | Introduce immutable trusted source configuration, verified RAM/path/identity/layout checks, explicit frame/session/aggregate/count budgets, retained lifecycle, injectable workspace/time/wait/cancellation, completion-relative cadence, raw `fbread`, and bounded exact-schema JSON control service. |
| `tests/test_xfb.py` | Add reader hardening regressions, keep canonical-vector checks repeatable, and require explicit `VADAPT_RUN_LIVE_XVFB=1` for the live test. |
| `tests/test_fx2_f8_ramcap.py` | Add 44 offline tests for nominal capture, trust and source changes, exact budget boundaries, retained and borrowed-view cleanup, initialization/release retry, cadence/cancellation/EOF, bounded protocol, and CLI rejection before source access. |
| `docs/spec/d11_x11_ram_capture_spec.md` | Define the complete Python API, numeric domains, accounting, ownership, lifecycle, borrowed views, bounded reader API, exact request/reply shapes, CLI options and typed failures. |
| `docs/spec/fx2_d11_x11_framebuffer_ram_capture.md` | Explain decoder reuse, source trust, ring accounting, rollback/reaping, cadence, protocol bounds, observed regression fixes and remaining evidence limits. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f8-d11-x11-framebuffer-ram-capture/a1/report.md` | This source/evidence/change/test/limitations report. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f8-d11-x11-framebuffer-ram-capture/a1/result.json` | One-line result with unchanged identifiers, prompt nonce, exact evidence answers and all eight artifacts; every `sha256` member is null. |

### Behavior and decisions

`SourceConfig` accepts only exact raw `xvfb-xwd` with explicit trusted `nocursor_evidence`. Control requests select aliases, never arbitrary source paths or new trust declarations. Directory traversal uses no-follow descriptor walks. The opened source and destination storage must resolve to verified tmpfs/ramfs. Source device/inode/size and all 100 fixed XWD header bytes remain pinned; changes and unstable samples fail before publication. XWD decoding stays solely in `xfb`.

Start publishes a validated initial frame at index zero. Identical Start is idempotent and never refreshes expiry or restarts a stopped session. Stop cancels and joins production while retaining the ring. Reap releases stopped, expired, failed or forcibly selected sessions; borrowed managed views, derived slices and cleanup failures keep an owner and full charge until a later successful retry.

Admission and `SizeBytes` use `rtring.ring_bytes`, including aligned metadata. Exact equality passes; one byte above a configured budget fails. The logical ledger is independent of workspace `st_blocks` accounting. Workspace roots must be verified and exclusively owned before cleanup ownership transfers; overlapping or source-containing roots are rejected. Failed initialization either rolls back completely or remains a charged cleanup-pending entry.

Capture deadlines are measured from completion, including rejected attempts. Early polls do not move the deadline and delayed work does not cause catch-up bursts. Waiting occurs outside the session lock, so duplicate Start remains responsive. Cancellation and expiry are checked before sampling, during retries and before publication. Forced EOF cleanup does not depend on a working injected clock.

The mandatory control-line byte cap includes LF, is checked before JSON parsing, and is implemented by bounded reads. Oversized lines are drained in bounded chunks with exactly one rejection and preserve the following request. Duplicate JSON keys, wrong exact fields, booleans/floats masquerading as integer domains, and duplicate CLI options are rejected. `fbread` emits only validated raw XWD on stdout and typed JSON failures on stderr.

### Confirmed implementation readback

After the six implementation/test/spec commits, every file was fetched again through the connector with the explicit writer-branch ref. All six returned contents matched the staged, tested text exactly:

| File | Confirmed per-file commit |
| --- | --- |
| `vadapt/xfb.py` | `d7f5a17254a59306815ea04a2c1e0595cf0eff88` |
| `vadapt/x11_ramcap.py` | `bac333481ab9a6cbea32c89d00778a1df0902e69` |
| `tests/test_xfb.py` | `b02001606dd827ccfc267482c0d0279abf6e4189` |
| `tests/test_fx2_f8_ramcap.py` | `4c3fd15fa91f23fa0e6de640b38f69af2555e1de` |
| `docs/spec/d11_x11_ram_capture_spec.md` | `b4ad551e9ecd46155bd14d03fb8572cf805dd8c7` |
| `docs/spec/fx2_d11_x11_framebuffer_ram_capture.md` | `51d34a129fd7a3aa710ec79cc9d403fbc1ec473a` |

The two outbox deliverables are separate per-file commits after those implementation readbacks.

## Test output observed

All runtimes below are **VM** runtimes. The tests use CPU RAM buffers and tiny files/mappings on independently verified `/dev/shm` tmpfs. No X server was launched. No e16 raw-capture fixture or large ring benchmark was executed. The production workspace free-space floor was preserved; the VM fixtures use the explicitly permitted injected workspace adapter for tiny real tmpfs mappings.

| Observed run | VM result |
| --- | --- |
| Initial reader-focused run | 24 tests, 0.008 s; OK, skipped=1. |
| Final reader-focused run after cached-header/FIFO regressions | 27 tests, 0.012 s; OK, skipped=1. |
| Initial capture run | 35 tests, 0.250 s; FAILED (failures=2, errors=1). |
| Capture run after fixes and three additional regression cases | 38 tests, 0.299 s; OK. |
| Final combined replacement gate | 71 tests, 0.404 s; OK, skipped=1. |

### Initial observed failure, retained for review

```text
Ran 35 tests in 0.250s

FAILED (failures=2, errors=1)
```

The initial run exposed two defects. An early manual poll advanced the next deadline, causing the later exactly-due capture to return `None`; the test then errored on the missing frame. Rejecting a non-RAM injected workspace left the session logically charged, causing both its direct assertion and teardown assertion to fail. The implementation was corrected so early polls leave deadlines unchanged and workspace ownership transfers only after root verification. These failures were not hidden with skips or weakened assertions.

Further independent review produced focused tests and fixes for responsive duplicate Start during a background wait, post-conversion layout change, cleanup-pending initialization, external cancellation, failed thread startup, forced cleanup under a broken clock, extreme numeric time/line limits, and constructor descriptor rollback.

### Final replacement gate

Command:

```sh
python3 -m unittest tests.test_fx2_f8_ramcap tests.test_xfb
```

Observed VM output:

```text
.....................ring closed with live numpy views; unmap deferred to GC
........................................s.........
----------------------------------------------------------------------
Ran 71 tests in 0.404s

OK (skipped=1)
```

The one skip is the live Xvfb/GetImage test, which now requires explicit opt-in. The borrowed-view warning is expected from the regression that deliberately retains a derived NumPy slice and verifies retryable cleanup.

All edited Python files parsed successfully. A local byte comparison against the retrieved originals confirmed that every bound file outside the write allowlist is unchanged. The canonical vector file remains byte-identical, with SHA-256 `a737817b280623ee5ba53ba950155ca92ca51abb558cbd638af75e685e81f7c3`.

## Limitations

- Two equal XWD reads are the existing stability predicate. They cannot prove transactional producer atomicity when a writer pauses halfway through an update; continuously changing sources can yield `E_TORN` and are not published.
- `nocursor_evidence` is an explicit trusted operator assertion. Pixel bytes cannot prove the producer's launch options.
- Managed `capture_once` views and their derived slices defer cleanup. An independent `RingReader` in the same process, or an external-process mapping, has a separate owner that must close before Reap; the manager cannot observe or charge that external mapping.
- Logical ring-byte budgets do not represent all-process physical RSS, transient snapshot memory, source framebuffer allocation or all host tmpfs use. Existing workspace storage guards remain additional checks.
- The source descriptor is sampled with bounded `pread` rather than mmap to avoid a truncation/SIGBUS path. This does not add transactional guarantees that the producer lacks.
- Production capture remains subject to the unchanged workspace run/host/free-space policies. No fallback to persistent storage is implemented.
- The existing Python ring's native acquire/release fence limitation is unchanged. This task does not modify `rtring.py` or `ramws.py`.
- A pull request is for collection. The observed VM gate is not orchestrator acceptance; no merge, default-branch write or branch-protection change is requested.

## ABSENT

- External OpenSuperficies Go integration: **AUSENTE**.
- Live host Xvfb/GetImage parity evidence for this change: **AUSENTE**; the explicitly opt-in test was not run.
- Host throughput, latency, GPU, display or cross-process integration measurements: **AUSENTE**.
- Cross-process borrowed-view lifetime coordination and new native memory-ordering proof: **AUSENTE**.
- Orchestrator acceptance: **ABSENT** until the orchestrator performs its own checks.

All five requested source evidence answers were established from the bound source bytes; none is ABSENT.
