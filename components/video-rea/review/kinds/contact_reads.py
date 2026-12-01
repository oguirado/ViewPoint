# SPDX-License-Identifier: AGPL-3.0-only
"""Dispatch contact_reads to its accepted fixture oracle."""

from review.contact_pixels import contact_reads as oracle


def evaluate(frames, facts, view, params):
    return oracle.evaluate(frames, facts, view, params)
