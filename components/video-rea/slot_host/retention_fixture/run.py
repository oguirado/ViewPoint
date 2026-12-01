# SPDX-License-Identifier: AGPL-3.0-only
"""Run offline retention unittests against the pinned Tools fixture tree."""

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from hashlib import sha256
from importlib.abc import MetaPathFinder
from importlib.machinery import (
    BYTECODE_SUFFIXES, EXTENSION_SUFFIXES, SOURCE_SUFFIXES, ExtensionFileLoader, FileFinder,
    PathFinder, SourceFileLoader, SourcelessFileLoader,
)
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


_HERE = Path(__file__).resolve().parent
_REA_ROOT = _HERE.parents[1]
_CAMPAIGN_OUT = Path("/home/OPERATOR/Documentos/construct-rescate/build/rea/out")
_STATE_WORKSPACE = Path("/home/OPERATOR/.local/state/rea-retention")
_SOURCE = _CAMPAIGN_OUT / "retention-src-85d6cf9e"
_MANIFEST = _HERE / "tools-85d6cf9e.manifest.json"
_MANIFEST_SHA256 = "2bdf1f34ce67604383cf4faa413407edc08d6954464db6c8b159b880601a84c4"
_TOOLS_PACKAGES = ("retention_service", "tests")
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_MODULE = re.compile(r"(?:slot_host(?:\.\w+)*|tests\.retention_store)\.test_\w+", re.ASCII)
_CODEFACTS = frozenset(
    f"factory.re_factory.codefacts.{name}" for name in ("test_q1_handoff", "test_lineage")
)
_DISCOVERY_ROOTS = (".", "slot_host/compare", "slot_host/projections", "slot_host/runtime",
                    "slot_host/adapters/rea/tests")
_RUNTIME_DISCOVERY = frozenset((".", "slot_host/runtime"))
_LOCAL_OPEN = "slot_host.runtime.tests.test_local_open_qualification"
_STORE_TEST = "tests.retention_store.test_store"
_RESULT_FILE = "result.json"
_PUBLIC_EVIDENCE = "RF_V_PUBLIC_EVIDENCE"
_HOLD_EXIT = 3
_SOCKET_APP = "viewpoint-retention"
_SOCKET_NAMES = ("retention.sock", "inspect.sock", "denial.sock")
# These checked-in live-only stubs remain in the discovery denominator. Only
# their exact IDs and existing reasons are allowed to skip in discovery.
_LIVE_STUBS = {
    f"slot_host.{module}.{method}": f"owner-pending: {owner}"
    for module, cases in {
        "projections.tests.test_blocking_r4.MatrixR4": (
            ("test_generated_mcp_wiring_preserves_vp_rea_call", "MAIN"),
            ("test_real_control_round_trip_requires_pinned_dependency", "MAIN"),
        ),
        "runtime.tests.test_matrix_rows_a.MatrixRowsA": (
            ("test_external_fixture_observation_depends_on_tape_and_resolves_receipt", "T01"),
        ),
        "runtime.tests.test_matrix_rows_b.MatrixRowsBTest": (
            ("test_authorized_preview_does_not_create_execution_evidence", "MAIN"),
            ("test_concurrent_identical_requests_share_at_most_once_claim", "MAIN"),
            ("test_dry_run_change_conflicts_in_shared_request_store", "MAIN"),
            ("test_runtime_vision_requires_current_grant_and_witnessed_release", "T06"),
        ),
        "runtime.tests.test_owner_authority.OwnerPendingTests": (
            ("test_live_v2_exchange_and_unseeded_replay_mapping", "T06"),
            ("test_main_enrolled_live_call_via_shared_requeststore", "MAIN"),
            ("test_production_signed_policy_authorizes_live", "MAIN"),
            ("test_tools_bulk_retention_and_acl_readback", "T04"),
            ("test_tools_custody_readback_rejects_foreign_producer", "T03"),
            ("test_tools_durable_start_and_terminal_readback_enables_live", "T01"),
            ("test_tools_recovery_of_started_only_attempt", "T05"),
        ),
        "runtime.tests.test_owner_handoff.U12Handoff": (
            ("test_authenticated_producer_witness_owner_pending", "T03"),
            ("test_central_claim_cross_face_owner_pending", "MAIN"),
            ("test_live_attempt_recovery_owner_pending", "T05"),
            ("test_live_comparator_readback_owner_pending", "T04"),
            ("test_live_retention_readback_owner_pending", "T01"),
        ),
        "runtime.tests.test_replay_lineage.ReplayLineageTests": (
            ("test_owner_retained_parent_and_tape_reach_replay_child", "T04"),
            ("test_owner_unseeded_replay_receipt_resolves_with_approved_projection", "T06"),
        ),
        "runtime.tests.test_result_custody.ResultCustodyIntegrationTest": (
            ("test_owner_authenticated_producer_attributes_exact_result_bytes", "T03"),
            ("test_runtime_vision_requires_current_grant_and_witnessed_release", "T06"),
        ),
    }.items()
    for method, owner in cases
}
_BOOTSTRAP = """
import runpy
import sys

sys.stdout = sys.stderr
run = runpy.run_path(sys.argv[1])
raise SystemExit(run["_child"](*sys.argv[2:]))
"""


class FixtureHold(Exception):
    def __init__(self, reason, path):
        self.reason = reason
        self.path = Path(path)
        super().__init__(f"{reason}: {path}")


def _hold(hold):
    print(json.dumps({"status": "HOLD", "reason": hold.reason, "path": str(hold.path)}),
          file=sys.stderr)
    return _HOLD_EXIT


def _manifest():
    """Load the complete pinned Tools fixture manifest."""
    raw = _MANIFEST.read_bytes()
    if sha256(raw).hexdigest() != _MANIFEST_SHA256:
        raise FixtureHold("Tools fixture manifest digest mismatch", _MANIFEST)
    return json.loads(raw)


def _check_workspace(path, *, private=True):
    """Apply Tools' _user_directory policy without creating or changing directories."""
    if not path.is_absolute():
        raise FixtureHold("workspace must be canonical and absolute", path)
    uid = os.geteuid()
    for part in (*reversed(path.parents), path):
        if part.name == "..":
            raise FixtureHold("workspace must be canonical and absolute", part)
        try:
            entry = part.lstat()
        except OSError as error:
            raise FixtureHold("cannot inspect workspace directory", part) from error
        if not stat.S_ISDIR(entry.st_mode):
            raise FixtureHold("workspace must contain only canonical directories", part)
        if part == path:
            mode = stat.S_IMODE(entry.st_mode)
            if entry.st_uid != uid or (mode != 0o700 if private else mode & 0o022):
                raise FixtureHold("workspace leaf is not suitably owner-controlled", part)
        elif entry.st_uid not in {0, uid} or (
                entry.st_mode & 0o022 and not entry.st_mode & stat.S_ISVTX):
            raise FixtureHold("workspace has an unprotected ancestor", part)


def _admit_workspace(workspace):
    if workspace == _STATE_WORKSPACE:
        _check_workspace(workspace)
    elif workspace.is_relative_to(_CAMPAIGN_OUT):
        _check_workspace(workspace, private=False)
    else:
        raise FixtureHold("workspace must be the admitted state directory or within campaign out", workspace)


def _check_sockets(run, modules, discover=None):
    directories = [run / "r" / _SOCKET_APP, run / "s" / _SOCKET_APP / "run"]
    if _LOCAL_OPEN in modules or discover in _RUNTIME_DISCOVERY:
        # LocalREA.setUp() and qualify.isolated_deployment() both nest their own XDG roots.
        directories.extend((
            run / "tmpXXXXXXXX" / "runtime" / _SOCKET_APP,
            run / "rea-qualify-XXXXXXXX" / "run" / _SOCKET_APP,
        ))
    sockets = [directory / name for directory in directories for name in _SOCKET_NAMES]
    if "slot_host.runtime.tests.test_retention_service_e2e" in modules or discover in _RUNTIME_DISCOVERY:
        sockets.append(run / "tmpXXXXXXXX" / "retention.sock")
    for socket_path in sockets:
        if len(os.fsencode(socket_path)) > 107:  # sockaddr_un also needs a NUL.
            raise FixtureHold("Unix socket path exceeds 107 bytes", socket_path)


@contextmanager
def _open_directory(path, *, parent_fd=None):
    fd = os.open(path, _DIRECTORY_FLAGS, dir_fd=parent_fd)
    try:
        yield fd
    finally:
        os.close(fd)


def _snapshot(root, entries, *, archive=False):
    """Read only expected regular files and keep exactly the verified bytes."""
    children = defaultdict(dict)
    for entry in entries:
        relative = Path(entry["path"])
        children[relative.parent][relative.name] = entry

    captured = {}

    def scan(fd, prefix):
        expected = children[prefix]
        names = set(os.listdir(fd))
        # The checkout contains unrelated products and tests. Inspect every
        # member of the retention subtrees and reserve their import names.
        if archive and prefix == Path("."):
            names = {name for name in names if name.partition(".")[0] in _TOOLS_PACKAGES}
        if archive and prefix == Path("tests"):
            names = {name for name in names
                     if name.partition(".")[0] in {"retention_store", "__init__"}}
        for name in sorted(names | expected.keys()):
            relative = prefix / name
            path = root / relative
            if name not in names:
                raise FixtureHold("missing Tools fixture member", path)
            if name not in expected:
                raise FixtureHold("extra Tools fixture member", path)
            entry = expected[name]
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if entry["type"] == "directory":
                    if not stat.S_ISDIR(info.st_mode):
                        raise FixtureHold("Tools fixture member is not a directory", path)
                    with _open_directory(name, parent_fd=fd) as child_fd:
                        scan(child_fd, relative)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    raise FixtureHold("Tools fixture member is not a regular file", path)
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
                    opened = os.fstat(stream.fileno())
                    if not stat.S_ISREG(opened.st_mode) or opened.st_size != entry["bytes"]:
                        raise FixtureHold("Tools fixture member size or type differs", path)
                    data = stream.read(entry["bytes"] + 1)
                if sha256(data).hexdigest() != entry["sha256"]:
                    raise FixtureHold("Tools fixture member digest differs", path)
                captured[relative] = data
            except OSError as error:
                raise FixtureHold("cannot read Tools fixture member", path) from error

    try:
        with _open_directory(root) as root_fd:
            scan(root_fd, Path("."))
    except OSError as error:
        raise FixtureHold("cannot read Tools fixture root", root) from error
    return captured


def _stage(source, destination, entries):
    captured = _snapshot(source, entries, archive=True)
    destination.mkdir(mode=0o700)
    directories = [destination]
    for entry in entries:
        relative = Path(entry["path"])
        path = destination / relative
        if entry["type"] == "directory":
            path.mkdir(mode=0o700)
            directories.append(path)
        else:
            path.write_bytes(captured[relative])
            path.chmod(0o400)
    for path in reversed(directories):
        path.chmod(0o500)


class _FixtureFinder(MetaPathFinder):
    def __init__(self, source, rea, *, tools_tests):
        self.source = source
        self.roots = {item.stem: rea for item in rea.iterdir()
                      if item.stem.isidentifier() and (item.is_dir() or item.suffix == ".py")}
        tests_root = source if tools_tests or not (rea / "tests").is_dir() else rea
        self.roots.update(slot_host=rea, factory=rea, tests=tests_root, retention_service=source)
        self.finders = {}

    def root_for(self, fullname):
        if fullname == "tests.retention_store" or fullname.startswith("tests.retention_store."):
            return self.source
        return self.roots.get(fullname.partition(".")[0])

    def find_spec(self, fullname, path=None, target=None):
        parts = fullname.split(".")
        root = self.root_for(fullname)
        if root is None:
            return None
        directory = root.joinpath(*parts[:-1])
        if directory not in self.finders:
            self.finders[directory] = FileFinder(
                str(directory), (ExtensionFileLoader, EXTENSION_SUFFIXES),
                (SourceFileLoader, SOURCE_SUFFIXES), (SourcelessFileLoader, BYTECODE_SUFFIXES),
            )
        spec = self.finders[directory].find_spec(fullname)
        if spec is None:
            raise ModuleNotFoundError(f"{fullname} is absent from its bound import root", name=fullname)
        locations = ([spec.origin] if spec.origin is not None
                     else list(spec.submodule_search_locations or ()))
        if not locations or any(Path(location).resolve() != Path(location)
                                or not Path(location).is_relative_to(root) for location in locations):
            raise FixtureHold("unittest module is outside its bound import root",
                              locations[0] if locations else directory)
        return spec


def _check_imports(rea, other_paths, modules, finder, *, tools_tests):
    # A checkout can own tests.* while the staged Tools tests support runtime
    # fixtures. Reserve the exact Tools subtree even inside a regular package.
    relative = "tests/retention_store"
    for suffix in ("", *SOURCE_SUFFIXES, *BYTECODE_SUFFIXES, *EXTENSION_SUFFIXES):
        candidate = rea / (relative + suffix)
        if candidate.exists() or candidate.is_symlink():
            raise FixtureHold("foreign Tools fixture package", candidate)
    for name in _TOOLS_PACKAGES:
        if name == "tests" and (
                not tools_tests or all(module.startswith("tests.retention_store.") for module in modules)):
            continue  # The checkout and Tools-only suites each own their tests namespace.
        for directory in [str(rea), *other_paths]:
            spec = PathFinder.find_spec(name, [directory])
            if spec is None:
                continue
            if (name == "tests" and spec.origin is None
                    and not any((Path(path) / "retention_store").exists()
                                or (Path(path) / "retention_store.py").exists()
                                for path in spec.submodule_search_locations)):
                continue  # REA has an unrelated tests namespace with no package initializer.
            raise FixtureHold("foreign Tools fixture package", spec.origin or directory)

    for module in sys.modules:
        if module.partition(".")[0] in finder.roots:
            raise FixtureHold("fixture package already loaded outside its bound import root", module)

    for name in modules:
        parts = name.split(".")
        for index in range(1, len(parts) + 1):
            name_prefix = ".".join(parts[:index])
            root = finder.root_for(name_prefix)
            location = root.joinpath(*parts[:index])
            try:
                spec = finder.find_spec(name_prefix)
            except ModuleNotFoundError as error:
                raise FixtureHold("unittest module or package is absent", location) from error
            if index < len(parts) and spec.submodule_search_locations is None:
                raise FixtureHold("unittest module parent is not a package", location)
            if index == len(parts) and spec.origin is None:
                raise FixtureHold("unittest module has no source origin", location)


def _test_cases(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from _test_cases(test)
        else:
            yield test


def _assigned_ids(suite, finder):
    ids = []
    for test in _test_cases(suite):
        module = (test._testFunc.__module__ if isinstance(test, unittest.FunctionTestCase)
                  else type(test).__module__)
        root = finder.root_for(module)
        origin = getattr(sys.modules.get(module), "__file__", None)
        if root is None or not origin or not Path(origin).resolve().is_relative_to(root):
            raise FixtureHold("unittest case is outside its bound import root", origin or module)
        ids.append(test.id())
    return ids


class _FixtureResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.started = []
        self.passed = 0

    def startTest(self, test):
        self.started.append(test.id())
        super().startTest(test)

    def addSuccess(self, test):
        self.passed += 1
        super().addSuccess(test)


def _load_suite(rea, modules, discover):
    loader = unittest.TestLoader()
    if discover is None:
        suite = loader.loadTestsFromNames(modules)
    else:
        start = rea / discover
        if not start.is_dir() or start.resolve() != start:
            raise FixtureHold("discovery root is not a canonical checkout directory", start)
        suite = loader.discover(str(start), pattern="test_*.py", top_level_dir=str(rea))
    if loader.errors:
        raise FixtureHold("unittest collection failed: " + "\n".join(loader.errors), rea)
    return suite


def _execute_suite(suite, assigned, modules, discover):
    result = unittest.TextTestRunner(verbosity=2, resultclass=_FixtureResult).run(suite)
    skipped = [
        {"id": test.id(), "reason": reason, "required": (
            "owner-pending" in reason.lower()
            and (discover is None or _LIVE_STUBS.get(test.id()) != reason))}
        for test, reason in result.skipped
    ]
    assigned_counts = Counter(assigned)
    started_counts = Counter(result.started)
    missing = list((assigned_counts - started_counts).elements())
    unexpected = list((started_counts - assigned_counts).elements())
    reasons = []
    if assigned != result.started or result.testsRun != len(assigned):
        reasons.append("TEST_ID_MISMATCH")
    if any(skip["required"] for skip in skipped):
        reasons.append("REQUIRED_OWNER_PENDING")
    if not result.wasSuccessful():
        reasons.append("UNITTEST_FAILED")
    if not reasons and not (result.passed or result.expectedFailures):
        reasons.append("NO_TESTS_EXECUTED")
    return {
        "status": "FAIL" if reasons else "PASS", "reason": reasons[0] if reasons else "OK",
        "reasons": reasons, "discover": discover, "modules": list(modules),
        "assigned": len(assigned), "tests_run": result.testsRun, "passed": result.passed,
        "skipped": len(skipped), "skip_reasons": skipped,
        "errors": len(result.errors), "failures": len(result.failures),
        "expected_failures": len(result.expectedFailures),
        "unexpected_successes": len(result.unexpectedSuccesses),
        "assigned_ids": assigned, "started_ids": result.started,
        "missing_ids": missing, "unexpected_ids": unexpected,
    }


def _child(source_arg, rea_arg, *selection):
    import site

    source, rea, scratch = Path(source_arg), Path(rea_arg), Path.cwd()
    discover = selection[1] if selection[:1] == ("--discover",) else None
    modules = selection if discover is None else ()
    tools_tests = discover is None and any(name not in _CODEFACTS for name in modules)
    # Explicit site directories support Tools' existing dependencies without
    # running sitecustomize, usercustomize or executable .pth files.
    site_paths = [site.getusersitepackages(), *site.getsitepackages()]
    other_paths = [*sys.path, *site_paths]
    import_roots = (source, rea) if tools_tests else (rea, source)
    try:
        entries = _manifest()["entries"]
        _snapshot(source, entries)
        for relative, mode in [(".", 0o500), *(
            (entry["path"], 0o500 if entry["type"] == "directory" else 0o400) for entry in entries
        )]:
            path = source / relative
            info = path.lstat()
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != mode:
                raise FixtureHold("staged Tools fixture member is not owner-controlled and read-only", path)
        finder = _FixtureFinder(source, rea, tools_tests=tools_tests)
        required = (_STORE_TEST, *modules) if tools_tests else modules
        _check_imports(rea, other_paths, required, finder, tools_tests=tools_tests)
        sys.path[:] = [*map(str, import_roots), *other_paths]
        # Some checkout tests launch Python under a different namespace UID.
        # Pass the same dependency directories without relying on its user site.
        os.environ["PYTHONPATH"] = os.pathsep.join((*map(str, import_roots), *site_paths))
        sys.meta_path.insert(0, finder)
        suite = _load_suite(rea, modules, discover)
        assigned = _assigned_ids(suite, finder)
        if not assigned:
            raise FixtureHold("unittest selection is empty", rea / discover if discover else rea)
    except FixtureHold as hold:
        return _hold(hold)
    report = _execute_suite(suite, assigned, modules, discover)
    with (scratch / _RESULT_FILE).open("x", encoding="utf-8") as stream:
        json.dump(report, stream)
    return 0 if report["status"] == "PASS" else 1


def _run_child(run, source, rea, modules, *, discover=None):
    state, runtime = run / "s", run / "r"
    state.mkdir(mode=0o700)
    runtime.mkdir(mode=0o700)
    env = {
        "PATH": os.defpath,
        "PYTHONDONTWRITEBYTECODE": "1",
        "REA_RETENTION_SRC": str(source),
        "RETENTION_FROZEN_DIR": str(source / "retention_service/contracts/frozen"),
        "TMPDIR": str(run),
        "XDG_STATE_HOME": str(state),
        "XDG_RUNTIME_DIR": str(runtime),
    }
    public_evidence = os.environ.get(_PUBLIC_EVIDENCE)
    if public_evidence:
        evidence = Path(public_evidence).resolve()
        if not evidence.is_dir():
            raise FixtureHold("public evidence is not an existing directory", evidence)
        env[_PUBLIC_EVIDENCE] = str(evidence)
    rc = subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-c", _BOOTSTRAP,
         str(_HERE / "run.py"), str(source), str(rea),
         *(modules if discover is None else ("--discover", discover))],
        cwd=run, env=env, check=False,
    ).returncode
    receipt = run / _RESULT_FILE
    try:
        report = json.loads(receipt.read_text(encoding="utf-8")) if receipt.is_file() else None
    except (OSError, ValueError) as error:
        raise FixtureHold("cannot read fixture child result", receipt) from error
    if rc in (0, 1) and isinstance(report, dict) and report.get("status") == ("PASS" if rc == 0 else "FAIL"):
        print(json.dumps(report))
        return rc
    if rc != _HOLD_EXIT or report is not None:
        print(json.dumps({
            "status": "FAIL", "reason": "FIXTURE_CHILD_EXIT", "returncode": rc,
            "discover": discover, "modules": list(modules),
        }))
    return rc if rc > 0 else 128 - rc if rc < 0 else 1


def _run_fixture(workspace, modules, *, discover=None):
    _admit_workspace(workspace)
    manifest = _manifest()
    with TemporaryDirectory(prefix="", dir=workspace) as directory:
        run = Path(directory)
        _check_workspace(run)
        _check_sockets(run, modules, discover)
        staged = run / "src"
        _stage(_SOURCE, staged, manifest["entries"])
        return _run_child(run, staged, _REA_ROOT, modules, discover=discover)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace",
                        help="existing admitted state directory or owner-controlled campaign out directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="report the live route's HOLD")
    mode.add_argument("--self-test", action="store_true")
    mode.add_argument("--discover", choices=_DISCOVERY_ROOTS, metavar="COMPONENT_ROOT",
                      help="discover test_*.py from a fixed component-relative root")
    parser.add_argument("modules", nargs="*", metavar="UNITTEST_MODULE")
    args = parser.parse_args(argv)
    if args.live:
        print(json.dumps({
            "status": "HOLD",
            "reason": "LIVE_EXECUTION_PARKED",
            "missing": {
                name: "AUSENTE" for name in (
                    "production MAIN enrolment", "Tools T03/T05/T06", "LocalOpenPolicy",
                    "rea.live_activation/v2", "production v2 exchange schemas and pins",
                    "exact-operation retention deployment", "fresh ConformanceReceipt",
                    "independent retained readback", "separate host qualification",
                )
            },
        }), file=sys.stderr)
        return _HOLD_EXIT
    if args.self_test or args.discover is not None:
        if args.modules:
            parser.error("--self-test and --discover take no unittest modules")
    elif not args.modules or any(
            name not in _CODEFACTS and not _MODULE.fullmatch(name) for name in args.modules):
        parser.error("supply test modules from slot_host, tests.retention_store, or the admitted codefacts modules")
    workspace = Path(args.workspace) if args.workspace is not None else (
        _STATE_WORKSPACE if args.self_test else _CAMPAIGN_OUT)
    try:
        if args.workspace is not None and str(workspace) != args.workspace:
            raise FixtureHold("workspace must be canonical and absolute", args.workspace)
        if args.self_test:
            _admit_workspace(workspace)
            from slot_host.retention_fixture import test_run

            suite = unittest.defaultTestLoader.loadTestsFromModule(test_run)
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            return 0 if result.testsRun and result.wasSuccessful() else 1
        return _run_fixture(workspace, args.modules, discover=args.discover)
    except FixtureHold as hold:
        return _hold(hold)
    except OSError as error:
        return _hold(FixtureHold(str(error), error.filename or workspace))


if __name__ == "__main__":
    raise SystemExit(main())
