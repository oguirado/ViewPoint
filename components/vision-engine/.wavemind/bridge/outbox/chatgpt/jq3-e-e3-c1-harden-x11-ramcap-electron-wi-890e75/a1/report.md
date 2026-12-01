# Capture and XWD reader regression report

Task: `jq3-e-e3-c1-harden-x11-ramcap-electron-wi-890e75` / attempt `a1`.

**Outcome:** the owned gate passes on the unchanged production source. No
concrete source-open or frame-counter defect was reproduced; production defect
and repair remain **AUSENTE**. This contribution adds regression coverage and
evidence. Mutant failures demonstrate test sensitivity and are not presented as
failures in the original code. Collection does not certify acceptance.

## Source evidence

Repository: `oguirado/vision-engine`. Requested ref: `bridge/integration`.
Observed and verified commit: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`.
Source mode: `mcp`, using the installed GitHub connector in this chat.

Prompt binding:

```text
PROMPT-ID jq3-e-e3-c1-harden-x11-ramcap-electron-wi-890e75 a1 3af9116771139826
```

The task card and task metadata were read first from:

- `.wavemind/bridge/inbox/chatgpt/jq3-e-e3-c1-harden-x11-ramcap-electron-wi-890e75/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/jq3-e-e3-c1-harden-x11-ramcap-electron-wi-890e75/a1/task.json`

Both reads explicitly selected `bridge/integration`. The task metadata names
the earlier dispatch snapshot `8ad7471796f7b81248ae796d948ae6d25521e4b4`;
the user-required current ref resolved to the observed commit above and was
used for this work. No default-branch source was used.

The three bound sources were read in full with `github_fetch_file`, explicit
ref and base64 encoding. Complete content and Git blob SHA were subsequently
matched against reads at the resolved commit:

| Bound source | Git blob SHA |
| --- | --- |
| `vadapt/x11_ramcap.py` | `8205a8e998c23d8c1eb5741ef00182461e0398d2` |
| `vadapt/xfb.py` | `b8a92fc11ab27489bcd51447dc96a33c791613c6` |
| `tests/test_fx2_f8_j1_xwd_header_and_byte_order_parser.py` | `b09279b0639f68aeb22195ad3d3cf0bed82a935a` |

Additional explicit-ref reads established the landed import/fixture contracts:
`vadapt/ramws.py`, `vadapt/rtring.py`, `vadapt/__init__.py`, `tests/__init__.py`,
`tests/test_fx2_f8_ramcap.py`, `tests/test_xfb.py`, and
`docs/spec/d11_x11_ram_capture_spec.md`. The runtime dependency bytes also
matched the resolved commit. The local VM used this fetched Python dependency
closure and installed NumPy; it was not a full repository checkout.

Verified source facts:

- `vadapt/x11_ramcap.py:113-117` already opens the source read-only with
  `O_NOFOLLOW`, `O_NONBLOCK`, `O_CLOEXEC`, then checks regular-file type.
- `vadapt/xfb.py:205-213` already uses the same leaf protections and closes
  its owned descriptor on success or failure.
- `vadapt/x11_ramcap.py:451-452` already refuses `frames >= (1 << 64) - 1`
  with `E_BUDGET ring render index exhausted` before publication.
- `vadapt/rtring.py:148-153` stores `render_index + 1` as an unsigned 64-bit
  head. Thus index `2**64 - 2` is legal and a count of `2**64 - 1` is exhausted.
- `vadapt/x11_ramcap.py:146-178,447-457` rechecks source identity/layout and
  cancellation before publication; `vadapt/xfb.py:70-104,156-193` supplies
  geometry validation, exact extraction and bounded stable snapshots.

## Evidence answers

**E0 / request_index 0** — SHA-256 of the exact 34,137 bytes of
`vadapt/x11_ramcap.py` read at `bridge/integration`:

```text
5d1c868790d85c6010277e38d5c7fd46ee91784ce4dd5b1d991907065878f0e3
```

The digest was computed with Python `hashlib.sha256` over the base64-decoded
bytes, not a reformatted rendering. The computed Git blob SHA also matched the
connector's `8205a8e998c23d8c1eb5741ef00182461e0398d2`.

**E1 / request_index 1** — verbatim line 24, without its line terminator:

```text
class CaptureError(Exception):
```

## Changes

| Path | Purpose |
| --- | --- |
| `tests/test_jq3_e_e3_c1_harden_x11_ramcap_electron_wi_890e75.py` | Owned offline gate: real capture/reader/source paths, independent exact-RGB property oracles, controlled concurrency, source-opening and identity controls, and in-memory catalogue mutant harness. |
| `docs/spec/jq3_e3_c1_harden_x11_ramcap_electron_wi_890e75.md` | Short contract/design note with verified coordinates, E3 invariant boundaries, original-source observations and reproducible validation. |
| `.wavemind/bridge/outbox/chatgpt/jq3-e-e3-c1-harden-x11-ramcap-electron-wi-890e75/a1/report.md` | This evidence report, including limitations and absence findings. |
| `.wavemind/bridge/outbox/chatgpt/jq3-e-e3-c1-harden-x11-ramcap-electron-wi-890e75/a1/result.json` | One-line machine result with unchanged identifiers, nonce, explicit-ref binding, evidence answers and all four artifacts; every `sha256` field remains null. Written last. |

`vadapt/x11_ramcap.py` and `vadapt/xfb.py` are byte-identical to the source
snapshot. No production edit has a fabricated failing-before-repair claim.
Protected ring/workspace/header/stream-bank/multi-window owners and closed
STATE/Receipt fields are unchanged. No missing dependency module or new
production interface is created.

Publication is scoped to
`bridge/jq3-e-e3-c1-harden-x11-ramcap-electron-wi-890e75/a1`, from the observed
commit, with one commit per changed file and one pull request into
`bridge/integration`. The result is the last file commit. No merge is requested.

## Test output observed

Exact command, executed in the VM against the fetched current-ref source:

```sh
python3 -m unittest tests.test_jq3_e_e3_c1_harden_x11_ramcap_electron_wi_890e75
```

Final observed output (all durations below are **VM**):

```text
.............
----------------------------------------------------------------------
Ran 13 tests in 0.132s

OK
VM mutant M-vadapt-x11-ramcap-1: semantic AssertionError: exhausted counter published a frame
VM mutant M-vadapt-x11-ramcap-2: semantic AssertionError: last legal frame refused
VM semantic mutant kills: M-vadapt-x11-ramcap-1, M-vadapt-x11-ramcap-2
VM logical schedules: 32; seed=0xe3c132; 4 modes x 8; max 3 threads
VM property cases: 64; seed=0xe3c1890e75
VM gate elapsed: 0.132s (target <15s)
```

Exit status: **0**. Tests: **13**, no skips, no expected failures. Final VM
process wall time observed by the executor: **0.180345049 seconds**.

Earlier parent VM runs were also successful: the initial capture/mutant subset
ran 4 tests in 0.073 seconds VM; the first full suite ran 13 in 0.134 seconds VM;
the run with explicit mutant reasons ran 13 in 0.115 seconds VM. Final review
then tightened the test harness's leaked-thread failure path so cleanup cannot
block on a session lock after a failed bounded join; the final output above is
from that reviewed version. These were test-harness changes, not production
repairs. No original production failure was observed or concealed.

The property loop completes exactly 64 cases with seed `0xe3c1890e75`. The
concurrency loop completes exactly 32 recorded logical schedules with seed
`0xe3c132`: eight each for publish-before-Stop, cancel-during-read,
cancel-during-source-check and Stop-during-wait. It uses two workers plus the
main thread, barriers/Events, two-second wait/join bounds, explicit budget and
completion checks, and cleanup that releases all owned gates.

The mutant harness runs the actual imported module and an unmodified compiled
module as positive controls before changing the uniquely anchored comparison
in `RamCapture._capture`. Both required changes are compiled in memory with
package-compatible module registration. Only the expected semantic
`AssertionError` subtype/reason kills a mutant; all other errors fail the gate.
Temporary modules and patches are cleaned in `finally`, and original source
bytes are verified unchanged.

Setup note: the first combined local source-materialization command exceeded
the operating system argument limit. Per-file materialization succeeded and
the exact bytes were verified. This was a setup error, not a production defect
or test failure.

## Limitations

The suite exercises actual production control flow with small RAM fixtures and
explicit source/storage/clock/cancellation contracts. Filesystem attestation,
ring storage and descriptors are injected at the test boundary. It does not
prove live Xvfb/Electron behavior or actual host RAM-filesystem provenance.
There is no X server, Electron/Godot/Blender process, CDP/network access, key or
local model involved. No frame or clip is written to disk or included in a
receipt/report. No full repository test suite was run.

INV-E3-3 coverage is limited to source inode/layout and capture render-index
association. It does not supply an external application revision, presentation,
provider, correlation, admission, parity or readiness producer contract. The
positive control is a declared exact RAM pair; negative controls retain equal
pixels while changing a source identity, pinned header or layout declaration.
Digest equality alone is never used to authorize that mismatch.

The bound legacy parser file was inspected as data, not executed as a failure
proof. Its expectedFailure cases include unsupported `max_bytes` arguments to
`parse_header/validate_frame/store`, an unsupported `tries=1` success premise,
and large fixture allocations. None were copied into the owned gate.

## ABSENT

- **AUSENTE:** a reproducible defect in the current source-open flags or
  frame-counter boundary; consequently no authorized production repair is
  justified by the observed tests.
- **AUSENTE:** a failing-before-repair original-source regression. Catalogue
  mutant failures must not be represented as this evidence.
- **AUSENTE:** live application/CDP evidence and external revision/presentation
  correlation. Unlanded sibling APIs are not inferred from existing analogues.
- **AUSENTE:** orchestrator acceptance; a pull request is collection only.

Both requested evidence answers are established; neither is ABSENT.
