# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture-only input adapter for `rea review`: lane facts, mattes and calibrated views.

Every review kind codes against this module and nothing else.  The frozen surface is::

    facts, view = load_inputs(facts_dir, view_path, rasters, view_lane=None)

    facts[n]                  -> dict | None    raw facts/NNNN.json whose frame == n
    facts.rest                -> dict | None    same-lane rest-frame.json
    facts.mask(n, role)       -> np.ndarray | None
                                2-D integer pass values, crop-local, bound to the sha256
                                its own record declares; role is one of ROLES or
                                FIXTURE_ROLES.  None means "this lane has no such
                                pass for this frame", never "assume zero".
    facts.pins                -> {absolute path: sha256} for every consumed byte,
                                including the view module source and its records
    facts.lane                -> Path of the lane root the inputs were read from

    view(n, "shot"|"eye_right"|"eye_left")  -> View | None
    view.project(world)       -> (crop-local pixel | None, depth_m, status)
    view.ray(pixel)           -> (origin, unit direction) | None

`status` is one of STATUSES; a pixel is returned only for ``in_frame``, so any
other status means the fact is not observable in that frame and the kind answers
unknown.  A pixel is crop-local and half-open, exactly like the media frames the
caller passes in `rasters` (CTX_RV_inputs3d.md:145-155).  Facts carry no clip
planes, so near/far come from the recorded pose that is paired with them
(CTX_RV_inputs3d.md:293).

`facts_dir` and the pose records are two different lanes.  `view_lane` names the
lane whose records `--view` reads, and defaults to the facts lane; on this
workspace the facts live in ``view-u1`` and the poses in ``view-u2`` (or
``view-u3``), so no single lane root serves both and a caller that passes only
`facts_dir` gets no pose at all (CTX_RV_inputs3d.md:138,145-155).

Refusal policy.  Bytes that contradict the record that claims them raise
`InputRefused`: a facts frame that is not ``n``, a zero-based facts lane, a matte
whose sha256 is not the one its record declares, a matte no record declares, a
media raster that is not the recorded gate, and a `--view` module that cannot be
imported headless.  The adapter binds a shot to the frame's facts camera by
camera name (when both declare it) and ``world_from_camera`` (`POSE_TOL`).
The same binding applies through the resolved shot row for an eye POV.
Disagreements and missing transforms in a bound pair refuse `camera_mismatch`.
`review.calibration.binding` compares the recorded optics against the facts and
its suite covers lens, sensor width and height, sensor fit, and shift.
An absent role or a pass whose extent differs from the frame raster returns None.
A refused run is exit 3 at the CLI, never a silent pass.

Anything the lane does not have is AUSENTE and returns None: there is no hand,
cap, reticle, target or geometry-index matte in these lanes, and the fixture-only
roles are supplied by the caller (see `passes`).  Lane roles and their sources:
head/visor/eye-left/eye-right/dome-aov from ``evidence/coverage`` bound by
``evidence/render-frames.jsonl``, or eye-left/eye-right from ``.runtime/mattes``
bound by ``.runtime/delivery/NNNN.json`` (CTX_RV_fixtures.md:144,
CTX_RV_inputs3d.md:149-152).
"""
from dataclasses import dataclass
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import zlib

import numpy as np

FACTS_FILE = "facts"
REST_FILE = "rest-frame.json"
COVERAGE_DIR = Path("evidence", "coverage")
RENDER_FRAMES = Path("evidence", "render-frames.jsonl")
DELIVERY_DIR = Path(".runtime", "delivery")
MATTES_DIR = Path(".runtime", "mattes")

#: Lane mattes the three view lanes actually produce (CTX_RV_fixtures.md:144).
ROLES = ("head", "visor", "eye-left", "eye-right", "dome-aov")
#: Final-composite passes that exist for owned fixtures only, never for a live render.
FIXTURE_ROLES = ("visible-character", "contributor-index")
#: Recorded poses a lane can serve.
VIEW_ROLES = ("shot", "eye_right", "eye_left")
STATUSES = ("in_frame", "outside_crop", "behind", "clipped_depth")

MAX_JSON_BYTES = 64 << 20
MAX_MASK_BYTES = 32 << 20
MATRIX_TOL = 1e-4
AFFINE_TOL = 1e-6
#: Maximum absolute element difference between the facts and shot transforms.
POSE_TOL = 1e-5
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}
_UNSET = object()


class InputRefused(ValueError):
    """A consumed input is not the bytes its own record claims."""

    def __init__(self, code, reason):
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.reason = reason


def _refuse(code, reason):
    raise InputRefused(code, reason)


def _digest(data):
    return sha256(data).hexdigest()


def _read_pinned(path, pins, limit=MAX_JSON_BYTES):
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as exc:
        _refuse("input_unreadable", f"{path}: {exc}")
    if size > limit:
        _refuse("input_too_large", f"{path} is {size} bytes, over {limit}")
    try:
        data = path.read_bytes()
    except OSError as exc:
        _refuse("input_unreadable", f"{path}: {exc}")
    pins[str(path.resolve())] = _digest(data)
    return data


def _json_object(data, code, where):
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        _refuse(code, f"{where} is not UTF-8 JSON: {exc}")
    if not isinstance(document, dict):
        _refuse(code, f"{where} is not a JSON object")
    return document


def _frame_index(n):
    if isinstance(n, bool) or not isinstance(n, int):
        raise TypeError(f"frame index must be an int, not {type(n).__name__}")
    if n < 1:
        raise ValueError(f"frame index is one-based, got {n}")
    return n


def _vector(value, length, code, what):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        _refuse(code, f"{what} is not {length} numbers")
    if array.size != length or not np.isfinite(array).all():
        _refuse(code, f"{what} is not {length} finite numbers")
    return array


@dataclass(frozen=True)
class Raster:
    """The frame gate this adapter reports pixels in, crop-local and half-open."""

    width: int
    height: int
    pixel_aspect_x: float = 1.0
    pixel_aspect_y: float = 1.0
    crop: tuple | None = None

    @property
    def window(self):
        return tuple(self.crop) if self.crop else (0, 0, self.width, self.height)

    @property
    def extent(self):
        x0, y0, x1, y1 = self.window
        return (x1 - x0, y1 - y0)

    def to_record(self):
        return {
            "width": self.width,
            "height": self.height,
            "pixel_aspect_x": self.pixel_aspect_x,
            "pixel_aspect_y": self.pixel_aspect_y,
            "crop": list(self.crop) if self.crop else None,
        }

    @classmethod
    def build(cls, document, code, where):
        if not isinstance(document, dict):
            _refuse(code, f"{where} has no raster")
        try:
            width = int(document["width"])
            height = int(document["height"])
            aspect_x = float(document.get("pixel_aspect_x", 1.0))
            aspect_y = float(document.get("pixel_aspect_y", 1.0))
            crop = document.get("crop")
        except (KeyError, TypeError, ValueError):
            _refuse(code, f"{where} has an unreadable raster")
        if width <= 0 or height <= 0:
            _refuse(code, f"{where} raster extent is not positive")
        if not (np.isfinite([aspect_x, aspect_y]).all() and aspect_x > 0 and aspect_y > 0):
            _refuse(code, f"{where} pixel aspect is not positive")
        if crop is not None:
            if not isinstance(crop, (list, tuple)) or len(crop) != 4:
                _refuse(code, f"{where} crop is not four integers")
            if any(isinstance(v, bool) or not isinstance(v, int) for v in crop):
                _refuse(code, f"{where} crop is not four integers")
            x0, y0, x1, y1 = crop
            if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                _refuse(code, f"{where} crop {list(crop)} leaves the {width}x{height} gate")
            crop = (x0, y0, x1, y1)
        return cls(width, height, aspect_x, aspect_y, crop)


class View:
    """One calibrated pose, read from a record and never re-derived from pixels."""

    __slots__ = ("status", "camera", "world_from_camera", "view_matrix",
                 "projection_matrix", "raster", "optics")

    def __init__(self, camera, world_from_camera, view_matrix, projection_matrix, raster, optics):
        self.status = "resolved"
        self.camera = camera
        self.world_from_camera = world_from_camera
        self.view_matrix = view_matrix
        self.projection_matrix = projection_matrix
        self.raster = raster
        self.optics = optics

    @classmethod
    def from_record(cls, record, raster=None, where="view record"):
        if not isinstance(record, dict):
            _refuse("view_record_invalid", f"{where} is not an object")
        matrices = {}
        for key in ("world_from_camera", "view_matrix", "projection_matrix"):
            matrices[key] = _vector(record.get(key), 16, "view_record_invalid",
                                    f"{where}.{key}").reshape(4, 4)
        world_from_camera = matrices["world_from_camera"]
        view_matrix = matrices["view_matrix"]
        projection_matrix = matrices["projection_matrix"]
        if not np.allclose(world_from_camera[3], (0.0, 0.0, 0.0, 1.0), atol=AFFINE_TOL):
            _refuse("view_record_invalid", f"{where}.world_from_camera is not affine")
        if not np.allclose(view_matrix @ world_from_camera, np.eye(4), atol=MATRIX_TOL):
            _refuse("view_record_invalid",
                    f"{where}.view_matrix is not the inverse of world_from_camera")
        if not np.allclose(projection_matrix[3], (0.0, 0.0, -1.0, 0.0), atol=MATRIX_TOL):
            _refuse("view_record_invalid", f"{where}.projection_matrix is not a perspective gate")
        if abs(projection_matrix[0][3]) > MATRIX_TOL or abs(projection_matrix[1][3]) > MATRIX_TOL:
            _refuse("view_record_invalid", f"{where}.projection_matrix has a w-dependent clip axis")
        optics = record.get("optics")
        if not isinstance(optics, dict):
            _refuse("view_record_invalid", f"{where} has no optics")
        try:
            near = float(optics["near_m"])
            far = float(optics["far_m"])
        except (KeyError, TypeError, ValueError):
            _refuse("view_record_invalid", f"{where}.optics has no near_m/far_m")
        if not (np.isfinite([near, far]).all() and 0 <= near < far):
            _refuse("view_record_invalid", f"{where}.optics near/far are not an increasing pair")
        if raster is None:
            raster = Raster.build(record.get("raster"), "view_record_invalid", where)
        camera = record.get("camera")
        return cls(camera if isinstance(camera, str) else None, world_from_camera,
                   view_matrix, projection_matrix, raster, dict(optics, near_m=near, far_m=far))

    @property
    def near_m(self):
        return self.optics["near_m"]

    @property
    def far_m(self):
        return self.optics["far_m"]

    def project(self, world):
        """World point -> (crop-local pixel or None, axial depth in m, status)."""
        point = _vector(world, 3, "world_point_invalid", "world point")
        camera_point = self.view_matrix @ np.append(point, 1.0)
        depth = -float(camera_point[2])
        if depth <= 0.0:
            return None, depth, "behind"
        if not (self.near_m <= depth <= self.far_m):
            return None, depth, "clipped_depth"
        clip = self.projection_matrix @ camera_point
        if abs(clip[3]) <= 1e-12:
            return None, depth, "behind"
        width, height = self.raster.width, self.raster.height
        x0, y0, x1, y1 = self.raster.window
        pixel = ((clip[0] / clip[3] + 1.0) * 0.5 * width - x0,
                 (1.0 - clip[1] / clip[3]) * 0.5 * height - y0)
        if not np.isfinite(pixel).all():
            _refuse("projection_invalid",
                    "the serialized gate maps this point to a non-finite pixel")
        if 0.0 <= pixel[0] < x1 - x0 and 0.0 <= pixel[1] < y1 - y0:
            return (float(pixel[0]), float(pixel[1])), depth, "in_frame"
        return None, depth, "outside_crop"

    def ray(self, pixel):
        """Crop-local pixel -> (origin, unit direction) or None outside the gate."""
        try:
            point = np.asarray(pixel, dtype=float).reshape(-1)
        except (TypeError, ValueError):
            return None
        if point.size != 2 or not np.isfinite(point).all():
            return None
        x0, y0, x1, y1 = self.raster.window
        if not (0.0 <= point[0] < x1 - x0 and 0.0 <= point[1] < y1 - y0):
            return None
        ndc_x = 2.0 * (point[0] + x0) / self.raster.width - 1.0
        ndc_y = 1.0 - 2.0 * (point[1] + y0) / self.raster.height
        gate = self.projection_matrix
        lhs = np.array([[gate[0][0], gate[0][1]], [gate[1][0], gate[1][1]]], dtype=float)
        rhs = np.array([ndc_x + gate[0][2], ndc_y + gate[1][2]], dtype=float)
        try:
            lateral = np.linalg.solve(lhs, rhs)
        except np.linalg.LinAlgError:
            return None
        direction = np.array([lateral[0], lateral[1], -1.0], dtype=float)
        world_direction = self.world_from_camera[:3, :3] @ direction
        length = float(np.linalg.norm(world_direction))
        if length <= 0.0 or not np.isfinite(length):
            return None
        origin = self.world_from_camera[:3, 3].copy()
        return origin, world_direction / length

    def to_record(self):
        return {
            "status": self.status,
            "world_from_camera": self.world_from_camera.reshape(-1).tolist(),
            "view_matrix": self.view_matrix.reshape(-1).tolist(),
            "projection_matrix": self.projection_matrix.reshape(-1).tolist(),
            "raster": self.raster.to_record(),
            "optics": dict(self.optics),
        }


class RasterBook:
    """The one reference raster per frame: the caller's media, else the shot record."""

    def __init__(self, rasters, source, pins):
        self._rasters = rasters
        self._source = source
        self._pins = pins
        self._records = {}

    def flush(self):
        for path, value in (getattr(self._source, "pins", None) or {}).items():
            self._pins[path] = value

    def requested(self, n):
        if self._rasters is None:
            return None
        try:
            value = self._rasters[n]
        except (KeyError, IndexError, TypeError):
            return None
        if value is None:
            return None
        if not isinstance(value, (tuple, list)) or len(value) != 3:
            _refuse("raster_invalid", f"rasters[{n}] is not (film_width, film_height, crop)")
        width, height, crop = value
        document = {"width": width, "height": height,
                    "crop": list(crop) if crop is not None else None}
        return Raster.build(document, "raster_invalid", f"rasters[{n}]")

    def shot_record(self, n):
        if n not in self._records:
            self._records[n] = self._source(n, "shot") if self._source is not None else None
            self.flush()
        return self._records[n]

    def shot_raster(self, n):
        """The validated frame gate: the caller's raster must be the recorded one.

        The comparison is the film extent only.  A crop or a non-unit pixel aspect
        in the record is not compared, so the caller's media raster, which is the
        reviewed image, wins and its crop is what `project` subtracts.
        """

        requested = self.requested(n)
        record = self.shot_record(n)
        recorded = None
        if record is not None:
            if not isinstance(record, dict):
                _refuse("view_record_invalid", f"shot frame {n} is not an object")
            recorded = Raster.build(record.get("raster"), "view_record_invalid", f"shot frame {n}")
        if requested is None:
            return recorded
        if recorded is None:
            return requested
        if (requested.width, requested.height) != (recorded.width, recorded.height):
            _refuse("raster_mismatch",
                    f"rasters[{n}] is {requested.width}x{requested.height} but the recorded gate "
                    f"is {recorded.width}x{recorded.height}: the media and the pose are not one lane")
        return requested


class Views:
    """`view(n, which)` accessor handed to every review kind."""

    def __init__(self, book, source, facts):
        self._book = book
        self._source = source
        self._facts = facts

    def __call__(self, n, which="shot"):
        n = _frame_index(n)
        if which not in VIEW_ROLES:
            raise ValueError(f"view role must be one of {VIEW_ROLES}, got {which!r}")
        if self._source is None:
            return None
        if which == "shot":
            record = self._book.shot_record(n)
            if record is None:
                return None
            raster = self._book.shot_raster(n)
            view = View.from_record(record, raster=raster, where=f"shot frame {n}")
            self._check_lane(n, record)
            return view
        record = self._source(n, which)
        self._book.flush()
        if record is None:
            return None
        if not isinstance(record, dict):
            _refuse("view_record_invalid", f"{which} frame {n} is not an object")
        if record.get("status") != "resolved":
            return None
        view = View.from_record(record, where=f"{which} frame {n}")
        self._check_row(n)
        return view

    def _check_row(self, n):
        """Both eye POVs come from the shot's snapshot row, so bind that row.

        A row whose active camera is unresolved carries no shot to bind against,
        so the eye record is served rather than guessed at.
        """
        row = self._book.shot_record(n)
        if isinstance(row, dict):
            self._check_lane(n, row)

    def _check_lane(self, n, record):
        """Bind declared camera names and the transform for a frame with facts.

        A frame without facts is served unbound. The calibration binding
        checks optics.
        """
        facts = self._facts[n]
        if facts is None:
            return
        camera = facts.get("camera")
        if not isinstance(camera, dict):
            _refuse("camera_mismatch",
                    f"frame {n} facts carry no camera block, so the recorded pose cannot be "
                    "bound to them")
        name = camera.get("object")
        recorded_name = record.get("camera")
        if isinstance(name, str) and isinstance(recorded_name, str):
            if name.strip() != recorded_name.strip():
                _refuse("camera_mismatch",
                        f"frame {n} facts are {name!r} but the recorded pose is "
                        f"{recorded_name!r}: the workspace mixes two lanes")
        self._check_pose(n, camera, record)

    def _check_pose(self, n, camera, record):
        facts_world = _vector(camera.get("world_from_camera"), 16, "camera_mismatch",
                              f"frame {n} facts camera.world_from_camera").reshape(4, 4)
        recorded_world = _vector(record.get("world_from_camera"), 16, "camera_mismatch",
                                 f"frame {n} recorded world_from_camera").reshape(4, 4)
        apart = float(np.abs(facts_world - recorded_world).max())
        if apart > POSE_TOL:
            _refuse("camera_mismatch",
                    f"frame {n} facts and recorded poses are {apart:.3g} m apart (limit "
                    f"{POSE_TOL:g}): the facts and the pose are not one lane")


class Facts:
    """Per-frame facts, rest frame, bound mattes and the pin receipt of one lane."""

    def __init__(self, lane_root, facts_root, pins, book, passes=None, fixture=False):
        self.lane = Path(lane_root)
        self.facts_root = Path(facts_root)
        self.pins = pins
        self._book = book
        self._passes = passes or {}
        self._fixture = bool(fixture)
        self._documents = {}
        self._masks = {}
        self._rest = _UNSET
        self._coverage = _UNSET
        self._deliveries = {}

    def __getitem__(self, n):
        n = _frame_index(n)
        if n in self._documents:
            return self._documents[n]
        path = self.facts_root / f"{n:04d}.json"
        if not path.is_file():
            self._documents[n] = None
            return None
        document = _json_object(_read_pinned(path, self.pins), "facts_invalid", path)
        frame = document.get("frame")
        if isinstance(frame, bool) or not isinstance(frame, int):
            _refuse("frame_invalid", f"{path} has no integer frame")
        if frame != n:
            _refuse("frame_mismatch", f"{path} declares frame {frame}, not {n}")
        self._documents[n] = document
        return document

    @property
    def rest(self):
        if self._rest is _UNSET:
            path = self.lane / REST_FILE
            if path.is_file():
                self._rest = _json_object(_read_pinned(path, self.pins), "rest_invalid", path)
            else:
                self._rest = None
        return self._rest

    def mask(self, n, role):
        """A 2-D crop-local pass, or None when this lane has no such bound pass."""
        n = _frame_index(n)
        if role in FIXTURE_ROLES:
            return self._fixture_pass(n, role)
        if role not in ROLES:
            return None
        key = (n, role)
        if key not in self._masks:
            bound = self._bound_matte(n, role)
            self._masks[key] = None if bound is None else self._shape(n, bound[0], bound[1])
        return self._masks[key]

    def _fixture_pass(self, n, role):
        if not self._fixture:
            return None
        entry = self._passes.get(role, {}).get(n)
        if entry is None:
            return None
        path, expected = entry
        if not path.is_file():
            return None
        data = _read_pinned(path, self.pins, MAX_MASK_BYTES)
        actual = _digest(data)
        if expected is not None and actual != expected:
            _refuse("pass_hash_mismatch", f"{path} is {actual}, the pinned pass is {expected}")
        return self._shape(n, path, data)

    def _shape(self, n, path, data):
        """Bind a pass to the frame raster: 2-D and exactly the gate extent."""
        raster = self._book.shot_raster(n) if self._book is not None else None
        if raster is None:
            return None
        decoded = _decode_png(data, path)
        width, height = raster.extent
        if decoded.ndim != 2 or decoded.shape != (height, width):
            return None
        return decoded

    def _bound_matte(self, n, role):
        """(path, bytes) for a lane matte, refusing bytes no record declares."""
        name = f"{role}-{n:04d}.png"
        coverage = self.lane / COVERAGE_DIR / name
        if coverage.is_file():
            declared = self._coverage_digests().get(n, {})
            key = (COVERAGE_DIR / name).as_posix()
            if key not in declared:
                _refuse("mask_unbound",
                        f"{coverage} is not declared in {RENDER_FRAMES.as_posix()} frame {n}")
            return coverage, self._pinned_matte(coverage, declared[key])
        if role in ("eye-left", "eye-right"):
            side = role.split("-")[1]
            matte = self.lane / MATTES_DIR / f"eye-{side}-{n:04d}.png"
            if matte.is_file():
                declared = self._delivery_files(n)
                key = (MATTES_DIR / f"eye-{side}-{n:04d}.png").as_posix()
                if key not in declared:
                    _refuse("mask_unbound",
                            f"{matte} is not declared by {DELIVERY_DIR.as_posix()}/{n:04d}.json")
                return matte, self._pinned_matte(matte, declared[key])
        return None

    def _pinned_matte(self, path, expected):
        data = _read_pinned(path, self.pins, MAX_MASK_BYTES)
        actual = _digest(data)
        if actual != expected:
            _refuse("mask_hash_mismatch", f"{path} is {actual}, its record declares {expected}")
        return data

    def _coverage_digests(self):
        if self._coverage is _UNSET:
            self._coverage = {}
            path = self.lane / RENDER_FRAMES
            if path.is_file():
                data = _read_pinned(path, self.pins)
                for number, line in enumerate(data.decode("utf-8").splitlines()):
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError as exc:
                        _refuse("mask_binding_invalid", f"{path}:{number + 1}: {exc}")
                    if not isinstance(row, dict):
                        _refuse("mask_binding_invalid", f"{path}:{number + 1} is not an object")
                    frame = row.get("frame")
                    files = row.get("files")
                    if isinstance(frame, bool) or not isinstance(frame, int) or not isinstance(files, dict):
                        _refuse("mask_binding_invalid",
                                f"{path}:{number + 1} has no integer frame and files map")
                    self._coverage[frame] = {str(k): str(v) for k, v in files.items()}
        return self._coverage

    def _delivery_files(self, n):
        if n not in self._deliveries:
            path = self.lane / DELIVERY_DIR / f"{n:04d}.json"
            files = {}
            if path.is_file():
                document = _json_object(_read_pinned(path, self.pins), "record_invalid", path)
                declared = document.get("files")
                if not isinstance(declared, dict):
                    _refuse("record_invalid", f"{path} has no files map")
                files = {str(k): str(v) for k, v in declared.items()}
            self._deliveries[n] = files
        return self._deliveries[n]


def _decode_png(data, where):
    """8-bit and 16-bit, non-interlaced PNG -> 2-D or (h, w, c) integer array."""
    if not data.startswith(PNG_SIGNATURE):
        _refuse("mask_invalid", f"{where} is not a PNG")
    position = len(PNG_SIGNATURE)
    header = None
    body = []
    while position + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        position += 8
        chunk = data[position:position + length]
        position += length + 4
        if len(chunk) != length:
            _refuse("mask_invalid", f"{where} ends inside a PNG chunk")
        if kind == b"IHDR":
            header = chunk
        elif kind == b"IDAT":
            body.append(chunk)
        elif kind == b"IEND":
            break
    if header is None or not body or len(header) != 13:
        _refuse("mask_invalid", f"{where} has no IHDR/IDAT")
    width, height, depth, colour, compression, filtering, interlace = struct.unpack(
        ">IIBBBBB", header)
    if colour not in PNG_CHANNELS:
        _refuse("mask_invalid", f"{where} uses colour type {colour}")
    if depth not in (8, 16) or compression != 0 or filtering != 0 or interlace != 0:
        _refuse("mask_invalid", f"{where} is not a non-interlaced 8/16-bit PNG")
    channels = PNG_CHANNELS[colour]
    sample = depth // 8
    stride = width * channels * sample
    try:
        raw = np.frombuffer(zlib.decompress(b"".join(body)), dtype=np.uint8)
    except zlib.error as exc:
        _refuse("mask_invalid", f"{where} does not inflate: {exc}")
    expected = height * (stride + 1)
    if raw.size != expected:
        _refuse("mask_invalid", f"{where} inflates to {raw.size} bytes, not {expected}")
    rows = _unfilter(raw, height, stride, channels * sample, where)
    picture = rows.reshape(height, width, channels, sample)
    if sample == 2:
        picture = (picture[..., 0].astype(np.uint16) << 8) | picture[..., 1]
    else:
        picture = picture[..., 0]
    if channels == 1:
        picture = picture[..., 0]
    return picture


def _unfilter(raw, height, stride, bpp, where):
    out = np.zeros((height, stride), dtype=np.uint8)
    previous = np.zeros(stride, dtype=np.uint8)
    position = 0
    for row in range(height):
        filter_type = int(raw[position])
        position += 1
        line = raw[position:position + stride].copy()
        position += stride
        if filter_type == 0:
            current = line
        elif filter_type == 1:
            current = np.add.accumulate(line.reshape(-1, bpp), axis=0,
                                        dtype=np.uint8).reshape(-1)
        elif filter_type == 2:
            current = line + previous
        elif filter_type == 3:
            current = _average_filter(line, previous, bpp)
        elif filter_type == 4:
            current = _paeth_filter(line, previous, bpp)
        else:
            _refuse("mask_invalid", f"{where} uses PNG filter {filter_type}")
        out[row] = current
        previous = current
    return out


def _average_filter(line, previous, bpp):
    filtered = line.tolist()
    above = previous.tolist()
    current = bytearray(len(filtered))
    for index, value in enumerate(filtered):
        left = current[index - bpp] if index >= bpp else 0
        current[index] = (value + ((left + above[index]) >> 1)) & 0xFF
    return np.frombuffer(bytes(current), dtype=np.uint8)


def _paeth_filter(line, previous, bpp):
    filtered = line.tolist()
    above = previous.tolist()
    current = bytearray(len(filtered))
    for index, value in enumerate(filtered):
        left = current[index - bpp] if index >= bpp else 0
        above_left = above[index - bpp] if index >= bpp else 0
        up = above[index]
        estimate = left + up - above_left
        pa, pb, pc = abs(estimate - left), abs(estimate - up), abs(estimate - above_left)
        predictor = left if (pa <= pb and pa <= pc) else (up if pb <= pc else above_left)
        current[index] = (value + predictor) & 0xFF
    return np.frombuffer(bytes(current), dtype=np.uint8)


def _open_view_source(lane_root, view_path, pins):
    """Load the trusted `--view` module and open its source for this lane."""
    if view_path is None:
        return None
    path = Path(os.fspath(view_path)).expanduser()
    if not path.is_file():
        _refuse("view_module_missing", f"{path} is not a file")
    data = _read_pinned(path, pins)
    name = f"_rea_review_view_{_digest(data)[:12]}"
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        _refuse("view_module_invalid", f"{path} cannot be loaded as a module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except ImportError as exc:
        sys.modules.pop(name, None)
        _refuse("view_module_unavailable",
                f"{path.name} cannot be imported without its environment: {exc}")
    loader = getattr(module, "load", None)
    if not callable(loader):
        _refuse("view_module_invalid", f"{path.name} does not define load(lane_root)")
    try:
        source = loader(str(Path(lane_root)))
    except InputRefused:
        raise
    except Exception as exc:  # the module owns its reader; keep its literal reason
        _refuse("view_source_invalid", f"{path.name} could not open {lane_root}: {exc}")
    if source is not None and not callable(source):
        _refuse("view_source_invalid", f"{path.name} returned a non-callable source")
    return source


def _named_frame(name):
    return len(name) == 9 and name.endswith(".json") and name[:4].isdigit()


def _resolve_lane(facts_dir):
    if facts_dir is None:
        _refuse("facts_missing", "no facts directory was given")
    root = Path(os.fspath(facts_dir)).expanduser()
    if not root.is_dir():
        _refuse("facts_missing", f"{root} is not a directory")
    nested = root / FACTS_FILE
    if nested.is_dir():
        return root.resolve(), nested.resolve()
    if any(entry.is_file() and _named_frame(entry.name) for entry in root.iterdir()):
        return root.parent.resolve(), root.resolve()
    _refuse("facts_missing", f"{root} holds no facts/NNNN.json")


def _check_facts_base(facts_root):
    names = sorted(entry.name for entry in facts_root.iterdir()
                   if entry.is_file() and _named_frame(entry.name))
    if not names:
        _refuse("facts_empty", f"{facts_root} holds no NNNN.json")
    if names[0] == "0000.json":
        _refuse("facts_zero_based",
                f"{facts_root} starts at 0000.json; review facts are one-based (frame == n)")


def _normalise_passes(passes):
    if passes is None:
        return {}
    if not isinstance(passes, dict):
        _refuse("pass_role_invalid", "passes must map a fixture role to {frame: path}")
    normalised = {}
    for role, entries in passes.items():
        if role not in FIXTURE_ROLES:
            _refuse("pass_role_invalid",
                    f"{role!r} is not a fixture-only role; lane roles come from the lane")
        if not isinstance(entries, dict):
            _refuse("pass_role_invalid", f"passes[{role!r}] must map frame -> path")
        frames = {}
        for n, entry in entries.items():
            frame = _frame_index(n)
            expected = None
            if isinstance(entry, (tuple, list)):
                if len(entry) != 2:
                    _refuse("pass_role_invalid", f"passes[{role!r}][{n}] is not (path, sha256)")
                entry, expected = entry
                if not isinstance(expected, str) or len(expected) != 64:
                    _refuse("pass_role_invalid",
                            f"passes[{role!r}][{n}] pinned digest is not a sha256 hex string")
            frames[frame] = (Path(os.fspath(entry)).expanduser(), expected)
        normalised[role] = frames
    return normalised


def _resolve_pose_lane(lane_root, view_lane):
    """The lane whose records `--view` reads: the caller's, else the facts lane."""
    if view_lane is None:
        return lane_root
    root = Path(os.fspath(view_lane)).expanduser()
    if not root.is_dir():
        _refuse("view_lane_missing", f"{root} is not a directory")
    return root.resolve()


def load_inputs(facts_dir, view_path, rasters=None, *, view_lane=None, passes=None,
                fixture=False):
    """Open one lane.  Returns ``(facts, view)``; see the module docstring.

    `rasters` maps a frame to ``(film_width, film_height, crop)`` where crop is
    half-open ``(x0, y0, x1, y1)`` or None, as the media decoder measured it.
    `view_lane` is the lane root handed to ``--view``'s ``load``; it defaults to
    the facts lane, and on this workspace it must be named, because the facts
    (``view-u1``) and the recorded poses (``view-u2``, ``view-u3``) live in
    different lanes.
    `passes` maps a FIXTURE_ROLES entry to ``{frame: path}`` or
    ``{frame: (path, sha256)}`` and is refused unless `fixture` is true.  The
    bytes are always pinned in `facts.pins`; a bare path is recorded, not
    verified, so a fixture oracle passes the digest when it needs the check.
    """
    lane_root, facts_root = _resolve_lane(facts_dir)
    pins = {}
    _check_facts_base(facts_root)
    if passes is not None and not fixture:
        _refuse("passes_not_fixture",
                "visible-character and contributor-index passes exist for owned fixtures only")
    passes = _normalise_passes(passes)
    pose_root = _resolve_pose_lane(lane_root, view_lane)
    source = _open_view_source(pose_root, view_path, pins)
    book = RasterBook(rasters, source, pins)
    facts = Facts(lane_root, facts_root, pins, book, passes=passes, fixture=fixture)
    book.flush()
    return facts, Views(book, source, facts)
