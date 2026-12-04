# @module {"id":"wa.tests.legacyvision_settle_wake_prod.native_identity","layer":2,"owner":"LEARN","deps":[],"book":"HB-WA-s4-learn"}
"""Compare the SettleWake replay tapes with a fixed, field-specific clock projection."""

from copy import deepcopy
import json
import math


def _check_timing(value):
    if type(value) not in (int, float) or value < 0 or not math.isfinite(value):
        raise ValueError(f"invalid replay timing: {value!r}")


def _drop_number(record, key):
    _check_timing(record.pop(key))


def _trace(record, *, native_capture=False):
    _drop_number(record["budget"], "ms_left")
    _drop_number(record["model"], "latency_ms")
    if native_capture and record["input"] is not None:
        _drop_number(record["input"], "input_mono_ns")


def _summary(summary, *, native_capture=False, partial_poll=False):
    if native_capture or partial_poll:
        _drop_number(summary["final_frame"], "capture_mono_ns")
    for attempt in summary["attempts"]:
        _drop_number(attempt, "latency_ms")
        receipt = attempt["receipt"]
        if native_capture and receipt is not None:
            _drop_number(receipt, "input_mono_ns")


# @anchor:wa.tests.legacyvision_settle_wake_prod.native_identity.loop_bytes
def loop_bytes(tape):
    """Keep native call order, frame identity, decisions and receipts in tape order."""
    episodes = deepcopy(tape)
    for index, episode in enumerate(episodes):
        partial_poll = index in (0, 3)
        _summary(episode["summary"], partial_poll=partial_poll)
        for record in episode["trace"]:
            _trace(record)
        if partial_poll:
            # The partial final poll in the quiet key/wait episodes is set
            # by the live settle deadline. The recorded fake clock then
            # includes that partial interval in the final capture time.
            sleep, frame = episode["calls"][-2:]
            if sleep[0] != "sleep" or frame[0] != "frame":
                raise ValueError("expected a final sleep and frame sample")
            for call in (sleep, frame):
                _check_timing(call.pop(1))
    return json.dumps(episodes, separators=(",", ":"), allow_nan=False).encode()


# @anchor:wa.tests.legacyvision_settle_wake_prod.native_identity.bridge_bytes
def bridge_bytes(tape):
    """Keep every ordered native description, capture, action and trace."""
    episodes = deepcopy(tape)
    for episode in episodes.values():
        _summary(episode["summary"], native_capture=True)
        for record in episode["traces"]:
            _trace(record, native_capture=True)
        for capture in episode["captures"]:
            _drop_number(capture, "capture_mono_ns")
        for description in episode["descriptions"]:
            _drop_number(description, "timing_us")
    return json.dumps(episodes, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
