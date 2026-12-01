# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixture tests for the calibrated input binding.

The rig is the cited one (CTX_RV_fixtures.md:91-104): 640x360 film, 36 mm lens,
sensor 36x24, AUTO, near 0.1/far 100, camera at (0, -3.2, 1.2) looking along +Y,
visor landmark (0, 0, 1.2) at (320.000, 180.000).  Every `--view` module is an
owned stand-in written into the temporary tree: the supplied `view-u2/view.py`
needs Blender, so the calibrated path is exercised through a stand-in that copies
its `capture(scene, frame, cameras, *, eye, oblique, hero_raster, study_raster)`
signature and its `(row, views)` return shape, declared as a fixture.  One test
reads the supplied module read-only, when the pack is present, to confirm the
trusted digest and the signature constant.  `review/inputs` is only ever opened
for reading.

Two rigs stand in for the two shipped layouts.  `declare_rows` gives a snapshot
row the `facts.camera` key set, its `eyes` and its `world_from_bone`, which is
what both view lanes really write and what `strip_facts` leaves as the only
declaration of a recording-only lane; `DeliveryShots` writes a `SHOTS.json`
shots[] table beside `.runtime/delivery` rows, the layout `view-u3` ships.  The
`ShippedLane` oracle then binds the real `view-u2` lane, when the pack is on the
host, so the bind the fixtures stand in for is exercised on the lane itself.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

from review.inputs import adapter, recorded_view
from review.inputs.test_adapter import (
    EYE_NAMES, EYE_WORLD_FROM_CAMERA, FILM, RIG_WORLD_FROM_CAMERA, SHOT_NAME,
    Lane, centroid, facts_document, pose, role_pass, png_gray8,
)
from review.calibration import binding

RECORDED_VIEW = Path(adapter.__file__).resolve().with_name("recorded_view.py")
RECORDED_DIGEST = sha256(RECORDED_VIEW.read_bytes()).hexdigest()
INPUTS = Path(adapter.__file__).resolve().parent
SUPPLIED = Path("/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next"
                "/view-u2/view.py")
FILM_GATE = (640, 360, None)
CROP = (100, 60, 420, 240)
CROP_GATE = (640, 360, CROP)
VISOR_WORLD = (0.0, 0.0, 1.2)
VISOR_FILM_PIXEL = (320.0, 180.0)
OFF_AXIS_WORLD = (0.5, 0.0, 1.2)
OFF_AXIS_36MM_PIXEL = 420.0
OFF_AXIS_43MM_PIXEL = 439.4444
VISOR_CROP_PIXEL = (220.0, 120.0)
ABOVE_WORLD = (0.0, 0.0, 1.4)
ABOVE_SQUARE_PIXEL = 140.0
ABOVE_ANAMORPHIC_PIXEL = 100.0
UNSET = object()

#: A module that needs Blender's interpreter, like the supplied one.
BLENDER_MODULE = '''"""Owned stand-in for view-u2/view.py: needs Blender's interpreter."""
import bpy  # noqa: F401
from mathutils import Matrix  # noqa: F401


def load(lane_root):
    raise AssertionError("an unimportable module must never be reached")


def capture(scene, frame, cameras, *, eye=None, oblique=None, hero_raster=None,
            study_raster=None):
    raise AssertionError("an unimportable capture must never be reached")
'''

#: A stand-in with the supplied capture API's signature and return shape.
CAPTURE_MODULE = '''"""Owned stand-in for the supplied capture API: same signature, same return shape."""
import numpy as np


def _projection(film, lens, sensor, fit, aspect, near, far):
    width, height = film
    ycor = aspect[1] / aspect[0]
    resolved = fit
    if resolved == "AUTO":
        resolved = "HORIZONTAL" if width >= ycor * height else "VERTICAL"
    chosen = sensor[1] if fit == "VERTICAL" else sensor[0]
    view_fac = width if resolved == "HORIZONTAL" else ycor * height
    scale = lens * view_fac / chosen
    matrix = np.zeros((4, 4))
    matrix[0, 0] = 2 * scale / width
    matrix[1, 1] = 2 * scale / (ycor * height)
    matrix[2, 2] = -(far + near) / (far - near)
    matrix[2, 3] = -2 * far * near / (far - near)
    matrix[3, 2] = -1
    return matrix


def _record(matrix, film, lens, near, far, aspect=(1.0, 1.0), crop=None):
    matrix = np.asarray(matrix, dtype=float).reshape(4, 4)
    return {"status": "resolved",
            "world_from_camera": matrix.reshape(-1).tolist(),
            "view_matrix": np.linalg.inv(matrix).reshape(-1).tolist(),
            "projection_matrix": _projection(film, lens, (36.0, 24.0), "AUTO", aspect,
                                             near, far).reshape(-1).tolist(),
            "raster": {"width": film[0], "height": film[1],
                       "pixel_aspect_x": aspect[0], "pixel_aspect_y": aspect[1],
                       "crop": None if crop is None else list(crop)},
            "optics": {"type": "PERSP", "lens_mm": lens, "sensor_width_mm": 36.0,
                       "sensor_height_mm": 24.0, "sensor_fit": "AUTO", "shift_x": 0.0,
                       "shift_y": 0.0, "near_m": near, "far_m": far}}


class Posed:
    def __init__(self, record):
        self._record = record

    def to_record(self):
        return dict(self._record)


class Unresolved:
    status = "unresolved"

    def __init__(self, reason):
        self.reason = reason


def capture(scene, frame, cameras, *, eye=None, oblique=None, hero_raster=None,
            study_raster=None):
    film = tuple(scene["film"])
    aspect = tuple(scene.get("pixel_aspect", (1.0, 1.0)))
    views = {}
    for name in cameras:
        views[name] = Posed(_record(scene["world_from_camera"], film,
                                    float(scene["lens_mm"]), 0.1, 100.0, aspect,
                                    scene.get("crop")))
    for name, matrix in (scene.get("eyes") or {}).items():
        views[name] = Posed(_record(matrix, (512, 484), float(scene.get("eye_lens", 30.0)),
                                    0.008, 100.0))
    if scene.get("unresolved"):
        views[cameras[0]] = Unresolved("camera not evaluated")
    row = {"schema": "rp4.sn-view-u2.snapshot/v1",
           "frame": frame + int(scene.get("frame_offset", 0)),
           "camera": {"object": cameras[0],
                      "world_from_camera": list(scene["world_from_camera"]),
                      "lens_mm": float(scene.get("declared_lens_mm", scene["lens_mm"])),
                      "sensor_mm": [36.0, 24.0], "sensor_fit": "AUTO",
                      "shift_xy": [0.0, 0.0]},
           "views": {name: (view.to_record() if hasattr(view, "to_record")
                            else {"status": view.status, "reason": view.reason})
                     for name, view in views.items()}}
    return row, views
'''

#: The qualified environment's capture driver: scene and cameras, offline.
DRIVER_MODULE = '''"""Owned fixture driver: the scene and cameras a qualified run would open."""
import json


def open_capture(scene_bytes, lane_root):
    scene = json.loads(scene_bytes.decode("utf-8"))
    if not scene.get("camera_name"):
        raise ValueError("the scene declares no camera")
    return {"scene": scene, "cameras": [scene["camera_name"]]}
'''

#: A driver that returns the wrong shape.
BROKEN_DRIVER_MODULE = '''"""Owned fixture driver that returns no scene."""


def open_capture(scene_bytes, lane_root):
    return {"cameras": ["CINE FIX"]}
'''

#: A capture entry whose signature is not the supplied one.
NARROW_CAPTURE_MODULE = '''"""Owned stand-in whose capture takes fewer arguments."""


def capture(scene, frame):
    return {}, {}
'''

#: A capture entry that renames one of the three positional parameters.
POSITIONAL_CAPTURE_MODULE = '''"""Owned stand-in whose capture renames a positional parameter."""


def capture(scene, index, cameras, *, eye=None, oblique=None, hero_raster=None,
            study_raster=None):
    return {}, {}
'''

#: A `load` source that answers from a lane the facts did not come from.
FOREIGN_LANE_MODULE = '''"""Owned stand-in for a source that silently opens another lane."""


class Source:
    pins = {}

    def __init__(self, lane):
        self.lane = lane

    def __call__(self, frame, which="shot"):
        return None


def load(lane_root):
    return Source("__ELSEWHERE__")
'''

#: A `load` source that returns the lane's raw rows, unresolved included.
RAW_CAPTURE_MODULE = '''"""Owned stand-in for a --view module that returns raw capture rows."""
import json
from pathlib import Path


class Source:
    pins = {}

    def __init__(self, lane, rows):
        self.lane = lane
        self.rows = rows

    def __call__(self, frame, which="shot"):
        row = self.rows.get(frame)
        if row is None:
            return None
        views = row.get("views") or {}
        if which == "shot":
            name = (row.get("camera") or {}).get("object")
            return views.get(name) if name in views else None
        side = which.split("_")[1]
        for key in views:
            if "eye" in key.lower() and side in key.lower():
                return views[key]
        return None


def load(lane_root):
    path = Path(lane_root) / "snapshots.jsonl"
    rows = {}
    for line in path.read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["frame"]] = row
    return Source(lane_root, rows)
'''


def projection(film, lens, near=0.1, far=100.0, aspect=(1.0, 1.0), sensor=(36.0, 24.0),
               fit="AUTO", shift=(0.0, 0.0)):
    """`Optics.projection` of the supplied module (view-u2/view.py:98-122)."""
    width, height = film
    ycor = aspect[1] / aspect[0]
    resolved = fit
    if resolved == "AUTO":
        resolved = "HORIZONTAL" if width >= ycor * height else "VERTICAL"
    chosen = sensor[1] if fit == "VERTICAL" else sensor[0]
    view_fac = width if resolved == "HORIZONTAL" else ycor * height
    scale = lens * view_fac / chosen
    matrix = np.zeros((4, 4), dtype=float)
    matrix[0][0] = 2.0 * scale / width
    matrix[0][2] = 2.0 * shift[0] * view_fac / width
    matrix[1][1] = 2.0 * scale / (ycor * height)
    matrix[1][2] = 2.0 * shift[1] * view_fac / (ycor * height)
    matrix[2][2] = -(far + near) / (far - near)
    matrix[2][3] = -2.0 * far * near / (far - near)
    matrix[3][2] = -1.0
    return matrix


def shot(crop=None, lens=36.0, transform=RIG_WORLD_FROM_CAMERA, near=0.1, far=100.0,
         aspect=(1.0, 1.0)):
    """The `to_record` shape view-u2/view.py:209 serializes, with an explicit gate."""
    record = pose(transform, FILM, lens, near, far)
    record["raster"]["crop"] = None if crop is None else list(crop)
    record["raster"]["pixel_aspect_x"], record["raster"]["pixel_aspect_y"] = aspect
    record["projection_matrix"] = projection(FILM, lens, near, far, aspect).reshape(-1).tolist()
    return record


def eye_record(side, offset=(0.0, 0.0, 0.0)):
    record = pose(EYE_WORLD_FROM_CAMERA[side], (512, 484), 30.0, 0.008, 100.0)
    matrix = np.asarray(record["world_from_camera"], dtype=float).reshape(4, 4)
    matrix[:3, 3] += np.asarray(offset, dtype=float)
    record["world_from_camera"] = matrix.reshape(-1).tolist()
    record["view_matrix"] = np.linalg.inv(matrix).reshape(-1).tolist()
    return record


def eye_bones():
    """The bone matrices `view-u2/view.py:218` would compose with the 7 mm mount."""
    bones = {}
    for which, name in binding.EYE_BONES.items():
        side = binding.EYE_SIDES[which].lower()
        mounted = np.asarray(EYE_WORLD_FROM_CAMERA[side], dtype=float).reshape(4, 4)
        bone = mounted @ np.linalg.inv(np.asarray(binding.EYE_FROM_CAMERA, dtype=float))
        bones[name] = bone.reshape(-1).tolist()
    return bones


def scene_document(crop=None, aspect=(1.0, 1.0), lens=36.0, eyes=True, **extra):
    document = {"camera_name": SHOT_NAME, "film": list(FILM),
                "crop": None if crop is None else list(crop), "lens_mm": lens,
                "pixel_aspect": list(aspect),
                "world_from_camera": list(RIG_WORLD_FROM_CAMERA),
                "eyes": {"U2 | Right eye POV": list(EYE_WORLD_FROM_CAMERA["right"]),
                         "U2 | Left eye POV": list(EYE_WORLD_FROM_CAMERA["left"])}
                if eyes else {}}
    document.update(extra)
    return document


def rewrite(lane, change):
    """Rewrite every row of the lane's snapshots.jsonl through `change`."""
    path = lane.bindings["snapshots"]
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for number, row in enumerate(rows):
        change(row, number)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    return path


def crop_coverage(lane, crop):
    """Re-encode the lane's geometry passes at the crop extent (202 of 251 in `face`)."""
    x0, y0, x1, y1 = crop
    coverage = lane.root / "evidence" / "coverage"
    lines = []
    for frame in lane.frames:
        files = {}
        for role in adapter.ROLES:
            data = png_gray8(role_pass(role)[y0:y1, x0:x1])
            name = f"{role}-{frame:04d}.png"
            (coverage / name).write_bytes(data)
            files[f"evidence/coverage/{name}"] = sha256(data).hexdigest()
        lines.append(json.dumps({"frame": frame, "files": files}))
    (lane.root / "evidence" / "render-frames.jsonl").write_text("\n".join(lines) + "\n")


def trees(root):
    """{relative path: sha256} of every source file under `root`, for a no-write check."""
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in sorted(Path(root).rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts}


def camera_block(lens=36.0, transform=RIG_WORLD_FROM_CAMERA, sensor=(36.0, 24.0), fit="AUTO",
                 shift=(0.0, 0.0), name=SHOT_NAME):
    """The `facts.camera` key set a snapshot row carries beside its facts twin."""
    return {"object": name, "world_from_camera": list(transform), "lens_mm": lens,
            "sensor_mm": [float(sensor[0]), float(sensor[1])], "sensor_fit": fit,
            "shift_xy": [float(shift[0]), float(shift[1])],
            "focus_distance_m": 3.2, "aperture_fstop": 4.0}


def declare_rows(lane, camera=None, bones=False, change=None):
    """Give every snapshot row the camera block, eyes and bones the U2 lane declares."""
    def edit(row, number):
        row["camera"] = camera_block() if camera is None else dict(camera)
        if bones:
            document = facts_document(number + 1, SHOT_NAME)
            row["eyes"] = document["eyes"]
            row["world_from_bone"] = eye_bones()
        if change is not None:
            change(row)
    return rewrite(lane, edit)


def rewrite_record(lane, change, frame=1):
    """Rewrite one frame's record through `change`, leaving its row as it declared."""
    rewrite(lane, lambda row, number: change(row) if number == frame - 1 else None)
    return lane


def strip_facts(lane):
    """The lane as both shipped view lanes are: a recording with no facts/."""
    shutil.rmtree(lane.root / "facts")
    (lane.root / "rest-frame.json").unlink()
    assert not (lane.root / "facts").exists()
    return lane


def translate_view(row, metres):
    """Move the served camera `metres` along its own forward axis, matrix coherent."""
    matrix = np.asarray(row["view"]["world_from_camera"], dtype=float).reshape(4, 4)
    matrix[1, 3] += metres
    row["view"]["world_from_camera"] = matrix.reshape(-1).tolist()
    row["view"]["view_matrix"] = np.linalg.inv(matrix).reshape(-1).tolist()


def rewrite_delivery(lane, change, frame=1):
    """Rewrite one delivery row through `change`."""
    path = lane.bindings["delivery"] / f"{frame:04d}.json"
    row = json.loads(path.read_text())
    change(row)
    path.write_text(json.dumps(row))
    return row


def own_geometry(lane, change=None):
    """The `SHOTS.json:evidence` document a delivery lane declares, per frame."""
    frames = []
    for frame in lane.frames:
        row = json.loads((lane.bindings["delivery"] / f"{frame:04d}.json").read_text())
        view = row["view"]
        if change is not None:
            view = json.loads(json.dumps(view))
            change(view, frame)
        frames.append({"frame": frame, "view": view})
    directory = lane.root / "evidence"
    directory.mkdir(exist_ok=True)
    path = directory / "geometry.json"
    path.write_text(json.dumps({"schema": "owned geometry/v1", "frames": frames}))
    return path


def dolly(metres, base=RIG_WORLD_FROM_CAMERA):
    """The rig camera moved `metres` along its own forward axis."""
    moved = list(base)
    moved[7] = base[7] + metres
    return moved


class Bound(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rv-binding-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def lane(self, name="lane", **kwargs):
        return Lane(self.tmp / name, **kwargs)

    def producer(self, name="view-u2/view.py", body="# owned stand-in\n"):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        return path

    def declared(self, lane, name="view-u2/view.py"):
        """A lane that names its recording's producer the way view-u3 does."""
        path = self.producer(name)
        (lane.root / "SHOTS.json").write_text(
            json.dumps({"schema": "rp4.sn-view-u3.shots/v1", "projection_api": name}))
        return path

    @staticmethod
    def identity_of(producer):
        return {"name": "view-u2/view.py",
                "sha256": sha256(Path(producer).read_bytes()).hexdigest()}

    def recorded(self, lane, rasters=None, producer=UNSET, **kwargs):
        """Open the shipped recorded reader over `lane`, as a declared fixture."""
        if producer is UNSET:
            producer = self.declared(lane)
        kwargs.setdefault("fixture", True)
        kwargs.setdefault("calibrated", self.identity_of(producer))
        return binding.load_inputs(lane.root, RECORDED_VIEW, rasters, **kwargs)

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(adapter.InputRefused) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        return caught.exception

    # -- the calibrated path's fixtures ---------------------------------------

    def module(self, body, name="calibrated/view.py"):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        return path

    def driver(self, body=DRIVER_MODULE, name="calibrated/driver.py"):
        return self.module(body, name)

    def scene(self, lane, **kwargs):
        path = lane.root / "scene.json"
        path.write_text(json.dumps(scene_document(**kwargs)))
        return path

    def environment(self, driver, scene="scene.json", **extra):
        document = {"name": "owned-rig-qualified",
                    "driver": {"module": str(driver), "callable": "open_capture"},
                    "scene": scene}
        document.update(extra)
        return document

    def receipt(self, digest=None, name="environment.json"):
        path = self.tmp / name
        body = json.dumps({"interpreter": "/opt/blender/4.2/python",
                           "module_sha256": digest or binding.CALIBRATED_MODULE["sha256"]})
        path.write_text(body)
        return path, sha256(body.encode()).hexdigest()


class Projection(Bound):
    def test_known_landmark_through_a_shifted_crop(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["raster"].update(crop=list(CROP)))
        crop_coverage(lane, CROP)
        facts, view = self.recorded(lane, {1: CROP_GATE}, producer)
        pose_1 = view(1, "shot")
        pixel, depth, status = pose_1.project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(depth, 3.2, places=12)
        self.assertAlmostEqual(pixel[0], VISOR_CROP_PIXEL[0], places=9)
        self.assertAlmostEqual(pixel[1], VISOR_CROP_PIXEL[1], places=9)
        # the same landmark one crop origin away from the film gate
        self.assertAlmostEqual(pixel[0] + CROP[0], VISOR_FILM_PIXEL[0], places=9)
        self.assertAlmostEqual(pixel[1] + CROP[1], VISOR_FILM_PIXEL[1], places=9)
        self.assertEqual(view.bound(1)["gate"]["source"], "caller")
        self.assertEqual(view.bound(1)["gate"]["crop"], list(CROP))

    def test_crop_local_matte_and_pixel_are_one_gate(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["raster"].update(crop=list(CROP)))
        crop_coverage(lane, CROP)
        facts, view = self.recorded(lane, {1: CROP_GATE}, producer)
        visor = facts.mask(1, "visor")
        self.assertIsNotNone(visor)
        self.assertEqual(visor.shape, (CROP[3] - CROP[1], CROP[2] - CROP[0]))
        self.assertEqual(int(np.count_nonzero(visor)), 144)
        pixel, _, status = view(1, "shot").project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(centroid(visor)[0], pixel[0], places=6)
        self.assertAlmostEqual(centroid(visor)[1], pixel[1], places=6)
        right = facts.mask(1, "eye-right")
        self.assertIsNotNone(right)
        self.assertAlmostEqual(centroid(right)[0], 334.0 - CROP[0], places=6)
        self.assertAlmostEqual(centroid(right)[1], 180.0 - CROP[1], places=6)

    def test_inverse_ray_round_trips_through_the_bound_crop(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["raster"].update(crop=list(CROP)))
        _, view = self.recorded(lane, {1: CROP_GATE}, producer)
        shot_view = view(1, "shot")
        for world in (VISOR_WORLD, (0.3, 0.5, 1.4), (-0.4, -0.6, 1.2), (0.2, 1.4, 1.2)):
            pixel, depth, status = shot_view.project(world)
            self.assertEqual(status, "in_frame", world)
            ray = shot_view.ray(pixel)
            self.assertIsNotNone(ray)
            origin, direction = ray
            self.assertAlmostEqual(float(np.linalg.norm(direction)), 1.0, places=12)
            along = float(np.dot(np.asarray(world) - origin, direction))
            self.assertGreater(along, 0.0)
            closest = origin + along * direction
            self.assertLess(float(np.linalg.norm(np.asarray(world) - closest)), 1e-9)
        self.assertIsNone(shot_view.ray((CROP[2] - CROP[0], 0.0)))
        self.assertIsNone(shot_view.ray((-1e-3, 10.0)))

    def test_binding_ledger_binds_lane_frame_camera_gate_optics_and_projection(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["raster"].update(crop=list(CROP)))
        facts, view = self.recorded(lane, {1: CROP_GATE}, producer)
        ledger = view.bound(1, "shot")
        self.assertEqual(ledger["frame"], 1)
        self.assertEqual(ledger["role"], "shot")
        self.assertTrue(ledger["available"])
        self.assertIsNone(ledger["reason"])
        self.assertEqual(ledger["lane"], str(facts.lane))
        self.assertEqual(ledger["camera"], SHOT_NAME)
        self.assertEqual(ledger["gate"]["width"], FILM[0])
        self.assertEqual(ledger["gate"]["height"], FILM[1])
        self.assertEqual(ledger["gate"]["crop"], list(CROP))
        self.assertEqual(ledger["gate"]["pixel_aspect_x"], 1.0)
        self.assertAlmostEqual(ledger["optics"]["lens_mm"], 36.0)
        self.assertAlmostEqual(ledger["optics"]["sensor_width_mm"], 36.0)
        self.assertAlmostEqual(ledger["optics"]["sensor_height_mm"], 24.0)
        self.assertEqual(ledger["optics"]["sensor_fit"], "AUTO")
        self.assertAlmostEqual(ledger["optics"]["near_m"], 0.1)
        self.assertAlmostEqual(ledger["optics"]["far_m"], 100.0)
        self.assertEqual(ledger["transform"], list(RIG_WORLD_FROM_CAMERA))
        self.assertEqual(len(ledger["projection"]), 16)
        self.assertAlmostEqual(ledger["projection"][0], 2.0, places=12)
        self.assertAlmostEqual(ledger["projection"][5], 32.0 / 9.0, places=12)
        self.assertTrue(ledger["facts"]["present"])
        for field in ("camera_name", "world_from_camera", "lens_mm", "sensor_width_mm",
                      "sensor_height_mm", "sensor_fit", "shift_x", "shift_y"):
            self.assertIn(field, ledger["facts"]["checked"])
        source = ledger["source"]
        self.assertEqual(source["kind"], binding.RAN_RECORDED)
        self.assertEqual(source["module_sha256"], RECORDED_DIGEST)
        self.assertEqual(source["identity"]["name"], "view-u2/view.py")
        self.assertFalse(source["identity"]["trusted"])
        self.assertTrue(source["identity"]["fixture"])
        self.assertFalse(source["qualified"])
        self.assertTrue(source["producer"]["verified"])
        self.assertEqual(len(ledger["digest"]), 64)
        # the effective projection is part of what the digest covers
        moved = dict(ledger, projection=list(ledger["projection"]))
        moved["projection"][0] = moved["projection"][0] + 1.0
        self.assertNotEqual(binding._ledger_digest(ledger), binding._ledger_digest(moved))

    def test_binding_digest_is_stable_and_moves_with_the_binding(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["raster"].update(crop=list(CROP)))
        crop_coverage(lane, CROP)
        first = self.recorded(lane, {1: CROP_GATE}, producer)[1].bound(1)["digest"]
        second = self.recorded(lane, {1: CROP_GATE}, producer)[1].bound(1)["digest"]
        self.assertEqual(first, second)
        recorded_only = self.recorded(lane, None, producer)[1].bound(1)["digest"]
        self.assertNotEqual(first, recorded_only)
        reopened = self.recorded(lane, {1: CROP_GATE}, producer)[1]
        eye = reopened.bound(1, "eye_right")
        self.assertTrue(eye["available"])
        self.assertEqual((eye["gate"]["width"], eye["gate"]["height"]), (512, 484))
        self.assertEqual(eye["gate"]["source"], "recorded")
        self.assertNotEqual(eye["digest"], first)
        self.assertNotEqual(eye["projection"], reopened.bound(1)["projection"])

    def test_non_square_pixels_are_the_records_and_reach_the_projection(self):
        square = self.lane("square")
        square_producer = self.declared(square)
        _, square_view = self.recorded(square, {1: FILM_GATE}, square_producer)
        square_pixel = square_view(1, "shot").project(ABOVE_WORLD)[0]
        self.assertAlmostEqual(square_pixel[1], ABOVE_SQUARE_PIXEL, places=9)
        self.assertEqual(square_view.bound(1)["gate"]["pixel_aspect_x"], 1.0)

        lane = self.lane("anamorphic")
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"].update({SHOT_NAME: shot(aspect=(2.0, 1.0))}))
        # the caller measured only extent and crop: the record owns the aspect
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        pixel, _, status = view(1, "shot").project(ABOVE_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(pixel[1], ABOVE_ANAMORPHIC_PIXEL, places=9)
        self.assertNotEqual(pixel[1], square_pixel[1])
        ledger = view.bound(1)
        self.assertEqual(ledger["gate"]["pixel_aspect_x"], 2.0)
        self.assertEqual(ledger["gate"]["pixel_aspect_y"], 1.0)
        self.assertAlmostEqual(ledger["projection"][5], 2.0 * 640.0 / 180.0, places=9)
        # an explicitly declared aspect that disagrees refuses
        self.refused("pixel_aspect_mismatch", self.recorded, lane, {1: (640, 360, None, 1.0, 1.0)},
                     producer)
        same = self.recorded(lane, {1: (640, 360, None, 2.0, 1.0)}, producer)[1]
        self.assertAlmostEqual(same(1, "shot").project(ABOVE_WORLD)[0][1],
                               ABOVE_ANAMORPHIC_PIXEL, places=9)
        self.refused("pixel_aspect_mismatch", self.recorded, lane,
                     {1: {"width": 640, "height": 360, "pixel_aspect_x": 1.0,
                          "pixel_aspect_y": 1.0}}, producer)


class FactsSurface(Bound):
    def test_facts_accessors_keep_their_meanings(self):
        lane = self.lane()
        producer = self.declared(lane)
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        self.assertIsInstance(facts, adapter.Facts)
        self.assertIsInstance(view, binding.Binding)
        document = facts[1]
        self.assertEqual(document["frame"], 1)
        self.assertEqual(document["camera"]["object"], SHOT_NAME)
        self.assertIsNone(facts[3])
        self.assertEqual(facts.rest["schema"], "rp4.sn-view-u1b.rest/v1")
        self.assertEqual(facts.lane, lane.root.resolve())
        for role, count in (("head", 1804), ("visor", 144), ("eye-right", 208),
                            ("eye-left", 208)):
            mask = facts.mask(1, role)
            self.assertIsNotNone(mask, role)
            self.assertEqual(mask.shape, (FILM[1], FILM[0]))
            self.assertEqual(int(np.count_nonzero(mask)), count, role)
        self.assertIsNotNone(facts.mask(1, "dome-aov"))
        self.assertIsNone(facts.mask(1, "hand"))
        self.assertIsNone(facts.mask(1, "visible-character"))

    def test_pins_name_every_consumed_byte(self):
        lane = self.lane()
        producer = self.declared(lane)
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        view(1, "shot")
        self.assertIsNotNone(facts.mask(1, "visor"))
        self.assertIsNotNone(facts.mask(1, "head"))
        self.assertIsNotNone(facts.rest)
        pinned = {Path(path).name: digest for path, digest in facts.pins.items()}
        for name in ("0001.json", "rest-frame.json", "snapshots.jsonl", "SHOTS.json",
                     "view.py", "recorded_view.py", "render-frames.jsonl", "visor-0001.png"):
            self.assertIn(name, pinned, name)
        for path, digest in facts.pins.items():
            self.assertEqual(sha256(Path(path).read_bytes()).hexdigest(), digest, path)
        self.assertEqual(pinned["view.py"], sha256(producer.read_bytes()).hexdigest())
        self.assertEqual(pinned["recorded_view.py"], RECORDED_DIGEST)
        self.assertIs(view.pins, facts.pins)

    def test_no_writes_to_the_inputs(self):
        before_inputs = trees(INPUTS)
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["raster"].update(crop=list(CROP)))
        crop_coverage(lane, CROP)
        before_lane = trees(lane.root)
        facts, view = self.recorded(lane, {1: CROP_GATE}, producer)
        self.assertIsNotNone(view(1, "shot").project(VISOR_WORLD)[0])
        self.assertIsNotNone(view.bound(1))
        self.assertIsNotNone(facts.mask(1, "visor"))
        facts.rest
        self.assertEqual(trees(INPUTS), before_inputs)
        self.assertEqual(trees(lane.root), before_lane)

    def test_recording_only_lane_without_facts_keeps_the_accessors(self):
        lane = self.lane(layout="delivery")
        producer = self.producer()
        shutil.rmtree(lane.root / "facts")
        (lane.root / "rest-frame.json").unlink()
        self.assertFalse((lane.root / "facts").exists())
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer,
                                    recording={"producer": str(producer)})
        self.assertIsNone(facts[1])
        self.assertIsNone(facts[2])
        self.assertIsNone(facts.rest)
        mask = facts.mask(1, "eye-right")
        self.assertIsNotNone(mask)
        self.assertEqual(mask.shape, (FILM[1], FILM[0]))
        self.assertIsNone(facts.mask(1, "head"))
        pixel, depth, status = view(1, "shot").project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(depth, 3.2, places=12)
        self.assertAlmostEqual(pixel[0], VISOR_FILM_PIXEL[0], places=9)
        self.assertAlmostEqual(pixel[1], VISOR_FILM_PIXEL[1], places=9)
        self.assertEqual(view.ran, binding.RAN_RECORDED)
        ledger = view.bound(1)
        self.assertFalse(ledger["facts"]["present"])
        self.assertEqual(ledger["gate"]["source"], "caller")
        self.assertIn("0001.json", {Path(path).name for path in facts.pins})

    def test_lane_with_neither_facts_nor_recording_still_refuses(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        self.refused("facts_missing", binding.load_inputs, empty, RECORDED_VIEW, {1: FILM_GATE},
                     fixture=True, calibrated=self.identity_of(self.producer()))


class Sources(Bound):
    def test_recorded_output_names_and_verifies_its_producer(self):
        lane = self.lane()
        producer = self.declared(lane)
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        self.assertEqual(view.ran, binding.RAN_RECORDED)
        source = view.source
        self.assertEqual(source["kind"], binding.RAN_RECORDED)
        self.assertEqual(source["sha256"], RECORDED_DIGEST)
        self.assertFalse(source["qualified"])
        self.assertEqual(source["producer"]["declared_by"], "lane:SHOTS.json:projection_api")
        self.assertEqual(source["producer"]["name"], "view-u2/view.py")
        self.assertEqual(source["producer"]["sha256"], sha256(producer.read_bytes()).hexdigest())
        self.assertTrue(source["producer"]["verified"])
        self.assertFalse(source["identity"]["trusted"])
        self.assertTrue(source["identity"]["fixture"])
        self.assertIsNone(source["environment"])

    def test_caller_declaration_binds_the_recording(self):
        lane = self.lane()
        producer = self.producer()
        _, view = self.recorded(lane, {1: FILM_GATE}, producer,
                                recording={"producer": str(producer)})
        self.assertEqual(view.source["producer"]["declared_by"], "caller")
        self.assertTrue(view.source["producer"]["verified"])
        self.assertEqual(view.source["producer"]["sha256"],
                         sha256(producer.read_bytes()).hexdigest())
        self.assertIsNotNone(view(1, "shot").project(VISOR_WORLD)[0])

    def test_calibrated_capture_api_runs_through_the_bridge(self):
        lane = self.lane()
        for frame in lane.frames:
            document = facts_document(frame, SHOT_NAME)
            document["world_from_bone"] = eye_bones()
            lane.write_facts(frame, document)
        module = self.module(CAPTURE_MODULE)
        driver = self.driver()
        scene = self.scene(lane)
        facts, view = binding.load_inputs(lane.root, module, {1: FILM_GATE}, fixture=True,
                                          environment=self.environment(driver))
        self.assertEqual(view.ran, binding.RAN_FIXTURE)
        self.assertFalse(view.source["qualified"])
        self.assertEqual(view.source["api"], "capture")
        self.assertEqual(view.source["module"], str(module.resolve()))
        self.assertEqual(view.source["sha256"], sha256(module.read_bytes()).hexdigest())
        pixel, depth, status = view(1, "shot").project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(depth, 3.2, places=12)
        self.assertAlmostEqual(pixel[0], VISOR_FILM_PIXEL[0], places=9)
        self.assertAlmostEqual(pixel[1], VISOR_FILM_PIXEL[1], places=9)
        self.assertEqual(view(1, "shot").camera, SHOT_NAME)
        eye = view(1, "eye_right")
        self.assertIsNotNone(eye)
        aim, eye_depth, eye_status = eye.project((0.09, 0.40, 1.20))
        self.assertEqual(eye_status, "in_frame")
        self.assertAlmostEqual(aim[0], 256.0, places=9)
        self.assertAlmostEqual(aim[1], 242.0, places=9)
        self.assertAlmostEqual(eye_depth, 0.40, places=12)
        self.assertEqual(view.bound(1, "eye_right")["facts"]["checked"],
                         ["world_from_bone", "eye_mount"])
        # every byte the bridge consumed is pinned
        self.assertEqual(facts.pins[str(scene.resolve())], sha256(scene.read_bytes()).hexdigest())
        self.assertEqual(view.source["scene"]["sha256"], sha256(scene.read_bytes()).hexdigest())
        self.assertEqual(view.source["driver"]["sha256"],
                         sha256(driver.read_bytes()).hexdigest())
        self.assertEqual(facts.pins[str(driver.resolve())], sha256(driver.read_bytes()).hexdigest())
        self.assertEqual(view.bound(1)["source"]["api"], "capture")
        self.assertEqual(view.bound(1)["source"]["scene"]["path"], str(scene.resolve()))

    def test_scene_bytes_are_pinned_and_move_with_the_record(self):
        lane = self.lane()
        module = self.module(CAPTURE_MODULE)
        driver = self.driver()
        scene = self.scene(lane)
        before = sha256(scene.read_bytes()).hexdigest()
        facts, view = binding.load_inputs(lane.root, module, {1: FILM_GATE}, fixture=True,
                                          environment=self.environment(driver))
        self.assertEqual(facts.pins[str(scene.resolve())], before)
        document = scene_document(note="a second revision of the same scene")
        scene.write_text(json.dumps(document))
        after = sha256(scene.read_bytes()).hexdigest()
        self.assertNotEqual(before, after)
        reopened, second = binding.load_inputs(lane.root, module, {1: FILM_GATE}, fixture=True,
                                              environment=self.environment(driver))
        self.assertEqual(reopened.pins[str(scene.resolve())], after)
        self.assertNotEqual(second.source["scene"]["sha256"], before)
        # the scene did not change the pose, so the calibration still binds
        self.assertAlmostEqual(second(1, "shot").project(VISOR_WORLD)[0][0],
                               VISOR_FILM_PIXEL[0], places=9)

    def test_both_accepted_paths_agree_on_the_landmark_and_stay_distinct(self):
        lane = self.lane()
        producer = self.declared(lane)
        _, recorded = self.recorded(lane, {1: FILM_GATE}, producer)
        module = self.module(CAPTURE_MODULE)
        driver = self.driver()
        self.scene(lane)
        _, calibrated = binding.load_inputs(lane.root, module, {1: FILM_GATE}, fixture=True,
                                            environment=self.environment(driver))
        self.assertNotEqual(recorded.ran, calibrated.ran)
        self.assertEqual(recorded.ran, binding.RAN_RECORDED)
        self.assertEqual(calibrated.ran, binding.RAN_FIXTURE)
        for world in (VISOR_WORLD, (0.3, 0.5, 0.9)):
            left = recorded(1, "shot").project(world)
            right = calibrated(1, "shot").project(world)
            self.assertEqual(left[2], right[2])
            self.assertAlmostEqual(left[1], right[1], places=9)
            self.assertAlmostEqual(left[0][0], right[0][0], places=9)
            self.assertAlmostEqual(left[0][1], right[0][1], places=9)
        self.assertFalse(recorded.source["qualified"])
        self.assertFalse(calibrated.source["qualified"])

    def test_shot_from_the_delivery_layout_binds_to_its_record(self):
        lane = self.lane(layout="delivery")
        producer = self.producer()
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer,
                                    recording={"producer": str(producer)})
        pixel, _, status = view(1, "shot").project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(pixel[0], VISOR_FILM_PIXEL[0], places=9)
        self.assertAlmostEqual(pixel[1], VISOR_FILM_PIXEL[1], places=9)
        self.assertIsNone(view(1, "eye_right"))
        self.assertIsNone(view(1, "eye_left"))
        self.assertIsNotNone(facts.mask(1, "eye-right"))
        self.assertIsNone(facts.mask(1, "head"))

    def test_identity_table_admits_only_the_supplied_module_or_a_fixture(self):
        trusted = binding.identity(binding.CALIBRATED_MODULE["sha256"])
        self.assertTrue(trusted["trusted"])
        self.assertFalse(trusted["fixture"])
        self.assertEqual(trusted["kind"], binding.RAN_CALIBRATED)
        self.assertEqual(trusted["name"], "view-u2/view.py")
        recording = binding.identity(None)
        self.assertTrue(recording["trusted"])
        self.assertEqual(recording["sha256"], binding.CALIBRATED_MODULE["sha256"])
        changed = sha256(RECORDED_VIEW.read_bytes() + b"\n").hexdigest()
        self.assertNotEqual(changed, RECORDED_DIGEST)
        self.refused("view_module_untrusted", binding.identity, changed)
        fixture = binding.identity(changed, fixture=True, name="stand-in/view.py")
        self.assertFalse(fixture["trusted"])
        self.assertTrue(fixture["fixture"])
        self.assertEqual(fixture["kind"], binding.RAN_FIXTURE)
        self.assertEqual(fixture["sha256"], changed)

    def test_qualified_environment_needs_a_verified_receipt(self):
        receipt, digest = self.receipt()
        evidence = binding.qualified_environment(
            {"name": "blender-4.2", "receipt": str(receipt), "sha256": digest,
             "module_sha256": binding.CALIBRATED_MODULE["sha256"],
             "driver": {"module": str(self.driver())}, "scene": "scene.json"},
            binding.CALIBRATED_MODULE["sha256"])
        self.assertTrue(evidence["verified"])
        self.assertEqual(evidence["sha256"], digest)
        self.assertEqual(evidence["receipt"], str(receipt.resolve()))
        self.assertEqual(evidence["name"], "blender-4.2")
        self.refused("environment_unqualified", binding.qualified_environment, None,
                     binding.CALIBRATED_MODULE["sha256"])
        self.refused("environment_invalid", binding.qualified_environment,
                     "blender-4.2", binding.CALIBRATED_MODULE["sha256"])
        self.refused("environment_invalid", binding.qualified_environment,
                     {"name": "blender-4.2", "receipt": str(receipt), "sha256": "z" * 64,
                      "module_sha256": binding.CALIBRATED_MODULE["sha256"]},
                     binding.CALIBRATED_MODULE["sha256"])
        self.refused("environment_mismatch", binding.qualified_environment,
                     {"name": "blender-4.2", "receipt": str(receipt), "sha256": "0" * 64,
                      "module_sha256": binding.CALIBRATED_MODULE["sha256"]},
                     binding.CALIBRATED_MODULE["sha256"])
        self.refused("environment_mismatch", binding.qualified_environment,
                     {"name": "blender-4.2", "receipt": str(receipt), "sha256": digest,
                      "module_sha256": "1" * 64},
                     binding.CALIBRATED_MODULE["sha256"])

    def test_a_stand_in_with_a_verified_receipt_is_never_qualified(self):
        lane = self.lane()
        module = self.module(CAPTURE_MODULE)
        driver = self.driver()
        self.scene(lane)
        digest = sha256(module.read_bytes()).hexdigest()
        receipt, receipt_digest = self.receipt(digest)
        environment = self.environment(driver, name="owned-rig-qualified",
                                       receipt=str(receipt), sha256=receipt_digest,
                                       module_sha256=digest)
        _, view = binding.load_inputs(lane.root, module, {1: FILM_GATE}, fixture=True,
                                      environment=environment)
        self.assertEqual(view.ran, binding.RAN_FIXTURE)
        self.assertTrue(view.source["environment"]["verified"])
        self.assertEqual(view.source["environment"]["sha256"], receipt_digest)
        self.assertFalse(view.source["identity"]["trusted"])
        self.assertFalse(view.source["qualified"])
        self.assertFalse(view.bound(1)["source"]["qualified"])
        self.assertEqual(view.pins[str(receipt.resolve())], receipt_digest)

    @unittest.skipUnless(SUPPLIED.is_file(), "supplied view-u2/view.py is not on this host")
    def test_an_environment_that_names_no_receipt_does_not_qualify_the_module(self):
        lane = self.lane()
        self.declared(lane)
        refused = self.refused(
            "environment_unqualified", binding.load_inputs, lane.root, SUPPLIED,
            {1: FILM_GATE},
            environment={"name": "blender-4.2", "driver": {"module": str(self.driver())},
                         "scene": "scene.json"})
        self.assertIn("receipt", refused.reason)
        self.assertIn("blender-4.2", refused.reason)
        # the record of the driver alone is admissible for a declared fixture only
        evidence = binding.qualified_environment(
            {"name": "owned-rig-qualified", "driver": {"module": "driver.py"},
             "scene": "scene.json"},
            binding.CALIBRATED_MODULE["sha256"], require_receipt=False)
        self.assertFalse(evidence["verified"])
        self.assertIsNone(evidence["receipt"])
        self.refused("environment_unqualified", binding.qualified_environment,
                     {"name": "owned-rig-qualified", "driver": {"module": "driver.py"},
                      "scene": "scene.json"},
                     binding.CALIBRATED_MODULE["sha256"])

    def test_the_capture_row_declares_the_camera_of_its_own_pose(self):
        lane = self.lane()
        strip_facts(lane)
        module = self.module(CAPTURE_MODULE)
        driver = self.driver()
        self.scene(lane)
        _, view = binding.load_inputs(lane.root, module, {1: FILM_GATE}, fixture=True,
                                      environment=self.environment(driver))
        ledger = view.bound(1, "shot")
        self.assertEqual(ledger["facts"]["authority"], [binding.AUTHORITY_CAPTURE])
        for field in ("world_from_camera", "lens_mm", "sensor_width_mm", "sensor_height_mm",
                      "sensor_fit", "shift_x", "shift_y"):
            self.assertIn(field, ledger["facts"]["checked"])
        # the row's camera block is the pose's own declaration: a lens it does not
        # use refuses, so the block is bound and not merely carried
        self.scene(lane, declared_lens_mm=43.0)
        refused = self.refused("optics_mismatch", binding.load_inputs, lane.root, module,
                               {1: FILM_GATE}, fixture=True,
                               environment=self.environment(driver))
        self.assertIn("43", refused.reason)
        self.assertIn("36", refused.reason)

    def test_a_trusted_identity_without_a_verified_receipt_is_not_qualified(self):
        lane = self.lane()
        self.declared(lane)
        module = self.module(CAPTURE_MODULE)
        digest = sha256(module.read_bytes()).hexdigest()
        facts = adapter.load_inputs(lane.root, RECORDED_VIEW, {1: FILM_GATE})[0]
        facts.pins[str(module.resolve())] = digest
        plan = {"kind": binding.RAN_CALIBRATED, "path": str(module), "digest": digest,
                "identity": {"name": "view-u2/view.py", "sha256": digest,
                             "module_sha256": digest, "trusted": True, "fixture": False,
                             "kind": binding.RAN_CALIBRATED},
                "environment": {"name": "owned-rig-qualified", "driver": None, "scene": None,
                                "receipt": None, "sha256": None, "module_sha256": None,
                                "verified": False},
                "api": "capture"}
        source = binding._calibrated_source(facts, plan)
        self.assertTrue(source["identity"]["trusted"])
        self.assertFalse(source["environment"]["verified"])
        self.assertFalse(source["qualified"])
        qualified = binding._calibrated_source(
            facts, dict(plan, environment=dict(plan["environment"], verified=True)))
        self.assertTrue(qualified["qualified"])

    @unittest.skipUnless(SUPPLIED.is_file(), "supplied view-u2/view.py is not on this host")
    def test_trusted_identity_and_signature_are_the_supplied_module(self):
        self.assertEqual(sha256(SUPPLIED.read_bytes()).hexdigest(),
                         binding.CALIBRATED_MODULE["sha256"])
        text = SUPPLIED.read_text()
        self.assertIn("def capture(" + ", ".join(binding.CAPTURE_PARAMETERS), text)
        for option in binding.CAPTURE_OPTIONS:
            self.assertIn(f"{option}=", text.split("def capture(")[1].split(")")[0])
        lane = self.lane()
        self.declared(lane)
        # the supplied module is accepted only with the receipt of its environment
        self.refused("environment_unqualified", binding.load_inputs, lane.root, SUPPLIED,
                     {1: FILM_GATE})
        receipt, digest = self.receipt()
        refused = self.refused("view_module_unavailable", binding.load_inputs, lane.root,
                               SUPPLIED, {1: FILM_GATE},
                               environment={"name": "blender-4.2", "receipt": str(receipt),
                                            "sha256": digest,
                                            "module_sha256": binding.CALIBRATED_MODULE["sha256"],
                                            "driver": {"module": str(self.driver())},
                                            "scene": "scene.json"})
        self.assertIn("cannot be imported without its environment", refused.reason)
        # and it never selects the recording instead
        _, view = self.recorded(lane, {1: FILM_GATE})
        self.assertEqual(view.ran, binding.RAN_RECORDED)


class Eyes(Bound):
    def test_eye_roles_bind_to_the_bone_the_facts_declare(self):
        lane = self.lane()
        for frame in lane.frames:
            document = facts_document(frame, SHOT_NAME)
            document["world_from_bone"] = eye_bones()
            lane.write_facts(frame, document)
        producer = self.declared(lane)
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        for which, side in (("eye_right", "right"), ("eye_left", "left")):
            posed = view(1, which)
            self.assertIsNotNone(posed, which)
            expected = (np.asarray(EYE_WORLD_FROM_CAMERA[side], dtype=float).reshape(4, 4))
            self.assertTrue(np.allclose(posed.world_from_camera, expected, atol=1e-12), which)
            ledger = view.bound(1, which)
            self.assertTrue(ledger["available"], which)
            self.assertEqual(ledger["facts"]["bone"], binding.EYE_BONES[which])
            self.assertEqual(ledger["facts"]["checked"], ["world_from_bone", "eye_mount"])
            self.assertEqual(ledger["facts"]["eye"], binding.EYE_SIDES[which])
            self.assertEqual(ledger["facts"]["authority"], [binding.AUTHORITY_FACTS])
            self.assertEqual(ledger["facts"]["uncompared"], [])
            self.assertTrue(ledger["facts"]["present"])
            pixel, depth, status = posed.project((0.09 if side == "right" else -0.07,
                                                  0.40, 1.20))
            self.assertEqual(status, "in_frame")
            self.assertAlmostEqual(pixel[0], 256.0, places=9)
            self.assertAlmostEqual(pixel[1], 242.0, places=9)
            self.assertAlmostEqual(depth, 0.40, places=12)


class DeclaredCamera(Bound):
    """The pose binds to the camera the frame itself declares, facts or not.

    Both shipped view lanes ship a recording and no `facts/`, so the row that
    carries the record is the only declaration of the pose there is; binding only
    against `facts/` would skip the comparison on exactly those lanes.
    """

    def declared_lane(self, name="declared", bones=False, **kwargs):
        """A recording-only lane whose snapshot rows declare their own camera."""
        if "frames" in kwargs:
            lane = self.lane(name, frames=kwargs.pop("frames"))
        else:
            lane = self.lane(name)
        strip_facts(lane)
        declare_rows(lane, bones=bones, **kwargs)
        return lane, self.declared(lane)

    def test_the_row_declares_the_camera_when_the_lane_ships_no_facts(self):
        lane, producer = self.declared_lane()
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        self.assertIsNone(facts[1])
        ledger = view.bound(1, "shot")
        self.assertTrue(ledger["available"])
        self.assertEqual(ledger["facts"]["authority"], [binding.AUTHORITY_ROW])
        for field in ("world_from_camera", "lens_mm", "sensor_width_mm",
                      "sensor_height_mm", "sensor_fit", "shift_x", "shift_y"):
            self.assertIn(field, ledger["facts"]["checked"])
        # the reader stamps the record with this row's own camera name, so the name
        # is not counted as independent evidence; the row's numbers are
        self.assertNotIn("camera_name", ledger["facts"]["checked"])
        self.assertEqual(ledger["facts"]["uncompared"], [])
        pixel, depth, status = view(1, "shot").project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(depth, 3.2, places=12)
        self.assertAlmostEqual(pixel[0], VISOR_FILM_PIXEL[0], places=9)
        self.assertAlmostEqual(pixel[1], VISOR_FILM_PIXEL[1], places=9)

    def test_a_stale_record_from_another_frame_refuses_under_the_same_name(self):
        lane, producer = self.declared_lane(frames=(1, 2))
        rewrite_record(lane, lambda row: row["views"].update(
            {SHOT_NAME: shot(transform=dolly(0.25))}))
        # the shipped reader serves the record whole: only the row refuses it
        served = recorded_view.load(lane.root)(1, "shot")
        self.assertAlmostEqual(adapter.View.from_record(served).world_from_camera[1][3], -2.95)
        refused = self.refused("camera_transform_mismatch", self.recorded, lane,
                               {1: FILM_GATE}, producer)
        self.assertIn("-2.95", refused.reason)
        self.assertIn("-3.2", refused.reason)

    def test_a_self_consistent_lens_swap_refuses_on_the_row(self):
        lane, producer = self.declared_lane()
        rewrite_record(lane, lambda row: row["views"].update({SHOT_NAME: shot(lens=43.0)}))
        # the shipped reader accepts the record: its matrix agrees with its optics
        served = adapter.View.from_record(recorded_view.load(lane.root)(1, "shot"))
        self.assertAlmostEqual(served.optics["lens_mm"], 43.0)
        self.assertAlmostEqual(served.project(OFF_AXIS_WORLD)[0][0],
                               OFF_AXIS_43MM_PIXEL, places=3)
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("43", refused.reason)
        self.assertIn("36", refused.reason)

    def test_a_translated_camera_under_the_same_name_and_optics_refuses(self):
        lane, producer = self.declared_lane()
        rewrite_record(lane, lambda row: row["views"].update(
            {SHOT_NAME: shot(transform=dolly(-0.25))}))
        refused = self.refused("camera_transform_mismatch", self.recorded, lane,
                               {1: FILM_GATE}, producer)
        self.assertIn("-3.45", refused.reason)
        self.assertIn("-3.2", refused.reason)

    def test_a_stale_eye_pov_refuses_on_the_row(self):
        lane, producer = self.declared_lane(bones=True)
        self.assertIsNotNone(self.recorded(lane, {1: FILM_GATE}, producer)[1](1, "eye_right"))
        rewrite_record(lane, lambda row: row["views"].update(
            {EYE_NAMES["right"]: eye_record("right", offset=(0.0, 0.25, 0.0))}))
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        with self.assertRaises(adapter.InputRefused) as caught:
            view(1, "eye_right")
        self.assertEqual(caught.exception.code, "eye_mount_mismatch", str(caught.exception))
        self.assertIn("250.000 mm", caught.exception.reason)

    def test_a_declaration_with_nothing_to_compare_says_so(self):
        lane, producer = self.declared_lane()
        rewrite(lane, lambda row, _: row.update(camera={}))
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        binding_of_1 = view.bound(1)
        self.assertTrue(binding_of_1["available"])
        self.assertEqual(binding_of_1["facts"]["present"], True)
        self.assertEqual(binding_of_1["facts"]["authority"], [])
        self.assertEqual(binding_of_1["facts"]["checked"], [])
        self.assertIsNotNone(view(1, "shot"))

    def test_a_row_that_names_another_camera_refuses(self):
        lane, producer = self.declared_lane()
        rewrite(lane, lambda row, _: row.update(camera="CINE Z \u00b7 Elsewhere"))
        served = recorded_view.load(lane.root)(1, "shot")
        self.assertEqual(served["camera"], SHOT_NAME)
        refused = self.refused("camera_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)
        self.assertIn("CINE Z", refused.reason)

    def test_a_bare_name_row_camera_is_not_the_served_key(self):
        lane, producer = self.declared_lane()

        def bare(row, _):
            row["camera"] = SHOT_NAME
            row["views"]["shot"] = row["views"][SHOT_NAME]

        rewrite(lane, bare)
        # the shipped reader only honours the dict form, so it serves "shot" here
        self.assertEqual(recorded_view.load(lane.root)(1, "shot")["camera"], "shot")
        refused = self.refused("camera_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)
        self.assertIn("shot", refused.reason)

    def test_both_the_facts_and_the_row_are_bound(self):
        lane = self.lane()
        producer = self.declared(lane)
        declare_rows(lane)
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        self.assertTrue(view.bound(1)["facts"]["present"])
        self.assertEqual(view.bound(1)["facts"]["authority"],
                         [binding.AUTHORITY_FACTS, binding.AUTHORITY_ROW])
        # the record still agrees with the facts; only the row contradicts both
        rewrite(lane, lambda row, _: row["camera"].update(lens_mm=43.0))
        self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)


class DeliveryShots(Bound):
    """A delivery row declares no optics of its own: `SHOTS.json` declares them.

    The shot entry names the camera and the lens; the document `SHOTS.json:evidence`
    names declares the frame's own view, which is where the transform is bound.
    """

    def delivery_lane(self, name="delivery", shots=None, declare=True, geometry=False):
        lane = self.lane(name, layout="delivery")
        strip_facts(lane)
        producer = self.producer()
        document = {"schema": "rp4.sn-view-u3.shots/v1", "projection_api": str(producer)}
        if declare:
            document["shots"] = (shots if shots is not None
                                 else [{"name": "Notice", "frames": [1, 1], "camera": SHOT_NAME,
                                        "focal_mm": 36.0, "f_stop": 4.0},
                                       {"name": "Approach", "frames": [2, 2],
                                        "camera": "CINE B \u00b7 Approach",
                                        "focal_mm": 43.0, "f_stop": 4.0}])
        if geometry:
            document["evidence"] = "evidence/geometry.json"
            own_geometry(lane)
        (lane.root / "SHOTS.json").write_text(json.dumps(document))
        return lane, producer

    def delivery_row(self, lane, frame=1):
        return lane.bindings["delivery"] / f"{frame:04d}.json"

    def test_the_shot_table_declares_the_camera_of_a_delivery_row(self):
        lane, producer = self.delivery_lane()
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        self.assertIsNone(facts[1])
        ledger = view.bound(1)
        self.assertTrue(ledger["available"])
        self.assertEqual(ledger["facts"]["authority"], [binding.AUTHORITY_SHOTS])
        self.assertEqual(ledger["facts"]["checked"], ["camera_name", "lens_mm"])
        pixel, _, status = view(1, "shot").project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(pixel[0], VISOR_FILM_PIXEL[0], places=9)

    def test_the_delivery_lane_says_which_fields_it_could_not_compare(self):
        lane, producer = self.delivery_lane()
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        ledger = view.bound(1)
        self.assertEqual(ledger["facts"]["authority"], [binding.AUTHORITY_SHOTS])
        self.assertEqual(ledger["facts"]["checked"], ["camera_name", "lens_mm"])
        # a shot table names a camera and a lens; the served transform has no
        # per-frame declaration on this layout, and the ledger says so
        self.assertEqual(ledger["facts"]["uncompared"], list(binding.SHOT_ONLY_FIELDS))
        self.assertIn("world_from_camera", ledger["facts"]["uncompared"])

    def test_the_declared_geometry_binds_the_served_transform(self):
        lane, producer = self.delivery_lane(geometry=True)
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        ledger = view.bound(1)
        self.assertEqual(ledger["facts"]["authority"],
                         [binding.AUTHORITY_SHOTS, binding.AUTHORITY_GEOMETRY])
        for field in ("world_from_camera", "lens_mm", "sensor_width_mm", "sensor_height_mm",
                      "sensor_fit", "shift_x", "shift_y"):
            self.assertIn(field, ledger["facts"]["checked"])
        self.assertEqual(ledger["facts"]["uncompared"], [])
        self.assertAlmostEqual(ledger["transform"][7], -3.2, places=9)
        self.assertEqual(view(1, "shot").project(VISOR_WORLD)[0][0], VISOR_FILM_PIXEL[0])

    def test_a_delivery_translation_refuses_on_the_declared_geometry(self):
        lane, producer = self.delivery_lane(geometry=True)
        self.assertIsNotNone(self.recorded(lane, {1: FILM_GATE}, producer)[1](1, "shot"))
        rewrite_delivery(lane, lambda row: translate_view(row, 0.25))
        refused = self.refused("camera_transform_mismatch", self.recorded, lane,
                               {1: FILM_GATE}, producer)
        self.assertIn("the shipped geometry", refused.reason)
        self.assertIn("-2.95", refused.reason)
        self.assertIn("-3.2", refused.reason)

    def test_a_stale_delivery_pose_refuses_on_the_declared_geometry(self):
        lane, producer = self.delivery_lane(geometry=True)
        # frame 2 moves 25 cm and its record is then served as frame 1, whose own
        # declared view the geometry document still pins
        rewrite_delivery(lane, lambda row: translate_view(row, 0.25), frame=2)
        other = json.loads((lane.bindings["delivery"] / "0002.json").read_text())
        rewrite_delivery(lane, lambda row: row["view"].update(
            {"world_from_camera": other["view"]["world_from_camera"],
             "view_matrix": other["view"]["view_matrix"]}))
        refused = self.refused("camera_transform_mismatch", self.recorded, lane,
                               {1: FILM_GATE}, producer)
        self.assertIn("the shipped geometry", refused.reason)

    def test_a_geometry_lens_that_contradicts_the_record_refuses(self):
        lane, producer = self.delivery_lane(geometry=True)
        own_geometry(lane, change=lambda view, frame: view["optics"].update(lens_mm=43.0))
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("the shipped geometry", refused.reason)
        self.assertIn("43", refused.reason)
        self.assertIn("36", refused.reason)

    def test_a_partial_geometry_block_reports_the_fields_it_did_not_declare(self):
        lane, producer = self.delivery_lane(geometry=True)

        def drop(view, frame):
            if frame == 1:
                view["optics"].pop("shift_x")
                view["optics"].pop("sensor_height_mm")

        own_geometry(lane, change=drop)
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        ledger = view.bound(1)
        self.assertNotIn("shift_x", ledger["facts"]["checked"])
        self.assertNotIn("sensor_height_mm", ledger["facts"]["checked"])
        self.assertEqual(sorted(ledger["facts"]["uncompared"]), ["sensor_mm", "shift_xy"])
        self.assertIn("world_from_camera", ledger["facts"]["checked"])

    def test_a_geometry_entry_that_is_not_resolved_binds_nothing(self):
        lane, producer = self.delivery_lane(geometry=True)
        own_geometry(lane, change=lambda view, frame: view.update(
            {"status": "unresolved", "reason": "camera not evaluated"}) if frame == 1 else None)
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        ledger = view.bound(1)
        self.assertTrue(ledger["available"])
        self.assertEqual(ledger["facts"]["authority"], [binding.AUTHORITY_SHOTS])
        self.assertEqual(sorted(ledger["facts"]["uncompared"]),
                         sorted(binding.SHOT_ONLY_FIELDS))
        self.assertIsNotNone(view(1, "shot"))

    def test_the_geometry_document_is_pinned(self):
        lane, producer = self.delivery_lane(geometry=True)
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        view.bound(1)
        document = (lane.root / "evidence" / "geometry.json").resolve()
        self.assertEqual(facts.pins[str(document)], sha256(document.read_bytes()).hexdigest())

    def test_a_declared_geometry_document_that_is_absent_refuses(self):
        lane, producer = self.delivery_lane(geometry=True)
        document = {"schema": "rp4.sn-view-u3.shots/v1", "projection_api": str(producer),
                    "evidence": "evidence/nowhere.json"}
        (lane.root / "SHOTS.json").write_text(json.dumps(document))
        refused = self.refused("geometry_missing", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("nowhere.json", refused.reason)

    def test_a_geometry_document_that_is_not_json_refuses(self):
        lane, producer = self.delivery_lane(geometry=True)
        (lane.root / "evidence" / "geometry.json").write_text("{not json")
        refused = self.refused("geometry_invalid", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("JSON", refused.reason)

    def test_a_delivery_lens_that_contradicts_the_shot_table_refuses(self):
        lane, producer = self.delivery_lane()
        path = self.delivery_row(lane)
        row = json.loads(path.read_text())
        row["view"] = shot(lens=43.0)
        path.write_text(json.dumps(row))
        served = adapter.View.from_record(recorded_view.load(lane.root)(1, "shot"))
        self.assertAlmostEqual(served.optics["lens_mm"], 43.0)
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("36", refused.reason)
        self.assertIn("43", refused.reason)

    def test_a_delivery_camera_that_contradicts_the_shot_table_refuses(self):
        lane, producer = self.delivery_lane()
        path = self.delivery_row(lane)
        row = json.loads(path.read_text())
        row["camera"] = "CINE B \u00b7 Approach"
        path.write_text(json.dumps(row))
        self.refused("camera_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)

    def test_a_delivery_row_that_contradicts_its_own_frame_refuses(self):
        lane, producer = self.delivery_lane()
        path = self.delivery_row(lane)
        row = json.loads(path.read_text())
        row["frame"] = 2
        path.write_text(json.dumps(row))
        # the shipped reader drops the row and answers None, which is no refusal
        self.assertIsNone(recorded_view.load(lane.root)(1, "shot"))
        refused = self.refused("frame_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)
        self.assertIn("declares frame 2", refused.reason)

    def test_a_shot_table_without_shots_declares_nothing(self):
        lane, producer = self.delivery_lane(declare=False)
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        self.assertFalse(view.bound(1)["facts"]["present"])
        self.assertIsNotNone(view(1, "shot"))


class ShippedLane(Bound):
    """The oracle the recording-only fixtures stand in for: the shipped U2 lane."""

    @unittest.skipUnless(SUPPLIED.is_file()
                         and (SUPPLIED.parent / "snapshots.jsonl").is_file(),
                         "the shipped view-u2 lane is not on this host")
    def test_every_shipped_frame_binds_to_the_row_that_served_it(self):
        lane = SUPPLIED.parent
        _, view = binding.load_inputs(lane, RECORDED_VIEW, None,
                                      recording={"producer": str(SUPPLIED)})
        self.assertEqual(view.ran, binding.RAN_RECORDED)
        for n in range(1, 289):
            ledger = view.bound(n, "shot")
            self.assertTrue(ledger["available"], n)
            self.assertTrue(ledger["facts"]["present"], n)
            self.assertEqual(ledger["facts"]["authority"], [binding.AUTHORITY_ROW], n)
            for field in ("world_from_camera", "lens_mm", "sensor_width_mm",
                          "sensor_height_mm", "sensor_fit", "shift_x", "shift_y"):
                self.assertIn(field, ledger["facts"]["checked"], (n, field))
            self.assertNotIn("camera_name", ledger["facts"]["checked"], n)
            self.assertEqual(ledger["facts"]["uncompared"], [], n)
        eye = view.bound(1, "eye_right")
        self.assertTrue(eye["available"])
        self.assertEqual(eye["facts"]["authority"], [binding.AUTHORITY_ROW])
        self.assertEqual(eye["facts"]["checked"], ["world_from_bone", "eye_mount"])
        self.assertEqual(eye["facts"]["bone"], binding.EYE_BONES["eye_right"])
        # the U2 lane records no left-eye POV: unavailable, never invented
        self.assertIsNone(view(1, "eye_left"))


class ShippedDeliveryLane(Bound):
    """The oracle the delivery fixtures stand in for: the shipped view-u3 lane."""

    @unittest.skipUnless(SUPPLIED.is_file()
                         and (SUPPLIED.parent.parent / "view-u3" / "SHOTS.json").is_file(),
                         "the shipped view-u3 lane is not on this host")
    def test_every_shipped_delivery_row_binds_to_its_declared_view(self):
        lane = SUPPLIED.parent.parent / "view-u3"
        _, view = binding.load_inputs(lane, RECORDED_VIEW, None)
        self.assertEqual(view.ran, binding.RAN_RECORDED)
        bound = 0
        for n in range(1, 203):
            ledger = view.bound(n, "shot")
            self.assertTrue(ledger["available"], n)
            self.assertEqual(ledger["facts"]["authority"],
                             [binding.AUTHORITY_SHOTS, binding.AUTHORITY_GEOMETRY], n)
            for field in ("camera_name", "lens_mm", "world_from_camera", "sensor_width_mm",
                          "sensor_height_mm", "sensor_fit", "shift_x", "shift_y"):
                self.assertIn(field, ledger["facts"]["checked"], (n, field))
            self.assertEqual(ledger["facts"]["uncompared"], [], n)
            bound += 1
        self.assertEqual(bound, 202)
        for n in (203, 288):
            self.assertIsNone(view(n, "shot"))
            self.assertEqual(view.bound(n)["reason"], "absent")
        geometry = (lane / "evidence" / "geometry.json").resolve()
        self.assertEqual(view.pins[str(geometry)],
                         sha256(geometry.read_bytes()).hexdigest())


class Refusals(Bound):
    def test_projection_matrix_only_edit_refuses(self):
        lane = self.lane()
        producer = self.declared(lane)

        def edit(row, _):
            matrix = row["views"][SHOT_NAME]["projection_matrix"]
            matrix[0] = matrix[0] + 2.0

        rewrite(lane, edit)
        _, shipped = adapter.load_inputs(lane.root, RECORDED_VIEW, {1: FILM_GATE})
        moved = shipped(1, "shot").project(OFF_AXIS_WORLD)[0]
        self.assertAlmostEqual(moved[0], OFF_AXIS_36MM_PIXEL + 100.0, places=6)
        refused = self.refused("projection_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("projection matrix", refused.reason)

    def test_lens_metadata_only_edit_refuses_under_the_same_camera_name(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["optics"].update(lens_mm=43.0))
        _, shipped = adapter.load_inputs(lane.root, RECORDED_VIEW, {1: FILM_GATE})
        shipped_view = shipped(1, "shot")
        self.assertAlmostEqual(shipped_view.optics["lens_mm"], 43.0)
        self.assertAlmostEqual(shipped_view.projection_matrix[0][0], 2.0, places=9)
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("43", refused.reason)
        self.assertIn("36", refused.reason)

    def test_lens_change_that_moves_the_matrix_refuses(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"].update({SHOT_NAME: shot(lens=43.0)}))
        _, shipped = adapter.load_inputs(lane.root, RECORDED_VIEW, {1: FILM_GATE})
        shipped_pixel = shipped(1, "shot").project(OFF_AXIS_WORLD)[0]
        self.assertAlmostEqual(shipped_pixel[0], OFF_AXIS_43MM_PIXEL, places=3)
        self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)

    def test_shifted_recorded_crop_refuses(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["raster"].update(crop=list(CROP)))
        facts, unbound = adapter.load_inputs(lane.root, RECORDED_VIEW, {1: FILM_GATE})
        shipped = unbound(1, "shot").project(VISOR_WORLD)[0]
        self.assertAlmostEqual(shipped[0], VISOR_FILM_PIXEL[0], places=9)
        recorded_gate = adapter.View.from_record(
            json.loads(lane.bindings["snapshots"].read_text().splitlines()[0])
            ["views"][SHOT_NAME]).project(VISOR_WORLD)[0]
        self.assertAlmostEqual(recorded_gate[0], VISOR_CROP_PIXEL[0], places=9)
        self.assertAlmostEqual(shipped[0] - recorded_gate[0], CROP[0], places=9)
        visor = facts.mask(1, "visor")
        self.assertEqual(visor.shape, (FILM[1], FILM[0]))
        self.assertAlmostEqual(centroid(visor)[0] - recorded_gate[0], CROP[0], places=9)
        self.refused("crop_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)
        plain = self.lane("plain")
        plain_producer = self.declared(plain)
        self.refused("crop_mismatch", self.recorded, plain, {1: CROP_GATE}, plain_producer)

    def test_gate_extent_that_is_not_the_recorded_gate_refuses(self):
        lane = self.lane()
        producer = self.declared(lane)
        self.refused("raster_mismatch", self.recorded, lane, {1: (1920, 1080, None)}, producer)

    def test_crop_shift_on_a_later_frame_refuses_at_load(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, number: row["views"][SHOT_NAME]["raster"].update(
            crop=list(CROP)) if number else None)
        self.assertIsNotNone(self.recorded(lane, {1: FILM_GATE}, producer)[1](1, "shot"))
        refused = self.refused("crop_mismatch", self.recorded, lane,
                               {1: FILM_GATE, 2: FILM_GATE}, producer)
        self.assertIn("rasters[2]", refused.reason)

    def test_camera_transform_change_refuses(self):
        lane = self.lane()
        producer = self.declared(lane)
        moved = list(RIG_WORLD_FROM_CAMERA)
        moved[7] = RIG_WORLD_FROM_CAMERA[7] - 0.001
        rewrite(lane, lambda row, _: row["views"].update({SHOT_NAME: shot(transform=moved)}))
        refused = self.refused("camera_transform_mismatch", self.recorded, lane,
                               {1: FILM_GATE}, producer)
        self.assertIn("camera", refused.reason)

    def test_camera_name_change_refuses(self):
        lane = self.lane()
        producer = self.declared(lane)

        def rename(row, _):
            row["views"]["CINE B \u00b7 Approach"] = row["views"].pop(SHOT_NAME)
            row["camera"]["object"] = "CINE B \u00b7 Approach"

        rewrite(lane, rename)
        self.refused("camera_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)

    def test_eye_mount_that_is_not_the_bone_refuses(self):
        lane = self.lane()
        for frame in lane.frames:
            document = facts_document(frame, SHOT_NAME)
            document["world_from_bone"] = eye_bones()
            lane.write_facts(frame, document)
        producer = self.declared(lane)
        self.assertIsNotNone(self.recorded(lane, {1: FILM_GATE}, producer)[1](1, "eye_right"))

        def displace(row, _):
            row["views"]["U2 | Right eye POV"] = eye_record("right", offset=(0.0, 0.0, 0.002))

        rewrite(lane, displace)
        with self.assertRaises(adapter.InputRefused) as caught:
            self.recorded(lane, {1: FILM_GATE}, producer)[1](1, "eye_right")
        self.assertEqual(caught.exception.code, "eye_mount_mismatch", str(caught.exception))
        self.assertIn("2.000 mm", caught.exception.reason)

    def test_blender_only_module_refuses_and_selects_no_substitute(self):
        lane = self.lane()
        producer = self.declared(lane)
        module = self.module(BLENDER_MODULE)
        refused = self.refused("view_module_unavailable", binding.load_inputs, lane.root,
                               module, {1: FILM_GATE}, fixture=True)
        self.assertIn("No module named 'bpy'", refused.reason)
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        self.assertEqual(view.ran, binding.RAN_RECORDED)
        self.assertIsNotNone(view(1, "shot"))

    def test_byte_changed_recorded_reader_refuses(self):
        changed = self.module(RECORDED_VIEW.read_text() + "\n", "copies/recorded_view.py")
        digest = sha256(changed.read_bytes()).hexdigest()
        self.assertNotEqual(digest, RECORDED_DIGEST)
        lane = self.lane()
        producer = self.declared(lane)
        refused = self.refused("view_module_untrusted", binding.load_inputs, lane.root, changed,
                               {1: FILM_GATE})
        self.assertIn(digest, refused.reason)
        self.refused("view_module_untrusted", binding.identity, digest)
        # declared as a fixture it may stand in for another module, and then it is
        # labelled a fixture: never the calibrated module, never qualified
        _, view = binding.load_inputs(lane.root, changed, {1: FILM_GATE}, fixture=True,
                                      calibrated=self.identity_of(producer))
        self.assertEqual(view.ran, binding.RAN_FIXTURE)
        self.assertNotEqual(view.ran, binding.RAN_RECORDED)
        self.assertNotEqual(view.ran, binding.RAN_CALIBRATED)
        self.assertFalse(view.source["qualified"])
        self.assertEqual(view.source["sha256"], digest)
        self.assertFalse(view.source["identity"]["trusted"])

    def test_recording_without_an_identified_producer_refuses(self):
        lane = self.lane()
        producer = self.producer()
        self.refused("recording_unidentified", self.recorded, lane, {1: FILM_GATE}, producer)
        self.refused("recording_unidentified", binding.load_inputs, lane.root, RECORDED_VIEW,
                     {1: FILM_GATE}, fixture=True,
                     calibrated=self.identity_of(producer))

    def test_fixture_recording_must_declare_the_identity_it_stands_for(self):
        lane = self.lane()
        producer = self.producer()
        (lane.root / "SHOTS.json").write_text(json.dumps({"projection_api": "view-u2/view.py"}))
        self.refused("fixture_identity_invalid", binding.load_inputs, lane.root, RECORDED_VIEW,
                     {1: FILM_GATE}, fixture=True)

    def test_unrelated_producer_refuses(self):
        lane = self.lane()
        self.declared(lane)
        # no fixture declaration: the stand-in is not the supplied module
        refused = self.refused("recording_producer_mismatch", binding.load_inputs, lane.root,
                               RECORDED_VIEW, {1: FILM_GATE})
        self.assertIn(binding.CALIBRATED_MODULE["sha256"], refused.reason)
        # and a declared fixture identity that is not the file's digest fails too
        other = self.producer("other/view.py", body="# other\n")
        self.refused("recording_producer_mismatch", self.recorded, lane, {1: FILM_GATE},
                     other)

    def test_producer_digest_that_does_not_match_refuses(self):
        lane = self.lane()
        producer = self.producer()
        wrong = "0" * 64
        self.assertNotEqual(wrong, sha256(producer.read_bytes()).hexdigest())
        refused = self.refused("recording_producer_mismatch", self.recorded, lane,
                               {1: FILM_GATE}, producer,
                               recording={"producer": str(producer), "sha256": wrong})
        self.assertIn(wrong, refused.reason)

    def test_invalid_producer_digest_refuses(self):
        lane = self.lane()
        producer = self.producer()
        self.refused("recording_invalid", self.recorded, lane, {1: FILM_GATE}, producer,
                     recording={"producer": str(producer), "sha256": "z" * 64})
        self.refused("recording_invalid", self.recorded, lane, {1: FILM_GATE}, producer,
                     recording={"producer": str(producer), "sha256": "abc"})

    def test_missing_producer_refuses(self):
        lane = self.lane()
        producer = self.producer()
        self.refused("recording_unidentified", self.recorded, lane, {1: FILM_GATE}, producer,
                     recording={"producer": "nowhere/view-u2/view.py", "sha256": "0" * 64})
        self.refused("recording_invalid", self.recorded, lane, {1: FILM_GATE}, producer,
                     recording={"producer": "missing.py", "sha256": "z" * 64})

    def test_recording_changed_after_its_digest_was_declared_refuses(self):
        lane = self.lane()
        producer = self.producer()
        snapshots = lane.bindings["snapshots"]
        good = sha256(snapshots.read_bytes()).hexdigest()
        _, view = self.recorded(lane, {1: FILM_GATE}, producer,
                                recording={"producer": str(producer),
                                           "records": {"snapshots.jsonl": good}})
        self.assertEqual(view.source["records"], [str(snapshots.resolve())])
        self.refused("recording_mismatch", self.recorded, lane, {1: FILM_GATE}, producer,
                     recording={"producer": str(producer),
                                "records": {"snapshots.jsonl": "0" * 64}})
        self.refused("recording_invalid", self.recorded, lane, {1: FILM_GATE}, producer,
                     recording={"producer": str(producer),
                                "records": {"snapshots.jsonl": "not-a-digest"}})

    def test_caller_and_lane_declarations_that_disagree_refuse(self):
        lane = self.lane()
        self.declared(lane, "view-u2/view.py")
        other = self.producer("view-u3/view.py")
        self.refused("recording_conflict", self.recorded, lane, {1: FILM_GATE}, other,
                     recording={"producer": str(other)})

    def test_record_that_declares_another_frame_refuses(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME].update(frame=2))
        _, shipped = adapter.load_inputs(lane.root, RECORDED_VIEW, {1: FILM_GATE})
        self.assertIsNotNone(shipped(1, "shot"))
        refused = self.refused("frame_mismatch", self.recorded, lane, {1: FILM_GATE}, producer)
        self.assertIn("declares frame 2", refused.reason)

    def test_malformed_frame_declarations_refuse(self):
        for declared in ("2", True, 0, -1, 2.0, 1.5):
            lane = self.lane(f"lane-{declared!r}".replace("/", "_").replace(".", "_"))
            producer = self.declared(lane)
            rewrite(lane, lambda row, _, value=declared: row["views"][SHOT_NAME].update(
                frame=value))
            with self.assertRaises(adapter.InputRefused, msg=repr(declared)) as caught:
                self.recorded(lane, {1: FILM_GATE}, producer)
            self.assertEqual(caught.exception.code, "frame_mismatch", repr(declared))

    def test_record_without_a_frame_declaration_takes_the_snapshot_frame(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME].pop("frame", None))
        self.assertNotIn("frame", json.loads(
            lane.bindings["snapshots"].read_text().splitlines()[0])["views"][SHOT_NAME])
        facts, view = self.recorded(lane, {1: FILM_GATE}, producer)
        self.assertEqual(view.bound(1)["frame"], 1)
        self.assertIsNotNone(view(1, "shot"))
        matching = self.lane("matching")
        matching_producer = self.declared(matching)
        rewrite(matching, lambda row, number: row["views"][SHOT_NAME].update(frame=number + 1))
        self.assertIsNotNone(self.recorded(matching, {1: FILM_GATE}, matching_producer)[1](1))

    def test_pose_source_from_another_lane_refuses(self):
        lane = self.lane()
        module = self.module(FOREIGN_LANE_MODULE.replace(
            "__ELSEWHERE__", repr(str(self.tmp / "elsewhere"))))
        refused = self.refused("lane_mismatch", binding.load_inputs, lane.root, module,
                               {1: FILM_GATE}, fixture=True)
        self.assertIn("elsewhere", refused.reason)

    def test_view_and_facts_objects_are_the_accepted_adapter(self):
        lane = self.lane()
        producer = self.declared(lane)
        facts, _ = adapter.load_inputs(lane.root, RECORDED_VIEW, {1: FILM_GATE})
        source = {"kind": binding.RAN_RECORDED, "module": None, "sha256": None,
                  "identity": None, "environment": None, "qualified": False, "api": None,
                  "scene": None, "driver": None, "producer": None, "records": []}
        self.refused("adapter_surface_changed", binding.Binding, facts, object(), source)
        self.refused("adapter_surface_changed", binding.Binding, object(), object(), source)

    def test_frame_gate_and_role_are_validated(self):
        lane = self.lane()
        producer = self.declared(lane)
        _, view = self.recorded(lane, {1: FILM_GATE}, producer)
        with self.assertRaises(ValueError):
            view(0, "shot")
        with self.assertRaises(TypeError):
            view("1", "shot")
        with self.assertRaises(ValueError):
            view(1, "reticle")
        with self.assertRaises(ValueError):
            view.bound(1, "oblique")
        self.refused("raster_invalid", self.recorded, lane, {0: FILM_GATE}, producer)
        self.refused("raster_invalid", self.recorded, lane, {1: (640, 360)}, producer)
        self.refused("raster_invalid", self.recorded, lane, {1: (640, 360, None, 1.0)},
                     producer)

    def test_capture_signature_that_is_not_the_supplied_api_refuses(self):
        lane = self.lane()
        module = self.module(NARROW_CAPTURE_MODULE)
        self.scene(lane)
        refused = self.refused("capture_signature_mismatch", binding.load_inputs, lane.root,
                               module, {1: FILM_GATE}, fixture=True,
                               environment=self.environment(self.driver()))
        self.assertIn("capture", refused.reason)

    def test_calibrated_path_without_a_driver_or_scene_refuses(self):
        lane = self.lane()
        module = self.module(CAPTURE_MODULE)
        self.scene(lane)
        refused = self.refused("environment_unqualified", binding.load_inputs, lane.root,
                               module, {1: FILM_GATE}, fixture=True)
        self.assertIn("capture driver", refused.reason)
        self.refused("environment_unqualified", binding.load_inputs, lane.root, module,
                     {1: FILM_GATE}, fixture=True,
                     environment={"name": "owned-rig-qualified"})
        self.refused("environment_unqualified", binding.load_inputs, lane.root, module,
                     {1: FILM_GATE}, fixture=True,
                     environment={"name": "owned-rig-qualified", "scene": "scene.json"})
        self.refused("environment_unqualified", binding.load_inputs, lane.root, module,
                     {1: FILM_GATE}, fixture=True,
                     environment={"name": "owned-rig-qualified",
                                  "driver": {"module": "nowhere/driver.py"},
                                  "scene": "scene.json"})
        self.refused("environment_unqualified", binding.load_inputs, lane.root, module,
                     {1: FILM_GATE}, fixture=True,
                     environment={"name": "owned-rig-qualified",
                                  "driver": {"module": str(self.driver())},
                                  "scene": "nowhere.json"})

    def test_driver_that_returns_no_scene_refuses(self):
        lane = self.lane()
        module = self.module(CAPTURE_MODULE)
        self.scene(lane)
        driver = self.driver(BROKEN_DRIVER_MODULE, "calibrated/broken.py")
        refused = self.refused("view_source_invalid", binding.load_inputs, lane.root, module,
                               {1: FILM_GATE}, fixture=True,
                               environment=self.environment(driver))
        self.assertIn("scene", refused.reason)

    def test_capture_row_that_declares_another_frame_refuses(self):
        lane = self.lane()
        module = self.module(CAPTURE_MODULE)
        self.scene(lane, frame_offset=1)
        self.refused("frame_mismatch", binding.load_inputs, lane.root, module, {1: FILM_GATE},
                     fixture=True, environment=self.environment(self.driver()))


class Guards(Bound):
    """Per-field negatives for the comparisons the ledger reports as checked."""

    def lane_with_camera(self, name, change):
        lane = self.lane(name)
        for frame in lane.frames:
            document = facts_document(frame, SHOT_NAME)
            change(document["camera"])
            lane.write_facts(frame, document)
        return lane, self.declared(lane)

    def test_sensor_width_that_is_not_the_records_refuses(self):
        lane, producer = self.lane_with_camera(
            "sensor-width", lambda camera: camera.update(sensor_mm=[30.0, 24.0]))
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("sensor_width_mm", refused.reason)
        self.assertIn("30", refused.reason)

    def test_sensor_height_that_is_not_the_records_refuses(self):
        lane, producer = self.lane_with_camera(
            "sensor-height", lambda camera: camera.update(sensor_mm=[36.0, 20.0]))
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("sensor_height_mm", refused.reason)
        self.assertIn("20", refused.reason)

    def test_sensor_fit_that_is_not_the_records_refuses(self):
        lane, producer = self.lane_with_camera(
            "sensor-fit", lambda camera: camera.update(sensor_fit="VERTICAL"))
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("VERTICAL", refused.reason)
        self.assertIn("AUTO", refused.reason)

    def test_sensor_fit_declared_without_one_in_the_record_refuses(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"][SHOT_NAME]["optics"].pop("sensor_fit"))
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("sensor_fit", refused.reason)
        self.assertIn("declares none", refused.reason)

    def test_sensor_shift_that_is_not_the_records_refuses(self):
        lane, producer = self.lane_with_camera(
            "sensor-shift", lambda camera: camera.update(shift_xy=[0.001, 0.0]))
        refused = self.refused("optics_mismatch", self.recorded, lane, {1: FILM_GATE},
                               producer)
        self.assertIn("shift_x", refused.reason)

    def test_capture_that_renames_a_positional_parameter_refuses(self):
        lane = self.lane()
        module = self.module(POSITIONAL_CAPTURE_MODULE)
        self.scene(lane)
        refused = self.refused("capture_signature_mismatch", binding.load_inputs, lane.root,
                               module, {1: FILM_GATE}, fixture=True,
                               environment=self.environment(self.driver()))
        self.assertIn("index", refused.reason)

    def test_an_unresolved_eye_record_is_unavailable_not_a_refusal(self):
        lane = self.lane()
        rewrite(lane, lambda row, _: row["views"].update(
            {EYE_NAMES["right"]: {"status": "unresolved",
                                  "reason": "eye camera not evaluated"}}))
        module = self.module(RAW_CAPTURE_MODULE, "raw/view.py")
        _, view = binding.load_inputs(lane.root, module, {1: FILM_GATE}, fixture=True)
        self.assertIsNone(view(1, "eye_right"))
        ledger = view.bound(1, "eye_right")
        self.assertFalse(ledger["available"])
        self.assertEqual(ledger["reason"], "unresolved")
        self.assertIsNone(ledger["gate"])
        self.assertIsNone(ledger["transform"])
        # the resolved shot of the same row still binds
        self.assertIsNotNone(view(1, "shot"))


class Unavailable(Bound):
    def test_unresolved_shot_is_unavailable_and_the_adapter_would_raise(self):
        lane = self.lane()
        producer = self.declared(lane)
        rewrite(lane, lambda row, _: row["views"].update(
            {SHOT_NAME: {"status": "unresolved", "reason": "camera not evaluated"}}))
        module = self.module(RAW_CAPTURE_MODULE, "raw/view.py")
        _, shipped = adapter.load_inputs(lane.root, module, {1: FILM_GATE})
        self.refused("view_record_invalid", shipped, 1, "shot")
        facts, view = binding.load_inputs(lane.root, module, {1: FILM_GATE}, fixture=True)
        self.assertIsNone(view(1, "shot"))
        ledger = view.bound(1, "shot")
        self.assertFalse(ledger["available"])
        self.assertEqual(ledger["reason"], "unresolved")
        self.assertIsNone(ledger["gate"])
        self.assertIsNone(ledger["camera"])
        self.assertIsNone(ledger["projection"])
        self.assertEqual(ledger["source"]["kind"], binding.RAN_FIXTURE)
        self.assertEqual(facts[1]["frame"], 1)

    def test_absent_frame_and_absent_view_are_unavailable(self):
        lane = self.lane()
        producer = self.declared(lane)
        facts, view = self.recorded(lane, {3: FILM_GATE}, producer)
        self.assertIsNone(view(3, "shot"))
        self.assertEqual(view.bound(3)["reason"], "absent")
        self.assertIsNone(facts[3])
        bare, without = binding.load_inputs(lane.root, None, {1: FILM_GATE}, fixture=True)
        self.assertEqual(without.ran, binding.RAN_ABSENT)
        for which in adapter.VIEW_ROLES:
            self.assertIsNone(without(1, which))
        self.assertEqual(without.bound(1)["reason"], "absent")
        self.assertEqual(without.bound(1)["facts"],
                         {"present": False, "camera": None, "authority": [],
                          "checked": [], "uncompared": []})
        self.assertEqual(without.bound(1, "eye_right")["facts"],
                         {"present": False, "eye": None, "authority": [],
                          "checked": [], "uncompared": []})
        self.assertEqual(view.bound(3)["facts"]["present"], False)
        self.assertEqual(bare[1]["frame"], 1)


if __name__ == "__main__":
    unittest.main()
