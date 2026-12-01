# Collection report: jq1-a1-gm-v2-dynamic-band-and-constellation-spec / a1

## Source evidence

PROMPT-ID jq1-a1-gm-v2-dynamic-band-and-constellation-spec a1 46f0209bdd8bf3ae

Repository: oguirado/vision-engine. Requested ref: bridge/integration.
GitHub MCP fetch_commit resolved that explicit ref to
9ad5c5181fdd1d013eac069631d5db0e1557aedc before reading source files. A second
explicit-ref resolution after the source reads returned the same commit.

The task card and metadata were read first through github_fetch_file, both with
ref=bridge/integration:

- .wavemind/bridge/inbox/chatgpt/jq1-a1-gm-v2-dynamic-band-and-constellation-spec/a1/task.md
- .wavemind/bridge/inbox/chatgpt/jq1-a1-gm-v2-dynamic-band-and-constellation-spec/a1/task.json

Their dispatch metadata identifies cd3c326ae9e8fc571f535fe36bfe5b591709215d.
That value is preserved as dispatch context; it is not substituted for the
integration commit actually observed. No equality between those trees is claimed.
The attachment's objective and the task card's objective agree. No conflicting
repository instruction was followed.

All five bound sources were fetched in full with ref=bridge/integration and
encoding=base64. Exact decoded bytes supplied the offline VM source snapshots,
the SHA-256 answer, and line-numbered inspection:

| Bound source | Observed Git blob SHA | Bytes |
|---|---|---:|
| eval/v2x/gm_bands_hv.py | eebef4b20d6d7898ffd9b48c15bfb24bd943983d | 13410 |
| eval/v2x/adv_gm.py | be158b042355fefb512ae4a86d705f19f3418c42 | 12430 |
| eval/v2x/gm_v2_oracle.py | bae6b775b62658e129909b80434f9f109f7e05e1 | 12833 |
| eval/v2x/README.md | f1d0f0b9cf431d7df23de9afca451f19ec393ce0 | 3742 |
| tests/test_v2x_gm_bands_hv_adversarial.py | 7349f262c4165393f5eb949fc4ca1eb3f22aed4c | 4298 |

These retrieved snapshots were not edited. This was an MCP-fetched source
snapshot, not a claim to have cloned a full repository.

Before any repository write, the connector's explicit-ref file reader,
create_branch, per-file create/update with explicit branch, and
create_pull_request capabilities were verified as exposed.
The authorized branch
bridge/jq1-a1-gm-v2-dynamic-band-and-constellation-spec/a1 was created using
sha=9ad5c5181fdd1d013eac069631d5db0e1557aedc. An explicit branch readback of
the initial commit confirmed the same SHA.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact bytes of eval/v2x/gm_bands_hv.py read at bridge/integration:

```text
40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de
```

### E1 — request_index 1

Verbatim line 51 of that file, without its line terminator:

```text
@_per_call
```

## Changes

Only the following four new repository paths are delivered, with one per-file
commit on the authorized branch:

| Path | Purpose |
|---|---|
| tests/test_jq1_a1_gm_v2_dynamic_band_and_constellation_spec.py | Complete runnable dynamic-band v2.1 and constellation references, exact consensus, and 17 unittest methods. |
| docs/spec/jq1_a1_gm_v2_dynamic_band_and_constellation_spec.md | Router C1 analysis and exact proposed rules, bound source file:line evidence, every integer parameter, synthetic interpretation, and host replay protocol. |
| .wavemind/bridge/outbox/chatgpt/jq1-a1-gm-v2-dynamic-band-and-constellation-spec/a1/report.md | This source/evidence/change/test/limitations record, including earlier observed failures. |
| .wavemind/bridge/outbox/chatgpt/jq1-a1-gm-v2-dynamic-band-and-constellation-spec/a1/result.json | Exact bridge-result-v1 envelope, identifiers, nonce, two evidence answers, and all four artifact paths with null sha256 fields. |

The executable functions are estimate_dynamic_band_v21, estimate_constellation,
and consensus_tiles. Both references have independent candidate generators and
share the conservative verifier. All 33 named integer choices are documented as
PROPOSED and were checked against the implementation's values.

The proposal masks only actually changed pixels in qualifying complete spans
no wider than width//8, preserves stationary textured counterevidence, uses
candidate-local informative support and rational alias comparisons, accepts a
unique exact zero, rejects non-adjacent exact ties, caps distributed tile
support, checks every distinct competing mode, and excludes unobservable
pixels. Exact-fragment support certification and whole-real-tile consensus
remain stricter than the zero-weight flat-flat residual rule.

The dynamic route retains unsmoothed candidates and uses
min_ov_y=max(16,min(64,band_H//4)). The constellation route uses deterministic
high-gradient 16-square exact luma signatures, explicit coordinate ordering,
integer offset votes, tie retention at the nominal histogram cutoff, and
abstention when the tied candidate budget overflows.

## Test output observed

### Final independent required gate — VM

Working directory was the MCP-fetched source snapshot's repository root.
Python was 3.12.14; NumPy was 2.3.5. PYTHONDONTWRITEBYTECODE=1 prevents incidental
bytecode files. The requested Python module invocation was:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_jq1_a1_gm_v2_dynamic_band_and_constellation_spec
```

The final observed exit status was 0. The elapsed time below is a VM diagnostic,
not a host performance result:

```text
.................
----------------------------------------------------------------------
Ran 17 tests in 21.347s

OK
REFERENCE_SYNTHETIC estimate_dynamic_band_v21 {'exact': 18, 'pairs': 21, 'silent': 3, 'static_relabels': 0, 'wrong_vectors': 0}
REFERENCE_SYNTHETIC estimate_constellation {'exact': 18, 'pairs': 21, 'silent': 3, 'static_relabels': 0, 'wrong_vectors': 0}
```

The suite derives and checks 21 cases / 21 pairs from the actual generator:
four flat-window drags, three two-motion cases, three clocks, four periodic
cases, three carets, and four large scrolls. The bound existing adversarial
test source has seven methods; the oracle has 71 cases (seven named plus 64
random). These are different denominators, never a claim of nineteen methods.

Each reference recovered all four drags, all three clocks at (0,-24), and all
four large scrolls; each refused all three two-motion cases and all periodic
cases. The three caret refusals remain three silent pairs against the actual
(8,0) adversarial truth, not three rewritten successes.

| Required additional fixture | Observed passing assertion, each reference |
|---|---|
| RNG 912, unequal 100-by-150 and 100-by-80 blocks on luma 40, moving (12,0) and (0,-10) | None |
| RNG 101, 96-by-128 texture on luma 250, moving up 24 | (0,-24,0) |
| RNG 101, same construction, moving up 4 | (0,-4,0) |
| RNG 960, independent 1080-by-1920 frames sharing only the translated 120-row overlap, max_d=1100 | (0,-960,0) |

The same gate covers exact tie refusal, unique zero, flat support abstention,
text-flat residuals, stationary texture, nearby competing modes, mask width and
stationary islands, vote caps, candidate retention, border and partial-tile
safety, read-only inputs, integer-only arithmetic, and a nonempty document.
There are no expectedFailure decorators or skipped reference failures.

### Independent physical-slice consensus check

A separate read-only review executed python3 -B - with a stdin NumPy script.
It compared consensus_tiles with direct nested real-tile slices over five
shapes, seven vectors, and four tile sizes: 140 combinations. The shapes
included partial edges and frames smaller than a tile; vectors included
positive, negative, zero, and out-of-frame offsets. The independent oracle
checked in-place change, translated-source bounds, and exact real-pixel
equality. Exit status was 0; no timing was collected.

```text
independent_consensus_slice_checks 140 PASS
```

### Current unmodified baseline observed in the VM

The bound gm_bands_hv snapshot, run with the actual
adv_gm.score(..., seed=0x5EED, include_1080p=True), returned status OK:

```text
pairs=21 exact=14 silent=7 wrong_vectors=0 static_relabels=0
```

Its three clocks and three carets were silent, as was one large scroll.
Its unequal RNG-912 fixture emitted (12,0,783227), contrary to this task's
required refusal; RNG-960 abstained. The two RNG-101 fixtures already returned
their required exact zero-score vectors. A separately inspected RNG-444 local
mover on stationary random texture produced (12,0,0), demonstrating the
stationary-texture cropping risk discussed with source coordinates in the spec.

### Development failures and incomplete runs preserved

1. The first development gate emitted F and was intentionally interrupted
   during correction of full-frame candidate evidence retention. Exit status
   was 130. No traceback was returned; the failed assertion in that incomplete
   attempt is not established. No pass was claimed.
2. A targeted corpus run after the memory correction passed, with both
   references at 18 exact / 3 silent / zero wrong / zero static out of 21.
   Its elapsed time was 14.298 seconds, VM.
3. The first completed full gate failed one mask-count assertion. Its relevant
   observed output was:

```text
..F..............
FAIL: test_compact_chrome_span_cap_and_stationary_remainder
AssertionError: {256: 0, 300: 0, 320: 760} != {256: 0, 300: 0, 320: 800}
- {256: 0, 300: 0, 320: 760}
+ {256: 0, 300: 0, 320: 800}
Ran 17 tests in 20.493s
FAILED (failures=1)
```

That elapsed time is VM. The intermediate 16-square texture-protection mask
was replaced with changed-pixels-only masking after review showed a smaller
stationary texture island could otherwise be erased.

4. A subsequent three-test targeted run exposed another overly broad count
   expectation:

```text
F..
FAIL: test_compact_chrome_span_cap_and_stationary_remainder
AssertionError: {256: 0, 300: 0, 320: 755} != {256: 0, 300: 0, 320: 794}
- {256: 0, 300: 0, 320: 755}
+ {256: 0, 300: 0, 320: 794}
Ran 3 tests in 0.067s
FAILED (failures=1)
```

That elapsed time is VM. One seeded clock row has a chance-equal textured
endpoint outside its changed span, so the required flat-remainder rule
correctly leaves the row unmasked. The final test checks masking is positive
and bounded for width 320, absent for widths 256 and 300, limited to actual
changes in eligible spans, and preserves an unchanged eight-square texture
island. It no longer assumes all clock pixels must be eligible.

5. The revised development full gate passed 17 tests in 20.072 seconds, VM.
   Two final output/assertion changes made zero counters explicit and checked
   that flat/no-evidence pairs cannot claim static or nonexact tiles. The
   independent final gate above then passed the frozen final test file.

These failures are retained as development observations; the final pass does
not erase them.

## Limitations

Live recovery is UNVERIFIED. The live corpus was not available. The source-cited
document specifies a host replay acceptance protocol for at least 21 of 24
episodes, zero wrong vectors, zero static frame emissions, zero static tile
claims, and zero border violations. A 21-pair synthetic suite is not evidence
for that separate 24-episode target.

The three bare-caret abstentions have an intentional recall cost in the
unchanged adversarial scorer. The named oracle fixture has different pixels
and motion and obtains expected output from the implementation; it is not an
independent truth annotation. The actual card text was not among the bound
sources, so its literal policy is not invented.

Feature/candidate budgets and thresholds are proposed choices, not live
calibration. Bounded candidate search does not prove exhaustive uniqueness.
Exact luma correspondence may abstain under resampling, antialiasing changes,
capture noise, fades, rotation, scale changes, or occlusion. No GPU, display,
network, or saved frames were used by the reference tests.

No production estimator, Rust source, harness, inbox, other agent outbox,
protocol, state file, branch protection, or main branch is changed.
A pull request is for collection only. Acceptance remains with the
host/orchestrator.

## ABSENT

- ABSENT / AUSENTE: the live corpus, episode annotations, established episode
  recovery predicate, and observed live recovery count.
- ABSENT / AUSENTE: host latency, memory, or throughput measurements and a
  validated host performance budget.
- ABSENT / AUSENTE: literal CARD_GM_V2.md acceptance wording within the five
  bound sources.
- ABSENT / AUSENTE: a bound production gm_constellation implementation; none
  is imported.
- ABSENT / AUSENTE: a production implementation or Rust parity result for
  these new test-local rules.
- No evidence answer is ABSENT: E0 and E1 were computed/read from the fetched
  bytes.
