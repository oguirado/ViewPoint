# W8-B4 warm-cache job — a1

## Source evidence

Read the task card, task metadata, and all eleven bound source files with the GitHub connector, explicitly at `bridge/integration`. The branch resolved to observed commit `b6bd02c49c855191f51507050054b35521207c1c`, from which the exclusive task branch was created. The task card's older cited commit `7ac74dd3b1b613b12a229941778c660acdb5641d` did not match the live ref; evidence below is from the observed ref, not from the older commit or default branch.

The seat requires a secure 4096-byte capped manifest, parsed with `workerbridge.Parse`, exactly three keys, a true boolean, fixed volume name and lowercase hex64 digest. The seat launch uses `type=volume,src=os_worker_cache,dst=/opt/cache,readonly`. The service sets `W8_CACHE_MANIFEST` to the user's W8 state path.

## Evidence answers

- E0 / request_index 0 / SHA-256 of exact `src/w8seat/config.go` bytes: `5c83547fe60fa99d6009f0ef0987dcba8b25fe7a9cdfe34ce0bdd3cd8388fdb9`
- E1 / request_index 1 / line 67: `	cache, e := secureRead(cacheManifest, 4096, false)`
- E2 / request_index 2 / line 72: `	if e != nil || len(m) != 3 || m["volume"] != "os_worker_cache" || m["read_only"] != true || !hex64.MatchString(str(m["manifest_sha256"])) {`
- E3 / request_index 3 / line 11: `Environment=W8_CACHE_MANIFEST=%h/.local/state/w8/cache-manifest.json`
- E4 / request_index 4 / line 117: `### 3.3 Warm dependency cache volume`

## Changes

- `src/w8warm/warm.go`: strict closed warm recipe and rules decoding; final checked ledger-record selection; explicit approval and host rules prerequisites; immutable checked fill and offline double-measure argv; bounded deterministic listing validation; atomic canonical manifest write and normalized exit codes.
- `src/w8warm/warm_test.go`: table-driven adversarial recipe, containment, receipt and double-measure tests with fake runners and temp directories.
- `cmd/srf-w8-warm/main.go`: `--recipe`, `--ledger`, `--rules`, `--out`, `--dry` and explicit `--approve` operator gate. No automatic approval is inferred from recipe or ledger.
- `cmd/srf-w8-warm/main_test.go`: CLI input and unavailable-prerequisite tests.
- `testdata/w8warm/recipe.json`: pinned warm recipe matching the bound repository fixture.
- `testdata/w8warm/listing.golden.txt`: deterministic UTF-8 regular-file listing fixture.
- `testdata/w8warm/seat-manifest.golden.json`: canonical three-key seat receipt golden.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-b4-warm-cache-job/a1/report.md`: this report.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-b4-warm-cache-job/a1/result.json`: orchestrator result record with null artifact hashes as requested.

## Test output observed

[VM] Container has 5 CPUs (`nproc`) and Go 1.23.2. The repository declares Go 1.26.0. A local text-only staging module used interface-compatible test doubles for `w8builder` and `workerbridge`, NOT the repository's actual dependencies. Per the low-CPU substitution, the command run in that scaffold was:

```text
taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8warm/... ./cmd/srf-w8-warm/...
ok   opensuperficies.local/srf/src/w8warm
ok   opensuperficies.local/srf/cmd/srf-w8-warm
```

[VM] TestRecipeStrict: PASS (unknown top-level and nested field, fractional number, BOM refused).
[VM] TestOperatorAndRulesGates: PASS (missing rules rc 4, missing approval rc 7, invalid pins refused).
[VM] TestFixedArgvAndContainment: PASS (RW fill, exact RO measure, network separation and forbidden argv refused).
[VM] TestDeterministicMeasurementAndManifest: PASS (two identical measurements, exact golden bytes and test-local seat predicate).
[VM] TestUnsafeManifests: PASS (bad digest, symlink and group-writable output, malformed receipt controls).
[VM] TestRunFailuresNeverPublish: PASS (empty, unstable, failed and cancelled passes).
[VM] TestListingInvalid: PASS (unsafe path, mode, missing newline, duplicate row).
[VM] TestHash: PASS.
[VM] TestPlanCopies: PASS.
[VM] TestRequiredFlags: PASS.
[VM] TestMissingRulesNeverLaunch: PASS.
[VM] Each GitHub-published source/fixture file was re-read from the task branch; byte lengths and Adler-32 values matched the staged test files.

## Limitations

The full repository acceptance gate with Go 1.26 and the actual `w8builder` / `workerbridge` implementation was not executed. It remains **AUSENTE**, not a claimed host PASS. No Docker, live cache volume, egress rules, daemon, toolchain resolution, base-image `/opt/w8/warm-fill` executable or seccomp installation were exercised. The runtime availability of `/opt/w8/warm-fill` is **AUSENTE**; operator integration must verify its presence before live warming. No durable manifest was generated from an actual cache. The `JobPlan` type is used for the return from the exported `Plan` function because Go cannot declare a type and a function with the same package-level identifier `Plan`.

## ABSENT

Actual host full-gate outcome; runtime `/opt/w8/warm-fill` availability; operator approval, applied egress rules and live probes; image-verified cache digest and on-host W8 seat startup are AUSENTE. No live acceptance is certified.
