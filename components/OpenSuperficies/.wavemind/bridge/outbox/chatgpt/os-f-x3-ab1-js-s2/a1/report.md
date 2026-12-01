# Builder report: os-f-x3-ab1-js-s2 / a1

## Source evidence

- Prompt binding: `PROMPT-ID os-f-x3-ab1-js-s2 a1 bb171b5007ec1c44`.
- Repository: `oguirado/OpenSuperficies`; requested ref: `bridge/integration`.
- The GitHub MCP connector's `fetch_commit` resolved that explicit ref to `cdc8fd910cc2ca766779b629afb99cd85f8946d0`.
- Read the task card and task metadata first, followed by all six bound source files, using `fetch_file` with explicit `ref=bridge/integration`. Re-read those same eight paths with explicit `ref=cdc8fd910cc2ca766779b629afb99cd85f8946d0`; every Git blob SHA matched.
- The task card/metadata records historical dispatch source `d1fb0a6a7dbd156845f431f0f6427c5a79970702`. That historical commit was not used as an assumed current head. Created `bridge/os-f-x3-ab1-js-s2/a1` from observed commit `cdc8fd910cc2ca766779b629afb99cd85f8946d0` and verified its initial head through an explicit-ref GitHub MCP commit read.
- Verified the connector exposes explicit-ref reads, branch creation from a commit, per-file writes with explicit branches, and pull-request creation before any repository write.
- Prepared a temporary test workspace using exact MCP-retrieved copies of the fake, two JSON fixtures, and allowlist. Their Git blob SHA-1 values were recomputed from the bytes and matched the connector values. Those copies were read-only. No bound source was modified.
- Worked alone and did not read another `bench/oracle/x3` seed directory.
- Before committing the outbox deliverables, read all three committed seed files back with explicit `ref=bridge/os-f-x3-ab1-js-s2/a1`. Both their complete text and Git blob SHAs matched the tested local payloads. Confirmed per-file commits: client `e0692f2520338b17acf06721a1bbd1fec8935312`, tests `4017e273777c1d36de044df62b7a3184865e7413`, README `a7c5f1afe4de067b07cd4a23f7456c3d84c47690`.

All eight files below were read at both explicit refs listed above. These are Git blob SHA-1 identifiers, not artifact SHA-256 fields.

| Source path | Observed Git blob SHA |
| --- | --- |
| `.wavemind/bridge/inbox/chatgpt/os-f-x3-ab1-js-s2/a1/task.md` | `1da16e0d56e8934b58ab2b71fecbc8404b497770` |
| `.wavemind/bridge/inbox/chatgpt/os-f-x3-ab1-js-s2/a1/task.json` | `ece080242a8b8708204b3bfe7ee87335836268ed` |
| `docker/cu/tests/fixtures/cdp/fake_chromium.py` | `cbe889cba6ca31e1fc877a8a7806efdc28c3d64e` |
| `bench/oracle/tests/fixtures/oracle_ax_focus.json` | `9ac8e410fce3f4b5a074afe566a1913a491b53a5` |
| `bench/oracle/tests/fixtures/oracle_snapshot_basic.json` | `b6df0d63cbb0a17e5ddcc4b5a7d650ce0789357e` |
| `docker/cu/oracle/allowlist.json` | `d845ae841a22aefb49ff70bdd753ff479af8cd27` |
| `docker/cu/tests/test_cdp_proxy.py` | `70b186fb04d14e78ae1bd4874aca93a8d19210f1` |
| `docker/cu/oracle/cdp_proxy.py` | `ad89d9c959f1c8db4003d916c951f4d4611fc5d9` |

The supplied fake emits an attachment before its request response, interleaves console events, and returns empty result objects; these behaviors drive the real-pipe tests (`docker/cu/tests/fixtures/cdp/fake_chromium.py:25-32`). The payload limit is loaded from `docker/cu/oracle/allowlist.json:3`.

The source proxy accepts a sealed scene URL for navigation and can bind a tracked target through an info-change event (`docker/cu/oracle/cdp_proxy.py:146-153,195-220`). This seed follows the attached task's stricter rules: it always refuses `Page.navigate` and ignores info-change events. The metadata's older dispatch commit and these behavioral differences are disclosed here; repository text did not override the attached prompt.

## Evidence answers

**E0 / request_index 0** — SHA-256 of the exact 1710 bytes of `docker/cu/oracle/allowlist.json` read at `bridge/integration`, also verified identical at the observed commit:

```text
545399b26589537b80b3f32d282e5e4cb0708be8a822464f78d836fd75271434
```

Computed with Python standard-library SHA-256 after base64 decoding the connector response. The exact bytes also reproduce Git blob `d845ae841a22aefb49ff70bdd753ff479af8cd27`.

**E1 / request_index 1** — Verbatim line 3 of `docker/cu/tests/fixtures/cdp/fake_chromium.py`, without its line terminator:

```text
import json, os, sys
```

Neither evidence answer is ABSENT. Every field named `sha256` in `result.json` remains null as required; E0 is an evidence-answer string.

## Changes

Only the following five repository paths belong to this change:

| Path | Purpose |
| --- | --- |
| `bench/oracle/x3/js_s2/client.mjs` | Fake-only child transport with bounded NUL framing, exact attachment binding, id-matched responses, local allowlist/parameter checks, and child kill/reap cleanup; pure AX/snapshot decoding, queries, sensitivity checks, and retry planning. |
| `bench/oracle/x3/js_s2/client.test.mjs` | 22 named cases covering the required fixtures and actual fake pipe, plus framing boundaries, malformed JSON, nonmatching attachment modes, request deadlines, and pending-work cleanup. Imports only the three permitted Node modules and the local client. |
| `bench/oracle/x3/js_s2/README.md` | API, total-attempt retry semantics, document/viewport scroll convention, deterministic output, transport ownership, refusal rules, runtime evidence, and open questions. |
| `.wavemind/bridge/outbox/chatgpt/os-f-x3-ab1-js-s2/a1/result.json` | Exact result schema and identifiers, nonce, observed source binding, both evidence answers, and all five artifact paths with null SHA-256 fields; one JSON line with no trailing newline. |
| `.wavemind/bridge/outbox/chatgpt/os-f-x3-ab1-js-s2/a1/report.md` | This evidence and observed-output report. |

Plans are plain objects: click results use `xy`, `viewport_xy`, and `attempts`; aborts use `reason` and `attempts`. The fixture box yields document coordinates [420, 440] and viewport coordinates [420, 376]. Sensitive targets or focused nodes abort before any coordinates are planned. The code never actuates.

## Test output observed

All outputs below came from the builder **VM**. Any milliseconds printed by Node are **VM timings**, with no performance or benchmark interpretation.

### Environment and command results

| Command | Observed rc | Result |
| --- | ---: | --- |
| `node --version` | 0 | `v24.19.0` |
| `python3 --version` | 0 | `Python 3.12.14` |
| `command -v node18` | 1 | No stdout; a `node18` executable was not found. |
| `type -a node` | 0 | Only `/opt/codex/runtimes/codex-primary-runtime/dependencies/node/bin/node` was listed. |
| `node --test bench/oracle/x3/js_s2/client.test.mjs` — first run | 1 | Module initialization failed with `spawnSync python3 EPERM` during a synchronous fixture read. |
| Asynchronous child-process diagnostic below | 0 | Python version returned without an error. |
| `node --test bench/oracle/x3/js_s2/client.test.mjs` — after the fix | 0 | File-level summary: 1 passed, 0 failed. |
| `node --test --test-reporter=tap bench/oracle/x3/js_s2/client.test.mjs` | 0 | Confirmed the isolated runner's file-level summary. |
| `node bench/oracle/x3/js_s2/client.test.mjs` | 0 | Individual cases: 22 passed, 0 failed, 0 skipped. |

The local Python result-format check also returned rc 0: exact top-level schema keys, one line without a trailing newline, MCP source mode, required nonce, all five artifact paths, null SHA-256 fields, a lowercase 64-character E0 answer, and E1 equal to the source fixture's third line. Both deliverables and all three seed files were present.

The first run returned the requested fixture text but also reported a synchronous-spawn EPERM error. Replaced the tests' synchronous fixture reads with bounded asynchronous `execFile` calls, preserving the permitted import set. The transport already used asynchronous `spawn`. The failed run is retained verbatim below.

### Initial prescribed command — rc 1, VM output

```text
node:internal/child_process:1160
    result.error = new ErrnoException(result.error, 'spawnSync ' + options.file);
                   ^

<ref *1> Error: spawnSync python3 EPERM
    at Object.spawnSync (node:internal/child_process:1160:20)
    at spawnSync (node:child_process:928:24)
    at execFileSync (node:child_process:971:15)
    at read (file:///tmp/os-f-x3-ab1-js-s2-a1-tvb74nrc/bench/oracle/x3/js_s2/client.test.mjs:13:10)
    at file:///tmp/os-f-x3-ab1-js-s2-a1-tvb74nrc/bench/oracle/x3/js_s2/client.test.mjs:17:23
    at ModuleJob.run (node:internal/modules/esm/module_job:439:25)
    at async node:internal/modules/esm/loader:643:26
    at async asyncRunEntryPointWithESMLoader (node:internal/modules/run_main:101:5) {
  errno: -1,
  code: 'EPERM',
  syscall: 'spawnSync python3',
  path: 'python3',
  spawnargs: [
    '-B',
    '-c',
    'import pathlib, sys\n' +
      'sys.stdout.buffer.write(pathlib.Path(sys.argv[1]).read_bytes())',
    'bench/oracle/tests/fixtures/oracle_ax_focus.json'
  ],
  error: [Circular *1],
  status: 0,
  signal: null,
  output: [
    null,
    '{"nodes": [{"nodeId": "1", "properties": [], "role": {"type": "role", "value": "RootWebArea"}}, {"nodeId": "7", "properties": [{"name": "focused", "value": {"type": "booleanOrUndefined", "value": true}}], "role": {"type": "role", "value": "textbox"}}]}',
    ''
  ],
  pid: 17,
  stdout: '{"nodes": [{"nodeId": "1", "properties": [], "role": {"type": "role", "value": "RootWebArea"}}, {"nodeId": "7", "properties": [{"name": "focused", "value": {"type": "booleanOrUndefined", "value": true}}], "role": {"type": "role", "value": "textbox"}}]}',
  stderr: ''
}

Node.js v24.19.0
✖ bench/oracle/x3/js_s2/client.test.mjs (59.979832ms)
ℹ tests 1
ℹ suites 0
ℹ pass 0
ℹ fail 1
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 67.358178

✖ failing tests:

test at bench/oracle/x3/js_s2/client.test.mjs:1:1
✖ bench/oracle/x3/js_s2/client.test.mjs (59.979832ms)
  'test failed'
```

### Asynchronous child-process diagnostic — rc 0

Exact command:

```sh
node --input-type=module -e 'import { execFile } from "node:child_process"; execFile("python3", ["-B", "--version"], { timeout: 5000 }, (error, stdout, stderr) => { console.log(JSON.stringify({error: error && {code:error.code,message:error.message},stdout,stderr})); process.exitCode = error ? 5 : 0; });'
```

Observed VM output:

```text
{"error":null,"stdout":"Python 3.12.14\n","stderr":""}
```

### Prescribed command after the fix — rc 0, VM output

```text
✔ bench/oracle/x3/js_s2/client.test.mjs (1202.049901ms)
ℹ tests 1
ℹ suites 0
ℹ pass 1
ℹ fail 0
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 1210.47992
```

### Detailed isolated-runner diagnostic — rc 0, VM output

```text
TAP version 13
# Subtest: bench/oracle/x3/js_s2/client.test.mjs
ok 1 - bench/oracle/x3/js_s2/client.test.mjs
  ---
  duration_ms: 1282.39582
  type: 'test'
  ...
1..1
# tests 1
# suites 0
# pass 1
# fail 0
# cancelled 0
# skipped 0
# todo 0
# duration_ms 1290.4379
```

The isolated runner exposed only a file-level result in this VM. Running the test module directly exposed the individual cases; the transcript below establishes the named-case count. No assumption about unreported case execution is needed.

### Direct test-module execution — rc 0, VM output

```text
✔ NUL framing accepts the exact byte limit and all chunk boundaries (2.869266ms)
✔ real fake pipe binds S1 and logs only scoped allowlisted requests (40.985949ms)
✔ Input and Page.navigate refusals write nothing before or after handshake (40.966188ms)
✔ oversize real fake output is refused before a NUL arrives and is reaped (38.707056ms)
✔ malformed fake JSON is refused and the child is reaped (38.309545ms)
✔ attach_blank: info changes never substitute for a matching attachment (275.563353ms)
✔ attach_other: info changes never substitute for a matching attachment (280.642369ms)
✔ an unanswered request times out and kills/reaps a stopped fake (292.809045ms)
✔ close rejects outstanding work and is idempotent (40.304176ms)
✔ snapshot fixture decodes box and yields document/viewport centres (2.059049ms)
✔ cv is not visible and consumes the default three attempts (0.387527ms)
✔ empty first snapshot followed by the fixture succeeds on attempt 2 (0.381808ms)
✔ AX fixture exposes focused nodeId 7/textbox without guessing a DOM join (0.375589ms)
✔ AX role and focus queries join only by backendDOMNodeId (0.501259ms)
✔ visibility, opacity, display and positive bounds each independently gate visibility (0.472926ms)
✔ centres floor odd dimensions and subtract both scroll offsets (0.559507ms)
✔ password type, card_number id and input type file abort before planning (0.570314ms)
✔ all sensitive patterns are case-insensitive in id, name and AX name (0.286143ms)
✔ a sensitive focused node refuses even a different or missing target (0.868456ms)
✔ empty results over the real fake pipe exhaust retries as not_found (42.159897ms)
✔ two independent runs produce byte-identical serialized plans (37.942739ms)
✔ provider waits and options are bounded; error codes are 2, 5 or 7 (30.972412ms)
ℹ tests 22
ℹ suites 0
ℹ pass 22
ℹ fail 0
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 1176.606155
```

## Limitations

- Runtime execution was on Node v24.19.0, not Node 18. The implementation uses APIs available in Node 18; a separate Node 18 execution result remains unestablished.
- This is fake/fixture fluency evidence. The fake returns empty AX and snapshot results; nonempty query and geometry behavior is exercised using the two bound JSON fixtures.
- AX nodes without backend identifiers remain unmatched. No association is guessed from AX nodeId or array position. A focused query without geometry aborts as not_visible.
- Retry count means total attempts. Bounds and scroll offsets are floored independently, missing offsets default to zero, and duplicate matches use deterministic document/node and AX order.
- Each document's own scroll is subtracted once. Nested-frame offsets, screen/window origin, display scale, clipping, occlusion, and actual XTEST actuation are outside this seed.
- AX and DOMSnapshot requests are sequential; atomic focus/geometry consistency is not established.
- All asynchronous operation deadlines are at most 10 seconds. The code uses error codes 2, 5 and 7 and does not implement a standalone CLI or explicit exit-1 path. The initial rc 1 above came from Node's failed test runner.
- The only protocol disk output at runtime is the explicitly required temporary FAKE_LOG audit written by the supplied fake. The client removes it at close and retains its text in memory for inspection. No image frames, screenshots, Docker, X11, Xvfb, real Chromium, or network are used.
- A pull request is for collection. The orchestrator independently owns the prescribed gate and acceptance.

Open questions retained in the README:

1. Which fractional-coordinate rounding rule should integration standardize?
2. How should nested-document geometry map to top-level viewport and XTEST screen coordinates?
3. What consistency/recency guarantee should pair AX focus with DOMSnapshot geometry?
4. Which downstream component owns occlusion, clipping, window origin and scale checks?

## ABSENT

- Node 18 runtime execution evidence.
- Nonempty AX/DOMSnapshot results produced by the bound echo fake itself.
- Real-browser, rendered-frame, XTEST, and live-environment behavior.
- Performance comparisons or benchmark acceptance.
- Orchestrator-side collection/acceptance results.
- Missing bound sources: none. Missing requested evidence answers: none.
