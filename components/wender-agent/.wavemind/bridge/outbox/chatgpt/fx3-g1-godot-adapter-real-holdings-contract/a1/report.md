# FX3 G1 — Holdings Godot real contract / a1

## Source evidence

- Repository oguirado/wender-agent; all source reads used explicit ref bridge/integration. Its resolved commit was 041a4156133babdace1dab1622edbb270c4faa45 (observed via GitHub fetch_commit).
- Read PROMPT.md, task.md, task.json, and all nine named bound files at bridge/integration, including wender/perceive/godot.py, wender/act/godot_executor.py, tests/test_godot_t2_adapter.py, the four tests/test_fx2_f9_j1..j4 files, wender/state/schema.py and docs/STATE.md.
- Verified prompt identity: PROMPT-ID fx3-g1-godot-adapter-real-holdings-contract a1 ea4fff957e8ec37b.
- Blob SHA-1 of original perceive source: e81b05b4c1f8c59edf993f750b4660dd1558b6a9. Blob SHA-1 of original executor source: 60d6bfc51cc73c867e2460663c7c66ccd544cf2d.
- Created exclusive writer branch bridge/fx3-g1-godot-adapter-real-holdings-contract/a1 from that resolved integration commit.

## Evidence answers

E0 (request_index 0): ddebeeaa53d2783232637b2fbed2fe83a608a4a313c8f237f13f8ff54085287c — SHA-256 of the exact 47,401 fetched UTF-8 bytes of wender/perceive/godot.py at bridge/integration. SHA-256 computation was cross-checked against the standard "abc" digest.

E1 (request_index 1), verbatim line 62: _SCOPED_PATH_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*\Z")

E2 (request_index 2), verbatim line 58:     "order_seq_id",

E3 (request_index 3), verbatim line 54: CURRENT_BOUNDARY_COMMANDS = frozenset({

E4 (request_index 4), verbatim line 746:         self._advance_seq(seq)

## Changes

- wender/perceive/godot.py (D1): accept stable screen-rooted slash paths with nonempty segments, no dot/dotdot segments, invalid UTF-8, whitespace, Unicode controls, or leading/trailing slash. Check that slash-path root matches sidecar screen_id. Preserve strict legacy dot grammar and all existing malformed dotted-path refusals. node_id_for_control_path SHA-256 prefix is unchanged.
- wender/perceive/godot.py (D2): outcome-shaped outbox records require exactly seven Holdings fields including engine-assigned positive integer order_seq_id; validate ticks, status, reason type, state_sha256. Continue to reject order_seq_id on client inbox commands. Base-state and capture paths are otherwise unchanged.
- wender/act/godot_executor.py (D3): exact Holdings P1 current-tick defaults: new_game, skip_tutorial, pause, advance, open_screen, export_ui_tree, export_chart, sort, filter, page, scroll_to_row, focus_cell, read_inbox, ack_inbox, save. Keep schema overrides; remove implicit view-prefix default.
- wender/act/godot_executor.py (D4): consume sequences on admitted commands only, after configured transport sink returns; local rejections and confirmation proposals do not consume seq. Batch provisional admissions roll back sequence and proposal state on write exceptions; successful confirmation marks proposal used only after emission.
- tests/test_fx3_g1_godot_real_contract.py: six new regression tests cover slash-path sidecars/mutants, engine outcomes including required order_seq_id, forbidden inbox field, advance/pause at current tick, contiguous admitted sequence across local rejects and batches, and failed-sink rollback.
- tests/test_godot_t2_adapter.py: replaced the defective assertion that a retry using seq=1 after local TICK_WINDOW must get DUPLICATE_SEQ. It now asserts next_seq remains 1, then permits the valid retry and rejects a true replay; also asserts mixed-batch rejection leaves next_seq at the admitted predecessor's successor. Existing confirmation test assertions were updated to reuse the same seq across rejected mutations, advance seq only on a successful confirmation write, and reject used confirmation without burning the next seq. The three main-save refusal examples now use seq=1 because preceding rejected commands cannot burn it.
- Other F9 suites, state schema and docs were read only and not modified.

## Test output observed

- The full requested Python unittest gate was NOT RUN: the GitHub connector offers file reads/writes/PRs but no code execution. No passing result, test counts, or acceptance is claimed.
- Static readback observations on the writer branch confirmed both amended modules and the two amended test files, the six named new regression tests, the exact 15-command set, two remaining post-admission sequence-advance sites, and batch rollback code.
- Orchestrator gate to run:
  python3 -m unittest tests.test_fx3_g1_godot_real_contract tests.test_godot_t2_adapter tests.test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation tests.test_state_schema tests.test_layer_check tests.test_layers tests.test_repo_conventions

## Limitations

- No runnable local checkout or test executor was available through the connected GitHub workflow; the independent gate has not been certified.
- The bound files do not contain an authoritative full enum of Holdings outcome reason codes. This implementation validates null or nonempty uppercase identifier-style reason codes; full enum membership remains unverified.
- Offline fixture framing used in tests is not the live Holdings wire format.

## ABSENT

- Runtime gate output, live Holdings replay output, and upstream full reason-code enum are absent; none was invented.
