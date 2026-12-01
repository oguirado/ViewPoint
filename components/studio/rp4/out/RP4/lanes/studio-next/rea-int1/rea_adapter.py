#!/usr/bin/env python3
"""Replay the accepted REA library interfaces against the studio evidence."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import json
import math
import os
import shlex
import subprocess
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
STUDIO = ROOT.parent
REA = ROOT / "rea_src/components/video-rea"
sys.path.insert(0, str(REA))

from review.calibration import binding as calibration
from review.contact_reads import detector as contact
from review.contributors import plate_free as ownership
from review.face_centred import detector as face
from review.gaze_on_target import detector as gaze
from review.inputs import adapter, recorded_view
from review.media import sample as media, validate
from review.plate_free import detector as plate
from review.recorded_gate import binding as witnessed

PIN = "bb02af691e"
UNITS = {
    "RV_FACTS_VIEW_BRA": "4958f2c5c8",
    "RV_MEDIA_SCHEMAS_BRA": PIN,
    "RV_NUMBERED_MEDIA_AND_SCHEMAS_BRB": "d4b287b1e3",
    "RV_FACE_CENTRED_BRA": "59d570d295",
    "RV_GAZE_ON_TARGET_BRA": "c97ee260b4",
    "RV_PLATE_FREE_BRA": "8c409cff23",
    "RV_CALIBRATED_INPUT_BINDING_BRB": "04a25abf8f",
    "RV_DECLARED_CONTACT_DISPLACEMENT_BRB": "fa3440815b",
    "RV_RECORDED_CALIBRATION_WITNESS_BRC": "b559d72445",
    "RV_FINAL_PIXEL_OWNERSHIP_BRC": "376b8ad716",
}
U1, U1B, U2, U5, FACE = (STUDIO / name for name in
                         ("view-u1", "view-u1b", "view-u2", "view-u5", "face"))
READER = REA / "review/inputs/recorded_view.py"
PRODUCER = U2 / "view.py"
SNAPSHOTS = U2 / "snapshots.jsonl"
STUDY = U2 / "evidence/study"
DEADLINE_S = 60
AUSENTE = "AUSENTE — no inventar"
CASE_NAMES = (
    "face-positive", "face-negative", "gaze-positive", "gaze-negative",
    "plate-positive", "plate-negative", "ownership-positive", "ownership-negative",
    "contact-positive", "contact-negative", "binding-positive", "binding-negative",
    "witness-positive", "witness-negative",
)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()


def digest(path):
    with path.open("rb") as stream:
        return sha256_stream(stream)


def sha256_stream(stream):
    checksum = sha256()
    for block in iter(lambda: stream.read(1 << 20), b""):
        checksum.update(block)
    return checksum.hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True,
                               allow_nan=False, indent=2) + "\n", encoding="utf-8")


class Invalid(ValueError):
    """The harness cannot establish the input contract."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid(message)


class Replay:
    def __init__(self, scratch):
        self.scratch = scratch
        self.pins = {}
        self.movies = {}
        self.recorded = None
        self.manifests = {}
        self.study_marks = None

    def pin(self, path, expected=None):
        checksum = digest(path)
        if expected is not None and checksum != expected:
            raise Invalid(f"digest mismatch for {path}")
        self.pins[str(path)] = checksum
        return checksum

    def json(self, path):
        self.pin(path)
        return read(path)

    def verify_published(self, lane, path):
        if lane not in self.manifests:
            self.manifests[lane] = self.json(lane / "MANIFEST.json")["files"]
        name = path.relative_to(lane).as_posix()
        entry = self.manifests[lane][name]
        return self.pin(path, entry if isinstance(entry, str) else entry["sha256"])

    def movie(self, path, numbers, crop=None):
        key = path, tuple(numbers), crop
        if key not in self.movies:
            source_hash = self.verify_published(path.parent, path)
            # Pinned REA's MP4 decoder requires a scoped PID namespace. Decode
            # bounded video ordinals locally and use REA's numbered-PNG path.
            if media.media_kind(path) != "container":
                raise Invalid(f"{path} must be a video container")
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                 "stream=width,height", "-of", "json", str(path)],
                check=True, capture_output=True, timeout=10)
            stream = json.loads(probe.stdout)["streams"][0]
            width, height = stream["width"], stream["height"]
            select = "+".join(f"eq(n\\,{number - 1})" for number in numbers)
            filters = f"select={select}"
            if crop is not None:
                x, y, width, height = crop
                filters += f",crop={width}:{height}:{x}:{y}"
            decoded = subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-i", str(path),
                 "-map", "0:v:0", "-vf", filters, "-filter_threads", "1",
                 "-frames:v", str(len(numbers)), "-fps_mode", "passthrough",
                 "-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                check=True, capture_output=True, timeout=40).stdout
            expected = len(numbers) * height * width * 3
            if len(decoded) != expected or digest(path) != source_hash:
                raise Invalid(f"{path} changed or decoded fewer ordinals than requested")
            root = self.scratch / f"movie-{len(self.movies)}"
            root.mkdir()
            rows = np.frombuffer(decoded, dtype=np.uint8).reshape(len(numbers), height, width, 3)
            for number, row in zip(numbers, rows, strict=True):
                Image.fromarray(row).save(root / f"{number:04d}.png")
            media_hash, gates, frames = number_frames(root, numbers, width, height)
            self.movies[key] = media_hash, gates, frames
        return self.movies[key]

    def pose_source(self):
        if self.recorded is None:
            self.verify_published(U2, SNAPSHOTS)
            self.verify_published(U2, PRODUCER)
            self.recorded = recorded_view.load(U2)
            if self.recorded.pins[str(SNAPSHOTS)] != self.pins[str(SNAPSHOTS)]:
                raise Invalid("snapshot changed during load")
        return self.recorded

    def review(self, case, kind, lane, expected, own, evaluator, frames, facts, view, params,
               media_hash, native, numbers, notes):
        first, last = numbers[0], numbers[-1]
        question_bytes = encode({"schema": "rea.review.questions.v0", "questions": [
            {"id": case, "kind": kind, "shots": [lane.name], "frames": [first, last],
             "params": params}
        ]})
        questions = validate.load_questions(question_bytes)
        started = perf_counter()
        result = evaluator(frames, facts, view, dict(params, id=case))
        elapsed = perf_counter() - started
        adapter_pins = getattr(facts, "pins", {})
        facts_hash = sha256(encode(adapter_pins)).hexdigest() if adapter_pins else None
        packet = {
            "schema": "rea.review.result.v0", "level": "quick",
            "verdict": validate.aggregate([result["verdict"]]),
            "inputs": {"media_sha256": media_hash, "facts_sha256": facts_hash,
                       "questions_sha256": sha256(question_bytes).hexdigest(),
                       "frames": [first, last, 1]},
            "tools": [{"name": "video-rea", "version": PIN}],
            "results": [result], "refusals": [],
        }
        packet["receipt"] = {
            "sha256_of_this_file_without_receipt": sha256(encode(packet)).hexdigest(),
            "journal": "AGREEMENT.json",
        }
        self.pins.update(adapter_pins)
        # The validator's wire representation uses JSON arrays, including any tuples in the library.
        packet = json.loads(encode(packet))
        schema_error = None
        try:
            validate.check_result(packet, questions)
        except validate.ContractRefused as exc:
            schema_error = str(exc)
        return {"case": case, "kind": kind, "lane": lane.name, "expected": expected,
                "our_verdict": own, "our_evidence": native, "rea_verdict": result["verdict"],
                "rea_wall_s": elapsed, "rea_wall_status": "MEASURED",
                "schema_error": schema_error, "rea_result": packet, "notes": notes}

    def face_case(self, case, positive):
        lane = U1B if positive else U1
        number = 127 if positive else 181
        media_hash, gates, frames = self.movie(lane / "take.mp4", [number])
        self.pose_source()
        facts, views = adapter.load_inputs(lane / "facts", READER, gates, view_lane=U2)
        studio_record = facts[number]
        shot = self.recorded(number, "shot")
        declared = studio_record["camera"]
        if (declared["object"] != shot["camera"] or
                not np.allclose(declared["world_from_camera"], shot["world_from_camera"],
                                atol=2e-6, rtol=0)):
            raise Invalid(f"{lane.name} frame {number} camera differs from the recorded view")
        if positive:
            path = U1B / "evidence/gate-positive-scene.json"
            native = self.json(path)
            native_angle = native["checks"]["neutral"]["neutral_visor_angle_deg"]
            own = "pass" if native["status"] == "PASS" and native_angle < 3 else "fail"
            calibration_media = self.json(U1B / "evidence/media.json")
            evidence = {"receipt": str(path), "neutral_visor_deg": native_angle,
                        "front_calibration_offset_px": calibration_media["front_calibration"]["offset_px"]}
        else:
            path = U1B / "evidence/gate-negative-scene.json"
            native = self.json(path)
            control = next(row for row in native["checks"]["negative_controls"]
                           if row["fixture"] == "view_u1_original")
            own = "fail" if control["status"] == "REJECT" else "unknown"
            evidence = {"receipt": str(path), **control}
        return self.review(case, "face_centred", lane, "pass" if positive else "fail",
                           own, face.evaluate, frames, facts, views, {}, media_hash, evidence,
                           [number], "Uses REA's pinned coverage, studio facts and recorded U2 shot.")

    def eye_frames(self):
        if self.study_marks is not None:
            return self.study_marks
        numbers = list(range(174, 194))
        crop = (656, 230, 608, 576)
        movie_path = U2 / "VIEWS_study.mp4"
        _, _, panels = self.movie(movie_path, [n - 139 for n in numbers], crop)
        movie_hash = self.pins[str(movie_path)]
        observations = []
        root = self.scratch / "eye"
        root.mkdir()
        for number, (_, picture) in zip(numbers, panels, strict=True):
            receipt = self.json(STUDY / f"frame-{number:04d}.json")
            path = STUDY / f"play-{number:04d}.png"
            self.pin(path, receipt["files"][path.name])
            with Image.open(path) as matte:
                target = np.asarray(matte.convert("L")) >= 250
            # The crop is the published eye panel rectangle (assemble.py/VIEW.md).
            rgb = picture.astype(np.int16)
            observed = ((rgb[:, :, 1] >= 180) & (rgb[:, :, 1] - rgb[:, :, 0] >= 65)
                        & (rgb[:, :, 2] - rgb[:, :, 0] >= 50))
            reticle_image = Image.fromarray(observed).resize(
                (target.shape[1], target.shape[0]), Image.Resampling.NEAREST)
            reticle = np.asarray(reticle_image)
            target_y, target_x = np.nonzero(target)
            reticle_y, reticle_x = np.nonzero(reticle)
            if not len(target_y) or not len(reticle_y):
                raise Invalid(f"frame {number} has no independently read matte or reticle pixels")
            target_centroid = [float(target_x.mean() + 0.5), float(target_y.mean() + 0.5)]
            reticle_centroid = [float(reticle_x.mean() + 0.5), float(reticle_y.mean() + 0.5)]
            observations.append({"frame": number, "target_centroid_px": target_centroid,
                                 "reticle_centroid_px": reticle_centroid,
                                 "centroid_separation_px": math.dist(target_centroid, reticle_centroid),
                                 "target_pixels": len(target_y), "reticle_pixels": len(reticle_y)})
            tags = np.zeros((*target.shape, 3), dtype=np.uint8)
            tags[target] = (255, 0, 0)
            tags[reticle] = (0, 255, 255)
            Image.fromarray(tags).save(root / f"{number:04d}.png")
        media_hash, _, frames = number_frames(root, numbers, target.shape[1], target.shape[0])
        self.study_marks = (movie_hash, media_hash, frames, observations)
        return self.study_marks

    def gaze_case(self, case, positive):
        movie_hash, media_hash, frames, observations = self.eye_frames()
        self.pin(U2 / "assemble.py")
        source = self.pose_source()
        camera = lambda n, role: adapter.View.from_record(source(n, "eye_right"))
        records, _ = adapter.load_inputs(U1 / "facts", READER, view_lane=U2)
        facts = {n: records[n] for n, _ in frames}
        self.pins.update(records.pins)
        target = facts[174]["play_cap_position_m"]
        cap = self.json(U5 / "evidence/probe.json")["meshes"]["PLAY Button"]["aabb"]
        # The circular PLAY face radius comes from its measured horizontal bounds.
        radius = (cap[0][1] - cap[0][0]) / 2
        if positive:
            path = U2 / "evidence/check-positive.json"
            receipt = self.json(path)
            hold = receipt["media"]["hold_frames"]
            evidence = {"receipt": str(path), "hold_count": len(hold),
                        "max_target_offset_px": receipt["media"]["max_hold_target_offset_px"],
                        "minimum_cap_margin_px": receipt["media"]["min_cap_margin_render_px"]}
            own = "pass" if receipt["rc"] == 0 and len(hold) == len(frames) else "unknown"
        else:
            path = U2 / "evidence/check-negative.json"
            receipt = self.json(path)
            evidence = {"receipt": str(path), **receipt["calibration"]["mount"]}
            own = "fail" if receipt["rc"] == 1 and not evidence["accepted"] else "unknown"
            frames = frames[:1]
            # Replay the eye-only rotation with the shot and eye view frozen at
            # their published pre-change pose, as in calibrate.py's head control.
            self.pin(U2 / "calibrate.py")
            row = deepcopy(facts[174])
            eye = row["eyes"]["Right"]
            joint = np.asarray(row["world_from_bone"][eye["bone"]]).reshape(4, 4)
            angle = 0.19
            local_axis = np.array([-math.sin(angle), math.cos(angle), 0])
            axis = joint[:3, :3] @ local_axis
            eye["axis_world"] = (axis / np.linalg.norm(axis)).tolist()
            facts[174] = row
        params = {"eye_side": "Right", "target_name": "PLAY Button", "centre_m": target,
                  "radius_m": radius, "target_rgb": [255, 0, 0], "reticle_rgb": [0, 255, 255]}
        notes = {"source_movie_sha256": movie_hash,
                 "conversion": "Study ordinals to source ordinals, PLAY matte and decoded reticle to RGB tags.",
                 "observed_centroids": observations if positive else observations[:1],
                 "negative_media": AUSENTE if not positive else None,
                 "negative_scope": "Changed eye facts against the frozen mount. Uses the baseline RGB only to probe mount admission." if not positive else None}
        return self.review(case, "gaze_on_target", U2, "pass" if positive else "fail", own,
                           gaze.evaluate, frames, facts, camera, params, media_hash, evidence,
                           [n for n, _ in frames], notes)

    def provenance_case(self, case, positive, final):
        lane = U1 if positive else FACE
        number = 29
        media_hash, gates, frames = self.movie(lane / "take.mp4", [number])
        # These facts are deliberately given intact. Head Crypto/AOV and the Face
        # compositor crop are not independent final delivered contributor planes.
        facts = adapter.load_inputs(lane, None, gates)[0] if positive else adapter.Facts(lane, lane / "facts", {}, None)
        if positive:
            path = U1 / "evidence/check-positive.json"
            native = self.json(path)
            scene = self.json(U1 / "evidence/gate-positive-scene.json")
            facts[number]
            roles = ("head", "visor", "eye-right", "eye-left", "dome-aov")
            counts = {role: int(np.count_nonzero(facts.mask(number, role))) for role in roles}
            evidence = {"receipt": str(path), "scene_provenance": scene["checks"]["provenance"],
                        "saved_render_nonzero_px": counts}
            own = "pass" if native["rc"] == 0 and all(counts.values()) else "unknown"
        else:
            path = U1 / "evidence/gate-negative-scene.json"
            negative = self.json(U1 / "evidence/check-negative.json")
            controls = self.json(path)["checks"]["negative_controls"]
            control = next(row for row in controls if row["fixture"] == "face_head_plate")
            delivery = FACE / "evidence/delivery-frames.jsonl"
            self.pin(delivery)
            crop = next(row["box"] for line in delivery.read_text().splitlines()
                        if (row := json.loads(line))["frame"] == number)
            evidence = {"receipt": str(path), "control": control, "plate_box": crop}
            own = "fail" if negative["rc"] == 1 and control["status"] == "REJECT" and crop else "unknown"
        if final:
            kind, evaluator = "final_pixel_ownership", ownership.evaluate
        else:
            kind, evaluator = "plate_free", plate.evaluate
        row = self.review(case, "plate_free", lane, "pass" if positive else "fail", own,
                          evaluator, frames, facts, None, {"allowed_ids": [1]}, media_hash,
                          evidence, [number], {"final_visible_character": AUSENTE,
                                               "final_contributor_index_or_weights": AUSENTE,
                                               "allowed_ids": "Placeholder only to probe the missing-pass guard. No real evaluated ID map is exported."})
        row["kind"] = kind
        return row

    def contact_case(self, case, positive):
        before, touch, bottom = 214, 215, 220
        media_hash, _, available = self.movie(U5 / "take.mp4", [before, touch, bottom])
        records, views = adapter.load_inputs(U1 / "facts", READER, view_lane=U2)
        self.pose_source()
        facts = {n: records[n] for n in (before, touch, bottom)}
        self.pins.update(records.pins)
        travel = lambda a, b: math.dist(facts[a]["play_cap_position_m"],
                                        facts[b]["play_cap_position_m"]) * 1000
        if positive:
            path = U5 / "evidence/check-positive.json"
            receipt = self.json(path)
            geometry = self.json(U5 / "evidence/polish.json")
            row = next(item for item in geometry["samples"] if item["frame"] == touch)
            own = "pass" if receipt["rc"] == 0 and row["first_feature"] == "PLAY Button" else "unknown"
            frames = available[:2]
        else:
            path = U5 / "evidence/check-negative.json"
            receipt = self.json(path)
            control = self.json(U5 / receipt["scene_receipt"])["cases"]["bezel_instead_of_cap"]
            row = control["samples"][0]
            own = "fail" if receipt["rc"] == 1 and control["observed_rejection"] else "unknown"
            # Shared pre-press frame only. The rejected pose has no matching published RGB.
            touch = int(row["frame"])
            frames = available[:1]
        native = {"receipt": str(path), "geometry": row, "cap_travel_214_to_215_mm": travel(before, 215),
                  "cap_travel_214_to_220_mm": travel(before, bottom)}
        notes = {"conversion": "Borrowed locked U1/U2 cap and camera records. U5 publishes no facts directory.",
                 "exact_color_hand_cap_tags": AUSENTE, "bezel_control_rgb": AUSENTE if not positive else None}
        return self.review(case, "contact_reads", U5, "pass" if positive else "fail", own,
                           contact.evaluate, frames, facts, views,
                           {"before_frame": before, "contact_frame": touch},
                           media_hash, native, [before, touch], notes)

    def calibration_case(self, case, positive, witness_gate):
        number = 174
        source_path = U2 / "evidence/calibration/positive/calibration-source.json"
        image = source_path.parent / "fixture-02.png"
        self.verify_published(U2, source_path)
        self.verify_published(U2, image)
        self.verify_published(U2, U2 / "VIEW.md")
        self.pose_source()
        fixture = next(item for item in read(source_path)["fixtures"] if item["id"] == "fixture-02")
        if fixture["frame"] != number or fixture["png_sha256"] != self.pins[str(image)]:
            raise Invalid("calibration fixture and image disagree")

        frame_dir = self.scratch / "fiducials"
        frame_dir.mkdir(exist_ok=True)
        numbered = frame_dir / f"{number:04d}.png"
        if not numbered.exists():
            numbered.write_bytes(image.read_bytes())
        media_hash, gates, _ = number_frames(frame_dir, [number], 640, 448)

        active = fixture["name"]
        snapshot = next(json.loads(line) for line in SNAPSHOTS.read_text().splitlines()
                        if json.loads(line)["frame"] == number)
        original = fixture["view"]
        snapshot["views"] = {active: original}
        if snapshot["camera"]["object"] != active:
            raise Invalid("fiducial field and snapshot use different cameras")
        original_line = encode(snapshot) + b"\n"
        candidate = deepcopy(snapshot)
        candidate_view = candidate["views"][active]
        multiplier = 1.05
        if not positive:
            candidate_view["projection_matrix"][0] *= multiplier
            if witness_gate:
                # A coherent optic change passes the binder's self-consistency
                # checks. The independent pristine witness must still reject it.
                candidate_view["projection_matrix"][5] *= multiplier
                candidate_view["optics"]["lens_mm"] *= multiplier
                candidate["camera"]["lens_mm"] *= multiplier
        lane = self.scratch / case
        lane.mkdir()
        recording = lane / "snapshots.jsonl"
        recording.write_bytes(encode(candidate) + b"\n")
        original_sha = sha256(original_line).hexdigest()
        candidate_sha = digest(recording)

        native_view = adapter.View.from_record(candidate_view)
        pixels, distances = [], []
        for mark in fixture["markers"]:
            projected, _, status = native_view.project(mark["world_m"])
            ray = native_view.ray(mark["observed_px"])
            if status != "in_frame" or ray is None:
                raise Invalid("perturbation pushed a fiducial out of the replay domain")
            origin, axis = (np.asarray(item) for item in ray)
            pixels.append(math.dist(projected, mark["observed_px"]))
            distances.append(float(np.linalg.norm(np.cross(np.asarray(mark["world_m"]) - origin, axis))) * 1000)
        receipt_path = U2 / "evidence/check-positive.json"
        receipt = self.json(receipt_path)["calibration"]
        native_limits = receipt["thresholds"]
        own = ("pass" if max(pixels) < native_limits["reprojection_px"] and
               max(distances) < native_limits["ray_distance_mm"] else "fail")
        native = {"receipt": str(receipt_path), "source": str(source_path),
                  "fixture": fixture["id"], "fiducials": len(pixels),
                  "max_reprojection_px": max(pixels), "max_inverse_ray_mm": max(distances),
                  "limits": native_limits}

        recording_arg = {"producer": str(PRODUCER), "sha256": self.pins[str(PRODUCER)]}
        witness_pose_sha = None
        if witness_gate:
            witness_path = self.scratch / f"{case}.json"
            pose = witnessed.pinned_pose(original, number, "shot", camera=active)
            witness_pose_sha = pose["sha256"]
            # Issue from the unchanged, upstream-manifest-pinned artifact. Never
            # compute the expected pose or digest from the control under review.
            write_json(witness_path, {"schema": witnessed.WITNESS_SCHEMA, "lane": str(lane),
                                    "reader": {"name": witnessed.READER_NAME,
                                               "sha256": self.pin(READER)},
                                    "producer": {"path": str(PRODUCER), "sha256": self.pins[str(PRODUCER)]},
                                    "recording": [{"path": recording.name, "sha256": original_sha}],
                                    "poses": [pose]})
        started = perf_counter()
        failure = None
        details = {}
        try:
            if witness_gate:
                _, bound = witnessed.load_inputs(lane, READER, gates,
                                                 witness={"path": witness_path, "sha256": digest(witness_path)},
                                                 recording=recording_arg)
                details["route_mode"] = bound.route["mode"]
                details["qualified"] = bound.route["qualified"]
            else:
                _, bound = calibration.load_inputs(
                    lane, READER, gates, recording=dict(recording_arg, records={recording.name: candidate_sha}))
            details["binding"] = bound.bound(number)
            verdict = "pass"
        except adapter.InputRefused as exc:
            failure = {"code": exc.code, "literal": str(exc)}
            verdict = "fail" if not positive and exc.code in (
                "projection_mismatch", "witness_pose_mismatch", "recording_mismatch") else "unknown"
        elapsed = perf_counter() - started
        return {"case": case, "kind": "calibration_witness" if witness_gate else "calibration_binding",
                "lane": U2.name, "expected": "pass" if positive else "fail", "our_verdict": own,
                "our_evidence": native, "rea_verdict": verdict, "rea_wall_s": elapsed,
                "rea_wall_status": "MEASURED", "rea_refusal": failure, "rea_binding": details,
                "schema_error": None, "notes": {"media_sha256": media_hash, "producer": str(PRODUCER),
                    "producer_doc": str(U2 / "VIEW.md"), "route": "recorded",
                    "original_record_sha256": original_sha, "candidate_record_sha256": candidate_sha,
                    "projection_p00_original": original["projection_matrix"][0],
                    "projection_p00_candidate": candidate_view["projection_matrix"][0],
                    "projection_multiplier": multiplier if not positive else 1,
                    "original_pose_sha256": witness_pose_sha,
                    "custody": "Replay issuer is this sibling lane. Upstream input is pinned by U2's manifest.",
                    "qualified_live_environment": AUSENTE}, "_control": candidate if not positive else None}

    def run(self, case):
        started = perf_counter()
        family, polarity = case.split("-")
        positive = polarity == "positive"
        if family == "face":
            row = self.face_case(case, positive)
        elif family == "gaze":
            row = self.gaze_case(case, positive)
        elif family in ("plate", "ownership"):
            row = self.provenance_case(case, positive, final=family == "ownership")
        elif family == "contact":
            row = self.contact_case(case, positive)
        else:
            row = self.calibration_case(case, positive, witness_gate=family == "witness")
        row["total_wall_s"] = perf_counter() - started
        row["matches_native_and_target"] = (
            row["our_verdict"] == row["rea_verdict"] == row["expected"]
            and row["schema_error"] is None and row["total_wall_s"] <= DEADLINE_S
        )
        return row


def number_frames(root, numbers, width, height):
    write_json(root / "gate.json", {"schema": media.GATE_SCHEMA, "film": [width, height],
                                   "frames": [{"frame": n, "box": None} for n in numbers]})
    media_hash, gates = media.media_info(root, numbers)
    frames = [(n, rgb_array(raw, gates[n])) for n, raw in media.sample(root, numbers)]
    return media_hash, gates, frames


def rgb_array(raw, gate):
    width, height, crop = gate
    if crop is not None:
        x0, y0, x1, y1 = crop
        width, height = x1 - x0, y1 - y0
    return np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)


def feedback(rows):
    by_case = {row["case"]: row for row in rows}
    specifications = [
        ("face-positive", "RV_FACTS_VIEW_BRA", "suggestion", "minor", U1B / "facts/0127.json",
         "Load posed facts and independently pinned Crypto masks against a same-camera U2 recording."),
        ("face-positive", "RV_FACE_CENTRED_BRA", "question", "major", U1B / "rest-frame.json",
         "Admit the centred visor and eye landmarks observed by the studio face gate."),
        ("face-negative", "RV_FACE_CENTRED_BRA", "suggestion", "major", U1 / "facts/0181.json",
         "Reject the original off-axis visor using the studio's negative receipt. Its raw lane lacks posed visor and rest landmarks."),
        ("gaze-positive", "RV_GAZE_ON_TARGET_BRA", "suggestion", "major", U2 / "VIEWS_study.mp4",
         "Admit delivered reticle arms plus a separate PLAY coverage matte and test reticle containment."),
        ("gaze-negative", "RV_GAZE_ON_TARGET_BRA", "suggestion", "major", U2 / "evidence/check-negative.json",
         "Report a conclusively wrong bone mount as failed, with angle and origin residuals."),
        ("gaze-positive", "RV_MEDIA_SCHEMAS_BRA", "suggestion", "minor", U2 / "VIEWS_study.mp4",
         "Expose an offline container sampler for the supported host runtime. The bounded decoder refused scoped PID namespace required, so replay uses ffmpeg and the numbered PNG API."),
        ("gaze-positive", "RV_NUMBERED_MEDIA_AND_SCHEMAS_BRB", "suggestion", "minor", U2 / "VIEWS_study.mp4",
         "Support a source ordinal offset and calibrated panel crop. Replay locally maps movie ordinals to source NNNN.png."),
        ("plate-positive", "RV_PLATE_FREE_BRA", "question", "blocking", U1 / "take.mp4",
         "Decide plate freedom on the published studio actor evidence. It has saved-render Crypto/AOV and a compositor topology receipt."),
        ("plate-negative", "RV_PLATE_FREE_BRA", "question", "blocking", FACE / "take.mp4",
         "Reject the published 2D plate with its native negative receipt and plate crop."),
        ("ownership-positive", "RV_FINAL_PIXEL_OWNERSHIP_BRC", "suggestion", "blocking", U1 / "take.mp4",
         "Define a studio exporter for independent final coverage and contributor index or weights with beauty lineage."),
        ("ownership-negative", "RV_FINAL_PIXEL_OWNERSHIP_BRC", "suggestion", "blocking", FACE / "evidence/delivery-frames.jsonl",
         "Bind final composite input layers to per-pixel contributor evidence so the actual head plate is rejected."),
        ("contact-positive", "RV_DECLARED_CONTACT_DISPLACEMENT_BRB", "suggestion", "blocking", U5 / "take.mp4",
         "Allow distinct touch and bottom-out ordinals and independent hand/cap mattes. Touch precedes measured cap travel."),
        ("contact-negative", "RV_DECLARED_CONTACT_DISPLACEMENT_BRB", "question", "blocking", U5 / "evidence/negative-scene.json",
         "Support independent bezel-contact geometry evidence or export matching negative RGB. The bezel control has a geometry receipt."),
        ("binding-positive", "RV_CALIBRATED_INPUT_BINDING_BRB", "suggestion", "minor", PRODUCER,
         "Document the recorded path and the qualified Blender environment evidence required to admit live module use."),
        ("witness-positive", "RV_RECORDED_CALIBRATION_WITNESS_BRC", "suggestion", "minor", U2 / "evidence/calibration/positive/calibration-source.json",
         "Export a separately held witness alongside the calibration publication. The replay derives it from the pinned upstream recording."),
    ]
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for case, unit, kind, severity, path, expected in specifications:
        row = by_case[case]
        if "rea_result" in row:
            observed = row["rea_result"]["results"][0]["reason"]
        else:
            observed = row["rea_refusal"] or row["rea_binding"].get("route_mode", "recorded binding admitted")
        actual = f"REA {row['rea_verdict']}, studio {row['our_verdict']}. {observed}"
        if row["schema_error"] is not None:
            actual += f" Result schema rejected it. {row['schema_error']}"
        yield {"schema": "rea-review-feedback.v1", "ts": stamp, "from": "ViewPoint_3D",
               "kind": kind, "unit": unit, "commit": PIN, "severity": severity,
               "repro": (f"cd {shlex.quote(str(ROOT))} && ./check.sh case {case} | "
                         f"jq -e --arg input {shlex.quote(str(path))} "
                         "'. + {input_path: $input}'"),
               "expected": expected, "actual": actual, "note": f"Accepted unit commit {UNITS[unit]}"}


def saved_reports(rows, replay):
    controls = {row["case"]: row["_control"] for row in rows if row.get("_control") is not None}
    for row in rows:
        row.pop("_control", None)
    write_json(ROOT / "CALIBRATION_PERTURBATION.json", controls)
    write_json(ROOT / "AGREEMENT.json", {
        "schema": "rp4.sn-rea-int1.agreement/v1", "unit": "SN-REA-INT1", "level": "quick",
        "accepted_units": UNITS, "rea_export_commit": PIN, "quick_wall_limit_s": DEADLINE_S,
        "quick_wall_limit_status": "TARGET", "cases": rows, "input_pins": replay.pins,
    })
    data = b"".join(encode(row) + b"\n" for row in feedback(rows))
    (ROOT / "FEEDBACK_ROWS.jsonl").write_bytes(data)


def refusal(reason):
    print(json.dumps({"reason": reason, "retry_when": "After input or usage is corrected",
                      "next_command": f"cd {shlex.quote(str(ROOT))} && ./check.sh positive"}), file=sys.stderr)


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("mode", choices=("positive", "negative", "case"))
    parser.add_argument("case", nargs="?", choices=CASE_NAMES)
    parser.add_argument("--record", action="store_true", help="Write lane reports from a full run")
    try:
        args = parser.parse_args()
        if bool(args.case) != (args.mode == "case") or (args.record and args.mode != "positive"):
            raise Invalid("case requires one case name and only positive permits --record")
        if (ROOT / "rea_src/PIN.txt").read_text().strip() != PIN:
            raise Invalid("unexpected REA export pin")
        with TemporaryDirectory(prefix=".check-", dir=ROOT) as temp:
            # REA's bounded sampler stages files through tempfile in this process.
            # Its staging and any child scratch both stay in our write surface.
            import tempfile
            tempfile.tempdir = temp
            os.environ["TMPDIR"] = temp
            replay = Replay(Path(temp))
            replay.pin(ROOT / "rea_src/PIN.txt")
            replay.pin(ROOT / "REA_PIN_NOTE.md")
            if args.mode == "case":
                row = replay.run(args.case)
                row.pop("_control", None)
                print(encode(row).decode())
                return 0
            if args.mode == "negative":
                row = replay.run("binding-positive")
                if not row["matches_native_and_target"]:
                    raise Invalid("the deliberate mismatch lacks a matching baseline")
                mutated_expected = "fail"
                rejected = row["rea_verdict"] != mutated_expected
                print(encode({"status": "EXPECTED_MISMATCH_REJECTED" if rejected else "NEGATIVE_FAILED",
                              "case": row["case"], "declared": mutated_expected,
                              "rea_verdict": row["rea_verdict"], "our_verdict": row["our_verdict"]}).decode())
                return 1 if rejected else 2
            rows = [replay.run(case) for case in CASE_NAMES]
            if args.record:
                for module in list(sys.modules.values()):
                    source = getattr(module, "__file__", None)
                    if source and Path(source).is_relative_to(REA) and Path(source).suffix == ".py":
                        replay.pin(Path(source))
                for schema in (validate.QUESTIONS_SCHEMA, validate.RESULT_SCHEMA):
                    replay.pin(schema)
                saved_reports(rows, replay)
            for row in rows:
                row.pop("_control", None)
            mismatches = [row["case"] for row in rows if not row["matches_native_and_target"]]
            print(encode({"status": "DISAGREEMENT" if mismatches else "AGREEMENT", "cases": len(rows),
                          "mismatches": mismatches}).decode())
            return 1 if mismatches else 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        refusal(f"{type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
