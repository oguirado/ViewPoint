"""Offline regressions for the ViewPoint-owned Wender episode."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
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
from metaviewer_agents.capture_binding import CaptureBindingCapsule, CaptureRefusal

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
                "changed_regions": [], "frame_sha256": frame["sha256_rgb24"],
                "width": frame["width"], "height": frame["height"]}


class Browser:
    def __init__(self, wait):
        self.wait = wait

    def wait_event(self, method, *, session_id, timeout):
        return self.wait(method, session_id, timeout)


class OwnedRawFixture:
    surface_id = "fixture-surface"

    def __init__(self, capsule, change=None, equal_pixels=False):
        self.capsule = capsule
        self.change = change
        self.equal_pixels = equal_pixels
        self.reads = 0
        self.last_seq = 0
        self.commit = None
        self.core_client = Mock()
        self.core_client.request.side_effect = self.core_response
        self.queued = threading.Event()
        self.release = threading.Event()

    def dispatch(self, action, binding, *, timeout, cancelled):
        receipt = self.capsule.input(action)
        ack = {**binding, **receipt, "last_seq_before": self.last_seq, "boot_id": "fixture-boot"}
        if self.change == "dispatch-baseline":
            ack["baseline_canonical_rgb24_sha256"] = "0" * 64
        if self.change == "dispatch-watermark":
            ack["last_seq_before"] += 1
        return ack

    def capture(self, request, *, state, timeout, cancelled):
        self.reads += 1
        stamp = time.monotonic_ns()
        seq = self.reads
        value = int(self.reads > 1 and not self.equal_pixels)
        # Each opaque RGBA row has transport padding that is excluded from RGB24.
        raw = (bytes([value, value, value, 255]) * 4 + b"pad!") * 4
        rgb_digest = sha256(bytes([value]) * 48).hexdigest()
        capture = {
            **request, "capture_id": f"{seq:032x}", "producer_seq": seq,
            "core_generation": seq + 10, "boot_id": "fixture-boot",
            "observed_at_mono_ns": stamp, "canonical_rgb24_sha256": rgb_digest,
            "transport_sha256": sha256(raw).hexdigest(), "raw_stride": 20,
            "channel_order": "RGBA",
        }
        self.commit = {"schema": "frame_ref/v0.2", "surface_id": self.surface_id,
                       "tick": seq, "generation": seq + 10, "sha256": rgb_digest,
                       "format": "rgb24", "width": 4, "height": 4,
                       "ts_ns": seq, "capture_us": 0, "ramws_path": "/dev/shm/fixture/frame"}
        frame = {"path": str(self.capsule.directory / f"frame-{value}.png"),
                 "sha256_rgb24": rgb_digest, "width": 4, "height": 4, "seq": seq,
                 "generation": "fixture-stream", "capture_mono_ns": stamp}
        self.last_seq = seq
        if self.reads == 2:
            if self.change == "wrong-tick":
                self.commit["tick"] += 1
            if self.change == "wrong-generation":
                self.commit["generation"] += 1
            if self.change == "stale-equal":
                capture["producer_seq"] = 1
            if self.change == "older-tick":
                capture["producer_seq"] = 0
            if self.change == "before-request":
                capture["observed_at_mono_ns"] = 0
            if self.change == "wrong-stride":
                capture["raw_stride"] = 16
            if self.change == "transport-padding":
                raw = raw[:-1] + b"?"
            if self.change == "swapped-baseline":
                capture["baseline_capture_id"] = "9" * 32
            if self.change == "foreign-attempt":
                capture["attempt_token"] = "9" * 32
            if self.change == "foreign-surface":
                self.commit["surface_id"] = "foreign"
            if self.change == "revoked":
                self.queued.set()
                if not self.release.wait(timeout=2):
                    raise TimeoutError("fixture did not release the queued capture")
        return frame, capture, raw

    def core_response(self, call, expected_schema, *, timeout_ms):
        return {"schema": expected_schema, "request_id": call["request_id"],
                "op": call["op"], "status": "ok", "observation": {
                    "schema": "observation/v0.2", "frame_ref": dict(self.commit)}}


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

    def test_lv_tap_accepts_distinct_capture_of_identical_pixels(self):
        capsule = self.capsule()
        owner = OwnedRawFixture(capsule, equal_pixels=True)
        trace = io.StringIO()
        bound = self.scope(capsule, capture_binding=owner)
        result = self.run_episode(capsule, episode=bound, trace=trace)
        self.assertIsNone(result["failure"])
        self.assertEqual(result["verified_ok"], 0)
        self.assertIsNone(result["lv_tap"]["refusal"])
        receipt, = result["lv_tap"]["receipts"]
        self.assertEqual(receipt, json.loads(trace.getvalue())["capture_binding"])
        self.assertRegex(receipt["attempt_token"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(receipt["baseline_capture_id"], receipt["capture_id"])
        self.assertEqual(receipt["baseline_producer_seq"], 1)
        self.assertNotEqual(receipt["baseline_request_id"], receipt["request_id"])
        self.assertNotEqual(receipt["baseline_observation_id"], receipt["observation_id"])
        self.assertEqual(receipt["producer_seq"], owner.commit["tick"])
        self.assertEqual(receipt["core_generation"], owner.commit["generation"])
        self.assertLess(receipt["baseline_observed_at_mono_ns"], receipt["input_mono_ns"])
        self.assertLess(receipt["input_mono_ns"], receipt["observed_at_mono_ns"])
        self.assertEqual(receipt["baseline_boot_id"], receipt["boot_id"])
        self.assertEqual(receipt["baseline_canonical_rgb24_sha256"], receipt["canonical_rgb24_sha256"])
        self.assertNotEqual(receipt["transport_sha256"], receipt["canonical_rgb24_sha256"])
        self.assertEqual(receipt["raw_stride"], 20)

    def test_lv_tap_refuses_unbound_capture(self):
        for control, reason in {
            "stale-equal": "capture_stale_or_reordered",
            "wrong-tick": "capture_core_commit_mismatch",
            "wrong-generation": "capture_core_commit_mismatch",
            "dispatch-watermark": "capture_precedes_dispatch",
            "before-request": "capture_outside_request",
            "wrong-stride": "capture_raw_layout_invalid",
            "transport-padding": "capture_digest_mismatch",
            "older-tick": "capture_stale_or_reordered",
            "swapped-baseline": "capture_request_mismatch",
            "dispatch-baseline": "dispatch_baseline_mismatch",
            "foreign-attempt": "capture_request_mismatch",
            "foreign-surface": "capture_core_commit_unavailable",
        }.items():
            with self.subTest(control=control):
                capsule = self.capsule()
                owner = OwnedRawFixture(capsule, control, equal_pixels=control == "stale-equal")
                result = self.run_episode(capsule, episode=self.scope(capsule, capture_binding=owner))
                self.assertEqual(len(capsule.inputs), 1)
                self.assertFalse(result["goal_verified"])
                self.assertEqual(result["verified_ok"], 0)
                self.assertEqual(result["lv_tap"], {"receipts": [], "refusal": {
                    "reason": reason, "retry_after": None, "next_command": "reconcile_readonly"}})

    def test_lv_tap_refuses_perception_bound_to_another_raster(self):
        class StaleTable(Describer):
            def describe(self, frame, *, prev=None):
                description = super().describe(frame, prev=prev)
                if prev is not None:
                    description["element_table"] = {
                        "schema": "vqa.element-table/v1", "width": frame["width"],
                        "height": frame["height"], "frame_sha256": prev["sha256_rgb24"],
                    }
                return description

        capsule = self.capsule()
        owner = OwnedRawFixture(capsule)
        result = self.run_episode(capsule, episode=self.scope(capsule, capture_binding=owner),
                                  describer=StaleTable())
        self.assertEqual(result["lv_tap"]["refusal"]["reason"], "capture_element_table_mismatch")
        self.assertEqual(result["lv_tap"]["receipts"], [])
        self.assertFalse(result["goal_verified"])

    def test_lv_tap_never_resends_after_lost_dispatch_ack(self):
        capsule = self.capsule()
        owner = OwnedRawFixture(capsule)
        dispatch = owner.dispatch

        def lose_ack(*args, **kwargs):
            dispatch(*args, **kwargs)
            raise OSError("ack lost after input")

        owner.dispatch = Mock(side_effect=lose_ack)
        bound = CaptureBindingCapsule(capsule, owner, self.scope(capsule), timeout=1)
        bound.frame()
        action = {"kind": "key", "keysym": "Return"}
        with self.assertRaisesRegex(CaptureRefusal, "^dispatch_boundary_unproven$"):
            bound.input(action)
        with self.assertRaises(CaptureRefusal) as retry:
            bound.input(action)
        self.assertEqual(len(capsule.inputs), 1)
        owner.dispatch.assert_called_once()
        self.assertEqual(retry.exception.receipt, {
            "reason": "dispatch_unsettled", "retry_after": None,
            "next_command": "reconcile_readonly",
        })
        with self.assertRaisesRegex(CaptureRefusal, "^dispatch_unsettled$"):
            bound.frame()
        self.assertEqual(owner.reads, 1)

    def test_lv_tap_preserves_reconciliation_for_owner_runtime_error(self):
        capsule = self.capsule()
        owner = OwnedRawFixture(capsule)
        dispatch = owner.dispatch

        def raise_after_input(*args, **kwargs):
            dispatch(*args, **kwargs)
            raise RuntimeError("owner failed after input")

        owner.dispatch = raise_after_input
        result = self.run_episode(capsule, episode=self.scope(capsule, capture_binding=owner))
        self.assertEqual(len(capsule.inputs), 1)
        self.assertFalse(result["goal_verified"])
        self.assertEqual(result["lv_tap"], {"receipts": [], "refusal": {
            "reason": "dispatch_boundary_unproven", "retry_after": None,
            "next_command": "reconcile_readonly",
        }})

    def test_lv_tap_refuses_late_capture_or_core_commit(self):
        for late_stage in ("capture", "readback", None):
            with self.subTest(late_stage=late_stage):
                capsule = self.capsule()
                owner = OwnedRawFixture(capsule)
                capture = owner.capture
                now_ns = 1_000_000_000

                def timed_capture(*args, **kwargs):
                    nonlocal now_ns
                    now_ns += 30_000_000
                    reply = capture(*args, **kwargs)
                    if late_stage == "capture":
                        now_ns += 80_000_000
                    return reply

                def timed_readback(*args, **kwargs):
                    nonlocal now_ns
                    now_ns += 80_000_000 if late_stage == "readback" else 69_000_000
                    return owner.core_response(*args, **kwargs)

                owner.capture = timed_capture
                owner.core_client.request.side_effect = timed_readback
                bound = CaptureBindingCapsule(capsule, owner, self.scope(capsule), timeout=0.1)
                with patch("time.monotonic_ns", side_effect=lambda: now_ns):
                    if late_stage is None:
                        self.assertEqual(bound.frame()["seq"], 1)
                    else:
                        with self.assertRaises(CaptureRefusal) as refusal:
                            bound.frame()
                        self.assertEqual(refusal.exception.receipt, {
                            "reason": "capture_deadline_exceeded", "retry_after": None,
                            "next_command": "diagnose_readonly",
                        })
                if late_stage == "capture":
                    owner.core_client.request.assert_not_called()
                else:
                    self.assertEqual(owner.core_client.request.call_args.kwargs["timeout_ms"], 70)

    def test_lv_tap_overlapping_reads_keep_the_newest_baseline_for_input(self):
        capsule = self.capsule()
        owner = OwnedRawFixture(capsule)
        owner.dispatch = Mock(wraps=owner.dispatch)
        old_readback = threading.Event()
        resume_old = threading.Event()

        def readback(*args, **kwargs):
            response = owner.core_response(*args, **kwargs)
            if response["observation"]["frame_ref"]["tick"] == 1:
                old_readback.set()
                if not resume_old.wait(timeout=2):
                    raise TimeoutError("test did not resume the older Core read")
            return response

        owner.core_client.request.side_effect = readback
        bound = CaptureBindingCapsule(capsule, owner, self.scope(capsule), timeout=5)
        with ThreadPoolExecutor(max_workers=1) as worker:
            older = worker.submit(bound.frame)
            try:
                self.assertTrue(old_readback.wait(timeout=2))
                self.assertEqual(bound.frame()["seq"], 2)
            finally:
                resume_old.set()
            stale = older.exception(timeout=2)

        bound.input({"kind": "key", "keysym": "Return"})
        owner.dispatch.assert_called_once()
        baseline = owner.dispatch.call_args.args[1]
        self.assertEqual(baseline["baseline_producer_seq"], 2)
        self.assertEqual(baseline["baseline_capture_id"], f"{2:032x}")
        self.assertIsInstance(stale, CaptureRefusal)
        self.assertEqual(stale.receipt, {
            "reason": "capture_stale_or_reordered", "retry_after": None,
            "next_command": "diagnose_readonly",
        })

    def test_lv_tap_refuses_a_read_that_crosses_dispatch(self):
        capsule = self.capsule()
        owner = OwnedRawFixture(capsule)
        bound = CaptureBindingCapsule(capsule, owner, self.scope(capsule), timeout=5)
        self.assertEqual(bound.frame()["seq"], 1)
        pre_dispatch_readback = threading.Event()
        resume_read = threading.Event()

        def readback(*args, **kwargs):
            response = owner.core_response(*args, **kwargs)
            if response["observation"]["frame_ref"]["tick"] == 2:
                pre_dispatch_readback.set()
                if not resume_read.wait(timeout=2):
                    raise TimeoutError("test did not resume the pre-dispatch Core read")
            return response

        owner.core_client.request.side_effect = readback
        with ThreadPoolExecutor(max_workers=1) as worker:
            before_dispatch = worker.submit(bound.frame)
            try:
                self.assertTrue(pre_dispatch_readback.wait(timeout=2))
                bound.input({"kind": "key", "keysym": "Return"})
            finally:
                resume_read.set()
            with self.assertRaises(CaptureRefusal) as refusal:
                before_dispatch.result(timeout=2)

        self.assertEqual(refusal.exception.receipt, {
            "reason": "capture_attempt_changed", "retry_after": None,
            "next_command": "reconcile_readonly",
        })
        self.assertEqual(bound.frame()["seq"], 3)
        self.assertEqual(len(capsule.inputs), 1)

    def test_lv_tap_warm_rejects_stale_table_before_action_selection(self):
        capsule = self.capsule()
        owner = OwnedRawFixture(capsule)
        scope = self.scope(capsule, capture_binding=owner,
                           settings=ViewPointSettings(warm_bridge=True))
        cold = self.cu.BridgeDescriber(VENDOR / "vision-engine", marks=False)

        def stale_table(_describer, _engine, frame, prev):
            desc = Describer().describe(frame, prev=prev)
            desc["element_table"] = {
                "schema": "vqa.element-table/v1", "width": frame["width"],
                "height": frame["height"], "frame_sha256": "a" * 64,
            }
            return desc

        with patch.object(self.cu.WarmBridgeDescriber, "_describe_with_engine", stale_table), \
                patch.object(self.cu.ReplayDecider, "decide", autospec=True,
                             side_effect=self.cu.ReplayDecider.decide) as decide:
            result = self.run_episode(capsule, episode=scope, describer=cold)
        self.assertEqual(capsule.inputs, [])
        decide.assert_not_called()
        self.assertFalse(result["goal_verified"])
        self.assertEqual(result["lv_tap"], {"receipts": [], "refusal": {
            "reason": "capture_element_table_mismatch", "retry_after": None,
            "next_command": "diagnose_readonly",
        }})

    def test_lv_tap_discards_queued_capture_after_revocation(self):
        capsule = self.capsule()
        owner = OwnedRawFixture(capsule, "revoked")
        scope = self.scope(capsule, capture_binding=owner,
                           settings=ViewPointSettings(warm_bridge=True))
        cold = self.cu.BridgeDescriber(VENDOR / "vision-engine", marks=False)
        with ThreadPoolExecutor(max_workers=1) as worker:
            pending = worker.submit(self.run_episode, capsule, episode=scope, describer=cold)
            try:
                self.assertTrue(owner.queued.wait(timeout=2))
                child = scope._warm._engine._client._proc
                self.assertIsNone(child.poll())
                scope.stop(lambda: self.assert_reaped(child.pid))
            finally:
                owner.release.set()
            result = pending.result(timeout=2)
        self.assertFalse(result["goal_verified"])
        self.assertEqual(result["lv_tap"]["receipts"], [])
        self.assertEqual(result["lv_tap"]["refusal"]["reason"], "capture_revoked")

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
                        child = scope._warm._engine._client._proc
                        self.assertEqual(child.pid, pid)
                        self.assertIsNone(child.poll())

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
