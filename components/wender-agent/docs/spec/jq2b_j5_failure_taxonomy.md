# JQ2-B J5 — Closed failure taxonomy and offline episode evidence

## Source and interface evidence

Read `wender/learn/multiwin_scorecard.py`, `wender/perceive/godot.py`, and
`tests/test_jq2a_m7_c1_replay_scorecard_implementation.py` with an explicit
`bridge/integration` ref. The requested scorecard file SHA-256 is
`23f5013c5fdbbbd2b0b2e3b52eff999ea60fa7467f575b04ffe071d8c1f089ef`;
verbatim line 144 is `class Scenario:`.

- `wender/learn/multiwin_scorecard.py:152-168` defines immutable `WindowEvidence`,
  and `:179-185` defines `Scorecard`; neither record is modified.
- `wender/learn/multiwin_scorecard.py:948-952` uses nullable denominator
  evidence; `:974-995` rejects missing or foreign rows; `:1156-1183` gates
  exactness and terminal completeness. J5 episode identity is *separate*.
- `wender/perceive/godot.py:63-70` declares exact seven-field Holdings
  outcome records and `accepted/rejected/proposed` statuses.
  `:770-799` validates required outcome fields, tick/sequence bounds,
  engine reason grammar and state SHA-256.
- `tests/test_jq2a_m7_c1_replay_scorecard_implementation.py:212-248`
  exercises a Godot fixture through a RAM-only outbox; `:261-272` creates
  distinct CDP and Godot window handles. It does not supply J5 episode trials.

## Public APIs and invariants

`classify_failure(plane, reason, *, status=None) -> Failure | None` preserves
all **22** exact, case-sensitive T2 engine reasons under `T2/` and all **29**
closed harness codes under their original `CAPTURE/`, `SELECTOR/`, `ADAPTER/`,
`TRACE/`, `INFRA/`, `REPLAY/`, or `EVIDENCE/` namespaces. The two namespaces
are disjoint. Unknown, wrong-plane, or accepted-with-reason inputs return
`EVIDENCE/UNMAPPED`, with *only* a 16-hex SHA-256 digest of the uncontracted
value. Missing rejection evidence returns `EVIDENCE/AUSENTE`. Accepted with
null reason returns no failure. A `proposed` outcome is not a rejection.

`audit_episodes(episodes, manifest, *, scorecard=None, validators=None) ->
EpisodeVerdict` accepts `EpisodeEvidence` records with explicitly declared
manifest membership, cohort, source policy, expected terminal, expected reason,
independent task postconditions, rational completion/exactness/trail/outcome
thresholds, and independent positive denominators. A mismatch fails; absent
or zero denominator gives `UNKNOWN` with null numerator and denominator.
Every eligible episode belongs to exactly one of completed/refused/incomplete;
excluded and unsupported are separately counted. A safe, *matched* rejection
is refusal evidence, not economic completion; local refusals do not impersonate
emitted accepted outcomes. T2 outcomes must have all seven Holdings fields;
CDP fixtures have separate request/trace identities and harness reasons.

The verdict has `eligible`, `completed`, `refused`, `incomplete`, `excluded`,
`failures`, `metrics`, `reward=None`, `reward_status='DESIGNING'`,
`confidence={'status':'AUSENTE','unit':'complete-episode','method':None,
'lower':None,'upper':None}` and `passed`. Metrics are integer counts or exact
integer numerator/denominator pairs; no invented universal economic threshold.
Frame rows are descriptive correlated evidence only, not independent trials.
An optional structural Scorecard is consumed without importing or editing its
class; it must have passed and expose positive exactness/terminal denominators.
Injected validators are keyed by source policy and cannot silently certify a
missing or malformed authoritative outcome.

## Offline gate and integration limits

All fixtures are authored targets; `tests/test_jq2b_j5_failure_taxonomy_implementation.py`
exercises real public APIs, exact-code controls and named negative mutations.
No network, native Godot/CDP, process launch, external clocks, pixel persistence,
receipt dump or host timing is used. Only stdlib is required for production;
the optional test RAM frame uses numpy if installed. No sibling JQ2-B module,
pending focus, scheduler, discovery, or driver is imported. Vision-scorecard
composition remains conditional on the **unmerged JQ2-A vision prerequisite**;
it is not cited as an available implementation.

Host-spec anchors `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:447,501,509,517,525,760,764,780`
are contract references, not files read by this worker. Live process, native
capture, production scoring, verified earlier-wave admission receipts and
conductor dispatch authorization are **AUSENTE**, not measured PASS.
