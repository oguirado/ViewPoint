# 05 · Failures we hit, causes and fixes

Every row happened on 2026-12-20 on a DGX Spark. "Fixed in" names the script or rule that now prevents or handles it.
Previous: [04 Workers and watch](04_WORKERS_AND_WATCH.md) · Back to the [README](../README.md)

## Starting ViewPoint

| Symptom | Cause | Fixed in / action |
|---|---|---|
| `RETAIL_ENV: retail launch refused` | The packaged app refuses `ELECTRON_*`, `NODE_*`, `LD_*` and `PYTHON*` variables; AI shells carry some (e.g. `NODE_USE_SYSTEM_CA`) | `start_viewpoint.sh` starts under `env -i` |
| `ARM64_SESSION_REFUSED` | `~/.local/share/metaviewer/capsules/arm64/setup.json` was bound to a source checkout, not to the package | Own `XDG_DATA_HOME` (`VPKIT_DATA_HOME`) |
| `ADAPTER_FRAME: native frame allocation mismatch` on the first capsule | Capsule binaries from another version | `MV_SRF_BIN_DIR` = binaries built at the rc.5 pin (release asset) |
| `NET_OPEN_PREREQ` for networked capsule kinds | Their network prerequisites are not set up | Not needed: use **Host program** capsules |
| `TRACE_DESTINATION_UNSET` when taking control as Human | No recording destination | `MV_RECORDING_DESTINATION` (`VPKIT_TRACES`) |
| `host_program_unavailable: xpra exited before socket readiness … AF_UNIX path too long` | `VPKIT_STATE` lived under a long directory; xpra's socket path is `$VPKIT_STATE/view/srf-pg-hx-<program>/s/xpra.sock` and must fit in 107 bytes (found by this kit's own clean test) | `start_viewpoint.sh` refuses a `VPKIT_STATE` longer than 60 characters; keep the default |
| Window opens partly off-screen; `x11grab … outside the screen size` | The window manager placed ViewPoint past the screen edge and ignores resize/move | `vp_window.sh snap` clips the capture to the screen |

## Getting Firefox into a capsule

| Symptom | Cause | Fixed in / action |
|---|---|---|
| Firefox not listed under Add capsule → Host program | Apps are read only from `$XDG_DATA_HOME/applications`, `/usr/local/share/applications`, `/usr/share/applications`; a snap entry lives elsewhere | `start_viewpoint.sh` / `new_firefox_profile.sh` write desktop entries |
| `host_window_unavailable: owned private display required for native listing` | Tried to attach a window from the desktop | Use **Host program**, which starts the program inside the capsule's own display |
| `host_program_unavailable: srf-host-window missing` | Binary absent at the rc.5 pin | Built from OpenSuperficies `59d938a`; shipped in the release asset |
| `host_program_unavailable: program exited before publishing an X11 window` | Snap Firefox cannot run in the private display | Mozilla tarball Firefox (`install_assets.sh`) |
| `invalid binary name` | A launcher path typed with `~` in the UI | Use absolute paths. The kit's desktop entries already do |
| Logins lost after every restart | ViewPoint gives each start a temporary profile | Wrapper swaps in a fixed profile ([02](02_FIREFOX_CAPSULES.md)) |
| VPN panel closes while clicking | The panel closes when the pointer moves | Keyboard method ([02](02_FIREFOX_CAPSULES.md)); `vpn --ensure` |

## Driving the site (Gemini example)

| Symptom | Cause | Fixed in / action |
|---|---|---|
| "You stopped this task" | Escape stops a running Gemini task | Escape is not in the key allowlist |
| Long prompt garbled or slow | Typing thousands of characters with xdotool | Paste through a GTK clipboard owner on the capsule display |
| Connector chip missing | A pasted `@GitHub` is plain text | Type `@GitHub`, click the picker row, paste the rest |
| `@GitHub@GitHub` in the composer, worker loops on new chats | Gemini persists composer drafts across chats | The tool clears the composer before every send and new task |
| Round marked done while Gemini was still researching | Task mode goes idle before the work is finished | "Done" = delivery commit naming the order |
| One capsule's delivery counted by the other | Both deliver to one repository | Match by the order ID read on screen (`--order`) |
| Text sent in **Chat** mode | A second Firefox window on top took the clicks | Window guard (`WINDOW_LAYOUT`) and Task-pill check |
| Worker counted a popup as a second window | Firefox's translation offer is a small window | Guard ignores windows smaller than 900×600 |
| "Quit Firefox?" dialog | A worker pressed Ctrl+Shift+W to close a popup | Key forbidden; `close-extra` closes windows by id |
| "Try a short break" modal | Gemini wellbeing reminder after about 1.5 h | Auto-accepted with **Got it** |
| No Task pill | VPN off, or page loaded before the VPN | `vpn --ensure` reloads |
| False "busy" | The canvas looked like the stop button | The busy probe reads only the composer rows |

## Running workers

| Symptom | Cause | Fixed in / action |
|---|---|---|
| Two workers on one profile | `$!` under `setsid` is not the worker PID | flock per profile; start script records `$$` |
| The controlling AI's own shell died (exit 144) | `pkill -f` / `kill $(pgrep -f …)` matched it | Kill by recorded PID only |
| `xdotool --sync` hangs | The window manager never confirms | Never `--sync` |
| Workers silent for 15+ min | The model backend was gone; 180 s timeouts × 5 retries looked like thinking | Shorter timeout, visible `waiting_on_endpoint`, watch alert |
| A worker attached to the wrong capsule or closed the wrong round (found in review) | Substring matches: `firefox-gemini-1` vs `firefox-gemini-10`, `P1234` vs `P12345` | Whole-token matches in `find_capsule` and `order_in` |
| First step 33–36 s | Fresh backend: vision warm-up + cold prefix cache | Optional warm-up call ([04](04_WORKERS_AND_WATCH.md)) |
| `recover_all.sh` failed after a restart (250 s) | Fixed coordinates; the window came up at a different size | `add-capsule` finds the dialog search box in the frame |
| Workers started with no capsule | Recovery went on after a failed capsule | `recover_all.sh` aborts (rc 4) |

## Capsules closing on their own: `JOURNAL_FULL` (solved)

**Cause.** Every changed capsule frame becomes an event in the session journal. The core refuses new events once the session archive (`events/` plus state) passes 64 MiB (`MAX_BYTES` in `core/src/journal/mod.rs`). It then reports `JOURNAL_FULL` and stops the capsules in order, about 2 s apart. ViewPoint documents this as the end of the session: start a new one, do not raise the limit.

**Measured on 2026-12-20:**
- With two busy Gemini capsules the archive grew about 2.3 MB/min, so a session lasted about 29 min.
- The frame artifacts of one session reached 59 GB under `/tmp/mv-pkg-*/state/metaviewer/sessions/`. They are deleted when ViewPoint quits.
- Lowering the wall from 60 to 3 fps (`wallFps` in `~/.config/metaviewer/settings.json`) only halved the event rate.
- Showing an empty desktop instead of the capsules changed nothing.

**Fix.** `watch/session_guard.sh` checks the archive every 60 s. At 75 % of the limit, or once the journal has ended, it runs `tools/recover_all.sh`: a full restart, about 90 s, with no clicks. Run it next to the workers:
```bash
setsid nohup watch/session_guard.sh >/dev/null 2>&1 < /dev/null &
```
A worker in the middle of a round starts a fresh round after the restart. Gemini keeps working server-side, so the earlier order is still delivered.

## Capsules dying after minutes, then ViewPoint refusing to start: adapter replay ledger full (solved)

**Symptoms:** the ViewPoint log shows `adapter: session closed`, then `METAVIEWER_ADAPTER_DEGRADED … ADAPTER_CRASHED`. The next start fails with `replay or capacity refused` and `METAVIEWER_BOOT_REFUSED`. Each session lasts less than the previous one.

**Cause:** the capsule adapter keeps a replay ledger, `$VPKIT_STATE/wire-replay.jsonl`, that grows across sessions. It is capped at 100000 records. We measured about 234 records/min with two busy capsules, which fills it in about 7 hours.

**Fix:** `tools/start_viewpoint.sh` archives the ledger to `$VPKIT_STATE/replay-archive/` once it has 80000 records. It only does this while ViewPoint is stopped, so every restart, including the session guard's, keeps it below the cap.

## The wall at 60 fps
`wallFps` in `~/.config/metaviewer/settings.json` can be 3, 30 or 60. At 3 the session archive grows about half as fast. A separate `XDG_CONFIG_HOME` for ViewPoint breaks its start (`CORE_SEAMS_ABSENT … HOST_ACQUIRE`), so change the value in the normal file.

## `NET_OPEN_PREREQ: MetaViewer could not open the first capsule` at start
Harmless for this kit. At start, ViewPoint tries to open a default browser capsule, which needs a browser identity that this setup does not use. Close the notice; Host-program capsules (`add-capsule`) work normally.

### Before the cause was found

Seen three times in one day: 14:31, 15:17 and 17:44 local time. **Both capsules close about 2 s apart; ViewPoint itself stays up.** Sequence from the 1-second recorder and the logs:
1. Firefox in capsule 1 exits.
2. Its xpra and its private D-Bus go with it. The journal shows `org.gtk.vfs.Daemon: A connection to the bus can't be made` and the `…mv-host-xpra-…-runtime-*.mount` units deactivate.
3. About 2 s later the same happens in capsule 2.
4. The capsule adapter logs `session closed` and exits. ViewPoint logs `METAVIEWER_ADAPTER_DEGRADED … ADAPTER_CRASHED` and stays up in degraded mode.

Ruled out:
- memory or task limits (no limits on the scope, no OOM);
- Firefox crash reports (none);
- worker actions (only waits just before);
- ViewPoint's liveness monitor (it marks a capsule lost, it does not close it);
- a single paste: both workers pasted in the same second without harm.

Action when it happens (if the guard is not running):
1. Read `$VPKIT_RUN/capsule_watch.log`, `clipboard.log` and the ViewPoint log (`$VPKIT_LOGS`).
2. Run `tools/recover_all.sh` (a full restart, because the adapter is degraded).
3. Expect late deliveries from orders already sent.

