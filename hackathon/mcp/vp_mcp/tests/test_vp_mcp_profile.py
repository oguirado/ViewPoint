"""SDK Slice 1 profile metadata over MCP: profile_list and profile_select.

Replay fixtures cover the boundary's request and reply validation.
The public stdio and CLI entry points run in tests/test_mv_profile_host.py.
"""
import importlib.util
import json
import os
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import vp_mcp  # noqa: E402
from test_vp_mcp import make_session, REPORT_JSON  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
AGENT = "harness-slice1"
ADAPTER = "srf-identity-surface"
CALLER_UID = 12001

spec = importlib.util.spec_from_file_location(
    "mv_profile_contract", os.path.join(REPO, "tools", "mv_profile_contract.py"))
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)

class ProfileRunner:
    """Records argv and the request file, then replays a fixed Slice 1 reply."""

    def __init__(self, reply=None, rc=0, raw=None, raise_timeout=False, raise_os=False):
        self.calls = []
        self.reply, self.rc, self.raw = reply, rc, raw
        self.raise_timeout, self.raise_os = raise_timeout, raise_os

    def __call__(self, argv, timeout, cwd=None):
        path = argv[argv.index("--json-arg") + 1] if "--json-arg" in argv else None
        request = None
        mode = None
        if path is not None:
            with open(path, encoding="utf-8") as handle:
                request = handle.read()
            mode = stat.S_IMODE(os.stat(path).st_mode)
        self.calls.append({"argv": list(argv), "timeout": timeout,
                           "request": request, "mode": mode, "path": path})
        if self.raise_timeout:
            raise TimeoutError("slow")
        if self.raise_os:
            raise OSError("cannot launch /private/secret/path/mv_profile.py")
        out = self.raw if self.raw is not None else json.dumps(self.reply)
        return self.rc, out + "\n", ""


def adapter_with_declarations(declarations):
    """A module whose only defect is declarations `tools/list` could not carry.

    Everything else the loader validates is present, so a server that answers
    without this surface had to reject the declaration itself: the entries are
    registered at import and rendered by every `tools/list`, which is the call
    that used to raise.
    """
    return "".join([
        "class _Stub:\n",
        "    def __init__(self, *args, **kwargs):\n",
        "        raise AssertionError('an unvalidated adapter served a call')\n",
        "_VALUES = {'TIMEOUT_PROFILE': 1, 'MAX_PROFILE_REPLY_BYTES': 1}\n",
        "PROFILE_TOOLS = %r\n" % (declarations,),
        "def __getattr__(name):\n",
        "    return _VALUES.get(name, _Stub)\n",
    ])


def refusal(op, code):
    return contract.refusal_reply(op, code)


# The declarations and bounds the loader reads beside the callables.
PROFILE_VALUE_EXPORTS = ("PROFILE_TOOLS", "TIMEOUT_PROFILE", "MAX_PROFILE_REPLY_BYTES")

# Pinned here, not read from the server: a name removed from the tuple under
# test must still lose its variant, which is what makes the variant evidence.
EXPECTED_EXPORTS = ("Adapter", "ProfileParamsError", "executor_refusal",
                    "stdio_authorized", "strict_object")


def adapter_without(dropped):
    """A module that is complete except for the one export named.

    Everything else the loader validates is present, of the type it wants, and
    the declarations and bounds are the shipped ones, so a deployment that
    answers without this surface had to check this one name and not also reject
    a declaration set the loader would accept. The dropped name raises
    `AttributeError`, which is a missing export and not a module that failed to
    execute: the two failures need the same guard and each needs its own
    evidence.
    """
    lines = [
        "class _Stub:\n",
        "    def __init__(self, *args, **kwargs):\n",
        "        raise AssertionError('an unvalidated adapter served a call')\n",
        "_VALUES = {'TIMEOUT_PROFILE': 1, 'MAX_PROFILE_REPLY_BYTES': 1}\n",
    ]
    if dropped != "PROFILE_TOOLS":
        lines.append("PROFILE_TOOLS = %r\n" % (dict(vp_mcp.PROFILE_TOOLS),))
    lines.extend([
        "def __getattr__(name):\n",
        "    if name == %r:\n" % (dropped,),
        "        raise AttributeError(name)\n",
        "    return _VALUES.get(name, _Stub)\n",
    ])
    return "".join(lines)


class ProfileToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        report = os.path.join(self.tmp.name, "report.json")
        with open(report, "w", encoding="utf-8") as handle:
            handle.write(REPORT_JSON)
        self.session = make_session(self.tmp.name, report)
        self.session["repo"] = REPO

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, name, arguments, runner):
        server = vp_mcp.ViewpointServer(self.session, runner=runner, sleep=lambda s: None)
        # The serve loop verifies the pipes, the executor and the operator
        # snapshot; a unit fixture states that same grant instead of repeating it.
        self.grant(server)
        text, is_error = server.dispatch_tool(name, arguments)
        return json.loads(text), is_error

    def request(self, name, arguments):
        server = vp_mcp.ViewpointServer(self.session, runner=ProfileRunner(), sleep=lambda s: None)
        self.grant(server)
        return server.handle_request({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                      "params": {"name": name, "arguments": arguments}})

    @staticmethod
    def grant(server):
        """State the grant the serve loop would have verified for this caller."""
        names = sorted(vp_mcp.PROFILE_TOOL_NAMES)
        server.profile_adapter.transport_authorized = True
        server.profile_adapter.surface = lambda view=None: (frozenset(names),
                                                           {name: "FORBIDDEN" for name in names})
        return server

    def snapshot(self, uid=CALLER_UID, *, qualified=True, agent_uid=None,
                 profiles=("perfil-fixture",)):
        """The parsed eligibility the adapter's gate returns for a verified pin."""
        document = {
            "schema": contract.ELIGIBILITY_SCHEMA,
            "agents": [{"agent_id": AGENT, "uid": uid if agent_uid is None else agent_uid,
                        "kinds": ["vm"], "profiles": list(profiles)}],
            "adapters": [{"adapter": ADAPTER, "kind": "vm", "qualified": qualified}],
            "profiles": [{"profile_id": profile, "kind": "vm", "adapter": ADAPTER}
                         for profile in profiles],
        }
        return contract.eligibility_shape(document)

    def gated(self, *, transport=True, readable=True, snapshot=None, uid=CALLER_UID,
              runner=None):
        """A server whose gate inputs are set directly instead of from disk."""
        server = vp_mcp.ViewpointServer(self.session,
                                        runner=ProfileRunner() if runner is None else runner,
                                        sleep=lambda s: None)
        adapter = server.profile_adapter
        adapter.transport_authorized = transport
        adapter.executor_readable = lambda: readable
        adapter.caller_uid = lambda: uid
        adapter.verified_snapshot = lambda: snapshot
        return server

    def profile_names(self, server):
        response = server.handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/list",
                                          "params": {}})
        names = [tool["name"] for tool in response["result"]["tools"]]
        return [name for name in names if name in vp_mcp.PROFILE_TOOL_NAMES]

    def assert_no_view_bound(self, adapter):
        """No verified view survives a call, whatever attribute carries it.

        Asserted by type rather than by one attribute name: a view stored under
        any other name would keep advertising a record the next listing must
        sample again, and a name-shaped assertion would not see it.
        """
        view = type(adapter.verified_view())
        self.assertFalse([value for value in vars(adapter).values()
                          if isinstance(value, view)])

    # --- declarations ------------------------------------------------------

    def test_executor_refusal_matches_the_shared_record(self):
        """The fallback stays byte-identical to the shared refusal."""
        for op in ("profile_list", "profile_select"):
            expected = contract.refusal_reply(op, "EXECUTOR_FAILED")
            for producer in (vp_mcp.executor_refusal, vp_mcp.PROFILE_ADAPTER.executor_refusal):
                with self.subTest(op=op, producer=producer.__module__):
                    record = producer(op)
                    self.assertEqual(contract.dump(record), contract.dump(expected))
                    self.assertEqual(json.dumps(record), json.dumps(expected))

    def test_tools_listed_with_closed_declarations(self):
        names = [tool["name"] for tool in vp_mcp.TOOLS]
        self.assertEqual(names.count("profile_list"), 1)
        self.assertEqual(names.count("profile_select"), 1)
        listing = next(tool for tool in vp_mcp.TOOLS if tool["name"] == "profile_list")
        selecting = next(tool for tool in vp_mcp.TOOLS if tool["name"] == "profile_select")
        for tool in (listing, selecting):
            self.assertIs(tool["inputSchema"]["additionalProperties"], False)
            self.assertIn("credential", tool["description"].lower())
            self.assertNotIn("path", tool["inputSchema"]["properties"])
        # A supplied cursor is a string and the limit is optional: the published
        # Page types both that way, and the CLI rejects an explicit null cursor.
        page = listing["inputSchema"]
        self.assertEqual(page["required"], [])
        self.assertEqual(sorted(page["properties"]), ["cursor", "limit"])
        self.assertEqual(page["properties"]["cursor"]["type"], "string")
        self.assertEqual(page["properties"]["limit"]["minimum"], 1)
        self.assertEqual(page["properties"]["limit"]["maximum"], contract.MAX_LIMIT)
        self.assertEqual(selecting["inputSchema"]["required"],
                         ["agent_id", "profile_id", "kind"])
        self.assertEqual(selecting["inputSchema"]["properties"]["kind"]["enum"], ["vm"])
        self.assertEqual(selecting["inputSchema"]["properties"]["profile_id"]["pattern"],
                         r"^[A-Za-z0-9][A-Za-z0-9_-]*$(?![\s\S])")
        # The reply bound is the shared one: a page the producer accepts cannot
        # be refused here for size alone.
        self.assertEqual(vp_mcp.MAX_PROFILE_REPLY_BYTES, contract.MAX_REPLY_BYTES)

    def test_legacy_declarations_are_advertised_once(self):
        """An adapter cannot publish a second contract for a legacy tool."""
        names = self.names(self.gated(snapshot=self.snapshot()))
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("vp_identity_list", names)

    def test_the_adapter_loader_checks_the_declaration_set_itself(self):
        """Every declaration rule a complete set can carry is decided here.

        The dropped-export variants below run the real loader, so they can only
        show that the server survived; a guard that absorbs the failure instead
        of rejecting the declaration would still pass them. These call the check
        directly, so the rule itself is what answers: a set that is not exactly
        the published names, or an entry the listing cannot render, is a module
        this server cannot serve from.

        Each per-entry fixture keeps both published names and breaks one rule
        inside an entry, so the set comparison cannot be what refuses it: the
        entry's name, the schema it carries, or the mapping that carries them.
        The string-key rule is implied by the set rule -- a set equal to the two
        published names has only string keys -- so no fixture can decide it
        alone.
        """
        shipped = vp_mcp.PROFILE_TOOLS

        def module(declarations):
            return type("Stub", (), {
                "Adapter": object,
                "ProfileParamsError": object,
                "executor_refusal": staticmethod(lambda op: None),
                "stdio_authorized": staticmethod(lambda: False),
                "strict_object": staticmethod(lambda raw: None),
                "PROFILE_TOOLS": declarations,
                "TIMEOUT_PROFILE": 1,
                "MAX_PROFILE_REPLY_BYTES": 1})

        self.assertTrue(vp_mcp._profile_adapter_usable(module(shipped)))
        for name, declarations in (
                ("null", {"profile_list": None}),
                ("named_set_with_null", dict(shipped, profile_list=None)),
                ("unnamed", {"profile_list": {"inputSchema": {}}}),
                ("named_set_unnamed", dict(shipped, profile_list={"inputSchema": {}})),
                ("open_schema", {"profile_list": {"name": "profile_list",
                                                  "inputSchema": "object"}}),
                ("named_set_open_schema", dict(shipped, profile_list={
                    "name": "profile_list", "inputSchema": "object"})),
                ("named_set_other_name", dict(shipped, profile_list=dict(
                    shipped["profile_list"], name="profile_select"))),
                ("only_list", {"profile_list": shipped["profile_list"]}),
                ("only_select", {"profile_select": shipped["profile_select"]}),
                ("foreign_name", dict(shipped, vp_identity_delete={
                    "name": "vp_identity_delete", "inputSchema": {"type": "object"}})),
                ("unserialisable", dict(shipped, profile_list=dict(
                    shipped["profile_list"], note={1, 2}))),
                ("mapping_not_dict", types.MappingProxyType(shipped)),
                ("non_string_key", {7: {"name": 7, "inputSchema": {}}})):
            with self.subTest(declaration=name):
                self.assertFalse(vp_mcp._profile_adapter_usable(module(declarations)))

    # --- the tool path -----------------------------------------------------

    def test_profile_list_runs_the_shipped_executor(self):
        runner = ProfileRunner(contract.result_reply(
            "profile_list", {"items": [], "next_cursor": None}))
        payload, is_error = self.call("profile_list", {"limit": 4}, runner)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result"], {"items": [], "next_cursor": None})
        call = runner.calls[0]
        self.assertEqual(call["argv"][:3], [sys.executable, "-I", "-B"])
        self.assertEqual(call["argv"][3], os.path.join(REPO, "tools", "mv_profile.py"))
        self.assertEqual(call["argv"][4:6], ["list", "--json-arg"])
        self.assertEqual(json.loads(call["request"]), {"limit": 4})
        self.assertEqual(call["mode"], 0o600, "the request file is private")
        self.assertEqual(call["timeout"], vp_mcp.TIMEOUT_PROFILE)
        self.assertFalse(os.path.exists(call["path"]), "the request file is removed")

    def test_select_argv_and_reply_op_equals_tool_name(self):
        selection = {"agent_id": AGENT, "profile_id": "perfil2-qemu", "kind": "vm"}
        runner = ProfileRunner(contract.result_reply("profile_select", selection))
        payload, is_error = self.call("profile_select", selection, runner)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload, contract.result_reply("profile_select", selection))
        self.assertEqual(payload["op"], "profile_select")
        call = runner.calls[0]
        self.assertEqual(call["argv"][4:], ["select", "--json-arg", call["path"]])
        self.assertEqual(json.loads(call["request"]), selection)
        self.assertFalse(os.path.exists(call["path"]))

    def test_typed_refusal_sets_is_error_and_keeps_the_reply(self):
        reply = refusal("profile_select", "PROFILE_NOT_ADMITTED")
        payload, is_error = self.call(
            "profile_select", {"agent_id": AGENT, "profile_id": "ausente", "kind": "vm"},
            ProfileRunner(reply, rc=3))
        self.assertTrue(is_error)
        self.assertEqual(payload, reply)
        self.assertEqual(set(payload["error"]),
                         {"code", "reason", "retry_after", "next_command"})
        self.assertEqual(payload["error"]["reason"],
                         contract.REASONS["PROFILE_NOT_ADMITTED"])
        self.assertIsNone(payload["error"]["retry_after"])
        self.assertIsNone(payload["error"]["next_command"])
        self.assertIsNone(payload["result"])
        self.assertNotIn("Traceback", json.dumps(payload))

    # --- reply validation --------------------------------------------------

    def test_reply_drift_is_refused_statically(self):
        page = {"items": [], "next_cursor": None}
        good = contract.result_reply("profile_list", page)
        selection = {"agent_id": AGENT, "profile_id": "perfil2-qemu", "kind": "vm"}
        drifted = [
            (dict(good, op="profile_select"), 0),
            (dict(good, extra="x"), 0),
            (dict(good, request_id="run-1"), 0),
            (dict(good, evidence={}), 0),
            (dict(good, evidence=[{"digest": "0" * 64}]), 0),
            (dict(good, schema="viewpoint.sdk.slice1.reply/v2"), 0),
            (dict(good, ok=False, result=None, error=refusal("profile_list", "BUSY")), 0),
            (good, 3),
            (contract.result_reply("profile_list", {"items": [], "next_cursor": "bad cursor"}), 0),
            (contract.result_reply("profile_list", {"items": [{"profile_id": "a"}],
                                                    "next_cursor": None}), 0),
            # A selection that is not the tuple the caller asked for is drift too.
            (contract.result_reply("profile_select", dict(selection, profile_id="otro-perfil")), 0),
        ]
        for reply, rc in drifted:
            with self.subTest(reply=reply, rc=rc):
                name = "profile_select" if reply.get("op") == "profile_select" else "profile_list"
                arguments = selection if name == "profile_select" else {"limit": 1}
                payload, is_error = self.call(name, arguments, ProfileRunner(reply, rc=rc))
                self.assertTrue(is_error)
                self.assertEqual(payload, refusal(name, "EXECUTOR_FAILED"))
        # A refusal from the child is forwarded only with its static sentence and
        # only for a code this surface can emit.
        foreign = refusal("profile_list", "BUSY")
        foreign["error"]["reason"] = "child prose"
        for reply in (foreign, refusal("profile_list", "HOLD")):
            with self.subTest(reply=reply):
                payload, is_error = self.call("profile_list", {"limit": 1},
                                              ProfileRunner(reply, rc=3))
                self.assertTrue(is_error)
                self.assertEqual(payload, refusal("profile_list", "EXECUTOR_FAILED"))

    def test_one_reply_line_tolerates_trailing_blanks(self):
        page = {"items": [], "next_cursor": None}
        one = contract.dump(contract.result_reply("profile_list", page))
        for raw in (one + "\n\n", "\n" + one + "\n"):
            with self.subTest(raw=raw):
                payload, is_error = self.call("profile_list", {"limit": 1},
                                              ProfileRunner(raw=raw, rc=0))
                self.assertFalse(is_error, payload)
                self.assertEqual(payload["result"], page)

    def test_chatty_or_empty_stdout_is_not_a_reply(self):
        page = {"items": [], "next_cursor": None}
        one = contract.dump(contract.result_reply("profile_list", page))
        duplicate = one.replace('{"schema"', '{"schema":"x","schema"', 1)
        for raw in ("", "not json", '{"ok": true}', one + "\n" + one, one + "\n{}", duplicate,
                    one.replace('"ok":true', '"ok":NaN', 1)):
            with self.subTest(raw=raw[:24]):
                payload, is_error = self.call("profile_list", {"limit": 1},
                                              ProfileRunner(raw=raw, rc=0))
                self.assertTrue(is_error)
                self.assertEqual(payload, refusal("profile_list", "EXECUTOR_FAILED"))

    def test_maximum_page_is_carried_at_the_boundary(self):
        """A page of 256 records with 128-byte labels fits the reply bound."""
        label = "\U0001f600" * 32
        self.assertEqual(len(label.encode("utf-8")), 128)
        page = {"items": [{"profile_id": "perfil-%03d" % index, "display_name": label,
                           "kind": "vm", "availability": "available"}
                          for index in range(contract.MAX_ITEMS)],
                "next_cursor": None}
        self.assertGreater(contract.page_bytes(page), 65536,
                           "the page is larger than the bound that used to refuse it")
        self.assertLess(contract.page_bytes(page), contract.MAX_REPLY_BYTES)
        payload, is_error = self.call("profile_list", {"limit": contract.MAX_LIMIT},
                                      ProfileRunner(contract.result_reply("profile_list", page)))
        self.assertFalse(is_error, "the maximum admitted page must be carried")
        self.assertEqual(len(payload["result"]["items"]), contract.MAX_ITEMS)

    # --- executor failures -------------------------------------------------

    def test_executor_failures_are_static_typed_refusals(self):
        expected = refusal("profile_list", "EXECUTOR_FAILED")
        for runner in (ProfileRunner(raise_timeout=True), ProfileRunner(raise_os=True)):
            payload, is_error = self.call("profile_list", {"limit": 1}, runner)
            self.assertTrue(is_error)
            self.assertEqual(payload, expected)
            self.assertNotIn("/private/secret", json.dumps(payload))
            self.assertEqual(set(payload["error"]),
                             {"code", "reason", "retry_after", "next_command"})
        # A failing request-file write never names the state directory either.
        secret = os.path.join(self.tmp.name, "xdg", "profile-request-secret.json")
        with mock.patch.object(vp_mcp.PROFILE_ADAPTER.tempfile, "mkstemp",
                               side_effect=OSError("cannot create " + secret)):
            payload, is_error = self.call("profile_list", {"limit": 1}, ProfileRunner())
        self.assertTrue(is_error)
        self.assertEqual(payload, expected)
        self.assertNotIn("profile-request-secret", json.dumps(payload))
        self.assertNotIn(self.tmp.name, json.dumps(payload))

    def test_unexpected_exception_is_a_typed_refusal(self):
        """Nothing escapes to the generic handler with exception text."""
        server = vp_mcp.ViewpointServer(self.session, runner=ProfileRunner(),
                                        sleep=lambda s: None)
        with mock.patch.object(vp_mcp.PROFILE_ADAPTER.Adapter, "_contract_module",
                               side_effect=RuntimeError("internal /private/path")):
            text, is_error = server.dispatch_tool("profile_list", {"limit": 1})
        self.assertTrue(is_error)
        payload = json.loads(text)
        self.assertEqual(payload, refusal("profile_list", "EXECUTOR_FAILED"))
        self.assertNotIn("internal", text)

    # --- malformed input ---------------------------------------------------

    def test_malformed_arguments_are_transport_errors(self):
        for name, arguments in (("profile_list", {"limit": 0}),
                                ("profile_list", {"cursor": None}),
                                ("profile_list", {"cursor": "bad cursor"}),
                                ("profile_list", {"limit": 4, "extra": 1}),
                                ("profile_select", {"agent_id": AGENT, "profile_id": "x"}),
                                ("profile_select", {"agent_id": AGENT, "profile_id": "x",
                                                    "kind": "docker"}),
                                ("profile_select", {"agent_id": "../escape", "profile_id": "x",
                                                    "kind": "vm"})):
            with self.subTest(name=name, arguments=arguments):
                response = self.request(name, arguments)
                self.assertEqual(response["error"]["code"], -32602)
                self.assertIn("published request shape", response["error"]["message"])
                self.assertNotIn("../escape", json.dumps(response))
                self.assertNotIn("arguments", response["error"]["message"])
        # An explicit null is malformed, not an empty request object.
        for name in ("profile_list", "profile_select"):
            with self.subTest(name=name, arguments=None):
                response = self.request(name, None)
                self.assertEqual(response["error"]["code"], -32602)
        # The dispatcher keeps the same decision for direct callers, and the
        # generic handler never stringifies it.
        server = vp_mcp.ViewpointServer(self.session, runner=ProfileRunner(),
                                        sleep=lambda s: None)
        with self.assertRaises(vp_mcp.ProfileParamsError):
            server.dispatch_tool("profile_list", {"cursor": None})

    def test_duplicate_json_keys_are_a_parse_error(self):
        """A duplicate key cannot make the text and the dispatcher disagree."""
        server = vp_mcp.ViewpointServer(self.session, runner=ProfileRunner(),
                                        sleep=lambda s: None)
        line = ('{"jsonrpc":"2.0","id":7,"method":"tools/call","params":'
                '{"name":"profile_list","arguments":{"limit":1},"arguments":{"limit":9}}}')
        response = json.loads(server.handle_line(line))
        self.assertEqual(response["error"]["code"], -32700)
        self.assertIn("parse error", response["error"]["message"])
        ok = ('{"jsonrpc":"2.0","id":7,"method":"tools/list"}')
        self.assertEqual(json.loads(server.handle_line(ok))["id"], 7)
    def test_depth_cap_applies_to_legacy_and_profile_framing(self):
        """The shared depth cap bounds every request; legacy decoding is untouched.

        The cap runs before parsing, so deeply nested input is a parse error for
        either surface, and a legacy call below it keeps its own decoding: the
        duplicate-key control above still passes and only the profile tools are
        decoded strictly.
        """
        server = vp_mcp.ViewpointServer(self.session, runner=ProfileRunner(),
                                        sleep=lambda s: None)
        nested = "[" * 65 + "]" * 65
        deep = '{"jsonrpc":"2.0","id":5,"method":"ping","params":{"x":' + nested + "}}"
        self.assertEqual(json.loads(server.handle_line(deep))["error"]["code"], -32700)
        shallow = '{"jsonrpc":"2.0","id":5,"method":"ping","params":{"x":[[[1]]]}}'
        self.assertEqual(json.loads(server.handle_line(shallow)),
                         {"jsonrpc": "2.0", "id": 5, "result": {}})
        # A profile call meets the same cap before its own shape validation.
        call = ('{"jsonrpc":"2.0","id":6,"method":"tools/call",'
                '"params":{"name":"profile_list","arguments":{"x":' + nested + "}}}")
        self.assertEqual(json.loads(server.handle_line(call))["error"]["code"], -32700)

    # --- discovery ---------------------------------------------------------

    def names(self, server):
        response = server.handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/list",
                                          "params": {}})
        return [tool["name"] for tool in response["result"]["tools"]]

    def test_tools_list_follows_the_transport_and_the_operator_snapshot(self):
        """Discovery advertises only what dispatch could serve.

        The snapshot itself runs end to end through real stdio in
        tests/test_mv_profile_host.py; here its inputs are set independently, so
        any one of them alone hides the surface.
        """
        snapshot = self.snapshot()
        server = self.gated(transport=False, snapshot=snapshot)
        # Only the serve loop samples the transport; a dispatcher built without
        # it has authorized nothing and advertises nothing.
        self.assertEqual(self.profile_names(server), [])
        server.profile_adapter.transport_authorized = True
        self.assertEqual(self.profile_names(server), ["profile_list", "profile_select"])
        # A regular executor file this account cannot read serves no call, so it
        # advertises none -- the shape that used to advertise both and fail both.
        unreadable = self.gated(readable=False, snapshot=snapshot)
        self.assertEqual(self.profile_names(unreadable), [])
        # No verified snapshot, no surface.
        self.assertEqual(self.profile_names(self.gated(snapshot=None)), [])
        # The declarations never change; only what discovery shows does.
        self.assertEqual(sorted(vp_mcp.PROFILE_TOOL_NAMES),
                         ["profile_list", "profile_select"])
        self.assertEqual(len(vp_mcp.TOOLS), len(self.names(self.gated(snapshot=None)))
                         + len(vp_mcp.PROFILE_TOOLS))

    def test_profile_select_is_hidden_without_a_qualified_tuple_for_the_caller(self):
        """The tuple, not the record, decides the advertisement of `select`."""
        qualified = self.gated(snapshot=self.snapshot())
        self.assertEqual(self.profile_names(qualified), ["profile_list", "profile_select"])
        # The sole adapter is not qualified: listing still works, selection is
        # exactly what the operator withheld.
        unqualified = self.gated(snapshot=self.snapshot(qualified=False))
        self.assertEqual(self.profile_names(unqualified), ["profile_list"])
        # The sole agent acts for a different UID: this caller holds no tuple.
        foreign = self.gated(snapshot=self.snapshot(agent_uid=CALLER_UID + 1))
        self.assertEqual(self.profile_names(foreign), ["profile_list"])
        # Three ids that disagree are not an authenticated caller at all.
        split = self.gated(snapshot=self.snapshot(), uid=None)
        split.profile_adapter.verified_snapshot = mock.Mock(return_value=self.snapshot())
        self.assertEqual(self.profile_names(split), [])
        text, is_error = split.dispatch_tool("profile_list", {})
        self.assertTrue(is_error)
        self.assertEqual(json.loads(text), contract.refusal_reply("profile_list", "FORBIDDEN"))
        split.profile_adapter.verified_snapshot.assert_not_called()

    def test_dispatch_refuses_with_the_code_that_hid_the_declaration(self):
        """A hidden operation answers with a typed refusal, not a missing tool."""
        for server, op, code in (
                (self.gated(transport=False, snapshot=self.snapshot()), "profile_list",
                 "FORBIDDEN"),
                (self.gated(readable=False, snapshot=self.snapshot()), "profile_select",
                 "EXECUTOR_FAILED"),
                (self.gated(snapshot=None), "profile_list", "FORBIDDEN"),
                (self.gated(snapshot=self.snapshot(qualified=False)), "profile_select",
                 "UNSUPPORTED_CAPABILITY"),
                (self.gated(snapshot=self.snapshot(agent_uid=CALLER_UID + 1)),
                 "profile_select", "FORBIDDEN")):
            with self.subTest(op=op, code=code):
                arguments = ({"limit": 1} if op == "profile_list"
                             else {"agent_id": AGENT, "profile_id": "perfil-fixture",
                                   "kind": "vm"})
                text, is_error = server.dispatch_tool(op, arguments)
                self.assertTrue(is_error)
                self.assertEqual(json.loads(text), contract.refusal_reply(op, code))

    def test_a_hidden_select_answers_the_deployment_gate_before_the_tuple(self):
        """An unauthorized transport or an unreadable executor decides first.

        `select` names the code the CLI would return for the requested tuple
        only where the deployment could have served the call at all. The profile
        here is absent from the pinned snapshot, so a boundary that reached the
        tuple rule anyway would answer PROFILE_NOT_ADMITTED: it would tell a
        caller it never authorized that its agent row is bound to this uid and
        that the profile is not in the operator record. Both terms of the gate
        are asserted with that same request, so dropping either one moves this
        answer.
        """
        missing = {"agent_id": AGENT, "profile_id": "fixture-absent", "kind": "vm"}
        for gate, code in (({"transport": False}, "FORBIDDEN"),
                           ({"readable": False}, "EXECUTOR_FAILED")):
            with self.subTest(code=code):
                server = self.gated(snapshot=self.snapshot(), **gate)
                text, is_error = server.dispatch_tool("profile_select", missing)
                self.assertTrue(is_error)
                self.assertEqual(json.loads(text),
                                 contract.refusal_reply("profile_select", code))

    def test_a_hidden_select_names_the_tuple_code_the_cli_would_return(self):
        """Discovery is caller-wide; a direct call names one tuple.

        With a pinned snapshot whose only adapter is unqualified, `select` is
        hidden for every tuple this caller holds. The CLI still evaluates the
        requested tuple and answers PROFILE_NOT_ADMITTED for a missing profile,
        so the MCP boundary must answer with that code rather than with the
        capability answer that hid the declaration.
        """
        server = self.gated(snapshot=self.snapshot(qualified=False))
        for arguments, code in (
                ({"agent_id": AGENT, "profile_id": "fixture-absent", "kind": "vm"},
                 "PROFILE_NOT_ADMITTED"),
                ({"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm"},
                 "UNSUPPORTED_CAPABILITY"),
                ({"agent_id": "harness-absent", "profile_id": "perfil-fixture",
                  "kind": "vm"}, "FORBIDDEN")):
            with self.subTest(profile=arguments["profile_id"], code=code):
                text, is_error = server.dispatch_tool("profile_select", arguments)
                self.assertTrue(is_error)
                self.assertEqual(json.loads(text),
                                 contract.refusal_reply("profile_select", code))

    def test_one_hidden_select_decides_from_one_verified_view(self):
        """A snapshot replaced mid-call cannot answer the same call twice.

        The tuple answer is read only where the deployment could serve the call,
        so a boundary that verifies once per decision makes a second reading
        here. The two records are made to disagree about the caller on purpose:
        the first grants it an agent row, the second does not, so a second read
        answers `FORBIDDEN` where the first record gives `PROFILE_NOT_ADMITTED`
        for this missing profile. One read is asserted as well, so the answer
        cannot be the first record by luck.
        """
        server = self.gated(snapshot=self.snapshot(qualified=False))
        adapter = server.profile_adapter
        records = [self.snapshot(qualified=False),
                   self.snapshot(qualified=False, agent_uid=CALLER_UID + 1)]
        reads, gates = [], []

        def snapshot():
            reads.append(len(reads))
            return records[min(len(reads) - 1, len(records) - 1)]

        def readable():
            gates.append(len(gates))
            return True

        adapter.verified_snapshot = snapshot
        adapter.executor_readable = readable
        text, is_error = server.dispatch_tool("profile_select",
                                              {"agent_id": AGENT,
                                               "profile_id": "fixture-absent",
                                               "kind": "vm"})
        self.assertTrue(is_error)
        self.assertEqual(len(reads), 1)
        # The gate is part of the same reading: read once, before the evidence.
        self.assertEqual(len(gates), 1)
        self.assertEqual(json.loads(text),
                         contract.refusal_reply("profile_select",
                                                "PROFILE_NOT_ADMITTED"))
        # Nothing this call read survives it: the next listing samples again,
        # and once the snapshot is withdrawn the surface is gone. A view left
        # bound to the adapter would keep advertising the withdrawn record.
        adapter.verified_snapshot = lambda: None
        self.assertEqual(self.profile_names(server), [])
        self.assert_no_view_bound(adapter)

    def test_a_call_reads_the_deployment_gate_once_before_any_evidence(self):
        """An unauthorized transport or unreadable executor reads no snapshot.

        The gate answers first and it answers once: sampling the view before it
        would verify the store for a call this deployment cannot start, and
        reading it twice would let one call answer with two deployment codes.
        """
        for gate, names, opened_count, snapshot_count, code in (
                ({"transport": False}, [], 0, 0, "FORBIDDEN"),
                ({"readable": False}, [], 1, 0, "EXECUTOR_FAILED"),
                ({"transport": True, "readable": True},
                 ["profile_list", "profile_select"], 1, 1, None)):
            with self.subTest(gate=gate):
                server = self.gated(snapshot=self.snapshot(), **gate)
                adapter = server.profile_adapter
                opened, verified = [], []
                adapter.executor_readable = (
                    lambda: opened.append(1) or gate.get("readable", True))
                adapter.verified_snapshot = (
                    lambda: verified.append(1) or self.snapshot())
                listing = server.handle_request({"jsonrpc": "2.0", "id": 4,
                                                 "method": "tools/list", "params": {}})
                self.assertEqual([tool["name"] for tool in listing["result"]["tools"]
                                  if tool["name"] in vp_mcp.PROFILE_TOOL_NAMES], names)
                self.assertEqual((len(opened), len(verified)),
                                 (opened_count, snapshot_count))
                text, is_error = server.dispatch_tool("profile_list", {"limit": 1})
                self.assertTrue(is_error)
                # The granted row reaches the executor, whose null line is the
                # static executor refusal: the served path is asserted here and
                # not only the isError flag.
                self.assertEqual(json.loads(text),
                                 contract.refusal_reply("profile_list",
                                                        code or "EXECUTOR_FAILED"))

    def test_a_served_select_reaches_the_executor_through_the_gate(self):
        """The real gate serves a select the executor then answers.

        Every other served `profile_select` in this file runs behind a replaced
        `surface`, so the join between the gate's own grant and the executor's
        reply is asserted here: the deployment record that advertises the
        operation is the one that lets the call reach the child, and the tuple
        the child returns is the tuple the caller asked for.
        """
        selection = {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm"}
        runner = ProfileRunner(contract.result_reply("profile_select", selection))
        server = self.gated(snapshot=self.snapshot(), runner=runner)
        self.assertEqual(self.profile_names(server), ["profile_list", "profile_select"])
        text, is_error = server.dispatch_tool("profile_select", selection)
        self.assertFalse(is_error, text)
        self.assertEqual(json.loads(text),
                         contract.result_reply("profile_select", selection))
        self.assertEqual(json.loads(runner.calls[0]["request"]), selection)

    def test_two_calls_sample_their_own_record(self):
        """One view belongs to one call, even when two calls overlap.

        The adapter keeps no per-call state: the view is created inside `call`
        and travels as an argument. Thread "a" is suspended at its tuple
        decision -- after its own discovery read has happened -- while thread
        "b" reaches its tuple decision against a record that disagrees about the caller.
        A view bound to the adapter rather than to the call is therefore
        rewritten inside that window, and the code "a" then publishes is "b"'s:
        a different refusal code.
        """
        server = self.gated(snapshot=self.snapshot(qualified=False))
        adapter = server.profile_adapter
        local = threading.local()
        reads = []
        parked_a = threading.Event()
        parked_b = threading.Event()
        decided_a = threading.Event()
        # Thread "b" reads a record that does not carry the caller's uid, so the
        # same missing profile is `FORBIDDEN` there and `PROFILE_NOT_ADMITTED`
        # on thread "a".
        expected = {"a": "PROFILE_NOT_ADMITTED", "b": "FORBIDDEN"}

        def snapshot():
            if not getattr(local, "sampled", False):
                name = threading.current_thread().name
                local.sampled = True
                local.record = self.snapshot(
                    qualified=False,
                    agent_uid=None if name == "a" else CALLER_UID + 1)
                reads.append(name)
            return local.record

        adapter.verified_snapshot = snapshot
        results = {}
        real_request_code = type(adapter)._request_code

        def paused_request_code(this, shared_contract, request, view):
            if threading.current_thread().name == "a":
                parked_a.set()
                try:
                    self.assertTrue(parked_b.wait(30), "b never reached its tuple decision")
                    return real_request_code(this, shared_contract, request, view)
                finally:
                    decided_a.set()
            parked_b.set()
            self.assertTrue(decided_a.wait(30), "a never made its tuple decision")
            return real_request_code(this, shared_contract, request, view)

        def dispatch():
            name = threading.current_thread().name
            results[name] = server.dispatch_tool(
                "profile_select", {"agent_id": AGENT, "profile_id": "fixture-absent",
                                   "kind": "vm"})

        thread_a = threading.Thread(target=dispatch, name="a")
        thread_b = threading.Thread(target=dispatch, name="b")
        with mock.patch.object(type(adapter), "_request_code", paused_request_code):
            thread_a.start()
            try:
                self.assertTrue(parked_a.wait(30), "a never reached its tuple decision")
                thread_b.start()
                thread_b.join(30)
                thread_a.join(30)
            finally:
                parked_b.set()
                decided_a.set()
                thread_a.join(30)
                if thread_b.ident is not None:
                    thread_b.join(30)
        self.assertFalse(thread_a.is_alive() or thread_b.is_alive())
        self.assertEqual(reads, ["a", "b"])
        self.assertEqual(sorted(results), ["a", "b"])
        # No binding outlives a call, so nothing can be inherited by the next.
        for name, code in expected.items():
            with self.subTest(thread=name):
                text, is_error = results[name]
                self.assertTrue(is_error)
                self.assertEqual(json.loads(text), contract.refusal_reply("profile_select", code))
        self.assert_no_view_bound(adapter)
        # Discovery after both calls is a fresh reading, not a cached answer.
        self.assertEqual(self.profile_names(server), ["profile_list"])
        self.assertIn("MainThread", reads)

    def test_a_listing_during_a_call_samples_its_own_record(self):
        server = self.gated()
        adapter = server.profile_adapter
        caller = threading.current_thread()
        adapter.verified_snapshot = lambda: self.snapshot(
            qualified=threading.current_thread() is caller)
        real_request_code = type(adapter)._request_code
        parked = threading.Event()
        proceed = threading.Event()
        results = []

        def paused_request_code(this, shared_contract, request, view):
            parked.set()
            self.assertTrue(proceed.wait(30), "discovery never released the call")
            return real_request_code(this, shared_contract, request, view)

        def dispatch():
            results.append(server.dispatch_tool(
                "profile_select", {"agent_id": AGENT, "profile_id": "fixture-absent", "kind": "vm"}))

        thread = threading.Thread(target=dispatch)
        with mock.patch.object(type(adapter), "_request_code", paused_request_code):
            thread.start()
            try:
                self.assertTrue(parked.wait(30), "the call never reached its tuple decision")
                self.assertEqual(self.profile_names(server), ["profile_list", "profile_select"])
                self.assert_no_view_bound(adapter)
            finally:
                proceed.set()
                thread.join(30)
        self.assertFalse(thread.is_alive())
        [(text, is_error)] = results
        self.assertTrue(is_error)
        self.assertEqual(json.loads(text),
                         contract.refusal_reply("profile_select", "PROFILE_NOT_ADMITTED"))

    def test_negative_control_the_two_snapshots_answer_the_same_tuple_differently(self):
        """The one-view test discriminates only while its two records disagree.

        Read outside the boundary, the same two records answer the same tuple
        with different codes. A fixture whose second record matched the first
        would make that test pass with a second reading in place, so the
        discriminating power is asserted here rather than assumed there.
        """
        server = self.gated(snapshot=self.snapshot(qualified=False))
        adapter = server.profile_adapter
        records = [self.snapshot(qualified=False),
                   self.snapshot(qualified=False, agent_uid=CALLER_UID + 1)]
        adapter.verified_snapshot = lambda: records.pop(0)
        missing = {"agent_id": AGENT, "profile_id": "fixture-absent", "kind": "vm"}
        codes = []
        for _ in range(2):
            snapshot, uid = adapter.verified_view().value()
            codes.append(contract.selection_code(*snapshot, missing, uid))
        self.assertEqual(codes, ["PROFILE_NOT_ADMITTED", "FORBIDDEN"])

    def test_negative_control_dropping_the_tuple_evaluation_returns_the_caller_code(self):
        """One variable: `_request_code` answers nothing, as the shortcut did.

        The same hidden snapshot and the same request are measured in both
        halves. Without the tuple evaluation the boundary answers with the code
        that hid the declaration, which is the answer the CLI does not give.
        """
        server = self.gated(snapshot=self.snapshot(qualified=False))
        missing = {"agent_id": AGENT, "profile_id": "fixture-absent", "kind": "vm"}
        self.assertEqual(json.loads(server.dispatch_tool("profile_select", missing)[0]),
                         contract.refusal_reply("profile_select", "PROFILE_NOT_ADMITTED"))
        server.profile_adapter._request_code = lambda *args: None
        self.assertEqual(json.loads(server.dispatch_tool("profile_select", missing)[0]),
                         contract.refusal_reply("profile_select", "UNSUPPORTED_CAPABILITY"))

    def test_negative_control_without_the_shared_module_no_shape_is_published(self):
        """One variable: the shared protocol module is absent.

        The shape rules travel with that module, so a deployment that lacks it
        has none to apply and answers the static executor refusal. With it, the
        same malformed call is the transport error the adapter would return.
        """
        with mock.patch.object(vp_mcp, "PROFILE_SURFACE", vp_mcp._UnavailableSurface):
            server = vp_mcp.ViewpointServer(self.session, runner=ProfileRunner(),
                                            sleep=lambda s: None)
            with self.assertRaises(vp_mcp.ProfileParamsError):
                server.dispatch_tool("profile_select", {})
            server.profile_adapter._shared = lambda: None
            text, is_error = server.dispatch_tool("profile_select", {})
            self.assertTrue(is_error)
            self.assertEqual(json.loads(text),
                             contract.refusal_reply("profile_select", "EXECUTOR_FAILED"))

    def test_a_server_without_the_adapter_keeps_its_legacy_tools(self):
        """A missing adapter costs the profile surface, never the server."""
        with mock.patch.object(vp_mcp, "PROFILE_SURFACE", vp_mcp._UnavailableSurface):
            server = vp_mcp.ViewpointServer(self.session, runner=ProfileRunner(),
                                            sleep=lambda s: None)
            listed = self.names(server)
            self.assertIn("vp_identity_list", listed)
            self.assertEqual(self.profile_names(server), [])
            self.assertEqual(server.handle_request({"jsonrpc": "2.0", "id": 9,
                                                    "method": "ping"}),
                             {"jsonrpc": "2.0", "id": 9, "result": {}})
            text, is_error = server.dispatch_tool("profile_list", {"limit": 1})
            self.assertTrue(is_error)
            self.assertEqual(json.loads(text),
                             contract.refusal_reply("profile_list", "EXECUTOR_FAILED"))
            text, is_error = server.dispatch_tool("profile_select",
                                                  {"agent_id": AGENT, "profile_id": "x",
                                                   "kind": "vm"})
            self.assertTrue(is_error)
            self.assertEqual(json.loads(text),
                             contract.refusal_reply("profile_select", "EXECUTOR_FAILED"))

    def test_a_deployment_without_the_adapter_module_starts_over_real_stdio(self):
        """The real entry point, started from a tree that ships no adapter.

        The module is loaded by path at import time, so a deployment that omits
        it used to abort the server before its first request. The profile
        surface is optional; the legacy tools are not.
        """
        with tempfile.TemporaryDirectory() as scratch:
            session = make_session(scratch)
            server = os.path.join(scratch, "vp_mcp.py")
            with open(os.path.abspath(vp_mcp.__file__), encoding="utf-8") as source, \
                    open(server, "w", encoding="utf-8") as target:
                target.write(source.read())
            path = os.path.join(scratch, "session.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(session, handle)
            requests = (
                {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "profile_list", "arguments": {"limit": 1}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                 "params": {"name": "profile_select",
                            "arguments": {"agent_id": AGENT, "profile_id": "x",
                                          "kind": "vm"}}},
            )
            run = subprocess.run(
                [sys.executable, "-IB", server],
                input="".join(json.dumps(request) + "\n" for request in requests),
                env=dict(os.environ, VP_MCP_SESSION=path),
                capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, "")
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual(replies[0], {"jsonrpc": "2.0", "id": 1, "result": {}})
        names = [tool["name"] for tool in replies[1]["result"]["tools"]]
        self.assertIn("vp_identity_list", names)
        self.assertEqual([name for name in names if name in vp_mcp.PROFILE_TOOL_NAMES], [])
        for reply, op in zip(replies[2:], ("profile_list", "profile_select")):
            self.assertTrue(reply["result"]["isError"])
            self.assertEqual(json.loads(reply["result"]["content"][0]["text"]),
                             contract.refusal_reply(op, "EXECUTOR_FAILED"))

    def test_a_deployment_with_a_broken_adapter_keeps_the_legacy_surface(self):
        """An adapter that cannot serve costs the surface, never the server.

        The module executes at import time on the start-up path and the loader
        then reads eight exports and bounds from it, so a module that raises is a
        start-up failure unless execution and the export check share one guard.
        A module that raises while it initializes, one that raises while an
        export is looked up, and one that is complete except for a single
        required export are the same deployment failure: the legacy tools keep
        serving, the profile tools stay hidden, and nothing reaches stderr. Each
        required export is dropped alone, so only the name the check is dropping
        explains the answer. The same holds for a declaration `tools/list` could
        not carry, which is registered at import and rendered on every listing.
        Both profile operations are called directly afterwards, so a surface that
        kept the listing and raised on the other operation is not mistaken for a
        deployment that hides both.
        """
        self.assertEqual(vp_mcp.PROFILE_ADAPTER_EXPORTS, EXPECTED_EXPORTS)
        variants = {
            "syntax": "def broken(:\n",
            "runtime": "raise RuntimeError('adapter initialization failed')\n",
            "incomplete": "PROFILE_TOOLS = {}\n",
            "raising_export": "def __getattr__(name):\n"
                              "    raise RuntimeError('export lookup failed: ' + name)\n",
        }
        # The names are the ones pinned above, not the module's own tuple: a
        # name removed from the server's tuple still loses its variant here.
        for export in EXPECTED_EXPORTS + PROFILE_VALUE_EXPORTS:
            variants["missing_" + export] = adapter_without(export)
        # A registered declaration is rendered by every `tools/list`, so an
        # entry that is not a closed declaration -- or a declaration set that is
        # not exactly the published names -- is a module this server cannot
        # serve from, never a `tools/list` that raises or a second contract for
        # a tool the server dispatches.
        shipped = vp_mcp.PROFILE_TOOLS
        for name, declarations in (
                ("declaration_null", {"profile_list": None}),
                ("declaration_named_set_with_null", dict(shipped, profile_list=None)),
                ("declaration_unnamed", {"profile_list": {"inputSchema": {}}}),
                ("declaration_named_set_unnamed",
                 dict(shipped, profile_list={"inputSchema": {}})),
                ("declaration_open_schema",
                 {"profile_list": {"name": "profile_list", "inputSchema": "object"}}),
                ("declaration_named_set_open_schema",
                 dict(shipped, profile_list={"name": "profile_list",
                                             "inputSchema": "object"})),
                ("declaration_named_set_other_name",
                 dict(shipped, profile_list=dict(shipped["profile_list"],
                                                 name="profile_select"))),
                ("declaration_only_list", {"profile_list": shipped["profile_list"]}),
                ("declaration_only_select", {"profile_select": shipped["profile_select"]}),
                ("declaration_foreign_name", dict(shipped, vp_identity_delete={
                    "name": "vp_identity_delete", "inputSchema": {"type": "object"}})),
                ("declaration_unserialisable", dict(shipped, profile_list=dict(
                    shipped["profile_list"], note={1, 2})))):
            variants[name] = adapter_with_declarations(declarations)
        requests = (
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "profile_list", "arguments": {"limit": 1}}},
            # Both profile operations, called directly: a surface that answered
            # one of them and refused the other by raising would still satisfy a
            # fixture that only dispatched the listing.
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "profile_select",
                        "arguments": {"agent_id": AGENT, "profile_id": "fixture-absent",
                                      "kind": "vm"}}},
        )
        for name, source in variants.items():
            with self.subTest(adapter=name), tempfile.TemporaryDirectory() as scratch:
                session = make_session(scratch)
                server = os.path.join(scratch, "vp_mcp.py")
                with open(os.path.abspath(vp_mcp.__file__), encoding="utf-8") as origin, \
                        open(server, "w", encoding="utf-8") as target:
                    target.write(origin.read())
                with open(os.path.join(scratch, "vp_profile.py"), "w",
                          encoding="utf-8") as adapter:
                    adapter.write(source)
                path = os.path.join(scratch, "session.json")
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(session, handle)
                run = subprocess.run(
                    [sys.executable, "-IB", server],
                    input="".join(json.dumps(request) + "\n" for request in requests),
                    env=dict(os.environ, VP_MCP_SESSION=path),
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stderr, "")
                replies = [json.loads(line) for line in run.stdout.splitlines()]
                self.assertEqual(replies[0], {"jsonrpc": "2.0", "id": 1, "result": {}})
                names = [tool["name"] for tool in replies[1]["result"]["tools"]]
                self.assertIn("vp_identity_list", names)
                self.assertEqual([item for item in names
                                  if item in vp_mcp.PROFILE_TOOL_NAMES], [])
                self.assertTrue(replies[2]["result"]["isError"])
                self.assertEqual(json.loads(replies[2]["result"]["content"][0]["text"]),
                                 contract.refusal_reply("profile_list", "EXECUTOR_FAILED"))
                self.assertTrue(replies[3]["result"]["isError"])
                self.assertEqual(json.loads(replies[3]["result"]["content"][0]["text"]),
                                 contract.refusal_reply("profile_select", "EXECUTOR_FAILED"))

    def test_a_deployment_without_the_adapter_still_applies_the_request_shape(self):
        """Malformed input stays a transport error without an adapter.

        The declarations travel with the adapter module, but the request rules
        are the shared protocol module's. A deployment whose adapter is broken
        and whose shared module is installed answers a malformed call the way
        the adapter would -- -32602 -- and a well-formed one with the typed
        executor refusal, so losing the adapter does not change what a caller is
        told about its own request.
        """
        with tempfile.TemporaryDirectory() as scratch:
            root = os.path.join(scratch, "hackathon", "mcp", "vp_mcp")
            os.makedirs(root)
            server = os.path.join(root, "vp_mcp.py")
            with open(os.path.abspath(vp_mcp.__file__), encoding="utf-8") as origin, \
                    open(server, "w", encoding="utf-8") as target:
                target.write(origin.read())
            with open(os.path.join(root, "vp_profile.py"), "w",
                      encoding="utf-8") as adapter:
                adapter.write("raise RuntimeError('adapter initialization failed')\n")
            tools = os.path.join(scratch, "tools")
            os.makedirs(tools)
            with open(os.path.join(REPO, "tools", "mv_profile_contract.py"), "rb") as origin, \
                    open(os.path.join(tools, "mv_profile_contract.py"), "wb") as target:
                target.write(origin.read())
            path = os.path.join(scratch, "session.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(make_session(scratch), handle)
            requests = (
                {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "profile_select", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "profile_list", "arguments": {"limit": 1}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                 "params": {"name": "profile_list", "arguments": {"limit": 0}}},
            )
            run = subprocess.run(
                [sys.executable, "-IB", server],
                input="".join(json.dumps(request) + "\n" for request in requests),
                env=dict(os.environ, VP_MCP_SESSION=path),
                capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, "")
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual(replies[0], {"jsonrpc": "2.0", "id": 1, "result": {}})
        for reply in replies[1::2]:
            self.assertEqual(reply["error"]["code"], -32602)
        self.assertTrue(replies[2]["result"]["isError"])
        self.assertEqual(json.loads(replies[2]["result"]["content"][0]["text"]),
                         contract.refusal_reply("profile_list", "EXECUTOR_FAILED"))

    def test_dispatch_hands_the_executor_the_verified_locators(self):
        """The store the gate checked is the store the child reads.

        The executor is spawned with the adapter's own mapping, so a difference
        between it and the process environment cannot make discovery and the
        call disagree.
        """
        seen = {}

        def fake(argv, timeout, environ=None):
            seen["environ"] = dict(environ or {})
            return 3, contract.dump(contract.refusal_reply("profile_list", "FORBIDDEN")), ""

        locators = {"SRF_IDENTITY_STORE_ROOT": "/gate-store", "MV_MW_HOME": "/gate-home"}
        with mock.patch.object(vp_mcp.PROFILE_ADAPTER, "capture", fake):
            adapter = vp_mcp.PROFILE_ADAPTER.Adapter(self.session, environ=locators)
            adapter.transport_authorized = True
            # The grant the serve loop would have established for this caller.
            adapter.surface = lambda view=None: (frozenset({"profile_list"}),
                                                 {"profile_list": "FORBIDDEN",
                                                  "profile_select": "FORBIDDEN"})
            with mock.patch.dict(os.environ, {"SRF_IDENTITY_STORE_ROOT": "/process-store",
                                              "MV_MW_HOME": "/process-home"}):
                adapter.call("list", {"limit": 1})
        self.assertEqual(seen["environ"], locators)

    def test_stdio_authorization_declines_closed_descriptors(self):
        """A closed standard descriptor declines the surface instead of crashing."""
        authorize = vp_mcp.PROFILE_ADAPTER.stdio_authorized
        with mock.patch.object(sys, "stdin", None):
            self.assertFalse(authorize())
        with mock.patch.object(sys, "stdout", None):
            self.assertFalse(authorize())

    def test_stdio_authorization_requires_the_callers_anonymous_pipes(self):
        """Regular files are not the anonymous pipes the caller created."""
        path = os.path.join(self.tmp.name, "transport.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("x")
        with open(path, "r+", encoding="utf-8") as reader, \
                open(path, "r+", encoding="utf-8") as writer:
            with mock.patch.object(sys, "stdin", reader), mock.patch.object(sys, "stdout", writer):
                self.assertFalse(vp_mcp.PROFILE_ADAPTER.stdio_authorized())

    def test_capture_kills_the_executor_process_group(self):
        """A descendant that inherits the reply pipe dies with the executor."""
        script = os.path.join(self.tmp.name, "forking.py")
        pidfile = os.path.join(self.tmp.name, "grandchild.pid")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("import os, sys, time\n"
                         "if os.fork() == 0:\n"
                         "    open(%r, 'w').write(str(os.getpid()))\n"
                         "    time.sleep(30)\n"
                         "    os._exit(0)\n"
                         "time.sleep(0.2)\n" % pidfile)
        capture = vp_mcp.PROFILE_ADAPTER.capture
        with self.assertRaises(TimeoutError):
            capture([sys.executable, script], 1.0)
        with open(pidfile, encoding="utf-8") as handle:
            grandchild = int(handle.read())
        alive = True
        for _ in range(100):
            try:
                with open("/proc/%d/stat" % grandchild, encoding="utf-8") as handle:
                    state = handle.read().rsplit(")", 1)[1].split()[0]
            except OSError:
                alive = False
                break
            if state in ("Z", "X"):
                alive = False
                break
            time.sleep(0.05)
        self.assertFalse(alive, "the executor's descendant outlived the call")

    def test_capture_stops_at_the_deadline_while_output_keeps_arriving(self):
        """A child that drips output past the deadline is stopped, not drained."""
        script = os.path.join(self.tmp.name, "drip.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("import os, time\n"
                         "for _ in range(60):\n"
                         "    os.write(1, b'x')\n"
                         "    time.sleep(0.1)\n")
        started = time.monotonic()
        with self.assertRaises(TimeoutError):
            vp_mcp.PROFILE_ADAPTER.capture([sys.executable, script], 0.6)
        self.assertLess(time.monotonic() - started, 5.0)

    def test_capture_signals_the_group_before_reaping_the_leader(self):
        """The numeric PGID is only safe while its leader is unreaped.

        `kill_group` after `wait()` names a group whose leader is already gone,
        and the number may belong to a stranger by then. The probe asks the
        kernel whether the child is still waitable at the moment the signal is
        requested; WNOWAIT leaves it unreaped, so the answer is not the probe's
        own doing.
        """
        surface = vp_mcp.PROFILE_ADAPTER
        real_killpg = os.killpg
        observed = []

        def probe(pid, signum):
            try:
                os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
                observed.append(True)
            except ChildProcessError:
                observed.append(False)
            return real_killpg(pid, signum)

        with mock.patch.object(surface.os, "killpg", probe):
            rc, out, _ = surface.capture([sys.executable, "-I", "-B", "-c",
                                          "print('ok')"], 10.0)
        self.assertEqual((rc, out), (0, "ok\n"))
        self.assertEqual(observed, [True],
                         "the executor's group was signalled after its leader was reaped")

    def test_negative_control_the_previous_ordering_is_detected_by_the_probe(self):
        """One variable: reap before signalling, which is what the old code did.

        The same probe applied to that ordering reports the leader as already
        reaped, so the assertion above cannot pass vacuously.
        """
        observed = []
        with subprocess.Popen([sys.executable, "-I", "-B", "-c", "print('ok')"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=True) as process:
            process.communicate()
            process.wait()
            try:
                os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
                observed.append(True)
            except ChildProcessError:
                observed.append(False)
        self.assertEqual(observed, [False])

    def test_capture_honors_an_executor_that_closes_its_streams_before_exiting(self):
        """EOF is not an exit: the group signal must not replace the status.

        The executor writes its reply, closes both pipes and finishes a moment
        later. Signalling its group the instant the streams end records the
        SIGKILL instead of the executor's own exit status, so a valid page
        becomes EXECUTOR_FAILED. This child is the same in both tests; only the
        ordering differs.
        """
        script = os.path.join(self.tmp.name, "eof-first.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("import os, time\n"
                         "os.write(1, b'ok\\n')\n"
                         "os.close(1)\n"
                         "os.close(2)\n"
                         "time.sleep(0.4)\n")
        self.assertEqual(vp_mcp.PROFILE_ADAPTER.capture([sys.executable, script], 10.0),
                         (0, "ok\n", ""))

    def test_capture_keeps_a_reply_from_an_executor_that_finishes_late(self):
        """The wait after EOF is the call's deadline, not the post-signal grace.

        Same child shape as the test above, slower to exit than the grace a
        killed child is given to become waitable. The executor is still inside
        the budget it was handed, so its page must survive: bounding that wait by
        the grace kills it at five seconds and reports EXECUTOR_FAILED with most
        of the deadline unspent.
        """
        script = os.path.join(self.tmp.name, "eof-late.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("import os, time\n"
                         "os.write(1, b'ok\\n')\n"
                         "os.close(1)\n"
                         "os.close(2)\n"
                         "time.sleep(6.0)\n")
        self.assertEqual(vp_mcp.PROFILE_ADAPTER.capture([sys.executable, script], 10.0),
                         (0, "ok\n", ""))

    def test_capture_reports_the_deadline_for_an_executor_that_never_exits(self):
        """Ignoring the post-EOF answer publishes the SIGKILL as an exit status.

        The child writes its page and then outlives a deadline it was given, so
        the call has no exit of its own to report. Reading the cleanup's status
        instead would publish `-9` from a call that timed out.
        """
        script = os.path.join(self.tmp.name, "eof-never.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("import os, time\n"
                         "os.write(1, b'ok\\n')\n"
                         "os.close(1)\n"
                         "os.close(2)\n"
                         "time.sleep(5.0)\n")
        started = time.monotonic()
        with self.assertRaises(TimeoutError):
            vp_mcp.PROFILE_ADAPTER.capture([sys.executable, script], 0.3)
        self.assertLess(time.monotonic() - started, 1.5)

    def test_capture_never_enters_the_unbounded_context_exit(self):
        """A leader the grace cannot reap must not decide when the call ends.

        The fixture is the process boundary itself, so the case is
        deterministic instead of waiting for a real child the signal cannot
        reap: the bounded wait raises `TimeoutExpired`, and the process object's
        context exit records the unbounded wait it would perform. A `capture`
        that returned through that exit would append to `exits`, and the two
        pipes would be left to it as well.
        """
        surface = vp_mcp.PROFILE_SURFACE
        exits = []
        waits = []
        signals = []
        streams = []

        class Pipe:
            """One end of a real pipe, already at EOF, that records its close."""

            def __init__(self):
                self.descriptor, writer = os.pipe()
                os.close(writer)
                self.closed = False
                streams.append(self)

            def fileno(self):
                return self.descriptor

            def close(self):
                if not self.closed:
                    self.closed = True
                    os.close(self.descriptor)

        class Process:
            """A child whose post-signal reap outlives the grace every time."""

            pid = 900001

            def __init__(self):
                self.stdout, self.stderr = Pipe(), Pipe()
                self.returncode = None

            def poll(self):
                return None

            def kill(self):
                pass

            def wait(self, timeout=None):
                waits.append(timeout)
                raise subprocess.TimeoutExpired("executor", timeout)

            def __enter__(self):
                return self

            def __exit__(self, *exception):
                exits.append(exception)
                return False

        process = Process()
        with mock.patch.object(surface.subprocess, "Popen", lambda *a, **k: process), \
                mock.patch.object(surface, "wait_unreaped", lambda pid, bound: True), \
                mock.patch.object(surface, "kill_group", signals.append):
            started = time.monotonic()
            self.assertEqual(surface.capture([sys.executable, "-c", "pass"], 30.0),
                             (None, "", ""))
            elapsed = time.monotonic() - started
        self.assertEqual(exits, [],
                         "the call returned through the exit that waits unbounded")
        self.assertEqual(signals, [Process.pid])
        self.assertEqual(waits, [surface.CLOSE_GRACE])
        self.assertGreater(waits[0], 0)
        self.assertLessEqual(waits[0], 5.0, "the process wait can exceed the reap grace")
        self.assertLess(elapsed, 1.0, "the call waited on the reap it could not bound")
        self.assertEqual([stream.closed for stream in streams], [True, True])

    def test_capture_discards_child_diagnostics_that_name_a_locator(self):
        rc, output, diagnostics = vp_mcp.PROFILE_ADAPTER.capture(
            [sys.executable, "-I", "-B", "-c",
             "import sys; print('reply'); print('/synthetic/private-store', file=sys.stderr)"],
            10.0)
        self.assertEqual((rc, output, diagnostics), (0, "reply\n", ""))

    def test_wait_unreaped_answers_none_for_an_exit_another_reaper_took(self):
        """A status this process did not observe is not one it may publish.

        The child is reaped outside the adapter, as a signal handler or another
        thread calling `waitpid(-1)` would. Nothing is left to reserve, so the
        predicate must not answer True: the caller would signal a group its pid
        no longer leads and read the fabricated status `Popen.poll` reports for
        a pid it cannot wait on.
        """
        process = subprocess.Popen([sys.executable, "-I", "-B", "-c",
                                    "raise SystemExit(9)"])
        self.assertEqual(process.wait(), 9, "the child is reaped outside the adapter")
        self.assertIsNone(vp_mcp.PROFILE_SURFACE.wait_unreaped(process.pid,
                                                               time.monotonic() + 1.0))

    def test_capture_fails_closed_when_another_reaper_takes_the_exit(self):
        """A status this process never observed is not the call's result.

        A SIGCHLD handler reaps the executor before the adapter can reserve its
        exit, which is the one way a child's status leaves this process's
        control. The call must report the deadline instead of the zero
        `Popen.poll` fabricates for a pid it can no longer wait on: publishing
        that zero would turn this child's exit 3 into a successful-looking
        executor result. Nothing is left to reserve either, so the cleanup must
        not name that group: the probe below records every group signal and
        delegates to the real one.
        """
        script = os.path.join(self.tmp.name, "reaped-elsewhere.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("import os\n"
                         "os.write(1, b'ok\\n')\n"
                         "os.close(1)\n"
                         "os.close(2)\n"
                         "raise SystemExit(3)\n")
        previous = signal.getsignal(signal.SIGCHLD)
        signalled = []
        real_killpg = os.killpg

        def reap(*_):
            try:
                os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                pass

        def probe(pid, signum):
            signalled.append(pid)
            return real_killpg(pid, signum)

        signal.signal(signal.SIGCHLD, reap)
        try:
            with mock.patch.object(vp_mcp.PROFILE_SURFACE.os, "killpg", probe):
                with self.assertRaises(TimeoutError):
                    vp_mcp.PROFILE_ADAPTER.capture([sys.executable, script], 10.0)
        finally:
            signal.signal(signal.SIGCHLD, previous)
        self.assertEqual(signalled, [],
                         "a group whose leader another reaper took was signalled")

    def test_negative_control_signalling_at_eof_records_the_kill_status(self):
        """One variable: signal the group the moment both streams end.

        That is the capture's previous ordering, applied here to the same child
        and the same reply. The status it records is the signal rather than the
        exit, so the assertion above cannot pass while the ordering is wrong.
        """
        script = os.path.join(self.tmp.name, "eof-first-control.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("import os, time\n"
                         "os.write(1, b'ok\\n')\n"
                         "os.close(1)\n"
                         "os.close(2)\n"
                         "time.sleep(0.4)\n")
        with subprocess.Popen([sys.executable, script], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=True) as process:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                selector.register(process.stderr, selectors.EVENT_READ)
                while selector.get_map():
                    for key, _ in selector.select(10.0):
                        if not os.read(key.fd, 8192):
                            selector.unregister(key.fileobj)
            # AC-10 target check: recorded int pid above one, never this
            # process or its own group, so this fixture is not an unguarded
            # kill site of its own.
            target = process.pid
            if not (type(target) is int and target > 1 and target != os.getpid()
                    and target != os.getpgid(0)):
                self.fail("refused kill of %r" % (target,))
            os.killpg(target, signal.SIGKILL)
            process.wait()
        self.assertEqual(process.returncode, -signal.SIGKILL)

    def test_negative_control_advertising_select_without_a_qualified_tuple(self):
        """One variable: `_select_refusal` grants every caller.

        Both halves read the same unqualified snapshot; only the tuple check
        differs. With it `profile_select` is withheld, without it it appears, so
        test_profile_select_is_hidden_without_a_qualified_tuple_for_the_caller
        cannot pass vacuously.
        """
        unqualified = self.gated(snapshot=self.snapshot(qualified=False))
        self.assertEqual(self.profile_names(unqualified), ["profile_list"])
        with mock.patch.object(vp_mcp.PROFILE_SURFACE.Adapter, "_select_refusal",
                               staticmethod(lambda *args: None)):
            self.assertIn("profile_select", self.profile_names(unqualified))

    def test_negative_control_skipping_the_executor_readability_check(self):
        """One variable: `executor_readable` answers True without opening.

        The same unreadable executor is probed in both halves, so the difference
        is the check's alone: it hides both operations and the mutant hides one.
        """
        blind = self.gated(readable=False, snapshot=self.snapshot())
        self.assertEqual(self.profile_names(blind), [])
        blind.profile_adapter.executor_readable = lambda: True
        self.assertIn("profile_select", self.profile_names(blind))

    def test_negative_control_the_unguarded_loader_aborts_the_server(self):
        """One variable: the bare loader the guarded one wraps.

        `load_module` raising is a start-up failure; `_load_profile_adapter`
        turns the same failure into an absent surface, which is what lets the
        legacy server answer. Removing the guard reinstates the abort.
        """
        def broken(*_args, **_kwargs):
            raise ImportError("vp_profile.py is not installed")

        with mock.patch.object(vp_mcp, "load_module", broken):
            self.assertIsNone(vp_mcp._load_profile_adapter())
            with self.assertRaises(ImportError):
                vp_mcp.load_module("vp_profile.py", "vp_profile")

    def test_snapshot_gate_refuses_unverified_evidence(self):
        """No locators, no store, no pin: no advertisement and no exception."""
        Adapter = vp_mcp.PROFILE_ADAPTER.Adapter
        for environ in ({},
                        {"SRF_IDENTITY_STORE_ROOT": "/nonexistent-store",
                         "MV_MW_HOME": "/nonexistent-home"},
                        {"SRF_IDENTITY_STORE_ROOT": "relative/store",
                         "MV_MW_HOME": "/nonexistent-home"}):
            with self.subTest(environ=environ):
                adapter = Adapter(self.session, ProfileRunner(), environ=environ)
                self.assertFalse(adapter.snapshot_ok())
                self.assertEqual(adapter.tools(), [])

    def test_path_shaped_display_name_is_refused_at_the_boundary(self):
        """A producer that emits a raw profile path never reaches the caller."""
        page = {"items": [{"profile_id": "perfil-1",
                           "display_name": "/home/sdk/profiles/perfil-1",
                           "kind": "vm", "availability": "available"}],
                "next_cursor": None}
        for label in ("/home/sdk/profiles/perfil-1", "C:private-profile"):
            with self.subTest(label=label):
                page["items"][0]["display_name"] = label
                runner = ProfileRunner(contract.result_reply("profile_list", page))
                payload, is_error = self.call("profile_list", {"limit": 1}, runner)
                self.assertTrue(is_error)
                self.assertEqual(payload, refusal("profile_list", "EXECUTOR_FAILED"))
                self.assertNotIn(label, json.dumps(payload))
        # An ordinary label crosses unchanged: suppression is not a blanking rule.
        page["items"][0]["display_name"] = "Compartido"
        payload, is_error = self.call("profile_list", {"limit": 1},
                                      ProfileRunner(contract.result_reply("profile_list", page)))
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result"]["items"][0]["display_name"], "Compartido")
        # The suppressed label is what the producer emits instead.
        page["items"][0]["display_name"] = ""
        payload, is_error = self.call("profile_list", {"limit": 1},
                                      ProfileRunner(contract.result_reply("profile_list", page)))
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result"]["items"][0]["display_name"], "")

    def test_legacy_tools_keep_null_and_duplicate_argument_handling(self):
        runner = ProfileRunner({"ok": True, "identities": []})
        server = vp_mcp.ViewpointServer(self.session, runner=runner, sleep=lambda s: None)
        prefix = ('{"jsonrpc":"2.0","id":7,"method":"tools/call","params":'
                  '{"name":"vp_identity_list",')
        for arguments in ('"arguments":{}', '"arguments":null', '"arguments":0,"arguments":{}'):
            with self.subTest(arguments=arguments):
                response = json.loads(server.handle_line(prefix + arguments + "}}"))
                self.assertIn("result", response)
        self.assertEqual(len(runner.calls), 3)


if __name__ == "__main__":
    unittest.main()
