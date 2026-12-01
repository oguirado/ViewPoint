"""Read back the final lane gates and seal the exact deliverables."""
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
OUT = ROOT/"evidence"
COMMANDS = []


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value,indent=2,sort_keys=True)+"\n",encoding="utf-8")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verified_panel_movies(candidate_sha):
    try:
        path = OUT/"panel-movies/PACKS.json"
        registry = load(path)
        packs = registry["packs"]
        if (registry["candidate_sha256"] != candidate_sha or len(packs) != 2
            or {row["route"] for row in packs.values()} != {"articulated","incumbent"}
            or len({row["sha256"] for row in packs.values()}) != len(packs)):
            return False
        runner = ROOT.parent/"review-protocol/rp_review.py"
        for identifier,row in packs.items():
            pack = ROOT/"panel/packs"/identifier
            movie = load(path.parent/f"{row['route']}.json")
            original = ROOT/movie["movie"]
            sha = row["sha256"]
            expected = ["/usr/bin/python3", "-IB", str(runner), "verify", "--pack", str(pack),
                        "--movie", str(original), "--sha256", sha]
            if (ROOT/row["pack"] != pack or movie["candidate_sha256"] != candidate_sha
                or movie["sha256"] != sha or digest(original) != sha or digest(pack/"movie.mp4") != sha
                or not any(cmd["rc"] == 0 and cmd["argv"] == expected for cmd in registry["commands"])):
                return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def execute(command):
    result = subprocess.run(command,cwd=ROOT,text=True,capture_output=True,check=False)
    COMMANDS.append({"argv":command,"rc":result.returncode})
    return result


def call_check():
    completed = {mode:execute(["./check.sh",mode]) for mode in ("positive","negative","invalid")}
    for mode,result in completed.items():
        (OUT/f"check-{mode}.json").write_text(result.stdout,encoding="utf-8")
        (OUT/f"check-{mode}.rc").write_text(f"{result.returncode}\n",encoding="utf-8")
    return {mode:result.returncode for mode,result in completed.items()}


def seal():
    result = subprocess.run([sys.executable,"-IB",str(ROOT/"seal.py")],cwd=ROOT,check=False)
    if result.returncode:
        raise RuntimeError(f"sealing failed with rc {result.returncode}")


def write_fit(model, result, fit):
    stops = {name:row["hard_stop_grid"] for name,row in result["joints"].items()}
    texture_lineage = load(ROOT/"INPUT_PINS.json")["appearance_ids"]
    internals = sum(row["triangles"] for name,row in result["mesh_topology"].items()
                    if name.split(" | ")[-1] in {"ball","socket","rear bearing boss","keyed stem",
                                                  "fixed ball mount","fixed socket mount"})
    write(ROOT/"FIT_CONTRACT.json",{
        "unit":"SN-C-JOINT","candidate_sha256":result["candidate_sha256"],
        "measurement_tag":"[MEASURED]","fit":model["fit"],"scene_scale":{
            "meters_per_blender_scene_unit":result["scene_scale_length"],
            "binding":"declared by the frozen SET. Real-world source-object scale is AUSENTE."},
        "rest_bind":result["rest_bind"],"bind_semantics":{
            "evaluated_parent":"bone world transform via COPY_TRANSFORMS", "parent_inverse":"identity",
            "skin":"rigid bone-local meshes; protected sole parent adds its keyed suspension transform",
            "degrees_of_freedom":"two axes of spherical swing bounded by the retaining mouth, plus axial twist",
            "matched_motion":"frozen run-mck55gvf sampled at integer and quarter SET frames"},
        "pivots":model["joints"],"physical_stop_readback":stops,"sole_patches":{
            "floor_contact":result["soles"],"attachment_depth":fit["sole_dynamic_attachment"],
            "authored_suspension":model["sole_suspension"],"sole_objects":model["soles"],
            "qualification":"Fit follows archived stance labels. Contact samples alone cannot establish attachment."},
        "physical_stop_measurement":{
            "scope":"Triangle intersections across the listed retaining parts and the immediate moving armor.",
            "method":"Start aligned with the mouth. Sweep the registered azimuth and twist combinations from zero swing, then bisect the first sampled contact interval. Measure the keyed stem against the socket separately.",
            "pass_rule":"The keyed stem against the socket must be the first contact, beyond the fitted motion. Any other pair touching at the declared stop also fails.",
            "coverage":"Sampled producer sweep. Independent holdout poses and view verdicts are AUSENTE.",
        },
        "permitted_overlaps":fit["fixed_mount_checks"],"forbidden_moving_pairs":fit["moving_pair_scope"],
        "body_mounts":fit["body_mounts"],
        "body_mount_measurement":"Each socket mount and the original baked torso were tested in evaluated world coordinates at every registered SET subframe. Surface intersection or interior containment witnesses engagement. Each mount was separately displaced clear of the torso and tested again at an intact reference pose.",
        "hip_clearance":model["hip_pocket"],"fork_references":result["fork_tips"],
        "triangles":{"total":result["asset_triangles"],"internals":internals,
                     "exterior":result["asset_triangles"]-internals},
        "packed_atlas_sha256":result["packed_atlas"],"appearance_lineage":texture_lineage})


def report(results=None):
    model = load(ROOT/"ASSEMBLY.json")
    result = load(OUT/"audit-positive.json")
    fit = load(OUT/"exterior-fit.json")
    write_fit(model,result,fit)
    visual_path = OUT/"renders/RENDERS.json"
    visuals = load(visual_path) if visual_path.exists() else None
    joints = list(result["joints"].values())
    stop_probes = [probe for joint in joints for probe in joint["hard_stop_grid"]["probes"]]
    ankle_grid = result["joints"]["R.ankle"]["hard_stop_grid"]
    ankle_contacts = [probe["first_contact_deg"] for probe in ankle_grid["probes"]]
    first_stop_span = (f"{min(ankle_contacts):.3f}–{max(ankle_contacts):.3f}° [MEASURED]"
                       if all(angle is not None for angle in ankle_contacts) else "AUSENTE")
    stop_passes = sum(probe["pairs"] == [joint["hard_stop_grid"]["intended_stop_pair"]]
                      for joint in joints for probe in joint["hard_stop_grid"]["probes"])
    largest_gap = max(row["max_gap_mm"][0] for row in joints)
    smallest_gap = min(row["min_clearance_mm"][0] for row in joints)
    pivot = max(row["max_pivot_mm"][0] for row in joints)
    area = min(row["minimum_contact_area_mm2"][0] for row in result["soles"].values())
    attachments = fit["sole_dynamic_attachment"]
    overlap = min(patch[0] for side in attachments.values() for patch in side["min_engagement_mm"].values())
    travel = max(row["max_travel_mm"][0] for row in attachments.values())
    fork = max(row["maximum_surface_error_mm"] for row in result["fork_tips"].values())
    open_edges = sum(row["nonmanifold_edges"] for row in result["mesh_topology"].values())
    triangles = load(ROOT/"FIT_CONTRACT.json")["triangles"]
    resolved = sum(row["engaged"] for row in fit["fixed_mount_checks"])
    body = fit["body_mounts"]
    engaged = sum(row["engaged_samples"] for row in body.values())
    detached = sum(bool(row["detached_control"] and row["detached_control"]["observed_rejections"])
                   for row in body.values())
    moving_failures = len(fit["moving_pair_intersections"])
    proof = "AUSENTE"
    render_cost = "Matched rendering cost AUSENTE."
    if visuals and visuals["candidate_sha256"] == result["candidate_sha256"]:
        projected = max(row["max_projected_lip_gap_mm"] for row in visuals["entries"] if "max_projected_lip_gap_mm" in row)
        coverage = {(row["set_frame"], row["joint"]) for row in visuals["entries"] if row["kind"] == "sweep"}
        excursion = {(row["max_swing_deg"][1],name) for name,row in result["joints"].items()}
        proof = (f"{len(visuals['entries'])} PNGs and {len(visuals['set_anchor_frames'])} SET pairs. "
                 f"Maximum excursion covered for {len(excursion & coverage)}/{len(excursion)} joints. "
                 f"Largest projected lip separation {projected:.3f} mm across the registered views [MEASURED].")
        times = {route:sum(row["seconds"] for row in visuals["entries"] if row["route"] == route)
                 for route in ("articulated", "incumbent")}
        render_cost = f"Matched still rendering took {times['articulated']:.1f} s articulated and {times['incumbent']:.1f} s incumbent [MEASURED]."
    state = "Technical PASS" if results and results["positive"] == 0 and results["negative"] == 1 else "HOLD"
    gate = "AUSENTE" if results is None else ", ".join(f"{mode} rc {rc}" for mode,rc in results.items())+" [MEASURED]"
    if results and results["positive"] == 2:
        gate += f". {load(OUT/'check-positive.json')['reason']}"
    replay_paths = [OUT/f"check-replay-{mode}.rc" for mode in ("positive", "negative")]
    if all(path.is_file() and path.with_suffix(".json").is_file()
           and load(path.with_suffix(".json")).get("candidate_sha256") == result["candidate_sha256"]
           for path in replay_paths):
        fresh = "/".join(path.read_text().strip() for path in replay_paths)
        gate += f". Fresh Blender reopen positive/negative {fresh} [MEASURED]"
    panel = ("Both opaque full-speed packs verified against their movie digests [MEASURED]."
             if verified_panel_movies(result["candidate_sha256"]) else "Current panel verification AUSENTE.")
    scope_files = [path for label in ("stops-build-final","stops-media","stops-measure-final")
                   if (path := OUT/f"pipeline-{label}.scope.json").is_file() and load(path)["rc"] == 0]
    headroom = min((load(p)["admission"]["projected_headroom_bytes"]/1024**3 for p in scope_files),default=None)
    headroom_text = "AUSENTE" if headroom is None else f"{headroom:.2f} GiB [MEASURED]"
    build = load(OUT/"author-c.pipeline.json") if (OUT/"author-c.pipeline.json").exists() else None
    build_text = "AUSENTE" if build is None or build["rc"] else f"{build['wall_seconds']:.1f} s [MEASURED]"
    fresh_reviewer = OUT/"review-harness/commands.json"
    reviewed = load(fresh_reviewer) if fresh_reviewer.is_file() else {}
    review_notes = "Final revision replay AUSENTE. The previous review ran positive rc 0 and negative rc 1 [CITED]."
    if (reviewed.get("candidate_sha256") == result["candidate_sha256"]
            and reviewed.get("gate_sha256") == digest(ROOT/"gate.py")):
        review_notes = ", ".join(f"{row['mode']} rc {row['rc']}" for row in reviewed["commands"]) + " [MEASURED]."
    contrast_path = OUT/"revision-render.json"
    contrast = "Maximum-swing PNG deletion control AUSENTE."
    if contrast_path.is_file() and load(contrast_path).get("candidate_sha256") == result["candidate_sha256"]:
        omission = load(contrast_path)["commands"][0]
        contrast = (f"Removing the left shoulder maximum-swing pair at SET {omission['omitted_max_swing_frame']:g} "
                    f"returned positive rc {omission['rc']} while preserving the clearance view at "
                    f"SET {omission['retained_minimum_clearance_frame']:g} [MEASURED].")
    panel_scope = OUT/"revision-panel-scope.json"
    scope_note = "Final scoped panel replay AUSENTE."
    if panel_scope.is_file():
        replay = load(panel_scope)
        check = replay["commands"][0]
        if replay.get("candidate_sha256") == result["candidate_sha256"] and check["rc"] == 0:
            scope_note = (f"Scoped panel check-only verified both movies at inherited niceness "
                          f"{check['entry_niceness']} [MEASURED].")
    text = f"""# SN-C-JOINT · GemDroid Wave B

**{state}.** `GemDroid-template.blend` replays the exact frozen `run-mck55gvf` motion, clock, SET camera, lighting and cap. The archived comparator was `PASS_LIVE_RENDER`, historically `REJECT`, production `WITHHELD` [CITED].

| Gate | Result |
|---|---|
| Exterior and internals | {triangles['total']:,} triangles ({triangles['exterior']:,} exterior and {triangles['internals']:,} internal) and {open_edges} nonmanifold edges [MEASURED]. At most 32,000 triangles [TARGET]. The angled torso closure retained {100*result['torso_exterior_volume_retained_fraction']:.2f}% of the pre-clearance volume and preserved both fork-tip landmarks within {fork:.3f} mm [MEASURED]. |
| Articulation | {len(joints)} bearings at {result['sample_count']:,} poses. Radial clearance {smallest_gap:.3f}–{largest_gap:.3f} mm and maximum pivot offset {pivot:.5f} mm [MEASURED]. The keyed stem met the socket first in {stop_passes}/{len(stop_probes)} registered directions [MEASURED]. Right ankle first contact was {first_stop_span}. |
| Mounts and plant | {resolved}/{len(fit['fixed_mount_checks'])} neutral engagements. The shoulder and hip socket mounts engaged the baked torso at {engaged:,}/{len(body)*fit['pose_samples']:,} mount/pose samples. Rejected {detached}/{len(body)} detached mounts. Intersections on {moving_failures}/{len(fit['moving_pair_scope'])} forbidden moving interfaces. Minimum floor patch {area:,.1f} mm², minimum boot-to-tread overlap {overlap:.3f} mm and maximum travel {travel:.3f} mm [MEASURED]. |
| Matched images | {proof} |
| Lane checks | {gate}. |
| Review harness replay | {review_notes} |

Assisted fitting rerouted the wrist and ankle ball mounts, relieved the right elbow and knee mounts, and refit the hip, knee and right ankle bosses. The former right ankle ball mount hit its socket before the keyed stem. The new inward-mounted ankle control fails while its stem-only bracket passes. The prior fit raised the right hip socket mount tip by 55 mm [TARGET] for torso attachment. The packed PBR atlas, authored heel and forefoot patches, and frozen scene registration were preserved. Fork-tip readback used an author-selected 5 mm tolerance [TARGET] and a crushed-tip control. The scoped author run took {build_text}. {render_cost} Minimum projected RAM headroom was {headroom_text}. Original manual fit labor and end-to-end comparator cost are AUSENTE.

{contrast} {panel} {scope_note} The scoped depth-zero entry requires sealed movie-first accounts and rejects image-only accounts in the scripted contrast [MEASURED]. Independent held-out pose and pixel verdicts are **AUSENTE**. Production remains `WITHHELD`. The observations above are scoped to the pinned archived SET and delivered prototype.

[Astra baseline](evidence/astra-review-baseline/review.json) · [Astra follow-up](evidence/astra-review-followup.json) · [Astra stop and niceness findings](evidence/astra-review-stops/review.json)

[Prototype](GemDroid-template.blend) · [Fit and bind](FIT_CONTRACT.json) · [Inputs](INPUT_PINS.json) · [Manifest](MANIFEST.json) · [Panel handoff](panel/README.md)
"""
    (ROOT/"RESULT.md").write_text(text,encoding="utf-8")


def main():
    visual_path = OUT/"renders/RENDERS.json"
    if visual_path.exists():
        sheets = execute([sys.executable,"-IB",str(ROOT/"sheets.py")])
        if sheets.returncode:
            raise RuntimeError(sheets.stdout+sheets.stderr)
    report()
    seal()
    results = call_check()
    report(results)
    write(OUT/"finish-commands.json",{"commands":COMMANDS})
    seal()
    final = {mode:execute(["./check.sh",mode]).returncode for mode in ("positive","negative","invalid")}
    if results != final:
        raise RuntimeError(f"sealed check did not reproduce {results}: {final}")
    print(json.dumps(final,sort_keys=True))
    return 0 if final == {"positive":0,"negative":1,"invalid":2} else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError,RuntimeError,ValueError,KeyError) as exc:
        print(json.dumps({"reason":str(exc),"retry_when":"the completed scene evidence is available",
                          "next_command":[sys.executable,"-IB",str(__file__)]}),file=sys.stderr)
        sys.exit(2)
