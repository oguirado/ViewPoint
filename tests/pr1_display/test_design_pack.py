"""Named, synthetic checks for the offline PR1 display contract."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import sqlite3
import stat
import subprocess
import tempfile
from threading import Barrier
from types import SimpleNamespace

from managed_window_probe import Context, ProbeError, assert_peer_window, capture_rgb, server_extension_gate
from offline_contracts import (
    ContractError, GRANT_SCHEMA, TeardownPlan, TrustedInputs, digest, ed25519,
    finalize, reserve_grant, scope_client_environment, signing_bytes, storage_gate, validate_grant,
)


def expect(condition, label):
    if not condition:
        raise AssertionError(label)


def reject(label, fn, error=ContractError):
    try:
        fn()
    except error:
        return label
    raise AssertionError(f"contrast passed: {label}")


class Observer:
    """Supplies synthetic procfs/cgroupfs records and an absolute monotonic clock."""

    cgroup = "pinned-run-cgroup"
    namespace = "pinned-custodian-mount-namespace"
    root_mount = "24 1 8:1 / / ro - ext4 /dev/root ro"
    mount_ids = (("52", "0:71"), ("51", "0:70"))

    def __init__(self, **fixture):
        self.fixture = fixture
        self.tick = 82
        self.trace = []
        self.mounts = dict(self.mount_ids)
        self.members = {"role1", "role2", "setsid-grandchild"}
        self.status_calls = 0
        self.cgroup_reads = 0

    def now(self):
        return self.tick

    def step(self, command, deadline):
        expect(deadline == 90, "observer moved the absolute deadline")
        self.trace.append(command)
        if self.fixture.get("delay_at") == command:
            self.tick = deadline

    def drain_workloads(self, identity, deadline):
        self.step("cgroup.kill", deadline)
        if self.tick >= deadline:
            raise TimeoutError("both role sessions remain active at the deadline")
        expect(identity == self.cgroup, "wrong cgroup selected for drain")
        if self.fixture.get("drain_error"):
            raise OSError("cgroup.kill unavailable")
        if not self.fixture.get("survivor"):
            self.members.clear()

    def supervisor_status(self, deadline):
        self.step("waitid supervisor", deadline)
        self.status_calls += 1
        return self.fixture.get("status", ("exit", 0))

    def cgroup_snapshot(self, deadline):
        self.step("cgroup.events", deadline)
        self.cgroup_reads += 1
        events = f"populated {int(bool(self.members))}\nfrozen 0\n"
        if self.fixture.get("unreadable"):
            raise OSError("cgroup fd lost")
        if self.fixture.get("missing_populated"):
            events = "frozen 0\n"
        if self.fixture.get("terminal_population") and self.cgroup_reads == 2:
            events = "populated 1\n"
        return self.fixture.get("cgroup_identity", self.cgroup), events

    def mount_snapshot(self, deadline):
        self.step("mountinfo", deadline)
        rows = [self.root_mount]
        for mount, dev in self.mounts.items():
            rows.append(f"{mount} 24 {dev} / /run/m{mount} rw - tmpfs tmpfs rw")
        if self.fixture.get("alias"):
            rows.append("59 24 0:71 / /run/alias rw - tmpfs tmpfs rw")
        return self.fixture.get("namespace", self.namespace), "\n".join(rows)

    def unmount(self, mount, deadline):
        self.step("umount:" + mount, deadline)
        if self.fixture.get("busy_mount"):
            return False
        if not self.fixture.get("lying_unmount"):
            del self.mounts[mount]
        return True

    def namespace_and_paths_released(self, deadline):
        self.step("namespace and paths released", deadline)
        return not self.fixture.get("remaining_socket")


def teardown_cases():
    plan = TeardownPlan(90, Observer.cgroup, Observer.namespace, Observer.mount_ids)
    cases = (
        ("nc-17 normal exit", {}, "managed_x11_cleanup_verified"),
        ("nc-17 exact nonzero exit", {"status": ("exit", 23)}, "managed_x11_fault_closed_cleanly"),
        ("nc-20 supervisor SIGKILL, missing enrollment, both sessions active",
         {"status": ("signal", 9)}, "managed_x11_supervisor_lost_cleaned_up"),
        ("nc-20 Tier 2 loss, corrupt enrollment, detached descendants", {"status": ("signal", 9)},
         "managed_x11_supervisor_lost_cleaned_up"),
        ("nc-21 descendant still populated", {"survivor": True}, "managed_x11_cleanup_unproven"),
        ("nc-20 unreadable cgroup fd", {"unreadable": True}, "managed_x11_cleanup_unproven"),
        ("nc-20 wrong cgroup", {"cgroup_identity": "moved"}, "managed_x11_cleanup_unproven"),
        ("nc-20 missing populated field", {"missing_populated": True}, "managed_x11_cleanup_unproven"),
        ("nc-20 terminal repopulation", {"terminal_population": True}, "managed_x11_cleanup_unproven"),
        ("nc-21 aliased mount", {"alias": True}, "managed_x11_cleanup_unproven"),
        ("nc-21 busy mount", {"busy_mount": True}, "managed_x11_cleanup_unproven"),
        ("nc-21 unmount returned success but mount survives", {"lying_unmount": True}, "managed_x11_cleanup_unproven"),
        ("nc-20 mount namespace mismatch", {"namespace": "swapped"}, "managed_x11_cleanup_unproven"),
        ("nc-20 drain deadline expires with both role sessions active",
         {"delay_at": "cgroup.kill", "status": ("signal", 9)}, "managed_x11_cleanup_unproven"),
        ("nc-20 terminal evidence at deadline", {"delay_at": "namespace and paths released"},
         "managed_x11_cleanup_unproven"),
        ("nc-21 socket left", {"remaining_socket": True}, "managed_x11_cleanup_unproven"),
        ("nc-20 missing wait status", {"status": None}, "managed_x11_cleanup_unproven"),
        ("nc-20 cgroup kill failure retains exact status", {"drain_error": True, "status": ("signal", 9)},
         "managed_x11_cleanup_unproven"),
    )
    for name, fixture, code in cases:
        io = Observer(**fixture)
        result = finalize(plan, io)
        expect(result.code == code and result.rc == (0 if code == "managed_x11_cleanup_verified" else 5), name)
        expect(result.supervisor_status == fixture.get("status", ("exit", 0)) and io.status_calls == 1, name)
        if fixture.get("delay_at") == "cgroup.kill":
            expect({"role1", "role2"} <= io.members and not io.cgroup_reads, name)
        if code != "managed_x11_cleanup_unproven":
            expect(not io.mounts and not io.members and io.cgroup_reads == 2, name)
            expect(io.trace.index("cgroup.events") < io.trace.index("umount:52"), name)
    check_pidfd_status()
    return [name for name, _, _ in cases] + ["nc-20 real pidfd status and separately waitable sibling"]


def check_pidfd_status():
    """Use benign children to check real waitid status without wildcard reaping."""
    sibling = os.posix_spawn("/usr/bin/true", ["true"], {})
    try:
        supervisor = os.posix_spawn("/usr/bin/sleep", ["sleep", "10"], {})
        reaped_supervisor = False
        try:
            fd = os.pidfd_open(supervisor)
            try:
                signal.pidfd_send_signal(fd, signal.SIGKILL)
                exact = os.waitid(os.P_PIDFD, fd, os.WEXITED)
                reaped_supervisor = True
                expect(exact.si_pid == supervisor and exact.si_code == os.CLD_KILLED
                       and exact.si_status == signal.SIGKILL, "pidfd status mismatch")
            finally:
                os.close(fd)
        finally:
            if not reaped_supervisor:
                # The direct child remains unreaped here, so its PID cannot be recycled.
                try:
                    os.kill(supervisor, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                os.waitpid(supervisor, 0)
    finally:
        reaped, status = os.waitpid(sibling, 0)
        expect(reaped == sibling and os.waitstatus_to_exitcode(status) == 0, "sibling status lost")


def environment_cases():
    uid = 12345
    runtime_dir = Path("/run/user/12345")
    owned_dir = SimpleNamespace(st_uid=uid, st_mode=stat.S_IFDIR | 0o700)

    def inspect(path):
        expect(path == runtime_dir, "runtime path is not derived from trusted UID")
        return owned_dir

    def should_not_inspect(_):
        raise AssertionError("caller environment was accepted before scope setup")

    names = []
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "XAUTHORITY", "XDG_RUNTIME_DIR",
                "SESSION_MANAGER", "DBUS_SESSION_BUS_ADDRESS", "LD_PRELOAD"):
        names.append(reject(f"nc-02 ambient presence: {key}",
                            lambda: scope_client_environment({key: ""}, uid, should_not_inspect)))

    caller = {"PATH": "/usr/bin"}
    expect(scope_client_environment(caller, uid, inspect) == {"XDG_RUNTIME_DIR": str(runtime_dir)}
           and caller == {"PATH": "/usr/bin"}, "scope-only runtime environment leaked into caller")
    names.append("nc-02 scope-only directory derived from trusted UID")

    def missing(_):
        raise FileNotFoundError("synthetic missing runtime directory")

    names.append(reject("nc-02 missing runtime directory", lambda: scope_client_environment({}, uid, missing)))
    for metadata in (SimpleNamespace(st_uid=uid + 1, st_mode=owned_dir.st_mode),
                     SimpleNamespace(st_uid=uid, st_mode=stat.S_IFDIR | 0o755),
                     SimpleNamespace(st_uid=uid, st_mode=stat.S_IFLNK | 0o700)):
        names.append(reject("nc-02 wrong owner, permission or file type",
                            lambda: scope_client_environment({}, uid, lambda _: metadata)))
    return names


def graphics_cases():
    class Adapter:
        def __init__(self, changed_at=None):
            self.at = changed_at
            self.context = Context(42, "EGL", 31, 21, 11, 41, "/dev/dri/renderD128",
                                   "NVIDIA Corporation", "NVIDIA GB10/PCIe")
            self.trace = []

        @contextmanager
        def bind(self):
            self.trace.append("bind")
            try:
                yield
            finally:
                self.trace.append("unbind")

        def current(self):
            self.trace.append("current")
            return self.context

        def draw(self, nonce):
            self.trace.append("draw")
            expect(nonce == "run", "draw was not bound to run nonce")
            if self.at == "draw":
                self.context = replace(self.context, context=999)

        def read_rgb(self):
            self.trace.append("read")
            if self.at == "read":
                self.context = replace(self.context, framebuffer=999)
            return bytes([19, 87, 64]) * (32 * 32)

    good = Adapter()
    rgb, raw_digest, _ = capture_rgb(good, "physical", "run")
    expect(raw_digest == digest(rgb) and good.trace == ["bind", "current", "draw", "current", "read",
                                                       "current", "unbind"], "same-context draw ordering")
    names = ["nc-14 same-context draw/readback"]
    for stage in ("draw", "read"):
        names.append(reject(f"nc-14 changed {stage} context",
                            lambda: capture_rgb(Adapter(stage), "physical", "run"), ProbeError))
    mesa = Adapter()
    mesa.context = replace(mesa.context, api="GLX", render_node=None, vendor="Mesa", renderer="llvmpipe")
    capture_rgb(mesa, "software", "run")
    names.append(reject("nc-14 Mesa refused by physical predicate",
                        lambda: capture_rgb(mesa, "physical", "run"), ProbeError))

    header = "  sl  local_address rem_address   st tx_queue\n"
    ext = {"DRI3": False, "MIT-SHM": False}
    server_extension_gate(True, ext, header, header, [])
    names.append("nc-08 header-only TCP tables and absent extensions accepted")
    names.append(reject("nc-08 active listener", lambda: server_extension_gate(
        True, ext, header, header + "  0: 0100007F:17D7 00000000:0000 0A 0:0\n", []), ProbeError))
    names.append(reject("nc-08 early extension positive", lambda: server_extension_gate(
        True, {**ext, "DRI3": True}, header, header, []), ProbeError))

    pre = {"pidfds_live": True, "listener_verified": True, "server_inode": 11, "client_inode": 12,
           "accepted_to_client": {11: 12}, "client_to_accepted": {12: 11}, "extra_peers": []}
    during = {**pre, "extra_peers": [(13, 14)], "verified_verifier_pair": (13, 14),
              "active_xres_client_bases": {0x02000000: 0xfffff, 0x04000000: 0xfffff},
              "verifier_setup_base": 0x04000000}
    window = {"xid": 0x02000017, "nonce": "run"}
    assert_peer_window(pre, during, pre, "run", window)
    names.append("nc-15 unique peer and X-Resource owner accepted")
    names.append(reject("nc-15 valid nonce on verifier-owned XID", lambda: assert_peer_window(
        pre, during, pre, "run", {**window, "xid": 0x04000017}), ProbeError))
    names.append(reject("nc-15 mismatched reciprocal pair", lambda: assert_peer_window(
        pre, during, {**pre, "client_to_accepted": {12: 999}}, "run", window), ProbeError))
    for base, mask, label in (
        (0, 0xfffff, "zero base"),
        (0x02000000, 0, "zero mask"),
        (0x02000000, 0x1fffffff, "oversized mask"),
        (0x02000003, 0xfffff, "overlapping base and mask"),
    ):
        bad_during = {**during, "active_xres_client_bases": {base: mask, 0x04000000: 0xfffff}}
        names.append(reject(f"nc-15 {label}", lambda: assert_peer_window(
            pre, bad_during, pre, "run", {**window, "xid": base}), ProbeError))
    return names


def storage_cases():
    args = [[], ("X<N>",), [("ro", "ro"), ("ro", "ro")], [], 1, [(0o400, 1)]]
    storage_gate(*args)
    names = ["nc-05 single inherited socket and frozen stage"]
    for label, index, value in (
        ("nc-05 additional writable server mount", 0, ["/tmp"]),
        ("nc-05 sibling socket", 1, ("X<N>", "Xextra")),
        ("nc-11 read-only bind over writable superblock", 2, [("ro", "rw")]),
        ("nc-11 retained writable stage descriptor", 3, ["write-fd"]),
        ("nc-11 stale snapshot", 4, 5001),
        ("nc-11 linked staging input", 5, [(0o400, 2)]),
    ):
        altered = args.copy()
        altered[index] = value
        names.append(reject(label, lambda: storage_gate(*altered)))
    return names


def grant_cases(bindings):
    def openssl(*args, data=None):
        return subprocess.run(["/usr/bin/openssl", *args], input=data, capture_output=True, check=True,
                              timeout=3, env={"PATH": "/usr/bin"}).stdout

    private_key = openssl("genpkey", "-algorithm", "ED25519", "-outform", "DER")
    public_key = openssl("pkey", "-inform", "DER", "-pubout", "-outform", "DER", data=private_key)
    wrong_private_key = openssl("genpkey", "-algorithm", "ED25519", "-outform", "DER")
    source = TrustedInputs(public_key, digest(public_key), b"synthetic entrypoint",
                           b"synthetic quote\n", b'{"synthetic":1}\n')
    now = datetime(2026, 11, 23, 8, 30, tzinfo=timezone.utc)
    grant = {
        **bindings, "schema": GRANT_SCHEMA, "campaign": "VP-MAIN-1", "wave": "PR1-DISPLAY",
        "issuer_key_sha256": source.issuer_key_sha256, "action": "qualify-private-x11-software-and-physical",
        "candidate_entrypoint_sha256": digest(source.entrypoint), "operator_quote_sha256": digest(source.quote),
        "manifest_sha256": digest(source.manifest), "max_runs_authorized": 1,
        "id": "d-pr1-managed-x11-stage2-" + "a" * 32, "not_before_utc": "2026-11-23T08:00:00Z",
        "expires_at_utc": "2026-11-23T09:00:00Z",
    }
    signature = ed25519(signing_bytes(grant), private_key)
    validate_grant(grant, signature, source, bindings, now)
    names = ["nc-13 Ed25519 authenticated exact bytes"]
    forged = ed25519(signing_bytes(grant), wrong_private_key)
    names.append(reject("nc-13 forged issuer signature",
                        lambda: validate_grant(grant, forged, source, bindings, now)))
    for field, value in (
        ("issuer_key_sha256", "1" * 64), ("candidate_entrypoint_sha256", "2" * 64),
        ("operator_quote_sha256", "3" * 64), ("manifest_sha256", "4" * 64),
        ("caps_digest", "5" * 64), ("runtime_pins_digest", "6" * 64),
        ("managed_probe_sha256", "7" * 64), ("max_runs_authorized", True),
        ("schema", "bvqa.managed-private-x11-stage2-grant/v1"),
        ("expires_at_utc", "2026-11-23T08:30:00Z"),
        ("not_before_utc", "2026-11-23T08:31:00Z"),
    ):
        altered = {**grant, field: value}
        signed = ed25519(signing_bytes(altered), private_key)
        names.append(reject(f"nc-13 signed mismatch {field}",
                            lambda: validate_grant(altered, signed, source, bindings, now)))
    for field in ("entrypoint", "quote", "manifest"):
        wrong_source = replace(source, **{field: b"substituted authoritative bytes"})
        names.append(reject(f"nc-13 trusted actual {field} changed",
                            lambda: validate_grant(grant, signature, wrong_source, bindings, now)))
    raw_grant = json.dumps(grant)
    with tempfile.TemporaryDirectory(prefix="pr1-offline-grant-") as tmp:
        db_path = Path(tmp) / "synthetic.sqlite"
        def reserve():
            return reserve_grant(db_path, raw_grant, signature, source, bindings, lambda: now)

        names.append(reject("nc-13 missing ledger fails closed", reserve))
        expect(not db_path.exists(), "validator created an unprovisioned ledger")
        db_path.write_bytes(b"invalid SQLite enrollment")
        names.append(reject("nc-13 malformed ledger fails closed", reserve))
        expect(db_path.read_bytes() == b"invalid SQLite enrollment", "malformed ledger was changed")
        db_path.unlink()
        with closing(sqlite3.connect(db_path)) as db:
            db.execute("CREATE TABLE consumed_grants (id TEXT PRIMARY KEY, issuer TEXT NOT NULL, payload TEXT NOT NULL)")
            db.commit()

        for label, raw in (
            ("duplicate field", raw_grant.replace('"max_runs_authorized": 1', '"max_runs_authorized": 2, "max_runs_authorized": 1')),
            ("floating point field", raw_grant.replace('"max_runs_authorized": 1', '"max_runs_authorized": 1.0')),
            ("non-finite field", raw_grant.replace('"max_runs_authorized": 1', '"max_runs_authorized": NaN')),
            ("already decoded object", grant),
        ):
            names.append(reject(f"nc-13 raw input with {label}", lambda: reserve_grant(
                db_path, raw, signature, source, bindings, lambda: now)))
        with closing(sqlite3.connect(db_path)) as db:
            expect(db.execute("SELECT COUNT(*) FROM consumed_grants").fetchone() == (0,),
                   "malformed raw grant was consumed")

        ready = Barrier(2)
        def compete():
            ready.wait(timeout=3)
            try:
                reserve()
            except ContractError:
                return False
            return True

        with ThreadPoolExecutor(2) as workers:
            outcomes = list(workers.map(lambda _: compete(), range(2)))
        expect(sorted(outcomes) == [False, True], "concurrent grant consumption")
        names.append("nc-13 exactly one of two concurrent reservations committed")
        names.append(reject("nc-13 retry after lost response to committed reservation", reserve))
        with closing(sqlite3.connect(db_path)) as db:
            rows = db.execute("SELECT id, issuer, payload FROM consumed_grants").fetchall()
        expect(rows == [(grant["id"], source.issuer_key_sha256, digest(signing_bytes(grant)))],
               "durable consumed row mismatch")
    return names
