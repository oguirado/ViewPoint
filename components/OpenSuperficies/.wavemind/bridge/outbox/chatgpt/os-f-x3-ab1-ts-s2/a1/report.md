# os-f-x3-ab1-ts-s2 / a1 — builder report

## Source evidence

PROMPT-ID os-f-x3-ab1-ts-s2 a1 9c9ba96a913946a6

Repository: `oguirado/OpenSuperficies`. Requested ref:
`bridge/integration`. Observed commit:
`cdc8fd910cc2ca766779b629afb99cd85f8946d0`. Source mode: `mcp`.

The instructions were read from the attached `Pasted text.txt`. Required GitHub
connector capabilities were inspected in this session: `github_fetch_file`
with an explicit ref, `github_create_branch` with a commit SHA,
`github_create_file`/`github_update_file` with an explicit branch, and
`github_create_pull_request` with head and base branches.

An initial branch-name lookup exposed the branch name but no commit. The task
card and metadata were initially read at the explicit branch ref; the commit was
then resolved with `github_fetch_commit(commit_sha="bridge/integration")`, and
both task files were re-read before the six bound sources were read. This records
the initial read-order deviation rather than claiming that the first task reads
were pinned. The resolved commit above is the branch creation base.

The task metadata's historical `observed_source_commit` is
`f8e9c8b9ec2f52299a318471d8b9a7123c605b7b`; it differs from the live ref resolution.
The attached prompt explicitly requires the resolved branch commit, which is used
here. No task identity was taken from unrelated repository text.

All six bound files were read with `ref="bridge/integration"`, then fetched again
as base64 with `ref="cdc8fd910cc2ca766779b629afb99cd85f8946d0"`. Each corresponding Git blob SHA
matched. Decoded exact bytes were reconstructed as read-only scratch fixture
copies, and their Git blob SHA-1 values were independently checked. No original
bound file was modified.

| Bound source | Git blob SHA |
| --- | --- |
| `docker/cu/tests/fixtures/cdp/fake_chromium.py` | `cbe889cba6ca31e1fc877a8a7806efdc28c3d64e` |
| `bench/oracle/tests/fixtures/oracle_ax_focus.json` | `9ac8e410fce3f4b5a074afe566a1913a491b53a5` |
| `bench/oracle/tests/fixtures/oracle_snapshot_basic.json` | `b6df0d63cbb0a17e5ddcc4b5a7d650ce0789357e` |
| `docker/cu/oracle/allowlist.json` | `d845ae841a22aefb49ff70bdd753ff479af8cd27` |
| `docker/cu/tests/test_cdp_proxy.py` | `70b186fb04d14e78ae1bd4874aca93a8d19210f1` |
| `docker/cu/oracle/cdp_proxy.py` | `ad89d9c959f1c8db4003d916c951f4d4611fc5d9` |

| Task source read at explicit branch ref | Git blob SHA |
| --- | --- |
| `.wavemind/bridge/inbox/chatgpt/os-f-x3-ab1-ts-s2/a1/task.md` | `b7179a6f62782941af4a0a3bb641b32570a17962` |
| `.wavemind/bridge/inbox/chatgpt/os-f-x3-ab1-ts-s2/a1/task.json` | `f8663abcda854dd1421981c32f8046899d6ccc9d` |

The client and tests were authored without reading another `bench/oracle/x3`
seed directory and without delegating work. The six authorized output paths were
checked at the pinned base; all returned the expected `NOT_FOUND`/404 because
they are new files. Required source reads succeeded. The task branch did not
exist at the pre-write branch lookup.

Relevant differences between the shared proxy and this task are explicit in the
implementation: `Page.navigate` is always refused here, although the shared
allow-list permits a scene-URL variant; `Target.targetInfoChanged` is ignored
here, although the shared proxy supports tracking an initially blank page.
The attached prompt controls both choices.

## Evidence answers

E0, request_index 0 — SHA-256 of the exact bytes of
`docker/cu/oracle/allowlist.json` read at the requested ref:

```text
545399b26589537b80b3f32d282e5e4cb0708be8a822464f78d836fd75271434
```

E1, request_index 1 — verbatim line 3 of
`docker/cu/tests/fixtures/cdp/fake_chromium.py`, without its line terminator:

```text
import json, os, sys
```

## Changes

Exactly these six paths are the proposed repository changes:

| Path | Purpose |
| --- | --- |
| `bench/oracle/x3/ts_s2/client.ts` | Explicit TypeScript types; pure AX/snapshot parsing; deterministic id/role/focus queries; sensitive-field refusal; bounded retry planning; fixed fake-only CDP pipe transport; local allow-list and parameter checks; NUL frame bounds; timeout and child cleanup. |
| `bench/oracle/x3/ts_s2/client.mjs` | Runtime JavaScript produced by hand-authored removal of type-only syntax; first-line source SHA-256 binding. |
| `bench/oracle/x3/ts_s2/client.test.mjs` | 22 standard-library tests including real fake-pipe execution, exact source hash, coordinates, focus, retries, refusal, framing, determinism and child reaping. |
| `bench/oracle/x3/ts_s2/README.md` | Usage, API, scroll and rounding conventions, total-attempt semantics, transport rules, observed validation limitations and open questions. |
| `.wavemind/bridge/outbox/chatgpt/os-f-x3-ab1-ts-s2/a1/report.md` | This evidence, change and validation report. |
| `.wavemind/bridge/outbox/chatgpt/os-f-x3-ab1-ts-s2/a1/result.json` | Exact bridge-result-v1 identifiers, source binding including nonce, evidence answers, six artifact entries and collection signal. |

The fake's `FAKE_LOG` path is a temporary 0600 FIFO, drained into client memory.
It satisfies logging without storing request-frame bytes on disk. The FIFO and
its private temporary directory are removed on close. No screenshots or visual
frames were written. Only the bound fake was used; no Docker, X11, Xvfb, real
Chromium or network was invoked by the seed or its tests. GitHub operations use
the connector as explicitly requested.

The planner returns plain JSON-compatible actions, including integer document
`xy`, integer `viewport_xy`, and `attempts`. It does not actuate. Invalid caller
configuration uses error code 2; policy and transport failures use code 5.
No explicit exit of 1 is present in the new module or its helper code.
The standard Node test runner's own failure status remains conventional.

## Test output observed

All durations in this section are **VM timings**. They are not performance
measurements or acceptance certification. VM environment: Node `v24.19.0`,
Python `3.12.14`.

| Command/check | Observed rc | Result |
| --- | ---: | --- |
| Initial inline Python scratch-fixture hydration | 1 | Failed before writing a copy: `json.decoder.JSONDecodeError: Invalid control character at: line 1 column 128 (char 127)`. Fixed raw-string handling. |
| Corrected inline Python scratch-fixture hydration and Git blob verification | 0 | All six exact-byte fixtures verified; E0 and E1 computed from these bytes. |
| Runtime dependency lookup: `rg --files … -g tsc.js -g typescript.js` | 1 | No compiler matches in the runtime dependency directory. |
| Broader dependency lookup under `/opt`, `/usr/local/lib`, `/usr/share/nodejs`, `/tmp` | 2 | `/usr/share/nodejs` missing; `/tmp/codex-daemon-0` permission denied. No permission workaround was used. |
| `node --check bench/oracle/x3/ts_s2/client.mjs`, initial emission | 1 | Leftover type-only `private` modifiers. Corrected. |
| `node --experimental-strip-types --check bench/oracle/x3/ts_s2/client.ts` | 0 | Source syntax parsed; this is not a semantic strict type check. |
| `node --test bench/oracle/x3/ts_s2/client.test.mjs`, initial emission | 1 | Module could not load because of the same leftover modifier. |
| `node --check bench/oracle/x3/ts_s2/client.mjs`, corrected emission | 0 | JavaScript syntax passed. |
| `node --test bench/oracle/x3/ts_s2/client.test.mjs`, corrected emission in the default sandbox | 1 | `Error: spawnSync python3 EPERM` during fixture read; tests could not start. |
| Same prescribed test command, approved local subprocess execution | 0 | 22 passed; 0 failed; 0 skipped. Real fake-pipe tests executed. |
| `node --input-type=module -`, native type-erasure comparison | 0 | Hand-erased emission matched native erasure after normalizing whitespace and whole-line comments; Node emitted its experimental-feature warning. |
| Same prescribed test command after exact-byte fixture/hash-reader correction | 0 | Final run: 22 passed; 0 failed; 0 skipped. Output below. |

### Initial emission failure retained

```text
/workspace/scratch/e18a19e6f553/OpenSuperficies-task/bench/oracle/x3/ts_s2/client.mjs:169
  private parts = [];
          ^^^^^

SyntaxError: Unexpected identifier 'parts'
    at checkSyntax (node:internal/main/check_syntax:72:5)

Node.js v24.19.0
```

Initial prescribed test command output (**VM timings**):

```text
file:///workspace/scratch/e18a19e6f553/OpenSuperficies-task/bench/oracle/x3/ts_s2/client.mjs:169
  private parts = [];
          ^^^^^

SyntaxError: Unexpected identifier 'parts'
    at compileSourceTextModule (node:internal/modules/esm/utils:318:16)
    at ModuleLoader.moduleStrategy (node:internal/modules/esm/translators:89:18)
    at #translate (node:internal/modules/esm/loader:434:20)
    at afterLoad (node:internal/modules/esm/loader:502:29)
    at ModuleLoader.loadAndTranslate (node:internal/modules/esm/loader:507:12)
    at #getOrCreateModuleJobAfterResolve (node:internal/modules/esm/loader:560:36)
    at afterResolve (node:internal/modules/esm/loader:607:52)
    at ModuleLoader.getOrCreateModuleJob (node:internal/modules/esm/loader:613:12)
    at ModuleJob.syncLink (node:internal/modules/esm/module_job:163:33)
    at ModuleJob.link (node:internal/modules/esm/module_job:253:17)

Node.js v24.19.0
✖ bench/oracle/x3/ts_s2/client.test.mjs (45.801031ms)
ℹ tests 1
ℹ suites 0
ℹ pass 0
ℹ fail 1
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 55.032854

✖ failing tests:

test at bench/oracle/x3/ts_s2/client.test.mjs:1:1
✖ bench/oracle/x3/ts_s2/client.test.mjs (45.801031ms)
  'test failed'
```

### Subprocess restriction retained

The default-sandbox test command returned rc 1 with the following observed error;
the Python child had already returned the AX fixture text, but the subprocess API
also reported EPERM. The error was not suppressed or converted into a pass.

```text
Error: spawnSync python3 EPERM
errno: -1
code: 'EPERM'
syscall: 'spawnSync python3'
path: 'python3'
status: 0
signal: null
tests 1
pass 0
fail 1
```

The same test command was submitted for local subprocess execution through the
platform's approval mechanism. It was approved and executed. No rejected
authorization was retried through another path.

### Emission comparison output retained

```text
Manual emission matches native type erasure after normalizing whitespace and comment lines.
ExperimentalWarning: stripTypeScriptTypes is an experimental feature and might change at any time
```

### Final prescribed test command

```sh
node --test bench/oracle/x3/ts_s2/client.test.mjs
```

Observed rc: **0**. Output below is verbatim from the final run; every duration is
a **VM timing**.

```text
✔ client.mjs first line holds the SHA-256 of the exact TypeScript source (51.66311ms)
✔ box centre is [420,440] in document coordinates and [420,376] in the viewport (2.038308ms)
✔ AX fixture focus is nodeId 7, role textbox; role/focus remain queryable without a DOM join (0.249227ms)
✔ backendDOMNodeId joins AX role and focus to the snapshot rectangle (0.516393ms)
✔ cv is invisible and exhausts exactly the default three attempts (0.43569ms)
✔ empty first snapshot, fixture second snapshot succeeds on attempt 2 (3.61838ms)
✔ missing targets exhaust the supplied attempt budget; the last snapshot determines the reason (1.083902ms)
✔ password type, card_number id and file type refuse immediately (0.911841ms)
✔ sensitive id, name and AX name matching is case-insensitive (2.492215ms)
✔ a sensitive focused node refuses a different benign target, even if target is missing (0.674682ms)
✔ visibility requires each computed style and a positive integer rectangle (0.438634ms)
✔ coordinates truncate toward zero, centre uses floor of half-size, and both scroll axes are subtracted (0.338012ms)
✔ NUL framing is independent of chunk splits and accepts exactly the byte limit (1.414433ms)
✔ real fake pipe binds S1, matches responses by increasing ids and logs only allowed methods (66.938907ms)
✔ Input and Page.navigate refusals write nothing before or after handshake; bad parameters are also local (45.601779ms)
✔ oversize fake frame without NUL is refused and the child is reaped (41.008944ms)
✔ invalid JSON from the fake is refused and the child is reaped (37.162367ms)
✔ about:blank attachments and targetInfoChanged never bind, even if a later URL matches (653.482342ms)
✔ empty AX and snapshot results over the fake pipe exhaust retries without actuating (44.368566ms)
✔ two identical fixture runs and two separate fake runs give byte-identical plans (78.618997ms)
✔ closing during handshake rejects pending waits, is idempotent and reaps the child (24.106081ms)
✔ invalid transport budgets fail before a child can be spawned (0.421609ms)
ℹ tests 22
ℹ suites 0
ℹ pass 22
ℹ fail 0
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 1175.09292
```

## Limitations

- Node 18 was not installed in the available VM, so that runtime minimum was not
  directly executed. Runtime APIs and syntax used are intended for Node 18.
- No TypeScript compiler was available. The source uses strict, explicit types,
  and its syntax/type erasure were checked, but `tsc --strict` semantic checking
  remains unestablished.
- `FAKE_LOG` is a FIFO rather than a regular disk file to honor the no-persisted-
  frames rule. An external collector that insists on a regular file must settle
  this convention; tests verify and read the actual FIFO-backed fake log.
- Pure query functions select the first match in stable order. Multiple-match
  rejection or a richer selector is an open integration choice.
- Coordinates belong to each snapshot document. Cross-frame coordinate
  translation, occlusion, clipping, hit testing and device scaling are not
  established by this seed or its fixtures.
- The AX fixture's focused node 7 has no `backendDOMNodeId`. It can be found by
  focus/role but has no inferred rectangle. Tests separately verify an explicit
  backend-ID join.
- Snapshot providers must yield to the JavaScript event loop for the asynchronous
  deadline to fire. Providers are not preempted if they block synchronously.
- This report records pre-upload source and VM evidence. Connector-confirmed
  writes, branch readbacks and the pull-request URL are reported after those
  operations finish.
- The PR is for collection only. The orchestrator independently checks its gates;
  this report does not certify acceptance.

## ABSENT

- Node 18 execution evidence.
- A semantic `tsc --strict` result.
- Real browser, XTEST actuation, Docker, X11/Xvfb or network integration evidence.
- Authoritative top-level coordinate mapping for nested documents.
- Acceptance by the external orchestrator.

Neither requested source-evidence answer is ABSENT.

