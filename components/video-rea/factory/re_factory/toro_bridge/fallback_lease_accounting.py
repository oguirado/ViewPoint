# SPDX-License-Identifier: AGPL-3.0-only
"""Replay the ordinary REA fallback lease fixture for Q-TORO-3."""

from functools import partial
from hashlib import sha256
import json
from pathlib import Path

from factory.re_factory import toro_bridge
from source import queue


_DISPOSITION = {
    "question_id": "Q-TORO-3",
    "origin": "fixture",
    "status": "OPEN",
    "promotion": False,
}
_ORACLE = Path(__file__).with_name("FALLBACK_LEASE_ORACLE.json")
_REPEATED_RGB = bytes.fromhex("0055ff102030")


def _delivered_metadata(frame, epoch):
    return {
        "index": frame.index,
        "pts": frame.pts,
        "width": frame.width,
        "height": frame.height,
        "stride": frame.stride,
        "epoch_matches": frame.epoch is epoch,
        "end": frame.end,
        "pixel_format": frame.pixel_format,
        "consumer": frame.consumer,
        "priority": frame.priority,
        "deadline_ns": frame.deadline_ns,
        "affinity": list(frame.affinity),
        "pixel_sha256": sha256(frame.pixels).hexdigest(),
    }


def _observe(buffer):
    epoch = buffer.epoch
    history = []
    offered = []
    callbacks = []
    callback_cursor = 0
    waiting = None
    active_borrow = None
    expired = False

    def record(action, **observations):
        nonlocal callback_cursor
        released = callbacks[callback_cursor:]
        callback_cursor = len(callbacks)
        outstanding = [index for index in offered if index not in callbacks]
        history.append({
            "action": action,
            **observations,
            "release_callbacks": released,
            "outstanding": outstanding,
            "active_borrow": active_borrow,
            "drained": expired and not outstanding and waiting is None and active_borrow is None,
        })

    def offer(index, pixels, *, width=2, height=1, end=False, **metadata):
        nonlocal waiting
        frame = queue.FrameBlock(
            pixels, index=index, pts=index, width=width, height=height,
            epoch=epoch, end=end, **metadata,
        )
        offered.append(index)
        buffer.offer(epoch, frame, partial(callbacks.append, index))
        # A successful latest offer replaces the previous waiting occurrence.
        # Record that transition independently of its retirement callback.
        replaced = [] if waiting is None else [waiting]
        waiting = index
        record("offer", offered=index, replaced=replaced)

    def observe_borrow(read):
        nonlocal active_borrow, waiting
        frame = read()
        waiting = None
        active_borrow = frame.index
        record("borrow", delivered=_delivered_metadata(frame, epoch))

    try:
        offer(11, _REPEATED_RGB)
        with buffer.borrow(epoch) as read:
            observe_borrow(read)
            offer(12, bytes.fromhex("908070605040"))
            offer(
                13, _REPEATED_RGB, width=1, height=2, end=True,
                consumer="preview", priority=2, affinity=(1,),
            )
        active_borrow = None
        record("release")

        with buffer.borrow(epoch) as read:
            observe_borrow(read)
            offer(14, bytes.fromhex("010203040506"))
            buffer.expire()
            expired = True
            waiting = None
            try:
                read()
            except ValueError as error:
                fenced_reason = str(error)
            else:
                fenced_reason = None
            record("expire", fenced_reason=fenced_reason)
        active_borrow = None
        record("release")
    finally:
        if not expired:
            buffer.expire()

    return {"mode": buffer.mode, "latest": buffer.latest, "history": history}


def verify_fixture_accounting(record: dict) -> None:
    """Check each arm against the hand-enumerated fixture oracle."""
    oracle = json.loads(_ORACLE.read_text(encoding="utf-8"))
    expected = {**_DISPOSITION, "direct": oracle, "bridge": oracle}
    if not isinstance(record, dict) or record.keys() != expected.keys():
        raise ValueError("unexpected fixture lease accounting fields")
    for field, value in expected.items():
        # JSON comparison distinguishes booleans from integers in reopened records.
        if json.dumps(record[field], sort_keys=True) != json.dumps(value, sort_keys=True):
            raise ValueError(f"{field} differs from the lease accounting oracle")


def replay_fixture_accounting() -> dict:
    """Run the same fixture on fresh direct and bridge queues and verify both histories."""
    direct = _observe(queue.open_frame_source("observe", latest=True))
    bridge = _observe(toro_bridge.open_frame_source("observe", origin="fixture", latest=True))
    record = {**_DISPOSITION, "direct": direct, "bridge": bridge}
    verify_fixture_accounting(record)
    return record


if __name__ == "__main__":
    print(json.dumps(replay_fixture_accounting(), indent=2))
