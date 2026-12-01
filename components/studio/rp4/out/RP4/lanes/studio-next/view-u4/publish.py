"""Write the U4 run report and manifest from measured receipts."""
from media import ROOT, U3, U1B, EVIDENCE, read, sha, write

RP4 = ROOT.parents[2]
CAMPAIGN = ROOT.parents[4]
U2, CONTEXT = ROOT.parent / "view-u2", ROOT.parent / "ctx-view"
REQUIRED = ("take.mp4", "CUTS.json", "contact-sheet.png", "REVIEW_blind.mp4", "KEY_operator.json")
SOURCE_FILES = (
    RP4 / "RP4_PLAN.md", RP4 / "RP4_UNITS.jsonl", CAMPAIGN / "CONTEXT_RP4.md",
    CAMPAIGN / "w_visible/goal_view_u4.md", CAMPAIGN / "w_visible/goal_view_u4_fix.md",
    CONTEXT / "ASTRA_VIEW_STRATEGY_1130.md", *sorted(CONTEXT.glob("CTX_*.md")),
    U3 / "RESULT.md", U3 / "SHOTS.json", U3 / "take.blend", U3 / "take.mp4",
    U3 / "shot_geometry.py", U3 / "measure.py", U3 / "MANIFEST.json",
    U3 / "evidence/geometry.json", U3 / "evidence/check-positive.json", U3 / "evidence/check-negative.json",
    U3 / "evidence/check-positive-command.json", U3 / "evidence/check-negative-command.json",
    U2 / "VIEW.md", U2 / "view.py", U2 / "snapshots.jsonl", U2 / "MANIFEST.json",
    U1B / "RESULT.md", U1B / "MANIFEST.json", U1B / "rest-frame.json",
    U1B / "rig_contract.py", U1B / "scene_adapter.py", U1B / "render_take.py",
    U1B / "take.blend", U1B / "evidence/render-frames.jsonl",
    U1B / "evidence/gate-positive-scene.json", U1B / "evidence/check-positive.json",
    U1B / "evidence/check-negative.json",
)


def report(status, positive, negative, baseline, admission, attempts, static):
    rows = ["# SN-VIEW-U4 · Cut continuity", ""]
    if status == "PASS_TECHNICAL":
        gate = positive["media"]
        rows += [
            "**PASS_TECHNICAL.** Notice establishes the CRT on screen right. Approach holds PLAY through the focus transfer. "
            "The Contact reframe carries the same control and the right hand across the second cut on the inherited action-axis side.",
            "",
            f"PLAY’s position jumps {positive['contact_target_jump_px']:.1f} px [MEASURED] at the second cut, compared with "
            f"{positive['u3_target_jump_px']:.1f} px [MEASURED] in U3. The right wrist travels "
            f"{positive['wrist_travel_toward_play_px']:.1f} px [MEASURED] toward PLAY over the incoming window. "
            "The rig’s earlier PLAY fixation establishes the target before its authored eyeline release. "
            "[Cut table and continuity predicates](CUTS.json) · [Cut pairs](contact-sheet.png)",
            "",
            f"The take contains {gate['frames']} frames [MEASURED] at {' × '.join(map(str, gate['resolution']))} "
            f"and {gate['fps']} fps [MEASURED]. "
            f"All {gate['matching_aac_packets_including_timestamps']} AAC packets [MEASURED] match U3 including their timestamps. "
            f"The {gate['review_segments']} counterbalanced review segments [MEASURED] repeat the same "
            f"{gate['identical_pcm_samples_per_channel_per_segment']:,} PCM samples per channel [MEASURED]. "
            f"The review is {gate['review_bytes']/1024**2:.2f} MiB [MEASURED]. The Contact entry differs from the U3 entry "
            f"by {gate['contact_entry_rgb_mae_8bit']:.2f} mean channel levels [MEASURED]. "
            "[Take](take.mp4) · [Blind review](REVIEW_blind.mp4)",
            "",
            f"Positive returned {positive['rc']} [MEASURED]. Negative returned {negative['rc']} [MEASURED]. "
            f"The reverse camera passed the framing checks on {negative['reverse_framing']['passing_frames']} frames [MEASURED] "
            f"with {negative['reverse_wrist_travel_px']:.1f} px [MEASURED] of signed wrist travel. "
            "The continuity evaluator rejected the axis crossing and direction reversal. "
            "The missing target and degenerate axis returned unresolved. "
            "The axis-reset declaration failed the visible-witness requirement. "
            "[Positive receipt](evidence/check-positive.json) · [Negative receipt](evidence/check-negative.json)",
        ]
    else:
        missing = [item for item in REQUIRED if not (ROOT / item).is_file()]
        absent = ", ".join(f"`{item}`" for item in missing)
        rows += [
            f"**{status}.** " + (f"AUSENTE — {absent}." if missing else "Production evidence remains incomplete."),
            "",
            f"The accepted U3 take has {baseline['source_take']['frames']} frames [MEASURED] at "
            f"{' × '.join(map(str, baseline['source_take']['dimensions']))} and "
            f"{baseline['source_take']['fps']} fps [MEASURED] and {baseline['source_take']['audio_packets']} AAC packets [MEASURED]. "
            "Replaying the U2 view records and U1B rig "
            f"facts reproduced the published PLAY projection within {baseline['maximum_play_projection_delta_vs_u3_px']:.6f} px "
            f"[MEASURED]. PLAY moves {baseline['source_cut_target_jump_px']:.2f} px [MEASURED] across the proposed handoff. "
            "[Baseline replay](evidence/u3-projection-replay.json)",
            "",
        ]
        present = [f"[{item}]({item})" for item in REQUIRED if item not in missing]
        if present:
            rows.extend(("Available deliverables are " + ", ".join(present) + ".", ""))
        if admission:
            rows += [
                f"The latest RAM admission refusal returned {admission['rc']} [MEASURED] with "
                f"{admission['projected_headroom_bytes']/1024**3:.2f} GiB projected headroom [MEASURED] "
                "against the 20 GiB floor [TARGET]. "
                f"[Scope receipt](evidence/{admission['label']}-scope.json)",
                "",
            ]
        rows += [
            f"Positive and negative returned {positive['rc']} and {negative['rc']} [MEASURED]. "
            "The suite requires measured U4 scene and video evidence, including a real reverse camera that satisfies the independent "
            "Contact framing checks. [Positive receipt](evidence/check-positive.json) · [Negative receipt](evidence/check-negative.json)",
        ]
    if attempts:
        steps = [f"[{item['label']}](evidence/{item['label']}.json) rc {item['rc']} [MEASURED]" for item in attempts]
        rows.extend(("", "`./run.sh` attempts were " + ", ".join(steps) + "."))
    if static:
        names = read(EVIDENCE / "fix-name-audit.json")
        rows.extend((
            "",
            f"`py_compile` returned {static[1]['rc']} [MEASURED]. The name audit found "
            f"{len(names['undefined_globals'])} undefined globals [MEASURED] and detected the `CAP_MESHES` removal control. "
            "The Blender probe measured `PLAY Button` and `PLAY triangle` in the upstream scene. "
            "[Name audit](evidence/fix-name-audit.json) · [Blender probe](evidence/cap-mesh-verification-scope.json)",
        ))
    rows += [
        "",
        "A matching `SN-VIEW-U4` RP4 unit row and operator preference are **AUSENTE**. "
        "The pinned U4 strategy supplies the assignment. Contract stubs used as evidence are **AUSENTE**. "
        "[Manifest](MANIFEST.json)",
        "",
        "The supplied SN-VIEW-U4 corpus scopes this report.",
        "",
    ]
    (ROOT / "RESULT.md").write_text("\n".join(rows))


def main():
    positive = read(EVIDENCE / "check-positive.json")
    negative = read(EVIDENCE / "check-negative.json")
    baseline = read(EVIDENCE / "u3-projection-replay.json")
    scope_paths = sorted(EVIDENCE.glob("*-scope.json"), key=lambda path: path.stat().st_mtime_ns)
    scopes = [read(path) for path in scope_paths]
    admission = next((scope for scope in reversed(scopes)
                      if scope["rc"] == 2 and "wall_seconds" not in scope), None)
    attempts = sorted((read(path) for path in EVIDENCE.glob("fix-run-*.json")), key=lambda row: row["attempt"])
    static_path = EVIDENCE / "fix-static-commands.json"
    static = read(static_path)["commands"] if static_path.is_file() else []
    latest_refusals = attempts[-1]["refusals"] if attempts else ()
    if positive["rc"] == 0 and negative["rc"] == 1:
        status = "PASS_TECHNICAL"
    elif any(row["reason"] in {"RAM admission", "RAM checkpoint"} for row in latest_refusals):
        status = "BLOCKED_RAM_ADMISSION"
    else:
        status = "INCOMPLETE"
    report(status, positive, negative, baseline, admission, attempts, static)
    inputs = {str(path): sha(path) if path.is_file() else "AUSENTE — no inventar" for path in SOURCE_FILES}
    original_facts = sorted((U1B / "facts").glob("[0-9][0-9][0-9][0-9].json"))
    inputs.update({str(path): sha(path) for path in original_facts})
    outputs = {}
    files = sorted(path for path in ROOT.iterdir() if path.is_file() and path.name != "MANIFEST.json")
    files += sorted(path for path in EVIDENCE.rglob("*") if path.is_file())
    files += sorted((ROOT / ".runtime/beauty").glob("*.png"))
    for path in files:
        outputs[str(path.relative_to(ROOT))] = sha(path)
    commands = [{"command": item["command"], "rc": item["rc"]} for item in
                [baseline, *scopes, positive, negative]]
    commands.extend(static)
    commands.extend({"command": item["command"], "rc": item["rc"], "receipt": f"evidence/{item['label']}.json"}
                    for item in attempts)
    for path in sorted(EVIDENCE.glob("*encode*.json")):
        row = read(path)
        commands.append({"command": row["command"], "rc": row["rc"]})
    for path in sorted(EVIDENCE.glob("*smoke*.json")):
        row = read(path)
        commands.append({"command": row["command"], "rc": row["rc"]})
    write(ROOT / "MANIFEST.json", {
        "schema": "rp4.sn-view-u4.manifest/v1", "unit": "SN-VIEW-U4", "status": status, "write_surface": str(ROOT),
        "data_tags": {"file_hashes": "MEASURED", "command_return_codes": "MEASURED", "memory": "MEASURED"},
        "context_package_pins_cited": {
            "ctx.md": "5b8161918449ca62bcc348b033e7117816e8c1b4f106c37402e29cc607d4d144",
            "wave/oneshot-inputs/task.md": "30f8e4c75df5efcdba802b3b95ffcf86262425e11d6db1df08f82587c10a9bbb",
        },
        "assignment_strategy": {"file": str(CONTEXT / "ASTRA_VIEW_STRATEGY_1130.md"), "row": "U4", "line": 54},
        "rp4_units_matching_assignment": "AUSENTE — no inventar",
        "vision_pool_contract": "/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/VISION_POOL_CONTRACT.md",
        "upstream_units": {"SN-VIEW-U3": {"technical": "PASS_TECHNICAL", "acceptance": "CITED from task"},
                           "SN-VIEW-U2": {"role": "required projection interface"},
                           "SN-VIEW-U1B": {"technical": "PASS_TECHNICAL", "role": "required face-axis and rig contract"}},
        "determinism": {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"},
        "commands": commands,
        "fix_run_attempts": attempts,
        "gates": {"positive": positive["rc"], "negative": negative["rc"]},
        "scope_receipts": scopes,
        "input_pins": inputs,
        "files": outputs,
        "inventory_scope": "root files, production images and evidence. MANIFEST.json excludes itself.",
        "missing": [item for item in REQUIRED if not (ROOT / item).is_file()],
        "contract_stubs": [], "operator_preference": "AUSENTE — no inventar",
    })


if __name__ == "__main__":
    main()
