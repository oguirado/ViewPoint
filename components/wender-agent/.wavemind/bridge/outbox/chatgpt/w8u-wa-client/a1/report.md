# Worker report — w8u-wa-client / a1

## Status: PREPARED / HOLD (not ACCEPT)

Builder-owned implementation, gate source, design note and both outbox
deliverables are now published to branch `bridge/w8u-wa-client/a1`,
in one existing PR #202 targeting `bridge/integration`. The five paths
are the entire PR diff. No changes to main or another owner's paths;
no merge. The production lane owners and host acceptance remain
unverified, so this report does not certify ACCEPT.

An initial test-file write was refused with the exact connector error:
> This tool call was blocked by OpenAI's safety checks. Please double check what you are sending.

After the user's explicit continuation, a separately reviewed finite
test module was published successfully by the authorized GitHub
create_file action and read back from the writer branch. This resolves
the **publication** blocker; it does not waive any acceptance gate.

## Source evidence

The attached prompt, task card and metadata identified
`oguirado/wender-agent` at explicit ref `bridge/integration`.
GitHub connector reads in this task observed source commit
`0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` and read
`wender/act/actor.py`, `wender/act/window_scheduler.py`,
`wender/perceive/session_registry.py` and both task files at that
ref. The input task card's `6adb608209ff1414b990b3192b9f27c39eedfb3e`
was not the observed branch head. This writer branch was created from
the commit actually observed. A later `bridge/integration` revision
`5a2644e752ebf5551705ab8205bef4f6eecd2a11` changed only
another task's inbox files; no overlapping owned changes were seen.

Source-binding evidence line: PROMPT-ID w8u-wa-client a1 37b7dba396ede235

## Evidence answers

E0 / request_index 0: SHA-256 of exact bytes in
`wender/act/actor.py` at the bound ref:
`39b8c97fab628a9902c6babb53af93401b72a03ac31d93558ab700db0e7c9314`

E1 / request_index 1: Exact verbatim line 17 without terminator:
`def choose_path(available):`

The 64-digit SHA-256 algorithm used was independently checked with
the standard `abc` known-answer vector. GitHub blob SHA-1 for the
source file was `a50f17e4a1876dcd11d0e397eb6b5e0da29a7e0f`.

## Changes (all permitted paths)

- `wender/act/w8u_client.py` — finite, injected step helper. Validates
  canonical closed requests and replies, operation variants, byte
  limits, trusted seat/frame identity, host writer/actor/focus fence,
  result correlation, exact EOF, independent applied outcomes and
  quarantine on uncertain emission. Readback blob SHA-1:
  `c886938600c61527b12dab93df85fbbf43c71576`.
- `tests/test_w8u_wa_client_unit.py` — single owned gate with 19
  positive and must-refuse tests, host fence and registry controls,
  one-byte UTF-8 response splits, EOF, event/open/close counts, lost
  ACK, no new-ID retry and scoped disk-sink spy. Readback blob SHA-1:
  `1814770fd0984c573084bf3a0f82cd120e372806`.
- `docs/spec/w8u_wa_client.md` — interfaces, source file/line
  citations, error invariants, gate evidence, owner prerequisites.
- `.wavemind/bridge/outbox/chatgpt/w8u-wa-client/a1/report.md` —
  this factual progress, failure and limitation report.
- `.wavemind/bridge/outbox/chatgpt/w8u-wa-client/a1/result.json` —
  one-line exact-key artifact/evidence binding, with SHA-256 null
  for each artifact as requested by the task schema.

## Test output observed

Exact command from the local VM repository-shaped workspace:

```text
python3 -m unittest tests.test_w8u_wa_client_unit
...................
----------------------------------------------------------------------
Ran 19 tests in 0.007s

OK
```

A separate checked invocation confirmed:

```text
CHECKED_GATE_OK run= 19 errors= 0 failures= 0 skips= 0 expected= 0 unexpected= 0
```

The owned code and test bytes **match the read-back Git blob SHAs** on
the writer branch. The VM used structural compatibility copies of
`SessionRegistry` and `WriterFence/DispatchContext` based on the
bound source contracts, not the complete repository checkout.
Deterministic TARGET fixture geometry and fake actuator events are
**not host measurements**.

Historical failure retained: an earlier 15-test harness invocation
reported `FAILED (errors=8)` due to passing raw JSON bytes into a
dict-indexing dispatch fixture; it was corrected before the 19-test
runs. The initial GitHub test-file publication failure is recorded
above. No test skip, expected failure or unexpected success occurred
in the final checked local run.

GitHub checks and pull-request-triggered workflow runs for the last
checked commit were empty (none reported); this is **not evidence
that remote acceptance passed**.

## Limitations

The full `bridge/integration` checkout was not accessible in the VM
execution environment. Consequently the exact gate was run with
structural copies of provider interfaces rather than installed merged
production owners, and there was no verified host application, frame
capture or physical actuator. No X server, external process or
display was launched for the unit gate. Frame bytes and reconstructible
frame encodings were never written to disk. The client supplies no
dynamic shell, arguments, environment, process or transport fallback.
The PR is for collection; acceptance is delegated to the orchestrator.

## ABSENT / mandatory HOLD

No verified revision-pinned `w8u-lane-ui-step`,
`w8u-lane-ui-seat` or `w8u-os-contract` production producer was
present at the observed source revision. As a result the binding/result
magic, END error numeric values, digest domains, common XWD subset,
same-grab pair equality, seq-zero ACK credit reservation, positive
capacity with duplicate/exhausted/overgrant (`E_CREDIT`) controls,
frame/receipt schemas and witnesses, STOP/END/EOF joined reader exit,
and independent host/target acceptance remain **AUSENTE**. No TARGET
fixture value has been substituted as a production contract.
