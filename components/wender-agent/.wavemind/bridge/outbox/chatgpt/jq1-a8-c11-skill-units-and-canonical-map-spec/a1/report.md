# C7/C-11 skill units and canonical map: builder report

Task: `jq1-a8-c11-skill-units-and-canonical-map-spec`; attempt: `a1`; worker: `chatgpt-f`; role: `builder`; surface: `chatgpt-mcp`.

PROMPT-ID jq1-a8-c11-skill-units-and-canonical-map-spec a1 d22e5815e80b6190

## Source evidence

Repository: `oguirado/wender-agent`. Requested ref: `bridge/integration`. The GitHub connector resolved the ref to `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` before source-file reads or any repository write. The branch `bridge/jq1-a8-c11-skill-units-and-canonical-map-spec/a1` was created using that exact commit SHA.

First read both task files at the explicit requested ref:

- `.wavemind/bridge/inbox/chatgpt/jq1-a8-c11-skill-units-and-canonical-map-spec/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/jq1-a8-c11-skill-units-and-canonical-map-spec/a1/task.json`

Then read all seven bound sources at explicit `bridge/integration`. Each file was also fetched at the observed commit; all seven Git blob SHAs matched:

| Bound source | Observed Git blob SHA |
|---|---|
| `wender/remember/program_map.py` | `6d6e535652f8f5e500c9989bed3398a72494bd49` |
| `wender/remember/skills.py` | `4f4ac75894e782fe42b938dad962f44dd441d356` |
| `wender/remember/store.py` | `d78fd40c653e6c3e05d7a0aa7f0917cedf63e88e` |
| `wender/learn/replay.py` | `331ff440a9e0477230c9b288a543251b7c4f9cd6` |
| `wender/state/schema.py` | `810bd9821ee1a0c02a511d710b15a547e4def340` |
| `docs/spec/WA_S3_REMEMBER_CONTRACTS.md` | `09f801d3152ec20aad2b041f11159ec791fe86a5` |
| `docs/spec/WA_S4_LEARN_CONTRACTS.md` | `edb7119aa8dda340027d6da1f5aed6525a802eb5` |

The task card and metadata name an earlier source commit, `70360d6fb0b1d8ae47ca0740b35c63092c909a44`. This conflicts with treating that value as the currently observed ref: the controlling prompt explicitly requests resolving and reading `bridge/integration`. The observed ref and matching commit-specific source reads govern this work. The older value is recorded rather than claimed as observed. The bound S3/S4 documents self-bind to `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9`; their earlier persistence/replay absence statements are scoped carefully in the new analysis, because the bound Store and replay implementations now exist.

For E0, fetched `wender/remember/program_map.py` as base64 at explicit `bridge/integration`, decoded its exact 1,831 bytes, checked equality with its UTF-8 response, and verified the Git blob SHA using the Git blob header plus bytes. Python stdlib `hashlib.sha256` computed the requested digest from those exact bytes. E1 was read directly from the eleventh source line without the terminator.

The only additional repository fixture fetched was the existing empty `tests/__init__.py`, at explicit `bridge/integration`, Git blob `e69de29bb2d1d6434b8b29ae775ad8c2e48c5391`. It was copied unchanged into the local source mirror to run the requested module command. No default-branch read, browser, repository clone via another surface, or production edit was used.

Before any repository write, this session verified connector exposure of file reads with explicit refs, branch creation from a commit/ref, per-file creation/update with an explicit branch, and pull-request creation. The first two permitted artifacts have confirmed per-file commits and exact content readbacks from the writer branch:

| Artifact | Confirmed commit | Readback Git blob SHA | Verification |
|---|---|---|---|
| `docs/spec/jq1_a8_c11_skill_units_and_canonical_map_spec.md` | `02115c11fb31da1a1be1c054806426215f9f1a3e` | `7c8ee26c7a6732561fc7101119e6159c7eae796a` | Exact match |
| `tests/test_jq1_a8_c11_skill_units_and_canonical_map_spec.py` | `26933c9ccca503dc16af1a5e1d38119c6e2336b9` | `d0108fd7a6c33fce8635155b925596585bf77057` | Exact match |

This report records those confirmations before its own outbox commit. The outbox files are verified separately after their writes and before opening the collection pull request.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact bytes of `wender/remember/program_map.py` at `bridge/integration`:

`50afaa71076ce3999cc80ea61701b0cb08fd92b55cc37dff7ac5183ddd75802e`

### E1 — request_index 1

Verbatim line 11 of that file, without the line terminator:

```text
def state_key(screen_fp, ax_stable_sha):
```

## Changes

Exactly four repository paths belong to this change, each using a separate per-file commit on `bridge/jq1-a8-c11-skill-units-and-canonical-map-spec/a1`:

| Path | Purpose |
|---|---|
| `docs/spec/jq1_a8_c11_skill_units_and_canonical_map_spec.md` | C7 analysis with all eleven mandatory source coordinates; CURRENT/ABSENT/TARGET distinctions; C-11 schema, promotion thresholds, version policy, strict Unicode Markdown, typed state keys, canonical edge identity/ordering, ownership, float-key rejection, illustrative code and integration limits. |
| `tests/test_jq1_a8_c11_skill_units_and_canonical_map_spec.py` | All runnable TARGET reference code plus 45 stdlib-only unit tests and document/source pins. No new runtime module and no production behavior comparisons. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a8-c11-skill-units-and-canonical-map-spec/a1/report.md` | This source-evidence, changes, observed-test-output and limitations report. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a8-c11-skill-units-and-canonical-map-spec/a1/result.json` | One-line bridge-result-v1 manifest with unchanged identifiers, the complete prompt-id line and nonce, observed commit, both evidence answers and all four artifact paths. Every sha256 field is null, as requested. |

The proposed numeric gate is literally `support_n >= 3` and `min_err >= 0`, with verified evidence claims. The operational meaning of `min_err` is ABSENT; no upper cutoff or calibrated quality claim is invented. Versions start at one and increase by exactly one in the reference, while invalid/missing previous versions and stale/skipped candidate versions are explicitly rejected. Optional replay evidence is retained.

Canonical state keys preserve exact None/Boolean/integer/string identity and component boundaries. Edge deduplication includes all four fields through canonical JSON; sorting includes changed, and public reference boundaries return defensive copies. Floats and nonstring JSON keys are rejected recursively. Strict Markdown renders only nonpixel metadata of the target schema and rejects malformed or noncanonical inputs.

## Test output observed

Environment observed: **Python 3.12.14**. Working directory for the required command: `/workspace/scratch/1385eff93b97/wender-agent`, the repository-root layout populated with the connector-fetched bound sources and unchanged existing test-package initializer. The test module uses only stdlib and in-memory behavior fixtures; the document/source pin tests read the bound text files. No production Store or replay function is executed.

The exact command was:

```bash
python3 -m unittest tests.test_jq1_a8_c11_skill_units_and_canonical_map_spec
```

### First run — exit 1, retained

All reference behavior checks passed. One document token pin failed because the typed identity table used “Boolean false” rather than the explicit Python spelling `False`. The table was corrected to `Boolean False` with `False` formatted as code. Review also identified and closed two small coverage gaps: literal string-zero state identities and fixed-multiset observation permutations. No reference test was marked expected failure or skipped.

Raw observed output follows. The unittest elapsed value is **VM** timing.

~~~~text
.................F..........................
======================================================================
FAIL: test_document_has_substantive_required_sections (tests.test_jq1_a8_c11_skill_units_and_canonical_map_spec.DocumentPinningTests.test_document_has_substantive_required_sections) (section='Typed state identity')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/1385eff93b97/wender-agent/tests/test_jq1_a8_c11_skill_units_and_canonical_map_spec.py", line 1059, in test_document_has_substantive_required_sections
    self.assertIn(token, sections[heading])
AssertionError: 'False' not found in '\n**TARGET:** `state_key(screen_fp, ax_stable_sha)` accepts only exact `None`, Boolean, integer or Unicode-scalar string components. Each component is encoded as `[tag, value]`, using `none`, `bool`, `int` and `str` tags. The resulting key is canonical JSON for:\n\n```python\n["wender.state-key/target-v1", [screen_tag, screen_fp], [ax_tag, ax_stable_sha]]\n```\n\nThe prefix binds the proposed representation version. Typed JSON values and the two array positions preserve type, value and component boundaries. Under this accepted domain, equality of encoded keys implies equality of both original typed components. No delimiter escaping heuristic, truthiness fallback, string coercion or lossy normalization is involved. This is injectivity of an encoding; it does not prove that an upstream screen fingerprint or AX hash uniquely identifies a real application state.\n\nExamples below hold the AX component at string `"x"`:\n\n| Screen component | Exact TARGET key |\n|---|---|\n| `None` | `["wender.state-key/target-v1",["none",null],["str","x"]]` |\n| Empty string | `["wender.state-key/target-v1",["str",""],["str","x"]]` |\n| Hyphen | `["wender.state-key/target-v1",["str","-"],["str","x"]]` |\n| Integer zero | `["wender.state-key/target-v1",["int",0],["str","x"]]` |\n| Boolean false | `["wender.state-key/target-v1",["bool",false],["str","x"]]` |\n\nThe pair `("a:b", "c")` encodes as `["wender.state-key/target-v1",["str","a:b"],["str","c"]]`; `("a", "b:c")` encodes as `["wender.state-key/target-v1",["str","a"],["str","b:c"]]`. Tests exercise ambiguity candidates in both component positions, including integer/string zero, Boolean/integer identities and colon-containing values. Lists, dictionaries, tuples, float components and custom subclasses are rejected.\n\nTARGET `observe` stores the original typed scalar fields with `seen=1` on the first observation, increments the same node on exact repeated observation and returns the typed key. Equal observation multisets therefore yield equal node snapshots regardless of insertion order. The count still depends on the number of observations; history independence never means ignoring actual evidence counts. Conversion of CURRENT sentinel keys to this encoding is ABSENT and cannot reconstruct identities already lost to collisions (`wender/remember/program_map.py:12`, `wender/remember/program_map.py:22-26`).\n'

----------------------------------------------------------------------
Ran 44 tests in 0.052s

FAILED (failures=1)
~~~~

### Final run — exit 0

All **45 tests passed**. The suite includes 48 promotion combinations, 19 literal state-key examples, the 64-pair typed identity grid, 120 edge insertion permutations, 24 observation index permutations, exact JSON/Markdown expectations, invalid-version and malformed-input cases, deep alias-mutation checks, recursive float-key rejection, and exact source-coordinate/document pins. Expected results are concrete literals and fixed records, supplemented by roundtrip/permutation properties; no expected-value helper duplicates the reference implementation.

Raw observed output follows. The unittest elapsed value is **VM** timing.

~~~~text
.............................................
----------------------------------------------------------------------
Ran 45 tests in 0.054s

OK
~~~~

### Illustrative specification example — exit 0

The complete Python usage example in the specification was extracted and executed against the reference functions. Observed output:

```text
Illustrative specification example: PASS (version 1/2, Unicode Markdown roundtrip, typed identity, defensive copy).
```

The committed specification and test module were read back from the explicit writer branch and matched the exact prepared files. No broader production test run or orchestrator acceptance result is claimed.

## Limitations

- This is a specification and executable reference, not a production migration. Production defects D-A8-01 through D-A8-06 remain cited analysis. There are no production comparisons, expected failures or skips in the test suite.
- The local gate ran against a source mirror of the seven bound files plus the existing empty test initializer, not a full repository checkout. The reference requires no unbound runtime modules. Repository-wide tests, platform integrations and application replay were not run.
- The Markdown boundary checks structure, UTF-8, reserved keys and binary types. It cannot prove that arbitrary allowed text never conceals encoded pixels; trusted nonpixel provenance remains a separate producer obligation.
- A typed encoding cannot make an upstream fingerprint collision-free. No legacy key migration, concurrent version allocator, recovery executor or durable target store is supplied.
- The final unittest elapsed line is VM-only evidence. No production latency, cost, throughput or model-identity claims are made.
- Source coordinates pin the observed snapshot; a future source edit can require an explicit citation update.
- The collection pull request targets `bridge/integration`. This report does not certify acceptance, merge the change or claim production defects have been repaired.

## ABSENT

- Implemented production C-11 fields/promotion and a deterministic Markdown importer/exporter for that target.
- Operational `min_err` semantics, units, calibration and any stronger error threshold.
- Independent receipt counting and evidence verification underlying a supplied `support_n`; reconciliation with optional replay `runs`.
- Automatic evidence.version initialization/increment in the bound production replay; a production policy for invalid first/legacy versions.
- Production typed state keys, total edge ordering including changed, canonical Boolean/integer edge identity, defensive-copy ownership and complete float-key validation.
- Production adapters for the proposed closed record/checkpoint/recovery shapes, collision-aware legacy migration and concurrency.
- Present behavior of unbound pipeline modules, full repository test results, GitHub CI results and orchestrator acceptance.

The source reads, evidence answers, local gate result and the first two artifact writes/readbacks are observed. Acceptance remains the orchestrator's responsibility.
