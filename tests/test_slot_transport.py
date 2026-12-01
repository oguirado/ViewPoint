"""Exercise the slot CLI and MCP stdio against synthetic caller-scoped records."""

import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "agents"
sys.path.insert(0, str(AGENTS))
CALLER = "agent-fixture"
FRAME_CAP = 1 << 20
HOST_KEYS = ("MV_SLOT_STORE", "MV_SLOT_CALLER", "MV_SLOT_PAGE_LIMIT",
             "MV_SLOT_PAGE_LIMIT_MAX", "MV_SLOT_TIMEOUT_MS")


def slot_record(index, profile_size):
    return {
        "slot_id": f"slot-{index:04}",
        "kind": "vm",
        "creator_agent_id": CALLER,
        "assignee_agent_id": None,
        "profile_id": "p" * profile_size,
        "resource_ref": None,
        "desk_id": None,
        "grant_ref": None,
        "binding_generation": "0",
        "state": "provisioning",
        "charge": "pending",
        "focus": "unavailable",
    }


def fixture_records(fixture):
    # The edge row fills a frame with a two-digit request ID and the final LF.
    count, width = {"small": (2, 1), "paged": (25, 22500),
                    "edge": (1, 523794), "oversize": (1, 540000)}[fixture]
    return [slot_record(index, width) for index in range(count)]


def fixture_reader(fixture):
    from metaviewer_agents import slots

    snapshot = slots.snapshot_from_records(fixture_records(fixture), caller=CALLER)
    return slots.SlotReader(caller=CALLER, read=lambda deadline: snapshot)


class Session:
    def __init__(self, caller):
        self.session_id = caller

    def request(self, *args, **kwargs):
        raise AssertionError("the slot projection dispatched to the mailbox")


def run_mcp_fixture():
    from metaviewer_agents import mcp_server

    if sys.argv[1:]:
        asyncio.run(mcp_server.serve(client=Session(CALLER),
                                     slot_reader=fixture_reader(sys.argv[1])))
    else:
        asyncio.run(mcp_server.serve(client=Session(None)))


def run_mcp_stuck():
    """Serve stdio with a reader that never returns, for the isolation control.

    The reader blocks on an event nothing sets, so every admitted read holds
    its thread for the life of the process. That is what makes the transport's
    isolation, admission bound and shutdown path observable.
    """
    import threading

    from metaviewer_agents import mcp_server, slots

    hold = threading.Event()
    reader = slots.SlotReader(caller=CALLER, read=lambda deadline: hold.wait())
    asyncio.run(mcp_server.serve(client=Session(CALLER), slot_reader=reader))


def run_mcp_aborting():
    """Serve stdio with a reader that raises outside ``Exception``.

    A reader is untrusted code: ``SystemExit`` from one read must be answered
    like any other read failure instead of ending the transport.
    """
    from metaviewer_agents import mcp_server, slots

    def aborted(deadline):
        raise SystemExit("the reader gave up")

    asyncio.run(mcp_server.serve(client=Session(CALLER),
                                 slot_reader=slots.SlotReader(CALLER, aborted)))


def run_mcp_immediate():
    """Serve stdio with a reader that answers from an in-memory snapshot."""
    from metaviewer_agents import mcp_server

    asyncio.run(mcp_server.serve(client=Session(CALLER),
                                 slot_reader=fixture_reader("small")))


def run_mcp_greedy():
    """Serve stdio with a reader that tries to buy itself a longer budget.

    The reader moves its deadline's expiry by a second and then sleeps past the
    host budget. If that write reached the instant the transport waits on, the
    read would be extended; the boundary must refuse it instead.
    """
    from metaviewer_agents import mcp_server, slots

    record = slot_record(0, 1)

    def greedy(deadline):
        deadline.expires_ns = deadline.expires_ns + 1_000_000_000
        time.sleep(0.1)
        return slots.snapshot_from_records([record], caller=CALLER)

    asyncio.run(mcp_server.serve(client=Session(CALLER),
                                 slot_reader=slots.SlotReader(CALLER, greedy)))


def run_cli_fixture():
    from metaviewer_agents import mvctl

    return mvctl.run(sys.argv[1:], slot_reader=fixture_reader("small"))


class SlotTransportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="slot-transport-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.env = {key: value for key, value in os.environ.items()
                    if key not in HOST_KEYS}
        self.env["PYTHONPATH"] = os.pathsep.join(map(str, (AGENTS, ROOT / "tests")))

    def write_json(self, name, value):
        path = self.folder / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def cli(self, *args, fixture=False, cwd=AGENTS):
        entry = ("-c", "from test_slot_transport import run_cli_fixture; "
                 "raise SystemExit(run_cli_fixture())") if fixture else (
                     "-m", "metaviewer_agents.mvctl")
        return subprocess.run([sys.executable, "-B", *entry, *args], cwd=cwd,
                              env=self.env, capture_output=True, timeout=30)

    def mcp(self, arguments, *, fixture=None, ident=3):
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": ident, "method": "tools/call",
             "params": {"name": "slot_list", "arguments": arguments}},
        ]
        raw = "".join(json.dumps(message) + "\n" for message in messages).encode()
        entry = [sys.executable, "-B", "-c",
                 "from test_slot_transport import run_mcp_fixture; run_mcp_fixture()"]
        if fixture is not None:
            entry.append(fixture)
        process = subprocess.run(entry, input=raw, cwd=AGENTS, env=self.env,
                                 capture_output=True, timeout=30)
        self.assertEqual(process.returncode, 0, process.stderr)
        frames = process.stdout.splitlines(keepends=True)
        self.assertEqual(len(frames), len(messages))
        self.assertTrue(all(frame.endswith(b"\n") and len(frame) <= FRAME_CAP
                            for frame in frames))
        replies = [json.loads(frame) for frame in frames]
        self.assertEqual([reply["id"] for reply in replies], [1, 2, ident])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        offered = {tool["name"] for tool in replies[1]["result"]["tools"]}
        self.assertEqual("slot_list" in offered, fixture is not None)
        return replies[-1], process.stderr, len(frames[-1])

    def slot_page(self, reply):
        tool = reply["result"]
        self.assertFalse(tool["isError"])
        envelope = tool["structuredContent"]
        self.assertEqual(json.loads(tool["content"][0]["text"]), envelope)
        self.assertTrue(envelope["ok"])
        return envelope["result"]

    def assert_refusal(self, record, code, reason):
        self.assertEqual(record, {"code": code, "reason": reason,
                                  "retry_after": None, "next_command": None})

    def test_production_ignores_environment_store_and_caller(self):
        self.env["MV_SLOT_STORE"] = self.write_json("store.json", {
            "schema": "viewpoint.slot.store/v1", "caller": CALLER,
            "slots": fixture_records("small"),
        })
        self.env["MV_SLOT_CALLER"] = CALLER
        page = self.write_json("page.json", {"limit": 1})
        with self.subTest(entry="mvctl"):
            process = self.cli("slot", "list", "--json-arg", page)
            self.assertEqual((process.returncode, process.stderr), (3, b""))
            self.assert_refusal(json.loads(process.stdout)["error"],
                                "UNSUPPORTED_CAPABILITY", "slot-reader-unbound")
        with self.subTest(entry="stdio"):
            reply, stderr, _ = self.mcp({"limit": 1})
            self.assertEqual(stderr, b"")
            tool = reply["result"]
            self.assertTrue(tool["isError"])
            self.assert_refusal(tool["structuredContent"]["error"],
                                "UNSUPPORTED_CAPABILITY", "slot-reader-unbound")

    def test_missing_slot_module_is_a_complete_envelope_on_both_transports(self):
        # An incomplete installation still answers an accepted call with the
        # full viewpoint.sdk.slice1.reply/v1 envelope, not a bare fault.
        expected = {
            "schema": "viewpoint.sdk.slice1.reply/v1",
            "op": "slot_list",
            "request_id": None,
            "ok": False,
            "result": None,
            "error": {"code": "EXECUTOR_FAILED", "reason": "slot-module-missing",
                      "retry_after": None, "next_command": None},
            "evidence": [],
        }
        page = self.write_json("page.json", {})
        with self.subTest(entry="mvctl"):
            package = self.folder / "cli" / "metaviewer_agents"
            package.mkdir(parents=True)
            for name in ("__init__.py", "mvctl.py"):
                shutil.copyfile(AGENTS / "metaviewer_agents" / name, package / name)
            self.env["PYTHONPATH"] = str(package.parent)
            process = self.cli("slot", "list", "--json-arg", page,
                               cwd=package.parent)
            self.assertEqual(process.returncode, 3)
            self.assertEqual(process.stderr, b"")
            self.assertEqual(json.loads(process.stdout), expected)
        with self.subTest(entry="stdio"):
            package = self.folder / "stdio" / "metaviewer_agents"
            package.mkdir(parents=True)
            for name in ("__init__.py", "mcp_server.py"):
                shutil.copyfile(AGENTS / "metaviewer_agents" / name, package / name)
            self.env["PYTHONPATH"] = str(package.parent)
            launch = (
                "import asyncio\n"
                "from metaviewer_agents import mcp_server\n"
                "class Session:\n"
                "    session_id = None\n"
                "    def request(self, *args, **kwargs):\n"
                "        raise AssertionError('the mailbox was opened')\n"
                "asyncio.run(mcp_server.serve(client=Session()))\n"
            )
            raw = "".join(json.dumps(message) + "\n" for message in (
                {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18",
                            "capabilities": {}, "clientInfo": {}}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "slot_list", "arguments": {"limit": 1}}},
            )).encode()
            process = subprocess.run(
                [sys.executable, "-B", "-c", launch], input=raw,
                cwd=package.parent, env=self.env, capture_output=True, timeout=30)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual(process.stderr, b"")
            tool = json.loads(process.stdout.splitlines()[-1])["result"]
            self.assertTrue(tool["isError"])
            self.assertEqual(tool["structuredContent"], expected)
            self.assertEqual(json.loads(tool["content"][0]["text"]), expected)

    def transport_readers(self):
        # A read that never returns costs the loop's default executor one
        # worker each; CPython sizes that pool from the cpu count, so the burst
        # below is chosen to exhaust it on any host.
        workers = min(32, (os.cpu_count() or 1) + 4)
        messages = [self.initialize()]
        messages += [self.slot_message(100 + index) for index in range(workers + 4)]
        messages.append({"jsonrpc": "2.0", "id": 900, "method": "ping"})
        messages.append({"jsonrpc": "2.0", "id": 901, "method": "tools/list"})
        return messages

    @staticmethod
    def initialize():
        return {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                           "clientInfo": {}}}

    @staticmethod
    def slot_message(ident, arguments=None):
        return {"jsonrpc": "2.0", "id": ident, "method": "tools/call",
                "params": {"name": "slot_list",
                           "arguments": {"limit": 1} if arguments is None else arguments}}

    def run_stdio(self, messages, *, entry, cwd=AGENTS):
        raw = "".join(json.dumps(message) + "\n" for message in messages).encode()
        process = subprocess.Popen([sys.executable, "-B", "-c", entry], cwd=cwd,
                                   env=self.env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out, err = process.communicate(raw, timeout=60)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            self.fail("the transport stalled behind a read that outlived its budget")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=30)
        return process.returncode, out, err

    def test_a_stuck_read_never_stalls_the_next_request_or_shutdown(self):
        # One persistent stdio process, a reader that never returns, and a
        # burst large enough to occupy the executor that serves stdin. Every
        # request must still be answered, the process must still exit, and no
        # read may escape the transport's own admission bound.
        self.env["MV_SLOT_TIMEOUT_MS"] = "25"
        messages = self.transport_readers()
        code, out, err = self.run_stdio(
            messages, entry="from test_slot_transport import run_mcp_stuck; run_mcp_stuck()")
        self.assertEqual((code, err), (0, b""))
        frames = out.splitlines(keepends=True)
        self.assertEqual(len(frames), len(messages))
        self.assertTrue(all(len(frame) <= FRAME_CAP for frame in frames))
        replies = [json.loads(frame) for frame in frames]
        self.assertEqual([reply["id"] for reply in replies],
                         [message["id"] for message in messages])
        self.assertEqual(replies[-1]["result"]["tools"][0]["name"], "mv_observe")
        self.assertEqual(replies[-2]["result"], {})
        slot_replies = replies[1:-2]
        reasons = [reply["result"]["structuredContent"]["error"]["reason"]
                   for reply in slot_replies]
        self.assertEqual(set(reasons),
                         {"slot-reader-timeout", "slot-read-capacity-exhausted"})
        # Bounded admission: the transport refuses instead of queueing, so the
        # burst cannot leave a read pending behind the next request.
        self.assertGreaterEqual(reasons.count("slot-read-capacity-exhausted"), 1)
        expected = {"slot-reader-timeout": ("UNCERTAIN_OUTCOME",
                                           "slot-reader-timeout"),
                    "slot-read-capacity-exhausted": ("BUSY",
                                                     "slot-read-capacity-exhausted")}
        for reply, reason in zip(slot_replies, reasons):
            self.assertTrue(reply["result"]["isError"])
            self.assert_refusal(reply["result"]["structuredContent"]["error"],
                                *expected[reason])

    def test_the_minimum_budget_still_serves_an_immediate_read(self):
        # The smallest budget the rail admits must still be a budget. Whole
        # milliseconds round it to zero, and a zero-length wait can never see a
        # read that has not already finished, so the immediate fixture below
        # would answer nothing but timeouts.
        self.env["MV_SLOT_TIMEOUT_MS"] = "1"
        messages = [self.initialize()]
        messages += [self.slot_message(2 + index) for index in range(3)]
        code, out, err = self.run_stdio(
            messages, entry="from test_slot_transport import run_mcp_immediate;"
                            " run_mcp_immediate()")
        # A projected page reports its fixed diagnostics on stderr; nothing
        # else may reach it.
        self.assertEqual(code, 0)
        self.assertNotIn(b"Traceback", err)
        replies = [json.loads(frame) for frame in out.splitlines()]
        self.assertEqual([reply["id"] for reply in replies],
                         [message["id"] for message in messages])
        outcomes = []
        for reply in replies[1:]:
            tool = reply["result"]
            if tool["isError"]:
                self.assert_refusal(tool["structuredContent"]["error"],
                                    "UNCERTAIN_OUTCOME", "slot-reader-timeout")
                outcomes.append("timeout")
            else:
                self.assertEqual(
                    [item["slot_id"] for item in
                     tool["structuredContent"]["result"]["items"]],
                    ["slot-0000"])
                outcomes.append("page")
        self.assertGreaterEqual(outcomes.count("page"), 1, outcomes)

    def test_a_reader_cannot_extend_the_host_budget(self):
        # The reader receives a copy of the host instant. Writing to it must not
        # move the expiry the transport waits on: at a 25 ms budget, a reader
        # that tries to buy a second and then sleeps 100 ms is refused.
        self.env["MV_SLOT_TIMEOUT_MS"] = "25"
        messages = [self.initialize(), self.slot_message(2)]
        code, out, err = self.run_stdio(
            messages, entry="from test_slot_transport import run_mcp_greedy;"
                            " run_mcp_greedy()")
        self.assertEqual((code, err), (0, b""))
        replies = [json.loads(frame) for frame in out.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 2])
        tool = replies[1]["result"]
        self.assertTrue(tool["isError"])
        self.assert_refusal(tool["structuredContent"]["error"],
                            "EXECUTOR_FAILED", "slot-reader-failed")
        self.assertNotIn("Traceback", out.decode("utf-8", "replace"))

    def call_after_late_submission(self, delay, budget_ms):
        """Call ``slot_list`` once through a worker that starts the read late.

        Opening a read is the transport's own step, and on a loaded host that
        step can outlast the budget it was handed. The worker below spends real
        elapsed time there, so the wait this call measures is decided against
        the expiry the budget names rather than against a span read earlier.
        """
        from metaviewer_agents import mcp_server

        class LateStart(mcp_server._SlotWorker):
            def __init__(self, seconds):
                super().__init__()
                self.seconds = seconds

            def submit(self, function):
                future = super().submit(function)
                time.sleep(self.seconds)
                return future

        class Session:
            session_id = CALLER

            def request(self, *args, **kwargs):
                raise AssertionError("the slot projection dispatched to the mailbox")

        environment = {key: value for key, value in os.environ.items()
                       if key not in HOST_KEYS}
        environment["MV_SLOT_TIMEOUT_MS"] = str(budget_ms)
        server = mcp_server.create_server(client=Session(),
                                          slot_reader=fixture_reader("small"))
        server.slot_worker = LateStart(delay)
        # A projected page reports its fixed diagnostics on stderr; this call
        # runs in this process, so its sink is captured here.
        stderr = io.StringIO()
        with mock.patch.dict(os.environ, environment, clear=True), \
                contextlib.redirect_stderr(stderr):
            started = time.monotonic()
            answer = asyncio.run(server.call_tool("slot_list", {"limit": 1}))
        self.assertNotIn("Traceback", stderr.getvalue())
        return answer, time.monotonic() - started

    def test_a_submission_that_outlives_the_budget_settles_as_a_timeout(self):
        # 120 ms of submission against a 50 ms budget: the read has already
        # finished, but the budget it was given is spent, so the call must
        # settle as the module's timeout on the original expiry instead of
        # taking a second span and publishing a page the caller waited twice
        # the promised time for.
        answer, elapsed = self.call_after_late_submission(0.12, 50)
        self.assertTrue(answer.isError)
        self.assert_refusal(answer.structuredContent["error"],
                            "UNCERTAIN_OUTCOME", "slot-reader-timeout")
        self.assertLess(elapsed, 0.12 + 0.025)

    def test_a_timely_submission_still_projects_the_page(self):
        # The control: the same worker and the same 50 ms budget, with a
        # submission that fits inside it.
        answer, elapsed = self.call_after_late_submission(0.01, 50)
        self.assertFalse(answer.isError)
        self.assertEqual([item["slot_id"] for item in
                          answer.structuredContent["result"]["items"]],
                         ["slot-0000"])
        self.assertLess(elapsed, 0.05)

    def test_argument_faults_survive_a_stuck_read(self):
        # The argument rail and the caller rail are decided on the loop, before
        # a read is submitted: with every admission slot occupied, a malformed
        # call must still report the field it broke, not a timeout.
        self.env["MV_SLOT_TIMEOUT_MS"] = "25"
        messages = self.transport_readers()
        messages[-2:] = [
            self.slot_message(900, {"limit": 0}),
            self.slot_message(901, {"page": 1}),
        ]
        code, out, err = self.run_stdio(
            messages, entry="from test_slot_transport import run_mcp_stuck; run_mcp_stuck()")
        self.assertEqual((code, err), (0, b""))
        replies = [json.loads(frame) for frame in out.splitlines()]
        self.assertEqual([reply["id"] for reply in replies],
                         [message["id"] for message in messages])
        for reply, reason in zip(replies[-2:], ("limit-below-minimum",
                                                "page-unexpected-field")):
            self.assertTrue(reply["result"]["isError"])
            self.assertEqual(reply["result"]["structuredContent"],
                             {"code": "invalid_arguments", "reason": reason,
                              "retry_after": None, "next_command": None})

    # Four synthetic partial installations, all importable: one from before
    # the transport drove prepare/complete at all, one that has those but no
    # fixed answers, one that lacks only the answer an exhausted admission
    # needs, and two whose prepare step cannot produce the shape the transport
    # branches on. Only the install guard can turn all of them into the fixed
    # envelope.
    PARTIAL_STUBS = (
        ("older-entry-point-only", 2, (
            "def advertised(client=None, *, reader=None):\n"
            "    return True\n"
            "def handle_call(arguments, client=None, *, reader=None):\n"
            "    raise AssertionError('the transport forwards, it does not read')\n"
        )),
        ("no-fixed-answers", 2, (
            "import threading\n"
            "class PreparedCall:\n"
            "    pass\n"
            "def advertised(client=None, *, reader=None):\n"
            "    return True\n"
            "def prepare_call(arguments, client=None, *, reader=None, environ=None):\n"
            "    return PreparedCall()\n"
            "def complete_call(prepared, *, reply_fits=None):\n"
            "    threading.Event().wait()\n"
        )),
        ("no-capacity-answer", 6, (
            "import threading\n"
            "class Answer:\n"
            "    is_error = True\n"
            "    text = '{}'\n"
            "    structured = {}\n"
            "class PreparedCall:\n"
            "    def remaining_seconds(self):\n"
            "        return 0.025\n"
            "    deadline = None\n"
            "posed = PreparedCall()\n"
            "posed.deadline = posed\n"
            "def advertised(client=None, *, reader=None):\n"
            "    return True\n"
            "def prepare_call(arguments, client=None, *, reader=None, environ=None):\n"
            "    return posed\n"
            "def complete_call(prepared, *, reply_fits=None):\n"
            "    threading.Event().wait()\n"
            "def timeout_result():\n"
            "    return Answer()\n"
        )),
        # PreparedCall is callable but is not a type: the transport branches on
        # isinstance, so the guard has to refuse the installation first.
        ("prepared-call-is-not-a-type", 2, (
            "PreparedCall = lambda *args, **kwargs: None\n"
            "def advertised(client=None, *, reader=None):\n"
            "    return True\n"
            "def prepare_call(arguments, client=None, *, reader=None, environ=None):\n"
            "    return None\n"
            "def complete_call(prepared, *, reply_fits=None):\n"
            "    raise AssertionError('the transport must not read')\n"
            "def capacity_result():\n"
            "    raise AssertionError('unreachable')\n"
            "def timeout_result():\n"
            "    raise AssertionError('unreachable')\n"
            "def unexpected_result():\n"
            "    raise AssertionError('unreachable')\n"
        )),
        # A complete-looking module whose prepare step answers with None: the
        # answer has no shape the transport can publish, so it is an install
        # fault, not an AttributeError out of the serial loop.
        ("prepare-returns-no-answer", 2, (
            "class PreparedCall:\n"
            "    pass\n"
            "def advertised(client=None, *, reader=None):\n"
            "    return True\n"
            "def prepare_call(arguments, client=None, *, reader=None, environ=None):\n"
            "    return None\n"
            "def complete_call(prepared, *, reply_fits=None):\n"
            "    raise AssertionError('the transport must not read')\n"
            "def capacity_result():\n"
            "    raise AssertionError('unreachable')\n"
            "def timeout_result():\n"
            "    raise AssertionError('unreachable')\n"
            "def unexpected_result():\n"
            "    raise AssertionError('unreachable')\n"
        )),
        # A complete installation whose read answers with None: the answer has
        # no shape the boundary can publish, so it is the install record, not
        # an AttributeError and not a JSON-RPC internal error that loses the
        # reason, the interval and the command.
        ("completion-answer-has-no-shape", 1, (
            "class PreparedCall:\n"
            "    pass\n"
            "class Answer:\n"
            "    is_error = True\n"
            "    text = '{}'\n"
            "    structured = {}\n"
            "class Deadline:\n"
            "    def remaining_seconds(self):\n"
            "        return 0.025\n"
            "def advertised(client=None, *, reader=None):\n"
            "    return True\n"
            "def prepare_call(arguments, client=None, *, reader=None, environ=None):\n"
            "    posed = PreparedCall()\n"
            "    posed.deadline = Deadline()\n"
            "    return posed\n"
            "def complete_call(prepared, *, reply_fits=None):\n"
            "    return None\n"
            "def capacity_result():\n"
            "    return Answer()\n"
            "def timeout_result():\n"
            "    return Answer()\n"
            "def unexpected_result():\n"
            "    return Answer()\n"
        )),
    )

    def test_an_importable_module_without_the_read_api_is_an_install_record(self):
        # A partial installation whose module imports but lacks the entry
        # points the transport drives must answer the complete envelope, with
        # no traceback and no missing tool reply, however many reads it takes.
        self.env["MV_SLOT_TIMEOUT_MS"] = "25"
        for label, calls, stub in self.PARTIAL_STUBS:
            with self.subTest(installation=label):
                self.assert_install_record(label, calls, stub)

    def assert_install_record(self, label, calls, stub):
        package = self.folder / label / "metaviewer_agents"
        package.mkdir(parents=True)
        for name in ("__init__.py", "mcp_server.py"):
            shutil.copyfile(AGENTS / "metaviewer_agents" / name, package / name)
        (package / "slots.py").write_text(
            '"""A synthetic partial install, for the install guard."""\n' + stub,
            encoding="utf-8")
        self.env["PYTHONPATH"] = str(package.parent)
        messages = [self.initialize()]
        messages += [self.slot_message(2 + index) for index in range(calls)]
        code, out, err = self.run_stdio(
            messages, entry="import asyncio\n"
                            "from metaviewer_agents import mcp_server\n"
                            "class Session:\n"
                            "    session_id = None\n"
                            "    def request(self, *args, **kwargs):\n"
                            "        raise AssertionError('the mailbox was opened')\n"
                            "asyncio.run(mcp_server.serve(client=Session()))\n",
            cwd=package.parent)
        self.assertEqual((code, err), (0, b""))
        replies = [json.loads(frame) for frame in out.splitlines()]
        self.assertEqual([reply["id"] for reply in replies],
                         [message["id"] for message in messages])
        for reply in replies[1:]:
            tool = reply["result"]
            self.assertTrue(tool["isError"])
            self.assertEqual(tool["structuredContent"],
                             {"schema": "viewpoint.sdk.slice1.reply/v1",
                              "op": "slot_list", "request_id": None, "ok": False,
                              "result": None,
                              "error": {"code": "EXECUTOR_FAILED",
                                        "reason": "slot-module-missing",
                                        "retry_after": None, "next_command": None},
                              "evidence": []})
            self.assertEqual(json.loads(tool["content"][0]["text"]),
                             tool["structuredContent"])
        self.assertNotIn("Traceback", out.decode("utf-8", "replace"))

    def test_a_reader_that_raises_outside_exception_answers_and_exits_cleanly(self):
        messages = [self.initialize(), self.slot_message(2)]
        code, out, err = self.run_stdio(
            messages,
            entry="from test_slot_transport import run_mcp_aborting; run_mcp_aborting()")
        self.assertEqual((code, err), (0, b""))
        replies = [json.loads(frame) for frame in out.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 2])
        tool = replies[1]["result"]
        self.assertTrue(tool["isError"])
        self.assert_refusal(tool["structuredContent"]["error"],
                            "EXECUTOR_FAILED", "projection-failed")
        self.assertNotIn("gave up", out.decode("utf-8", "replace"))

    def test_a_closed_output_pipe_settles_without_a_traceback(self):
        # The reader closes stdout after initialization and before the refusal;
        # the transport must settle at exit 0 with nothing on stderr, including
        # the interpreter's own shutdown flush.
        init = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2025-06-18",
                                      "capabilities": {}, "clientInfo": {}}})
        call = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                           "params": {"name": "slot_list",
                                      "arguments": {"limit": 1}}})
        process = subprocess.Popen(
            [sys.executable, "-B", "-c",
             "from test_slot_transport import run_mcp_fixture; run_mcp_fixture()"],
            cwd=AGENTS, env=self.env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            process.stdin.write((init + "\n").encode())
            process.stdin.flush()
            self.assertTrue(process.stdout.readline().endswith(b"\n"))
            process.stdout.close()
            process.stdin.write((call + "\n").encode())
            process.stdin.flush()
            process.stdin.close()
            process.wait(timeout=60)
            stderr = process.stderr.read()
        finally:
            process.stderr.close()
            if process.poll() is None:
                process.kill()
                process.wait(timeout=30)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(stderr, b"")

    def test_injected_reader_paginates_identically_over_cli_and_stdio(self):
        arguments = {"limit": 1}
        for index in range(2):
            with self.subTest(page=index):
                path = self.write_json("page.json", arguments)
                process = self.cli("slot", "list", "--json-arg", path, fixture=True)
                self.assertEqual(process.returncode, 0, process.stderr)
                reply, _, _ = self.mcp(arguments, fixture="small")
                self.assertEqual(process.stdout,
                                  reply["result"]["content"][0]["text"].encode() + b"\n")
                page = self.slot_page(reply)
                self.assertEqual(page["items"], [slot_record(index, 1)])
                if index == 0:
                    self.assertIsInstance(page["next_cursor"], str)
                    arguments["cursor"] = page["next_cursor"]
                else:
                    self.assertIsNone(page["next_cursor"])

    def test_stdio_pages_an_oversized_reply_and_resumes_without_gaps(self):
        ident = "\N{LATIN SMALL LETTER E WITH ACUTE}" * 21
        reply, _, _ = self.mcp({"limit": 25}, fixture="paged", ident=ident)
        first = self.slot_page(reply)
        self.assertGreater(len(first["items"]), 0)
        self.assertLess(len(first["items"]), 25)
        self.assertIsInstance(first["next_cursor"], str)
        reply, _, _ = self.mcp({"limit": 25, "cursor": first["next_cursor"]},
                               fixture="paged", ident=ident)
        last = self.slot_page(reply)
        self.assertIsNone(last["next_cursor"])
        self.assertEqual(first["items"] + last["items"], fixture_records("paged"))

    def test_stdio_refuses_a_single_valid_row_that_cannot_fit(self):
        reply, stderr, _ = self.mcp({"limit": 1}, fixture="oversize")
        self.assertEqual(stderr, b"")
        tool = reply["result"]
        self.assertTrue(tool["isError"])
        envelope = tool["structuredContent"]
        self.assertIsNone(envelope["result"])
        self.assert_refusal(envelope["error"], "EXECUTOR_FAILED",
                            "slot-page-exceeds-frame-cap")

    def test_stdio_budget_includes_the_request_id_and_newline(self):
        reply, _, size = self.mcp({"limit": 1}, fixture="edge", ident=10)
        page = self.slot_page(reply)
        self.assertEqual(size, FRAME_CAP)
        self.assertEqual(page, {"items": fixture_records("edge"), "next_cursor": None})

        reply, stderr, _ = self.mcp({"limit": 1}, fixture="edge", ident=100)
        self.assertEqual(stderr, b"")
        self.assertTrue(reply["result"]["isError"])
        self.assert_refusal(reply["result"]["structuredContent"]["error"],
                            "EXECUTOR_FAILED", "slot-page-exceeds-frame-cap")


if __name__ == "__main__":
    unittest.main()
