#!/usr/bin/env python3
"""Write the consumer contracts LAYOUT.json and MOTION_CONTRACT.json from the frozen artifacts."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import snlayout_model as M  # noqa: E402
import sweep  # noqa: E402


def load(path):
    return json.loads((ROOT / path).read_text())


def rounded(values, n=6):
    return [round(float(v), n) for v in values]


def production_interface(layout, contract):
    script, metadata = ROOT / "upstream/set.py", ROOT / "upstream/SET.json"
    accepted = json.loads(metadata.read_text())
    button, screen = accepted["button"], accepted["screen"]
    targets = {
        "cap_axis": button["axis_world"], "cap_travel_m": button["travel_m"],
        "cap_rest_face_centre_m": button["rest_contact_world_m"],
        "glove_contact_point_m": button["rest_contact_world_m"],
        "glove_bottomed_point_m": button["depressed_contact_world_m"], "floor_plane_z_m": 0.0,
    }
    layout["wave"] = "STRATEGY_1127C wave C"
    layout["status"] = "Proxy camera evidence on PERF_STUB_v1_frozen. Production SET uses the accepted E2E-SET interface."
    layout["package"]["production_append_collections"] = ["SN_CAMERAS"]
    layout["set"]["scope"] = "Experimental proxy scene in layout_pkg.blend"
    layout["production_set"] = {
        "unit": "E2E-SET", "status": "PASS [CITED]", "source_script": "upstream/set.py",
        "source_script_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
        "source_metadata": "upstream/SET.json", "source_metadata_sha256": hashlib.sha256(metadata.read_bytes()).hexdigest(),
        "targets": targets, "button_object": button["object"], "screen_object": screen["object"],
        "stage_export_command": ["/usr/bin/python3", "-IB", "tools/export_set.py"],
        "screen_off_and_on": [screen["off_emission_strength"], screen["on_emission_strength"]],
        "measurement_tag": "[CITED]", "qualified_assembly_replay": "AUSENTE",
    }
    layout["consumer"] = {
        "hero_take": [
            "Build or export the accepted E2E-SET stage from upstream/set.py. Use its original PLAY Button and CRT Screen.",
            "Append SN_CAMERAS from layout_pkg.blend. Select CAM_M, CAM_A1 or CAM_A2 and keep it fixed.",
            "Use E2E-SET key_interaction() with the approved timing and replay the qualified assembly and dark miss.",
        ],
        "performance": [
            "Use MOTION_CONTRACT.json targets for production motion against E2E-SET.",
            "For camera-only rehearsal, use MOTION_CONTRACT.json proxy_rehearsal and its scoped replay command.",
        ],
        "delivery_check": [
            "Run ./check.sh positive for proxy camera and shadow evidence and E2E-SET source/target parity.",
            "Run ./check.sh negative for digest, keyed camera, early contact and stationary-cap controls.",
        ],
    }
    layout["stubs"] = ["PERF_STUB_v1_frozen and primitive robot are the camera-only rehearsal fixture",
                       "AUSENTE — qualified assembly replay with the accepted E2E-SET"]
    contract["proxy_rehearsal"] = {"scene": "layout_pkg.blend", "motion": "PERF_STUB_v1_frozen",
                                  "targets": contract["targets"], "reference_beats": contract.pop("beats")}
    contract["targets"] = targets
    contract["production_set_source"] = "upstream/set.py"
    contract["how_to_check_your_motion"] = [
        "For proxy rehearsal, animate the SN_PROXY objects in a scratch copy, retaining their names and sn_part/sn_role.",
        "Set scene['sn_motion'] to the same record as the actual keys. Include arm, antic_frame, contact, bottomed, hold_end, release and settle.",
        "Run /usr/bin/python3 -IB tools/replay_motion.py /absolute/path/to/rehearsal.blend RUN_ID. It renders CAM_M and analyzes those masks in the same verified CPU scope.",
        "The analyzer reads masks_log.json for the actual beat frames. The in-scope invocation is /usr/bin/python3 -IB tools/analyze_dir.py MASKS_DIR --cams CAM_M --out REPORT.json.",
        "For production, deliver an independently gated matched hit/miss and a replay on the qualified assembly.",
    ]
    contract["open_decisions"] = ["The performance unit owns the acting arm and final timing",
                                  "AUSENTE — clearance and visibility replay on the qualified assembly"]



def main():
    cameras = load("CAMERAS.json")
    motion = load("metrics/FROZEN_MOTION.json")["motion"]
    info = load("metrics/package_info.json")
    measured = load("metrics/final_measurement.json")
    shadows = load("metrics/contact_shadows.json")
    phase1 = load("metrics/phase1_motion_sweep.json")
    phase2 = load("metrics/phase2_camera_sweep.json")
    fine = load("metrics/phase2_camera_sweep_fine.json")
    gates = load("GATES.json")
    roles = {"CAM_M": "three-quarter master (continuous, full body)", "CAM_A1": "alternative, stroke side",
             "CAM_A2": "alternative, screen side"}
    historical_source = "metrics/final_measurement.json"
    historical_pin = hashlib.sha256((ROOT / historical_source).read_bytes()).hexdigest()
    cam_out = {}
    for name, spec in cameras["delivered"].items():
        facts = info["cameras"][name]
        row = measured["cameras"][name]
        cam_out[name] = {
            "role": roles[name], "blend_object": name, "collection": "SN_CAMERAS", "animated": False,
            "location_m": facts["location"], "rotation_euler_xyz_rad": facts["rotation_euler_xyz"],
            "rotation_quaternion_wxyz": facts["rotation_quaternion"], "lens_mm": facts["lens"],
            "sensor_width_mm": facts["sensor"], "sensor_fit": facts["fit"], "clip_m": [0.06, 60.0], "dof": False,
            "azimuth_off_tv_normal_deg": spec["theta"], "elevation_deg": spec["elev"],
            "distance_to_target_m": spec["dist"], "target_m": spec["target"], "frame_fit_margins_frac": spec["fit_margins_frac"],
            "measured_1080p": {"revision": "historical_nominal_endpoints", "motion": "PERF_STUB_v1_frozen",
                               "source": historical_source, "source_sha256": historical_pin,
                               **{k: row[k] for k in ("pass", "failed", "stroke_px", "stroke_visible_mm", "stroke_projection_factor",
                                                  "screen_width_factor", "view_angle_off_cap_axis_deg", "hand_visible", "cap_visible",
                                                  "screen_visible", "hand_outline_bg", "cap_outline_bg", "gap_anticipation_px",
                                                  "gap_monotone_frames", "overlap_window_frames", "precontact_clearance_mm",
                                                  "release_clearance_mm", "release_gap_px", "visible_px", "robot_bbox", "tv_bbox")}}}
    rows = {r["name"]: r for r in phase2["rows"] + fine["rows"]}
    controls = {}
    for name, spec in cameras["controls"].items():
        row = rows.get(name)
        controls[name] = {"parameters": {k: spec[k] for k in spec if k in ("lens", "theta", "elev", "dist", "pos", "euler", "fixed")},
                          "pass_under_frozen_motion": None if row is None else row["pass"],
                          "failed": None if row is None else row["failed"], "stroke_px": None if row is None else row["stroke_px"]}
    ax = M.unit(M.CAP_AXIS)
    layout = {
        "schema": "rp4.sn-layout/v1", "unit": "SN-C-LAYOUT", "wave": "STRATEGY_1127B wave C (layout)",
        "status": "Proxy-animatic layout. Cameras, SET, cap mechanism, floor and light rig are delivered; "
                  "the robot motion is a contract stub until the performance unit replaces it.",
        "units": "metres, Z up, world frame of the qualified E2E-SET (TV unchanged in position)",
        "clock": {"fps": 24, "frames": [1, 288], "frame_to_seconds": "(frame - 1) / fps", "markers": info["markers"],
                  "screen_on_frame": 193},
        "render": {"resolution_px": [1920, 1080], "engine_in_package": "CYCLES", "device": "CPU",
                   "denoise": False, "note": "this Blender 4.0.2 build has no OpenImageDenoise; clay previews use 256 samples",
                   "eevee": {"taa_render_samples": 64, "use_gtao": True, "gtao_distance_m": 0.18}},
        "package": {"file": "layout_pkg.blend", "objects": info["objects"], "triangles": info["triangles"],
                    "keyed_objects": info["keyed"], "collections": {k: len(v) for k, v in info["collections"].items()},
                    "active_camera": info["active_camera"], "part_property": "sn_part in {bg,set,screen,body,arm,hand,cap}",
                    "role_property": "sn_role"},
        "cameras": cam_out,
        "rejected_control_cameras": controls,
        "set": {
            "television_and_stand": {"source": "E2E-SET dims, unchanged", "cabinet_bbox_m": [[0.42, 0.364, 0.787], [1.45, 1.024, 1.453]],
                                     "screen_front_plane_y_m": 0.277, "screen_rect_xz_m": [0.552, 0.935, 1.318, 1.379],
                                     "screen_centre_m": [0.935, 0.277, 1.157], "stand_deck_top_z_m": 0.788},
            "cap_mechanism": {
                "author": "SN-C-LAYOUT (independently authored)", "objects": ["PLAY cap", "PLAY glyph", "PLAY housing", "PLAY bracket"],
                "rest_face_centre_m": rounded(M.CAP_REST), "bottomed_face_centre_m": rounded(M.CAP_REST + ax * M.CAP_TRAVEL),
                "axis": rounded(ax), "travel_mm": M.CAP_TRAVEL * 1000, "travel_key_frames": [1, 163, 169, 172, 180],
                "cap_radius_m": M.CAP_R, "cap_length_m": M.CAP_LEN, "lip_plane_y_m": 0.150,
                "exposed_sidewall_mm": {"rest": 50.0, "bottomed": 12.0}, "housing_bore_radius_m": M.COLLAR_BORE,
                "housing_outer_radius_m": M.COLLAR_OUT, "housing_back_y_m": 0.302,
                "bracket_bbox_m": [[lo for lo, _ in M.BRACKET], [hi for _, hi in M.BRACKET]],
                "delta_from_qualified_SET": {"cap_face_centre_z_m": {"qualified": 0.91, "package": 1.05},
                                             "cap_radius_m": {"qualified": 0.139, "package": 0.17},
                                             "pod": "square button enclosure replaced by a round housing on a bracket",
                                             "hand_contact_z_m": {"qualified": 0.91, "package": 0.955},
                                             "travel_m": {"qualified": 0.038, "package": 0.038}}},
            "floor_and_room": {"floor_top_z_m": 0.0, "floor_extent_m": [[-8.0, -7.0], [8.0, 7.0]], "back_wall_y_m": 2.22,
                               "left_wall_x_m": -3.33, "objects": ["Floor", "Back wall", "Left wall", "Back skirting", "Left skirting"]},
            "light_rig": {"objects": info["contact_shadow_lights"], "world_strength": 0.10,
                          "key": {"azimuth_deg": cameras["delivered"]["CAM_M"]["theta"] - 30, "elevation_deg": 50, "power_w": 620, "size_m": 1.0},
                          "fill": {"azimuth_deg": cameras["delivered"]["CAM_M"]["theta"] + 36, "elevation_deg": 22, "power_w": 170, "size_m": 2.6},
                          "rim": {"azimuth_deg": cameras["delivered"]["CAM_M"]["theta"] + 148, "elevation_deg": 46, "power_w": 330, "size_m": 1.3}},
            "contact_shadows": {"measured": shadows["frames"],
                                "acceptance": {"tag": "[TARGET]", "sole_ring_5_40mm_darkening_min": 0.25,
                                               "stand_feet_ring_5_40mm_darkening_min": 0.10}}},
        "freeze_protocol": {
            "phase1_camera_frozen": {"camera": "CAM_M", "camera_spec_sha256": phase1["frozen_camera_sha256"],
                                     "file": "metrics/phase1_motion_sweep.json", "candidates_pass": sum(1 for r in phase1["rows"] if r["pass"] and r["kind"] == "candidate"),
                                     "candidates_total": sum(1 for r in phase1["rows"] if r["kind"] == "candidate"),
                                     "negative_controls_rejected": sum(1 for r in phase1["rows"] if not r["pass"] and r["kind"] == "negative"),
                                     "winner": phase1["winner"]},
            "phase2_motion_frozen": {"motion_sha256": phase2["frozen_motion_sha256"], "file": "metrics/phase2_camera_sweep.json",
                                     "fine_sweep": "metrics/phase2_camera_sweep_fine.json", "cameras_evaluated": len(phase2["rows"]) + len(fine["rows"]),
                                     "controls_rejected": sum(1 for r in phase2["rows"] if not r["pass"] and r["kind"] == "control"),
                                     "search_proxy_band_deg": [45, 55], "selection": cameras["selection_rule"],
                                     "cycles_verification_on_delivered_geometry": {
                                         "beat_gate_sweep": "metrics/cycles_camera_sweep.json (72 cameras)",
                                         "full_gate_candidates": "metrics/cycles_camera_sweep_full.json (10 candidates)",
                                         "band_deg": [44, 52], "history": cameras["selection_history"],
                                         "reserve_passing": cameras.get("reserve_cameras_passing_full_gates", {})}},
            "gates_sha256": measured["gates_sha256"], "gates_file": "GATES.json"},
        "paths": {"exploration": "metrics/exploration"}}

    row = measured["cameras"]["CAM_M"]
    contract = {
        "schema": "rp4.sn-layout-motion-contract/v1", "unit": "SN-C-LAYOUT", "for": "SN-C-PERFORMANCE (Sol)",
        "frozen_camera": "CAM_M", "frozen_camera_sha256": phase1["frozen_camera_sha256"],
        "acting_arm": {"recommended": "L (left side press)",
                       "reason": "under CAM_M the right-arm cross-body family fails gap, overlap-window and negative-space gates; "
                                 "the left-arm side press keeps the glove outside the torso silhouette",
                       "measured": {r["name"]: r["failed"] for r in phase1["rows"] if r["name"].startswith("R_")}},
        "beats": {"plant": 121, "anticipation": 150, "contact": 163, "bottomed": 169, "hold_end": 172, "release": 180,
                  "screen_on": 193, "settle": 205, "last": 288},
        "targets": {"cap_rest_face_centre_m": rounded(M.CAP_REST), "cap_axis": rounded(ax), "cap_travel_m": M.CAP_TRAVEL,
                    "glove_contact_point_m": motion["contact_point"],
                    "glove_bottomed_point_m": rounded(M.HAND_CONTACT + ax * M.CAP_TRAVEL),
                    "floor_plane_z_m": 0.0,
                    "note": "at the contact frame the evaluated acting glove must reach the finite cap front face within 1 mm [TARGET]"},
        "recommended_staging": {"plant_root_xy_m": motion["plant_xy"], "facing_yaw_deg": motion["plant_yaw"],
                                "stance_forward_left_m": motion["stance"], "walk_in_length_m": motion["walk_len"],
                                "walk_in_start_xy_m": rounded(M.start_xy(motion)), "screen_direction": "left to right",
                                "shoulder_to_wrist_line_m": motion["reach_m"], "shoulder_bearing_deg": motion["shoulder_bearing_deg"],
                                "press_twist_deg": motion["press_twist"], "press_lean_deg": motion["press_lean"]},
        "stub_hand_path": {"anticipation_offset_m": motion["antic_offset"], "release_offset_m": motion["release_offset"],
                           "jab": {"frames": [150, 163], "ease_in_power": motion["jab_power"], "straight_run_m": motion["straight_run"]},
                           "glove_orientation": "ready = unit(axis + 0.35 up) at anticipation, aligned to the axis for the straight run",
                           "per_frame_keys": "baked in layout_pkg.blend (SN_PROXY), frames 1..288"},
        "requirements_under_CAM_M": {"tag": "[TARGET]", "source": "GATES.json v2",
                                     "rules": {k: v["value"] for k, v in gates["tags"].items()},
                                     "stub_measured": {k: row[k] for k in ("gap_anticipation_px", "gap_monotone_frames", "overlap_window_frames",
                                                                            "precontact_clearance_mm", "release_clearance_mm", "release_gap_px",
                                                                            "hand_visible", "cap_visible", "screen_visible", "hand_outline_bg")}}}
    production_interface(layout, contract)
    (ROOT / "LAYOUT.json").write_text(json.dumps(layout, indent=1, sort_keys=True) + "\n")
    (ROOT / "MOTION_CONTRACT.json").write_text(json.dumps(contract, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"layout_bytes": (ROOT / "LAYOUT.json").stat().st_size, "contract_bytes": (ROOT / "MOTION_CONTRACT.json").stat().st_size}))


if __name__ == "__main__":
    main()
