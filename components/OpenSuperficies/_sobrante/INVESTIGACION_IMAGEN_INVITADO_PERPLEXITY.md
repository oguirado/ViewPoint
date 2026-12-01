# INVESTIGACIÓN ARQUITECTÓNICA: IMAGEN INVITADO MICROVM AARCH64 (PERPLEXITY DEEP RESEARCH)
<!-- destino: OpenSuperficies Next-Gen / Unidad U-24 -->
<!-- fecha: 2026-09-16 -->
<!-- estado: INVESTIGACION_SELLADA -->

The recommended baseline is Linux 6.18.52 LTS, but the kernel configuration, Xpra 3.1.3 flags, filesystem metadata preservation, CPU-feature exposure, and boot timings must all pass target-side gates before becoming normative. In particular, launch QEMU under an X925-only affinity mask from the outset; applying per-vCPU affinity only after -S is not a sufficient big.LITTLE mitigation.

---

## Answers 1–9

### 1. Kernel Source
Use Linux 6.18.52, the latest 6.18 longterm point release available on 2026-09-16. Kernel.org projects both 6.18 and 6.12 through December 2028; I prefer 6.18 because it is the newest maintained LTS and therefore includes newer arm64, KVM, virtio and security fixes. The statement that it is “safest” for this exact GB10 guest is an engineering recommendation, not a fact established by kernel.org, so it still requires a boot/regression test against 6.12.110. [[kernel](https://www.kernel.org/releases.html)] [[kernel](https://www.kernel.org/)]

Pin the full point release, not merely the 6.18 branch:
```bash
KVER=6.18.52
BASE="https://cdn.kernel.org/pub/linux/kernel/v6.x"
curl --fail --location --remote-name "$BASE/linux-$KVER.tar.xz"
curl --fail --location --remote-name "$BASE/linux-$KVER.tar.sign"
curl --fail --location --remote-name "$BASE/sha256sums.asc"
```

Verify the signed checksum manifest and then the tarball:
```bash
GNUPGHOME="$PWD/gnupg"
export GNUPGHOME
install -d -m 0700 "$GNUPGHOME"
# Import the active kernel.org release-signing keys through a separately authenticated channel.
# Do not accept a key based only on keyserver lookup.
gpg --verify sha256sums.asc
grep " linux-$KVER.tar.xz\$" sha256sums.asc > SHA256SUMS.selected
sha256sum --check SHA256SUMS.selected
```

Also verify the detached signature. Kernel release .sign files normally sign the uncompressed tar stream:
```bash
xz --decompress --stdout "linux-$KVER.tar.xz" | gpg --verify "linux-$KVER.tar.sign" -
```

Verification gates:
- Record the complete signing-key fingerprint
- Authenticate that fingerprint independently against kernel.org documentation
- Record sha256sum linux-$KVER.tar.xz
- Keep the tarball, signature, signed checksum manifest and build log together
- Fail closed if either the checksum-manifest signature or tar signature cannot be authenticated

The exact current key fingerprint is deliberately not supplied here because it was not established by the retrieved sources. Treat it as unknown until independently verified.

---

### 2. Minimal Kernel Configuration
QEMU virt describes the platform through a generated FDT, including PSCI CPU enablement, GIC and compatible = "virtio,mmio" transport nodes. virtio-blk-device, virtio-net-device, virtio-serial-device and virtio-rng-device therefore use CONFIG_VIRTIO_MMIO; they do not require PCI. QEMU documents the MMIO device forms separately from PCI, so CONFIG_PCI and CONFIG_VIRTIO_PCI can be omitted for the stated device set. [[wiki.qemu](https://wiki.qemu.org/Documentation/Platforms/ARM)] [[gist.github](https://gist.github.com/paranlee/3bf0f690baede7f9bf371249558348c8)] [[cateee](https://cateee.net/lkddb/web-lkddb/VIRTIO.html)] [[cateee](https://cateee.net/lkddb/web-lkddb/VIRTIO_MMIO.html)]

Important details:
- Use `root=/dev/vda ro rootfstype=ext4 init=/sbin/srf-init`.
- Use `console=hvc0`; `CONFIG_VIRTIO_CONSOLE=y` supplies both the hvc console and general virtio serial ports.
- The kernel creates `/dev/vportNpM`. `/dev/virtio-ports/<name>` is normally a userspace-created symlink based on the port’s sysfs name; the kernel does not guarantee that symlink by itself. A static PID 1 must create it or start a device manager. [[cateee](https://cateee.net/lkddb/web-lkddb/VIRTIO_CONSOLE.html)]
- `CONFIG_SERIAL_EARLYCON` plus PL011 is a diagnostic fallback, not a requirement for the final hvc-only path. QEMU virt has a PL011 UART, so retain it during bring-up even if its chardev is not normally exposed.
- PL031 RTC is not required to reach PID 1. Without a clock-setting mechanism, however, guest wall time may be wrong. Keep it initially and measure whether removing it changes anything.
- `CONFIG_VIRTIO_MMIO_CMDLINE_DEVICES` is unnecessary because discovery is from FDT, not `virtio_mmio.device=` kernel parameters. The command-line facility warns that invalid addresses can crash the machine. [[cateee](https://cateee.net/lkddb/web-lkddb/VIRTIO_MMIO_CMDLINE_DEVICES.html)]
- `CONFIG_FW_CFG_SYSFS=y` exposes blobs under `/sys/firmware/qemu_fw_cfg`; the authoritative entries are under by_key, with a best-effort by_name tree. [[deerpond.whoi](https://deerpond.whoi.edu/dgiaya/linux/-/blob/60cc43fc888428bb2f18f08997432d426a243338/Documentation/ABI/testing/sysfs-firmware-qemu_fw_cfg)] [[mjmwired](https://mjmwired.net/kernel/Documentation/ABI/testing/sysfs-firmware-qemu_fw_cfg)] [[cateee](https://cateee.net/lkddb/web-lkddb/FW_CFG_SYSFS.html)]
- Chromium’s modern sandbox needs user namespaces and seccomp-BPF; upstream describes these as separate sandbox layers. [[chromium.googlesource](https://chromium.googlesource.com/chromium/src/+/refs/tags/112.0.5590.0/docs/linux/sandboxing.md)] [[chromium.googlesource](https://chromium.googlesource.com/chromium/src/+show/refs/tags/112.0.5590.0/docs/linux/sandboxing.md)]
- Starting from `allnoconfig` is possible but brittle because selectable and automatically derived symbols vary between kernel lines. The fragment below must be merged, resolved through `olddefconfig`, and audited against the final `.config`; the fragment alone is not proof that every requested symbol survived dependency resolution.

---

### 3. Rootless-Host Kernel Build
A normal Docker container is sufficient; compiling `Image` needs no host root and no privileged container. On an aarch64 host, use a native arm64 build container and omit `CROSS_COMPILE`.

Reproducibility variables:
```bash
export SOURCE_DATE_EPOCH=1764460800 # Replace with a documented source timestamp.
export KBUILD_BUILD_TIMESTAMP="@$SOURCE_DATE_EPOCH"
export KBUILD_BUILD_USER=opensuperficies
export KBUILD_BUILD_HOST=builder
export KBUILD_BUILD_VERSION=1
export TZ=UTC LC_ALL=C LANG=C
```

Do not copy the example epoch without establishing its provenance. A reproducible `SOURCE_DATE_EPOCH` should derive from the pinned source or packaging revision, not the current invocation time. [[reproducible-builds](https://reproducible-builds.org/specs/source-date-epoch/)] [[reproducible-builds](https://reproducible-builds.org/docs/source-date-epoch/)]

Run:
```bash
make ARCH=arm64 O=out allnoconfig
scripts/kconfig/merge_config.sh -m -r -O out out/.config guest.fragment
make ARCH=arm64 O=out olddefconfig
make ARCH=arm64 O=out -j10 Image
```

Then audit:
```bash
test -s out/arch/arm64/boot/Image
grep -E "^(CONFIG_(ARCH_VIRT|ARM_GIC_V3|ARM_ARCH_TIMER|ARM_PSCI_FW|VIRTIO_MMIO|VIRTIO_BLK|VIRTIO_NET|VIRTIO_CONSOLE|HW_RANDOM_VIRTIO|FW_CFG_SYSFS|EXT4_FS|DEVTMPFS|DEVTMPFS_MOUNT|USER_NS|PID_NS|NET_NS|SECCOMP|SECCOMP_FILTER)=y)$" out/.config
```

A -j10 build-time estimate is unknown and must be measured on the GB10. Build time is not a guest boot-time input and should not be guessed.

---

### 4. Building Raw ext4 Without Host Root
The best baseline is `mke2fs -d` with a tar stream, using e2fsprogs 1.47.1 or later built with libarchive support. Version 1.47.1 added tar input and `SOURCE_DATE_EPOCH` support; `-d -` reads a tar archive from standard input. [[reproducible-builds](https://reproducible-builds.org/docs/system-images/)] [[man.archlinux](https://man.archlinux.org/man/mke2fs.8)] [[launchpad](https://launchpad.net/ubuntu/+source/e2fsprogs/1.47.1-1ubuntu1)]

| Method | Ownership and modes | Capabilities/xattrs | Device nodes | Assessment |
|---|---|---|---|---|
| **Root-owned directory inside an ordinary Docker container, then mke2fs -d DIR** | Can retain numeric UID/GID, setuid and setgid if extraction is performed as container root | Potentially retain them, but both extraction and mke2fs behavior must be tested | Container root normally has enough capability to create nodes unless runtime policy blocks it | Good diagnostic method; more staging state |
| **mke2fs -d rootfs.tar or -d -** | Tar stores numeric ownership and modes; recent libarchive-backed mke2fs can consume it | Do not assume security.capability survives Docker export plus libarchive import | Archive may represent device entries, but import support must be tested | Preferred minimal/rootless-host path |
| **Rootless umoci/Buildah/FUSE extraction** | UID mapping may transform ownership | Tool- and storage-driver-dependent | Often restricted | Useful only after metadata validation |
| **Mounted loop image** | Normally preserves everything | Yes when copied correctly | Yes | Requires privileges or a userspace filesystem; unnecessary here |

OCI layers are specified to carry UID, GID, mode, link targets and, where supported, xattrs. Docker’s documentation does not establish that `docker export` preserves every xattr through a merged-container export, so capabilities must be considered unknown until tested. Linux file capabilities are stored as xattrs, and GNU tar requires explicit xattr handling when creating and extracting archives. [[docs.docker](https://docs.docker.com/reference/cli/docker/container/export.md)] [[gnu](https://www.gnu.org/software/tar/manual/html_node/Extended-File-Attributes.html)] [[fzakaria](https://fzakaria.com/2025/09/09/bazel-knowledge-smuggling-capabilities-through-a-tarball)] [[github](https://github.com/opencontainers/image-spec/blob/main/layer.md)]

Recommended pipeline:
```bash
cid="$(docker create opensuperficies-bookworm:PINNED)"
trap "docker rm -f "$cid" >/dev/null 2>&1 || true" EXIT
docker export "$cid" > rootfs.export.tar
docker rm "$cid"
trap - EXIT

export SOURCE_DATE_EPOCH=PINNED_EPOCH
UUID=7cb1163f-4f6f-4ff4-a01c-1f01983af245
HASH_SEED=2ed227a6-ae24-45f6-872a-af3f871d986b
truncate -s 8G rootfs.ext4
mke2fs -q -F -t ext4 -b 4096   -L srf-root   -U "$UUID"   -E "hash_seed=$HASH_SEED,lazy_itable_init=0,lazy_journal_init=0"   -O "^has_journal"   -d rootfs.export.tar   rootfs.ext4
```

The UUID, hash seed and image size are examples and must become project constants. Disabling the journal is reasonable for an immutable root and removes journal replay from startup, but its operational suitability must be tested under your shutdown/failure model.

For bit reproducibility:
- Use e2fsprogs 1.47.1 or newer
- Pin the e2fsprogs container by image digest
- Set `SOURCE_DATE_EPOCH`
- Fix UUID, hash seed, label, block size, feature set and image size
- Disable lazy inode-table and journal initialization
- Normalize source mtimes and archive order before mke2fs
- Compare complete image SHA-256 across two clean builds

The raw `docker export` stream may contain source timestamps and noncanonical ordering. For deterministic input, extract and repack inside a pinned builder container:
```bash
mkdir /stage
tar --numeric-owner --same-permissions   --xattrs --xattrs-include="*"   -xf /in/rootfs.export.tar -C /stage
tar --sort=name   --numeric-owner   --xattrs --xattrs-include="*"   --mtime="@$SOURCE_DATE_EPOCH" --clamp-mtime   --pax-option="exthdr.name=%d/PaxHeaders/%f,delete=atime,delete=ctime"   -cf /out/rootfs.normalized.tar -C /stage .
```

GNU tar requires `--xattrs` to record extended attributes and normally needs `--xattrs-include=*` to restore non-`user.*` namespaces. [[gnu](https://www.gnu.org/software/tar/manual/html_node/Extended-File-Attributes.html)] [[wiki.archlinux](https://wiki.archlinux.org/title/Extended_attributes)]

Metadata gate:
```bash
# In the source container:
getcap -r / 2>/dev/null | sort > /out/source.capabilities
find / -xdev -printf "%U:%G %m %y %p
" | sort > /out/source.metadata

# After filesystem creation, inspect without mounting:
debugfs -R "stat /path/to/chrome-sandbox" rootfs.ext4
debugfs -R "ea_list /path/to/capability-bearing-file" rootfs.ext4
```

Because devtmpfs overlays `/dev`, static device nodes from the container image are not needed for normal runtime. Their preservation should not block this design.

---

### 5. Static Go PID 1
Build the init as:
```bash
CGO_ENABLED=0 GOOS=linux GOARCH=arm64   go build -trimpath -buildvcs=false   -ldflags="-s -w -buildid="   -tags="netgo osusergo"   -o srf-init ./cmd/srf-init
```

Recommended initialization order:
1. Immediately open the virtio control port and emit `PID1`.
2. Set a fixed umask and sanitize the environment.
3. Set hostname with `sethostname`.
4. Ensure `/proc`, `/sys`, `/dev`, `/dev/pts`, `/dev/shm`, `/run` and `/tmp` exist.
5. Check whether devtmpfs is already mounted before mounting it; `CONFIG_DEVTMPFS_MOUNT` may have mounted it before init.
6. Mount proc on `/proc`.
7. Mount sysfs read-only or remount it read-only after reading required discovery data.
8. Mount devtmpfs on `/dev` only if absent.
9. Mount devpts on `/dev/pts` with `newinstance,ptmxmode=0666,mode=0620`; ensure `/dev/ptmx -> pts/ptmx`.
10. Mount tmpfs on `/dev/shm`, `/run`, `/tmp`, and writable application state such as `/home/browser`.
11. Create `/run/user/UID` owned by the non-root GUI user with mode 0700.
12. Discover virtio ports through sysfs and create `/dev/virtio-ports/<name>` symlinks.
13. Configure `lo` and `eth0`.
14. Read fw_cfg.
15. Drop privileges for Xvfb, Openbox, Xpra and Chromium.
16. Supervise children and reap every exited child.
17. On shutdown, terminate process groups, wait with a deadline, send SIGKILL if necessary, `syncfs`, unmount writable tmpfs filesystems if desired, and invoke `reboot(LINUX_REBOOT_CMD_POWER_OFF)`.

For networking, QEMU user mode defaults to guest `10.0.2.15/24`, gateway `10.0.2.2`, and DNS `10.0.2.3`. `restrict=on` prevents guest traffic from reaching the host or outside network except for explicit forwarding rules. [[documentation.suse](https://documentation.suse.com/sles/15-SP7/html/SLES-all/cha-qemu-running.html)] [[qemu](https://www.qemu.org/docs/master/system/devices/net.html)] [[qemu](https://www.qemu.org/docs/master/system/qemu-manpage.html)] [[wiki.qemu](https://wiki.qemu.org/Documentation/Networking)]

Equivalent setup:
```bash
ip link set lo up
ip link set eth0 up
ip addr add 10.0.2.15/24 dev eth0
ip route add default via 10.0.2.2 dev eth0
```

A default route is not required for the inbound host-forward alone. Omitting it gives additional defense against accidental egress; nevertheless, `restrict=on` must remain the enforcement boundary. If software assumes a default route, install it and rely on QEMU’s restriction.

Read the fw_cfg blob at:
`/sys/firmware/qemu_fw_cfg/by_name/opt/srf/cap/raw`

Fall back to enumerating `by_key/*/name` and reading the matching raw file because construction of `by_name` is explicitly best effort. [[deerpond.whoi](https://deerpond.whoi.edu/dgiaya/linux/-/blob/60cc43fc888428bb2f18f08997432d426a243338/Documentation/ABI/testing/sysfs-firmware-qemu_fw_cfg)] [[mjmwired](https://mjmwired.net/kernel/Documentation/ABI/testing/sysfs-firmware-qemu_fw_cfg)]

PID 1 pitfalls:
- Install handlers explicitly for `SIGTERM`, `SIGINT`, `SIGHUP` and `SIGCHLD`; Linux gives PID 1 special signal treatment. [[man.archlinux](https://man.archlinux.org/man/kill.2)] [[lwn](https://lwn.net/Articles/533540/)]
- Call `wait4(-1, ..., WNOHANG, ...)` repeatedly until no exited child remains; unreaped children become zombies and consume process-table entries. [[man7](https://man7.org/linux/man-pages/man2/wait.2.html)]
- Start each service in a separate process group and signal the group, not only its leader.
- Do not use `cmd.Run()` concurrently with a separate global `wait4(-1)` reaper without coordinating ownership of child exit statuses.
- Lock OS threads only if code depends on per-thread namespaces or credentials. Go runtime thread migration otherwise invalidates such assumptions.
- Perform UID/GID changes in the child before exec, using `SysProcAttr.Credential`; do not globally mutate process credentials in the multithreaded Go runtime.
- Keep PID 1 alive until final poweroff; if it exits, the kernel panics or terminates the remaining PID namespace depending on context.

---

### 6. Xpra 3.1.x
Start Xvfb and Openbox independently:
```bash
Xvfb :99 -screen 0 1264x1024x24 -nolisten tcp -noreset &
DISPLAY=:99 openbox --config-file /etc/xdg/openbox/rc.xml &
```

Candidate Xpra 3.1.3 command:
```bash
export DISPLAY=:99
export XDG_RUNTIME_DIR=/run/user/1000
xpra start :99   --use-display=yes   --bind-tcp=0.0.0.0:14500   --html=on   --daemon=no   --start-via-proxy=no   --systemd-run=no   --socket-dir=/run/user/1000/xpra   --pulseaudio=no   --speaker=off   --microphone=off   --clipboard=no   --printing=no   --file-transfer=no   --mdns=no   --notifications=no   --dbus-launch=no   --dbus-proxy=no   --dbus-control=no   --readonly=yes
```

`--use-display` explicitly tells Xpra to use an existing display rather than launching its own X server. `--html=on` serves the HTML5 client on configured sockets, and `--readonly=yes` suppresses keyboard and pointer input. [[manpages.ubuntu](https://manpages.ubuntu.com/manpages/xenial/man1/xpra.1.html)] [[manpages.ubuntu](https://manpages.ubuntu.com/manpages/focal/en/man1/xpra.1.html)] [[github](https://github.com/Xpra-org/xpra/blob/master/docs/Usage/README.md)] [[manpages](https://manpages.org/xpra)]

Xpra documents that `--dbus-launch=no` disables creation of a D-Bus session and that some optional features then become unavailable. With notifications, printing and D-Bus forwarding disabled, a D-Bus session should not be logically required, but successful startup on the exact Debian/Xpra 3.1.3 image must be tested. [[xpra](https://xpra.org/manual)] [[manpages.debian](https://manpages.debian.org/bookworm/xpra/xpra.1.en.html)]

`/run/user` itself is not an intrinsic Xpra protocol requirement. A writable, correctly owned socket/runtime directory is required by many packaged configurations, so creating `/run/user/1000` is the cleanest arrangement.

Switching modes while keeping Xvfb, Openbox and applications alive:
```bash
xpra stop :99 || true
# Read-only restart
xpra start :99 --use-display=yes ... --readonly=yes
# Interactive restart
xpra start :99 --use-display=yes ... --readonly=no
```

Do not run `xpra stop :99` until testing confirms it leaves the externally started Xvfb alive. Otherwise terminate only the recorded Xpra process and restart it with `--use-display=yes`.

Version gate:
```bash
xpra --version
xpra start --help > xpra-3.1.3-help.txt
grep -E -- "--(use-display|bind-tcp|html|readonly|systemd-run|start-via-proxy|dbus-launch)" xpra-3.1.3-help.txt
```

Every proposed option must be checked against that output. Option spelling changed across Xpra generations; unsupported options must not be silently discarded.

---

### 7. Chromium Without a GPU
Run Chromium as a dedicated non-root user. Chromium’s user-namespace sandbox is intended for unprivileged processes, with seccomp-BPF as an additional layer. Running Chromium as root commonly requires `--no-sandbox`, which defeats critical security protections and should not be the production design. [[chromium.googlesource](https://chromium.googlesource.com/chromium/src/+/refs/tags/112.0.5590.0/docs/linux/sandboxing.md)] [[chromium.googlesource](https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md)]

Preferred software-GL candidate:
```bash
chromium   --user-data-dir=/run/chromium-profile   --use-gl=angle   --use-angle=swiftshader   --disable-background-networking   --disable-component-update   --disable-sync   --no-first-run   --disable-breakpad   about:blank
```

Current Chromium documentation identifies:
`--use-gl=angle --use-angle=swiftshader`
as the supported SwANGLE/SwiftShader selection. `swiftshader-webgl` now requires `--enable-unsafe-swiftshader` and weakens WebGL security, so do not enable that fallback unless needed and explicitly accepted. [[chromium.googlesource](https://chromium.googlesource.com/chromium/src.git/+/refs/heads/main/docs/gpu/swiftshader.md)]

Alternative for workloads that do not require WebGL:
```bash
chromium   --user-data-dir=/run/chromium-profile   --disable-gpu   --disable-background-networking   --disable-component-update   --disable-sync   --no-first-run   about:blank
```

Do not combine `--disable-gpu` with a SwiftShader experiment and then assume SwiftShader was exercised. Validate the active backend through `chrome://gpu`, Chromium logs or an automated WebGL renderer probe.

Mount `/dev/shm` as tmpfs with an explicit size. The required size is workload-dependent and must be measured; avoid `--disable-dev-shm-usage` unless necessary because it changes Chromium to less desirable backing storage.

Sandbox kernel requirements represented in the fragment include:
- `CONFIG_NAMESPACES`
- `CONFIG_USER_NS`
- `CONFIG_PID_NS`
- `CONFIG_NET_NS`
- `CONFIG_IPC_NS`
- `CONFIG_UTS_NS`
- `CONFIG_SECCOMP`
- `CONFIG_SECCOMP_FILTER`
- `CONFIG_BPF`
- `CONFIG_BPF_SYSCALL`

Before launching Chromium:
```bash
test "$(id -u)" -ne 0
test -e /proc/self/ns/user
test -e /proc/self/ns/pid
test -e /proc/self/ns/net
grep -E "Seccomp|NoNewPrivs" /proc/self/status
df -h /dev/shm
```

A child of PID 1 may create its own user/PID/network namespaces; the fact that its ancestor is PID 1 does not disable the mechanism. The unsafe case is executing the Chromium browser process itself as UID 0 in the initial guest namespaces.

---

### 8. Boot-Time Measurement
Use a socket-backed control port:
```bash
-chardev socket,id=ctl,path="$RUNDIR/control.sock",server=on,wait=off -device virtserialport,chardev=ctl,name=opensuperficies.control
```

On the host:
1. Capture `CLOCK_MONOTONIC_RAW` immediately before `execve(QEMU)`.
2. Connect to `control.sock`.
3. Timestamp every complete message when received.
4. Have PID 1 emit `PID1` immediately after opening the named port.
5. Have PID 1 start an HTTP readiness probe against `127.0.0.1:14500`.
6. Require an actual HTTP response and, preferably, a recognizable Xpra HTML path before emitting `XPRA_READY`.
7. Emit `SHUTDOWN_BEGIN` and `POWER_OFF` around the shutdown sequence.

Suggested protocol:
```text
SRF1 PID1 guest_boottime_ns=...
SRF1 NET_READY guest_boottime_ns=...
SRF1 XVFB_READY guest_boottime_ns=...
SRF1 XPRA_READY guest_boottime_ns=...
SRF1 SHUTDOWN_BEGIN guest_boottime_ns=...
```

Use host receive timestamps for VMM-to-event latency. Guest `CLOCK_BOOTTIME` values are useful for internal phase durations but do not share an epoch with host monotonic time unless an offset is explicitly established.

Example host launcher logic:
```bash
t0="$(python3 -c 'import time; print(time.monotonic_ns())')"
taskset -c "$X925_CPUSET" qemu-system-aarch64 ... &
qpid=$!
socat - UNIX-CONNECT:"$RUNDIR/control.sock" | while IFS= read -r line; do
  now="$(python3 -c 'import time; print(time.monotonic_ns())')"
  printf '%s %s
' "$now" "$line"
done
```

A realistic cold-boot figure for this GB10/Xpra image is unknown. No sourced benchmark matches this kernel, filesystem, QEMU 8.2, Xpra 3.1.3 and rootfs combination. Report at least median, p95, minimum and maximum over clean repeated starts, and distinguish page-cache-cold from merely process-cold runs.

---

### 9. QEMU/KVM and big.LITTLE
A documented arm64 failure involved QEMU/KVM reading cluster-dependent cache information while QEMU moved between unlike cores during vCPU initialization. On affected systems, guest secondary CPUs failed PSCI startup with -22; constraining the whole QEMU process to one core class with `taskset` prevented reproduction. [[gitlab](https://gitlab.com/qemu-project/qemu/-/issues/1595)]

Therefore, this sequence is insufficient as the only protection:
`QEMU starts unrestricted → -S → discover TIDs → pin vCPU threads`

`-S` prevents guest execution but is not evidence that all host feature probing and KVM vCPU initialization were deferred. Use:
```bash
taskset -c "$X925_CPUSET"   qemu-system-aarch64 -S -machine virt-8.2,accel=kvm ...
```

Then query vCPU thread IDs over QMP and narrow each vCPU thread to its assigned X925 core before `cont`. Keep the main QEMU/emulator thread restricted to the X925 set as well.

The original cache-normalization work fabricated guest cache configuration from sanitized host values, and later kernels contain substantial heterogeneous-CPU handling. Nevertheless, no retrieved source validates the exact Cortex-X925/Cortex-A725 combination under Ubuntu’s 6.17.0-1018-nvidia kernel. Status on the target is therefore unknown and requires stress testing. [[lwn](https://lwn.net/Articles/660529/)] [[lore.kernel](https://lore.kernel.org/lkml/20230112023852.42012-1-akihiko.odaki@daynix.com/T/)]

For SVE:
- `-cpu host` exposes host CPU features under KVM by default.
- QEMU permits optional features to be disabled if the selected CPU type supports the property.
- `sve=off` disables all SVE vector lengths.
- On newer QEMU, disabling SVE does not automatically disable SME; `sve=off,sme=off` may be required. [[qemu](https://www.qemu.org/docs/master/system/arm/cpu-features.html)]
- QEMU 8.2 may not expose sme or all properties described by newer documentation. Do not assume support.

Probe the installed binary:
```bash
qemu-system-aarch64 -machine virt-8.2,accel=kvm -cpu help
qemu-system-aarch64 -machine virt-8.2,accel=kvm -cpu host,help
```

Also run QMP `query-cpu-model-expansion` for host; QEMU documents that command as the way to discover available properties. [[qemu](https://www.qemu.org/docs/master/system/arm/cpu-features.html)]

Recommendation:
- Baseline A: `-cpu host,pmu=off`
- Test B: `-cpu host,pmu=off,sve=off`
- Test C: `-cpu host,pmu=off,sve=off,sme=off` only if QEMU 8.2 accepts it

Do not disable SVE merely because the host is heterogeneous. First compare the X925 and A725 host feature/vector-length exposure and determine what KVM sanitizes. If all vCPU and QEMU initialization work is restricted to X925 cores and SVE passes repeated stress tests, retaining SVE may benefit Chromium software rendering and compression. The correct choice is target-measured, not inferable from MIDR alone.

---

## Kernel Fragment
```kconfig
CONFIG_64BIT=y
CONFIG_ARM64=y
CONFIG_MMU=y
CONFIG_SMP=y
CONFIG_ARCH_VIRT=y
CONFIG_OF=y
CONFIG_OF_EARLY_FLATTREE=y
CONFIG_OF_FLATTREE=y
CONFIG_IRQ_DOMAIN=y
CONFIG_IRQCHIP=y
CONFIG_ARM_GIC=y
CONFIG_ARM_GIC_V3=y
CONFIG_ARM_ARCH_TIMER=y
CONFIG_ARM_PSCI_FW=y
CONFIG_PRINTK=y
CONFIG_EARLY_PRINTK=y
CONFIG_SERIAL_EARLYCON=y
CONFIG_TTY=y
CONFIG_UNIX98_PTYS=y
CONFIG_DEVTMPFS=y
CONFIG_DEVTMPFS_MOUNT=y
CONFIG_SERIAL_AMBA_PL011=y
CONFIG_SERIAL_AMBA_PL011_CONSOLE=y
CONFIG_BLOCK=y
CONFIG_BLK_DEV=y
CONFIG_VIRTIO=y
CONFIG_VIRTIO_MMIO=y
CONFIG_VIRTIO_BLK=y
CONFIG_VIRTIO_NET=y
CONFIG_VIRTIO_CONSOLE=y
CONFIG_HVC_DRIVER=y
CONFIG_HW_RANDOM=y
CONFIG_HW_RANDOM_VIRTIO=y
CONFIG_FW_CFG_SYSFS=y
CONFIG_NET=y
CONFIG_UNIX=y
CONFIG_PACKET=y
CONFIG_INET=y
CONFIG_NETDEVICES=y
CONFIG_EXT4_FS=y
CONFIG_JBD2=y
CONFIG_CRC16=y
CONFIG_FS_POSIX_ACL=y
CONFIG_PROC_FS=y
CONFIG_SYSFS=y
CONFIG_TMPFS=y
CONFIG_TMPFS_POSIX_ACL=y
CONFIG_TMPFS_XATTR=y
CONFIG_BINFMT_ELF=y
CONFIG_COREDUMP=y
CONFIG_FUTEX=y
CONFIG_EPOLL=y
CONFIG_EVENTFD=y
CONFIG_SIGNALFD=y
CONFIG_TIMERFD=y
CONFIG_INOTIFY_USER=y
CONFIG_FANOTIFY=y
CONFIG_FHANDLE=y
CONFIG_SYSVIPC=y
CONFIG_POSIX_MQUEUE=y
CONFIG_KEYS=y
CONFIG_NAMESPACES=y
CONFIG_UTS_NS=y
CONFIG_IPC_NS=y
CONFIG_USER_NS=y
CONFIG_PID_NS=y
CONFIG_NET_NS=y
CONFIG_CGROUPS=y
CONFIG_BPF=y
CONFIG_BPF_SYSCALL=y
CONFIG_SECCOMP=y
CONFIG_SECCOMP_FILTER=y
CONFIG_RTC_CLASS=y
CONFIG_RTC_DRV_PL031=y
CONFIG_CRYPTO=y
CONFIG_CRYPTO_SHA256=y
CONFIG_CRYPTO_CRC32C=y
# CONFIG_MODULES is not set
# CONFIG_BLK_DEV_INITRD is not set
# CONFIG_PCI is not set
# CONFIG_VIRTIO_PCI is not set
# CONFIG_VIRTIO_MMIO_CMDLINE_DEVICES is not set
# CONFIG_ACPI is not set
# CONFIG_EFI is not set
# CONFIG_IPV6 is not set
# CONFIG_WIRELESS is not set
# CONFIG_WLAN is not set
# CONFIG_BT is not set
# CONFIG_SOUND is not set
# CONFIG_DRM is not set
# CONFIG_USB_SUPPORT is not set
# CONFIG_SCSI is not set
# CONFIG_ATA is not set
# CONFIG_MD is not set
# CONFIG_NFS_FS is not set
# CONFIG_9P_FS is not set
# CONFIG_OVERLAY_FS is not set
```

Configuration caveats:
- `CONFIG_EARLY_PRINTK` may no longer be selectable or may be architecture-dependent in 6.18; `merge_config.sh -r` must expose that. `CONFIG_SERIAL_EARLYCON` is the relevant modern facility.
- Some lines are selected automatically rather than directly selectable.
- `CONFIG_CGROUPS`, `CONFIG_FANOTIFY`, `CONFIG_KEYS`, `CONFIG_POSIX_MQUEUE` and `CONFIG_PACKET` are compatibility choices, not proven hard Chromium requirements.
- `CONFIG_JBD2` remains a dependency of ext4 even if the image is created without a journal.
- If Xpra, Chromium or Python fails with missing kernel functionality, capture the failing syscall with strace rather than adding broad subsystems speculatively.
- The final `.config`, not this fragment, is the artifact that must be sealed.

---

## Build Outline

```bash
#!/bin/sh
set -eu

KVER=6.18.52
KERNEL_SHA256=PIN_AFTER_VERIFICATION
SOURCE_DATE_EPOCH=PIN_FROM_AUTHENTICATED_SOURCE
BUILD_IMAGE="debian:PIN_BY_DIGEST"
ROOTFS_IMAGE="opensuperficies-bookworm:PIN_BY_DIGEST"

export SOURCE_DATE_EPOCH
export TZ=UTC LC_ALL=C LANG=C

mkdir -p artifacts kernel-work

# HOST: fetch and authenticate.
BASE="https://cdn.kernel.org/pub/linux/kernel/v6.x"
curl -fLO "$BASE/linux-$KVER.tar.xz"
curl -fLO "$BASE/linux-$KVER.tar.sign"
curl -fLO "$BASE/sha256sums.asc"

# VERIFY ON TARGET: authenticate kernel signing-key fingerprints.
gpg --verify sha256sums.asc
grep " linux-$KVER.tar.xz\$" sha256sums.asc | sha256sum -c -
xz -dc "linux-$KVER.tar.xz" | gpg --verify "linux-$KVER.tar.sign" -
actual="$(sha256sum "linux-$KVER.tar.xz" | cut -d" " -f1)"
test "$actual" = "$KERNEL_SHA256"

tar -C kernel-work -xf "linux-$KVER.tar.xz"
cp guest.fragment kernel-work/linux-"$KVER"/

# CONTAINER: kernel build; no --privileged.
docker run --rm   -e SOURCE_DATE_EPOCH   -e KBUILD_BUILD_TIMESTAMP="@$SOURCE_DATE_EPOCH"   -e KBUILD_BUILD_USER=opensuperficies   -e KBUILD_BUILD_HOST=builder   -e KBUILD_BUILD_VERSION=1   -e TZ=UTC -e LC_ALL=C -e LANG=C   -v "$PWD/kernel-work/linux-$KVER:/src"   -v "$PWD/artifacts:/artifacts"   "$BUILD_IMAGE" sh -exc '
    apt-get update
    apt-get install -y --no-install-recommends       build-essential bc bison flex libssl-dev libelf-dev
    cd /src
    make ARCH=arm64 O=out allnoconfig
    scripts/kconfig/merge_config.sh -m -r -O out       out/.config guest.fragment
    make ARCH=arm64 O=out olddefconfig
    make ARCH=arm64 O=out -j10 Image
    test -s out/arch/arm64/boot/Image
    cp out/arch/arm64/boot/Image /artifacts/Image
    cp out/.config /artifacts/kernel.config
'

# HOST: build static PID 1 and derived rootfs image.
docker build   --build-arg SOURCE_DATE_EPOCH="$SOURCE_DATE_EPOCH"   --tag opensuperficies-guest-staging:local   -f Dockerfile.guest .
cid="$(docker create opensuperficies-guest-staging:local)"
docker export "$cid" > artifacts/rootfs.export.tar
docker rm "$cid"

# CONTAINER: normalize archive and create ext4.
# VERIFY ON TARGET: builder must provide e2fsprogs >=1.47.1 and
# mke2fs compiled with libarchive.
docker run --rm   -e SOURCE_DATE_EPOCH   -v "$PWD/artifacts:/io"   "$BUILD_IMAGE" sh -exc '
    e2fsck_ver="$(mke2fs -V 2>&1 | head -1)"
    printf "%s
" "$e2fsck_ver"
    mkdir /stage
    tar --numeric-owner --same-permissions       --xattrs --xattrs-include="*"       -xf /io/rootfs.export.tar -C /stage
    tar --sort=name --numeric-owner       --xattrs --xattrs-include="*"       --mtime="@$SOURCE_DATE_EPOCH" --clamp-mtime       --pax-option="exthdr.name=%d/PaxHeaders/%f,delete=atime,delete=ctime"       -cf /io/rootfs.normalized.tar -C /stage .
    truncate -s 8G /io/rootfs.ext4
    mke2fs -q -F -t ext4 -b 4096       -L srf-root       -U 7cb1163f-4f6f-4ff4-a01c-1f01983af245       -E hash_seed=2ed227a6-ae24-45f6-872a-af3f871d986b,lazy_itable_init=0,lazy_journal_init=0       -O "^has_journal"       -d /io/rootfs.normalized.tar       /io/rootfs.ext4
'

sha256sum   artifacts/Image   artifacts/kernel.config   artifacts/rootfs.normalized.tar   artifacts/rootfs.ext4   > artifacts/SHA256SUMS

# VERIFY ON TARGET:
# 1. Rebuild twice and compare SHA256SUMS.
# 2. Audit capabilities, UID/GID, setuid bits and selected xattrs.
# 3. Boot with QEMU under an X925-only initial taskset.
# 4. Confirm /dev/vda, hvc0, all virtio ports, rng and fw_cfg.
# 5. Run Chromium sandbox diagnostics as non-root.
# 6. Execute repeated boot, shutdown and vCPU stress tests.
```

---

## Claim Ledger

| Claim | Source | Confidence |
|---|---|---|
| 6.18 is longterm and projected through December 2028 | Kernel.org release table [[kernel](https://www.kernel.org/releases.html)] | High |
| 6.18.52 was the current 6.18 point release on 2026-09-16 | Kernel.org release listing [[kernel](https://www.kernel.org/)] | High |
| 6.18 is safer than 6.12 for this exact guest | Engineering inference; no target benchmark | Medium |
| Virtio *-device devices use MMIO and do not require PCI | QEMU ARM documentation and virtio Kconfig data [[wiki.qemu](https://wiki.qemu.org/Documentation/Platforms/ARM)] [[cateee](https://cateee.net/lkddb/web-lkddb/VIRTIO.html)] [[cateee](https://cateee.net/lkddb/web-lkddb/VIRTIO_MMIO.html)] | High |
| QEMU virt describes virtio-mmio through FDT | QEMU-generated FDT evidence [[gist.github](https://gist.github.com/paranlee/3bf0f690baede7f9bf371249558348c8)] | High |
| CONFIG_VIRTIO_CONSOLE supports general virtio serial ports | Kernel configuration documentation [[cateee](https://cateee.net/lkddb/web-lkddb/VIRTIO_CONSOLE.html)] | High |
| /dev/virtio-ports/<name> requires userspace naming logic | Kernel configuration documentation [[cateee](https://cateee.net/lkddb/web-lkddb/VIRTIO_CONSOLE.html)] | High |
| fw_cfg blobs are available under qemu_fw_cfg/by_key with best-effort by_name | Kernel ABI documentation [[deerpond.whoi](https://deerpond.whoi.edu/dgiaya/linux/-/blob/60cc43fc888428bb2f18f08997432d426a243338/Documentation/ABI/testing/sysfs-firmware-qemu_fw_cfg)] [[mjmwired](https://mjmwired.net/kernel/Documentation/ABI/testing/sysfs-firmware-qemu_fw_cfg)] | High |
| Chromium uses user namespaces and seccomp-BPF as sandbox layers | Chromium documentation [[chromium.googlesource](https://chromium.googlesource.com/chromium/src/+/refs/tags/112.0.5590.0/docs/linux/sandboxing.md)] [[chromium.googlesource](https://chromium.googlesource.com/chromium/src/+show/refs/tags/112.0.5590.0/docs/linux/sandboxing.md)] | High |
| Chromium will safely sandbox while running as UID 0 | Not established; production design should run it non-root | Low |
| SwiftShader can be selected with --use-gl=angle --use-angle=swiftshader | Chromium documentation [[chromium.googlesource](https://chromium.googlesource.com/chromium/src.git/+/refs/heads/main/docs/gpu/swiftshader.md)] | High |
| Xpra can use an existing X display through --use-display | Xpra manuals [[manpages.ubuntu](https://manpages.ubuntu.com/manpages/xenial/man1/xpra.1.html)] [[manpages.debian](https://manpages.debian.org/wheezy/xpra/xpra.1)] | High |
| The complete proposed Xpra command is accepted by 3.1.3 | Must be checked against xpra start --help in the image | Medium |
| Xpra needs no D-Bus when optional integrations are disabled | Consistent with --dbus-launch=no, but exact package startup must be tested [[xpra](https://xpra.org/manual)] | Medium |
| Xpra requires /run/user | Not universally required; a writable runtime/socket directory is required | Low |
| QEMU user-net defaults to 10.0.2.15, gateway 10.0.2.2 | QEMU documentation [[qemu](https://www.qemu.org/docs/master/system/devices/net.html)] | High |
| restrict=on blocks host/outside connectivity except explicit forwarding | QEMU manual [[qemu](https://www.qemu.org/docs/master/system/qemu-manpage.html)] [[wiki.qemu](https://wiki.qemu.org/Documentation/Networking)] | High |
| PID 1 must explicitly handle signals and reap children | Linux manual pages [[man.archlinux](https://man.archlinux.org/man/kill.2)] [[man7](https://man7.org/linux/man-pages/man2/wait.2.html)] | High |
| e2fsprogs 1.47.1 adds tar input and SOURCE_DATE_EPOCH support | e2fsprogs changelog and reproducible-build documentation [[reproducible-builds](https://reproducible-builds.org/docs/system-images/)] [[launchpad](https://launchpad.net/ubuntu/+source/e2fsprogs/1.47.1-1ubuntu1)] | High |
| docker export preserves every capability xattr | Not established by Docker documentation; test required | Low |
| Fixed UUID, hash seed, timestamps and lazy-init settings can support reproducible ext images | mke2fs and reproducible-build documentation [[reproducible-builds](https://reproducible-builds.org/docs/system-images/)] [[man.archlinux](https://man.archlinux.org/man/mke2fs.8)] | High |
| The resulting image is bit-identical without a two-build comparison | Unproven | Low |
| Pinning QEMU to one core class prevents the documented cache-init failure | QEMU issue reproduction [[gitlab](https://gitlab.com/qemu-project/qemu/-/issues/1595)] | High for affected systems |
| Per-vCPU pinning after -S is enough | Not established and should not be assumed | Low |
| The historical big.LITTLE issue still affects kernel 6.17 on GB10 | Unknown; target test required | Low |
| sve=off disables SVE vector lengths | QEMU CPU-feature documentation [[qemu](https://www.qemu.org/docs/master/system/arm/cpu-features.html)] | High |
| QEMU 8.2 accepts sme=off with this host CPU | Unknown; query installed QEMU | Low |
| Cold boot to Xpra-ready takes a particular number of milliseconds | Unknown; measure on target | Low |
