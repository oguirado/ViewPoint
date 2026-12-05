# Firecracker desk guest bridge (VPD1)

This is the guest side of the Firecracker desk. Firecracker has no display device, so the guest renders its own editor into a packed RGB24 framebuffer in guest memory. Frames and input cross the VM boundary only over vsock. The wire keeps the QEMU desk's frame contract: RGB24, `width × height × 3` bytes, a SHA-256 over the pixels, bound to one incarnation. Input keeps the `srf-guest-agent` / `b5_desk_public.guest_action` semantics (`focus`, `type`, `key`). The host side can therefore project the same `vp_capture_call.guest_frame` and `vp_guest_call.{focus,input}` verbs later. [Guest](desk_init.c) · [Host client](fc_desk_client.py) · [Live runner](fc_desk_live.py) · [QEMU action grammar](../../tools/b5_desk_public.py#L41) · [QEMU frame check](../../tools/b5_desk_public.py#L196)

## Boot inputs

| Input | Rule |
|---|---|
| Engine and kernel | The accepted R7 `firecracker` and `vmlinux-6.1.188`, checked against `CELL_IMAGE.runtime_sha256` and `kernel_sha256` in `fc_boot_tier1.py`. |
| Init | `desk_init.c` built static for AArch64 with the R7 kit flags (`-Os -static -no-pie -Wl,--build-id=none -s`). Two builds must be byte-identical. |
| Initrd | `arm_harness.initramfs(init)`, the R7 deterministic newc builder. |
| Kernel command line | `panic=1 rdinit=/init mv_nonce=<64 hex> mv_incarnation=<32 hex>`. Each key appears exactly once or the guest powers off. |
| Machine | 256 MiB, 1 vCPU, vsock `guest_cid 3`. No network or block device. |

The guest writes the saved document to `/note.txt` on its initramfs root. The pixels and the document live only in guest memory and leave through the bridge.

## Port 19001: R7 control lines

ASCII lines of at most 255 bytes, LF-terminated, each carrying the boot nonce. The first line must be `HELLO <nonce>`.

| Request | Reply |
|---|---|
| `HELLO <nonce>` | `HELLO <nonce>` |
| `PING <nonce>` | `PONG <nonce>` |
| `UNAME <nonce>` | `UNAME <nonce> Linux <release> aarch64` |
| `DESK <nonce>` | `DESK <nonce> <incarnation> ready 640x400 rgb24 19002` (application-ready acknowledgement) |
| `STOP <nonce>` | `STOPPING <nonce>`, then `sync` and `reboot(RB_POWER_OFF)`; Firecracker exits |

The desk guest answers no `SUMSQ`. A headless `SUMSQ` result is not desk evidence.

## Port 19002: VPD1 messages

Every message is a 13-byte header followed by exactly `length` payload bytes. Integers are big-endian.

| Offset | Size | Field |
|---:|---:|---|
| 0 | 4 | magic `VPD1` |
| 4 | 1 | type |
| 5 | 4 | sequence, echoed in the reply |
| 9 | 4 | payload length; requests ≤ 8192 bytes |

| Request type | Payload | Success reply type |
|---|---|---|
| `0x01` HELLO | `<nonce> <incarnation>` (97 bytes) | `0x81` JSON `vp.fc_desk_hello/v1` |
| `0x02` FRAME | `<incarnation>` (32 bytes) | `0x82` frame |
| `0x03` INPUT | `<proposal_id>\n<incarnation>\n<kind>\n<arg>` | `0x83` JSON `vp.fc_desk_input_result/v1` |
| `0x04` CONTROL | `<incarnation>\nagent` or `<incarnation>\nhuman` | `0x84` JSON `vp.fc_desk_control/v1` |
| `0x05` DOCUMENT | `<incarnation>` (32 bytes) | `0x85` document |

A request that is valid on the wire but refused answers `0x8F` with JSON `vp.fc_desk_refusal/v1`: `code`, `dispatches: 0`, `undelivered: true`, `proposal_id` (string or null). The connection stays open. A wire violation answers `0x7F` with JSON `vp.fc_desk_fatal/v1` (`HELLO_REQUIRED` or `MALFORMED`) and the guest closes the connection: bad magic, unknown type, oversize payload, a first message other than a matching HELLO, or a repeated HELLO. A message not completed within 3 s closes the connection without a reply. There is no resynchronization. A new connection on port 19002 replaces the previous one and must greet again.

### HELLO reply

`{"schema":"vp.fc_desk_hello/v1","incarnation":…,"surface_id":"fc-desk-<incarnation>","width":640,"height":400,"format":"rgb24","editor":"vp-fc-note","document":"note.txt","generation":N}`

### Frame (`0x82`)

| Offset | Size | Field |
|---:|---:|---|
| 0 | 32 | incarnation, ASCII hex |
| 32 | 8 | generation, uint64 |
| 40 | 4 | width |
| 44 | 4 | height |
| 48 | 8 | format `rgb24\0\0\0` |
| 56 | 32 | SHA-256 of the pixels, raw |
| 88 | `width × height × 3` | packed RGB24, row-major, no padding |

The host must reject a frame unless the incarnation equals the greeted one, the geometry equals the HELLO geometry and lies within the QEMU desk bound of `1280 × 900`, the pixel length is exactly `width × height × 3`, the recomputed SHA-256 matches, and the generation has not decreased on this connection. `generation` increases by one on every editor state change (text, caret, focus, controller, save state). Two frames with the same generation are identical; a repeated FRAME request is therefore not a new observation.

### Input (`0x03`)

| Field | Rule |
|---|---|
| `proposal_id` | `[A-Za-z0-9._-]{1,64}` |
| `kind = focus` | empty `arg` |
| `kind = text` | `[ -~]{1,2000}`, the `type` action of `guest_action` |
| `kind = keys` | xdotool key chord `[A-Za-z0-9_]+(\+[A-Za-z0-9_]+){0,7}`, at most 32 bytes, the `key` action of `guest_action` |

Supported keys: one letter or digit (`shift+` uppercases a letter), `space`, `period`, `comma`, `minus`, `Return`, `BackSpace`, `Delete`, `Tab` (four spaces), `Left`, `Right`, `Home`, `End`, `Up`, `Down`, `Escape` (`Up`, `Down` and `Escape` are delivered no-ops), and `ctrl+s`, which saves `note.txt`. Modifiers are `ctrl`, `shift`, `Control_L/R` and `Shift_L/R`. Any other chord, including `alt` and other `ctrl` chords, refuses `policy_denied`.

Checks run in this order, and each refusal leaves the editor unchanged:

1. Grammar, NUL bytes or an unsupported chord: `policy_denied`.
2. Incarnation differs: `DESK_REPLACED`.
3. `proposal_id` already applied: the identical action returns the stored receipt byte-for-byte without a second delivery; a different action refuses `REQUEST_ID_CONFLICT`. The guest keeps the last 64 applied proposals.
4. Human controller: `CONTROL_REVOKED`.
5. Document would exceed 4096 bytes: `DOCUMENT_FULL`. A failed save refuses `DOCUMENT_SAVE_FAILED`.

Refusals are not stored, so an undelivered proposal can be retried under the same ID, as `b5_desk_public.deliver` allows after `undelivered: true`. On delivery the receiver focuses the editor before applying the keystrokes and answers:

`{"schema":"vp.fc_desk_input_result/v1","proposal_id":…,"incarnation":…,"surface_id":"fc-desk-<incarnation>","action":"text|keys|focus","dispatches":1,"focus_verified":true,"generation":N}`

These are the receipt fields `deliver` already requires: `dispatches == 1`, `focus_verified`, `proposal_id` and `surface_id`.

### Control (`0x04`)

`human` marks the editor as human-controlled: frames and documents stay available, and agent input refuses `CONTROL_REVOKED`. `agent` restores input. This is the guest half of `metaviewer.role_switch/v0.3`. The host decides who may switch.

### Document (`0x05`)

`0x00` when nothing has been saved. Otherwise `0x01`, 32 bytes of raw SHA-256, then the saved bytes of `note.txt`. The host recomputes the digest.

## Pixel layout

640 × 400. A 26-pixel title bar shows `note.txt`, with ` *` while unsaved. A 52 × 19 cell text area starts at `(8, 32)`; each cell is 12 × 18 pixels and a 5 × 7 glyph from `desk_font.h` is drawn at scale 2 with a `(1, 2)` offset. The caret is the left pixel column of its cell, which glyphs never use. The bottom status bar shows the incarnation prefix, generation, controller and focus. `fc_desk_client.read_text` reads the visible rows back from the pixels with the same glyph table, so a host can prove that input changed the editor from a frame alone.

## What the host side still has to provide

The Firecracker launch contract, Tools grant, custody, reap witness and signed release for a desk run; Core dispatch of `vp_capture_call.guest_frame` and `vp_guest_call.{focus,input}` to this bridge by `capsule_id` and incarnation; the persisted delivery intent before dispatch; the role-switch authority behind CONTROL; and a published Firecracker desk profile. These belong to FC-PROV and the public desk unit and are **ABSENT — do not invent** here.

This specification is scoped to the guest kit sources in this directory and the cited QEMU desk code.
