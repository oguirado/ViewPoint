# SPDX-License-Identifier: AGPL-3.0-only
"""Project an identifiable fixture fit onto the existing REA contracts."""
from fractions import Fraction

from factory.re_factory.kernel.profiles import sha256_rea_pin
from .physics import PARAMETERS, Q, ruler_bounds


def fit_records(fit, *, family, fit_episodes, held_out_episodes, witnesses, residuals,
                clock, scale, intervals, catalog, ruler=None):
    """Publish projected pixel units and carry every fitted parameter's bounds.

    Intervals come from the supported design or supplied independent calibration.
    The caller supplies the real witness set and episode IDs for the split.
    """
    bounds = []
    unresolved = []
    physics = {"schema": "rea.game.physics/v1", "fit_witnesses": witnesses,
               "evidence": witnesses,
               "derived_from": sorted({row["frame_sha256"] for row in witnesses}),
               "pixel_to_world": scale}
    tick_hz = Fraction(10**9, clock.step_ns) if clock is not None else None
    for name in (*PARAMETERS, "tick_hz"):
        if name == "tick_hz":
            value, factor, unit = tick_hz, 1, "Hz"
        elif tick_hz is None:
            value = None
        else:
            value = fit.parameters[name]
            acceleration = name in ("gravity", "friction")
            factor = tick_hz ** (2 if acceleration else 1) / Q
            unit = "px/s^2" if acceleration else "px/s"
        if value is None:
            physics[name] = {"value": None, "reason": "independent clock or regime support AUSENTE"}
            unresolved.append(name)
            continue
        if name not in intervals:
            raise ValueError(f"interval calibration AUSENTE: {name}")
        lower, upper = intervals[name]
        if not lower <= value <= upper:
            raise ValueError(f"point estimate outside interval: {name}")
        physics[name] = {"value": float(value * factor), "lower": float(lower * factor),
                         "upper": float(upper * factor), "unit": unit}
        bounds.append({"parameter": name, "lower": float(lower * factor), "upper": float(upper * factor)})

    if ruler is None:
        if not isinstance(scale, dict) or scale.get("value", 0) is not None:
            raise ValueError("metric fit needs a separately authenticated projected scale")
        unresolved.append("pixel_to_world")
    else:
        interval = ruler_bounds(**ruler)
        if interval is None:
            raise ValueError("calibrated ruler AUSENTE")
        lower, upper = map(float, interval)
        provenance = scale.get("provenance", {})
        if (scale.get("lower") != lower or scale.get("upper") != upper
                or type(scale.get("value")) not in (int, float) or not lower <= scale["value"] <= upper
                or provenance.get("video_sha256") != ruler["recording_sha256"]
                or not any(all(row.get(key) == provenance.get(key)
                               for key in ("video_sha256", "frame_sha256", "frame_index", "pts_ms"))
                           for row in witnesses)):
            raise ValueError("metric scale disagrees with its independently pinned ruler")
        bounds.append({"parameter": "pixel_to_world", "lower": lower, "upper": upper})
    digest = sha256_rea_pin(physics).sha256
    fit_record = {"schema": "rea.game.physics_fit/v1",
                  "physics": {"schema": "rea.game.physics/v1", "sha256": digest},
                  "design": {"family": family, "rank": fit.rank, "columns": len(PARAMETERS),
                             "condition": None,
                             "fit_episodes": fit_episodes, "held_out_episodes": held_out_episodes},
                  "residuals": residuals,
                  "uncertainty": {"method": "compatible exact fixture regimes with supplied intervals",
                                  "bounds": bounds, "unresolved": unresolved}}
    catalog.validate_closure(fit_record["schema"], fit_record, {digest: physics})
    return physics, fit_record
