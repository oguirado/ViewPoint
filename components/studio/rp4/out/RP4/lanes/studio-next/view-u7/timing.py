"""Calculate the paired timing discriminants from evaluated witnesses."""
import math
from statistics import mean

from contract import CUT, PLANT


def point(rows, frame, field):
    return rows[str(frame)][field]


def vector(a, b):
    return tuple(y-x for x, y in zip(a, b, strict=True))


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def interval(rows, field, start, end):
    return [point(rows, f, field) for f in range(start, end+1)]


def score(rows):
    anchor, plant = (point(rows, f, "root_fixed_px") for f in (148, PLANT))
    axis = vector(anchor, plant)
    norm = math.hypot(*axis)

    def stride_speed(a, b):
        distances = interval(rows, "root_fixed_px", a, b)
        return mean(dot(vector(p, q), axis)/norm for p, q in zip(distances, distances[1:]))

    bins = [stride_speed(a, b) for a, b in ((151, 157), (157, 163), (163, 169), (168, 172))]
    wrist = interval(rows, "wrist_to_shoulder_height_mm", 156, CUT)
    early_wrist_rise = max(wrist[:PLANT-156+1])-min(wrist[:4])
    chest = interval(rows, "chest_fixed_px", 179, 183)
    shoulder = interval(rows, "shoulder_to_chest_crop_px", 177, 195)
    approach = interval(rows, "wrist_to_play_crop_px", 200, CUT-1)
    contact = interval(rows, "wrist_to_play_crop_px", CUT, CUT+4)
    joined = interval(rows, "wrist_to_play_contact_view_px", CUT-2, CUT+2)
    last_segment = vector(joined[0], joined[2])
    first_segment = vector(joined[2], joined[-1])
    direction = dot(last_segment, first_segment)/(math.hypot(*last_segment)*math.hypot(*first_segment))
    return {
        "braking_bins_px_per_frame": bins,
        "terminal_speed_ratio": bins[-1]/bins[0],
        "preplant_wrist_rise_mm": early_wrist_rise,
        "chest_settle_travel_px": sum(math.dist(a, b) for a, b in zip(chest, chest[1:])),
        "shoulder_arc_crop_px": max(math.dist(shoulder[0], point) for point in shoulder),
        "shoulder_in_crop_frames": sum(row["in_crop"]["shoulder"] for f, row in rows.items() if 177 <= int(f) <= 195),
        "first_wrist_in_crop_frame": next((int(f) for f, row in rows.items() if row["in_crop"]["wrist"]), None),
        "outgoing_wrist_progress_px": approach[-1][0]-approach[0][0],
        "incoming_wrist_progress_px": contact[-1][0]-contact[0][0],
        "wrist_direction_cosine_across_cut": direction,
    }


def reach_order(rows, lift_height):
    wrist = interval(rows, "wrist_to_shoulder_height_mm", 156, CUT)
    rest = min(wrist[:4])
    crossing = next(f for f in range(156, CUT+1) if wrist[f-156] - rest >= lift_height)
    shoulder_start = max(PLANT, min(177, crossing))
    shoulder = interval(rows, "shoulder_to_chest_crop_px", shoulder_start, crossing)
    visible = all(rows[str(f)]["in_crop"]["shoulder"] for f in range(shoulder_start, crossing+1))
    return {"wrist_lift_frame": crossing, "shoulder_lead_px": shoulder[-1][0]-shoulder[0][0],
            "shoulder_lead_in_crop": visible}


def calibrate(incumbent, contrasts):
    nominal = score(incumbent)
    controls = {name: score(rows) for name, rows in contrasts.items()}
    coasting = controls["coast"]["terminal_speed_ratio"]
    early = controls["early-wrist"]["preplant_wrist_rise_mm"]
    if coasting <= nominal["terminal_speed_ratio"] or early <= nominal["preplant_wrist_rise_mm"]:
        raise ValueError(f"controls do not straddle the incumbent: {nominal}, {controls}")
    lift_height = early + abs(nominal["preplant_wrist_rise_mm"])
    nominal_reach = reach_order(incumbent, lift_height)
    early_reach = reach_order(contrasts["early-wrist"], lift_height)
    if nominal_reach["wrist_lift_frame"] <= early_reach["wrist_lift_frame"]:
        raise ValueError(f"early control did not advance launch: {nominal_reach}, {early_reach}")
    return {
        "incumbent": nominal | nominal_reach, "controls": controls,
        "early_wrist_order": early_reach,
        "wrist_lift_height_mm": lift_height,
        "minimum_wrist_lift_frame": nominal_reach["wrist_lift_frame"] + (
            nominal_reach["wrist_lift_frame"] - early_reach["wrist_lift_frame"])/2,
        "minimum_shoulder_lead_px": mean((nominal_reach["shoulder_lead_px"],
                                         max(0., early_reach["shoulder_lead_px"]))),
        "maximum_terminal_speed_ratio": mean((coasting, nominal["terminal_speed_ratio"])),
        "maximum_preplant_wrist_rise_mm": mean((early, nominal["preplant_wrist_rise_mm"])),
        "minimum_wrist_direction_cosine": nominal["wrist_direction_cosine_across_cut"]*.90,
        "minimum_outgoing_wrist_progress_px": nominal["outgoing_wrist_progress_px"]*.90,
        "minimum_incoming_wrist_progress_px": nominal["incoming_wrist_progress_px"]*.90,
        "maximum_chest_settle_travel_px": mean((nominal["chest_settle_travel_px"],
                                                controls["early-wrist"]["chest_settle_travel_px"])),
    }


def failures(rows, policy):
    metrics = score(rows)
    reasons = []
    bins = metrics["braking_bins_px_per_frame"]
    if metrics["terminal_speed_ratio"] > policy["maximum_terminal_speed_ratio"] or not (
            bins[0] > bins[1] > bins[2] > bins[3] > 0):
        reasons.append("root_coast_stop")
    if metrics["preplant_wrist_rise_mm"] > policy["maximum_preplant_wrist_rise_mm"]:
        reasons.append("wrist_before_weight")
    return reasons


def delivery_failures(rows, policy):
    metrics = score(rows)
    reasons = failures(rows, policy)
    if metrics["chest_settle_travel_px"] > policy["maximum_chest_settle_travel_px"]:
        reasons.append("chest_does_not_settle")
    # Screen coverage and trajectory are both needed at the timing handoff.
    reach = reach_order(rows, policy["wrist_lift_height_mm"])
    if (reach["wrist_lift_frame"] < policy["minimum_wrist_lift_frame"]
            or reach["shoulder_lead_px"] < policy["minimum_shoulder_lead_px"]
            or not reach["shoulder_lead_in_crop"]):
        reasons.append("shoulder_does_not_lead_wrist")
    if (metrics["outgoing_wrist_progress_px"] < policy["minimum_outgoing_wrist_progress_px"]
            or metrics["incoming_wrist_progress_px"] < policy["minimum_incoming_wrist_progress_px"]
            or metrics["wrist_direction_cosine_across_cut"] < policy["minimum_wrist_direction_cosine"]
            or metrics["first_wrist_in_crop_frame"] is None or metrics["first_wrist_in_crop_frame"] > CUT):
        reasons.append("wrist_cut_direction")
    return reasons
