# SPDX-License-Identifier: AGPL-3.0-only
"""Answer `eye_symmetry` from the *posed* midline of the same frame.

The question: the two lens landmarks are mirror images of each other across the
head's own sagittal plane, in millimetres and in pixels, and each lens lands
where its own pass observes it.

Where each number comes from, and nothing else:

* the plane -- the same `geometry.head_frame` the `face_centred` kind uses: the
  two ocular world origins of `world_from_bone`, decoded as the recorded
  uniform-scale affines so the shipped records are usable at all (REVIEW of
  RV_POSED_FACE_AND_EYE_READBACK_BRB, B1), bound by a rest frame that must be
  present in full (B3).
* the mirror term in millimetres -- `eyes.Left.lens_landmark_m` reflected across
  that plane, measured against `eyes.Right.lens_landmark_m`.
* the mirror term in pixels -- the projection of that reflected left lens,
  measured against the centroid this frame's `eye-right` pass actually observes.
  When the reflected point is not projectable into the delivery crop there is no
  mirror in pixels to report: the row is named `eye_mirror_projection`, states
  the status, and `eye_mirror_px` is absent rather than a zero nobody measured
  (B2).
* each lens against its own pass -- the projection of the lens measured against
  the centroid of its own mask, so one eye is never compared with the other
  eye's pixels.

Report order per frame: facts record, rest binding, posed bones, head forward,
landmarks, `eye_mirror_mm`, the shot, the raster binding, then per side the mask
extent, area, blob count, projection and centroid, and last the pixel mirror
term.  The millimetre term is measured *before* the shot is asked for, so a
proven asymmetry survives the loss of its pixel witness: the verdict stays
`fail` and the reason names the millimetre breach and the unavailable witness.
A mask below the area floor still contributes its measured area (B4).

Every breach carries its own frame, so distinct failures on distinct frames
reopen at their own coordinates (B5).  A params map that describes live or
captured material is refused by `LIVE_EXECUTION_PARKED` before any input is read.
"""

import math

from review.pose_residuals import geometry
from review.pose_residuals.geometry import require_fixture

KIND = "eye_symmetry"

#: 1 mm is `EYE_MIRROR_LIMIT_MM` [CITED: view-u1b/face_axis.py:14], 1 px is the
#: contract's [TARGET] mirror limit (CTX_RV_fixtures.md:112), 4 px is the house
#: reprojection limit [CITED: view-u1b/media.py:430] and 100 px is the house mask
#: floor from the same place.
DEFAULT_PARAMS = {"mirror_mm": 1.0, "mirror_px": 1.0, "reprojection_px": 4.0,
                  "min_mask_px": 100.0, "rest_binding_mm": 1.0, "rest_basis_deg": 1.0,
                  "rest_skew_deg": 1.0, "pose_basis_deg": 2.0, "min_separation_mm": 1.0}

#: `(mask role, eye side, facts key)` in the order the rows are emitted.
LANDMARKS = (("eye-left", "Left", "eye_left_lens_landmark_m"),
             ("eye-right", "Right", "eye_right_lens_landmark_m"))

UNITS = {"eye_mirror_mm": "mm", "eye_mirror_px": "px",
         "eye_left_reprojection_px": "px", "eye_right_reprojection_px": "px",
         "rest_skew_deg": "deg"}


def evaluate(frames, facts, view, params):
    """Return one `rea.review.result.v0` row for an `eye_symmetry` question.

    `frames` yields ordered `(one-based n, RGB uint8 HxWx3)` pairs whose extent is
    the delivery crop.  `facts[n]` is that frame's posed record, `facts.rest` the
    lane's rest frame and `facts.mask(n, role)` a crop-local 2-D pass for `role`
    in `{'eye-left', 'eye-right'}`.  `view(n, 'shot')` is the calibrated view: an
    object whose `project(world)` returns `(crop-local pixel or None, axial depth,
    status)` and whose `raster.window` is that same crop.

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
    """Decide one frame: the mirror in millimetres, then both lenses in pixels."""
    height, width = int(rgb.shape[0]), int(rgb.shape[1])
    frame = geometry.Frame(number, (0, 0, width, height))
    posed = geometry.record(facts, number)
    if posed is None:
        return frame.miss("facts_record", 0.0, 1.0,
                          text="no facts record describes this frame")
    head, defect = geometry.head_frame(posed, geometry.rest_of(facts), params, settings)
    if head is None:
        return frame.miss(*defect[:3], text=defect[3])
    eyes = posed.get("eyes")
    left = geometry.vector3(geometry.member(geometry.member(eyes, "Left"), "lens_landmark_m"))
    right = geometry.vector3(geometry.member(geometry.member(eyes, "Right"),
                                             "lens_landmark_m"))
    if left is None or right is None:
        return frame.miss("eye_landmarks", 0.0, 1.0,
                          text="a lens landmark is absent or ambiguous")
    reflected = geometry.reflect(left, head["point"], head["lateral"])
    frame.metric("eye_mirror_mm", geometry.length(geometry.subtract(reflected, right)) * 1000.0,
                 settings["mirror_mm"])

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

    observed = {}
    pictures = {}
    for role, side, fact_name in LANDMARKS:
        landmark = left if side == "Left" else right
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
                              text=f"the {role} lens is {status} in view({number}, 'shot'), so "
                                   f"it has no observable extent")
        error = math.hypot(pixel[0] - centre[0], pixel[1] - centre[1])
        frame.cross(fact_name, pixel, centre, error, settings["reprojection_px"])
        frame.pixel(name + "_reprojection_px", error, settings["reprojection_px"], box)
        observed[side] = centre
        pictures[role] = picture

    frame.check_eye_masks(pictures["eye-left"], pictures["eye-right"])
    if frame.missing is not None:
        return frame
    mirrored, _depth, status = geometry.projection(shot, reflected)
    if mirrored is None or status != geometry.IN_FRAME:
        return frame.miss("eye_mirror_projection", 0.0, 1.0,
                          text=f"the mirrored left lens is {status} in view({number}, 'shot'), "
                               f"so there is no mirror in pixels to report: eye_mirror_px is "
                               f"absent rather than a value nobody measured")
    centre = observed["Right"]
    error = math.hypot(mirrored[0] - centre[0], mirrored[1] - centre[1])
    frame.cross("mirrored_left_lens_landmark_m", mirrored, centre, error, settings["mirror_px"])
    frame.pixel("eye_mirror_px", error, settings["mirror_px"])
    return frame


def _pass_reason(frame, span):
    mirror_mm, mirror_mm_limit = frame.residuals["eye_mirror_mm"]
    mirror_px, mirror_px_limit = frame.residuals["eye_mirror_px"]
    _, reprojection, reprojection_limit = max(
        (item for item in frame.pixels if item[0].endswith("_reprojection_px")),
        key=lambda item: item[1])
    areas = ", ".join(f"{role} {area} px" for role, area in frame.masks)
    return (f"{span}: the left lens mirrored across the posed sagittal plane lands "
            f"{mirror_mm:.3f} mm and {mirror_px:.3f} px from the observed right lens "
            f"within {mirror_mm_limit:.3f} mm and {mirror_px_limit:.3f} px, both own "
            f"reprojections stay within {reprojection:.3f} px against "
            f"{reprojection_limit:.3f} px, and the mask areas of that frame are {areas}")
