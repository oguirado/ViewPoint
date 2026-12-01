# Installing and Building MetaViewer on Linux (`arm64` and `x64`)

Answers: build from source, developer install, install guide, how to compile

**Judges:** use the packaged kit in [JUDGE_QUICKSTART.md](JUDGE_QUICKSTART.md#judge-paths-by-platform-and-tier)
(one path per platform and tier); this page is for building from source and for
the package internals. The judge download recipes target x64; on arm64 this page describes a local
source build, with no public compiled asset set promised.

| You want | Section |
| --- | --- |
| Toolchain versions | [Required Toolchains and Pins](#required-toolchains-and-pins) |
| Build and test | [3. Building from Source and Running the Gate](#3-building-from-source-and-running-the-gate) |
| Install a tarball by hand | [2. Installing from the Release Package Tarball](#2-installing-from-the-release-package-tarball) |
| `PKG_…` error codes | [7. Troubleshooting Gate and Package Failures](#7-troubleshooting-gate-and-package-failures) |
| Where data is stored | [5. RAM-First Data Policy and XDG Locations](#5-ram-first-data-policy-and-xdg-locations) |
| Remove everything | [6. Uninstall](#6-uninstall) |

Source builds require pinned toolchains, a matching UI kit checkout, a local
Electron distribution and populated dependency caches. These are prerequisites,
not files supplied by cloning MetaViewer. The judge kit instead supplies compiled
x64 components under [NOTICE-EVALUATION.md](../NOTICE-EVALUATION.md). Host program
and Desktop window run on the host and are not isolated. Earlier live results are
[maintainer-reported evidence](EVIDENCE.md#what-do-the-reported-live-results-establish), not proof
of a current build or a clean-machine installation.

## 1. Platform and Requirements

Answers: supported platforms, architectures, macOS, Windows, requirements

MetaViewer supports Linux: **`linux-arm64` (`aarch64`) is the primary target** and **`linux-x64` (`x86_64`) is supported** [CITED: `ui/tools/package.js`, `.github/workflows/ci.yml`, `.github/workflows/package.yml`].

macOS and Windows are **not supported**. In `ui/tools/package.js`, `packageArchitecture()` rejects any architecture other than `arm64` and `x64` with `PKG_ARCH_UNSUPPORTED` (checking ELF machine `183` for `arm64` and `62` for `x64`) [CITED: `ui/tools/package.js`]. In `.github/workflows/ci.yml`, the `build-macos` and `build-windows` jobs are non-blocking (`continue-on-error: true`), excluded from `ci-required.needs`, and emit `NOT_APPLICABLE` gate receipts [CITED: `.github/workflows/ci.yml`].

### Required Toolchains and Pins

Answers: Rust version, Go version, Node version, Electron version, toolchain pins

| Component | Required Version / Pin | Source of Truth | Notes |
| --- | --- | --- | --- |
| Source version | `0.3.4-rc.1` [CITED: `VERSION`] | `VERSION`, `Cargo.toml`, `agents/pyproject.toml`, `ui/package.json` | Enforced for parity by the `manifests` and `laws` gate legs (`tools/gate.sh`). |
| Node.js | `>=24` [CITED: `ui/package.json`] | `ui/package.json` (`engines.node`) | Checked by `ui/tools/package.js` and `tools/gate.sh`; hosted CI runs Node `24` (`.github/workflows/ci.yml`). |
| Electron | `44.9.2` [CITED: `ui/package.json`] | `ui/package.json`, `ui/electron/main.js` (`ELECTRON_PIN`) | Supplied from local disk via `ELECTRON_OVERRIDE_DIST_PATH` or `MV_ELECTRON_ZIP_DIR`; network downloads are disabled (`ELECTRON_SKIP_BINARY_DOWNLOAD=1`). `npm ci` does **not** download the Electron binary (`electron@44.9.2` has no `postinstall`); after `npm ci` run the checksum-verifying installer `env -u ELECTRON_SKIP_BINARY_DOWNLOAD node ui/node_modules/electron/install.js` (or the CI wrapper `node .github/workflows/install_electron.cjs` from the repository root), which needs network access (or a pre-filled `~/.cache/electron`) and fetches the matching GitHub Releases zip (`electron-v44.9.2-linux-arm64.zip` on aarch64, `electron-v44.9.2-linux-x64.zip` on x86_64), verifies it against the `checksums.json` shipped in the installed `electron` npm package and extracts the installed `electron` package's `dist/` directory. See §3. |
| Rust compiler & Clippy | `1.97` (`1.97.0` in CI) [CITED: `Cargo.toml`] | `Cargo.toml` (`rust-version`) | Used to compile `metaviewer-core` and `mv-replay` (`core/Cargo.toml`) and run `cargo clippy --offline`. |
| Rust formatter | `1.92.0` [CITED: `tools/gate.sh`] | `tools/gate.sh`, `.github/workflows/ci.yml` | Invoked as `rustup run 1.92.0 cargo fmt --all --check`. |
| Go | `1.26.0` [CITED: `daemon-adapter/go.mod`] | `daemon-adapter/go.mod` | Builds `mv-daemon-adapter` offline with `GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local`. |
| Python | `>=3.11` (`3.12` in CI) [CITED: `agents/pyproject.toml`] | `agents/pyproject.toml` (`requires-python`) | Standard library only (`dependencies = []`); `tools/gate.sh` requires Python's `tomllib`. |
| Capsule UI Kit | `0.2.1` (`aaada9dedc177b096e8b4764959e258e76c1ef02`) [CITED: `ui/kit.lock.json`] | `ui/kit.lock.json` | Content hash `1bee78c76a0a2a41d085beed918ca6ca791beaf53b952d4a9367dad660fd6dc2`, staged from a local checkout via `CAPSULE_UI_KIT_REPO` or `MV_KIT_CHECKOUT`. |

### Headless Display and Host Utilities

Answers: xvfb, host utilities, headless build

For headless UI smoke tests (`ui-smoke` leg in `tools/gate.sh`) and clean-install package verification (`--smoke` in `ui/tools/package.js`), the host must provide:

- `xvfb-run` (required by `tools/gate.sh` for `ui/test/smoke.mjs` and `ui/test/smoke-main.mjs`, and by `ui/tools/package.js` for `--smoke`) [CITED: `tools/gate.sh`, `ui/tools/package.js`].
- `xauth` (required by `xvfb-run` for the headless UI tests and `--smoke`) [CITED: `tools/gate.sh`, `ui/tools/package.js`].
- `tar`, `zip`, `strace`, `git`, `sha256sum`, `timeout`, and `mktemp` (used by `tools/gate.sh`, `tools/sync_kit.mjs`, and `ui/tools/package.js`) [CITED: `tools/gate.sh`, `ui/tools/package.js`, `.github/workflows/package.yml`].

Ubuntu host packages are listed [below](#ubuntu-packages). Other distributions
need equivalent tools; no tested package-manager recipe is supplied here.

RAM admission serializes native creates across daemons and reserves 512 MiB per incumbent above a host `MemAvailable` floor of min(20 GiB, 25 percent of `MemTotal`) [CITED: `daemon-adapter/internal/daemon/ram_admission.go`]. Reservations live in the uid-owned `0700` directory `$MV_RAM_ADMISSION_DIR`, or `$XDG_RUNTIME_DIR/metaviewer/ram-admission` when the override is unset; all daemons for the uid must share it. PID death alone never releases a reservation. Run `python3 tools/mv_ram_admission.py reclaim --dry-run` as the operator to print each proposed removal and its proof, then explicitly use `--apply` after review. The command holds the admission lock, checks owner death, and reads the local Docker inventory (including stopped containers). Any `srf-id-*` or `srf-ng-hcap-*` container, or any running `xpra*`/`Xvfb` host process, conservatively keeps all reservations. Named records additionally require absence of `srf-pg-<profile>` and `srf-vm-<profile>`; legacy hash-only records require absence of every `srf-id-*`, `srf-pg-*` and `srf-vm-*` container. Unknown or remote inventories keep reservations. The command never changes containers [CITED: `tools/mv_ram_admission.py`]. Reclaim is never automatic; run it with the same Docker context and admission directory as the daemon. Offline tests use private admission directories and never reclaim host records.

### Hardware

Answers: hardware, RAM, CPU, disk for building

No hardware profile has been measured on a small machine; every figure is [TARGET] unless a source is cited. The clean-install audit below measured one DGX Spark class machine (Linux aarch64, 8 GB cap); x86_64 hardware was not measured. MetaViewer needs 64-bit Linux (`x86_64` or `aarch64`, Ubuntu 24.04 recommended) [CITED: `ui/tools/package.js`]. The public package and judge scripts do not require a GPU or CUDA
[CITED: `ui/tools/package.js`, `scripts/judge/preflight.sh`]. A judge-oriented walkthrough is in [JUDGE_QUICKSTART.md](JUDGE_QUICKSTART.md) and a complete AI operator guide is in [AI_OPERATOR_GUIDE.md](AI_OPERATOR_GUIDE.md).

| Profile | CPU | RAM | `/dev/shm` free | Free disk | Other |
| --- | --- | --- | --- | --- | --- |
| Offline fixture | 2 cores [TARGET] | 4 GiB [TARGET] | n/a | 2 GB [TARGET] | Node `>=24` [CITED: `ui/package.json`] |
| App without capsules | 2 cores [TARGET] | 4 GiB recommended; preflight still requires `floor + 512 MiB` available [TARGET]; resident size of Electron, core and adapter: ABSENT — do not invent | 512 MiB [CITED: frame budget] | 2 GB [TARGET]; tarball size: ABSENT — do not invent | X11 or XWayland; unprivileged user namespaces |
| Live browser and program capsules, current pin (laptop-ready) | 8 logical CPUs recommended, no CPU pinning required (`MV_JUDGE_REQUIRE_CPUSET=none`) [TARGET] | 16 GiB recommended [TARGET]: initial capsule daemon floor of min(20 GiB, 25 percent of `MemTotal`), plus 512 MiB per running incumbent [CITED: `daemon-adapter/internal/daemon/ram_admission.go`]; UI creation separately requires at least `6` GiB free [CITED: `ui/electron/profilePicker.js`]; warns below `floor + 4 GiB` [TARGET] | 1 GiB minimum, 2.5 GiB recommended [TARGET] | 15 GB minimum, 30 GB recommended [TARGET]; actual archive size depends on the published asset set | rootful Docker, `docker` group; sudo-free Docker profile provisioning (uid `10001`) |
| Up to 4 concurrent capsules | 8 cores [TARGET] | 16–32 GiB [TARGET] | 2.5–9 GiB [TARGET] | 15–30 GB [TARGET] | as above (4-slot default `MV_SRF_PROFILES` pool on `:100`..`:103`) |

Capsule RAM admission is described under [Concurrent identities and RAM admission](#concurrent-identities-and-ram-admission). VM-kind capsules are outside the judge kit; see the separate
[ARM64 developer setup](ARM64_CAPSULE_SETUP.md).

### Ubuntu packages

Answers: apt packages for building

On Ubuntu 24.04, for both architectures, install the host utilities named above plus the display and container tools. The build, test, package and launch steps were verified on aarch64 DGX Spark by literal clean-clone audit on a pre-provisioned host; the `sudo` provisioning steps below were not exercised there and are expected-but-unchecked on x86_64:

```text
sudo apt-get install xvfb x11-utils xauth tar zip strace git coreutils util-linux python3 python3-pip python3-venv ffmpeg
```

- `ffmpeg` is required (the swarm composer calls `ffprobe`); add `openbox`, `xdotool`, `xprop`, `dbus-run-session` for the vision-CLI private displays. `python3-venv` is required for the venv step.
- Python is the Ubuntu 24.04 `3.12` [CITED: CI uses `3.12`]. The vision component additionally needs `python3 -m pip install --only-binary=:all: numpy==2.4.2` [CITED: `.github/workflows/ci.yml`].
- Whether Ubuntu 24.04 repositories ship Node `>=24`: they do not (they ship Node 18). Use the non-root recipes below. The judge kit supplies Node `24` with a pinned digest [CITED: `scripts/judge/metaviewer-judge.sh`].
**Root prerequisites (needs root).** The steps in this block need `sudo` and are not part of the non-root recipes below. None of them was exercised by the no-`sudo` audit host, which was already provisioned.

- Headless display for UI tests: `sudo apt-get install xvfb xauth` (provides `xvfb-run` and the `xauth` it needs for the headless `npm test` invocation in section 3).

- Docker must be rootful Docker Engine reachable through the `docker` group (`sudo usermod -aG docker "$USER"`, then log in again). Rootless Docker is not supported: the adapter does not forward `DOCKER_HOST`. Docker Desktop on WSL2 is not supported; install `docker-ce` inside the same distro [CITED: `scripts/judge/preflight.sh`]. **DGX Spark already ships `docker-ce` (`29.6.2`): do not run `sudo apt-get install docker.io` there** — it attempts to remove `docker-ce`. Verify with `docker ps`; on a plain Ubuntu host install the `docker-ce` engine instead of `docker.io` (with `sudo`).
- **AppArmor unprivileged user-namespaces (needs root).** A fresh Ubuntu 24.04 defaults to `kernel.apparmor_restrict_unprivileged_userns=1`, which blocks Electron's Chromium user-namespace sandbox. On the DGX Spark audit host it was already `0`; run once with `sudo` on a brand-new machine:

  ```text
  sysctl -n kernel.apparmor_restrict_unprivileged_userns
  sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
  ```

  Persist it with a `sysctl.d` entry or install the AppArmor profile instead. Verified on aarch64; the same knob applies on x86_64 (unchecked).

#### Non-root toolchain recipes

Ubuntu 24.04 `apt` is too old for all three pins; use these non-root recipes for the language toolchains (no `sudo` — `apt` packages, `docker-ce` and the `docker` group are root steps under Root prerequisites below). The builds using these toolchains were verified on aarch64; expected-but-unchecked on x86_64:

- **Node 24 via `nvm`:** install [nvm](https://github.com/nvm-sh/nvm), then `nvm install 24 && nvm use 24` and confirm `node --version` prints `v24.x`. Never use the system Node 18.
- **Go 1.26 from the official tarball:** download `go1.26.4.linux-arm64.tar.gz` (or `go1.26.4.linux-amd64.tar.gz` on x86_64) from [go.dev/dl](https://go.dev/dl), unpack to `$HOME/go-1.26` and put `$HOME/go-1.26/bin` first on `PATH`; `go version` must print `go1.26.x`. Never use the Ubuntu Go 1.22 package.
- **Rust via `rustup`:** install rustup (`curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y`), keep `$HOME/.cargo/bin` first on `PATH`, then `rustup toolchain install stable` and `rustup toolchain install 1.92.0 --profile minimal --component rustfmt` (the gate invokes `rustup run 1.92.0 cargo fmt --all --check`). Hosted CI additionally pins `1.97.0` with `clippy`; stable `1.99.1` satisfies `Cargo.toml` `rust-version = "1.97"` (audit build).

Keep the checkout path short: one gate-plan test asserts an AF_UNIX socket path stays under 108 bytes (`tests/test_vp_gate_plan.py`); clone under a short parent such as `~/ViewPoint`, not a deep `~/Documentos/publish/...` path.

## Identities

Answers: identity store, profiles, login identities, SRF_IDENTITY_STORE_ROOT

Browser sessions are credentials: the operator logs in by hand inside the native
capsule view. MetaViewer has no password vault and agents never type credentials.
Distinct identity ids may use the same domains for separate accounts.

The operator-only host tool is `python3 tools/mv_identity.py`. Configure absolute
`MV_SRF_BIN_DIR`, `SRF_IDENTITY_STORE_ROOT`, `MV_SRF_STATE_DIR` and the native
`SRF_PROXY_REGISTRY`. Set `MV_MW_HOME` to the MemoryWeb home (or supply
`--memoryweb-home` before the verb). This explicit home declaration is required
even when MemoryWeb is unused; choose a separate reserved home directory.
The identity store must be outside both the repository and MemoryWeb home;
overlapping paths, including symlink aliases, are refused as
`MUT-PROFILE-IN-REPO`. Control directories must be private to the current user.
Host identity ids follow the public tool's `ID` pattern: lowercase letters,
digits and hyphens, with a length of 2–40 characters [CITED: `tools/mv_identity.py`].
The host validates returned capsule names with `CAPSULE` and refuses mismatches
[CITED: `tools/mv_identity.py`, `tools/mv_identity.py`].

`create` calls the public tool's Docker provisioning helper. Before a new
login starts, `profile_state` requires a directory with mode `0700` and owner
uid `10001` [CITED: `tools/mv_identity.py`, `tools/mv_identity.py`].
`PROFILE_MISSING` or `PROFILE_NOT_PROVISIONED` means those checks failed;
check Docker access and the installed judge images, then retry identity
creation [CITED: `tools/mv_identity.py`, `tools/mv_identity.py`, `tools/mv_identity.py`].
Keep the store and its control directories private to the operator. These
are public host checks, not claims about private component internals.

```bash
python3 tools/mv_identity.py create --id account-main --label 'Main account' --domains example.com
python3 tools/mv_identity.py list
python3 tools/mv_identity.py show --id account-main
python3 tools/mv_identity.py login --id account-main
python3 tools/mv_identity.py delete --id account-main
```

Each invocation emits a single JSON line with schema `metaviewer.identity/v1`.
Login reuses an active identity capsule or starts it, prints the native loopback
view URL to stderr, and waits for the operator to close the native session using
Ctrl+C or native `view-stop`. Closing a browser tab alone does not stop the native
view. Native teardown restores read-only mode; capsule stop/start keeps the same
profile directory. The tool does not inspect cookies, Local Storage or any
profile payload and does not assert that authentication succeeded.

[CITED: `tools/mv_identity.py`] List enumerates metadata names and obtains
show replies through the public host tool. Delete removes
only the exact validated identity while holding the native per-id guard; an
active or malformed lease refuses deletion. Deletion never releases another
identity's lease and leaves other identities' metadata and profiles untouched.
The public tool invokes its Docker profile-removal helper; failed removal
retains the metadata so the operation can be retried [CITED: `tools/mv_identity.py`, `tools/mv_identity.py`].

During a registered login view, the adapter refuses agent-origin input with
`LOGIN_ACTIVE`, including while login opens or teardown is uncertain. Human
input retains the existing `take_control` requirement. The public adapter
checks for `views/<container>.pid` and `views/<container>.login-pending` and
blocks input on a check error [CITED: `daemon-adapter/internal/capsule/login_lock.go`].
These checks do not establish how the private runtime implements login.
If a crash leaves `views/<container>.login-pending`, stop the native login view
and verify that no login process is still
opening or holding that capsule. Set `container` to the exact validated capsule
name from the native start reply or active lease. Run
`"$MV_SRF_BIN_DIR/srf-identity-surface" view-stop --container "$container" --state-dir "$MV_SRF_STATE_DIR" --store-root "$SRF_IDENTITY_STORE_ROOT"`.
Only after verified teardown (or native confirmation that no view exists),
remove the stale reservation:

```bash
rm -- "$MV_SRF_STATE_DIR/views/$container.login-pending"
```

An absent view registration alone is insufficient while a login is opening.
Wire contracts remain unchanged. The current UI exposes identity controls in **Identities**; all credential entry
remains in the capsule view [CITED: `ui/src/identities/IdentitiesDialog.vue`].

## 2. Installing from the Release Package Tarball

Answers: install the tarball by hand, what is in the package

The packaging pipeline (`scripts/bootstrap.sh` and `ui/tools/package.js`) produces a deterministic GNU tar archive outside the repository at `$MV_PKG_OUT/MetaViewer-linux-<arch>.tar` (`MetaViewer-linux-arm64.tar` on `arm64`, `MetaViewer-linux-x64.tar` on `x64`) alongside `$MV_PKG_OUT/MetaViewer-linux-<arch>.sha256` [CITED: `ui/tools/package.js`].

Each release archive contains:

- `MetaViewer-linux-<arch>/metaviewer` — the Electron `44.9.2` main executable with security fuses patched and verified [CITED: `ui/tools/package.js`].
- `MetaViewer-linux-<arch>/resources/bin/metaviewer-core` — the release-mode Rust authority core binary [CITED: `ui/tools/package.js`].
- `MetaViewer-linux-<arch>/resources/bin/mv-daemon-adapter` — the stripped Go daemon adapter binary [CITED: `ui/tools/package.js`].
- `MetaViewer-linux-<arch>/resources/app.asar` — the sealed ASAR bundle (`PACKAGED_ASSET_DIGESTS` embedded into `electron/main.js`, `electron/nesting.js` production entry, and `electron/package-pin.json`) [CITED: `ui/tools/package.js`].
- `MetaViewer-linux-<arch>/resources/contracts/v0.2` — the versioned v0.2 JSON wire schemas [CITED: `ui/tools/package.js`].
- `MetaViewer-linux-<arch>/resources/deps.lock` and `MetaViewer-linux-<arch>/resources/kit.lock.json` — the external component and UI kit lockfiles [CITED: `ui/tools/package.js`].
- `MetaViewer-linux-<arch>/INSTALL.md` — the bundled launch and manifest verification note [CITED: `ui/tools/package.js`].
- `MetaViewer-linux-<arch>.sha256` — the SHA-256 manifest covering every regular file in `MetaViewer-linux-<arch>/` [CITED: `ui/tools/package.js`].

OS-level desktop installers (`.deb`, `.rpm`, Flatpak, AppImage, or `.desktop` file registration) are not available.

The `arm64` paths below illustrate a locally built package. They do not imply an
ARM64 release download exists. Use your bundle’s actual architecture; an x64
binary cannot become arm64 by renaming it.

### Extract and Verify the SHA-256 Manifest

Answers: extract tarball, verify sha256, package integrity

Run the checksum command from inside the extracted bundle, before running the app.

Extract the tarball into an installation directory and check the SHA-256 manifest from inside the extracted `MetaViewer-linux-<arch>` directory (`arm64` shown; replace `arm64` with `x64` on `x86_64`) [CITED: `ui/tools/package.js`]:

```bash
mkdir -p /path/to/install-root
tar --no-same-owner -xf /path/to/MetaViewer-linux-arm64.tar -C /path/to/install-root
cd /path/to/install-root/MetaViewer-linux-arm64
sha256sum -c ../MetaViewer-linux-arm64.sha256
```

### Verify the Installation (`--verify-install` and `--smoke`)

Answers: verify-install, smoke, success marker

Use the package verifier for file integrity and the smoke command for startup.

When a repository checkout is available, run the package verifiers in `ui/tools/package.js` [CITED: `ui/tools/package.js`, `.github/workflows/package.yml`]:

```bash
node ui/tools/package.js --verify-install /path/to/install-root/MetaViewer-linux-arm64
node ui/tools/package.js --smoke /path/to/MetaViewer-linux-arm64.tar
```

Successful `--verify-install` exits silently with status `0`; successful `--smoke`
prints a JSON result containing `"marker":"METAVIEWER_MAIN_SMOKE_OK"`. A failure
prints its diagnostic and exits unsuccessfully [CITED: `ui/tools/package.js`].

- `--verify-install` checks that `metaviewer`, `resources/bin/metaviewer-core`, and `resources/bin/mv-daemon-adapter` are regular executables matching the target ELF architecture (`183` for `arm64`, `62` for `x64`), validates every entry against `<root>.sha256` (refusing symlinks, extra files, or missing files), rejects any bundled font files across the directory and `resources/app.asar`, and verifies Electron fuses and sealed ASAR renderer asset digests [CITED: `ui/tools/package.js`].
- `--smoke` extracts the `.tar` archive into an isolated temporary directory, runs three negative controls (`PKG_MANIFEST_MISMATCH`, `PKG_FONT_FORBIDDEN`, and `PKG_BINARY_MISSING`), launches `metaviewer` under `xvfb-run -a` and `strace -f -e trace=file` to verify `METAVIEWER_MAIN_SMOKE_OK`, adapter handshake/reaping, and zero file accesses back to the source repository, and confirms that retail launch refuses `--remote-debugging-port=9222` [CITED: `ui/tools/package.js`].

### Run the Packaged Application

Answers: run packaged app, launch executable

Run the extracted executable as your normal user in a graphical Linux session.

From the extracted `MetaViewer-linux-<arch>` directory [CITED: `ui/tools/package.js`]:

```bash
cd /path/to/install-root/MetaViewer-linux-arm64
./metaviewer
```

A ready application emits `METAVIEWER_RENDERER_READY` and
`METAVIEWER_MAIN_READY`; inspect any refusal before continuing
[CITED: `ui/tools/package.js`, `ui/electron/main.js`].

If the shell still exports build/test variables, the retail launcher refuses to
start with `RETAIL_ENV: retail launch refused` (exit `1`). The forbidden set is
every `PYTHON*`, `ELECTRON_*`, `NODE_*`, `LD_*`, `DYLD_*` variable, plus
`BASH_ENV`, `ENV`, `GCONV_PATH`, `HOSTALIASES`, and `ZDOTDIR`
[CITED: `ui/electron/coreLauncher.js`]. Unsetting only the variables you remember
(`PYTHONDONTWRITEBYTECODE`, `ELECTRON_OVERRIDE_DIST_PATH`, `PYTHONPATH`,
`NODE_OPTIONS`, `LD_LIBRARY_PATH`) is not enough: any other leftover from the
forbidden families (for example `ELECTRON_SKIP_BINARY_DOWNLOAD`) still refuses
the launch. Launch from a shell where the build variables were never exported
(for example a new login shell), or rebuild a minimal environment with `env -i`
and only the display variables, from the packaged output directory:

```shell
env -i PATH="$PATH" HOME="$HOME" DISPLAY="$DISPLAY" \
    XAUTHORITY="$XAUTHORITY" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" \
    DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" ./metaviewer
```

The audit's 60 s private-Xvfb launch on aarch64 used a clean environment; the
`env -i` reconstruction above was not separately measured. x86_64 launch
unchecked.

On launch, the packaged entry creates an isolated `0700` temporary runtime directory (`mv-pkg-*`), writes a per-session core registration, spawns `resources/bin/metaviewer-core`, waits for `metaviewer/core.sock`, and starts the UI [CITED: `ui/tools/package.js`]:

- **With OpenSuperficies configured (`MV_SRF_BIN_DIR`)**: when `MV_SRF_BIN_DIR` points to the directory containing the pinned OpenSuperficies binaries (`srf-identity-surface` and `srf-holdings-capsule`), the main process supervises `resources/bin/mv-daemon-adapter` alongside `metaviewer-core` [CITED: `ui/tools/package.js`, `docs/ARCHITECTURE.md`].
- **Without `MV_SRF_BIN_DIR`**: the packaged app starts `metaviewer-core` in a core-only degraded state [CITED: `ui/tools/package.js`].
- **Nested display-only mode**: pass `--nested-depth=1` (`./metaviewer --nested-depth=1`) only for the separate display-only view [CITED: `ui/tools/package.js`].

## 3. Building from Source and Running the Gate

Answers: build from source, compile, run tests, offline gate

Once dependency caches are populated and verified, source builds and tests run offline against those caches (`--offline` for Cargo and npm, `GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local` for Go) [CITED: `tools/gate.sh`, `ui/tools/package.js`]. The first population of the npm cache is online (see below): a cold install with `npm ci --offline` and an empty cache fails.

### Stage the UI Kit and Build Individual Components

Answers: source build commands, stage UI kit

Stage the pinned UI kit, then build each component from the repository root.

From the repository root [CITED: `README.md`, `tools/gate.sh`, `ui/package.json`]:

```bash
export CAPSULE_UI_KIT_REPO=/path/to/capsule-ui-kit
export ELECTRON_OVERRIDE_DIST_PATH=/path/to/electron-dist
export CARGO_TARGET_DIR=/path/to/cargo-target

node tools/sync_kit.mjs "$CAPSULE_UI_KIT_REPO"
node tools/sync_kit.mjs --check

cargo build --offline -p metaviewer-core
rustup run 1.92.0 cargo fmt --all --check
cargo clippy --offline --all-targets -- -D warnings
cargo test --offline

go -C daemon-adapter vet ./...
go -C daemon-adapter test -race -count=1 ./...
# output to CARGO_TARGET_DIR (or /tmp); do not leave the binary inside the checkout
# (it would show up as untracked `daemon-adapter/mv-daemon-adapter`).
go -C daemon-adapter build -o "${CARGO_TARGET_DIR:-/tmp}/mv-daemon-adapter" ./cmd/mv-daemon-adapter

cd ui
npm ci
cd ..
# Electron 44.9.2: `npm ci` does NOT download the Electron binary
# (electron@44.9.2 ships no postinstall script). Run the repo's
# checksum-verifying installer from the repository root, after `npm ci` and
# BEFORE `npm test`, `npm run smoke` and scripts/bootstrap.sh. It needs network
# access (or a pre-filled ~/.cache/electron); it clears ELECTRON_* overrides
# itself, fetches electron-v44.9.2-linux-arm64.zip (aarch64) or
# electron-v44.9.2-linux-x64.zip (x86_64) from
# https://github.com/electron/electron/releases/download/v44.9.2/,
# verifies it against the checksums shipped in the electron npm package and
# populates ~/.cache/electron/ and the package's dist/ directory.
node .github/workflows/install_electron.cjs
cd ui
xvfb-run -a npm test
npm run check
npm run build
npm run smoke
cd ..
```

The UI tests need `ELECTRON_OVERRIDE_DIST_PATH` set to the installed Electron package's `dist/` directory under `ui/` (created by the installer above) and a display; the block above exports that override and runs `npm test` headless under `xvfb-run -a`, which needs the `xvfb` and `xauth` host packages (see Ubuntu packages). Without the override or the display, two render tests fail.

After the first (online) install has filled and verified the npm cache, later installs repeat offline from that cache alone:

```bash
cd ui
npm ci --offline
cd ..
```

### Build the Release Package Tarball (`scripts/bootstrap.sh`)

Answers: bootstrap, package tarball, external output

Set the external output and dependency paths before running the packaging script.

`scripts/bootstrap.sh` validates `ui/test/nesting.test.js` and invokes `ui/tools/package.js` (also mapped to `npm run package` in `ui/package.json`) [CITED: `scripts/bootstrap.sh`, `ui/package.json`]. It requires:

- `MV_PKG_OUT`: an absolute path to an external output directory outside the repository that does not already contain `MetaViewer-linux-<arch>` or `MetaViewer-linux-<arch>.sha256` [CITED: `scripts/bootstrap.sh`, `ui/tools/package.js`].
- `CAPSULE_UI_KIT_REPO`: path to the local `capsule-ui-kit` checkout matching `ui/kit.lock.json` [CITED: `scripts/bootstrap.sh`, `ui/kit.lock.json`].
- `CARGO_TARGET_DIR`: an absolute directory path for the Cargo release build [CITED: `ui/tools/package.js`].
- `ELECTRON_OVERRIDE_DIST_PATH` or `MV_ELECTRON_ZIP_DIR`: local Electron `44.9.2` distribution directory or zip cache containing `electron-v44.9.2-linux-<arch>.zip` [CITED: `scripts/bootstrap.sh`, `ui/tools/package.js`].

```bash
export MV_PKG_OUT=/path/to/external-pkg-out
export CAPSULE_UI_KIT_REPO=/path/to/capsule-ui-kit
export ELECTRON_OVERRIDE_DIST_PATH=/path/to/electron-dist
export CARGO_TARGET_DIR=/path/to/cargo-target

bash scripts/bootstrap.sh
```

### Run the Offline Gate (`tools/gate.sh`)

Answers: offline gate, verification commands, tests

Run the offline gate after preparing the toolchains and dependency caches.

`tools/gate.sh` defines the local verification legs (`manifests`, `laws`, `contracts`, `unit`, `agents`, `js`, `rust`, `go`, `ui`, `ui-smoke`, `perf`) inside a private `0700` environment (`TMPDIR`, `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `XDG_DATA_HOME`, `XDG_RUNTIME_DIR`; setting `MV_GATE_PERF_LIVE=1` additionally enables the live Electron RSS probe in the `perf` leg) [CITED: `tools/gate.sh`, `docs/TESTING.md`]:

```bash
export CAPSULE_UI_KIT_REPO=/path/to/capsule-ui-kit
export ELECTRON_OVERRIDE_DIST_PATH=/path/to/electron-dist
export CARGO_TARGET_DIR=/path/to/cargo-target

bash tools/gate.sh
bash tools/gate.sh --leg manifests
bash tools/gate.sh --self-test
```

You can also run the standalone standard-library checkers directly [CITED: `README.md`, `tools/gate.sh`]:

```bash
python3 tools/check_laws.py
python3 tools/check_laws.py --version
python3 tools/check_contracts.py
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s agents/tests -v
```

### What Hosted CI Proves on `arm64` and `x64`

Answers: CI architectures, package tests, verification limits

The workflows define build and verification jobs for each architecture; their presence is not a passing run receipt.

Checked on a clean clone on Linux aarch64 (DGX Spark, Ubuntu 24.04) by literal execution of this guide under an 8 GB cap, on a pre-provisioned host (the audit ran without `sudo`, `kernel.apparmor_restrict_unprivileged_userns` was already `0`, and `docker-ce` was already installed), so it covers the build, tests, package and launch — not fresh-host provisioning. On Ubuntu 24.04 x86_64 the same steps are expected; broader hosted CI jobs were green at `a32876e`, but the literal clean-host Quickstart and desktop launch remain unverified pending a green hosted run. Do not treat the x86_64 path as verified.

Hosted CI runs on both `ubuntu-24.04` (`x64` / `x86_64`) and `ubuntu-24.04-arm` (`arm64` / `aarch64`) inside an unprivileged offline network namespace (`.github/workflows/offline.sh`) after priming toolchains and caches [CITED: `.github/workflows/ci.yml`, `.github/workflows/package.yml`]:

- `.github/workflows/ci.yml` runs `ci-policy`, `laws-contracts`, `router`, and per-architecture matrix jobs (`rust`, `go`, `python`, `js`, `e2e`, `package`), plus `novac` and the `ci-required` aggregator, which rebuilds and verifies independent per-architecture package bytes via `python3 tests/ci/test_package_identity.py --build` and `python3 tests/ci/test_package_identity.py --distribution` [CITED: `.github/workflows/ci.yml`, `tests/ci/test_package_identity.py`].
- `.github/workflows/package.yml` runs `bash scripts/bootstrap.sh`, `node ui/tools/package.js --verify-install`, and `node ui/tools/package.js --smoke` on both `x64` and `arm64` [CITED: `.github/workflows/package.yml`].

## 4. Optional Pinned Components and Resolution (`deps.lock`)

Answers: deps.lock, external components, OpenSuperficies path

`deps.lock` records the source repository, kind, version and Git commit for each runtime component. The vendored digests identify the exact source snapshots under `components/`. [CITED: `deps.lock`, `tools/gate.sh`]

| Component | Kind | Repository | Version | Pinned Commit (`deps.lock`) | Runtime Environment Variable |
| --- | --- | --- | --- | --- | --- |
| `vision-engine` | `python_package` | `oguirado/vision-engine` | `v0.2.3-rc9` [CITED: `deps.lock`] | `c3ed7108e8c3bca7ee6537b0d44e5ed65a125518` [CITED: `deps.lock`] | `VQA_VE_ROOT` [CITED: `agents/metaviewer_agents/perception/deps_lock.py`] |
| `wender-agent` | `python_package` | `oguirado/wender-agent` | `v0.3.7-rc1` [CITED: `deps.lock`] | `a5d7cb79c8023cb3d991d66becba04385d52cd91` [CITED: `deps.lock`] | `MV_WENDER_ROOT` [CITED: `agents/metaviewer_agents/perception/deps_lock.py`] |
| `opensuperficies` | `go_binary` | `oguirado/OpenSuperficies` | `os-cu-w9-mv1` [CITED: `deps.lock`] | `3cb86d752f38457b6730eefd235d4da4c4039721` [CITED: `deps.lock`] | `MV_SRF_BIN_DIR` [CITED: `daemon-adapter/internal/daemon/environment.go`] |

Use the commit column for a checkout override and the vendored digest for the
shipped source snapshot. The judge kit supplies compiled evaluation components
subject to [the evaluation notice](../NOTICE-EVALUATION.md). If a required local
checkout or matching compiled asset is unavailable, report that prerequisite as absent.

The vendored Vision Engine and Wender Agent directories reproduce the full
upstream Git trees of the commits above. The SHA-256 pins cover the packaged
source paths, modes and bytes.

| Component | Upstream Git tree | Vendored SHA-256 [CITED: `deps.lock`] |
| --- | --- | --- |
| `vision-engine` | `f746c665c3e049ee8a79c3e7ab6f753b5ac5d18f` | `9484c98e62bf442d3e73998523097f838c7d1f3e13251b06a761668b98ef5b9d` |
| `wender-agent` | `af64808c2276904e3e85575326bce9b74c08ffbb` | `bd2470f2870ccaa0eb5b4108cf1a4212d335d43fc47eee007478c4a806c2b357` |

### Python Agent Component Resolution (`agents/metaviewer_agents/perception/deps_lock.py`)

Answers: Python dependency resolution, pinned checkout

The Python resolver checks local component provenance against `deps.lock` before import.

`resolve_locked_component(name, *, lock_path=None)` in `agents/metaviewer_agents/perception/deps_lock.py` resolves `vision-engine` (`VQA_VE_ROOT`) and `wender-agent` (`MV_WENDER_ROOT`) against `deps.lock` before importing either package [CITED: `agents/metaviewer_agents/perception/deps_lock.py`]:

1. **Git checkout mode**: if `<root>/.git` exists, it runs `git -c core.fsmonitor=false -C <root>` in a scrubbed environment (`HOME=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`) to verify that `HEAD` equals the 40-character commit in `deps.lock` and that `git status --porcelain --untracked-files=no` is empty [CITED: `agents/metaviewer_agents/perception/deps_lock.py`].
2. **Vendored mode**: with the environment variable unset, the resolver uses the configured path under `components/` and verifies its `vendored_tree_sha256`.
3. **Wheel / venv / `.dist-info` mode**: if `<root>/.git` is absent, it locates the single `<distribution>-*.dist-info/direct_url.json` (under `<root>`, `<root>/lib/python*/site-packages`, or `<root>/Lib/site-packages`) and verifies PEP 610 Git provenance (`vcs_info.vcs == "git"` and `vcs_info.commit_id` matching `deps.lock`) [CITED: `agents/metaviewer_agents/perception/deps_lock.py`].
4. **Fail-closed errors**: invalid paths, ambiguous metadata, dirty tracked trees, or mismatched commits or digests raise `DependencyLockError` with code `unavailable`, `commit_mismatch`, `dirty_tree`, or `bad_lockfile` [CITED: `agents/metaviewer_agents/perception/deps_lock.py`].

### OpenSuperficies Resolution (`MV_SRF_BIN_DIR`)

Answers: surface runtime, MV_SRF_BIN_DIR

Point `MV_SRF_BIN_DIR` at the matching local surface binaries.

The Go daemon adapter (`daemon-adapter/internal/daemon/environment.go`) and packaged launcher (`ui/tools/package.js`) resolve the capsule CLIs (`srf-identity-surface` and `srf-holdings-capsule`) from `MV_SRF_BIN_DIR` [CITED: `daemon-adapter/internal/daemon/environment.go`, `docs/ARCHITECTURE.md`, `ui/tools/package.js`]:

- When running the packaged app (`./metaviewer`), setting `MV_SRF_BIN_DIR` enables automatic supervision of `resources/bin/mv-daemon-adapter`; omitting it starts `metaviewer-core` in a core-only degraded state [CITED: `ui/tools/package.js`].
- When running `mv-daemon-adapter` directly from a source build, `MV_SRF_BIN_DIR`, `MV_SRF_STATE_DIR` (existing or newly created `0700` directory owned by current UID), `SRF_IDENTITY_STORE_ROOT`, `SRF_PROXY_REGISTRY`, and `XDG_RUNTIME_DIR` must all be absolute paths, paired with `MV_SESSION_ID`, `MV_CORE_INSTANCE`, `MV_DAEMON_INSTANCE`, and either `MV_SRF_PROFILES` or `MV_SRF_LIVE_PROFILE` + `MV_SRF_LIVE_RAM_ROOT` [CITED: `daemon-adapter/internal/daemon/environment.go`, `docs/USER_GUIDE.md`].

## 5. RAM-First Data Policy and XDG Locations

Answers: where is data stored, XDG paths, recordings location

Capture uses RAM; persistent settings, journals and explicit exports use the
separate locations below.

### RAM-First Capture and Recording Export

Answers: capture RAM, recording export

Capture accumulates in RAM; exporting a sealed recording requires an admitted destination.

Frame transport and surface recording use RAM [CITED: `docs/ARCHITECTURE.md`, `core/src/record/capture/export.rs`, `ui/electron/captureBridge.js`]:

- **Live capsule frame buffers (`/dev/shm`)**: the adapter frame publisher requires a `/dev/shm` (`tmpfs`) RAM root owned by the current UID, writes immutable `0600` frame files with `O_NOFOLLOW`/`O_EXCL`, and verifies the SHA-256 digest before publishing `frame_ref/v0.2` (`daemon-adapter/internal/frames/publisher.go`, `core/src/serve/mod.rs`, `ui/electron/frameReader.js`). Up to `64 MiB` per frame and 16 surfaces are supported; frame file paths never cross Electron IPC to the renderer [CITED: `docs/ARCHITECTURE.md`, `daemon-adapter/internal/daemon/environment.go`].
- **In-memory screenshots and AI recordings (`metaviewer.capture`)**: per-tile screenshots and recordings (`idle` → `starting` → `recording` → `stopping` → `sealed`) accumulate in RAM (`core/src/record/capture/export.rs`, `ui/electron/captureBridge.js`). No disk access occurs before RAM validation [CITED: `core/src/record/capture/export.rs`].
- **Explicit disk export (`MV_RECORDING_DESTINATION`)**: recordings reach disk only when a recording is `sealed` and the operator has set `MV_RECORDING_DESTINATION` to an absolute directory path outside the source repository (`ui/electron/authorityWire.js`, `core/src/record/capture/export.rs`). Export writes a deterministic `ustar` archive (`frames/00000000.png` ..., mode `0600`, zeroed timestamps/owners, capped at `16 MiB`, `4096` frames, and `4096` pixels per axis) via an exclusive temporary file and no-clobber link after the core journals the export receipt [CITED: `core/src/record/capture/export.rs`, `ui/electron/captureBridge.js`].

### XDG Storage Layout

Answers: XDG directories, settings path, session journal

Settings, session state and sockets use separate user directories.

| Purpose | Environment Variable | Default / Fallback Path | Permissions & Rules |
| --- | --- | --- | --- |
| UI settings | `XDG_CONFIG_HOME` | `$XDG_CONFIG_HOME/metaviewer/settings.json` (fallback `$HOME/.config/metaviewer/settings.json`) | Directory mode `0700`, file mode `0600`, max `262144` bytes (`WIRE_MAX_BYTES`), closed `{scheme, density, wallFps, recordingFps}` JSON (`mv-light` / `mv-dark`, `compact` / `comfortable`; defaults `mv-dark`, `compact`, `30`, `3` [CITED: `ui/electron/authorityWire.js`]), atomic temp write + `fsync` + rename (`ui/electron/authorityWire.js`). |
| Session journals & state | `XDG_STATE_HOME` | `$XDG_STATE_HOME/metaviewer/sessions/<session_id>/journal.jsonl` (fallback `$HOME/.local/state/metaviewer/...`) | Directory mode `0700`; hash-chained append-only JSONL journal (`core/src/journal/mod.rs`, `docs/USER_GUIDE.md`). |
| Runtime IPC socket | `XDG_RUNTIME_DIR` | `$XDG_RUNTIME_DIR/metaviewer/core.sock` | Directory mode `0700`, socket mode `0600`, `SO_PEERCRED` UID check (`docs/ARCHITECTURE.md`). |
| Packaged retail runtime | `TMPDIR` (via `os.tmpdir()`) | `<tmpdir>/mv-pkg-<random>/` | Created mode `0700` on packaged `./metaviewer` startup to isolate `XDG_RUNTIME_DIR` and session `XDG_STATE_HOME`; removed automatically when the app exits. Settings use the admitted persistent `$XDG_CONFIG_HOME` or `$HOME/.config`; only if neither is usable does configuration fall back into the private runtime (`ui/tools/package.js`). |

## 6. Uninstall

Answers: uninstall, remove MetaViewer

A manually extracted app bundle has no system-wide installer. The judge
installer can additionally install host packages, an AppArmor profile and the
Open egress firewall service; deleting the app does not undo those changes
[CITED: `scripts/judge/metaviewer-judge.sh`]. Stop the app and its capsules before
removing files. Preserve any identity data or recordings you want to keep.

For a manual tarball installation, substitute your actual installation paths.
The following commands permanently delete that bundle and the listed user state;
they do not remove the judge home, browser identity store, exported recordings or
shared firewall service:

```bash
rm -rf /path/to/install-root/MetaViewer-linux-arm64 \
       /path/to/MetaViewer-linux-arm64.sha256 \
       /path/to/MetaViewer-linux-arm64.tar

rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/metaviewer" \
       "${XDG_STATE_HOME:-$HOME/.local/state}/metaviewer" \
       "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/metaviewer"
```

If you built from source, also remove your external `MV_PKG_OUT` and `CARGO_TARGET_DIR` directories, any exported capture archives under `MV_RECORDING_DESTINATION`, and the repository checkout.

## 7. Troubleshooting Gate and Package Failures

Answers: PKG error codes, gate failed, smoke failed

Match the exact diagnostic to its source and repair that prerequisite before
repeating the failed command. Judge-launcher codes have a separate
[troubleshooting table](JUDGE_TROUBLESHOOTING.md#kit-install-and-run).

### Packaging, `--verify-install`, and `--smoke` Error Codes (`ui/tools/package.js`)

Answers: PKG error codes, package verification failures

Use the exact package error to identify the failed check, then repair its stated prerequisite.

| Error Code / Message | Cause and Resolution |
| --- | --- |
| `PKG_ARCH_UNSUPPORTED` | Target or host architecture is not `arm64` or `x64`. Run on Linux `arm64` (`aarch64`) or `x64` (`x86_64`) [CITED: `ui/tools/package.js`]. |
| `PKG_ARCH_MISMATCH: <binary>` | `metaviewer`, `metaviewer-core`, or `mv-daemon-adapter` is not a 64-bit little-endian ELF executable or its ELF machine field does not match the target architecture (`183` for `arm64`, `62` for `x64`). Rebuild with the native toolchain for the target architecture [CITED: `ui/tools/package.js`]. |
| `PKG_BINARY_MISSING: <binary>` | One of `metaviewer`, `resources/bin/metaviewer-core`, or `resources/bin/mv-daemon-adapter` is missing, is a symlink, or lacks executable permissions (`0o111`) [CITED: `ui/tools/package.js`]. |
| `PKG_MANIFEST_INVALID` | `<package>.sha256` has a malformed line, relative path traversal (`.` or `..`), backslash, or duplicate file entry [CITED: `ui/tools/package.js`]. |
| `PKG_MANIFEST_MISMATCH: <file>` | A file in `MetaViewer-linux-<arch>/` has been modified or an extra unlisted file was added after packaging. Re-extract from the clean `.tar` archive [CITED: `ui/tools/package.js`]. |
| `PKG_MANIFEST_MISSING` | One or more files listed in `<package>.sha256` are absent from `MetaViewer-linux-<arch>/` [CITED: `ui/tools/package.js`]. |
| `PKG_ALIAS_FORBIDDEN` / `PKG_ENTRY_INVALID` | A symlink or special file (FIFO/socket/device) exists inside `MetaViewer-linux-<arch>/`. Only regular files and directories are admitted [CITED: `ui/tools/package.js`]. |
| `PKG_FONT_FORBIDDEN: <name>` | A font file (`.woff`, `.woff2`, `.ttf`, `.otf`, `.ttc`, `.eot`, `.pfa`, `.pfb`, or font magic header) was found in the package tree or `resources/app.asar`. Bundled fonts are forbidden by policy [CITED: `ui/tools/package.js`]. |
| `PKG_ELECTRON_PIN` | `ELECTRON_OVERRIDE_DIST_PATH/version` is not `44.9.2`. Point `ELECTRON_OVERRIDE_DIST_PATH` to an Electron `44.9.2` distribution [CITED: `ui/tools/package.js`]. |
| `PKG_ELECTRON_CHECKSUM` | `MV_ELECTRON_ZIP_DIR/electron-v44.9.2-linux-<arch>.zip` does not match the installed Electron package's `checksums.json` [CITED: `ui/tools/package.js`]. |
| `PKG_CARGO_TARGET_REQUIRED` | `CARGO_TARGET_DIR` is unset or relative when running `ui/tools/package.js`. Export an absolute `CARGO_TARGET_DIR` [CITED: `ui/tools/package.js`]. |
| `PKG_REVISION_INVALID` | `git rev-parse HEAD` did not return a 40-character lowercase hex SHA [CITED: `ui/tools/package.js`]. |
| `PKG_CORE_START_FAILED` | Packaged `resources/bin/metaviewer-core` exited early or did not bind `metaviewer/core.sock` within 10 seconds [CITED: `ui/tools/package.js`]. |
| `PKG_ADAPTER_START_FAILED` | `MV_SRF_BIN_DIR` was set during `MV_PACKAGE_SMOKE=1`, but the supervised adapter did not reach `availability: 'live'` with `handshakeSeen: true` [CITED: `ui/tools/package.js`]. |
| `PKG_SMOKE_MARKER_MISSING` | Clean-install smoke under `xvfb-run` did not emit `METAVIEWER_MAIN_SMOKE_OK` on stdout [CITED: `ui/tools/package.js`]. |
| `PKG_SMOKE_ADAPTER_RECEIPT_MISSING` / `PKG_SMOKE_ADAPTER_PID_INVALID` / `PKG_SMOKE_ADAPTER_HANDSHAKE_MISSING` / `PKG_SMOKE_ADAPTER_ENV_MISMATCH` / `PKG_SMOKE_ADAPTER_NOT_REAPED` / `PKG_SMOKE_ADAPTER_STILL_ALIVE` | Clean-install smoke adapter supervision or SIGTERM reaping check failed [CITED: `ui/tools/package.js`]. |
| `PKG_ARCHIVE_ALIAS` / `PKG_ARCHIVE_INVALID` | The `.tar` archive contains symlinks/non-regular entries or paths outside `MetaViewer-linux-<arch>/` and `MetaViewer-linux-<arch>.sha256` [CITED: `ui/tools/package.js`]. |
| `PKG_SOURCE_ACCESS` | During `--smoke`, `strace` observed the packaged executable accessing paths inside the source repository checkout [CITED: `ui/tools/package.js`]. |
| `PKG_RETAIL_REFUSAL_MISSING` | Packaged binary failed to reject forbidden retail debug flags (`--remote-debugging-port=9222`) with `RETAIL_FLAG` [CITED: `ui/tools/package.js`]. |
| `RETAIL_ENV: retail launch refused` (exit `1`) | A forbidden build/test environment variable is still exported (any `PYTHON*`, `ELECTRON_*`, `NODE_*`, `LD_*`, `DYLD_*`, plus `BASH_ENV`, `ENV`, `GCONV_PATH`, `HOSTALIASES`, `ZDOTDIR`). Launch from a shell where the build variables were never exported, or rebuild a minimal environment with `env -i` plus only the display variables (see the clean-launch section above) [CITED: `ui/electron/coreLauncher.js`]. |

### Gate (`tools/gate.sh`), Kit Sync, Settings, and Dependency Resolver Errors

Answers: gate failures, kit sync, settings errors

Match the gate diagnostic to its source and correct the named path or pin.

| Error Code / Diagnostic | Source | Cause and Resolution |
| --- | --- | --- |
| `kit absent` / `Kit repository/commit mismatch` / `Kit metadata/pin/hash mismatch` | `tools/sync_kit.mjs`, `tools/gate.sh` (`js` leg) | Set `CAPSULE_UI_KIT_REPO` (or `MV_KIT_CHECKOUT`) to a clean Git checkout of `capsule-ui-kit` at commit `aaada9dedc177b096e8b4764959e258e76c1ef02` (`v0.2.1`) and run `node tools/sync_kit.mjs "$CAPSULE_UI_KIT_REPO"` [CITED: `tools/sync_kit.mjs`, `ui/kit.lock.json`]. |
| `ui: Node >=24 required` | `tools/gate.sh` (`ui` leg), `ui/tools/package.js` | Ensure `node --version` on `PATH` (or `NODE`) is major version `24` or newer [CITED: `tools/gate.sh`, `ui/tools/package.js`]. |
| `rust: pinned formatter unavailable` / `rust: clippy toolchain unavailable` | `tools/gate.sh` (`rust` leg) | Install the pinned Rust formatter (`rustup toolchain install 1.92.0 --profile minimal --component rustfmt`) and Rust `1.97.0` with `clippy` (`rustup toolchain install 1.97.0 --profile minimal --component clippy`) [CITED: `tools/gate.sh`, `.github/workflows/ci.yml`]. |
| `ui-smoke: no executable local Electron; set ELECTRON_OVERRIDE_DIST_PATH or install its local binary` | `tools/gate.sh` (`ui-smoke` leg) | Export `ELECTRON_OVERRIDE_DIST_PATH` pointing to a directory containing an executable `electron` `44.9.2` binary [CITED: `tools/gate.sh`]. |
| `ui-smoke: no display harness: missing xvfb-run` | `tools/gate.sh` (`ui-smoke` leg) | Install `xvfb-run` on `PATH` before running `ui-smoke` or package `--smoke` [CITED: `tools/gate.sh`]. |
| `DependencyLockError` (`unavailable`, `commit_mismatch`, `dirty_tree`, `bad_lockfile`) | `agents/metaviewer_agents/perception/deps_lock.py` | Set `VQA_VE_ROOT` (`vision-engine` at `c3ed7108e8c3bca7ee6537b0d44e5ed65a125518`) and `MV_WENDER_ROOT` (`wender-agent` at `a5d7cb79c8023cb3d991d66becba04385d52cd91`) to clean checkouts or PEP 610 wheels matching `deps.lock` [CITED: `agents/metaviewer_agents/perception/deps_lock.py`, `deps.lock`]. |
| `CONFIG_PATH` / `SETTINGS_DIRECTORY` / `SETTINGS_FILE` / `SETTINGS_IN_REPO` / `SETTINGS_DESTINATION` | `ui/electron/authorityWire.js` | `XDG_CONFIG_HOME` and `MV_RECORDING_DESTINATION` must be absolute paths outside the repository, with `$XDG_CONFIG_HOME/metaviewer` owned by the current UID at mode `0700` and `settings.json` at mode `0600` [CITED: `ui/electron/authorityWire.js`]. |
| `DESTINATION_UNSET` / `NOT_SEALED` / `DESTINATION_UNAVAILABLE` / `DESTINATION_EXISTS` / `LIMIT` / `CAPTURE_UNAVAILABLE` | `ui/electron/captureBridge.js`, `core/src/record/capture/export.rs` | Recording export requires a `sealed` recording, `MV_RECORDING_DESTINATION` set to an existing writable directory outside the repository, and an archive size within `16 MiB` (`4096` frames max) [CITED: `ui/electron/captureBridge.js`, `core/src/record/capture/export.rs`]. |

## Capsule network

Answers: capsule network, proxy, egress, srf-idnet

The installer chooses Open only when its required browser image and firewall
are available. Otherwise it configures the legacy network, whose initial policy
grants no public destinations. Run `doctor --capsules` after installation and
read the reported network mode; a visible browser tile does not prove internet
access [CITED: `scripts/judge/metaviewer-judge.sh`, `scripts/judge/preflight.sh`].

| Mode | Public contract | Requirement |
| --- | --- | --- |
| Open | Intended for public internet with host and LAN access blocked | Compatible runtime, Open browser image and installed firewall witness |
| Legacy | Starts with an empty proxy policy; no public destinations granted | Shared proxy and the matching local network |
| Dedicated proxy | Uses an exact-domain allowlist for the selected browser identity | Runtime advertises proxied support and supplies the proxy binary |

These are different network paths. A reported Open evaluation does not certify
a legacy installation. For image and firewall recovery, follow
[the judge network instructions](JUDGE_QUICKSTART.md#capsule-network-tier-t2-only).

At application startup, `discoverAdapterNetModes` probes the deployed
`srf-identity-surface capabilities` reply. Only validated modes enter the
adapter's environment; parent declarations cannot grant them. Missing or
malformed replies retain legacy behavior [CITED: `ui/electron/coreLauncher.js`].
The public adapter appends `--net open` or the proxied arguments only for a
supported mode; native setup failure becomes `NET_OPEN_PREREQ`. The adapter does
not establish private runtime behavior by itself
[CITED: `daemon-adapter/internal/capsule/egress_policy.go`].

The **Network** action writes the selected identity's next-start record under
`$MV_SRF_STATE_DIR/egress/<profile_id>.json`. It does not change a running capsule.
An allowlisted record has this shape:

```json
{"schema":"metaviewer.capsule_egress/v1","mode":"allowlisted","domains":["example.com","docs.example.com"]}
```

The public validator requires private, user-owned files and exact lowercase
ASCII hostnames; wildcard, IP, URL and local-name entries are refused. The
allowlist limit is `256` entries [CITED: `daemon-adapter/internal/capsule/egress.go`].
Invalid records never fall back to open. After saving, restart that capsule;
its start witness must match the current record before an agent can use it
[CITED: `daemon-adapter/internal/capsule/egress_started.go`].

### Concurrent identities and RAM admission

Answers: several capsules, RAM admission refused, concurrent identities

The judge launcher supplies a browser profile pool; memory admission still gates
each capsule. The default active slots are `judge`, `mv-live-2`, `mv-live-3` and
`mv-live-4`, with distinct displays. `MV_SRF_PROFILES` can supply an explicit
profile map; every profile must name an existing private RAM root and have its
own display [CITED: `scripts/judge/metaviewer-judge.sh`]. Keep that map consistent
for doctor, run and stop. The normal judge path requires no hand-written map.

A map uses the exact `capsule.Profile` JSON fields (`Kind`, `NativeKind`, `RAMRoot`,
`Display`, `Width`, `Height`, `text_input`):

```json
{
  "mv-live-1": {
    "Kind": "browser", "NativeKind": "browser",
    "RAMRoot": "/dev/shm/vqa-ramws/opensuperficies/os-cu-0",
    "Display": ":100", "Width": 1280, "Height": 900, "text_input": "paste"
  },
  "mv-live-2": {
    "Kind": "browser", "NativeKind": "browser",
    "RAMRoot": "/dev/shm/vqa-ramws/opensuperficies/os-cu-0",
    "Display": ":101", "Width": 1280, "Height": 900, "text_input": "paste"
  },
  "mv-live-3": {
    "Kind": "browser", "NativeKind": "browser",
    "RAMRoot": "/dev/shm/vqa-ramws/opensuperficies/os-cu-0",
    "Display": ":102", "Width": 1280, "Height": 900, "text_input": "paste"
  },
  "mv-live-4": {
    "Kind": "browser", "NativeKind": "browser",
    "RAMRoot": "/dev/shm/vqa-ramws/opensuperficies/os-cu-0",
    "Display": ":103", "Width": 1280, "Height": 900, "text_input": "paste"
  }
}
```

Before native creation and after initial capture, the daemon checks available
RAM under a shared user lock. The floor is the smaller of `20 GiB` and
`MemTotal / 4`, with `512 MiB` reserved per incumbent [CITED:
`daemon-adapter/internal/daemon/ram_admission.go`]. Unknown memory data refuses
admission. A failed new allocation does not authorize reclaiming sibling
capsules. The UI also checks its own creation threshold; see
[Hardware](#hardware).

All daemons for the same user must share `MV_RAM_ADMISSION_DIR`, defaulting to
`$XDG_RUNTIME_DIR/metaviewer/ram-admission`. A dead process alone does not prove
that its capsule resources are gone. Inspect candidate stale reservations with
`python3 tools/mv_ram_admission.py reclaim --dry-run`; use `--apply` only after
reviewing its ownership and native-resource evidence. Unavailable or remote
Docker inventories retain reservations. This tool never removes containers
[CITED: `tools/mv_ram_admission.py`].

Use **Identities** to manage account labels and log in inside the capsule. Saved
login history is not proof of current authentication. Use **Network** to edit
that identity's next-start network record; changing it requires a capsule
restart [CITED: `ui/electron/operatorBridge.js`].

A handoff notice pauses agent work. **Take control** grants human control;
**Acknowledge** only persists dismissal of the notice and does not resume an
agent. Release control and begin a fresh observed task when ready
[CITED: `ui/electron/operatorBridge.js`, `ui/src/handoff/HandoffNotice.vue`].

## Automation entry, demo authoring, and private MemoryWeb home

Answers: automation, mw_run, MemoryWeb home

Configure `MV_MW_HOME` as an absolute private site-data directory, or use the
checkout's gitignored `memoryweb/` default. Home admission requires an owner-only
`0700` home directory [CITED: `agents/metaviewer_agents/mw_home.py`],
refuses symlinks and browser profile material, and requires Git exclusion.
Keep `SRF_IDENTITY_STORE_ROOT` outside the repository and this home. Existing
unsafe homes are refused rather than repaired. Check with:

```sh
python3 tools/mw_home_check.py --repo .
```

The home stores sites and workflows, not browser sessions. `MV_MEMORYWEB_REPO`
selects the existing MemoryWeb authoring checkout for demo prompt generation and
site validation; it is distinct from the private home. No dependency download is
performed by that flow. Configure the native paths described under **Identities**.
Packaged demo operations additionally require `MV_OPERATOR_REPO` pointing to an
operator-owned MetaViewer checkout with the host tools and Git admission.
[CITED: `tools/mw_home_check.py`, `tools/mv_demo.py`, `ui/tools/package.js`]

Use **Create automation**, **Run automation**, or **Direct task** in the terminal
controls to prepare instructions for an agent. The Capsule ID chip remains next
to these controls. Add your task to the final `Task: ` line and submit it yourself;
the app never sends Enter. See [AGENT_ENTRY.md](AGENT_ENTRY.md).

The demo recording dialog has no menu entry in this release. Run
`tools/mv_demo.py record`, `prompt` and `check` directly from an operator-owned
checkout; see [demo authoring](AUTOMATE_FROM_DEMO.md) for command arguments.
Record manually through the printed loopback viewer, then seal the evidence.
`prompt` produces the authoring prompt and `check` validates the resulting site
in a temporary checkout copy. Review and explicit workflow execution remain separate.
Log in before recording and demonstrate with dummy data: text events retain only
lengths, but frames can expose field contents. Recordings live under
`$XDG_STATE_HOME/metaviewer/demos/<demo>` (fallback
`$HOME/.local/state/metaviewer/demos/<demo>`), outside the MemoryWeb home.
[CITED: `ui/src/App.vue`, `tools/mv_demo.py`]

On CAPTCHA or bot-check handoff, execution stops and the notice stays until
acknowledged. Take control for any authorized human step. Acknowledge only
persists dismissal; release control and explicitly re-run when ready. There is
no automatic resume or retry [CITED: `ui/src/handoff/HandoffNotice.vue`, `AGENT_ENTRY.md`].
