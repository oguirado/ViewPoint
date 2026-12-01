# p1-wa-shard-manifest / a1 — builder report

## Source evidence

Read with the connected GitHub repository API, explicitly using
repo **oguirado/wender-agent**, ref **bridge/integration**, never the default
branch: the task card and metadata from
.wavemind/bridge/inbox/chatgpt/p1-wa-shard-manifest/a1/task.md and task.json,
and all three bound files tests/test_layers.py,
wender/learn/multiwin_scorecard.py and
wender/perceive/session_registry.py. Initial source ref SHA was
9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7 (used to create the exclusive
worker branch). Rebound before delivery: observed ref SHA
6ab006a7c293c9bd37c0e7b6e0ad2a886c2084a6.
GitHub compare reports four subsequent commits modifying only
.github/workflows/bridge-gate.yml, not the three bound sources. Their Git
blob SHA-1s remain respectively 34b72a97b53dffd3fcd28145bf9a478bb0b1cd4d,
a3d3adcbce6f0279c20e2f8cadd7bdc509d69b4f, and
142c03c4f5d14b90d119489a43673ff8a086f93f.
The task card/metadata names older commit
2dd6e7c5e928cda699c85b436d4e1b3342efcace; it was not silently assumed
to be current. The explicit-read GitHub connection provided a file blob,
branch creation from a known SHA, branch-specific file creation and PR creation.

## Evidence answers

- E0 / request_index 0: **7538e73d7398e18c6d54f1f13b9f563e32a882cd4ed6088abf703f7f7baaaaa1**.
  Independently computed SHA-256 over the entire 4,456-byte UTF-8 contents
  returned for tests/test_layers.py at bridge/integration (including its final LF);
  computation was checked against standard SHA-256 known vectors. Same source
  blob was reconfirmed after integration advanced.
- E1 / request_index 1, exact first line (without line terminator):

  > """Unit tests for the small real pieces of PERCEIVE (atspi, ladder), ACT, REMEMBER and LEARN."""

## Changes

1. **wender/learn/proto1_shard_manifest.py** — new stdlib-only layer-2 LEARN
   implementation. Exposes inventory_suite, inventory_unittest_suite,
   seal_duration_ledger, plan_lower_bounds, plan_shards, validate_manifest,
   canonical_manifest_bytes and emit_manifest. Whole-module LPT with stable
   ties, capability/resource matching, nonempty matching guard, safe source
   and ledger seals, integer canonical JSON and refusal before queue sends.
2. **tests/test_p1_wa_shard_manifest_unit.py** — 18 mandatory offline unit
   tests, with independent expected canonical manifests/hashes, unequal
   duration hand assignments, permuted/repeated pins, must-FAIL codes,
   cold-start requirements, stale source, tamper detection, restricted
   workers, no partial fixture selection and five-worker barrier concurrency.
3. **docs/spec/p1_wa_shard_manifest.md** — API and exact field contract,
   source and line references, refusal codes, fixture-safety boundaries,
   lower bounds, gate observations, and known external absent facts.
4. **.wavemind/bridge/outbox/chatgpt/p1-wa-shard-manifest/a1/report.md** —
   this report.
5. **.wavemind/bridge/outbox/chatgpt/p1-wa-shard-manifest/a1/result.json** —
   exact bridge-result-v1 envelope and source evidence answers, with SHA
   placeholders null per the requested skeleton.

All code writes used branch-explicit GitHub create_file operations on
**bridge/p1-wa-shard-manifest/a1**. The implementation, tests, and design
note were fetched back from that branch after publication and their
presence, text and Git blob SHA-1s confirmed. No other path was edited,
no shared state changed, and no merge was requested. Per-file commits
were necessary for the branch-explicit GitHub file writer.

## Test output observed

Local VM **isolated overlay**, not a full checkout, command exactly:
python3 -m unittest tests.test_p1_wa_shard_manifest_unit

First test-development attempt: **Ran 17 tests; FAILED (errors=1)**.
The sole error was in the test fixture: unittest.TestSuite rejected an
invalid bare object *before* calling the production inventory. The fixture
was corrected to use an invalid but callable leaf, which the real production
inventory then rejects with INVALID_DISCOVERY.

After correction: **Ran 18 tests in 0.020s — OK**.
Seven semantic source mutants, individually applied in the isolated VM,
were **7 killed / 7 attempted / 7 eligible**: reversed LPT, omitted cold
duration, disabled shard field hash, accepted duplicate case ID, ignored
changed source, omitted no-empty guard, and accepted bool integers.
After full restoration, final observed run:
    ..................
    ----------------------------------------------------------------------
    Ran 18 tests in 0.019s
    OK

No skipped, expected-failure or unexpected-success cases. Named refusal
evidence includes DUPLICATE_CASE_ID, EMPTY_DISCOVERY, MISSING_DURATION,
MISSING_COLD_START, DURATION_NOT_MEASURED, STALE_SOURCE,
INFEASIBLE_SHARD_COUNT, INCOMPATIBLE_RESOURCE_CLASS,
MISSING_CAPABILITY_EVIDENCE, AMBIGUOUS_EXCLUSIVE_RESOURCE,
PARTIAL_MODULE_SELECTION, FIELD_DIGEST_MISMATCH,
MANIFEST_DIGEST_MISMATCH, MANIFEST_CONTENT_MISMATCH and
DURATION_LEDGER_DIGEST_MISMATCH. Publication rejection tests assert an
empty sender log. The one valid transport control observes exactly one send.

## Limitations

**BLOCKED: FULL_CHECKOUT_GATE_UNAVAILABLE.** No full local checkout of
oguirado/wender-agent was mounted or available in this VM. The exact command
above was executed only in an isolated package overlay of the new production
module and unit test, so its success **does not satisfy** the required
full-checkout, current-bridge/integration revision-bound acceptance gate.
The remote files were read back but could not be tested *as a full checkout*
by the connected GitHub API. PR opening is delivery for collection, not
certification or merge. Target max 64 is a specified ceiling, not an
observed host capacity benchmark.

## ABSENT

External PROTO1_DESIGN source content, host measured timings, physical
capability evidence, real cold-start samples for the project's full test
suite, upstream sibling proto1 duration/capability modules, full-checkout
revision-bound gate, production queue transport execution, and acceptance
by the orchestrator are all **AUSENTE**. No performance, source verification
of unobserved files, or acceptance was invented. No frames, X server,
Docker or network services were used by the offline tests.
