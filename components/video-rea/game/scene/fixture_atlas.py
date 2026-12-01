# SPDX-License-Identifier: AGPL-3.0-only
"""Public aligned-composite fixture and source-bound atlas readback."""

from collections import defaultdict
from itertools import groupby
from pathlib import Path

from contracts.ext.verify import canonical_digest, decode
from game.track.atlas import Pose, _rgba, build_atlas, dwell_ticks, matte_texel, validate_atlas_raster
from source.records import COMPONENT, digest

from .fixture_inputs import _course_raster, _recording, pinned_bytes

INPUT_DIR = COMPONENT / "game/track/atlas_fixture"
OBSERVATIONS = "d7d845ee75b946c0e798e022623ea8dbf4a0eddad6041d973c5ae0994175a581"
REFERENCE = "9ebc82593209c19bff3c0acaf923fc117747daef12739264e7f69eebbd7d2413"
SOURCE_PINS = {"atlas_observations_sha256": OBSERVATIONS, "atlas_reference_sha256": REFERENCE}
BACKGROUNDS = ("varied", "uniform")
FIXTURE_GATES = dict.fromkeys(
    ("ORACLE-F", "calibrated_floor", "heldout_scoring", "G2", "G3A", "G3B", "FL2", "G4", "W5-VISION"),
    "AUSENTE",
)
SIZE = (2, 2)
MARKER = (229, 36, 24)
FIDUCIAL = (255, 255, 255)
MATTE = {"tau": 0.5, "tolerance": 1e-9}
UNSUPPORTED = {"status": "AUSENTE", "reason": "background diversity cannot identify fixture alpha"}


def _box_at(marker_xy, dy):
    x, y = marker_xy
    return [x + 9, y + dy, *SIZE]


def _crop(image, box):
    x, y, w, h = box
    return image[y:y + h, x:x + w]


def fixture_recording(backgrounds):
    """Materialize exact linear RGB fixture plates independently of the RGBA reference."""
    if backgrounds not in BACKGROUNDS:
        raise ValueError("unknown public atlas background arm")
    source = decode(pinned_bytes(INPUT_DIR, "observations.json", OBSERVATIONS))
    rows = source["occurrences"]
    frames = []
    for i, row in enumerate(rows):
        image = _course_raster(0)
        if "pose" in row:
            x, y = marker = row["marker_xy"]
            image[y:y + 12, x:x + 8] = MARKER
            plate = row["background"] if backgrounds == "varied" else "dark"
            composite = bytes.fromhex(source["aligned_composite_rgb"][row["pose"]][plate])
            _crop(image, _box_at(marker, 0))[:] = [
                [list(composite[j:j + 3]) for j in range(k, k + 6, 3)] for k in (0, 6)
            ]
            _crop(image, _box_at(marker, 4))[:] = list(bytes.fromhex(source["background_rgb"][plate]))
            fiducial = _crop(image, _box_at(marker, 8))
            fiducial[:] = 0
            u, v = row["pivot_px"]
            fiducial[v, u] = FIDUCIAL
        frames.append((i, row["pts_ticks"], image, None, None))
    return _recording(source["case_id"], backgrounds, "synth_game", frames), rows


def _occurrence(frame):
    return {"provenance": frame.provenance, "pts_ticks": frame.ticks, "rgb_sha256": frame.rgb_sha256}


def _aligned(frame, marker):
    source_box, bg_box = _box_at(marker, 0), _box_at(marker, 4)
    fiducials = _crop(frame.image, _box_at(marker, 8)).tobytes()
    positions = [i for i in range(len(fiducials) // 3)
                 if tuple(fiducials[3 * i:3 * i + 3]) == FIDUCIAL]
    if len(positions) != 1:
        raise ValueError("atlas alignment has no unique pivot fiducial")
    v, u = divmod(positions[0], SIZE[0])
    return {**_occurrence(frame), "source_xywh": source_box, "background_xywh": bg_box,
            "pivot_source_px": [source_box[0] + u, source_box[1] + v]}


def _relative_pivot(sample):
    return [sample["pivot_source_px"][axis] - sample["source_xywh"][axis] for axis in range(2)]


def _texel_pairs(frames, samples):
    plates = []
    for frame, sample in zip(frames, samples, strict=True):
        crops = [_crop(frame.image, sample[key]).tobytes() for key in ("source_xywh", "background_xywh")]
        plates.append([tuple(tuple(ch / 255 for ch in crop[i:i + 3]) for crop in crops)
                       for i in range(0, len(crops[0]), 3)])
    return tuple(zip(*plates, strict=True))


def predict_atlas(recording, rows, observed):
    """Use the observed track and composite plates as the sole prediction inputs."""
    track, = observed["tracks"]
    by_frame = {item["witness"]["occurrence"]["frame_index"]: item for item in track["samples"]}
    track_ref = {"schema": track["schema"], "sha256": canonical_digest(track)}
    runs, poses, keys = [], [], []
    for pose, group in groupby(range(len(rows) - 1), key=lambda i: rows[i]["pose"]):
        indices = list(group)
        frames = [recording.frames[i] for i in indices]
        until = recording.frames[indices[-1] + 1]
        samples = [_aligned(frame, by_frame[frame.index]["bbox"][:2]) for frame in frames]
        run = {"pose": pose, "samples": samples, "until": _occurrence(until), "region_id": None}
        runs.append(run)
        texels = _texel_pairs(frames, samples)
        solved = [matte_texel(pairs, **MATTE) for pairs in texels]
        if None in solved:
            keys.append(None)
            continue
        pivot = _relative_pivot(samples[0])
        if any(_relative_pivot(sample) != pivot for sample in samples):
            raise ValueError("atlas pivot fiducials disagree within pose")
        dwell = dwell_ticks([(frame.index, frame.ticks) for frame in (*frames, until)])
        witnesses = tuple(by_frame[frame.index]["witness"] for frame in frames)
        poses.append(Pose(track_ref, SIZE, texels, tuple(pivot), (sum(dwell),), witnesses))
        keys.append((digest(bytes(ch for texel in solved for ch in _rgba(texel))), tuple(pivot)))

    candidate = {"source_manifest": observed["source_manifest"], "track": track_ref,
                 "records": {**observed["records"], track_ref["sha256"]: track}, "runs": runs,
                 "atlas": UNSUPPORTED.copy()}
    if not poses:
        return candidate, None
    atlas, raster = build_atlas(poses, size=(32, 16), deepest_mip=2, **MATTE)
    # The publication kernel admits flat artifact names.
    atlas["raster"]["path"] = Path(atlas["raster"]["path"]).name
    region_ids = {(row["crop_sha256"], tuple(row["pivot_px"])): row["id"] for row in atlas["regions"]}
    for run, key in zip(runs, keys, strict=True):
        run["region_id"] = region_ids.get(key)
    candidate["atlas"] = {"status": "WITNESSED", "record": atlas}
    return candidate, raster


def _check_rendered_pixels(frames, samples, pixels):
    for frame, sample in zip(frames, samples, strict=True):
        backdrop = _crop(frame.image, sample["background_xywh"]).tobytes()
        composite = _crop(frame.image, sample["source_xywh"]).tobytes()
        # The authored foreground channels are primaries. Their sRGB and
        # linear endpoints agree, so exact integer alpha blending is valid.
        rendered = bytes((pixels[4 * i + c] * pixels[4 * i + 3]
                          + backdrop[3 * i + c] * (255 - pixels[4 * i + 3])) // 255
                         for i in range(len(pixels) // 4) for c in range(3))
        if rendered != composite:
            raise ValueError("authored atlas pixels do not reproduce the source composite")


def verify_atlas_claims(candidate, catalog, read_raster):
    """Check the raster and provenance against authored reference pixels and PTS."""
    reference = decode(pinned_bytes(INPUT_DIR, "reference.json", REFERENCE))
    recording, rows = fixture_recording(candidate["source_manifest"]["arm"])
    if (recording.case_id != reference["case_id"]
            or canonical_digest(candidate["source_manifest"]) != canonical_digest(decode(recording.source_bytes))):
        raise ValueError("atlas fixture source manifest mismatch")

    records = candidate["records"]
    track_ref = candidate["track"]
    track = records.get(track_ref["sha256"])
    if track is None or track_ref != {"schema": "rea.game.sprite_track/v1", "sha256": canonical_digest(track)}:
        raise ValueError("atlas fixture track reference mismatch")
    catalog.validate_closure(track_ref["schema"], track, records)
    by_frame = {item["witness"]["occurrence"]["frame_index"]: item for item in track["samples"]}
    if len(track["samples"]) != len(rows) - 1 or by_frame.keys() != set(range(len(rows) - 1)):
        raise ValueError("atlas track must account for every sprite occurrence")
    for i, item in by_frame.items():
        frame = recording.frames[i]
        witness = item["witness"]
        if (witness["occurrence"] != frame.provenance or witness["clock"]["pts_ticks"] != frame.ticks
                or item["bbox"] != [*rows[i]["marker_xy"], 8, 12]):
            raise ValueError("atlas track witness is detached from its source occurrence")

    authored = reference["runs"]
    if len(candidate["runs"]) != len(authored):
        raise ValueError("atlas pose run inventory mismatch")
    dwell_by_region = defaultdict(list)
    region_by_pose = {}
    witnesses = []
    claim = candidate["atlas"]
    atlas = claim["record"] if claim["status"] == "WITNESSED" else None
    if atlas is not None:
        if claim.keys() != {"status", "record"} or atlas["schema"] != "rea.game.sprite_atlas/v1":
            raise ValueError("invalid atlas fixture schema")
        catalog.validate_closure(atlas["schema"], atlas, records)
    regions = {row["id"]: row for row in atlas["regions"]} if atlas is not None else {}

    for run, expected in zip(candidate["runs"], authored, strict=True):
        frames = [recording.frames[i] for i in expected["frames"]]
        samples = [_aligned(frame, rows[frame.index]["marker_xy"]) for frame in frames]
        until = recording.frames[expected["until_frame"]]
        pose = expected["pose"]
        if ([frame.ticks for frame in frames] != expected["pts_ticks"] or until.ticks != expected["until_pts_ticks"]
                or canonical_digest(run["samples"]) != canonical_digest(samples)
                or canonical_digest(run["until"]) != canonical_digest(_occurrence(until))
                or run["pose"] != pose):
            raise ValueError("atlas pose occurrence or dwell endpoint mismatch")
        backdrops = {_crop(frame.image, sample["background_xywh"]).tobytes()
                     for frame, sample in zip(frames, samples, strict=True)}
        region_id = run["region_id"]
        if len(backdrops) == 1:
            if region_id is not None:
                raise ValueError("atlas pose claims alpha without background diversity")
            continue
        if pose not in reference["pose_pixels"] or region_id not in regions:
            raise ValueError("witnessed atlas pose is missing its authored region")
        if region_by_pose.setdefault(pose, region_id) != region_id:
            raise ValueError("repeated atlas pose must share a region")
        region = regions[region_id]
        authored_pose = reference["pose_pixels"][pose]
        pixels = bytes.fromhex(authored_pose["rgba_srgb_hex"])
        if (region["crop_sha256"] != digest(pixels) or region["xywh"][2:] != list(SIZE)
                or region["track"] != track_ref or region["unknown_texels"] != 0):
            raise ValueError("atlas crop does not reproduce its authored pose")
        if (region["pivot_px"] != authored_pose["pivot_px"]
                or any(_relative_pivot(sample) != region["pivot_px"] for sample in samples)):
            raise ValueError("atlas pivot is detached from its source fiducial")
        _check_rendered_pixels(frames, samples, pixels)
        dwell_by_region[region_id].append(until.ticks - frames[0].ticks)
        witnesses.extend(by_frame[frame.index]["witness"] for frame in frames)

    if not dwell_by_region:
        if claim != UNSUPPORTED:
            raise ValueError("unsupported alpha must be withdrawn")
        return
    if (len(regions) != len(atlas["regions"]) or len(regions) != len(region_by_pose)
            or regions.keys() != dwell_by_region.keys() or atlas["composite_witnesses"] != witnesses):
        raise ValueError("atlas composite witness or region inventory mismatch")
    if any(row["dwell_pts_ticks"] != dwell_by_region[key] for key, row in regions.items()):
        raise ValueError("atlas dwell does not reproduce the source PTS intervals")
    raster = atlas["raster"]
    if raster != {"path": f"{raster['sha256']}.png", "sha256": raster["sha256"], "media_type": "image/png"}:
        raise ValueError("atlas raster path must be content-addressed")
    if (atlas["size_px"], atlas["sampler"], atlas["deepest_mip"]) != ([32, 16], "nearest", 2):
        raise ValueError("atlas raster changed fixture packing parameters")
    # This independent decoder compares the reopened crop's raw RGBA hash
    # with the hash constrained above by the authored pixels.
    validate_atlas_raster(atlas, read_raster(raster))
