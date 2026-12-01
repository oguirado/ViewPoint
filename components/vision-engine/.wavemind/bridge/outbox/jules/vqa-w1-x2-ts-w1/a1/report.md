# Report for vqa-w1-x2-ts-w1 attempt a1

## Source evidence
- Observed HEAD commit: `9637587da02809d2600a8cef0dc99b596e36a046` on branch `bridge/integration`.
- Evidence read from `langx/x1/host/README.md`.

## Evidence answers
- E0 (request_index 0): `ec343d2bae6d70bf308d7c1009551b30bbf8e08e6c3bd98df1a3b2fb9692e949`
- E1 (request_index 1): `# LANG-X X1 host conformance + timing harness`

## Changes
- `langx/x2/ts_w1/x2.ts`: Implemented single-file CLI browser-interaction tool using Node.js native type stripping, stdio NUL framing (fd 3/4), CDP protocol automation, DOM Snapshot + Accessibility tree integration, canonical JSON output serialization, backoff step loop, and timing benchmark generation.
- `langx/x2/ts_w1/x2.test.ts`: Implemented pure unit tests and browser end-to-end integration tests using `node:test` and `node:assert/strict`.
- `langx/x2/ts_w1/README.md`: Added documentation for usage, CLI flags, exit codes, environment variables, and test instructions.

## Test output observed
```
TAP version 13
# Subtest: Canonical Serializer - expected strings matching python json.dumps
ok 1 - Canonical Serializer - expected strings matching python json.dumps
# Subtest: Box calculation rule - integer sets on fractional, zero-size, negative
ok 2 - Box calculation rule - integer sets on fractional, zero-size, negative
# Subtest: Backoff sequence - bounded 1, 2, 4, 8, 16, 32, 64, 64
ok 3 - Backoff sequence - bounded 1, 2, 4, 8, 16, 32, 64, 64
# Subtest: Actionable rule on synthetic records
ok 4 - Actionable rule on synthetic records
# Subtest: Whitespace collapsing and truncation
ok 5 - Whitespace collapsing and truncation
# Subtest: Framing Reader & Validation simulation - torn tail exit 6, protocol error exit 7
ok 6 - Framing Reader & Validation simulation - torn tail exit 6, protocol error exit 7
# Subtest: Browser integration test
ok 7 - Browser integration test
1..7
# tests 7
# suites 0
# pass 7
# fail 0
```

## Limitations
None.

## ABSENT
None.
