# Frame digest index task / attempt a1 — GitHub delivery report

## Source evidence

- **CITED:** Read `.wavemind/bridge/inbox/gemini-spark/p1-va-frame-index/a1/task.md` and `task.json` at `bridge/integration` through the requested ChatGPT GitHub connector, followed by `vadapt/window_stream_bank.py` and `vadapt/rtring.py` at the same branch ref.
- **CITED:** GitHub ref lookup observed `bridge/integration` pointing at `f998fb90cec9b51b2d83991f1843e7d8773607eb`, different from the task card metadata `221a997521e68eb89880b2ca6a47a79d81d7c56d`. File contents were fetched at branch ref, not verified as pinned to the task's older commit.
- **CITED:** The SHA-256 hashes below were computed over the UTF-8 file content returned by GitHub's `fetch_file`, using an independent SHA-256 implementation that checked the standard `abc` test vector. The upstream GitHub blob SHA-1 identifiers are not SHA-256 evidence.
- **CITED:** The available connector is ChatGPT's GitHub MCP connector, not the task's custom `gemini-spark-mcp` server. The manifest's agent/surface fields are copied exactly as task identifiers and should not be construed as an observed Gemini execution environment.

## Evidence answers

| request_index | Source evidence | Verbatim answer |
| --- | --- | --- |
| E0 | bank SHA-256 | `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f` |
| E1 | bank source line | `class StreamError(ValueError):` |
| E2 | bank source line | `class Handle:` |
| E3 | bank source line | `class StreamSpec:` |
| E4 | bank source line | `class StreamToken:` |
| E5 | bank source line | `    def __init__(self, *, quota_bytes: int, ring_factory=None, step_hook=None):` |
| E6 | bank source line | `    def open(self, handle: Handle, spec: StreamSpec) -> StreamToken:` |
| E7 | bank source line | `    def resize(self, token: StreamToken, spec: StreamSpec) -> StreamToken:` |
| E8 | bank source line | `    def publish(self, token: StreamToken, rgb: np.ndarray, *, frame_seq: int) -> None:` |
| E9 | bank source line | `    def read(self, token: StreamToken, *, step_hook=None) -> FrameRef | Drop:` |
| E10 | bank source line | `    def close(self, token: StreamToken) -> None:` |
| E11 | bank source line | `    def retry_cleanup(self):` |
| E12 | bank source line | `KINDS = frozenset({"cdp_tab", "x11_window", "xvfb_screen", "capsule", "godot_window"})` |
| E13 | bank source line | `class FrameRef:` |
| E14 | bank source line | `class Drop:` |
| E15 | bank source line | `    def reserved_bytes(self):` |
| E16 | rtring SHA-256 | `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162` |
| E17 | rtring:55 | `def ring_bytes(slots, w, h):` |
| E18 | bank source line | `class QuotaError(StreamError):` |
| E19 | bank source line | `class StaleStreamError(StreamError):` |
| E20 | bank source line | `        raise StreamError("stream handles must be unique and in canonical order")` |
| E21 | bank source line | `            raise QuotaError("ring_bytes exceeds StreamSpec.quota_bytes")` |
| E22 | bank source line | `            raise StaleStreamError("closed generation or stale geometry epoch")` |
| E23 | bank source line | `            raise QuotaError("transaction exceeds remaining shared quota")` |
| E24 | bank source line | `                raise StreamError("source must be exact uint8 HxWx3 RGB24")` |
| E25 | bank source line | `                raise StreamError("frame_seq must increase monotonically per stream")` |

## Changes (submitted for GitHub review)

- **TARGET:** `vadapt/proto1_frame_index.py`: new documented `Session`, `FrameIdentity`, `FrameIndex`, exact refusal codes, deterministic binding, immutable detached metadata, reference pins, bounded capacity, monotonic epoch/generation retirement, no pixels persisted or bank side effects.
- **TARGET:** `tests/test_p1_va_frame_index_unit.py`: 20 focused unittest controls for real `WindowStreamBank` publish/read when available in a complete checkout, byte/hash oracle, refusal/accounting invariants, epoch/generation/run/kind binding, strict sequence/digest validation, outstanding pins, mutation detachment, and barrier-controlled races.
- **TARGET:** `.wavemind/bridge/outbox/gemini-spark/p1-va-frame-index/a1/result.json`: evidence manifest with 26 answered evidence requests and null artifact digest slots per schema.
- **TARGET:** `.wavemind/bridge/outbox/gemini-spark/p1-va-frame-index/a1/report.md`: this report.

## Publication scope

- **TARGET:** Exactly one commit on `bridge/p1-va-frame-index/a1` adding precisely these four files, followed by one PR with base `bridge/integration`.
- **CITED:** The current integration ref observed through the GitHub connector is `f998fb90cec9b51b2d83991f1843e7d8773607eb` (source ref evidence may differ from the task metadata).
- **AUSENTE:** Production-checkout VM acceptance and orchestrator gate receipt; publishing the PR does not itself certify acceptance.

The four paths above are the exclusive files prepared for the task branch `bridge/p1-va-frame-index/a1`; the pull request targets `bridge/integration`. GitHub branch, commit, and PR metadata, not this report, establish publication. No unrelated repository paths are authorized.

## Test output observed

- **MEASURED (local scaffold only):** `python3 -m unittest tests.test_p1_va_frame_index_unit` from an isolated scratch directory printed `Ran 20 tests in 0.006s` and `OK`; zero skips, expected failures or unexpected successes.
- **MEASURED (local scaffold only):** A separate, uncommitted mutation driver ran a baseline green test suite, 10 behavioral mutants in fresh processes, and a restored green suite. **10/10 applicable mutants killed by assertion failures; 0 survivors; 0 equivalent exclusions**. None were credited merely for syntax/import failures. That driver is not in the owned tests or deliverables.
- **AUSENTE:** The required exact gate from the full current `vision-engine` checkout using the real `vadapt/window_stream_bank.py`, `vadapt/rtring.py`, and other production dependencies **was not executed**. The scratch directory has a temporary stand-in bank and a reduced rtring; this local result cannot certify the producer gate. No CI, fixture, RAM-root, live image/profile, timing, or host measurements were observed.

## Limitations

- **BLOCKED:** The task requires the actual gate command to return `OK` in a full checkout before delivery. The ChatGPT environment provides source reads through GitHub MCP but not a mounted full repository checkout or authenticated VM executor for the specified workspace.
- **CITED:** On 2026-10-21 the user explicitly asked to retry publication and finish the task. Publication uses only the task branch and four exclusive deliverables; no push to `main` or merge is requested.
- **BLOCKED:** The task names a `gemini-spark-mcp` custom surface, whereas the connected client is ChatGPT GitHub MCP. Actual available source reading is documented rather than misrepresented.
- **CITED:** RAM root path, tmpfs qualification, live profile/freshness/timing and image provenance remain separate lane gates and are not inferred from a matching SHA-256 or path prefix.
- **TARGET:** No external executors, display servers, containers, network transports, or disk frame files are invoked by the new production module or tests.

## ABSENT

Production-checkout gate receipt: AUSENTE. Production semantic-mutant receipt: AUSENTE. Production RAM-residency gate: AUSENTE. Host timing and costs: AUSENTE. Acceptance by orchestrator: AUSENTE. GitHub branch/PR identifiers: see GitHub publication metadata.
