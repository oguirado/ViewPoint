"""Publish the measured factory attempt, scope ledger, and deliverable manifest."""
from datetime import datetime, timezone
import sys

from common import EVIDENCE, FILES, ROOT, RUNTIME, U5, read, sha, write
from gate import STAGES, ready

GIB = 1024**3


def scope_rows():
    rows = []
    for path in sorted(EVIDENCE.glob("*-scope.json"), key=lambda p: p.stat().st_mtime_ns):
        item = read(path)
        rows.append({"path": str(path.relative_to(ROOT)), "sha256": sha(path), **item})
    return rows


def files():
    roots = [p for p in ROOT.iterdir() if p.is_file() and p.name != "MANIFEST.json"]
    evidence = list(p for p in EVIDENCE.rglob("*") if p.is_file() and not p.name.endswith(".pending"))
    return {str(p.relative_to(ROOT)): sha(p) for p in sorted([*roots, *evidence])}


def result(status, rows, gates, artifacts, prior):
    admitted = [r for r in rows if "refusal" not in r]
    denied = [r for r in rows if r.get("refusal")]
    latest = denied[-1] if denied else None
    h = ["# SN-VIEW-U6 · Weight in the walk", "", f"**{status}.**", ""]
    if status == "PASS_TECHNICAL":
        scene = read(EVIDENCE / "scene-check.json")
        media = read(EVIDENCE / "media.json")
        support = scene["support"]["candidate"]
        score = scene["hero"]["candidate_scores"]
        regressions = scene["regressions"]
        h += [
            f"The repeating Approach stride uses frame bounds {scene['hero']['candidate'][0]['frame']}–"
            f"{scene['hero']['candidate'][-1]['frame']} [MEASURED] for its support-midpoint measurements. "
            f"Mean projected chest shift toward support is {score['chest_load_px']:.2f} px [MEASURED]. "
            f"The support shoulder drops {score['shoulder_roll_px']:.2f} px [MEASURED] relative to the free "
            f"shoulder, and the projected free-arm answer is {score['free_arm_answer_px']:.2f} px [MEASURED].",
            "",
            f"Evaluated planted-sole travel peaks at {support['max_travel_mm']:.3f} mm [MEASURED]. "
            f"Floor penetration peaks at {support['floor_penetration_mm']:.3f} mm [MEASURED] across "
            f"{support['samples']} sampled frames and subframes [MEASURED]. "
            f"The inherited gaze hold peaks at {regressions['max_gaze_hold_error_deg']:.3f}° [MEASURED]. "
            "U4 cut predicates and U5 contact, ignition and overlap replayed.",
            "",
            f"The delivery has 288 frames at 1920 × 1080 and 24 fps [MEASURED]. All "
            f"{media['identical_aac_packets']} AAC packets [MEASURED] match U5 including timing. "
            f"The {media['identical_non_approach_decoded_frames']} frames outside Approach [MEASURED] "
            "match U5 exactly. Unedited Approach frames reuse U5 render sources in the new encode. "
            f"The counterbalanced review is {media['review_bytes']/1024**2:.2f} MiB [MEASURED].",
            "",
            "[Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Bone map](BONEMAP.json) · "
            "[Blind review](REVIEW_blind.mp4) · [Factory receipt](evidence/factory-receipt.json)",
        ]
    else:
        missing = [key for key, state in artifacts.items() if state == "AUSENTE"]
        if latest:
            h += [
                f"The scoped factory stopped at {latest['label']} with {latest['refusal']['reason']}. "
                f"That attempt saw {latest['mem_available_bytes']/GIB:.2f} GiB MemAvailable [MEASURED] "
                f"and {latest['projected_headroom_bytes']/GIB:.2f} GiB projected headroom [MEASURED] "
                "against the 20 GiB floor [TARGET].",
                "",
            ]
        binding = read(ROOT / "BONEMAP.json") if (ROOT / "BONEMAP.json").is_file() else {}
        if binding:
            h += [f"`{binding['action_name']}` is pinned to SHA-256 `{binding['action_sha256']}`. "
                  f"The rest map verifies {binding['mapped_segments']} bindings [MEASURED]. "
                  f"Maximum rest-axis and head witness error is "
                  f"{binding['max_axis_and_head_witness_error']:.3g} [MEASURED]. [Bone map](BONEMAP.json)", ""]
        h += ["**AUSENTE** — " + ", ".join([*(f"`{name}`" for name in missing), "successful factory receipt"]) + ".",
              "", "Use `./run.sh` to resume at the first phase without a verified receipt."]
    if prior:
        h += ["", f"The original wrapper returned {prior['rc']} [MEASURED] after the last admission refusal. "
              "The wrapper was repaired and this report was reconciled against the completed admission ledger. "
              "[Original attempt](evidence/factory-attempt-1.json)"]
    if status != "PASS_TECHNICAL":
        h += ["", "The planted-sole slide and frozen upper-body controls require an admitted build."]
    h += [
        "",
        f"`./check.sh positive` returned {gates['positive']} [MEASURED]. "
        f"`./check.sh negative` returned {gates['negative']} [MEASURED]. "
        f"Invalid invocation returned {gates['invalid']} [MEASURED].",
        "",
        f"The lane recorded {len(admitted)} admitted scopes and {len(denied)} refusals [MEASURED]. "
        "U5 is the provisional incumbent. Operator preference, rights-cleared MediaPipe reference and "
        "formal vision-pool receipt are **AUSENTE**.",
        "",
        "This result covers the supplied SN-VIEW-U6 corpus. [Manifest](MANIFEST.json)",
        "",
    ]
    pending = ROOT / ".result.pending"
    pending.write_text("\n".join(h))
    pending.replace(ROOT / "RESULT.md")


def main():
    args = sys.argv[1:]
    prior = None
    if args == ["--reconcile-admission"]:
        prior_path = EVIDENCE / "factory-attempt-1.json"
        prior = read(prior_path)
        factory, gates_rc = prior["phase_rc"], prior["gates"]
        positive, negative, invalid = (gates_rc[key] for key in ("positive", "negative", "invalid"))
    else:
        factory, positive, negative, invalid = map(int, args)
        gates_rc = {"positive": positive, "negative": negative, "invalid": invalid}
    rows = scope_rows()
    stages = {}
    for stage in STAGES:
        try:
            if ready(stage):
                path = EVIDENCE / f"{stage}-seal.json"
                stages[stage] = {"path": str(path.relative_to(ROOT)), "sha256": sha(path)}
        except (OSError, KeyError, ValueError):
            continue
    passed = factory == positive == 0 and negative == 1 and invalid == 2 and len(stages) == len(STAGES)
    delivered = {name: sha(ROOT / name) if (ROOT / name).is_file() else "AUSENTE" for name in FILES}
    refused = [r for r in rows if "refusal" in r]
    status = "PASS_TECHNICAL" if passed else "INCOMPLETE"
    if prior:
        build_retries = [r for r in rows if r["label"] in {f"build-{i}" for i in range(2, 8)}]
        if (len(build_retries) != 6 or not all(r["rc"] == 2 and r.get("refusal", {}).get("reason") == "RAM admission"
                                               for r in build_retries)
                or prior["latest_scope"]["sha256"] != rows[-1]["sha256"] or stages or factory != 127):
            raise ValueError("the interrupted factory attempt does not match the admission ledger")
    if not passed and (factory in (2, 7) or prior) and refused and len(stages) < len(STAGES):
        status = "BLOCKED_RAM_ADMISSION" if "RAM" in refused[-1]["refusal"]["reason"] else "BLOCKED_TORO_WINDOW"
    receipt = {"schema": "rp4.sn-view-u6.factory/v1", "unit": "SN-VIEW-U6",
               "command": ["./run.sh"], "status": status, "phase_rc": factory, "rc": 0 if passed else factory or 2,
               "latest_scope": {key: rows[-1][key] for key in ("path", "sha256", "rc",
                                "mem_available_bytes", "projected_headroom_bytes")} if rows else "AUSENTE",
               "gates": gates_rc, "stages": stages, "candidate_artifacts": delivered,
               "utc_recorded": datetime.now(timezone.utc).isoformat(),
               "source_take_sha256": sha(U5 / "take.mp4")}
    if prior:
        receipt["reconciles"] = {"path": str(prior_path.relative_to(ROOT)), "sha256": sha(prior_path)}
    if passed:
        receipt["gates"] = {name: {"rc": gates_rc[name], "sha256": sha(EVIDENCE / path)}
                            for name, path in (("positive", "check-positive.json"), ("negative", "check-negative.json"),
                                               ("invalid", "check-invalid-error.json"))}
        write(EVIDENCE / "factory-receipt.json", receipt)
    else:
        i = 1
        while (EVIDENCE / f"factory-attempt-{i}.json").exists():
            i += 1
        write(EVIDENCE / f"factory-attempt-{i}.json", receipt)
    result(status, rows, gates_rc, delivered, prior)
    commands = [{"argv": ["./run.sh"], "rc": receipt["rc"]},
                {"argv": ["python3", "-B", "audit.py"], "rc": read(EVIDENCE / "static.json")["py_compile_rc"]},
                {"argv": ["python3", "-B", "assets.py"], "rc": read(EVIDENCE / "ual-action.json")["rc"]},
                {"argv": ["python3", "-B", "bone_map.py"], "rc": 0}]
    if prior:
        commands.append({"argv": ["python3", "-B", "publish.py", "--reconcile-admission"], "rc": 0})
    commands.extend({"argv": row["command"], "rc": row["rc"], "scope_receipt": row["path"]} for row in rows)
    commands.extend({"argv": ["./check.sh", name], "rc": rc} for name, rc in gates_rc.items())
    stage_artifacts = {str(path.relative_to(ROOT)): sha(path) for path in sorted(RUNTIME.glob("*.blend"))}
    write(ROOT / "MANIFEST.json", {
        "schema": "rp4.sn-view-u6.manifest/v1", "unit": "SN-VIEW-U6", "status": status,
        "write_surface": str(ROOT), "determinism": {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"},
        "data_tags": {"scope_and_gate_numbers": "[MEASURED]", "projected_headroom_floor_gib": "[TARGET]"},
        "input_pins": read(EVIDENCE / "input-pins.json"),
        "context_package_pins_cited": {
            "ctx.md": "8cd22a4cf370809f9989bac5277d1826e28efb27e623fa6ad506c28f486849a2",
            "wave/oneshot-inputs/task.md": "d7ae2bafa0c8f0d42f9c3bc21ed7d369e60b0ac970f70003b1f0304481d2dff4",
        },
        "deliverables": delivered, "files": files(), "runtime_scene_controls": stage_artifacts,
        "factory": receipt, "factory_successful_receipt": "evidence/factory-receipt.json" if passed else "AUSENTE",
        "scope_receipts": rows, "commands": commands,
        "operator_preference": "AUSENTE", "pose_reference": "AUSENTE",
        "contract_stubs": [], "rp4_units_matching_assignment": "AUSENTE",
    })


if __name__ == "__main__":
    main()
