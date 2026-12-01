# SPDX-License-Identifier: AGPL-3.0-only
"""Recorded-mode admission: an independent pin admits a recording, a declaration does not.

`review.calibration.binding` binds one lane to the pose that serves it and opens
two view sources: the calibrated `view-u2/view.py` in its qualified environment,
and a digest-bound recording of that module's output.  What a recording cannot do
is authenticate itself.  The lane's `SHOTS.json:projection_api` and a caller's
`recording={'producer': ...}` are *declarations*; Carbon's fix round refuted the
assumption that either one authenticates the served pose -- a row recorded at
frame 200 was served as frame 1 with no refusal [MEASURED, fix-pre review of
RV_CALIBRATED_INPUT_BINDING_BRB].  This module splits that admission out:

    facts, view = load_inputs(facts_dir, view_path, rasters, witness=path)

A recording is admitted only through an **independent pin**: a witness document
that names the lane, the reader, the producer's bytes, the recording files it
covers and the canonical pose of every frame and role it vouches for, each by
sha256.  The witness is a separate artifact from the lane; nothing in the lane
can produce or amend it, and no declared producer, digest or pin in the lane is
trusted on its own.

What the witness pins, per pose (`pose_document` below):

* `frame` and `role` -- `shot`, `eye_right` or `eye_left`;
* `transform` -- `world_from_camera`, the camera pose the projection is relative to;
* `view_matrix` -- its inverse, the matrix `project`/`ray` actually multiply by, which
  the adapter only holds to an affine tolerance, so a pose can move inside that
  tolerance without changing `transform`;
* `projection` -- the *effective* projection matrix, the one `project`/`ray` use;
* `optics` -- every optic the record carries (`lens_mm`, `sensor_*_mm`,
  `sensor_fit`, `shift_x`/`shift_y`, `near_m`, `far_m`);
* `gate` -- `width`, `height`, `pixel_aspect_x`, `pixel_aspect_y` and the
  half-open `crop`, i.e. the film gate and the pixel aspect the projection was
  built with.

The witness pins the producer as the supplied `view-u2/view.py` bytes: its
`producer.sha256` must be `CALIBRATED_MODULE['sha256']` on any lane that is not an
owned fixture, and the producer file on disk must hash to exactly that.  The
declared producer is demoted to corroboration: it can only agree or refuse, and
never substitutes the pin.  A lane `SHOTS.json` or a caller `recording` that
resolves to *another file* refuses (`producer_disagreement`); one that spells the
pinned file differently -- relative, `./`, `..`, absolute -- simply agrees,
because identity is the resolved path and the bytes, never the spelling.  A witness that names a stand-in digest refuses as
`witness_producer_foreign`.

What refuses, and why each refusal is not a formality:

* `witness_absent` -- a recorded lane with no independent pin.  Real calibration
  therefore stays **unqualified**: `view-u2` and `view-u3` ship no witness on this
  host, so nothing here can admit them, and no live gate is claimed.
* `witness_missing` / `witness_changed` / `witness_invalid` /
  `witness_not_independent` -- a witness that cannot be read, that changed after
  the caller pinned its digest, that contradicts itself, or that sits inside the
  lane it witnesses.  A lane cannot carry the pin that admits it.
* `witness_pose_mismatch` -- the served pose is not the pinned one.  This is the
  class a declaration cannot catch: a stale pose carried into another frame, a
  camera moved with its `view_matrix`, an optics swap under the *same* camera name
  with the matrix re-derived from it, a shifted crop, a changed pixel aspect.
* `witness_unwitnessed` / `witness_pose_absent` -- a pose the pin does not cover,
  or one the recording no longer serves.  Both mean the lane is not the recording
  the witness describes.
* `recording_mismatch` / `recording_unconsumed` / `recording_unpinned` -- the
  recording bytes changed after the digest was issued, the witness names a file
  this reader never read, or a file the reader did read to serve a pinned pose is
  not pinned.  `facts.pins` also holds what this gate read, so consumption is read
  from the recorded source's own pins.
* `producer_missing` / `producer_mismatch` / `producer_disagreement` -- the
  producer's bytes are not on this host, are not the witness digest, or a lane
  declaration resolves to a different file.  A `calibrated=` identity on a lane
  that is not a fixture refuses (`identity_without_fixture`), and a fixture with
  no declared identity refuses (`fixture_identity_invalid`).
* `recording_invalid` -- a caller passing record pins: the witness owns them.
* `witness_reader_mismatch` -- a witness that names another reader, even with the
  admitted reader's digest: the name is not evidence and is not published.
* `view_module_changed` -- the reader changed between the digest that identified it
  and the import the adapter performed.
* `view_module_untrusted` / `calibrated_path_outside_recorded_gate` -- this gate
  admits one reader, the shipped `review/inputs/recorded_view.py`, by digest.  The
  calibrated module is not imported here: it needs Blender's interpreter and the
  qualified-environment receipt it lacks (`review.calibration.binding` owns that
  path, and its live result is AUSENTE).

Independence is a property of the artifact, not something this module can
prove: it enforces that the witness is a separate document outside the lane, that
it agrees with the producer bytes and the recording, and that it covers every pose
served and every file read.  A writer outside the lane can still issue a witness;
who may write one is a custody question, and no such writer exists for `view-u2`
or `view-u3` today.

The served surface is the accepted one, unchanged: `facts[n]`, `facts.rest`,
`facts.mask(n, role)` and `facts.pins` are the adapter's own `Facts`; `view(n,
role)` is the accepted `calibration.Binding`, whose `project(world) ->
(pixel, depth, status)` and `ray(pixel) -> (origin, direction) | None` are the
adapter's `View`; `view.bound(n)`, `view.ran`, `view.source` and `view.pins` keep
their meanings.  `view.route` is added and records the actual route: reader,
witness, producer, the recordings admitted and the declarations that agreed.

Admission is decided at load and the served poses are that snapshot: a lane edited
afterwards is refused on the next load, not retroactively, and `view.admit()` is
idempotent so reading a matte later cannot look like a second admission.

A delivery-only lane (`.runtime/delivery/NNNN.json`, no `facts/`) is admitted the
same way: `facts[n]` and `facts.rest` are None, `facts.mask` reads the delivery
mattes, and the bound shot projects and inverse-projects the reference pixel
through the recorded gate.  Nothing here writes: the lane, the facts, the witness
and `review/inputs` are read-only inputs, and every byte read is pinned.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re

from review.calibration import binding as calibration
from review.inputs import adapter, recorded_view

#: The only witness schema this gate admits.  The required pose key set below is part
#: of v1: the suite asserts it, so a change to the format is a deliberate new id.
WITNESS_SCHEMA = "rea.recorded-witness/v1"
#: `view.route['mode']`; `view.ran` stays `recorded_output` for every consumer of
#: the accepted surface.
MODE = "recorded_witness"
#: The one admitted reader, by digest of the bytes on disk.
READER_NAME = "review/inputs/recorded_view.py"
#: A witness pins poses, files and identifiers, not media.  One canonical pose
#: entry is ~700 bytes, so the pose cap below needs most of this budget.
MAX_WITNESS_BYTES = 16 << 20
MAX_WITNESS_POSES = 8192
MAX_MODULE_BYTES = 16 << 20
MAX_DECLARATION_BYTES = 4 << 20
MAX_RECORD_BYTES = 64 << 20
#: The lane file that names the module whose output the records are.
SHOTS_FILE = "SHOTS.json"
#: Pose fields, in the canonical order `pose_document` writes.
POSE_KEYS = ("frame", "role", "camera", "gate", "optics", "projection", "transform",
             "view_matrix")
GATE_KEYS = ("width", "height", "pixel_aspect_x", "pixel_aspect_y", "crop")
#: Keys a caller may still pass to corroborate the witness producer.  Digest pins
#: of the recording are not among them: the witness owns them.
CALLER_KEYS = ("producer", "sha256")

_HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")


def _surface():
    """`review.calibration.binding` is reused; say so if it was replaced."""
    required = ("Binding", "CALIBRATED_MODULE", "RAN_RECORDED", "_open_lane")
    missing = [name for name in required if not hasattr(calibration, name)]
    if missing:
        raise adapter.InputRefused(
            "calibration_surface_changed",
            "recorded_gate reuses review.calibration.binding, which no longer exposes "
            + ", ".join(missing) + ": the accepted binder was replaced")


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


def _resolve(name, lane):
    """A declared path: absolute, or relative to the lane, its parent or the cwd."""
    if not isinstance(name, str) or not name.strip():
        return None
    candidate = Path(os.fspath(name)).expanduser()
    if candidate.is_absolute():
        return candidate.resolve() if candidate.is_file() else None
    for root in (Path(lane), Path(lane).parent, Path.cwd()):
        path = root / candidate
        if path.is_file():
            return path.resolve()
    return None


def _resolve_lane(name, lane):
    """A declared lane directory: absolute, or relative to the lane's parent or the cwd."""
    if not isinstance(name, str) or not name.strip():
        return None
    candidate = Path(os.fspath(name)).expanduser()
    if candidate.is_absolute():
        return candidate.resolve() if candidate.is_dir() else None
    for root in (Path(lane).parent, Path(lane), Path.cwd()):
        path = root / candidate
        if path.is_dir():
            return path.resolve()
    return None


def _frame(n):
    if isinstance(n, bool) or not isinstance(n, int):
        raise TypeError(f"frame index must be an int, not {type(n).__name__}")
    if n < 1:
        raise ValueError(f"frame index is one-based, got {n}")
    return n


def _number(value, code, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _refuse(code, f"{where} is not a number")
    number = float(value)
    if not math.isfinite(number):
        _refuse(code, f"{where} is not finite")
    return number


def _numbers(value, length, code, where):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        _refuse(code, f"{where} is not {length} numbers")
    return [_number(entry, code, f"{where}[{index}]") for index, entry in enumerate(value)]


def _optics_value(value, code, where):
    """An optic: one finite number, or the name of a fit.  Never a bare NaN."""
    if isinstance(value, str):
        return value
    return _number(value, code, where)


def _shipped_reader_digest():
    return _digest(Path(recorded_view.__file__).resolve().read_bytes())


def _normalise(document, where, code="witness_invalid"):
    """One pose document, cast exactly as `pose_document` casts it.

    The witness and the served pose go through this one function, so a digest can
    only agree when the numbers agree: the cast removes `640` vs `640.0` noise and
    keeps every other difference.
    """
    if not isinstance(document, dict):
        _refuse(code, f"{where} is not an object")
    missing = [key for key in POSE_KEYS if key not in document]
    if missing:
        _refuse(code, f"{where} has no {missing[0]!r}")
    frame = document["frame"]
    if isinstance(frame, bool) or not isinstance(frame, int) or frame < 1:
        _refuse(code, f"{where}.frame is not a one-based integer")
    role = document["role"]
    if role not in adapter.VIEW_ROLES:
        _refuse(code, f"{where}.role is {role!r}, not one of {adapter.VIEW_ROLES}")
    camera = document["camera"]
    if camera is not None and not isinstance(camera, str):
        _refuse(code, f"{where}.camera is neither a name nor null")
    gate = document["gate"]
    if not isinstance(gate, dict):
        _refuse(code, f"{where}.gate is not an object")
    extra = [key for key in gate if key not in GATE_KEYS]
    if extra:
        _refuse(code, f"{where}.gate carries an unknown {extra[0]!r}")
    for key in ("width", "height"):
        value = gate.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            _refuse(code, f"{where}.gate.{key} is not a positive integer")
    aspects = [_number(gate.get(key), code, f"{where}.gate.{key}")
               for key in ("pixel_aspect_x", "pixel_aspect_y")]
    if min(aspects) <= 0.0:
        _refuse(code, f"{where}.gate pixel aspect is not positive")
    crop = gate.get("crop")
    if crop is not None:
        if not isinstance(crop, (list, tuple)) or len(crop) != 4:
            _refuse(code, f"{where}.gate.crop is not four integers")
        if any(isinstance(value, bool) or not isinstance(value, int) for value in crop):
            _refuse(code, f"{where}.gate.crop is not four integers")
        x0, y0, x1, y1 = crop
        if not (0 <= x0 < x1 <= gate["width"] and 0 <= y0 < y1 <= gate["height"]):
            _refuse(code,
                    f"{where}.gate.crop {list(crop)} leaves the {gate['width']}x"
                    f"{gate['height']} gate")
        crop = [int(value) for value in crop]
    optics = document["optics"]
    if not isinstance(optics, dict) or not optics:
        _refuse(code, f"{where}.optics is not a non-empty object")
    optics = {str(key): _optics_value(value, code, f"{where}.optics.{key}")
              for key, value in optics.items()}
    projection = _numbers(document["projection"], 16, code, f"{where}.projection")
    transform = _numbers(document["transform"], 16, code, f"{where}.transform")
    view_matrix = _numbers(document["view_matrix"], 16, code, f"{where}.view_matrix")
    return {"frame": frame, "role": role, "camera": camera,
            "gate": {"width": int(gate["width"]), "height": int(gate["height"]),
                     "pixel_aspect_x": aspects[0], "pixel_aspect_y": aspects[1],
                     "crop": crop},
            "optics": optics, "projection": projection, "transform": transform,
            "view_matrix": view_matrix}


def pose_document(frame, role, pose):
    """The canonical pose one witness entry pins: lane geometry, by number."""
    gate = pose.raster
    return _normalise({
        "frame": _frame(frame),
        "role": role,
        "camera": pose.camera,
        "gate": {"width": int(gate.width), "height": int(gate.height),
                 "pixel_aspect_x": float(gate.pixel_aspect_x),
                 "pixel_aspect_y": float(gate.pixel_aspect_y),
                 "crop": None if gate.crop is None else [int(value) for value in gate.crop]},
        "optics": {str(key): value for key, value in pose.optics.items()},
        "projection": [float(value) for value in pose.projection_matrix.reshape(-1).tolist()],
        "transform": [float(value) for value in pose.world_from_camera.reshape(-1).tolist()],
        "view_matrix": [float(value) for value in pose.view_matrix.reshape(-1).tolist()],
    }, f"frame {frame} {role}", code="view_record_invalid")


def pose_digest(document):
    """The sha256 of one canonical pose document."""
    return _digest(_canonical(document))


def pinned_pose(record, frame, role, raster=None, camera=None):
    """The witness entry an independent issuer writes for one recorded pose.

    This is the issuer's entry point, not the verifier's: it reads the record the
    producer wrote and returns the canonical document plus its digest.  The
    verifier recomputes the same document from the pose it *serves*, so a record
    edited after this call cannot present the pinned digest.  `camera` names the
    camera when the record block does not: the recorded layouts name it on the
    enclosing row, and `recorded_view` attaches it to the pose it serves.
    """
    view = adapter.View.from_record(record, raster=raster,
                                   where=f"frame {frame} {role}")
    document = pose_document(frame, role, view)
    if camera is not None:
        document = _normalise(dict(document, camera=camera), f"frame {frame} {role}")
    return dict(document, sha256=pose_digest(document))


@dataclass(frozen=True)
class Witness:
    """The independent pin: reader, producer, recording files and poses."""

    path: str
    sha256: str
    schema: str
    reader: dict
    producer: dict
    recording: tuple
    poses: dict

    def entry(self, n, which):
        return self.poses.get((n, which))

    def to_record(self):
        return {"path": self.path, "sha256": self.sha256, "schema": self.schema,
                "reader": dict(self.reader), "producer": dict(self.producer),
                "recording": [dict(entry) for entry in self.recording],
                "poses": len(self.poses)}


def _witness_file(witness, lane, pins):
    """(path, digest, document) of the witness the caller supplied."""
    declared = None
    if witness is None:
        _refuse("witness_absent",
                "no independent pin was supplied: recorded mode is admitted only by a "
                "witness issued outside the lane, so this lane's calibration stays "
                "unqualified and no pose is served")
    if isinstance(witness, dict):
        unknown = [key for key in witness if key not in ("path", "sha256")]
        if unknown:
            _refuse("witness_invalid",
                    f"witness carries an unknown {unknown[0]!r}: pass a path, or "
                    "{'path': ..., 'sha256': ...} to pin the witness itself")
        name = witness.get("path")
        declared = witness.get("sha256")
        if declared is not None and _hex64(declared) is None:
            _refuse("witness_invalid",
                    "witness['sha256'] must be the 64-character digest of the witness bytes")
    elif isinstance(witness, (str, bytes, os.PathLike)):
        name = witness
    else:
        _refuse("witness_invalid", "witness must be a path or {'path', 'sha256'}")
    path = _resolve(os.fspath(name) if not isinstance(name, str) else name, lane)
    if path is not None:
        try:
            path.relative_to(Path(lane).resolve())
        except ValueError:
            pass
        else:
            _refuse("witness_not_independent",
                    f"{path} sits inside the lane it witnesses ({lane}): a lane cannot "
                    "carry the pin that admits it")
    if path is None:
        _refuse("witness_missing",
                f"the witness {name!r} is not on this host: recorded mode is admitted only "
                "by an independent pin, and this one cannot be read")
    data = _read(path, pins, MAX_WITNESS_BYTES)
    digest = _digest(data)
    if declared is not None and digest != _hex64(declared):
        _refuse("witness_changed",
                f"{path} is {digest}, the caller pinned {_hex64(declared)}: the witness "
                "changed after its digest was declared")
    return path, digest, _json(data, "witness_invalid", path)


def _witness_identity(document, path):
    schema = document.get("schema")
    if schema != WITNESS_SCHEMA:
        _refuse("witness_invalid",
                f"{path} declares schema {schema!r}, and this gate reads {WITNESS_SCHEMA!r}")
    reader = document.get("reader")
    if not isinstance(reader, dict):
        _refuse("witness_invalid", f"{path} has no reader block")
    declared = _hex64(reader.get("sha256"))
    if declared is None:
        _refuse("witness_invalid", f"{path}.reader.sha256 is not a sha256 hex digest")
    shipped = _shipped_reader_digest()
    if declared != shipped:
        _refuse("witness_reader_mismatch",
                f"{path} witnesses reader {declared}, and the shipped {READER_NAME} is "
                f"{shipped}: the pin is about another reader's output")
    name = reader.get("name")
    if name is not None and not isinstance(name, str):
        _refuse("witness_invalid", f"{path}.reader.name is not a name")
    if name is not None:
        # a declared absolute path must be the shipped file; a relative one must be
        # its tail, so "review/inputs/recorded_view.py" or "recorded_view.py" agree
        shipped = Path(recorded_view.__file__).resolve()
        declared = Path(name).expanduser()
        if declared.is_absolute():
            same = declared.is_file() and declared == shipped
        else:
            tail = str(shipped).replace(os.sep, "/")
            relative = os.fspath(name).replace(os.sep, "/")
            if relative.startswith("./"):
                relative = relative[2:]
            same = tail.endswith("/" + relative)
        if not same:
            _refuse("witness_reader_mismatch",
                    f"{path} names {name!r} as the reader and the admitted reader is "
                    f"{shipped}: the pin is about another reader's output")
    return {"name": READER_NAME,
            "sha256": _digest(Path(recorded_view.__file__).resolve().read_bytes())}


def _witness_producer(document, path, lane, pins, identity):
    block = document.get("producer")
    if not isinstance(block, dict):
        _refuse("witness_invalid", f"{path} has no producer block")
    name = block.get("path")
    declared = _hex64(block.get("sha256"))
    if declared is None:
        _refuse("witness_invalid", f"{path}.producer.sha256 is not a sha256 hex digest")
    resolved = _resolve(name, lane)
    if resolved is None:
        _refuse("producer_missing",
                f"{path} pins the producer {name!r} and no such file is on this host: the "
                "recording cannot be bound to bytes nobody can read")
    data = _read(resolved, pins, MAX_MODULE_BYTES)
    digest = _digest(data)
    if digest != declared:
        _refuse("producer_mismatch",
                f"{resolved} is {digest} and the witness pins {declared}: the producer "
                "changed after the recording was witnessed")
    if digest != identity["sha256"]:
        _refuse("witness_producer_foreign",
                f"{resolved} is {digest}, which is not {identity['name']} at "
                f"{identity['sha256']}: a recording binds to those bytes or it is not "
                "admitted here")
    return {"name": identity["name"], "path": str(resolved), "sha256": digest}


def _witness_lane(document, path, lane):
    declared = document.get("lane")
    if declared is not None and not isinstance(declared, str):
        _refuse("witness_invalid", f"{path}.lane is not a path")
    resolved = _resolve_lane(declared, lane) if declared is not None else None
    if resolved is None or resolved != Path(lane).resolve():
        _refuse("witness_lane_mismatch",
                f"{path} witnesses the lane {declared!r} and these facts are "
                f"{Path(lane).resolve()}: one lane, one witness")


def _witness_recording(document, path, lane):
    entries = document.get("recording")
    if not isinstance(entries, list) or not entries:
        _refuse("witness_invalid",
                f"{path} names no recording: a witness pins the files it covers")
    normalised = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            _refuse("witness_invalid", f"{path}.recording[{index}] is not an object")
        unknown = [key for key in entry if key not in ("path", "sha256")]
        if unknown:
            _refuse("witness_invalid",
                    f"{path}.recording[{index}] carries an unknown {unknown[0]!r}")
        name = entry.get("path")
        if not isinstance(name, str) or not name.strip():
            _refuse("witness_invalid", f"{path}.recording[{index}].path is not a path")
        declared = _hex64(entry.get("sha256"))
        if declared is None:
            _refuse("witness_invalid",
                    f"{path}.recording[{index}].sha256 is not a sha256 hex digest")
        resolved = _resolve(name, lane)
        if resolved is None:
            _refuse("recording_mismatch",
                    f"{path} pins {name!r} and no such file is on this host: the recording "
                    "changed after it was witnessed")
        try:
            size = resolved.stat().st_size
        except OSError as exc:
            _refuse("input_unreadable", f"{resolved}: {exc}")
        if size > MAX_RECORD_BYTES:
            _refuse("recording_too_large",
                    f"{resolved} is {size} bytes, over the {MAX_RECORD_BYTES} this gate "
                    "admits: a recording it cannot verify is not admitted. The delivery "
                    "reader is lazy, so nothing of such a row has been read; the snapshots "
                    "reader opens its one file with the lane, which is why the cap sits far "
                    "above the corpus (4.3 MB against 64 MiB)")
        normalised.append({"path": str(resolved), "name": name, "sha256": declared})
    return tuple(normalised)


def _witness_poses(document, path):
    entries = document.get("poses")
    if not isinstance(entries, list) or not entries:
        _refuse("witness_invalid",
                f"{path} pins no pose: a witness says which poses it vouches for")
    if len(entries) > MAX_WITNESS_POSES:
        _refuse("witness_invalid",
                f"{path} pins {len(entries)} poses, over the {MAX_WITNESS_POSES} a witness "
                "may carry")
    poses = {}
    for index, entry in enumerate(entries):
        where = f"{path}.poses[{index}]"
        if not isinstance(entry, dict):
            _refuse("witness_invalid", f"{where} is not an object")
        unknown = [key for key in entry if key not in POSE_KEYS + ("sha256",)]
        if unknown:
            _refuse("witness_invalid", f"{where} carries an unknown {unknown[0]!r}")
        declared = _hex64(entry.get("sha256"))
        if declared is None:
            _refuse("witness_invalid", f"{where}.sha256 is not a sha256 hex digest")
        pinned = _normalise({key: entry[key] for key in POSE_KEYS if key in entry}, where)
        computed = pose_digest(pinned)
        if computed != declared:
            _refuse("witness_invalid",
                    f"{where} declares {declared} and its own numbers hash to {computed}: "
                    "the witness carries a stale digest")
        key = (pinned["frame"], pinned["role"])
        if key in poses:
            _refuse("witness_invalid",
                    f"{where} pins frame {key[0]} {key[1]} twice: one pose, one pin")
        poses[key] = (_canonical(pinned), pinned)
    return poses


def _load_witness(witness, lane, pins, identity):
    path, digest, document = _witness_file(witness, lane, pins)
    reader = _witness_identity(document, path)
    producer = _witness_producer(document, path, lane, pins, identity)
    _witness_lane(document, path, lane)
    recording = _witness_recording(document, path, lane)
    poses = _witness_poses(document, path)
    return Witness(path=str(path), sha256=digest, schema=WITNESS_SCHEMA, reader=reader,
                   producer=producer, recording=recording, poses=poses)


def _lane_declaration(lane, pins):
    path = Path(lane) / SHOTS_FILE
    if not path.is_file():
        return None
    document = _json(_read(path, pins, MAX_DECLARATION_BYTES), "shots_invalid", path)
    name = document.get("projection_api")
    if not isinstance(name, str) or not name.strip():
        return None
    return {"declared_by": f"lane:{SHOTS_FILE}:projection_api", "name": name.strip()}


def _caller_declaration(recording):
    if recording is None:
        return None
    if not isinstance(recording, dict):
        _refuse("recording_invalid",
                "recording must be {'producer': path, 'sha256': hex}, or omit it: the "
                "witness owns the recording pins")
    unknown = [key for key in recording if key not in CALLER_KEYS]
    if unknown:
        _refuse("recording_invalid",
                f"recording carries {unknown[0]!r}: recorded mode admits a recording "
                "through its witness, not through caller pins")
    name = recording.get("producer")
    if not isinstance(name, str) or not name.strip():
        _refuse("recording_invalid", "recording['producer'] must be a non-empty path")
    declared = recording.get("sha256")
    if declared is not None and _hex64(declared) is None:
        _refuse("recording_invalid",
                "recording['sha256'] must be the 64-character digest of the producer")
    return {"declared_by": "caller", "name": name.strip(),
            "sha256": None if declared is None else _hex64(declared)}


def _declarations(facts, recording, witness):
    """Corroborations: each must resolve to the file the witness pinned."""
    entries = []
    for entry in (_lane_declaration(facts.lane, facts.pins), _caller_declaration(recording)):
        if entry is None:
            continue
        resolved = _resolve(entry["name"], facts.lane)
        if resolved is None:
            _refuse("producer_disagreement",
                    f"{entry['declared_by']} names {entry['name']!r} as the recording's "
                    "producer and no such file is on this host")
        declared = entry.get("sha256")
        if declared is not None:
            digest = _digest(_read(resolved, facts.pins, MAX_MODULE_BYTES))
            if digest != declared:
                _refuse("producer_mismatch",
                        f"{entry['declared_by']} pins {entry['sha256']} and {resolved} is "
                        f"{digest}")
        if str(resolved) != witness.producer["path"]:
            _refuse("producer_disagreement",
                    f"{entry['declared_by']} names {resolved} and the witness pins "
                    f"{witness.producer['path']}: one recording, one producer")
        entries.append({"declared_by": entry["declared_by"], "name": entry["name"],
                        "path": str(resolved), "sha256": witness.producer["sha256"]})
    return tuple(entries)


def _first_difference(pinned, served):
    """(field, pinned text, served text) of the first divergence, in a fixed order.

    Fields are compared as canonical bytes, the same way the decision is taken, so
    the message cannot report `pose` when a field differs nor a field when none
    does.
    """
    def differs(left, right):
        return _canonical(left) != _canonical(right)

    for key in ("frame", "role", "camera"):
        if differs(pinned[key], served[key]):
            return key, repr(pinned[key]), repr(served[key])
    for key in GATE_KEYS:
        if differs(pinned["gate"].get(key), served["gate"].get(key)):
            return (f"gate.{key}", repr(pinned["gate"].get(key)),
                    repr(served["gate"].get(key)))
    for key in sorted(set(pinned["optics"]) | set(served["optics"])):
        if differs(pinned["optics"].get(key), served["optics"].get(key)):
            return (f"optics.{key}", repr(pinned["optics"].get(key)),
                    repr(served["optics"].get(key)))
    for key in ("projection", "transform", "view_matrix"):
        if differs(pinned[key], served[key]):
            worst = max(abs(left - right) for left, right in zip(pinned[key], served[key]))
            return key, "the pinned matrix", f"a matrix {worst:g} away from it"
    return "pose", "the pinned pose", "another pose"


class RecordedWitness(calibration.Binding):
    """`view(n, which)` over one lane, admitted pose by pose against its witness.

    The accepted binder still decides everything it decided before: lane, frame
    declaration, gate extent, crop, pixel aspect, camera transform against the
    facts, optics and the effective projection re-derived from those optics.  This
    subclass adds one rule, applied to every pose it resolves and to every pose the
    witness pins: the served pose must be the pinned pose, number for number.
    """

    def __init__(self, facts, views, source, rasters, witness, declarations=()):
        super().__init__(facts, views, source, rasters)
        self._witness = witness
        self._declarations = tuple(declarations)
        self._admitted = False

    @property
    def witness(self):
        return self._witness.to_record()

    @property
    def route(self):
        """The actual route: reader, witness, producer, recordings, declarations."""
        return {
            "mode": MODE,
            "admitted": True,
            "qualified": False,
            "reason": ("a witness pins the recording, not the render: recorded mode is "
                       "never a qualified live run"),
            "lane": str(self.facts.lane),
            "reader": dict(self._witness.reader),
            "witness": self._witness.to_record(),
            "producer": dict(self._witness.producer),
            "recording": [dict(entry, consumed=True) for entry in self._witness.recording],
            "declarations": [dict(entry) for entry in self._declarations],
            "view_module": {"path": self.source.get("module"),
                            "sha256": self.source.get("sha256")},
            "identity": dict(self.source.get("identity") or {}),
        }

    def _resolve(self, n, which):
        try:
            pose, ledger = super()._resolve(n, which)
        except adapter.InputRefused:
            raise
        except (TypeError, ValueError) as exc:
            # an optic or a matrix that is not a number reaches the accepted
            # binder's canonical digest before any comparison: refuse it as the
            # invalid record it is, never as a bare interpreter error
            _refuse("view_record_invalid",
                    f"frame {n} {which}: the record cannot be read as a calibration: {exc}")
        if pose is not None:
            self._check_pose(n, which, pose)
        return pose, ledger

    def _check_pose(self, n, which, pose):
        entry = self._witness.entry(n, which)
        if entry is None:
            _refuse("witness_unwitnessed",
                    f"frame {n} {which} is not in {self._witness.path}, which pins "
                    f"{len(self._witness.poses)} poses: a pose no independent pin names is "
                    "not admitted")
        pinned_bytes, pinned = entry
        served = pose_document(n, which, pose)
        if _canonical(served) != pinned_bytes:
            field, before, after = _first_difference(pinned, served)
            _refuse("witness_pose_mismatch",
                    f"frame {n} {which}: {field} is {after} and the witness pins {before}: "
                    "the serving record is not the recording that was witnessed")

    def _check_recording(self):
        """The witness pins the reader's own bytes, all of them, unchanged since.

        `facts.pins` also holds what this gate itself read (the witness, the
        producer, `SHOTS.json`), so consumption is read from the recorded source's
        own pins.  A witness must cover every file the reader opened: the rows a
        pinned pose came from are part of the recording it admits, and a pin that
        omits one leaves that pose's file unbound.
        """
        consumed = dict(getattr(self._source, "pins", None) or {})
        pinned = {entry["path"]: entry["sha256"] for entry in self._witness.recording}
        for entry in self._witness.recording:
            path = entry["path"]
            declared = entry["sha256"]
            if path not in consumed:
                _refuse("recording_unconsumed",
                        f"{path} is pinned by {self._witness.path} and the recorded reader "
                        "never read it: the witness describes another lane's recording")
            if consumed[path] != declared:
                _refuse("recording_mismatch",
                        f"{path} is {consumed[path]} to the reader and {declared} to the "
                        "witness: the recording changed after it was witnessed")
            current = _digest(_read(path, {}, MAX_RECORD_BYTES))
            if current != declared:
                _refuse("recording_mismatch",
                        f"{path} is {current} now and {declared} in the witness: the "
                        "recording changed after it was witnessed")
        for path in sorted(consumed):
            if path not in pinned:
                _refuse("recording_unpinned",
                        f"{path} was read to serve a pinned pose and {self._witness.path} "
                        "does not pin it: a witness covers the whole recording it admits")

    def admit(self):
        """Bind every pose the witness pins, then verify the recording it names.

        Admission happens once: a consumer that reads a matte afterwards makes the
        reader open another file, and that is not a second admission.
        """
        if self._admitted:
            return self
        for key in sorted(self._witness.poses):
            if self(key[0], key[1]) is None:
                _refuse("witness_pose_absent",
                        f"frame {key[0]} {key[1]} is pinned by {self._witness.path} and the "
                        "recording no longer serves it: this is not that recording")
        self._check_recording()
        self._admitted = True
        return self


def _producer_identity(fixture, calibrated):
    """The bytes a recording's producer must have: the supplied module, or a fixture."""
    if not fixture:
        if calibrated is not None:
            _refuse("identity_without_fixture",
                    "calibrated= declares the identity a fixture stands for, and this lane "
                    f"is not a fixture: its producer must be {calibration.CALIBRATED_MODULE['name']} "
                    f"at {calibration.CALIBRATED_MODULE['sha256']}")
        pinned = calibration.CALIBRATED_MODULE
        return {"name": pinned["name"], "sha256": pinned["sha256"], "trusted": True,
                "fixture": False}
    if not isinstance(calibrated, dict):
        _refuse("fixture_identity_invalid",
                "a fixture recording must name the identity its producer stands for: pass "
                "calibrated={'name': 'view-u2/view.py', 'sha256': ...}")
    name = calibrated.get("name")
    declared = _hex64(calibrated.get("sha256"))
    if not isinstance(name, str) or not name.strip():
        _refuse("fixture_identity_invalid", "calibrated['name'] must be a non-empty name")
    if declared is None:
        _refuse("fixture_identity_invalid",
                "calibrated['sha256'] must be a 64-character hex digest")
    return {"name": name.strip(), "sha256": declared, "trusted": False, "fixture": True}


def _plan(view_path, pins):
    """Which reader `view_path` is, by digest.  There is one admitted reader."""
    if view_path is None:
        _refuse("view_module_missing",
                "no --view was given: recorded mode needs the recording reader")
    path = Path(os.fspath(view_path)).expanduser()
    if not path.is_file():
        _refuse("view_module_missing", f"{path} is not a file")
    digest = _digest(_read(path, pins, MAX_MODULE_BYTES))
    pinned = _hex64(calibration.CALIBRATED_MODULE["sha256"])
    if digest == pinned:
        _refuse("calibrated_path_outside_recorded_gate",
                f"{path} is {calibration.CALIBRATED_MODULE['name']} itself: the supplied "
                "module needs Blender's interpreter and the qualified-environment receipt "
                "that remains AUSENTE, and review.calibration.binding owns that path. This "
                "gate admits a recording of its output, witnessed independently")
    if digest != _shipped_reader_digest():
        _refuse("view_module_untrusted",
                f"{path} is {digest} and the one admitted reader is {READER_NAME} at "
                f"{_shipped_reader_digest()}: a copy or a stand-in cannot produce this "
                "lane's calibration")
    return {"path": str(path.resolve()), "adapter_path": str(path), "digest": digest}


def _reader_unchanged(plan):
    """The bytes the adapter imported must still be the bytes that were identified."""
    path = Path(plan["adapter_path"]).resolve()
    try:
        digest = _digest(path.read_bytes())
    except OSError as exc:
        _refuse("view_module_changed", f"{path} cannot be re-read after the import: {exc}")
    if digest != plan["digest"]:
        _refuse("view_module_changed",
                f"{path} is {digest} now and {plan['digest']} when it was identified: one "
                "review, one reader")


def _source(plan, identity, witness, declarations):
    return {"kind": calibration.RAN_RECORDED, "module": plan["path"],
            "sha256": plan["digest"], "identity": identity, "environment": None,
            "qualified": False, "api": "load", "scene": None, "driver": None,
            "producer": {"name": witness.producer["name"],
                         "sha256": witness.producer["sha256"], "verified": True},
            "records": [entry["path"] for entry in witness.recording],
            "declarations": [entry["declared_by"] for entry in declarations]}


def load_inputs(facts_dir, view_path, rasters=None, *, witness=None, recording=None,
                passes=None, fixture=False, calibrated=None):
    """Open one recorded lane and admit it.  Returns ``(facts, view)``.

    `rasters` maps a frame to ``(film_width, film_height, crop)`` as the media
    decoder measured it; the accepted binder also accepts an explicit
    ``(pixel_aspect_x, pixel_aspect_y)`` pair, which `review.inputs.adapter`'s
    matte path does not, and every asserted frame is bound before this returns.  `witness`
    is the independent pin: a path, or ``{'path': ..., 'sha256': ...}`` to pin the
    witness itself.  `recording` may corroborate the producer
    (``{'producer': path, 'sha256': hex}``) and cannot replace the witness.
    `fixture=True` admits an owned stand-in producer declared by `calibrated`,
    and never reports a qualified run.

    There is exactly one opening call into the adapter, so an untrusted reader
    raises `view_module_untrusted` and never selects a substitute.
    """
    _surface()
    pins = {}
    plan = _plan(view_path, pins)
    identity = _producer_identity(fixture, calibrated)
    facts, views = calibration._open_lane(facts_dir, plan["adapter_path"], rasters,
                                          passes, fixture)
    _reader_unchanged(plan)
    facts.pins.update(pins)
    witness_record = _load_witness(witness, facts.lane, facts.pins, identity)
    declarations = _declarations(facts, recording, witness_record)
    source = _source(plan, identity, witness_record, declarations)
    binding = RecordedWitness(facts, views, source, rasters, witness_record, declarations)
    binding.preflight(rasters)
    return facts, binding.admit()
