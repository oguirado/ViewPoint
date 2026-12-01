# Proto1 Area A — deterministic suite inventory and shard manifest

**Scope:** proto1.suite-manifest/v1, foundation only. Owner:
wender/learn/proto1_shard_manifest.py (layer 2, LEARN; stdlib-only; no planned
proto1 sibling imports). The module never runs tests and constructs no queue,
process, filesystem, clock, network transport or native frame.

## Actual public entry points and source lines

- **inventory_suite** (line 129): accepts keyword-only cases, source_files,
  repo and source_commit. Each case has case_id, module, resource_class,
  required_capabilities, exclusive_resources and source_path. Canonicalizes
  and seals all sorted case identities, source SHA-256s and capability/resource
  classes. Duplicate IDs and mismatched intra-module profiles are refused.
- **inventory_unittest_suite** (line 177): enumerates an already-loaded
  unittest.TestSuite recursively via TestCase.id(), using independent
  module_declarations. It does not import, execute or discover tests by itself.
  Each module declaration has resource_class, required_capabilities,
  exclusive_resources and source_path.
- **seal_duration_ledger** (line 250): accepts independently supplied module
  measurements, each with module, duration_ns, warm_samples_ns,
  cold_start_samples_ns. At least one positive exact-integer warm and cold
  sample is required per discovered module. duration_ns is exactly the maximum
  of the two series' upper medians; no missing or duplicated durations.
- **plan_lower_bounds** (line 380): accepts inventory, ledger,
  selected_case_ids, explicit requested_shards and current_source_files.
  Returns work_ns, longest_module_ns, average_lower_bound_ns (ceiling), and
  makespan_lower_bound_ns (maximum of average and indivisible span). These
  are mathematical lower bounds, not optimality or measured throughput.
- **plan_shards** (line 399): accepts inventory, ledger, slots,
  current_source_files, selected_case_ids, requested_shards and seed. Builds
  the entire deterministic manifest without executing or publishing anything.
- **validate_manifest** (line 448): verifies each shard field digest,
  whole-manifest digest, freshly supplied source digests and source-bound
  evidence, then recomputes the entire expected schedule. Rehashed forged
  fields are not trusted.
- **canonical_manifest_bytes** (line 470): validates then emits sorted,
  compact UTF-8 JSON with no final newline; no booleans or floats.
- **emit_manifest** (line 476): validates everything before invoking the
  explicit external transport callback once with the canonical bytes. A
  rejection sends nothing. The stable machine-readable error is
  ManifestRefusal.code; ManifestRefusal subclasses ValueError.

## Sealed input and output contracts

The suite inventory schema is proto1.suite-inventory/v1; fields in order:
schema, repo, source_commit, cases, source_files, suite_sha256. Its seal is
SHA-256 over sorted compact UTF-8 JSON of all preceding fields. Caller-supplied
source file SHA-256 values must be independently calculated from actual bytes.
The caller must provide *fresh* current_source_files at each plan, validation,
and publication; a changed file invalidates an old suite seal (STALE_SOURCE).

The ledger schema is proto1.duration-ledger/v1; fields in order: schema,
repo, source_commit, suite_sha256, modules, ledger_sha256. Its seal excludes
only ledger_sha256 and binds each module's duration, both sample series,
repo, source commit and suite identity. Sample inputs are evidence
declarations, not automatically collected host metrics.

Each worker slot declares index, resource_class, capabilities,
exclusive_resources. Capability evidence entries have name, status=PASS,
evidence (nonempty string) and source_commit. Module admission requires
an exact compatible resource_class, every required capability backed by
current declared PASS evidence, and every exclusive resource owned by its
target slot. Each exclusive resource token belongs to at most one slot.
This does not independently certify real hardware, X11 or external gates.

The requested shard count has no default, must be an exact int from 1 to 64
(TARGET ceiling), must be feasible and may never create an empty shard.
The explicit seed is a nonnegative exact integer carried for replay identity,
not for randomized tie-breaking. A selection must contain *all* cases of
each included module: no splitting class/module fixtures or test methods.
Whole modules may be omitted from selection.

Scheduling uses LPT: sort whole modules by descending measured duration,
breaking equal-duration ties by ascending module name. Assign to the
compatible least-loaded shard, breaking equal loads by ascending shard index.
A deterministic bipartite matching feasibility guard prevents choices
that would strand an empty restricted-capability worker. Oversized modules
stay whole, with their lower-bound span exposed via plan_lower_bounds.

The top-level proto1.suite-manifest/v1 fields in **exact emission order**:
schema, repo, source_commit, suite_sha256, duration_ledger_sha256,
planner_version, seed, requested_shards, selected_case_ids, capabilities,
shards, manifest_sha256. Per-shard fields in **exact emission order**:
shard_id, index, resource_class, modules, case_ids,
estimated_duration_ns, required_capabilities, exclusive_resources,
gate_argv, expected_outputs, field_sha256. Indices start at zero; shard IDs
are shard-00, shard-01, etc. gate_argv equals
["python3","-m","unittest",<each sorted whole module>].
expected_outputs is ["unittest:OK"], a symbolic requirement, not a claim
of a runner result. Each digest is SHA-256 over sorted compact UTF-8 JSON
excluding only the digest field being computed. Source commit requires
40 lowercase hex; SHA-256 requires 64 lowercase hex. Numeric values are
exact integer (never bool), nonnegative; no floats are canonical.

## Must-FAIL paths and evidence

Representative exact refusal codes: DUPLICATE_CASE_ID, EMPTY_DISCOVERY,
MISSING_DURATION, MISSING_COLD_START, DURATION_NOT_MEASURED, STALE_SOURCE,
SUITE_SEAL_MISMATCH, DURATION_LEDGER_DIGEST_MISMATCH,
INFEASIBLE_SHARD_COUNT, INCOMPATIBLE_RESOURCE_CLASS,
MISSING_CAPABILITY_EVIDENCE, AMBIGUOUS_EXCLUSIVE_RESOURCE,
PARTIAL_MODULE_SELECTION, FIELD_DIGEST_MISMATCH,
MANIFEST_DIGEST_MISMATCH, MANIFEST_CONTENT_MISMATCH. Publication refusal
happens before queue emission, allocation or other external effects.
An independently constructed byte-for-byte fixture validates complete
manifests and digests, not just internal round trips. Permutations, repeated
seeds, cold start, hand-computed unequal durations, restricted worker matching,
and barrier-forced concurrency were exercised.

**Local VM isolated-overlay gate:** exact command
python3 -m unittest tests.test_p1_wa_shard_manifest_unit:
Ran 18 tests in 0.021s; OK; no skips, expected failures, or unexpected
successes. Initial prototype run contained one harness error constructing
an invalid unittest suite; this fixture was corrected and the gate rerun.
Seven deliberate semantic mutants were attempted and eligible; all seven
were killed (7/7), restored and the same gate rerun successfully.
**AUSENTE:** this environment had no full repository checkout; this local
test cannot certify the required full-checkout, revision-bound gate.
No native frames were used, and host performance metrics remain AUSENTE.

## Bound sources and unresolved facts

At explicit ref bridge/integration, observed commit
9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7:
- tests/test_layers.py:1 identifies a genuine unittest test module.
- wender/learn/multiwin_scorecard.py:172-181 defines positional fields
  TrialReport(rows, outcomes, faults), Scorecard(windows, pooled, metrics,
  violations, passed); :294-310 restricts canonical_bytes to those records.
- wender/perceive/session_registry.py:21,45-61 defines accepted target
  kinds, RegistryError, Handle(kind, canonical_id, generation) and exact
  positive generation checks.

The task metadata recorded an older commit
2dd6e7c5e928cda699c85b436d4e1b3342efcace, rather than the observed
branch head. Source evidence is rebound to the actual ref, not invented.
The external PROTO1_DESIGN document, the full checkout integration gate,
external capability certification and host observed timings are AUSENTE.
A PR is collection for subsequent integration, never acceptance.
