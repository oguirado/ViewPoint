# p1-vc-stream-bank / a1 — builder report

## Source evidence

- Repo: `oguirado/vision-engine`; requested ref: `bridge/integration`.
- Verified HEAD before branch creation: `f998fb90cec9b51b2d83991f1843e7d8773607eb`.
- Created exclusive branch `bridge/p1-vc-stream-bank/a1` from exactly that commit.
- Read both `.wavemind/bridge/inbox/chatgpt/p1-vc-stream-bank/a1/task.md` (blob `7def3526ddc44d691b7d9aaebfb6a65bfe8cd2d7`) and `task.json` (blob `23d49c1cf34e0469a3f040d6f633141d54643239`) at explicit `bridge/integration`.
- Read the two bound sources at that ref: `vadapt/window_stream_bank.py` (Git blob `2e7f7f06264c57480605041c93c9a562fefd2734`) and `vadapt/rtring.py` (Git blob `1ab4c6f158bf5a216bfe25705ada75bf2eea1550`).
- Task metadata's earlier source commit `9d078e3818823e411c96cbd9aacf1bed3f76927c` differs from the **observed** integration HEAD; work is based on the verified later commit.
- Evidence binding nonce copied verbatim from attachment: `PROMPT-ID p1-vc-stream-bank a1 0e09d98a0ac77be2`; source mode `mcp` (GitHub connector).

## Evidence answers

- **E0 (request_index 0)**: SHA-256 of the baseline `vadapt/window_stream_bank.py`, fetched with `ref=bridge/integration`: `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f`. Computed on the exact fetched UTF-8 content with an independent SHA-256 implementation; verified against the standard `abc` test vector.
- **E1 (request_index 1)**: verbatim baseline line 24, without terminator: `class StreamError(ValueError):`.

## Changes

All writes used `bridge/p1-vc-stream-bank/a1` explicitly; none targeted the default branch.

1. `vadapt/window_stream_bank.py` — runtime-admit only generation >=1; preserve zero-generation representation in the legacy Handle type; deny simultaneous, duplicate and retired incarnations per logical lane; conservatively unwrap memoryview/NumPy exporter aliases; cache resolved storage for callback-free locked read/publish; stop publish during pending resize; clear real bytearrays only after borrowed views disappear; retain failed unmap charges for cleanup. Existing seqlock, CRC32 and SHA-256 frame emission remain in production.
2. `tests/test_p1_vc_stream_bank_unit.py` — 20 focused deterministic unit tests: exact wire/header arithmetic, owned immutable RGB, SHA-256, CRC/payload corruption drops, malformed dimensions/sequences/epochs, all quota boundaries, alias/duplicate/stale refusals, partial transaction rollback, resize double-charge, exact cleanup acknowledgements, pending-resize race, reader-close pinning, eight bounded barrier-controlled reader/writer seqlock interleaves and four 640x360 windows.
3. `docs/spec/p1_vc_stream_bank.md` — public ordered fields, exception and Drop semantics, byte-accurate RAM budget, original source coordinates, implementation boundary and host-evidence limitations.
4. `.wavemind/bridge/outbox/chatgpt/p1-vc-stream-bank/a1/report.md` — this evidence and implementation report.
5. `.wavemind/bridge/outbox/chatgpt/p1-vc-stream-bank/a1/result.json` — machine-readable bridge-result-v1 including E0/E1 and all five artifacts, `sha256:null` for content and artifacts as instructed.

Post-write branch file readbacks from the GitHub connector:
`vadapt/window_stream_bank.py` blob `09d1d00278fb45d58fbb0b1b5990d3b5bfd3ce57`,
`tests/test_p1_vc_stream_bank_unit.py` blob `b20cc7bd590466bfe41cb9da1b2746f1149275f2`,
`docs/spec/p1_vc_stream_bank.md` blob `067bb90551f3ef08104436466d4b199f3a961101`.
The first two hashes **exactly matched** `git hash-object` on the locally executed copies.

## Test output observed

VM, exact command (local mirror of the committed bank source with the corresponding original rtring wire-layout definitions):

```
$ python3 -m unittest tests.test_p1_vc_stream_bank_unit
....................
----------------------------------------------------------------------
Ran 20 tests in 0.024s

OK
```

No skip, expectedFailure, placeholder, swallowed ImportError or fake production `read` path in the green controls. Tests use stdlib plus the repository's existing NumPy boundary. Fixed 3-second barrier waits, thread joins, exceptions propagated; no sleeps, disk frames, host captures or network transport.

Independent oracles use literal 64/64/4096 ring layout, `struct` decode, `zlib.crc32` and `hashlib.sha256`; not subject-only round trips. Refusals assert zero new allocations/charges or intact older pixels as appropriate.

Counters actually observed in VM tests:

| Control | Physical allocations | Release ACKs | Reserved bytes progression |
| --- | ---: | ---: | --- |
| Failed second staged allocation | 1 | 1 | 0 -> 2 x 4,132 reserved -> 0 |
| Two-lane resize with old buffers released | 4 | 4 total | 8,264 -> 16,528 staged -> 8,264 committed -> 4,132 -> 0 |
| Borrowed direct bytearray view | 1 | 0 then 1 | 4,132 on close/retry(0) -> 0 after borrow ends/retry(1) |
| Borrowed old mapping during resize | 2 | 0 then 1 then 2 | 4,132 -> 8,264 retained -> 4,132 -> 0 |
| Four 640x360 two-slot windows | 4 | 4 | 5,545,984 -> 4,159,488 -> 2,772,992 -> 1,386,496 -> 0 |

Mutation experiment: green frame and close controls run first; mutant M1 replaces production `read` with a canned status-only `Drop`; **killed** by exact `FrameRef` assertion. Mutant M2 dishonestly returns success without freeing `_MemoryRing.buffer`; **killed** by asserting that released storage is actually `None`. Mutants attempted=2 (denominator 2), killed=2, survived=0, equivalent=0, invalid=0. Mutations were transient within test context, not committed to production.

## Limitations

- TARGET workload: four 640x360 windows, <=4 perception groups, one or two retained RGB24 frames each. Exact `rtring` layout arithmetic: one retained slot = **695,296 bytes/window**; two = **1,386,496 bytes/window**; four two-slot windows = **5,545,984 bytes**. This excludes non-ring process RAM.
- **AUSENTE** host timing, real capture/transport, X/Godot/capsule session hardware, actual multi-process or ARM acquire/release barriers. VM timing is **not** a host performance measurement.
- VM ran an exact local copy of the modified stream-bank source, with the original `rtring` wire primitives mirrored, **not a complete GitHub checkout**. The orchestrator remains responsible for acceptance on its integrated checkout; this report does not certify that gate.
- The existing file `tests/test_jq2a_m4_c1_stream_bank_implementation.py` (source fixture `setUp`, around lines 34-39) opens generation 0. That older behavior conflicts with this task's explicit runtime admission floor >=1; the fixture is outside `write_paths` and was not modified. This is an **external test-contract conflict**, not evidence of host capability or a new wire error.
- No other external `PRODUCTION_DEFECT` was confirmed outside owned files.

## ABSENT

Full integrated suite result beyond the focused gate, host latency, capture-device proofs, on-host RAM peak, hardware fence proof and future orchestration acceptance are **ABSENT/AUSENTE**. No acceptance, merge or timing is claimed. PR publication (if completed) is collection only, not acceptance.

## CI evidence

### Local VM gate rerun — 2026-10-21, Python 3.13.5

Executed in `/mnt/data/stream_bank_vm`, the previously prepared local
mirror of the committed bank and test file with the original `rtring`
wire-layout primitives reproduced locally (not a full repository checkout).
Exact command: `python3 -m unittest tests.test_p1_vc_stream_bank_unit`.
Process exit code: **0**. Standard output: empty. Exact standard error:

```text
....................
----------------------------------------------------------------------
Ran 20 tests in 0.026s

OK
```

### GitHub Actions bridge-gate verification (prior PR head)

- Pull request: https://github.com/oguirado/vision-engine/pull/293 (head `ea48bd90aa2e71ca07da048fce4ff9aa8ea1156d` into `bridge/integration`).
- Workflow run URL: https://github.com/oguirado/vision-engine/actions/runs/39585405479
- Job: `gate` (job ID `119172943624`).
- Status: `completed`; conclusion: **`success`** (GitHub Actions API).
- Checked out merge commit: `8fb48239104bebe56f3c87a8ec7d5b9606f24535`.
- Python: 3.12.15; exact command run by the job: `python3 -m unittest tests.test_p1_vc_stream_bank_unit`.
- Raw job log, gate excerpt:

```text
2026-10-21T10:33:16.5924416Z ##[group]python3 -m unittest tests.test_p1_vc_stream_bank_unit
2026-10-21T10:33:17.0302341Z ....................
2026-10-21T10:33:17.0302829Z ----------------------------------------------------------------------
2026-10-21T10:33:17.0303219Z Ran 20 tests in 0.023s
2026-10-21T10:33:17.0303379Z 
2026-10-21T10:33:17.0303478Z OK
2026-10-21T10:33:17.0313771Z ##[endgroup]
2026-10-21T10:33:17.0445802Z Post job cleanup.
```

Last eight nonempty lines of the same GitHub job log:

```text
2026-10-21T10:33:17.3805661Z [command]/usr/bin/git config --local --name-only --get-regexp http\.https\:\/\/github\.com\/\.extraheader
2026-10-21T10:33:17.3871577Z http.https://github.com/.extraheader
2026-10-21T10:33:17.3925930Z [command]/usr/bin/git config --local --unset-all http.https://github.com/.extraheader
2026-10-21T10:33:17.3983108Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'http\.https\:\/\/github\.com\/\.extraheader' && git config --local --unset-all 'http.https://github.com/.extraheader' || :"
2026-10-21T10:33:17.4397891Z [command]/usr/bin/git config --local --name-only --get-regexp ^includeIf\.gitdir:
2026-10-21T10:33:17.4473958Z [command]/usr/bin/git submodule foreach --recursive git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T10:33:17.5018631Z Cleaning up orphan processes
2026-10-21T10:33:17.5317392Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

This section records verified evidence available **before** the follow-up
outbox-evidence commit. That commit must trigger a fresh `bridge-gate`
run; its result cannot be known inside the commit that triggers it.
No claims of host timing or conductor acceptance are made.


### CI evidence — follow-up evidence commit `2e4d534cd2cd4c7047d576a61be23f2c36ec7af9`

- Check run: https://github.com/oguirado/vision-engine/actions/runs/39587665487
- Workflow: `bridge-gate`, run number 17, GitHub Actions event `pull_request`.
- Job: `gate`, job ID `119180501869`.
- GitHub API status: `completed`; conclusion: **`success`**.
- Gate command and exact log output:

```text
##[group]python3 -m unittest tests.test_p1_vc_stream_bank_unit
2026-10-21T10:51:53.2831591Z ....................
2026-10-21T10:51:53.2836227Z ----------------------------------------------------------------------
2026-10-21T10:51:53.2837242Z Ran 20 tests in 0.023s
2026-10-21T10:51:53.2837734Z 
2026-10-21T10:51:53.2837944Z OK
2026-10-21T10:51:53.2838930Z ##[endgroup]
```

Final six lines of that job's log:

```text
2026-10-21T10:51:53.6728568Z [command]/usr/bin/git config --local --unset-all http.https://github.com/.extraheader
2026-10-21T10:51:53.7048714Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'http\.https\:\/\/github\.com\/\.extraheader' && git config --local --unset-all 'http.https://github.com/.extraheader' || :"
2026-10-21T10:51:53.7536671Z [command]/usr/bin/git config --local --name-only --get-regexp ^includeIf\.gitdir:
2026-10-21T10:51:53.7934780Z [command]/usr/bin/git submodule foreach --recursive git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T10:51:53.8178002Z Cleaning up orphan processes
2026-10-21T10:51:53.8462927Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

This evidence documents the gate triggered by the **two-file** follow-up
outbox commit. The present report-only evidence update will create a newer
PR head and must be independently checked afterward.
