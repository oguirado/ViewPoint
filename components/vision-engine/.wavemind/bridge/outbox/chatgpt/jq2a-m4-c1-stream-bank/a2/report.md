# jq2a-m4-c1-stream-bank / a2 — builder report

## Source evidence

- Verified `PROMPT-ID jq2a-m4-c1-stream-bank a2 6a46d457aebdd585` in `.wavemind/bridge/inbox/chatgpt/jq2a-m4-c1-stream-bank/a2/PROMPT.md` at commit prefix `0723f2ad90e2`.
- The GitHub REST ref `refs/heads/bridge/integration` resolved to `0723f2ad90e2a8dae417d8c6ebb5eda221f8c1f6`. Read `task.md`, `task.json`, and all **17** listed bound source files with explicit `ref=bridge/integration`; the three hash-bearing files were re-read as exact base64 bytes at this ref.
- The checked-in a2 task metadata still names `e7bc08675995c29a68ef8b5e05eb893cf534a057`, an earlier integration head. **All E0–E4 answers below use the current observed integration ref, not this stale metadata field.**
- Read the preceding implementation, owned tests, and design note at `bridge/jq2a-m4-c1-stream-bank/a1` and copied the reviewed code to an a2 branch starting at the resolved integration commit. All read-back hashes for the three a2 code/note files were computed from GitHub's base64 file responses.

## Evidence answers

- **E0 (index 0)** `vadapt/xfb.py` SHA-256: `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- **E1 (index 1)** `vadapt/xfb.py:1` verbatim: `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`
- **E2 (index 2)** `vadapt/rtring.py` SHA-256: `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162`
- **E3 (index 3)** `vadapt/rtring.py:84` verbatim: `    def __init__(self, ws, slots, width, height, rel=REL, _seq0=0):`
- **E4 (index 4)** `vadapt/ramws.py` SHA-256: `09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559`

## Changes

- `vadapt/window_stream_bank.py` (sha256 `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f`): retained the a1 production implementation of separate single-writer RAM rings, generation/epoch tokens, increasing local sequence, atomic group reservations, conservative mapping release, CRC and repeated slot-header checks, eight bounded retries, hook phases, and immutable owned NumPy RGB frames.
- `tests/test_jq2a_m4_c1_stream_bank_implementation.py` (sha256 `3a1fd6e57e4b7aed886d7f8f9da535700c2a8ae258fdbfb8d82fe1a90b35ef53`): retained ordinary offline production-API contract tests, including controls and mutant distinctions for stale generations, exact quota/rollback, unknown live mappings, torn CRC/index/odd sequence, lapped overwrites, and retained frames after ring wrap/resize.
- `docs/spec/jq2a_m4_c1_stream_bank.md` (sha256 `f36b69c1ccc3637911d69242dc4b2731ce7d3028dee4cef07805f182f17e0467`): updated from a1 to a2, fixed source-ref coordinates and task-metadata discrepancy, and clarified the offline gate limitation.
- This report and `result.json` are new outbox artifacts on a2; no other repository paths were modified.

## Test output observed

The available Python VM has **no checkout** of this private GitHub repository (`/mnt/data` contains no `tests/` or `vadapt/`). The exact requested command was attempted:

```text
$ python3 -m unittest tests.test_jq2a_m4_c1_stream_bank_implementation
E
ImportError: Failed to import test module: tests
ModuleNotFoundError: No module named 'tests'
Ran 1 test in 0.000s
FAILED (errors=1)
exit_status=1
```

Representative existing regression command was also attempted (`tests.test_rtring_props`, `tests.test_adv_rtring_stale_seq`, `tests.test_jq1_a3_ramws_janitor_quota_edges`); it failed to import `tests` identically, running **zero tests** (`FAILED (errors=3)`). Thus **no pass, test coverage, or acceptance is claimed** for this a2 VM. The conductor should run the entire offline gate in a checkout with the real `vadapt.rtring` module.

## Limitations

- The specified offline tests are committed but **not yet executed against a full private repository checkout** in this session. This limitation is a missing VM checkout, **not evidence of a production assertion failure**.
- Strict native zero-copy, CPU memory-order fences, CRC collision freedom, and X11/Godot/hardware stress were not established; CRC is a check, not a synchronization proof.
- A returned `FrameRef.rgb` is an owned immutable RGB array; this bank does not implement trusted-source cropping. Source geometry and unsupported capture mode validation remain upstream responsibilities.
- Prerequisite gating order is identity and streams → ownership and perception → readiness → scheduling and Godot → scorecard. No actor/focus locks or dispatch are performed by the bank. No acceptance or integration dispatch is implied by this collection PR.
- `reserved_bytes` accounts exactly the in-memory ring layout, not native RSS, workspace filesystem blocks, or unproven external mapping lifetimes.

## ABSENT

- A completed full-repository VM run of `python3 -m unittest tests.test_jq2a_m4_c1_stream_bank_implementation` and of the relevant offline regressions.
- Integrated actor/focus ownership, perception readiness, Godot adapter, trusted crop interface, and scorecard; independent downstream integration gates must be verified by their owning tasks.
- Native zero-copy/fence guarantees, hardware tests, and host speed benchmarks.

READY_FOR_COLLECTION jq2a-m4-c1-stream-bank a2
