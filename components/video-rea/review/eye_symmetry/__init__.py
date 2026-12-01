# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic eye-symmetry review check (kind `eye_symmetry`, quick level)."""

from .detector import CROSSCHECK_KEYS, EVIDENCE_KEYS, KIND, RESULT_KEYS, VERDICTS, evaluate

__all__ = ["CROSSCHECK_KEYS", "EVIDENCE_KEYS", "KIND", "RESULT_KEYS", "VERDICTS", "evaluate"]
