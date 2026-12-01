# SPDX-License-Identifier: AGPL-3.0-only
"""Compare replayed fixture evidence under the preregistered D0–D3 policy."""

from hashlib import sha256
from itertools import combinations

from ..kernel import KernelError
from .bridge import rectangle

AUSENTE = "AUSENTE — no inventar"
LIMITS = {
    "D0": "Exact fixture action, outcome, post-state and RGB occurrence digests for the offered journal.",
    "D1": "Exact action, outcome, post-state and presentation timeline with declared device-pixel masks. Masked pixels are unverified.",
    "D2": "Empirical quantile distance on the declared terminal-state integer metric only. No population, pixel or whole-state inference.",
    "D3": "Observed instability under the declared fixture policy. Fidelity ceiling FL2.",
}


def masked_rgb_digest(frame, payload, masks):
    """Hash RGB24 after masking the declared disjoint rectangles."""
    width, height = frame["width"], frame["height"]
    boxes = [rectangle(mask, width, height) for mask in masks]
    for (x, y, w, h), (a, b, c, d) in combinations(boxes, 2):
        if max(x, a) < min(x + w, a + c) and max(y, b) < min(y + h, b + d):
            raise KernelError("overlapping_visual_masks", "$/masks")
    if sum(w * h for _, _, w, h in boxes) == width * height:
        raise KernelError("no_unmasked_pixels", "$/masks", rc=3)
    pixels = bytearray(payload)
    for x, y, w, h in boxes:
        zero_row = bytes(w * 3)
        for row in range(y, y + h):
            start = (row * width + x) * 3
            pixels[start:start + len(zero_row)] = zero_row
    return sha256(pixels).hexdigest()


def _distribution(samples, policy):
    groups = {
        cohort: sorted(sample["metric"] for sample in samples if sample["cohort"] == cohort)
        for cohort in ("reference", "replay")
    }
    reference, replay = groups["reference"], groups["replay"]
    if not len(reference) == len(replay) >= 2:
        raise KernelError("insufficient_determinism_samples", "$/samples", rc=3)
    observed = max(abs(a - b) for a, b in zip(reference, replay))
    return {
        **policy,
        "reference_samples": len(reference),
        "replay_samples": len(replay),
        "max_quantile_delta_observed": observed,
    }


def classify(samples, masks, policy):
    """Choose the strongest demonstrated rung. Missing evidence refuses a classification."""
    rungs = {name: {"status": AUSENTE, "coverage_limit": limit} for name, limit in LIMITS.items()}
    distribution = None
    if len({sample["exact_sha256"] for sample in samples}) == 1:
        level = "D0"
        rungs["D0"]["status"] = "MATCH"
    else:
        rungs["D0"]["status"] = "DIFFER"
        if masks and len({sample["masked_sha256"] for sample in samples}) == 1:
            level = "D1"
            rungs["D1"]["status"] = "MATCH"
        else:
            if masks:
                rungs["D1"]["status"] = "DIFFER"
            if policy is None:
                raise KernelError("determinism_policy_absent", "$/distribution", rc=3)
            distribution = _distribution(samples, policy)
            same_timeline = len({sample["timeline_sha256"] for sample in samples}) == 1
            distribution["timeline_matches"] = same_timeline
            if same_timeline and distribution["max_quantile_delta_observed"] <= policy["max_quantile_delta"]:
                level = "D2"
                rungs["D2"]["status"] = "WITHIN_TOLERANCE"
            else:
                level = "D3"
                rungs["D2"]["status"] = "TIMELINE_DIFFERS" if not same_timeline else "OUTSIDE_TOLERANCE"
                rungs["D3"]["status"] = "UNSTABLE"

    return {
        "class": level,
        "fidelity_ceiling": "FL2" if level == "D3" else "FL4",
        "rungs": rungs,
        "distribution": distribution,
        "masks": masks,
    }
