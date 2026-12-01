# SPDX-License-Identifier: AGPL-3.0-only
"""Controls for the retention source, import roots, workspace gates and test assignments."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import run


_STORE_TEST = "tests.retention_store.test_store"
_PROBE = "slot_host.test_probe"
_STORE_PATH = Path("tests/retention_store/test_store.py")
_INIT_PATH = Path("retention_service/store/__init__.py")
_LOCAL_OPEN = "slot_host.runtime.tests.test_local_open_qualification"
_ORDERED_TEST = "slot_host.compare.test_ordered_ids"
_NATIVE_IDS = """
import json
import sys
import unittest

def ids(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from ids(item)
        else:
            yield item.id()

loader = unittest.TestLoader()
if sys.argv[1] == "--discover":
    suite = loader.discover(sys.argv[2], pattern="test_*.py", top_level_dir=".")
else:
    suite = loader.loadTestsFromNames(sys.argv[1:])
assert not loader.errors, loader.errors
print(json.dumps(list(ids(suite))))
"""
_ASSIGNED_IDS = """
import runpy
import sys

entry, source, component, root = sys.argv[1:]
child = runpy.run_path(entry)['_child']
# Keep the runner's verified imports and actual collection. The CLI tests
# separately execute the assigned suites and verify their terminal report.
child.__globals__['_execute_suite'] = lambda suite, ids, modules, discovery: {
    'status': 'PASS', 'ids': ids,
}
raise SystemExit(child(source, component, '--discover', root))
"""


class FixtureRunnerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=run._HERE)))
        self.entries = run._manifest()["entries"]
        self.stage = self.root / "staged"
        self.sentinel = self.root / "initializer-executed"
        self.marker = f"from pathlib import Path\nPath({str(self.sentinel)!r}).touch()\n"

    def copy_archive_slice(self):
        source = self.root / "source"
        (source / "tests").mkdir(parents=True)
        for subtree in ("retention_service", "tests/retention_store"):
            shutil.copytree(run._SOURCE / subtree, source / subtree, symlinks=True)
        return source

    def child(self, rea, *modules):
        work = self.root / "run"
        work.mkdir(mode=0o700)
        real_run = subprocess.run
        completed = []

        def capture(*args, **kwargs):
            result = real_run(*args, **kwargs, capture_output=True, text=True)
            completed.append(result)
            return result

        with (patch.object(run.subprocess, "run", side_effect=capture) as launch,
              redirect_stdout(StringIO())):
            result = run._run_child(work, self.stage, rea, modules)
        launch.assert_called_once()
        self.assertEqual(result, completed[0].returncode)
        return completed[0]

    def fake_rea(self):
        rea = self.root / "rea"
        package = rea / "slot_host"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(self.marker)
        (package / "test_probe.py").write_text("""
import os
from pathlib import Path
import sys
import tempfile
import unittest

from tests.retention_store import test_store


class FixtureProbe(unittest.TestCase):
    def test_explicit_import_roots_and_private_scratch(self):
        source = Path(os.environ["REA_RETENTION_SRC"])
        rea = Path(__file__).parents[1]
        self.assertEqual(sys.path[:2], [str(source), str(rea)])
        self.assertEqual(Path(test_store.__file__), source / "tests/retention_store/test_store.py")
        self.assertEqual(Path(tempfile.gettempdir()), Path.cwd())
        for variable in ("TMPDIR", "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
            directory = Path(os.environ[variable])
            self.assertTrue(directory.is_relative_to(Path.cwd()))
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertNotIn("D3_PARENT_ONLY", os.environ)
        self.assertTrue(sys.flags.isolated)
        self.assertTrue(sys.dont_write_bytecode)
""")
        return rea

    def test_actual_pinned_tools_and_rea_modules_run_in_fresh_child(self):
        run._stage(run._SOURCE, self.stage, self.entries)
        self.assertEqual(stat.S_IMODE(self.stage.stat().st_mode), 0o500)
        for entry in self.entries:
            path = self.stage / entry["path"]
            mode = 0o500 if entry["type"] == "directory" else 0o400
            self.assertEqual((path.stat().st_uid, stat.S_IMODE(path.stat().st_mode)),
                             (os.geteuid(), mode))
        rea = self.fake_rea()
        foreign = self.root / "foreign"
        (foreign / "tests").mkdir(parents=True)
        (foreign / "tests/__init__.py").write_text("raise AssertionError('foreign PYTHONPATH')")
        with patch.dict(os.environ, {"PYTHONPATH": str(foreign), "REA_RETENTION_SRC": str(foreign),
                                     "D3_PARENT_ONLY": "secret"}):
            result = self.child(rea, _STORE_TEST, _PROBE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("test_explicit_import_roots_and_private_scratch", result.stderr)
        self.assertIn("tests.retention_store.test_store.", result.stderr)
        self.assertTrue(self.sentinel.exists())
        self.assertEqual(run._snapshot(self.stage, self.entries),
                         run._snapshot(run._SOURCE, self.entries, archive=True))

    def test_same_length_changed_initializer_refused_before_staging(self):
        source = self.copy_archive_slice()
        initializer = source / _INIT_PATH
        original = initializer.read_bytes()
        forged = self.marker.encode()
        self.assertLess(len(forged), len(original))
        initializer.write_bytes(forged.ljust(len(original), b" "))
        self.assert_inventory_hold(source, "digest differs", initializer)

    def test_missing_test_module_refused_before_staging(self):
        source = self.copy_archive_slice()
        missing = source / _STORE_PATH
        missing.unlink()
        self.assert_inventory_hold(source, "missing Tools fixture member", missing)

    def test_extra_member_and_package_initializer_refused_before_staging(self):
        source = self.copy_archive_slice()
        for relative in ("retention_service/store/extra.py", "tests/__init__.py"):
            with self.subTest(relative=relative):
                extra = source / relative
                extra.write_text(self.marker)
                self.assert_inventory_hold(source, "extra Tools fixture member", extra)
                extra.unlink()

    def test_symlinked_file_and_directory_refused_even_with_pinned_targets(self):
        source = self.copy_archive_slice()
        for relative in (_STORE_PATH, _STORE_PATH.parent):
            with self.subTest(relative=relative):
                member, original = source / relative, self.root / "original"
                member.rename(original)
                member.symlink_to(original)
                self.assert_inventory_hold(source, "Tools fixture member is not", member)
                member.unlink()
                original.rename(member)

    def assert_inventory_hold(self, source, reason, path):
        with self.assertRaisesRegex(run.FixtureHold, reason) as caught:
            run._stage(source, self.stage, self.entries)
        self.assertEqual(caught.exception.path, path)
        self.assertFalse(self.stage.exists())
        self.assertFalse(self.sentinel.exists())

    def test_foreign_test_package_refused_before_either_initializer(self):
        run._stage(run._SOURCE, self.stage, self.entries)
        rea = self.fake_rea()
        (rea / "tests").mkdir()
        foreign = rea / "tests/__init__.py"
        foreign.write_text(self.marker)
        result = self.child(rea, _PROBE)
        self.assertEqual(result.returncode, 3)
        report = json.loads(result.stderr)
        self.assertEqual(report["reason"], "foreign Tools fixture package")
        self.assertEqual(report["path"], str(foreign))
        self.assertFalse(self.sentinel.exists())

    def test_writable_staged_tree_refused_before_import(self):
        run._stage(run._SOURCE, self.stage, self.entries)
        self.stage.chmod(0o700)
        result = self.child(self.fake_rea(), _PROBE)
        self.assertEqual(result.returncode, 3)
        self.assertIn("owner-controlled and read-only", result.stderr)
        self.assertFalse(self.sentinel.exists())

    def test_private_leaf_does_not_hide_first_unprotected_ancestor(self):
        first = self.root / "first"
        second = first / "second"
        private = second / "private"
        private.mkdir(mode=0o700, parents=True)
        first.chmod(0o770)
        second.chmod(0o770)
        lstat = Path.lstat

        def sandbox_ancestors(path):
            entry = lstat(path)
            if path in self.root.parents:
                return SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=entry.st_uid)
            return entry

        with patch.object(Path, "lstat", sandbox_ancestors):
            with patch.object(run, "_CAMPAIGN_OUT", first), patch.object(run, "_stage") as stage:
                with self.assertRaisesRegex(run.FixtureHold, "unprotected ancestor") as caught:
                    run._run_fixture(private, (_STORE_TEST,))
                self.assertEqual(caught.exception.path, first)
                stage.assert_not_called()
            self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o770)
            self.assertEqual(stat.S_IMODE(second.stat().st_mode), 0o770)
            first.chmod(0o755)
            second.chmod(0o755)
            run._check_workspace(private)
            self.assertFalse(self.sentinel.exists())

    def test_socket_gate_counts_encoded_bytes_before_dispatch(self):
        against = Path("/" + "é" * 34)
        run._check_sockets(Path("/short"), (_STORE_TEST,))
        with self.assertRaisesRegex(run.FixtureHold, "Unix socket path") as caught:
            run._check_sockets(against, (_STORE_TEST,))
        self.assertLessEqual(len(str(caught.exception.path)), 107)
        self.assertGreater(len(os.fsencode(caught.exception.path)), 107)

        planned = run._CAMPAIGN_OUT / "abcdefgh"
        run._check_sockets(planned, (_STORE_TEST,))
        with self.assertRaisesRegex(run.FixtureHold, "Unix socket path"):
            run._check_sockets(planned, (_LOCAL_OPEN,))

    def test_runtime_discovery_checks_both_nested_qualification_paths(self):
        scratch = Path("/" + "r" * 48)
        run._check_sockets(scratch, (), "slot_host/compare")
        for selection in (".", "slot_host/runtime", None):
            with self.subTest(selection=selection):
                modules = (_LOCAL_OPEN,) if selection is None else ()
                with self.assertRaisesRegex(run.FixtureHold, "Unix socket path") as caught:
                    run._check_sockets(scratch, modules, selection)
                self.assertEqual(caught.exception.path,
                                 scratch / "rea-qualify-XXXXXXXX/run/viewpoint-retention/retention.sock")

    def test_live_path_reports_missing_admission_without_dispatch(self):
        output = StringIO()
        with redirect_stderr(output), patch.object(run, "_run_fixture") as dispatch:
            self.assertEqual(run.main(["--live", _STORE_TEST]), 3)
        dispatch.assert_not_called()
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], "HOLD")
        self.assertEqual(report["reason"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(report["missing"]["Tools T03/T05/T06"], "AUSENTE")
        self.assertEqual(set(report["missing"].values()), {"AUSENTE"})


class FixtureCLITests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=run._HERE)))
        self.rea = self.root / "checkout/components/video-rea"

    def write(self, relative, body):
        path = self.rea / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def make_checkout(self):
        self.write("slot_host/__init__.py", "")
        for name in ("__init__.py", "run.py", run._MANIFEST.name):
            source = run._HERE / name
            self.write(f"slot_host/retention_fixture/{name}", source.read_text())

    def cli(self, *args, rea=None, workspace=run._STATE_WORKSPACE, evidence=None):
        component = rea if rea is not None else self.rea
        env = {"PATH": os.defpath, "PYTHONPATH": str(component), "PYTHONDONTWRITEBYTECODE": "1"}
        if evidence is not None:
            env["RF_V_PUBLIC_EVIDENCE"] = str(evidence)
        return subprocess.run(
            [sys.executable, "-B", "-m", "slot_host.retention_fixture.run",
             "--workspace", str(workspace), *args],
            cwd=component.parents[1], env=env,
            capture_output=True, text=True, timeout=120, check=False,
        )

    def native_ids(self, *selection, rea=None, source=None):
        rea = self.rea if rea is None else rea
        roots = (rea,) if source is None else (rea, source)
        env = {"PATH": os.defpath, "PYTHONPATH": os.pathsep.join(map(str, roots))}
        if source is not None:
            env["REA_RETENTION_SRC"] = str(source)
        result = subprocess.run(
            [sys.executable, "-B", "-c", _NATIVE_IDS, *selection],
            cwd=rea, env=env,
            capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def assert_pass(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["assigned"], len(report["assigned_ids"]))
        self.assertEqual(report["started_ids"], report["assigned_ids"])
        self.assertEqual(report["tests_run"], report["assigned"])
        self.assertEqual(report["missing_ids"], [])
        self.assertEqual(report["unexpected_ids"], [])
        return report

    def test_fixed_discovery_roots_preserve_native_hooks_ids_and_checkout_dependencies(self):
        self.make_checkout()
        for package in ("tests", "slot_host/compare", "slot_host/projections", "slot_host/runtime",
                        "slot_host/adapters", "slot_host/adapters/rea", "slot_host/adapters/rea/tests"):
            self.write(package + "/__init__.py", "")
        self.write("public_evidence.txt", "checkout witness")
        self.write("tests/dependency.py", "EXPECTED = 'checkout witness'\n")
        for start in ("tests", *run._DISCOVERY_ROOTS[1:]):
            self.write(start + "/test_assignment.py", """
import os
from pathlib import Path
import subprocess
import sys
import unittest
from tests.dependency import EXPECTED


class Cases(unittest.TestCase):
    def test_selected(self):
        source = Path(os.environ['RF_V_PUBLIC_EVIDENCE']) / 'public_evidence.txt'
        self.assertIn(source.parent, Path(__file__).parents)
        self.assertEqual(source.read_text(), EXPECTED)
        stage = Path(os.environ['REA_RETENTION_SRC'])
        self.assertEqual(stage.stat().st_mode & 0o777, 0o500)
        from retention_service import store
        from tests.retention_store import test_store
        self.assertEqual(Path(store.__file__), stage / 'retention_service/store/__init__.py')
        self.assertEqual(Path(test_store.__file__), stage / 'tests/retention_store/test_store.py')
        child = subprocess.run([sys.executable, '-B', '-S', '-c', 'import referencing'],
                               text=True, capture_output=True)
        self.assertEqual(child.returncode, 0, child.stderr)

    def test_not_selected_by_hook(self):
        self.fail('load_tests was bypassed')


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([Cases('test_selected'), Cases('test_selected')])
""")
        for start in run._DISCOVERY_ROOTS:
            with self.subTest(root=start):
                native = self.native_ids("--discover", start)
                report = self.assert_pass(self.cli("--discover", start, evidence="components/video-rea"))
                self.assertEqual(report["assigned_ids"], native)
                self.assertEqual(report["tests_run"], 10 if start == "." else 2)
        self.write("tests/__init__.py", "raise AssertionError('checkout tests ran in Tools-only child')\n")
        self.assert_pass(self.cli(_STORE_TEST))

    def test_actual_checkout_cli_stages_tools_and_matches_native_compare_discovery(self):
        stage = self.root / "src"
        run._stage(run._SOURCE, stage, run._manifest()["entries"])
        native = {}
        for root in run._DISCOVERY_ROOTS:
            with self.subTest(root=root):
                native[root] = self.native_ids("--discover", root, rea=run._REA_ROOT, source=stage)
                work = Path(self.enterContext(TemporaryDirectory(dir=self.root)))
                result = subprocess.run(
                    [sys.executable, "-I", "-B", "-S", "-c", _ASSIGNED_IDS,
                     str(run._HERE / "run.py"), str(stage), str(run._REA_ROOT), root],
                    cwd=work, env={"PATH": os.defpath, "REA_RETENTION_SRC": str(stage)},
                    capture_output=True, text=True, timeout=60, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                assigned = json.loads((work / run._RESULT_FILE).read_text())
                self.assertEqual(assigned["ids"], native[root])
        compare = self.assert_pass(self.cli("--discover", "slot_host/compare", rea=run._REA_ROOT))
        self.assertEqual(compare["assigned_ids"], native["slot_host/compare"])
        tools = self.assert_pass(self.cli(_STORE_TEST, rea=run._REA_ROOT))
        self.assertTrue(tools["assigned_ids"])
        self.assertTrue(all(case.startswith(_STORE_TEST + ".") for case in tools["assigned_ids"]))

    def test_real_campaign_cli_holds_before_staging(self):
        result = self.cli("--discover", "slot_host/runtime",
                          rea=run._REA_ROOT, workspace=run._CAMPAIGN_OUT)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(json.loads(result.stderr), {
            "status": "HOLD", "reason": "workspace has an unprotected ancestor",
            "path": str(run._CAMPAIGN_OUT.parents[2]),
        })
        with (patch.object(run, "_manifest") as manifest, patch.object(run, "_stage") as stage,
              self.assertRaisesRegex(run.FixtureHold, "unprotected ancestor")):
            run._run_fixture(run._CAMPAIGN_OUT, (), discover="slot_host/runtime")
        manifest.assert_not_called()
        stage.assert_not_called()

    def test_state_workspace_requires_exact_path_mode_owner_and_canonical_ancestors(self):
        workspace = self.root / "state"
        workspace.mkdir(mode=0o700)
        lstat = Path.lstat

        def controlled_ancestors(path):
            entry = lstat(path)
            if path in self.root.parents:
                return SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=entry.st_uid)
            return entry

        with (patch.object(run, "_STATE_WORKSPACE", workspace),
              patch.object(Path, "lstat", controlled_ancestors)):
            run._admit_workspace(workspace)
            for mode in (0o500, 0o710):
                workspace.chmod(mode)
                with self.assertRaisesRegex(run.FixtureHold, "not suitably owner-controlled"):
                    run._admit_workspace(workspace)
            workspace.chmod(0o700)
            def foreign_owner(path):
                if path == workspace:
                    return SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_uid=os.geteuid() + 1)
                return controlled_ancestors(path)

            with patch.object(Path, "lstat", foreign_owner):
                with self.assertRaisesRegex(run.FixtureHold, "not suitably owner-controlled"):
                    run._admit_workspace(workspace)
            with self.assertRaisesRegex(run.FixtureHold, "must be the admitted state directory"):
                run._admit_workspace(workspace / "unapproved")
        link = self.root / "alias"
        link.symlink_to(workspace.parent, target_is_directory=True)
        with (patch.object(run, "_STATE_WORKSPACE", link / workspace.name),
              patch.object(Path, "lstat", controlled_ancestors)):
            with self.assertRaisesRegex(run.FixtureHold, "canonical directories"):
                run._admit_workspace(run._STATE_WORKSPACE)

    def test_concurrent_runs_use_exclusive_short_scratch_and_clean_up(self):
        workspace = run._STATE_WORKSPACE
        ready = Barrier(2, timeout=10)
        scratches = []

        def witness(scratch, source, rea, modules, *, discover):
            self.assertEqual(scratch.parent, workspace)
            self.assertEqual(len(scratch.name), 8)
            self.assertEqual((scratch.stat().st_uid, stat.S_IMODE(scratch.stat().st_mode)),
                             (os.geteuid(), 0o700))
            self.assertTrue(source.is_relative_to(scratch))
            scratches.append(scratch)
            ready.wait()
            return 0

        with patch.object(run, "_run_child", side_effect=witness), ThreadPoolExecutor(2) as pool:
            launches = [pool.submit(run._run_fixture, workspace, (_STORE_TEST,)) for _ in range(2)]
            self.assertEqual([launch.result() for launch in launches], [0, 0])
        self.assertEqual(len(set(scratches)), 2)
        self.assertTrue(all(not scratch.exists() for scratch in scratches))

    def test_cli_refuses_traversal_and_noncanonical_workspace(self):
        for args in (("--discover", "slot_host/runtime/../compare"), ("../test_escape",), ()):
            with self.subTest(args=args):
                result = self.cli(*args, rea=run._REA_ROOT)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
        result = self.cli(_STORE_TEST, rea=run._REA_ROOT,
                          workspace=str(run._STATE_WORKSPACE) + "/.")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(json.loads(result.stderr)["reason"], "workspace must be canonical and absolute")

    def test_named_codefacts_bind_both_allowed_modules_and_their_siblings(self):
        self.make_checkout()
        self.write("tests/__init__.py", "")
        self.write("factory/re_factory/codefacts/__init__.py", "")
        self.write("factory/re_factory/codefacts/dependency.py", "VALUE = 'checkout'\n")
        for name in ("test_q1_handoff", "test_lineage", "test_unassigned"):
            self.write(f"factory/re_factory/codefacts/{name}.py", """
import unittest
from .dependency import VALUE


class Case(unittest.TestCase):
    def test_bound_dependency(self):
        self.assertEqual(VALUE, 'checkout')
""")
        names = ["factory.re_factory.codefacts.test_q1_handoff", "factory.re_factory.codefacts.test_lineage"]
        report = self.assert_pass(self.cli(*names))
        self.assertEqual(report["assigned_ids"], [name + ".Case.test_bound_dependency" for name in names])
        result = self.cli("factory.re_factory.codefacts.test_unassigned")
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_discovery_refuses_foreign_origins_and_empty_suites(self):
        self.make_checkout()
        package = "slot_host/compare"
        self.write(package + "/__init__.py", "")
        empty = self.cli("--discover", package)
        self.assertEqual(empty.returncode, 3, empty.stderr)
        self.assertEqual(json.loads(empty.stderr)["reason"], "unittest selection is empty")
        foreign, marker = self.root / "foreign.py", self.root / "imported"
        foreign.write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n")
        (self.rea / package / "test_escape.py").symlink_to(foreign)
        for args in (("--discover", package), ("slot_host.compare.test_escape",)):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn("outside its bound import root", json.loads(result.stderr)["reason"])
                self.assertFalse(marker.exists())
        shadow = self.write("tests/retention_store.py", foreign.read_text())
        result = self.cli("--discover", package)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(json.loads(result.stderr), {
            "status": "HOLD", "reason": "foreign Tools fixture package", "path": str(shadow),
        })
        self.assertFalse(marker.exists())

    def make_ordered_checkout(self, start_indexes=None):
        self.make_checkout()
        self.write("slot_host/compare/__init__.py", "")
        self.write(_ORDERED_TEST.replace(".", "/") + ".py", f"""
import unittest

class Cases(unittest.TestCase):
    def test_a(self): pass
    def test_b(self): pass

class OrderedSuite(unittest.TestSuite):
    def run(self, result, debug=False):
        indexes = {start_indexes!r}
        if indexes is None:
            return super().run(result, debug)
        cases = list(self)
        return unittest.TestSuite([cases[index] for index in indexes]).run(result, debug)

def load_tests(loader, tests, pattern):
    return OrderedSuite([Cases('test_a'), Cases('test_b'), Cases('test_a')])
""")

    def test_discovery_preserves_interleaved_repeated_ids(self):
        self.make_ordered_checkout()
        selection = ("--discover", "slot_host/compare")
        native = self.native_ids(*selection)
        a, b = (f"{_ORDERED_TEST}.Cases.test_{name}" for name in ("a", "b"))
        self.assertEqual(native, [a, b, a])
        report = self.assert_pass(self.cli(*selection))
        self.assertEqual(report["assigned_ids"], native)

    def test_named_selection_preserves_repeated_modules(self):
        self.make_ordered_checkout()
        selection = (_ORDERED_TEST, _ORDERED_TEST)
        native = self.native_ids(*selection)
        a, b = (f"{_ORDERED_TEST}.Cases.test_{name}" for name in ("a", "b"))
        self.assertEqual(native, [a, b, a, a, b, a])
        report = self.assert_pass(self.cli(*selection))
        self.assertEqual(report["modules"], list(selection))
        self.assertEqual(report["assigned_ids"], native)

    def test_run_rejects_reordered_or_missing_starts(self):
        selection = ("--discover", "slot_host/compare")
        a, b = (f"{_ORDERED_TEST}.Cases.test_{name}" for name in ("a", "b"))
        for indexes, started, missing in (
                ((0, 2, 1), [a, a, b], []),
                ((0, 1), [a, b], [a])):
            with self.subTest(start_indexes=indexes):
                self.make_ordered_checkout(indexes)
                native = self.native_ids(*selection)
                self.assertEqual(native, [a, b, a])
                result = self.cli(*selection)
                self.assertEqual(result.returncode, 1, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["status"], "FAIL")
                self.assertEqual(report["reason"], "TEST_ID_MISMATCH")
                self.assertEqual(report["reasons"], ["TEST_ID_MISMATCH"])
                self.assertEqual(report["assigned_ids"], native)
                self.assertEqual(report["started_ids"], started)
                self.assertEqual(report["assigned"], len(native))
                self.assertEqual(report["tests_run"], len(started))
                self.assertEqual(report["passed"], len(started))
                self.assertEqual(report["missing_ids"], missing)
                self.assertEqual(report["unexpected_ids"], [])

    def test_owner_pending_is_required_except_for_exact_discovered_live_stubs(self):
        self.make_checkout()
        for package in ("slot_host/projections", "slot_host/projections/tests"):
            self.write(package + "/__init__.py", "")
        root = "slot_host/projections"
        fixture = root + "/tests/test_blocking_r4.py"
        case_id = "slot_host.projections.tests.test_blocking_r4.MatrixR4.test_real_control_round_trip_requires_pinned_dependency"
        template = """
import unittest
class MatrixR4(unittest.TestCase):
    def test_fixture_pass(self): pass
    @unittest.skip({reason!r})
    def test_real_control_round_trip_requires_pinned_dependency(self): self.fail('live stub')
"""
        self.write(fixture, template.format(reason="owner-pending: MAIN"))
        report = self.assert_pass(self.cli("--discover", root))
        self.assertEqual(report["skip_reasons"],
                         [{"id": case_id, "reason": "owner-pending: MAIN", "required": False}])
        named = self.cli("slot_host.projections.tests.test_blocking_r4")
        self.assertEqual(named.returncode, 1, named.stderr)
        self.assertEqual(json.loads(named.stdout)["reason"], "REQUIRED_OWNER_PENDING")
        self.write(fixture, template.format(reason="owner-pending: T01 (REA_RETENTION_SRC is unset)"))
        result = self.cli("--discover", root)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["reason"], "REQUIRED_OWNER_PENDING")
        self.assertTrue(report["skip_reasons"][0]["required"])

    def test_cli_propagates_child_failure_and_requires_a_completed_result(self):
        self.make_checkout()
        name = "slot_host.test_case"
        for body, rc, reason in (
                ("self.fail('child assertion')", 1, "UNITTEST_FAILED"),
                ("os._exit(7)", 7, "FIXTURE_CHILD_EXIT"),
                ("os._exit(0)", 1, "FIXTURE_CHILD_EXIT")):
            with self.subTest(body=body):
                self.write("slot_host/test_case.py", f"""
import os
import unittest
class Case(unittest.TestCase):
    def test_fixture(self):
        {body}
""")
                result = self.cli(name)
                self.assertEqual(result.returncode, rc, result.stderr)
                self.assertEqual(json.loads(result.stdout)["reason"], reason)
