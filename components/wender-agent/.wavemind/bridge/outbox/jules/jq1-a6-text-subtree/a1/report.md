# Report: jq1-a6-text-subtree (attempt a1)

## Source evidence
- PROMPT-ID: PROMPT-ID jq1-a6-text-subtree a1 9c89b50bc9243fff
- Repository: oguirado/wender-agent
- Requested ref: bridge/integration
- Observed commit: f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0
- Read method: checked local git log and files at ref bridge/integration in VM clone.

## Evidence answers
- E0 (request_index 0): ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7
- E1 (request_index 1): # @module {"id":"wa.perceive.ax","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}

## Changes
- `tests/test_jq1_a6_text_subtree.py`: Added adversarial claim-pinning unit tests for `wender.perceive.text.extract`.
  - Added fixture builder `make_text_subtree_fixture` creating raw AX nodes with turn article, ignored generic wrapper, heading level 2, StaticText, InlineTextBox runs, paragraph, and list items.
  - Added healthy control test method `test_fixture_structure_and_prune_behavior` checking fixture setup and `ax.prune` behavior.
  - Added `@unittest.expectedFailure` test method `test_extract_reconstructs_ax_hierarchy_and_deduplicates_inlinetextboxes` pinning missing module defect WP1-04.
- `.wavemind/bridge/outbox/jules/jq1-a6-text-subtree/a1/result.json`: Bridge result metadata file.
- `.wavemind/bridge/outbox/jules/jq1-a6-text-subtree/a1/report.md`: Builder report documentation.

## Test output observed
VM Timing: 0.002s (VM)
Execution of `python3 -m unittest tests.test_jq1_a6_text_subtree`:
```
.x
----------------------------------------------------------------------
Ran 2 tests in 0.002s

OK (expected failures=1)
```

## Limitations
- VM timing reported as VM, not MEASURED.
- `wender.perceive.text.extract` implementation is currently absent (WP1-04), so extraction assertions are pinned under `@unittest.expectedFailure`.

## ABSENT
- None.
