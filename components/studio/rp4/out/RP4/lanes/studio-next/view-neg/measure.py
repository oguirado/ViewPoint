"""Independent geometry, pass and pixel measurements used by the fixture gate."""
from math import atan2, degrees

import numpy as np
from PIL import Image

from common import DIMENSIONS, SUBJECTS

VISOR_LIMIT_DEG = 3.0  # view-u1b/face_axis.py
EYE_LIMIT_MM = 1.0  # view-u1b/face_axis.py
FRONT_LIMIT_PX = 4.0  # REA Vision SDK face_centred
OUTSIDE_MAX_CODE = 2
REGION_PAD_PX = 32
MAX_REGION_FRACTION = .30
MIN_ID_COVERAGE = 32768
LABELS = {name: index for index, name in enumerate(SUBJECTS[:-1], 1)}


def vector(x):
    v = np.asarray(x, dtype=np.float64)
    if v.shape != (3,) or not np.isfinite(v).all():
        raise ValueError(f"invalid world vector {x}")
    return v


def normalized(x):
    length = np.linalg.norm(x)
    if length <= 1e-8:
        raise ValueError("degenerate geometry")
    return x / length


def mirror_mm(center, normal, eyes):
    right = vector(eyes["Right"]) - center
    left = vector(eyes["Left"]) - center
    reflection = right - 2 * right.dot(normal) * normal
    return float(1000 * np.linalg.norm(reflection - left))


def geometry(center, visor, forward, up, lateral, eyes):
    center, visor, forward, up, lateral = map(vector, (center, visor, forward, up, lateral))
    direction = normalized(visor - center)
    axis = normalized(np.cross(direction, up))
    angle = degrees(atan2(np.linalg.norm(np.cross(direction, forward)), direction.dot(forward)))
    return {
        "visor_angle_deg": angle,
        "visor_signed_deg": degrees(atan2(np.dot(np.cross(forward, direction), up),
                                          np.dot(forward, direction))),
        "eye_mirror_mm": mirror_mm(center, axis, eyes),
        "eye_mirror_head_plane_mm": mirror_mm(center, normalized(lateral), eyes),
    }


def neutral_geometry(facts):
    r = facts["face_axis"]["neutral"]
    return geometry(r["center_m"], r["visor_center_m"], r["forward_world"], r["up_world"],
                    r["sagittal_normal_world"], r["eye_front_center_m"])


def posed_geometry(facts):
    r = facts["face_axis"]
    return geometry(r["head_center_m"], r["visor_landmark_m"], r["head_rest_forward_transported_world"],
                    r["head_up_world"], r["head_sagittal_normal_world"],
                    {side: eye["lens_landmark_m"] for side, eye in facts["eyes"].items()})


def project(camera, point):
    view = np.asarray(camera["view_matrix"], dtype=np.float64).reshape(4, 4)
    projector = np.asarray(camera["projection_matrix"], dtype=np.float64).reshape(4, 4)
    local = view @ np.append(vector(point), 1.)
    clip = projector @ local
    if not np.isfinite(clip).all() or clip[3] <= 0:
        raise ValueError("landmark outside calibrated projection depth")
    x0, y0, _, _ = camera["raster"]["crop"]
    w, h = camera["raster"]["width"], camera["raster"]["height"]
    return np.asarray(((1 + clip[0] / clip[3]) * w / 2 - x0,
                       (1 - clip[1] / clip[3]) * h / 2 - y0))


def read_png(path, mode=None):
    with Image.open(path) as image:
        if image.format != "PNG" or image.size != DIMENSIONS:
            raise ValueError(f"invalid PNG or raster: {path}")
        if mode and image.mode != mode:
            raise ValueError(f"expected mode {mode}: {path}, observed {image.mode}")
        return np.asarray(image).copy()


def raster_mask(path):
    mask = read_png(path)
    if mask.ndim != 2 or not np.issubdtype(mask.dtype, np.integer):
        raise ValueError(f"invalid Cryptomatte coverage {path}")
    if mask.dtype == np.uint8:
        return mask.astype(np.uint16) * 257
    if mask.min() < 0 or mask.max() > 65535:
        raise ValueError(f"Cryptomatte coverage outside 16-bit range {path}")
    return mask.astype(np.uint16)


def id_raster(masks):
    ids = np.zeros(masks["visor"].shape, dtype=np.uint8)
    winner = np.full(ids.shape, MIN_ID_COVERAGE - 1, dtype=np.uint16)
    for name, value in LABELS.items():
        coverage = masks[name]
        visible = coverage > winner
        ids[visible] = value
        winner[visible] = coverage[visible]
    return ids


def coords(mask):
    y, x = np.where(mask)
    if not x.size:
        return None
    return {"bbox_px": [int(x.min()), int(y.min()), int(x.max()) + 1, int(y.max()) + 1],
            "centroid_px": [float(x.mean() + .5), float(y.mean() + .5)],
            "pixels": int(x.size)}


def observed(ids, masks, landmark_px, label):
    index = LABELS[label]
    object_pixels = ids == index
    result = coords(object_pixels)
    point = np.asarray(landmark_px)
    height, width = ids.shape
    landmark = {"landmark_visibility": "outside_raster", "landmark_pixel_id": None,
                "landmark_coverage_u16": None, "support_centroid_px": None,
                "support_residual_px": None}
    if 0 <= point[0] < width and 0 <= point[1] < height:
        x, y = map(int, point)
        pixel_id = int(ids[y, x])
        occluder = next((name for name, value in LABELS.items() if value == pixel_id), None)
        visibility = "indeterminate"
        if pixel_id == index:
            visibility = "visible"
        elif occluder and masks[occluder][y, x] == 65535:
            visibility = "occluded"
        landmark.update(landmark_visibility=visibility, landmark_pixel_id=pixel_id,
                        landmark_coverage_u16=int(masks[label][y, x]))
    if result is None:
        return dict(landmark, visibility="unobserved", bbox_px=None, centroid_px=None,
                    pixels=0, residual_px=None, limit_px=None)
    x0, y0, x1, y1 = result["bbox_px"]
    diagonal = np.hypot(x1 - x0, y1 - y0)
    limit = min(40., max(6., .55 * diagonal))
    residual = np.linalg.norm(point - result["centroid_px"])
    if landmark["landmark_visibility"] == "visible":
        # A local footprint limits the effect of distant silhouette pixels. The
        # acceptance radius is smaller than the support radius.
        ys, xs = np.nonzero(object_pixels[y0:y1, x0:x1])
        centres = np.column_stack((xs + x0 + .5, ys + y0 + .5))
        local = centres[np.linalg.norm(centres - point, axis=1) <= 2 * limit]
        centroid = local.mean(axis=0)
        landmark.update(support_centroid_px=centroid.tolist(),
                        support_residual_px=float(np.linalg.norm(point - centroid)))
    return dict(result, **landmark, visibility="visible", residual_px=float(residual), limit_px=float(limit))


def face_region(mask_positive, mask_adverse):
    # Include every nonzero Cryptomatte pixel and use fixed padding for the film filters.
    region = coords((mask_positive != 0) | (mask_adverse != 0))
    if region is None:
        raise ValueError("empty face-region visibility")
    x0, y0, x1, y1 = region["bbox_px"]
    w, h = DIMENSIONS
    return (x0, y0, x1, y1), (max(0, x0 - REGION_PAD_PX), max(0, y0 - REGION_PAD_PX),
                              min(w, x1 + REGION_PAD_PX), min(h, y1 + REGION_PAD_PX))


def isolated_beauty(positive, adverse, region):
    """Keep the rendered face, with a linear feather through the filter padding."""
    (left, top, right, bottom), (x0, y0, x1, y1) = region
    y, x = np.ogrid[y0:y1, x0:x1]
    dx = np.maximum(0, np.maximum(left - x, x - right + 1))
    dy = np.maximum(0, np.maximum(top - y, y - bottom + 1))
    weight = (REGION_PAD_PX - np.maximum(dx, dy))[..., None]
    clean = positive[y0:y1, x0:x1].astype(np.int32)
    mutant = adverse[y0:y1, x0:x1].astype(np.int32)
    result = positive.copy()
    result[y0:y1, x0:x1] = (weight * mutant + (REGION_PAD_PX - weight) * clean
                             + REGION_PAD_PX // 2) // REGION_PAD_PX
    return result


def outside_difference(positive, adverse, region):
    if (positive.shape != adverse.shape or positive.ndim != 3 or positive.shape[-1] not in (3, 4)
            or positive.dtype != np.uint8 or adverse.dtype != np.uint8):
        raise ValueError("beauties must have matched 8-bit RGB or RGBA rasters")
    _, (x0, y0, x1, y1) = region
    w, h = DIMENSIONS
    outside = np.ones(positive.shape[:2], dtype=bool)
    outside[y0:y1, x0:x1] = False
    differences = np.abs(positive.astype(np.int16) - adverse.astype(np.int16))
    outside_diffs = differences[outside]
    return {"maximum_code_difference": int(outside_diffs.max()),
            "changed_outside_pixels": int(np.count_nonzero(outside_diffs.max(axis=1))),
            "maximum_inside_code_difference": int(differences[~outside].max()),
            "outside_pixels": int(outside.sum()), "excluded_bbox_px": [x0, y0, x1, y1],
            "excluded_fraction": (x1 - x0) * (y1 - y0) / (w * h)}
