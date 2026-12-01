# Router C5: bounded keyboard and pointer execution contract

**Status: PROPOSAL, with an executable local reference policy.** This change adds
this specification and `tests/test_jq1_a7_keyboard_pointer_contract.py`. It does
not add operations to the production executor, repair its verification, or
establish browser, CDP-version, operating-system, or Radix compatibility.

Task: `jq1-a7-keyboard-pointer-contract`, attempt `a1`, worker `chatgpt-f`.
The task's supplied research summary is the basis of the proposed event recipes.
Host research files and host compatibility runs are **AUSENTE**.

## 1. Source binding and evidence

All seven bound files were read through the GitHub connector with the explicit
ref `bridge/integration`. The ref resolved to
`f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` before the reads and still resolved to
that commit afterward. Base64 retrieval preserved file bytes; locally computed
Git blob object hashes matched every returned blob SHA. The source links below
are pinned to that observed commit; line numbers refer to those exact files.

The inbox task card and metadata instead record
`ce8ead12e34ab9260f1268d103c6af5bd429a4e7`. The operator prompt explicitly requires
resolving and reading the live requested ref, so the observed live commit governs
this work. The repository's generic `web/<tool>/<task-id>` branch convention is
also superseded by the operator's exclusive branch
`bridge/jq1-a7-keyboard-pointer-contract/a1`.

| Request | Exact answer from the bound executor bytes |
|---|---|
| E0: SHA-256 of `wender/act/cdp_executor.py` | `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802` |
| E1: line 218, without line terminator | `def run_ax_action(cdp, session_id, nodes, action, read_nodes,` |

The seven source files are the executor, coordinate helper, ChromeDriver, AX
implementation, P1 known-issue register, executor unit tests, and WA1 executor
pins. Their relevant implementation and test locations are cited below.

## 2. IMPLEMENTED behavior at the observed commit

| Surface | What the bound code implements | Verified source |
|---|---|---|
| Operations | `click`, `focus`, `type`, `select` only. New keyboard and menu-path operations are AUSENTE. | [cdp_executor.py:14-30][e-ops] |
| Input validation | Dict action; nonempty string target; string `type.text`/`select.value`; boolean irreversible and coordinate flag; positive non-boolean integer retries; nonnegative integer wait. Only `expect` has an unknown-field whitelist. There is no configured maximum retry/wait cap. | [cdp_executor.py:38-108][e-validation] |
| Dispatch | Scroll target into view, resolve backend DOM node, call fixed JS. `type` sets `.value` and dispatches synthetic input/change; `select` assigns value and dispatches change. Neither is the proposed literal insertion path. | [cdp_executor.py:18-29][e-ops], [175-214][e-dispatch] |
| Irreversible gate | Initial and, when available, fresh untied L0/L1 match. A matched fresh backend node can replace the original target. Reader exhaustion or a non-list fresh result can bypass the fresh gate. | [cdp_executor.py:226-253][e-gate], [ax.py:239-300][ax-match] |
| AX attempts | Default three total attempts; every iteration dispatches before reading/verifying. Verification failure refreshes the target only if the same ID survives with a backend ID. Ordinary exceptions, including post-send read errors, can cause redispatch. | [cdp_executor.py:218-219][e-entry], [283-312][e-loop] |
| Coordinate fallback | One additional attempt after failed AX attempts; reversible click only, opt-in only. Move, left press, left release share the integer center. | [cdp_executor.py:314-364][e-pointer] |
| Box lookup | Prefer valid action box, then node box, then DOM box model. Quad conversion rounds; freshness, viewport, scroll-space and DPR checks are AUSENTE in this path. | [cdp_executor.py:144-172][e-box] |
| Receipt | Exactly `ok`, `path`, `attempts`, `verified`, `pre_sha`, `post_sha`, `error`. Flags are integer 0/1; paths are `ax` or `coordinates`; `schema.dumps` checks serialization before return. | [cdp_executor.py:294-304][e-loop], [339-376][e-receipts], [test_cdp_executor.py:119-134][t-receipts] |

### 2.1 Current verification and why unchanged clicks bypass fallback

`_verify_expect` requires a surviving target but immediately accepts it when
`expect` is falsey. With `expect=None`, an unchanged JS click can therefore
return `ok=1, verified=1` before the coordinate branch is considered. The P1
register requests precisely the opposite routing for pointer-driven menus:
an unchanged JS click should become eligible for a reversible pointer fallback.
This is an implementation gap, not a behavior repaired by this task.
([cdp_executor.py:111-141][e-verify], [283-314][e-loop],
[KNOWN_ISSUES_P1_WEB.md:13][known])

There is already a separate AX navigation exception: if `expect is None`, the
target disappears, and the new AX hash differs, the action succeeds without
redispatch. An empty dictionary is not `None` for that exception. The coordinate
branch lacks this exception and only calls `_verify_expect`; a successful
navigation from a pointer action can consequently be reported as failure.
([cdp_executor.py:289-304][e-loop], [337-364][e-pointer])

Explicit target states compare string values. Explicit target names support
normalization and re-resolution through a renamed stable ID or the same backend
ID and role. A missing target does not satisfy a target-specific expectation.
There is another freshness limitation: `_next_nodes` can reuse a snapshot read
for the pre-action irreversible gate as post-action evidence. Neither that
snapshot nor an input-command acknowledgment proves a fresh application outcome.
([cdp_executor.py:111-141][e-verify], [265-281][e-next])

### 2.2 Coordinate helper and caller are separate contracts

`coordinates.box_center` uses floor division. `css_to_device` supplies a separate
integer DPR conversion. `plan_click` rejects irreversible actions, missing or
empty boxes, and centers outside an optional scroll-offset viewport; it then
emits the unadjusted center. Its malformed-box and integer validation is not the
executor's validation. The executor does not import this helper and independently
implements its pointer fallback. No consistent document-to-viewport conversion
between these two paths is established by the bound files.
([coordinates.py:14-84][coordinates], [cdp_executor.py:9-12][e-imports],
[314-336][e-pointer])

`coordinates.plan_type` only returns a parameter plan containing `insertText`;
it does not send a command or enable an executor operation. Native literal text
insertion support in `run_ax_action` remains **AUSENTE**.
([coordinates.py:88-91][coord-text], [cdp_executor.py:77-86][e-validation])

`ChromeDriver.candidate_actions` proposes only clicks on actionable links and
buttons; its irreversible heuristic checks name substrings delete/remove/pay.
`act` reads raw AX, prunes it, releases Accessibility in a `finally` after raw
retrieval, then calls the executor with `retries=2`. It does not enable
coordinates, raises on a failed receipt, and does not return a success receipt.
Keyboard candidates, acceptance barriers, and propagated richer receipts are
**AUSENTE** in this caller. ([chrome_driver.py:108-140][driver])

### 2.3 What the real AX hash can and cannot establish

The stateful hash covers canonical depth, role, normalized name and state attrs.
Backend IDs, boxes, focus and editable text value are absent from that canonical
representation. The retained state attributes are busy, checked, current,
disabled, expanded, hidden, pressed and selected; focused and text value are not
retained by pruning. Stable IDs exclude state attrs and backend IDs.
([ax.py:46-47][ax-states], [137-165][ax-prune], [173-203][ax-hash])

Therefore a changed hash is evidence of represented state change, not proof of
the intended business effect. An unchanged hash cannot prove that focus or text
insertion failed. The text acceptance barrier below must inspect separate
application evidence. Read-only AX retry is already a separate operation, with
three attempts and failure propagation. ([ax.py:75-91][ax-read])

## 3. Protocol requirements versus proposed policy

The official [Input PDL][cdp-input], consulted on 2026-10-19, provides schema
evidence only. `dispatchKeyEvent` requires `type`; its key/code/text, virtual-key
and modifier fields are optional. `insertText` is experimental and requires a
string `text`. `dispatchMouseEvent` requires type/x/y; coordinates are numbers
in main-frame viewport CSS pixels. Button, buttons and clickCount are optional.
Modifier bits are Alt 1, Control 2, Meta 4 and Shift 8.

Everything below is a **PROPOSAL**: the closed action schema, integer-only
geometry, chosen key table, down/up recipes, same-point click, freshness checks,
limits, and acceptance policy. Optional CDP parameters can be required by this
narrower local profile without becoming universal protocol requirements.
The remote reference tests do not instantiate Chromium or validate a framework.

## 4. PROPOSAL: C5 boundary and exact normalized actions

C5 is one future bounded execution policy shared by `cdp_executor` and
`ChromeDriver`, not a second caller-side raw Input dispatcher. The executor
would own validation, planning, send accounting, and outcome verification;
ChromeDriver would supply the current session/document, refreshed target data,
an application profile, and read-only observations. Both would use the same key
and pointer rules. None of those production integrations is included here.

### 4.1 Closed action schema

For each row, allowed keys are its required keys plus its listed optional keys.
Unknown keys, unknown operations, invalid types, or unsupported combinations
fail before any send. Strings are literal strings, not expressions or templates.
`target` is a nonempty pruned AX node ID; its current identity must be resolved
inside the bound session and document before dispatch.

| Operation | Required keys and types | Optional keys and defaults |
|---|---|---|
| `press` | `op="press"`, `target:string`, `key:Key` | `modifiers:int=0`, `profile:"nontext"|"enter_text"="nontext"`, `expect:Expectation|null=null`, `irreversible:bool=false`, `after_insert:string` conditional below |
| `insert_text` | `op="insert_text"`, `target:string`, `text:string`, `insertion_id:nonempty string` | `irreversible:bool=false`; application acceptance comes from the execution context, not caller-supplied success flags |
| `hover` | `op="hover"`, `target:string` | `expect:Expectation|null=null`, `irreversible:bool=false` |
| `lpath_click` | `op="lpath_click"`, `target:string`, `origin:[int,int]` | `expect:Expectation|null=null`, `irreversible:bool=false` |

`Key` is exactly one of Enter, Escape, Tab, Backspace, ArrowLeft, ArrowUp,
ArrowRight, ArrowDown. `modifiers` is a non-boolean integer in `[0,15]`.
`profile="enter_text"` is allowed only for Enter. No caller-supplied text,
character events, virtual-key codes, native-key codes, commands, autorepeat,
button counts, or timestamp overrides are accepted by this version.

`Expectation` is a nonempty object with only `target_name:string` and/or
`target_states:object`. A supplied state object must be nonempty, contain only
the existing AX state whitelist, and map to exact string values. Empty objects,
null nested predicates, unknown keys, booleans as state values, and numeric
coercions are rejected. All supplied predicates must hold. `target_name=""`
is a meaningful name predicate. `expect=null` chooses the limited change policy
in section 7; it never implies successful submission.

The versioned router would own an insertion ledger keyed by session, document,
target and `insertion_id`. For an Enter that concludes an insertion workflow,
`after_insert` must identify that accepted insertion. Omitting it must not bypass
an existing pending insertion barrier. A standalone Enter on a non-text control
uses a separately configured semantic profile. The test-local model represents
one insertion identity with one object; persistence and cross-object deduplication
are **AUSENTE** and remain production integration work.

Examples of proposed caller data (IDs are illustrative):

```json
{"op":"insert_text","target":"composer-id","text":"Hello, world","insertion_id":"turn-7"}
{"op":"press","target":"composer-id","key":"Enter","modifiers":0,"profile":"enter_text","after_insert":"turn-7"}
{"op":"hover","target":"menu-id","expect":{"target_states":{"expanded":"true"}}}
{"op":"lpath_click","target":"submenu-id","origin":[20,20],"expect":{"target_states":{"selected":"true"}}}
```

### 4.2 Context fields are not CDP fields

The proposed controller provides document/session identity, a monotonically
increasing observation generation, focused/editable target evidence, a current
viewport, fresh hit-test geometry, and a trusted application acceptance reader.
These are internal policy inputs. In particular, a box, `box_generation`,
`current_generation`, readiness flag, or evidence string is not passed to Input
as an invented protocol parameter. Generations must increase even when the AX
hash stays equal; they identify reads, not content changes.

Caller-supplied geometry cannot override refreshed geometry. Scroll, layout
change, target replacement, focus loss, menu reflow, or navigation invalidates
the relevant cached context. A fresh irreversible match must fail closed if its
evidence cannot be obtained. Pointer operations refuse `irreversible=true`;
keyboard operations must preserve the existing untied L0/L1 authorization rule
where irreversibility applies, with new post-read freshness safeguards.

## 5. PROPOSAL: keyboard mapping and literal insertion

### 5.1 Key and modifier tables

The profile chooses the following exact optional payload values. These are
contract fixtures, not results measured in a host browser.

| `key` | `code` | `windowsVirtualKeyCode` | Default down type | Text payload |
|---|---|---:|---|---|
| Enter | Enter | 13 | rawKeyDown | Absent in `nontext`; `"\r"` only on `enter_text` down |
| Escape | Escape | 27 | rawKeyDown | Absent |
| Tab | Tab | 9 | rawKeyDown | Absent |
| Backspace | Backspace | 8 | rawKeyDown | Absent |
| ArrowLeft | ArrowLeft | 37 | rawKeyDown | Absent |
| ArrowUp | ArrowUp | 38 | rawKeyDown | Absent |
| ArrowRight | ArrowRight | 39 | rawKeyDown | Absent |
| ArrowDown | ArrowDown | 40 | rawKeyDown | Absent |

| Modifier name | Mask bit | Example in this profile |
|---|---:|---|
| Alt | 1 | Alt plus ArrowLeft uses 1 |
| Control (`Ctrl` in the named helper) | 2 | Control plus ArrowLeft uses 2 |
| Meta / Command | 4 | Meta plus ArrowLeft uses 4 |
| Shift | 8 | Shift plus Tab uses 8 |
| None | 0 | Unmodified Enter uses 0 |

Combine distinct bits with integer OR; Control plus Shift is 10. The optional
test-local named helper accepts exactly Alt/Ctrl/Meta/Shift and rejects duplicate
names and aliases; the external action accepts the integer mask. The mask is
attached to the chosen key events; it does not insert additional modifier-only
events. Standalone modifier key presses, physical left/right modifier mapping,
arbitrary printable keys, AltGraph, platform shortcut semantics, IME composition
control, and keypad Enter are **AUSENTE** from this bounded version. Reject
aliases such as Return/Esc/Left, chord strings such as Ctrl+Enter, unknown or
non-string keys, booleans, floats, negative masks, and masks above 15.

### 5.2 Exactly one Enter profile

For the unmodified text-producing Enter profile, choose exactly these commands:

```json
["Input.dispatchKeyEvent",{"type":"keyDown","key":"Enter","code":"Enter","windowsVirtualKeyCode":13,"modifiers":0,"text":"\r"}]
["Input.dispatchKeyEvent",{"type":"keyUp","key":"Enter","code":"Enter","windowsVirtualKeyCode":13,"modifiers":0}]
```

For the nontext alternative, replace the down type with `rawKeyDown` and omit
text; retain one matching `keyUp`. Do not add rawKeyDown before keyDown, add a
`char` event, attach text to keyUp, or append a newline insertion. Other supported
keys use one rawKeyDown and one keyUp from the table. In the minimal profile,
`unmodifiedText`, nativeVirtualKeyCode, location, autoRepeat, isKeypad,
isSystemKey and timestamps are omitted. A future version may explicitly opt into
them after host validation; omission is not a claim that the protocol forbids
them. Event metadata alone does not establish focus ownership or submission.

### 5.3 Literal insertion is one command

After independently verifying the intended editable target owns focus, dispatch
one `Input.insertText` with `{"text": literal}`. Preserve the exact string,
including whitespace, Unicode and embedded newlines. Do not trim, normalize,
escape it as executable code, expand placeholders, clear/replace the control
implicitly, or add per-character key commands. This says nothing about which DOM
events Chromium or a framework may subsequently generate.

An acknowledgment records completion of the protocol request, not acceptance by
the application. Do not derive text acceptance from a successful send, the AX
name, a changed hash, a fixed sleep, or an unrelated enabled button. A profile
must attest the exact requested literal in the intended control and its
application-ready state, using evidence obtained after insertion. If the profile
cannot observe those facts, acceptance is **AUSENTE** and Enter is refused.
Selection/replacement semantics and partial text truncation require host checks.

### 5.4 Application acceptance state machine

The local reference model has one insertion identity and these logical stages:

| Stage / event | Permitted transition and effect |
|---|---|
| READY with valid fresh focus/editability | Consume insertion identity before sending; at most one insertText invocation. |
| Insertion request acknowledged | INSERT_ACKED; submission remains forbidden. |
| Post-insertion observation lacks acceptance | Stay pending within the observation budget; do not insert again. |
| Fresh exact text, matching target, accepted/focused evidence | ACCEPTED at that observation generation. |
| Enter while still at the accepted generation | Consume the submission opportunity before down; send the chosen pair once. |
| Successful pair | SUBMISSION_ACKED in the local accounting: one submission attempt, not proof the application submitted. |
| Send failure or ambiguous partial send | UNCERTAIN; no duplicate insertion, Enter replay, or profile-switch retry. |
| Observation/prepare budget exhausted, timeout, stale acceptance | Refuse dispatch; require a new observation/reconciliation decision, never automatic replay. |

The acceptance reader is trusted only as an injected reference-model input in
these tests. Its evidence must become a real application observation in a future
integration. The external action must not be able to self-certify acceptance.
No universal submission guarantee follows from Enter: forms, composers,
multiline fields and framework handlers can apply different semantics.

## 6. PROPOSAL: integer CSS pointer geometry

The reference policy accepts exactly four non-boolean integers for a box
`[x,y,w,h]`, with positive width and height, and exactly two positive integers
for viewport `[width,height]`. Box x/y may be negative for partially clipped
elements, but the chosen center and every emitted waypoint must be within
`0 <= x < width`, `0 <= y < height`. Reject floats, booleans, strings, malformed
lengths, empty extents and out-of-viewport points before any send. Use
`cx=x+w//2`, `cy=y+h//2`; do not round through floating point.

Coordinates are already main-frame viewport CSS pixels at this boundary. Do not
apply `css_to_device` or scale by DPR before Input dispatch. Document CSS boxes
must be converted by subtracting the current scroll offset before this boundary.
Frame transforms, zoom and occlusion require verified host geometry; if their
coordinate space cannot be established, refuse instead of guessing.

The box must have a positive `box_generation` equal to the current observation
generation. Re-resolve after scrolling or moving across a menu boundary before
using the box. The adapter must establish that the chosen point hits the intended
visible target; a geometric center alone is not a hit-test proof. If layout
changes between waypoint segments, cancel the stale plan and re-observe under
the bounded preparation budget before any button pair.

### 6.1 Orthogonal waypoints, including the left mirror

For origin `O=(ox,oy)` and target center `T=(cx,cy)`, use elbow `E=(cx,oy)`.
The intended sequence is O, E, T; omit consecutive duplicates. Each segment
changes at most one coordinate. Direction follows the observed target geometry;
do not hard-code a right-opening submenu assumption.

| Menu direction | Origin | Elbow | Target center |
|---|---|---|---|
| Right opening | (20,20) | **(100,20)** | (100,80) |
| Left mirror | (100,20) | **(20,20)** | (20,80) |

`lpath_click` emits mouseMoved for the retained waypoints, then one left
mousePressed and one left mouseReleased at T, both with clickCount 1. The final
move, press and release therefore have exactly the same x/y. Hover emits movement
to the target only and never a button pair. This path is a proposed recipe for
host testing; it does not prove a submenu grace-region implementation accepts
it. The reference policy does not interpolate animation or simulate human input.

Only the required position/type fields and the chosen left button/clickCount
are emitted by this profile. Optional `buttons`, mouse modifier, pressure,
pointer-type and timing fields require an explicit later profile decision. A
controlled host test must determine whether a particular application needs them.

## 7. PROPOSAL: verification, fallback, partial sends and bounds

### 7.1 Verification policy using the real repository hash

For a completed click sequence and a valid fresh post-read, compute
`pre_sha=ax.snapshot_sha(initial_nodes, True)` and
`post_sha=ax.snapshot_sha(post_nodes, True)` with the actual repository function.
No fake hashes or mocked equality outcomes are admissible in the reference tests.

| Expectation | Fresh observation | Proposed decision |
|---|---|---|
| `None` | Same hash, target still present | Unverified; not a successful click. |
| `None` | Changed hash, target still present | Verified only as represented state change. |
| `None` | Changed hash, target missing | Verified as the existing navigation-style change exception; stop redispatch. |
| Nonempty explicit predicates | Every target predicate holds | Verify the predicates, even if already true and the hash is unchanged; this is state satisfaction, not proof of a new transition. |
| Nonempty explicit predicates | Missing target or any predicate fails | Unverified even if another part of the page changed. |
| `{}`, malformed predicates, unreadable post-state | No meaningful evidence | Reject/fail closed; never silently treat as `None`. |

Changed state plus a missing target does not prove a URL navigation: removal,
renaming and unrelated churn can also change AX. The exception prevents unsafe
redispatch and is deliberately weaker than an explicit destination expectation.
The host should add a semantic destination or outcome profile when correctness
requires it. The local model verifies same-ID target predicates and a normalized
renamed stable ID using real AX helpers. It does not reproduce the production
verifier's additional same-backend-ID/role fallback.

For ordinary reversible `click` with `expect=None`, a completed JS attempt that
leaves the snapshot unchanged may route to **one** refreshed pointer attempt
when coordinates are explicitly allowed and a registered application policy
permits that fallback. An unchanged AX snapshot is not global proof of no effect;
without that policy, stop unverified. Do not replay the JS loop first, convert an
irreversible operation to coordinates, or fall back after an ambiguous partial
dispatch. Apply the same target-gone change exception after the pointer attempt.
The new tests cover the reference verifier, not production dispatch routing.

Generic hash-change verification is unsuitable for focus, insert_text, and a
hover that only affects unrepresented UI. Use explicit semantic evidence for
those operations or report dispatch acknowledgment with `verified=0`. Focus and
text acceptance must use the independent context observations in section 5.

### 7.2 Bounded retry and uncertainty policy

Proposed default budgets are two preparation reads and three acceptance reads,
with a hard maximum of three for either configured count. These are policy
constants, not measured tunings. A host implementation also needs a finite total
deadline and bounded transport/read calls; the offline model uses no real waits.
A proposed initial host envelope is 250 ms between observations and a 2,000 ms
total action deadline, with both defined as integer milliseconds and subject to
compatibility validation. That deadline must include nested reads, not restart
on each observation. Actual host deadline enforcement is **AUSENTE** here.

| Condition | Allowed next step | Forbidden replay |
|---|---|---|
| Target/focus/box unavailable before any Input send | Retry read-only preparation within its budget. | Reuse an old box or fabricate readiness. |
| insertText acknowledged but not accepted | Retry independent acceptance reads within budget. | Insert the literal again or send Enter early. |
| A send was attempted and raised | Record uncertain delivery; reconcile through observation. | Assume exception means nothing reached the browser. |
| Key down or mouse press acknowledged, later send failed | Preserve attempted/acknowledged prefix and possible held input state; stop. | Replay the whole pair, switch Enter profiles, or add another click. |
| Post-send read fails | Retry observation only within remaining budget. | Repeat an already possibly effective input operation. |
| Changed navigation-style snapshot | Return the qualified change result and stop. | Redispatch against a replacement page. |

The test-local one-shot dispatcher locks before the first send and records each
attempt plus the acknowledged prefix. It refuses a second run after success or
failure. A future cleanup policy may attempt one release for a possibly held
key/button only after validating that the original session/document is still
appropriate; cleanup must have a separate count and cannot turn an uncertain
business effect into success. Automatic compensation, actual held-input sensing
and crash recovery are **AUSENTE** from the reference implementation. A release
can itself trigger handlers, so it is not a license to retry.

### 7.3 Receipts and caller migration

Do not silently add keys to the legacy seven-field receipt: existing unit tests
pin its exact shape. A proposed versioned C5 envelope would retain that receipt
and separately expose operation identity, dispatch status (`not_sent`,
`acknowledged`, `uncertain`), attempted/acknowledged event counts, observation
generation, verification kind (`state_change`, `expectation`, `application`),
acceptance status and submission-attempt count. Use integer counters/flags and
strings/null; never infer an application result from the acknowledged count.
These envelope fields are proposals, not current API fields.

`ChromeDriver` would need explicit opt-in to C5 action generation, coordinate
fallback and application profiles; fresh per-action evidence; and a reviewed
way to propagate detailed receipts to callers. Its current success return is
None, so this migration needs a versioned interface or caller updates. A failed
or uncertain result must not cause an outer generic retry of insert/Enter/click.
No production caller contract is changed by this commit.

## 8. Offline reference tests and compatibility limits

Run from the repository root:

```sh
python3 -m unittest tests.test_jq1_a7_keyboard_pointer_contract
```

The new module uses `unittest`/`unittest.mock` and imports the repository's AX
module directly. It labels its remaining planners, verifier and state machine
as a local PROPOSAL. Tests exercise key/profile validation and exact payloads,
literal insertion, acknowledgment-versus-acceptance, one submission attempt,
duplicate/partial-send refusal, bounded reads, fresh integer boxes, right/left
orthogonal menus, hover, and real AX hashes on local initial/changed nodes.
They test behavior, not whether this document contains certain words.

Existing suites already exercise current JS operations, retry dispatch,
irreversible gates, coordinates and receipts ([test_cdp_executor.py:136-467][t-existing],
[test_wa1_executor_pins.py:102-295][t-pins]). The new module does not call
`run_ax_action`, recreate Jules production-dispatch repros, or pretend to close
WP1-03. It complements those tests with an executable policy proposal.

The source pin module's introductory receipt description calls flags booleans,
while the implementation and exact receipt assertions require non-boolean
integers; this document follows the latter ([test_cdp_executor.py:127-129][t-receipts]).
No network, browser, GPU, desktop, screenshot capture, frame output or host
research file is needed to run the new tests. Any test timing reported with the
delivery is **VM**, not a host performance measurement. Passing these tests is
not orchestrator acceptance and cannot demonstrate actual application submission
or CDP/Radix compatibility.

### AUSENTE: work requiring later host validation

- Production C5 operations, shared router integration and improved click fallback.
- Target/focus/selection evidence readers and exact application text acceptance.
- CDP/browser/OS-specific event interpretation, IME and modifier semantics.
- Real right/left submenu behavior, occlusion and iframe/zoom/scroll geometry.
- Safe release compensation, finite transport deadlines and crash-persistent deduplication.
- Semantic navigation/submission guarantees; real host timing or success rates.

[e-ops]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L14-L30
[e-imports]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L9-L12
[e-validation]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L38-L108
[e-dispatch]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L175-L214
[e-entry]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L218-L219
[e-gate]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L226-L253
[e-verify]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L111-L141
[e-next]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L265-L281
[e-loop]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L283-L314
[e-box]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L144-L172
[e-pointer]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L314-L364
[e-receipts]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L339-L376
[coordinates]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/coordinates.py#L14-L84
[coord-text]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/coordinates.py#L88-L91
[driver]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/learn/chrome_driver.py#L108-L140
[ax-states]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/perceive/ax.py#L46-L47
[ax-read]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/perceive/ax.py#L75-L91
[ax-prune]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/perceive/ax.py#L137-L165
[ax-hash]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/perceive/ax.py#L173-L203
[ax-match]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/perceive/ax.py#L239-L300
[known]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/docs/spec/KNOWN_ISSUES_P1_WEB.md#L13
[t-receipts]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/tests/test_cdp_executor.py#L119-L134
[t-existing]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/tests/test_cdp_executor.py#L136-L467
[t-pins]: https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/tests/test_wa1_executor_pins.py#L102-L295
[cdp-input]: https://github.com/ChromeDevTools/devtools-protocol/blob/master/pdl/domains/Input.pdl
