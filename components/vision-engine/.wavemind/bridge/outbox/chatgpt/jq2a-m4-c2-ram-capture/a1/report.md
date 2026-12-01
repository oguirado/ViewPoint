# JQ2A M4-C2 RAM capture — attempt a1

## Source evidence

Read the task card, task.json, and all 17 named bound source files through the GitHub connector, each file read using explicit ref `bridge/integration`. The ref was resolved to commit `e7bc08675995c29a68ef8b5e05eb893cf534a057` before the work. Task metadata names an older commit `8a9a4b6ee77808d45d17f09c1a1ed8108e35048b`, not the observed ref.

Bound sources: `vadapt/{xfb,x11_ramcap,ramws,rtring}.py`; `docs/spec/{d11_x11_ram_capture_spec,fx2_d11_x11_framebuffer_ram_capture,fx2_f7_rtring_ramws_note}.md`; all ten tests enumerated in the task card. SHA-256 evidence was computed over base64-decoded source bytes. The optional provider `vadapt/window_stream_bank.py` is absent at the observed ref.

## Evidence answers

- E0 SHA-256 `vadapt/xfb.py`: `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- E1 exact `vadapt/xfb.py:1` (no LF): `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`
- E2 SHA-256 `vadapt/x11_ramcap.py`: `5d1c868790d85c6010277e38d5c7fd46ee91784ce4dd5b1d991907065878f0e3`
- E3 exact `vadapt/x11_ramcap.py:44`: `@dataclass(frozen=True)`

## Changes

- `vadapt/multi_x11_ramcap.py`: trusted Xvfb ring capture, checked frozen CropSpec, FrameRef/Drop, exact RGB crop, stable sequence/CRC copies and separate RAM stream tokens with transactional ring_bytes reservations.
- `tests/test_jq2a_m4_c2_ram_capture_implementation.py`: 14 offline ordinary tests against production paths, including both named mutant gates, healthy byte-exact control and forbidden-I/O fixtures.
- `docs/spec/jq2a_m4_c2_ram_capture.md`: API, prerequisites, source coordinates, invariants and limitations.
- This report and `.wavemind/bridge/outbox/chatgpt/jq2a-m4-c2-ram-capture/a1/result.json`: collection evidence and identifiers.

## Test output observed

In an **isolated VM** with the actual task implementation/tests and source-matched rtring layout constants (the full repository was not mounted):

`python3 -m unittest tests.test_jq2a_m4_c2_ram_capture_implementation` → **14 tests, OK (0.005s, VM)**.

Two deliberate mutant simulations each failed the targeted test: removal of the odd-sequence guard, and removal of the crop far-edge guard. The unmodified implementation passed all 14 tests.

Attempting six bound offline regression modules in the isolated VM produced **6 ModuleNotFoundError errors** because those modules are not locally mounted. This is an infrastructure block, not evidence of failing regression assertions.

## Limitations

Input is a trusted injected bytearray/mmap-backed rtring v2 source, not a newly implemented native capture backend. A retained MemoryStreamBank must be provided for multi-call state. CRC32 is not a hardware synchronization fence or collision-free guarantee; output frames are owned read-only RAM. Pull request collection is not acceptance.

## ABSENT

Canonical window_stream_bank provider, native arbitrary-window capture, strict native zero-copy/fences, live Xvfb parity, integration prerequisites for identity/perception/readiness/scheduling/Godot, full-tree offline regression results, and host performance measurements.
