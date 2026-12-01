# P1 WC registry boundary

Source: wender/perceive/session_registry.py, lines 58-76 (strict Handle), 99-116 (TargetRecord), 389-414 (register), 417-441 (authenticated aliases), 450-489 (resolve, new get and canonical_resource), 546-558 and 614-625 (retire, STOP and cleanup). Ref: bridge/integration at 9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7.

Refusals: generation zero/bool, foreign handle, stale/closed incarnation, alias and transport conflicts, unresolved quarantine, cross-kind text collisions. Rejected raising operations are checked for metadata and transport immutability. Positive controls include real alias, independent sibling, frame RGB24 bytes/SHA and unbounded generation.

Gate: python3 -m unittest tests.test_p1_wc_registry_boundary_unit. GitHub Actions bridge-gate run 39585653822 used the full PR merge checkout and returned 11 tests, OK. Isolated local VM compatibility gate also returned 11 tests, OK. The local VM could not clone the private repo. Host metrics and live UI/network evidence: AUSENTE. Four 640x360 windows and 50ms/8ms/1ms/100ms budgets are TARGET only. Prior test expectations for different-transport capsule/screen aliasing conflict with the new strict task and require owner review.
