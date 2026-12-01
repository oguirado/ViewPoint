"""Candidate motions (phase 1) and cameras (phase 2) for SN-C-LAYOUT. All stubs share the beat frames."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from snlayout_model import make_motion  # noqa: E402

MASTER = {"theta": 50.0, "elev": 12.0, "lens": 40.0, "margin": 0.07}
R_STANCE = {"R": (-0.20, -0.19), "L": (0.20, 0.19)}
R_BASE = {"arm": "R", "stance": R_STANCE, "shoulder_bearing_deg": 250.0, "press_twist": 16.0, "antic_twist": -7.0,
          "press_lean": (4.0, -5.0), "antic_offset": (0.02, -0.26, 0.10), "release_offset": (-0.03, -0.30, 0.10)}
L_BASE = {"plant_yaw": -25.0, "reach_m": 0.40}


def master_spec():
    import sweep
    cache = {}
    spec = sweep.fit_camera(make_motion(**L_BASE), MASTER["theta"], MASTER["elev"], MASTER["lens"],
                            cache=cache, margin=MASTER["margin"], name="CAM_M")
    spec["kind"] = "master"
    return spec


def phase1_motions():
    out = []

    def add(name, kind, **over):
        motion = make_motion(**over)
        motion["name"] = name
        out.append({"name": name, "kind": kind, "motion": motion})

    # --- staging candidates: left-arm side press
    add("L_a_reach40_yaw-25", "candidate", **L_BASE)
    add("L_b_reach32_yaw-25", "candidate", plant_yaw=-25.0, reach_m=0.32)
    add("L_c_reach34_yaw-15", "candidate", plant_yaw=-15.0, reach_m=0.34)
    add("L_d_reach34_yaw-35", "candidate", plant_yaw=-35.0, reach_m=0.34)
    add("L_e_reach30_yaw-25_bearing215", "candidate", plant_yaw=-25.0, reach_m=0.30, shoulder_bearing_deg=215.0)
    add("L_f_reach34_yaw-25_bearing190", "candidate", plant_yaw=-25.0, reach_m=0.34, shoulder_bearing_deg=190.0)
    # --- staging candidates: right-arm cross-body press (incumbent family)
    add("R_a_reach40_yaw52", "candidate", plant_yaw=52.0, reach_m=0.40, **R_BASE)
    add("R_b_reach36_yaw30", "candidate", plant_yaw=30.0, reach_m=0.36, **R_BASE)
    add("R_c_reach38_yaw70", "candidate", plant_yaw=70.0, reach_m=0.38, shoulder_bearing_deg=235.0,
        stance=R_STANCE, arm="R", press_twist=10.0, antic_twist=-7.0, press_lean=(4.0, -5.0),
        antic_offset=(0.02, -0.26, 0.10), release_offset=(-0.03, -0.30, 0.10))
    # --- timing and release on the base staging
    add("T_fast_jab", "candidate", jab_power=2.6, **L_BASE)
    add("T_slow_jab", "candidate", jab_power=1.3, **L_BASE)
    add("T_short_anticipation", "candidate", antic_frame=157, antic_ramp=9.0, **L_BASE)
    add("R_far_release", "candidate", release_offset=(-0.08, -0.44, 0.10), **L_BASE)
    # --- negative controls
    add("N_hover_before_contact", "negative", hover_frames=6, hover_gap=0.001, **L_BASE)
    add("N_lingering_release", "negative", release_offset=(-0.03, -0.05, 0.0), **L_BASE)
    add("N_merged_anticipation", "negative", antic_offset=(-0.03, -0.07, 0.02), **L_BASE)
    add("N_centred_cover", "negative", contact_point=[0.22, 0.10, 1.08], **L_BASE)
    add("N_decelerating_creep", "negative", jab_power=0.8, **L_BASE)
    add("L_g_yaw-35_fast", "candidate", plant_yaw=-35.0, reach_m=0.34, jab_power=2.4)
    add("L_h_yaw-35_fast_wide_antic", "candidate", plant_yaw=-35.0, reach_m=0.34, jab_power=2.4,
        antic_offset=(-0.06, -0.36, 0.12))
    add("L_i_yaw-40_fast_wide_antic", "candidate", plant_yaw=-40.0, reach_m=0.34, jab_power=2.4,
        antic_offset=(-0.06, -0.36, 0.12))
    return out


def phase2_cameras(motion):
    import sweep
    cache = {}
    specs = []
    for lens in (35.0, 40.0, 50.0):
        for theta in (38.0, 44.0, 50.0, 56.0, 62.0):
            for elev in (8.0, 12.0, 18.0):
                name = f"GRID_t{int(theta)}_e{int(elev)}_f{int(lens)}"
                specs.append(sweep.fit_camera(motion, theta, elev, lens, cache=cache, margin=0.07, name=name))
    specs.append(sweep.fit_camera(motion, 50.0, 40.0, 40.0, cache=cache, margin=0.07, name="CTRL_HIGH_e40") | {"kind": "control"})
    specs.append(sweep.fit_camera(motion, 72.0, 12.0, 40.0, cache=cache, margin=0.07, name="CTRL_SIDE_t72") | {"kind": "control"})
    specs.append(sweep.fit_camera(motion, 50.0, 12.0, 40.0, cache=cache, margin=-0.03, name="CTRL_CROPPED") | {"kind": "control"})
    specs.append(sweep.fit_camera(motion, 24.0, 11.0, 49.0, cache=cache, margin=0.07, name="CTRL_FRONTAL_t24") | {"kind": "control"})
    specs.append({"name": "CTRL_INCUMBENT_PRESS_STATIC", "kind": "control", "lens": 49.0, "pos": [2.28, -4.83, 2.03],
                  "euler": [1.364608, 0.0, 0.427663]})
    specs.append({"name": "CTRL_INCUMBENT_WIDE_KEYED", "kind": "control", "lens": 38.0, "pos": [2.42, -5.6, 2.06],
                  "euler": [1.384178, 0.0, 0.397454], "fixed": False})
    return specs
