"""Boot the desk guest in a private Firecracker microVM and drive the VPD1 bridge.

The engine and kernel are the accepted F2-BOOT (R7) artifacts, checked
against the same CELL_IMAGE pins as fc_boot_tier1. The initrd is rebuilt from
desk_init.c with the R7 deterministic newc builder. This is a private guest
qualification: no Tools grant, custody or release receipt is produced, and
none is claimed.
"""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fc_desk_client as client  # noqa: E402

KIT = HERE.parent
HEADLESS = KIT.parent / "internal/headless"
MIN_AVAILABLE = 25 << 30
SHM_CEILING_PERCENT = 60
SCOPE_MEMORY = (str(6 << 30), str(8 << 30))
STARTUP, STOP = 20.0, 15.0
MARKER, SECOND, AFTER = "ATALAYA FIRECRACKER", "F2-3A DESK OK", " AFTER"


class LiveRefusal(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise LiveRefusal(message)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cell_image():
    """Read the accepted R7 pins from fc_boot_tier1 without importing the owner."""
    source = (HEADLESS / "fc_boot_tier1.py").read_text()
    block = re.search(r"CELL_IMAGE = \{(.*?)\n\}", source, re.S)
    require(block is not None, "R7 CELL_IMAGE pins are ABSENT")
    pins = dict(re.findall(r'"([a-z_0-9]+)": "([0-9a-f]{64}|[a-z0-9-]+)"', block[1]))
    require({"runtime_sha256", "kernel_sha256"} <= pins.keys(), "R7 engine or kernel pin is ABSENT")
    return pins


def meminfo_available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise LiveRefusal("MemAvailable is ABSENT")


def preflight():
    require(not {"DISPLAY", "WAYLAND_DISPLAY"} & os.environ.keys(), "DISPLAY and WAYLAND_DISPLAY must be unset")
    require(meminfo_available() >= MIN_AVAILABLE, "Host MemAvailable is below 25 GiB")
    shm = os.statvfs("/dev/shm")
    require((shm.f_blocks - shm.f_bavail) * 100 <= shm.f_blocks * SHM_CEILING_PERCENT, "/dev/shm is above 60%")
    group = [line[3:] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::")]
    require(len(group) == 1, "Unified cgroup membership is ABSENT")
    leaf = Path("/sys/fs/cgroup") / group[0].lstrip("/")
    require(leaf.name.endswith(".scope") and (leaf / "memory.high").read_text().strip() == SCOPE_MEMORY[0]
            and (leaf / "memory.max").read_text().strip() == SCOPE_MEMORY[1],
            "Run inside systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G")


def pinned(path, expected):
    with open(path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW)) as stream:
        data = stream.read((128 << 20) + 1)
    require(len(data) <= 128 << 20 and hashlib.sha256(data).hexdigest() == expected, f"{path.name} pin differs")
    return data


def build_guest(build):
    source = HERE / "desk_init.c"
    outputs = []
    for name in ("fc-desk-init", "fc-desk-init-repeat"):
        target = build / name
        subprocess.run(["aarch64-linux-gnu-gcc", "-std=c17", "-Os", "-Wall", "-Wextra", "-Werror", "-static",
                        "-no-pie", "-Wl,--build-id=none", "-s", str(source), "-o", str(target)],
                       check=True, stdin=subprocess.DEVNULL, timeout=120)
        outputs.append(target.read_bytes())
    require(outputs[0] == outputs[1], "The desk guest build is not reproducible")
    return outputs[0]


def private_file(path, data, mode):
    with open(path, "xb", opener=lambda p, f: os.open(p, f, mode)) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def scope_processes(unit):
    """PIDs whose cgroup is the boot's transient scope."""
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if f"/{unit}" in (entry / "cgroup").read_text():
                found.append(int(entry.name))
        except OSError:
            continue
    return found


def unit_state(unit):
    result = subprocess.run(["systemctl", "--user", "show", unit, "-p", "ActiveState", "--value"],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False)
    return result.stdout.strip()


def expect_refusal(code, action):
    try:
        action()
    except client.Refused as refusal:
        require(refusal.code == code, f"Expected {code}, observed {refusal.code}")
        return refusal.reply
    raise LiveRefusal(f"Expected refusal {code} was not observed")


def drive(bridge, frames, events):
    hello = bridge.greet()
    events.append({"step": "hello", "reply": hello})

    def capture(step):
        frame = bridge.frame()
        text = client.read_text(frame)
        frames.append((step, frame, text))
        return frame, text

    first, text = capture("initial")
    require(text == [], "The initial editor is not empty")
    receipts = [bridge.input("p-focus", "focus")]
    receipts.append(bridge.input("p-marker", "text", MARKER))
    typed, text = capture("after-marker")
    require(typed.sha256 != first.sha256 and text == [MARKER], "Typed marker is not visible in the frame")
    receipts += [bridge.input("p-return", "keys", "Return"), bridge.input("p-second", "text", SECOND),
                 bridge.input("p-save", "keys", "ctrl+s")]
    saved, text = capture("after-save")
    require(text == [MARKER, SECOND], "Second line is not visible after Return")
    document = bridge.document()
    require(document is not None and document[1] == f"{MARKER}\n{SECOND}".encode(), "Saved note.txt differs")

    replay = bridge.input("p-marker", "text", MARKER)
    require(replay == receipts[1], "Replay of an applied proposal returned a different receipt")
    conflict = expect_refusal("REQUEST_ID_CONFLICT", lambda: bridge.input("p-marker", "text", "OTHER"))
    stale = expect_refusal("DESK_REPLACED", lambda: bridge.input("p-stale", "text", "X", incarnation="0" * 32))
    control = bridge.control("human")
    revoked = expect_refusal("CONTROL_REVOKED", lambda: bridge.input("p-human", "text", "REJECTED"))
    held, text = capture("human-control")
    require(text == [MARKER, SECOND], "Input landed during human control")
    restored = bridge.control("agent")
    receipts += [bridge.input("p-end", "keys", "End"), bridge.input("p-after", "text", AFTER),
                 bridge.input("p-save-2", "keys", "ctrl+s")]
    final, text = capture("restored")
    require(text == [MARKER, SECOND + AFTER], "Restored input is not visible")
    final_document = bridge.document()
    require(final_document[1] == f"{MARKER}\n{SECOND}{AFTER}".encode(), "Restored note.txt differs")
    events.append({"step": "inputs", "receipts": receipts, "replay_equal": True})
    events.append({"step": "refusals", "conflict": conflict, "stale": stale, "revoked": revoked})
    events.append({"step": "control", "human": control, "agent": restored})
    return {"saved_sha256": document[0], "final_document_sha256": final_document[0],
            "final_document": final_document[1].decode()}


def run(live, out, state_parent):
    preflight()
    pins = cell_image()
    harness = load("fc_desk_arm_harness", KIT / "mc04-runtime/arm_harness.py")
    engine = pinned(live / "bin/firecracker", pins["runtime_sha256"])
    kernel = pinned(live / "bin/vmlinux-6.1.188", pins["kernel_sha256"])
    out.mkdir(mode=0o755, parents=True, exist_ok=True)
    nonce, incarnation = secrets.token_hex(32), secrets.token_hex(16)
    unit = f"mv-fcdesk-{secrets.token_hex(8)}.scope"
    frames, events = [], []
    process = log = None
    reap = {}
    with tempfile.TemporaryDirectory(prefix="fcdesk-", dir=state_parent) as state_dir:
        state = Path(state_dir)
        init = build_guest(state)
        initrd = harness.initramfs(init)
        runtime = Path(tempfile.mkdtemp(prefix="fcdesk-", dir="/dev/shm"))
        try:
            private_file(runtime / "firecracker", engine, 0o500)
            private_file(runtime / "Image", kernel, 0o400)
            private_file(runtime / "initrd", initrd, 0o400)
            api, vsock = runtime / "api.sock", runtime / "vsock.sock"
            log = (state / "firecracker.log").open("wb")
            env = {key: os.environ[key] for key in ("HOME", "LANG", "PATH", "XDG_RUNTIME_DIR",
                                                    "DBUS_SESSION_BUS_ADDRESS") if key in os.environ}
            argv = ["systemd-run", "--user", "--scope", "--quiet", "--slice=newton-ia.slice", f"--unit={unit}",
                    "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "TasksMax=64", "--",
                    str(runtime / "firecracker"), "--api-sock", str(api), "--id", "fcdesk"]
            process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                       env=env, cwd=runtime)
            pidfd = os.pidfd_open(process.pid)
            deadline = time.monotonic() + STARTUP
            harness.wait_socket(api, process, deadline)
            require(Path(f"/proc/{process.pid}/comm").read_text().strip() == "firecracker"
                    and f"/{unit}" in Path(f"/proc/{process.pid}/cgroup").read_text(),
                    "The VMM is not the expected process in its private scope")
            start_ticks = harness.pid_identity(process.pid)
            cgroup = Path("/sys/fs/cgroup") / Path(f"/proc/{process.pid}/cgroup").read_text().strip()[3:].lstrip("/")
            for path, body in (
                ("/machine-config", {"mem_size_mib": 256, "vcpu_count": 1}),
                ("/boot-source", {"kernel_image_path": str(runtime / "Image"), "initrd_path": str(runtime / "initrd"),
                                  "boot_args": f"panic=1 rdinit=/init mv_nonce={nonce} mv_incarnation={incarnation}"}),
                ("/vsock", {"guest_cid": 3, "uds_path": str(vsock)}),
                ("/actions", {"action_type": "InstanceStart"}),
            ):
                harness.request(api, path, body, deadline)
            booted = time.monotonic()
            while True:
                require(process.poll() is None, "Firecracker exited before guest readiness")
                try:
                    with client.connect_vsock(vsock, client.CONTROL_PORT, min(deadline, time.monotonic() + 0.5)) as ctl:
                        line_deadline = time.monotonic() + 3
                        require(client.line_exchange(ctl, f"HELLO {nonce}", line_deadline) == f"HELLO {nonce}",
                                "Guest identity proof failed")
                        pong = client.line_exchange(ctl, f"PING {nonce}", line_deadline)
                        uname = client.line_exchange(ctl, f"UNAME {nonce}", line_deadline)
                        desk = client.line_exchange(ctl, f"DESK {nonce}", line_deadline)
                    break
                except (OSError, client.BridgeError):
                    require(time.monotonic() < deadline, "Guest readiness timed out")
                    time.sleep(0.05)
            require(pong == f"PONG {nonce}" and re.fullmatch(rf"UNAME {nonce} Linux [!-~]+ aarch64", uname)
                    and desk == f"DESK {nonce} {incarnation} ready 640x400 rgb24 {client.DESK_PORT}",
                    "Guest readiness differs")
            events.append({"step": "ready", "uname": uname.replace(nonce, "<nonce>"),
                           "desk": desk.replace(nonce, "<nonce>"), "ready_seconds": round(time.monotonic() - booted, 3)})
            bridge_sock = client.connect_vsock(vsock, client.DESK_PORT, time.monotonic() + 5)
            with client.DeskBridge(bridge_sock, nonce, incarnation) as bridge:
                result = drive(bridge, frames, events)
            with client.connect_vsock(vsock, client.CONTROL_PORT, time.monotonic() + 5) as ctl:
                line_deadline = time.monotonic() + 3
                require(client.line_exchange(ctl, f"HELLO {nonce}", line_deadline) == f"HELLO {nonce}",
                        "Guest identity proof failed at stop")
                stopping = client.line_exchange(ctl, f"STOP {nonce}", line_deadline)
            require(stopping == f"STOPPING {nonce}", "Guest did not acknowledge STOP")
            forced = False
            try:
                returncode = process.wait(timeout=STOP)
            except subprocess.TimeoutExpired:
                forced = True
                signal.pidfd_send_signal(pidfd, signal.SIGKILL)
                returncode = process.wait(timeout=STOP)
            os.close(pidfd)
            stop_deadline = time.monotonic() + STOP
            while (cgroup.exists() or scope_processes(unit)) and time.monotonic() < stop_deadline:
                time.sleep(0.05)
            try:
                survived = harness.pid_identity(process.pid) == start_ticks
            except (FileNotFoundError, ProcessLookupError):
                survived = False
            reap = {"returncode": returncode, "forced": forced, "stop_acknowledged": True,
                    "scope_unit": unit, "scope_gone": not cgroup.exists(),
                    "unit_state": unit_state(unit), "surviving_pids": scope_processes(unit),
                    "vmm_pid_survived": survived}
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=STOP)
            if log is not None:
                log.close()
            shutil.rmtree(runtime, ignore_errors=True)
        reap["runtime_removed"] = not runtime.exists()
        require(not forced and returncode == 0 and reap["scope_gone"] and reap["surviving_pids"] == []
                and not reap["vmm_pid_survived"] and reap["runtime_removed"]
                and reap["unit_state"] in ("inactive", "failed", ""), "The microVM did not reap cleanly")

    png_frame = frames[-1][1]
    png = png_frame.png()
    png_path = out / f"fc-desk-frame-{png_frame.sha256[:16]}.png"
    png_path.write_bytes(png)
    first_png = out / f"fc-desk-frame-{frames[0][1].sha256[:16]}.png"
    first_png.write_bytes(frames[0][1].png())
    receipt = {
        "schema": "vp.fc_desk_live_receipt/v1",
        "evidence_scope": "private-firecracker-desk-guest; no Tools grant, custody or signed release",
        "engine_sha256": pins["runtime_sha256"], "kernel_sha256": pins["kernel_sha256"],
        "guest_init_sha256": hashlib.sha256(init).hexdigest(), "initrd_sha256": hashlib.sha256(initrd).hexdigest(),
        "guest_source_sha256": hashlib.sha256((HERE / "desk_init.c").read_bytes()).hexdigest(),
        "incarnation": incarnation, "surface_id": f"fc-desk-{incarnation}",
        "frames": [{"step": step, "generation": frame.generation, "width": frame.width, "height": frame.height,
                    "format": "rgb24", "bytes": len(frame.pixels), "sha256": frame.sha256, "text": text}
                   for step, frame, text in frames],
        "png": {"path": str(png_path), "sha256": hashlib.sha256(png).hexdigest(), "frame_sha256": png_frame.sha256},
        "initial_png": {"path": str(first_png), "frame_sha256": frames[0][1].sha256},
        "document": result, "events": events, "reap": reap,
    }
    receipt_path = out / "FC_DESK_LIVE_RECEIPT.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True, help="Campaign waves/LIVE directory with bin/")
    parser.add_argument("--out", type=Path, required=True, help="Directory for the receipt and PNG")
    parser.add_argument("--state-parent", type=Path, required=True, help="Disk directory for disposable build state")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        receipt = run(args.live.resolve(strict=True), args.out.resolve(), args.state_parent.resolve(strict=True))
    except (LiveRefusal, client.BridgeError, client.Refused, RuntimeError, OSError,
            subprocess.SubprocessError) as error:
        print(json.dumps({"outcome": "refused", "code": "F2_3A_DESK_LIVE_BLOCKED",
                          "reason": f"{type(error).__name__}: {error}"}), flush=True)
        return 1
    print(json.dumps({"outcome": "ok", "frames": [f["sha256"] for f in receipt["frames"]],
                      "png": receipt["png"], "reap": receipt["reap"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
