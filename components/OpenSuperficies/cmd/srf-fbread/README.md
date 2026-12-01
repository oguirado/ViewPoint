# Resident framebuffer capture

Run `srf-fbread serve :100 <xid> <absolute-capsule-dir> <generation>` in the
capsule's X and framebuffer scope. The supervisor creates a separate
server-owned directory with mode `0700` and keeps the child's stdin pipe open.
Use `0` for the root window. Generation is an opaque supervisor-assigned ID.
The server locks the directory and the capsule's framebuffer mount and
listens at `capture.sock` with mode `0600`. Stdin EOF or SIGTERM stops the
server and removes the socket. A restart recovers a dead socket under lock.

Open a Unix stream connection for each capture. Send one UTF-8 JSON object
followed by LF, within 1,024 bytes including LF. The accepted keys are
`request_id`, `generation` and optional boolean `png` (default false).
Both IDs are nonempty, at most 128 ASCII characters from `A-Z a-z 0-9 . _ : -`.
The requested generation must match the server. Capture uses the display and
XID bound at startup.

The server sends one JSON header with LF, then exactly `pair_bytes` bytes
matching `srf-fbread pair` stdout. Decode them as a big-endian unsigned 64-bit
length and XWD bytes for each leg in order. With `png: true`, read another
`png_bytes` bytes. The PNG depicts the bound drawable. Before encoding it,
the server compares canonical pixels from the GetImage leg and the matching
crop of the framebuffer leg. Clients should reject a truncated response.
The server closes the connection after the response.

The header echoes `request_id`, returns the server `generation`, and
identifies the clock with `clock_domain`, `boot_id` and
`time_namespace_id`. `capture_seq` counts capture attempts for this process.
`start_ns` and `end_ns` use the capsule's `CLOCK_MONOTONIC` and bracket the
capture and any requested encoding. An error header carries `error` and
both byte counts are zero. A request rejected before capture has zero
timestamps and omits `capture_seq`. Oversized or incomplete requests may
close without a header. For cross-process attribution verify both clock
identities and the capture binding.

Set `MV_OBS_STAGES_PATH` before startup to an absolute path writable by the
server for native OBS JSONL. The reply then supplies the capture's `join_id`.
Geometry and pair stages describe the grab-held capture. When PNG is
requested, `native_rgb_ready` follows pixel agreement and
`native_png_begin`/`native_png_end` bracket encoding. Failed captures emit
the stages they reached with their error on the final row. The stage export
contains timing and identity fields. Keep the accepted JSONL prefix intact
for the Medicion collector.

## Local verification

Run `go test ./cmd/srf-fbread/...` for the fixture tests. Use
`-run '^$' -bench '^BenchmarkNativeStampsOff$' -benchmem` to measure the
disabled stamp calls.

The isolated pilot uses Xvfb and a synthetic root window. It checks capture
parity, locking, killed-client recovery, stale sockets and both supervisor
shutdown paths before reporting end-to-end capture timing. Build the binary
and run the pilot in the same resource scope from the repository root.

```sh
systemd-run --user --scope --expand-environment=no \
  -p AllowedCPUs=0-4,10-14 -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  sh -ec '
    scratch=$(mktemp -d /dev/shm/srf-serve.XXXXXXXX)
    trap '\''rm -f "$scratch/srf-fbread"; rmdir "$scratch"'\'' EXIT
    /usr/local/go/bin/go build -o "$scratch/srf-fbread" ./cmd/srf-fbread
    unshare -Urpf -mn --mount-proc -- sh -ec '\''
      mount -t tmpfs tmpfs /run
      mount -t tmpfs tmpfs /tmp
      exec python3 "$@"
    '\'' pilot "$PWD/cmd/srf-fbread/serve_pilot.py" "$scratch/srf-fbread"
  '
```
