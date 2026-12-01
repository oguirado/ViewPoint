"""CLI tool-protocol integration against an owner-only fake core socket.

[TARGET, unit decision] Default tool verbs require trusted registration and caps;
--json-arg holds a proposal for propose or an expectation for wait-verify.
"""

from concurrent.futures import ThreadPoolExecutor
import asyncio
import contextlib
import copy
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from metaviewer_agents.envelope import make_envelope, validate_envelope
from metaviewer_agents.client import ClientError, ToolClient
from metaviewer_agents import mcp_server

def registration(component):
    return {"endpoint": {"component": component, "instance": component + "-1"},
            "hello": {"schema": "hello/v0.2", "contract_version": "v0.2",
                      "component": component, "component_version": "0.1.1",
                      "component_commit": "0123456789abcdef0123456789abcdef01234567",
                      "dependencies": []}}


def config():
    return {"session_id": "sess-1", "core": registration("core"),
            "peers": [registration("agent"), registration("daemon")]}


DIGEST = "a" * 64
FRAME = {"schema": "frame_ref/v0.2", "surface_id": "surf-1",
         "generation": 2, "tick": 11, "ts_ns": 55, "width": 8,
         "height": 8, "format": "rgb24", "ramws_path": "/dev/shm/mv-frame",
         "sha256": DIGEST, "capture_us": 9}
OBSERVATION = {"schema": "observation/v0.2", "frame_ref": FRAME}
EXPECTATION = {"type": "text_present", "text": "done"}
PROPOSAL = {"schema": "action_proposal/v0.2", "proposal_id": "p-1",
            "surface_id": "surf-1",
            "based_on_frame": {"sha256": DIGEST, "generation": 2},
            "action": {"type": "click", "x": 4, "y": 5, "button": "left"},
            "expectation": EXPECTATION,
            "budget": {"max_ms": 500, "max_retries": 1}}
VERDICT = {"schema": "action_verdict/v0.2", "proposal_id": "p-1",
           "decision": "admitted", "core_seq": 7}
RECEIPT = {"schema": "action_receipt/v0.2", "proposal_id": "p-1",
           "executed_at_ns": 2000000, "after_frame": FRAME, "verified": True,
           "verification": {"method": "pixel", "detail": "region changed"},
           "error": ""}


class MvctlV02Tests(unittest.TestCase):
    @contextlib.contextmanager
    def core(self, replies):
        # A short private directory also keeps AF_UNIX paths below the OS cap.
        with tempfile.TemporaryDirectory(prefix="mvctl-") as directory:
            path = Path(directory) / "core.sock"
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
                listener.bind(str(path))
                path.chmod(0o600)
                listener.listen()
                listener.settimeout(5)
                calls, errors = [], []

                def serve():
                    try:
                        for builders in replies:
                            conn, _ = listener.accept()
                            with conn:
                                conn.settimeout(5)
                                with conn.makefile("rb") as reader:
                                    hello = validate_envelope(json.loads(reader.readline(65537)))
                                    self.assertEqual(hello["body"], registration("agent")["hello"])
                                    reply = make_envelope(
                                        msg_id="hello", from_component="core", from_instance="core-1",
                                        to_component="agent", to_instance="agent-1", session_id="sess-1",
                                        seq=1, body=registration("core")["hello"])
                                    if getattr(self, "_bad_hello", False):
                                        reply["body"]["component_commit"] = "f" * 40
                                    conn.sendall((json.dumps(reply) + "\n").encode())
                                    if getattr(self, "_bad_hello", False):
                                        self.assertEqual(reader.read(1), b"")
                                        continue
                                    for builder in builders:
                                        raw = reader.readline(65537)
                                        self.assertTrue(raw.endswith(b"\n"))
                                        request = validate_envelope(json.loads(raw))
                                        calls.append(request)
                                        body = builder(request["body"])
                                        reply = make_envelope(
                                            msg_id="reply", from_component="core",
                                            from_instance="core-1", to_component="agent",
                                            to_instance="agent-1", session_id="sess-1",
                                            seq=len(calls), body=body)
                                        if getattr(self, "_unknown_reply", False):
                                            reply["body"]["schema"] = "mv_tool_result/v9.9"
                                        conn.sendall((json.dumps(reply) + "\n").encode())
                                    self.assertEqual(reader.read(1), b"")
                    except BaseException as error:
                        errors.append(error)

                thread = threading.Thread(target=serve, daemon=True)
                thread.start()
                try:
                    yield path, calls
                except BaseException:
                    with contextlib.suppress(OSError):
                        listener.shutdown(socket.SHUT_RDWR)
                    thread.join(6)
                    raise
                else:
                    thread.join(6)
                    self.assertFalse(thread.is_alive(), "fake core did not stop")
                    if errors:
                        raise errors[0]

    def lane_flags(self, socket_path):
        trusted = socket_path.parent / "config.json"
        trusted.write_text(json.dumps(config()))
        return ["--config", str(trusted),
                "--socket", str(socket_path), "--session-id", "sess-1",
                "--agent-instance", "agent-1", "--core-instance", "core-1",
                "--timeout-ms", "2000", "--max-line-bytes", "65536",
                "--max-reply-bytes", "65536"]

    def run_argv(self, argv):
        return subprocess.run(
            argv,
            env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True,
            text=True, timeout=8)

    def cli(self, socket_path, command, *flags):
        return self.run_argv([sys.executable, "-m", "metaviewer_agents.mvctl", command,
                              *self.lane_flags(socket_path), *flags])

    def line(self, result, rc):
        self.assertEqual(result.returncode, rc, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue(result.stdout.endswith("\n"))
        self.assertEqual(result.stdout.count("\n"), 1)
        return json.loads(result.stdout)

    @staticmethod
    def reply(op, **fields):
        return lambda call: {"schema": "mv_tool_result/v0.2",
                             "request_id": call["request_id"], "op": op, **fields}

    def client(self, path):
        trusted = config()
        return ToolClient(str(path), session_id="sess-1", local=trusted["peers"][0],
                          core=trusted["core"], dependency_pins=[],
                          sequence_path=path.parent / "direct.seq", timeout_s=2,
                          max_line_bytes=65536, max_reply_bytes=65536)

    def test_bound_desk_relay_refusal_runs_readonly_recovery_on_cli_and_mcp(self):
        vp_direct = str(ROOT.parent / "components" / "vp-direct")
        with patch.object(sys, "path", [vp_direct, *sys.path]):
            from control import adapters_core
            from control.adapters_core.tests.test_adapters_core import FixtureCore, synthetic_catalog
            from control.core import control
            from expose import cli, mcp

        peer = FixtureCore(alter_reply=lambda reply: {
            **reply, "ok": False, "code": "DESK_RELAY_CHANGED", "result": {},
        })
        tool = "vp_capsule_call"
        identity = control.LaneIdentity("agent", "agent-1")
        fields = {"op": "add", "kind": "vm", "mode": "agent"}
        request = {"schema": control.REQUEST, "request_id": "fixture-desk-relay", "op": tool,
                   "context": {"caller": "agent", "agent_instance": "agent-1", "session_id": "sess-1"},
                   "args": fields, "dry_run": False}
        list_reply = self.reply("list", status="ok", surfaces=[], next_cursor=None)
        with self.core([[list_reply], [list_reply]]) as (path, list_calls):
            flags = self.lane_flags(path)
            with patch.object(control._validation, "_adapter_rows", return_value=synthetic_catalog()):
                registry = control.CapabilityRegistry()
                bindings = adapters_core.build_bindings(registry, peer)
                dispatchers = [control.Dispatcher(
                    registry, control.RequestStore(path.parent / name),
                    pace_risk=lambda *_: True, lease_epoch=lambda *_: True, bindings=bindings,
                ) for name in ("cli.sqlite", "mcp.sqlite")]
                request_file = path.parent / "request.json"
                request_file.write_bytes(control.canonical_bytes(request))
                binding = cli.TransportBinding(
                    str(path), "sess-1", "core-1", identity, 2000, 65536, 65536, config=flags[1],
                )
                cli_argv = ["capsule", *flags[2:], "--json-arg", str(request_file)]
                with self.assertRaisesRegex(ValueError, "must belong to the MCP caller lane"):
                    mcp.MCPServer(dispatchers[1], identity, binding_context={"session_id": "foreign"},
                                  transport_binding=binding)
                server = mcp.MCPServer(dispatchers[1], identity, transport_binding=binding)
                call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                    "name": tool, "arguments": dict(fields, request_id=request["request_id"], dry_run=False),
                }}
                refusal_pairs = []
                for _ in range(2):
                    out, err = StringIO(), StringIO()
                    rc = cli.run(cli_argv, dispatchers[0], binding, stdout=out, stderr=err)
                    response = BytesIO()
                    mcp.serve(server, BytesIO(control.canonical_bytes(call)), response)
                    result = json.loads(response.getvalue())["result"]
                    wire = json.loads(out.getvalue())
                    self.assertEqual((rc, wire["ok"], wire["code"]), (3, False, "DESK_RELAY_CHANGED"))
                    self.assertTrue(result["isError"])
                    self.assertEqual(wire, json.loads(result["content"][0]["text"]))
                    self.assertTrue(err.getvalue(), "bound CLI refusal omitted its recovery response")
                    cli_refusal = json.loads(err.getvalue())
                    mcp_refusal = result["_meta"]["viewpoint/desk_refusal"]
                    self.assertEqual(cli_refusal, mcp_refusal)
                    refusal_pairs.append((cli_refusal, mcp_refusal))
                self.assertEqual(refusal_pairs[0], refusal_pairs[1])

            for refusal in refusal_pairs[0]:
                control.validate_contract("vp.desk_refusal/v1", refusal)
                self.assertEqual(refusal["reason"], "desk_relay_changed")
                self.assertIsNone(refusal["retry_after"])
                self.assertEqual(refusal["next_command"]["scope"], "current_lane")
            foreign = path.parent / "foreign.json"
            foreign.write_text(json.dumps({**config(), "session_id": "foreign"}))
            with patch.dict(os.environ, {"MV_CORE_CONFIG": str(foreign)}):
                cli_recovery, mcp_recovery = [
                    self.run_argv(refusal["next_command"]["argv"]) for refusal in refusal_pairs[0]
                ]
            self.assertEqual(
                (cli_recovery.returncode, mcp_recovery.returncode), (0, 0),
                f"CLI stderr: {cli_recovery.stderr}\nMCP stderr: {mcp_recovery.stderr}",
            )
            for recovery in (cli_recovery, mcp_recovery):
                listed = self.line(recovery, 0)
                self.assertEqual((listed["op"], listed["surfaces"]), ("list", []))

        self.assertEqual([row[0] for row in peer.calls], ["execute", "execute"])
        self.assertEqual([call["body"]["op"] for call in list_calls], ["list", "list"])
        self.assertTrue(all(call["session_id"] == "sess-1" for call in list_calls))

    def _assert_converged_desk_operation(self, initial_cli, initial_mcp, replay_cli, replay_mcp,
                                         expected_reply, expected_tx, extract_tx):
        self.assertTrue(initial_cli["ok"] or initial_mcp["ok"])
        for label, body in (("initial_cli", initial_cli), ("initial_mcp", initial_mcp)):
            if body["ok"]:
                self.assertEqual(body, expected_reply, f"{label} diverged from original reply")
                self.assertEqual(extract_tx(body), expected_tx, f"{label} diverged from original transaction")
            else:
                self.assertEqual(body["code"], "UNCERTAIN_OUTCOME")
                self.assertEqual(body["result"], {})
        for label, body in (("replay_cli", replay_cli), ("replay_mcp", replay_mcp)):
            self.assertTrue(body["ok"])
            self.assertEqual(body, expected_reply, f"{label} diverged from original reply")
            self.assertEqual(extract_tx(body), expected_tx, f"{label} diverged from original transaction")

    PINNED_TOOLS_COMMIT = "8a00cea74ce8bdd4032d0bc30b86c0c076221208"
    PINNED_TOOLS_ARCHIVE_SHA256 = "fc60edc043cdbbd8ef72f32b4083dc4eaf457df68a71559b6290edcdfefdd10f"
    EXPECTED_TOOLS_SIGNERS = {
        "main": ["main", "local-main"],
        "tools": ["tools", "local-tools"],
    }
    REQUIRED_TOOLS_MODULES = {
        "tools.vp_fc_wire": "tools/vp_fc_wire.py",
        "tools.vp_fc_transport": "tools/vp_fc_transport.py",
        "tools.vp_fc_admission": "tools/vp_fc_admission.py",
        "tools.vp_fc_custody": "tools/vp_fc_custody.py",
        "tools.vp_fc_store": "tools/vp_fc_store.py",
        "tools.vp_scale_capacity": "tools/vp_scale_capacity.py",
        "test_vp_fcbootl": "tests/test_vp_fcbootl.py",
        "test_vp_qemu_desk": "tests/test_vp_qemu_desk.py",
        "tests.vp_fixture_process": "tests/vp_fixture_process.py",
    }

    def _load_pinned_tools_archive_index(self, tools_repo=None):
        import hashlib
        import tarfile

        repo = Path(
            tools_repo
            or os.environ.get(
                "VP_TOOLS_REPO",
                "/home/OPERATOR/Documents/Codex/2026-11-20/le/work/viewpoint-implementation/waves/vp-tools-0/integ-1127",
            )
        )
        resolved = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "--verify", f"{self.PINNED_TOOLS_COMMIT}^{{commit}}"],
            text=True, timeout=15,
        ).strip()
        self.assertEqual(resolved, self.PINNED_TOOLS_COMMIT)
        archive_bytes = subprocess.check_output(
            ["git", "-C", str(repo), "archive", self.PINNED_TOOLS_COMMIT],
            timeout=15,
        )
        archive_sha256 = hashlib.sha256(archive_bytes).hexdigest()
        self.assertEqual(archive_sha256, self.PINNED_TOOLS_ARCHIVE_SHA256)
        file_digests = {}
        with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    extracted = tar.extractfile(member)
                    if extracted is not None:
                        file_digests[member.name] = hashlib.sha256(extracted.read()).hexdigest()
        return archive_bytes, archive_sha256, file_digests

    def _extract_pinned_tools_archive(self, pinned_dir, tools_repo=None):
        import importlib
        import shutil
        import tarfile

        archive_bytes, archive_sha256, file_digests = self._load_pinned_tools_archive_index(tools_repo=tools_repo)
        dest = Path(pinned_dir)
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True, mode=0o700)
        with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:") as tar:
            tar.extractall(dest, filter="data")
        importlib.invalidate_caches()
        return dest.resolve(), archive_sha256, file_digests

    def _verify_imported_tools_modules(self, file_digests, *, allowed_root):
        import ast
        import hashlib
        import importlib.machinery
        import inspect
        import types

        if allowed_root is None:
            raise AssertionError("allowed_root is required for Tools pin verification")
        tools_root = Path(allowed_root).resolve()
        if not tools_root.is_dir():
            raise AssertionError(f"allowed_root missing: {tools_root}")

        tools_pkg = sys.modules.get("tools")
        if tools_pkg is None or not hasattr(tools_pkg, "__path__"):
            raise AssertionError("tools package missing __path__")
        pkg_init = getattr(tools_pkg, "__file__", None)
        if pkg_init is not None and Path(pkg_init).resolve() != (tools_root / "tools" / "__init__.py").resolve():
            raise AssertionError(f"unverified tools.__file__: {pkg_init}")
        pkg_paths = [Path(p).resolve() for p in tools_pkg.__path__]
        expected_tools_dir = (tools_root / "tools").resolve()
        if not pkg_paths or pkg_paths[0] != expected_tools_dir:
            raise AssertionError(f"tools.__path__ head {pkg_paths} != {expected_tools_dir}")
        archive_tool_names = {
            Path(rel).name for rel in file_digests if rel.startswith("tools/") and rel.endswith(".py")
        }
        for extra_path in pkg_paths[1:]:
            if extra_path == expected_tools_dir:
                continue
            for tool_leaf in archive_tool_names:
                if (extra_path / tool_leaf).exists():
                    raise AssertionError(f"conflicting Tools namespace path {extra_path} shadows {tool_leaf}")

        for req_mod in self.REQUIRED_TOOLS_MODULES:
            if req_mod not in sys.modules:
                raise AssertionError(f"required Tools module {req_mod} is not imported")

        checked_modules = {}
        candidate_names = sorted({
            *self.REQUIRED_TOOLS_MODULES,
            *(
                name for name, mod in list(sys.modules.items())
                if name.startswith("tools.")
                or name.startswith("test_vp_")
                or name in ("vp_fixture_process", "tests.vp_fixture_process")
                or (
                    isinstance(getattr(mod, "__file__", None), str)
                    and getattr(mod, "__file__", "")
                    and Path(mod.__file__).resolve().is_relative_to(tools_root)
                )
            ),
        })
        for mod_name in candidate_names:
            mod = sys.modules.get(mod_name)
            if not isinstance(mod, types.ModuleType):
                raise AssertionError(f"imported Tools module {mod_name} is not a ModuleType")
            mod_file = getattr(mod, "__file__", None)
            if not isinstance(mod_file, str) or not mod_file:
                raise AssertionError(f"imported Tools module {mod_name} lacks __file__")
            mod_path = Path(mod_file).resolve()
            if not mod_path.is_file() or not mod_path.is_relative_to(tools_root):
                raise AssertionError(f"imported Tools module {mod_name} outside {tools_root}: {mod_path}")
            spec = getattr(mod, "__spec__", None)
            if not isinstance(spec, importlib.machinery.ModuleSpec) or spec.name != mod_name:
                raise AssertionError(f"imported Tools module {mod_name} lacks verified ModuleSpec")
            if not isinstance(spec.loader, importlib.machinery.SourceFileLoader):
                raise AssertionError(f"imported Tools module {mod_name} has non-file loader {spec.loader!r}")
            if not spec.origin or Path(spec.origin).resolve() != mod_path or Path(spec.loader.path).resolve() != mod_path:
                raise AssertionError(f"imported Tools module {mod_name} spec path mismatch")
            rel_path = mod_path.relative_to(tools_root).as_posix()
            expected_rel = self.REQUIRED_TOOLS_MODULES.get(mod_name)
            if expected_rel is not None and rel_path != expected_rel:
                raise AssertionError(f"{mod_name} resolved to {rel_path}, expected {expected_rel}")
            if rel_path not in file_digests:
                raise AssertionError(f"{mod_name} ({rel_path}) absent from pinned commit {self.PINNED_TOOLS_COMMIT}")
            raw_bytes = mod_path.read_bytes()
            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
            if actual_sha != file_digests[rel_path]:
                raise AssertionError(
                    f"{mod_name} ({rel_path}) sha256 {actual_sha} != pinned {file_digests[rel_path]}"
                )

            tree = ast.parse(raw_bytes, filename=str(mod_path))
            compiled = compile(raw_bytes, str(mod_path), "exec")
            code_consts = {
                const.co_name: const
                for const in compiled.co_consts
                if isinstance(const, types.CodeType) and not const.co_name.startswith("<")
            }
            for node in tree.body:
                if isinstance(node, ast.FunctionDef):
                    raw_fn = mod.__dict__.get(node.name)
                    unwrapped = inspect.unwrap(raw_fn) if raw_fn is not None else None
                    if not inspect.isfunction(unwrapped):
                        raise AssertionError(f"{mod_name}.{node.name} missing or not a function")
                    if Path(unwrapped.__code__.co_filename).resolve() != mod_path:
                        raise AssertionError(f"{mod_name}.{node.name} co_filename mismatch")
                    if unwrapped.__code__.co_code != code_consts[node.name].co_code:
                        raise AssertionError(f"{mod_name}.{node.name} bytecode diverged from pinned file")
            for attr_val in mod.__dict__.values():
                unwrapped = inspect.unwrap(attr_val) if callable(attr_val) else None
                if inspect.isfunction(unwrapped) and unwrapped.__module__ == mod_name:
                    if Path(unwrapped.__code__.co_filename).resolve() != mod_path:
                        raise AssertionError(f"{mod_name} carries foreign function {unwrapped!r}")

            checked_modules[rel_path] = actual_sha

        fcbootl_mod = sys.modules["test_vp_fcbootl"]
        signers = {
            "main": list(getattr(fcbootl_mod, "MAIN_SIGNER", ())),
            "tools": list(getattr(fcbootl_mod, "TOOLS_SIGNER", ())),
        }
        if signers != self.EXPECTED_TOOLS_SIGNERS:
            raise AssertionError(f"test_vp_fcbootl signers {signers} != {self.EXPECTED_TOOLS_SIGNERS}")

        wire_mod = sys.modules["tools.vp_fc_wire"]
        schema_root = Path(getattr(wire_mod, "SCHEMA_ROOT", "")).resolve()
        if schema_root != (tools_root / "tools" / "vp_tools_schemas").resolve():
            raise AssertionError(f"unverified wire.SCHEMA_ROOT: {schema_root}")
        verified_schemas = {}
        for rel_schema in sorted(file_digests):
            if rel_schema.startswith("tools/vp_tools_schemas/") and rel_schema.endswith(".json"):
                schema_file = tools_root / rel_schema
                if not schema_file.is_file():
                    raise AssertionError(f"missing pinned schema {rel_schema}")
                actual_schema_sha = hashlib.sha256(schema_file.read_bytes()).hexdigest()
                if actual_schema_sha != file_digests[rel_schema]:
                    raise AssertionError(f"schema {rel_schema} diverged from pinned commit")
                verified_schemas[rel_schema] = actual_schema_sha
        if not verified_schemas:
            raise AssertionError("no Tools schemas verified")

        return (
            tools_root,
            {rel: checked_modules[rel] for rel in sorted(self.REQUIRED_TOOLS_MODULES.values())},
            dict(sorted(checked_modules.items())),
            verified_schemas,
            signers,
        )

    def _bootstrap_pinned_tools(self, pinned_dir, extra_deps):
        import importlib

        extracted_root, archive_sha256, file_digests = self._extract_pinned_tools_archive(pinned_dir)
        for mod_name in [
            m for m in list(sys.modules)
            if m == "tools"
            or m.startswith("tools.")
            or m.startswith("test_vp_")
            or m in ("vp_fixture_process", "tests.vp_fixture_process")
        ]:
            sys.modules.pop(mod_name, None)

        tools_paths = [str(extracted_root), str(extracted_root / "tests")]
        archive_tool_names = {
            Path(rel).name for rel in file_digests if rel.startswith("tools/") and rel.endswith(".py")
        }
        scrubbed_sys_path = [
            entry for entry in sys.path
            if Path(entry or ".").resolve() in {extracted_root, (extracted_root / "tests").resolve()}
            or (
                not (Path(entry or ".").resolve() / "test_vp_fcbootl.py").exists()
                and not any((Path(entry or ".").resolve() / "tools" / leaf).exists() for leaf in archive_tool_names)
            )
        ]
        saved_tests_pkg = sys.modules.pop("tests", None)
        try:
            with patch.object(sys, "path", [*tools_paths, *extra_deps, *scrubbed_sys_path]):
                for req_mod in self.REQUIRED_TOOLS_MODULES:
                    importlib.import_module(req_mod)
                verified_root, verified_modules, resolved_modules, verified_schemas, signers = (
                    self._verify_imported_tools_modules(file_digests, allowed_root=extracted_root)
                )
        finally:
            if saved_tests_pkg is not None:
                sys.modules["tests"] = saved_tests_pkg

        return tools_paths, {
            "commit": self.PINNED_TOOLS_COMMIT,
            "archive_sha256": archive_sha256,
            "source": "pinned_archive",
            "verified_root": str(verified_root),
            "modules": verified_modules,
            "resolved_modules": resolved_modules,
            "schemas": verified_schemas,
            "signers": signers,
        }

    def test_tools_bootstrap_verifies_pinned_commit_and_rejects_unverified_preload(self):
        import importlib.machinery
        import types

        extra_deps = [
            p for p in (
                os.environ.get("VP_PYDEPS"),
                "/home/OPERATOR/.fc5-deps.OCkjo9Fd",
                "/home/OPERATOR/.cache/integ-regfix-196c39ff/pydeps",
            )
            if p and Path(p).is_dir()
        ]
        _, _, file_digests = self._load_pinned_tools_archive_index()
        with tempfile.TemporaryDirectory(prefix="mvctl-tools-pin-") as tmp_dir:
            tmp_path = Path(tmp_dir)
            saved_mods = {
                m: sys.modules[m]
                for m in list(sys.modules)
                if m == "tools"
                or m.startswith("tools.")
                or m.startswith("test_vp_")
                or m in ("vp_fixture_process", "tests.vp_fixture_process")
            }
            try:
                # 1. Synthetic preloaded modules without __file__ are rejected and evicted.
                genuine_tree, _, _ = self._extract_pinned_tools_archive(tmp_path / "genuine-tree")
                fake_tools = types.ModuleType("tools")
                fake_wire = types.ModuleType("tools.vp_fc_wire")
                fake_wire.DESK_ADMISSION_CHANGES = ("desk-open", "desk-hold")
                fake_tools.vp_fc_wire = fake_wire
                fake_td = types.ModuleType("test_vp_qemu_desk")
                sys.modules.update({
                    "tools": fake_tools,
                    "tools.vp_fc_wire": fake_wire,
                    "test_vp_qemu_desk": fake_td,
                })
                with self.assertRaises(AssertionError):
                    self._verify_imported_tools_modules(file_digests, allowed_root=genuine_tree)

                _, pin_from_archive = self._bootstrap_pinned_tools(tmp_path / "archive-1", extra_deps)
                self.assertEqual(pin_from_archive["commit"], self.PINNED_TOOLS_COMMIT)
                self.assertEqual(pin_from_archive["archive_sha256"], self.PINNED_TOOLS_ARCHIVE_SHA256)
                self.assertEqual(pin_from_archive["source"], "pinned_archive")
                self.assertEqual(len(pin_from_archive["schemas"]), 21)
                self.assertIsNot(sys.modules["tools.vp_fc_wire"], fake_wire)

                # 2. Synthetic preloaded modules whose __file__ (and forged ModuleSpec) point at genuine pinned
                # files are rejected by _verify_imported_tools_modules and evicted by _bootstrap_pinned_tools.
                synth_tools = types.ModuleType("tools")
                synth_tools.__path__ = [str(genuine_tree / "tools")]
                sys.modules["tools"] = synth_tools
                for mod_name, rel_path in self.REQUIRED_TOOLS_MODULES.items():
                    real_path = str((genuine_tree / rel_path).resolve())
                    synth_mod = types.ModuleType(mod_name)
                    synth_mod.__file__ = real_path
                    loader = importlib.machinery.SourceFileLoader(mod_name, real_path)
                    synth_mod.__spec__ = importlib.machinery.ModuleSpec(mod_name, loader, origin=real_path)
                    if mod_name == "tools.vp_fc_wire":
                        synth_mod.SCHEMA_ROOT = genuine_tree / "tools" / "vp_tools_schemas"
                        synth_mod.SYNTHETIC_SENTINEL = "synthetic-preload"
                        synth_tools.vp_fc_wire = synth_mod
                    if mod_name == "test_vp_fcbootl":
                        synth_mod.MAIN_SIGNER = ("main", "local-main")
                        synth_mod.TOOLS_SIGNER = ("tools", "local-tools")
                    sys.modules[mod_name] = synth_mod

                with self.assertRaises(AssertionError):
                    self._verify_imported_tools_modules(file_digests, allowed_root=genuine_tree)

                _, pin_evicted_synth = self._bootstrap_pinned_tools(tmp_path / "archive-synth-evict", extra_deps)
                self.assertEqual(pin_evicted_synth["source"], "pinned_archive")
                self.assertEqual(pin_evicted_synth["verified_root"], str((tmp_path / "archive-synth-evict").resolve()))
                from tools import vp_fc_wire as reloaded_wire
                self.assertFalse(hasattr(reloaded_wire, "SYNTHETIC_SENTINEL"))
                self.assertEqual(
                    Path(reloaded_wire.__file__).resolve(),
                    (tmp_path / "archive-synth-evict" / "tools" / "vp_fc_wire.py").resolve(),
                )

                # 3. A 1-line modification to an imported on-disk Tools module fails verification and reloads archive.
                wire_on_disk = Path(sys.modules["tools.vp_fc_wire"].__file__)
                wire_on_disk.write_bytes(wire_on_disk.read_bytes() + b"\n# unverified-edit\n")
                evict_root = (tmp_path / "archive-synth-evict").resolve()
                archive_tool_names = {
                    Path(rel).name for rel in file_digests if rel.startswith("tools/") and rel.endswith(".py")
                }
                clean_check_path = [
                    str(evict_root),
                    str(evict_root / "tests"),
                    *(
                        entry for entry in sys.path
                        if Path(entry or ".").resolve() in {evict_root, evict_root / "tests"}
                        or (
                            not (Path(entry or ".").resolve() / "test_vp_fcbootl.py").exists()
                            and not any((Path(entry or ".").resolve() / "tools" / leaf).exists() for leaf in archive_tool_names)
                        )
                    ),
                ]
                with patch.object(sys, "path", clean_check_path):
                    with self.assertRaisesRegex(AssertionError, "sha256"):
                        self._verify_imported_tools_modules(file_digests, allowed_root=evict_root)
                _, pin_reloaded = self._bootstrap_pinned_tools(tmp_path / "archive-2", extra_deps)
                self.assertEqual(pin_reloaded["source"], "pinned_archive")
                self.assertEqual(pin_reloaded["verified_root"], str((tmp_path / "archive-2").resolve()))
            finally:
                for m in [
                    k for k in list(sys.modules)
                    if k == "tools"
                    or k.startswith("tools.")
                    or k.startswith("test_vp_")
                    or k in ("vp_fixture_process", "tests.vp_fixture_process")
                ]:
                    sys.modules.pop(m, None)
                sys.modules.update(saved_mods)

    def test_desk_hold_and_ready_recovery_across_cli_and_mcp_with_client_exit(self):
        from contextlib import redirect_stderr, redirect_stdout
        from dataclasses import replace
        import hashlib
        import importlib

        vp_direct = str(ROOT.parent / "components" / "vp-direct")
        da_tools = str(ROOT.parent / "daemon-adapter" / "tools")
        da_headless = str(ROOT.parent / "daemon-adapter" / "internal" / "headless")
        extra_deps = [
            p for p in (
                os.environ.get("VP_PYDEPS"),
                "/home/OPERATOR/.fc5-deps.OCkjo9Fd",
                "/home/OPERATOR/.cache/integ-regfix-196c39ff/pydeps",
            )
            if p and Path(p).is_dir()
        ]

        # Always run the composed parent inside a fresh interpreter whose Tools modules are loaded
        # directly from a verified git archive before any fixture import.
        if os.environ.get("VP_MVCTL_FRESH_PARENT_ACTIVE") != "1":
            with tempfile.TemporaryDirectory(prefix="mvctl-fresh-parent-") as outer_tmp:
                outer_path = Path(outer_tmp)
                fresh_tools_dir, exp_archive_sha, _ = self._extract_pinned_tools_archive(
                    outer_path / "tools-pinned-8a00cea74",
                )
                receipt_out = outer_path / "verified-tools-pin-out.json"
                fresh_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
                fresh_env["VP_MVCTL_FRESH_PARENT_ACTIVE"] = "1"
                fresh_env["VP_MVCTL_FRESH_TOOLS_DIR"] = str(fresh_tools_dir)
                fresh_env["VP_MVCTL_PIN_RECEIPT_OUT"] = str(receipt_out)
                fresh_env["PYTHONPATH"] = os.pathsep.join([
                    str(fresh_tools_dir),
                    str(fresh_tools_dir / "tests"),
                    str(ROOT),
                    vp_direct,
                    da_headless,
                    da_tools,
                    *extra_deps,
                ])
                proc = subprocess.run(
                    [
                        sys.executable, "-B", str(Path(__file__).resolve()),
                        "MvctlV02Tests.test_desk_hold_and_ready_recovery_across_cli_and_mcp_with_client_exit",
                    ],
                    env=fresh_env, capture_output=True, text=True, timeout=240,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
                self.assertTrue(receipt_out.is_file(), "fresh composed parent did not emit verified-tools-pin receipt")
                receipt = json.loads(receipt_out.read_text(encoding="utf-8"))
                self.assertEqual(receipt["commit"], self.PINNED_TOOLS_COMMIT)
                self.assertEqual(receipt["archive_sha256"], exp_archive_sha)
                self.assertEqual(receipt["verified_root"], str(fresh_tools_dir))
                self.assertEqual(set(receipt["modules"]), set(self.REQUIRED_TOOLS_MODULES.values()))
                self.assertEqual(len(receipt["schemas"]), 21)
                self.assertEqual(receipt["signers"], self.EXPECTED_TOOLS_SIGNERS)
                self.assertNotEqual(receipt["parent_interpreter"]["pid"], os.getpid())
                self.assertTrue(receipt["parent_interpreter"]["fresh_before_import"])
                self.assertTrue(receipt["child_interpreter"]["fresh_before_import"])
                self.assertGreater(receipt["child_interpreter"]["emitted_command_count"], 0)
                self.assertEqual(receipt["parent_interpreter"]["modules"], receipt["modules"])
                self.assertEqual(receipt["child_interpreter"]["modules"], receipt["modules"])
                self.assertEqual(receipt["parent_interpreter"]["schemas"], receipt["schemas"])
                self.assertEqual(receipt["child_interpreter"]["schemas"], receipt["schemas"])
                return

        parent_fresh_before_import = not any(
            m == "tools"
            or m.startswith("tools.")
            or m.startswith("test_vp_")
            or m in ("vp_fixture_process", "tests.vp_fixture_process", "b5_desk_driver", "b5_desk_preflight", "b5_desk_driver_integration")
            for m in list(sys.modules)
        )
        self.assertTrue(parent_fresh_before_import, "composed parent must start with zero preloaded Tools/driver modules")

        fresh_tools_dir = Path(os.environ["VP_MVCTL_FRESH_TOOLS_DIR"]).resolve()
        _, archive_sha256, file_digests = self._load_pinned_tools_archive_index()
        tools_paths = [str(fresh_tools_dir), str(fresh_tools_dir / "tests")]

        # Negative control on convergence helper: two ok=True initial replies carrying different
        # transactions must be rejected even if both later replays return the CLI result.
        synth_cli = {"ok": True, "code": "OK", "result": {"capsule_id": "desk-tx1"}}
        synth_mcp = {"ok": True, "code": "OK", "result": {"capsule_id": "desk-tx2"}}
        with self.assertRaisesRegex(AssertionError, "diverged"):
            self._assert_converged_desk_operation(
                synth_cli, synth_mcp, synth_cli, synth_cli,
                synth_cli, "desk-tx1", lambda body: body["result"]["capsule_id"],
            )

        tool = "vp_capsule_call"
        add_fields = {"op": "add", "kind": "vm", "mode": "agent", "profile_id": "notepad-vm"}
        list_reply = self.reply("list", status="ok", surfaces=[], next_cursor=None)

        with self.core([[list_reply], [list_reply]]) as (path, list_calls):
            archive_tool_names = {
                Path(rel).name for rel in file_digests if rel.startswith("tools/") and rel.endswith(".py")
            }
            scrubbed_parent_path = [
                entry for entry in sys.path
                if Path(entry or ".").resolve() in {fresh_tools_dir, (fresh_tools_dir / "tests").resolve()}
                or (
                    not (Path(entry or ".").resolve() / "test_vp_fcbootl.py").exists()
                    and not any((Path(entry or ".").resolve() / "tools" / leaf).exists() for leaf in archive_tool_names)
                )
            ]
            saved_tests_pkg = sys.modules.pop("tests", None)
            try:
                with patch.object(sys, "path", [*tools_paths, *extra_deps, *scrubbed_parent_path]):
                    for req_mod in self.REQUIRED_TOOLS_MODULES:
                        importlib.import_module(req_mod)
                    verified_root, verified_modules, resolved_modules, verified_schemas, signers = (
                        self._verify_imported_tools_modules(file_digests, allowed_root=fresh_tools_dir)
                    )
            finally:
                if saved_tests_pkg is not None:
                    sys.modules["tests"] = saved_tests_pkg

            self.assertEqual(verified_root, fresh_tools_dir)

            active_sys_path = [*tools_paths, vp_direct, da_headless, da_tools, *extra_deps, *scrubbed_parent_path]
            with patch.object(sys, "path", active_sys_path):
                from control.core import control
                import test_vp_qemu_desk as tools_desk
                from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
                from tools import vp_fc_wire as wire
                import b5_desk_driver as driver
                import b5_desk_preflight as preflight
                from b5_desk_driver_integration import ADAPTER, CHILD_SITECUSTOMIZE_TEMPLATE
                from fc_boot import write_record
                from fc_boot_owner import read_record

                tools = tools_desk.QemuDesk()
                self.addCleanup(tools.doCleanups)
                tools.setUp()
                child_pin_log = tools.root / "child-tools-pins.jsonl"
                child_pin_digests_json = tools.root / "expected-tools-archive-digests.json"
                child_pin_digests_json.write_text(
                    json.dumps({
                        "verified_root": str(fresh_tools_dir),
                        "file_digests": file_digests,
                        "required_modules": self.REQUIRED_TOOLS_MODULES,
                        "expected_signers": self.EXPECTED_TOOLS_SIGNERS,
                    }, sort_keys=True),
                    encoding="utf-8",
                )
                pin_receipt_path = tools.root / "verified-tools-pin.json"
                fx = tools.fx
                fx.boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
                tools.headroom = replace(tools.headroom, boot_id=fx.boot)

                flags = self.lane_flags(path)
                store_path = path.parent / "shared-t18.sqlite"
                backend_sock = path.parent / "desk-backend.sock"
                runner_path = path.parent / "t18_lane_client.py"
                refusals_dir = path.parent / "desk-refusals"
                refusals_dir.mkdir(mode=0o700)
                journal_dir = tools.root / "driver-journal"
                journal_dir.mkdir(mode=0o700, exist_ok=True)
                primary_ledger = tools.root / "LIVE_LINES.jsonl"
                primary_ledger.touch()
                alternate_ledger = tools.root / "ALT_LIVE_LINES.jsonl"
                alternate_ledger.touch()
                wrong_backend_ledger = tools.root / "WRONG_BACKEND_LIVE_LINES.jsonl"
                wrong_backend_ledger.touch()
                spawn_log = tools.root / "mvctl-adapter-spawns.log"

                adapter_path = tools.root / "counting_desk_adapter.py"
                adapter_src = (ADAPTER % (str(fx.cgroups), str(fx.proc), str(fx.runtime))).replace(
                    '    if os.path.lexists(root / "fixture-no-spawn"):\n        return None\n',
                    '    if os.path.lexists(root / "fixture-no-spawn"):\n        return None\n'
                    f'    with open({str(spawn_log)!r}, "a", encoding="utf-8") as _sp:\n'
                    '        _sp.write(claim["attempt_id"] + "\\n")\n',
                )
                adapter_path.write_text(adapter_src, encoding="utf-8")
                adapter_pin = {
                    "path": str(adapter_path),
                    "sha256": hashlib.sha256(adapter_path.read_bytes()).hexdigest(),
                }

                profile_path = tools.root / "desk-profile.json"
                guardian_path = tools.root / "guardian.json"
                write_record(profile_path, tools.profile)
                write_record(guardian_path, tools.policy)
                base_cfg = {
                    "mode": "TOOLS_SOCKET",
                    "host_id": fx.config["host_id"],
                    "socket_path": fx.endpoint,
                    "contract_root": str(wire.SCHEMA_ROOT),
                    "journal_root": str(journal_dir),
                    "live_lines": str(primary_ledger),
                    "cgroup_root": str(fx.cgroups),
                    "runtime_root": str(fx.runtime),
                    "evidence_root": str(fx.evidence),
                    "tools_signer": {
                        "iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1],
                        "key_path": str(fx.private_keys["tools"][1]),
                    },
                    "main_signer": {
                        "iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1],
                        "key_path": str(fx.private_keys["main"][0]),
                    },
                    "profile": {"path": str(profile_path), "sha256": tools.pin},
                    "guardian": {"path": str(guardian_path), "sha256": wire.digest(tools.policy)},
                    "adapter": adapter_pin,
                }
                owner_cfg_path = tools.root / "driver.json"
                write_record(owner_cfg_path, base_cfg)

                def publish_tools_event(event, target_ledger=primary_ledger, **fields):
                    with Path(target_ledger).open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps({
                            "front": "Tools",
                            "what": "fcbootl-next",
                            "event": event,
                            "socket": str(fx.endpoint),
                            "unit": preflight.UNIT.removesuffix(".service"),
                            "revision": preflight.TOOLS_REVISION,
                            "invocation_id": "a" * 32,
                            "desk": event == "READY",
                            "profiles": [tools.pin],
                            **fields,
                        }) + "\n")

                def driver_subproc_env():
                    site_mod = tools.root / "sitecustomize.py"
                    site_mod.write_text(
                        CHILD_SITECUSTOMIZE_TEMPLATE.format(
                            digests_json=str(child_pin_digests_json),
                            pin_log=str(child_pin_log),
                            desk_profile_sha256=tools.pin,
                            tools_revision=preflight.TOOLS_REVISION,
                            rel3_revision=preflight.REL3_REVISION,
                            active_invocation_id="a" * 32,
                            monotonic_ns=fx.now,
                        ),
                        encoding="utf-8",
                    )
                    env = {
                        k: v for k, v in os.environ.items()
                        if k not in ("PYTHONPATH", "VP_MVCTL_FRESH_PARENT_ACTIVE", "VP_MVCTL_FRESH_TOOLS_DIR")
                    }
                    py_entries = [str(tools.root), *tools_paths, da_tools, da_headless, *extra_deps]
                    env["PYTHONPATH"] = os.pathsep.join(py_entries)
                    return env

                def read_child_pin_records():
                    if not child_pin_log.exists():
                        return []
                    return [
                        json.loads(line)
                        for line in child_pin_log.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ]

                def assert_child_pin_record(rec):
                    self.assertTrue(rec["fresh_before_import"])
                    self.assertEqual(rec["verified_root"], str(fresh_tools_dir))
                    self.assertEqual(rec["modules"], verified_modules)
                    self.assertEqual(rec["resolved_modules"], resolved_modules)
                    self.assertEqual(rec["schemas"], verified_schemas)
                    self.assertEqual(rec["signers"], signers)

                def run_emitted_driver_argv(argv, *, rc=0):
                    self.assertNotIn("--inside-owner", argv)
                    before_pins = len(read_child_pin_records())
                    done = subprocess.run(
                        argv, stdin=subprocess.DEVNULL, env=driver_subproc_env(),
                        text=True, capture_output=True, check=False, timeout=30,
                    )
                    self.assertEqual(done.returncode, rc, done.stderr or done.stdout)
                    new_pins = read_child_pin_records()[before_pins:]
                    self.assertGreaterEqual(len(new_pins), 1, "child interpreter did not record verified Tools pin")
                    for pin_rec in new_pins:
                        assert_child_pin_record(pin_rec)
                    lines = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]
                    return lines[0] if len(lines) == 1 else lines

                def build_verified_tools_pin_doc(initial_probe_pid):
                    child_recs = read_child_pin_records()
                    self.assertTrue(child_recs)
                    for pin_rec in child_recs:
                        assert_child_pin_record(pin_rec)
                    return {
                        "commit": self.PINNED_TOOLS_COMMIT,
                        "archive_sha256": archive_sha256,
                        "source": "pinned_archive_fresh_interpreters",
                        "verified_root": str(fresh_tools_dir),
                        "modules": verified_modules,
                        "resolved_modules": resolved_modules,
                        "schemas": verified_schemas,
                        "signers": signers,
                        "parent_interpreter": {
                            "pid": os.getpid(),
                            "fresh_before_import": parent_fresh_before_import,
                            "verified_root": str(fresh_tools_dir),
                            "modules": verified_modules,
                            "resolved_modules": resolved_modules,
                            "schemas": verified_schemas,
                            "signers": signers,
                        },
                        "child_interpreter": {
                            "probe_pid": initial_probe_pid,
                            "emitted_command_count": len(child_recs),
                            "emitted_command_pids": [r["pid"] for r in child_recs],
                            "fresh_before_import": all(r["fresh_before_import"] for r in child_recs),
                            "verified_root": str(fresh_tools_dir),
                            "modules": child_recs[-1]["modules"],
                            "resolved_modules": child_recs[-1]["resolved_modules"],
                            "schemas": child_recs[-1]["schemas"],
                            "signers": child_recs[-1]["signers"],
                        },
                    }

                def receiver_counts():
                    with fx.service.store.transaction() as (db, _):
                        rows = [wire.decode(raw) for (raw,) in db.execute("SELECT record FROM attempts").fetchall()]
                    res_count = len(rows)
                    launch_count = sum(
                        1 for item in rows if item.get("desk_launch") is not None or item.get("desk_dispatching")
                    )
                    spawns = len(spawn_log.read_text(encoding="utf-8").splitlines()) if spawn_log.exists() else 0
                    return res_count, launch_count, spawns

                backend_calls = []
                op_counts = {"add": 0, "stop": 0}
                fenced_runs = set()
                driver_exec_lock = threading.Lock()
                driver_state = {"run_override": None, "live_lines_arg": None}
                hold_gates = {
                    "t18-concurrent-add": (threading.Event(), threading.Event()),
                    "t18-concurrent-stop": (threading.Event(), threading.Event()),
                }

                def make_reply(request, *, ok, code, result=None, evidence=()):
                    return {
                        "schema": control.REPLY,
                        "request_id": request["request_id"],
                        "op": request["op"],
                        "effective_request_sha256": control.digest(request),
                        "ok": ok,
                        "code": code,
                        "result": result if ok else {},
                        "evidence": list(evidence),
                        "not_verified": [],
                    }

                def persist_refusal_evidence(req_id, body):
                    ref_path = refusals_dir / f"{req_id}.json"
                    write_record(ref_path, body, replace=True)
                    return [{"path": str(ref_path), "sha256": hashlib.sha256(ref_path.read_bytes()).hexdigest()}]

                def execute_desk(route, request):
                    self.assertEqual(route, "qemu-desk")
                    selector = request["args"]["op"]
                    req_id = request["request_id"]
                    if req_id in hold_gates:
                        entered, release = hold_gates[req_id]
                        entered.set()
                        self.assertTrue(release.wait(timeout=10), f"timed out releasing {req_id}")

                    with driver_exec_lock:
                        if selector == "add":
                            op_counts["add"] += 1
                            run_id = driver_state["run_override"] or hashlib.sha256(
                                f"qemu-desk-add:{req_id}".encode("utf-8")
                            ).hexdigest()[:32]
                            argv = ["--inside-owner", "--config", str(owner_cfg_path), "--run-id", run_id, "--open"]
                            if driver_state["live_lines_arg"] is not None:
                                argv += ["--live-lines", str(driver_state["live_lines_arg"])]
                            out, err = StringIO(), StringIO()
                            with patch.object(driver.time, "monotonic_ns", lambda: fx.now), \
                                    redirect_stdout(out), redirect_stderr(err):
                                rc = driver.main(argv)
                            body = json.loads(out.getvalue())
                            if rc != 0:
                                return make_reply(
                                    request, ok=False, code=body["code"],
                                    evidence=persist_refusal_evidence(req_id, body),
                                )
                            attempt = journal_dir / f"desk-{run_id}"
                            if run_id not in fenced_runs and body.get("launch") is not None:
                                claim = read_record(attempt / "claim.json")
                                self.assertTrue(fx.service.begin_desk_launch(claim, tools.peer))
                                self.assertTrue(fx.service.register_desk_launch(claim, tools.peer, body["launch"]))
                                fenced_runs.add(run_id)
                            grant_path = attempt / "grant.json"
                            grant = read_record(grant_path)
                            incarnation = f"inc-{grant['attempt_id']}"
                            surface_id = f"surf-{grant['slot_id']}"
                            if (attempt / "launch.json").exists():
                                launch_doc = read_record(attempt / "launch.json")
                                if isinstance(launch_doc.get("inventory"), dict) and isinstance(body.get("launch"), dict):
                                    incarnation = launch_doc["inventory"]["incarnation"]
                                    surface_id = body["launch"]["id"]
                            return make_reply(
                                request, ok=True, code="OK",
                                result={"capsule_id": f"desk-{run_id}", "surface_id": surface_id, "incarnation": incarnation},
                                evidence=[{"path": str(grant_path),
                                           "sha256": hashlib.sha256(grant_path.read_bytes()).hexdigest()}],
                            )

                        self.assertEqual(selector, "stop")
                        op_counts["stop"] += 1
                        run_id = request["args"]["capsule_id"].removeprefix("desk-")
                        argv = ["--inside-owner", "--config", str(owner_cfg_path), "--run-id", run_id, "--stop"]
                        if driver_state["live_lines_arg"] is not None:
                            argv += ["--live-lines", str(driver_state["live_lines_arg"])]
                        out, err = StringIO(), StringIO()
                        with patch.object(driver.time, "monotonic_ns", lambda: fx.now), \
                                redirect_stdout(out), redirect_stderr(err):
                            rc = driver.main(argv)
                        body = json.loads(out.getvalue())
                        if rc != 0:
                            return make_reply(
                                request, ok=False, code=body["code"],
                                evidence=persist_refusal_evidence(req_id, body),
                            )
                        rel_path = journal_dir / f"desk-{run_id}" / "release.json"
                        return make_reply(
                            request, ok=True, code="OK",
                            result={"removed_verified": True},
                            evidence=[{"path": str(rel_path),
                                       "sha256": hashlib.sha256(rel_path.read_bytes()).hexdigest()}],
                        )

                receiver_req_lock = threading.Lock()
                receiver_socket_requests = 0
                receiver_rpc_log = []

                def receiver_request_counts():
                    with receiver_req_lock:
                        return receiver_socket_requests, len(receiver_rpc_log)

                def assert_no_receiver_sends(fn):
                    before = receiver_request_counts()
                    result = fn()
                    after = receiver_request_counts()
                    self.assertEqual(
                        after, before,
                        f"unexpected Tools receiver request during provenance refusal/replay: {before} -> {after}",
                    )
                    return result

                with (tools.server() as tools_server,
                      patch.object(preflight, "DESK_PROFILE_SHA256", tools.pin),
                      patch.object(preflight, "TOOLS_REVISION", "d" * 40),
                      patch.object(preflight, "REL3_REVISION", "d" * 40),
                      patch.object(preflight, "LAUNCH_FENCE_REVISIONS", {"d" * 40}),
                      patch.object(preflight, "active_invocation", return_value=("a" * 32, 1)),
                      socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as backend_listener):
                    orig_finish_request = tools_server.finish_request
                    orig_service_execute = fx.service.execute

                    def counting_finish_request(request_sock, client_address):
                        nonlocal receiver_socket_requests
                        with receiver_req_lock:
                            receiver_socket_requests += 1
                        return orig_finish_request(request_sock, client_address)

                    def counting_service_execute(method, body, peer, *args, **kwargs):
                        with receiver_req_lock:
                            receiver_rpc_log.append((method, kwargs.get("transaction_id")))
                        return orig_service_execute(method, body, peer, *args, **kwargs)

                    self.enterContext(patch.object(tools_server, "finish_request", side_effect=counting_finish_request))
                    self.enterContext(patch.object(fx.service, "execute", side_effect=counting_service_execute))
                    backend_listener.bind(str(backend_sock))
                    backend_sock.chmod(0o600)
                    backend_listener.listen()
                    backend_listener.settimeout(5)
                    stop_backend = threading.Event()
                    exit_mid_add_recorded = threading.Event()
                    backend_errors = []
                    backend_lock = threading.Lock()

                    def serve_client(conn):
                        try:
                            with conn:
                                conn.settimeout(5)
                                raw = conn.makefile("rb").readline(65537)
                                if not raw:
                                    return
                                msg = json.loads(raw)
                                req_id = msg["request"]["request_id"]
                                with backend_lock:
                                    backend_calls.append((msg["mode"], msg["route"], req_id))
                                reply = execute_desk(msg["route"], msg["request"])
                                try:
                                    conn.sendall(json.dumps(reply).encode("utf-8") + b"\n")
                                except (BrokenPipeError, ConnectionResetError):
                                    if req_id != "t18-exit-mid-add":
                                        raise
                                finally:
                                    if req_id == "t18-exit-mid-add":
                                        exit_mid_add_recorded.set()
                        except BaseException as error:
                            backend_errors.append(error)

                    def serve_backend():
                        workers = []
                        try:
                            while not stop_backend.is_set():
                                try:
                                    conn, _ = backend_listener.accept()
                                except TimeoutError:
                                    continue
                                except OSError:
                                    break
                                worker = threading.Thread(target=serve_client, args=(conn,), daemon=True)
                                worker.start()
                                workers.append(worker)
                        finally:
                            for worker in workers:
                                worker.join(5)

                    backend_thread = threading.Thread(target=serve_backend, daemon=True)
                    backend_thread.start()
                    try:
                        runner_path.write_text(
                            "import json, os, socket, sys\n"
                            "from io import BytesIO\n"
                            "from pathlib import Path\n"
                            f"sys.path.insert(0, {vp_direct!r})\n"
                            "from control import adapters_core\n"
                            "from control.core import control\n"
                            "from expose import cli, mcp\n"
                            "\n"
                            "class SocketCore:\n"
                            "    def __init__(self, sock_path, *, component='agent', crash=False):\n"
                            "        self.component = component\n"
                            "        self._sock = sock_path\n"
                            "        self._crash = crash\n"
                            "    def _call(self, mode, route, request):\n"
                            "        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:\n"
                            "            s.connect(self._sock)\n"
                            "            s.sendall(json.dumps({'mode': mode, 'route': route, 'request': request}).encode() + b'\\n')\n"
                            "            if self._crash:\n"
                            "                os._exit(9)\n"
                            "            return json.loads(s.makefile('rb').readline(65537))\n"
                            "    def execute(self, route, request):\n"
                            "        return self._call('execute', route, request)\n"
                            "    def preview(self, route, request):\n"
                            "        return self._call('preview', route, request)\n"
                            "\n"
                            "lane = sys.argv[1]\n"
                            "crash = os.environ.get('T18_CRASH_ON_EXECUTE') == '1'\n"
                            "peer_component = os.environ.get('T18_PEER_COMPONENT', 'agent')\n"
                            "registry = control.CapabilityRegistry()\n"
                            f"store = control.RequestStore({str(store_path)!r})\n"
                            f"peer = SocketCore({str(backend_sock)!r}, component=peer_component, crash=crash)\n"
                            "bindings = adapters_core.build_bindings(registry, peer)\n"
                            "dispatcher = control.Dispatcher(\n"
                            "    registry, store, pace_risk=lambda *_: True, lease_epoch=lambda *_: True, bindings=bindings,\n"
                            ")\n"
                            "identity = control.LaneIdentity('agent', 'agent-1')\n"
                            f"binding = cli.TransportBinding({str(path)!r}, 'sess-1', 'core-1', identity, 2000, 65536, 65536, config={flags[1]!r})\n"
                            "if lane == 'cli':\n"
                            "    raise SystemExit(cli.run(sys.argv[2:], dispatcher, binding))\n"
                            "server = mcp.MCPServer(dispatcher, identity, transport_binding=binding)\n"
                            "out = BytesIO()\n"
                            "mcp.serve(server, BytesIO(sys.stdin.buffer.read()), out)\n"
                            "sys.stdout.buffer.write(out.getvalue())\n",
                            encoding="utf-8",
                        )

                        lane_py_path = os.pathsep.join([str(ROOT), *extra_deps])

                        def invoke_cli(req_id, fields, *, crash=False, peer_component="agent"):
                            req = {"schema": control.REQUEST, "request_id": req_id, "op": tool,
                                   "context": {"caller": "agent", "agent_instance": "agent-1", "session_id": "sess-1"},
                                   "args": fields, "dry_run": False}
                            req_file = path.parent / f"{req_id}.json"
                            req_file.write_bytes(control.canonical_bytes(req))
                            env = dict(os.environ, PYTHONPATH=lane_py_path, T18_PEER_COMPONENT=peer_component)
                            if crash:
                                env["T18_CRASH_ON_EXECUTE"] = "1"
                            return subprocess.run(
                                [sys.executable, "-B", str(runner_path), "cli", "capsule", *flags[2:],
                                 "--json-arg", str(req_file)],
                                env=env, capture_output=True, text=True, timeout=15,
                            )

                        def invoke_mcp(req_id, fields, *, peer_component="agent"):
                            call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                                "name": tool, "arguments": dict(fields, request_id=req_id, dry_run=False),
                            }}
                            proc = subprocess.run(
                                [sys.executable, "-B", str(runner_path), "mcp"],
                                input=control.canonical_bytes(call),
                                env=dict(os.environ, PYTHONPATH=lane_py_path, T18_PEER_COMPONENT=peer_component),
                                capture_output=True, timeout=15,
                            )
                            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
                            return json.loads(proc.stdout)["result"]

                        def extract_refusal_doc(reply):
                            self.assertFalse(reply["ok"])
                            self.assertEqual(len(reply["evidence"]), 1, f"refusal reply omitted evidence: {reply}")
                            ev = reply["evidence"][0]
                            raw_bytes = Path(ev["path"]).read_bytes()
                            self.assertEqual(hashlib.sha256(raw_bytes).hexdigest(), ev["sha256"])
                            doc = read_record(Path(ev["path"]))
                            self.assertEqual(doc["code"], reply["code"])
                            self.assertIsInstance(doc["next_command"]["argv"], list)
                            self.assertTrue(doc["next_command"]["argv"])
                            return doc

                        def extract_add_tx(reply):
                            ev_path = Path(reply["evidence"][0]["path"])
                            self.assertEqual(hashlib.sha256(ev_path.read_bytes()).hexdigest(), reply["evidence"][0]["sha256"])
                            return read_record(ev_path)["admission_request_id"]

                        def extract_stop_prior_ref(reply):
                            ev_path = Path(reply["evidence"][0]["path"])
                            self.assertEqual(hashlib.sha256(ev_path.read_bytes()).hexdigest(), reply["evidence"][0]["sha256"])
                            return read_record(ev_path)["prior_admission_receipt_ref"]

                        publish_tools_event("READY")
                        alternate_ledger.write_bytes(primary_ledger.read_bytes())
                        wrong_backend_ledger.write_bytes(primary_ledger.read_bytes())
                        real_request = driver.DeskCustody._request
                        real_reserve = driver.DeskCustody.reserve
                        tools_key, main_key, _ = driver.load_signers(base_cfg)

                        # Phase 1: Real authority & custody refusals driven through the real driver and Tools fixture.
                        # 1a. Initial HOLD on Tools receiver -> DESK_ADMISSION_HELD, 0 reservations, 0 launches.
                        self.assertEqual(
                            tools_desk.transport.call(
                                fx.endpoint, None, "desk-hold",
                                {"reason": "initial hold"}, transaction_id="f0" + ("0" * 30),
                            ),
                            {"outcome": "hold", "changed": True},
                        )
                        cli_held = invoke_cli("t18-held-add", add_fields)
                        self.assertEqual(cli_held.returncode, 3, cli_held.stderr)
                        self.assertTrue(cli_held.stderr, "DESK_ADMISSION_HELD omitted CLI desk_refusal")
                        cli_held_body = json.loads(cli_held.stdout)
                        self.assertEqual(extract_refusal_doc(cli_held_body)["reason"], "desk_admission_held")
                        self.assertEqual((len(backend_calls), *receiver_counts(), fx.total_charge()), (1, 0, 0, 0, 0))

                        mcp_held = invoke_mcp("t18-held-add", add_fields)
                        self.assertEqual(len(backend_calls), 1, "cross-transport replay re-executed held request")
                        self.assertIn("_meta", mcp_held, "DESK_ADMISSION_HELD omitted MCP desk_refusal")
                        cli_refusal = json.loads(cli_held.stderr)
                        mcp_refusal = mcp_held["_meta"]["viewpoint/desk_refusal"]
                        self.assertEqual(cli_refusal, mcp_refusal)
                        control.validate_contract("vp.desk_refusal/v1", cli_refusal)
                        self.assertEqual((cli_refusal["reason"], cli_refusal["retry_after"],
                                          cli_refusal["next_command"]["scope"]),
                                         ("desk_authority_unavailable", None, "current_lane"))
                        for refusal in (cli_refusal, mcp_refusal):
                            recovered = self.run_argv(refusal["next_command"]["argv"])
                            self.assertEqual(recovered.returncode, 0, recovered.stderr)
                            self.assertEqual(self.line(recovered, 0)["op"], "list")

                        # Parked operation (HOLD) refuses before backend.
                        parked_cli = invoke_cli("t18-parked-pause", {"op": "pause", "capsule_id": "desk-0"})
                        self.assertEqual((parked_cli.returncode, json.loads(parked_cli.stdout)["code"], parked_cli.stderr),
                                         (3, "HOLD", ""))
                        parked_mcp = invoke_mcp("t18-parked-pause", {"op": "pause", "capsule_id": "desk-0"})
                        self.assertTrue(parked_mcp["isError"])
                        self.assertEqual(len(backend_calls), 1)

                        # Re-open Tools receiver to READY.
                        self.assertEqual(
                            tools_desk.transport.call(
                                fx.endpoint, None, "desk-open",
                                {"reason": "open for fence/flip controls"}, transaction_id="e0" + ("0" * 30),
                            ),
                            {"outcome": "open", "changed": True},
                        )
                        publish_tools_event("READY")

                        # 1b. Remove launch fence -> TOOLS_DESK_AUTHORITY_UNAVAILABLE, 0 reservations, 0 launches.
                        calls_before = len(backend_calls)
                        with patch.object(preflight, "LAUNCH_FENCE_REVISIONS", frozenset()):
                            nf_cli = invoke_cli("t18-no-fence-cli", add_fields)
                            nf_mcp = invoke_mcp("t18-no-fence-mcp", add_fields)
                        nf_cli_body = json.loads(nf_cli.stdout)
                        nf_mcp_body = json.loads(nf_mcp["content"][0]["text"])
                        self.assertEqual((nf_cli.returncode, nf_cli_body["code"]), (3, "TOOLS_DESK_AUTHORITY_UNAVAILABLE"))
                        self.assertEqual((nf_mcp["isError"], nf_mcp_body["code"]), (True, "TOOLS_DESK_AUTHORITY_UNAVAILABLE"))
                        self.assertEqual(extract_refusal_doc(nf_cli_body)["next_command"]["scope"], "after_required_evidence")
                        self.assertEqual(extract_refusal_doc(nf_mcp_body)["next_command"]["scope"], "after_required_evidence")
                        control.validate_contract("vp.desk_refusal/v1", json.loads(nf_cli.stderr))
                        control.validate_contract("vp.desk_refusal/v1", nf_mcp["_meta"]["viewpoint/desk_refusal"])
                        self.assertEqual(len(backend_calls), calls_before + 2)
                        self.assertEqual((*receiver_counts(), fx.total_charge()), (0, 0, 0, 0))

                        # 1c. Publish READY and flip to HOLD before grant -> DESK_ADMISSION_HELD, 0 reservations, 0 launches.
                        for flip_idx, (flip_lane, flip_req) in enumerate((("cli", "t18-flip-hold-cli"), ("mcp", "t18-flip-hold-mcp"))):
                            if flip_idx > 0:
                                self.assertEqual(
                                    tools_desk.transport.call(
                                        fx.endpoint, None, "desk-open",
                                        {"reason": "re-arm ready before flip"}, transaction_id=f"e1{flip_idx:030x}",
                                    ),
                                    {"outcome": "open", "changed": True},
                                )
                                publish_tools_event("READY")

                            def flip_ready_to_hold_before_grant(custody_self, *args, _idx=flip_idx, **kwargs):
                                hold_rep = tools_desk.transport.call(
                                    fx.endpoint, None, "desk-hold",
                                    {"reason": "flip ready to hold before grant"}, transaction_id=f"f1{_idx:030x}",
                                )
                                self.assertEqual(hold_rep, {"outcome": "hold", "changed": True})
                                return real_reserve(custody_self, *args, **kwargs)

                            calls_pre_flip = len(backend_calls)
                            with patch.object(driver.DeskCustody, "reserve", autospec=True,
                                              side_effect=flip_ready_to_hold_before_grant):
                                if flip_lane == "cli":
                                    fl_cli = invoke_cli(flip_req, add_fields)
                                    fl_body = json.loads(fl_cli.stdout)
                                    self.assertEqual((fl_cli.returncode, fl_body["code"]), (3, "DESK_ADMISSION_HELD"))
                                    control.validate_contract("vp.desk_refusal/v1", json.loads(fl_cli.stderr))
                                else:
                                    fl_mcp = invoke_mcp(flip_req, add_fields)
                                    fl_body = json.loads(fl_mcp["content"][0]["text"])
                                    self.assertEqual((fl_mcp["isError"], fl_body["code"]), (True, "DESK_ADMISSION_HELD"))
                                    control.validate_contract("vp.desk_refusal/v1", fl_mcp["_meta"]["viewpoint/desk_refusal"])
                            self.assertEqual(extract_refusal_doc(fl_body)["reason"], "desk_admission_held")
                            self.assertEqual(len(backend_calls), calls_pre_flip + 1)
                            self.assertEqual((*receiver_counts(), fx.total_charge()), (0, 0, 0, 0))

                        self.assertEqual(
                            tools_desk.transport.call(
                                fx.endpoint, None, "desk-open",
                                {"reason": "restore ready after flip"}, transaction_id="e2" + ("0" * 30),
                            ),
                            {"outcome": "open", "changed": True},
                        )
                        publish_tools_event("READY")

                        # 1d. Inject expired grants at custody boundary -> GRANT_EXPIRED, 2 retired reservations, 0 launches.
                        exp_cli_run = hashlib.sha256(b"qemu-desk-add:t18-expired-grant-cli").hexdigest()[:32]
                        exp_mcp_run = hashlib.sha256(b"qemu-desk-add:t18-expired-grant-mcp").hexdigest()[:32]
                        exp_grant_txs = {driver.transactions(exp_cli_run)["grant"], driver.transactions(exp_mcp_run)["grant"]}

                        def expire_at_custody_boundary(custody_self, op, body, transaction_id):
                            reply = real_request(custody_self, op, body, transaction_id)
                            if op == "grant" and transaction_id in exp_grant_txs:
                                fx.now = int(reply["expires_mono_ns"])
                                tools.headroom = replace(tools.headroom, sampled_mono_ns=fx.now)
                            return reply

                        calls_pre_exp = len(backend_calls)
                        with patch.object(driver.DeskCustody, "_request", autospec=True,
                                          side_effect=expire_at_custody_boundary):
                            ex_cli = invoke_cli("t18-expired-grant-cli", add_fields)
                            ex_mcp = invoke_mcp("t18-expired-grant-mcp", add_fields)
                        ex_cli_body = json.loads(ex_cli.stdout)
                        ex_mcp_body = json.loads(ex_mcp["content"][0]["text"])
                        self.assertEqual((ex_cli.returncode, ex_cli_body["code"]), (3, "GRANT_EXPIRED"))
                        self.assertEqual((ex_mcp["isError"], ex_mcp_body["code"]), (True, "GRANT_EXPIRED"))
                        self.assertEqual(len(backend_calls), calls_pre_exp + 2)
                        self.assertEqual((*receiver_counts(), fx.total_charge()), (2, 0, 0, 0))
                        for exp_doc in (extract_refusal_doc(ex_cli_body), extract_refusal_doc(ex_mcp_body)):
                            retired_exp = run_emitted_driver_argv(exp_doc["next_command"]["argv"], rc=0)
                            self.assertEqual(retired_exp["release_basis"], "unclaimed_fenced")

                        # 1e. Inject wrong-backend grants at custody boundary -> GRANT_INVALID, 0 new reservations, 0 launches.
                        write_record(owner_cfg_path, {**base_cfg, "live_lines": str(wrong_backend_ledger)}, replace=True)
                        for wb_lane, wb_req in (("cli", "t18-wrong-backend-cli"), ("mcp", "t18-wrong-backend-mcp")):
                            wrong_backend_ledger.write_bytes(alternate_ledger.read_bytes())
                            wb_run = hashlib.sha256(f"qemu-desk-add:{wb_req}".encode("utf-8")).hexdigest()[:32]
                            wb_tx = driver.transactions(wb_run)["grant"]
                            signed_wb = wire.sign({
                                "schema": "vp.admission_grant/v1", "host_id": fx.config["host_id"], "boot_id": fx.boot,
                                "principal_id": driver.OWNER, "slot_id": f"slot-{wb_lane}", "lease_id": f"lease-{wb_lane}",
                                "epoch": 1, "attempt_id": f"attempt-{wb_lane}", "profile_sha256": tools.pin,
                                "backend": "firecracker", "admission_request_id": wb_tx,
                                "ram_reservation_bytes": tools.profile["resources"]["memory_max_bytes"],
                                "issued_mono_ns": str(fx.now), "expires_mono_ns": str(fx.now + 60_000_000_000),
                                "receipt_ref": {"id": f"same_user:wb-{wb_lane}", "sha256": "a" * 64},
                                "psi": {"mode": "enforce", "decision": "pass", "policy_sha256": "b" * 64,
                                        "sampled_mono_ns": str(fx.now),
                                        "metrics": {"memory_full_avg10_bps": 0, "cpu_some_avg10_bps": 0, "io_full_avg10_bps": 0}},
                                "priority_class": tools.profile["priority_class"],
                            }, fx.keys["tools"], TOOLS_SIGNER)

                            def inject_wrong_backend(custody_self, op, body, transaction_id, _tx=wb_tx, _g=signed_wb):
                                if op == "grant" and transaction_id == _tx:
                                    return _g
                                return real_request(custody_self, op, body, transaction_id)

                            calls_pre_wb = len(backend_calls)
                            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=inject_wrong_backend):
                                if wb_lane == "cli":
                                    wb_cli = invoke_cli(wb_req, add_fields)
                                    wb_body = json.loads(wb_cli.stdout)
                                    self.assertEqual((wb_cli.returncode, wb_body["code"]), (3, "GRANT_INVALID"))
                                else:
                                    wb_mcp = invoke_mcp(wb_req, add_fields)
                                    wb_body = json.loads(wb_mcp["content"][0]["text"])
                                    self.assertEqual((wb_mcp["isError"], wb_body["code"]), (True, "GRANT_INVALID"))
                            wb_doc = extract_refusal_doc(wb_body)
                            self.assertEqual((wb_doc["reason"], wb_doc["retry_after"], wb_doc["next_command"]["scope"]),
                                             ("grant_invalid", None, "current_lane"))
                            self.assertEqual(len(backend_calls), calls_pre_wb + 1)
                            self.assertEqual((*receiver_counts(), fx.total_charge()), (2, 0, 0, 0))
                            (journal_dir / "desk-tools.json").unlink(missing_ok=True)
                        write_record(owner_cfg_path, base_cfg, replace=True)

                        # 1f. Wrong peer refuses with policy_denied before entering backend transport.
                        calls_before_peer = len(backend_calls)
                        adds_before_peer = op_counts["add"]
                        wrong_peer_cli = invoke_cli("t18-wrong-peer-cli", add_fields, peer_component="ui")
                        self.assertEqual((wrong_peer_cli.returncode, json.loads(wrong_peer_cli.stdout)["code"]),
                                         (3, "policy_denied"))
                        wrong_peer_mcp = invoke_mcp("t18-wrong-peer-mcp", add_fields, peer_component="ui")
                        self.assertTrue(wrong_peer_mcp["isError"])
                        self.assertEqual(json.loads(wrong_peer_mcp["content"][0]["text"])["code"], "policy_denied")
                        self.assertEqual(
                            (len(backend_calls), op_counts["add"], *receiver_counts(), fx.total_charge()),
                            (calls_before_peer, adds_before_peer, 2, 0, 0, 0),
                        )

                        # Phase 2: Sequential CLI->MCP add replay, MCP->CLI stop replay, and changed-payload refusals.
                        adds_phase2 = op_counts["add"]
                        stops_phase2 = op_counts["stop"]
                        cli_add = invoke_cli("t18-ready-add", add_fields)
                        self.assertEqual((cli_add.returncode, cli_add.stderr), (0, ""))
                        cli_add_reply = json.loads(cli_add.stdout)
                        self.assertTrue(cli_add_reply["ok"])
                        ready_run = hashlib.sha256(b"qemu-desk-add:t18-ready-add").hexdigest()[:32]
                        ready_add_tx = extract_add_tx(cli_add_reply)
                        self.assertEqual(ready_add_tx, driver.transactions(ready_run)["grant"])
                        self.assertEqual((op_counts["add"] - adds_phase2, op_counts["stop"] - stops_phase2), (1, 0))
                        self.assertEqual(receiver_counts(), (3, 1, 1))

                        mcp_add_replay = invoke_mcp("t18-ready-add", add_fields)
                        self.assertFalse(mcp_add_replay["isError"])
                        self.assertEqual(json.loads(mcp_add_replay["content"][0]["text"]), cli_add_reply)
                        self.assertEqual((op_counts["add"] - adds_phase2, op_counts["stop"] - stops_phase2), (1, 0))

                        ready_grant_doc = read_record(journal_dir / f"desk-{ready_run}" / "grant.json")
                        stop_fields = {"op": "stop", "capsule_id": cli_add_reply["result"]["capsule_id"]}
                        mcp_stop = invoke_mcp("t18-ready-stop", stop_fields)
                        self.assertFalse(mcp_stop["isError"])
                        mcp_stop_reply = json.loads(mcp_stop["content"][0]["text"])
                        self.assertTrue(mcp_stop_reply["ok"])
                        self.assertEqual(extract_stop_prior_ref(mcp_stop_reply), ready_grant_doc["receipt_ref"])
                        self.assertEqual((op_counts["add"] - adds_phase2, op_counts["stop"] - stops_phase2), (1, 1))
                        self.assertEqual(fx.total_charge(), 0)

                        cli_stop_replay = invoke_cli("t18-ready-stop", stop_fields)
                        self.assertEqual((cli_stop_replay.returncode, cli_stop_replay.stderr), (0, ""))
                        self.assertEqual(json.loads(cli_stop_replay.stdout), mcp_stop_reply)
                        self.assertEqual((op_counts["add"] - adds_phase2, op_counts["stop"] - stops_phase2), (1, 1))

                        # Changed payload with an existing request_id refuses before backend on both add and stop.
                        for existing_id, bad_fields in (
                            ("t18-ready-add", {**add_fields, "profile_id": "other-vm"}),
                            ("t18-ready-stop", {"op": "stop", "capsule_id": "desk-other"}),
                        ):
                            calls_snapshot = len(backend_calls)
                            cli_conflict = invoke_cli(existing_id, bad_fields)
                            self.assertNotEqual(cli_conflict.returncode, 0)
                            self.assertEqual(json.loads(cli_conflict.stdout)["code"], "REQUEST_ID_CONFLICT")
                            mcp_conflict = invoke_mcp(existing_id, bad_fields)
                            self.assertTrue(mcp_conflict["isError"])
                            self.assertEqual(json.loads(mcp_conflict["content"][0]["text"])["code"], "REQUEST_ID_CONFLICT")
                            self.assertEqual(len(backend_calls), calls_snapshot, "changed-payload conflict entered backend")
                        self.assertEqual((op_counts["add"] - adds_phase2, op_counts["stop"] - stops_phase2), (1, 1))

                        # Phase 3 (T02/T06): Force overlapping CLI and MCP requests for BOTH add and stop
                        # through core_route / qemu-desk using LaneIdentity('agent', 'agent-1') and shared-t18.sqlite.
                        adds_phase3 = op_counts["add"]
                        stops_phase3 = op_counts["stop"]
                        add_entered, add_release = hold_gates["t18-concurrent-add"]
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            cli_add_fut = pool.submit(invoke_cli, "t18-concurrent-add", add_fields)
                            self.assertTrue(add_entered.wait(timeout=5), "CLI add did not enter backend")
                            mcp_add_fut = pool.submit(invoke_mcp, "t18-concurrent-add", add_fields)
                            conc_mcp = mcp_add_fut.result(timeout=15)
                            add_release.set()
                            conc_cli = cli_add_fut.result(timeout=15)
                        self.assertEqual((op_counts["add"] - adds_phase3, op_counts["stop"] - stops_phase3), (1, 0),
                                         "overlapping CLI/MCP add did not execute backend add exactly once")
                        self.assertEqual(receiver_counts(), (4, 2, 2))
                        conc_cli_body = json.loads(conc_cli.stdout)
                        conc_mcp_body = json.loads(conc_mcp["content"][0]["text"])
                        expected_conc_add = conc_cli_body if conc_cli_body["ok"] else conc_mcp_body
                        conc_run = hashlib.sha256(b"qemu-desk-add:t18-concurrent-add").hexdigest()[:32]
                        conc_add_tx = driver.transactions(conc_run)["grant"]
                        replay_cli_add = json.loads(invoke_cli("t18-concurrent-add", add_fields).stdout)
                        replay_mcp_add = json.loads(invoke_mcp("t18-concurrent-add", add_fields)["content"][0]["text"])
                        self._assert_converged_desk_operation(
                            conc_cli_body, conc_mcp_body, replay_cli_add, replay_mcp_add,
                            expected_conc_add, conc_add_tx, extract_add_tx,
                        )
                        self.assertEqual((op_counts["add"] - adds_phase3, op_counts["stop"] - stops_phase3), (1, 0))

                        conc_grant_doc = read_record(journal_dir / f"desk-{conc_run}" / "grant.json")
                        conc_stop_fields = {"op": "stop", "capsule_id": expected_conc_add["result"]["capsule_id"]}
                        stop_entered, stop_release = hold_gates["t18-concurrent-stop"]
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            mcp_stop_fut = pool.submit(invoke_mcp, "t18-concurrent-stop", conc_stop_fields)
                            self.assertTrue(stop_entered.wait(timeout=5), "MCP stop did not enter backend")
                            cli_stop_fut = pool.submit(invoke_cli, "t18-concurrent-stop", conc_stop_fields)
                            conc_stop_cli = cli_stop_fut.result(timeout=15)
                            stop_release.set()
                            conc_stop_mcp = mcp_stop_fut.result(timeout=15)
                        self.assertEqual((op_counts["add"] - adds_phase3, op_counts["stop"] - stops_phase3), (1, 1),
                                         "overlapping CLI/MCP stop did not execute backend stop exactly once")
                        conc_stop_cli_body = json.loads(conc_stop_cli.stdout)
                        conc_stop_mcp_body = json.loads(conc_stop_mcp["content"][0]["text"])
                        expected_conc_stop = conc_stop_mcp_body if conc_stop_mcp_body["ok"] else conc_stop_cli_body
                        replay_cli_stop = json.loads(invoke_cli("t18-concurrent-stop", conc_stop_fields).stdout)
                        replay_mcp_stop = json.loads(
                            invoke_mcp("t18-concurrent-stop", conc_stop_fields)["content"][0]["text"]
                        )
                        self._assert_converged_desk_operation(
                            conc_stop_cli_body, conc_stop_mcp_body, replay_cli_stop, replay_mcp_stop,
                            expected_conc_stop, conc_grant_doc["receipt_ref"], extract_stop_prior_ref,
                        )
                        self.assertEqual((op_counts["add"] - adds_phase3, op_counts["stop"] - stops_phase3), (1, 1))
                        self.assertEqual(fx.total_charge(), 0)

                        # Phase 4 (T15/T16): Verify full pinned Tools fixture modules and schemas in a fresh child
                        # interpreter (rejecting conflicting child import paths before reporting the pin), prove
                        # receiver request counter catches an injected child send that parent DeskCustody._request
                        # misses, require zero receiver sends / no pin / retained charge on alternate LIVE_LINES
                        # replay, and give each refusal and entry point its own charged attempt for first-execution
                        # recovery.
                        self.assertFalse(pin_receipt_path.exists())
                        with tempfile.TemporaryDirectory(prefix="mvctl-child-conflict-") as conflict_tmp:
                            conflict_dir, _, _ = self._extract_pinned_tools_archive(Path(conflict_tmp) / "conflict")
                            (conflict_dir / "tools" / "vp_fc_wire.py").write_bytes(
                                (conflict_dir / "tools" / "vp_fc_wire.py").read_bytes() + b"\n# conflict-child\n"
                            )
                            base_c_env = driver_subproc_env()
                            c_parts = base_c_env["PYTHONPATH"].split(os.pathsep)
                            bad_c_env = dict(
                                base_c_env,
                                PYTHONPATH=os.pathsep.join([
                                    c_parts[0], str(conflict_dir), str(conflict_dir / "tests"), *c_parts[1:],
                                ]),
                            )
                            bad_c_res = subprocess.run(
                                [sys.executable, "-B", "-c", "from tools import vp_fc_wire; print('UNEXPECTED')"],
                                env=bad_c_env, capture_output=True, text=True, timeout=30,
                            )
                            self.assertEqual(bad_c_res.returncode, 97, bad_c_res.stderr)
                            self.assertFalse(pin_receipt_path.exists())

                        child_pin_check = run_emitted_driver_argv([
                            sys.executable, "-B", "-c",
                            "import hashlib, json; from pathlib import Path; "
                            "import test_vp_qemu_desk, test_vp_fcbootl, tests.vp_fixture_process; "
                            "from tools import vp_fc_wire as w; "
                            "p = Path(w.__file__).resolve(); "
                            "print(json.dumps({'root': str(p.parents[1]), "
                            "'wire_sha256': hashlib.sha256(p.read_bytes()).hexdigest(), "
                            "'fcbootl_sha256': hashlib.sha256(Path(test_vp_fcbootl.__file__).resolve().read_bytes()).hexdigest()}))",
                        ], rc=0)
                        initial_child_probe_pid = read_child_pin_records()[-1]["pid"]
                        verified_tools_pin = build_verified_tools_pin_doc(initial_child_probe_pid)
                        write_record(pin_receipt_path, verified_tools_pin)
                        self.assertEqual(child_pin_check["root"], verified_tools_pin["verified_root"])
                        self.assertEqual(
                            child_pin_check["wire_sha256"], verified_tools_pin["modules"]["tools/vp_fc_wire.py"],
                        )
                        self.assertEqual(
                            child_pin_check["fcbootl_sha256"], verified_tools_pin["modules"]["tests/test_vp_fcbootl.py"],
                        )

                        probe_tx = "9" * 32
                        child_send_probe = [
                            sys.executable, "-B", "-c",
                            "import json; from pathlib import Path; import b5_desk_driver as d; "
                            f"cfg = d.read_record(Path({str(owner_cfg_path)!r})); "
                            "tk, mk, _ = d.load_signers(cfg); "
                            "cust = d.DeskCustody(d.DeskContract(cfg['contract_root']), cfg['socket_path'], "
                            "host_id=cfg['host_id'], tools_key=tk, main_key=mk, "
                            "journal_root=Path(cfg['journal_root'])); "
                            "code = None\n"
                            "try:\n"
                            f"    cust._request('desk-release', {{}}, {probe_tx!r})\n"
                            "except d.DeskRefusal as err:\n"
                            "    code = err.reply['code']\n"
                            "print(json.dumps({'injected_child_send': True, 'code': code}))",
                        ]
                        probe_before = receiver_request_counts()
                        with patch.object(driver.DeskCustody, "_request", autospec=True,
                                          side_effect=real_request) as parent_send:
                            with self.assertRaisesRegex(AssertionError, "unexpected Tools receiver request"):
                                assert_no_receiver_sends(lambda: run_emitted_driver_argv(child_send_probe, rc=0))
                            self.assertEqual(parent_send.call_count, 0)
                        self.assertEqual(receiver_request_counts(), (probe_before[0] + 1, probe_before[1] + 1))
                        self.assertEqual(receiver_rpc_log[-1], ("desk_release", probe_tx))

                        def make_custody():
                            return driver.DeskCustody(
                                driver.DeskContract(base_cfg["contract_root"]), base_cfg["socket_path"],
                                host_id=base_cfg["host_id"], tools_key=tools_key, main_key=main_key,
                                journal_root=journal_dir, clock=lambda: fx.now,
                            )

                        def verify_lane_add_convergence(primary_lane, req_id, expected_run, expected_grant_tx):
                            if primary_lane == "cli":
                                settled_add = json.loads(invoke_cli(req_id, add_fields).stdout)
                                replay_mcp = json.loads(invoke_mcp(req_id, add_fields)["content"][0]["text"])
                                replay_cli = json.loads(invoke_cli(req_id, add_fields).stdout)
                                self._assert_converged_desk_operation(
                                    settled_add, replay_mcp, replay_cli, replay_mcp,
                                    settled_add, expected_grant_tx, extract_add_tx,
                                )
                            else:
                                settled_add = json.loads(invoke_mcp(req_id, add_fields)["content"][0]["text"])
                                replay_cli = json.loads(invoke_cli(req_id, add_fields).stdout)
                                replay_mcp = json.loads(invoke_mcp(req_id, add_fields)["content"][0]["text"])
                                self._assert_converged_desk_operation(
                                    replay_cli, settled_add, replay_cli, replay_mcp,
                                    settled_add, expected_grant_tx, extract_add_tx,
                                )
                            self.assertEqual(settled_add["result"]["capsule_id"], f"desk-{expected_run}")
                            return settled_add

                        def verify_lane_stop_convergence(primary_lane, req_id, expected_run, expected_receipt_ref):
                            stop_fields = {"op": "stop", "capsule_id": f"desk-{expected_run}"}
                            if primary_lane == "cli":
                                settled_stop = json.loads(invoke_cli(req_id, stop_fields).stdout)
                                replay_mcp = json.loads(invoke_mcp(req_id, stop_fields)["content"][0]["text"])
                                replay_cli = json.loads(invoke_cli(req_id, stop_fields).stdout)
                                self._assert_converged_desk_operation(
                                    settled_stop, replay_mcp, replay_cli, replay_mcp,
                                    settled_stop, expected_receipt_ref, extract_stop_prior_ref,
                                )
                            else:
                                settled_stop = json.loads(invoke_mcp(req_id, stop_fields)["content"][0]["text"])
                                replay_cli = json.loads(invoke_cli(req_id, stop_fields).stdout)
                                replay_mcp = json.loads(invoke_mcp(req_id, stop_fields)["content"][0]["text"])
                                self._assert_converged_desk_operation(
                                    replay_cli, settled_stop, replay_cli, replay_mcp,
                                    settled_stop, expected_receipt_ref, extract_stop_prior_ref,
                                )
                            self.assertEqual(fx.total_charge(), 0)
                            return settled_stop

                        # Phase 4a: Isolated charged attempts for each --replay refusal (CLI unmapped, MCP unmapped,
                        # alternate-ledger first replay, and wrong-run DESK_TRANSACTION_MISMATCH).
                        for replay_tag, prov_run, primary_lane, replay_source in (
                            ("cli_unmapped", "40" * 16, "cli", "entry_unmapped"),
                            ("mcp_unmapped", "41" * 16, "mcp", "entry_unmapped"),
                            ("alt_ledger_replay", "42" * 16, "cli", "first_alt"),
                            ("tx_mismatch_replay", "43" * 16, "mcp", "wrong_run"),
                        ):
                            prov_tx = driver.transactions(prov_run)
                            custody = make_custody()
                            prov_grant = custody.reserve(tools.profile, tools.pin, prov_tx["grant"])
                            orig_charge = fx.total_charge()
                            self.assertEqual(orig_charge, prov_grant["ram_reservation_bytes"] // 1024)
                            self.assertGreater(orig_charge, 0)

                            write_record(owner_cfg_path, {k: v for k, v in base_cfg.items()
                                                          if k not in ("live_lines", "legacy_live_lines")}, replace=True)
                            driver_state["run_override"] = prov_run
                            driver_state["live_lines_arg"] = alternate_ledger

                            def trigger_unmapped(_lane=primary_lane, _tag=replay_tag):
                                if _lane == "cli":
                                    unm = invoke_cli(f"t16-{_tag}-unmapped", add_fields)
                                    body_u = json.loads(unm.stdout)
                                    self.assertEqual((unm.returncode, body_u["code"]), (3, "LIVE_LINES_REQUIRED"))
                                else:
                                    unm_m = invoke_mcp(f"t16-{_tag}-unmapped", add_fields)
                                    body_u = json.loads(unm_m["content"][0]["text"])
                                    self.assertEqual((unm_m["isError"], body_u["code"]), (True, "LIVE_LINES_REQUIRED"))
                                return extract_refusal_doc(body_u)

                            unmapped_ref = assert_no_receiver_sends(trigger_unmapped)
                            self.assertIn("--replay", unmapped_ref["next_command"]["argv"])
                            self.assertEqual(fx.total_charge(), orig_charge)
                            driver_state["live_lines_arg"] = None

                            prov_attempt = driver.prepare_attempt(journal_dir, prov_run)
                            write_record(prov_attempt / "grant.json", prov_grant)

                            alt_first = assert_no_receiver_sends(
                                lambda _ref=unmapped_ref: run_emitted_driver_argv(
                                    [*_ref["next_command"]["argv"], "--live-lines", str(alternate_ledger)], rc=1,
                                )
                            )
                            self.assertEqual(alt_first["code"], "LIVE_LINES_REQUIRED")
                            self.assertFalse((prov_attempt / "live-lines.json").exists())
                            self.assertEqual(fx.total_charge(), orig_charge)

                            if replay_source == "wrong_run":
                                ambig_run = "6" * 32
                                ambig_dup = driver.prepare_attempt(journal_dir, "8" * 32)
                                write_record(ambig_dup / "attempt.json", {
                                    "run": "8" * 32,
                                    "transactions": {**driver.transactions("8" * 32), "grant": prov_tx["grant"]},
                                })
                                try:
                                    ambig_out, ambig_err = StringIO(), StringIO()
                                    with patch.object(driver.time, "monotonic_ns", lambda: fx.now), \
                                            redirect_stdout(ambig_out), redirect_stderr(ambig_err):
                                        ambig_rc = assert_no_receiver_sends(
                                            lambda: driver.main([
                                                "--inside-owner", "--config", str(owner_cfg_path),
                                                "--run-id", ambig_run, "--replay", "--desk-transaction", prov_tx["grant"],
                                            ])
                                        )
                                    self.assertEqual(ambig_rc, 1)
                                    ambig_ref = json.loads(ambig_out.getvalue())
                                    self.assertEqual((ambig_ref["code"], ambig_ref["next_command"]["scope"]),
                                                     ("DESK_TRANSACTION_MISMATCH", "after_required_evidence"))
                                    self.assertEqual(fx.total_charge(), orig_charge)
                                finally:
                                    (ambig_dup / "attempt.json").unlink(missing_ok=True)
                                    ambig_dup.rmdir()
                                txm_out, txm_err = StringIO(), StringIO()
                                with patch.object(driver.time, "monotonic_ns", lambda: fx.now), \
                                        redirect_stdout(txm_out), redirect_stderr(txm_err):
                                    txm_rc = assert_no_receiver_sends(
                                        lambda: driver.main([
                                            "--inside-owner", "--config", str(owner_cfg_path),
                                            "--run-id", ambig_run, "--replay", "--desk-transaction", prov_tx["grant"],
                                        ])
                                    )
                                self.assertEqual(txm_rc, 1)
                                chosen_replay_ref = json.loads(txm_out.getvalue())
                                self.assertEqual(chosen_replay_ref["code"], "DESK_TRANSACTION_MISMATCH")
                                self.assertEqual(fx.total_charge(), orig_charge)
                            elif replay_source == "first_alt":
                                chosen_replay_ref = alt_first
                            else:
                                chosen_replay_ref = unmapped_ref

                            driver.record_start(driver.Ledger(primary_ledger, prov_run), prov_grant)
                            write_record(owner_cfg_path, base_cfg, replace=True)
                            self.assertFalse((prov_attempt / "live-lines.json").exists())
                            self.assertFalse((prov_attempt / "terminal-open.json").exists())
                            rep_grant = run_emitted_driver_argv(chosen_replay_ref["next_command"]["argv"], rc=0)
                            self.assertEqual(rep_grant["admission_request_id"], prov_tx["grant"])
                            self.assertEqual(rep_grant["receipt_ref"], prov_grant["receipt_ref"])
                            self.assertEqual(read_record(prov_attempt / "live-lines.json")["path"], str(primary_ledger))
                            self.assertFalse((prov_attempt / "terminal-open.json").exists())

                            verify_lane_add_convergence(
                                primary_lane, f"t16-{replay_tag}-settle-add", prov_run, prov_tx["grant"],
                            )
                            self.assertTrue((prov_attempt / "terminal-open.json").exists())
                            self.assertFalse((prov_attempt / "release.json").exists())
                            self.assertFalse((prov_attempt / "terminal-stop.json").exists())
                            self.assertEqual(fx.total_charge(), orig_charge)

                            verify_lane_stop_convergence(
                                primary_lane, f"t16-{replay_tag}-settle-stop", prov_run, prov_grant["receipt_ref"],
                            )
                            self.assertTrue((prov_attempt / "release.json").exists())
                            self.assertTrue((prov_attempt / "terminal-stop.json").exists())
                            driver_state["run_override"] = None

                        # Phase 4b: Give each refusal (LIVE_LINES_REQUIRED, DESK_TRANSACTION_MISMATCH,
                        # LIVE_LINES_MISMATCH) and each entry point (CLI, MCP) its own independent charged attempt
                        # for the FIRST execution of its emitted --open and --stop next_command.argv.
                        for case_idx, (entry_lane, refusal_code) in enumerate((
                            ("cli", "LIVE_LINES_REQUIRED"),
                            ("mcp", "LIVE_LINES_REQUIRED"),
                            ("cli", "DESK_TRANSACTION_MISMATCH"),
                            ("mcp", "DESK_TRANSACTION_MISMATCH"),
                            ("cli", "LIVE_LINES_MISMATCH"),
                            ("mcp", "LIVE_LINES_MISMATCH"),
                        )):
                            prov_run = f"5{case_idx}" + ("0" * 30)
                            case_slug = f"{entry_lane}-{refusal_code.lower()}"
                            prov_tx = driver.transactions(prov_run)
                            custody = make_custody()
                            prov_grant = custody.reserve(tools.profile, tools.pin, prov_tx["grant"])
                            orig_charge = fx.total_charge()
                            self.assertEqual(orig_charge, prov_grant["ram_reservation_bytes"] // 1024)
                            self.assertGreater(orig_charge, 0)

                            prov_attempt = driver.prepare_attempt(journal_dir, prov_run)
                            write_record(prov_attempt / "grant.json", prov_grant)
                            driver_state["run_override"] = prov_run

                            def stage_refusal(_code=refusal_code, _run=prov_run, _tx=prov_tx, _grant=prov_grant,
                                              _attempt=prov_attempt, *, is_stop=False):
                                if _code == "LIVE_LINES_REQUIRED":
                                    write_record(owner_cfg_path, {k: v for k, v in base_cfg.items()
                                                                  if k not in ("live_lines", "legacy_live_lines")},
                                                 replace=True)
                                    driver_state["live_lines_arg"] = None
                                elif _code == "DESK_TRANSACTION_MISMATCH":
                                    write_record(owner_cfg_path, {k: v for k, v in base_cfg.items()
                                                                  if k not in ("live_lines", "legacy_live_lines")},
                                                 replace=True)
                                    driver_state["live_lines_arg"] = None
                                    lstat_info = primary_ledger.lstat()
                                    write_record(_attempt / "attempt.json", {
                                        "run": _run,
                                        "transactions": _tx,
                                        "owner_sha256": driver.owner_identity(base_cfg),
                                        "ledger": {
                                            "path": str(primary_ledger),
                                            "device": str(lstat_info.st_dev),
                                            "inode": str(lstat_info.st_ino),
                                        },
                                    }, replace=True)
                                else:
                                    if not is_stop:
                                        driver.record_start(driver.Ledger(primary_ledger, _run), _grant)
                                    write_record(owner_cfg_path, base_cfg, replace=True)
                                    driver_state["live_lines_arg"] = alternate_ledger

                            def restore_provenance(_code=refusal_code, _run=prov_run, _grant=prov_grant,
                                                   _attempt=prov_attempt, *, is_stop=False):
                                (_attempt / "attempt.json").unlink(missing_ok=True)
                                if not is_stop and _code != "LIVE_LINES_MISMATCH":
                                    driver.record_start(driver.Ledger(primary_ledger, _run), _grant)
                                write_record(owner_cfg_path, base_cfg, replace=True)
                                driver_state["live_lines_arg"] = None

                            # 4b-open: Unsettled add refusal -> restore provenance -> run emitted --open FIRST.
                            stage_refusal(is_stop=False)
                            try:
                                def invoke_add_refusal(_lane=entry_lane, _slug=case_slug, _code=refusal_code):
                                    if _lane == "cli":
                                        res = invoke_cli(f"t16-{_slug}-add-refusal", add_fields)
                                        body_r = json.loads(res.stdout)
                                        self.assertEqual((res.returncode, body_r["code"]), (3, _code))
                                    else:
                                        res_m = invoke_mcp(f"t16-{_slug}-add-refusal", add_fields)
                                        body_r = json.loads(res_m["content"][0]["text"])
                                        self.assertEqual((res_m["isError"], body_r["code"]), (True, _code))
                                    return extract_refusal_doc(body_r)

                                add_ref = assert_no_receiver_sends(invoke_add_refusal)
                                self.assertFalse((prov_attempt / "live-lines.json").exists())
                                self.assertFalse((prov_attempt / "terminal-open.json").exists())
                                self.assertFalse((prov_attempt / "claim.json").exists())
                                self.assertEqual(fx.total_charge(), orig_charge)
                            finally:
                                restore_provenance(is_stop=False)

                            self.assertFalse((prov_attempt / "terminal-open.json").exists())
                            self.assertFalse((prov_attempt / "claim.json").exists())
                            self.assertEqual(fx.total_charge(), orig_charge)
                            emitted_open = run_emitted_driver_argv(add_ref["next_command"]["argv"], rc=0)
                            self.assertEqual(emitted_open["outcome"], "opened")
                            self.assertTrue((prov_attempt / "terminal-open.json").exists())
                            self.assertTrue((prov_attempt / "claim.json").exists())
                            self.assertEqual(
                                read_record(prov_attempt / "grant.json")["admission_request_id"], prov_tx["grant"],
                            )
                            self.assertEqual(
                                read_record(prov_attempt / "grant.json")["receipt_ref"], prov_grant["receipt_ref"],
                            )
                            self.assertEqual(
                                read_record(prov_attempt / "create.json")["grant"]["admission_request_id"],
                                prov_tx["grant"],
                            )
                            self.assertEqual(
                                read_record(prov_attempt / "claim.json")["attempt_id"], prov_grant["attempt_id"],
                            )

                            verify_lane_add_convergence(
                                entry_lane, f"t16-{case_slug}-settle-add", prov_run, prov_tx["grant"],
                            )

                            # 4b-stop: Unsettled stop refusal -> restore provenance -> run emitted --stop FIRST.
                            self.assertFalse((prov_attempt / "live-lines.json").exists())
                            self.assertFalse((prov_attempt / "release.json").exists())
                            self.assertFalse((prov_attempt / "terminal-stop.json").exists())
                            self.assertEqual(fx.total_charge(), orig_charge)

                            stage_refusal(is_stop=True)
                            try:
                                def invoke_stop_refusal(_lane=entry_lane, _slug=case_slug, _code=refusal_code,
                                                        _run=prov_run):
                                    stop_args = {"op": "stop", "capsule_id": f"desk-{_run}"}
                                    if _lane == "cli":
                                        res = invoke_cli(f"t16-{_slug}-stop-refusal", stop_args)
                                        body_sr = json.loads(res.stdout)
                                        self.assertEqual((res.returncode, body_sr["code"]), (3, _code))
                                    else:
                                        res_m = invoke_mcp(f"t16-{_slug}-stop-refusal", stop_args)
                                        body_sr = json.loads(res_m["content"][0]["text"])
                                        self.assertEqual((res_m["isError"], body_sr["code"]), (True, _code))
                                    return extract_refusal_doc(body_sr)

                                stop_ref = assert_no_receiver_sends(invoke_stop_refusal)
                                self.assertFalse((prov_attempt / "release.json").exists())
                                self.assertFalse((prov_attempt / "terminal-stop.json").exists())
                                self.assertEqual(fx.total_charge(), orig_charge)
                            finally:
                                restore_provenance(is_stop=True)

                            self.assertFalse((prov_attempt / "release.json").exists())
                            self.assertFalse((prov_attempt / "terminal-stop.json").exists())
                            self.assertEqual(fx.total_charge(), orig_charge)
                            s_out = run_emitted_driver_argv(stop_ref["next_command"]["argv"], rc=0)
                            self.assertEqual((s_out["outcome"], s_out["release_basis"]), ("stopped", "reaped"))
                            self.assertTrue((prov_attempt / "release.json").exists())
                            self.assertTrue((prov_attempt / "terminal-stop.json").exists())
                            self.assertEqual(
                                read_record(prov_attempt / "grant.json")["admission_request_id"], prov_tx["grant"],
                            )
                            self.assertEqual(
                                read_record(prov_attempt / "release.json")["prior_admission_receipt_ref"],
                                prov_grant["receipt_ref"],
                            )
                            self.assertEqual(fx.total_charge(), 0)

                            verify_lane_stop_convergence(
                                entry_lane, f"t16-{case_slug}-settle-stop", prov_run, prov_grant["receipt_ref"],
                            )
                            driver_state["run_override"] = None

                        # Phase 5: Client exit mid-add records backend witness and MCP replay returns UNCERTAIN_OUTCOME
                        # without another backend execution.
                        calls_before_crash = len(backend_calls)
                        adds_before_crash = op_counts["add"]
                        crashed = invoke_cli("t18-exit-mid-add", add_fields, crash=True)
                        self.assertEqual(crashed.returncode, 9)
                        self.assertTrue(exit_mid_add_recorded.wait(timeout=10),
                                        "backend listener did not record t18-exit-mid-add before timeout")
                        self.assertEqual((len(backend_calls), op_counts["add"]),
                                         (calls_before_crash + 1, adds_before_crash + 1))
                        self.assertEqual(backend_calls[-1][2], "t18-exit-mid-add")
                        mcp_after_crash = invoke_mcp("t18-exit-mid-add", add_fields)
                        self.assertTrue(mcp_after_crash["isError"])
                        self.assertEqual(json.loads(mcp_after_crash["content"][0]["text"])["code"], "UNCERTAIN_OUTCOME")
                        self.assertEqual((len(backend_calls), op_counts["add"]),
                                         (calls_before_crash + 1, adds_before_crash + 1),
                                         "replay after client crash re-entered backend")

                        # Retire the crashed mid-add desk so the fixture ends with zero charge.
                        crash_run = hashlib.sha256(b"qemu-desk-add:t18-exit-mid-add").hexdigest()[:32]
                        cleanup_stop = invoke_cli("t18-cleanup-crashed-add", {"op": "stop", "capsule_id": f"desk-{crash_run}"})
                        self.assertEqual(cleanup_stop.returncode, 0, cleanup_stop.stderr or cleanup_stop.stdout)
                        self.assertEqual(fx.total_charge(), 0)

                        final_pin_doc = build_verified_tools_pin_doc(initial_child_probe_pid)
                        write_record(pin_receipt_path, final_pin_doc, replace=True)
                        if os.environ.get("VP_MVCTL_PIN_RECEIPT_OUT"):
                            write_record(Path(os.environ["VP_MVCTL_PIN_RECEIPT_OUT"]), final_pin_doc, replace=True)
                    finally:
                        stop_backend.set()
                        with contextlib.suppress(OSError):
                            backend_listener.shutdown(socket.SHUT_RDWR)
                        backend_thread.join(5)
                        self.assertFalse(backend_thread.is_alive(), "desk backend listener did not stop")
                        if backend_errors:
                            raise backend_errors[0]
        self.assertEqual(len(list_calls), 2)

    def test_default_proposal_rejects_hostile_files_locally(self):
        canary = "MVCTL-INPUT-CANARY"
        for raw in (b'{"schema":"action_proposal/v0.2","schema":"duplicate"}',
                    b'{"schema":"action_proposal/v0.2","x":NaN}',
                    b"[" * 2000 + b"]" * 2000,
                    b"{\xff}", b"x" * 65537, canary.encode()):
            with self.subTest(prefix=raw[:20]):
                with tempfile.TemporaryDirectory(prefix="mvctl-invalid-") as directory:
                    path = Path(directory) / "core.sock"
                    payload = Path(directory) / "proposal.json"
                    payload.write_bytes(raw)
                    result = self.cli(path, "propose", "--json-arg", str(payload))
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(len(result.stderr.splitlines()), 1)
                    self.assertNotIn(canary, result.stderr)
                    self.assertEqual(json.loads(result.stderr)["code"], "schema_error")

    def test_mcp_uses_production_transport(self):
        with self.core([[self.reply("observe", status="ok", observation=OBSERVATION)]]) as (path, calls):
            with self.client(path) as client:
                bridge = mcp_server.create_server(client=client)
                result = asyncio.run(bridge.call_tool("mv_observe", {
                    "surface_id": "surf-1", "timeout_ms": 1000}))
                self.assertFalse(result.isError)
                self.assertEqual(result.structuredContent, OBSERVATION)
            self.assertEqual(len(calls), 1)

    def test_untrusted_hello_closes_before_tool_dispatch(self):
        self._bad_hello = True
        try:
            with self.core([[]]) as (path, calls):
                client = self.client(path)
                with self.assertRaises(ClientError) as failed:
                    with client:
                        self.fail("foreign core hello admitted")
                self.assertEqual(failed.exception.code, "version")
                self.assertEqual(calls, [])
                self.assertTrue(client.active._terminal)
        finally:
            self._bad_hello = False

    def test_sequence_symlink_is_refused_without_modifying_target(self):
        with tempfile.TemporaryDirectory(prefix="mvctl-seq-") as directory:
            path = Path(directory) / "core.sock"
            # Endpoint validation precedes sequence file effects.
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
                listener.bind(str(path))
                path.chmod(0o600)
                target = Path(directory) / "target"
                target.write_text("42")
                (Path(directory) / "direct.seq").symlink_to(target)
                with self.assertRaises(OSError):
                    with self.client(path):
                        self.fail("sequence symlink admitted")
                self.assertEqual(target.read_text(), "42")

    def test_observe_propose_wait_verify_loop(self):
        replies = [[self.reply("observe", status="ok", observation=OBSERVATION)],
                   [self.reply("propose", status="admitted", verdict=VERDICT)],
                   [self.reply("wait_verify", status="pending", proposal_id="p-1",
                               retry_after_ms=1),
                    self.reply("wait_verify", status="verified", receipt=RECEIPT,
                               focus_verified=True, input_mono_ns=1995000,
                               frame_sha256=DIGEST)]]
        with self.core(replies) as (path, calls):
            observation = self.line(self.cli(path, "observe", "--surface-id", "surf-1"), 0)
            self.assertEqual(observation, OBSERVATION)
            proposal = copy.deepcopy(PROPOSAL)
            frame = observation["frame_ref"]
            proposal["based_on_frame"] = {key: frame[key] for key in ("sha256", "generation")}
            payload = path.parent / "request.json"
            payload.write_text(json.dumps(proposal))
            verdict = self.line(self.cli(path, "propose", "--json-arg", str(payload)), 0)
            self.assertEqual(verdict, VERDICT)
            payload.write_text(json.dumps(EXPECTATION))
            receipt = self.line(self.cli(path, "wait-verify", "--proposal-id",
                                         verdict["proposal_id"], "--json-arg", str(payload)), 0)
            self.assertEqual(receipt, RECEIPT)
        self.assertEqual([call["body"]["op"] for call in calls],
                         ["observe", "propose", "wait_verify", "wait_verify"])
        self.assertEqual([call["seq"] for call in calls], [2, 4, 6, 7])
        self.assertEqual(calls[0]["body"]["args"], {"surface_id": "surf-1"})
        self.assertEqual(calls[1]["body"]["args"], {"proposal": proposal})
        self.assertEqual(calls[2]["body"]["args"]["proposal_id"], "p-1")
        self.assertEqual(calls[3]["body"]["args"]["proposal_id"], "p-1")
        self.assertEqual(len({call["nonce"] for call in calls}), len(calls))
        self.assertEqual(len({call["body"]["request_id"] for call in calls}), len(calls))

    def test_stale_frame_exit_one_with_reason(self):
        with self.core([[self.reply("propose", status="refused",
                                    reason_code="STALE_FRAME", detail="stale")]]) as (path, calls):
            payload = path.parent / "proposal.json"
            payload.write_text(json.dumps(PROPOSAL))
            result = self.line(self.cli(path, "propose", "--json-arg", str(payload)), 1)
            self.assertEqual(result, {"verdict": "refuse", "reason_code": "STALE_FRAME"})
        self.assertEqual(len(calls), 1, "refusal must not retry")

    def test_unknown_version_exit_two_stdout_empty(self):
        # Correlated, otherwise valid result: version is the only rejection cause.
        for command, op, fields in (
            ("observe", "observe", {"status": "ok", "observation": OBSERVATION}),
            ("propose", "propose", {"status": "admitted", "verdict": VERDICT}),
            ("wait-verify", "wait_verify", {"status": "verified", "receipt": RECEIPT,
              "focus_verified": True, "input_mono_ns": 1995000, "frame_sha256": DIGEST}),
        ):
            with self.subTest(command=command):
                # The fake intentionally bypasses the encoder for this invalid frame.
                with self.core([[self.reply(op, **fields)]]) as (path, calls):
                    payload = path.parent / "request.json"
                    payload.write_text(json.dumps(PROPOSAL if command == "propose" else EXPECTATION))
                    flags = (["--surface-id", "surf-1"] if command == "observe" else
                             ["--json-arg", str(payload)] +
                             (["--proposal-id", "p-1"] if command == "wait-verify" else []))
                    # Set the fake's outgoing discriminator after its valid construction.
                    self._unknown_reply = True
                    result = self.cli(path, command, *flags)
                    self._unknown_reply = False
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(json.loads(result.stderr)["code"], "unknown_version")
                self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
