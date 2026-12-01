# SPDX-License-Identifier: AGPL-3.0-only
"""Public build boundary for the disabled Toro slot and REA fixture buffer."""

from dataclasses import dataclass
from enum import StrEnum
import os
from pathlib import Path
import sys
from typing import NoReturn


_COMPONENT = Path(__file__).resolve().parents[3]


class RefusalReason(StrEnum):
    DISABLED = "DISABLED"
    LIVE_EXECUTION_PARKED = "LIVE_EXECUTION_PARKED"


@dataclass(frozen=True)
class RefusalContinuation:
    """Run argv in cwd with stdin closed and read the result from JSON stdout."""

    action: str
    argv: tuple[str, ...]
    cwd: str


def _continuation(action: str) -> RefusalContinuation:
    return RefusalContinuation(
        action=action,
        argv=(sys.executable, "-B", "-m", f"{__name__}.refusal_continuation", action),
        cwd=str(_COMPONENT),
    )


class BridgeRefused(RuntimeError):
    def __init__(self, reason: RefusalReason):
        self.reason = reason
        self.continuation = _continuation("read_disposition")
        super().__init__(reason.value)


def open_toro(*args: object, **kwargs: object) -> NoReturn:
    """Refuse every request to the public Toro slot before using its arguments."""
    raise BridgeRefused(RefusalReason.DISABLED)


def open_frame_source(mode: str | None = None, *, origin: str | None = None, latest: bool = False):
    """Open the ordinary fixture buffer or refuse with an offline continuation."""
    if mode is None:
        mode = os.getenv("VIEWPOINT_TORO", "off")
    if type(mode) is not str or mode not in ("off", "observe", "on"):
        raise ValueError("invalid Toro mode")
    fixture = type(origin) is str and origin == "fixture"
    if mode == "on":
        try:
            open_toro()
        except BridgeRefused as refusal:
            if fixture and refusal.reason is RefusalReason.DISABLED:
                refusal.continuation = _continuation("replay_fixture")
            raise
    if not fixture:
        raise BridgeRefused(RefusalReason.LIVE_EXECUTION_PARKED)

    from source.queue import open_frame_source as open_rea_frame_source

    return open_rea_frame_source(mode, latest=latest)
