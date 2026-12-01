# SPDX-License-Identifier: AGPL-3.0-only
"""Project fixture physics using the public selection of a calibration ruler."""
from pathlib import Path

from factory.re_factory.kernel.profiles import decode_json, sha256_rea_pin
from game.scene.fixture_inputs import contract_catalog, pinned_bytes
from game.scene.fixture_v1 import verify_prediction_seal

from .physics import ruler_bounds
from .records import fit_records


CALIBRATION_DIR = Path(__file__).resolve().parent / "fixture_calibration"
SELECTION_SHA256 = "795f2239afb32098988d74a0c9661381fc4394601c32f4e2f88ae6fa8784c747"


def project_fixture_fit(destination, receipt_sha256, fit, *, case_id, arm, frame_index,
                        origin, fit_episodes, held_out_episodes, residuals, clock,
                        intervals, ruler=None):
    """Reopen the V1 frame witness and project a pixel-only or calibrated fit.

    A ruler candidate is checked against the separately pinned selection. The
    selected frame record pins recording, presentation index, PTS and frame bytes.
    The case's occurrence row supplies its geometry epoch.
    """
    if origin != "offline_fixture":
        raise ValueError("LIVE_EXECUTION_PARKED: live gate AUSENTE")
    if type(frame_index) is not int or frame_index < 0:
        raise ValueError("a nonnegative fixture frame index is required")

    selection = None
    if ruler is not None:
        raw = pinned_bytes(CALIBRATION_DIR, "selection.json", SELECTION_SHA256)
        selection = decode_json(raw, profile="S")
        if (receipt_sha256, case_id, arm, frame_index) != (
                selection["v1_receipt_sha256"], selection["case_id"],
                selection["arm"], selection["frame_index"]):
            raise ValueError("projection does not bind the selected calibration occurrence")

    report = verify_prediction_seal(destination, receipt_sha256)
    cases = [case for case in report["predictions"]
             if (case["case_id"], case["arm"]) == (case_id, arm)]
    if len(cases) != 1:
        raise ValueError("expected one V1 fixture case with the selected case ID and arm")
    case, = cases
    occurrences = [row for row in case["occurrences"] if row["frame_index"] == frame_index]
    frames = [(digest, frame) for digest, frame in case["records"].items()
              if frame["schema"] == "rea.frame/v1" and frame["provenance"]["frame_index"] == frame_index]
    if len(occurrences) != 1 or len(frames) != 1:
        raise ValueError("expected one V1 occurrence and frame witness at the requested index")
    occurrence, = occurrences
    (frame_pin, frame), = frames
    provenance = frame["provenance"]
    if (sha256_rea_pin(frame).sha256 != frame_pin
            or occurrence["file_sha256"] != provenance["frame_sha256"]):
        raise ValueError("V1 frame witness differs from the reopened occurrence")

    scale = {"value": None, "reason": "ruler AUSENTE"}
    ruler_binding = None
    if selection is not None:
        recording = provenance["video_sha256"]
        epoch = occurrence["clock"]["geometry_epoch"]
        if (recording, epoch, frame_pin) != (selection["recording_sha256"],
                                            selection["geometry_epoch"],
                                            selection["frame_record_sha256"]):
            raise ValueError("V1 frame witness differs from the calibration selection")
        ruler_binding = {"witness": ruler, "expected_sha256": selection["ruler_sha256"],
                         "recording_sha256": recording, "geometry_epoch": epoch}
        lower, upper = ruler_bounds(**ruler_binding)
        scale = {"value": float((lower + upper) / 2), "lower": float(lower),
                 "upper": float(upper), "world_unit": "m", "per": "px",
                 "provenance": dict(provenance, label="inferred")}

    return fit_records(fit, family=case["family"], fit_episodes=fit_episodes,
                       held_out_episodes=held_out_episodes, witnesses=[provenance],
                       residuals=residuals, clock=clock, scale=scale,
                       intervals=intervals, catalog=contract_catalog(), ruler=ruler_binding)
