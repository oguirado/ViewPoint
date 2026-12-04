"""G05 uses isolated Chrome and an application-owned counter and saved readback."""

from base64 import b64decode
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sqlite3
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import numpy as np

from tests.test_jq2a_m2_c2_focus_executor_implementation import (
    FakeClock, FakeFence, FakeLocks, FakeRegistry, Record,
)
from wender.act import cdp_executor
from wender.act.focus_policy import FocusPolicy
from wender.learn.chrome_driver import ChromeDriver, _png_to_frame
from wender.perceive import ax, browser, cdp_pipe
from wender.state.handles import ActorLease, FrameRef, Handle, Observation


_APP = """<!doctype html>
<button id="apply">Apply</button>
<span aria-hidden="true" id="caret" style="display:inline-block;width:4px;height:20px"></span>
<script>
const mode = new URL(location).searchParams.get('mode');
let button = document.getElementById('apply');
button.onclick = function () {
    if (mode === 'blink') {
        const caret = document.getElementById('caret');
        caret.style.background = 'black';
        setTimeout(() => caret.style.background = 'transparent', 4000);
        return;
    }
    function apply() {
        const request = new XMLHttpRequest();
        request.open('POST', '/apply', false);
        request.send();
        if (mode !== 'hidden') button.setAttribute('aria-label', 'Applied');
    }
    if (mode === 'delayed') setTimeout(apply, 150);
    else apply();
};
</script>"""


def browser_authority(connection, sid, target_id, url):
    """Build owner admission from an actual fresh browser observation."""
    connection.send("Page.enable", session_id=sid)
    connection.navigate(sid, url)
    connection.send("Page.bringToFront", session_id=sid)
    try:
        nodes = ax.prune(ax.raw_tree(connection, sid))
    finally:
        ax.release(connection, sid)
    button = next(n for n in nodes if n["role"] == "button")
    button["box"] = browser.boxes(connection, sid, [button])[button["id"]]
    viewport = connection.evaluate(sid,
        "({w:innerWidth,h:innerHeight,scroll_x:scrollX,scroll_y:scrollY})")
    png = connection.send("Page.captureScreenshot", {"format": "png"}, session_id=sid)
    pixels = _png_to_frame(b64decode(png["data"]))
    handle = Handle("cdp_tab", target_id, 1)
    frame = FrameRef.from_rgb(handle, 2, 1, np.frombuffer(pixels.data, np.uint8)
                              .reshape(pixels.height, pixels.width, 3))
    obs = Observation(handle, 2, 1, 1000000, dict(
        nodes=nodes, viewport=viewport, boot_id="private-browser-fixture",
        capture_id=uuid4().hex, producer_seq=1), frame)
    clock = FakeClock(time.monotonic_ns())
    lease = ActorLease(handle, "private-browser-test", 1, os.urandom(16), clock() + 10**10)
    registry = FakeRegistry([Record(handle, session_id=sid)])
    registry.current[target_id] = obs
    focus = FocusPolicy(registry, FakeLocks([lease]), clock=clock)
    focus.set_focus(handle, domain="cdp:" + sid, epoch=2)
    grant = focus.grant(lease, domain="cdp:" + sid)
    ports = dict(lease=lease, focus=grant, registry=registry, observation=obs,
                 focus_policy=focus, writer_fence=FakeFence(), clock=clock)
    return button, ports


@unittest.skipUnless(os.environ.get("WENDER_G05_EVIDENCE"), "run tools/scaler_g05.sh")
class TestScalerG05(unittest.TestCase):
    def test_independent_app_readback(self):
        evidence = Path(os.environ["WENDER_G05_EVIDENCE"]).resolve(strict=True)
        rows = {}
        chrome = os.environ.get("CHROME_BIN", "/usr/bin/google-chrome")
        chrome_args = cdp_pipe.chrome_args

        def isolated_chrome_args(profile, headless):
            return ["--no-sandbox", "--disable-dev-shm-usage", *chrome_args(profile, headless)]

        with tempfile.TemporaryDirectory(dir=evidence, prefix="g05-app-") as work:
            with patch.dict(os.environ, {"WENDER_DISPATCH_STATE_DIR": work}):
                with patch.object(cdp_pipe, "chrome_args", isolated_chrome_args):
                    with cdp_pipe.CdpPipe(chrome, headless=True) as connection:
                        for mode in ("lost", "delayed", "substituted", "hidden", "blink"):
                            with self.subTest(mode=mode):
                                rows[mode] = self._exercise(connection, work, mode)
            (evidence / "G05.json").write_text(json.dumps({
                "backend": "headless Chrome via CDP pipe", "oracle": "HTTP app counter and saved-file readback",
                "cases": rows,
                "duplicate_effects": sum(max(0, case["counter"] - 1) for case in rows.values()),
                "false_goals": sum(case["goal"] == "verified" and case["saved_counter"] == 0
                                   for case in rows.values()),
                "verdict": "PASS" if len(rows) == 5 else "FAIL",
            }, indent=2) + "\n")

    def _exercise(self, connection, work, mode):
        saved = Path(work) / (mode + ".json")
        saved.write_text(json.dumps({"counter": 0}))
        counter = 0

        class App(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                content = _APP.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def do_POST(self):
                nonlocal counter
                counter += 1
                staged = saved.with_suffix(".new")
                staged.write_text(json.dumps({"counter": counter}))
                staged.replace(saved)
                self.send_response(204)
                self.end_headers()

        with ThreadingHTTPServer(("127.0.0.1", 0), App) as app:
            server = Thread(target=app.serve_forever, daemon=True)
            server.start()
            try:
                return self._drive(connection, app.server_port, mode, saved, lambda: counter)
            finally:
                app.shutdown()
                server.join()

    def _drive(self, connection, port, mode, saved, counter):
        url = f"http://127.0.0.1:{port}/?mode={mode}"
        target_id = connection.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        session = connection.send("Target.attachToTarget", {"targetId": target_id, "flatten": True})["sessionId"]
        try:
            button, ports = browser_authority(connection, session, target_id, url)
            before = ports["observation"].state["nodes"]
            sends = 0

            def read():
                try:
                    return ax.prune(ax.raw_tree(connection, session))
                finally:
                    ax.release(connection, session)

            def pixels():
                result = connection.send("Page.captureScreenshot", session_id=session)
                frame = _png_to_frame(b64decode(result["data"]))
                return sha256(frame.data).hexdigest()

            def read_effect(request_id, token, baseline):
                if "counter" in baseline and mode == "hidden":
                    return None  # independent observer lost after admission
                observed = json.loads(saved.read_text())["counter"]
                if "counter" in baseline and mode == "delayed":
                    until = time.monotonic() + 2
                    while observed == baseline["counter"] and time.monotonic() < until:
                        time.sleep(.01)
                        observed = json.loads(saved.read_text())["counter"]
                return observed

            case = self

            class Fault:
                delegate = connection

                def send(self, method, params=None, *, session_id=None):
                    return connection.send(method, params, session_id=session_id)

                def send_guarded(self, method, params, *, session_id, recheck, at_write):
                    if mode == "substituted":
                        connection.evaluate(session, "button.replaceWith(button.cloneNode(true))")

                    def inspect_before_write(write):
                        nonlocal sends
                        scope = sha256(("cdp:" + target_id).encode()).hexdigest()
                        with closing(sqlite3.connect(saved.parent / "attempts.sqlite3")) as journal:
                            row = journal.execute(
                                "SELECT receipt FROM attempts JOIN dispatch_requests USING(token) "
                                "WHERE scope=? AND request_id=? AND pending=1",
                                (scope, action["request_id"]),
                            ).fetchone()
                        case.assertIsNotNone(row)
                        case.assertEqual(json.loads(row[0])["status"], "UNCERTAIN_OUTCOME")
                        at_write(write)
                        sends += 1

                    result = connection.send_guarded(method, params, session_id=session_id,
                                                     recheck=recheck, at_write=inspect_before_write)
                    if mode == "lost":
                        raise cdp_pipe.CdpError("G05 acknowledgement dropped after app save")
                    return result

            action = dict(op="click", target=button["id"], request_id=uuid4().hex)
            ports["read_effect"] = read_effect
            driver = ChromeDriver(Fault(), session, url, dispatch_authority=lambda _: ports)
            pre_pixels = pixels() if mode == "blink" else None

            def attempt():
                try:
                    return driver.act(action)
                except cdp_executor.ActionError as exc:
                    return exc.receipt

            receipt = attempt()
            self.assertEqual(attempt(), receipt)
            expected_status = {"substituted": "NOT_SENT", "delayed": "ACKNOWLEDGED"}
            self.assertEqual(receipt["status"], expected_status.get(mode, "UNCERTAIN_OUTCOME"), receipt)
            if mode == "lost":
                self.assertEqual(receipt["delivery"], "uncertain")
                self.assertEqual(receipt["next_action"], "reconcile_readonly")
                with self.assertRaisesRegex(cdp_executor.ActionError, "existing attempt holds custody"):
                    driver.act(dict(action, request_id=uuid4().hex))

            expected_counter = int(mode in ("lost", "delayed", "hidden"))
            reopened = json.loads(saved.read_text())["counter"]
            self.assertEqual((counter(), reopened, sends),
                             (expected_counter, expected_counter, int(mode != "substituted")))
            self.assertEqual(receipt["verified"], int(mode == "delayed"))
            if mode in ("lost", "delayed"):
                self.assertEqual(receipt["effect"], "verified")
            self.assertNotEqual(receipt["goal"], "verified")
            same_ax = ax.snapshot_sha(before) == ax.snapshot_sha(read())
            if mode in ("hidden", "blink"):
                self.assertTrue(same_ax)
                self.assertEqual(receipt["effect"], "uncertain")
            pixel_changed = pre_pixels != pixels() if mode == "blink" else None
            if mode == "blink":
                self.assertTrue(pixel_changed)
            return dict(status=receipt["status"], delivery=receipt["delivery"], effect=receipt["effect"],
                        goal=receipt["goal"], sends=sends, counter=counter(), saved_counter=reopened,
                        unchanged_ax=same_ax, pixels_changed=pixel_changed)
        finally:
            connection.send("Target.closeTarget", {"targetId": target_id})
