"""Offline regressions for the ViewPoint-owned Wender episode."""

from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

AGENTS = Path(__file__).resolve().parents[1]
VENDOR = AGENTS.parent / "components"
sys.path.insert(0, str(AGENTS))

from metaviewer_agents.wender_episode import (
    ViewPointEpisode, ViewPointScopeError, ViewPointSettings, run_viewpoint_episode,
)

BLOCKED_VSERVE = """\
import json
import os
import sys
import time
from pathlib import Path

request = json.loads(sys.stdin.readline())
assert request["op"] == "hello"
result = dict(schema="ve.vserve.hello/v1", capabilities=["describe", "frame_raw"],
              raw_shm=True, frame_raw=True, ring=False, max_control_line_bytes=65536,
              max_frame_bytes=33554432, max_sessions=16)
print(json.dumps(dict(schema="ve.vserve.reply/v1", request_id=request["request_id"],
                      op="hello", ok=True, rc=0, code="OK", detail={}, result=result)), flush=True)
assert json.loads(sys.stdin.readline())["op"] == "describe"
Path("pid").write_text(str(os.getpid()))
Path("pid").rename("blocked")
while True:
    time.sleep(1)
"""


class Describer:
    def __init__(self):
        self.calls = 0

    def describe(self, frame, *, prev=None):
        self.calls += 1
        return {"changed": prev is not None and prev["sha256_rgb24"] != frame["sha256_rgb24"],
                "changed_regions": []}


class Browser:
    def __init__(self, wait):
        self.wait = wait

    def wait_event(self, method, *, session_id, timeout):
        return self.wait(method, session_id, timeout)


class EpisodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(sys, "path", [str(VENDOR / "wender-agent"), *sys.path]), \
                patch.object(sys, "dont_write_bytecode", True):
            from wender.learn import cu_loop
            from wender.perceive.cdp_pipe import CdpError
        cls.cu = cu_loop
        cls.CdpError = CdpError

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir="/dev/shm")))
        self.enterContext(patch.dict(os.environ, {"MV_WENDER_READINESS": "0", "MV_WENDER_WARM_BRIDGE": "0"}))

    def capsule(self, *, frame_count=2):
        rows = []
        for index in range(frame_count):
            path = f"frame-{index}.png"
            (self.root / path).write_bytes(self.cu._encode_png(bytes([index]) * 48, 4, 4))
            rows.append({"seq": index, "png": path})
        (self.root / "index.json").write_text(json.dumps(rows))
        return self.cu.FakeCapsule(self.root)

    def scope(self, capsule, **kwargs):
        return ViewPointEpisode(capsule, seat_id="seat", trust_domain="domain", **kwargs)

    def run_episode(self, capsule, *, episode=None, seat_id="seat", trust_domain="domain",
                    kind="key", describer=None, trace=None, **kwargs):
        action = {"kind": kind}
        if kind == "key":
            action["keysym"] = "Return"
        decision = {"schema": "cu.action/v1", "observation": "fixture", "action": action,
                    "expectation": {"kind": "none"}, "confidence": 1}
        options = {"max_steps": 1, "max_ms": 4000, "after_timeout_ms": 30, **kwargs}
        return run_viewpoint_episode(
            capsule, describer or Describer(), self.cu.ReplayDecider(
                [decision] * options["max_steps"]),
            episode=episode, seat_id=seat_id, trust_domain=trust_domain,
            goal="fixture", trace=trace or io.StringIO(), pixel_only=True, **options)

    def test_off_scope_authenticates_and_preserves_cold_result_and_trace(self):
        capsule = self.capsule()
        scope = self.scope(capsule, settings=ViewPointSettings())
        cold, scoped = Describer(), Describer()
        cold_trace, scoped_trace = io.StringIO(), io.StringIO()
        with patch("time.monotonic_ns", return_value=7):
            baseline = self.run_episode(capsule, kind="done", describer=cold,
                                        trace=cold_trace, clock=lambda: 0)
            with patch.dict(os.environ, {"MV_WENDER_READINESS": "1", "MV_WENDER_WARM_BRIDGE": "1"}):
                for overrides in ({"seat_id": "foreign"}, {"trust_domain": "foreign"}):
                    with self.assertRaisesRegex(ViewPointScopeError, "mismatch"):
                        self.run_episode(capsule, episode=scope, **overrides)
                with self.assertRaisesRegex(ViewPointScopeError, "mismatch"):
                    self.run_episode(self.capsule(), episode=scope)
                configured = self.run_episode(capsule, episode=scope, kind="done", describer=scoped,
                                              trace=scoped_trace, clock=lambda: 0)
        self.assertEqual((baseline, cold_trace.getvalue(), cold.calls),
                         (configured, scoped_trace.getvalue(), scoped.calls))
        with self.assertRaisesRegex(ViewPointScopeError, "fenced"):
            self.run_episode(capsule, episode=scope)

    def test_environment_opt_in_requires_a_scope(self):
        capsule = self.capsule()
        with patch.dict(os.environ, {"MV_WENDER_READINESS": "1"}):
            with self.assertRaisesRegex(ViewPointScopeError, "authenticated"):
                self.run_episode(capsule)
        self.assertEqual(capsule.inputs, [])

    def test_matching_boundary_signal_does_not_verify_an_unchanged_frame(self):
        capsule = self.capsule(frame_count=1)

        class Clock:
            now = 0.0

            def __call__(self):
                return self.now

            def sleep(self, seconds):
                self.now += seconds

        clock = Clock()
        tokens = []
        deadlines = []
        waits = []

        def wait(method, session, timeout):
            waits.append((method, session, len(capsule.inputs), threading.current_thread()))
            stale = len(waits) == 1
            if not stale:
                clock.now = deadlines[-1]
            return {"params": {"name": "ready", "payload": json.dumps(
                {"run": "stale" if stale else tokens[-1], "owner": 1})}}

        browser = Browser(wait)

        def arm(token, deadline):
            tokens.append(token)
            deadlines.append(deadline)
            return browser, "session", "ready"

        with patch.dict(os.environ, {"MV_WENDER_READINESS": "1"}):
            scope = self.scope(capsule, arm_readiness=arm)
        result = self.run_episode(capsule, episode=scope, clock=clock, sleep=clock.sleep)
        self.assertEqual(result["readiness"], {"signalled": 1, "deadline_expired": 0, "errors": {}})
        self.assertEqual([row[:3] for row in waits], [("Runtime.bindingCalled", "session", 1)] * 2)
        self.assertIs(waits[0][3], waits[1][3])
        self.assertEqual(result["verified_ok"], 0)
        self.assertIsNone(result["failure"])

    def test_real_clock_expiry_allows_next_step_to_signal(self):
        capsule = self.capsule(frame_count=3)
        tokens = []
        waits = []

        def wait(method, session, timeout):
            waits.append((session, len(capsule.inputs)))
            if len(tokens) == 1:
                time.sleep(timeout)
                raise self.CdpError(f"timeout waiting for event {method}")
            return {"params": {"name": "ready", "payload": json.dumps(
                {"run": tokens[-1], "owner": 1})}}

        browser = Browser(wait)

        def arm(token, deadline):
            tokens.append(token)
            return browser, "session", "ready"

        scope = self.scope(capsule, settings=ViewPointSettings(browser_readiness=True),
                           arm_readiness=arm)
        result = self.run_episode(capsule, episode=scope, max_steps=2, after_timeout_ms=100)
        self.assertEqual(result["readiness"], {"signalled": 1, "deadline_expired": 1, "errors": {}})
        self.assertEqual(waits, [("session", 1), ("session", 2)])
        self.assertEqual(result["verified_ok"], 2)
        self.assertIsNone(result["failure"])

    def test_setup_and_dispatch_consume_the_readiness_window(self):
        capsule = self.capsule()
        now = 0.0
        step_deadline = None
        browser = Browser(Mock(side_effect=AssertionError("budget already spent")))
        dispatch = capsule.input

        def arm(token, deadline):
            nonlocal now, step_deadline
            now = deadline / 2
            step_deadline = deadline
            return browser, "session", "ready"

        def send(action):
            nonlocal now
            now = step_deadline
            return dispatch(action)

        scope = self.scope(capsule, settings=ViewPointSettings(browser_readiness=True),
                           arm_readiness=arm)
        capsule.input = send
        result = self.run_episode(capsule, episode=scope, clock=lambda: now)
        browser.wait.assert_not_called()
        self.assertEqual(result["readiness"], {"signalled": 0, "deadline_expired": 1, "errors": {}})
        self.assertEqual(result["verified_ok"], 1)

    def test_fence_after_loop_returns_a_scope_failure(self):
        capsule = self.capsule()
        scope = self.scope(capsule)
        run_loop = self.cu.run_loop

        def run_then_fence(*args, **kwargs):
            result = run_loop(*args, **kwargs)
            scope.fence()
            return result

        with patch.object(self.cu, "run_loop", side_effect=run_then_fence):
            result = self.run_episode(capsule, episode=scope, kind="done",
                                      goal_check=lambda frame: True)
        self.assertEqual(result["failure"]["error_class"], "ViewPointScopeError")
        self.assertEqual(result["stop_reason"], "failure")
        self.assertEqual(result["outcome"], "stopped")
        self.assertEqual(result["goal_evidence"], "not_reached")
        self.assertFalse(result["goal_verified"])

    def test_stalled_setup_and_detach_fall_back_to_readback(self):
        def detached(method, session, timeout):
            raise self.CdpError("session detached")

        browser = Browser(detached)
        release = threading.Event()
        self.addCleanup(release.set)

        def stalled(token, deadline):
            release.wait(2)
            return browser, "session", "ready"

        for arm, error in ((stalled, "setup:TimeoutError"),
                           (lambda token, deadline: (browser, "session", "ready"), "wait:CdpError")):
            with self.subTest(error=error):
                capsule = self.capsule()
                scope = self.scope(capsule, settings=ViewPointSettings(browser_readiness=True),
                                   arm_readiness=arm)
                start = time.monotonic()
                result = self.run_episode(capsule, episode=scope)
                self.assertLess(time.monotonic() - start, 1)
                self.assertEqual(result["readiness"]["errors"], {error: 1})
                self.assertEqual(result["verified_ok"], 1)
                self.assertIsNone(result["failure"])
                self.assertEqual(len(capsule.inputs), 1)

    def test_fence_and_stop_wake_a_blocked_readiness_wait(self):
        for stop in (False, True):
            with self.subTest(stop=stop):
                capsule = self.capsule()
                entered, release = threading.Event(), threading.Event()
                stopped = []

                def wait(method, session, timeout):
                    entered.set()
                    release.wait(3)
                    raise self.CdpError("session detached")

                browser = Browser(wait)
                scope = self.scope(capsule, settings=ViewPointSettings(browser_readiness=True),
                                   arm_readiness=lambda token, deadline: (browser, "session", "ready"))
                with ThreadPoolExecutor(max_workers=1) as pool:
                    run = pool.submit(self.run_episode, capsule, episode=scope, after_timeout_ms=2500)
                    try:
                        self.assertTrue(entered.wait(1))
                        if stop:
                            scope.stop(lambda: stopped.append(True))
                        else:
                            scope.fence()
                        result = run.result(timeout=1)
                    finally:
                        release.set()
                self.assertEqual(stopped, [True] if stop else [])
                self.assertEqual(result["failure"]["error_class"], "ViewPointScopeError")
                self.assertEqual((result["verified_ok"], len(capsule.inputs)), (0, 1))

    def test_interrupted_activation_releases_capsule(self):
        capsule = self.capsule()
        scope = self.scope(capsule)
        with patch.object(self.cu, "run_loop", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_episode(capsule, episode=scope)
        with self.assertRaisesRegex(ViewPointScopeError, "fenced"):
            self.run_episode(capsule, episode=scope)
        result = self.run_episode(capsule, episode=self.scope(capsule), kind="done")
        self.assertEqual(result["stop_reason"], "done")

    def test_warm_env_uses_pinned_describer(self):
        capsule = self.capsule()
        with patch.dict(os.environ, {"MV_WENDER_WARM_BRIDGE": "1"}):
            scope = self.scope(capsule)
        cold = self.cu.BridgeDescriber(VENDOR / "vision-engine", marks=False)
        result = self.run_episode(capsule, episode=scope, describer=cold, kind="done")
        self.assertIsNone(result["failure"], result)
        self.assertEqual(result["stop_reason"], "done")
        with self.assertRaisesRegex(ViewPointScopeError, "fenced"):
            self.run_episode(capsule, episode=scope, describer=cold, kind="done")

    def blocked_describer(self, *, timeout):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.root)))
        package = root / "vadapt"
        package.mkdir()
        (package / "__init__.py").touch()
        (package / "vserve.py").write_text(BLOCKED_VSERVE)
        return self.cu.BridgeDescriber(root, marks=False, timeout=timeout), root / "blocked"

    def assert_reaped(self, pid):
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)

    def test_warm_fence_and_stop_reap_blocked_child(self):
        for stop in (False, True):
            with self.subTest(stop=stop):
                capsule = self.capsule()
                scope = self.scope(capsule, settings=ViewPointSettings(warm_bridge=True))
                cold, blocked = self.blocked_describer(timeout=5)
                stopped = []

                with ThreadPoolExecutor(max_workers=1) as pool:
                    run = pool.submit(self.run_episode, capsule, episode=scope, describer=cold,
                                      max_ms=6000)
                    try:
                        deadline = time.monotonic() + 2
                        while not blocked.is_file() and not run.done() and time.monotonic() < deadline:
                            time.sleep(0.01)
                        pid = int(blocked.read_text())
                        os.kill(pid, 0)

                        def stop_capsule():
                            self.assert_reaped(pid)
                            stopped.append(True)

                        if stop:
                            scope.stop(stop_capsule)
                        else:
                            scope.fence()
                            self.assert_reaped(pid)
                        result = run.result(timeout=2)
                    finally:
                        scope.fence()

                self.assertEqual(stopped, [True] if stop else [])
                self.assertEqual(result["failure"]["stage"], "describe")
                self.assertEqual(result["failure"]["error_class"], "VisionBridgeError")
                self.assertEqual(result["stop_reason"], "failure")
                self.assertEqual(capsule.inputs, [])

    def test_warm_provider_timeout_reaps_child_and_reports_failure(self):
        capsule = self.capsule()
        scope = self.scope(capsule, settings=ViewPointSettings(warm_bridge=True))
        cold, blocked = self.blocked_describer(timeout=1)
        result = self.run_episode(capsule, episode=scope, describer=cold)
        self.assert_reaped(int(blocked.read_text()))
        self.assertEqual(result["failure"]["stage"], "describe")
        self.assertEqual(result["failure"]["error_class"], "VisionBridgeError")
        self.assertEqual(result["stop_reason"], "timeout")
        self.assertEqual(capsule.inputs, [])

    def test_warm_opt_in_rejects_non_bridge_describer_before_capture(self):
        capsule = self.capsule()
        scope = self.scope(capsule, settings=ViewPointSettings(warm_bridge=True))
        with patch.object(capsule, "frame", wraps=capsule.frame) as frame:
            with self.assertRaisesRegex(ViewPointScopeError, "standard cold describer"):
                self.run_episode(capsule, episode=scope)
            frame.assert_not_called()
        self.assertEqual(capsule.inputs, [])
