"""Public registration and refusal checks for the B5 desk."""

import json
from itertools import product
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
DIRECT = REPO / "components" / "vp-direct"
MCP = REPO / "hackathon" / "mcp" / "vp_mcp" / "vp_mcp.py"
CAPSULE = "desk-" + "a" * 32


class PublicDeskTests(unittest.TestCase):
    def test_registration(self):
        catalog = json.loads((DIRECT / "schemas" / "adapter_ops.json").read_bytes())
        cli = json.loads((DIRECT / "expose" / "cli" / "registration_manifest.json").read_bytes())
        mcp = json.loads((DIRECT / "expose" / "mcp" / "registration_manifest.json").read_bytes())
        self.assertEqual(cli["registry_sha256"], mcp["registry_sha256"])
        for tool, verb, selector in (("vp_guest_call", "guest", "focus"),
                                     ("vp_guest_call", "guest", "input"),
                                     ("vp_capture_call", "capture", "guest_frame")):
            binding = catalog[tool]["ops"][selector]
            self.assertTrue(binding["supported"])
            self.assertEqual(binding["binding"]["name"], "qemu-desk")
            entry = next(row for row in cli["verbs"] if row["verb"] == verb)
            self.assertIn({"op": selector, "supported": True, "operator_only": False}, entry["op_table"])
            schema = next(row for row in mcp["tools"] if row["name"] == tool)["inputSchema"]
            self.assertIn(selector, schema["properties"]["op"]["enum"])
        role = catalog["vp_capsule_call"]["ops"]["role_switch"]
        self.assertEqual((role["supported"], role["binding"]["kind"], role["operator_only"]),
                         (False, "none", True))

    def test_agent_transport_denies_role_switch_before_loading_owner_configuration(self):
        sys.path.insert(0, str(DIRECT))
        self.addCleanup(sys.path.remove, str(DIRECT))
        from control.adapters_core import NativeCoreTransport

        class Agent:
            local = {"endpoint": {"component": "agent"}}

        with tempfile.TemporaryDirectory(prefix="b5-role-policy-") as directory:
            transport = NativeCoreTransport(Agent(), timeout_ms=60_000,
                                            desk_owner_config=str(Path(directory) / "missing-owner.json"))
            request = {"op": "vp_capsule_call", "request_id": "role-1", "context": {"caller": "operator"},
                       "args": {"op": "role_switch", "role": "human", "capsule_id": CAPSULE}}
            replied = transport.execute("qemu-desk", request)
            self.assertFalse(replied["ok"])
            self.assertEqual(replied["code"], "policy_denied")

    def test_agent_cannot_switch_either_role(self):
        with tempfile.TemporaryDirectory(prefix="b5-public-") as directory:
            root = Path(directory)
            owner, config, attach, session, request = (root / name for name in
                ("owner.json", "core.json", "attach.env", "session.json", "request.json"))
            owner.write_text("{}")
            config.write_text(json.dumps({
                "session_id": "session-1",
                "core": {"endpoint": {"instance": "core-1"}},
                "peers": [{"endpoint": {"component": "agent", "instance": "agent-1"}}],
            }))
            session.write_text(json.dumps({"repo": str(REPO), "attach_env": str(attach), "capsules": []}))
            scope = {
                "XDG_RUNTIME_DIR": str(root),
                "MV_CORE_CONFIG": str(config),
                "MV_DESK_OWNER_CONFIG": str(owner),
            }
            attach.write_text("".join(f"{key}={value}\n" for key, value in scope.items()))
            env = {**os.environ, **scope, "PYTHONPATH": str(REPO / "agents"),
                   "VP_MCP_SESSION": str(session)}
            for name in ("DISPLAY", "WAYLAND_DISPLAY"):
                env.pop(name, None)
            for role, caller in product(("human", "agent"), ("agent", "operator")):
                with self.subTest(role=role, caller=caller):
                    args = {"op": "role_switch", "role": role, "capsule_id": CAPSULE}
                    request.write_text(json.dumps({
                        "schema": "vp.control.req/v1", "op": "vp_capsule_call", "request_id": "role-1",
                        "context": {"session_id": "session-1", "caller": caller, "agent_instance": "agent-1"},
                        "args": args, "dry_run": False,
                    }))
                    cli = subprocess.run(
                        [sys.executable, "-B", "-m", "metaviewer_agents.mvctl", "capsule",
                         "--socket", str(root / "metaviewer" / "core.sock"), "--session-id", "session-1",
                         "--agent-instance", "agent-1", "--core-instance", "core-1",
                         "--timeout-ms", "60000", "--max-line-bytes", "65536",
                         "--max-reply-bytes", "65536", "--json-arg", str(request)],
                        env=env, capture_output=True, text=True, timeout=10,
                    )
                    rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                        "name": "vp_capsule_call", "arguments": {
                            **args, "request_id": "role-1", "session_id": "session-1", "dry_run": False,
                        },
                    }}
                    if caller == "operator":
                        rpc["params"]["arguments"]["caller"] = "operator"
                    mcp = subprocess.run([sys.executable, "-B", str(MCP)], env=env,
                                         input=json.dumps(rpc) + "\n", capture_output=True, text=True, timeout=10)
                    self.assertEqual(cli.returncode, 3)
                    self.assertEqual(cli.stderr, "")
                    self.assertEqual(mcp.stderr, "")
                    cli_doc = json.loads(cli.stdout)
                    mcp_result = json.loads(mcp.stdout)["result"]
                    self.assertTrue(mcp_result["isError"])
                    self.assertEqual(cli_doc, json.loads(mcp_result["content"][0]["text"]))
                    self.assertEqual(cli_doc, mcp_result["_meta"]["viewpoint/r34_refusal"])
                    self.assertEqual(cli_doc["code"], "policy_denied")
                    self.assertEqual(cli_doc["run"], CAPSULE.removeprefix("desk-"))
                    self.assertIn("reason", cli_doc)
                    self.assertIn("retry_after", cli_doc)
                    self.assertIn("retry_on", cli_doc)
                    self.assertIn(cli_doc["run"], cli_doc["next_command"]["argv"])

    def test_guest_calls_have_cli_mcp_parity_for_missing_desk(self):
        import socket
        import threading
        from metaviewer_agents.envelope import make_envelope

        def registration(component):
            return {"endpoint": {"component": component, "instance": f"{component}-1"},
                    "hello": {"schema": "hello/v0.2", "contract_version": "v0.2", "component": component,
                              "component_version": "0.1.1", "component_commit": "a" * 40, "dependencies": []}}

        cases = (("vp_guest_call", "guest", {"op": "focus"}),
                 ("vp_guest_call", "guest", {"op": "input", "text": "Atalaya"}),
                 ("vp_guest_call", "guest", {"op": "input", "keys": ["ctrl", "s"]}),
                 ("vp_capture_call", "capture", {"op": "guest_frame"}))
        with tempfile.TemporaryDirectory(prefix="b5-public-") as directory, socket.socket(socket.AF_UNIX) as server:
            root = Path(directory)
            runtime = root / "metaviewer"
            runtime.mkdir(mode=0o700)
            endpoint = runtime / "core.sock"
            server.bind(str(endpoint))
            endpoint.chmod(0o600)
            server.listen()
            server.settimeout(4)
            owner, config, attach, session, request = (root / name for name in
                ("owner.json", "core.json", "attach.env", "session.json", "request.json"))
            journal = root / "journal"
            journal.mkdir(mode=0o700)
            owner.write_text(json.dumps({"mode": "TOOLS_SOCKET", "journal_root": str(journal)}))
            owner.chmod(0o600)
            config.write_text(json.dumps({"session_id": "session-1", "core": registration("core"),
                                          "peers": [registration("agent")]}))
            session.write_text(json.dumps({"repo": str(REPO), "attach_env": str(attach), "capsules": []}))
            scope = {"XDG_RUNTIME_DIR": str(root), "MV_CORE_CONFIG": str(config), "MV_DESK_OWNER_CONFIG": str(owner)}
            attach.write_text("".join(f"{key}={value}\n" for key, value in scope.items()))
            env = {**os.environ, **scope, "PYTHONPATH": str(REPO / "agents"), "VP_MCP_SESSION": str(session)}
            for name in ("DISPLAY", "WAYLAND_DISPLAY"):
                env.pop(name, None)
            failures = []

            def serve():
                try:
                    for index in range(2 * len(cases)):
                        client, _ = server.accept()
                        with client, client.makefile("rb") as reader:
                            client.settimeout(4)
                            hello = json.loads(reader.readline(65537))
                            self.assertEqual(hello["from"], registration("agent")["endpoint"])
                            reply = make_envelope(
                                msg_id=f"hello-{index}", from_component="core", from_instance="core-1",
                                to_component="agent", to_instance="agent-1", session_id="session-1",
                                seq=index + 1, body=registration("core")["hello"],
                            )
                            client.sendall((json.dumps(reply) + "\n").encode())
                            self.assertEqual(reader.read(1), b"")
                except (AssertionError, OSError, ValueError) as error:
                    failures.append(error)

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            for index, (tool, verb, args) in enumerate(cases):
                with self.subTest(selector=args["op"], variant=index):
                    args = {**args, "capsule_id": CAPSULE, "incarnation": "i-1"}
                    request_id = f"guest-{index}"
                    request.write_text(json.dumps({
                        "schema": "vp.control.req/v1", "op": tool, "request_id": request_id,
                        "context": {"session_id": "session-1", "caller": "agent", "agent_instance": "agent-1"},
                        "args": args, "dry_run": False,
                    }))
                    cli = subprocess.run(
                        [sys.executable, "-B", "-m", "metaviewer_agents.mvctl", verb,
                         "--socket", str(endpoint), "--session-id", "session-1",
                         "--agent-instance", "agent-1", "--core-instance", "core-1",
                         "--timeout-ms", "60000", "--max-line-bytes", "65536",
                         "--max-reply-bytes", "65536", "--json-arg", str(request)],
                        env=env, capture_output=True, text=True, timeout=10,
                    )
                    rpc = {"jsonrpc": "2.0", "id": index + 1, "method": "tools/call", "params": {
                        "name": tool, "arguments": {
                            **args, "request_id": request_id, "session_id": "session-1", "dry_run": False,
                        },
                    }}
                    mcp = subprocess.run([sys.executable, "-B", str(MCP)], env=env,
                                         input=json.dumps(rpc) + "\n", capture_output=True, text=True, timeout=10)
                    self.assertEqual(cli.returncode, 3)
                    self.assertEqual(cli.stderr, "")
                    self.assertEqual(mcp.stderr, "")
                    doc = json.loads(cli.stdout)
                    expected = "DESK_NOT_OPEN" if env.get("VP_PYDEPS") else "TOOLS_DESK_AUTHORITY_UNAVAILABLE"
                    self.assertIn(doc["code"], {expected, "DESK_NOT_OPEN"})
                    result = json.loads(mcp.stdout)["result"]
                    self.assertTrue(result["isError"])
                    self.assertEqual(doc, result["_meta"]["viewpoint/r34_refusal"])
                    self.assertEqual(doc["run"], CAPSULE.removeprefix("desk-"))
                    self.assertEqual(doc["next_command"]["argv"][7], "--stop")
            thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(failures, [])
            self.assertEqual(list(journal.iterdir()), [])
