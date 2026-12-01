# SPDX-License-Identifier: AGPL-3.0-only
"""Run and seal the offline RF-V observations for independent public readback."""
import argparse
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path
import sys

import numpy as np

from contracts.ext.verify import canonical_digest, decode
from contracts.semantics import check_record
from factory.re_factory.kernel import canonical_s, decode_json, publish, validate_envelope
from factory.re_factory.kernel.profiles import is_sha256
from game.track.extract import track, validate_trajectory_claims
from segment.geometry import detect as describe_screen
from segment.temporal import compare
from source.records import COMPONENT, canonical, digest

from .fixture_atlas import (BACKGROUNDS, FIXTURE_GATES, SOURCE_PINS as ATLAS_PINS,
                            fixture_recording, predict_atlas, verify_atlas_claims)
from .fixture_inputs import (PHYSICS, VISUAL_SEAL, contract_catalog, pinned_bytes, public_recordings,
                             reopen_public, validate_public_seed_commitments)
from .raster import hud_mask
from .reconstruct import reconstruct_frames

REPORT = "predictions.json"
# Local report identifier. The published receipt itself uses the existing kernel envelope.
REPORT_KIND = "rea.rf-v.fixture_predictions/v1"
RECEIPT = "receipt.json"
PUBLIC_CAMERA_CASE = "v1-cam-001"
CELLS = ["Q-REA-4", "Q-REA-6", "Q-REA-7"]
LEGACY_PUBLIC_GATES = {"G1A": "fixture_candidate", "G1B": "fixture_candidate",
                       "live": "LIVE_EXECUTION_PARKED", "independent_qualification": "AUSENTE"}
PUBLIC_GATES = {**LEGACY_PUBLIC_GATES, **FIXTURE_GATES}
IMPLEMENTATION_FILES = (
    "game/scene/calibration.py", "game/scene/fixture_atlas.py", "game/scene/fixture_inputs.py",
    "game/scene/fixture_v1.py",
    "game/scene/frames.py", "game/scene/overlays.py", "game/scene/raster.py",
    "game/scene/reconstruct.py", "game/scene/validation.py", "game/track/atlas.py",
    "game/track/extract.py", "segment/geometry.py", "segment/temporal.py",
)


def validate_scale(record, catalog):
    """Admit the pinned scale regression only, never infer metric scale from pixels."""
    catalog.validate("rea.game.physics/v1", record)
    check_record(record)
    if canonical_digest(record) != PHYSICS or record["pixel_to_world"]["value"] is None:
        raise ValueError("pixel_to_world does not reproduce the pinned scale witness")
    return record["pixel_to_world"]


def _time_base(frame):
    return {"numerator": frame.time_base.numerator, "denominator": frame.time_base.denominator}


def _source(recording):
    first = recording.frames[0]
    width, height = recording.resolution
    unavailable = {"value": None, "reason": "public PNG fixture has no video container"}
    return {"schema": "rea.video_source/v1", "source_kind": "file", "media_type": "application/json",
            "provenance": {"video_sha256": first.video_sha256, "byte_size": len(recording.source_bytes)},
            "width": width, "height": height, "stream_index": 0, "time_base": _time_base(first),
            "start_pts": first.ticks, "frame_count": len(recording.frames) if not recording.sparse else unavailable,
            "duration_ms": unavailable, "codec": unavailable, "container": unavailable, "pts_source": "pts",
            "vfr": (unavailable if recording.sparse else
                    len({b.ticks - a.ticks for a, b in zip(recording.frames, recording.frames[1:])}) > 1)}


def _validate_frames(recording):
    frames = recording.frames
    source = decode(recording.source_bytes)
    header = (recording.case_id, recording.arm, recording.family)
    if header != (source["case_id"], source["arm"], source["family"]):
        raise ValueError("foreign fixture identity")
    source_hash = digest(recording.source_bytes)
    last_index, last_pts = -1, None
    actual = []
    for frame, duration in zip(frames, recording.duration_ticks, strict=True):
        if (type(frame.index) is not int or frame.index <= last_index
                or (not recording.sparse and frame.index != last_index + 1)
                or type(frame.ticks) is not int or (last_pts is not None and frame.ticks < last_pts)
                or frame.vision_origin_pts != min(0, frames[0].ticks)
                or frame.video_sha256 != source_hash
                or frame.image.shape != frames[0].image.shape or frame.image.ndim != 3
                or frame.image.shape[2] != 3 or frame.image.dtype != np.uint8
                or [frame.time_base.numerator, frame.time_base.denominator] != source["time_base"]
                or digest(frame.image.tobytes()) != frame.rgb_sha256
                or not is_sha256(frame.file_sha256)
                or (duration is not None and (type(duration) is not int or duration <= 0))):
            raise ValueError("changed fixture occurrence or presentation clock")
        actual.append([frame.index, frame.ticks, duration, frame.file_sha256, frame.rgb_sha256])
        last_index, last_pts = frame.index, frame.ticks
    if not actual or actual != source["occurrences"]:
        raise ValueError("fixture occurrences differ from their source manifest")
    return source


def _game_rows(recording):
    scene = reconstruct_frames(recording.frames, sparse=recording.sparse)
    rows, events = [], []
    for shot in scene["shots"]:
        observations = shot["observations"]
        events.append((observations[0]["frame_index"], shot["start_reason"], []))
        for row, camera in zip(observations, shot["level_map"]["camera_samples"], strict=True):
            camera_status = "inferred" if not any(row["uncertainty_px"]) else "unresolved"
            transform = {"geometry_epoch": shot["geometry_epoch"],
                         "camera_offset_px": camera["offset_px"] if camera_status == "inferred" else None,
                         "camera_status": camera_status, "uncertainty_px": row["uncertainty_px"],
                         "viewport_px": recording.resolution}
            if row.get("camera_reset"):
                events.append((row["frame_index"], "camera_reset", []))
            rows.append({"geometry_epoch": shot["geometry_epoch"], "transform": transform,
                         "hud_mask": hud_mask(row["hud"], recording.resolution),
                         "continuity_supported": camera_status == "inferred" and not row.get("camera_reset"),
                         "degraded": row.get("degraded", [])})
    for previous, current in zip(recording.frames, recording.frames[1:]):
        if current.index != previous.index + 1:
            events.append((current.index, "sparse_input", []))
    return scene, rows, events


def _screen_rows(recording):
    rows, epoch = [], 0
    first = recording.frames[0]
    events = [(first.index, "recording_start", [])]
    prior, descriptor = None, None
    for frame in recording.frames:
        current = describe_screen(frame.image)
        edge = None
        adjacent = prior is not None and frame.index == prior.index + 1
        if adjacent:
            edge = compare(prior.image, frame.image, descriptor, current)
            if edge["boundary"]:
                epoch += 1
                events.append((frame.index, "screen_boundary", []))
        elif prior is not None:
            epoch += 1
            events.append((frame.index, "sparse_input", []))
        rows.append({"geometry_epoch": epoch, "hud_mask": None,
                     "transform": {"geometry_epoch": epoch, "viewport_px": recording.resolution,
                                   "coordinates": "screen_px"},
                     "continuity_supported": True, "screen_transition": edge,
                     "degraded": ["sparse_input"] if prior is not None and not adjacent else []})
        prior, descriptor = frame, current
    return None, rows, events


def _ref(record):
    return {"schema": record["schema"], "sha256": canonical_digest(record)}


def observe(recording, catalog, *, origin):
    """Produce recording-local scene, track and event records from admitted RGB."""
    if origin != "offline_fixture":
        raise ValueError("LIVE_EXECUTION_PARKED: live gate AUSENTE")
    source_manifest = _validate_frames(recording)
    scene, rows, events = (_screen_rows(recording) if recording.family == "synth_gui"
                           else _game_rows(recording))
    source = _source(recording)
    catalog.validate("rea.video_source/v1", source)
    video_ref = _ref(source)
    records = {video_ref["sha256"]: source}
    if scene is not None:
        records[canonical_digest(scene)] = scene
    witnesses, occurrences = {}, []
    for frame, row, duration in zip(recording.frames, rows, recording.duration_ticks, strict=True):
        frame_record = {"schema": "rea.frame/v1", "provenance": frame.provenance,
                        "width": recording.resolution[0], "height": recording.resolution[1],
                        "frame_format": "image/png"}
        frame_ref = _ref(frame_record)
        records[frame_ref["sha256"]] = frame_record
        clock = {"time_base": _time_base(frame), "pts_ticks": frame.ticks,
                 "geometry_epoch": row["geometry_epoch"],
                 "transform_sha256": canonical_digest(row["transform"])}
        witness = {"origin": "frame", "recording": video_ref, "frame": frame_ref,
                   "lineage_sha256": frame.video_sha256, "occurrence": frame.provenance, "clock": clock}
        witnesses[frame.index] = witness
        occurrences.append({"frame_index": frame.index, "pts_ticks": frame.ticks,
                            "rgb_sha256": frame.rgb_sha256, "file_sha256": frame.file_sha256,
                            "duration_ticks": duration, "clock": clock, "transform": row["transform"],
                            "screen_transition": row.get("screen_transition"), "degraded": row["degraded"]})
    tracked = track(recording, rows, scene, witnesses)
    records.update(tracked.pop("entities"))
    for payload in tracked["tracks"]:
        catalog.validate_closure(payload["schema"], payload, records)
    observed_events = []
    for index, name, entities in sorted(events + tracked.pop("events")):
        witness = witnesses[index]
        record = {"schema": "rea.game.event/v1", "event_kind": "other",
                  "entity_ids": entities, "confidence": 1, "provenance": witness["occurrence"]}
        catalog.validate(record["schema"], record)
        observed_events.append({"transition": name, "record": record, "witness": witness,
                                "preceding_witness": witnesses.get(index - 1)})
    for occurrence, detections in zip(occurrences, tracked.pop("detections"), strict=True):
        occurrence["detections"] = detections
    return {"case_id": recording.case_id, "arm": recording.arm, "family": recording.family,
            "resolution_px": recording.resolution, "time_base": _time_base(recording.frames[0]),
            "source_manifest": source_manifest, "records": records, "occurrences": occurrences,
            "scene": scene, "events": observed_events, **tracked,
            "atlas": {"status": "AUSENTE", "reason": "calibrated, aligned composite pairs unavailable"},
            "world_scale": {"value": None, "status": "AUSENTE"}}


def _clock_inventory(rows):
    return [{key: row[key] for key in ("frame_index", "pts_ticks", "rgb_sha256")} for row in rows]


def _camera_inventory(scene):
    return [{"start_reason": shot["start_reason"],
             "degraded": [row.get("degraded", []) for row in shot["observations"]],
             "offsets_px": [sample["offset_px"] for sample in shot["level_map"]["camera_samples"]],
             "tile_witness_count": len(shot["tile_witnesses"])} for shot in scene["shots"]]


def check_public_camera(scene, reference):
    """Bind the shot inventory to the independently reopened v1prep readback."""
    if canonical(_camera_inventory(scene)) != canonical(reference):
        raise ValueError("wrong camera registration or unsupported tile witness")


def _camera_occurrences(scene, unassigned_witness_frames):
    for shot in scene["shots"]:
        observations = shot["observations"]
        tile_witnesses = shot["tile_witnesses"]
        if not isinstance(tile_witnesses, list):
            raise ValueError("camera tile witnesses must be an array")
        witnesses = defaultdict(list)
        for witness in tile_witnesses:
            witnesses[witness["frame_index"]].append(witness)
        if not observations:
            raise ValueError("camera shot is missing its observations")
        samples = shot["level_map"]["camera_samples"]
        for position, (row, sample) in enumerate(zip(observations, samples, strict=True)):
            starts_shot = position == 0
            yield {
                "camera_occurrence": [row["frame_index"], row["pts_ticks"], row["rgb_sha256"], sample["provenance"]],
                "camera_shot_boundary": [shot["shot_id"], shot["geometry_epoch"], starts_shot,
                                         shot["start_reason"] if starts_shot else None],
                "camera_offset_px": sample["offset_px"],
                "camera_degraded": [row.get("degraded", []), row["uncertainty_px"]],
                "camera_tile_witnesses": witnesses.pop(row["frame_index"], []),
            }
        unassigned_witness_frames.extend(witnesses)


def camera_inventory_difference(reference_scene, candidate_scene):
    """Locate the first changed camera claim on the pinned occurrence order."""
    tick = 0
    unassigned_witness_frames = []
    try:
        reference = _camera_occurrences(reference_scene, unassigned_witness_frames)
        candidate = _camera_occurrences(candidate_scene, unassigned_witness_frames)
        for wanted, offered in zip_longest(reference, candidate):
            if wanted is None or offered is None:
                return tick, "camera_occurrence"
            for field in wanted:
                if canonical(wanted[field]) != canonical(offered[field]):
                    return tick, field
            tick += 1
    except (KeyError, TypeError, ValueError):
        return tick, "camera_inventory"
    # Unscheduled witnesses invalidate the case after the scheduled prefix is counted.
    if unassigned_witness_frames:
        return tick, "camera_tile_witnesses"
    return None


def check_public_predictions(evidence, candidates):
    """Compare candidate outputs to the accepted public references."""
    by_case = {(item["case_id"], item["arm"]): item for item in candidates}
    expected_cases = {(case, arm) for case in ("v1-cross-001", "v1-ambig-001", PUBLIC_CAMERA_CASE)
                      for arm in ("a", "b")}
    expected_cases |= {(case, "public") for case in ("v1-gui-001", "S2-wide-observations", "S2-synth-gui-dev")}
    if len(by_case) != len(candidates) or by_case.keys() != expected_cases:
        raise ValueError("public prediction inventory is missing, duplicated or foreign")
    for case in ("v1-cross-001", "v1-ambig-001", PUBLIC_CAMERA_CASE, "v1-gui-001"):
        reference = evidence.references[case]
        arms = ("public",) if case == "v1-gui-001" else ("a", "b")
        for arm in arms:
            item = by_case[case, arm]
            clock = _clock_inventory(item["occurrences"])
            base = item["time_base"]
            expected = reference if arm == "public" else reference[arm]
            if isinstance(expected, dict):
                expected = expected["occurrences"]
            if clock != expected or [base["numerator"], base["denominator"]] != reference["time_base"]:
                raise ValueError(f"public PTS or RGB readback mismatch: {case}/{arm}")

    crossing = evidence.readback["v1-cross-001"]
    for arm, outcome in (("a", "stop_short_end_x"), ("b", "cross_end_x")):
        item = by_case["v1-cross-001", arm]
        trajectories = item["trajectories"]
        indexed = {(row["frame_index"], row["mark"]): row for row in trajectories}
        last = item["occurrences"][-1]["frame_index"]
        start, end = ([indexed.get((i, color), {}).get("bbox", [None])[0] for color in ("red", "green")]
                      for i in (0, last))
        if (len(indexed) != len(trajectories) or start != crossing["red_then_green_start_x"]
                or end != crossing[outcome] or (arm == "b" and (2, "red") in indexed)):
            raise ValueError("crossing identity swap or unsupported occluded position")
    amb_a, amb_b = (by_case["v1-ambig-001", arm] for arm in ("a", "b"))
    for item in (amb_a, amb_b):
        if (not item["unresolved"] or item["unresolved"][0]["frame_index"] != 2
                or any(row["frame_index"] >= 2 for row in item["trajectories"])):
            raise ValueError("unique continuation claimed after an indistinguishable crossing")
    if amb_a["trajectories"] != amb_b["trajectories"] or amb_a["unresolved"] != amb_b["unresolved"]:
        raise ValueError("equal PTS and RGB yielded distinguishable identities")
    for arm in ("a", "b"):
        check_public_camera(by_case[PUBLIC_CAMERA_CASE, arm]["scene"],
                            evidence.readback[PUBLIC_CAMERA_CASE]["reference"][arm])
    gui = by_case["v1-gui-001", "public"]
    boundaries = [row["screen_transition"]["boundary"] for row in gui["occurrences"][1:]]
    if boundaries != evidence.references["v1-gui-001"]["boundaries"]:
        raise ValueError("repeated screen or pointer movement classified as a screen cut")
    for case in ("S2-wide-observations", "S2-synth-gui-dev"):
        item = by_case[case, "public"]
        sealed = evidence.cases[case]["input"]["frames"]
        expected = [(row.get("input_tape", row)["frame_index"], row.get("input_tape", row)["pts_ms"],
                     digest(evidence.media[row["asset"]])) for row in sealed]
        actual = [(row["frame_index"], row["pts_ticks"], row["file_sha256"]) for row in item["occurrences"]]
        if actual != expected or len(item["trajectories"]) != len(expected):
            raise ValueError(f"missing S2 visual or trajectory witness: {case}")


def validate_prediction_claims(recording, candidate, catalog):
    """Reobserve time, identity, events and scale to refuse altered claims."""
    expected = observe(recording, catalog, origin="offline_fixture")
    validate_trajectory_claims(expected, candidate)
    for field in ("case_id", "arm", "family", "resolution_px", "time_base", "source_manifest",
                  "occurrences", "events", "world_scale", "scene", "records", "masks_hex", "atlas"):
        if canonical_digest(expected[field]) != canonical_digest(candidate[field]):
            raise ValueError(f"candidate {field} disagrees with its fixture evidence")


def _strata(candidates):
    strata = defaultdict(list)
    for candidate in candidates:
        detected = Counter(item["role"] for row in candidate["occurrences"] for item in row["detections"])
        associated = Counter(row["role"] for row in candidate["trajectories"])
        strata[candidate["family"], *candidate["resolution_px"]].append(
            {"case_id": candidate["case_id"], "arm": candidate["arm"],
             "occurrences": len(candidate["occurrences"]), "events": len(candidate["events"]),
             "trajectory_samples": len(candidate["trajectories"]),
             "unresolved_identity_occurrences": len(candidate["unresolved"]),
             "detected_vs_associated": {role: {"detected": count, "associated": associated[role]}
                                        for role, count in sorted(detected.items())}})
    return [{"family": family, "resolution_px": [width, height], "cases": cases,
             "cells": CELLS, "calibrated_floor": "AUSENTE", "heldout_truth": "AUSENTE"}
            for (family, width, height), cases in sorted(strata.items())]


def _receipt(sha, source_pins, implementation_pins):
    return {"schema": "re.stage.fixture-predictions/v1", "kind": "result",
            "slot": "scene-track", "request_id": "RF-V/V1/public-fixtures",
            "provider_revision": digest(canonical_s(implementation_pins)), "status": "INCOMPLETE", "rc": 3,
            "receipts": [{"schema": REPORT_KIND, "path": REPORT, "profile": "M",
                          "digest_method": "sha256_file", "sha256": sha}],
            "context": {"source_pins_sha256": digest(canonical_s(source_pins))},
            "metrics": {"heldout_cases": None, "calibrated_floor_ns": None},
            "absence_reasons": {"heldout_cases": "custodian release AUSENTE",
                                "calibrated_floor_ns": "owner-issued floor AUSENTE"}}


def verify_prediction_seal(destination, expected_sha256, *, heldout_seed_commitments=(), prep=None, visual=None):
    """Check the pinned receipt and, when supplied, reopen the original public sources."""
    if not is_sha256(expected_sha256):
        raise ValueError("expected prediction receipt SHA-256 required")
    if (prep is None) != (visual is None):
        raise ValueError("public source readback requires both prep and visual")
    raw = pinned_bytes(destination, RECEIPT, expected_sha256)
    receipt = decode_json(raw, profile="S")
    validate_envelope(receipt)
    link, = receipt["receipts"]
    report = decode_json(pinned_bytes(destination, REPORT, link["sha256"]), profile="R")
    source_pins = report["source_pins"]
    if (not isinstance(source_pins, dict) or source_pins.get("s2_seal_sha256") != VISUAL_SEAL
            or receipt != _receipt(link["sha256"], source_pins, report["implementation_pins"])
            or report["schema"] != REPORT_KIND or report["origin"] != "fixture" or report["promotion"] is not False):
        raise ValueError("prediction receipt and report do not bind the same public scope")
    validate_public_seed_commitments(report.get("seed_commitments"), heldout_seed_commitments)
    if ("atlas_fixture" in report or "game/scene/fixture_atlas.py" in report["implementation_pins"]
            or ATLAS_PINS.keys() & source_pins.keys()):
        if (any(source_pins.get(name) != sha for name, sha in ATLAS_PINS.items())
                or "atlas_fixture" not in report):
            raise ValueError("public atlas fixture pins or witness missing")
        _verify_atlas_report(report, lambda raster: pinned_bytes(destination, raster["path"], raster["sha256"]))
    else:
        _verify_public_gates(report, LEGACY_PUBLIC_GATES)
    if prep is not None:
        _verify_prediction_sources(report, reopen_public(prep, visual))
    return report


def _verify_prediction_sources(report, evidence):
    pins = {**evidence.pins, **ATLAS_PINS} if "atlas_fixture" in report else evidence.pins
    if report["source_pins"] != pins:
        raise ValueError("prediction source pins disagree with reopened public evidence")
    candidates = report["predictions"]
    check_public_predictions(evidence, candidates)
    by_case = {(item["case_id"], item["arm"]): item for item in candidates}
    catalog = contract_catalog()
    recordings, _ = public_recordings(evidence)
    for recording in recordings:
        validate_prediction_claims(recording, by_case[recording.case_id, recording.arm], catalog)
    if canonical(report.get("strata")) != canonical(_strata(candidates)):
        raise ValueError("prediction strata disagree with verified public predictions")


def _verify_public_gates(report, gates):
    if report.get("gates") != gates or report.get("heldout_truth") != "AUSENTE":
        raise ValueError("public fixture gate dispositions cannot admit held-out scoring, FL2, G4, W5-VISION or live execution")


def _verify_atlas_report(report, read_raster):
    _verify_public_gates(report, PUBLIC_GATES)
    try:
        verify_atlas_claims(report["atlas_fixture"], contract_catalog(), read_raster)
    except (KeyError, TypeError) as error:
        raise ValueError("malformed public atlas witness") from error


def run(prep, visual, destination, *, origin, atlas_backgrounds="varied"):
    """Check public expectations, then seal the candidate for independent readback."""
    if origin != "offline_fixture":
        raise ValueError("LIVE_EXECUTION_PARKED: live gate AUSENTE")
    evidence = reopen_public(prep, visual)
    catalog = contract_catalog()
    recordings, seeds = public_recordings(evidence)
    candidates = [observe(recording, catalog, origin=origin) for recording in recordings]
    scale = evidence.records[PHYSICS]
    validate_scale(scale, catalog)
    check_public_predictions(evidence, candidates)
    recording, rows = fixture_recording(atlas_backgrounds)
    atlas_fixture, raster = predict_atlas(recording, rows, observe(recording, catalog, origin=origin))
    implementation = {name: digest((COMPONENT / name).read_bytes()) for name in IMPLEMENTATION_FILES}
    source_pins = {**evidence.pins, **ATLAS_PINS}
    report = {"schema": REPORT_KIND, "origin": "fixture", "promotion": False,
              "source_pins": source_pins, "seed_commitments": seeds,
              "implementation_pins": implementation,
              "gates": PUBLIC_GATES,
              "strata": _strata(candidates), "predictions": candidates,
              "scale_control": {"status": "ACCEPTED", "record_sha256": PHYSICS},
              "heldout_truth": "AUSENTE", "atlas_fixture": atlas_fixture}
    _verify_atlas_report(report, lambda _: raster)
    data = canonical(report)
    receipt = _receipt(digest(data), source_pins, implementation)
    artifacts = {REPORT: data}
    if raster is not None:
        artifacts[atlas_fixture["atlas"]["record"]["raster"]["path"]] = raster
    publish(destination, artifacts, receipt)
    receipt_sha = digest(canonical_s(receipt))
    verify_prediction_seal(destination, receipt_sha)
    return receipt_sha


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("run")
    build.add_argument("--origin", required=True)
    build.add_argument("--prep", type=Path, required=True)
    build.add_argument("--visual", type=Path, required=True)
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--atlas-backgrounds", choices=BACKGROUNDS, default="varied")
    verify = commands.add_parser("verify")
    verify.add_argument("--output", type=Path, required=True)
    verify.add_argument("--receipt-sha256", required=True)
    verify.add_argument("--heldout-seed-commitment", action="append", default=[])
    verify.add_argument("--prep", type=Path)
    verify.add_argument("--visual", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            print(run(args.prep, args.visual, args.output, origin=args.origin,
                      atlas_backgrounds=args.atlas_backgrounds))
        else:
            verify_prediction_seal(args.output, args.receipt_sha256,
                                    heldout_seed_commitments=args.heldout_seed_commitment,
                                    prep=args.prep, visual=args.visual)
            print(args.receipt_sha256)
    except FileNotFoundError as error:
        print(f"HOLD: RF-V fixture evidence missing: {error}", file=sys.stderr)
        return 3
    except (OSError, ValueError) as error:
        print(f"RF-V fixture stage refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
