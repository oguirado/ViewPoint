# FX2 F10 PERCEIVE-V builder report

Task: `fx2-f10-perceive-v-affordance-bridge-and-schema`; attempt `a1`; worker `chatgpt-f`.

The owned implementation and regression work is complete. The requested combined gate finishes with **108 tests, seven skips and one explicitly deferred expected failure [VM]**, with no ordinary failures or unexpected successes. Fifteen requested decorators are removed. The remaining missing-fingerprint irreversible-refusal pin requires F1/F2 integration and is not represented as green. The pull request is collection, not acceptance.

## Source evidence

Repository: `oguirado/wender-agent`. Requested ref: `bridge/integration`.
Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`.
Task branch: `bridge/fx2-f10-perceive-v-affordance-bridge-and-schema/a1`, created from that observed commit and verified by a subsequent explicit branch-ref read.

The installed GitHub connector exposed explicit-ref file reads, branch creation from a commit/ref, explicit-branch per-file creation/update, and pull-request creation before the first repository write. The integration ref was resolved first; both task files were read at that explicit ref before the bound sources:

- `.wavemind/bridge/inbox/chatgpt/fx2-f10-perceive-v-affordance-bridge-and-schema/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/fx2-f10-perceive-v-affordance-bridge-and-schema/a1/task.json`

Their recorded source commit is `707c78d9ae04dae8e93245f00239609acc36fd5d`, older than the live ref actually resolved and read. Following the user prompt, this result binds to the live requested ref, not that historical metadata value. No other instruction conflict was found. The original reference design's historical absence claims remain historical and are explained by the new design note.

Every bound source below was fetched using `github_fetch_file` with `ref="bridge/integration"` and `encoding="base64"`. Decoded exact bytes were checked against their Git blob SHA using SHA-1 over the Git blob header plus content before local materialization. The integration ref was checked again after retrieval and still resolved to the same observed commit. Evidence quotes/hashes are computed from the untouched baseline bytes, before edits. The table contains Git blob SHAs; the separately requested SHA-256 values appear in E0/E2.

| Bound source read | Verified Git blob SHA |
|---|---|
| `docs/spec/jq1_a5_affordance_constellation_spec.md` | `f176218bbd1dcc699e8795461dfd341d1cff322f` |
| `tests/test_jq1_a5_affordance_constellation_spec.py` | `e80e6485cf05345f63c82b03fa21efc408a0e2e1` |
| `tests/test_jq1_a5_cross_dpi_rerasterization_c.py` | `4e0bee7448b8cf2c6f4e2211a71b443106b3c1a3` |
| `tests/test_jq1_a5_integer_iou_and_greedy_matching.py` | `0bc3c04ed332a9e7aa74fd835fe007c96392d3d5` |
| `tests/test_jq1_a5_state_schema_vision_kind.py` | `3fd7077708003ff156835c7c3222588e2c043cd1` |
| `tests/test_jq1_a5_vision_bridge_ram_contract.py` | `fa4a73c4fccff34d25bf2fdf996a917a3d5b0bb7` |
| `tests/test_jq1_a6_self_parent.py` | `b09d6ea2cb1c73f80ff55fb0826396a5eb95c9de` |
| `tests/test_jq1_a8_schema_no_float_dict_keys.py` | `80b8c17720dc956f90b1b9a3d430a713d3e29e5e` |
| `wender/perceive/vision_adapter.py` | `b9f0ec10e4a9238663d16730d8cf610ca765d170` |
| `wender/perceive/vision_bridge.py` | `a34a83a6be2bec0832a8b78966a3996ef3d56a40` |
| `wender/perceive/vision_engine_real.py` | `bbd07d2e68e65fa24019bb4287091496cb74aa99` |
| `wender/state/schema.py` | `810bd9821ee1a0c02a511d710b15a547e4def340` |
| `wender/state/wender.state.v1.schema.json` | `205ef4fbc342434d1b151e1a958a94e14952a5e3` |
| `wender/perceive/ax.py` | `5242a502ef59ec154b780aded124fcb5732d361d` |
| `wender/act/cdp_executor.py` | `62763ad9a3a768a01a1b2225cb3b43c821f1036d` |
| `tests/test_vision_adapter.py` | `1a31059c21265d77ca615d82450d5ccbf3ae77d7` |
| `tests/test_vision_engine_real.py` | `575d18bb3ff4d6cb6fef32b7ee9a350a2e3076c7` |
| `tests/test_state_schema.py` | `acdb6895e355c6d5ec41c2a945486c035936135c` |
| `tests/test_state_budget.py` | `994ea4cace4d19ada3c427d2f700fdb710c144bc` |
| `tests/test_state_diff.py` | `030d50ecec7a7004d749e61714e8553257b7cf75` |
| `tests/test_layers.py` | `941dfce19d8750bb31c9eb9f2f182c201b7242e5` |

Supporting Python sources read at the same explicit ref to run the offline gate:

- `wender/__init__.py`
- `wender/act/__init__.py`
- `wender/act/actor.py`
- `wender/act/api_path.py`
- `wender/act/coordinates.py`
- `wender/perceive/__init__.py`
- `wender/perceive/atspi.py`
- `wender/perceive/atspi_tree.py`
- `wender/perceive/browser.py`
- `wender/perceive/cdp_pipe.py`
- `wender/perceive/cdp_port.py`
- `wender/perceive/ladder.py`
- `wender/state/__init__.py`
- `wender/state/diff.py`
- `wender/learn/__init__.py`
- `wender/learn/chrome_driver.py`
- `wender/learn/demonstrations.py`
- `wender/learn/explore.py`
- `wender/learn/replay.py`
- `wender/learn/segmenter.py`
- `wender/remember/__init__.py`
- `wender/remember/program_map.py`
- `wender/remember/skills.py`
- `wender/remember/store.py`
- `tests/__init__.py`
- `tests/test_ax.py`
- `tools/__init__.py`
- `tools/state_budget.py`

Explicit-ref directory listings of `wender`, its component directories, `tools`, `tests`, and `tests/fixtures` established the supporting module inventory. The `tests` inventory contained no later FX2 F10 Jules modules. No default-branch source or external engine checkout supplied implementation evidence.

Source-binding prompt line, copied verbatim:

```text
PROMPT-ID fx2-f10-perceive-v-affordance-bridge-and-schema a1 41c4855c0fd783c1
```

## Evidence answers

The line quotations below preserve leading spaces and exclude line terminators. The same exact strings appear in `result.json`.

### E0 (request_index 0)

```text
3d22998d09824673c55e4916abae3646432b267eb94ffa4f50d98e267dc866db
```

### E1 (request_index 1)

```text
## 2. Input, output, and numeric contract
```

### E2 (request_index 2)

```text
b00888bc44e501004b6f36dbec231c0fb741a246dd04e34f364df8dad6a1c03c
```

### E3 (request_index 3)

```text
        rx = (reg["x"] * 1000000) // dpr_ppm
```

### E4 (request_index 4)

```text
def _no_float(o, path="$"):
```

### E5 (request_index 5)

```text
            if not _is_int(n[k]) or n[k] < 0:
```

### E6 (request_index 6)

```text
    def test_a5_d2_missing_fingerprint_irreversible_is_refused(self):
```

## Changes

All sixteen changed paths are listed in `result.json.artifacts`, including both deliverables; every artifact `sha256` field is null as required. Files are published through separate per-file commits on the explicit task branch. No unowned source, inbox, protocol, ledger, other outbox, default branch, protection setting, or merge is changed.

| Changed path | Purpose |
|---|---|
| `wender/perceive/affordance.py` | New standalone integer CPU pixel detector; reference helpers/defaults and envelope preserved; explicit canonical nonactionable vision-to-STATE projection with documented domain-separated vision digests. |
| `wender/perceive/vision_bridge.py` | Replace both stubs with explicit validated Frame calls; keyword-only adapter injection; deterministic FakeVisionEngine default, unchanged RAM buffers, propagated errors, no environment engine selection. |
| `wender/perceive/vision_adapter.py` | Floor both physical endpoints independently before deriving CSS extents; preserve negative/empty/collapsed intervals; strict opt-in exact Python-int IoU including omission sentinels and large integer products; preserve legacy positive overlaps and output ordering. |
| `wender/state/schema.py` | Admit vision, reject self/forward parents before id insertion while preserving duplicate diagnostics, and reject float dictionary keys as well as values recursively before JSON serialization. |
| `wender/state/wender.state.v1.schema.json` | Append vision to the source enum in the same order as SOURCE_KINDS. |
| `docs/spec/fx2_f10_perceive_v_note.md` | Design, reference equivalence, exact vision digest content, adapter input/default decision, rounding distinction, optional IoU compatibility, regression changes, observed checks and residual safety dependency. |
| `tests/test_jq1_a5_affordance_constellation_spec.py` | Retain independent reference helpers and CLAIM_TESTS/method names; add literal/reference production comparisons, positive pixel/checkbox/STATE fixtures, group/collision/calibration/matching checks and API checks. Pass Frame in live setup; remove two passing bridge decorators; update ordinary vision-kind and residue assertions. Preserve the exact safety setup/assertion and retain its dependency-marked decorator. |
| `tests/test_jq1_a5_cross_dpi_rerasterization_c.py` | Convert the endpoint recovery pin and add negative residue, empty interval and legitimate-collapse coverage while retaining independently rerasterized and descriptor-noninvariance controls. |
| `tests/test_jq1_a5_integer_iou_and_greedy_matching.py` | Convert only the future low-IoU pin to explicit one-half filtering, retain its zero-hit assertion and ordinary default one-hit control; add strict invalid-argument, huge-product, ordering and endpoint-composition cases. |
| `tests/test_jq1_a5_state_schema_vision_kind.py` | Convert three vision-kind pins; preserve unknown-kind rejection; check exact Python/JSON enum order. |
| `tests/test_jq1_a5_vision_bridge_ram_contract.py` | Convert three RAM bridge pins; add injected adapter and fusion composition, input validation before dispatch, object/data preservation and unchanged exception propagation. |
| `tests/test_jq1_a6_self_parent.py` | Convert the self-parent pin; add preceding-parent positive chain, two/three-node cycle rejection and duplicate/self-parent diagnostic coverage. |
| `tests/test_jq1_a8_schema_no_float_dict_keys.py` | Convert four float-key pins; cover nested tuple/list and finite/nonfinite float keys plus unchanged canonical integer/bool values. |
| `tests/test_layers.py` | Update only the bridge part of the existing stub test to reject invalid input and return a valid RAM identity; preserve the actor stub assertion. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f10-perceive-v-affordance-bridge-and-schema/a1/result.json` | Exact one-line bridge-result-v1 record, identifiers/nonce, observed source commit, seven byte-derived evidence answers, every changed path and null sha256 fields; no trailing newline. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f10-perceive-v-affordance-bridge-and-schema/a1/report.md` | This evidence, per-file change, validation-output and limitation report. |

### Required semantics retained

The detector is standalone CPU pixel inference. Its 39 original function/class definitions match the independent bound reference ASTs and preserve its helper APIs/defaults. It uses original signed-Sobel edges and eight-connected components, contour-only rectangle evidence, contextual checkbox/close hints, integer outward endpoint geometry, d48, WAF5/WAP2 bytes, byte equality after hash lookup, distinct kind/quantized-descriptor groups, deterministic ties, rational pooled calibration with unavailable missing bins, exact IoU/greedy matching and null unavailable metrics. It imports no test helpers and does not return a constant empty result.

The reference envelope remains separate. `to_state(envelope, *, url, title, viewport, prune)` creates canonical `wender.state/v1` with `source.kind="vision"`, stable deterministic IDs, CSS xywh boxes, copied metadata, only supported node keys, and no actionable nodes. The calibrated positive checkbox remains enabled-unknown, uncorroborated, below L0/L1 and refused for irreversible use. Required legacy STATE digest slots contain documented domain-separated canonical vision content only; no AX action proof is fabricated.

The RAM bridge accepts explicit validated `Frame` objects, propagates errors, retains the deterministic `FakeVisionEngine` offline default and permits keyword-only adapter injection without environment selection. Raw bytes and `None` are rejected. Fusion floors both physical endpoints independently, intentionally differing from detector outward rounding. Optional IoU requires two explicitly supplied exact Python ints, rejects bool, int subclasses, floats and explicit `None`, and uses unbounded integer products. Omitting both preserves the existing positive-overlap mode.

### Removed decorators — exactly fifteen

- `TestA5StateSchemaVisionKind.test_a5_d1_build_state_vision_kind_validates`
- `TestA5StateSchemaVisionKind.test_a5_d1_json_schema_source_kind_enum_admits_vision`
- `TestA5StateSchemaVisionKind.test_a5_d1_python_source_kinds_admits_vision`
- `TestCrossDpiRerasterizationC.test_a5_d3_regression_collapsing_width_recovery`
- `TestIntegerIoUAndGreedyMatching.test_a5_d2_future_integration_gap_low_iou_exclusion`
- `TestJq1A6SelfParent.test_self_parent_node_rejected`
- `TestLiveBridgeGaps.test_a5_d1_live_changed_regions_contract`
- `TestLiveBridgeGaps.test_a5_d1_live_screen_identity_contract`
- `TestSchemaNoFloatDictKeys.test_float_key_in_list_rejected`
- `TestSchemaNoFloatDictKeys.test_mixed_float_string_keys_rejected`
- `TestSchemaNoFloatDictKeys.test_nested_float_key_rejected`
- `TestSchemaNoFloatDictKeys.test_top_level_float_key_rejected`
- `TestVisionBridgeRamContract.test_bridge_changed_regions_identical`
- `TestVisionBridgeRamContract.test_bridge_changed_regions_patch`
- `TestVisionBridgeRamContract.test_bridge_screen_identity`

The sole retained decorator is:

- `TestLiveSafetyGap.test_a5_d2_missing_fingerprint_irreversible_is_refused`

Its explicit dependency comment names F1 `ax.py` and F2 `cdp_executor.py` hardening. Both files are byte-identical to the baseline. AST comparison verifies the complete live safety `setUp` body and refusal assertion body are unchanged. The valid fake-CDP fixture still records `L0_EXACT` and `Runtime.callFunctionOn`; this is the unresolved desired-refusal failure, not successful safety integration.

## Test output observed

All times are **[VM]** observations. They are not host measurements or performance claims. The requested command ran with local source, NumPy, RAM-only fixtures and fake CDP; no browser, network, GPU, display server or external engine runtime was invoked. Existing real-engine tests skip because their checkout condition is unavailable.

### Unmodified baseline

```text
[VM] python3 -m unittest tests.test_jq1_a5_affordance_constellation_spec tests.test_jq1_a5_cross_dpi_rerasterization_c tests.test_jq1_a5_integer_iou_and_greedy_matching tests.test_jq1_a5_state_schema_vision_kind tests.test_jq1_a5_vision_bridge_ram_contract tests.test_jq1_a6_self_parent tests.test_jq1_a8_schema_no_float_dict_keys tests.test_vision_adapter tests.test_vision_engine_real tests.test_state_schema tests.test_state_budget tests.test_state_diff tests.test_layers
..................xxx........x.x...xxx...xxx...xx.xx.x.......sssssss...........................
----------------------------------------------------------------------
[VM] Ran 95 tests in 0.740s

OK (skipped=7, expected failures=16)

[VM] exit_code=0
```

### Final combined gate

```text
[VM] python3 -m unittest tests.test_jq1_a5_affordance_constellation_spec tests.test_jq1_a5_cross_dpi_rerasterization_c tests.test_jq1_a5_integer_iou_and_greedy_matching tests.test_jq1_a5_state_schema_vision_kind tests.test_jq1_a5_vision_bridge_ram_contract tests.test_jq1_a6_self_parent tests.test_jq1_a8_schema_no_float_dict_keys tests.test_vision_adapter tests.test_vision_engine_real tests.test_state_schema tests.test_state_budget tests.test_state_diff tests.test_layers
....................x.....................................................sssssss...........................
----------------------------------------------------------------------
[VM] Ran 108 tests in 1.478s

OK (skipped=7, expected failures=1)

[VM] exit_code=0
```

The test total increased from 95 to 108 through thirteen added focused methods in owned non-reference test files. Existing reference methods gained production/literal comparisons without changing method names or `CLAIM_TESTS`. The same primary gate previously also passed after implementation in 1.128 seconds [VM] and after comment/test-readability cleanup in 1.061 seconds [VM], each with 108 tests, seven skips and one expected failure. The final run additionally verifies exact Python-int-only IoU arguments, including int-subclass rejection.

### Transitional pin verification, retained rather than hidden

Before removing the two live bridge decorators, the updated valid `Frame` fixture made their unchanged assertions succeed. The narrow probe then reported:

```text
[VM] python3 -m unittest tests.test_jq1_a5_affordance_constellation_spec.TestLiveBridgeGaps tests.test_jq1_a5_affordance_constellation_spec.TestLiveSafetyGap
uux
UNEXPECTED SUCCESS: test_a5_d1_live_changed_regions_contract
UNEXPECTED SUCCESS: test_a5_d1_live_screen_identity_contract
[VM] Ran 3 tests in 0.001s
FAILED (expected failures=1, unexpected successes=2)
```

Those two decorators were then removed. The schema worker likewise observed 14 focused tests with eight unexpected successes and no ordinary failures before converting those eight passing pins; its subsequent schema/state focused run passed 38 tests in 0.087 seconds [VM]. A final self-parent JSON-round-trip refinement passed five focused tests in 0.003 seconds [VM]. The bridge/fusion focused run passed 34 tests in 0.009 seconds [VM], and its explicit-None argument refinement passed the same 34 tests in 0.006 seconds [VM]. These are intermediate observations; the final combined gate above has no unexpected successes.

### Independent equivalence, safety and negative controls

Ordinary tests compare production to existing literal/reference fixtures for luma and signed Sobel, nonempty rectangles, original-edge rejection, checkbox/close context, cross-DPI endpoint agreement and descriptor noninvariance, d48, WAF5/WAP2 bytes, all five-anchor permutations, 64 repeated glyphs, vote ties/eight-partner bounds, forced pair-hash collisions with positive byte-equal matches, rational pooling/cascades/missing bins, thresholds, exact large IoU products, deterministic greedy assignment and zero-denominator metrics. Full calibrated checkbox detector envelopes compare equal and convert to schema-valid but nonactionable STATE. Input/metadata copies, stable serialization after permutations, digest definitions, forged proof rejection, nested floats and cycle diagnostics are checked.

The following additional negative controls patched behavior only in memory and restored it after each probe. Each bad detector was caught; the failure/error counts are intentional mutant rejection, not ordinary final-gate regressions. The safety checks use the unchanged valid fixture:

```text
[VM] Negative-control and safety checks
[
  {
    "control": "always-empty detector",
    "rejected": true,
    "failures": 1,
    "errors": 0
  },
  {
    "control": "invented full contour support",
    "rejected": true,
    "failures": 1,
    "errors": 0
  },
  {
    "control": "float detector geometry",
    "rejected": true,
    "failures": 0,
    "errors": 1
  },
  {
    "control": "live safety fixture and refusal assertion AST unchanged",
    "verified": true
  },
  {
    "control": "unchanged valid fake-CDP safety fixture",
    "admitted": true,
    "match_level": "L0_EXACT",
    "calls": [
      "DOM.scrollIntoViewIfNeeded",
      "DOM.resolveNode",
      "Runtime.callFunctionOn"
    ]
  },
  {
    "control": "unowned AX and executor bytes unchanged",
    "verified": true
  }
]
```

Independent production and STATE reviews found no concrete behavioral divergence. Initial nonempty rectangle/calibrated checkbox equivalence smoke checks passed in 0.086 seconds [VM]. No empirical detector accuracy is inferred from these synthetic checks.

## Limitations

- **Deferred safety dependency:** F1/F2 is required before the unchanged missing-fingerprint irreversible refusal pin can be promoted. This isolated branch does not claim all sixteen pins are green and does not harden the unowned AX/executor files.
- **External engine validation:** Seven unchanged `TestRealVisionEngine` tests are skipped because the external checkout is unavailable. The offline default and explicit adapter injection are tested; no host real-engine execution or measurements are claimed.
- **Reference scope:** Detection covers the committed conservative contour/context appearance classes. General borderless links, arbitrary themes/fonts/canvas widgets, robust cross-DPI descriptor matching and held-out deployment accuracy are not established. The committed cross-DPI noninvariance counterexample remains.
- **Calibration:** Strong TP/FP counts in positive fixtures are fabricated test inputs. They exercise the selection path and unknown-enabled safety boundary; they are not measured reliability or confidence bounds.
- **STATE boundary:** The digest field names are inherited schema slots. Their documented vision domains support serialization and change tracking only and do not authenticate provenance or authorize actions.
- **Collection:** Local checks and a pull request do not certify acceptance. The orchestrator runs its own gates and owns integration decisions.

## ABSENT

- No unavailable E0–E6 answer: all seven were established from exact baseline bytes.
- Later Jules modules for `fx2-f10-j1-affordance-constellation-and-safety`, `fx2-f10-j2-vision-adapter-dpi-and-iou-fusion`, and `fx2-f10-j3-state-schema-vision-selfparent-nofloat` are absent from the retrieved test inventory. They were not created, modified or executed, and no result is invented for them.
- Integrated F1/F2 refusal behavior is absent on this isolated baseline; the observable expected failure is preserved.
- A usable external vision-engine checkout, host timing measurements and held-out detector accuracy are not established by this task.
