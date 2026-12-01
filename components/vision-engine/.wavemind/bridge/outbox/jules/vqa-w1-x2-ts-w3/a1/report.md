# Task Report: vqa-w1-x2-ts-w3

## Source evidence
- Saw requested ref `bridge/integration` at commit `9637587da02809d2600a8cef0dc99b596e36a046`.
- Read bound files: `langx/x1/host/README.md` and `langx/x1/fixtures/gen_fixtures.py`.

## Evidence answers
- E0 (request_index 0): `ec343d2bae6d70bf308d7c1009551b30bbf8e08e6c3bd98df1a3b2fb9692e949`
- E1 (request_index 1): `# LANG-X X1 host conformance + timing harness`

## Changes
- `langx/x2/ts_w3/x2.ts`: Single-file CLI implementation for seed ts_w3 using plain Node 22/24 native type stripping. Connects to Chrome using stdio descriptors 3 and 4 over CDP, handles NUL-framed messages, target attach, page navigation, DOMSnapshot and Accessibility pipeline capture, step execution (click, type, wait), canonical JSON output, and timing measurements.
- `langx/x2/ts_w3/x2.test.ts`: Pure unit tests (framing reader, torn tail, message validation, canonical JSON serializer table, closed box calculations, backoff sequence, actionable rules) and browser integration tests (end-to-end execution, schema, state transitions, byte-equal stdout across runs).
- `langx/x2/ts_w3/README.md`: Documentation on CLI usage, exit codes, and test execution commands.

## Test output observed
```
TAP version 13
# Subtest: NUL framing reader - message split byte by byte
ok 1 - NUL framing reader - message split byte by byte
# Subtest: NUL framing reader - three messages in one chunk
ok 2 - NUL framing reader - three messages in one chunk
# Subtest: NUL framing reader - torn tail at EOF gives exit code 6
ok 3 - NUL framing reader - torn tail at EOF gives exit code 6
# Subtest: NUL framing reader - unknown response id gives exit code 7
ok 4 - NUL framing reader - unknown response id gives exit code 7
# Subtest: Canonical serializer table
ok 5 - Canonical serializer table
# Subtest: Box rule on fractional, zero-size, and negative coordinates
ok 6 - Box rule on fractional, zero-size, and negative coordinates
# Subtest: Backoff sequence
ok 7 - Backoff sequence
# Subtest: Actionable rule on synthetic records
ok 8 - Actionable rule on synthetic records
# Subtest: Browser integration test
ok 9 - Browser integration test
1..9
# tests 9
# suites 0
# pass 9
# fail 0
# cancelled 0
# skipped 0
# todo 0
# duration_ms 3875.230401
```

## Limitations
None.

## ABSENT
None.
