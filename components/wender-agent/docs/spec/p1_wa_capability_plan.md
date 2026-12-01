# P1 / Area A — unittest capability admission and runner

**Status:** implementation proposal for `bridge/integration`; host-side, complete-checkout gate remains **AUSENTE**. This note defines the new owner API in `wender/learn/proto1_capabilities.py`. It does not claim `PROTO1_DESIGN` was available as a tracked source document.

## Bound evidence and separation of concerns

- [`tests/test_repo_conventions.py:25–30`](https://github.com/oguirado/wender-agent/blob/bridge/integration/tests/test_repo_conventions.py#L25-L30) enforces each scanned production module header's `id`, `layer`, `owner`, `deps`, and `book` keys. This new module uses `id=wa.learn.proto1_capabilities`, `layer=2`, `owner=LEARN`, `deps=[]`, `book=HB-WA-s4-learn`.
- [`tools/anchors.py:14,26–32`](https://github.com/oguirado/wender-agent/blob/bridge/integration/tools/anchors.py#L26-L32) defines `scan()` with **no arguments** and parses module metadata on the first line; this owner does not reuse `scan()` to discover test capabilities.
- [`wender/perceive/ladder.py:17,21–27`](https://github.com/oguirado/wender-agent/blob/bridge/integration/wender/perceive/ladder.py#L17-L27) provides the GUI rung map and `choose_rung(capabilities)`. A perception rung does **not** certify the runtime capabilities needed by `unittest` modules. No live GUI or X server is probed.
- Bound original task: `.wavemind/bridge/inbox/gemini-spark/p1-wa-capability-plan/a1/{task.md,task.json}` at `bridge/integration`. Original recorded commit `a932d0c9b85ae4eec7d018489354758d02d38ee9`; source rebind of branch head performed separately before publication.

## Actual public entry points

- `plan_manifest(*, repo, source_commit, duration_ledger_sha256, modules, selected_case_ids, capability_evidence, requested_shards, seed, profile="offline") -> Admission` — checks declarations, selects **entire modules**, collects named blocked obligations, then (only if feasible) emits a sealed manifest. No default shard count is provided.
- `validate_manifest(manifest) -> None` — fail-closed verification of schema, module declarations, exact cases, class, resource aggregation, integer types, digests, and non-overlapping exclusive resources across parallel shards.
- `serialize_manifest(manifest) -> bytes` / `parse_manifest(raw: bytes) -> dict` — canonical representation (emission key order) without trailing newline and independent integrity checks. Parsing refuses duplicate keys, floats and invalid bytes.
- `execute_manifest(manifest, *, capability_evidence, profile, launcher) -> RunResult` — validate the whole manifest and **re-evaluate declared capabilities for every module before any child launch**. The launcher is the only replaceable external execution boundary. It receives `(argv, expected_outputs, case_ids)` and returns `{"returncode": int, "case_ids": [...]}`. A zero return code with missing tests is not success.
- `ContractRefusal.code`, `Admission.exit_code`/`.obligations`, and `RunResult.exit_code`/`.executed_case_ids`/`.launched_shards` are machine-readable; `BlockedObligation(module, capability, reason)` survives unknown/unavailable transitions.

## Input and admission contract

`modules` is a nonempty sequence of strict declarations, each with `module`, `source_path`, `source_sha256`, `case_ids`, `capability_class`, `estimated_duration_ns`, `required_capabilities`, `exclusive_resources`. A module has one of `pure`, `ram`, `capability` classes; only the last can have (and must have) capability dependencies. Cases use exact fully qualified unittest IDs and are owned by exactly one module. `source_path` is a relative `.py` path. The SHA of each source is hex64; commit hex40; ledger SHA hex64. Seed and durations are exact nonnegative integers (`type(x) is int`); requested shards is an explicit positive integer. `bool` is **not** an integer.

`capability_evidence` is independently declared as `{token: true | false | null}`; an **absent** key or `null` yields a named `MISSING_CAPABILITY_EVIDENCE` obligation. `false` yields `CAPABILITY_UNAVAILABLE`, not a drop from the selected suite. Even `true` cannot admit tokens in `LIVE_ONLY` under the offline profile: `OFFLINE_LIVE_REQUIRED` is produced. `profile="live"` still requires explicit true evidence; the library never probes a display, device or network. Unknown/unavailable/offline-live obligations return **exit 4**, no manifest and no child launch. Capability observations can later change to available; the same selected case identities remain present.

Malformed evidence, duplicates, invalid strings and mixed-class declarations are refused **before** planning. A partial selection of an otherwise indivisible module is refused. Exclusive resource overlap forms a connected component of modules that must be **co-located and executed sequentially inside one shard**; modules never split. If those components cannot fill the explicitly requested number of nonempty shards, planning refuses `EXCLUSIVE_RESOURCE_CONFLICT`. More shards than selected modules is `INFEASIBLE_SHARDS`. The planner uses deterministic cost balancing with a seed-based tie-breaker, no global RNG.

## Manifest A-manifest / runner A-runner

Top-level `proto1.suite-manifest/v1` fields **in emission order**:

`schema, repo, source_commit, suite_sha256, duration_ledger_sha256, planner_version, seed, requested_shards, selected_case_ids, capabilities, shards, manifest_sha256`.

Per-shard fields **in emission order**:

`shard_id, index, resource_class, modules, case_ids, estimated_duration_ns, required_capabilities, exclusive_resources, gate_argv, expected_outputs, field_sha256`.

The shard `modules` field includes the entire source-bound module declarations, not names alone, so required capability and exclusive-resource ownership and source-file SHA identities are auditable. The suite seal hashes independent sorted `cases`, `[source_path, source_sha256]` pairs, and `[module, capability_class]` pairs. Shard and manifest SHA-256 seals hash **sorted, compact UTF-8 JSON**, `ensure_ascii=False`, integers (not floating-point), **without newline**, excluding only the seal field being calculated. `serialize_manifest` writes the agreed schema key order. Resource classes may be `mixed` for a heterogeneous shard. The runner asserts exact case coverage from the external launcher (not just exit success), and does not execute any shard if a single preflight obligation remains.

## Refusal and non-vacuity gates

| Refusal / block | Counterexample (must fail, not skip) |
|---|---|
| `MISSING_CAPABILITY_EVIDENCE` | Dependency not observed, or explicitly `None`; named module/capability obligation, exit 4, zero executed tests, zero launches |
| `CAPABILITY_UNAVAILABLE` | Independently declared `false`; remains selected; later `true` permits the same cases |
| `OFFLINE_LIVE_REQUIRED` | Live GUI dependency under offline profile, even if independently marked available |
| `EXCLUSIVE_RESOURCE_CONFLICT` | Two modules sharing an exclusive resource require two parallel shards; cross-shard tamper also refused |
| `MALFORMED_DECLARATION`, `DUPLICATE_DECLARATION`, `CAPABILITY_CLASS_MISMATCH`, `MALFORMED_EVIDENCE` | Bad token/field, duplicate token/resource, class mismatch or non-boolean evidence |
| `INVALID_INTEGER`, `INVALID_DIGEST` | Bool/float/negative integers, non-hex40 commit or non-hex64 digest |
| `PARTIAL_MODULE_SELECTION`, `UNKNOWN_CASE_ID`, `INFEASIBLE_SHARDS` | Incomplete whole module, fabricated test ID or infeasible explicit shard count |
| `INVALID_FIELD_DIGEST`, `INVALID_MANIFEST_DIGEST`, `INVALID_SUITE_DIGEST`, `COVERAGE_MISMATCH` | Resealed missing coverage, source/class drift, tampered integrity or skipped case |
| `RUNNER_CASE_MISMATCH`, `INVALID_RUNNER_RESULT`, `CHILD_FAILED` | A zero-return child with no case identities or an invalid/failed child cannot create success |

## Local VM evidence; acceptance boundary

Run command: `python3 -m unittest tests.test_p1_wa_capability_plan_unit` from an isolated VM package layout using the unmodified first-party `wender` package initializers read at the bound ref. **26 tests, all passing, zero skipped / expected failures / unexpected successes** following restoration. Positive case coverage exercises five discovered cases across three whole modules (pure, RAM, independently declared capability-dependent); each mixed shard retains source SHA, capabilities and exclusive resources. Six independent, local semantic mutants were attempted, six eligible, **six killed**, and the unchanged source passed the gate again. Concurrency is synchronized with a barrier and fixed seed, not sleeps. Local timing is VM only (no host performance claim).

**AUSENTE / unresolved:** a full repository checkout and a host-side revision-bound run of the gate; integration/host acceptance; `PROTO1_DESIGN` as a separately tracked readable document at the bound ref; any host performance baseline, network transport, GUI frame or real child-run telemetry. No screenshots/frames were generated or written to disk. **PRODUCTION_DEFECT:** no external production defect was established by these tests; the full-checkout acceptance gate remains an external obligation rather than a claimed pass.
