"""Blender perspective cameras on a common, absolute-time GemDroid snapshot."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
import sys

from mathutils import Matrix, Vector

U1 = Path(__file__).resolve().parent.parent / "view-u1"
if str(U1) not in sys.path:
    sys.path.insert(0, str(U1))
from rig_contract import ARMATURE, EYES, flatten
from scene_adapter import capture as capture_rig

# Blender camera +X right, +Y up, -Z forward. Eye +Y is optical forward.
# The nodal point is 7 mm forward of the bone origin, past the lens surface.
EYE_FROM_CAMERA = Matrix((
    (1, 0, 0, 0),
    (0, 0, -1, .007),
    (0, 1, 0, 0),
    (0, 0, 0, 1),
))
EYE_CAMERA = "U2 | Right eye POV"
OBLIQUE_CAMERA = "U2 | Oblique"
OBLIQUE_POSITION = (.65, -2.4, 1.60)
OBLIQUE_AIM = (-.38, -.21, .92)
OBLIQUE_LENS_MM = 42.0
EYE_LENS_MM = 30.0
EYE_NEAR_M = .008


@dataclass(frozen=True)
class Unresolved:
    reason: str
    status: str = "unresolved"


@dataclass(frozen=True)
class Raster:
    """Full film and optional half-open delivery crop in top-left pixels."""

    width: int
    height: int
    pixel_aspect_x: float = 1.0
    pixel_aspect_y: float = 1.0
    crop: tuple | None = None

    def __post_init__(self):
        if any(type(size) is not int or size <= 0 for size in (self.width, self.height)):
            raise ValueError("film dimensions must be positive integers")
        if any(not isfinite(a) or a <= 0 for a in (self.pixel_aspect_x, self.pixel_aspect_y)):
            raise ValueError("invalid pixel aspect")
        x0, y0, x1, y1 = self.bounds
        if any(type(v) is not int for v in self.bounds):
            raise ValueError("crop edges must be integers")
        if not (0 <= x0 < x1 <= self.width and 0 <= y0 < y1 <= self.height):
            raise ValueError("crop outside the film")

    @property
    def bounds(self):
        return self.crop if self.crop is not None else (0, 0, self.width, self.height)

    @property
    def size(self):
        x0, y0, x1, y1 = self.bounds
        return x1 - x0, y1 - y0

    @classmethod
    def from_scene(cls, scene):
        render = scene.render
        w = render.resolution_x * render.resolution_percentage // 100
        h = render.resolution_y * render.resolution_percentage // 100
        crop = None
        if render.use_border and render.use_crop_to_border:
            crop = (int(render.border_min_x * w), h - int(render.border_max_y * h),
                    int(render.border_max_x * w), h - int(render.border_min_y * h))
        return cls(w, h, render.pixel_aspect_x, render.pixel_aspect_y, crop)


@dataclass(frozen=True)
class Optics:
    type: str
    lens_mm: float
    sensor_width_mm: float
    sensor_height_mm: float
    sensor_fit: str
    shift_x: float
    shift_y: float
    near_m: float
    far_m: float

    @classmethod
    def from_camera(cls, data):
        return cls(data.type, data.lens, data.sensor_width, data.sensor_height, data.sensor_fit,
                   data.shift_x, data.shift_y, data.clip_start, data.clip_end)

    def projection(self, film):
        if self.type != "PERSP":
            return Unresolved(f"unsupported optics {self.type}")
        if self.sensor_fit not in {"AUTO", "HORIZONTAL", "VERTICAL"}:
            return Unresolved(f"unsupported sensor fit {self.sensor_fit}")
        values = (self.lens_mm, self.sensor_width_mm, self.sensor_height_mm,
                  self.shift_x, self.shift_y, self.near_m, self.far_m)
        if not all(map(isfinite, values)) or min(values[:3]) <= 0 or not 0 < self.near_m < self.far_m:
            return Unresolved("invalid perspective intrinsics")
        ycor = film.pixel_aspect_y / film.pixel_aspect_x
        fit = self.sensor_fit
        if fit == "AUTO":
            fit = "HORIZONTAL" if film.width >= ycor * film.height else "VERTICAL"
        sensor = self.sensor_height_mm if self.sensor_fit == "VERTICAL" else self.sensor_width_mm
        view_fac = film.width if fit == "HORIZONTAL" else ycor * film.height
        scale = self.lens_mm * view_fac / sensor
        n, f = self.near_m, self.far_m
        return Matrix((
            (2 * scale / film.width, 0, 2 * self.shift_x * view_fac / film.width, 0),
            (0, 2 * scale / (ycor * film.height), 2 * self.shift_y * view_fac / (ycor * film.height), 0),
            (0, 0, -(f + n) / (f - n), -2 * f * n / (f - n)),
            (0, 0, -1, 0),
        ))


@dataclass(frozen=True)
class Projection:
    pixel: tuple | None
    depth_m: float
    status: str


@dataclass(frozen=True)
class Ray:
    origin: Vector
    direction: Vector


@dataclass(frozen=True)
class View:
    name: str
    world_from_camera: Matrix
    view_matrix: Matrix
    projection_matrix: Matrix
    raster: Raster
    optics: Optics

    @classmethod
    def build(cls, name, world_from_camera, optics, raster):
        # Blender does not use object scale to determine camera field of view.
        if (not all(isfinite(v) for row in world_from_camera for v in row)
                or tuple(world_from_camera[3]) != (0, 0, 0, 1)):
            return Unresolved(f"invalid camera transform for {name}")
        pose = world_from_camera.normalized()
        axes = pose.to_3x3()
        if abs(axes.determinant() - 1) > 1e-5 or any(
                abs(axes.col[i].dot(axes.col[j])) > 1e-5 for i, j in ((0, 1), (0, 2), (1, 2))):
            return Unresolved(f"non-rigid or reflected camera transform for {name}")
        projection = optics.projection(raster)
        if isinstance(projection, Unresolved):
            return projection
        return cls(name, pose, pose.inverted(), projection, raster, optics)

    @classmethod
    def from_object(cls, camera, graph, raster):
        if camera.type != "CAMERA":
            return Unresolved(f"{camera.name} is not a camera")
        evaluated = camera.evaluated_get(graph)
        return cls.build(camera.name, evaluated.matrix_world,
                         Optics.from_camera(evaluated.data), raster)

    def project(self, world_point, *, surface_depth_m=None, depth_bias_m=1e-5):
        """Project a finite world point and optionally compare with a sampled axial depth."""
        p = Vector(world_point)
        if len(p) != 3 or not all(map(isfinite, p)):
            raise ValueError("world point must have three finite components")
        camera_point = self.view_matrix @ p
        depth = -camera_point.z
        if depth <= 0:
            return Projection(None, depth, "behind")
        if not self.optics.near_m <= depth <= self.optics.far_m:
            return Projection(None, depth, "clipped_depth")
        clip = self.projection_matrix @ camera_point.to_4d()
        x0, y0, _, _ = self.raster.bounds
        pixel = ((clip.x / clip.w + 1) * .5 * self.raster.width - x0,
                 (1 - clip.y / clip.w) * .5 * self.raster.height - y0)
        w, h = self.raster.size
        if not (0 <= pixel[0] < w and 0 <= pixel[1] < h):
            return Projection(pixel, depth, "outside_crop")
        if surface_depth_m is not None:
            if (not isfinite(surface_depth_m) or surface_depth_m <= 0
                    or not isfinite(depth_bias_m) or depth_bias_m < 0):
                raise ValueError("invalid sampled surface depth or bias")
            if depth > surface_depth_m + depth_bias_m:
                return Projection(pixel, depth, "occluded")
        return Projection(pixel, depth, "in_frame")

    def ray(self, pixel):
        """Return a world unit ray through a half-open delivery pixel coordinate."""
        x, y = pixel
        w, h = self.raster.size
        if not (0 <= x < w and 0 <= y < h):
            return Unresolved("pixel outside delivery crop")
        x0, y0, _, _ = self.raster.bounds
        ndc_x = 2 * (x + x0) / self.raster.width - 1
        ndc_y = 1 - 2 * (y + y0) / self.raster.height
        p = self.projection_matrix
        local = Vector(((ndc_x + p[0][2]) / p[0][0], (ndc_y + p[1][2]) / p[1][1], -1))
        direction = (self.world_from_camera.to_3x3() @ local).normalized()
        return Ray(self.world_from_camera.translation, direction)

    def to_record(self):
        from dataclasses import asdict
        return {
            "status": "resolved", "world_from_camera": flatten(self.world_from_camera),
            "view_matrix": flatten(self.view_matrix), "projection_matrix": flatten(self.projection_matrix),
            "raster": asdict(self.raster), "optics": asdict(self.optics),
        }


def eye_pose(scene, graph, side="Right", eye_from_camera=EYE_FROM_CAMERA):
    rig = scene.objects[ARMATURE].evaluated_get(graph)
    eye = rig.pose.bones[EYES[side][0]]
    return (rig.matrix_world @ eye.matrix).normalized() @ eye_from_camera


def look_pose(position, aim):
    direction = Vector(aim) - Vector(position)
    if not direction.length:
        raise ValueError("camera position equals aim")
    pose = direction.to_track_quat("-Z", "Y").to_matrix().to_4x4()
    pose.translation = position
    return pose


def study_camera(scene, name, focal_length, near):
    """Create a transient Blender camera in the caller's scene."""
    import bpy
    data = bpy.data.cameras.new(name)
    data.lens = focal_length
    data.clip_start = near
    data.clip_end = 100
    cam = bpy.data.objects.new(name, data)
    scene.collection.objects.link(cam)
    return cam


def capture(scene, frame, cameras, *, eye=None, oblique=None, hero_raster=None, study_raster=None):
    """Evaluate the U1 adapter at absolute time, then sample every U2 camera."""
    import bpy
    row = capture_rig(scene, frame)
    graph = bpy.context.evaluated_depsgraph_get()
    eye_world = eye_pose(scene, graph) if eye else None
    oblique_world = look_pose(OBLIQUE_POSITION, OBLIQUE_AIM) if oblique else None
    if eye:
        eye.matrix_world = eye_world
    if oblique:
        oblique.matrix_world = oblique_world
    graph.update()
    film = hero_raster if hero_raster is not None else Raster.from_scene(scene)
    alternate = study_raster if study_raster is not None else film
    views = {cam.name: View.from_object(cam, graph, film) for cam in cameras}
    for cam in (eye, oblique):
        if cam:
            views[cam.name] = View.from_object(cam, graph, alternate)
    row["schema"] = "rp4.sn-view-u2.snapshot/v1"
    row["views"] = {name: view.to_record() if isinstance(view, View)
                    else {"status": view.status, "reason": view.reason} for name, view in views.items()}
    return row, views
