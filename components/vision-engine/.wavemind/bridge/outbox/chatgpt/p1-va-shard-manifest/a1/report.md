# P1 VA shard manifest — builder a1 report

**Status: TARGET for collection, not authoritative acceptance.**
**Task:** `p1-va-shard-manifest`, `chatgpt-f`, `a1`, `lease-45cc6952142c9236`.
**Branch:** `bridge/p1-va-shard-manifest/a1`; **base:** `bridge/integration`.

## Source evidence

**CITED.** Read `.wavemind/bridge/inbox/chatgpt/p1-va-shard-manifest/a1/task.md` and `task.json` via the GitHub connector with explicit `ref=bridge/integration`. The initial observed tip was `f998fb90cec9b51b2d83991f1843e7d8773607eb`; before branch creation the live integration tip moved to `fc20cdb0b92b8f5953d9f1fa4e0e90032087120d`. The three required bound files were read at `bridge/integration` and explicitly compared at both tip SHAs: their Git blob SHAs and contents were identical. The worker branch was created from `fc20cdb0b92b8f5953d9f1fa4e0e90032087120d`, not from `main`. The task metadata's older recorded SHA `b599f4c0e43d5f9bdb2bbc814f7a910db9dc710b` does not equal either observed live tip. Evidence SHA-256 values were calculated over the exact ASCII file bytes using an independently self-tested SHA-256 implementation (known vectors `abc` and empty input).

Source paths:
- `tools/gates.py` — blob SHA `35ef1636327bff63a1774c92ffdab792cad4e467`.
- `tests/test_v2eval/test_evaluation.py` — blob SHA `5408e8cd457ab90e632fc4f7dde4aa436ad8878a`.
- `eval/v2eval/run.py` — blob SHA `e0a426c835051957719eef5cf2ee521ca2d6cad6`.

## Evidence answers

| Request | Answer |
| --- | --- |
| E0 (index 0) | `a1d877939af7e1637e71b617862e24f1d709d4672676cd4df20a0c72691ce521` |
| E1 (index 1), `tools/gates.py:46` | `def canon(o):` |
| E2 (index 2) | `20ff205a28d5f419751f5d98fddc2d180520ae1fc0d20be6df49c94399279b9e` |
| E3 (index 3), `tests/test_v2eval/test_evaluation.py:19` | `class NativeDifferential(unittest.TestCase):` |
| E4 (index 4), `tools/gates.py:650` | `def run_gates(root, names=None):` |
| E5 (index 5), `tools/gates.py:662` | `def receipt(res):` |
| E6 (index 6) | `a48781c021ed5df53580356a705146dac2e7eb10d24725c2c455b31de9ade86d` |
| E7 (index 7), `eval/v2eval/run.py:37` | `def verify_source_seal(dev):` |
| E8 (index 8), `eval/v2eval/run.py:48` | `def write_json(path, data):` |

## Changes

- **MEASURED:** `eval/v2eval/proto1_shard_manifest.py` — SHA-256 `b0334d7bd3bcaf3ca45d9efe3f2306bb916c1ed3866376086d429290cf9b5c3b`. New stdlib-only, pure deterministic planner, strict JSON and source/ledger seals, typed fail-closed refusals, resource and live-capability validation, indivisible-module LPT scheduling, canonical byte/hashes, separate lower-bound diagnostics and exact verifier.
- **MEASURED:** `tests/test_p1_va_shard_manifest_unit.py` — SHA-256 `b4255b0f741a7cff3f120fa161947c73a5ad38034e6e2daceb08354fd0174eea`. Independent handwritten unequal-duration oracle, explicit golden bytes and pinned hashes, coverage/case integrity, source mutation, reversed-input stability, integer and schema negative controls, resource admission, tied modules, oversized intact fixtures, file-state guards and semantic mutants.
- **MEASURED:** `docs/spec/p1_va_shard_manifest.md` — SHA-256 `be65e7e97c5e4f9ceae4c18cb822558541621b1ff47dd967cd27fd60a0e21727`. API, all ordered fields, exact hash domains, refusal codes, source line evidence and trust-boundary notes.
- **CITED:** `.wavemind/bridge/outbox/chatgpt/p1-va-shard-manifest/a1/report.md` — this report.
- **CITED:** `.wavemind/bridge/outbox/chatgpt/p1-va-shard-manifest/a1/result.json` — one-line `bridge-result-v1` delivery and source bindings.

All writes use explicit branch `bridge/p1-va-shard-manifest/a1` and only the five permitted paths. GitHub's file-specific contents API creates an individual commit per file (the task allows this); no branchless tree/commit writes, main modifications or merges were attempted. Each production/test/spec file was read back at the explicit worker ref and its Git blob SHA matched the locally measured SHA exactly.

## Test output observed

**MEASURED — isolated VM fixture mirroring the owned production/test files, not a complete repository checkout.** Executed exactly from that fixture root:

~~~text
python3 -m unittest tests.test_p1_va_shard_manifest_unit
..........................
----------------------------------------------------------------------
Ran 26 tests in 0.030s

OK
~~~

**MEASURED:** Positive fixture durations `13, 7, 3` ns; shard modules `[tests.test_alpha]` and `[tests.test_beta,tests.test_gamma]`, shard loads `13, 10` ns; longest intact module lower bound `13` ns and integer average lower bound `12` ns. Output matched a manually constructed 1,601-byte golden wire manifest, independently pinned suite/ledger/shard/manifest hashes and exact sorted module gate argv.

**MEASURED:** Expected typed MUST-FAIL controls include duplicate JSON keys/cases, absent durations, source changed under old seal, changed duration samples with old ledger seal, missing/extra selection, impossible counts, incompatible/duplicated resources, boolean and floating integers, empty discovery, unknown fields, noncanonical paths, unavailable live capability and noncanonical/tampered manifest. Refusals emitted no manifest; the tests checked unchanged caller inputs and sentinel state/files and zero subprocess/network transport calls.

**MEASURED:** Three applicable semantic mutants, three *assertion* kills (3/3), zero survivors and zero equivalent exclusions: reversed canonical shard-index tie, forged shard field digest, sorted-wire field order in place of prescribed order. Fresh healthy behavior suite before mutants, new suite for each mutant, restoration and green reproof; zero skip/expectedFailure/unexpectedSuccess cases.

## Limitations

**TARGET:** This task implements the A-manifest admission/planning surface only. Host Muse remains responsible for patches; capsules later execute gates. A passing local planner suite is not the authoritative A-completion receipt, harvest or certificate. The host-supplied raw-source snapshot must come from the current trusted checkout; the planner cannot independently attest to the host's claimed Git commit or that its snapshot was acquired from that commit.

**AUSENTE:** Full `vision-engine` repository checkout inside this isolated VM, capsule execution, end-to-end external registration/harvest, consumer receipts, authoritative certificate, real live resource availability and host performance timing. The full-checkout CI **unit gate** is now separately verified in GitHub Actions; that does not certify end-to-end admission, production completion or PR merge/acceptance.

## ABSENT

No additional source-hash or line-evidence requests remain unanswered. End-to-end producer-merged acceptance receipts and harvest/certificate evidence are **AUSENTE**. The full-checkout `python3 -m unittest tests.test_p1_va_shard_manifest_unit` gate evidence is now **MEASURED** in GitHub Actions, but this PR remains collection for downstream validation, not acceptance. No other out-of-scope repository `PRODUCTION_DEFECT` was independently established from the three bound sources.

## Gate rerun (2026-10-21)

**MEASURED:** Re-ran the exact acceptance command in the available local isolated fixture rooted at `/mnt/data/p1_manifest_vm` (Python 3.13.5; **not** a complete clone of `vision-engine`). Exit status **0**. The complete stdout/stderr was:

```text
python3 -m unittest tests.test_p1_va_shard_manifest_unit
..........................
----------------------------------------------------------------------
Ran 26 tests in 0.030s

OK
```

No failed, skipped, expected-failure or unexpected-success tests were reported. Three semantic mutants remained killed by independent tests (3/3), as recorded above. This is VM-only evidence; CI below independently executes the real PR merge checkout.

## CI evidence

**MEASURED, GitHub Actions `bridge-gate` on PR #295** — [pull-request check run](https://github.com/oguirado/vision-engine/actions/runs/39587504331) (head `c696f031393aeb0a70c4191348f92c621b6bf7aa`; triggered by the `result.json` evidence update). **Status:** `completed`; **conclusion:** `success`. [Gate job/check](https://github.com/oguirado/vision-engine/actions/runs/39587504331/job/119179956055) also concluded `success`. The corresponding [push run](https://github.com/oguirado/vision-engine/actions/runs/39587498142) concluded `success`. The GitHub connector returned the actual job record and complete decoded job log.

**Acceptance step excerpt, verbatim from the GitHub log**:

```text
2026-10-21T10:50:33.3012990Z ##[group]python3 -m unittest tests.test_p1_va_shard_manifest_unit
2026-10-21T10:50:33.6827768Z ..........................
2026-10-21T10:50:33.6834411Z ----------------------------------------------------------------------
2026-10-21T10:50:33.6835064Z Ran 26 tests in 0.042s
2026-10-21T10:50:33.6835315Z 
2026-10-21T10:50:33.6835456Z OK
2026-10-21T10:50:33.6836461Z ##[endgroup]
```

**Last 10 nonempty lines of the job log, verbatim** (checkout cleanup includes a Node.js 20 deprecation warning; that warning did not fail the acceptance gate):

```text
2026-10-21T10:50:33.9795615Z [command]/usr/bin/git config --local --name-only --get-regexp core\.sshCommand
2026-10-21T10:50:33.9820865Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'core\.sshCommand' && git config --local --unset-all 'core.sshCommand' || :"
2026-10-21T10:50:34.0262891Z [command]/usr/bin/git config --local --name-only --get-regexp http\.https\:\/\/github\.com\/\.extraheader
2026-10-21T10:50:34.0295804Z http.https://github.com/.extraheader
2026-10-21T10:50:34.0368614Z [command]/usr/bin/git config --local --unset-all http.https://github.com/.extraheader
2026-10-21T10:50:34.0494027Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'http\.https\:\/\/github\.com\/\.extraheader' && git config --local --unset-all 'http.https://github.com/.extraheader' || :"
2026-10-21T10:50:34.1657713Z [command]/usr/bin/git config --local --name-only --get-regexp ^includeIf\.gitdir:
2026-10-21T10:50:34.1661823Z [command]/usr/bin/git submodule foreach --recursive git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T10:50:34.1884476Z Cleaning up orphan processes
2026-10-21T10:50:34.2193134Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

**Scope:** This CI establishes a clean pass of `python3 -m unittest tests.test_p1_va_shard_manifest_unit` on the PR checkout, not host/conductor A-completion or any downstream certificate. Updating this report itself will generate another CI check; that follow-up run must also be inspected independently.
