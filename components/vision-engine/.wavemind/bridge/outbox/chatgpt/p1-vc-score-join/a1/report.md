# Area C score join — p1-vc-score-join / a1

## Source evidence

Repository oguirado/vision-engine, explicit ref bridge/integration. The current branch head observed and used for creation of the task branch was f998fb90cec9b51b2d83991f1843e7d8773607eb. The older task-metadata source commit bef2717c528c26e0426547a8d3c4d091afe2f748 is not the observed integration head. Both inbox task.md and task.json, and both bound sources eval/v2eval/multiwin_scorecard.py and eval/gui_synth/score.py, were read through GitHub fetch_file specifying ref bridge/integration. Multiwin source Git blob SHA-1 1c0cf6a530e50c2b433eee78e1c0eadd100423a0; score.py blob 6d59236d7087ee91006309bceff2868231af9c16. Prompt ID: p1-vc-score-join a1, nonce 7a8dc9446863f30e.

## Evidence answers

E0 (request_index 0) SHA-256 of exact multiwin source file bytes: 762257327ec75d31eca5bcd63ffeff46bb4f3a852fd0cefe9b8f4e511b3fbbc2.

E1 (request_index 1) exact source line 181: class ScorecardValidationError(ScoreError, ValueError):

## Changes

1. eval/v2eval/multiwin_scorecard.py — complete (kind, canonical_id, generation) identity and ABA fencing, registration and epoch/sequence validation, mandatory actual RGB24 digest admission, strict integer canonical evidence and diagnostic timing exclusion, manifest-bound SHA-256 sealing of complete ordered rows, missing isolated-ops refusal, pooled integer confusion ratios, and full mandatory metric and accounting recomputation.
2. tests/test_p1_vc_score_join_unit.py — real run_trial isolated target replays and interleaving; independent literal/hashlib compact-JSON oracles; 9 mandatory metric behaviors and numerators/denominators; invalid identity/seal/generation/sequence/frame/ops/mutant/zero-denominator/forged acceptance refusal cases; fixed-seed bounded and joined threads.
3. docs/spec/p1_vc_score_join.md — public dataclass field order and admission contract, row/manifest preimage, error families, source line references, verification model and absent host measurements.
4. This report and the collector result.json — the two own-outbox deliverables.

All repository writes target bridge/p1-vc-score-join/a1; PR #292 targets bridge/integration. No integration/main merge or foreign write.

## Test output observed

Final clean GitHub-hosted Ubuntu 24.04 / Python 3.12 bridge-gate **run 39587818902**, commit **28befb383d3ba917018dc0d7921d476a0de9a177**: exact command **python3 -m unittest tests.test_p1_vc_score_join_unit**. Observed output: **Ran 17 tests in 0.049s; OK**. The temporary failure-diagnostic hook was removed before this passing run.

Earlier green run 39586202135 at commit 5d0eec0ab3aca4b128f9780d2024dcb15391c26d: Ran 15 tests in 0.083s; OK. Subsequent expanded-suite red attempts are retained in GitHub Actions history (including run 39587584906 with 17 tests and failure code 111 before correcting exact eager error-category expectations). Final clean run is the authoritative observed unit result; no red attempt was silently represented as green.

## Mutation analysis

Adversarial cases include IDs swapped between records with unequal counts; mixed generations; altered sealed row; copied uniform fake seal; tampered manifest; missing/invalid or unequal isolated comparator; averaged rather than pooled ratios; fabricated zero denominator; forged pooled totals, metric success, and overall acceptance; and all nine individual mandatory metric failures. The initial identical-row swap was equivalent (canonical set unchanged) and the test was corrected using distinguishable counts. Focused discriminating assertions: nine named mandatory metric-negative controls plus individual identity/seal/ops/null-denominator/ratio/scorecard/canonical-input mutations; all test cases in the final 17-test suite passed (no test-level surviving tested mutant). One initial equivalent swap of identical rows was identified and excluded by replacing it with a distinguishable swapped-ID case. Invalid final controls: zero known. A separate exhaustive mutation-runner numerator and denominator, and thus any global kill percentage, remain AUSENTE; no unmeasured mutant is counted as killed.

## Limitations

The checksum detects unresealed modification; it is not an authenticated signature, independently verified producer provenance, or host-performance proof. The standalone production runner cannot attest isolated-comparator provenance; tests explicitly replay each target separately. External PRODUCTION_DEFECT: .github/workflows/bridge-gate.yml near lines 32–49 executes timeout with redirected test output under inherited bash -e and exits before printing gate.log when unittest fails; thus failed-run tracebacks are not available in job logs. The workflow is outside exclusive write_paths and remains unmodified. Pull request publication is collection, not orchestrator acceptance.

## ABSENT

Host timing, native capture and host throughput, G-T4/G-T5 and real TARGET workload proof remain AUSENTE. TARGET is four 640x360 windows, at most four perception groups and one or two negotiated retained frames. Neither operations nor memory prove host latency. Unit tests are VM simulation, without X, Docker, sockets, disk frames or credentials.
