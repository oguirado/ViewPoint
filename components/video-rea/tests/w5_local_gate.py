"""Replay W5 qualification and verify retained laws, contracts and entry parity."""

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import site
import stat
import subprocess
import sys
import sysconfig
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
W67 = Path("/home/OPERATOR/Documentos/construct-rescate/build/rea/out/"
           "slothost-20261123/hostcore/w67-w5-cifix")
W67_PINS = {
    "CI_FAILURE.txt": "e9e193cf82d3bbd716194756a1826d741c6bf6aa602eb4d336b42787c3bffe06",
    "RESULT.json": "60dca87d581d1b07f557831352a6790429ec6f73c7cac383a147229800cdc253",
}
W5A = "3bdcbe92de463476a4d306ed6097ca53c5244822"
W5B = "1d1665116fdca4ae09be34c9b28be398cdefabfc"
RC2 = "a1fdc046be7cee00d04d4b6fc06eb8cf302bd094"
MAIN_FIX = "edbaf473e03a13295800abccd902f258032f5f1e"
DRAFT_BASE = "47ef47fbaacf5e5b0872f9970424b7c7aee1a415"
REA = "components/video-rea"
VP_DIRECT = "components/vp-direct"
RECEIVE_TEST = "integration.test_mvctl_core.CoreFixtureReceiveTests.test_barrier_waits_for_matching_verdict"
PARITY_TEST = "integration.test_mvctl_core.HeadlessEntryTests.test_entry_parity"
PARITY_ARGV = ("python3", "-B", "-m", "unittest", "-v", PARITY_TEST)
LEG_NAMES = ("w5a", "w5b")
SCOPE = "offline_fixture"
ENV = {
    "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8",
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
    "GIT_NO_REPLACE_OBJECTS": "1", "GIT_OPTIONAL_LOCKS": "0",
    "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "",
    "PYTHONDONTWRITEBYTECODE": "1", "CARGO_NET_OFFLINE": "true",
    "GOPROXY": "off", "GOSUMDB": "off", "GOTOOLCHAIN": "local",
    "npm_config_offline": "true", "npm_config_audit": "false",
    "npm_config_fund": "false",
}
SANDBOX_PREFLIGHT = "/usr/bin/true"
REA_SUITES = {
    "rea_compare": "slot_host/compare",
    "rea_projections": "slot_host/projections",
    "rea_runtime": "slot_host/runtime",
    "rea_slot_host": "slot_host",
    "rea_expose": "video_rea/expose/tests",
    "rea_component": "tests",
    "rea_contracts": "contracts/tests",
}
RETAINED_COMMANDS = {
    "laws_range": ("python3", "-B", "tools/check_laws.py", "--range"),
    "contracts": ("python3", "-B", "tools/check_contracts.py"),
}
COMMAND_EVIDENCE_SCHEMA = "rea.w5.command_evidence/v1"
COMMAND_BINDING_FIELDS = ("scope", "leg", "base", "head", "range", "rea_tree",
                          "archive_sha256", "owner_index_sha256")
PARITY_EVIDENCE_SCHEMA = "rea.w5.entry_parity_evidence/v1"
PARITY_RESULT_FIELDS = ("argv", "test", "core_sha256", "tests", "skipped", "test_outcome",
                        "returncode", "output_sha256")
MAX_REPORT_BYTES = 1 << 20
REQUIRED_CHECKS = {
    *RETAINED_COMMANDS, "assembly", "root_suite", "entry_parity",
    "secret_free", "gitleaks", "privacy_delta", "vp_direct_identity", *REA_SUITES,
}
QUALIFICATION_CHECK = "local_open_qualification"
QUALIFICATION_RECEIPT = "QUALIFICATION_RECEIPT.json"
QUALIFICATION_SCOPE = {"memory.high": 6 << 30, "memory.max": 8 << 30, "memory.swap.max": 0}
QUALIFICATION_CONTROLS = {
    "reference_cli", "candidate_mcp", "comparison_mcp", "denial_own_tenant", "cross_tenant_denial",
    "exact_start_retry", "exact_finish_retry", "conflicting_finish_retry", "lost_claim_no_spawn",
    "lost_claim_retry", "hold", "deletion", "recovery",
}
FROZEN_RECORD = "attempt_evidence_record.v0.3.schema.json"
FROZEN_INDEX = "rea_retention_index.v1.schema.json"

# The accepted receive test uses socketpair() alone. Replace its inherited
# Core build hooks only, then exercise the same barrier with each frame alone.
RECEIVE_REPLAY = r"""
import json
import socket
import sys
import unittest
from integration import test_mvctl_core as source

case = source.CoreFixtureReceiveTests
case.setUpClass = classmethod(lambda cls: None)
case.tearDownClass = classmethod(lambda cls: None)

class NonMatchingFrames(unittest.TestCase):
    def reject(self, message_id, body):
        fixture = case("test_barrier_waits_for_matching_verdict")
        daemon, core = socket.socketpair()
        self.addCleanup(daemon.close)
        self.addCleanup(core.close)
        fixture.use_daemon_socket(daemon)
        fixture.config = {"session_id": "mvctl-session"}
        fixture.seq = 0
        frame = source.make_envelope(
            msg_id=message_id, from_component="core", from_instance="core-cli",
            to_component="daemon", to_instance="daemon-cli", session_id="mvctl-session",
            seq=1, body=body,
        )
        core.sendall((json.dumps(frame) + "\n").encode())
        core.shutdown(socket.SHUT_WR)
        with self.assertRaisesRegex(AssertionError, "daemon closed before sending"):
            fixture.barrier()

    def test_keepalive_cannot_complete_barrier(self):
        self.reject("core-keepalive-1-1",
                    {"schema": "surface_request/v0.2", "op": "list", "params": {}})

    def test_foreign_proposal_cannot_complete_barrier(self):
        self.reject("core-1-1", {"schema": "action_verdict/v0.2", "proposal_id": "other",
                                "decision": "refused", "reason_code": "POLICY", "core_seq": 1})

suite = unittest.defaultTestLoader.loadTestsFromName(sys.argv[1])
suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(NonMatchingFrames))
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(not result.wasSuccessful())
"""


class GateStop(Exception):
    def __init__(self, status, reason, missing_pin=None):
        super().__init__(reason)
        self.status = status
        self.reason = reason
        self.missing_pin = missing_pin

    def report(self):
        result = {"status": self.status, "reason": self.reason}
        if self.missing_pin is not None:
            result["missing_pin"] = self.missing_pin
        return result


def require(condition, reason, status="FAIL", *, missing_pin=None):
    if not condition:
        raise GateStop(status, reason, missing_pin)


def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def record_bytes(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def check_hex(value, size):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{size}}}", value) is not None


def git(repo, *args, env=None):
    result = subprocess.run(
        ("git", "-C", str(repo), "-c", "core.hooksPath=/dev/null",
         "-c", "core.fsmonitor=false", *args),
        env=ENV if env is None else env, capture_output=True, text=True, timeout=120, check=False,
    )
    require(result.returncode == 0, "GIT_" + args[0].upper().replace("-", "_"))
    return result.stdout.strip()


def parents(repo, head):
    return git(repo, "rev-list", "--parents", "-n", "1", head).split()[1:]


def tree(repo, head, path, *, env=None):
    fields = git(repo, "ls-tree", head, "--", path, env=env).split()
    require(len(fields) == 4 and fields[1] == "tree" and fields[3] == path,
            "SUBTREE_ABSENT", "HOLD", missing_pin=path)
    return fields[2]


def has_ancestor(repo, head, ancestor=MAIN_FIX):
    result = subprocess.run(
        ("git", "-C", str(repo), "merge-base", "--is-ancestor", ancestor, head),
        env=ENV, capture_output=True, timeout=120, check=False,
    )
    require(result.returncode in (0, 1), "ANCESTRY_UNVERIFIED")
    return result.returncode == 0


def reopen_w67(directory):
    payloads = {}
    for name, digest in W67_PINS.items():
        path = directory / name
        require(path.is_file(), "W67_EVIDENCE_ABSENT", "HOLD")
        payloads[name] = path.read_bytes()
        require(hashlib.sha256(payloads[name]).hexdigest() == digest, "W67_EVIDENCE_CHANGED")
    excerpt = payloads["CI_FAILURE.txt"].decode()
    result = json.loads(payloads["RESULT.json"], object_pairs_hook=unique_object)
    cause = result["root_cause"]
    require("HeadlessEntryTests.test_entry_parity" in excerpt
            and "KeyError: 'reason_code'" in excerpt and "FAILED (errors=1)" in excerpt
            and cause["owner"] == "MAIN" and cause["main_head"] == DRAFT_BASE
            and result["w5a"]["head"] == W5A and result["w5b"]["head"] == W5B,
            "W67_EVIDENCE_SCOPE")
    return {
        "status": "REOPENED",
        "files": {str(directory / name): digest for name, digest in W67_PINS.items()},
        "main_owner": cause["owner"], "hosted_wire_frame": cause["hosted_wire_frame"],
        "hosted_failure": "HeadlessEntryTests.test_entry_parity: KeyError: 'reason_code'",
        "historical_gates": {name: result[name]["gates"] for name in LEG_NAMES},
    }


def archive(repo, head, destination, *paths):
    git(repo, "archive", "--format=tar", "-o", str(destination), head, "--", *paths)
    return sha256(destination)


def extract(archive_path, destination):
    destination.mkdir()
    with tarfile.open(archive_path) as contents:
        contents.extractall(destination, filter="data")


@dataclass(frozen=True)
class Checkout:
    repo: Path
    objects: Path | None

    @classmethod
    def from_archive(cls, repo, head, archive_path, dest):
        objects = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-path", "objects"))
        extract(archive_path, dest)
        git(dest, "init", "--quiet", "--template=")
        env = dict(ENV, GIT_ALTERNATE_OBJECT_DIRECTORIES=str(objects))
        git(dest, "update-ref", "--no-deref", "HEAD", head, env=env)
        git(dest, "read-tree", head, env=env)
        require(not git(dest, "status", "--porcelain", env=env), "ARCHIVE_NOT_PRISTINE")
        return cls(dest, objects)


def selected_unittest_result(output, test):
    method = test.rsplit(".", 1)[-1]
    name = re.escape(f"{method} ({test})".encode())
    selected = re.compile(name + rb" \.\.\. (ok|FAIL|ERROR|skipped(?: .*)?)")
    subtest = re.compile(rb"  " + name + rb" \(.*\) \.\.\. (FAIL|ERROR|skipped(?: .*)?)")
    totals = re.compile(rb"Ran (\d+) tests? in ")
    skips = re.compile(rb"(?:OK|FAILED) \([^\n]*\bskipped=(\d+)")
    count = skipped = selected_count = 0
    outcomes = set()
    for line in output:
        if match := totals.match(line):
            count = int(match[1])
        if match := skips.match(line):
            skipped = int(match[1])
        line = line.rstrip(b"\r\n")
        if match := selected.fullmatch(line):
            selected_count += 1
            outcomes.add(match[1].partition(b" ")[0])
        elif match := subtest.fullmatch(line):
            outcomes.add(match[1].partition(b" ")[0])
    if selected_count <= 1:
        for outcome in (b"ERROR", b"FAIL", b"skipped", b"ok"):
            if outcome in outcomes:
                return count, skipped, outcome.decode()
    return count, skipped, "unobserved"


class Sandbox:
    def __init__(self, scratch):
        self.scratch = scratch
        self.tmp = scratch / "tmp"
        self.tmp.mkdir(mode=0o700)
        (self.tmp / "shm").mkdir()
        (self.tmp / "home").mkdir(mode=0o700)
        site_paths = [sysconfig.get_path(key) for key in ("purelib", "platlib")]
        if site.ENABLE_USER_SITE:
            site_paths.insert(0, site.getusersitepackages())
        external = (Path(path).resolve() for path in site_paths if path)
        site_packages = dict.fromkeys(
            path for path in external if path.is_dir() and not path.is_relative_to("/usr")
        )
        self.site_mounts = {path: f"/inputs/site-packages-{n}" for n, path in enumerate(site_packages)}
        if self.site_mounts:
            # Child suites replace their environment. Use a standard site directory
            # so dependencies remain visible without inheriting PYTHONPATH or HOME.
            system_paths = map(Path, site.getsitepackages(["/usr"]))
            self.system_site = next((path for path in system_paths if path.is_dir()), None)
            require(self.system_site is not None, "OFFLINE_PYTHON_SITE_UNAVAILABLE", "HOLD")
            self.site_overlay = scratch / "site-packages"
            self.site_overlay.mkdir()
            lines = [*self.site_mounts.values(), "import site; site.addsitedir('/inputs/system-site')"]
            (self.site_overlay / "w5.pth").write_text("\n".join(lines) + "\n")
        require(all(shutil.which(tool, path=ENV["PATH"])
                    for tool in ("bwrap", "unshare", "ip", "setpriv")),
                "OFFLINE_SANDBOX_UNAVAILABLE", "HOLD")
        probe = self.run((SANDBOX_PREFLIGHT,))
        require(probe["returncode"] == 0, "OFFLINE_SANDBOX_UNAVAILABLE", "HOLD")

    def run(self, argv, *, checkout=None, core=None, gitleaks=None, pythonpath=None, qualification=None,
            retention=None, cwd="/repo", timeout=1200, output_path=None, tests=False,
            scan=False, pid_witness=False, selected_test=None):
        # Start with loopback alone, drop capabilities, then expose only system
        # programs, the exact checkout, and explicitly selected offline inputs.
        outer_namespace = ("--pid", "--kill-child", "--mount-proc") if pid_witness else ()
        # Expose discovery needs a parent PID namespace witness. Mount the outer
        # fixture namespace's procfs so host processes remain out of view.
        witness = ("--ro-bind", "/proc", "/inputs/outer-proc",
                   "--setenv", "AF_PROC_PIDNS_PROC", "/inputs/outer-proc",
                   "--setenv", "AF_PROC_BACKEND", "pidns") if pid_witness else ()
        sandbox_tmp = self.tmp
        if qualification:
            sandbox_tmp = qualification.parent / "tmp"
            sandbox_tmp.mkdir(mode=0o700)
            (sandbox_tmp / "shm").mkdir()
            (sandbox_tmp / "home").mkdir(mode=0o700)
        command = [
            "unshare", "--user", "--map-current-user", "--keep-caps", "--net", *outer_namespace, "--",
            "bash", "-ec",
            'ip link set lo up; exec setpriv --no-new-privs --inh-caps=-all '
            '--ambient-caps=-all --bounding-set=-all "$@"', "offline",
            "bwrap", "--unshare-pid", "--unshare-ipc", "--die-with-parent",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
            "--symlink", "usr/lib", "/lib", "--dev", "/dev", *witness, "--proc", "/proc",
            "--bind", str(sandbox_tmp), "/tmp", "--bind", str(sandbox_tmp / "shm"), "/dev/shm",
            "--setenv", "HOME", "/tmp/home", "--setenv", "TMPDIR", "/tmp",
            "--dir", "/repo", "--chdir", cwd,
        ]
        if Path("/lib64").is_symlink():
            command += ["--symlink", "usr/lib64", "/lib64"]
        if Path("/etc/alternatives").is_dir():
            command += ["--ro-bind", "/etc/alternatives", "/etc/alternatives"]
        if checkout:
            command += ["--ro-bind", str(checkout.repo), "/repo"]
            if checkout.objects:
                command += ["--ro-bind", str(checkout.objects), "/objects",
                            "--setenv", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "/objects"]
        if core:
            command += ["--ro-bind", str(core), "/inputs/core",
                        "--setenv", "MV_E2E_CORE_BIN", "/inputs/core"]
        if gitleaks:
            command += ["--ro-bind", str(gitleaks), "/inputs/gitleaks",
                        "--setenv", "GITLEAKS_BIN", "/inputs/gitleaks"]
        if retention:
            command += ["--ro-bind", str(retention), "/inputs/retention",
                        "--setenv", "REA_RETENTION_SRC", "/inputs/retention"]
        if qualification:
            command += ["--bind", str(qualification), "/qualification",
                        "--ro-bind", "/sys/fs/cgroup", "/sys/fs/cgroup"]
        for path, mount in self.site_mounts.items():
            command += ["--ro-bind", str(path), mount]
        if self.site_mounts:
            command += ["--ro-bind", str(self.system_site), "/inputs/system-site",
                        "--ro-bind", str(self.site_overlay), str(self.system_site)]
        if pythonpath:
            command += ["--setenv", "PYTHONPATH", pythonpath]
        output_path = output_path or self.scratch / "gate.log"
        try:
            with output_path.open("wb") as output:
                proc = subprocess.run([*command, "--", *argv], env=ENV, stdin=subprocess.DEVNULL,
                                      stdout=output, stderr=subprocess.PIPE if scan else subprocess.STDOUT,
                                      timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return {"status": "FAIL", "reason": "TIMEOUT", "returncode": None, "argv": list(argv),
                    "output_sha256": sha256(output_path)}
        result = {"status": "PASS" if proc.returncode == 0 else "FAIL", "returncode": proc.returncode,
                  "argv": list(argv), "output_sha256": sha256(output_path)}
        if tests:
            with output_path.open("rb") as output:
                if selected_test:
                    count, skipped_count, outcome = selected_unittest_result(output, selected_test)
                    result["test_outcome"] = outcome
                else:
                    output.seek(max(0, output_path.stat().st_size - 16384))
                    tail = output.read()
                    totals = re.findall(rb"^Ran (\d+) tests? in ", tail, re.M)
                    skipped = re.findall(rb"^(?:OK|FAILED) \([^\n]*\bskipped=(\d+)", tail, re.M)
                    count = int(totals[-1]) if totals else 0
                    skipped_count = int(skipped[-1]) if skipped else 0
            result.update(tests=count, skipped=skipped_count)
            if proc.returncode == 0 and count <= skipped_count:
                result.update(status="FAIL", reason="NO_TESTS_EXECUTED")
            elif proc.returncode == 0 and skipped_count:
                with output_path.open("rb") as output:
                    if any(re.search(rb" \.\.\. skipped ['\"]owner-pending: T01\b", line)
                           for line in output):
                        reason = "RETENTION_TESTS_SKIPPED" if retention else "RETENTION_FIXTURE_ABSENT"
                        result.update(status="HOLD", reason=reason)
        if proc.stderr is not None:
            result["summary"] = proc.stderr.decode(errors="replace").strip()
        return result


def stage_executable(source, digest, destination, name):
    require(source is not None and source.is_file(), name + "_ABSENT", "HOLD", missing_pin=name)
    require(check_hex(digest, 64), name + "_PIN_ABSENT", "HOLD", missing_pin=name + "_SHA256")
    require(os.access(source, os.X_OK), name + "_NOT_EXECUTABLE")
    shutil.copyfile(source, destination)
    require(sha256(destination) == digest, name + "_DIGEST_MISMATCH")
    destination.chmod(0o500)
    return destination


def historical_replay(sandbox, repo, head, core=None, core_sha256=None):
    require(head == RC2, "RC2_HEAD_MISMATCH")
    require(has_ancestor(repo, head), "RC2_MAIN_FIX_MISSING")
    target = sandbox.scratch / "rc2"
    tar = sandbox.scratch / "rc2.tar"
    # Keep the historical probe small when the parity binary is absent.
    paths = () if core and core.is_file() and check_hex(core_sha256, 64) else (
        "agents", "tests/integration/test_mvctl_core.py",
    )
    digest = archive(repo, head, tar, *paths)
    extract(tar, target)
    checkout = Checkout(target, None)
    barrier = sandbox.run(
        ("python3", "-B", "-c", RECEIVE_REPLAY, RECEIVE_TEST),
        checkout=checkout, pythonpath="tests", timeout=60, tests=True,
    )
    del barrier["argv"]
    barrier["test"] = RECEIVE_TEST
    barrier["controls"] = ["test_keepalive_cannot_complete_barrier", "test_foreign_proposal_cannot_complete_barrier"]
    if barrier.get("tests") != 3 or barrier.get("skipped"):
        barrier.update(status="FAIL", reason="INCOMPLETE_BARRIER_REPLAY")
    try:
        pinned_core = stage_executable(core, core_sha256, sandbox.scratch / "rc2-core", "RC2_CORE_BINARY")
        parity = entry_parity(sandbox, checkout, pinned_core, core_sha256)
    except GateStop as stop:
        parity = stop.report()
    return {
        "scope": "rc2_comparison", "head": head, "parents": parents(repo, head),
        "archive_sha256": digest, "archive_paths": list(paths) or ["."],
        "main_fix": MAIN_FIX, "main_fix_is_ancestor": True,
        "barrier": barrier, "entry_parity": parity,
    }


def entry_parity(sandbox, checkout, core, core_sha256, *, binding=None):
    selection = {"selected_test": PARITY_TEST} if binding is not None else {}
    result = sandbox.run(PARITY_ARGV, checkout=checkout, core=core, pythonpath="tests",
                         tests=True, timeout=120, **selection)
    result["core_sha256"] = core_sha256
    if binding is not None:
        result["test"] = PARITY_TEST
        if result.get("reason") == "TIMEOUT":
            result.update(tests=None, skipped=None, test_outcome=None)
        return retain_parity_result(binding, result)
    if result.get("tests") != 1 or result.get("skipped"):
        result.update(status="FAIL", reason="INCOMPLETE_ENTRY_PARITY")
    return result


def load_owner_index(path, expected_digest):
    require(path is not None and path.is_file(), "OWNER_INDEX_ABSENT", "HOLD", missing_pin="owner_index")
    require(check_hex(expected_digest, 64), "OWNER_INDEX_PIN_ABSENT", "HOLD", missing_pin="owner_index_sha256")
    # Read once so the bytes parsed are exactly the bytes whose pin was supplied.
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected_digest, "OWNER_INDEX_CHANGED")
    try:
        index = json.loads(data, object_pairs_hook=unique_object)
    except ValueError:
        raise GateStop("FAIL", "INVALID_OWNER_INDEX") from None
    require(isinstance(index, dict) and index.get("scope") == SCOPE
            and check_hex(index.get("base"), 40), "INVALID_OWNER_INDEX")
    legs = index.get("legs")
    require(isinstance(legs, dict) and set(legs) <= set(LEG_NAMES), "INVALID_OWNER_INDEX")
    require(check_hex(index.get("gitleaks_sha256"), 64), "GITLEAKS_BINARY_PIN_ABSENT", "HOLD",
            missing_pin="gitleaks_sha256")
    if "retention_archive_sha256" in index:
        require(check_hex(index["retention_archive_sha256"], 64), "RETENTION_FIXTURE_PIN_ABSENT", "HOLD",
                missing_pin="retention_archive_sha256")
    return index


def owner_binding(label, index, owner_sha256):
    base, legs = index["base"], index["legs"]
    require(label in legs, "OWNER_INDEX_MISSING_LEG", "HOLD", missing_pin=f"legs.{label}")
    pin = legs[label]
    require(isinstance(pin, dict), "INVALID_OWNER_LEG")
    for name, size in (("head", 40), ("rea_tree", 40), ("archive_sha256", 64), ("core_sha256", 64)):
        absent = name not in pin or pin[name] is None
        require(not absent, "OWNER_LEG_PIN_ABSENT", "HOLD", missing_pin=f"legs.{label}.{name}")
        require(check_hex(pin[name], size), "INVALID_OWNER_LEG")
    head = pin["head"]
    expected_range = f"{base}..{head}"
    require(pin.get("range") == expected_range, "STALE_LAWS_RANGE")
    return {
        "scope": SCOPE, "leg": label, "owner_index_sha256": owner_sha256,
        "draft_head": {"w5a": W5A, "w5b": W5B}[label],
        "base": base, "head": head, "parents": [base if label == "w5a" else legs["w5a"]["head"]],
        "range": expected_range, "rea_tree": pin["rea_tree"], "archive_sha256": pin["archive_sha256"],
        "core_sha256": pin["core_sha256"], "gitleaks_sha256": index["gitleaks_sha256"],
        "retention_archive_sha256": index.get("retention_archive_sha256", "AUSENTE"),
        "main_fix": MAIN_FIX, "main_fix_is_ancestor": True,
    }


def candidate_topology(repo, label, index, owner_sha256):
    binding = owner_binding(label, index, owner_sha256)
    base, head = binding["base"], git(repo, "rev-parse", "HEAD")
    require(head == binding["head"] and head not in {base, RC2, W5A, W5B}, "CANDIDATE_HEAD_MISMATCH")
    require(parents(repo, head) == binding["parents"], label.upper() + "_PARENT_MISMATCH")
    require(has_ancestor(repo, base) and has_ancestor(repo, head), "MAIN_FIX_NOT_ANCESTOR")
    require(git(repo, "rev-parse", "--is-shallow-repository") == "false", "SHALLOW_CANDIDATE")
    require(not git(repo, "status", "--porcelain", "--untracked-files=normal"), "DIRTY_CANDIDATE")
    require(tree(repo, head, REA) == binding["rea_tree"], "REA_SUBTREE_MISMATCH")
    return binding


def command_argv(name, binding):
    argv = RETAINED_COMMANDS[name]
    return (*argv, binding["range"]) if name == "laws_range" else argv


def command_evidence(binding, name, result):
    argv = list(command_argv(name, binding))
    require(result.get("argv") == argv, "COMMAND_ARGV_MISMATCH")
    rc, reason = result.get("returncode"), result.get("reason")
    require("returncode" in result and
            ((type(rc) is int and -255 <= rc <= 255 and reason is None)
             or (rc is None and reason == "TIMEOUT")), "COMMAND_EXIT_INVALID")
    require(result.get("status") == ("PASS" if rc == 0 else "FAIL"), "COMMAND_STATUS_EXIT_MISMATCH")
    require(check_hex(result.get("output_sha256"), 64), "COMMAND_OUTPUT_DIGEST_INVALID")
    return {
        "schema": COMMAND_EVIDENCE_SCHEMA, "check": name,
        "binding": {field: binding[field] for field in COMMAND_BINDING_FIELDS},
        "argv": argv, "returncode": rc, "reason": reason, "output_sha256": result["output_sha256"],
    }


def retain_command_result(binding, name, result):
    evidence = command_evidence(binding, name, result)
    check = {field: evidence[field] for field in ("argv", "returncode", "output_sha256")}
    check.update(status=result["status"], evidence=evidence,
                 evidence_sha256=hashlib.sha256(record_bytes(evidence)).hexdigest())
    if evidence["reason"] is not None:
        check["reason"] = evidence["reason"]
    return check


def verify_command_result(binding, name, check):
    require(isinstance(check, dict), "COMMAND_RESULT_INVALID")
    require(check.get("evidence") is not None, "COMMAND_EVIDENCE_ABSENT", "HOLD",
            missing_pin=f"legs.{binding['leg']}.checks.{name}.evidence")
    expected = retain_command_result(binding, name, check)
    evidence = check["evidence"]
    require(isinstance(evidence, dict) and evidence.get("binding") == expected["evidence"]["binding"]
            and evidence.get("check") == name, "COMMAND_EVIDENCE_BINDING_MISMATCH")
    # Compare canonical bytes so JSON boolean and integer exit values stay distinct.
    require(record_bytes(evidence) == record_bytes(expected["evidence"]), "COMMAND_EVIDENCE_RESULT_MISMATCH")
    require(check.get("evidence_sha256") == expected["evidence_sha256"],
            "COMMAND_EVIDENCE_DIGEST_MISMATCH")
    require(check.keys() == expected.keys(), "COMMAND_RESULT_INVALID")


def retain_parity_result(binding, result):
    require(result.get("argv") == list(PARITY_ARGV) and result.get("test") == PARITY_TEST,
            "ENTRY_PARITY_INVOCATION_MISMATCH")
    require(result.get("core_sha256") == binding["core_sha256"], "ENTRY_PARITY_CORE_MISMATCH")
    require(check_hex(result.get("output_sha256"), 64), "ENTRY_PARITY_OUTPUT_DIGEST_INVALID")
    require(all(field in result for field in PARITY_RESULT_FIELDS), "ENTRY_PARITY_RESULT_INVALID")
    rc, tests, skipped, outcome = (result[field] for field in ("returncode", "tests", "skipped", "test_outcome"))
    if rc is None:
        require(tests is None and skipped is None and outcome is None, "ENTRY_PARITY_OBSERVATION_INVALID")
        status, reason = "FAIL", "TIMEOUT"
    else:
        require(type(rc) is int and -255 <= rc <= 255, "ENTRY_PARITY_EXIT_INVALID")
        require(type(tests) is int and tests >= 0 and type(skipped) is int and skipped >= 0
                and outcome in ("ok", "skipped", "FAIL", "ERROR", "unobserved"),
                "ENTRY_PARITY_OBSERVATION_INVALID")
        if rc != 0 and tests == 1 and outcome in ("FAIL", "ERROR"):
            status, reason = "FAIL", None
        elif tests == 1 and skipped == 0 and outcome == "ok":
            status, reason = ("PASS" if rc == 0 else "FAIL"), None
        else:
            status, reason = "FAIL", "INCOMPLETE_ENTRY_PARITY"
    observed = {field: result[field] for field in PARITY_RESULT_FIELDS}
    evidence = {
        "schema": PARITY_EVIDENCE_SCHEMA,
        "check": "entry_parity",
        "binding": {field: binding[field] for field in (*COMMAND_BINDING_FIELDS, "parents")},
        **observed,
        "reason": reason,
    }
    check = {**observed, "status": status, "evidence": evidence,
             "evidence_sha256": hashlib.sha256(record_bytes(evidence)).hexdigest()}
    if reason is not None:
        check["reason"] = reason
    return check


def verify_parity_result(binding, check):
    pin = f"legs.{binding['leg']}.checks.entry_parity"
    require(check is not None, "ENTRY_PARITY_EVIDENCE_ABSENT", "HOLD", missing_pin=pin)
    require(isinstance(check, dict), "ENTRY_PARITY_RESULT_INVALID")
    for field in ("evidence", "evidence_sha256"):
        require(check.get(field) is not None, "ENTRY_PARITY_EVIDENCE_ABSENT", "HOLD",
                missing_pin=f"{pin}.{field}")
    expected = retain_parity_result(binding, check)
    evidence = check["evidence"]
    require(isinstance(evidence, dict) and evidence.get("binding") == expected["evidence"]["binding"],
            "ENTRY_PARITY_EVIDENCE_BINDING_MISMATCH")
    require(check.get("status") == expected["status"], "ENTRY_PARITY_STATUS_MISMATCH")
    require(record_bytes(evidence) == record_bytes(expected["evidence"]), "ENTRY_PARITY_EVIDENCE_RESULT_MISMATCH")
    require(check["evidence_sha256"] == expected["evidence_sha256"], "ENTRY_PARITY_EVIDENCE_DIGEST_MISMATCH")
    require(check.keys() == expected.keys() and check.get("reason") == expected.get("reason"),
            "ENTRY_PARITY_RESULT_INVALID")


def receipt_status(binding, receipt, required_checks, *, allow_missing_parity=False):
    require(receipt.get("binding") == binding, "CANDIDATE_RECEIPT_BINDING_MISMATCH")
    checks = receipt.get("checks", {})
    require(isinstance(checks, dict) and (set(checks) | {"entry_parity"}) == required_checks,
            "CANDIDATE_RECEIPT_MISSING_CHECK", "HOLD")
    for name in RETAINED_COMMANDS:
        verify_command_result(binding, name, checks[name])
    require(all(isinstance(check, dict) and check.get("status") in ("PASS", "FAIL", "HOLD")
                for check in checks.values()), "CANDIDATE_CHECK_STATUS_INVALID")
    missing_parity = None
    try:
        verify_parity_result(binding, checks.get("entry_parity"))
    except GateStop as stop:
        if not allow_missing_parity or stop.reason != "ENTRY_PARITY_EVIDENCE_ABSENT":
            raise
        missing_parity = stop
    verdicts = {check["status"] for check in checks.values()}
    status = "FAIL" if "FAIL" in verdicts else "HOLD" if verdicts != {"PASS"} else "PASS"
    return status, missing_parity


def qualification_binding(binding, accepted_w5a, digest):
    parent = accepted_w5a["binding"]["head"]
    require(binding["parents"] == [parent], "W5B_PARENT_MISMATCH")
    return {
        **binding,
        "accepted_w5a_head": parent,
        "accepted_w5a_receipt_sha256": hashlib.sha256(record_bytes(accepted_w5a)).hexdigest(),
        "qualification_receipt_sha256": digest,
    }


def qualification_status(binding, receipt, accepted_w5a, *, allow_missing_parity=False):
    status, missing_parity = receipt_status(binding, receipt, REQUIRED_CHECKS | {QUALIFICATION_CHECK},
                                            allow_missing_parity=allow_missing_parity)
    check = receipt["checks"][QUALIFICATION_CHECK]
    if check["status"] == "PASS":
        bound = check.get("binding")
        require(isinstance(bound, dict), "QUALIFICATION_RECEIPT_BINDING_MISMATCH")
        digest = bound.get("qualification_receipt_sha256")
        require(check_hex(digest, 64) and check.get("scope") == SCOPE
                and bound == qualification_binding(binding, accepted_w5a, digest),
                "QUALIFICATION_RECEIPT_BINDING_MISMATCH")
    return status, missing_parity


def receipt_set(bindings, receipts):
    require(set(bindings) == set(receipts) == set(LEG_NAMES), "ASSEMBLY_MISSING_LEG", "HOLD")
    status, _ = receipt_status(bindings["w5a"], receipts["w5a"], REQUIRED_CHECKS)
    if status == "PASS":
        status, _ = qualification_status(bindings["w5b"], receipts["w5b"], receipts["w5a"])
    return {"status": status, "scope": SCOPE, "legs": receipts}


def verify_precheck_hold(label, binding, receipt):
    if "binding" in receipt:
        require(receipt["binding"] == binding, "CANDIDATE_RECEIPT_BINDING_MISMATCH")
    core = label.upper() + "_CORE_BINARY"
    allowed = (
        GateStop("HOLD", "ASSEMBLY_MISSING_LEG", label).report(),
        GateStop("HOLD", "SUBTREE_ABSENT", REA).report(),
        {**GateStop("HOLD", core + "_ABSENT", core).report(), "binding": binding},
    )
    require(receipt in allowed, "COMMAND_EVIDENCE_ABSENT", "HOLD")


def combine_statuses(*statuses):
    if "FAIL" in statuses:
        return "FAIL"
    return "HOLD" if "HOLD" in statuses else "PASS"


def reopen_command_readback(path, owner_index, owner_sha256):
    index = load_owner_index(owner_index, owner_sha256)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise GateStop("HOLD", "COMMAND_REPORT_ABSENT") from None
    except OSError:
        raise GateStop("FAIL", "COMMAND_REPORT_INVALID") from None
    with os.fdopen(fd, "rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "COMMAND_REPORT_INVALID")
        data = stream.read(MAX_REPORT_BYTES + 1)
    require(len(data) <= MAX_REPORT_BYTES, "COMMAND_REPORT_TOO_LARGE")
    report = json.loads(data, object_pairs_hook=unique_object)
    require(isinstance(report, dict) and report.get("scope") == SCOPE and report.get("hosted_ci") == "AUSENTE"
            and report.get("status") in ("PASS", "HOLD", "FAIL"), "COMMAND_REPORT_INVALID")
    candidate = report.get("candidate")
    require(isinstance(candidate, dict) and candidate.get("scope") == SCOPE, "COMMAND_REPORT_INVALID")
    receipts = candidate.get("legs")
    require(isinstance(receipts, dict) and set(receipts) == set(LEG_NAMES)
            and all(isinstance(receipt, dict) for receipt in receipts.values()), "COMMAND_REPORT_INVALID")
    verified = {}
    missing_parity_by_leg = {}
    for label in LEG_NAMES:
        receipt = receipts[label]
        # The validated historical W5a status determines whether W5b could start.
        if label == "w5b" and receipts["w5a"]["status"] != "PASS":
            require(receipt == {"status": "UNSTARTED"}, "W5B_STARTED_WITHOUT_W5A_PASS")
            verified[label] = receipt
            break
        try:
            binding = owner_binding(label, index, owner_sha256)
        except GateStop as stop:
            if stop.status != "HOLD" or receipt != stop.report():
                raise
            verified[label] = {"status": "HOLD"}
            continue
        if "checks" not in receipt:
            if label == "w5a" and receipt == {"status": "UNSTARTED"}:
                reason = candidate.get("reason")
                require(reason in ("ASSEMBLY_ABSENT", "ASSEMBLY_MISSING_LEG") and candidate == {
                    **GateStop("HOLD", reason, label).report(), "scope": SCOPE, "legs": receipts,
                }, "COMMAND_EVIDENCE_ABSENT", "HOLD")
                verified[label] = receipt
            else:
                verify_precheck_hold(label, binding, receipt)
                verified[label] = {"status": "HOLD"}
            continue
        checks = receipt["checks"]
        if label == "w5b" and isinstance(checks, dict) and QUALIFICATION_CHECK in checks:
            status, missing_parity = qualification_status(binding, receipt, receipts["w5a"],
                                                          allow_missing_parity=True)
        else:
            status, missing_parity = receipt_status(binding, receipt, REQUIRED_CHECKS, allow_missing_parity=True)
            require(label == "w5a" or status != "PASS", "QUALIFICATION_EVIDENCE_ABSENT", "HOLD")
        require(receipt.get("status") == status, "CANDIDATE_RECEIPT_STATUS_MISMATCH")
        retained = {name: checks[name] for name in RETAINED_COMMANDS}
        verified[label] = {"status": status, "checks": retained}
        if missing_parity is None:
            retained["entry_parity"] = checks["entry_parity"]
        else:
            missing_parity_by_leg[label] = missing_parity
    status = receipts["w5a"]["status"]
    if status == "PASS":
        status = receipts["w5b"]["status"]
    elif status == "UNSTARTED":
        status = "HOLD"
    require(candidate.get("status") == status, "CANDIDATE_RECEIPT_STATUS_MISMATCH")
    rc2 = report.get("rc2")
    require(isinstance(rc2, dict), "COMMAND_REPORT_INVALID")
    rc2_checks = (rc2.get("barrier"), rc2.get("entry_parity"))
    require(all(isinstance(check, dict) and check.get("status") in ("PASS", "HOLD", "FAIL")
                for check in rc2_checks), "COMMAND_REPORT_INVALID")
    recorded_status = combine_statuses(status, *(check["status"] for check in rc2_checks))
    require(report["status"] == recorded_status, "COMMAND_REPORT_STATUS_MISMATCH")

    for label, missing_parity in missing_parity_by_leg.items():
        if verified[label]["status"] != "FAIL":
            verified[label].update(missing_parity.report())
    disposition = {"status": recorded_status}
    if missing_parity_by_leg and recorded_status != "FAIL":
        disposition = next(iter(missing_parity_by_leg.values())).report()
    return {**disposition, "legs": verified}


def privacy_scan(sandbox, checkout, name, *, base=None):
    path = sandbox.scratch / (name + ".tsv")
    result = sandbox.run(("bash", "tools/check_public.sh"), checkout=checkout, output_path=path, scan=True)
    require(result["returncode"] in (0, 1), "PRIVACY_SCAN_UNAVAILABLE")
    rows = [line.split("\t", 2) for line in path.read_text().splitlines()]
    summary = result.pop("summary")
    require(result["returncode"] == int(bool(rows)) and
            summary.startswith(f"check_public: {len(rows)} finding(s) ") and summary.endswith("history on"),
            "PRIVACY_SCAN_INCOMPLETE")
    result["status"] = "COMPLETE"
    introduced = None
    if base is not None and any(coordinate.startswith("history:") for _, coordinate, _ in rows):
        env = ENV if checkout.objects is None else dict(ENV, GIT_ALTERNATE_OBJECT_DIRECTORIES=str(checkout.objects))
        objects = git(checkout.repo, "rev-list", "--objects", "--no-object-names", f"{base}..HEAD", env=env)
        # The scanner abbreviates blob IDs to ten characters in history rows.
        introduced = {oid[:10] for oid in objects.splitlines()}
    findings = Counter()
    for rule, coordinate, detail in rows:
        location, line = coordinate.rsplit(":", 1)
        if location.startswith("history:"):
            oid = location.rsplit("@", 1)[-1]
            require(check_hex(oid, 10), "PRIVACY_SCAN_INCOMPLETE")
            if introduced is None or oid in introduced:
                findings[(rule, location, line, detail)] += 1
        elif location == "git-metadata":
            findings[(rule, location, "", detail)] += 1
        else:
            lines = (checkout.repo / location).read_text(errors="replace").splitlines()
            findings[(rule, location, lines[int(line) - 1] if lines else "", detail)] += 1
    return findings, result


def rea_suite_command(suite):
    top_level = () if suite == "tests" else ("-t", ".")
    return ("python3", "-B", "-m", "unittest", "discover", "-s", suite, *top_level,
            "-p", "test_*.py", "-v")


def candidate_checks(sandbox, checkout, binding, core, gitleaks, baseline, retention=None):
    def run(argv, **kwargs):
        return sandbox.run(argv, checkout=checkout, core=core, gitleaks=gitleaks,
                           retention=retention, **kwargs)

    checks = {}
    for name in RETAINED_COMMANDS:
        with tempfile.TemporaryDirectory(prefix=name + "-", dir=sandbox.scratch) as directory:
            result = run(command_argv(name, binding), output_path=Path(directory) / "command.log")
        checks[name] = retain_command_result(binding, name, result)
    checks.update({
        "entry_parity": entry_parity(sandbox, checkout, core, binding["core_sha256"], binding=binding),
        "root_suite": run(("python3", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"),
                          pythonpath="tests", tests=True, timeout=2400),
        "secret_free": run(("python3", "-B", "-m", "unittest", "discover", "-s",
                            ".github/workflows", "-p", "test_secret_free.py", "-v"), tests=True),
        "gitleaks": run(("/inputs/gitleaks", "detect", "--source", "/repo",
                         "--config", "/repo/.gitleaks.toml", "--redact", "--no-banner")),
    })
    assembly = ".github/workflows/vendored_assembly.py"
    missing = next((path for path in ("deps.lock", assembly) if not (checkout.repo / path).is_file()), None)
    checks["assembly"] = (run(("python3", "-B", assembly)) if missing is None else
                          GateStop("HOLD", "ASSEMBLY_INPUT_ABSENT", missing).report())
    for name, suite in REA_SUITES.items():
        checks[name] = run(rea_suite_command(suite), cwd="/repo/" + REA,
                           pythonpath="/repo/" + REA, tests=True, pid_witness=name == "rea_expose")
    try:
        nominal, nominal_result = baseline
        findings, result = privacy_scan(sandbox, checkout, binding["leg"], base=binding["base"])
        new = sum((findings - nominal).values())
        checks["privacy_delta"] = {"status": "FAIL" if new else "PASS", "new_findings": new,
                                   "base_scan": nominal_result, "candidate_scan": result}
    except GateStop as stop:
        checks["privacy_delta"] = stop.report()
    objects_env = dict(ENV, GIT_ALTERNATE_OBJECT_DIRECTORIES=str(checkout.objects))
    direct_base = tree(checkout.repo, binding["base"], VP_DIRECT, env=objects_env)
    direct_head = tree(checkout.repo, binding["head"], VP_DIRECT, env=objects_env)
    checks["vp_direct_identity"] = {"status": "PASS" if direct_base == direct_head else "FAIL",
                                    "base_tree": direct_base, "head_tree": direct_head}
    return checks


def retention_tree_sha256(root):
    """Hash sorted JSON lines of path, kind, permissions, and file digest or link target."""
    root = root.resolve()
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        mode = path.lstat().st_mode
        if stat.S_ISREG(mode):
            kind, value = "file", sha256(path)
        elif stat.S_ISDIR(mode):
            kind, value = "directory", None
        elif stat.S_ISLNK(mode):
            kind, value = "symlink", os.readlink(path)
            require(not Path(value).is_absolute() and path.resolve().is_relative_to(root),
                    "RETENTION_FIXTURE_INVALID_ENTRY")
        else:
            raise GateStop("FAIL", "RETENTION_FIXTURE_INVALID_ENTRY")
        row = (path.relative_to(root).as_posix(), kind, stat.S_IMODE(mode), value)
        digest.update((json.dumps(row, separators=(",", ":")) + "\n").encode())
    return digest.hexdigest()


def stage_retention(source, digest, scratch):
    if source is None:
        require(digest is None, "RETENTION_FIXTURE_ABSENT", "HOLD")
        return None
    require(source.is_file() or source.is_dir(), "RETENTION_FIXTURE_ABSENT", "HOLD",
            missing_pin="retention_archive")
    require(check_hex(digest, 64), "RETENTION_FIXTURE_PIN_ABSENT", "HOLD",
            missing_pin="retention_archive_sha256")
    dest = scratch / "retention"
    if source.is_dir():
        shutil.copytree(source, dest, symlinks=True)
        require(retention_tree_sha256(dest) == digest, "RETENTION_FIXTURE_DIGEST_MISMATCH")
    else:
        incoming = scratch / "retention.tar"
        shutil.copyfile(source, incoming)
        require(sha256(incoming) == digest, "RETENTION_FIXTURE_DIGEST_MISMATCH")
        extract(incoming, dest)
    require((dest / "retention_service/server/test_e2e.py").is_file(), "RETENTION_FIXTURE_INCOMPLETE")
    return dest


def qualification_inputs(checkout, retention):
    component = checkout.repo / REA
    profile = component / "contracts/evidence/rea.slot_evidence_profile_v1.schema.json"
    config_path = component / "slot_host/retention.local-open.v1.json"
    for path in (component / "slot_host/qualify/__main__.py", profile, config_path):
        require(path.is_file(), "ASSEMBLY_INPUT_ABSENT", "HOLD",
                missing_pin=path.relative_to(checkout.repo).as_posix())
    config = json.loads(config_path.read_bytes(), object_pairs_hook=unique_object)
    profile_pin = {"id": "rea.slot_evidence_profile/v1", "sha256": sha256(profile)}
    require(config["profile"] == profile_pin, "QUALIFICATION_PROFILE_PIN_MISMATCH")
    frozen = retention / "retention_service/contracts/frozen"
    manifest = frozen / "FROZEN_SHA256SUMS"
    schemas = ("attempt_evidence_record.v0.2.schema.json", FROZEN_RECORD, FROZEN_INDEX)
    for path in (manifest, *(frozen / name for name in schemas)):
        require(path.is_file(), "RETENTION_FIXTURE_INCOMPLETE", "HOLD",
                missing_pin=path.relative_to(retention).as_posix())
    frozen_pins = {name: sha256(frozen / name) for name in schemas}
    rea_sources = {path.relative_to(component).as_posix(): sha256(path)
                   for area in ("qualify", "runtime", "projections", "compare")
                   for path in (component / "slot_host" / area).glob("*.py")}
    tools_sources = {path.relative_to(retention).as_posix(): sha256(path)
                     for path in (retention / "retention_service").rglob("*.py")}
    revisions = {
        "rea_source_sha256": hashlib.sha256(record_bytes(rea_sources)).hexdigest(),
        "tools": config["tools_revision"],
        "tools_source_sha256": hashlib.sha256(record_bytes(tools_sources)).hexdigest(),
        "tools_frozen_manifest_sha256": sha256(manifest),
        "tools_frozen_sha256": frozen_pins,
    }
    pins = {"profile": profile_pin, "route": config["successor_route"], "witness_module": config["witness_module"],
            "record": frozen_pins[FROZEN_RECORD], "index": frozen_pins[FROZEN_INDEX]}
    return revisions, pins


def reopen_qualification(path, created_ns, revisions, pins):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise GateStop("FAIL", "QUALIFICATION_OUTPUT_ABSENT") from None
    except OSError:
        raise GateStop("FAIL", "QUALIFICATION_OUTPUT_INVALID") from None
    with os.fdopen(fd, "rb") as stream:
        entry = os.fstat(stream.fileno())
        require(stat.S_ISREG(entry.st_mode), "QUALIFICATION_OUTPUT_INVALID")
        require(entry.st_mtime_ns >= created_ns, "QUALIFICATION_OUTPUT_STALE")
        data = stream.read()
    try:
        receipt = json.loads(data, object_pairs_hook=unique_object)
    except ValueError:
        raise GateStop("FAIL", "QUALIFICATION_OUTPUT_INVALID") from None
    require(isinstance(receipt, dict) and receipt.get("schema") == "rea.retention.qualification/v1"
            and receipt.get("scope") == QUALIFICATION_SCOPE, "QUALIFICATION_OUTPUT_INVALID")
    measured = receipt.get("revisions")
    require(isinstance(measured, dict) and all(measured.get(key) == value for key, value in revisions.items())
            and receipt.get("pins") == pins, "QUALIFICATION_COMPONENT_PIN_MISMATCH")
    controls = receipt.get("controls")
    require(isinstance(controls, dict) and set(controls) == QUALIFICATION_CONTROLS
            and all(isinstance(row, dict) and row.get("verdict") == "pass"
                    and isinstance(row.get("evidence"), dict) and row["evidence"] for row in controls.values()),
            "QUALIFICATION_CONTROLS_INCOMPLETE")
    retained = receipt.get("live_receipts")
    require(isinstance(retained, list) and len(retained) == 4 and all(isinstance(row, dict) for row in retained),
            "QUALIFICATION_READBACK_INCOMPLETE")
    refs = [row.get("receipt_ref") for row in retained]
    require(all(isinstance(ref, str) and re.fullmatch(r"rcp_[0-9a-f]{32}", ref) for ref in refs)
            and len(set(refs)) == len(refs) and controls["recovery"]["evidence"].get("inspector_receipts") == refs,
            "QUALIFICATION_READBACK_INCOMPLETE")
    pending = receipt.get("unresolved_claim")
    require(isinstance(pending, dict) and pending.get("state") == "unknown" and pending.get("launch_claimed") is True,
            "QUALIFICATION_READBACK_INCOMPLETE")
    return hashlib.sha256(data).hexdigest()


def qualify_w5b(sandbox, checkout, binding, accepted_w5a, retention):
    result = {"scope": SCOPE}
    try:
        revisions, pins = qualification_inputs(checkout, retention)
        revisions["rea"] = binding["head"]
        with tempfile.TemporaryDirectory(prefix="w5b-qualification-", dir=sandbox.scratch) as directory:
            output = Path(directory) / "output"
            output.mkdir(mode=0o700)
            created_ns = output.stat().st_mtime_ns
            result.update(sandbox.run(("python3", "-B", "-m", "slot_host.qualify", "--out",
                                       "/qualification/" + QUALIFICATION_RECEIPT), checkout=checkout,
                                      cwd="/repo/" + REA, retention=retention, qualification=output))
            if result["status"] == "PASS":
                require(result["returncode"] == 0, "QUALIFICATION_COMMAND_FAILED")
                digest = reopen_qualification(output / QUALIFICATION_RECEIPT, created_ns, revisions, pins)
                result["binding"] = qualification_binding(binding, accepted_w5a, digest)
                result["deployment"] = {"revisions": revisions, "pins": pins}
    except GateStop as stop:
        result.update(stop.report())
    return result


def qualify(sandbox, args):
    require(args.w5a or args.w5b, "ASSEMBLY_ABSENT", "HOLD", missing_pin="w5a")
    require(args.w5a and args.w5a.is_dir(), "ASSEMBLY_MISSING_LEG", "HOLD", missing_pin="w5a")
    index = load_owner_index(args.owner_index, args.owner_index_sha256)
    retention_digest = index.get("retention_archive_sha256")
    require(args.retention_archive is not None, "RETENTION_FIXTURE_ABSENT", "HOLD",
            missing_pin="retention_archive")
    retention = stage_retention(args.retention_archive, retention_digest, sandbox.scratch)
    gitleaks = stage_executable(args.gitleaks, index["gitleaks_sha256"],
                                sandbox.scratch / "gitleaks", "GITLEAKS_BINARY")
    receipts = {label: {"status": "UNSTARTED"} for label in LEG_NAMES}
    result = {"scope": SCOPE, "legs": receipts, "retention_archive_sha256": retention_digest}
    bindings = {}
    for label in LEG_NAMES:
        receipt = receipts[label]
        try:
            repo = getattr(args, label)
            require(repo is not None and repo.is_dir(), "ASSEMBLY_MISSING_LEG", "HOLD", missing_pin=label)
            binding = candidate_topology(repo, label, index, args.owner_index_sha256)
            if label == "w5b":
                require(binding["parents"] == [bindings["w5a"]["head"]], "W5B_PARENT_MISMATCH")
            receipt["binding"] = bindings[label] = binding
            tar = sandbox.scratch / (label + ".tar")
            require(archive(repo, binding["head"], tar) == binding["archive_sha256"], "CANDIDATE_ARCHIVE_MISMATCH")
            require(not git(repo, "diff", "--name-only", binding["range"], "--", "tools/check_laws.py",
                            "tools/check_contracts.py", "tools/check_public.sh"), "CANDIDATE_GATE_SOURCE_CHANGED")
            checkout = Checkout.from_archive(repo, binding["head"], tar, sandbox.scratch / label)
            core = stage_executable(getattr(args, label + "_core"), binding["core_sha256"],
                                    sandbox.scratch / (label + "-core"), label.upper() + "_CORE_BINARY")
            if label == "w5a":
                base_tar = sandbox.scratch / "base.tar"
                result["base_archive_sha256"] = archive(repo, index["base"], base_tar)
                base = Checkout.from_archive(repo, index["base"], base_tar, sandbox.scratch / "base")
                baseline = privacy_scan(sandbox, base, "base")
            checks = candidate_checks(sandbox, checkout, binding, core, gitleaks, baseline, retention)
            receipt["checks"] = checks
            receipt["status"], _ = receipt_status(binding, receipt, REQUIRED_CHECKS)
            if receipt["status"] == "PASS" and label == "w5b":
                checks[QUALIFICATION_CHECK] = qualify_w5b(sandbox, checkout, binding, receipts["w5a"], retention)
                receipt["status"] = receipt_set(bindings, receipts)["status"]
        except GateStop as stop:
            receipt.update(stop.report())
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired, tarfile.TarError) as error:
            receipt.update(status="FAIL", reason="CANDIDATE_INPUT_OR_EXECUTION_ERROR", error_type=type(error).__name__)
        if receipt["status"] != "PASS":
            return {**result, "status": receipt["status"]}
    return {**result, "status": "PASS"}


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    parser.add_argument("--readback", type=Path,
                        help="verify laws, contracts and entry parity in saved replay JSON using the pinned owner index")
    parser.add_argument("--w67", type=Path, default=W67, help="directory containing the pinned W67 inputs")
    parser.add_argument("--rc2-core", type=Path, help="offline Core explicitly built for the pinned RC2 head")
    parser.add_argument("--rc2-core-sha256", help="expected SHA-256 of the RC2 Core")
    for label in LEG_NAMES:
        parser.add_argument("--" + label, type=Path, help="private candidate checkout")
        parser.add_argument("--" + label + "-core", type=Path, help="pinned offline Core for this head")
    parser.add_argument("--owner-index", type=Path, help=(
        'JSON {"scope":"offline_fixture","base":<commit>,"gitleaks_sha256":<sha256>,'
        '"legs":{"w5a":{...},"w5b":{...}}}. Each leg needs head, range (base..head), '
        'rea_tree, archive_sha256 (git archive --format=tar HEAD), and core_sha256.'))
    parser.add_argument("--owner-index-sha256", help="expected SHA-256 of the owner-issued index")
    parser.add_argument("--gitleaks", type=Path, help="owner-pinned local Gitleaks executable")
    parser.add_argument("--retention-archive", "--retention-source", type=Path, help=(
        "offline Tools fixture tar or directory with retention_service/ at the root. "
        "Required for candidate qualification. Set retention_archive_sha256 in the owner index to the tar SHA-256 or "
        "retention_tree_sha256(directory), respectively"))
    return parser.parse_args(argv)


def replay(args):
    result = {"unit": "W5_LOCAL_GATE_REPLAY", "scope": SCOPE,
              "hosted_ci": "AUSENTE", "merge": "AUSENTE", "public_availability": "AUSENTE",
              "live": {"status": "HOLD", "reason": "LIVE_EXECUTION_PARKED", "evidence": "AUSENTE"},
              "full_w5_pass": "AUSENTE"}
    if args.mode == "live":
        return {**result, "status": "HOLD", "reason": "LIVE_EXECUTION_PARKED"}
    try:
        if args.readback is not None:
            readback = reopen_command_readback(args.readback, args.owner_index, args.owner_index_sha256)
            disposition = {key: readback[key] for key in ("status", "reason", "missing_pin") if key in readback}
            return {**result, **disposition, "readback": readback}
        result["w67"] = reopen_w67(args.w67)
        result["pins"] = {
            name: {"head": head, "parents": parents(ROOT, head),
                   "main_fix_is_ancestor": has_ancestor(ROOT, head)}
            for name, head in (("w5a", W5A), ("w5b", W5B), ("rc2", RC2))
        }
        require(result["pins"]["w5a"]["parents"] == [DRAFT_BASE]
                and result["pins"]["w5b"]["parents"] == [W5A], "DRAFT_PIN_TOPOLOGY_MISMATCH")
        result["main_fix"] = MAIN_FIX
        scratch_parent = Path(tempfile.gettempdir()).resolve()
        require(not any(scratch_parent.is_relative_to(repo.resolve())
                        for repo in (ROOT, args.w5a, args.w5b) if repo is not None),
                "SCRATCH_INSIDE_CHECKOUT", "HOLD")
        with tempfile.TemporaryDirectory(prefix=".w5-replay-", dir=scratch_parent) as path:
            sandbox = Sandbox(Path(path))
            result["rc2"] = historical_replay(sandbox, ROOT, RC2, args.rc2_core, args.rc2_core_sha256)
            try:
                result["candidate"] = qualify(sandbox, args)
            except GateStop as stop:
                result["candidate"] = {**stop.report(), "scope": SCOPE,
                                       "legs": {label: {"status": "UNSTARTED"} for label in LEG_NAMES}}
    except GateStop as stop:
        return {**result, **stop.report()}
    status = combine_statuses(result["rc2"]["barrier"]["status"], result["rc2"]["entry_parity"]["status"],
                              result["candidate"]["status"])
    return {**result, "status": status}


def main(argv=None):
    try:
        result = replay(parse_args(argv))
    except (OSError, ValueError, subprocess.TimeoutExpired, tarfile.TarError) as error:
        result = {"unit": "W5_LOCAL_GATE_REPLAY", "scope": SCOPE, "status": "FAIL",
                  "reason": "REPLAY_INPUT_OR_EXECUTION_ERROR", "error_type": type(error).__name__}
    print(json.dumps(result, indent=2, sort_keys=True))
    return {"PASS": 0, "HOLD": 3, "FAIL": 5}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
