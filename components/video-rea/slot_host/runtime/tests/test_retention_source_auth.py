# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise source admission in a clean interpreter and through qualification."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest


_COMPONENT = Path(__file__).resolve().parents[3]
_SETUP = """
import os
from pathlib import Path
import site
import sys

sys.path[:0] = [sys.argv[1], site.getusersitepackages(), *site.getsitepackages()]
sys.dont_write_bytecode = True
"""


def run_python(code, *args, source=None):
    env = dict(os.environ)
    if source is not None:
        env["REA_RETENTION_SRC"] = str(source)
    return subprocess.run(
        (sys.executable, "-I", "-S", "-c", _SETUP + dedent(code), str(_COMPONENT), *map(str, args)),
        env=env, capture_output=True, timeout=25, text=True,
    )


@unittest.skipUnless(os.environ.get("REA_RETENTION_SRC"), "owner-pending: T01 (REA_RETENTION_SRC is unset)")
class RetentionSourceAuthTests(unittest.TestCase):
    def setUp(self):
        self.source = Path(os.environ["REA_RETENTION_SRC"])
        self.scratch = Path(self.enterContext(TemporaryDirectory()))
        self.copy = self.scratch / "src"

    def clone_source(self):
        shutil.copytree(self.source, self.copy)
        return self.copy

    def check_python(self, code, *args, source=None):
        result = run_python(code, *args, source=source)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_verified_snapshot_binds_manifest_revision_and_staged_bytes(self):
        from slot_host.retention_fixture import run
        from slot_host.runtime.retention_deployment import verified_tools_source

        raw = run._MANIFEST.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
                         "2bdf1f34ce67604383cf4faa413407edc08d6954464db6c8b159b880601a84c4")
        document = json.loads(raw)
        self.assertEqual(run._manifest(), document)
        source = verified_tools_source()
        self.assertEqual(source.root, self.source)
        self.assertEqual(source.tools_revision, "85d6cf9e55b03f07ab879946da8d943bb10d5911")
        self.assertEqual(source.tools_revision, document["tools_revision"])
        self.assertEqual({path.as_posix(): sha256(body).hexdigest() for path, body in source.files.items()},
                         {entry["path"]: entry["sha256"] for entry in document["entries"]
                          if entry["type"] == "file"})

    def test_changed_dependency_refuses_before_any_initializer(self):
        copy = self.clone_source()
        dependency = copy / "retention_service/store/store.py"
        data = dependency.read_bytes()
        dependency.chmod(0o600)
        dependency.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        dependency.chmod(0o400)
        self.assert_preimport_refusal(copy, "member digest differs")

    def test_writable_dependency_refuses_before_any_initializer(self):
        copy = self.clone_source()
        (copy / "retention_service/store/store.py").chmod(0o600)
        self.assert_preimport_refusal(copy, "not owner-controlled and read-only")

    def assert_preimport_refusal(self, copy, diagnostic):
        self.check_python("""
            from unittest.mock import patch
            from slot_host.runtime.retention_deployment import import_tools
            from slot_host.runtime.retention_deployment import _PinnedLoader

            before = (sys.path, sys.path[:], sys.meta_path[:], sys.dont_write_bytecode)
            with patch.object(_PinnedLoader, "exec_module") as initializer:
                try:
                    import_tools("retention_service.store")
                except ValueError as error:
                    assert sys.argv[2] in str(error), error
                else:
                    raise AssertionError("source accepted")
                initializer.assert_not_called()
            assert (sys.path, sys.path[:], sys.meta_path[:], sys.dont_write_bytecode) == before
            assert not any(name.startswith("retention_service") for name in sys.modules)
        """, diagnostic, source=copy)

    def test_foreign_opened_owner_refuses_before_any_initializer(self):
        self.check_python("""
            from types import SimpleNamespace
            from unittest.mock import patch
            from slot_host.runtime import retention_deployment as source
            from slot_host.runtime.retention_deployment import import_tools

            fstat = os.fstat
            target = Path(os.environ["REA_RETENTION_SRC"]) / "retention_service/store/store.py"
            target_inode = target.stat().st_ino

            def foreign_owner(fd):
                info = fstat(fd)
                if info.st_ino == target_inode:
                    return SimpleNamespace(st_mode=info.st_mode, st_uid=os.geteuid() + 1)
                return info

            with patch.object(source.os, "fstat", side_effect=foreign_owner), \
                    patch.object(source._PinnedLoader, "exec_module") as initializer:
                try:
                    import_tools("retention_service.store")
                except ValueError as error:
                    assert "not owner-controlled and read-only" in str(error), error
                else:
                    raise AssertionError("foreign owner accepted")
                initializer.assert_not_called()
            assert "retention_service" not in sys.modules
        """)

    def test_symlink_substitution_refuses_before_initializer(self):
        copy = self.clone_source()
        parent = copy / "retention_service" / "store"
        parent.chmod(0o700)
        target = parent / "store.py"
        target.unlink()
        target.symlink_to(self.source / "retention_service/store/store.py")
        parent.chmod(0o500)
        self.assert_preimport_refusal(copy, "cannot authenticate Tools source")

    def test_cached_module_refuses_even_with_matching_origin(self):
        self.check_python("""
            from types import ModuleType
            from unittest.mock import patch
            from slot_host.runtime.retention_deployment import import_tools
            from slot_host.runtime.retention_deployment import _PinnedLoader

            name = "retention_service.store"
            origin = Path(os.environ["REA_RETENTION_SRC"]) / "retention_service/store/__init__.py"
            counterfeit = ModuleType(name)
            counterfeit.__file__ = str(origin)
            sys.modules[name] = counterfeit
            before = sys.meta_path[:]
            with patch.object(_PinnedLoader, "exec_module") as initializer:
                try:
                    import_tools(name)
                except ValueError as error:
                    assert f"foreign cached Tools module: {name}" in str(error), error
                else:
                    raise AssertionError("foreign cached module accepted")
                initializer.assert_not_called()
            assert sys.meta_path == before
            assert sys.modules[name] is counterfeit
            assert "retention_service" not in sys.modules
            del sys.modules[name]
            valid = import_tools(name)
            assert valid is import_tools(name) and valid is not counterfeit
        """)

    def test_deferred_import_rechecks_before_loading_and_retains_cache(self):
        copy = self.clone_source()
        self.check_python("""
            import importlib
            from unittest.mock import patch
            from slot_host.runtime.retention_deployment import import_tools
            from slot_host.runtime.retention_deployment import _PinnedLoader

            package = import_tools("retention_service")
            name = "retention_service.store"
            dependency = Path(os.environ["REA_RETENTION_SRC"]) / "retention_service/store/store.py"
            dependency.chmod(0o600)
            before = sys.meta_path[:]
            with patch.object(_PinnedLoader, "exec_module") as initializer:
                try:
                    importlib.import_module(name)
                except ValueError as error:
                    assert "not owner-controlled and read-only" in str(error), error
                else:
                    raise AssertionError("deferred import accepted invalid source")
                initializer.assert_not_called()
            assert sys.meta_path == before
            assert name not in sys.modules and not hasattr(package, "store")
            dependency.chmod(0o400)
            loaded = importlib.import_module(name)
            assert loaded is import_tools(name)
        """, source=copy)

    def test_deferred_tools_function_refuses_foreign_cache_and_package_binding(self):
        self.check_python(r"""
            from types import ModuleType
            from unittest.mock import patch
            from slot_host.runtime.retention_deployment import import_tools
            from slot_host.runtime.retention_deployment import _PinnedLoader

            execute = _PinnedLoader.exec_module

            def add_deferred_imports(loader, module):
                if module.__name__ == "retention_service":
                    loader.body = (
                        b"from importlib import import_module\n"
                        b"def absolute():\n    import retention_service.store\n"
                        b"def relative():\n    from . import store\n"
                        b"def dynamic():\n    return import_module('.store', __package__)\n"
                    )
                execute(loader, module)

            with patch.object(_PinnedLoader, "exec_module", add_deferred_imports):
                parent = import_tools("retention_service")
            name = "retention_service.store"
            counterfeit = ModuleType(name)
            counterfeit.__file__ = str(Path(os.environ["REA_RETENTION_SRC"]) / "retention_service/store/__init__.py")

            def refuse(operation, diagnostic):
                with patch.object(_PinnedLoader, "exec_module") as initializer:
                    try:
                        operation()
                    except ValueError as error:
                        assert diagnostic in str(error), error
                    else:
                        raise AssertionError("foreign deferred import accepted")
                    initializer.assert_not_called()

            sys.modules[name] = counterfeit
            for operation in (parent.absolute, parent.relative, parent.dynamic):
                refuse(operation, f"foreign cached Tools module: {name}")
                assert sys.modules[name] is counterfeit
                assert not hasattr(parent, "store")
            del sys.modules[name]
            parent.store = counterfeit
            refuse(parent.relative, f"foreign Tools package binding: {name}")
            assert parent.store is counterfeit and name not in sys.modules
            del parent.store
            assert parent.dynamic() is parent.store
        """)

    def test_deferred_tools_initializer_failure_restores_import_state(self):
        self.check_python(r"""
            from unittest.mock import patch
            from slot_host.runtime.retention_deployment import import_tools
            from slot_host.runtime.retention_deployment import _PinnedLoader

            execute = _PinnedLoader.exec_module
            initialized = []

            def fail_after_dependency(loader, module):
                if module.__name__ == "retention_service":
                    loader.body = b"def deferred():\n    from . import server\n"
                elif module.__name__ == "retention_service.server":
                    loader.body = b"from .. import contracts\nraise ImportError('deferred initializer failed')\n"
                execute(loader, module)
                initialized.append(module.__name__)

            with patch.object(_PinnedLoader, "exec_module", fail_after_dependency):
                parent = import_tools("retention_service")
                registry = parent.__loader__.importer.loaded

                def state():
                    return (
                        {name: module for name, module in sys.modules.items() if name.startswith("retention_service")},
                        dict(registry), vars(parent).copy(), sys.meta_path[:],
                    )

                before = state()
                try:
                    parent.deferred()
                except ImportError as error:
                    assert str(error) == "deferred initializer failed", error
                else:
                    raise AssertionError("deferred import did not raise")
                assert "retention_service.contracts" in initialized
                assert state() == before, state()
            assert import_tools("retention_service.server") is parent.server
        """)

    def test_failed_import_restores_cached_parent_and_transitive_entries(self):
        self.check_python("""
            from importlib import import_module
            from unittest.mock import patch
            from slot_host.runtime.retention_deployment import import_tools
            from slot_host.runtime.retention_deployment import _PinnedLoader

            parent = import_tools("retention_service")
            before = sys.meta_path[:]
            execute = _PinnedLoader.exec_module

            def refuse(loader, module):
                if module.__name__ == "retention_service.store":
                    import_module("retention_service.contracts.validation")
                    raise ImportError("fixture import failure")
                execute(loader, module)

            with patch.object(_PinnedLoader, "exec_module", refuse):
                try:
                    import_tools("retention_service.store")
                except ImportError as error:
                    assert str(error) == "fixture import failure", error
                else:
                    raise AssertionError("fixture did not induce import failure")
            assert sys.meta_path == before
            assert sys.modules["retention_service"] is parent
            assert not hasattr(parent, "contracts") and not hasattr(parent, "store")
            assert [name for name in sys.modules if name.startswith("retention_service")] == ["retention_service"]
            assert import_tools("retention_service.store") is parent.store
        """)

    def test_qualification_child_rejects_byte_identical_source_substitution(self):
        copy = self.clone_source()
        self.check_python("""
            from subprocess import run
            from slot_host.runtime.retention_deployment import import_tools
            from slot_host.runtime.retention_deployment import tools_server_command

            import_tools("retention_service.server.__main__")
            command = tools_server_command("--help")
            result = run(command, capture_output=True, text=True, timeout=10)
            assert result.returncode == 0 and "--witness-module" in result.stdout, result.stderr
            env = dict(os.environ, REA_RETENTION_SRC=sys.argv[2])
            result = run(command, env=env, capture_output=True, text=True, timeout=10)
            assert result.returncode != 0 and not result.stdout, result
            assert "differs from the bound Tools source" in result.stderr, result.stderr

            os.environ.update(env)
            try:
                import_tools("retention_service.server.__main__")
            except ValueError as error:
                assert "differs from the bound Tools source" in str(error), error
            else:
                raise AssertionError("parent cache accepted the replacement source")
        """, copy)

    def test_runtime_import_never_resolves_tools_test_code(self):
        self.check_python("""
            from importlib import import_module
            from slot_host.runtime.retention_deployment import import_tools
            from slot_host.runtime.retention_deployment import import_tools_fixture

            name = "retention_service.server.test_e2e"
            try:
                import_tools(name)
            except ModuleNotFoundError as error:
                assert error.name == name
            else:
                raise AssertionError("runtime import admitted fixture code")
            assert "retention_service" not in sys.modules
            assert "tests.retention_store" not in sys.modules
            import_tools("retention_service")
            sys.path.insert(0, os.environ["REA_RETENTION_SRC"])
            try:
                import_module("tests.retention_store")
            except ModuleNotFoundError as error:
                assert error.name == "tests.retention_store", error
            else:
                raise AssertionError("runtime finder admitted store fixtures")
            fixture = import_tools_fixture(name)
            assert fixture.__name__ == name
            assert "tests.retention_store.test_store" in sys.modules
            try:
                import_tools(name)
            except ModuleNotFoundError as error:
                assert error.name == name
            else:
                raise AssertionError("runtime import admitted cached fixture code")
        """)

    def test_same_name_directory_swap_invalidates_the_source_binding(self):
        copy = self.clone_source()
        self.check_python("""
            import shutil
            from slot_host.runtime.retention_deployment import import_tools

            source = Path(os.environ["REA_RETENTION_SRC"])
            name = "retention_service.store"
            import_tools(name)
            original = source.rename(source.with_name("original"))
            shutil.copytree(original, source)
            try:
                import_tools(name)
            except ValueError as error:
                assert "differs from the bound Tools source" in str(error), error
            else:
                raise AssertionError("parent cache accepted a replaced directory")
        """, source=copy)
