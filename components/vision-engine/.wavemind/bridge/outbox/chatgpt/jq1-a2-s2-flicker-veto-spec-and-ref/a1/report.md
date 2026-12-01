# jq1-a2-s2-flicker-veto-spec-and-ref / a1

## Source evidence

PROMPT-ID jq1-a2-s2-flicker-veto-spec-and-ref a1 b452f7d6ba54c8c0

Repository: `oguirado/vision-engine`. Requested ref: `bridge/integration`.
The GitHub connector resolved that explicit ref to observed commit
`9ad5c5181fdd1d013eac069631d5db0e1557aedc` in this session. The task card and
task metadata were read first at the requested ref:

- `.wavemind/bridge/inbox/chatgpt/jq1-a2-s2-flicker-veto-spec-and-ref/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/jq1-a2-s2-flicker-veto-spec-and-ref/a1/task.json`

The following bound files were then read with explicit `ref=bridge/integration`
and `encoding=base64`, materialized without changing their bytes, and checked
against the connector-returned Git blob SHAs. A second explicit read at the
observed commit verified that all ten byte streams were identical to that commit.

- `visioncore/change.py`
- `visioncore/desc.py`
- `visioncore/pipeline.py`
- `visioncore/params.py`
- `eval/v2eval/chain.py`
- `eval/v2eval/postpass.py`
- `eval/v2x/fl_blinkprior.py`
- `eval/gui_synth/raster.py`
- `docs/spec/FLICKER_MOTION_DISCRIMINANT.md`
- `docs/spec/CANVAS_ANIM_FALSE_FLICKER.md`

Supplementary imports were also read through the connector with the observed
commit passed explicitly: `visioncore/__init__.py`, `layout.py`, `errors.py`,
`canon.py`, `grid.py`, and `ids.py`; `eval/gui_synth/font.py`, `prereg.py`,
`scenes.py`, `rng.py`, and `splits.py`; `eval/v2proto_flicker.py`,
`eval/v2proto_global_motion.py`, `eval/v2proto_subtile.py`,
`eval/v2eval/native.py`; and the existing empty `tests/__init__.py`.
These files were unchanged source dependencies, not deliverables.

The task metadata names the dispatch-time source commit
`2974d426082bae0920026ce67d689b1e5c0f2674`. It differs from the branch commit
actually observed. The user explicitly required resolving and reading the
requested ref in this session; that instruction determines the source binding
and branch base. No default-branch source was used. No objective or write-path
conflict was found; the older metadata commit was not silently substituted.

Before any GitHub write, the connector's exposed schemas were inspected and
confirmed to support explicit-ref file reads, branch creation from a SHA,
explicit-branch per-file creation/update, and pull-request creation. The sole
authorized writer branch is
`bridge/jq1-a2-s2-flicker-veto-spec-and-ref/a1`, targeting `bridge/integration`.

## Evidence answers

E0, request_index 0, SHA-256 of the exact bytes of `visioncore/change.py` at the
requested ref (23,772 bytes, Git blob
`3f3572d91f06b59ab5744a47c37f3c0acd62c4e0`):

```text
2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec
```

E1, request_index 1, verbatim line 343, without its line terminator. The code
block preserves its four leading spaces:

```text
    # FLICKER (rule 3): A-B-A at descriptor level; no transition counter (A->B->B->C is not FLICKER)
```

Both values were computed/read from the decoded source bytes; neither was
inferred from a rendered excerpt or supplied from memory.

## Changes

The four deliverable paths are:

| File | Purpose |
|---|---|
| `docs/spec/jq1_a2_s2_flicker_veto.md` | Current-source analysis with exact line coordinates; explicit two-pass contract; D1 publication/repeated-offer, D2 neighborhood, D3 temporal transport, P1/P2/F6 prerequisites; host targets and local evidence separated; tracker arbitration and limitations. |
| `tests/test_jq1_a2_s2_flicker_veto.py` | Pure integer `veto_flicker` reference returning a Boolean mask plus uint8 reasons; real S1/S2 RAM fixtures; 24 tests for baseline defects, conservative abstention, unchanged class scope, hash validity, dtype safety, and preservation of every caret declaration. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a2-s2-flicker-veto-spec-and-ref/a1/report.md` | This source, change, validation, and limitation record. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a2-s2-flicker-veto-spec-and-ref/a1/result.json` | One-line machine-readable result with exact identifiers, nonce, observed source commit, evidence answers, and all four artifact paths; artifact/content SHA-256 fields remain null. |

The reference implements trusted exact-return preservation (P1), a strengthened
integer pixel nonreturn check (P2), and independently confirmed exposed-window
evidence (F6). It is confined to the test module. D1/D2/D3 are analyzed production
alternatives; no production patch, adapter, state field, or call-chain wiring is
introduced. The reference-only `params` envelope explicitly carries continuity
and hash-validity evidence and is not a production parameter table.

Each deliverable is intended for one separate per-file commit on the specified
branch. The pull request is for collection, not acceptance.

## Test output observed

Environment: local VM, Python 3.12.14, NumPy 2.3.5. Execution used a repository
directory materialized from explicit-ref MCP reads of unchanged sources and
their import dependencies, not a claim of having a complete Git clone or running
the host campaign. Only repository Python, stdlib, and NumPy execute in the
fixtures. The imported native module's external-executable functions are never
called. Frames and images exist only in RAM.

### Final required gate — VM

Executed from the repository directory:

```sh
python3 -m unittest tests.test_jq1_a2_s2_flicker_veto && test -s docs/spec/jq1_a2_s2_flicker_veto.md
```

Observed exit code: **0**. Exact final unittest output:

```text
........................
----------------------------------------------------------------------
Ran 24 tests in 0.607s

OK
```

The shell's nonempty-document check was silent and succeeded. The suite also
contains a separate test requiring the analysis file to exist and contain
nonwhitespace text. The 0.607-second unittest duration is a **VM** run time,
not host benchmark latency.

### Earlier observed checks and failures

- Four central fixture tests passed: `Ran 4 tests in 0.484s`, `OK` (VM).
- Five added adversarial tests passed: `Ran 5 tests in 0.360s`, `OK` (VM).
- The first complete gate passed: `Ran 24 tests in 0.516s`, `OK` (VM).
  The final gate above followed the final analysis-document additions.
- An independent exploratory in-memory probe of the first reference draft
  converted scroll frames 2/3/4 luma to `np.uint64`, then evaluated frame 4 with
  GM `(-4,0)` and valid evidence. It raised exactly:

  ```text
  UFuncTypeError Cannot cast ufunc 'add' output from dtype('float64') to dtype('int32') with casting rule 'same_kind'
  ```

  This was a draft-reference defect in an exploratory probe, not a failing
  unittest gate. Validated luma is now normalized to `int16` before the inherited
  confidence helper runs. Signed/unsigned dtype tests verify the fix and preserve
  input bytes. The failure is retained here rather than omitted.
- Review also established that the main scroll's 78 F6 reason codes overlapped
  P2. A separate real `%3` exposure fixture was added to demonstrate F6-only
  demotion, missing-inward-support abstention, and one-pixel overlap mismatch.
- Initial source preparation attempted a single oversized local process
  argument. The launcher rejected it with `Argument list too long (os error 7)`.
  Per-file materialization then succeeded and all source Git blob checks passed.
  This was a local process-size error, not an approval or GitHub write rejection.

No observed unittest gate failed. No expected-failure decorator, skipped
assertion, external benchmark claim, or altered production baseline hides a
defect in these tests.

### Exact fixture results — VM, not host quick-48

Class order is UNCHANGED, JITTER, CHANGED, MOVED, FLICKER, FROZEN, DRIFT.

| Fixture | Baseline totals | After reference |
|---|---|---|
| Fixed-world horizontal scroll, 160x96, 48 frames, dx=-4 | `[60,0,204,1236,1380,0,0]` | `[60,0,576,1236,1008,0,0]` |
| Actual canvas redraw, seed 1 XOR frame*7919, 160x96, 48 frames | `[60,1178,1306,0,169,13,154]` | `[60,1178,1475,0,0,13,154]` |
| Actual held caret, 160x96, 80 frames, synthetic 32 fps, half-period 8 | `[4791,0,9,0,0,0,0]` | Same baseline totals before later tracker claims |
| Three-input real caret A,B,A, final input | `[59,0,0,0,1,0,0]` | `[59,0,0,0,1,0,0]` |
| Insufficient-overlap scroll, dx=-12, final input | `[0,0,0,6,54,0,0]` | Same totals; no veto |

The main scroll removes 372 nonreturn FLICKER tile-frames: 78 receive F6 reasons
and 294 P2 reasons, with F6 taking reason precedence where both pass. All 1008
trusted exact-return candidates remain. The canvas has 48 pairwise-distinct
eager hashes for every tile and loses all 169 baseline FLICKER candidates to
CHANGED. Other classes and `words_eq=True` entries are untouched.

The held caret supplies exactly seven tracker emissions at tile rank 15 on
frames 24, 32, 40, 48, 56, 64, and 72, all with half-period 8. Every emission
survives application after the baseline-only veto using actual
`postpass.apply_claims`. All have current hash unequal to lag two; frame 24 is B
while frame 22 is A. The separate A,B,A fixture retains its one actual baseline
FLICKER. A four-case Boolean arbitration test also proves that a later positive
FL claim survives even a deliberately overlapping earlier veto.

## Limitations

- The requested host population of 5281 residual tile-frames (3426 exposed-scroll
  plus 1855 canvas), at least 80 percent reduction, canvas residual at most 100,
  and no loss of the recorded 81/90 caret detections are user-supplied **host
  targets**. This task supplies no host measurements or acceptance claim.
- Exact-return periodic motion remains protected by P1, as the 1008 retained
  synthetic scroll candidates demonstrate. Hash inequality alone establishes
  neither motion nor absence of semantic flicker. Identical luma can hide RGB
  change; changing background pixels can defeat exact return for a true blink.
- Evidence validity is an explicit caller attestation. The helper cannot
  reconstruct eager RGB hashes from luma or verify stream ownership from raw
  descriptor values. Lazy ClassState hashes and stale JITTER output hashes are
  inadmissible without independent validity evidence.
- The new reference is integer-only, but the inherited real S1 descriptor
  `isqrt` uses a float64 seed followed by integer correction. The document
  distinguishes that existing behavior from the new helper's arithmetic.
- No full production pipeline, host quick-48 manifest, router adapter, native
  executable, or production integration was executed. The explicit-reference
  source materialization is sufficient for the observed unit gate, not a claim
  of broader repository validation.
- Current `chain.run_chain` masks overlaps for first-claim-wins behavior. The
  proposed baseline-veto-then-positive-FL composition is tested locally, not
  installed into that chain. The generic PostPass tracker and the requested
  `fl_blinkprior` tracker also have different emission behavior; the document
  identifies the actual APIs rather than conflating them.
- No GPU, display, network access, external binary, or frame/image disk output
  participates in the tests. Connector reads and authorized GitHub collection
  writes are separate orchestration actions.

## ABSENT

The following remain **AUSENTE**, not invented: `Stage2State`,
`run_chain_on_frames`, `blink_cursor`, `modal_pop`, a production router `d48`
API/adapter, a production veto integration, valid-hash provenance in ClassState,
previous-published-GM persistence, D1/D2/D3 implementation, host residual event
identities, host quick-48 results, proof of the host target, production latency
and memory acceptance, and orchestrator acceptance. The supplied callable is
test-local and uses the actual ClassState, run_chain/apply_claims contracts, and
verified caret_blink renderer as documented.

The evidence requests E0 and E1 were available and answered exactly above.
