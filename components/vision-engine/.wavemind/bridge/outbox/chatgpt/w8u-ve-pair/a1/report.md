# W8U vision-engine pair owner — a1 report

## Source evidence

- GitHub connector read `oguirado/vision-engine` at explicit ref `bridge/integration`, observed head **5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b**.
- Required task card: `.wavemind/bridge/inbox/chatgpt/w8u-ve-pair/a1/task.md` and task metadata `task.json` at the same ref.
- Bound source files: `vadapt/xfb.py` (Git blob b8a92fc11ab27489bcd51447dc96a33c791613c6) and `tests/test_xfb.py` (Git blob 0e5cf2a419b72eff602c8f08d7dd8644f860097f) at the explicit integration ref.
- The first line of the operator-supplied instruction is **PROMPT-ID w8u-ve-pair a1 2f2e965e50092ddd**. Source_binding mode is `mcp`.
- Contract cross-check: `oguirado/OpenSuperficies` `bridge/integration` at **f4d479e789f16b643201ad839654ce916bd0450e**. A `w8u-os-contract` task was dispatched, but no accepted merged contract and its mandatory cross-language evidence were found in that revision.
- Branch created from the observed `vision-engine` head: **bridge/w8u-ve-pair/a1**. All GitHub writes named that branch explicitly.

## Evidence answers

- **E0 / request_index 0** — exact bytes of `vadapt/xfb.py` at `bridge/integration`, SHA-256: `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`.
- **E1 / request_index 1** — verbatim line 70 of `vadapt/xfb.py`, without terminator: `def validate_frame(buf, width=None, height=None):`.

## Changes

1. `vadapt/w8u_pair.py` — new production-side isolated owner: closed capture-mode selector; per-session explicit metadata and record bounds; owned canonical RGB24 evidence, native XWD parsing/checks and two-leg hash comparison; externally injected grab completion verifier; guarded atomic publication after checked ungrab and cancellation; no automatic fallback.
2. `tests/test_w8u_ve_pair_unit.py` — 19 offline public-path `unittest` behaviors with exact nonempty `MANDATORY_CASES`: positive grabbed pair, moving/tearing source, independently verified sender completion, bad SHA, failed ungrab, expiry, cancellation, invalid XWD bit order, metadata and record caps, no last-good reuse.
3. `docs/spec/w8u_ve_pair.md` — bound coordinates, caller/producer/verifier boundaries, refusal predicates, explicit AUSENTE contract list, and scope of VM test evidence.
4. `.wavemind/bridge/outbox/chatgpt/w8u-ve-pair/a1/report.md` — this source and test report.
5. `.wavemind/bridge/outbox/chatgpt/w8u-ve-pair/a1/result.json` — result identifiers, nonce, source binding, E0/E1 answers and artifact inventory; committed last.

Commit/readback evidence for the new source and tests: source blob `456cd7a65c30a80ba95c5950bbd2bc0cafc8af20`, tests blob `b538a842d1dc249d1150288e70eccc51bd374f0b`. Each is byte-identical to its VM-tested copy. The docs readback blob is `5bab37f759d1d2afee7b7f0bc805ee4ce7530c17`. No files outside the five authorized paths have been changed by this task.

## Test output observed

Offline isolated VM directory with a faithful stand-in for selected public `vadapt.xfb` seams, not a full repository checkout:

```
python3 -m unittest tests.test_w8u_ve_pair_unit
Ran 19 tests in 0.003s
OK
```

Then executed the exact mandatory-test gate expression supplied in the task after the unittest command. All 19 cases ran normally, no skipped tests, expected failures or unexpected successes:

```
Ran 19 tests in 0.002s
OK
```

**VM only; timings are VM, not host.** The source/test blob equivalence confirms the branch contains exactly the new code exercised in this VM. This does **not** certify the complete bridge/integration checkout, cross-language transport, merged production owner or conductor acceptance.

## Limitations

- The owner contract prerequisite is unverified, so neither schema IDs, numeric END error codes, exact cross-language digest byte domains nor normative XWD metadata limits have been assumed. No W8UF/W8UC/W8UH/W8UE wire serializer, credit manager, input action, remote X11 capture or socket/process code was added.
- The new RGBEvidence is an in-memory primitive. Publisher atomicity, capacity reservation, authentication, frame binding and storage/consumer lease semantics must come from accepted dependent owners.
- Complete checked gate **against the actual full current bridge/integration repository** was not runnable in the isolated VM because a complete authenticated repository checkout was not available. The positive smoke gate is not acceptance. The conductor must rerun at accepted owner revisions.

## ABSENT

- Accepted revision-bound `w8u-os-contract` with all mandatory schemas/kinds/codes/byte domains, cross-language positives and refusals: **AUSENTE** at the inspected integration revision.
- Authoritative full-repository VM checked gate, host timings, external sender attestation, X server integration and cross-language conformance evidence: **AUSENTE**.
- No claim of final W8U transport acceptance, complete production integration, or merged PR is made.
