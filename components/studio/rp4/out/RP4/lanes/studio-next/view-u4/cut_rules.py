"""Finite relations for SN-VIEW-U4. Camera observations come from U2, in pixels/metres."""
import collections
import math

# Object names measured in the upstream take.blend by cap-mesh-verification.
CAP = "PLAY Button"
CAP_MESHES = frozenset((CAP, "PLAY triangle"))

WINDOWS = {
    "notice_approach": (55, tuple(range(50, 55)), tuple(range(55, 60)), "CRT Screen"),
    "approach_contact": (203, tuple(range(198, 203)), tuple(range(203, 208)), CAP),
}
AXIS_MIN_M = .03
DIRECTION_MIN_PX = 12.
POLICY = {
    "minimum_axis_distance_m": AXIS_MIN_M,
    "minimum_projected_direction_px": DIRECTION_MIN_PX,
    "maximum_early_head_to_crt_xy_deg": 18.,
    "maximum_hold_eye_error_deg": 1.,
    "maximum_control_match_dx_px": 240.,
    "maximum_control_match_dy_px": 300.,
    "minimum_match_improvement_px": 65.,
}

FRAMING = {
    "play_bbox_margin_px": 28.,
    "play_minimum_bbox_width_px": 75.,
    "play_minimum_bbox_height_px": 85.,
    "hand_minimum_in_frame_samples": 3,
    "target_minimum_visible_samples_before_press": 2,
    "target_minimum_visible_samples_during_press": 1,
    "minimum_near_clearance_m": .12,
    "maximum_cap_defocus_px": .20,
    "maximum_tip_defocus_px": 12.,
    "minimum_wrist_travel_px": 36.,
}


def framing_failures(record, limits=FRAMING, *, check_near=True):
    answers = []
    x0, y0, x1, y1 = record["play_bbox_px"]
    margin = limits["play_bbox_margin_px"]
    if (not (margin <= x0 < x1 <= 1920 - margin and margin <= y0 < y1 <= 1080 - margin)
            or x1 - x0 < limits["play_minimum_bbox_width_px"]
            or y1 - y0 < limits["play_minimum_bbox_height_px"]):
        answers.append("PLAY margins or scale")
    if record["frame"] == 203 and record["wrist_status"] != "in_frame":
        answers.append("wrist crop at entry")
    if min(record["hand_in_frame_samples"], record["hand_visible_samples"]) < limits["hand_minimum_in_frame_samples"]:
        answers.append("hand visibility")
    visibility_floor = (limits["target_minimum_visible_samples_before_press"] if record["frame"] < 215
                        else limits["target_minimum_visible_samples_during_press"])
    if record["play_visible_samples"] < visibility_floor:
        answers.append("control visibility")
    if record["frame"] <= 207 and record["play_center"]["first_hit"] not in CAP_MESHES:
        answers.append("control centre at cut")
    if (record["play_coc_px"] > limits["maximum_cap_defocus_px"]
            or record["tip_coc_px"] > limits["maximum_tip_defocus_px"]):
        answers.append("depth of field")
    if check_near and record["near_shell"]["clearance_m"] < limits["minimum_near_clearance_m"] - 1e-8:
        answers.append("near-plane clearance")
    return answers

# Negation is evaluated only after the positive closure has reached a fixpoint.
# A missing measurement cannot derive 'ready', 'same', 'opposite' or 'continuous'.
RULES = (
    (("same", "?c", "?k"), ("out", "?c", "?k", "?v"), ("in", "?c", "?k", "?v")),
    (("opposite", "?c", "?k"), ("out", "?c", "?k", "?a"), ("in", "?c", "?k", "?b"),
     ("different", "?a", "?b")),
    (("ready", "?c"), ("goal", "?c", "?target"), ("out", "?c", "target", "?target"),
     ("in", "?c", "target", "?target"), ("measured", "?c", "axis"),
     ("measured", "?c", "direction"), ("measured", "?c", "gaze")),
    (("ordinary", "?c"), ("ready", "?c"), ("same", "?c", "axis"), ("same", "?c", "direction")),
    (("explained_crossing", "?c"), ("ready", "?c"), ("opposite", "?c", "axis"), ("visible_reset", "?c")),
    (("continuous", "?c"), ("ordinary", "?c")),
    (("continuous", "?c"), ("explained_crossing", "?c")),
    (("axis_crossing", "?c"), ("ready", "?c"), ("opposite", "?c", "axis")),
    (("direction_reversal", "?c"), ("ready", "?c"), ("opposite", "?c", "direction")),
    (("target_mismatch", "?c"), ("opposite", "?c", "target")),
    (("target_mismatch", "?c"), ("goal", "?c", "?a"), ("out", "?c", "target", "?b"),
     ("different", "?a", "?b")),
    (("target_mismatch", "?c"), ("goal", "?c", "?a"), ("in", "?c", "target", "?b"),
     ("different", "?a", "?b")),
)


def closure(facts, rules=RULES):
    rules = tuple(rules)
    relations = collections.defaultdict(set)
    for name, *row in facts:
        relations[name].add(tuple(row))

    while True:
        additions = set()
        for head, *body in rules:
            bindings = [{}]
            for relation, *terms in body:
                extended = []
                for values in relations[relation]:
                    for old in bindings:
                        new = old.copy()
                        for term, value in zip(terms, values, strict=True):
                            if term.startswith("?"):
                                if new.setdefault(term, value) != value:
                                    break
                            elif term != value:
                                break
                        else:
                            extended.append(new)
                bindings = extended
            name, *terms = head
            for binding in bindings:
                row = tuple(binding[term] if term.startswith("?") else term for term in terms)
                if row not in relations[name]:
                    additions.add((name, row))
        if not additions:
            return relations
        for name, row in additions:
            relations[name].add(row)


def clear_sign(values, limit):
    if not values or any(not isinstance(value, (int, float)) or not math.isfinite(value)
                         for value in values):
        return None
    if all(value >= limit for value in values):
        return "+"
    if all(value <= -limit for value in values):
        return "-"
    return None


def signed_axis(observation):
    """Directed actor root -> PLAY in world XY, measured to the camera centre."""
    origin, target, camera = (observation.get(key) for key in ("axis_root", "play_world", "camera_world"))
    if any(point is None for point in (origin, target, camera)):
        return None
    ax, ay = target[0] - origin[0], target[1] - origin[1]
    length = math.hypot(ax, ay)
    if not math.isfinite(length) or length < 1e-6:
        return None
    return (ax * (camera[1] - origin[1]) - ay * (camera[0] - origin[0])) / length


def cue_visible(cut, record):
    """Require a rendered, spatially legible guide through the axis change."""
    cue = record.get("axis_reset")
    if not isinstance(cue, dict) or cue.get("declared") is not True:
        return False
    witnesses = cue.get("frames", [])
    if len(witnesses) < 3 or any(not isinstance(row, dict) for row in witnesses):
        return False
    frames = [row.get("frame") for row in witnesses]
    if any(type(frame) is not int for frame in frames) or frames != list(range(frames[0], frames[-1] + 1)):
        return False
    if not frames[0] < cut <= frames[-1]:
        return False
    if any(not isinstance(row.get("render_sha256"), str) or len(row["render_sha256"]) != 64
           or row.get("verified_same_frame_render") is not True or row.get("actor_visible") is not True
           or row.get("play_visible") is not True or row.get("reach_visible") is not True
           for row in witnesses):
        return False
    sides = [signed_axis(row) for row in witnesses]
    return (all(value is not None and math.isfinite(value) for value in sides)
            and sides[0] * sides[-1] < 0 and min(map(abs, sides)) < AXIS_MIN_M)


def evaluate(cuts):
    facts = {("different", "+", "-"), ("different", "-", "+"),
             ("different", "CRT Screen", "PLAY Button"), ("different", "PLAY Button", "CRT Screen")}
    missing = collections.defaultdict(list)
    if set(cuts) != set(WINDOWS):
        raise ValueError("cut table must contain the two declared adjoining shot pairs")
    for cut, (frame, left, right, expected_target) in WINDOWS.items():
        record = cuts[cut]
        facts.add(("cut", cut, str(frame)))
        facts.add(("goal", cut, expected_target))
        for side, expected_frames in (("out", left), ("in", right)):
            rows = record.get(side, [])
            if tuple(row.get("frame") for row in rows) != expected_frames:
                missing[cut].append(f"{side}: boundary window incomplete")
                continue
            targets = {row.get("editorial_target") for row in rows}
            if len(targets) == 1 and targets <= {"CRT Screen", "PLAY Button"}:
                facts.add((side, cut, "target", targets.pop()))
            else:
                missing[cut].append(f"{side}: target missing or mixed")
            axis = clear_sign([signed_axis(row) for row in rows], AXIS_MIN_M)
            if axis:
                facts.add((side, cut, "axis", axis))
            else:
                missing[cut].append(f"{side}: missing, unstable or degenerate action axis")
            direction_key = "head_toward_crt_dx_px" if expected_target == "CRT Screen" else "reach_to_play_dx_px"
            direction = clear_sign([row.get(direction_key) for row in rows], DIRECTION_MIN_PX)
            if direction:
                facts.add((side, cut, "direction", direction))
            else:
                missing[cut].append(f"{side}: projected direction missing or unstable")
            if expected_target == "CRT Screen":
                # The departing wide establishes the glass. The incoming shot
                # can keep the gaze toward the now-offscreen glass if PLAY is
                # visible on that same side of the composition.
                gaze = all((row.get("crt_visible") is True
                            or (side == "in" and row.get("crt_center", {}).get("status") == "outside_crop"
                                and row.get("play_visible") is True
                                and clear_sign([row.get("eye_to_play_dx_px")], DIRECTION_MIN_PX) == direction))
                           and isinstance(row.get("head_to_crt_xy_deg"), (int, float))
                           and 0 <= row["head_to_crt_xy_deg"] <= POLICY["maximum_early_head_to_crt_xy_deg"]
                           and clear_sign([row.get("projected_head_dx_px")], DIRECTION_MIN_PX) == direction
                           for row in rows)
            else:
                gaze = all(row.get("play_visible") is True
                           and row.get("ocular_stage") == "released_to_reach"
                           and isinstance(row.get("max_eye_to_play_deg"), (int, float))
                           and math.isfinite(row["max_eye_to_play_deg"]) for row in rows)
            if gaze:
                facts.add((side, cut, "gaze", expected_target))
            else:
                missing[cut].append(f"{side}: gaze or target visibility witness missing")
        if expected_target == "PLAY Button":
            hold = record.get("play_acquisition", [])
            if (tuple(row.get("frame") for row in hold) == tuple(range(190, 194))
                    and all(row.get("play_visible") is True
                            and isinstance(row.get("max_eye_to_play_deg"), (int, float))
                            and 0 <= row["max_eye_to_play_deg"] <= POLICY["maximum_hold_eye_error_deg"] for row in hold)):
                facts.add(("acquired", cut, "PLAY Button"))
            else:
                missing[cut].append("out: no measured ocular acquisition before handoff")
        for field in ("axis", "direction", "gaze"):
            if all(any(f[:3] == (side, cut, field) for f in facts) for side in ("out", "in")):
                if field != "gaze" or expected_target != "PLAY Button" or ("acquired", cut, "PLAY Button") in facts:
                    facts.add(("measured", cut, field))
        if cue_visible(frame, record):
            facts.add(("visible_reset", cut))

    resolved = closure(sorted(facts))
    result = {}
    for cut in WINDOWS:
        flag = lambda name: (cut,) in resolved[name]
        if flag("target_mismatch"):
            verdict = "rejected"
        elif not flag("ready"):
            verdict = "unresolved"
        elif flag("continuous"):
            verdict = "continuous"
        else:
            verdict = "rejected"
        result[cut] = {"verdict": verdict, "missing": missing[cut],
                       "predicates": [name for name in ("ordinary", "explained_crossing", "axis_crossing",
                                                       "direction_reversal", "target_mismatch") if flag(name)]}
    return {"facts": sorted(facts), "rules": RULES, "derived": result}
