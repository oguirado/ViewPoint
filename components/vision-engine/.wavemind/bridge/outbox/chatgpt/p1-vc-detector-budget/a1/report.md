# p1-vc-detector-budget / a1 — builder report

## Source evidence

Read task.md, task.json and the two bound producer files through the GitHub connector, always using explicit ref bridge/integration. The live source head observed before branch creation was f998fb90cec9b51b2d83991f1843e7d8773607eb. The task metadata's 4293420cac9b5a29f94ceb3f961b71c7447926f5 is an earlier stale pin, not the observed head. The task branch was created from f998fb90cec9b51b2d83991f1843e7d8773607eb.

Source producer blob pins at that ref: eval/v2x/per_window_detector.py 4872165afdb5c3aeeb6dd4112c97eaf45071caf5 and eval/v2x/gm_bands_hv.py 1f40bbcddd740305d7fd83286efb5eff0519fc09. On re-read after the CI run, live bridge/integration had advanced to 79347174f326d9b37a7aa13f24d6ae38cef15e54; **both bound files retained those identical blob SHAs**. SHA-256 values derive from the exact ASCII/UTF-8 fetched file contents, using a SHA-256 routine checked against the published empty string and abc test vectors.

## Evidence answers

- E0 (SHA-256, per_window_detector.py): 34a526659b19e10d1ad2ccbbd6cc60d6d45261484aa2656f04ff8b8f9127d87e
- E1 (exact line 19): class DetectorInputError(ValueError):
- E2 (SHA-256, gm_bands_hv.py): 4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe
- E3 (exact line 18): def __getattr__(name):

## Changes (exclusive write paths)

1. eval/v2x/proto1_gm_budget.py — real, full-search native GM algorithm with staged before-work admission, explicit integer OPS cap and typed exhausted/missing-budget refusals; preserves separate estimator and consensus OPS and context-local lane isolation.
2. tests/test_p1_vc_detector_budget_unit.py — 14 unittest cases with real producer comparisons, S2 dtype and Morton evidence, paired estimate/consensus exact one-below admission, strict producer input errors, geometry epoch, detector history invalidation, fixed-seed concurrent ContextVar checks, and mutation probes.
3. docs/spec/p1_vc_detector_budget.md — ordered public fields, frozen local refusal messages, operation-envelope arithmetic, source coordinates, host evidence limits and external defect.
4. .wavemind/bridge/outbox/chatgpt/p1-vc-detector-budget/a1/result.json — complete single-line bridge-result-v1 with explicit source commit and all four evidence answers.
5. .wavemind/bridge/outbox/chatgpt/p1-vc-detector-budget/a1/report.md — this observed evidence.

## Test output observed (VM)

**PASS (GitHub-hosted VM)**. GitHub Actions workflow bridge-gate, run 39585619543, job 119173651421, on Ubuntu 24.04 / Python 3.12.15, executed the exact task gate against the PR merge checkout 24de75b505079f69eb497e6464075172f8d74d65. The checkout incorporated task head 314430ea82614ae756b497f8abadac218e7e1bf8 and integration base 79347174f326d9b37a7aa13f24d6ae38cef15e54. The stdout/stderr excerpt was:

    python3 -m unittest tests.test_p1_vc_detector_budget_unit
    ..............
    ----------------------------------------------------------------------
    Ran 14 tests in 0.417s

    OK

Gate exit status: 0. Workflow job status/conclusion: completed/success. The local scratch sandbox syntax-checked the new Python files with py_compile without errors; the full integrated 14-test VM run is the **GitHub-hosted** test above, not a fictitious local checkout. No skipped or expectedFailure tests.

**Stronger final test head:** Updated tests at commit 9f14cdd1ac1f66a863d3053dbe3be67bd3a168df assert that the native GM accepts the seeded shifted image with dx=2, dy=1 and that the independent whole-tile consensus grid contains exactly the lower-right 2x2 of true cells. GitHub-hosted Actions run 39586112292, job 119175298325, executed the same exact gate on the new PR merge checkout; output was "Ran 14 tests in 0.337s" followed by "OK", conclusion **success**. This is the observed final code-focused gate, not an assumed host performance measurement.

## Mutant results

Two explicit **local test-probe mutants**, evaluated only after baseline green assertions in the focused suite:

- M1 removes pre-execution admission: killed by the independently computed 5*H*W budget-one-below assertion; mutated execution exposes OPS > max_ops.
- M2 tampers with the visible OPS: killed by equality to the independent exact 5*H*W count.

Valid mutants: 2; killed: 2; surviving: 0; equivalent: 0; invalid: 0; denominator: 2. These are scoped mutation probes, not claims of universal mutation coverage or host performance.

## Limitations and AUSENTE

External **PRODUCTION_DEFECT** outside permitted writes: eval/v2x/per_window_detector.py:33-37 accepts generation 0 while the registered-runtime contract requires generation >= 1. The GM injection port cannot close this gap. One potential positive check uses geometric envelopes; their integer OPS limit is conservative, not a measured latency SLA. TARGET (not VM/host proof): four 640x360 windows, at most four groups, one or two retained frames. Raw RGB24 alone at four windows and two frames totals 5,529,600 bytes; host peak memory including padding/queues/history, host latency, capture/transport and perception-group throughput are **AUSENTE**. No host timing is inferred from OPS. No X, Docker, sockets, keys, disk frames or external network is used by GM/tests. GitHub connector used only for authorized source reads, task-branch writes and single PR publication.

PR: https://github.com/oguirado/vision-engine/pull/294. This PR is collection for the independent conductor, **not** final acceptance; it has not been merged. All allowed files were read back from the task branch after first publication; no other paths were modified.
