# SPDX-License-Identifier: AGPL-3.0-only
"""Public entry points for RF-A A2 fixture replay."""

from ..playbox import LiveCaptureRefused, capture_live
from .replay import replay_fixture, verify_retained_receipt

__all__ = ["LiveCaptureRefused", "boot_capsule", "capture_live", "replay_fixture", "verify_retained_receipt"]


def boot_capsule():
    """Apply the A1 live admission refusal to a capsule boot request."""
    return capture_live()
