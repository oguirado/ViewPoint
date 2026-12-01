# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture-only binding of one facts lane to the calibrated pose that serves it.

`review.inputs.adapter` answers "what does the lane record".  A review verdict
rests on a stricter claim: that the media gate the caller measured, the facts of
that frame, the recorded pose, its optics, the projection the pose actually uses
and the module that produced it are one calibration of one lane.  This module
adds that claim and reuses the adapter for every byte::

    facts, view = load_inputs(facts_dir, view_path, rasters)

    facts[n] / facts.rest / facts.mask(n, role) / facts.pins
        the adapter's own `Facts` object, unchanged.
    view(n, "shot" | "eye_right" | "eye_left")
        -> adapter.View | None.  `None` is *unavailable*: an absent record, an
        unresolved record or no `--view` at all.  A pose is the adapter's
        `project(world) -> (crop-local pixel | None, depth_m, status)` and
        `ray(pixel) -> (origin, unit direction) | None`.
    view.bound(n, which="shot")
        -> the binding ledger for that call: frame, camera, gate, optics, the
           effective projection matrix, transform, what was compared against the
           facts and a portable sha256 of those numbers.
    view.source -> which accepted path ran, by digest, and its evidence
    view.pins   -> {absolute path: sha256}, the same map as `facts.pins`
    view.ran    -> "calibrated_module" | "recorded_output" | "fixture" | "absent"

What is bound, and what a contradiction refuses:

* lane -- the pose source must open the lane the facts came from
  (`lane_mismatch`).
* frame -- a record that declares a frame must declare *this* frame: a positive
  non-boolean integer equal to the requested one, whether the declaration sits on
  the record or on the enclosing snapshot row (`frame_mismatch`).  A record with
  no declaration takes its frame from the snapshot that carries it.
* media gate -- `rasters[n]` must be the gate the record declares: the same film
  extent (`raster_mismatch`) *and* the same half-open crop (`crop_mismatch`).
  The adapter compares the extent only and then prefers the caller's raster, so a
  shifted crop would move every pixel by the crop origin without a word
  (CTX_RV_inputs3d.md:299).
* pixel aspect -- the media decoder measures extent and crop; the *record* owns
  the pixel aspect, and `view-u2/view.py:98-122` uses it in the projection, so a
  gate that silently replaced a recorded anamorphic aspect with 1:1 would move
  every pixel.  The recorded aspect is therefore preserved when the caller
  supplies only extent and crop, and an explicitly declared aspect that differs
  refuses (`pixel_aspect_mismatch`).
* camera transform -- the recorded `world_from_camera` must be the one the frame
  itself declares (`camera_transform_mismatch`), under that declaration's camera
  name (`camera_mismatch`, the adapter's code).
* optics -- `lens_mm`, `sensor_mm` -> `sensor_width_mm`/`sensor_height_mm`,
  `sensor_fit` and `shift_xy` -> `shift_x`/`shift_y` must be the declared ones
  (`optics_mismatch`).  Two view lanes of this corpus record 43 mm and 34 mm for
  the same frame under *different* camera names; an optics swap under the *same*
  name is invisible to a name check and is what this rule refuses.
* the declared camera -- every declaration of the frame is compared field by
  field, and `view.bound(n)["facts"]` reports three lists: `authority`, which
  declaration spoke (`facts` for `facts/NNNN.json`; `snapshot_row` for the row
  that carries a recording, which declares the camera itself with
  `facts.camera`'s key set, its `eyes` and its `world_from_bone`,
  CTX_RV_inputs3d.md:292; `capture_row` for the supplied module's own row; and
  `shots` for a delivery lane, whose rows carry no optics of their own, so the
  lane's `SHOTS.json` shots[] name the camera and the lens of the frames they
  cover), `checked`, the fields actually compared, and `uncompared`, the fields
  the declaration cannot speak to at all.  No view lane ships `facts/`, so
  binding only against the facts skips the comparison on exactly the lanes that
  hold a recording and lets a stale pose through; the row that served the pose is
  what refuses it (`camera_transform_mismatch` at 3.2 m on the U2 lane
  [MEASURED]).  A delivery row declares its camera's name and no optics, so two
  documents are bound there: the shot entry (`shots`) names the camera and the
  lens, and the document `SHOTS.json:evidence` names -- `view-u3/
  evidence/geometry.json` -- declares this frame's whole `view` block, one entry
  per rendered frame (`shipped_geometry`; bit-identical to the served pose on all
  202 rows [MEASURED], so the transform and the optics are compared exactly, with
  no interpolated camera path and no envelope invented here).  A lane that names
  no such document cannot bind those fields and reports them in `uncompared`
  rather than leaving them silent; a lane that names a document the host does not
  have refuses `geometry_missing`, and a `view` block that is not `resolved` binds
  nothing.  A declaration whose camera name is the key its
  record was served under does not count that name as evidence: it is a value
  compared with itself.
* projection -- the record's effective `projection_matrix` must be the matrix its
  own optics and film gate imply (`projection_mismatch`), re-derived here with
  `view-u2/view.py:98-122`.  A matrix edited on its own moved a landmark by 100 px
  in Carbon's control while the ledger still reported the lens metadata
  [MEASURED]; the matrix now has to agree with the optics, and it is part of the
  binding digest.
* eye mount -- when a declaration carries `eyes[side].bone` and
  `world_from_bone[that bone]`, the eye POV must be that matrix composed with
  `EYE_FROM_CAMERA` (`eye_mount_mismatch`).
* near/far -- the facts carry no clip planes (CTX_RV_inputs3d.md:293), so they
  come from the pose alone and are recorded, never invented.

Two accepted view sources, and no third:

* the calibrated `view-u2/view.py`, identified by the trusted digest
  `CALIBRATED_MODULE` and accepted only together with the receipt of the
  qualified environment it ran in -- `environment={"name", "receipt", "sha256",
  "module_sha256", "driver", "scene"}`.  `view.ran` says `calibrated_module` and
  `view.source["qualified"]` is true only when *both* hold.  Its `capture(scene,
  frame, cameras, **options)` API (`view-u2/view.py:245`) is bridged to the
  adapter's `load(lane_root)` source surface here, and every byte the bridge
  consumes -- module, driver, scene -- is pinned.  A missing or unverifiable
  receipt refuses `environment_unqualified`/`environment_mismatch`; an import
  failure refuses `view_module_unavailable` with the literal reason.  There is
  exactly one opening call, so a failed import cannot select a substitute, and
  the live result is AUSENTE: no qualified-environment receipt exists yet.
* an explicitly identified, digest-bound recording of that module's output --
  `review/inputs/recorded_view.py`, recognised by digest.  The recording must
  name its producer: either the lane's `SHOTS.json:projection_api`, the recorded
  authority the U3 lane ships (CTX_RV_inputs3d.md:145), or
  `recording={"producer": path_or_name, "sha256": hex, "records": {name: hex}}`.
  The producer's own bytes must be present and must *be* the accepted module
  (`recording_producer_mismatch` otherwise), so a stand-in file containing
  `# owned stand-in` no longer verifies.  `records` pins the recording bytes the
  caller consumed and refuses a recording changed after its digest was declared
  (`recording_mismatch`).

Anything else refuses.  A module that is neither the supplied module, the shipped
recording reader, nor an explicitly declared fixture is `view_module_untrusted`;
a copy of `review/inputs/recorded_view.py` with one trailing newline is exactly
that, and no fixture is ever reported as qualified.  Synthetic providers are
opened with `fixture=True` and a declared identity
(`calibrated={"name": ..., "sha256": ...}`): they report `view.ran == "fixture"`
and `qualified` false.

AUSENTE, no inventar: `view-u2` and `view-u3` ship no `facts/`, so a lane with a
recording and no facts is opened as the identified recording-only lane: `facts[n]`
and `facts.rest` are None, `facts.mask` reads the delivery mattes, and the shot
still projects through the recorded gate, bound to the row that served it.  The
declarations carry neither clip planes nor an eye-panel raster, so those
comparisons are reported as absent rather than guessed.  Nothing here writes: the
lane, the facts and `review/inputs` are read-only inputs, and every byte read is
pinned.
"""
from dataclasses import dataclass
from hashlib import sha256
import importlib.util
import inspect
import json
import os
from pathlib import Path
import re
import sys

import numpy as np

from review.inputs import adapter, recorded_view

#: The lane file that names the module whose output the records are.
SHOTS_FILE = "SHOTS.json"
MAX_DECLARATION_BYTES = 4 << 20
MAX_MODULE_BYTES = 16 << 20
MAX_RECEIPT_BYTES = 1 << 20
#: A recording is a whole lane's rows: the U2 snapshots are 4.3 MB [MEASURED].
MAX_RECORD_BYTES = 64 << 20
MAX_SCENE_BYTES = 256 << 20

#: Millimetres of lens, millimetres of sensor and sensor shift are exact in both
#: records; the tolerances only absorb JSON float round-trip.
LENS_TOL_MM = 1e-6
SENSOR_TOL_MM = 1e-6
SHIFT_TOL = 1e-9
#: Metres of camera translation and unit-scale rotation entries.
TRANSFORM_TOL = adapter.MATRIX_TOL
#: Metres of eye POV displacement against the bone the facts declare.
EYE_MOUNT_TOL = 1e-5
#: Unit-scale entries of the projection matrix: the recorded optics reproduce it.
#: `mathutils.Matrix` stores float32, so a recorded matrix carries that rounding
#: (the U3 delivery rows differ from the exact re-derivation by 1.0e-07 [MEASURED]);
#: the tolerance absorbs the serialization, not a different calibration.
PROJECTION_TOL = 1e-6
PROJECTION_RTOL = 1e-6
#: Ratio of pixels, so an anamorphic gate is compared exactly.
ASPECT_TOL = 1e-9

#: The supplied calibrated module: `view-u2/view.py`, named as the recording's
#: authority by `view-u3/SHOTS.json:projection_api` (CTX_RV_inputs3d.md:145) and
#: digested on this host [MEASURED].  Only these bytes may run the calibrated
#: path, and only with the receipt of the environment they ran in.
CALIBRATED_MODULE = {
    "name": "view-u2/view.py",
    "sha256": "5d3bd9664eafd35f28aef802c3d3fb85623fb49aa809b263fe4908e529000a40",
}
#: The capture API of the supplied module (view-u2/view.py:245 [CITED]).
CAPTURE_PARAMETERS = ("scene", "frame", "cameras")
CAPTURE_OPTIONS = ("eye", "oblique", "hero_raster", "study_raster")

#: Camera->eye-bone mount, verbatim from `view-u2/view.py:16-23` [CITED]; the
#: 7 mm nodal offset is [TARGET], not a measured mount (VIEW.md:36).
EYE_FROM_CAMERA = ((1.0, 0.0, 0.0, 0.0),
                   (0.0, 0.0, -1.0, 0.007),
                   (0.0, 1.0, 0.0, 0.0),
                   (0.0, 0.0, 0.0, 1.0))
#: Eye side and the bone each POV is mounted on, per `view-u2/view.py:218`.
EYE_BONES = {"eye_right": "VIEW | Right ocular", "eye_left": "VIEW | Left ocular"}
EYE_SIDES = {"eye_right": "Right", "eye_left": "Left"}

#: The four source states `view.ran` can report.
RAN_CALIBRATED = "calibrated_module"
RAN_RECORDED = "recorded_output"
RAN_FIXTURE = "fixture"
RAN_ABSENT = "absent"

#: What declared the camera a pose was bound to: the lane's own facts, the row
#: that encloses the record, the supplied module's capture row, or `SHOTS.json`.
AUTHORITY_FACTS = "facts"
AUTHORITY_ROW = "snapshot_row"
AUTHORITY_CAPTURE = "capture_row"
AUTHORITY_SHOTS = "shots"
AUTHORITY_GEOMETRY = "shipped_geometry"

#: What one `SHOTS.json` shot entry declares: a camera and a lens.  The per-frame
#: `view` block is in the document `SHOTS.json:evidence` names
#: (`view-u3/evidence/geometry.json`), so these are the fields that stay
#: uncompared when a delivery lane ships no such document -- and `start_/end_
#: world_from_camera` are the ends of a moving camera path, never this frame's pose.
SHOT_ONLY_FIELDS = ("world_from_camera", "sensor_mm", "sensor_fit", "shift_xy")

#: The two recorded layouts `review.inputs.recorded_view` reads, by their files.
SNAPSHOT_LAYOUT = "snapshots"
DELIVERY_LAYOUT = "delivery"

LEDGER_KEYS = ("frame", "role", "camera", "gate", "optics", "projection",
               "transform", "facts", "source")

_HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")


def _refuse(code, reason):
    raise adapter.InputRefused(code, reason)


def _digest(data):
    return sha256(data).hexdigest()


def _hex64(value):
    """A sha256 hex digest, or None."""
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    return text if _HEX64.match(text) else None


def _canonical(document):
    """The repository's canonical digest text [CITED: contracts/pins.py:28-30]."""
    text = json.dumps(document, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)
    return (text + "\n").encode("utf-8")


def _read(path, pins, limit):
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


def _json(data, code, where):
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        _refuse(code, f"{where} is not UTF-8 JSON: {exc}")
    if not isinstance(document, dict):
        _refuse(code, f"{where} is not a JSON object")
    return document


def _frame(n):
    if isinstance(n, bool) or not isinstance(n, int):
        raise TypeError(f"frame index must be an int, not {type(n).__name__}")
    if n < 1:
        raise ValueError(f"frame index is one-based, got {n}")
    return n


def _vector(value, length, code, where):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        _refuse(code, f"{where} is not {length} numbers")
    if array.size != length or not np.isfinite(array).all():
        _refuse(code, f"{where} is not {length} finite numbers")
    return array


def _number(value, code, where):
    try:
        number = float(value)
    except (TypeError, ValueError):
        _refuse(code, f"{where} is not a number")
    if not np.isfinite(number):
        _refuse(code, f"{where} is not finite")
    return number


def _matrix(value, code, where):
    try:
        array = np.asarray(value, dtype=float).reshape(4, 4)
    except (TypeError, ValueError):
        _refuse(code, f"{where} is not sixteen numbers")
    if not np.isfinite(array).all():
        _refuse(code, f"{where} is not finite")
    return array


def _orthonormal(matrix):
    """The rigid part of a bone matrix: Blender's NLA matrix may carry scale."""
    rotation = np.asarray(matrix[:3, :3], dtype=float)
    basis, upper = np.linalg.qr(rotation)
    basis = basis * np.where(np.diag(upper) < 0.0, -1.0, 1.0)
    rigid = np.eye(4, dtype=float)
    rigid[:3, :3] = basis
    rigid[:3, 3] = np.asarray(matrix[:3, 3], dtype=float)
    return rigid


def _xyz(matrix):
    return tuple(round(float(value), 6) for value in matrix[:3, 3])


def _shipped_reader_digest():
    return _digest(Path(recorded_view.__file__).resolve().read_bytes())


def _named_frame(name):
    return len(name) == 9 and name.endswith(".json") and name[:4].isdigit()


def _resolve(name, lane):
    """A declared path: absolute, or relative to the lane, its parent or the cwd."""
    candidate = Path(os.fspath(name)).expanduser()
    if candidate.is_absolute():
        return candidate.resolve() if candidate.is_file() else None
    for root in (Path(lane), Path(lane).parent, Path.cwd()):
        path = root / candidate
        if path.is_file():
            return path.resolve()
    return None


def _check_record_frame(n, record, where="the record"):
    """A frame declaration must be *this* frame; an absent one comes from its row."""
    if "frame" not in record:
        return
    declared = record["frame"]
    if isinstance(declared, bool) or not isinstance(declared, int) or declared < 1:
        _refuse("frame_mismatch",
                f"{where} served for frame {n} declares frame {declared!r}: a declaration is "
                "a positive integer")
    if declared != n:
        _refuse("frame_mismatch", f"{where} served for frame {n} declares frame {declared}")


def _expected_projection(optics, raster, where):
    """The projection matrix the recorded optics and film gate imply.

    Re-derives `Optics.projection` of the supplied module (view-u2/view.py:98-122)
    from the serialized record only, so the pose cannot project through a
    calibration its own ledger does not name.
    """
    try:
        lens = _number(optics["lens_mm"], "optics_incomplete", f"{where}.optics.lens_mm")
        sensor_width = _number(optics["sensor_width_mm"], "optics_incomplete",
                               f"{where}.optics.sensor_width_mm")
        sensor_height = _number(optics["sensor_height_mm"], "optics_incomplete",
                                f"{where}.optics.sensor_height_mm")
        shift_x = _number(optics["shift_x"], "optics_incomplete", f"{where}.optics.shift_x")
        shift_y = _number(optics["shift_y"], "optics_incomplete", f"{where}.optics.shift_y")
        near = _number(optics["near_m"], "optics_incomplete", f"{where}.optics.near_m")
        far = _number(optics["far_m"], "optics_incomplete", f"{where}.optics.far_m")
        fit = optics["sensor_fit"]
    except KeyError as exc:
        _refuse("optics_incomplete",
                f"{where}.optics has no {exc.args[0]!r}: the record's projection cannot be "
                "bound to its optics")
    if not isinstance(fit, str) or fit.strip().upper() not in ("AUTO", "HORIZONTAL", "VERTICAL"):
        _refuse("optics_incomplete", f"{where}.optics.sensor_fit is {fit!r}")
    if min(lens, sensor_width, sensor_height) <= 0.0 or not 0.0 < near < far:
        _refuse("optics_incomplete", f"{where}.optics is not a positive perspective intrinsic")
    width, height = raster.width, raster.height
    aspect = raster.pixel_aspect_y / raster.pixel_aspect_x
    resolved = fit.strip().upper()
    if resolved == "AUTO":
        resolved = "HORIZONTAL" if width >= aspect * height else "VERTICAL"
    sensor = sensor_height if fit.strip().upper() == "VERTICAL" else sensor_width
    view_fac = width if resolved == "HORIZONTAL" else aspect * height
    scale = lens * view_fac / sensor
    projection = np.zeros((4, 4), dtype=float)
    projection[0][0] = 2.0 * scale / width
    projection[0][2] = 2.0 * shift_x * view_fac / width
    projection[1][1] = 2.0 * scale / (aspect * height)
    projection[1][2] = 2.0 * shift_y * view_fac / (aspect * height)
    projection[2][2] = -(far + near) / (far - near)
    projection[2][3] = -2.0 * far * near / (far - near)
    projection[3][2] = -1.0
    return projection


def identity(module_sha256, *, fixture=False, calibrated=None, name=None):
    """Which accepted module identity a *measured* digest is.

    `module_sha256` must be the sha256 of the bytes at the module being opened:
    `load_inputs` measures it from the file it is about to use, so a caller cannot
    promote a stand-in by declaring a different digest.  `None` asks only which
    identity a *recording's producer* must have, and answers with the supplied
    module.  A synthetic provider is admitted only with `fixture=True`, and then
    never reports `trusted`.
    """
    if fixture:
        declared = calibrated
        if declared is None:
            if module_sha256 is None:
                _refuse("fixture_identity_invalid",
                        "a fixture recording must name the identity its producer stands for: "
                        "pass calibrated={'name': 'view-u2/view.py', 'sha256': ...}")
            declared = {"name": name or "fixture/view.py", "sha256": module_sha256}
        if not isinstance(declared, dict):
            _refuse("fixture_identity_invalid", "calibrated must be {'name': ..., 'sha256': ...}")
        declared_name = declared.get("name")
        declared_digest = _hex64(declared.get("sha256"))
        if not isinstance(declared_name, str) or not declared_name.strip():
            _refuse("fixture_identity_invalid", "calibrated['name'] must be a non-empty name")
        if declared_digest is None:
            _refuse("fixture_identity_invalid", "calibrated['sha256'] must be a 64-character hex digest")
        if module_sha256 is not None and _hex64(module_sha256) is None:
            _refuse("view_module_unbound", "the module digest is not a sha256 hex digest")
        return {"name": declared_name.strip(), "sha256": declared_digest,
                "module_sha256": _hex64(module_sha256), "trusted": False, "fixture": True,
                "kind": RAN_FIXTURE}
    if module_sha256 is None:
        return {"name": CALIBRATED_MODULE["name"], "sha256": CALIBRATED_MODULE["sha256"],
                "module_sha256": None, "trusted": True, "fixture": False, "kind": RAN_CALIBRATED}
    if _hex64(module_sha256) is None:
        _refuse("view_module_unbound",
                f"{module_sha256!r} is not a sha256 hex digest: the reader would not be named")
    if module_sha256 != CALIBRATED_MODULE["sha256"]:
        _refuse("view_module_untrusted",
                f"the module is {module_sha256}, and the accepted calibrated module is "
                f"{CALIBRATED_MODULE['name']} at {CALIBRATED_MODULE['sha256']}: a reader that "
                "is neither that module nor an explicitly declared fixture cannot produce "
                "this lane's calibration")
    return {"name": CALIBRATED_MODULE["name"], "sha256": module_sha256,
            "module_sha256": module_sha256, "trusted": True, "fixture": False,
            "kind": RAN_CALIBRATED}


def _drivers(entry):
    if entry is None:
        return None
    if not isinstance(entry, dict):
        _refuse("environment_invalid", "environment['driver'] must be {'module': ..., 'callable': ...}")
    module = entry.get("module")
    callable_name = entry.get("callable", "open_capture")
    if not isinstance(module, str) or not module.strip():
        _refuse("environment_invalid", "environment['driver']['module'] must be a path or name")
    if not isinstance(callable_name, str) or not callable_name.strip():
        _refuse("environment_invalid", "environment['driver']['callable'] must be a name")
    return {"module": module.strip(), "callable": callable_name.strip()}


def _scene(entry):
    if entry is None:
        return None
    if not isinstance(entry, str) or not entry.strip():
        _refuse("environment_invalid", "environment['scene'] must be a path to the scene bytes")
    return entry.strip()


def qualified_environment(environment, module_sha256, pins=None, *, require_receipt=True):
    """The qualified-environment evidence of a module at `module_sha256`.

    The record is only evidence when it names a receipt whose bytes are the
    declared digest *and* whose `module_sha256` is the module at hand.  A record
    that names only the driver and the scene is accepted for a declared fixture
    (`require_receipt=False`) and never verifies; for the supplied module it is
    not evidence at all, so it refuses `environment_unqualified`.
    """
    if environment is None:
        _refuse("environment_unqualified",
                "no qualified-environment evidence: the supplied module is accepted only with "
                "the receipt of the environment it ran in, and no such receipt exists today")
    if not isinstance(environment, dict):
        _refuse("environment_invalid",
                "environment must name the interpreter, its receipt digest, the module digest "
                "and the capture driver: {'name', 'receipt', 'sha256', 'module_sha256', "
                "'driver', 'scene'}")
    name = environment.get("name")
    if not isinstance(name, str) or not name.strip():
        _refuse("environment_invalid", "environment['name'] must name the qualified interpreter")
    driver = _drivers(environment.get("driver"))
    scene = _scene(environment.get("scene"))
    receipt = environment.get("receipt")
    declared = environment.get("sha256")
    module_digest = environment.get("module_sha256")
    record = {"name": name.strip(), "driver": driver, "scene": scene,
              "receipt": None, "sha256": None, "module_sha256": None, "verified": False}
    if receipt is None and declared is None and module_digest is None:
        if require_receipt:
            _refuse("environment_unqualified",
                    f"the environment names {name.strip()!r} and no receipt: the supplied "
                    "module is accepted only with the receipt of the environment it ran in, "
                    "and a record of the driver alone does not qualify it")
        return record
    if not isinstance(receipt, str) or not receipt.strip():
        _refuse("environment_invalid",
                "environment['receipt'] must be the path of the qualified-environment receipt")
    receipt_digest = _hex64(declared)
    if receipt_digest is None:
        _refuse("environment_invalid",
                "environment['sha256'] must be the 64-character sha256 of the receipt bytes")
    module_digest = _hex64(module_digest)
    if module_digest is None:
        _refuse("environment_invalid",
                "environment['module_sha256'] must be the digest of the module it qualified")
    if module_digest != module_sha256:
        _refuse("environment_mismatch",
                f"the receipt qualifies module {module_digest}, not {module_sha256}: the "
                "environment is evidence about another module")
    path = _resolve(receipt, Path.cwd())
    if path is None:
        _refuse("environment_mismatch",
                f"the qualified-environment receipt {receipt!r} is not on this host")
    data = _read(path, {} if pins is None else pins, MAX_RECEIPT_BYTES)
    actual = _digest(data)
    if actual != receipt_digest:
        _refuse("environment_mismatch",
                f"{path} is {actual}, the evidence says {receipt_digest}: the environment "
                "receipt changed after its digest was declared")
    record.update({"receipt": str(path), "sha256": actual, "module_sha256": module_digest,
                   "verified": True})
    return record


def _caller_declaration(recording):
    if recording is None:
        return None
    if not isinstance(recording, dict):
        _refuse("recording_invalid",
                "recording must be {'producer': path or name, 'sha256': hex, 'records': {...}}")
    name = recording.get("producer")
    if not isinstance(name, str) or not name.strip():
        _refuse("recording_invalid", "recording['producer'] must be a non-empty path or name")
    expected = recording.get("sha256")
    if expected is not None and _hex64(expected) is None:
        _refuse("recording_invalid",
                "recording['sha256'] must be the 64-character hex digest of the producer")
    return {"declared_by": "caller", "name": name.strip(),
            "sha256": None if expected is None else _hex64(expected)}


def _lane_declaration(lane, pins):
    path = Path(lane) / SHOTS_FILE
    if not path.is_file():
        return None
    document = _json(_read(path, pins, MAX_DECLARATION_BYTES), "shots_invalid", path)
    name = document.get("projection_api")
    if not isinstance(name, str) or not name.strip():
        return None
    return {"declared_by": f"lane:{SHOTS_FILE}:projection_api", "name": name.strip(),
            "sha256": None}


def _bind_producer(facts, recording, identity_record):
    """Identify the module whose output the recording holds, and verify its bytes."""
    caller = _caller_declaration(recording)
    lane = _lane_declaration(facts.lane, facts.pins)
    if caller is not None and lane is not None and caller["name"] != lane["name"]:
        _refuse("recording_conflict",
                f"the caller names {caller['name']!r} as the recording's producer and "
                f"{SHOTS_FILE}:projection_api names {lane['name']!r}: one recording, one producer")
    chosen = caller if caller is not None else lane
    if chosen is None:
        _refuse("recording_unidentified",
                f"{Path(recorded_view.__file__).name} reads a recording whose producer nothing "
                "names: pass recording={'producer': 'view-u2/view.py'} or a lane "
                f"{SHOTS_FILE} with projection_api")
    path = _resolve(chosen["name"], facts.lane)
    if path is None:
        _refuse("recording_unidentified",
                f"the recording names {chosen['name']!r} as its producer and no such file is on "
                "this host: a recording without its producer's bytes is unidentified")
    data = _read(path, facts.pins, MAX_MODULE_BYTES)
    digest = _digest(data)
    if chosen["sha256"] is not None and digest != chosen["sha256"]:
        _refuse("recording_producer_mismatch",
                f"{path} is {digest}, the declaration says {chosen['sha256']}: the recording is "
                "not the output of those bytes")
    if digest != identity_record["sha256"]:
        _refuse("recording_producer_mismatch",
                f"{path} is {digest}, which is not {identity_record['name']} at "
                f"{identity_record['sha256']}: the recording is not that module's output")
    return {"declared_by": chosen["declared_by"], "name": chosen["name"],
            "path": str(path), "sha256": digest, "verified": True}


def _check_records(facts, recording):
    """The recording bytes the caller consumed must still be the declared ones."""
    declared = (recording or {}).get("records")
    if declared is None:
        return []
    if not isinstance(declared, dict) or not declared:
        _refuse("recording_invalid", "recording['records'] must map a path or name to its sha256")
    checked = []
    for name, expected in declared.items():
        if not isinstance(name, str) or not name.strip():
            _refuse("recording_invalid", "recording['records'] names must be paths")
        wanted = _hex64(expected)
        if wanted is None:
            _refuse("recording_invalid",
                    f"recording['records'][{name!r}] must be a 64-character hex digest")
        path = _resolve(name, facts.lane)
        if path is None:
            _refuse("recording_unidentified",
                    f"recording['records'][{name!r}] is not on this host: the recording cannot be "
                    "bound to the bytes that were declared")
        data = _read(path, facts.pins, MAX_RECORD_BYTES)
        actual = _digest(data)
        if actual != wanted:
            _refuse("recording_mismatch",
                    f"{path} is {actual} now, the declaration says {wanted}: the recording "
                    "changed after its digest was declared")
        checked.append(str(path))
    return checked


def _import_module(path, digest):
    """Import one `--view` module by path, keeping its literal import failure."""
    name = f"_rea_calibration_view_{digest[:12]}"
    if name in sys.modules:
        return sys.modules[name]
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
                f"{Path(path).name} cannot be imported without its environment: {exc}")
    except Exception as exc:
        sys.modules.pop(name, None)
        _refuse("view_module_invalid", f"{Path(path).name} failed at import: {exc}")
    return module


def _capture_entry(module, path):
    """The supplied `capture(scene, frame, cameras, **options)` call, signature checked."""
    capture = getattr(module, "capture", None)
    if not callable(capture):
        _refuse("view_module_invalid",
                f"{Path(path).name} defines neither load(lane_root) nor capture(scene, frame, "
                "cameras, ...): it exposes no pose source")
    try:
        signature = inspect.signature(capture)
    except (TypeError, ValueError):
        _refuse("capture_signature_mismatch",
                f"{Path(path).name}.capture has no inspectable signature")
    positional = [parameter for parameter in signature.parameters.values()
                  if parameter.kind in (parameter.POSITIONAL_ONLY,
                                        parameter.POSITIONAL_OR_KEYWORD)]
    if [parameter.name for parameter in positional[:3]] != list(CAPTURE_PARAMETERS):
        _refuse("capture_signature_mismatch",
                f"{Path(path).name}.capture is ({', '.join(signature.parameters)}), not "
                f"({', '.join(CAPTURE_PARAMETERS)}, **options)")
    for option in CAPTURE_OPTIONS:
        parameter = signature.parameters.get(option)
        if parameter is None or parameter.kind not in (parameter.KEYWORD_ONLY,
                                                       parameter.POSITIONAL_OR_KEYWORD):
            _refuse("capture_signature_mismatch",
                    f"{Path(path).name}.capture does not accept {option!r}: the supplied API "
                    f"takes {CAPTURE_OPTIONS}")
    return capture


def _normalise_record(value):
    """One capture view: a serialized record, a pose object, or an unresolved marker."""
    if hasattr(value, "to_record") and callable(getattr(value, "to_record")):
        try:
            value = value.to_record()
        except Exception as exc:
            _refuse("view_record_invalid", f"a captured pose could not serialize itself: {exc}")
    if isinstance(value, dict):
        return dict(value)
    status = getattr(value, "status", None)
    if isinstance(status, str):
        return {"status": status, "reason": getattr(value, "reason", None)}
    return None


@dataclass(frozen=True)
class Declaration:
    """One declaration of a frame's camera: where it sits and what it says.

    `camera` is the `facts.camera` key set, `eyes` and `bones` what
    `scene_adapter.capture` writes beside it.  `label` names the document in
    field paths and `code` is the refusal code a malformed field carries.
    `served` says the declaration's camera name is the key the record was served
    under, so comparing it with the record would compare a value with itself;
    `unchecked` names the fields this document cannot speak to at all.
    """

    authority: str
    where: str
    label: str
    code: str
    camera: object = None
    eyes: object = None
    bones: object = None
    served: bool = False
    unchecked: tuple = ()


def _unique(values):
    """The compared fields, in comparison order and without repeats."""
    ordered = []
    for value in values:
        if value not in ordered:
            ordered.append(value)
    return ordered


class CalibratedSource:
    """The supplied `capture(...)` API (`view-u2/view.py:245`) as an adapter source.

    `capture` returns ``(row, views)``: `row["views"]`` holds the serialized
    records and `views` the pose objects.  Nothing here re-derives a pose -- the
    rows are the module's own output -- and the driver that supplies the scene and
    the cameras lives in the qualified environment, never in this module.
    """

    def __init__(self, capture, lane, scene, driver):
        self.lane = Path(lane)
        self.pins = {}
        self._capture = capture
        self._scene = scene
        self._driver = driver
        self._state = None
        self._rows = {}

    def __call__(self, frame, which="shot"):
        records, declared = self._row(frame)
        if which == "shot":
            name = _shot_name(records, _declared_name(declared))
        else:
            name = _eye_name(records, "right" if which == "eye_right" else "left")
        if name is None:
            return None
        record = records.get(name)
        return None if record is None else dict(record, camera=name)

    def declared(self, frame):
        """The row the module captured: the camera, eyes and bones it declares."""
        return self._row(frame)[1]

    def _opened(self):
        if self._state is None:
            try:
                state = self._driver(self._scene, str(self.lane))
            except adapter.InputRefused:
                raise
            except Exception as exc:
                _refuse("view_source_invalid",
                        f"the capture driver could not open {self.lane}: {exc}")
            if not isinstance(state, dict) or "scene" not in state or "cameras" not in state:
                _refuse("view_source_invalid",
                        "the capture driver returned no {'scene', 'cameras'} mapping")
            self._state = state
        return self._state

    def _row(self, frame):
        if frame not in self._rows:
            state = self._opened()
            named = {"scene": state["scene"], "frame": frame, "cameras": state["cameras"]}
            for option in CAPTURE_OPTIONS:
                if state.get(option) is not None:
                    named[option] = state[option]
            try:
                result = self._capture(**named)
            except adapter.InputRefused:
                raise
            except Exception as exc:
                _refuse("view_source_invalid", f"capture raised on frame {frame}: {exc}")
            self._rows[frame] = self._records(result, frame)
        return self._rows[frame]

    @staticmethod
    def _records(result, frame):
        if not isinstance(result, (tuple, list)) or len(result) != 2:
            _refuse("view_record_invalid", "capture(...) did not return (row, views)")
        row, views = result
        if not isinstance(row, dict):
            _refuse("view_record_invalid", "capture(...) returned a row that is not an object")
        _check_record_frame(frame, row, "the capture row")
        camera = row.get("camera")
        source = row.get("views")
        if not isinstance(source, dict):
            source = views if isinstance(views, dict) else {}
        records = {}
        for name, value in source.items():
            if not isinstance(name, str):
                continue
            record = _normalise_record(value)
            if record is not None:
                records[name] = record
        if not records:
            _refuse("view_record_invalid", f"capture(...) returned no views for frame {frame}")
        declared = Declaration(AUTHORITY_CAPTURE, "the capture camera block",
                               f"capture row [{frame}]", "view_record_invalid", camera,
                               row.get("eyes"), row.get("world_from_bone"))
        return records, declared


def _absent_binding(which):
    """The report of a role that nothing declared: the same keys, all empty."""
    return {"present": False, ("camera" if which == "shot" else "eye"): None,
            "authority": [], "checked": [], "uncompared": []}


def _declared_name(declared):
    """The camera name a declaration carries, when it carries one."""
    camera = declared.camera if isinstance(declared, Declaration) else declared
    if isinstance(camera, dict):
        name = camera.get("object")
        return name if isinstance(name, str) else None
    return camera if isinstance(camera, str) else None


class _Rows:
    """The lane's own rows: the camera, eyes and bones each frame declares.

    `review.inputs.recorded_view` reads the *record*; the row that carries it
    declares the frame's camera itself, with `facts.camera`'s key set, plus the
    eyes and the bone matrices (CTX_RV_inputs3d.md:292).  Neither view lane ships
    `facts/`, so on the lanes that hold a recording this row is the only
    declaration of the pose there is, and reading it is what makes the transform,
    the optics and the eye mount checkable there.
    """

    def __init__(self, lane, pins):
        self._root = Path(lane)
        self._pins = pins
        self._layout = None
        self._rows = None

    @property
    def layout(self):
        if self._layout is None:
            if (self._root / recorded_view.SNAPSHOTS).is_file():
                self._layout = SNAPSHOT_LAYOUT
            elif any((self._root / recorded_view.DELIVERY).glob("*.json")):
                self._layout = DELIVERY_LAYOUT
            else:
                self._layout = ""
        return self._layout

    def declared(self, n):
        """The snapshot row of frame `n`, or None when the lane holds none."""
        if self.layout != SNAPSHOT_LAYOUT:
            return None
        row = self._index().get(n)
        if row is None:
            return None
        views = row.get("views")
        camera = row.get("camera")
        name = camera.get("object") if isinstance(camera, dict) else None
        return Declaration(AUTHORITY_ROW, "the row camera block",
                           f"{recorded_view.SNAPSHOTS}[{n}]", "view_record_invalid", camera,
                           row.get("eyes"), row.get("world_from_bone"),
                           served=isinstance(views, dict) and name in views)

    def delivery_frame(self, n):
        """The frame a delivery row declares, or None where the lane has no row."""
        if self.layout != DELIVERY_LAYOUT:
            return None
        path = self._root / recorded_view.DELIVERY / f"{n:04d}.json"
        if not path.is_file():
            return None
        try:
            document = json.loads(_read(path, self._pins, MAX_RECORD_BYTES).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None
        return document.get("frame") if isinstance(document, dict) else None

    def _index(self):
        if self._rows is None:
            self._rows = {}
            path = self._root / recorded_view.SNAPSHOTS
            if path.is_file():
                try:
                    text = _read(path, self._pins, MAX_RECORD_BYTES).decode("utf-8")
                except UnicodeDecodeError as exc:
                    _refuse("snapshot_invalid", f"{path} is not UTF-8 JSON lines: {exc}")
                for line in text.splitlines():
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(row, dict):
                        continue
                    frame = row.get("frame")
                    if isinstance(frame, bool) or not isinstance(frame, int) or frame < 1:
                        continue
                    self._rows.setdefault(frame, row)
        return self._rows


class _Shots:
    """`SHOTS.json`: the shot table, and the geometry document it names.

    A delivery row carries the pose and the camera's name but no optics of its
    own to compare with, so the lane declares them twice over.  The shot that
    covers the frame names the camera and the lens it was shot with
    (`face/SHOTS.json:23` `frames`/`focal_mm`, `view-u3/SHOTS.json:2`
    `frame_range_inclusive`/`lens_mm`), and the document `SHOTS.json:evidence`
    names -- `view-u3/evidence/geometry.json` -- holds this frame's whole `view`
    block, one entry per rendered frame, which is where the served transform and
    optics are compared.  A lane that names no such document declares neither, and
    `SHOT_ONLY_FIELDS` stays uncompared.
    """

    def __init__(self, lane, pins):
        self._root = Path(lane)
        self._pins = pins
        self._prepared = False
        self._shots = []
        self._frames = {}
        self._evidence = None

    def declared(self, n, covered=()):
        """The shot that covers frame `n`: its camera name and its lens.

        `covered` names the fields another declaration of the same frame already
        carries, so `uncompared` reports only what nothing here declared.
        """
        self._prepare()
        for start, end, shot in self._shots:
            if start <= n <= end:
                camera = shot.get("camera")
                lens = shot.get("lens_mm", shot.get("focal_mm"))
                block = {}
                if isinstance(camera, str) and camera.strip():
                    block["object"] = camera
                if _is_number(lens):
                    block["lens_mm"] = float(lens)
                if not block:
                    return None
                unchecked = tuple(field for field in SHOT_ONLY_FIELDS
                                  if field not in covered)
                return Declaration(AUTHORITY_SHOTS, "SHOTS.json", "SHOTS.json shots[]",
                                   "shots_invalid", block, unchecked=unchecked)
        return None

    def geometry(self, n):
        """The `view` block the lane's geometry document declares for frame `n`."""
        self._prepare()
        view = self._frames.get(n)
        if view is None or view.get("status") != "resolved":
            return None
        camera = _view_camera(view)
        if not camera:
            return None
        return Declaration(AUTHORITY_GEOMETRY, "the shipped geometry",
                           f"{self._evidence} frames[{n}].view", "geometry_invalid", camera)

    def _prepare(self):
        if self._prepared:
            return
        self._prepared = True
        path = self._root / SHOTS_FILE
        if not path.is_file():
            return
        document = _json(_read(path, self._pins, MAX_DECLARATION_BYTES),
                         "shots_invalid", path)
        for shot in document.get("shots") or ():
            if not isinstance(shot, dict):
                continue
            span = shot.get("frames", shot.get("frame_range_inclusive"))
            if (not isinstance(span, (list, tuple)) or len(span) != 2
                    or not all(isinstance(edge, int) and not isinstance(edge, bool)
                               for edge in span)):
                continue
            self._shots.append((span[0], span[1], shot))
        name = document.get("evidence")
        if not isinstance(name, str) or not name.strip():
            return
        evidence_path = _resolve(name.strip(), self._root)
        if evidence_path is None:
            _refuse("geometry_missing",
                    f"{SHOTS_FILE} names {name.strip()!r} as the lane's geometry document and no "
                    "such file is on this host: the per-frame view it declares cannot be bound")
        evidence = _json(_read(evidence_path, self._pins, MAX_RECORD_BYTES),
                         "geometry_invalid", evidence_path)
        self._evidence = name.strip()
        for entry in evidence.get("frames") or ():
            if not isinstance(entry, dict):
                continue
            frame = entry.get("frame")
            view = entry.get("view")
            if isinstance(frame, bool) or not isinstance(frame, int) or frame < 1:
                continue
            if not isinstance(view, dict):
                continue
            self._frames.setdefault(frame, view)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _covered_fields(declaration):
    """The fields a declaration actually carries, in the ledger's own vocabulary.

    `uncompared` is a per-field claim, so it must follow the fields the document
    carries and not merely the presence of the document: a geometry block that
    omits `shift_xy` leaves that comparison unmade and must say so.
    """
    camera = _camera_block(declaration) if declaration is not None else None
    if not camera:
        return ()
    carried = (("camera_name", camera.get("object")),
               ("world_from_camera", camera.get("world_from_camera")),
               ("lens_mm", camera.get("lens_mm")),
               ("sensor_mm", camera.get("sensor_mm")),
               ("sensor_fit", camera.get("sensor_fit")),
               ("shift_xy", camera.get("shift_xy")))
    return tuple(field for field, value in carried if value is not None)


def _view_camera(view):
    """The `facts.camera` key set a shipped geometry `view` block implies."""
    camera = {}
    transform = view.get("world_from_camera")
    if transform is not None:
        camera["world_from_camera"] = transform
    optics = view.get("optics")
    if isinstance(optics, dict):
        if _is_number(optics.get("lens_mm")):
            camera["lens_mm"] = float(optics["lens_mm"])
        fit = optics.get("sensor_fit")
        if isinstance(fit, str):
            camera["sensor_fit"] = fit
        sensor = [optics.get("sensor_width_mm"), optics.get("sensor_height_mm")]
        if all(_is_number(value) for value in sensor):
            camera["sensor_mm"] = sensor
        shift = [optics.get("shift_x"), optics.get("shift_y")]
        if all(_is_number(value) for value in shift):
            camera["shift_xy"] = shift
    return camera


def _shot_name(records, camera):
    if isinstance(camera, str) and camera in records:
        return camera
    if "shot" in records:
        return "shot"
    candidates = [name for name in records
                  if "eye" not in name.lower()
                  and "oblique" not in name.lower()
                  and "study" not in name.lower()]
    return candidates[0] if len(candidates) == 1 else None


def _eye_name(records, side):
    for name in records:
        lowered = name.lower()
        if "eye" in lowered and side in lowered:
            return name
    return None


def _gate_record(raster, source):
    return {"width": raster.width, "height": raster.height,
            "pixel_aspect_x": raster.pixel_aspect_x,
            "pixel_aspect_y": raster.pixel_aspect_y,
            "crop": None if raster.crop is None else list(raster.crop),
            "window": list(raster.window), "source": source}


def _ledger_digest(ledger):
    return _digest(_canonical({key: ledger[key] for key in LEDGER_KEYS}))


@dataclass(frozen=True)
class Gate:
    """The media gate a caller measured: extent and crop, an aspect only if declared."""

    width: int
    height: int
    crop: tuple | None = None
    aspect: tuple | None = None

    @property
    def window(self):
        return tuple(self.crop) if self.crop else (0, 0, self.width, self.height)


def _gate_request(value, n, where):
    if value is None:
        return None
    if isinstance(value, adapter.Raster):
        return Gate(value.width, value.height, value.crop, None)
    aspect = None
    if isinstance(value, dict):
        extent = (value.get("width"), value.get("height"), value.get("crop"))
        if "pixel_aspect_x" in value or "pixel_aspect_y" in value:
            aspect = (value.get("pixel_aspect_x"), value.get("pixel_aspect_y"))
    elif isinstance(value, (tuple, list)):
        if len(value) == 3:
            extent = tuple(value)
        elif len(value) == 5:
            extent, aspect = tuple(value[:3]), (value[3], value[4])
        else:
            _refuse("raster_invalid",
                    f"{where}[{n}] is not (film_width, film_height, crop), nor that plus "
                    "(pixel_aspect_x, pixel_aspect_y)")
    else:
        _refuse("raster_invalid", f"{where}[{n}] is not (film_width, film_height, crop)")
    width, height, crop = extent
    gate = adapter.Raster.build({"width": width, "height": height, "crop": crop},
                                "raster_invalid", f"{where}[{n}]")
    if aspect is not None:
        try:
            pair = tuple(float(entry) for entry in aspect)
        except (TypeError, ValueError):
            _refuse("raster_invalid", f"{where}[{n}] pixel aspect is not two numbers")
        if len(pair) != 2 or not np.isfinite(pair).all() or min(pair) <= 0.0:
            _refuse("raster_invalid", f"{where}[{n}] pixel aspect is not two positive numbers")
        aspect = pair
    return Gate(gate.width, gate.height, gate.crop, aspect)


class Binding:
    """`view(n, which)` over one lane whose facts, gate, pose and reader agree."""

    def __init__(self, facts, view, source, rasters=None):
        if not isinstance(facts, adapter.Facts):
            _refuse("adapter_surface_changed",
                    f"binding needs review.inputs.adapter.Facts, got {type(facts).__name__}")
        self.facts = facts
        self.pins = facts.pins
        self.source = dict(source)
        self._rasters = rasters
        self._book, self._source = _parts(view)
        self._rows = _Rows(self.facts.lane, self.pins)
        self._shots = _Shots(self.facts.lane, self.pins)
        self._bound = {}
        self._check_lane_root()

    def __call__(self, n, which="shot"):
        n = _frame(n)
        if which not in adapter.VIEW_ROLES:
            raise ValueError(f"view role must be one of {adapter.VIEW_ROLES}, got {which!r}")
        return self._resolve(n, which)[0]

    def bound(self, n, which="shot"):
        """The binding ledger of one role: what was compared and its digest."""
        n = _frame(n)
        if which not in adapter.VIEW_ROLES:
            raise ValueError(f"view role must be one of {adapter.VIEW_ROLES}, got {which!r}")
        return dict(self._resolve(n, which)[1])

    @property
    def ran(self):
        return self.source["kind"]

    @property
    def lane(self):
        return self.facts.lane

    def preflight(self, rasters):
        """Bind every frame the caller's media asserts, before any consumer runs."""
        self._rasters = rasters
        if rasters is None:
            return self
        try:
            frames = sorted(rasters)
        except TypeError:
            _refuse("raster_invalid",
                    "rasters must map a frame number to (film_width, film_height, crop)")
        for n in frames:
            if isinstance(n, bool) or not isinstance(n, int) or n < 1:
                _refuse("raster_invalid", f"rasters[{n!r}] is not a one-based frame")
            self.bound(n, "shot")
        return self

    def _check_lane_root(self):
        lane = getattr(self._source, "lane", None)
        if lane is None:
            return
        try:
            other = Path(os.fspath(lane)).resolve()
        except TypeError:
            return
        if other != Path(self.facts.lane).resolve():
            _refuse("lane_mismatch",
                    f"the pose source opened {other} while the facts are "
                    f"{self.facts.lane}: one review, one lane")

    def _source_record(self):
        identity = self.source.get("identity") or {}
        producer = self.source.get("producer") or {}
        evidence = self.source.get("environment") or {}
        return {"kind": self.source["kind"],
                "module": self.source.get("module"),
                "module_sha256": self.source.get("sha256"),
                "identity": {"name": identity.get("name"), "sha256": identity.get("sha256"),
                             "trusted": bool(identity.get("trusted")),
                             "fixture": bool(identity.get("fixture"))},
                "environment": None if not evidence else {
                    "name": evidence.get("name"), "receipt": evidence.get("receipt"),
                    "sha256": evidence.get("sha256"),
                    "verified": bool(evidence.get("verified"))},
                "qualified": bool(self.source.get("qualified")),
                "api": self.source.get("api"),
                "scene": self.source.get("scene"),
                "driver": self.source.get("driver"),
                "producer": {"name": producer.get("name"), "sha256": producer.get("sha256"),
                             "verified": bool(producer.get("verified"))} if producer else None,
                "records": list(self.source.get("records") or [])}

    def _requested(self, n):
        if self._rasters is None:
            return None
        try:
            value = self._rasters[n]
        except (KeyError, IndexError, TypeError):
            return None
        return _gate_request(value, n, "rasters")

    def _read(self, n, which):
        """(record, gate, gate_source); gate is None while a record is unresolved."""
        if which == "shot":
            self._check_delivery_frame(n)
            record = self._book.shot_record(n)
            if record is None:
                return None, None, None
            if not isinstance(record, dict):
                _refuse("view_record_invalid", f"shot frame {n} is not an object")
            _check_record_frame(n, record, "the shot record")
            if record.get("status") != "resolved":
                return record, None, None
            recorded = adapter.Raster.build(record.get("raster"), "view_record_invalid",
                                            f"shot frame {n}")
            requested = self._requested(n)
            source = "recorded" if requested is None else "caller"
            return record, self._bind_gate(n, requested, recorded), source
        if self._source is None:
            return None, None, None
        record = self._source(n, which)
        self._book.flush()
        if record is None:
            return None, None, None
        if not isinstance(record, dict):
            _refuse("view_record_invalid", f"{which} frame {n} is not an object")
        _check_record_frame(n, record, f"the {which} record")
        if record.get("status") != "resolved":
            return record, None, None
        gate = adapter.Raster.build(record.get("raster"), "view_record_invalid",
                                    f"{which} frame {n}")
        return record, gate, "recorded"

    def _bind_gate(self, n, requested, recorded):
        """The caller's media gate must be the gate the pose declares, crop and aspect."""
        if requested is None:
            return recorded
        if (requested.width, requested.height) != (recorded.width, recorded.height):
            _refuse("raster_mismatch",
                    f"rasters[{n}] is {requested.width}x{requested.height} but the recorded gate "
                    f"is {recorded.width}x{recorded.height}: the media and the pose are not "
                    "one lane")
        if tuple(requested.window) != tuple(recorded.window):
            _refuse("crop_mismatch",
                    f"rasters[{n}] crop {list(requested.window)} but the recorded gate declares "
                    f"{list(recorded.window)}: a shifted crop moves every pixel by the "
                    "crop origin")
        if requested.aspect is not None:
            pair = (recorded.pixel_aspect_x, recorded.pixel_aspect_y)
            if (abs(requested.aspect[0] - pair[0]) > ASPECT_TOL
                    or abs(requested.aspect[1] - pair[1]) > ASPECT_TOL):
                _refuse("pixel_aspect_mismatch",
                        f"rasters[{n}] declares pixel aspect {list(requested.aspect)} but the "
                        f"recorded gate declares {list(pair)}: the record owns the pixel aspect "
                        "the projection was built with")
        return adapter.Raster(recorded.width, recorded.height, recorded.pixel_aspect_x,
                              recorded.pixel_aspect_y, recorded.crop)

    def _resolve(self, n, which):
        key = (n, which)
        if key in self._bound:
            return self._bound[key]
        record, gate, gate_source = self._read(n, which)
        if record is None:
            entry = (None, self._ledger(n, which, available=False, reason="absent"))
        elif gate is None:
            entry = (None, self._ledger(n, which, available=False, reason="unresolved",
                                        camera=record.get("camera")))
        else:
            pose = adapter.View.from_record(record, raster=gate, where=f"{which} frame {n}")
            facts_binding = self._bind_declared(n, which, pose)
            projection = self._bind_projection(n, which, pose)
            entry = (pose, self._ledger(n, which, available=True, reason=None, pose=pose,
                                        projection=projection, gate=gate,
                                        gate_source=gate_source, camera=pose.camera,
                                        facts_binding=facts_binding))
        self._bound[key] = entry
        return entry

    def _bind_projection(self, n, which, pose):
        """The pose must project through the matrix its own optics and gate imply."""
        expected = _expected_projection(pose.optics, pose.raster, f"{which} frame {n}")
        if not np.allclose(expected, pose.projection_matrix, rtol=PROJECTION_RTOL,
                           atol=PROJECTION_TOL):
            worst = float(np.max(np.abs(expected - pose.projection_matrix)))
            _refuse("projection_mismatch",
                    f"{which} frame {n}: the effective projection matrix differs from the one "
                    f"the recorded optics and film gate imply by {worst:g}: the pose projects "
                    "through a calibration its ledger does not name")
        return pose.projection_matrix.reshape(-1).tolist()

    def _ledger(self, n, which, *, available, reason, pose=None, projection=None, gate=None,
                gate_source=None, camera=None, facts_binding=None):
        ledger = {
            "frame": n,
            "role": which,
            "available": bool(available),
            "reason": reason,
            "lane": str(self.facts.lane),
            "camera": camera,
            "gate": None if gate is None else _gate_record(gate, gate_source),
            "optics": None if pose is None else dict(pose.optics),
            "projection": projection,
            "transform": None if pose is None else pose.world_from_camera.reshape(-1).tolist(),
            "facts": facts_binding or _absent_binding(which),
            "source": self._source_record(),
        }
        ledger["digest"] = _ledger_digest(ledger)
        return ledger

    def _declared_cameras(self, n, which):
        """Every declaration of this frame's camera, the row and the lane first.

        The facts come first, so a lane that ships them keeps refusing on them,
        and the row that served the pose follows: on the lanes that hold a
        recording there are no facts and the row is the only declaration there is.
        """
        declared = []
        document = self.facts[n]
        if isinstance(document, dict):
            declared.append(Declaration(AUTHORITY_FACTS, "the facts camera block",
                                        f"facts[{n}]", "facts_invalid",
                                        document.get("camera"), document.get("eyes"),
                                        document.get("world_from_bone")))
        row = self._enclosing(n)
        if row is not None:
            declared.append(row)
        if which == "shot" and self._delivery_rows():
            geometry = self._shots.geometry(n)
            shots = self._shots.declared(n, covered=_covered_fields(geometry))
            if shots is not None:
                declared.append(shots)
            if geometry is not None:
                declared.append(geometry)
        return declared

    def _delivery_rows(self):
        """Whether the pose came from the delivery layout the shot table describes."""
        return (self.source["kind"] == RAN_RECORDED
                and self._rows.layout == DELIVERY_LAYOUT)

    def _enclosing(self, n):
        """The row the pose came out of, when this source can surface it."""
        if self.source["kind"] == RAN_RECORDED:
            return self._rows.declared(n)
        reader = getattr(self._source, "declared", None)
        return reader(n) if callable(reader) else None

    def _bind_declared(self, n, which, pose):
        """Compare the pose with every declaration of the frame's camera."""
        declared = self._declared_cameras(n, which)
        if which == "shot":
            checked = []
            authority = []
            uncompared = []
            camera = None
            for declaration in declared:
                fields, name = _bind_camera(n, declaration, pose)
                if fields:
                    checked.extend(fields)
                    authority.append(declaration.authority)
                    camera = name if name is not None else camera
                    uncompared.extend(declaration.unchecked)
            binding = {"present": bool(declared), "camera": camera,
                       "authority": authority, "checked": _unique(checked),
                       "uncompared": _unique(uncompared)}
            return binding
        side = EYE_SIDES[which]
        checked = []
        authority = []
        uncompared = []
        bone = None
        for declaration in declared:
            fields, mounted = _bind_mount(n, which, declaration, side, pose)
            if fields:
                checked.extend(fields)
                authority.append(declaration.authority)
                bone = mounted if mounted is not None else bone
            eyes = declaration.eyes
            if bone is None and isinstance(eyes, dict):
                entry = eyes.get(side)
                if isinstance(entry, dict) and isinstance(entry.get("bone"), str):
                    bone = entry["bone"]
        return {"present": bool(declared), "eye": side, "bone": bone,
                "authority": authority, "checked": _unique(checked),
                "uncompared": _unique(uncompared)}

    def _check_delivery_frame(self, n):
        """A delivery row that contradicts its own frame is refused, not dropped.

        `review/inputs/recorded_view.py:168` drops the row and answers None, which
        the ledger would report as an absent frame: the row is a consumed input
        contradicting itself, so it refuses here instead.
        """
        declared = self._rows.delivery_frame(n)
        if declared is None:
            return
        if isinstance(declared, bool) or not isinstance(declared, int) or declared != n:
            _refuse("frame_mismatch",
                    f"{recorded_view.DELIVERY.as_posix()}/{n:04d}.json declares frame "
                    f"{declared!r}: a row that contradicts its own frame is not frame {n}")


def _camera_block(declaration):
    """A declaration's camera: an object, a bare name, or nothing to compare."""
    camera = declaration.camera
    if isinstance(camera, str):
        return {"object": camera} if camera.strip() else None
    return camera if isinstance(camera, dict) else None


def _bind_camera(n, declaration, pose):
    """One declared camera: its name, its transform and its optics, field by field."""
    camera = _camera_block(declaration)
    if camera is None:
        return [], None
    name = camera.get("object")
    checked = []
    if (isinstance(name, str) and isinstance(pose.camera, str)
            and not declaration.served):
        if name.strip() != pose.camera.strip():
            _refuse("camera_mismatch",
                    f"frame {n} {declaration.where} names the camera {name!r} but the recorded "
                    f"pose is {pose.camera!r}: the workspace mixes two lanes")
        checked.append("camera_name")
    transform = camera.get("world_from_camera")
    if transform is not None:
        matrix = _matrix(transform, declaration.code,
                         f"{declaration.label}.camera.world_from_camera")
        if not np.allclose(matrix, pose.world_from_camera, atol=TRANSFORM_TOL):
            _refuse("camera_transform_mismatch",
                    f"frame {n} {declaration.where} put the camera at {_xyz(matrix)} but the "
                    f"recorded pose puts it at {_xyz(pose.world_from_camera)}: not one "
                    "calibration")
        checked.append("world_from_camera")
    checked.extend(_bind_optics(n, declaration, pose.optics))
    return checked, (name if isinstance(name, str) else None)


def _bind_mount(n, which, declaration, side, pose):
    """One declared eye: its bone composed with `EYE_FROM_CAMERA` is the eye POV."""
    eyes = declaration.eyes
    entry = eyes.get(side) if isinstance(eyes, dict) else None
    if not isinstance(entry, dict):
        return [], None
    bone = entry.get("bone")
    bones = declaration.bones
    matrix = (bones.get(bone)
              if isinstance(bones, dict) and isinstance(bone, str) else None)
    if matrix is None:
        return [], None
    expected = (_orthonormal(_matrix(matrix, declaration.code,
                                     f"{declaration.label}.world_from_bone[{bone!r}]"))
                @ np.asarray(EYE_FROM_CAMERA, dtype=float))
    if not np.allclose(expected, pose.world_from_camera, atol=EYE_MOUNT_TOL):
        offset = float(np.linalg.norm(expected[:3, 3] - pose.world_from_camera[:3, 3]))
        _refuse("eye_mount_mismatch",
                f"frame {n} {which} POV sits {offset * 1000.0:.3f} mm from {bone!r} composed "
                f"with the 7 mm mount: the eye camera is not the bone {declaration.where} "
                "declares")
    return ["world_from_bone", "eye_mount"], bone


def _bind_optics(n, declaration, optics):
    """The declared optics must be the recorded pose's optics, field by field."""
    camera = _camera_block(declaration)
    if camera is None:
        return []
    checked = []
    name = camera.get("object")
    lens = camera.get("lens_mm")
    if lens is not None:
        declared_lens = _number(lens, declaration.code,
                                f"{declaration.label}.camera.lens_mm")
        if "lens_mm" not in optics:
            _refuse("optics_mismatch",
                    f"frame {n} {declaration.where} declares lens {declared_lens:g} mm under "
                    f"{name!r} and the recorded pose declares none")
        recorded_lens = _number(optics["lens_mm"], "view_record_invalid",
                                f"frame {n} optics.lens_mm")
        if abs(declared_lens - recorded_lens) > LENS_TOL_MM:
            _refuse("optics_mismatch",
                    f"frame {n} {declaration.where} declares lens {declared_lens:g} mm under "
                    f"{name!r} but the recorded pose used {recorded_lens:g} mm: same camera "
                    "name, two calibrations")
        checked.append("lens_mm")
    sensor = camera.get("sensor_mm")
    if sensor is not None:
        pair = _vector(sensor, 2, declaration.code, f"{declaration.label}.camera.sensor_mm")
        for field, declared_value in zip(("sensor_width_mm", "sensor_height_mm"), pair):
            if field not in optics:
                _refuse("optics_mismatch",
                        f"frame {n} {declaration.where} declares {field[:-3]} "
                        f"{declared_value:g} mm and the recorded pose declares none")
            recorded_value = _number(optics[field], "view_record_invalid",
                                     f"frame {n} optics.{field}")
            if abs(declared_value - recorded_value) > SENSOR_TOL_MM:
                _refuse("optics_mismatch",
                        f"frame {n} {declaration.where} declares {field} {declared_value:g} mm "
                        f"under {name!r} but the recorded pose used {recorded_value:g} mm")
            checked.append(field)
    fit = camera.get("sensor_fit")
    if isinstance(fit, str):
        if not isinstance(optics.get("sensor_fit"), str):
            _refuse("optics_mismatch",
                    f"frame {n} {declaration.where} declares sensor_fit {fit!r} under {name!r} "
                    "and the recorded pose declares none")
        if fit.strip().upper() != optics["sensor_fit"].strip().upper():
            _refuse("optics_mismatch",
                    f"frame {n} {declaration.where} declares sensor_fit {fit!r} under {name!r} "
                    f"but the recorded pose used {optics['sensor_fit']!r}")
        checked.append("sensor_fit")
    shift = camera.get("shift_xy")
    if shift is not None:
        pair = _vector(shift, 2, declaration.code, f"{declaration.label}.camera.shift_xy")
        for field, declared_value in zip(("shift_x", "shift_y"), pair):
            if field not in optics:
                _refuse("optics_mismatch",
                        f"frame {n} {declaration.where} declares {field} {declared_value:g} and "
                        "the recorded pose declares none")
            recorded_value = _number(optics[field], "view_record_invalid",
                                     f"frame {n} optics.{field}")
            if abs(declared_value - recorded_value) > SHIFT_TOL:
                _refuse("optics_mismatch",
                        f"frame {n} {declaration.where} declares {field} {declared_value:g} "
                        f"under {name!r} but the recorded pose used {recorded_value:g}")
            checked.append(field)
    return checked


def _parts(view):
    """The adapter's book and source; the frozen `Views` object is the contract."""
    if not isinstance(view, adapter.Views):
        _refuse("adapter_surface_changed",
                f"binding needs review.inputs.adapter.Views, got {type(view).__name__}: "
                "the accepted adapter was replaced")
    return view._book, view._source


def _attach(views, source, facts):
    """Hand the bridged source to the adapter's own book and accessor."""
    book, _ = _parts(views)
    if not isinstance(book, adapter.RasterBook) or not hasattr(book, "_source"):
        _refuse("adapter_surface_changed",
                "binding needs review.inputs.adapter.RasterBook to carry one view source")
    book._source = source
    facts.pins.update(source.pins)
    return adapter.Views(book, source, facts)


def _absent_source():
    return {"kind": RAN_ABSENT, "module": None, "sha256": None, "identity": None,
            "environment": None, "qualified": False, "api": None, "producer": None,
            "records": []}


def _recorded_source(facts, plan, recording):
    identity_record = plan["identity"]
    resolved = str(Path(plan["path"]).resolve())
    if facts.pins.get(resolved) != plan["digest"]:
        _refuse("view_module_changed",
                f"{resolved} changed between the digest that identified it and the bytes the "
                "adapter read: one review, one reader")
    producer = _bind_producer(facts, recording, identity_record)
    records = _check_records(facts, recording)
    return {"kind": RAN_RECORDED, "module": resolved, "sha256": plan["digest"],
            "identity": identity_record, "environment": None, "qualified": False,
            "api": "load", "producer": producer, "records": records}


def _calibrated_source(facts, plan):
    identity_record = plan["identity"]
    resolved = str(Path(plan["path"]).resolve())
    if facts.pins.get(resolved) != plan["digest"]:
        _refuse("view_module_changed",
                f"{resolved} changed between the digest that identified it and the bytes that "
                "were opened: one review, one reader")
    evidence = plan["environment"]
    qualified = bool(identity_record["trusted"] and evidence is not None
                     and evidence.get("verified"))
    return {"kind": identity_record["kind"], "module": resolved, "sha256": plan["digest"],
            "identity": identity_record, "environment": evidence, "qualified": qualified,
            "api": plan["api"], "producer": None, "records": []}


def _bridge(facts, plan, source):
    """Open the qualified environment's driver and scene, and bridge `capture`."""
    evidence = plan["environment"] or {}
    driver_entry = evidence.get("driver")
    scene_name = evidence.get("scene")
    if not driver_entry or not scene_name:
        _refuse("environment_unqualified",
                "the calibrated path needs the qualified environment's capture driver and scene "
                "bytes, and the evidence names neither")
    driver_path = _resolve(driver_entry["module"], facts.lane)
    if driver_path is None:
        _refuse("environment_unqualified",
                f"the capture driver {driver_entry['module']!r} is not on this host")
    driver_bytes = _read(driver_path, facts.pins, MAX_MODULE_BYTES)
    driver_digest = _digest(driver_bytes)
    module = _import_module(driver_path, driver_digest)
    opener = getattr(module, driver_entry["callable"], None)
    if not callable(opener):
        _refuse("environment_unqualified",
                f"{driver_path} has no {driver_entry['callable']!r} the environment names")
    scene_path = _resolve(scene_name, facts.lane)
    if scene_path is None:
        _refuse("environment_unqualified",
                f"the scene {scene_name!r} the environment names is not on this host")
    scene = _read(scene_path, facts.pins, MAX_SCENE_BYTES)
    source["scene"] = {"path": str(scene_path), "sha256": _digest(scene)}
    source["driver"] = {"path": str(driver_path), "sha256": driver_digest}
    return CalibratedSource(plan["capture"], facts.lane, scene, opener)


def _view_api(module):
    return "load" if callable(getattr(module, "load", None)) else "capture"


def _plan(view_path, fixture, calibrated, environment, pins):
    """Which accepted source `view_path` is, by digest, with its evidence."""
    if view_path is None:
        return {"kind": RAN_ABSENT, "path": None, "adapter_path": None, "module": None,
                "capture": None, "api": None, "digest": None, "identity": None,
                "environment": None}
    path = Path(os.fspath(view_path)).expanduser()
    data = _read(path, pins, MAX_MODULE_BYTES)
    digest = _digest(data)
    if digest == _shipped_reader_digest():
        return {"kind": RAN_RECORDED, "path": str(path), "adapter_path": str(path),
                "module": None, "capture": None, "api": "load", "digest": digest,
                "identity": identity(None, fixture=fixture, calibrated=calibrated),
                "environment": None}
    identity_record = identity(digest, fixture=fixture, calibrated=calibrated,
                               name=path.name)
    if fixture:
        module = _import_module(path, digest)
        if environment is None:
            evidence = None
        else:
            evidence = qualified_environment(environment, digest, pins,
                                             require_receipt=False)
    else:
        evidence = qualified_environment(environment, digest, pins)
        module = _import_module(path, digest)
    api = _view_api(module)
    capture = None
    if api == "capture":
        capture = _capture_entry(module, path)
        if evidence is None:
            _refuse("environment_unqualified",
                    "the calibrated path needs the qualified environment's capture driver and "
                    "scene bytes, and no environment evidence was supplied")
    return {"kind": identity_record["kind"], "path": str(path),
            "adapter_path": str(path) if api == "load" else None, "module": module,
            "capture": capture, "api": api, "digest": digest,
            "identity": identity_record, "environment": evidence}


def _recording_only_lane(facts_dir):
    """A lane that ships a recording and no facts, or None for the adapter's own lanes."""
    if facts_dir is None:
        return None
    try:
        root = Path(os.fspath(facts_dir)).expanduser()
    except TypeError:
        return None
    if not root.is_dir():
        return None
    if (root / adapter.FACTS_FILE).is_dir():
        return None
    if any(entry.is_file() and _named_frame(entry.name) for entry in root.iterdir()):
        return None
    if (root / recorded_view.SNAPSHOTS).is_file() or (root / recorded_view.DELIVERY).is_dir():
        return (root.resolve(), root / adapter.FACTS_FILE)
    return None


def _open_lane(facts_dir, view_path, rasters, passes, fixture):
    """The adapter's own composition, or the identified recording-only lane."""
    roots = _recording_only_lane(facts_dir)
    if roots is None:
        return adapter.load_inputs(facts_dir, view_path, rasters, passes=passes, fixture=fixture)
    lane_root, facts_root = roots
    if passes is not None:
        _refuse("facts_missing",
                f"{lane_root} is a recording-only lane and ships no facts to place a fixture "
                "pass on")
    opener = getattr(adapter, "_open_view_source", None)
    if not (callable(opener) and hasattr(adapter, "RasterBook") and hasattr(adapter, "Facts")
            and hasattr(adapter, "Views")):
        _refuse("adapter_surface_changed",
                "binding needs review.inputs.adapter's Facts, RasterBook, Views and its one "
                "view-source opener")
    pins = {}
    source = opener(lane_root, view_path, pins)
    book = adapter.RasterBook(rasters, source, pins)
    facts = adapter.Facts(lane_root, facts_root, pins, book, passes=None, fixture=fixture)
    return facts, adapter.Views(book, source, facts)


def load_inputs(facts_dir, view_path, rasters=None, *, passes=None, fixture=False,
                recording=None, environment=None, calibrated=None):
    """Open one lane and bind it.  Returns ``(facts, view)``; see the module docstring.

    `rasters` maps a frame to ``(film_width, film_height, crop)`` as the media
    decoder measured it, optionally followed by an explicit
    ``(pixel_aspect_x, pixel_aspect_y)`` constraint; every such frame is bound
    before this returns.  `recording` identifies a recorded-output `--view`:
    ``{"producer": path_or_name, "sha256": hex, "records": {name: hex}}``.
    `environment` is the qualified-environment evidence a calibrated `--view`
    needs.  `calibrated` declares the identity a fixture stands for.

    There is exactly one call into the adapter, so an import failure raises
    `view_module_unavailable` and never selects the recorded reader instead.
    """
    pins = {}
    plan = _plan(view_path, fixture, calibrated, environment, pins)
    facts, views = _open_lane(facts_dir, plan["adapter_path"], rasters, passes, fixture)
    facts.pins.update(pins)
    if plan["kind"] == RAN_ABSENT:
        source = _absent_source()
    elif plan["kind"] == RAN_RECORDED:
        source = _recorded_source(facts, plan, recording)
    else:
        source = _calibrated_source(facts, plan)
        if plan["api"] == "capture":
            views = _attach(views, _bridge(facts, plan, source), facts)
    return facts, Binding(facts, views, source, rasters).preflight(rasters)
