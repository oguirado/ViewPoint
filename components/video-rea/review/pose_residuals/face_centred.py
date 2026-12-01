# SPDX-License-Identifier: AGPL-3.0-only
"""Answer `face_centred` from the *posed* head of the same frame.

The question: the visor and the eye midpoint sit on the head's own sagittal
plane and the visor points along the head's forward axis, all in the pose this
frame records -- and the pixels agree with that claim.

Where each number comes from, and nothing else:

* the pose -- `record['world_from_bone']` of the same frame.  The two ocular
  entries are *scaled* affines in the shipped records: one uniform 0.92 on a
  proper frame, measured at 0.920000 on all three columns of
  `view-u1b/facts/0089.json`, so `geometry.affine` admits the recorded shape and
  reads the world origin with its scale preserved; a rigid-only test would
  reject all 288 recorded frames (REVIEW of
  RV_POSED_FACE_AND_EYE_READBACK_BRB, B1).
* the plane -- `unit(P_right - P_left)` through the pose-derived eye midpoint.
* the head centre -- the rest centre carried by that frame: the offset from the
  rest eye midpoint to `center_m` is expressed in the rest basis and rebuilt on
  the posed axes, the landmark-to-centre measurement of
  `view-u1b/face_axis.py:measure_rest`.
* the visor direction -- `unit(visor_landmark_m - posed head centre)`, the same
  landmark-to-centre direction that lane measures.  There is no
  `visor_forward_world` in the record and none is invented (B2).
* the rest frame -- required in full: `center_m`, `forward_world`, `up_world`,
  `sagittal_normal_world` and `eye_front_center_m.Right/Left` must be present and
  consistent, or the frame is `unknown` (B3).
* the pixels -- `view(n, 'shot')` projects each landmark into the caller's
  crop-local raster and `facts.mask(n, role)` gives that landmark's own pass, so
  the reprojection compares a projection with an observation of the same
  landmark, never one landmark with another.

Report order per frame, so a caller can predict the literal: facts record, rest
binding, posed bones, head forward, landmarks, the three geometry limits, the
shot, the raster binding, then per role the mask extent, area, blob count,
projection and centroid.  Geometry is measured *before* the shot is asked for,
so a proven geometric breach survives the loss of its pixel witness: the verdict
stays `fail` and the reason names the breach and the unavailable witness.
A mask below the area floor still contributes its measured area (B4).

Every breach carries its own frame, so distinct failures on distinct frames
reopen at their own coordinates (B5).  A params map that describes live or
captured material is refused by `LIVE_EXECUTION_PARKED` before any input is read.
"""

import math

from review.pose_residuals import geometry
from review.pose_residuals.geometry import require_fixture

KIND = "face_centred"

#: 5 mm / 3 deg / 4 px are the contract's [TARGET] fixture limits
#: (CTX_RV_fixtures.md:108-118); the 100 px mask floor is the house value
#: [CITED: view-u1b/media.py:430], 1 mm is `EYE_MIRROR_LIMIT_MM`
#: [CITED: view-u1b/face_axis.py:14] and 3 deg is `VISOR_LIMIT_DEG` (`:13`).
DEFAULT_PARAMS = {"sagittal_mm": 5.0, "forward_deg": 3.0, "reprojection_px": 4.0,
                  "min_mask_px": 100.0, "rest_binding_mm": 1.0, "rest_basis_deg": 1.0,
                  "rest_skew_deg": 1.0, "pose_basis_deg": 2.0, "min_separation_mm": 1.0}

#: `(mask role, facts key)` in the order the rows are emitted.
LANDMARKS = (("visor", "visor_landmark_m"),
             ("eye-right", "eye_right_lens_landmark_m"),
             ("eye-left", "eye_left_lens_landmark_m"))

UNITS = {"visor_sagittal_mm": "mm", "eye_midpoint_sagittal_mm": "mm",
         "visor_forward_deg": "deg", "visor_reprojection_px": "px",
         "eye_right_reprojection_px": "px", "eye_left_reprojection_px": "px",
         "rest_skew_deg": "deg"}


def evaluate(frames, facts, view, params):
    """Return one `rea.review.result.v0` row for a `face_centred` question.

    `frames` yields ordered `(one-based n, RGB uint8 HxWx3)` pairs whose extent is
    the delivery crop.  `facts[n]` is that frame's posed record, `facts.rest` the
    lane's rest frame and `facts.mask(n, role)` a crop-local 2-D pass for `role`
    in `{'visor', 'eye-right', 'eye-left'}`.  `view(n, 'shot')` is the calibrated
    view: an object whose `project(world)` returns `(crop-local pixel or None,
    axial depth, status)` and whose `raster.window` is that same crop.

    Malformed protocol use raises `ValueError`; live or captured material raises
    `Refused`.  An absent input datum returns `unknown`, because a question that
    cannot be observed is never a pass.
    """
    require_fixture(params)
    question = geometry.question_id(params)
    settings = geometry.limits(params, DEFAULT_PARAMS)
    ordered = geometry.pairs(frames)
    if not ordered:
        return geometry.empty_result(question)
    measured = [_measure(number, rgb, facts, view, params, settings)
                for number, rgb in ordered]
    return geometry.assemble(question, measured, UNITS, _pass_reason)


def _measure(number, rgb, facts, view, params, settings):
    """Decide one frame: geometry first, then each landmark against its own mask."""
    height, width = int(rgb.shape[0]), int(rgb.shape[1])
    frame = geometry.Frame(number, (0, 0, width, height))
    posed = geometry.record(facts, number)
    if posed is None:
        return frame.miss("facts_record", 0.0, 1.0,
                          text="no facts record describes this frame")
    head, defect = geometry.head_frame(posed, geometry.rest_of(facts), params, settings)
    if head is None:
        return frame.miss(*defect[:3], text=defect[3])
    axis = posed.get("face_axis")
    eyes = posed.get("eyes")
    visor = geometry.vector3(geometry.member(axis, "visor_landmark_m"))
    right = geometry.vector3(geometry.member(geometry.member(eyes, "Right"),
                                             "lens_landmark_m"))
    left = geometry.vector3(geometry.member(geometry.member(eyes, "Left"),
                                            "lens_landmark_m"))
    if visor is None or right is None or left is None:
        return frame.miss("face_landmarks", 0.0, 1.0,
                          text="a visor or lens landmark is absent or ambiguous")
    direction = geometry.unit(geometry.subtract(visor, head["centre"]))
    if direction is None:
        return frame.miss("visor_direction", 0.0, 1.0,
                          text="the visor landmark coincides with the posed head centre, so "
                               "its direction is degenerate")
    forward_deg = geometry.angle_deg(direction, head["forward"])
    frame.metric("visor_sagittal_mm",
                 abs(geometry.dot(geometry.subtract(visor, head["point"]),
                                  head["lateral"])) * 1000.0, settings["sagittal_mm"])
    frame.metric("eye_midpoint_sagittal_mm",
                 abs(geometry.dot(geometry.subtract(geometry.midpoint(right, left),
                                                    head["point"]),
                                  head["lateral"])) * 1000.0, settings["sagittal_mm"])
    frame.metric("visor_forward_deg", forward_deg, settings["forward_deg"])

    shot = geometry.shot(view, number)
    if shot is None:
        return frame.miss("calibrated_view", 0.0, 1.0,
                          text=f"calibration AUSENTE: view({number}, 'shot') is unresolved")
    extent = geometry.raster_extent(shot)
    if extent is None:
        return frame.miss("view_raster", 0.0, 1.0,
                          text=f"view({number}, 'shot') states no raster")
    if extent != (width, height):
        raise ValueError(f"frame {number} is {width}x{height} but the recorded gate is "
                         f"{extent[0]}x{extent[1]}: the media and the pose are not one crop")

    pictures = {}
    for role, fact_name in LANDMARKS:
        landmark = {"visor": visor, "eye-right": right, "eye-left": left}[role]
        name = role.replace("-", "_")
        picture = geometry.mask(facts, number, role)
        if picture is None:
            return frame.miss(name + "_mask", 0.0, 1.0,
                              text=f"the {role} mask is absent, so neither its centroid nor "
                                   f"its area is measured")
        if picture.shape != (height, width):
            return frame.miss(name + "_mask_extent", float(picture.size), float(height * width),
                              text=f"the {role} mask is {picture.shape[1]}x{picture.shape[0]} "
                                   f"but the delivery crop is {width}x{height}, so it is not "
                                   f"crop-local")
        box = geometry.mask_box(picture)
        centre, area = geometry.centroid(picture)
        if centre is None or area < settings["min_mask_px"]:
            return frame.miss(name + "_mask_px", float(area), settings["min_mask_px"], box,
                              text=f"the {role} mask holds too few pixels for a stable centroid")
        count = geometry.blobs(picture)
        if count != 1:
            return frame.miss(name + "_blobs", float(count), 1.0, box,
                              text=f"the {role} mask splits into {count} blobs, so its centroid "
                                   f"is ambiguous")
        frame.area(name, area, settings["min_mask_px"], box)
        pixel, _depth, status = geometry.projection(shot, landmark)
        if pixel is None or status != geometry.IN_FRAME:
            return frame.miss(name + "_projection", 0.0, 1.0, box,
                              text=f"the {role} landmark is {status} in view({number}, 'shot'), "
                                   f"so it has no observable extent")
        error = math.hypot(pixel[0] - centre[0], pixel[1] - centre[1])
        frame.cross(fact_name, pixel, centre, error, settings["reprojection_px"])
        frame.pixel(name + "_reprojection_px", error, settings["reprojection_px"], box)
        pictures[role] = picture
    return frame.check_eye_masks(pictures["eye-left"], pictures["eye-right"])


def _pass_reason(frame, span):
    sagittal, sagittal_limit = frame.residuals["visor_sagittal_mm"]
    midpoint, _ = frame.residuals["eye_midpoint_sagittal_mm"]
    forward, forward_limit = frame.residuals["visor_forward_deg"]
    _, reprojection, reprojection_limit = max(frame.pixels, key=lambda item: item[1])
    areas = ", ".join(f"{role} {area} px" for role, area in frame.masks)
    return (f"{span}: visor {sagittal:.3f} mm and eye midpoint {midpoint:.3f} mm off the "
            f"posed sagittal plane within {sagittal_limit:.3f} mm, visor forward "
            f"{forward:.3f} deg within {forward_limit:.3f} deg, worst reprojection "
            f"{reprojection:.3f} px within {reprojection_limit:.3f} px, and the mask "
            f"areas of that frame are {areas}")
