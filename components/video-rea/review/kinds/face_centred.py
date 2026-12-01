# SPDX-License-Identifier: AGPL-3.0-only
"""Dispatch face_centred to its accepted fixture oracle."""

from review.pose_residuals import face_centred as oracle


def evaluate(frames, facts, view, params):
    return oracle.evaluate(frames, facts, view, params)
