"""Record a verified hold, its inputs, diagnostics and command return codes."""
from pathlib import Path
import sys

from gate import (BASE, BASE_RECEIPT, CUES, CUTS, EVIDENCE, LANES, ROOT, RP4,
                  SCENE, SOURCE, STRATEGY, VISIBILITY, read, require, sha, write)
from diagnostic import COMMAND as CONTACT_COMMAND, SHEET as DIAGNOSTIC, ready

WAVE = RP4 / "w_unit_sn_view_u12"
WONDER = LANES.parent / "REV-studio-next/view-u11/review.json"
PACK = {
    WAVE / "ctx.md": "311bb2653b7d98db7bc5b3546591a7d63c46919374e7a6737e9146fdac0f6a88",
    WAVE / "wave/oneshot-inputs/task.md": "ca6698687d9af78ae5e2a7205debc056001749d2d4dfc1cd49f42a1cf6065df5",
}
MISSING = ("take.blend", "take.mp4", "contact-sheet.png", "REVIEW_blind.mp4",
           "KEY_operator.json", "evidence/factory-receipt.json")
STATUS = "HOLD_INSUFFICIENT_SCREEN_AREA"


def publish():
    for path in MISSING:
        require(not (ROOT / path).exists(), f"unexpected candidate artifact during visibility hold: {path}")
    require(ready(), "diagnostic contact sheet is absent or stale")
    gate_paths = {mode: EVIDENCE / f"check-{mode}.json" for mode in ("positive", "negative", "invalid")}
    gates = {mode: read(path) for mode, path in gate_paths.items()}
    codes = {mode: record["rc"] for mode, record in gates.items()}
    require(codes == {"positive": 0, "negative": 1, "invalid": 2}
            and all(record["visibility_sha256"] == sha(VISIBILITY) for record in gates.values()),
            "hold gates are absent, incorrect or stale")
    stats = gates["positive"]["measurements"]
    scope_paths = sorted(EVIDENCE.glob("*-scope.json"))
    scopes = [read(path) for path in scope_paths]
    successful = [row for row in scopes if row["rc"] == 0]
    minimum = min(row["projected_headroom_bytes"] for row in successful) / 1024**3
    refusals = sum("refusal" in row for row in scopes)
    wonder = read(WONDER)
    require(wonder["verdict"] == "ACCEPT", "U11 Wonder acceptance is absent")
    inputs = {
        *PACK, STRATEGY, RP4 / "tools/unit_chain2.sh", RP4 / "CONTEXT_RP4.md",
        RP4 / "out/RP4/RP4_PLAN.md", RP4 / "out/RP4/RP4_UNITS.jsonl",
        SCENE, SOURCE, BASE_RECEIPT, BASE / "evidence/pose-gate.json", WONDER,
        Path(wonder["receipt_path"]), LANES / "view-u10/evidence/factory-receipt.json",
        LANES / "view-u8b/evidence/factory-receipt.json", LANES / "view-u8b/scene.py",
        LANES / "view-u8b/contract.py", CUTS, LANES / "view-u4/cut_rules.py",
        LANES / "view-u2/view.py", LANES / "view-u2/VIEW.md", CUES,
    }
    pins = {str(path): sha(path) for path in sorted(inputs)}
    require(all(pins[str(path)] == expected for path, expected in PACK.items()),
            "context package pin mismatch")
    pre_first, pre_last = stats["pre_cut_frames"]
    later_first, later_last = stats["reaction_frames"]
    width = stats["pre_cut_triangle_width_range_px"]
    height = stats["pre_cut_triangle_height_range_px"]
    rim_width = stats["reaction_approximate_rim_width_range_px"][0]
    distance = stats["reaction_signed_distance_range_m"][0]
    result = f"""# SN-VIEW-U12 · PLAY gets an answer

**{STATUS}.** U11's retained `CINE D · Ignition` exposes the full proposed symbol at frames {pre_first}–{pre_last} for {stats['pre_cut_seconds']:.2f} s [MEASURED]. The projected footprint spans {width[0]}–{width[1]} × {height[0]}–{height[1]} px in the 1920 × 1080 crop [MEASURED]. The inherited press ignition and U8B spill begin at frame 219 [MEASURED].

From frames {later_first}–{later_last}, `CINE E · Reaction` exposes only the curved rim, about {rim_width} px wide, for {stats['reaction_seconds']:.3f} s [MEASURED]. The camera sits {abs(distance)*100:.2f} cm behind the front-glass plane [MEASURED]. The flat surface and proposed symbol each register 0 visible samples across all {stats['reaction_screen_edge_only_frames']} Reaction frames on the 5 px grid [MEASURED]. `CRT front trim` and `CRT glass gasket` block the projected triangle landmarks. [Visibility](evidence/visibility.json) · [U11 diagnostic contact sheet](evidence/contact-sheet.png)

The hold check returned positive 0, negative 1 and invalid 2 [MEASURED]. Its negative contrast is the visible front glass at frame {pre_first} [MEASURED]. The equal-brightness uniform and intact-before-contact controls, candidate predicate replay and audio/frame comparison are **AUSENTE — no inventar**. The preflight stopped before authoring, rendering or editing the incumbent.

The provisional incumbent is `SN-VIEW-U11` (`PASS_TECHNICAL`, Muse Wonder `ACCEPT`, operator blinds pending). Candidate `take.blend`, `take.mp4`, `contact-sheet.png`, `REVIEW_blind.mp4`, `KEY_operator.json`, reviewed candidate and successful factory receipt are **AUSENTE — no inventar**. The U12 row in `RP4_UNITS.jsonl` is **AUSENTE**. The binding is Astra strategy row U12 and the task pack.

Scope attempts {len(scopes)}, admission refusals {refusals}, minimum admitted headroom {minimum:.2f} GiB and contract stubs 0 [MEASURED]. [Hold receipt](evidence/hold-receipt.json) · [Manifest](MANIFEST.json) · [Port contract](PORT.md)

This result covers the supplied SN-VIEW-U12 inputs.
"""
    (ROOT / "RESULT.md").write_text(result)
    receipt = {"schema": "rp4.sn-view-u12.visibility-hold/v1", "unit": "SN-VIEW-U12",
               "status": STATUS, "rc": 1, "candidate_pass": False, "ending_phase": "visibility",
               "incumbent": "SN-VIEW-U11", "incumbent_factory_receipt_sha256": sha(BASE_RECEIPT),
               "incumbent_wonder_review_sha256": sha(WONDER), "incumbent_scene_sha256": sha(SCENE),
               "incumbent_take_sha256": sha(SOURCE), "visibility_sha256": sha(VISIBILITY),
               "diagnostic_incumbent_contact_sheet_sha256": sha(DIAGNOSTIC),
               "measurements": stats, "candidate_artifacts": {},
               "candidate_artifacts_absent": list(MISSING),
               "candidate_negative_controls": {"equal_brightness_uniform": "AUSENTE",
                                               "intact_symbol_before_contact": "AUSENTE"},
               "gates": {mode: {"command": ["./check.sh", mode], "rc": codes[mode],
                                "file": str(path.relative_to(ROOT)), "sha256": sha(path)}
                         for mode, path in gate_paths.items()}}
    write(EVIDENCE / "hold-receipt.json", receipt)
    paths = [path for path in ROOT.iterdir() if path.is_file() and path.name != "MANIFEST.json"]
    paths.extend(path for path in EVIDENCE.iterdir() if path.is_file())
    commands = [{"command": ["python3", "-B", "audit.py"], "rc": read(EVIDENCE / "static.json")["rc"]}]
    commands.extend(scopes)
    commands.append(read(CONTACT_COMMAND))
    commands.extend(receipt["gates"].values())
    commands.append({"command": ["./run.sh"], "rc": receipt["rc"], "ending_phase": "visibility"})
    manifest = {"schema": "rp4.sn-view-u12.manifest/v1", "unit": "SN-VIEW-U12", "status": STATUS,
                "files": {str(path.relative_to(ROOT)): sha(path) for path in sorted(paths)},
                "input_pins": pins, "commands": commands,
                "candidate_artifacts_absent": list(MISSING),
                "scope_attempts": len(scopes), "scope_refusals": refusals}
    write(ROOT / "MANIFEST.json", manifest)
    print(f"{STATUS}: verified visibility hold and incumbent diagnostic")
    return receipt["rc"]


if __name__ == "__main__":
    try:
        sys.exit(publish())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
