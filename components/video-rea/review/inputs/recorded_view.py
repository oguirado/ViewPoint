# SPDX-License-Identifier: AGPL-3.0-only
"""Headless reader for the lanes' recorded `to_record` poses (no Blender, no bpy).

`--view` receives this module's path and this module's `load` is the trusted
entry point::

    source = load(lane_root)
    source(frame, "shot")        -> record | None
    source(frame, "eye_right")   -> record | None
    source(frame, "eye_left")    -> record | None
    source.pins                  -> {absolute path: sha256} of every record read

A record is the `to_record` shape `view-u2/view.py:209` serializes: ``status``,
``world_from_camera``, ``view_matrix``, ``projection_matrix``, ``raster`` and
``optics`` (CTX_RV_inputs3d.md:193-197).  The numbers are read, never re-derived;
the module imports nothing from the lane and never imports ``bpy``/``mathutils``,
so it runs in the gate interpreter (CTX_RV_inputs3d.md:292).

Two recorded layouts are read from the lane root:

* ``snapshots.jsonl`` -- ``rp4.sn-view-u2.snapshot/v1`` rows with ``views``
  keyed by camera name, the eye POV and the oblique (CTX_RV_inputs3d.md:191-193,222).
  The first row accepted for a frame wins, including when its view is unresolved.
  ``shot`` selects the row's active camera. A fallback key named ``shot`` is
  reported as the camera name and causes ``camera_mismatch`` in the adapter
  when the facts declare a different name. The ocular POVs are named
  ``U2 | Right eye POV`` and ``U2 | Left eye POV``.
* ``.runtime/delivery/NNNN.json`` -- the per-frame delivery row, whose single
  ``view`` block is that frame's shot and whose top-level ``camera`` names it
  (CTX_RV_inputs3d.md:152).  Delivery rows carry no eye POV, so both eye roles
  are None there.

Unresolved records and frames without a record return None: unavailability is not
an error.  A row that is not a JSON object, or a frame key that is not a positive
integer, is skipped rather than guessed.
"""
from hashlib import sha256
import json
from pathlib import Path

SNAPSHOTS = "snapshots.jsonl"
DELIVERY = Path(".runtime", "delivery")
MAX_RECORD_BYTES = 64 << 20


class RecordedViews:
    """A callable ``(frame, which) -> record | None`` over recorded poses."""

    def __init__(self, lane_root):
        self.lane = Path(lane_root)
        self.pins = {}
        self._frames = None

    @property
    def frames(self):
        if self._frames is None:
            self._frames = frozenset(self._available())
        return self._frames

    def _available(self):
        return ()

    def __call__(self, frame, which="shot"):
        raise NotImplementedError


class _Snapshots(RecordedViews):
    def __init__(self, lane_root, path):
        super().__init__(lane_root)
        self.path = Path(path)
        data = self.path.read_bytes()
        self.pins[str(self.path.resolve())] = sha256(data).hexdigest()
        self._rows = {}
        for number, line in enumerate(data.decode("utf-8").splitlines()):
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

    def _available(self):
        return self._rows

    def __call__(self, frame, which="shot"):
        row = self._rows.get(frame)
        if row is None:
            return None
        views = row.get("views")
        if not isinstance(views, dict):
            return None
        if which == "shot":
            name = self._shot_name(row, views)
            resolved = self._resolved(views.get(name)) if name is not None else None
            return None if resolved is None else dict(resolved, camera=name)
        name = self._eye_name(views, "right" if which == "eye_right" else "left")
        if name is None:
            return None
        resolved = self._resolved(views[name])
        return None if resolved is None else dict(resolved, camera=name)

    @staticmethod
    def _resolved(record):
        if not isinstance(record, dict) or record.get("status") != "resolved":
            return None
        return record

    @staticmethod
    def _shot_name(row, views):
        camera = row.get("camera")
        name = camera.get("object") if isinstance(camera, dict) else None
        if isinstance(name, str) and name in views:
            return name
        if "shot" in views:
            return "shot"
        candidates = [key for key in views
                      if isinstance(key, str)
                      and "eye" not in key.lower()
                      and "oblique" not in key.lower()
                      and "study" not in key.lower()]
        return candidates[0] if len(candidates) == 1 else None

    @staticmethod
    def _eye_name(views, side):
        for key in views:
            if not isinstance(key, str):
                continue
            lowered = key.lower()
            if "eye" in lowered and side in lowered:
                return key
        return None


class _Deliveries(RecordedViews):
    def __init__(self, lane_root, directory):
        super().__init__(lane_root)
        self.directory = Path(directory)
        self._cache = {}

    def _available(self):
        return sorted(int(path.stem) for path in self.directory.glob("*.json")
                      if path.stem.isdigit() and int(path.stem) > 0)

    def __call__(self, frame, which="shot"):
        if which != "shot":
            return None
        if frame not in self._cache:
            self._cache[frame] = self._read(frame)
        return self._cache[frame]

    def _read(self, frame):
        path = self.directory / f"{frame:04d}.json"
        if not path.is_file():
            return None
        data = path.read_bytes()
        self.pins[str(path.resolve())] = sha256(data).hexdigest()
        try:
            row = json.loads(data.decode("utf-8"))
        except ValueError:
            return None
        if not isinstance(row, dict):
            return None
        recorded = row.get("frame")
        if isinstance(recorded, bool) or not isinstance(recorded, int) or recorded != frame:
            return None
        record = row.get("view")
        if not isinstance(record, dict) or record.get("status") != "resolved":
            return None
        camera = row.get("camera")
        return dict(record, camera=camera) if isinstance(camera, str) else dict(record)


class _Empty(RecordedViews):
    def __call__(self, frame, which="shot"):
        return None


def load(lane_root):
    """Open the recorded pose source of one lane; see the module docstring."""
    lane = Path(lane_root)
    snapshots = lane / SNAPSHOTS
    if snapshots.is_file():
        return _Snapshots(lane, snapshots)
    delivery = lane / DELIVERY
    if delivery.is_dir() and any(entry.suffix == ".json" for entry in delivery.iterdir()):
        return _Deliveries(lane, delivery)
    return _Empty(lane)
