# 01 · Cold start on a DGX Spark

Goal: from a bare DGX Spark to the ViewPoint window on the desktop with one Firefox capsule, in about 5 minutes.
Previous: [README](../README.md) · Next: [02 Firefox capsules](02_FIREFOX_CAPSULES.md)

## 0. What you need

| Need | Why | Check |
|---|---|---|
| NVIDIA DGX Spark (Linux **aarch64**, Ubuntu 24.04) | The prebuilt binaries are aarch64 | `uname -m` → `aarch64` |
| A graphical **X11** session on the desktop (`DISPLAY=:0`) | The ViewPoint window opens there; capsules use their own private X displays | `xdpyinfo -display :0 \| head -3` works |
| Host packages: `git`, `xpra`, `Xvfb`, `xdotool`, `ffmpeg`, `xdpyinfo`, `notify-send`, `gh`, `python3-gi` (GTK 3), `python3-pil`, `curl`, `xz`, `pstree` | Capsules (xpra + Xvfb), frames (ffmpeg), input (xdotool), clipboard (GTK, system `/usr/bin/python3`), result checks (gh), Firefox unpack (xz), the recorder (pstree) | `tools/install_assets.sh --check-only` |
| `gh` logged in to GitHub | Downloads the release assets; the example checks results as commits | `gh auth status` |

The verified host ran an Xorg session (GNOME). A Wayland session with XWayland on `:0` is **not verified**.

### One-time host setup (needs sudo and a GitHub login)
1. If `--check-only` reports missing packages, run the apt line it prints:
   ```bash
   sudo apt-get install -y git xpra xvfb xdotool ffmpeg x11-utils libnotify-bin gh python3-gi gir1.2-gtk-3.0 python3-pil curl xz-utils psmisc
   ```
2. `gh auth login`.

## 1. Install (path A: prebuilt release, verified)

```bash
git clone https://github.com/oguirado/ViewPoint && cd ViewPoint/spark-kit
cp kit.env.example kit.env        # defaults put everything under ~/.local and /dev/shm
tools/install_assets.sh
```

`install_assets.sh` prints one JSON line per stage and stops at the first failure (`--from DIR` installs from local copies of the release files instead of downloading):

| Stage | What it does |
|---|---|
| `arch` | Stops on anything but aarch64 (only printed on failure) |
| `packages` | Checks host commands and Python modules; prints the apt line if something is missing |
| `gh` | Stops if `gh` is not logged in (only printed on failure) |
| `assets` | `gh release download $VPKIT_RELEASE_TAG` from `$VPKIT_RELEASE_REPO`, checks `SHA256SUMS`, unpacks the packaged ViewPoint and the capsule binaries |
| `app_sha` | Checks every file of the packaged app against its own manifest |
| `firefox` | Downloads the official Mozilla Firefox tarball (`VPKIT_FIREFOX_VERSION`, `VPKIT_FIREFOX_LOCALE`) and checks it against Mozilla's `SHA256SUMS`. Not the snap: it dies inside capsule displays ([05](05_FAILURES.md)) |
| `done` | Everything installed and verified |

What the release contains, and where it came from:

| Asset | Built from | Unpacked to |
|---|---|---|
| `viewpoint-rc5-linux-arm64.tar.gz` | ViewPoint (MetaViewer) rc.5, commit `68a22a5d3f` (2026-12-06), packaged with `scripts/bootstrap.sh` | `$VPKIT_APP_DIR` (+ its `.sha256` manifest next to it) |
| `srf-bin-3cb86d75-linux-arm64.tar.gz` | OpenSuperficies at the rc.5 pin `3cb86d75` (`go build -trimpath ./cmd/...`, `CGO_ENABLED=0`), plus `srf-host-window` from OpenSuperficies `59d938a` (`-buildvcs=false`) | `$VPKIT_SRF_BIN` |

### Path B: build from source (x86_64, or to rebuild)
Not verified end to end by this kit.
- The rc.5 source (commit above) is not published yet. This repository's `main` is the rc.4 line; its [INSTALL.md](../../INSTALL.md) has the toolchain versions (Go 1.26, Node 24, Rust) and the build, test and package steps (`scripts/bootstrap.sh`). Expect differences from rc.5.
- OpenSuperficies ships vendored at `components/OpenSuperficies`.
- Firefox: set `VPKIT_FIREFOX` to an unpacked Mozilla tarball for your architecture. `install_assets.sh` only knows aarch64.
- The app manifest must sit next to the app directory as `<app dir name>.sha256`.

Then build the capsule runtime:
```bash
cd <rc5-source>/components/OpenSuperficies
CGO_ENABLED=0 GOFLAGS=-mod=mod go build -trimpath -o "$VPKIT_SRF_BIN/" ./cmd/...
```
`srf-host-window` was missing at that pin. We built it from OpenSuperficies `59d938a` (a later, not yet public revision) with `go build -buildvcs=false -trimpath ./cmd/srf-host-window`; the release asset contains the binary. Point `VPKIT_APP_DIR` at the packaged output and keep its `.sha256` manifest next to it.

## 2. One Firefox profile

```bash
tools/new_firefox_profile.sh gemini-1
```
It creates the launcher `$VPKIT_WRAPPERS/firefox-gemini-1` and the empty profile `$VPKIT_PROFILES/gemini-1`. Names are `<word>-<number>`; the launcher shows in ViewPoint as **Firefox Gemini 1**. The login itself comes in [02](02_FIREFOX_CAPSULES.md).

## 3. Start ViewPoint

```bash
tools/start_viewpoint.sh          # --restart to stop a running one first (closes its capsules)
```
Expect `{"ok":true,"pid":…,"log":…}` within about 20 s, and the ViewPoint window on the desktop.

What the script does, and why. Each row cost hours on 2026-12-20:

| Without it | Fix inside the script |
|---|---|
| `RETAIL_ENV: retail launch refused`: the packaged app refuses `ELECTRON_*`, `NODE_*`, `LD_*`, `PYTHON*` variables, and AI shells usually carry some | Start under `env -i` with a minimal, explicit environment |
| `ARM64_SESSION_REFUSED`: an existing ViewPoint registry under `~/.local/share/metaviewer` belongs to a source checkout | Own `XDG_DATA_HOME` (`$VPKIT_DATA_HOME`). VM and MicroVM capsules are then off; Host-program capsules do not need them |
| `ADAPTER_FRAME: native frame allocation mismatch`: capsule binaries from another version | `MV_SRF_BIN_DIR` points at the binaries built at the rc.5 pin |
| `profile map or live profile/root required` | `MV_SRF_LIVE_PROFILE`, `MV_SRF_LIVE_RAM_ROOT`, `MV_SRF_STATE_DIR`, identity store and proxy registry paths |
| `TRACE_DESTINATION_UNSET` when a human takes control | `MV_RECORDING_DESTINATION` (`$VPKIT_TRACES`). Human traces store redacted keys, no frames |
| Firefox missing from Add capsule → Host program | ViewPoint lists apps only from `$XDG_DATA_HOME/applications`, `/usr/local/share/applications` and `/usr/share/applications`. The script writes one entry per launcher there |
| A corrupted or partial install | `sha256sum -c` against the app manifest before every start |

## 4. Add the capsule

Without human clicks:
```bash
tools/vp_window.sh add-capsule gemini-1
```
It brings the ViewPoint window to the front, clicks **+ Add capsule** (fixed spot, top-left of the window), finds the dialog's search box in a frame (so the dialog may be any size), types `Firefox Gemini 1`, presses Enter (Create), selects role **Agent** with the keyboard and presses Start. It ends by printing the capsule's live viewer URL (measured: about 37 s per capsule).

By hand: **Add capsule → Host program → Firefox Gemini 1**, role **Agent**, Start.

The pointer moves on the real desktop during `add-capsule`, so anyone using that desktop should know first. A first try right after ViewPoint starts can miss; `recover_all.sh` retries once.

## 5. Check

The `$VPKIT_*` names in the docs come from `kit.env`; load them into your shell first: `source tools/_env.sh`.

```bash
python3 -I tools/gemini_task.py --profile gemini-1 view    # {"ok": true, "url": "http://127.0.0.1:<port>/"}
python3 -I tools/gemini_task.py --profile gemini-1 snap    # frame in $VPKIT_RUN/gemini-1/
```
Open the URL in any browser on the machine to watch the capsule live. It is view-only while the role is Agent.

Next: [02 Firefox capsules](02_FIREFOX_CAPSULES.md).
