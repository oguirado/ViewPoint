# p1-va-duration-ledger / a1 — builder report

## Source evidence

- **MEASURED:** Used the connected GitHub MCP to fetch `.wavemind/bridge/inbox/gemini-spark/p1-va-duration-ledger/a1/task.md` and `task.json`, explicitly at `bridge/integration`, before inspecting other source files.
- **MEASURED:** Fetched the exact text of `tools/gates.py` explicitly at `bridge/integration`. Git blob SHA-1 was `35ef1636327bff63a1774c92ffdab792cad4e467`. SHA-256 of its UTF-8 bytes, including its terminal newline, was independently computed as `a1d877939af7e1637e71b617862e24f1d709d4672676cd4df20a0c72691ce521` (35,149 bytes).
- **MEASURED:** The GitHub ref `refs/heads/bridge/integration` resolved to `f998fb90cec9b51b2d83991f1843e7d8773607eb` when read. The task metadata instead says `10ad4ff561d8c2d7d09442d5e70f587e25e09fb1`; **these commits differ**. This report binds the live ref read, not an unverified assumption that the original task commit remained the branch head.
- **CITED:** `tools/gates.py` line 46 is `def canon(o):`, line 650 is `def run_gates(root, names=None):`, and line 662 is `def receipt(res):`. `canon` adds a newline and is not the stricter proto1 canonicalization contract. No unmerged planner sibling was imported.

## Evidence answers

| Request | Answer |
| --- | --- |
| E0 / index 0 | `a1d877939af7e1637e71b617862e24f1d709d4672676cd4df20a0c72691ce521` |
| E1 / index 1 | `def canon(o):` |
| E2 / index 2 | `def run_gates(root, names=None):` |
| E3 / index 3 | `def receipt(res):` |

## Changes

- **TARGET:** `eval/v2eval/proto1_durations.py` — standalone Python-stdlib implementation with documented public signatures, exact integer schema and seals for `proto1.duration-sample/v1` and `proto1.duration-ledger/v1`, duplicate-key rejection, strict JSON bytes, typed refusal codes, detached caller snapshots, transactional duration-ledger admission, blocked-capability obligations, and real `unittest` probes. `collect_cold_start` executes every module in a fresh Python interpreter and retains failed/censored observations with their reasons, without accepting them as successful planning samples.
- **TARGET:** `tests/test_p1_va_duration_ledger_unit.py` — independent handwritten JSON-byte/hash oracles, deliberately unequal deterministic arithmetic fixtures (101 and 239 ns, not host measurements), real two-case positive unittest timing, real fresh-process cold-start probes, must-fail controls for missing samples, missing timing, zero cases, changed source, bool/negative/float timings, conflicted duplicates, unsuccessful probes, malformed seals, unavailable capabilities, subprocess crashes, and polluted output. Refusals check exact codes and preserve input and admission state.
- **TARGET:** `.wavemind/bridge/outbox/gemini-spark/p1-va-duration-ledger/a1/result.json` — single-line collection manifest with the required identifiers, nonce, current observed source commit, and four null artifact SHA entries.
- **TARGET:** `.wavemind/bridge/outbox/gemini-spark/p1-va-duration-ledger/a1/report.md` — this evidence and execution report.

## Test output observed

- **MEASURED:** The exact command `python3 -m unittest tests.test_p1_va_duration_ledger_unit` executed from a local standalone overlay root and returned `Ran 30 tests in 8.780s` followed by `OK` on the final unmodified-source reproof. The outer suite had zero skips, zero expected failures, zero unexpected successes, zero failures, and zero errors. The purposely failed/skipped/expected-failure *nested test modules* were executed and captured as probe records; they were not skips or failures of the outer gate.
- **MEASURED:** A healthy run passed before introducing mutations. Ten fresh, behavior-suite executions in separate isolated directories, each containing a single semantic production mutation and the same unit-test module (without a mutation driver in the test suite), produced **10/10 assertion-based kills**: M1 forged constant digest, M2 missing timing converted to null, M3 negative boundary weakened, M4 failed probes admitted, M5 conflicting duplicate overwritten, M6 skipped probe treated as passed, M7 capability obligation ignored, M8 missing lookup returned zero, M9 zero cases admitted, M10 source seal ignored. Each mutant returned nonzero and at least one `FAIL:` assertion, with zero `ERROR:` outcomes. **Survivors: 0; equivalent exclusions: 0.** After the mutation sequence, the untouched implementation was rerun and returned `Ran 30 tests in 8.780s`, `OK`.
- **MEASURED:** Timing values collected by the positive-control probes are observations from this Linux VM only, not host or planner timing baselines. The separate 101/239-ns vectors are supplied deterministic inputs and are not represented as observed clocks.

## Limitations

- **CITED:** The requested Area A foundation does not produce `proto1.suite-manifest/v1`, shard placement, receipt harvesting, or downstream certificates. Those are downstream concerns and cannot be represented as accepted by this producer.
- **CITED:** This attempt actually runs through the connected ChatGPT GitHub MCP, not the Gemini Spark custom server named in the task's routing metadata. The required `agent`, `surface`, and other task identifiers are copied unchanged for collection, without claiming a Gemini runtime.
- **MEASURED:** Fresh-process timing brackets unittest import/discovery and test execution; Python interpreter startup overhead is not included. SHA-256 authenticates serialized content only; the caller remains responsible for supplying an authoritative `source_commit` and declaring genuine live capabilities. The journal's in-process provenance token distinguishes its own real probe results from synthetic arithmetic samples, but it is not a remotely attested signature.
- **AUSENTE:** This sandbox did not contain a full `vision-engine` checkout at the current GitHub ref. The exact unit-test gate passed in a source-only local overlay with the two owned Python files and package initializers, **not** in the full checkout. Full-checkout integration/CI gate results and host-collected duration values are therefore unverified and must not be reported as accepted. No X, Xvfb, Docker, network probe, fixture/log image, or planner sibling was used in tests.

## ABSENT

- Full-checkout gate receipt against the exact current GitHub `bridge/integration`: **AUSENTE** (local overlay passed; repository-wide execution unavailable).
- Host timings and host capability survey: **AUSENTE** (VM probes only).
- Authoritative downstream planner, shard, harvest, and certificate acceptance: **AUSENTE**.
