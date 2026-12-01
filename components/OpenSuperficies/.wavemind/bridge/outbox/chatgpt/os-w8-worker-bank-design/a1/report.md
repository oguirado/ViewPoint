# W8 Worker Bank design — collection report

Task: `os-w8-worker-bank-design`; attempt: `a1`; worker: `chatgpt-f`; lease: `lease-64addecd54da5bf3`.

**Collection status:** the requested design, schema and stdlib tests are prepared within the five authorized paths. The exact supplied acceptance command fails locally before importing the tests; the separate test invocation passes all 43 tests. This report preserves that failure. A pull request is collection only, not acceptance.

## Source evidence

- Repository: `oguirado/OpenSuperficies`.
- Requested ref: `bridge/integration`.
- Observed/resolved commit: `593843e5c6009e1481d95965dbb01e55d77c361d`.
- Builder branch: `bridge/os-w8-worker-bank-design/a1`.
- Source mode: `mcp`; nonce: `138a3536203a1daf`.
- Prompt binding: `PROMPT-ID os-w8-worker-bank-design a1 138a3536203a1daf`.

Before any repository mutation, this session inspected the exposed declarations for `mcp__codex_apps__github_fetch_file` (explicit `ref`), `mcp__codex_apps__github_create_branch` (`sha` or `base_ref`), per-file `github_create_file`/`github_update_file` (explicit `branch`), and `github_create_pull_request` (explicit head/base). All four required capabilities were available. The branch was created from the observed commit with `sha` specified, and reading its Git ref confirmed the same commit before file writes.

The two task files were read first at `ref=bridge/integration`. All eight bound files were then read at that explicit ref. Every one of those ten files was fetched again with `ref=593843e5c6009e1481d95965dbb01e55d77c361d`; all Git blob identities matched the branch reads. The local UTF-8/base64-decoded bytes were independently checked using Git blob SHA-1 framing. No default-branch read supplied source evidence.

| File actually read | Matched Git blob SHA |
|---|---|
| `.wavemind/bridge/inbox/chatgpt/os-w8-worker-bank-design/a1/task.md` | `cccbbf0f056047553df917e861d553352b069beb` |
| `.wavemind/bridge/inbox/chatgpt/os-w8-worker-bank-design/a1/task.json` | `70130be16179cdeba97eb36e846f3e2be7f6430b` |
| `AGENTS.md` | `b416c92077c17aaa6e4da18daa19d03108071093` |
| `INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md` | `25e96772dd4a2a80bf2c4ed28476644a313d541a` |
| `docs/CU_W4.md` | `e607cf347e38102b799ff7bd445341592306380c` |
| `docs/CU_W6A.md` | `db87c533e4a96e93ae244b1fb25c0728f58c45c5` |
| `docs/CU_KNOWN_LIMITATIONS.md` | `6ad400b00560585e45355e7bb2d1ebfcdd93e997` |
| `docker/cu/entrypoint-cu.sh` | `e89067f5816d2d76b6bc420adf6feaa17e5f2c1e` |
| `docker/cu/exec-umask.sh` | `308c62a8e0d7dba9dc6fe95c1e791551435c8046` |
| `scripts/cu/run_suite.sh` | `6cff9b0b6163201bfcb9e642f57e5d564e971904` |

All repository fact citations in the design are `path:line` at the observed commit. A source-reference bounds check found 66 citations and no invalid source ranges after correcting its diagnostic matcher. The source files remained unchanged locally.

### Conflicts resolved under the operator instruction

1. The task card and metadata record the earlier source commit `c7b4f9900b20dce5dcb36b7d59e1a7aaa2572bbb` (`.wavemind/bridge/inbox/chatgpt/os-w8-worker-bank-design/a1/task.md:12-21`; `.wavemind/bridge/inbox/chatgpt/os-w8-worker-bank-design/a1/task.json:1`). The operator explicitly required resolving the requested ref in this session, so the branch and citations bind to `593843e5c6009e1481d95965dbb01e55d77c361d`.
2. `AGENTS.md:8` prescribes generic `web/<tool>/<task-id>` branches. The operator authorizes the exact bridge branch and five-file surface for this task; that instruction controls.
3. The microVM research includes rc 1/126 and disk-unspecified writable overlays (`INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md:127-133`, `INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md:509-533`, `INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md:832-843`). The design instead requires normalized rc 0/2..7, read-only roots and RAM-only mutable state, consistent with the operator and `AGENTS.md:14-16`.
4. The research hardware descriptions and the W6a historical/live appendices are qualified rather than presented as fresh W8 measurements (`INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md:13`, `INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md:375-398`; `docs/CU_W6A.md:3`, `docs/CU_W6A.md:31`, `docs/CU_W6A.md:34`).

## Evidence answers

### E0 — request_index 0

Exact-byte SHA-256 of `INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md` at the resolved `bridge/integration` commit:

```text
db4efe99984235b27cfb672fe45096247f64649daab8bad0f688fbcd0a116579
```

The connector returned base64 encoding. It decoded to 49545 bytes with Git blob `25e96772dd4a2a80bf2c4ed28476644a313d541a`; hashing used those bytes without newline conversion.

### E1 — request_index 1

Verbatim `docs/CU_W4.md:1`, without the line terminator:

```text
# Computer Use (cubook) — W4 operator page (campaign os-cu-0, wave 4)
```

## Changes

| Authorized file | Purpose |
|---|---|
| `docs/design/W8_WORKER_BANK.md` | Defines headless Docker admission, UID/rootfs/capability/resource policy, fresh pinned RAM checkout, network-none and per-task allow-list handling, one task/one capsule, shared web/OS task and receipt transport, optional xpra UI, existing-VMM phases, threat model, failure handling, and measurable phased targets. Separates current repository facts from proposed behavior and observed results from targets. |
| `contracts/worker/os.cu.worker-task.v1.schema.json` | JSON Schema 2020-12 with closed task and receipt alternatives and a separate seat-grant definition. Portable task fields remain unchanged across backends; receipts bind identities, source commit, hashes, nonce, raw/normalized gate status, branch XOR patch, resource/evidence observations and cleanup. |
| `contracts/worker/tests/test_worker_task_schema.py` | 43 stdlib unittest methods plus MUST-FAIL subtest matrices; interprets the actual schema’s strict supported keyword subset and demonstrates cross-document invariants. Tests web/Docker/UI/Firecracker/cloud-hypervisor fixtures, safe failures, narrowing grants, malformed specs/receipts, replay, budgets, bool/int distinctions and unknown keywords. Direct runner normalizes its own errors while retaining external unittest failures. |
| `.wavemind/bridge/outbox/chatgpt/os-w8-worker-bank-design/a1/result.json` | Exact bridge-result-v1 skeleton, unchanged task/lease identifiers, MCP source binding with nonce, both evidence answers, all five artifact paths and null SHA-256 fields. One line with no trailing newline. |
| `.wavemind/bridge/outbox/chatgpt/os-w8-worker-bank-design/a1/report.md` | This source/evidence/change/test/limitation report, including the unresolved exact-gate discovery failure. |

No package marker is added. No runtime implementation, runner modification, image build, protected protocol/state/inbox edit, merge, branch-protection change or other agent outbox change is part of this work.

## Test output observed

Environment: Python 3.12.14 in a staged local copy containing the bound source files and authorized deliverables. These are local structural-fixture results, not target-host runtime or performance evidence. Durations below are raw [VM] unittest output, not W8 benchmark claims.

### Final checks on the exact staged deliverable bytes

Command:

```sh
python3 -B -m unittest discover -s contracts/worker/tests -t . && test -s docs/design/W8_WORKER_BANK.md
```

Observed raw return code: **1**.

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/__main__.py", line 18, in <module>
    main(module=None)
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/main.py", line 104, in __init__
    self.parseArgs(argv)
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/main.py", line 130, in parseArgs
    self._do_discovery(argv[2:])
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/main.py", line 253, in _do_discovery
    self.createTests(from_discovery=True, Loader=Loader)
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/main.py", line 160, in createTests
    self.test = loader.discover(self.start, self.pattern, self.top)
                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/loader.py", line 308, in discover
    raise ImportError('Start directory is not importable: %r' % start_dir)
ImportError: Start directory is not importable: '/workspace/scratch/0fbfc98e6430/os-w8-worker-bank-design/contracts/worker/tests'
```

Command:

```sh
python3 -B -m unittest discover -s contracts/worker/tests
```

Observed raw return code: **0**.

```text
...........................................
----------------------------------------------------------------------
Ran 43 tests in 0.229s

OK
```

Command:

```sh
test -s docs/design/W8_WORKER_BANK.md
```

Observed raw return code: **0**.

```text
(no output)
```

The exact command failed before the test module was loaded, so its `&& test -s ...` half was not reached. The independent document-size check passed. Alternate discovery executes the tests but does not satisfy or replace the exact command.

Python 3.12’s installed `unittest/loader.py` checks for `start_dir/__init__.py` before loading tests when `-t .` names a different top directory (local source lines 276-280 and 307-310). The bound `contracts` directory contained only `cubook`; the authorized new worker test directory has no marker. `contracts/worker/tests/__init__.py` is outside the exclusive surface. No import workaround or hidden package creation was used.

### Additional observed direct-run and failure-path checks

All retained stdout/stderr from the schema worker follow. Its first full implementation run was green; the failing self-test is intentional. The exact discovery failure is real and remains unresolved.

#### initial

Command/probe: `python3 -B contracts/worker/tests/test_worker_task_schema.py`; observed rc **0**.

```text
stderr:
test_authorized_seat_may_narrow_allowlist_or_deny_all (__main__.GoodExamples.test_authorized_seat_may_narrow_allowlist_or_deny_all) ... ok
test_child_exit_one_is_preserved_and_normalized_to_five (__main__.GoodExamples.test_child_exit_one_is_preserved_and_normalized_to_five) ... ok
test_cleanup_and_storage_violations_can_be_reported_as_failure (__main__.GoodExamples.test_cleanup_and_storage_violations_can_be_reported_as_failure) ... ok
test_empty_policy_is_deny_network_and_not_mutated (__main__.GoodExamples.test_empty_policy_is_deny_network_and_not_mutated) ... ok
test_explicit_allowlist_requires_matching_seat_and_observation (__main__.GoodExamples.test_explicit_allowlist_requires_matching_seat_and_observation) ... ok
test_failed_gate_signal_timeout_cancel_oom_keep_raw_status (__main__.GoodExamples.test_failed_gate_signal_timeout_cancel_oom_keep_raw_status) ... ok
test_no_change_result_and_empty_write_surface (__main__.GoodExamples.test_no_change_result_and_empty_write_surface) ... ok
test_patch_and_delete_manifest (__main__.GoodExamples.test_patch_and_delete_manifest) ... ok
test_prelaunch_refusal_has_null_partial_observations (__main__.GoodExamples.test_prelaunch_refusal_has_null_partial_observations) ... ok
test_same_task_unchanged_on_web_headless_ui_and_both_vmms (__main__.GoodExamples.test_same_task_unchanged_on_web_headless_ui_and_both_vmms) ... ok
test_source_sha_line_request_and_available_host_metric (__main__.GoodExamples.test_source_sha_line_request_and_available_host_metric) ... ok
test_unknown_child_and_cleanup_require_indeterminate_receipt (__main__.GoodExamples.test_unknown_child_and_cleanup_require_indeterminate_receipt) ... ok
test_changed_manifest_cannot_claim_base_commit_or_duplicate_path (__main__.MustFailBindings.test_changed_manifest_cannot_claim_base_commit_or_duplicate_path) ... ok
test_duplicate_semantic_paths_and_request_ids (__main__.MustFailBindings.test_duplicate_semantic_paths_and_request_ids) ... ok
test_evidence_and_code_caps_are_separate_and_bounded (__main__.MustFailBindings.test_evidence_and_code_caps_are_separate_and_bounded) ... ok
test_false_gate_normalization_is_refused_but_raw_one_is_not_lost (__main__.MustFailBindings.test_false_gate_normalization_is_refused_but_raw_one_is_not_lost) ... ok
test_future_stale_unordered_expired_and_replayed_receipts (__main__.MustFailBindings.test_future_stale_unordered_expired_and_replayed_receipts) ... ok
test_gate_ttl_and_nested_git_write_paths_are_refused (__main__.MustFailBindings.test_gate_ttl_and_nested_git_write_paths_are_refused) ... ok
test_invalid_lease_interval_and_resource_grant (__main__.MustFailBindings.test_invalid_lease_interval_and_resource_grant) ... ok
test_log_count_digest_and_truncation_must_agree (__main__.MustFailBindings.test_log_count_digest_and_truncation_must_agree) ... ok
test_missing_metrics_over_target_and_wrong_provenance (__main__.MustFailBindings.test_missing_metrics_over_target_and_wrong_provenance) ... ok
test_network_grant_and_observation_cannot_escalate (__main__.MustFailBindings.test_network_grant_and_observation_cannot_escalate) ... ok
test_resource_and_headless_observation_mismatches (__main__.MustFailBindings.test_resource_and_headless_observation_mismatches) ... ok
test_sha_answer_must_match_observed_source_on_success (__main__.MustFailBindings.test_sha_answer_must_match_observed_source_on_success) ... ok
test_source_observation_and_evidence_completeness (__main__.MustFailBindings.test_source_observation_and_evidence_completeness) ... ok
test_stale_digest_identity_repo_and_backend_mutants (__main__.MustFailBindings.test_stale_digest_identity_repo_and_backend_mutants) ... ok
test_failure_cannot_advertise_success_output (__main__.MustFailStructural.test_failure_cannot_advertise_success_output) ... ok
test_network_endpoint_mutants (__main__.MustFailStructural.test_network_endpoint_mutants) ... ok
test_receipt_mutants (__main__.MustFailStructural.test_receipt_mutants) ... ok
test_receipt_required_fields_and_no_extra_success_flag (__main__.MustFailStructural.test_receipt_required_fields_and_no_extra_success_flag) ... ok
test_required_fields_and_unknown_keys_at_each_level (__main__.MustFailStructural.test_required_fields_and_unknown_keys_at_each_level) ... ok
test_seat_is_not_a_portable_task_or_root_receipt (__main__.MustFailStructural.test_seat_is_not_a_portable_task_or_root_receipt) ... ok
test_task_mutants (__main__.MustFailStructural.test_task_mutants) ... ok
test_unknown_cleanup_cannot_be_a_known_failure_or_operator_decision (__main__.MustFailStructural.test_unknown_cleanup_cannot_be_a_known_failure_or_operator_decision) ... ok
test_unsafe_path_mutants (__main__.MustFailStructural.test_unsafe_path_mutants) ... ok
test_bool_integer_const_enum_and_unique_items (__main__.ValidatorBehavior.test_bool_integer_const_enum_and_unique_items) ... ok
test_canonical_binding_is_order_independent_and_content_sensitive (__main__.ValidatorBehavior.test_canonical_binding_is_order_independent_and_content_sensitive) ... ok
test_draft_and_closed_objects (__main__.ValidatorBehavior.test_draft_and_closed_objects) ... ok
test_duplicate_keys_floats_nan_and_non_json_are_refused (__main__.ValidatorBehavior.test_duplicate_keys_floats_nan_and_non_json_are_refused) ... ok
test_if_else_and_ref_siblings_are_enforced (__main__.ValidatorBehavior.test_if_else_and_ref_siblings_are_enforced) ... ok
test_oneof_requires_exactly_one_and_allof_applies_all (__main__.ValidatorBehavior.test_oneof_requires_exactly_one_and_allof_applies_all) ... ok
test_unsupported_keyword_and_reference_are_refused (__main__.ValidatorBehavior.test_unsupported_keyword_and_reference_are_refused) ... ok
test_validator_reads_actual_required_and_minimum (__main__.ValidatorBehavior.test_validator_reads_actual_required_and_minimum) ... ok

----------------------------------------------------------------------
Ran 43 tests in 0.242s

OK
```

#### alternate

Command/probe: `python3 -B -m unittest discover -s contracts/worker/tests`; observed rc **0**.

```text
stderr:
...........................................
----------------------------------------------------------------------
Ran 43 tests in 0.240s

OK
```

#### exact

Command/probe: `python3 -B -m unittest discover -s contracts/worker/tests -t . && test -s docs/design/W8_WORKER_BANK.md`; observed rc **1**.

```text
stderr:
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/__main__.py", line 18, in <module>
    main(module=None)
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/main.py", line 104, in __init__
    self.parseArgs(argv)
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/main.py", line 130, in parseArgs
    self._do_discovery(argv[2:])
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/main.py", line 253, in _do_discovery
    self.createTests(from_discovery=True, Loader=Loader)
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/main.py", line 160, in createTests
    self.test = loader.discover(self.start, self.pattern, self.top)
                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/loader.py", line 308, in discover
    raise ImportError('Start directory is not importable: %r' % start_dir)
ImportError: Start directory is not importable: '/workspace/scratch/0fbfc98e6430/os-w8-worker-bank-design/contracts/worker/tests'
```

#### selftest_fail

Command/probe: `python3 -B contracts/worker/tests/test_worker_task_schema.py --selftest-fail`; observed rc **5**.

```text
stderr:
unittest.case.FunctionTestCase (intentional_failure) ... FAIL

======================================================================
FAIL: unittest.case.FunctionTestCase (intentional_failure)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/0fbfc98e6430/os-w8-worker-bank-design/contracts/worker/tests/test_worker_task_schema.py", line 1069, in intentional_failure
    raise AssertionError("intentional runner failure fixture; expected process rc 5")
AssertionError: intentional runner failure fixture; expected process rc 5

----------------------------------------------------------------------
Ran 1 test in 0.002s

FAILED (failures=1)
```

#### usage

Command/probe: `python3 -B contracts/worker/tests/test_worker_task_schema.py --unknown`; observed rc **2**.

```text
stderr:
usage: test_worker_task_schema.py [--selftest-fail]
```

#### preflight-missing

Command/probe: `Isolated /tmp copy: direct runner with missing schema`; observed rc **5**.

```text
stderr:
E_GATE worker_schema_load FileNotFoundError(2, 'No such file or directory')
```

#### preflight-malformed

Command/probe: `Isolated /tmp copy: direct runner with malformed schema`; observed rc **5**.

```text
stderr:
E_GATE worker_schema_load ValidationError('Expecting value: line 1 column 11 (char 10)')
```

#### preflight-non_utf8

Command/probe: `Isolated /tmp copy: direct runner with non-UTF8 schema`; observed rc **5**.

```text
stderr:
E_GATE worker_schema_load UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid start byte')
```

### Other diagnostic observations

- Source-byte verification: all ten Git blob hashes matched their MCP-returned blob identities; source hashes remained unchanged.
- Citation check: an initial broad regex returned rc 5 after treating Docker `--ulimit core=0:0` and `DISPLAY=:100` as source citations. Restricting the diagnostic matcher to the ten actual source paths returned rc 0: 66 valid citations, zero out-of-range source references. The document citations themselves did not need repair.
- Interpreter/discovery reviewer: a temporary one-test reproduction returned raw rc 1 for exact discovery without a marker, rc 0 without `-t .`, and rc 0 after a marker was added only to the isolated reproduction. No repository marker was created. Its direct intentional failure mapped to 5. Default Python was 3.12.14; `/usr/bin/python3` was 3.12.3; no Python 3.14 interpreter was found in the inspected standard locations.
- Auxiliary reviewer inventory initially returned rc 2 for filesystem-loop/dangling-link diagnostics; a targeted interpreter inventory returned rc 0. An early read of the not-yet-created test file returned rc 2/file-not-found; later review and the passing final test runs used the completed file.
- A static import check confirmed that the test file imports only `copy`, `hashlib`, `json`, `pathlib`, `re`, `sys` and `unittest`. No third-party package is imported or required.

## Limitations

1. **Exact supplied gate unresolved.** Python 3.12 package discovery fails before importing tests. Fixing it requires either a separately authorized package marker or an orchestrator-approved gate/packaging decision. This task does not broaden the file surface or claim acceptance.
2. The stdlib helper intentionally implements a strict subset of JSON Schema validation keywords, refusing unsupported keywords. This is not full draft-2020-12 validator certification. It demonstrates structural and cross-document rules, not authenticated runtime facts.
3. No Docker capsule, microVM, browser, X server, GPU, live network test, image build or target-host performance measurement was run. Full `scripts/cu/gates.sh` / `scripts/cu/run_suite.sh` were not executed in this bound-source subset; no full-suite pass is claimed.
4. The actual Web Bridge `auto_ingest` implementation was not among the bound files. The design requires adapter parity against that verifier; it does not claim that the existing verifier already accepts this proposed schema.
5. Real isolation, safe mounts/links, source/output bytes, authenticated receipts, lease ownership, network broker enforcement, code export checks and cleanup require a trusted runtime/consumer. Mutually consistent fixture JSON cannot prove those properties.
6. The design explicitly recognizes that extension/magic scans cannot prove arbitrary source text is free of encoded frames. Unknown/suspicious payloads must remain in RAM and be refused; stricter persistence requirements need a separately authorized review path.
7. The VMM backend, effective host capabilities, image/toolchain inventory, no-swap guarantees and throughput/latency targets remain future qualification work. No custom VMM or speculative Rust hot path is implemented.

## ABSENT

- No evidence answer is ABSENT: both requested values were read/computed from the exact bound files.
- Full `auto_ingest` implementation/API/compatibility evidence: not established from the bound files.
- Target-host Docker/KVM/xpra runtime validation and measured W8 performance: absent.
- A passing run of the exact supplied collection gate: absent; observed failure is preserved above.
- A complete repository checkout and full CU-suite execution in this session: absent.

READY_FOR_COLLECTION os-w8-worker-bank-design a1
