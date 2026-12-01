"""Validate evidence from the capsule owner's private LV-TAP route."""

from hashlib import sha256
import json
import re
import time
import uuid

from .tools import observe

_MAX_FRAME_BYTES = 256 * 1024 * 1024  # Core's RGB byte ceiling.
_CAPTURE_FIELDS = ("capture_id", "producer_seq", "core_generation",
                   "observed_at_mono_ns", "boot_id", "transport_sha256",
                   "raw_stride", "canonical_rgb24_sha256")


class CaptureRefusal(ValueError):
    def __init__(self, reason, *, after_dispatch=False):
        super().__init__(reason)
        self.receipt = {
            "reason": reason,
            "retry_after": None,
            "next_command": "reconcile_readonly" if after_dispatch else "diagnose_readonly",
        }


def _hex(value, size):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{" + str(size) + "}", value) is not None


def _uint(value, bits=64):
    return type(value) is int and 0 <= value < 2**bits


def _raw_rgb_digest(data, width, height, stride, order):
    packed = width * 4
    if (not _uint(stride, 32) or stride < packed or order not in ("RGBA", "BGRA")
            or type(data) is not bytes or len(data) != stride * height
            or len(data) > _MAX_FRAME_BYTES):
        return None
    digest = sha256()
    red, blue = (0, 2) if order == "RGBA" else (2, 0)
    rgb = bytearray(width * 3)
    for start in range(0, len(data), stride):
        row = data[start:start + packed]
        if row[3::4].count(255) != width:
            return None
        rgb[0::3], rgb[1::3], rgb[2::3] = row[red::4], row[1::4], row[blue::4]
        digest.update(rgb)
    return digest.hexdigest()


class CaptureBindingCapsule:
    """Project owner-attested capture receipts through the pinned Wender loop.

    The host owner supplies capture(request, state=..., timeout=..., cancelled=...)
    and dispatch(action, binding, timeout=..., cancelled=...), along with the
    authenticated Core tool client and owned surface identity. Core readback
    uses the existing observe tool. The capture returns a Wender frame,
    private metadata, and raw payload. The owner keeps the frame immutable through perception and
    enforces request, actuator and read fences in its own clock domain.
    """

    def __init__(self, capsule, owner, episode, timeout):
        self._capsule = capsule
        self._owner = owner
        self._episode = episode
        self.timeout = min(getattr(capsule, "timeout", timeout), timeout)
        self._surface = owner.surface_id
        self._baseline = None
        self._accepted = None
        self._pending_attempt = None
        self._dispatch = None
        self._seen = set()
        self.receipts = []
        self.refusal = None

    def __getattr__(self, name):
        return getattr(self._capsule, name)

    def _refuse(self, reason, *, after_dispatch=None):
        if after_dispatch is None:
            after_dispatch = self._pending_attempt is not None
        error = CaptureRefusal(reason, after_dispatch=after_dispatch)
        self.refusal = error.receipt
        raise error

    def _active(self, *, after_dispatch=None):
        self._episode._check_owner()
        if self._episode._fenced.is_set():
            self._refuse("capture_revoked", after_dispatch=after_dispatch)

    def _check_fresh_capture(self, capture):
        """Compare against the last published capture while holding the episode lock."""
        before = self._baseline
        if capture["capture_id"] in self._seen or (before is not None and (
                capture["boot_id"] != before["boot_id"]
                or capture["producer_seq"] <= before["producer_seq"]
                or capture["core_generation"] <= before["core_generation"]
                or capture["observed_at_mono_ns"] <= before["observed_at_mono_ns"])):
            self._refuse("capture_stale_or_reordered")

    def input(self, action):
        with self._episode._wake:
            self._active()
            if self._pending_attempt is not None:
                self._refuse("dispatch_unsettled")
            if self._baseline is None:
                self._refuse("baseline_missing")
            baseline = self._baseline
            # Once the owner can see this token, only bound settlement can release it.
            self._pending_attempt = attempt_token = uuid.uuid4().hex
        binding = {
            "attempt_token": attempt_token,
            "baseline_capture_id": baseline["capture_id"],
            "baseline_producer_seq": baseline["producer_seq"],
            "baseline_canonical_rgb24_sha256": baseline["canonical_rgb24_sha256"],
            "baseline_observed_at_mono_ns": baseline["observed_at_mono_ns"],
            "baseline_boot_id": baseline["boot_id"],
            "baseline_core_generation": baseline["core_generation"],
            "baseline_request_id": baseline["request_id"],
            "baseline_observation_id": baseline["observation_id"],
        }
        sent = time.monotonic_ns()
        try:
            ack = self._owner.dispatch(
                action, dict(binding), timeout=self.timeout, cancelled=self._episode._fenced)
        except Exception:
            # Even an unexpected owner exception can follow an applied action.
            self._active()
            self._refuse("dispatch_boundary_unproven")
        received = time.monotonic_ns()
        with self._episode._wake:
            self._active()
            if not isinstance(ack, dict) or any(ack.get(key) != value for key, value in binding.items()):
                self._refuse("dispatch_baseline_mismatch")
            stamp, watermark = ack.get("input_mono_ns"), ack.get("last_seq_before")
            if (ack.get("boot_id") != baseline["boot_id"] or not _uint(stamp)
                    or not sent <= stamp <= received or baseline["observed_at_mono_ns"] >= stamp
                    or not _uint(watermark) or watermark < baseline["producer_seq"]):
                self._refuse("dispatch_boundary_unproven")
            self._dispatch = dict(binding, input_mono_ns=stamp, last_seq_before=watermark)
        return {"input_mono_ns": stamp}

    def frame(self, *, state=True):
        with self._episode._wake:
            self._active()
            dispatch = self._dispatch
            pending_attempt = self._pending_attempt
            if pending_attempt is not None and dispatch is None:
                self._refuse("dispatch_unsettled")
        request = {"request_id": uuid.uuid4().hex, "observation_id": uuid.uuid4().hex,
                   "surface_id": self._surface}
        if dispatch is not None:
            request.update(attempt_token=dispatch["attempt_token"],
                           baseline_capture_id=dispatch["baseline_capture_id"],
                           baseline_producer_seq=dispatch["baseline_producer_seq"],
                           last_seq=dispatch["last_seq_before"])
        timeout = self.timeout
        sent = time.monotonic_ns()
        deadline = sent + int(timeout * 1_000_000_000)
        if deadline <= sent:
            self._refuse("capture_deadline_exceeded")
        try:
            reply = self._owner.capture(
                dict(request), state=state, timeout=timeout, cancelled=self._episode._fenced)
        except Exception:
            self._active()
            self._refuse("capture_unavailable")
        received = time.monotonic_ns()
        self._active()
        if received >= deadline:
            self._refuse("capture_deadline_exceeded")
        if not isinstance(reply, tuple) or len(reply) != 3:
            self._refuse("capture_identity_invalid")
        frame, metadata, raw = reply
        if (not isinstance(frame, dict) or not isinstance(metadata, dict)
                or any(metadata.get(key) != value for key, value in request.items())):
            self._refuse("capture_request_mismatch")
        capture = {key: metadata.get(key) for key in _CAPTURE_FIELDS}
        capture_id, stamp = capture["capture_id"], capture["observed_at_mono_ns"]
        seq, generation = capture["producer_seq"], capture["core_generation"]
        boot_id = capture["boot_id"]
        digest = capture["canonical_rgb24_sha256"]
        if (not _hex(capture_id, 32) or not _uint(seq) or not _uint(generation) or generation == 0
                or not isinstance(boot_id, str) or not boot_id or not _uint(stamp)
                or not _hex(digest, 64) or not _hex(capture["transport_sha256"], 64)):
            self._refuse("capture_identity_invalid")
        if not sent < stamp <= received:
            self._refuse("capture_outside_request")
        with self._episode._wake:
            self._check_fresh_capture(capture)
        if dispatch is not None and (seq <= dispatch["last_seq_before"]
                                     or stamp <= dispatch["input_mono_ns"]):
            self._refuse("capture_precedes_dispatch")
        width, height = frame.get("width"), frame.get("height")
        if not _uint(width, 32) or not _uint(height, 32) or not width or not height:
            self._refuse("capture_geometry_invalid")
        raw_digest = _raw_rgb_digest(raw, width, height, capture["raw_stride"],
                                     metadata.get("channel_order"))
        if raw_digest is None:
            self._refuse("capture_raw_layout_invalid")
        if sha256(raw).hexdigest() != capture["transport_sha256"] or raw_digest != digest:
            self._refuse("capture_digest_mismatch")
        remaining_ms = (deadline - time.monotonic_ns()) // 1_000_000
        if remaining_ms < 1:
            self._refuse("capture_deadline_exceeded")
        try:
            committed = observe(self._surface, client=self._owner.core_client,
                                timeout_ms=remaining_ms)["frame_ref"]
        except Exception:
            self._active()
            self._refuse("capture_core_commit_unavailable")
        if (committed["tick"] != seq or committed["generation"] != generation
                or committed["sha256"] != digest or committed["width"] != width
                or committed["height"] != height
                or frame.get("seq") != seq or frame.get("capture_mono_ns") != stamp
                or frame.get("sha256_rgb24") != digest):
            self._refuse("capture_core_commit_mismatch")
        with self._episode._wake:
            self._active()
            if time.monotonic_ns() >= deadline:
                self._refuse("capture_deadline_exceeded")
            if self._dispatch is not dispatch or self._pending_attempt != pending_attempt:
                self._refuse("capture_attempt_changed", after_dispatch=True)
            # Another read can publish while this read waits for Core.
            self._check_fresh_capture(capture)
            self._seen.add(capture_id)
            accepted = {**request, **capture}
            self._baseline = accepted
            if dispatch is not None:
                self._accepted = {**dispatch, **accepted}
        return frame

    def validate_description(self, frame, result):
        expected = (frame["sha256_rgb24"], frame["width"], frame["height"])
        if not isinstance(result, dict) or (
                result.get("frame_sha256"), result.get("width"), result.get("height")) != expected:
            self._refuse("capture_description_mismatch")
        table = result.get("element_table")
        if table is not None and (
                not isinstance(table, dict) or table.get("schema") != "vqa.element-table/v1"
                or (table.get("frame_sha256"), table.get("width"), table.get("height")) != expected):
            self._refuse("capture_element_table_mismatch")
        return result

    def describe_with(self, describer):
        binding = self

        class BoundDescriber:
            def __getattr__(self, name):
                return getattr(describer, name)

            def describe(self, frame, *, prev=None):
                result = describer.describe(frame, prev=prev)
                return binding.validate_description(frame, result)

        return BoundDescriber()

    def trace(self, underlying):
        """Attach the exact capture consumed by Wender's completed step."""
        binding = self

        class BoundTrace:
            def write(self, data):
                entry = json.loads(data)
                if entry.get("input") is None:
                    return underlying.write(data)
                with binding._episode._wake:
                    binding._active(after_dispatch=True)
                    capture = binding._accepted
                    if (capture is None or entry["input"] != {
                            "input_mono_ns": capture["input_mono_ns"]}
                            or entry["frame"]["seq"] != capture["baseline_producer_seq"]
                            or entry["frame"]["sha256_rgb24"] != capture["baseline_canonical_rgb24_sha256"]
                            or entry["after"]["seq"] != capture["producer_seq"]
                            or entry["after"]["sha256_rgb24"] != capture["canonical_rgb24_sha256"]):
                        binding._refuse("capture_settlement_mismatch", after_dispatch=True)
                    entry["capture_binding"] = capture
                    written = underlying.write(json.dumps(entry, separators=(",", ":")) + "\n")
                    binding.receipts.append(capture)
                    binding._dispatch = None
                    binding._accepted = None
                    binding._pending_attempt = None
                    return written

            def flush(self):
                underlying.flush()

        return BoundTrace()

    def result(self, episode_result):
        if self.refusal is None and self._episode._fenced.is_set():
            self.refusal = CaptureRefusal(
                "capture_revoked", after_dispatch=self._pending_attempt is not None).receipt
        if self.refusal is not None:
            episode_result.update(goal_verified=False, goal_evidence="not_reached")
            # Wender counts a step before the trace sink confirms settlement.
            published = {receipt["input_mono_ns"] for receipt in self.receipts}
            for attempt in episode_result["attempts"]:
                if attempt.get("receipt") and attempt["receipt"]["input_mono_ns"] not in published:
                    if attempt["verify"]["ok"]:
                        episode_result["verified_ok"] -= 1
                    attempt["verify"].update(ok=False, detail=self.refusal["reason"])
        return {"receipts": self.receipts, "refusal": self.refusal}
