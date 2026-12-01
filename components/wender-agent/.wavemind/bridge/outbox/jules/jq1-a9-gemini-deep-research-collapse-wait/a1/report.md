# Report for jq1-a9-gemini-deep-research-collapse-wait (attempt a1)

## Source evidence
- Repository cloned in VM: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- Nonce: `8d7bd887faf9d334`

## Evidence answers
- **E0** (request_index 0): `ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7` (SHA-256 of `wender/perceive/ax.py` at `bridge/integration`)
- **E1** (request_index 1): `def prune(raw_nodes):` (Line 119 of `wender/perceive/ax.py` at `bridge/integration`)

## Changes
- `tests/fixtures/sites/jq1_a9_gemini_deep_research_collapse_wait.html`: Created self-contained HTML/JS replica fixture for Gemini Deep Research streaming, panel collapse, article output, and inert challenge iframe with `srcdoc`.
- `tests/test_jq1_a9_gemini_deep_research_collapse_wait.py`: Created test suite using stdlib `HTMLParser` to pin HTML fixture contract, 5 scripted raw AX snapshots S0..S4, `FakeCDP` transport adapter, `ax.snapshot_sha` transition & stability checks, negative state verification against overly permissive predicates, and expected failure test for `wait_done` naming WP1-02.
- `.wavemind/bridge/outbox/jules/jq1-a9-gemini-deep-research-collapse-wait/a1/result.json`: Result outbox metadata file.
- `.wavemind/bridge/outbox/jules/jq1-a9-gemini-deep-research-collapse-wait/a1/report.md`: Deliverable summary report.

## Test output observed
```
python3 -m unittest tests.test_jq1_a9_gemini_deep_research_collapse_wait
....x
----------------------------------------------------------------------
Ran 5 tests in 0.004s

OK (expected failures=1)
```

VM timings labelled as VM: [VM: 0.004s]

## Limitations
- In-memory FakeCDP adapter used for testing AX snapshot transitions without live browser process or network access.

## ABSENT
- Production module `wender.perceive.wait` and API `wait_done` are AUSENTE in the provided codebase, tested under `@unittest.expectedFailure` with comment naming WP1-02.
