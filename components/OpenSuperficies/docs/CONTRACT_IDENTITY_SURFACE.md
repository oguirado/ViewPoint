# srf-identity-surface: CLI contract (v1)

Binary: `build/bin/srf-identity-surface` (source `cmd/srf-identity-surface/main.go`, library `src/browserid/surface`).
The Go source is authoritative; this page is checked against it at the commit that adds it.

## Invocation and environment

```
srf-identity-surface <verb> [flags]
```

- One verb per process. Unknown flags, flags not allowed for the verb, positional arguments, or `--timeout` outside `(0, 3m]` give exit 2.
- Store and registry come from flags or env: `--store-root` / `SRF_IDENTITY_STORE_ROOT`, `--registry` / `SRF_PROXY_REGISTRY`. Verbs that touch a capsule need both (exit 3 otherwise). `--proxy` / `SRF_EGRESS_PROXY` defaults to the fixed internal proxy.
- `--state-dir` overrides the private control-state root (default under `/dev/shm`, owned by the calling campaign).
- CPU pinning (W-J1): capsules get no `--cpuset-cpus` by default (every CPU the container runtime allows). `SRF_CPUSET` (docker cpu-list syntax, e.g. `10-14` on the GB10 host) pins `start` capsules of every kind; it is validated before any lease or docker call against `/sys/fs/cgroup/cpuset.cpus.effective` (fallback: the process affinity) and refused with exit 2 (`CPUSET_SYNTAX`, `CPUSET_NOT_ALLOWED`) or exit 3 (`CPUSET_HOST_UNKNOWN`). The same rule applies to `srf-holdings-capsule` (`StartSpec.CPUs` wins over `SRF_CPUSET`). Helper: `src/internal/hostres`.
- Default deadline `--timeout 30s`; `start --kind vm` defaults to 60 s unless `--timeout` is given.

## Output

- Success: exactly one JSON object (one line) on stdout, exit 0. Exceptions: `capabilities` prints text, and `view` prints one JSON line and then blocks.
- Failure: one JSON line on stdout, `{"error":{"code":N,"detail":"..."}}`, plus a `"result"` key holding the zero-valued result when the verb has a typed result. stderr carries no runner output, typed text or secrets.

| Exit | Meaning |
|---|---|
| 0 | ok |
| 2 | usage: bad verb, flag, argument or id |
| 3 | setup: missing store/registry/proxy, host admission (kvm, memory) |
| 4 | unavailable: no capsule state, capsule or tool not reachable |
| 5 | malformed: an in-capsule helper returned invalid data |
| 6 | refused: policy, state conflict, cancelled readiness |

Exit 1 is never used.

## Verbs

### capabilities
No flags, no side effects. Two text lines, exit 0:
```
srf-identity-surface capabilities v1
--paste --type-stdin --scroll --drag downloads net_modes=legacy,proxied release-all
```
Tokens come from a closed set; a token is added only together with the feature it names.
`net_modes=` lists only the modes `start --net` accepts: `open` appears only once the identity image supports it (`openImageReady`), because an advertised mode that start refuses makes clients fail every capsule start.

### start
Flags: `--identity ID` (required), `--windows 1..16` (default 1), `--capsule NAME` (optional; `srf-id-*`, `srf-pg-*` or `srf-vm-*` by kind), `--kind browser|program|vm` (default browser), `--program ID` (required for program and vm).
```json
{"kind":"program","container":"srf-id-x","run_id":"srf-id-x","windows":[{"id":"w1","x":0,"y":0,"w":1280,"h":900,"title":"","url":""}]}
```
`kind` is omitted for browser capsules. Window ids are `w1`..`w16`, stable for the capsule's life. Readiness is checked before return: the in-capsule ready line plus `xpra layer up`.

### stop
`--container C`. Result: `{"stopped":"C","removed_verified":true}`.

### frame
`--container C --window wN`. Writes one PNG to RAM (`/dev/shm` only, never disk) and returns:
```json
{"path":"/dev/shm/.../frames/w1/f000001.png","seq":1,"sha256_rgb24":"…","width":1280,"height":900,"capture_mono_ns":0,"generation":"C","window":{"id":"w1","x":0,"y":0,"w":1280,"h":900,"title":"…","url":""}}
```
`seq` increases per window. `sha256_rgb24` hashes the raw RGB24 pixels, not the PNG bytes.

### ax
`--container C --window wN [--text-container ID]`. Browser capsules only (filtered CDP shim); a program capsule gives exit 4.
```json
{"window":{…},"frame_seq":1,"scroll":{"x":0,"y":0},"elements":[{"id":"…","role":"button","name":"…","box":[x,y,w,h],"region":"main","actionable":true,"focused":false,"states":[],"container":null,"value_len":0}],"truncated":false,"skipped_frames":0}
```
`name` is cut to 120 characters. Field values are never returned, only `value_len`. `--text-container` returns the visible text of one container.

### input
`--container C --window wN` plus exactly one operation:

| Operation | Flags |
|---|---|
| key | `--key KEYSYM` (X keysym; chords such as `ctrl+t`) |
| text | `--type TEXT` or `--type-stdin` (UTF-8, at most 16 KiB, one trailing newline dropped), optionally `--paste` to enter it through the capsule clipboard and ctrl+v |
| click | `--click X,Y [--button N]` (window-local coordinates) |
| scroll | `--scroll X,Y --dir up\|down\|left\|right [--count 1..20] [--modifier ctrl\|shift]` |
| drag | `--drag X1,Y1:X2,Y2 [--button N]` |

Result:
```json
{"surface_id":"w1","kind":"click","input_mono_ns":0,"focus_verified":true,"result":"ok"}
```
Typed text is never logged or echoed.

### release-all
`--container C` (no `--window`: it acts on the whole capsule display). Capability token `release-all` (it also covers `xtest-probe`). For control hand-over and control loss: it sends a key-up for each key held on the display now, and a button-up for each held pointer button (1..5), through XTest. It never sends a press, so Alt and other modifiers are not pressed again (no xdotool `--clearmodifiers`), and it never touches a lock key: a key on the Lock modifier row or with a `*_Lock` keysym (Caps, Shift, Num, Scroll, ISO_*_Lock) is reported in `skipped_locks` and left alone. Order: buttons, then ordinary keys, then modifiers, ascending keycode. After the release it reads the state again.
```json
{"container":"C","released_keys":[{"keycode":50,"keysyms":["Shift_L"],"modifier":true,"lock_row":false}],"released_buttons":[1],"skipped_locks":[{"keycode":66,"keysyms":["Caps_Lock"],"modifier":true,"lock_row":true}],"still_held_keys":[],"still_held_buttons":[]}
```
- If nothing is held, nothing is sent and the exit is 0. Repeated calls are safe.
- Exit 4 with detail `x display unavailable` or `xtest unavailable` (nothing is sent). Exit 4 for `vm` capsules: their guest helper allowlist does not include this helper. Exit 5 if the in-capsule helper returns invalid data, or reports releasing a key outside the plan. Exit 6 with detail `release not confirmed` if a released key or button is still down afterwards. That can happen when another X input device holds it, or when input arrives concurrently; `still_held_*` lists what is still down.
- Keys held by a client whose X connection has since closed are already released by the X server [MEASURED on host Xvfb 21.1.12]. A stuck key therefore comes from a client that is still connected, such as the xpra operator view.

### xtest-probe
`--container C`. Read-only: it sends no input and only reports whether the capsule display accepts XTest injection.
```json
{"container":"C","display":":100","x_display":true,"xtest":true,"xtest_version":"2.2","xdotool":true,"held_keys":[],"held_buttons":[]}
```
Exit 0 when the X display, XTest and xdotool (used by `input`) are all present. Otherwise exit 4 with the named detail `x display unavailable`, `xtest unavailable` or `xdotool unavailable`; the result is still attached.

### view / login
`view --container C [--port P] [--login [--record DEMO_ID]]`. Serves the capsule's HTML5 viewer on `127.0.0.1:P` (a free port when P is 0). It prints one line and then blocks until SIGINT/SIGTERM (at most 24 h):
```json
{"url":"http://127.0.0.1:P/","native":"…","socket":"…"}
```
- Without `--login`, the view is read-only.
- `--login` (or the verb `login`) enables operator input. On exit the capsule is restored to read-only, which takes about 10 s, announced on stderr.
- `--record` writes the operator's gestures as `demos/<id>/events.jsonl` in RAM, at most 500 events. Printable keys are stored only as `text_len`.

### view-stop
`--container C`. Stops the operator view started for C. Result: `{"stopped_view":"C","pid":N,"seconds":S}`.

### paste-text
Operator to capsule clipboard: `--container C` plus `--file F` (`-` reads stdin) or `--from-clipboard` (host clipboard via xclip). 1..16384 bytes of UTF-8. It requires the operator's login view (`view --login`) to be open on C, otherwise exit 4. Result: `{"pasted_runes":N,"container":"C"}`. The text is placed on the capsule clipboard; it is not typed.

### downloads
`--container C`:
- no other flag: lists finished downloads, `[{"name":"…","bytes":N,"mtime":T}]`;
- `--export NAME --to ABS_DIR`: copies one file out (at most 15 MiB, never overwrites), `{"exported":"/abs/path","bytes":N}`;
- `--delete NAME`: removes one file in the capsule, `{"deleted":"NAME"}`.

### net
- `net up [--proxy-bin B --policy P --audit-dir D]` starts the egress proxy network.
- `net down` stops it.

Result: `{"network":"up"|"down"}`.

## Stability

- The contract is v1. Removing a verb or a JSON field, or changing an exit code, requires a new `capabilities` header version.
- Clients should probe `capabilities` and pin the header line.
