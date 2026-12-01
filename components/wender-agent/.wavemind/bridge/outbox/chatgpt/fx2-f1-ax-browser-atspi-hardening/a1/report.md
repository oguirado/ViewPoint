# F1 collection report: AX, browser, and AT-SPI hardening

Task: `fx2-f1-ax-browser-atspi-hardening`; attempt: `a1`.
Worker: `chatgpt-f`; surface: `chatgpt-mcp`; role: `builder`.
Branch: `bridge/fx2-f1-ax-browser-atspi-hardening/a1`; target: `bridge/integration`.

**Collection status:** F1 implementation and its eight original pins are ready for collection. **Acceptance status: BLOCKED — F2 / F-ACT-05 prerequisite absent.** The executor lacks the required null/absent exact-fingerprint rejection. Both original fingerprint decorators remain in place; their complete diagnostic assertions and valid-fingerprint control are preserved. This report does not certify orchestrator acceptance.

## Source evidence

The GitHub connector resolved `refs/heads/bridge/integration` to [`97a66e90c7b7886fefb9a969189363274b8f1213`](https://github.com/oguirado/wender-agent/tree/97a66e90c7b7886fefb9a969189363274b8f1213) before source reads. The task card and metadata were read first, each with `ref=bridge/integration`:

- `.wavemind/bridge/inbox/chatgpt/fx2-f1-ax-browser-atspi-hardening/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/fx2-f1-ax-browser-atspi-hardening/a1/task.json`

All 24 bound source paths were read in full through `github_fetch_file` with the explicit ref:

- `wender/perceive/ax.py`
- `wender/perceive/browser.py`
- `wender/perceive/atspi.py`
- `wender/act/cdp_executor.py`
- `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md`
- `docs/spec/WA_S2_ACT_CONTRACTS.md`
- `tests/test_jq1_a6_atspi_unknown.py`
- `tests/test_jq1_a6_ax_release.py`
- `tests/test_jq1_a6_escaped_byte_limit.py`
- `tests/test_jq1_a6_match_telemetry.py`
- `tests/test_jq1_a7_fingerprint_gate.py`
- `tests/test_ax.py`
- `tests/test_atspi_tree.py`
- `tests/test_layers.py`
- `tests/test_state_budget.py`
- `tests/test_state_schema.py`
- `tests/test_cdp_executor.py`
- `tests/test_coordinates.py`
- `tests/test_cdp_pipe.py`
- `tests/test_wa1_atspi_pins.py`
- `tests/test_wa1_executor_pins.py`
- `tests/test_vision_adapter.py`
- `tests/test_vision_engine_real.py`
- `tests/test_repo_conventions.py`

`wender/perceive/ax.py` was fetched as base64 so the evidence hash could be calculated from its exact bytes. Its decoded size is 12,452 bytes. Every fetched source file's Git blob identifier was checked against the recursive tree at the observed commit; local materialization recomputed `SHA-1("blob " + byte_length + NUL + contents)` and matched the connector's blob identifier. The source evidence answers below were computed from this verified original snapshot, not the edited file.

To execute the complete gate, 57 additional unchanged support files were read with the same explicit ref and blob-verified. They comprise the remaining `wender/` runtime and package files; `tools/{__init__,anchors,layer_check,reseal,state_budget}.py`; `js/inpage/{extract,viewport}.js`; all three `js/tests/*.test.js` files; `hyperbooks/COMPANION_FORMAT.json` and each of the five books' `book.md`, `mathlinks.jsonl`, and `manifest.json`; `AGENTS.md`, `README.md`, `llms.txt`, and `tests/__init__.py`. These were VM source/dependency copies, not additional repository changes. No dependency was installed or downloaded during testing.

The required connector capabilities were verified in this session before repository writes: explicit-ref `github_fetch_file`, commit-based `github_create_branch`, explicit-branch `github_update_file` / `github_create_file`, and `github_create_pull_request`. Publication is restricted to the assigned branch, one file per contents-API commit. The connector will be used for explicit-branch readback after publication; that confirmation is separate from the VM evidence in this report.

### Source discrepancies and instruction precedence

The task card and metadata embed `cc615f2b9b9c97a40122e3dec7e538d7bcbbc69a`, while the named ref resolved to `97a66e90c7b7886fefb9a969189363274b8f1213`. The prompt requires resolving the ref in this session, so the latter is the source binding. A pre-publication recheck returned the same commit. `AGENTS.md` describes a generic `web/<tool>/<task-id>` external-agent branch convention; the user's exact `bridge/fx2-f1-ax-browser-atspi-hardening/a1` branch rule takes precedence. The older S1 audit describes cut-before-escape and incomplete browser cleanup as observed baseline behavior; the requested correction is documented in the new F1 note without changing either bound audit document.

Source-binding nonce and original prompt line:

```text
PROMPT-ID fx2-f1-ax-browser-atspi-hardening a1 2e441807d8207b24
```

## Evidence answers

E0 — request_index `0`, SHA-256 of exact original `wender/perceive/ax.py` bytes at the observed `bridge/integration` ref:

```text
ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7
```

E1 — request_index `1`, verbatim line 59 without its line terminator:

```text
def normalize_name(raw):
```

## Changes

| Changed file | Reason and resulting behavior |
| --- | --- |
| `wender/perceive/ax.py` | Escapes normalized names before enforcing the serialized UTF-8 cap; preserves codepoints and complete escape tokens, including terminal escaped-backslash pairs. Makes L2's candidate pool identical for the receipt and telemetry while retaining all other matching semantics. Updates the normalization documentation while retaining module metadata, anchors, constants, and executable-reference credit. |
| `wender/perceive/browser.py` | Wraps all work after successful raw-tree acquisition through state construction in a single release `finally`. Preserves the primary exception when cleanup also raises, propagates an actual cleanup-only exception, and retains the helper's `False` best-effort result. |
| `wender/perceive/atspi.py` | Returns unknown `tree=None` for unreadable or negative child counts; only positive counts select rung two. Preserves zero behavior, direct/family lookup, and all existing link metadata. |
| `tests/test_jq1_a6_atspi_unknown.py` | Promotes the two exact passing original pins and adds two metadata/selection regression methods. |
| `tests/test_jq1_a6_ax_release.py` | Promotes the two exact passing original pins and adds seven methods covering later construction faults, decode faults, build order, no-boxes success, dual exceptions, cleanup-only failure, the Boolean release contract, and failed acquisition. |
| `tests/test_jq1_a6_escaped_byte_limit.py` | Promotes the three exact passing original pins and adds three methods covering complete escape tokens, NFC/whitespace/codepoint boundaries, and unchanged attribute serialization. |
| `tests/test_jq1_a6_match_telemetry.py` | Promotes the exact passing original L2 fallback pin and adds two methods preserving other-ordinal pool preference and missing/null-fingerprint diagnostic establishment. |
| `docs/spec/fx2_f1_ax_browser_atspi_note.md` | Documents source citations, executable provenance, byte-bound rationale, compatibility, failure paths, AT-SPI count states, and the F2 prerequisite. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f1-ax-browser-atspi-hardening/a1/report.md` | Records the actual source and VM evidence, changes, and limitations. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f1-ax-browser-atspi-hardening/a1/result.json` | Supplies the requested single-line collection result, copied identifiers and nonce, evidence answers, and complete artifact list with null artifact/content hashes. |

`wender/act/cdp_executor.py` and `tests/test_jq1_a7_fingerprint_gate.py` remain byte-for-byte identical to the original snapshot. The executor is exclusively owned by F2. No future Jules contract file was edited or promoted. No shared protocol, state, inbox, or other worker's outbox was changed.

### Original pin preservation and promotion

All ten named original test method bodies were compared through their AST and are unchanged. Full original assertions passed before removing the eight F1 decorators. The two F2-dependent decorators remain. The preservation check printed:

```text
Original semantic bodies unchanged: 10
Promoted: 8
Retained expected failures: 2
```

The eight promoted methods are:

- `TestJq1A6AtspiUnknown.test_unreadable_childcount_reports_tree_none_unknown`
- `TestJq1A6AtspiUnknown.test_negative_parsed_childcount_not_classified_as_tree_true`
- `TestJq1A6AxRelease.test_page_state_ax_release_on_evaluate_error`
- `TestJq1A6AxRelease.test_page_state_ax_release_on_get_document_error`
- `TestJq1A6EscapedByteLimit.test_defect_normalize_name_cut_before_escape_64_pipes`
- `TestJq1A6EscapedByteLimit.test_defect_normalize_name_cut_before_escape_multibyte_and_pipes`
- `TestJq1A6EscapedByteLimit.test_defect_normalize_name_cut_before_escape_64_backslashes`
- `TestJq1A6MatchTelemetry.test_l2_name_telemetry_fallback_defect_s1_f8`

## Test output observed

All durations in this section are **VM timings**. VM runtime observed: Python `3.12.14`, Node `v24.19.0`. Tests used repository/stdlib dependencies, synthetic raw AX graphs, FakeCDP, mocked AT-SPI and offline Node fixtures. No live browser, display, real D-Bus service, or test network connection was used. No frames were written to disk.

### Exact required gate

The following command ran unchanged in both the verified original snapshot and the patched working copy:

```sh
python3 -m unittest tests.test_jq1_a6_atspi_unknown tests.test_jq1_a6_ax_release tests.test_jq1_a6_escaped_byte_limit tests.test_jq1_a6_match_telemetry tests.test_jq1_a7_fingerprint_gate tests.test_ax tests.test_atspi_tree tests.test_layers tests.test_state_budget tests.test_state_schema tests.test_cdp_executor tests.test_coordinates tests.test_cdp_pipe tests.test_wa1_atspi_pins tests.test_wa1_executor_pins tests.test_vision_adapter tests.test_vision_engine_real tests.test_repo_conventions
```

Original snapshot, VM exit code `0`:

```text
xx..xxxxx..x..xx......................................................................................sssssss.......
----------------------------------------------------------------------
Ran 116 tests in 0.490s

OK (skipped=7, expected failures=10)
```

Patched working copy, VM exit code `0`:

```text
............................xx......................................................................................sssssss.......
----------------------------------------------------------------------
Ran 130 tests in 0.646s

OK (skipped=7, expected failures=2)
```

| Classification | Original snapshot | Patched working copy |
| --- | ---: | ---: |
| Tests run | 116 | 130 |
| Ordinary successes | 99 | 121 |
| Failures | 0 | 0 |
| Errors | 0 | 0 |
| Unexpected successes | 0 | 0 |
| Expected failures | 10 | 2 |
| Skips | 7 | 7 |
| VM unittest time | 0.490 s | 0.646 s |

Expected failures in the patched gate are exactly the two retained fingerprint rejection methods. The seven skipped tests belong to `TestRealVisionEngine`: the observed path `/home/OPERATOR/Documentos/vision-engine` does not exist in the VM. Their skip is not a passing real-engine result. The repository-conventions test ran with its complete module roots, HyperBook files and Node fixtures present.

### F2 fingerprint prerequisite: unchanged original semantic bodies

Each original fingerprint test body was called directly against the F1 working copy, bypassing only the unittest expected-failure classification. A recording factory retained each original FakeCdp instance without changing its behavior. Both negative tests pass their preceding `established=True` diagnostic assertions, then fail to raise the required `ActionError`; the valid-fingerprint control passes. Observed output:

```text
{"test": "test_irreversible_action_refused_when_fp_exact_is_none_override", "status": "FAIL", "detail": "AssertionError: ActionError not raised", "cdp_calls": [["DOM.scrollIntoViewIfNeeded", "DOM.resolveNode", "Runtime.callFunctionOn"]]}
{"test": "test_irreversible_action_refused_when_target_fp_exact_is_null", "status": "FAIL", "detail": "AssertionError: ActionError not raised", "cdp_calls": [["DOM.scrollIntoViewIfNeeded", "DOM.resolveNode", "Runtime.callFunctionOn"]]}
{"test": "test_irreversible_action_succeeds_with_valid_exact_fingerprint", "status": "PASS", "detail": "all original assertions passed", "cdp_calls": [["DOM.scrollIntoViewIfNeeded", "DOM.resolveNode", "Runtime.callFunctionOn"]]}
VM seconds: 0.001182
```

These are **two observed semantic failures**, separately reported from the gate's two expected failures. In each rejection case, three CDP calls occur, so the zero-CDP-call prerequisite is not satisfied. F1 therefore leaves both decorators in place. The original executor and test file were independently compared against the source snapshot and both were unchanged. No L0 downgrade, `ActionError` import into AX, or executor modification was used to imitate a guard.

### Focused verification and retained defect observations

Before the AX correction, direct execution of the four original AX pin bodies observed:

- 64 pipes: `128 not less than or equal to 64`.
- Multibyte plus pipes: `68 not less than or equal to 64`.
- 64 backslashes: `128 not less than or equal to 64`.
- L2 fallback telemetry: `0 != 1`.

After correction, all four passed unchanged. The original two browser and two AT-SPI pin bodies also passed before decorator removal.

Focused AX command:

```sh
python3 -m unittest tests.test_jq1_a6_escaped_byte_limit tests.test_jq1_a6_match_telemetry tests.test_ax
```

```text
.....................
----------------------------------------------------------------------
Ran 21 tests in 0.004s

OK
```

Focused browser/AT-SPI command:

```sh
python3 -m unittest -v tests.test_jq1_a6_atspi_unknown tests.test_jq1_a6_ax_release tests.test_layers tests.test_atspi_tree tests.test_wa1_atspi_pins
```

Observed summary:

```text
Ran 40 tests in 0.023s

OK
```

Each focused run had zero failures, errors, expected failures, unexpected successes, or skips. Their durations are VM observations. Fourteen new regression methods account for the increase from 116 to 130 tests in the exact gate.

## Limitations

**Acceptance remains blocked by F2.** Task `fx2-f2-executor-actor-chromedriver` must integrate the exact-fingerprint guard in its exclusively owned executor. Both original fingerprint rejection pins must then be run against that integrated implementation and satisfy all assertions, including `cdp.calls == []`, before their decorators are removed. The original nominal valid-fingerprint control must continue to pass. A collection PR does not make those requirements satisfied.

The corrected name cap intentionally changes serialized names that previously exceeded the post-escape 64-byte limit; affected canonical hashes and identifiers can consequently change. Short names whose escaped form fits the bound remain compatible. Existing attribute serialization semantics, including the separately documented delimiter ambiguity, are preserved.

Ordinary release transport failures still return `False` under the helper's existing contract. The browser promises one release attempt after successful acquisition; it does not claim successful remote disable when the helper returns `False`. Failed raw-tree acquisition remains outside that successful-acquisition lifetime.

The seven real-vision-engine tests were skipped because the external checkout is absent. Live service behavior and target-machine performance were not tested. No acceptance is inferred for separately owned future Jules contracts, and the exact gate's zero exit status must be read alongside its expected-failure and skip counts.

## ABSENT

- Integrated F2 null/absent exact-fingerprint guard in the bound source.
- Passing original fingerprint rejection bodies with zero CDP calls.
- Execution of the seven skipped tests against the external vision-engine checkout.
- Independent execution of the OpenFresnel files credited by the existing AX and AT-SPI module docstrings.
- Executable future Jules contract files for `fx2-f1-j4-ax-normalize-and-match-props` and `fx2-f1-j5-browser-atspi-cleanup-contracts` in the observed source snapshot, and acceptance results for those separate owners.
- Orchestrator acceptance.

