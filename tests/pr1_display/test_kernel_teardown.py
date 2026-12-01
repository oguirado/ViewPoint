"""Run benign children and real teardown witnesses in a disposable user scope."""

import ctypes
import errno
import json
import os
from pathlib import Path
import resource
import select
import socket
import signal
import subprocess
import sys
import tempfile
import time

from offline_contracts import TeardownPlan, cgroup_empty, finalize
from test_design_pack import expect

SCOPE_LIMITS = {
    "memory.high": "6442450944",
    "memory.max": "8589934592",
    "memory.swap.max": "0",
    "pids.max": "512",
}
SOCKET_TMPFS_OPTIONS = "size=65536,nr_inodes=16"
ROLE = """
import os
import signal
signal.signal(signal.SIGTERM, signal.SIG_IGN)
pid = os.fork()
if pid == 0:
    os.setsid()
    print(os.getpid(), flush=True)
while True:
    signal.pause()
"""


def current_group():
    path = Path("/proc/self/cgroup").read_text().strip().removeprefix("0::")
    scope = Path("/sys/fs/cgroup") / path.lstrip("/")
    if not path.startswith("/user.slice/") or not scope.name.startswith("run-") or scope.suffix != ".scope":
        raise RuntimeError("run only inside its disposable delegated systemd user scope")
    limits = {name: (scope / name).read_text().strip() for name in SCOPE_LIMITS}
    expect(limits == SCOPE_LIMITS, f"unexpected test scope limits: {limits}")
    return scope, limits


def wait_ready(stream, deadline):
    readable, _, _ = select.select([stream], [], [], max(0, deadline - time.monotonic()))
    if not readable:
        raise TimeoutError("benign child did not settle")
    return int(stream.readline())


class KernelObserver:
    """Inspect actual cgroup.events and mountinfo from the test namespace."""

    def __init__(self, group, supervisor, pidfd, mount_path):
        self.group = group
        self.group_fd = os.open(group, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        self.supervisor = supervisor
        self.pidfd = pidfd
        self.mount_path = mount_path
        self.identity = self._group_identity()
        self.namespace = os.readlink("/proc/self/ns/mnt")
        self.mount_id = None

    def _group_identity(self):
        actual = os.fstat(self.group_fd)
        return f"{actual.st_dev}:{actual.st_ino}"

    def now(self):
        return time.monotonic()

    def drain_workloads(self, identity, deadline):
        expect(identity == self.identity, "wrong cgroup selected")
        fd = os.open("cgroup.kill", os.O_WRONLY | os.O_CLOEXEC, dir_fd=self.group_fd)
        try:
            os.write(fd, b"1")
        finally:
            os.close(fd)
        while time.monotonic() < deadline:
            if cgroup_empty(self.cgroup_snapshot(deadline)[1]):
                return
            time.sleep(0.005)
        raise TimeoutError("workload cgroup stayed populated")

    def supervisor_status(self, deadline):
        while time.monotonic() < deadline:
            result = os.waitid(os.P_PIDFD, self.pidfd, os.WEXITED | os.WNOHANG)
            if result is not None:
                exited = result.si_code == os.CLD_EXITED
                self.supervisor.returncode = result.si_status if exited else -result.si_status
                return ("exit" if exited else "signal", result.si_status)
            time.sleep(0.005)
        return None

    def cgroup_snapshot(self, deadline):
        fd = os.open("cgroup.events", os.O_RDONLY | os.O_CLOEXEC, dir_fd=self.group_fd)
        with os.fdopen(fd, encoding="ascii") as stream:
            return self._group_identity(), stream.read()

    def mount_snapshot(self, deadline):
        return os.readlink("/proc/self/ns/mnt"), Path("/proc/self/mountinfo").read_text()

    def unmount(self, mount_id, deadline):
        expect(mount_id == self.mount_id, "unexpected mount unmount requested")
        result = subprocess.run(["/usr/bin/umount", str(self.mount_path)], check=False,
                                timeout=max(0.001, deadline - self.now()))
        return result.returncode == 0

    def namespace_and_paths_released(self, deadline):
        # The surrounding unshare process releases this fixture namespace at exit.
        self.mount_path.rmdir()
        return not self.mount_path.exists()


def quota_cases(folder):
    """Exercise independent kernel aggregate, individual file, and inode limits."""
    def write_bytes(path, count):
        with path.open("xb", buffering=0) as sink:
            while count:
                size = min(count, len(data))
                wrote = sink.write(data[:size])
                expect(wrote > 0, "zero-length tmpfs write")
                count -= wrote

    data = bytes(1 << 20)
    quota = 64 << 20
    size_limit = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (quota, size_limit[1]))
    prior_signal = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    try:
        for verifiable_errno, pathname in ((errno.ENOSPC, "aggregate"),
                                           (errno.EFBIG, "file_limit"),
                                           (errno.ENOSPC, "inode_limit")):
            try:
                if pathname == "aggregate":
                    write_bytes(folder / "first", 33 << 20)
                    write_bytes(folder / "second", 33 << 20)
                elif pathname == "file_limit":
                    with (folder / "sparse").open("xb", buffering=0) as sink:
                        sink.seek(quota)
                        sink.write(b"x")
                else:
                    for index in range(16):
                        (folder / f"inode{index}").touch(exist_ok=False)
            except OSError as exc:
                expect(exc.errno == verifiable_errno, f"wrong kernel verdict for {pathname}")
            else:
                raise AssertionError(f"kernel quota contrast passed: {pathname}")
            finally:
                for path in folder.iterdir():
                    path.unlink()
    finally:
        signal.signal(signal.SIGXFSZ, prior_signal)
        resource.setrlimit(resource.RLIMIT_FSIZE, size_limit)
    return {"aggregate": "ENOSPC", "individual_sparse_file": "EFBIG", "sixteen_inode_fixture": "ENOSPC"}



def run_case(parent, mode):
    started = time.monotonic()
    deadline = started + 8
    group = parent / f"pr1-offline-{mode}-{os.getpid()}"
    group.mkdir(mode=0o700)
    observer = None
    roles, detached = [], []
    supervisor, owner = None, None
    pidfd = None

    def enrol():
        (group / "cgroup.procs").write_text("0\n")

    try:
        with tempfile.TemporaryDirectory(prefix="pr1-offline-kernel-") as scratch:
            mount_path = Path(scratch) / "ram"
            mount_path.mkdir()
            subprocess.run(["/usr/bin/mount", "-n", "-t", "tmpfs", "-o",
                            "size=67108864,nr_inodes=16,nodev,nosuid,noexec", "tmpfs", str(mount_path)],
                           timeout=max(0.001, deadline - time.monotonic()), check=True)
            try:
                quota = quota_cases(mount_path) if mode == "normal" else None
                for _ in range(2):
                    role = subprocess.Popen([sys.executable, "-B", "-c", ROLE], preexec_fn=enrol,
                                            stdout=subprocess.PIPE, start_new_session=True)
                    roles.append(role)
                    detached.append(wait_ready(role.stdout, deadline))
                supervisor_cmd = ["/usr/bin/true"] if mode == "normal" else ["/usr/bin/sleep", "30"]
                supervisor = subprocess.Popen(supervisor_cmd, preexec_fn=enrol)
                pidfd = os.pidfd_open(supervisor.pid)
                if mode == "normal":
                    waiter = select.poll()
                    waiter.register(pidfd, select.POLLIN)
                    expect(bool(waiter.poll(max(0, int((deadline - time.monotonic()) * 1000)))),
                           "supervisor did not exit before cleanup")
                elif mode == "supervisor-loss":
                    signal.pidfd_send_signal(pidfd, signal.SIGKILL)
                else:
                    owner = subprocess.Popen(["/usr/bin/sleep", "30"])
                    owner.kill()
                    expect(owner.wait(timeout=1) == -signal.SIGKILL, "Tier 2 synthetic death missing")

                observer = KernelObserver(group, supervisor, pidfd, mount_path)
                namespace, mountinfo = observer.mount_snapshot(deadline)
                matches = [line.split() for line in mountinfo.splitlines()
                           if line.split()[4] == str(mount_path)]
                expect(len(matches) == 1, "test mount not uniquely visible")
                mount_id, device = matches[0][0], matches[0][2]
                observer.mount_id = mount_id
                expect(not cgroup_empty(observer.cgroup_snapshot(deadline)[1]), "no populated contrast")
                plan = TeardownPlan(deadline, observer.identity, namespace, ((mount_id, device),))
                result = finalize(plan, observer)
                expected_status = ("exit", 0) if mode == "normal" else ("signal", signal.SIGKILL)
                expected_code = ("managed_x11_cleanup_verified" if mode == "normal"
                                 else "managed_x11_supervisor_lost_cleaned_up")
                expect(result.code == expected_code and result.supervisor_status == expected_status,
                       f"{mode}: {result}")
                for role in roles:
                    expect(role.wait(timeout=max(0.001, deadline - observer.now())) == -signal.SIGKILL,
                           "role status lost after group kill")
                for pid in detached:
                    actual, raw = os.waitpid(pid, os.WNOHANG)
                    expect(actual == pid and os.waitstatus_to_exitcode(raw) == -signal.SIGKILL,
                           "detached descendant did not reap")
                detached.clear()
                expect(observer.now() < deadline and not mount_path.exists(), "kernel cleanup was late")
                return {"case": mode, "code": result.code, "supervisor_status": list(result.supervisor_status),
                        "cgroup_empty": True, "mount_removed": True, "descendants_reaped": True,
                        "quota_checks": quota,
                        "elapsed_ms": int((time.monotonic() - started) * 1000)}
            finally:
                # Recovery is scoped to the test cgroup and the private test mount.
                (group / "cgroup.kill").write_text("1\n")
                if mount_path.is_mount():
                    subprocess.run(["/usr/bin/umount", "-n", str(mount_path)], timeout=2, check=True)
    finally:
        if observer is not None:
            os.close(observer.group_fd)
        if pidfd is not None:
            os.close(pidfd)
        for proc in (supervisor, owner, *roles):
            if proc is not None:
                proc.wait(timeout=2)
                if proc.stdout is not None:
                    proc.stdout.close()
        for pid in detached:
            os.waitpid(pid, 0)
        group.rmdir()


def socket_remount_case():
    """Freeze a scratch tmpfs around a generic Unix socket."""
    mount = ctypes.CDLL(None, use_errno=True).mount
    mount.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p]
    mount.restype = ctypes.c_int
    ms_rdonly, ms_nosuid, ms_nodev, ms_noexec, ms_remount = 1, 2, 4, 8, 32
    with tempfile.TemporaryDirectory(prefix="pr1-offline-socket-") as mount_path:
        subprocess.run(["/usr/bin/mount", "-n", "-t", "tmpfs", "-o",
                        SOCKET_TMPFS_OPTIONS + ",nodev,nosuid,noexec", "tmpfs", mount_path],
                       timeout=2, check=True)
        try:
            endpoint = str(Path(mount_path) / "fixture.sock")
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
                listener.bind(endpoint)
                listener.listen(1)
                if mount(None, os.fsencode(mount_path), b"tmpfs",
                         ms_remount | ms_rdonly | ms_nosuid | ms_nodev | ms_noexec,
                         SOCKET_TMPFS_OPTIONS.encode("ascii")) != 0:
                    err = ctypes.get_errno()
                    raise OSError(err, os.strerror(err), mount_path)
                records = [line.split(" - ", 1) for line in Path("/proc/self/mountinfo").read_text().splitlines()]
                views = [(before.split()[5].split(","), after.split()[2].split(","))
                         for before, after in records if before.split()[4] == mount_path]
                expect(len(views) == 1 and all("ro" in view for view in views[0]),
                       "socket mount and superblock must both be read-only")
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sibling:
                    try:
                        sibling.bind(str(Path(mount_path) / "sibling.sock"))
                    except OSError as exc:
                        expect(exc.errno == errno.EROFS, "sibling bind did not fail with EROFS")
                    else:
                        raise AssertionError("sibling bind succeeded after remount")
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(1)
                    client.connect(endpoint)
                    listener.settimeout(1)
                    peer, _ = listener.accept()
                    peer.close()
        finally:
            subprocess.run(["/usr/bin/umount", "-n", mount_path], timeout=2, check=True)
    return {"mount": "ro", "superblock": "ro", "sibling_bind": "EROFS", "existing_connect": "OK"}


def main():
    expect(all(name not in os.environ for name in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY")),
           "ambient display environment must be unset")
    expect(os.geteuid() == 0 and all(os.readlink(f"/proc/self/ns/{kind}") != os.readlink(f"/proc/1/ns/{kind}")
                                    for kind in ("user", "mnt")),
           "run in the disposable unprivileged user/mount namespace")
    parent, limits = current_group()
    if ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), "cannot collect detached test children")
    results = [run_case(parent, mode) for mode in ("normal", "supervisor-loss", "outer-owner-loss")]
    print(json.dumps({"code": "OK", "scope": parent.name, "scope_limits": limits,
                      "kernel_teardown_cases": results, "socket_remount": socket_remount_case()}, sort_keys=True))


if __name__ == "__main__":
    main()
