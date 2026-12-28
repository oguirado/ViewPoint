"""Recompute the control outcomes from evaluated geometry at delivery crop."""
from math import hypot
from statistics import median

from contract import ARRIVE, DEPART, FRAMES


EXPECTED = {"incumbent": ["eye_travel"], "frozen": ["eye_travel"],
            "opposite": ["target_direction"]}


def mean(values):
    values = tuple(values)
    return sum(values) / len(values)


def relative(observations, reference, frame):
    key = str(frame)
    return [mean(observations[key]["ocular"][side]["center_px"][i] -
                 reference[key]["ocular"][side]["center_px"][i]
                 for side in observations[key]["ocular"]) for i in range(2)]


def score(rows, baseline, policy):
    start, end = [relative(rows, baseline, f) for f in (DEPART, ARRIVE)]
    move = [end[i]-start[i] for i in range(2)]
    distance = hypot(*move)
    target = rows[str(ARRIVE)]["target_picture_direction"]
    dot = sum(a*b for a, b in zip(target, move))
    cosine = dot / (hypot(*target) * distance) if distance else None
    curve = [round(hypot(*(a-b for a, b in zip(relative(rows, baseline, f), start))), 4)
             for f in range(DEPART, ARRIVE+1)]
    hold = [eye for frame in FRAMES if frame >= ARRIVE
            for eye in rows[str(frame)]["ocular"].values()]
    worst_crt_error = max(row["crt_aim_deg"] for row in hold)
    minimum_screen_advantage = min(row["play_aim_deg"]-row["crt_aim_deg"] for row in hold)
    phases = [median(row["seated_shift_mm"] for row in rows[str(f)]["ocular"].values())
              for f in range(DEPART, ARRIVE+1)]
    failures = []
    if distance < policy["travel_floor_px"]:
        failures.append("eye_travel")
    elif (cosine < policy["target_cosine_floor"] or worst_crt_error > policy["hold_error_ceiling_deg"]
          or minimum_screen_advantage < policy["hold_target_advantage_deg"]):
        failures.append("target_direction")
    if min(max(eye["visible_px2"] for eye in row["ocular"].values()) for row in rows.values()) < policy["patch_floor_px2"]:
        failures.append("eye_patch")
    return {"failures": failures, "net_motion_px": distance, "target_advance_px": dot/hypot(*target),
            "target_cosine": cosine, "motion_curve_px": curve, "travel_phase_mm": phases,
            "maximum_crt_hold_error_deg": worst_crt_error,
            "minimum_crt_hold_advantage_deg": minimum_screen_advantage,
            "minimum_best_eye_patch_px2": min(max(e["visible_px2"] for e in row["ocular"].values())
                                              for row in rows.values()),
            "frames_with_two_eye_patches": sum(all(e["visible_px2"] >= policy["patch_floor_px2"]
                                                   for e in row["ocular"].values()) for row in rows.values())}


def calibrate(baseline, frozen, opposite):
    initial = {"travel_floor_px": 24.0, "target_cosine_floor": .65, "hold_error_ceiling_deg": 4.0,
               "hold_target_advantage_deg": 7.0, "patch_floor_px2": 1.0, "matched_travel_fraction": .20}
    zero = score(baseline, baseline, initial)
    still = score(frozen, baseline, initial)
    reverse = score(opposite, baseline, initial)
    # The neutral and frozen scenes set the motion noise floor. The opposite
    # scene supplies the moving control and a lower visibility reference.
    control_patch_area = min(x["minimum_best_eye_patch_px2"] for x in (zero, still, reverse))
    policy = dict(initial, travel_floor_px=max(initial["travel_floor_px"],
                                              4*max(zero["net_motion_px"], still["net_motion_px"])),
                  patch_floor_px2=max(50.0, .35*control_patch_area))
    records = {name: score(row, baseline, policy)
               for name, row in (("incumbent", baseline), ("frozen", frozen), ("opposite", opposite))}
    return policy, records
