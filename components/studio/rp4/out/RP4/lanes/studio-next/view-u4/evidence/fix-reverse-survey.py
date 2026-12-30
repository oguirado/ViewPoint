"""Measure center-ray blockers across the reverse side of the action axis."""
from collections import Counter
import itertools
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import scene


def main():
    row, graph, base = scene.snapshot(203)
    pack = scene.geometry(row, graph, hand=True)
    cx, cy = pack["cap"][:2]
    origin = scene.root_position(row)
    blockers, visible_by_pose, failures = Counter(), Counter(), Counter()
    survivors = []
    for radius, heading, z in itertools.product(
            (.22, .30, .42, .55, .72, .95, 1.25, 1.6, 2., 2.6, 3.2),
            range(0, 360, 5), (.36, .50, .64, .78, .92, 1.06, 1.20, 1.34, 1.48, 1.62, 1.80, 2., 2.25, 2.55, 2.85)):
        angle = math.radians(heading)
        x, y = cx + radius * math.cos(angle), cy + radius * math.sin(angle)
        if scene.signed_axis({"axis_root": origin, "play_world": pack["cap"], "camera_world": (x, y, z)}) <= .03:
            continue
        basic = (x, y, z, 32., 780., 540.)
        view = scene.candidate_view(base, pack["cap"], 203, basic)
        hit = scene.visible(scene.SCENE, graph, view, pack["cap"])["first_hit"]
        if hit not in scene.CAP_MESHES:
            blockers[str(hit)] += 1
            continue
        visible_by_pose[(radius, heading)] += 1
        for lens, film_y in itertools.product((24., 32., 40., 48., 55.), (400., 520., 640.)):
            candidate = (x, y, z, lens, 780., film_y)
            view = scene.candidate_view(base, pack["cap"], 203, candidate)
            proof = scene.observation(view, graph, pack, scene.CAP)
            reach = proof["reach_to_play_dx_px"]
            if reach is None or reach > -22:
                failures["projected reach"] += 1
                continue
            quick = scene.contact_framing(view, graph, pack, scene.axial_depth(view, pack["cap"]), 8.)
            rejection = scene.framing_failures(quick, check_near=False)
            if rejection:
                failures.update(rejection)
                continue
            survivors.append((radius, heading, candidate))
    print(json.dumps({"blockers": blockers, "visible_by_pose": [[*k, v] for k, v in visible_by_pose.items()],
                      "framing_failures": failures, "survivors": survivors}), flush=True)


if __name__ == "__main__":
    main()
