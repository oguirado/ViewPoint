# jq1-a7-keyboard-pointer-contract / a1

Status: ready for collection as a proposed contract plus local reference-policy
tests. Orchestrator acceptance is not certified.

Branch: `bridge/jq1-a7-keyboard-pointer-contract/a1`.
Integration target: `bridge/integration`.

## Source evidence

- Source access mode: MCP, through the installed GitHub connector in this chat.
- Requested ref: `bridge/integration`.
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`.
- The ref was resolved before source retrieval and checked again afterward with
  the same observed commit. The authorized writer branch is based on that commit.
- Prompt binding: `PROMPT-ID jq1-a7-keyboard-pointer-contract a1 e0948241361798e5`;
  nonce `e0948241361798e5`.
- Read the inbox `task.md` and `task.json` first at the explicit requested ref.
  Their embedded source commit is the older
  `ce8ead12e34ab9260f1268d103c6af5bd429a4e7`; the operator's explicit live-ref
  instruction governs this work. The generic repository web-agent branch rule
  was likewise superseded by the operator's exclusive named branch.

All seven bound sources were fetched with
`mcp__codex_apps__github_fetch_file`, explicit `ref=bridge/integration`, and
`encoding=base64`. Decoding preserved exact bytes. The Git blob SHA was
independently recomputed as SHA-1 over the Git blob header and exact content,
and matched the connector's reported blob SHA for every source.

| Bound file | Verified Git blob SHA |
|---|---|
| `wender/act/cdp_executor.py` | `62763ad9a3a768a01a1b2225cb3b43c821f1036d` |
| `wender/act/coordinates.py` | `4d6759f1776a2af933b204a03b514bc83b7f6c1a` |
| `wender/learn/chrome_driver.py` | `0024828ee6f97345714ccdda3e2a1233ae3cb864` |
| `wender/perceive/ax.py` | `5242a502ef59ec154b780aded124fcb5732d361d` |
| `docs/spec/KNOWN_ISSUES_P1_WEB.md` | `dcbb2fcd2ab06b258c8397765ded0854ddefcbc8` |
| `tests/test_cdp_executor.py` | `efd6ec5427cb450223e5b8f1c89a2ef31e580bd6` |
| `tests/test_wa1_executor_pins.py` | `0ceb3e4f1e3e3f06364b2f3308654046188d76e9` |

The unchanged repository package initializers `tests/__init__.py`,
`wender/__init__.py`, and `wender/perceive/__init__.py` were also fetched at the
explicit ref to materialize the actual import layout in the VM. `AGENTS.md`
was read at that ref. Directory inventories were read with an explicit ref, and
the source tree was inspected at the observed commit to verify that all four
exclusive output paths were new. No default-branch content was used.

The [official Input PDL](https://github.com/ChromeDevTools/devtools-protocol/blob/master/pdl/domains/Input.pdl)
was separately read as public protocol schema evidence on 2026-10-19. It supports
the schema distinction between required and optional fields, not host
compatibility or the bound-file evidence answers. The supplied research summary
remains the basis of the proposed recipes; no host research files were accessed.

## Evidence answers

E0 (request_index 0), SHA-256 of the exact bound executor bytes:

```text
da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802
```

E1 (request_index 1), verbatim line 218 without its line terminator:

```text
def run_ax_action(cdp, session_id, nodes, action, read_nodes,
```

These are repeated unchanged in `result.json`. Every artifact/content
`sha256` property in that result is null as required; E0 is the evidence answer.

## Changes

| Exclusive output path | Purpose |
|---|---|
| `tests/test_jq1_a7_keyboard_pointer_contract.py` | 33 offline tests over an explicitly labeled local C5 reference policy and real, unmocked repository AX helpers. Covers exact key/Enter profiles; modifier/geometry rejection; literal insertion; fresh acceptance before one submission attempt; duplicate and partial-send refusal; bounded reads; mirrored orthogonal pointer paths; hover; unchanged, changed, navigation-style and explicit-expectation verification. |
| `docs/spec/jq1_a7_keyboard_pointer_contract.md` | Source-cited analysis of current OPS, validation, dispatch, retries, receipts, coordinate helper and caller behavior. Closed proposed action schemas, field distinctions, event recipes, acceptance and freshness rules, retry limits, integration design and AUSENTE boundaries. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a7-keyboard-pointer-contract/a1/report.md` | This evidence, change, validation and limitation record. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a7-keyboard-pointer-contract/a1/result.json` | One-line bridge-result-v1 payload with exact identifiers, live source binding, nonce, evidence answers, and all four artifact paths; no trailing newline. |

Production code is unchanged. The new tests do not call `run_ax_action`,
duplicate Jules production-dispatch repros, or claim WP1-03 is repaired. The
local reference calls the actual `ax.prune`, `ax.snapshot_sha`, normalization
and stable-ID helpers. Only local sends and iterator replies use mocks.

## Test output observed

All commands below ran in the VM from the materialized repository root with
the actual AX source and package initializers. No network, browser, GPU, desktop,
screenshots or frame files were used by the tests. Reported durations are **VM**
unittest timings, not host performance measurements.

### Initial local reference run (before independent review)

Command: `python3 -m unittest tests.test_jq1_a7_keyboard_pointer_contract`.
Exit code: 0.

```text
.............................
----------------------------------------------------------------------
Ran 29 tests in 0.004s

OK
```

### Review probes and corrections

Independent review identified two gaps in the first local proposal, despite its
initial tests passing. These probes exercised the local model, not production:

1. A newer readiness record with lost focus followed by an older focused record
   incorrectly returned True, state INSERT_ACKED, last_generation 1, sends 1
   for `insert([ready(2, focused=False), ready(1)])`.
2. An iterator yielding None then raising TimeoutError left the model READY with
   prepare_reads 1. A second insertion-preparation call returned True with
   prepare_reads 3 against a budget of 2, and sent one insertion.

The corrected model tracks every strictly newer preparation generation, reserves
PREPARING before any iterator construction/read, counts attempted reads including
failures, and seals the phase without permitting a reset. Four added test methods
cover stale/repeated generations, bounded recovery from a read error, exhausted
read exceptions, and invalid iterables. Explicit empty `target_states` combined
with a name expectation was also added to malformed-input coverage and is refused.

A local documentation patch initially failed its context check
(`apply_patch verification failed: Failed to find expected lines`); it made no
change and was reapplied with the correct context. No GitHub write rejection
occurred during preparation. No unittest failures occurred in the observed runs.

### Revised local reference run

Command: `python3 -m unittest tests.test_jq1_a7_keyboard_pointer_contract`.
Exit code: 0.

```text
.................................
----------------------------------------------------------------------
Ran 33 tests in 0.005s

OK
```

### Final primary-agent VM gate

Command: `python3 -m unittest tests.test_jq1_a7_keyboard_pointer_contract`.
Exit code: 0.

```text
.................................
----------------------------------------------------------------------
Ran 33 tests in 0.005s

OK
```

Final source/citation check: all 11 materialized source/initializer/convention
files retained their exact original blob hashes; all 24 pinned repository
citation ranges exist at the bound commit. Test imports are only `unittest`,
`unittest.mock` and the actual `wender.perceive.ax` module.

## Limitations

- This delivers an execution design and a local proposed-policy reference, not
  production C5 dispatch or ChromeDriver integration.
- A fake acknowledgment proves only the modeled command order and accounting.
  Acceptance records are injected local evidence; a real application adapter
  must supply independent target/text/focus/readiness evidence.
- `submission_count` counts one attempted Enter sequence. SUBMISSION_ACKED
  does not guarantee form submission or any application business effect.
- The AX hash omits editable value, focus and geometry; change alone is a
  deliberately limited observation. Explicit semantic expectations are stronger.
- One reference-model object represents one insertion identity. A persistent
  session/document ledger and cross-object/crash deduplication are not built.
- Generations and viewport boxes are model inputs; real document identity,
  focus, hit testing, reflow, iframe, zoom and scroll translation need host work.
- Read counts are bounded in the model. The specified host deadline, transport
  cancellation and release compensation are proposals requiring integration.
- Only the requested offline suite was run. No production suite or host
  compatibility gate was represented as passing. Pull request collection is not
  orchestrator acceptance.

## ABSENT

The following are **AUSENTE** from the established evidence or this authorized
implementation scope:

- Production support for the new C5 operations and repaired unchanged-click fallback.
- Host research file access, Chrome/CDP-version/OS compatibility, and Radix menu validation.
- Real application acceptance/submission guarantees, trusted focus/value readers,
  and actual input-held-state cleanup.
- Persistent insertion deduplication, crash recovery, semantic destination
  verification and enforced live transport deadlines.
- Host timing, cost, success-rate measurements and orchestrator acceptance.
