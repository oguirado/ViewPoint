"""Recompute the shot-scale and screen-direction predicates from sealed observations."""
from statistics import median

from contract import REACTION


def score_shot(shot, base, policy):
    first = str(REACTION)
    gains = [shot[f]["visor_area_px2"]/base[f]["visor_area_px2"] for f in base]
    axis = [policy["axis_sign"]*row["camera_crt_axis_m"] for row in shot.values()]
    screen = [policy["screen_sign"]*row["crt_screen_direction_px"] for row in shot.values()]
    frame_gain = shot[first]["visor_area_px2"]/base[first]["visor_area_px2"]
    passing_scale = median(gains) >= policy["area_gain_median"] and frame_gain >= policy["area_gain_at_cut"]
    passing_direction = min(axis) >= policy["axis_clearance_m"] and min(screen) >= policy["screen_clearance_px"]
    failures = [name for name, passed in (("shot_scale", passing_scale),
                 ("screen_direction", passing_direction)) if not passed]
    return {"failures": failures, "median_visor_gain": median(gains), "cut_visor_gain": frame_gain,
            "minimum_axis_m": min(axis), "minimum_screen_dx_px": min(screen),
            "median_visor_area_px2": median(row["visor_area_px2"] for row in shot.values()),
            "median_visor_height_px": median(row["visor_height_px"] for row in shot.values())}
