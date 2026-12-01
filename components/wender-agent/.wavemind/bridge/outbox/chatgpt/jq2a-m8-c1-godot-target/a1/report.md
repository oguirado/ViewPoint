# jq2a-m8-c1-godot-target / a1

## Source evidence
Read task.md, task.json and all named bound sources with the GitHub connector, specifying ref \`bridge/integration\`. At read time this ref resolved to commit \`21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b\`, used as the branch base. The task card mentions older commit \`b97949732e1755f96511d2e66ba8bbecb58e4bc2\`. The canonical session_registry provider was absent.

## Evidence answers
- E0: \`c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858\`
- E1, exact first line:

    # @module {"id":"wa.perceive.godot","layer":1,"owner":"PERCEIVE","deps":["wa.state.schema"],"book":"HB-WA-s1-perceive"}

E0 uses the exact GitHub-returned UTF-8 source bytes with independently checked SHA-256 arithmetic.

## Changes
- \`wender/perceive/godot_adapter.py\`: unchanged-public-signature re-exports and provider-compatible records.
- \`wender/perceive/godot_window_target.py\`: target identity binding, separate base/sidecar validation, per-window T2 byte state and sequence, complete tick trail, 24-record backpressure, frame provenance abstention, gated public executor admission, output-matched receipts.
- \`tests/test_jq2a_m8_c1_godot_target_implementation.py\`: offline positive and mutation controls, including dotted/slash paths, partial/oversized batches, tick retention, frame mismatch, and real executor routing.
- \`docs/spec/jq2a_m8_c1_godot_target.md\`: API, prerequisites, invariant reasoning, source coordinates, blocked limits.
- Outbox \`report.md\` and \`result.json\`: collection evidence.

## Test output observed
VM invocation: \`python3 -m unittest tests.test_jq2a_m8_c1_godot_target_implementation\`.
Result: \`FAILED (errors=1)\`, \`ModuleNotFoundError: No module named 'tests'\`, \`Ran 1 test in 0.000s\`. Project checkout absent in VM; remote GitHub DNS unavailable. No project test executed, and no successful gate is claimed. Existing offline regression modules were similarly unavailable to execute.

## Limitations
The old public validator accepts slash syntax, but target perception requires dotted paths. The synthetic frame-evidence callback cannot certify a native viewport or G-T4/G-T5. Public executor local admission is not game completion. T2 outcomes require matching sequence, requested/applied tick and state hash.

## ABSENT
Session registry provider, native viewport capture, producer-side flush enforcement, integrated identity/stream/ownership/readiness/scheduling prerequisites, live corroboration, successful VM tests and existing-regression results.
