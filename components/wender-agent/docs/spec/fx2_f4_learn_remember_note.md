# FX2 F4 LEARN / REMEMBER repair note

## Source and collection status

This attempt `a2` is prepared against `oguirado/wender-agent` commit
`820b9810cb986e037f7330f5e6c80a6d6ce4e517`, resolved from the explicit
`bridge/integration` ref. The task metadata records the earlier commit
`97a66e90c7b7886fefb9a969189363274b8f1213`; the newly observed ref governs this
attempt. The assigned branch is
`bridge/fx2-f4-learn-remember-canonical-skills/a2`.

The user authorized the reviewed Store read-normalization change for this
attempt. It is applied here, limited in `wender/remember/store.py` to the map-key
import and `Store._maps`. Publication details and the complete observed gate
output belong to
`.wavemind/bridge/outbox/chatgpt/fx2-f4-learn-remember-canonical-skills/a2/report.md`.
This note does not certify orchestrator acceptance.

The prescribed unmodified gate was observed in the a2 VM with **225 tests,
zero failures, and two expected failures**, exit code **0**. The unittest runner
reported **0.315 seconds** for that run; this is VM test elapsed time, not a
production performance measurement. The two retained pins depend on the absent
real F1 detector. Twenty-one original pins were promoted only after their
semantic assertions passed. The exact gate is run again after the final
document-binding updates, with that output retained in the a2 report.

## Canonical map and ownership

`state_key` uses a versioned typed tuple encoding for exact null, Boolean,
integer, and UTF-8 string components. Empty strings, hyphens, null, zero, false,
and embedded separators remain distinct. Keys do not add compatibility aliases.

`canonicalize_state_key(stored_key, screen_fp, ax_stable_sha)` accepts either the
exact typed key or its exact historical concatenated spelling and returns a plain
typed string. Raw components are required: splitting legacy text cannot recover
sentinel types or delimiter boundaries. The Store read path now rejects one
persisted spelling bound to different identities and remaps recorded edge
endpoints before reconstructing the graph. The helper does not silently change
`state_key` equality or writer behavior. `skills.py` has no declared map-key field or map-journal read function;
rewriting arbitrary strings in procedure metadata would change their meaning.

Complete edge identity and ordering include pre-state, action, post-state, and
changed metadata. Canonical serialization distinguishes Boolean and integer
values, rejects floats, nonstring object keys, cycles, binary values, and reserved
pixel keys. Inputs, returned edges, successors, and snapshots receive nested
copies. Public `nodes` and `edges` remain the existing Store reconstruction and
explicit mutation interface; direct writes to those containers are not protected
read operations. Arbitrary strings cannot be inspected reliably for disguised
frame content; producers must continue supplying metadata only.

## Admission, promotion, and Markdown

Legacy skill admission retains its six rejection stages, extra metadata,
checkpoint metadata, source/verifier truthiness, and Store-owned version conflict
behavior. Malformed containers produce `SkillRejected` instead of accidental
Python type errors. IDs and intents must be nonblank strings and params an object.

C-11 admission supports both the structured twelve-field schema with top-level
support counters and the existing production fixture with counters in evidence.
The latter is not silently translated into structured executable predicates.
Promotion requires exact integer `support_n >= 3`, exact integer `min_err >= 0`,
verified reproduction, nonblank verifier lineage, and a positive integer version.
Promotion allocates version one or the prior admitted revision plus one.

The Markdown wrapper contains a single canonical Unicode JSON line. Parsing
rejects duplicate keys, floating/nonfinite numbers, alternate envelopes,
noncanonical JSON spellings, invalid schemas, and trailing content. The C-11
document distinguishes this production API from its preserved independent
reference contract, with historical and current source coordinates maintained
separately.

## Verified segment handoff and replay

Successful segment outcomes contain a complete admitted legacy skill record.
Handoff preserves explicit receipt evidence and the actual injected verifier's
lineage, or identifies that executed callable by module and qualified name when
the receipt does not supply a name. Contradictory verification claims and binary
metadata are refused. Default checkpoint receipts describe verified outcomes;
they do not invent STATE predicates or C-11 support counts. Automatic replay
requires explicit supported expectations. A nonstring labeler intent is not
coerced into a textual skill intent.

Replay validates exact integer `runs >= 2`, supported expectations, and exact
checkpoint indices before calling a driver. It owns copies of the draft, action
arguments, and observed states. It preserves auxiliary evidence while recording
actual replay count, verifier, summary digest, and version. No prior version
allocates one; an exact positive prior version allocates its successor. This is
local revision allocation, not a concurrent allocator or journal migration.
The demonstration-stage stubs and integer reproduced-share metric remain unchanged.

## F1 dependency and STOP boundary

When installed, exploration calls the real `wender.perceive.stopstate.detect`
API before accepting each newly observed state into its map or requesting
candidates. This includes
initial, post-action, replay/drift, and post-reset observations. A true STOP receipt
latches the attempt, including at the action budget boundary. No later action,
observation, reset, or candidate request is made after that latch.

The bound source commit does **not** contain `wender/perceive/stopstate.py`, which
lands separately in `fx2-f1-perceive-wait-text-stopstate`. Import is optional:
absence preserves normal exploration without STOP detection and adds
`"stopstate": "unavailable"` to the receipt. Only absence of that exact module is
treated as optional; a present detector's import dependency errors, invalid
receipt, or execution errors remain errors.

The two original real-STOP pins remain under `expectedFailure`, with comments
naming the F1 task. Seven new receipt-orchestration tests pass without the real
module and therefore remain ordinary tests. Their missing-module case exercises
the actual optional import. Explicit STOP receipts cover the four boundaries;
these tests do not establish the absent detector's detection accuracy. The
focused exploration run has 17 tests, zero failures, and two expected failures.
This layer cannot prove that a driver's observation performs no internal page
evaluation; that transport preflight belongs to the perception/driver owners.

## Applied Store read normalization and remaining boundary

The authorized Store change replaces its map-key import with
`canonicalize_state_key` and integrates that helper into `Store._maps`. The
reader validates each stored spelling against its raw identity fields and
reconstructs the node under its canonical typed key. It keeps additive
observation counts and a temporary per-program table of observed old and typed
spellings. One spelling cannot designate two typed identities: sentinel or
delimiter collisions, and a legacy spelling that shadows another canonical key,
are rejected as `node identity conflict`.

Edge endpoints are resolved through that table and must identify already
observed nodes. The resulting graph contains typed nodes and typed endpoints;
no alias nodes are created, and the temporary spelling table is not exported.
Malformed edge fields, unknown endpoints, invalid counts, record integrity,
sequence order, and metadata guards retain their validation boundaries. The
three earlier failures caused by rejecting a valid legacy first record before
its intended line-two check are resolved by this applied read integration.

Loading a map does not rewrite the journal. The existing append and compaction
functions are unchanged: newly observed ProgramMap identities use typed keys,
and explicit compaction serializes the normalized graph through its existing
write path. A changed encoding alone is not evidence of general legacy-journal
compatibility. This bounded reader uses recorded raw identity fields; it cannot
recover identity information already lost or resolve conflicting historical
claims silently. Broader durable migration and recovery policy remain with the
Store owner. Existing versionless skill evidence is not assigned an inferred
previous version.

A separate offline metadata-only probe demonstrates a remaining Store append
issue: append two batches with identical endpoints/changes and actions containing
`{"flag": true}` and `{"flag": 1}`; reload retains one edge. `Store.append_map`
uses Python membership equality before replaying into the typed ProgramMap.
This **known issue belongs to the Store owner**. The authorized import/read-path
change leaves that append predicate untouched. A passing prescribed gate does
not establish cross-batch Boolean/integer edge preservation or real F1 detection
accuracy.

## Scope

All prepared changes are within the authorized a2 paths. The Store change is
limited to its map-key import and `_maps` read normalization; its append,
compaction, skill-version, integrity, and filesystem-writing implementations
remain unchanged. Reserved tests, inboxes, protocol/state files, and other
workers' outboxes remain unchanged. This attempt uses only its a2 outbox.
Tests use offline in-RAM frames and metadata-only temporary journals; no frame
files or live services were used.
