# SPDX-License-Identifier: AGPL-3.0-only
"""Dispatch plate_free to its accepted fixture oracle."""

from review.contributors import plate_free as oracle


def evaluate(frames, facts, view, params):
    return oracle.evaluate(frames, facts, view, params)
