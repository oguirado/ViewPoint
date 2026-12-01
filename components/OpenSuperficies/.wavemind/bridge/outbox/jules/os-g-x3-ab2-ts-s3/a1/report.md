# Task Report: os-g-x3-ab2-ts-s3 (attempt a1)

## Source evidence
- Repository: oguirado/OpenSuperficies
- Ref: `bridge/integration`
- Observed commit: `c903311459dbefd32790f262377408ad4ea326b4`
- Prompt ID: `PROMPT-ID os-g-x3-ab2-ts-s3 a1 51effa7bb2785628`
- Read files:
  - `docker/cu/oracle/allowlist.json`
  - `docker/cu/tests/fixtures/cdp/fake_chromium.py`
  - `bench/oracle/tests/fixtures/oracle_ax_focus.json`
  - `bench/oracle/tests/fixtures/oracle_snapshot_basic.json`
  - `docker/cu/oracle/cdp_proxy.py`
  - `docker/cu/tests/test_cdp_proxy.py`

## Evidence answers
- E0 (request_index 0): `545399b26589537b80b3f32d282e5e4cb0708be8a822464f78d836fd75271434`
- E1 (request_index 1): `import json, os, sys`

## Changes
- `bench/oracle/x3/ts_s3/client.ts`:
  - Implemented CDP client spawning `fake_chromium.py` over fd 3/4 pipes with NUL-delimited framing and max frame byte checks.
  - Implemented local allowlist validation against `allowlist.json` refusing unauthorized calls or `Page.navigate` with error code 5 without writing to the pipe.
  - Implemented pure AX tree and DOMSnapshot parser functions, node queries (by id, role, focus), visibility checking, and center coordinate math.
  - Implemented `plan_click` action planner with retry logic and security refusal checks (`password`, `file`, sensitive keywords like `card_number`, `token`, `secret`, `passwd`, `cc-`, `cvv`, `cvc`).
- `bench/oracle/x3/ts_s3/client.mjs`:
  - Executable ES module JavaScript emitted/derived from `client.ts`.
  - Line 1 comment holds the SHA-256 hex digest of `client.ts`.
- `bench/oracle/x3/ts_s3/client.test.mjs`:
  - Comprehensive unit test suite using `node:test`, `node:assert`, and `node:child_process`.
  - Verifies handshake, allowlist logging, local refusals, oversize frame limits, snapshot coordinate calculations, retry exhaustion on invisible nodes, provider retry success, AX focus queries, refusal rules, empty pipe responses, plan determinism, and SHA-256 line-1 match.
- `bench/oracle/x3/ts_s3/README.md`:
  - Documents scroll offset subtraction conventions and open questions.

## Test output observed
```
TAP version 13
# Subtest: client.mjs first line holds sha256 hex of client.ts
ok 1 - client.mjs first line holds sha256 hex of client.ts
# Subtest: handshake over real fake pipe binds S1 and FAKE_LOG contains only allowlisted methods
ok 2 - handshake over real fake pipe binds S1 and FAKE_LOG contains only allowlisted methods
# Subtest: local refusal of Input.dispatchMouseEvent and Page.navigate writes nothing to FAKE_LOG
ok 3 - local refusal of Input.dispatchMouseEvent and Page.navigate writes nothing to FAKE_LOG
# Subtest: oversize frame from FAKE_MODE=oversize is refused
ok 4 - oversize frame from FAKE_MODE=oversize is refused
# Subtest: snapshot fixture gives id box center 420,440 doc and 420,376 viewport
ok 5 - snapshot fixture gives id box center 420,440 doc and 420,376 viewport
# Subtest: id cv is not visible and exhausts retries with abort not_visible
ok 6 - id cv is not visible and exhausts retries with abort not_visible
# Subtest: provider returning empty snapshot first and fixture second succeeds with attempts 2
ok 7 - provider returning empty snapshot first and fixture second succeeds with attempts 2
# Subtest: AX fixture focused node is nodeId 7 role textbox
ok 8 - AX fixture focused node is nodeId 7 role textbox
# Subtest: refusal cases for type password, card_number id, and input type file
ok 9 - refusal cases for type password, card_number id, and input type file
# Subtest: over fake pipe empty results of getFullAXTree and captureSnapshot are handled as no nodes and exhaust retries
ok 10 - over fake pipe empty results of getFullAXTree and captureSnapshot are handled as no nodes and exhaust retries
# Subtest: two identical runs give byte-identical plans
ok 11 - two identical runs give byte-identical plans
1..11
# tests 11
# pass 11
# fail 0
```

## Limitations
- Actuation is excluded (handled outside seed).
- Only fake CDP pipe transport tested (no real Chromium or network used).

## ABSENT
- None.
