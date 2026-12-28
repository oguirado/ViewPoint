"""Reopen and decode the qualified replay candidate and publish its technical receipt."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from delivery import (COMMANDS, FULL_MISS, MISS, OUTPUT, QUALIFIED_ARTIFACTS, REPORT, TAKE, Refused,
                      clock, digest, optical_transition, package_review, qualified_proof, read, require, screen_luma)
from qualified import CLAY_SCENES


def main():
    proof = qualified_proof()
    require(proof is not None, "qualified_replay_stage_required")
    hit, miss = (read(REPORT / f"qualified_{mode}.json") for mode in ("final", "miss"))
    require(all(row["status"] == "PASS" and row["mode"] == mode
                and row["assembly_sha256"] == proof["assembly_sha256"]
                and row["clay_movie_sha256"] == proof["clay_movie_sha256"]
                and row["clay_scene_sha256"] == proof["clay_scene_sha256"][CLAY_SCENES[mode]]
                for mode, row in (("final", hit), ("miss", miss))),
            "qualified_geometry_binding_mismatch")
    covered = read(REPORT / "qualified_covered.json")
    require(covered["status"] == "REFUSED" and covered["reason"] == "qualified_press_occluded" and
            covered["contact_scene_frames"] == hit["contact_scene_frames"] and
            covered["powered_scene_frames"] == hit["powered_scene_frames"] and
            covered["events"]["195"]["cap_visible_samples"] == 0 and
            covered["events"]["195"]["cap_travel_m"] == hit["events"]["195"]["cap_travel_m"],
            "qualified_cover_control_unverified")
    require(miss["contact_scene_frames"] == miss["powered_scene_frames"] == [] and
            miss["max_cap_travel_m"] < .001 and miss["miss_min_gap_m"] > .125, "qualified_miss_geometry_unverified")
    streams = {"hit": clock(TAKE, 288), "miss_full": clock(FULL_MISS, 288), "miss_crop": clock(MISS, 48)}
    light, roi = screen_luma(TAKE, 288, hit["screen_uv"])
    dark, _ = screen_luma(MISS, 48, miss["screen_uv"])
    baseline = sum(light[170:185])/15
    require(max(dark)-baseline < 12, "qualified_miss_screen_lit")
    first = optical_transition(light, baseline, 1, hit["first_lit_scene_frame"])
    doc = {"unit": "SN-C-PERF", "status": "PASS", "scope": "qualified replay technical",
           "blind_verdict": "AUSENTE", "independent_stance": "AUSENTE", "clock": streams,
           "inputs": proof, "video_sha256": digest(TAKE), "miss_sha256": digest(MISS),
           "first_lit_scene_frame": first, "screen_roi": roi, "screen_off_mean_8bit": baseline,
           "commands": COMMANDS,
           "outputs": {"movie": {"path": TAKE.name, "sha256": digest(TAKE)}},
           "artifacts": {name: digest(OUTPUT/name) for name in QUALIFIED_ARTIFACTS}}
    print(json.dumps(package_review(doc), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError, Refused) as error:
        print(json.dumps({"reason": str(error), "retry_when": "after resolving the replay evidence",
                          "next_command": ["./replay-qualified.sh", "preflight"]}, sort_keys=True))
        sys.exit(1 if isinstance(error, Refused) else 2)
