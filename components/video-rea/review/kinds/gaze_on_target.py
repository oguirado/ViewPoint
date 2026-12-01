# SPDX-License-Identifier: AGPL-3.0-only
"""Dispatch gaze_on_target to its accepted fixture oracle."""

from review.forward_ray import gaze_on_target as oracle


def evaluate(frames, facts, view, params):
    return oracle.evaluate(frames, facts, view, params)
