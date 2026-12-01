# SPDX-License-Identifier: AGPL-3.0-only
"""Plate-free review kind: attribute every exposed pixel to evaluated geometry."""

from .detector import (
    INDEX_ROLE,
    KIND,
    LIVE_PARKED,
    VISIBLE_ROLE,
    Refused,
    evaluate,
    require_fixture,
)

__all__ = [
    "INDEX_ROLE",
    "KIND",
    "LIVE_PARKED",
    "VISIBLE_ROLE",
    "Refused",
    "evaluate",
    "require_fixture",
]
