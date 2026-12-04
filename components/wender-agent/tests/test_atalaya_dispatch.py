"""Owner-side G05 controls exercise the sender entry points and durable restart boundary."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

import numpy as np

from tests.test_jq2a_m2_c2_focus_executor_implementation import (
    FakeClock, FakeFence, FakeLocks, FakeRegistry, Record, node,
)
from wender.act import cdp_executor
from wender.act.focus_policy import FocusPolicy
from wender.learn.chrome_driver import ChromeDriver
from wender.state.handles import ActorLease, FrameRef, Handle, Observation


class Application:
    """Receiver writes the counter. The observer opens it independently."""

    def __init__(self, root):
        self.count_file = root / "app-counter"
        self.count_file.write_text("0")
        self.text = ""
        self.inputs = []
        self.receiver = "desk-A"
        self.object_id = "element"
        self.box = [10, 20, 20, 20]
        self.focused = True
        self.dpr_ppm = 1000000
        self.on_probe = lambda: None
        self.fault = None

    def send_guarded(self, method, params, *, session_id, recheck, at_write):
        recheck(self.send)
        return at_write(lambda: self.send(method, params, session_id=session_id))

    def count(self):
        return int(self.count_file.read_text())

    def dispatch_target(self, session_id):
        return self.receiver

    def send(self, method, params, *, session_id):
        if method == "DOM.getBoxModel":
            self.on_probe()
            return {"box": self.box}
        if method == "DOM.resolveNode":
            return {"object": {"objectId": self.object_id}}
        if method == "Runtime.callFunctionOn" and params.get("throwOnSideEffect"):
            connected = params["objectId"] == self.object_id
            geometry = [800, 600, 0, 0, self.dpr_ppm] if connected and self.focused else None
            return {"result": {"value": geometry}}
        self.inputs.append((method, params.get("type")))
        if method == "Input.insertText":
            self.text += params["text"][:1] if self.fault == "partial text" else params["text"]
            if self.fault == "partial text":
                raise ConnectionError("lost reply after prefix")
        if method == "Runtime.callFunctionOn" and params["functionDeclaration"] == cdp_executor.JS_BY_OP["click"]:
            self.count_file.write_text(str(self.count() + 1))
            if self.fault == "lost":
                raise ConnectionError("lost reply after application write")
        return {}


class JournaledSender(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"WENDER_DISPATCH_STATE_DIR": str(self.root)}))
        self.app = Application(self.root)
        self.handle = Handle("cdp_tab", self.app.receiver, 3)
        self.lease = ActorLease(self.handle, "fixture", 3, b"test-nonce", 500)
        self.clock = FakeClock()
        self.registry = FakeRegistry([Record(self.handle)])
        self.policy = FocusPolicy(self.registry, FakeLocks([self.lease]), clock=self.clock)
        self.domain = "cdp:s1"
        self.policy.set_focus(self.handle, domain=self.domain, epoch=2)
        self.grant = self.policy.grant(self.lease, domain=self.domain)
        self.fence = FakeFence()
        self.node = node()
        self.frame = FrameRef.from_rgb(self.handle, 2, 7, np.zeros((2, 3, 3), dtype=np.uint8))
        self.obs = Observation(self.handle, 2, 7, 1000000, {
            "boot_id": "test-boot", "capture_id": "test-capture", "producer_seq": 7,
            "focused_node_id": "n1", "nodes": [self.node],
            "viewport": dict(w=800, h=600, scroll_x=0, scroll_y=0),
        }, self.frame)
        self.registry.current[self.handle.canonical_id] = self.obs
        self.action = dict(request_id="r1", op="click", target="n1")
        self.reads = []

    def read_effect(self, request_id, token, baseline):
        self.reads.append((request_id, token, baseline))
        return self.app.count()

    def authority(self, request_id):
        return dict(lease=self.lease, focus=self.grant, observation=self.obs, registry=self.registry,
                    focus_policy=self.policy, writer_fence=self.fence, clock=self.clock,
                    read_effect=self.read_effect)

    def dispatch(self, action=None, read_nodes=None):
        return cdp_executor.run_ax_action(self.app, "s1", [self.node], action or self.action,
                                          read_nodes or (lambda: [self.node]), **self.authority("r1"))

    def journal(self):
        with closing(sqlite3.connect(self.root / "attempts.sqlite3")) as db:
            row = db.execute("SELECT effective, baseline, receipt FROM dispatch_requests "
                             "JOIN attempts USING(token) WHERE request_id='r1'").fetchone()
        return tuple(map(json.loads, row)) if row is not None else None

    def test_journal_visible_before_send_and_duplicate_replays(self):
        seen = []

        def before_send():
            seen.append((self.journal(), self.app.count(), list(self.app.inputs)))

        self.app.on_probe = before_send
        try:
            result = self.dispatch()
        finally:
            self.assertEqual(len(seen), 1, "physical sender did not run")
            self.assertIsNotNone(seen[0][0], "missing pre-send journal")
        self.assertEqual(result["status"], "ACKNOWLEDGED", result)
        ((effective, baseline, pending), count, inputs), = seen
        self.assertEqual((count, inputs, baseline["counter"]), (0, [], 0))
        self.assertEqual(effective["action"]["op"], "click")
        self.assertEqual((baseline["capture_id"], baseline["canonical_rgb24_sha256"]),
                         ("test-capture", self.frame.digest))
        self.assertEqual((pending["status"], pending["attempt_token"]),
                         ("UNCERTAIN_OUTCOME", result["attempt_token"]))
        self.assertEqual(self.dispatch(), result)
        self.assertEqual((result["counter_after"], self.app.count(), len(self.app.inputs)), (1, 1, 1))
        self.assertEqual(result["goal"], "unknown")

    def test_same_id_changed_effective_request_conflicts(self):
        result = self.dispatch()
        with self.assertRaises(cdp_executor.ActionError) as err:
            self.dispatch(dict(self.action, op="focus"))
        self.assertEqual(err.exception.code, "REQUEST_ID_CONFLICT")
        self.assertEqual(self.journal()[2], result)
        self.assertEqual(self.app.count(), 1)

    def test_rerouted_retry_conflicts_with_original_sender(self):
        settled = self.dispatch()
        reads = len(self.reads)
        driver = ChromeDriver(self.app, "s2", "about:blank", dispatch_authority=self.authority)
        with self.assertRaises(cdp_executor.ActionError) as err:
            driver.act(self.action)
        self.assertEqual(err.exception.code, "REQUEST_ID_CONFLICT")
        self.assertEqual(self.journal()[2], settled)
        self.assertEqual((len(self.reads), self.app.count(), len(self.app.inputs)), (reads, 1, 1))

    def test_lost_ack_reconciles_original_attempt_on_every_retry(self):
        self.app.fault = "lost"
        driver = ChromeDriver(self.app, "s1", "about:blank", dispatch_authority=self.authority)
        with patch("wender.learn.chrome_driver.ax.raw_tree", return_value=[]), \
             patch("wender.learn.chrome_driver.ax.prune", return_value=[self.node]), \
             patch("wender.learn.chrome_driver.ax.release"):
            with self.assertRaises(cdp_executor.ActionError) as err:
                driver.act(self.action)
            original = err.exception.receipt
            for _ in range(2):
                with self.assertRaises(cdp_executor.ActionError) as retry:
                    driver.act(dict(self.action, attempt_token="f" * 32))
                self.assertEqual(retry.exception.receipt, original)
        self.assertEqual((original["status"], original["effect"], original["ok"]),
                         ("UNCERTAIN_OUTCOME", "verified", 0))
        self.assertEqual(original["next_action"], "reconcile_readonly")
        self.assertEqual([token for _, token, _ in self.reads], [original["attempt_token"]] * 4,
                         "retry skipped original readback")
        self.assertEqual((len(self.app.inputs), self.app.count(), self.fence.quarantines), (1, 1, 1))
        with self.assertRaisesRegex(cdp_executor.ActionError, "holds custody"):
            self.dispatch(dict(self.action, request_id="r2"))

    def test_partial_unicode_input_never_resends(self):
        self.node["role"] = self.obs.state["nodes"][0]["role"] = "textbox"
        self.action.update(op="insert_text", text="Ω雪")
        self.app.fault = "partial text"
        first = self.dispatch()
        self.assertEqual(self.app.text, "Ω")
        self.assertEqual((first["status"], first["effect"]), ("UNCERTAIN_OUTCOME", "uncertain"))
        self.assertEqual(self.dispatch(), first)
        self.assertEqual([token for _, token, _ in self.reads], [first["attempt_token"]] * 3)
        self.assertEqual((self.app.text, self.app.count(), len(self.app.inputs)), ("Ω", 0, 2))
        stored = self.journal()[0]["action"]["text"]
        self.assertEqual(set(stored), {"sha256"})
        with self.assertRaisesRegex(cdp_executor.ActionError, "REQUEST_ID_CONFLICT"):
            self.dispatch(dict(self.action, text="Ω勝"))

    def test_typed_stale_frame_can_retry_only_in_read_only_preflight(self):
        from wender.state.w8u_digest import E_STALE_FRAME, ObservationBindingError

        reads = []

        def read_nodes():
            reads.append(self.journal()[2]["status"])
            self.assertEqual((self.app.inputs, self.app.count()), ([], 0))
            if len(reads) == 1:
                raise ObservationBindingError("stale", code=E_STALE_FRAME)
            return [self.node]

        receipt = self.dispatch(read_nodes=read_nodes)
        self.assertEqual(reads, ["UNCERTAIN_OUTCOME", "UNCERTAIN_OUTCOME"])
        self.assertEqual(receipt["status"], "ACKNOWLEDGED")
        self.assertEqual(self.dispatch(), receipt)
        self.assertEqual((len(self.app.inputs), self.app.count()), (1, 1))

    def test_crash_after_commit_before_send(self):
        def crash():
            self.journal()
            os._exit(72)

        pid = os.fork()
        if pid == 0:
            try:
                self.dispatch(read_nodes=crash)
            finally:
                os._exit(1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 72)
        _, baseline, original = self.journal()
        self.assertEqual(self.app.count(), 0)
        result = self.dispatch(dict(self.action, attempt_token="b" * 32))
        self.assertEqual((result["status"], result["counter_after"]), ("UNCERTAIN_OUTCOME", 0))
        self.assertEqual(self.reads, [("r1", original["attempt_token"], baseline)])
        self.assertEqual((self.app.count(), self.app.inputs), (0, []))

    def test_fresh_interpreter_recovers_without_authority_or_frame(self):
        import subprocess
        import sys
        from wender.act.protected_dispatch import DispatchBlocked, RequestJournal

        self.app.fault = "lost"
        original = self.dispatch()
        database = self.root / "attempts.sqlite3"
        before = database.read_bytes()
        program = """
import json, sys
from pathlib import Path
from wender.act.protected_dispatch import RequestJournal
tokens = []
def read(request, token, baseline):
    tokens.append(token)
    return int(Path(sys.argv[1]).read_text())
print(json.dumps([RequestJournal('cdp:desk-A', 'r1').reconcile_readonly(read), tokens]))
"""
        receipt, tokens = json.loads(subprocess.check_output(
            [sys.executable, "-B", "-c", program, str(self.app.count_file)],
            cwd=Path(__file__).resolve().parents[1]))
        self.assertEqual((receipt, tokens), (original, [original["attempt_token"]]))
        self.assertEqual(database.read_bytes(), before)
        with self.assertRaisesRegex(DispatchBlocked, "original attempt unavailable"):
            RequestJournal("cdp:desk-B", "r1").reconcile_readonly(self.read_effect)
        self.assertEqual((self.app.count(), len(self.app.inputs)), (1, 1))

    def test_concurrent_duplicate_retry_is_read_only(self):
        started, resume = threading.Event(), threading.Event()

        def preflight():
            started.set()
            if not resume.wait(5):
                raise RuntimeError("overlap timeout")
            return [self.node]

        with ThreadPoolExecutor(max_workers=1) as worker:
            original = worker.submit(self.dispatch, read_nodes=preflight)
            try:
                self.assertTrue(started.wait(5))
                retry = self.dispatch()
                self.assertEqual(retry["status"], "UNCERTAIN_OUTCOME")
                self.assertEqual(self.app.count(), 0)
            finally:
                resume.set()
            settled = original.result(timeout=5)
        self.assertEqual(settled["status"], "ACKNOWLEDGED")
        self.assertEqual(settled["attempt_token"], retry["attempt_token"])
        self.assertEqual(self.dispatch(), settled)
        self.assertEqual((self.app.count(), len(self.app.inputs)), (1, 1))

    def pipe(self, writer_fence=None):
        """A real CdpPipe queue with application replies injected at its wire boundary."""
        from wender.perceive.cdp_pipe import CdpPipe
        pipe = CdpPipe("fixture", writer_fence=writer_fence)
        pipe._target_sessions[self.handle.canonical_id] = {"s1"}

        def respond(command):
            reply = self.app.send(command["method"], command["params"], session_id=command["sessionId"])
            with pipe._cv:
                pipe._store_reply_locked({"id": command["id"], "result": reply})
                pipe._cv.notify_all()
            return True

        pipe._write_command = respond
        return pipe

    def run_pipe(self, pipe):
        return cdp_executor.run_ax_action(pipe, "s1", [self.node], dict(self.action, op="press", key="Enter"),
                                          lambda: [self.node], **self.authority("r1"))

    def test_lease_expires_while_pipe_writer_is_queued(self):
        queued, release = threading.Event(), threading.Event()

        @contextmanager
        def queue():
            queued.set()
            if not release.wait(5):
                raise RuntimeError("writer queue timeout")
            yield

        pipe = self.pipe(queue())
        with ThreadPoolExecutor(max_workers=1) as executor:
            job = executor.submit(self.run_pipe, pipe)
            try:
                self.assertTrue(queued.wait(5))
                self.assertEqual(self.journal()[2]["status"], "UNCERTAIN_OUTCOME")
                self.clock.value = self.lease.expires_ns
            finally:
                release.set()
            self.assert_refused(job.result(timeout=5))
        self.assertFalse(pipe._pending)

    def test_short_kernel_write_fences_stream_and_reconciles_original(self):
        from wender.perceive.cdp_pipe import CdpPipe
        pipe = self.pipe()
        rd, pipe._w = os.pipe()
        self.addCleanup(os.close, rd)
        self.addCleanup(os.close, pipe._w)
        respond = pipe._write_command
        write = os.write

        def partial(command):
            if command["method"] != "Input.dispatchKeyEvent":
                return respond(command)
            with patch("wender.perceive.cdp_pipe.os.write", lambda fd, data: write(fd, data[:3])):
                return CdpPipe._write_command(pipe, command)

        pipe._write_command = partial
        receipt = self.run_pipe(pipe)
        self.assertEqual(receipt["status"], "UNCERTAIN_OUTCOME")
        self.assertTrue(pipe._closed)
        self.assertEqual(self.run_pipe(pipe), receipt)
        os.set_blocking(rd, False)
        self.assertEqual(len(os.read(rd, 1024)), 3)
        self.assertEqual([token for _, token, _ in self.reads], [receipt["attempt_token"]] * 3)
        self.assertEqual((self.app.count(), self.app.inputs), (0, []))

    def test_no_input_to_replaced_receiver(self):
        self.app.on_probe = lambda: setattr(self.app, "receiver", "desk-B")
        self.assert_refused(self.dispatch())

    def test_no_input_to_expired_lease(self):
        self.app.on_probe = lambda: setattr(self.clock, "value", self.lease.expires_ns)
        self.assert_refused(self.dispatch())

    def test_queued_runtime_checks_its_original_object(self):
        # A second resolve during the probe would see a connected object
        # with the same geometry. The pending call still carries the old ID.
        self.app.on_probe = lambda: setattr(self.app, "object_id", "replacement")
        self.assert_refused(self.dispatch())

    def test_no_input_after_geometry_change(self):
        self.app.on_probe = lambda: setattr(self.app, "box", [11, 20, 20, 20])
        self.assert_refused(self.dispatch())

    def test_no_input_after_display_scale_change(self):
        self.app.dpr_ppm = 2000000
        self.assert_refused(self.dispatch())

    def test_no_input_after_desk_focus_recheck(self):
        self.app.on_probe = lambda: self.policy.set_modal(self.handle, domain=self.domain)
        result = self.dispatch()
        self.assertEqual(self.app.count(), 0, "revoked Core focus reached receiver")
        self.assert_refused(result)

    def test_no_input_after_element_focus_change(self):
        self.app.focused = False
        self.assert_refused(self.dispatch())

    def test_takeover_stops_remainder_of_sequence(self):
        self.action.update(op="press", key="Enter")

        def takeover():
            if self.app.inputs:
                self.policy.set_focus(self.handle, domain=self.domain, epoch=2)

        self.app.on_probe = takeover
        first = self.dispatch()
        self.assertEqual(first["status"], "UNCERTAIN_OUTCOME")
        self.assertEqual(self.dispatch(), first)
        self.assertEqual(self.app.inputs, [("Input.dispatchKeyEvent", "rawKeyDown")])
        self.assertEqual(self.app.count(), 0)

    def test_acknowledgment_alone_cannot_verify_effect(self):
        self.read_effect = lambda *_: 0
        first = self.dispatch()
        self.assertEqual((first["delivery"], first["status"], first["ok"]),
                         ("acknowledged", "UNCERTAIN_OUTCOME", 0))
        self.assertEqual(self.dispatch(), first)
        self.assertEqual(self.app.count(), 1)

    def test_doubled_counter_cannot_verify_effect(self):
        self.read_effect = lambda *_: 2 * self.app.count()
        result = self.dispatch()
        self.assertEqual((result["counter_before"], result["counter_after"]), (0, 2))
        self.assertEqual((result["status"], result["effect"]), ("UNCERTAIN_OUTCOME", "uncertain"))

    def test_existing_a5_pending_row_blocks_new_sender(self):
        from wender.act.protected_dispatch import ProtectedDispatch
        old = ProtectedDispatch("cdp:" + self.handle.canonical_id)
        old.forward(lambda: None)
        with self.assertRaisesRegex(cdp_executor.ActionError, "holds custody"):
            self.dispatch()
        self.assertEqual((self.app.inputs, self.app.count()), ([], 0))

    def test_missing_counter_never_sends(self):
        self.read_effect = lambda *_: None
        with self.assertRaisesRegex(cdp_executor.ActionError, "counter unavailable"):
            self.dispatch()
        self.assertEqual((self.app.inputs, self.app.count()), ([], 0))

    def assert_refused(self, result):
        self.assertEqual((result["status"], result["delivery"]), ("NOT_SENT", "not_sent"), result)
        self.assertEqual((self.app.inputs, self.app.count()), ([], 0))


@unittest.skipUnless(os.environ.get("WENDER_G05_CHROME"), "requires private headless Chrome")
class BrowserSender(unittest.TestCase):
    """Reuse the G05 HTTP app. Saved counter bytes are outside CDP and sender custody."""

    def test_real_application_effect_and_lost_reply(self):
        from types import SimpleNamespace
        from tests import test_scaler_g05
        from wender.perceive import cdp_pipe

        self.witnesses = {}
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"WENDER_DISPATCH_STATE_DIR": str(root)}))
        # Keep the private browser profile inside the test's evidence scratch directory.
        mkprofile = lambda **_: tempfile.mkdtemp(prefix="profile-", dir=root)
        self.enterContext(patch.object(cdp_pipe, "tempfile", SimpleNamespace(mkdtemp=mkprofile)))
        chrome_args = cdp_pipe.chrome_args
        with patch.object(cdp_pipe, "chrome_args", lambda profile, headless: [
                "--no-sandbox", "--disable-dev-shm-usage", *chrome_args(profile, headless)]):
            with cdp_pipe.CdpPipe(os.environ["WENDER_G05_CHROME"], headless=True) as connection:
                for mode in ("positive", "positive_repeat", "lost", "replaced", "expired",
                             "takeover", "session_replaced"):
                    with self.subTest(mode=mode):
                        test_scaler_g05.TestScalerG05._exercise(self, connection, root, mode)

    def _drive(self, connection, port, mode, saved, count):
        from uuid import uuid4
        from tests.test_scaler_g05 import browser_authority

        url = f"http://127.0.0.1:{port}/?mode={mode}"
        target_id = connection.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        sid = connection.send("Target.attachToTarget", {
            "targetId": target_id, "flatten": True})["sessionId"]
        try:
            button, ports = browser_authority(connection, sid, target_id, url)
            lease, clock, focus = ports["lease"], ports["clock"], ports["focus_policy"]
            tokens = []
            sends = []
            successor = None

            def read_saved(request_id, token, baseline):
                tokens.append(token)
                return json.loads(saved.read_text())["counter"]

            @contextmanager
            def change_authority_at_writer():
                if mode == "expired":
                    clock.value = lease.expires_ns
                else:
                    focus.set_modal(handle, domain="cdp:" + sid)
                yield

            class Fault:
                delegate = connection

                def send(self, method, params=None, *, session_id=None):
                    return connection.send(method, params, session_id=session_id)

                def send_guarded(self, method, params, *, session_id, recheck, at_write):
                    nonlocal successor
                    if mode == "replaced":
                        connection.evaluate(sid, "button.replaceWith(button.cloneNode(true))")
                    if mode == "session_replaced":
                        connection.send("Target.detachFromTarget", {"sessionId": sid})
                        successor = connection.send("Target.attachToTarget", {
                            "targetId": target_id, "flatten": True})["sessionId"]

                    def counted(write):
                        at_write(write)
                        sends.append(method)

                    # Transition while the real pipe enters its writer queue.
                    queue = (patch.object(connection, "writer_fence", change_authority_at_writer())
                             if mode in ("expired", "takeover") else nullcontext())
                    with queue:
                        result = connection.send_guarded(method, params, session_id=session_id,
                                                         recheck=recheck, at_write=counted)
                    if mode == "lost":
                        raise ConnectionError("reply lost after synchronous POST")
                    return result

            ports["read_effect"] = read_saved
            driver = ChromeDriver(Fault(), sid, url, dispatch_authority=lambda _: ports)
            action = dict(op="click", target=button["id"], request_id=uuid4().hex)

            def attempt():
                try:
                    return driver.act(action)
                except cdp_executor.ActionError as exc:
                    return exc.receipt

            first = attempt()
            second = attempt()
            expected = {"positive": "ACKNOWLEDGED", "positive_repeat": "ACKNOWLEDGED",
                        "lost": "UNCERTAIN_OUTCOME"}.get(mode, "NOT_SENT")
            self.assertEqual(first["status"], expected, first)
            self.assertEqual(first, second)
            if mode == "session_replaced":
                self.assertIsNotNone(successor)
                self.assertNotEqual(successor, sid)
                self.assertEqual(connection.dispatch_target(successor), target_id)
            effects = int(expected != "NOT_SENT")
            self.assertEqual((count(), json.loads(saved.read_text())["counter"], len(sends)),
                             (effects, effects, effects))
            self.assertEqual(set(tokens), {first["attempt_token"]})
            if mode == "lost":
                self.assertEqual(len(tokens), 3)
            self.witnesses[mode] = dict(request_id=action["request_id"], attempt=first["attempt_token"],
                                        status=first["status"], sends=len(sends), app_counter=count(),
                                        reopened=json.loads(saved.read_text())["counter"], reads=len(tokens))
        finally:
            connection.send("Target.closeTarget", {"targetId": target_id})


class MutationControls(unittest.TestCase):
    """Patch only the worker process. Each plant must trip its named oracle."""

    def killed(self, scenario, marker, mutation):
        case = JournaledSender(scenario)
        with mutation:
            observed = unittest.TestResult()
            case.run(observed)
        self.assertFalse(observed.errors, observed.errors)
        self.assertEqual(len(observed.failures), 1, "mutant survived or oracle did not run")
        self.assertIn(marker, observed.failures[0][1])

    def test_skip_presend_commit(self):
        from contextlib import nullcontext
        import inspect
        import textwrap
        from wender.act.protected_dispatch import RequestJournal
        source = textwrap.dedent(inspect.getsource(RequestJournal.dispatch))
        anchor = 'with db:\n            db.execute("BEGIN IMMEDIATE")'
        self.assertEqual(source.count(anchor), 1)
        delayed_commit = source.replace(anchor, anchor.replace("with db:", "with nullcontext():"))
        namespace = dict(RequestJournal.dispatch.__globals__, nullcontext=nullcontext)
        exec(compile(delayed_commit, "<delayed-commit control>", "exec"), namespace)
        self.killed("test_journal_visible_before_send_and_duplicate_replays", "missing pre-send journal",
                    patch.object(RequestJournal, "dispatch", namespace["dispatch"]))

    def test_retry_without_reconciliation(self):
        from wender.act.protected_dispatch import RequestJournal
        self.killed("test_lost_ack_reconciles_original_attempt_on_every_retry", "retry skipped original readback",
                    patch.object(RequestJournal, "_replay", lambda self, receipt, reader: receipt))

    def test_ignore_focus_recheck(self):
        from contextlib import nullcontext
        self.killed("test_no_input_after_desk_focus_recheck", "revoked Core focus reached receiver",
                    patch.object(FocusPolicy, "input_sequence",
                                 lambda *args, **kwargs: nullcontext(lambda write: write())))


@unittest.skipUnless(os.environ.get("WENDER_G05_COMPARE_PARENT"), "requires source checkout and parent pin")
class DefaultOffParity(unittest.TestCase):
    def test_parent_wire_receipt_and_driver_parity(self):
        import subprocess
        from types import ModuleType
        import wender.learn.chrome_driver as driver_module

        root = Path(__file__).resolve().parents[1]
        parent = "1c04f1d71eae8a8d7e74e50ed71eb1200306ff35"
        def historical(name):
            mod = ModuleType(name)
            mod.__package__ = name.rpartition(".")[0]
            path = name.replace(".", "/") + ".py"
            code = subprocess.check_output(["git", "show", parent + ":" + path], cwd=root)
            exec(compile(code, parent + ":" + path, "exec"), mod.__dict__)
            return mod

        parent_exec = historical("wender.act.cdp_executor")
        parent_driver = historical("wender.learn.chrome_driver")
        parent_driver.cdp_executor = parent_exec

        def exercise(executor, driver, mode):
            from tests.test_jq2a_m2_c2_focus_executor_implementation import FakeCDP
            cdp = FakeCDP("Runtime.callFunctionOn" if mode == "lost" else None)
            before = node()
            after = node(attrs=(("selected", "true"),))
            token = "a" * 32
            action = dict(op="click", target=before["id"], attempt_token=token,
                          expect={"target_states": {"selected": "true"}})
            pre = node(backend=42) if mode == "replaced" else before
            frames = iter([[pre], [before if mode == "unchanged" else after]])
            try:
                if mode == "driver":
                    with patch.object(driver.ax, "raw_tree", return_value=[]), \
                         patch.object(driver.ax, "prune", side_effect=[[before], [pre], [after]]), \
                         patch.object(driver.ax, "release"):
                        receipt = driver.ChromeDriver(cdp, "s1", "").act(action)
                else:
                    receipt = executor.run_ax_action(cdp, "s1", [before], action, lambda: next(frames),
                                                     retries=1, wait_ms=0)
            except executor.ActionError as exc:
                receipt = {"error": str(exc)}
            return receipt, cdp.calls

        for mode in ("positive", "lost", "replaced", "unchanged", "driver"):
            with self.subTest(mode=mode):
                results = []
                for executor, driver in ((parent_exec, parent_driver), (cdp_executor, driver_module)):
                    with tempfile.TemporaryDirectory() as state, patch.dict(
                            os.environ, {"WENDER_DISPATCH_STATE_DIR": state}):
                        results.append(exercise(executor, driver, mode))
                        self.assertEqual(list(Path(state).iterdir()), [])
                self.assertEqual(*results)
                if mode == "replaced":
                    self.assertEqual(len(results[1][1]), 3)
