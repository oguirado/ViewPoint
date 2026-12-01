# os-f-diff-oracle-grid / a1

## Source evidence

PROMPT-ID os-f-diff-oracle-grid a1 489d4db19cab81af

Repository: `oguirado/OpenSuperficies`. Surface: `chatgpt-mcp`. Role: `builder`.
Requested source ref: `bridge/integration`.
Observed source commit: `cdc8fd910cc2ca766779b629afb99cd85f8946d0`.
Task branch: `bridge/os-f-diff-oracle-grid/a1`.

Before any GitHub write, this session verified that the installed GitHub connector exposes explicit-ref file reads, branch creation from a commit, explicit-branch per-file creates/updates, and pull-request creation with explicit head and base. The source ref was resolved through the GitHub ref endpoint before file reads. Branch creation used that exact commit, and a subsequent explicit branch-ref read confirmed the same starting commit.

The task card and metadata were read first with explicit ref `bridge/integration`:

- `.wavemind/bridge/inbox/chatgpt/os-f-diff-oracle-grid/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/os-f-diff-oracle-grid/a1/task.json`

All five bound files below were read using `github_fetch_file` with explicit ref `bridge/integration`. Both task files and all bound files were then read at explicit commit `cdc8fd910cc2ca766779b629afb99cd85f8946d0`; contents and Git blob SHAs matched the initial reads.

| Bound file | Observed Git blob SHA |
| --- | --- |
| `bench/oracle/labels_oracle.py` | `8e4e5830d982a52bc18dce9318af91c3fa2516ab` |
| `bench/oracle/label_schema.json` | `202f07926cc5c411c697a30a20372d215737e9b9` |
| `bench/oracle/tests/test_labels_oracle.py` | `de155fa26f6f0b7236682e7ebdcf4edc4f98d51a` |
| `bench/oracle/tests/fixtures/oracle_samples_wl1s.json` | `ab1e5368fb2046f8f27e37fbf29ddb2e2de88a4c` |
| `bench/oracle/tests/fixtures/oracle_samples_wl4.json` | `ef66d0b618b3f143607bf93cfa5cbcffec9da21d` |

For local execution, unchanged import dependencies `bench/wl/labels_v2.py` and `bench/wl/recorder.py` were also read at the explicit source ref and checked against the resolved commit. The empty `bench/oracle/__init__.py` and `bench/oracle/tests/__init__.py` were read at the explicit resolved commit. All nine staged source/dependency files were byte-checked against their fetched content and Git blob hashes; they remained unchanged after testing.

**Source discrepancy:** the task card and metadata name source commit `03478cf860fca63317dbfcb9534b863c8baeba55`, while the live ref resolved to `cdc8fd910cc2ca766779b629afb99cd85f8946d0`. The current user prompt requires resolving the live ref and creating the branch from the observed commit, so that rule was followed. No inbox file was changed.

## Evidence answers

### E0 (request_index 0)

Exact-byte SHA-256 of `bench/oracle/labels_oracle.py` at `bridge/integration`:

```text
10734ecec46bf4baf09de7f56fbf145e036963b9d7fc8493326396cc94fd863a
```

The file was additionally read as base64 through the connector, decoded to 13860 bytes, and hashed with Python standard-library `hashlib.sha256`. The decoded bytes matched the UTF-8 read and reproduced Git blob SHA `8e4e5830d982a52bc18dce9318af91c3fa2516ab`.

### E1 (request_index 1)

Verbatim line 50, excluding its line terminator:

```text
def morton(tx, ty):
```

The line was extracted from the same decoded byte sequence. Neither answer was inferred from memory.

## Changes

Only the following three repository paths are added, with one explicit-branch commit per file:

1. `bench/oracle/tests/test_diff_grid_reference.py`: six additional unittest methods. The reference independently selects the smallest permitted power-of-two tile using literal definition constants and integer ceiling division; interleaves Morton bits in a loop; sorts every cell to obtain dense ranks; visits every grid tile using the quoted strict EXT intersection rule; checks straddle edges against enumerated grid lines; and clips by enumerating covered integer pixel positions on each viewport axis. Expected geometry never calls production geometry helpers.
2. `.wavemind/bridge/outbox/chatgpt/os-f-diff-oracle-grid/a1/report.md`: this source, change, test-output, and limitation record.
3. `.wavemind/bridge/outbox/chatgpt/os-f-diff-oracle-grid/a1/result.json`: the exact requested result skeleton, identifiers, nonce, evidence answers, and all three artifact paths; every `sha256` field remains null. Serialization is one JSON line without a trailing newline.

Geometry coverage includes 1920x1080 -> (32, 60, 34) and 3840x2160 -> (64, 60, 34), all 2,040 cells at each resolution, and 200 rectangles from a private `random.Random(20261018)` plus 31 explicit boundary rectangles at each resolution. Each rectangle is compared for `rect_tiles`, `straddle`, and `clip_rect`. Cases include screen-edge contact and crossing, tile-edge contact and crossing, empty/reversed dimensions, fully outside rectangles, and the final grid row's padding below the viewport. Pure `int` rank checks reject booleans; complete reference-map and permutation checks distinguish dense ranks from sparse codes. Tile (0, 32) provides an explicit witness: dense rank 1920 versus sparse code 2048.

The fixture checks reuse the existing module's `fx()` and `D()` entry points for both specified JSON fixtures. Every emitted label is passed through `validate_label` and checked against independent tile/straddle/clipping results. A separate test validates every label against the actual JSON schema when `jsonschema` imports. MOVED expectations are derived from fixture data: scroll vectors equal the negative scroll-coordinate delta in both axes; WL4 window vectors equal the element-position delta under the same previous-content translation convention. The existing TestCase classes are not imported into this module, so their tests are not duplicated.

The new test file was committed as `d6f11728dd50c8c57c66b7c9669f278572b2ba0a`, read back using explicit ref `bridge/os-f-diff-oracle-grid/a1`, and compared with the tested content; the comparison matched.

## Test output observed

Required command, both modules in one Python process:

```sh
python3 -B -m unittest bench.oracle.tests.test_diff_grid_reference bench.oracle.tests.test_labels_oracle
```

Observed rc: **0**. Python: **3.12.14**. Result: **37 tests, OK, 1 skipped**. The six new test methods and 31 existing test methods were collected once each. The single skip is the optional JSON Schema part because this Python environment cannot import `jsonschema`.

The following is the full captured VM output. Any duration displayed in this block is a **VM timing**, not a production benchmark:

```text
...SKIP: jsonschema is not importable (No module named 'jsonschema'); skipping only JSON Schema validation
s..../workspace/scratch/71fcd0829305/bench/oracle/tests/test_labels_oracle.py:306: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmp8enbwhbs/o.jsonl' mode='r' encoding='UTF-8'>
  self.assertEqual([json.loads(x)["event_id"] for x in open(p)], list(range(len(labs))))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
.../workspace/scratch/71fcd0829305/bench/oracle/tests/test_labels_oracle.py:267: ResourceWarning: unclosed file <_io.TextIOWrapper name='/workspace/scratch/71fcd0829305/bench/oracle/label_schema.json' mode='r' encoding='UTF-8'>
  sch = json.load(open(os.path.join(os.path.dirname(HERE), "label_schema.json")))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
........../workspace/scratch/71fcd0829305/bench/oracle/tests/test_labels_oracle.py:252: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpp5fmidct/s.json' mode='w' encoding='UTF-8'>
  json.dump({"samples": [row(1, 1000000, focus="f1"), row(2, 1016666, focus="f1")],
ResourceWarning: Enable tracemalloc to get the object allocation traceback
/workspace/scratch/71fcd0829305/bench/oracle/tests/test_labels_oracle.py:256: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpp5fmidct/l.jsonl' mode='r' encoding='UTF-8'>
  labs = [json.loads(x) for x in open(op)]
ResourceWarning: Enable tracemalloc to get the object allocation traceback
/workspace/scratch/71fcd0829305/bench/oracle/tests/test_labels_oracle.py:261: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpp5fmidct/s.json' mode='w' encoding='UTF-8'>
  json.dump({"samples": [row(1, 1000000)], "ops": [{"op": "move", "t_us": 1010000}]}, open(sp, "w"))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
E_SCHEMA: move op needs integer x/y when --cursor-px is set
................
----------------------------------------------------------------------
Ran 37 tests in 0.397s

OK (skipped=1)
```

No test failures were observed. The unclosed-file ResourceWarnings originate in the unchanged existing test module. The `E_SCHEMA` diagnostic is emitted by its expected malformed-cursor CLI test, which checks return code 2. These outputs are preserved rather than suppressed.

An initial local `rg --files` inventory returned rc 1 because there were no matching files in the empty workspace; this was a search result, not a test failure.

Auxiliary checks: exact-byte evidence extraction and Git blob verification returned rc 0; source/dependency staging verification returned rc 0; post-test equality checks for all nine unchanged baseline files returned rc 0. A read-only independent review of the new file found no actionable issues.

## Limitations

- JSON Schema validation was not executed in this VM: `jsonschema` was not importable. Only that test was skipped, with an explicit message; geometry, built-in label validation, and MOVED checks all ran. No dependency installation was attempted.
- The requested live source ref had advanced beyond the commit recorded in the task metadata. All implementation and execution used the actually observed live-ref content, then verified the corresponding resolved commit.
- The test run used local copies of source/fixtures fetched through the connector. It used no network, browser, CDP, display server, container, or frame capture. The unchanged existing tests created their own temporary text JSON/JSONL files; no frames or screenshots were written.
- A passing VM run and a pull request are evidence for collection. Orchestrator acceptance and integration are not certified here.

Open questions: none requiring a scope or implementation decision. An environment with importable `jsonschema` will execute the included schema test automatically.

## ABSENT

- Runtime evidence of JSON Schema validation in this VM is ABSENT because the optional package could not be imported.
- Orchestrator acceptance is ABSENT and remains the orchestrator's responsibility.
- Neither E0 nor E1 is ABSENT; both were computed from the bound source bytes read in this session.
