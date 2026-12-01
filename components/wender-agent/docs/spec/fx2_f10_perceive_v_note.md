# FX2 F10: production PERCEIVE-V, RAM bridge, fusion, and STATE

## 1. Scope and source binding

This change implements the committed JQ1 A5 pixel affordance reference as
production code in `wender/perceive/affordance.py`, connects the RAM bridge to an
explicit adapter, corrects fusion geometry, and closes the owned STATE schema
regressions. The original reference specification remains at
`docs/spec/jq1_a5_affordance_constellation_spec.md`; its independent executable
reference remains in `tests/test_jq1_a5_affordance_constellation_spec.py`.

The source was read through the GitHub connector with `bridge/integration`
explicitly supplied, resolved to commit
`97a66e90c7b7886fefb9a969189363274b8f1213`. The task card and metadata record the
older commit `707c78d9ae04dae8e93245f00239609acc36fd5d`. The requested live ref
takes precedence; implementation and evidence use the source actually retrieved
in this session. Historical absence statements in the original JQ1 A5 document
describe its earlier snapshot, rather than the behavior installed by this task.

Only the task's exclusive paths are changed. In particular, `ax.py` and
`cdp_executor.py` remain outside this task's ownership. The remaining executor
safety dependency is explicit in section 7. A passing collection gate does not
certify deployment acceptance or establish general detector accuracy.

## 2. Reference-to-production equivalence

The production module directly implements the 39 original algorithm/helper and
class definitions from `integer` through `evaluate`. Their ASTs match the bound
test-local implementations, including signatures, defaults, constants used by
the algorithms, and encodings. Production imports no test helpers, AX adapter,
actor, external engine, or external checkout. The independent reference has not
been redirected to call production. Regression methods compare production
results with that reference and with existing literal vectors.

`reference_detect(rgb, dpr_ppm=1000000, templates=None, action_fit=(),
role_fit=())` continues to return the separate
`jq1-a5-affordance-reference/v1` envelope. STATE conversion is a separate call to
`to_state`; serializing an envelope alone does not make it a STATE.

### Pixels, contours, and contextual hints

Inputs are nonempty NumPy `uint8[H,W,3]` RGB arrays and a positive Python integer
`dpr_ppm`. Numeric validators reject floats and booleans where exact integers
are required. The inference path uses NumPy integer arrays and Python integer
geometry. All input pixels, crops, edge masks, and descriptors remain in RAM;
input arrays are not modified, including noncontiguous views.

The luma formula is `(77*R + 150*G + 29*B + 128) >> 8`, after promotion to
signed `int32`. Signed Sobel uses replicated borders and the L1 magnitude
`abs(Gx) + abs(Gy)`. The edge threshold is 128. Literal controls retain luma
values `0,255,77,149,29` for black, white, red, green, and blue, and signed
vertical-step Sobel values `1020` and `-1020`.

Components are eight-connected components of the original Sobel edge mask,
with deterministic row-major seeds and sorted half-open bounds. The one-device
pixel Sobel halo is removed; clipped and insufficiently large components are
omitted. Rectangle candidates require at least six CSS pixels on both axes and
at least 200/255 original-edge support independently on every side. Neither
morphological closure nor a hypothesized missing border supplies evidence.
Larger contours are considered first, and overlaps with IoU at least one-half
suppress duplicate borders. This policy is conservative and can suppress a
heavily overlapping real control.

A checkbox hint requires an approximately square 8..24 CSS pixel contour plus
three separate glyph-like components to its right on a compatible baseline.
An isolated square supplies no checkbox hint. A close-button hint requires a
5..20 CSS pixel approximately square X inside the upper-right portion of an
enclosing rectangle, with adequate contrast and support for both diagonals.
An isolated X or central multiplication mark fails this context. These are
geometric hints; the detector does not read text or infer checked/enabled state.

### Descriptors, fingerprints, and collision-safe voting

The retained d48 layout has 48 integer components: sixteen 4-bit cell luma
means, sixteen 4-bit cell edge densities, eight byte-valued signed-direction
histogram bins, four original contour-support bytes, and four bytes for mean,
contrast, dark-pixel density, and aspect. It samples a 16 by 16 grid at integer
cell centers. Quantization retains the first 32 components and divides each
remaining byte by 16 using integer floor division.

| Encoding | Canonical content |
|---|---|
| WAF5 | Domain `b"WAF5\x01"`, count byte `5`, then five landmarks sorted by `(y,x,kind,d48)`. Each landmark is `<Bii` kind and offsets from the minimum x/y origin, followed by its 48 unquantized descriptor bytes. Offsets are little-endian signed 32-bit integers. |
| Structural fingerprint | First eight SHA-256 digest bytes of WAF5, displayed with `.hex()` in their original byte order. No integer-endian reinterpretation is used. |
| WAP2 | Domain `b"WAP2\x01"`, first/second kind bytes, both quantized 48-byte descriptors, then `<ii` directed x/y offsets quantized to two CSS pixels. |

The five landmarks are the half-open box corners and center. Their nominal
eight-CSS-pixel descriptor patches are clipped to the frame. Landmark positions
and pair offsets use nearest rounding with half ties away from zero, distinct
from box endpoint rounding.

Each anchor has at most eight nearest directed partners, with deterministic
distance and anchor-key ties. Pair hashes only index candidates: full WAP2 byte
equality is required after every lookup. Forced hash collisions cannot create
a payload match. Votes count distinct `(kind, quantized d48)` groups, rather
than repeated glyph occurrences or repeated template indices, and are capped
at eight. Equal top hypotheses cause deterministic tie abstention. The repeated
64-glyph fixture therefore cannot inflate one aliased group into 64 independent
votes.

### Calibration, selection, and metrics

Calibration uses raw integer TP/FP counts. It pools adjacent nonempty bins when
their rational smoothed rates violate monotonicity, comparing cross products
before rounding. The prior is applied once after pooling:
`pm = 1000 * (TP + 1) // (TP + FP + 2)`. Merges revisit left neighbors so
smoothing-induced cascades remain visible. Missing and empty score bins stay
unavailable even inside a pooled interval; no interpolation supplies evidence.
Calibration examples require the calibration split, deduplicate family/unit
identities, and reject conflicting repeated-unit labels.

Selection retains the reference requirements: at least three distinct votes,
no tie, at least 20 pooled examples, and actionability score at least 950 per
mille. A known role additionally requires available role calibration with at
least 20 examples and score at least 900. Otherwise the decision is `ABSTAIN`
or `INTERACTIVE_UNKNOWN`, according to the existing policy. These thresholds
and smoothed estimates are policy inputs, not measured universal accuracy or
confidence bounds. The positive checkbox test's 1000-TP/0-FP tables are
fabricated fixtures, not observations of deployed performance.

Every detector-envelope proposal retains `provenance="vision"`, `enabled=null`,
`corroborated=0`, `irreversible_admitted=0`, and `level=null`, including a
calibrated positive checkbox. Pixel-identical enabled and disabled controls
produce identical detector evidence.

Evaluation uses exact integer half-open intersection and union. Greedy
one-to-one assignment sorts by descending rational IoU, with stable ID ties,
and retains its documented nonmaximum-cardinality counterexample. Roles do not
influence geometric assignment. Counts distinguish proposal recall, selected
recall, action precision, role precision, selection/role coverage, and risk.
Every zero-denominator metric is `null`, so empty selection cannot claim
perfect precision. No float geometry or evaluation arithmetic is introduced.

## 3. Explicit vision-to-STATE boundary

The API is:

```python
to_state(envelope, *, url, title, viewport, prune)
```

All source metadata is explicit. URL/title are strings or `None`; viewport is
`None` or a string-keyed mapping of exact Python integers; prune metadata
contains a string name and integer version. The function validates and copies
canonical content without mutating or retaining aliases to caller metadata or
the envelope. Unsafe structured-proof upgrades in an envelope are refused.

Every proposal, including an abstention, becomes a flat root node with
`parent=null`, `depth=0`, deterministic ordinal, empty name, empty states, and
`actionable=false`. CSS endpoint boxes become `[x0,y0,x1-x0,y1-y0]`. Only a
selected `button` or `checkbox` decision supplies that STATE role; all other
roles become `INTERACTIVE_UNKNOWN`. The source kind is `vision`, and the STATE
actionable list is empty. Provenance, calibration, matches, probes, and
abstention evidence remain in the detector envelope rather than unsupported
STATE node keys.

Define each vision identity as the canonical JSON object containing exactly
`box`, `fp_struct`, `probe`, and `role_hint`. Identity records sort by
`(y0,x0,y1,x1,role_hint,probe,fp_struct)`. JSON uses `schema.dumps`: sorted keys,
compact separators, UTF-8 text, and no floats. The exact domain bytes and
content projections are:

| Output | Hash definition |
|---|---|
| Node `id` | First 16 lowercase hex characters of SHA-256 over `b"WAVS1\x01node\x00"` followed by the canonical identity JSON encoded as UTF-8. |
| Legacy `ax_sha256` slot | Full SHA-256 over `b"WAVS1\x01exact\x00"` followed by the canonical detector envelope, with proposals sorted by the identity order above. |
| Legacy `ax_stable_sha256` slot | Full SHA-256 over `b"WAVS1\x01stable\x00"` followed by canonical `{"schema": envelope_schema, "dpr_ppm": dpr_ppm, "identities": ordered_identity_records}`. |

These required legacy slots contain domain-separated vision serialization and
change-tracking digests. They are not AX fingerprints, trusted provenance, or
permission to act. No `fp_exact`, `fp_stable`, `L0_EXACT`, or `L1_STABLE` proof is
constructed. Calibration changes can change the exact digest without changing
the identities or stable digest. Input proposal permutations produce identical
STATE serialization. Duplicate identities or truncated node-digest collisions
raise instead of silently aliasing nodes. IDs do not promise tracking across
motion or cross-DPI invariance.

## 4. RAM bridge and adapter choice

`vision_bridge.screen_identity(frame, *, adapter=None)` and
`changed_regions(previous, current, *, adapter=None)` now operate on explicit
`Frame` objects. Both revalidate width, height, immutable RGB24 bytes, and exact
buffer length. Changed-region inputs must have equal dimensions. `None` and
dimensionless raw bytes are explicitly rejected; byte-length factorization
cannot recover a unique image shape.

The old live-probe fixture already had a valid `Frame`; it now passes that
object instead of its dimensionless `.data`. Unexpected setup and adapter
errors propagate as ordinary failures. Inputs reach the adapter unchanged and
all buffers remain in RAM.

With no adapter supplied, the bridge constructs the existing deterministic
`FakeVisionEngine` for offline identity/difference behavior. This default
supplies no widget semantics. A host can explicitly inject a
`VisionEngineAdapter`, including a real engine instance configured by that
host. The bridge does not inspect environment state, import an external
checkout, or silently select a real engine. The existing external-engine
adapter is not changed by this task.

## 5. Fusion rounding and optional exact IoU

Fusion and detector geometry intentionally use different rounding rules:

| Operation | Minimum endpoint | Maximum endpoint |
|---|---|---|
| Detector device-to-CSS boxes | `x0 * 1000000 // dpr_ppm` | `-(-x1 * 1000000 // dpr_ppm)` for nonempty axes |
| Changed-region fusion | `x * 1000000 // dpr_ppm` | `(x + w) * 1000000 // dpr_ppm` |

The same rules apply vertically. Fusion derives CSS width/height by subtracting
the independently floored endpoints. It no longer independently floors a
physical width or height. This recovers endpoint residues, supports negative
coordinates using Python floor division, preserves empty intervals, and still
permits a positive physical interval to legitimately collapse in CSS space.
For example, physical `[1,2)` at DPR 1.25 becomes CSS `[0,1)`, whereas physical
`[0,1)` becomes `[0,0)`. Detector outward rounding for the former interval is
`[0,2)`; neither policy is substituted for the other.

`fuse_regions` adds keyword-only `iou_num` and `iou_den`. A private omission
sentinel distinguishes omitted arguments from explicit `None`. With both
omitted, the established positive-overlap behavior remains. With either
supplied, both must be supplied as exact Python integers, excluding bool, with
`0 <= numerator <= denominator` and `denominator > 0`; partial arguments,
explicit `None`, floats, and invalid ranges raise `ValueError`.

Every hit requires positive intersection and union. Optional filtering then
requires `intersection * denominator >= union * numerator`, using Python
integer products. Even threshold zero does not admit touching or empty boxes.
Hit ordering, overlap areas, existing node actionability, and unmatched-region
indices retain their existing semantics. The future low-IoU regression now
requests `iou_num=1, iou_den=2`; its zero-hit assertion remains, alongside the
ordinary default-mode one-hit positive control.

## 6. STATE schema and regression changes

`vision` is appended after `cdp`, `atspi`, and `godot` in both Python
`SOURCE_KINDS` and the JSON enum. Unknown source kinds remain rejected. Parent
validation checks self/forward references before admitting the current ID into
the seen set, preserves duplicate-ID checks, and retains the diagnostic
`parent must precede the node`. Self-reference is rejected even if a duplicate
ID appeared earlier. `_no_float` recursively inspects every dictionary key and
value, including dictionaries inside lists and tuples, before `json.dumps`;
finite/nonfinite float keys and values raise `StateError`, including mixed-key
dictionaries. Canonical integer and boolean values retain existing behavior.

Fifteen requested expected-failure decorators are removed after their
assertions pass:

| Regression group | Pins converted to ordinary passing regressions |
|---|---:|
| `TestLiveBridgeGaps` identity and changes | 2 |
| `TestCrossDpiRerasterizationC` collapsing-width recovery | 1 |
| `TestIntegerIoUAndGreedyMatching` explicit low-IoU exclusion | 1 |
| `TestA5StateSchemaVisionKind` build/Python/JSON acceptance | 3 |
| `TestVisionBridgeRamContract` identity/identical/patch cases | 3 |
| `TestJq1A6SelfParent` self-parent refusal | 1 |
| `TestSchemaNoFloatDictKeys` four float-key regressions | 4 |

The obsolete ordinary vision-kind rejection now tests vision acceptance plus
unknown-kind rejection. The ordinary width counterexample is updated for
endpoint-residue recovery, while legitimate collapse controls remain. The
`test_layers.py` bridge assertion tests invalid-input rejection and a valid RAM
result; its actor-stub assertion remains intact. Original reference test method
names and `CLAIM_TESTS` mapping are preserved. Positive fixtures and documented
counterexamples, including descriptor/pair noninvariance across DPI, remain.

## 7. Deferred F1/F2 safety pin

`TestLiveSafetyGap.test_a5_d2_missing_fingerprint_irreversible_is_refused`
retains its expected-failure decorator and gains an explicit integration
dependency comment. Its valid AX-shaped fixture, backend identifier, fresh
read callback, fake CDP transport, and refusal assertion are unchanged.

On this isolated source snapshot, the missing-fingerprint entry still obtains
`L0_EXACT` and reaches fake `Runtime.callFunctionOn` dispatch: the observed
fixture has admission true. This is a failure of the desired refusal contract,
not a malformed setup or a successful safety gate. F1 AX hardening and F2
executor hardening must make the unchanged fixture refuse dispatch before its
integrating owner removes the decorator. This task neither edits those files
nor weakens the assertion. Nonactionable vision STATE output does not by itself
repair that separate actor boundary. No real action or browser session is used.

## 8. Observed validation and limits

The same requested combined gate was run before and after implementation:

```bash
python3 -m unittest tests.test_jq1_a5_affordance_constellation_spec tests.test_jq1_a5_cross_dpi_rerasterization_c tests.test_jq1_a5_integer_iou_and_greedy_matching tests.test_jq1_a5_state_schema_vision_kind tests.test_jq1_a5_vision_bridge_ram_contract tests.test_jq1_a6_self_parent tests.test_jq1_a8_schema_no_float_dict_keys tests.test_vision_adapter tests.test_vision_engine_real tests.test_state_schema tests.test_state_budget tests.test_state_diff tests.test_layers
```

| Observation | Result |
|---|---|
| Baseline [VM] | 95 tests in 0.740 seconds; OK, 7 skipped, 16 expected failures; no ordinary failures or unexpected successes. |
| Final combined gate [VM] | 108 tests in 1.478 seconds; OK, 7 skipped, 1 expected failure; no ordinary failures or unexpected successes. |

The remaining expected failure is the F1/F2 safety pin above. The seven skips
are the existing `TestRealVisionEngine` class's external-checkout condition;
the required engine root was unavailable. These results do not claim that a
real external engine executed.

Production/reference comparisons cover literal luma/Sobel, d48 and byte/hash
vectors; actual nonempty rectangle output; contextual checkbox/close proposals;
calibrated checkbox selection; repeated glyph groups; forced pair-hash
collisions; calibration gaps/cascades; integer matching and zero-denominator
metrics; and safe detection-to-STATE serialization. Negative controls require
nonempty positive output, reject imagined contour support and float geometry,
and preserve the unchanged fake-dispatch refusal assertion. Thus an empty
detector, invented border evidence, or silently weakened safety regression
cannot substitute for the intended checks.

Additional RAM checks cover input preservation, proposal permutation
determinism, metadata deep-copy isolation, calibration-stable IDs/digests,
forged proof rejection, bridge-injected endpoint residues and IoU composition,
negative/empty/collapsed fusion geometry, and nested float-key/parent cases.

The later Jules contracts
`fx2-f10-j1-affordance-constellation-and-safety`,
`fx2-f10-j2-vision-adapter-dpi-and-iou-fusion`, and
`fx2-f10-j3-state-schema-vision-selfparent-nofloat` were absent from the retrieved
snapshot. No such test paths were created or edited, and no Jules execution
result is claimed. Their integrating owners retain decorator ownership.

Validation used offline synthetic NumPy RGB frames, local structured fixtures,
and fake CDP. No frames, crops, masks, or binary fixtures were written to disk.
No browser, network, GPU, display server, or external checkout supplied runtime
inference or measurement. All timings above are [VM] observations, not host
benchmarks. Synthetic equality and counterexample tests establish this
implementation contract; they do not establish held-out accuracy across
websites, desktop applications, canvas applications, or games, nor general
cross-DPI template reuse. The pull request is ready for collection, with the
single safety dependency disclosed; acceptance belongs to the orchestrator.
