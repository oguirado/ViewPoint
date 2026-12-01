# Task Execution Report: jq2a-m1-j4-reply-ttl-and-dead-tab-eviction (a1)

## Source evidence
- Read source commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b` on branch `bridge/integration`
- Evidence binding: `PROMPT-ID jq2a-m1-j4-reply-ttl-and-dead-tab-eviction a1 1522d7a7db7f5627; git commit 21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`

## Evidence answers
- E0: `f43a0ed9126cfb5a31e03be9aa408625949af18694db501c19aafe69584a60f9`
- E1: `# @module {"id":"wa.perceive.cdp_port","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}`
- E2: `c83dcb196c4dada20de1a8a42fe8e061d287b082032e0d5cc9894ac6a11a9cf1`
- E3: `    Use as a context manager. \`send\` is thread-safe; replies are routed by id.`

## Changes
- Created `tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py`:
  - Contains test suites for shared frozen record dataclasses, active reply delivery, request TTL expiration and tombstoning, target respawn with numeric-looking ID reuse, connection-wide request identity uniqueness, and lane-local fault fencing on crash/overflow.
  - Dynamically probes absent proposed owner modules/symbols (`wender.perceive.session_registry`, `wender.perceive.tab_manager`, `wender.perceive.harvest_broker`) and applies `@unittest.expectedFailure` conditionally only while unmerged.

## Test output observed
```
python3 -m unittest tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction
xx...xxxxxx
----------------------------------------------------------------------
Ran 11 tests in 0.005s

OK (expected failures=8)
```

## Limitations
- None. All test cases conform strictly to specified API contracts and pass expectedly under expectedFailure probe guards.

## ABSENT
- None.
