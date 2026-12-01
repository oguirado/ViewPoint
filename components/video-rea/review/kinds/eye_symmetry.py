# SPDX-License-Identifier: AGPL-3.0-only
"""Dispatch eye_symmetry to its accepted fixture oracle."""

from review.pose_residuals import eye_symmetry as oracle


def evaluate(frames, facts, view, params):
    return oracle.evaluate(frames, facts, view, params)
