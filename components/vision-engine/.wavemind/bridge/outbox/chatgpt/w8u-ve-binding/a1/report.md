# w8u-ve-binding / a1 — collection report

## Source evidence

- Repository: oguirado/vision-engine; requested ref: bridge/integration, read explicitly using GitHub connector mcp actions, not the default branch.
- Actual observed bridge/integration head: 5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b. The task.md/task.json also cite a different earlier source SHA, 2914e7562bdd7337c24156223dde1bc6dd555fef; this mismatch is recorded, not silently reconciled.
- Read .wavemind/bridge/inbox/chatgpt/w8u-ve-binding/a1/PROMPT.md, task.md and task.json, and both bound files vadapt/ramws.py and vadapt/window_stream_bank.py at the explicit source ref.
- ramws.py blob SHA-1 fc04e3a94a2e1666766b813db50e0d26304bd48c; read 25,244 ASCII bytes at bridge/integration. Computed SHA-256 from those exact bytes, checking the implementation against the known SHA-256("abc") test vector before computing.
- window_stream_bank.py blob SHA-1 2e7f7f06264c57480605041c93c9a562fefd2734 at the same explicit ref.
- Verified vadapt/ramws.py:19,32–37,449–467 and vadapt/window_stream_bank.py:19,43–71,180–216. Single-slot StreamSpec accepted by source. No accepted revision-bound w8u-os-contract was established on the queried integration trees or available published contract paths.

## Evidence answers

- E0 (request_index 0), SHA-256 exact bytes of vadapt/ramws.py at bridge/integration: 09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559
- E1 (request_index 1), exact line 449 without terminator:
  def open_run(campaign, run_id, quota_bytes=RUN_DEFAULT, *, tool, root=ROOT, statvfs=os.statvfs, share_with_uid=None, share_group=None):

## Changes

Each file is its own GitHub Contents API commit, exclusively on branch bridge/w8u-ve-binding/a1, originating at observed integration head 5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b.

1. vadapt/w8u_binding.py — immutable, authenticated HELLO metadata admission with injected accepted contract authority, authenticated grant and channel, measured current target, complete root agreement, pins, integer/capacity validation, committed revision coordination and fail-closed symbolic refusals. No sibling W8U imports. No credit, frame capture or input authority.
2. tests/test_w8u_ve_binding_unit.py — 54 named offline unittest controls with nonempty exact mandatory test-ID manifest. Positive authenticated synthetic immutable HELLO, canonical/bytes, negative unknown tick, stale/foreign target, wrong root/pins, unauthenticated/missing measurements, no accepted contract, geometry/credit/RAM quota, immutable caller snapshots and independent committed evidence. No live systems.
3. docs/spec/w8u_ve_binding.md — boundaries, authority contracts, closed fields, roots, refusal predicates, source coordinates, unknown upstream wire IDs, HOLD release evidence.
4. .wavemind/bridge/outbox/chatgpt/w8u-ve-binding/a1/report.md — this report.
5. .wavemind/bridge/outbox/chatgpt/w8u-ve-binding/a1/result.json — one-line result with exact identifiers, evidence answers and five artifact paths.

## Test output observed

Environment: VM-local offline checkout-shaped staging directory with the submitted binding module and public-path unittest file (not a full private repository checkout). Exact requested checked gate shell expression was run from that directory:

- python3 -m unittest tests.test_w8u_ve_binding_unit -> Ran 54 tests in 0.013s; OK (VM).
- Checked unittest loader / MANDATORY_CASES verification with no skipped, expectedFailures or unexpectedSuccesses -> Ran 54 tests in 0.009s; OK; gate exit 0 (VM).
- GitHub readbacks of the implementation and test file matched the local Git blob hashes 4af567e448d23d6f79a106e141123b8bd8727da7 and fbeda152c69f60270888890a134539691e625a31 respectively.
- No host timing claim. Full merged integration re-run by the conductor remains required.

## Limitations

- This is collection of a **PREPARED**, explicitly HOLD admission subset, not a claim of accepted production authentication or qualified worker_ui. The user's continuation request authorizes proceeding with a task but does not produce cryptographically authenticated accepted upstream contract evidence.
- W8U-os-contract's literal binding/action-result schema identifiers, HELLO confirmation and END wire numeric assignments, digest byte domains, native/XWD mappings and independent cross-language accepted/rejected vectors remain **AUSENTE** in the inspected revisions. The module therefore uses trusted injected contract/schema callbacks and refuses without them, instead of inventing defaults.
- Structural verifier proof types alone are not secure: installed production adapters must authenticate their origins independently of a hash or caller-supplied boolean.
- The standalone local gate passed, but the checked test was not run against the full current bridge/integration private repository tree; the conductor must run against the accepted merged owner revision.
- Runtime remains HOLD until merged w8u-lane-ui-image/schema/seat/stream evidence and migrated exact matching grant, observation, ingest and receipt roots prove the installed sender. No alias, symlink, dual writing or old receipt relabelling is authorized.
- FRAME, XWD, W8UC/W8UH/W8UE, credit ACK/STOP, receipt projections and actions are separate production owners, not implemented or accepted by this task.

## ABSENT

Accepted revision-bound upstream w8u-os-contract authority and cross-language test vectors; production verifier implementations; installed resident sender evidence; host test metrics; integrated receipt and U5 qualification. These are not defaulted to success.

**Disposition:** code and tests ready for PR collection and independent review; **production runtime HOLD**.
