# JQ1 A6 perception primitives — builder report

## Source evidence

Prompt binding: `PROMPT-ID jq1-a6-perceive-primitives a1 70ac916c3cbe5f42`.

Repository: `oguirado/wender-agent`. Requested ref: `bridge/integration`. The GitHub connector resolved that ref to commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` before and after the nine bound source reads. The task card and metadata were read first, each with the explicit ref. All bound source files were then fetched with the explicit ref and `encoding=base64`, decoded without newline conversion, and staged as a VM source mirror.

The task card and `task.json.observed_source_commit` record the earlier commit `dad032737507cb59dab9504ba34af8be80e29509`. The attached prompt requires the live explicit ref, so this work uses the observed `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` commit and records the metadata discrepancy. The existing S1 document describes a still earlier review at `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9` (`docs/spec/WA_S1_PERCEIVE_CONTRACTS.md:5`); its claims about other files were treated as historical secondary evidence.

The connector exposed explicit-ref file reads, branch creation from a commit, explicit-branch per-file creation/update, and pull-request creation before the first repository write. The branch `bridge/jq1-a6-perceive-primitives/a1` was created from `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`; a subsequent ref read confirmed that exact initial head.

### Bound files actually read

The following Git blob IDs came from the explicit-ref connector responses:

| Bound path | Observed Git blob SHA |
|---|---|
| `wender/perceive/ax.py` | `5242a502ef59ec154b780aded124fcb5732d361d` |
| `wender/perceive/browser.py` | `bb17bba78a788417ac17347f08b3e7ab3c14ab19` |
| `wender/learn/chrome_driver.py` | `0024828ee6f97345714ccdda3e2a1233ae3cb864` |
| `wender/learn/explore.py` | `b8f972656771cd45509ede7c77159551e9362aeb` |
| `wender/learn/replay.py` | `331ff440a9e0477230c9b288a543251b7c4f9cd6` |
| `wender/state/schema.py` | `810bd9821ee1a0c02a511d710b15a547e4def340` |
| `docs/spec/KNOWN_ISSUES_P1_WEB.md` | `dcbb2fcd2ab06b258c8397765ded0854ddefcbc8` |
| `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md` | `277e1c504846dfd9b1c3f66a433e3572a4e379f5` |
| `tests/test_known_issues_p1_web.py` | `08a1b70196e0923f2585336ecf70d2699843f5b5` |

The `wender/perceive` directory was also read with `ref=bridge/integration`. Its entries did not contain `wait.py`, `text.py`, or `stopstate.py`. The existing known-issue tests separately name those missing primitives (`tests/test_known_issues_p1_web.py:16-18`, `tests/test_known_issues_p1_web.py:25-31`).

For runnable VM imports, the unchanged `wender/__init__.py`, `wender/perceive/__init__.py`, `wender/state/__init__.py`, and empty `tests/__init__.py` were additionally fetched with an explicit source ref. These are support copies, not changed deliverables. The VM is a source mirror containing the bound and support files, not a full repository checkout.

## Evidence answers

**E0 — request_index 0.** SHA-256 of the exact decoded bytes of `wender/perceive/ax.py` at the observed `bridge/integration` snapshot:

`ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7`

The file is 12,452 bytes. Computing its Git blob hash with the Git `blob <length>\0` prefix produced `5242a502ef59ec154b780aded124fcb5732d361d`, matching the connector's blob SHA.

**E1 — request_index 1.** Verbatim line 59, without its line terminator:

`def normalize_name(raw):`

Both evidence answers were independently recomputed from the same byte-exact VM source copy.

## Changes

Exactly four deliverable paths are assigned to this branch:

| Path | Change and purpose |
|---|---|
| `tests/test_jq1_a6_perceive_primitives.py` | Complete executable proposed references for `wait_done`, `extract`, and `detect`; raw-tree helpers; a guarded-driver reference; 52 ordinary contract tests and three method-local production expected failures. |
| `docs/spec/jq1_a6_perceive_primitives.md` | Complete proposed module specifications, exact input/output schemas, algorithms and fixture recipes, current-source citations, integration requirements for ChromeDriver/explore/replay, and explicit AUSENTE entries. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a6-perceive-primitives/a1/result.json` | One JSON line without a trailing newline, exact required identifiers and schema keys, `mode=mcp`, the observed source commit and nonce, both evidence answers, and all four artifact paths with null hashes. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a6-perceive-primitives/a1/report.md` | Source binding, evidence answers, change inventory, observed VM outputs, review findings and limitations. |

The waiter uses the injected integer-millisecond clock and sleep, bounded poll counts, complete raw-payload equality in reconstructed AX order, and declarative role/name rules. The ChatGPT profile requires absence of `Detener`, a qualifying copy control after the entire latest assistant heading subtree within its owning article, and the configured consecutive quiet run. Stable observations without positive adapter evidence return `stable_unconfirmed` with `done=false`; unmet configured predicates end in `timeout`.

The extractor traverses articles and ignored wrappers, keeps each retained StaticText node once, suppresses its InlineTextBox descendants, preserves distinct repeated Yes nodes and block/code order, and strips only configured terminal blocks. Its `clean`, `ambiguous_boundary`, and `incomplete_tree` statuses remain independent of completion.

The detector uses supplied URL, frame-document URLs, main-document response headers and AX observations. All required wall positives and negative controls are ordinary tests. STOP evidence contains stable reasons, integer confidence and minimal matched signals. A mocked integration path latches STOP before the existing evaluation-bearing `browser.page_state` call and rejects later observation, candidate, action and reset requests. A connected negative control proves that downstream observation is reached when appropriate. Malformed AX without independent wall evidence raises before downstream work.

## Test output observed

Every listed test invocation used the requested command:

```text
python3 -m unittest tests.test_jq1_a6_perceive_primitives
```

VM working directory: `/workspace/scratch/736ce13dced1/jq1-a6-vm`.

| Observed invocation | Tests | VM unittest duration | Exit and result |
|---|---:|---:|---|
| Initial implementation | 46 | 0.026 s | 0; OK, expected failures=3 |
| Mutable-reader, clock, import-error and connected-spy additions | 50 | 0.023 s | 0; OK, expected failures=3 |
| Anchor-subtree, code-whitespace and malformed-raw corrections | 54 | 0.020 s | 0; OK, expected failures=3 |
| Final incomplete-AX integration guard | 55 | 0.019 s | 0; OK, expected failures=3 |
| Root verification of the frozen final test file | 55 | 0.028 s | 0; OK, expected failures=3 |

The first four invocations were run and reported by the implementation worker in the shared VM; the fifth was run directly by the root worker. These are **VM** durations, not real-site latency measurements.

Final required-command output, verbatim:

```text
.xxx...................................................
----------------------------------------------------------------------
Ran 55 tests in 0.028s

OK (expected failures=3)
```

There were 52 normal tests, three expected failures and zero skips in the final suite. The three expected failures import the absent production waiter, extractor and STOP detector inside their individual methods. A separate normal test ensures a missing transitive dependency cannot be mistaken for the expected missing primitive. No failing unittest invocation was observed.

### Adversarial review results retained

Independent in-memory probes found defects in the initial reference even though the initial unit suite passed. The observed results and resolutions are retained here:

| Probe | Initial observed result | Result after correction |
|---|---|---|
| Only copy control nested inside the assistant heading, with no copy after that heading subtree; two permitted polls | `{'done': True, 'polls': 2, 'completion_status': 'confirmed_by_adapter'}` | `{'done': False, 'polls': 2, 'completion_status': 'timeout'}` |
| The same nested-copy boundary passed to extraction | `{'text': '', 'extraction_status': 'clean'}` | `{'text': '', 'extraction_status': 'ambiguous_boundary'}` |
| Malformed raw AX `[None]` plus a recognized Google sorry URL | `TypeError: argument of type 'NoneType' is not iterable` | `{'is_stop': True, 'reason': 'google_sorry', 'confidence': 100, 'evidence': [{'kind': 'url', 'value': 'https://www.google.com/sorry/index'}]}` |

Both completion and extraction now exclude descendants of the selected anchor from eligible following controls. Raw-list dispatch now validates through the tree helper, allowing independent URL/header evidence to survive malformed AX. Static review also identified that a final global text `strip()` would remove leading indentation from a code-only answer; it was removed and a focused code-whitespace regression was added. The three original probes were rerun after correction and produced the final results above.

An initial VM setup command that attempted to stage all fetched sources in one process argument was rejected with `exec-server rejected request (-32603): Argument list too long (os error 7)`. The process did not start. Staging the same decoded source bytes in two smaller batches succeeded. This setup issue occurred before test execution.

## Limitations

The three production modules remain absent. Executable proposals live entirely inside the allowed test module. ChromeDriver, exploration, replay, STATE schema, existing tests, inboxes and shared protocol/state files are unchanged by the deliverables.

The final gate verifies offline references against the source mirror. It is not a full repository test run, browser integration test, or provider acceptance test. Fixtures are stdlib-only, in memory, with fake CDP and mocked transports; no browser process, network, display, GPU, external service or frame file is used.

The current source still discards article interiors in `ax.prune` (`wender/perceive/ax.py:137-149`), evaluates page JavaScript in `browser.page_state` (`wender/perceive/browser.py:48-51`), retries actions in ChromeDriver (`wender/learn/chrome_driver.py:136-138`), and lacks typed STOP integration in exploration/replay. The document identifies the required future insertion points; the reference harness does not change their existing behavior.

Reference selector names and recognized challenge signals have bounded coverage. A missing owning article produces abstention. Raw node/property churn can delay quiet confirmation. Synchronous reader calls need their own transport deadline; `max_polls` cannot preempt a blocked reader. Frame-document URLs and AX cues require coherent caller-supplied observations; the reference does not establish frame-by-frame provenance or live-site calibration.

The collection pull request and ready signal are collection evidence. The orchestrator runs its own gate and decides acceptance.

## ABSENT

- **AUSENTE:** production implementations of `wender.perceive.wait.wait_done`, `wender.perceive.text.extract`, and `wender.perceive.stopstate.detect`.
- **AUSENTE:** a defined expansion or separate acceptance protocol for the task label `C4` in the bound material.
- **AUSENTE:** production snapshot-generation correlation, no-JavaScript metadata collection, latched STOP results in the current driver/loops, and completed-answer checkpoint/admission behavior.
- **AUSENTE:** live provider coverage, empirical confidence calibration, real-site timing, and orchestrator acceptance.
- Evidence requests E0 and E1 were established; neither required an ABSENT fallback.

