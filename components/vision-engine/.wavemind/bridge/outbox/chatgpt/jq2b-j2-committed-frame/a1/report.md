# jq2b-j2-committed-frame a1 — builder report

## Source evidence

- Repository: oguirado/vision-engine; explicitly requested ref: bridge/integration.
- Resolved bridge/integration via the authenticated GitHub connector branch read: commit 143a14de13ed523121c74553beb4fbd94fa79e4e. All task and bound-file reads used GitHub fetch_file with ref=bridge/integration, never default branch.
- Task: .wavemind/bridge/inbox/chatgpt/jq2b-j2-committed-frame/a1/task.md (Git blob a973f7f0021bf66989b566c8d53babbeede0b333) and task.json (4ce967ef8867e550785a8c361f0291c474a8e9ea), both read explicitly at that ref.
- Bound source files read at that ref:
  - vadapt/xfb.py — Git blob b8a92fc11ab27489bcd51447dc96a33c791613c6.
  - vadapt/x11_ramcap.py — Git blob 8205a8e998c23d8c1eb5741ef00182461e0398d2.
  - vadapt/ramws.py — Git blob fc04e3a94a2e1666766b813db50e0d26304bd48c.
  - vadapt/rtring.py — Git blob 1ab4c6f158bf5a216bfe25705ada75bf2eea1550.
  - tests/test_xfb.py — Git blob 0e5cf2a419b72eff602c8f08d7dd8644f860097f.
  - tests/test_fx2_f7_j3_rtring_seqlock_reorder_and_wrap.py — Git blob aea52e3ffcd7d8346b447efb54262218ef7abb10.
- The task metadata records an earlier source commit, 3143238bb879c5f498ea810ee84568186f478b68, but the branch actually resolved to 143a14de13ed523121c74553beb4fbd94fa79e4e during this session. These are different snapshots. The builder branch was created from the commit actually observed, without presenting the earlier commit as verified.
- E0 calculated from the entire 10,007 ASCII bytes of vadapt/xfb.py returned by fetch_file at bridge/integration using a SHA-256 implementation validated against the standard abc vector. The first line was read directly from that result. The Git blob is an independent Git SHA-1 object ID, not the requested SHA-256.
- Source prompt binding: PROMPT-ID jq2b-j2-committed-frame a1 6eff8b2361f86bd0.

## Evidence answers

- E0 (request_index 0): 786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05
- E1 (request_index 1): """vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).

## Changes

- vadapt/committed_frame.py — source-neutral keyword-only binding; full immutable identity and declaration validation, completed publisher lookup before and after copying, independent publication and presentation-revision checks, raw vs normalized SHA-256, own RAM-only bytes, post-copy sequence+CRC revalidation, mandatory capture release and fail-closed typed errors. Does not import Godot or CDP adapters.
- tests/test_jq2b_j2_committed_frame_implementation.py — 16 ordinary, independent offline tests of the real public API. The healthy BGR/RGB and RGBA controls contrast malformed layouts, stale epoch/generation/geometry, later frames relabeled to an old commit, same-tick distinct publication or changed presentation revision, mutated input, invalid sequence/CRC, untrusted CDP window/crop/provenance, unavailable capture/residency and forbidden pixel persistence.
- docs/spec/jq2b_j2_committed_frame.md — APIs, source coordinates, the four INV-J2 invariants, SHA semantics, explicit unsupported and ABSENT integrations, legacy receipt compatibility, and scope boundaries.
- .wavemind/bridge/outbox/chatgpt/jq2b-j2-committed-frame/a1/report.md — this observed-evidence and limitations report.
- .wavemind/bridge/outbox/chatgpt/jq2b-j2-committed-frame/a1/result.json — canonical single-line bridge-result-v1 collection record. All artifact/content sha256 entries intentionally null as mandated by the task schema.

Only the five allowed files are committed to bridge/jq2b-j2-committed-frame/a1. Nothing is merged or changed on main.

## Test output observed

VM (isolated local mirror of the two exact Python file contents committed to GitHub; the connector read-back Git blob hashes matched both locally tested files):

    $ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_jq2b_j2_committed_frame_implementation
    ................
    ----------------------------------------------------------------------
    Ran 16 tests in 0.005s

    OK

The first -v run likewise passed all 16 cases. The new gate contained zero skips, expectedFailure or unexpected-success markers. No live system, process capture, screenshot-save API, network/CDP connection or pixel frame disk persistence was exercised. Any durations above are VM timings, not host speed/capacity claims.

The existing offline tests/test_xfb.py and tests/test_fx2_f7_j3_rtring_seqlock_reorder_and_wrap.py were read on the pinned ref, but were NOT executed: the complete external repository checkout and supporting fixtures are not mounted in this VM. Their outcome is AUSENTE, not a reported pass. In particular, the bound fx2_f7_j3 source contains earlier expectedFailure-marked tests; no acceptance claim is made about them.

## Limitations

- Captured coherence and residency are assertions of trusted injected callbacks; the new module cannot itself establish native memory ordering, OS RAM physical residency/no swap, authenticated publication integrity or Chromium tab-to-screen mapping.
- The actual Electron H2/H3 brokered publisher is not available. Bare capturePage is not trusted publication or coherence evidence. Native ring fences and real source integrations require owner work in their own write paths.
- T2 submission, authority, outcomes, reset and Holdings semantics are not modified in this frame-only worker. External T2 shape stays tick, seq, cmd, args; a rejected command does not imply simulation mutation.
- This branch is proposed for collection in exactly one PR. Only the orchestrator/host can establish acceptance and admission after reviewing independent owner gates.

## ABSENT

- /home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md, specified sections 10/14 at lines 517/521 and 764/776: path absent in ChatGPT VM; no invented section claims.
- Revision-bound earlier-wave owner gate receipts and conductor admission binding: AUSENTE, so downstream dispatch remains on hold.
- Real Electron brokered publisher H2/H3, trusted window/crop association, host residency proof and native acquire/release fencing: AUSENTE.
- Full local repository fixture checkout for executing older offline source modules: AUSENTE.
- Host acceptance, CI/host performance and economic T2 outcomes: not observed; no claim of completion beyond ready-for-collection.
