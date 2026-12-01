# F1: AX name bounds, match telemetry, and perception cleanup

Task: `fx2-f1-ax-browser-atspi-hardening`, attempt `a1`.
Writer branch: `bridge/fx2-f1-ax-browser-atspi-hardening/a1`.

The F1 changes are ready for collection. **Acceptance is blocked on F2 / F-ACT-05:** the observed executor does not reject a null exact fingerprint before CDP dispatch. The two original fingerprint rejection pins retain `unittest.expectedFailure`; their established-match diagnostics and valid-fingerprint control remain unchanged.

## Source binding and executable reference

The GitHub connector resolved `bridge/integration` to commit [`97a66e90c7b7886fefb9a969189363274b8f1213`](https://github.com/oguirado/wender-agent/tree/97a66e90c7b7886fefb9a969189363274b8f1213). All bound files were read with `ref=bridge/integration`; their returned Git blob identifiers were checked against the tree at that commit. The task card and metadata embed the older commit `cc615f2b9b9c97a40122e3dec7e538d7bcbbc69a`; this work follows the prompt's instruction to resolve and read the named branch in this session.

These source citations identify the original behavior on the resolved integration branch:

| Area | Bound source |
| --- | --- |
| Name normalization and byte limit | [ax.py, lines 58–68](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/wender/perceive/ax.py#L58-L68) |
| Release helper contract | [ax.py, lines 94–100](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/wender/perceive/ax.py#L94-L100) |
| Match ladder and L2 fallback | [ax.py, lines 245–295](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/wender/perceive/ax.py#L245-L295) |
| Browser acquisition and construction | [browser.py, lines 44–58](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/wender/perceive/browser.py#L44-L58) |
| AT-SPI linking and child-count summary | [atspi.py, lines 107–123](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/wender/perceive/atspi.py#L107-L123) |
| S1 findings and existing diagnostic contracts | [WA_S1_PERCEIVE_CONTRACTS.md](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/docs/spec/WA_S1_PERCEIVE_CONTRACTS.md#L314-L321) |
| Cross-area fingerprint prerequisite | [WA_S2_ACT_CONTRACTS.md, F-ACT-05](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/docs/spec/WA_S2_ACT_CONTRACTS.md#L149) |

The AX executable-reference credit remains `/home/OPERATOR/Documentos/OpenFresnel/companions/browser/ax.py`, including the canonical form, fingerprints, and matching ladder described in the [existing module provenance](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/wender/perceive/ax.py#L4-L8). AT-SPI retains its credit to `/home/OPERATOR/Documentos/OpenFresnel/companions/superficies/atspi.py`. Those external files were not available for independent execution. The AX module now explicitly identifies the serialized-name bound as a deliberate departure from the reference normalization order. Module metadata, version constants, and existing anchors are preserved.

## Serialized-name contract

`normalize_name` applies this sequence:

1. Preserve the existing falsy-input result, otherwise convert with `str`.
2. Normalize to Unicode NFC.
3. Collapse whitespace to a single ASCII space and strip the ends.
4. Escape each original backslash as two backslashes, then each pipe with a preceding backslash.
5. Bound the resulting serialized UTF-8 to `MAX_NAME_BYTES`, retaining complete codepoints and complete escape tokens.

The limit remains 64 bytes. It bounds the serialized name field, not the entire canonical line or an attribute value. Previously, 64 pipes or backslashes could serialize to 128 bytes because escaping followed the cut. Escaping first makes the actual serialized representation subject to the bound. A clipped multibyte codepoint is discarded. A clipped escape introducer is also discarded, but complete escaped-backslash pairs survive.

The implementation recognizes an incomplete final escape by the parity of the terminal backslash run: an odd run loses one backslash; an even run remains intact. It does not strip all terminal backslashes. Thus 64 original backslashes produce 32 complete escaped-backslash tokens, and 62 ASCII characters followed by one original backslash retain the complete pair at bytes 63 and 64. With 63 ASCII characters followed by a pipe or backslash, the final two-byte escape cannot fit and is omitted. The result is a prefix of complete serialized tokens and never exceeds the cap. The boundary regression cases are in [test_jq1_a6_escaped_byte_limit.py on the writer branch](https://github.com/oguirado/wender-agent/blob/bridge/fx2-f1-ax-browser-atspi-hardening/a1/tests/test_jq1_a6_escaped_byte_limit.py).

Values whose escaped representation already fits the bound retain their previous output. State-attribute extraction, ordering, comma/equal-sign serialization, and fingerprint composition are unchanged; attributes are not passed through the name escape routine. The pre-existing attribute delimiter ambiguity described as S1-F12 is outside this task. Because names contribute to canonical hashes and identifiers, long escaped names affected by this correction may produce different hashes and identifiers from the baseline. The prune version remains unchanged as required by the compatibility scope.

## L2 match telemetry contract

L2 retains its original preference: select matching role/name candidates at other ordinals when any exist; otherwise use `at_ord`. The selected pool is now computed once and supplied to both the L2 `ladder_tried` entry and the receipt construction. Their candidate counts therefore agree even for the `at_ord` fallback.

L0 and L1 retain their pre-fingerprint diagnostic counts. All other ladder selection, tie scoring, ordinal ordering, variant matching, unique-role matching, and no-match behavior remain unchanged. In particular, a missing or null exact fingerprint can still produce the existing L0 result with `established=True`. That flag is diagnostic and does not establish the executor prerequisite. See [the writer-branch telemetry tests](https://github.com/oguirado/wender-agent/blob/bridge/fx2-f1-ax-browser-atspi-hardening/a1/tests/test_jq1_a6_match_telemetry.py) and the [original fingerprint pins](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/tests/test_jq1_a7_fingerprint_gate.py#L50-L145).

## Browser lifetime and fault paths: S1-F5

Successful `ax.raw_tree` acquisition begins the lifetime that `page_state` owns. The function then guards pruning, metadata evaluation and decoding, viewport script loading/evaluation/decoding, optional boxes, title normalization, snapshot hashing, and `schema.build_state` with one `finally` clause. That clause makes exactly one `ax.release(cdp, session_id)` attempt. A successfully constructed state returns after cleanup.

| Outcome | Cleanup attempt | Observable result |
| --- | --- | --- |
| Raw-tree acquisition raises | None from `page_state` | Acquisition exception propagates. |
| Construction succeeds, release returns `True` | Exactly one | Constructed state returns. |
| Construction succeeds, release returns `False` | Exactly one | Constructed state returns under the existing best-effort contract. |
| Construction succeeds, release raises | Exactly one | Cleanup exception propagates. |
| Construction raises, release succeeds or returns `False` | Exactly one | Original construction exception propagates. |
| Construction raises and release also raises | Exactly one | Original exception and traceback are preserved. |

The existing release helper catches ordinary `Exception` from `Accessibility.disable` and returns `False`. This change preserves that behavior; it does not turn an ordinary transport disable failure into a new exception. The cleanup-only propagation rule covers exceptions that actually escape the helper, including a substituted release implementation. A primary failure is retained even for a `BaseException` such as `KeyboardInterrupt`.

`with_boxes=False` still avoids `DOM.getDocument` and `DOM.getBoxModel`, producing the existing null-box state representation. Normal box success remains covered. Individual box-model lookup failures retain the helper's existing omission behavior. [Writer-branch release tests](https://github.com/oguirado/wender-agent/blob/bridge/fx2-f1-ax-browser-atspi-hardening/a1/tests/test_jq1_a6_ax_release.py) exercise the original failure pins plus the later construction stages, malformed JSON, dual failures, cleanup-only failure, successful no-boxes construction, and acquisition failure.

## AT-SPI child-count contract: S1-F6

For a linked application:

| Parsed `n_children` | `tree` | `rung` |
| --- | --- | --- |
| `None` / unreadable | `None` | `4` |
| Negative | `None` | `4` |
| Zero | `False` | `4` |
| Positive | `True` | `2` |

The original count remains in `n_children`, including a negative value for diagnosis. Unknown data no longer becomes a known childless tree, and a negative count cannot authorize rung two. Direct-PID preference, family-PID fallback order, `available`, `link`, `bus`, `pid_atspi`, `name`, and `toolkit` remain unchanged. A direct linked application with unknown count is not replaced by a different family application merely because that other application has children. Existing no-PID and no-match summaries also remain unchanged. See [writer-branch AT-SPI pins](https://github.com/oguirado/wender-agent/blob/bridge/fx2-f1-ax-browser-atspi-hardening/a1/tests/test_jq1_a6_atspi_unknown.py).

## Executor prerequisite and test promotion

F2 task `fx2-f2-executor-actor-chromedriver` exclusively owns `wender/act/cdp_executor.py` and must reject null or absent exact fingerprints before any CDP call. F1 does not change that module, import `ActionError` into AX, or change match levels to imitate executor rejection.

The observed [executor descriptor and gate](https://github.com/oguirado/wender-agent/blob/97a66e90c7b7886fefb9a969189363274b8f1213/wender/act/cdp_executor.py#L230-L249) lacks that prerequisite. Direct execution of both original fingerprint rejection bodies against the F1 changes still raises `AssertionError: ActionError not raised`; each records `DOM.scrollIntoViewIfNeeded`, `DOM.resolveNode`, and `Runtime.callFunctionOn`. Their preceding `established=True` assertions pass, and the original valid-fingerprint control passes. The fingerprint test file and executor remain byte-for-byte identical to the baseline.

The eight passing F1 pins were promoted only after their full original assertions passed: two AT-SPI pins, two release pins, three escaped-byte pins, and one L2 telemetry pin. AST comparison verifies that all ten original named pin bodies remain unchanged. The two fingerprint decorators remain in place. Future Jules contracts for `fx2-f1-j4-ax-normalize-and-match-props` and `fx2-f1-j5-browser-atspi-cleanup-contracts` are owned separately; this branch does not edit or promote them.

## VM verification and limits

The exact requested gate ran in the VM before and after the changes. Baseline: 116 tests in 0.490 seconds, with 10 expected failures and 7 skips. Patched: 130 tests in 0.646 seconds, with 121 ordinary successes, 2 expected failures, 7 skips, 0 failures, 0 errors, and 0 unexpected successes. These are VM timings, not target-machine benchmarks. The seven skips are the existing real-vision-engine tests because their external checkout is absent. The gate includes repository conventions, HyperBook manifests, and offline Node tests.

The 14 added regression methods use only stdlib/repository code, synthetic AX data, FakeCDP, and mocked AT-SPI data. No network, live browser, display, or D-Bus service was used for testing; no frames were written to disk. The full command, observed output, evidence answers, and acceptance limitation are recorded in the task's outbox report. A collection pull request is not acceptance, and the orchestrator must evaluate the integrated F2 prerequisite before promoting the remaining pins.
