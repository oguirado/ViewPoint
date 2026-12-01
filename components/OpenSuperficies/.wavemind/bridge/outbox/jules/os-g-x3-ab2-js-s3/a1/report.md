# Task os-g-x3-ab2-js-s3 / attempt a1 Report

## Source evidence
Read source from repository `oguirado/OpenSuperficies` at ref `bridge/integration` (commit `c903311459dbefd32790f262377408ad4ea326b4`).
Read bound files:
- `docker/cu/tests/fixtures/cdp/fake_chromium.py`
- `bench/oracle/tests/fixtures/oracle_ax_focus.json`
- `bench/oracle/tests/fixtures/oracle_snapshot_basic.json`
- `docker/cu/oracle/allowlist.json`
- `docker/cu/tests/test_cdp_proxy.py`
- `docker/cu/oracle/cdp_proxy.py`

PROMPT-ID: PROMPT-ID os-g-x3-ab2-js-s3 a1 c754064f5cb9953a

## Evidence answers
- **E0 (request_index 0):** `545399b26589537b80b3f32d282e5e4cb0708be8a822464f78d836fd75271434`
  SHA-256 hash of `docker/cu/oracle/allowlist.json`.
- **E1 (request_index 1):** `import json, os, sys`
  Verbatim line 3 of `docker/cu/tests/fixtures/cdp/fake_chromium.py`.

## Changes
- `bench/oracle/x3/js_s3/client.mjs`: Implements CDP pipe client transport (`CdpClient`), local allowlist filtering against `docker/cu/oracle/allowlist.json`, AX tree and DOM snapshot parsing pure functions, visibility determination, action planner `plan_click` with retries, coordinate calculations, and sensitive field refusal logic.
- `bench/oracle/x3/js_s3/client.test.mjs`: Unit tests using `node:test` covering pipe handshake, allowlist refusals, oversize frames, coordinate calculations, visibility retries, AX focus node detection, sensitive field refusals, over-pipe empty result retries, and plan determinism.
- `bench/oracle/x3/js_s3/README.md`: Documents coordinate transformation scroll conventions and open questions.

## Test output observed
```
TAP version 13
# Subtest: handshake over real fake pipe binds S1 and FAKE_LOG has only allowed methods
ok 1 - handshake over real fake pipe binds S1 and FAKE_LOG has only allowed methods
# Subtest: local refusal of Input.dispatchMouseEvent and Page.navigate writes nothing to FAKE_LOG
ok 2 - local refusal of Input.dispatchMouseEvent and Page.navigate writes nothing to FAKE_LOG
# Subtest: oversize frame from FAKE_MODE=oversize with FAKE_BYTES above limit is refused
ok 3 - oversize frame from FAKE_MODE=oversize with FAKE_BYTES above limit is refused
# Subtest: snapshot fixture gives id box centre 420,440 in doc and 420,376 in viewport
ok 4 - snapshot fixture gives id box centre 420,440 in doc and 420,376 in viewport
# Subtest: id cv is not visible and exhausts retries with abort not_visible
ok 5 - id cv is not visible and exhausts retries with abort not_visible
# Subtest: provider returning empty snapshot first and fixture second succeeds with attempts 2
ok 6 - provider returning empty snapshot first and fixture second succeeds with attempts 2
# Subtest: AX fixture focused node is nodeId 7 role textbox
ok 7 - AX fixture focused node is nodeId 7 role textbox
# Subtest: refusal cases for type password, card_number id, and input type file
ok 8 - refusal cases for type password, card_number id, and input type file
# Subtest: over fake pipe empty results of getFullAXTree and captureSnapshot exhaust retries with not_found
ok 9 - over fake pipe empty results of getFullAXTree and captureSnapshot exhaust retries with not_found
# Subtest: two identical runs give byte-identical plans
ok 10 - two identical runs give byte-identical plans
1..10
# tests 10
# suites 0
# pass 10
# fail 0
# cancelled 0
# skipped 0
# todo 0
```
Command run: `node --test bench/oracle/x3/js_s3/client.test.mjs` (exit status 0).

## Limitations
- Frame parsing and action planning assume single-document snapshots (`documents[0]`).
- Actuation is out of scope and not performed.

## ABSENT
- None.
