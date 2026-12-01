# P1 B-pair audit / a1 — review candidate (not yet acceptance)

## Source evidence

- [CITED] Read `.wavemind/bridge/inbox/gemini-spark/p1-va-pair-audit/a1/task.md` and `task.json` using the connected ChatGPT GitHub MCP plugin, each with explicit `ref=bridge/integration`.
- [CITED] Read the exact bound files `vadapt/xfb.py`, `vadapt/window_stream_bank.py`, `vadapt/w8u_pair.py` at `bridge/integration` with the connector. SHA-256 values below are over UTF-8 source bytes returned by the connector (standard SHA-256 algorithm; `abc` self-test validated).
- [CITED] GitHub `refs/heads/bridge/integration` reported commit `f998fb90cec9b51b2d83991f1843e7d8773607eb`, **not** `80c91529f0009f997ef9c45ff33b14ff3d7e41f1` recorded in the task card. This is a source ref drift; do not misidentify the inspected revision.
- [CITED] The connected tool was ChatGPT GitHub MCP, **not** the task's specified Gemini Spark custom MCP server. The task identifiers were copied unchanged as required, but those labels must not be mistaken for proof of tool surface identity.
- [CITED] Neither target owned implementation path existed at the inspected ref. No existing `proto1_pair_audit` API was assumed.

## Evidence answers

| Request | Path | Evidence | Exact answer |
|---|---|---|---|
| E0 | `vadapt/xfb.py` | SHA-256 | `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05` |
| E1 | `vadapt/xfb.py` | line 38 | `class XwdError(Exception):` |
| E2 | `vadapt/window_stream_bank.py` | SHA-256 | `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f` |
| E3 | `vadapt/window_stream_bank.py` | line 24 | `class StreamError(ValueError):` |
| E4 | `vadapt/w8u_pair.py` | SHA-256 | `8ca9bf3fc7f67b44142863d89a33af5d2fcc6a1cea5c5e5b879c9849ceb71f48` |
| E5 | `vadapt/w8u_pair.py` | line 19 | `def select_capture_mode(mode):` |
| E6 | `vadapt/xfb.py` | line 41 | `    def __init__(self, code, msg=""):` |
| E7 | `vadapt/xfb.py` | line 70 | `def validate_frame(buf, width=None, height=None):` |
| E8 | `vadapt/xfb.py` | line 80 | `def rgb24(buf, hd=None):` |
| E9 | `vadapt/xfb.py` | line 102 | `def frame_sha256(buf, hd=None):` |
| E10 | `vadapt/xfb.py` | line 114 | `def consistent_read(read_fn, tries=TORN_TRIES, *, max_bytes=MAX_FRAME_BYTES):` |
| E11 | `vadapt/xfb.py` | line 156 | `def read_screen_fd(fd, *, max_bytes, tries=TORN_TRIES, width=None, height=None, before_read=None):` |
| E12 | `vadapt/xfb.py` | line 84 | `        raise XwdError("E_XWD_GEOMETRY", "cached header does not match validated frame")` |
| E13 | `vadapt/xfb.py` | line 139 | `    raise XwdError("E_TORN", "no two consecutive identical reads in %d" % tries)` |
| E14 | `vadapt/w8u_pair.py` | line 27 | `class PairBounds:` |
| E15 | `vadapt/w8u_pair.py` | line 136 | `def validate_pair(framebuffer_xwd, getimage_xwd, *, expected_geometry,` |
| E16 | `vadapt/w8u_pair.py` | line 180 | `def capture_resident_pair(producer, *, expected_geometry, bounds,` |
| E17 | `vadapt/w8u_pair.py` | line 63 | `class PairSample:` |
| E18 | `vadapt/w8u_pair.py` | line 73 | `class VerifiedGrab:` |
| E19 | `vadapt/w8u_pair.py` | line 155 | `        raise xfb.XwdError("E_TORN", "grab-held legs have different canonical RGB24 pixels")` |
| E20 | `vadapt/w8u_pair.py` | line 157 | `        raise xfb.XwdError("E_HASH", "advertised SHA-256 differs from RGB24")` |
| E21 | `vadapt/w8u_pair.py` | line 175 | `        raise xfb.XwdError("E_TIMEOUT", "ungrab not confirmed")` |

## Changes

- [TARGET] `vadapt/proto1_pair_audit.py`: new typed fail-closed admission API with immutable `FrameIdentity`, `VerifiedCollection`, and `AuditedFrame`; strict u64be XWD pair framing; owned copied legs; actual `w8u_pair.capture_resident_pair` / xfb validation; independently verified grab/collection/skew requirements; typed E_TORN, E_HASH, E_LENGTH, E_GEOMETRY, E_TIMEOUT and E_PROVENANCE; owner-bound SHA256; real WindowStreamBank publication and sequence/ACK accounting; frame-ref ownership checks. No other repository module or seat schema is changed.
- [TARGET] `tests/test_p1_va_pair_audit_unit.py`: independent struct-built two-byte-order XWD test vectors; handwritten RGB oracle and hashlib expectation; positive immutability checks; explicit no-publication/credit/debit refusals; actual bank read assertions; sequence and binding controls; threaded deterministic barrier; semantic mutant driver with healthy pre-check and restoration/reproof.
- [TARGET] `.wavemind/bridge/outbox/gemini-spark/p1-va-pair-audit/a1/result.json`: schema-exact evidence list and source binding.
- [TARGET] `.wavemind/bridge/outbox/gemini-spark/p1-va-pair-audit/a1/report.md`: this report.

## Test output observed

- [MEASURED, isolated local preflight] `python3 -m unittest tests.test_p1_va_pair_audit_unit` in `/mnt/data/pair_audit_work`:
  ```text
  SEMANTIC_MUTANTS killed=4 applicable=4 survivors=[] equivalent_exclusions=0
  ...........................
  ----------------------------------------------------------------------
  Ran 27 tests in 0.096s

  OK
  ```
- [MEASURED] Behavior controls: 26 direct tests plus one driver; positive byte-order/canonical admission; malformed length, E_TORN, E_HASH, either-leg E_GEOMETRY/stride, typed E_WIRE, grab/collection/skew/timeout refusal; no new bank reservation, frame count, ACK credit or frame receipt on first refusal. Assertions exercise immutable owned bytes and simulated bank ring accounting.
- [MEASURED] Semantic assertion kills: 4/4 applicable, survivors 0, equivalent exclusions 0, with fresh healthy behavior suites before mutants and after restoration. Mutants remove collection check, corrupt native error translation, omit run owner in digest binding, and relax positive-int validation.
- [LIMITATION] This was **NOT** run from a full source checkout: the local preflight used a source-equivalent reconstruction of relevant `xfb` and `w8u_pair` routines and a reduced stand-in of `WindowStreamBank` and `rtring`. Therefore it is *not* the required production gate and does not establish compliance for real bank interactions. Its runtime is VM preflight, not host timing.

## Limitations

- [AUSENTE] Full authoritative checkout of `bridge/integration` in the VM and exact gate against the repository's full production modules. The acceptance requirement states this gate must be green before delivery.
- [CITED] The operator authorized publication in a follow-up request. This report is included in the dedicated task-branch commit alongside the two owned Python paths and result JSON; GitHub commit and PR identifiers are checked separately after publication. [AUSENTE] CI receipts.
- [AUSENTE] Gemini Spark custom MCP surface. The connected ChatGPT GitHub MCP allows reads, but substituting the surface is a different execution environment.
- [TARGET] The ring bank reserves actual RGB slot bytes; it does not expose a separate allocation API for transient in-flight XWD pair demand. Exact transient pair reservation and physical `/dev/shm`/tmpfs residency must be approved and enforced in the conductor/os-cu-0 lane; this adapter does not pretend that a RAM path proves storage. If exact in-flight pair reservation is required *within* this adapter, it is a **PRODUCTION_DEFECT** / missing producer integration contract to resolve before acceptance.
- [TARGET] Collection and grab proofs depend on independently trusted injected verifiers. The code refuses absent/unknown evidence rather than treating matching pixels, flags, or matching timestamps as proof.
- [TARGET] No X, Xvfb, docker, disk frame fixtures, network transport, credentials, or producer hardware was exercised.

## ABSENT

- Actual full-checkout acceptance result: **AUSENTE**.
- Merge/gate receipts for upstream producer and conductor: **AUSENTE**.
- Real tmpfs source qualification and run-specific root provenance: **AUSENTE** (delegated gates).
- Signed external collection/sender receipt proof: **AUSENTE** (required runtime injected capability).
- Full-checkout test acceptance and CI workflow results: **AUSENTE**; PR creation is collection, never acceptance.

**Status:** Candidate submitted for review/collection on a dedicated branch; production-complete acceptance remains BLOCKED by missing full-checkout gate evidence. PR creation is not acceptance.
