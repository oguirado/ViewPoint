# vqa-v2-gm-multimodel / a1

## Source evidence

PROMPT-ID vqa-v2-gm-multimodel a1 507494d8923c3be4

- Repository: `oguirado/vision-engine`.
- Requested source ref: `bridge/integration`.
- Observed source commit: `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d`.
- Destination branch: `bridge/vqa-v2-gm-multimodel/a1`, created from that exact commit. A subsequent explicit branch-ref read confirmed the starting commit.
- Intended pull-request base: `bridge/integration`; collection does not certify acceptance.
- Source access: the GitHub connector in this ChatGPT session. Every source-file read explicitly passed `ref="bridge/integration"`. The ref was resolved before the first task-file read and checked again after the bound-file reads.
- Before any GitHub write, the connector's exposed schemas were checked for explicit-ref file reads, branch creation from a commit, per-file creation/update on an explicit branch, and pull-request creation with explicit head/base branches.
- Exact fetched bytes were verified against all 19 Git blob SHAs returned by the connector. The README was fetched as base64 and decoded before computing E0.

The task card and task metadata were read first:

- `.wavemind/bridge/inbox/chatgpt/vqa-v2-gm-multimodel/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/vqa-v2-gm-multimodel/a1/task.json`

All seven bound source files were read at the requested ref:

- `eval/v2x/README.md`
- `eval/v2x/gm_rowhash.py`
- `eval/v2x/gm_multihyp.py`
- `eval/v2x/gm_bands_hv.py`
- `tests/test_v2x_gm_rowhash.py`
- `eval/v2proto_global_motion.py`
- `eval/v2eval/postpass.py`

Additional source/support reads at the same explicit ref were `tests/test_v2x_gm_multihyp.py`, `visioncore/layout.py`, `visioncore/errors.py`, `visioncore/params.py`, `visioncore/canon.py`, the four package initializers `eval/__init__.py`, `eval/v2x/__init__.py`, `tests/__init__.py`, `visioncore/__init__.py`, and `AGENTS.md`. Directory metadata at the explicit source ref was read to locate the actual package initializers and check the implementation/test paths.

Source discrepancies and instruction conflicts:

- The task card and metadata name the older commit `2817d0bf3147a54da94c605b4753b8badb179ed8`. The user's message instead requires resolving the current `bridge/integration` ref in this session and creating the branch from the observed commit; the observed commit above was used.
- Repository `AGENTS.md` requests a `web/<tool>/<task-id>` branch and broader repository work/verification. The user's complete task instructions require the exclusive bridge branch, four permitted paths, and the specified test command, and explicitly make conflicting repository text non-authoritative. Those task-specific instructions were followed.
- The general postpass permits visible partial edge tiles. This task specifically requests complete tiles of size `s` inside the verified run; this variant leaves partial edge tiles unclaimed.

## Evidence answers

E0 — request_index 0, SHA-256 of the exact 3,634 bytes of `eval/v2x/README.md` at `bridge/integration`:

```text
f8e993937ceb4c4df3c06d8863662dd6ca4e04826aa0138a53387acd36400805
```

E1 — request_index 1, verbatim first line of `eval/v2x/gm_rowhash.py` at `bridge/integration`, excluding its line terminator:

```text
"""eval/v2x/gm_rowhash.py - Row-hash matching global motion estimator.
```

## Changes

| Path | Change and purpose |
| --- | --- |
| `eval/v2x/gm_multimodel.py` | Adds the requested global-motion variant and stateless tile consensus, with integer `OPS` and `reset_ops()`. |
| `tests/test_v2x_gm_multimodel.py` | Adds 17 fixed-seed RAM-only tests for the requested scenes and the algorithm's main boundary conditions. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v2-gm-multimodel/a1/result.json` | Supplies the unchanged task identifiers, MCP source binding and nonce, both evidence answers, and all four artifacts with null SHA-256 fields. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v2-gm-multimodel/a1/report.md` | Records sources, implementation decisions, observed VM test output, and limitations. |

The estimator computes each row signature by summing absolute horizontal gradients in int64, converting before subtraction. A row is static only when both its signature and all its pixels are equal. Maximal non-static runs shorter than eight rows are ignored.

Within each remaining run, vertical projection search minimises mean absolute error with at least half overlap. Integral sums represent the mean profiles up to a shared constant; exact cross multiplication compares the costs without float rounding or integer-division ties. Ties choose smaller absolute displacement and then smaller signed displacement. The column projection search uses corresponding run rows after compensating the estimated vertical shift and applies the same overlap and tie rules.

Verification requires exact equality across each compared row's entire in-bounds horizontal overlap. At least 90 percent of the original run's rows must verify, expressed as `10 * verified_rows >= 9 * run_height`. Exposed rows count as unverified. Both source and destination rows stay within the same run.

The winning model has the greatest `verified_rows * overlap_width`; equal support keeps the first run in frame order. The score is that verified pixel count divided by the complete frame's `H * W`, so it is finite and lies in [0, 1]. Displacements are Python integers.

Consensus independently verifies the supplied displacement against the runs and selects the greatest support with the same stable ordering. It claims complete, exactly equal `s * s` tiles inside the selected run's shifted overlap. A mismatched pixel rejects its tile; an unaffected neighboring tile on the same row can still be claimed. No previous estimate, retained luma buffer, or frame cache is required.

The tests cover:

- Static 64-row header and footer, scrolling middle, at 640 by 360 and 1920 by 1080, for dy 1, 7, and -13, using the README's full `max(W, H) - 1` search radius.
- Full-frame scroll and horizontal pan in both directions.
- Pure static input and independent noise, both returning None.
- The exact seed-2024 middle-band counterexample from the bound rowhash test: rowhash must return None or a wrong vector, while multimodel returns (0, 20).
- Complete tile bounds, static chrome exclusion, negative shifts, partial edge exclusion, and local corruption.
- Competing models where a shorter run has more verified pixels than a taller run.
- Exactly 90 percent verification versus one fewer qualifying row, and seven-row versus eight-row runs.
- Equal gradient signatures with unequal pixels, deterministic projection ties, mean-cost normalization, and half-overlap boundaries.
- Read-only noncontiguous inputs with combined horizontal/vertical translation, no input changes, and integer/monotonic/resettable OPS.

## Test output observed

Environment: VM, Python 3.12.14 and NumPy 2.3.5.

The exact requested command was executed as a Python subprocess:

```sh
python3 -m unittest tests.test_v2x_gm_multimodel tests.test_v2x_gm_rowhash tests.test_v2x_gm_multihyp
```

The unmodified fetched reference modules, test modules, and package initializers were loaded from a source-only ZIP held in a RAM-backed memfd. The two new source files were included in that same RAM source archive. `PYTHONDONTWRITEBYTECODE=1` disabled bytecode writes. Frames, luma planes, masks, and pixel buffers were generated and used only in RAM; no binary fixtures were created or committed.

Observed output, including the unittest duration, is labeled VM:

```text
[VM] command: python3 -m unittest tests.test_v2x_gm_multimodel tests.test_v2x_gm_rowhash tests.test_v2x_gm_multihyp
[VM] Unmodified fetched dependencies loaded from a RAM-only source archive; bytecode writing disabled.
.........................x...........
----------------------------------------------------------------------
Ran 37 tests in 1.139s

OK (expected failures=1)
[VM] exit_code: 0
```

This was the first and only test-suite execution. There were no unexpected failures. The one expected failure is the existing, unchanged `TestGMRowHash.test_static_header_footer_scrolling_middle` test. All 17 new tests passed; the new rowhash counterexample regression passed as well. The VM duration is diagnostic only and is not a host performance claim.

An independent read-only review of the implementation identified no corrective changes under the documented strict-run interpretation. Acceptance remains for the orchestrator.

## Limitations

- The 90 percent denominator is the original non-static run height. A vertical shift exposing more than 10 percent of a run cannot qualify, even if its remaining overlap is exact.
- Each axis needs at least half-profile overlap. The method evaluates one best projection hypothesis per run; flat or ambiguous projection profiles can lead to abstention when the selected hypothesis fails pixel verification.
- Only whole-row non-static runs are modeled. Short runs and changes split into runs shorter than eight rows are ignored.
- The score counts pixels in fully verified rows, divided by the entire frame area. It does not count isolated matching pixels in otherwise mismatched rows.
- Only the best run for the supplied displacement contributes consensus tiles. Partial frame-edge tiles are deliberately unclaimed.
- No host timing, sealed-scene performance result, or final orchestrator acceptance was established. The requested VM unit tests are the observed verification scope.

## ABSENT

- No requested source file or evidence answer is absent.
- Host performance and orchestrator acceptance are ABSENT.
