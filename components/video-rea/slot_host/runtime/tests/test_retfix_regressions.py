# SPDX-License-Identifier: AGPL-3.0-only
"""Contrasts for pinned imports and the parent-compatible retention test harness."""

import os
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from slot_host.runtime import tools
from slot_host.runtime.tests import test_retention_flow as flow
from slot_host.runtime.tests import test_retention_integration as integration
from slot_host.runtime.tests import test_retention_service_e2e as e2e
from slot_host.runtime.tests.test_retention_source_auth import run_python


class RetfixHarnessTests(unittest.TestCase):
    def test_flow_harness_imports_and_builds_clients_without_retention_dataclasses(self):
        with patch.object(integration, "RetentionClients", SimpleNamespace), patch.object(
            integration, "RetentionIdentity", SimpleNamespace,
        ):
            try:
                namespace = runpy.run_path(flow.__file__)
                clients = namespace["Backend"]().live_clients(Path("/unused"), None)
            except TypeError as exc:
                self.fail(f"the flow harness never reached its assertions on the old runtime: {exc}")
        self.assertIsInstance(clients, SimpleNamespace)
        self.assertEqual(clients.runner.principal, "fixture/runner")
        self.assertIsNot(clients.inspector.client, clients.authority.client)
        self.assertFalse(namespace["_SUPPORTS_FLOW"])

    def test_e2e_harness_with_legacy_clients_reaches_server_setup(self):
        class SetupReached(Exception):
            pass

        def check_approval(destination, config):
            self.assertEqual(destination, "disposable approval")
            self.assertEqual(config, {})
            raise SetupReached()

        with tempfile.TemporaryDirectory() as directory:
            case = e2e.RetentionServiceTests()
            case.fixture(Path(directory))
            case.service = SimpleNamespace(
                TENANT="fixture/tenant", OTHER_TENANT="fixture/other", OTHER_AUTHORITY="fixture/other-authority",
                DENIAL="fixture/denial", ROLES={role: (role,) for role in ("authority", "runner", "inspector")},
            )
            case.wire = SimpleNamespace(admission_bytes=lambda *_: b"")
            case.server_fixture = SimpleNamespace(
                config={"policy_revision": "fixture/policy", "acl_revision": "fixture/acl"},
                client=lambda transport, role: (transport, role), approval={},
                approval_file="disposable approval", write=check_approval,
            )
            with patch.object(e2e, "RetentionClients", SimpleNamespace), patch.object(
                e2e, "RetentionIdentity", SimpleNamespace,
            ):
                try:
                    with self.assertRaises(SetupReached):
                        case.exercise_retained_flow("unix")
                except TypeError as exc:
                    self.fail(f"retained end-to-end setup crashed with legacy clients: {exc}")

    def test_measurement_fixture_passes_attempt_identity_only_out_of_band(self):
        from slot_host.measure import harness

        manifest = Path(harness.__file__).with_name("fixtures") / "manifest.json"
        dispatch = tools.dispatch

        def inspect_payload(tool, arguments, **options):
            self.assertNotIn("attempt_id", arguments["payload"])
            self.assertIsNotNone(options["live_authority"])
            return dispatch(tool, arguments, **options)

        with patch.object(tools, "dispatch", side_effect=inspect_payload) as observed:
            report = harness.run(manifest, "behaviour.record", "nominal", ("router",))
        observed.assert_called_once()
        self.assertTrue(report["ok"])

    @unittest.skipUnless(os.environ.get("REA_RETENTION_SRC"), "owner-pending: T01 (REA_RETENTION_SRC is unset)")
    def test_witness_parent_import_preserves_import_state_and_writes_no_bytecode(self):
        result = run_python("""
            import jsonschema
            from slot_host.runtime import retention_deployment, retention_witness

            source = Path(os.environ["REA_RETENTION_SRC"])
            before = sorted(source.rglob("*"))
            original_path = sys.path
            entries = original_path[:]
            sys.dont_write_bytecode = False
            profiles = retention_witness.pinned_profiles({})
            assert type(profiles) is retention_deployment.import_tools("retention_service.store").PinnedProfiles
            assert sys.dont_write_bytecode is False
            assert sys.path is original_path and sys.path == entries
            assert sorted(source.rglob("*")) == before
        """)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(os.environ.get("REA_RETENTION_SRC"), "owner-pending: T01 (REA_RETENTION_SRC is unset)")
    def test_e2e_import_refuses_foreign_cache_without_initializing_tools(self):
        result = run_python("""
            from types import ModuleType
            from unittest.mock import patch
            from slot_host.runtime.retention_deployment import _PinnedLoader
            from slot_host.runtime.tests.test_retention_service_e2e import RetentionServiceTests

            name = "retention_service.server.test_e2e"
            counterfeit = ModuleType(name)
            source = Path(os.environ["REA_RETENTION_SRC"])
            counterfeit.__file__ = str(source / "retention_service/server/test_e2e.py")
            sys.modules[name] = counterfeit
            before = (sys.path[:], sys.meta_path[:], sys.dont_write_bytecode)

            class E2E(RetentionServiceTests):
                pass

            with patch.object(_PinnedLoader, "exec_module") as initializer:
                try:
                    E2E.setUpClass()
                except ValueError as error:
                    assert f"foreign cached Tools module: {name}" in str(error), error
                else:
                    raise AssertionError("fixture admitted foreign Tools cache")
                finally:
                    E2E.doClassCleanups()
                initializer.assert_not_called()
            assert (sys.path[:], sys.meta_path[:], sys.dont_write_bytecode) == before
            assert sys.modules[name] is counterfeit
            assert "retention_service" not in sys.modules
        """)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(os.environ.get("REA_RETENTION_SRC"), "owner-pending: T01 (REA_RETENTION_SRC is unset)")
    def test_runtime_composition_refuses_preloaded_fixtures(self):
        result = run_python(r"""
            from unittest.mock import patch
            from slot_host.runtime.retention_deployment import (
                _PinnedLoader, import_tools, import_tools_fixture, load_local_retention, tools_fixture_witness,
            )

            fixture = import_tools_fixture("retention_service.server.test_e2e")
            store_fixture = sys.modules["tests.retention_store"]
            server = sys.modules["retention_service.server"]
            assert server.test_e2e is fixture
            assert sys.modules["tests"].retention_store is store_fixture
            execute = _PinnedLoader.exec_module

            for statement, dependency in (
                ("import tests.retention_store", "tests.retention_store"),
                ("from tests import retention_store", "tests.retention_store"),
                ("from . import test_e2e", fixture.__name__),
                ("from importlib import import_module; import_module('.test_e2e', __package__)", fixture.__name__),
            ):
                def check_fixture_dependency(loader, module):
                    if module.__name__ == "retention_service.server.local":
                        loader.body = (statement + "\nraise AssertionError('runtime consumed fixture')\n").encode()
                    execute(loader, module)

                with patch.object(_PinnedLoader, "exec_module", check_fixture_dependency):
                    try:
                        load_local_retention(observe_terminal=lambda *_: None)
                    except ModuleNotFoundError as error:
                        assert error.name == dependency and "fixture-only" in str(error), error
                    else:
                        raise AssertionError("runtime composition accepted fixture dependency")
                assert "retention_service.server.local" not in sys.modules
                assert not hasattr(server, "local")
                assert server.test_e2e is fixture
                assert sys.modules["tests"].retention_store is store_fixture

            assert load_local_retention(observe_terminal=lambda *_: None).clients.local_open
            load_witnesses = import_tools("retention_service.server.__main__").load_witnesses
            try:
                load_witnesses(fixture.__name__)
            except ModuleNotFoundError as error:
                assert error.name == fixture.__name__, error
            else:
                raise AssertionError("the runtime witness loader accepted a cached fixture")
            with tools_fixture_witness():
                assert load_witnesses(fixture.__name__) is fixture
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
