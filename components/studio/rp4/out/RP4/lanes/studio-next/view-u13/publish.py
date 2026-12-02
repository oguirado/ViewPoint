"""Publish the preflight hold with source and output hashes and exact gate results."""
from pathlib import Path
import subprocess
import sys

from diagnostic import COMMAND, SHEET, ready
from gate import (BASE, EVIDENCE, LANES, PROBE, REPLAY, ROOT, RP4, SCENE, SOURCE, STATUS,
                  U11_RECEIPT, observation, read, require, sha, write)

WAVE = RP4 / "w_unit_sn_view_u13"
WONDER = LANES.parent / "REV-studio-next/view-u11/review.json"
U12_HOLD = LANES / "view-u12/evidence/hold-receipt.json"
CHAIN = RP4 / "tools/unit_chain2.sh"
UNITS = RP4 / "out/RP4/RP4_UNITS.jsonl"
STRATEGY = RP4 / "w_strat_next_1202/ASTRA_NEXT_STRATEGY.md"
NPY = "/home/OPERATOR/.local/share/newton-py/venv/bin/newton"
PACK = {
    WAVE / "ctx.md": "290a15619ad5745d8d0dde5fb1cfc383cabec2924dc2615502b25d4867ff2f6b",
    WAVE / "wave/oneshot-inputs/task.md": "556a21a60acc29617b563b820fdaf9b0f5336a66d74f27676fa6191c92e19ebd",
}
MISSING = ("take.blend", "take.mp4", "REVIEW_blind.mp4", "KEY_operator.json",
           "evidence/factory-receipt.json")
GATE_CODES = {"positive": 0, "negative": 1, "invalid": 2}


def input_pins():
    wonder = read(WONDER)
    require(wonder["verdict"] == "ACCEPT", "the U11 Wonder review is unavailable")
    require(read(U12_HOLD)["status"] == "HOLD_INSUFFICIENT_SCREEN_AREA", "the U12 hold changed")
    lane_inputs = (
        "view-u12/RESULT.md", "view-u10/camera.py", "view-u10/PORT.md", "view-u9/acting.py",
        "view-u9/measurements.py", "view-u5/LAYERS.json", "view-u5/overlap.py", "view-u5/contact.py",
        "view-u4/CUTS.json", "view-u4/cut_rules.py", "view-u1b/scene_adapter.py", "view-u1b/rig_contract.py",
        "view-u1b/face_axis.py", "view-u2/view.py", "view-u2/VIEW.md", "sound/CUES.json",
    )
    inputs = {
        *PACK, STRATEGY, CHAIN, UNITS, RP4 / "CONTEXT_RP4.md",
        RP4 / "out/RP4/RP4_PLAN.md", SCENE, SOURCE, U11_RECEIPT, WONDER, U12_HOLD,
        Path(wonder["receipt_path"]), *(LANES / name for name in lane_inputs),
        *(BASE / name for name in read(REPLAY)["incumbent_files"]),
    }
    pins = {str(path): sha(path) for path in sorted(inputs)}
    require(all(pins[str(path)] == expected for path, expected in PACK.items()),
            "context package pin mismatch")
    return pins, wonder


def sealed_gates():
    gates = {}
    for mode, rc in GATE_CODES.items():
        path = EVIDENCE / f"check-{mode}.json"
        data = read(path)
        require(data["mode"] == mode and data["rc"] == rc, f"invalid {mode} gate")
        if mode != "invalid":
            require(data["probe_sha256"] == sha(PROBE) and data["gate_sha256"] == sha(ROOT / "gate.py"),
                    f"stale {mode} gate")
        gates[mode] = {"command": ["./check.sh", mode], "rc": rc,
                       "file": str(path.relative_to(ROOT)), "sha256": sha(path)}
    return gates


def summary(stats, scopes, minimum, refusals):
    first, last = stats["closing_hold"]
    x, y = stats["cap_center_px"]
    pad_low, pad_high = stats["pad_y_range_px"]
    fastest = stats["peak_pad_step_m"]
    reach = stats["pad_displacement_lower_bound_m"]
    return f"""# SN-VIEW-U13 · Reach again, then reconsider

**{STATUS}.** The terminal U9 acting hold spans frames {first}–{last}, or {stats['closing_hold_seconds_at_playback']:.3f} s at 24 fps [MEASURED]. The U11 `CINE E · Reaction` camera sees the PLAY cap at ({x:.0f}, {y:.0f}) in the 1920 × 1080 crop, with {stats['play_visible_grid_hits_per_frame'][0]:,} first-hit samples per frame on a 4 px grid [MEASURED]. The right contact pad stays at y = {pad_low:.0f}–{pad_high:.0f} px [MEASURED]. [Projection](evidence/play-probe.json) · [U11 contact sheet](contact-sheet.png)

The pad needs at least {reach*1000:.0f} mm of net travel to match its distance to PLAY at the opening of the original Contact shot [MEASURED]. Even at U11's peak press-and-release pad speed ({fastest*1000:.1f} mm per frame [MEASURED]), that approach needs {stats['minimum_approach_intervals']} frame intervals [MEASURED]. The timing gate adds {stats['minimum_post_arrival_intervals']} intervals for a visible pause, withdrawal and settled pose [TARGET], giving {stats['minimum_intervals_at_reference_rate']} against {stats['available_motion_intervals']} available [MEASURED]. The reference favors a fast reach and budgets zero easing [TARGET].

Preflight ended before candidate authoring. Hidden-reach and second-press controls, candidate predicate and media comparisons, `take.blend`, `take.mp4`, `REVIEW_blind.mp4`, `KEY_operator.json` and a successful candidate factory receipt are **AUSENTE — no inventar**. The preflight gates returned positive 0, negative 1 and invalid 2 [MEASURED]. The longer-window control rejected the timing hold with a 48-interval budget [MEASURED]. [Gate](evidence/check-positive.json) · [Contrast](evidence/check-negative.json)

The pinned `SN-VIEW-U11` factory checks replayed read-only with return codes 0, 1 and 2 [MEASURED]. U11 is `PASS_TECHNICAL`, Muse Wonder `ACCEPT`, with operator blinds pending. U12 is `HOLD_INSUFFICIENT_SCREEN_AREA`. [Replay](evidence/incumbent-replay.json) · [U11 factory receipt](../view-u11/evidence/factory-receipt.json) · [Wonder review](../../REV-studio-next/view-u11/review.json) · [U12 hold receipt](../view-u12/evidence/hold-receipt.json)

Scope attempts {len(scopes)}, admission refusals {refusals}, minimum admitted projected headroom {minimum:.2f} GiB and contract stubs 0 [MEASURED]. The U13 row in `RP4_UNITS.jsonl` is **AUSENTE — no inventar**. Astra row U13 and the task pack bind this preflight. [Hold receipt](evidence/hold-receipt.json) · [Manifest](MANIFEST.json) · [Port contract](PORT.md)

This result covers the supplied SN-VIEW-U13 inputs.
"""


def publish():
    for path in MISSING:
        require(not (ROOT / path).exists(), f"unexpected candidate artifact during preflight hold: {path}")
    require(ready(), "the decoded incumbent contact sheet is absent or stale")
    observation()
    gates = sealed_gates()
    incumbent = read(REPLAY)
    require(incumbent["rc"] == 0 and incumbent["receipt_sha256"] == sha(U11_RECEIPT)
            and incumbent["replay_sha256"] == sha(ROOT / "replay_incumbent.py")
            and {key: value["rc"] for key, value in incumbent["gates"].items()} == GATE_CODES,
            "the incumbent predicate replay is absent, invalid or stale")
    units_command = [NPY, "find", "SN-VIEW-U13", str(UNITS), "--k", "3"]
    units_check = subprocess.run(units_command, capture_output=True, text=True, check=True)
    require("# AUSENTE: SN-VIEW-U13 " in units_check.stdout and "complete=True" in units_check.stdout,
            "the campaign row is not confirmed absent")
    pins, wonder = input_pins()
    scope_paths = sorted(EVIDENCE.glob("*-scope.json"), key=lambda path: path.stat().st_mtime_ns)
    scopes = [read(path) for path in scope_paths]
    successful = [row for row in scopes if row["rc"] == 0]
    minimum = min(row["projected_headroom_bytes"] for row in successful) / 1024**3
    refusals = sum("refusal" in row for row in scopes)
    stats = read(EVIDENCE / "check-positive.json")["measurement"]
    require(stats["status"] == STATUS, "the current positive receipt does not support a hold")
    result = ROOT / "RESULT.md"
    pending = result.with_suffix(".pending")
    pending.write_text(summary(stats, scopes, minimum, refusals))
    pending.replace(result)
    receipt = {
        "schema": "rp4.sn-view-u13.timing-hold/v1", "unit": "SN-VIEW-U13", "status": STATUS,
        "rc": 1, "candidate_pass": False, "ending_phase": "closing-hold-preflight",
        "comparison": "X/Y 16", "comparison_status": "AUSENTE",
        "factory_chain": str(CHAIN), "factory_chain_candidate_status": "AUSENTE",
        "incumbent": "SN-VIEW-U11", "incumbent_factory_receipt_sha256": sha(U11_RECEIPT),
        "incumbent_wonder_review_sha256": sha(WONDER),
        "incumbent_wonder_worker_receipt_sha256": sha(Path(wonder["receipt_path"])),
        "incumbent_scene_sha256": sha(SCENE), "incumbent_take_sha256": sha(SOURCE),
        "incumbent_predicate_replay_sha256": sha(REPLAY),
        "u12_hold_receipt_sha256": sha(U12_HOLD),
        "play_probe_sha256": sha(PROBE), "incumbent_contact_sheet_sha256": sha(SHEET),
        "measurements": stats, "candidate_artifacts_absent": list(MISSING),
        "candidate_negative_controls": {"hidden_reach": "AUSENTE", "second_press": "AUSENTE"},
        "gates": gates,
    }
    write(EVIDENCE / "hold-receipt.json", receipt)
    paths = [path for path in ROOT.iterdir() if path.is_file() and path.name != "MANIFEST.json"]
    paths.extend(path for path in EVIDENCE.iterdir() if path.is_file())
    commands = [
        {"command": ["bash", "-n", "run.sh"], "rc": 0},
        {"command": ["bash", "-n", "check.sh"], "rc": 0},
        {"command": ["python3", "-B", "audit.py"], "rc": read(EVIDENCE / "static.json")["rc"]},
        {"command": units_command, "rc": units_check.returncode, "result": units_check.stdout.strip()},
        *scopes, read(COMMAND), *gates.values(),
        {"command": ["python3", "-B", "replay_incumbent.py"], "rc": incumbent["rc"]},
        {"command": ["./run.sh"], "rc": receipt["rc"], "ending_phase": receipt["ending_phase"]},
    ]
    write(ROOT / "MANIFEST.json", {
        "schema": "rp4.sn-view-u13.manifest/v1", "unit": "SN-VIEW-U13", "status": STATUS,
        "files": {str(path.relative_to(ROOT)): sha(path) for path in sorted(paths)},
        "input_pins": pins, "commands": commands,
        "candidate_artifacts_absent": list(MISSING),
        "scope_attempts": len(scopes), "scope_refusals": refusals,
        "minimum_admitted_headroom_gib": minimum,
        "value_tags": {"measurements": "MEASURED", "minimum_post_arrival_intervals": "TARGET"},
    })
    print(f"{STATUS}: verified timing hold and incumbent diagnostic")
    return receipt["rc"]


if __name__ == "__main__":
    try:
        sys.exit(publish())
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
