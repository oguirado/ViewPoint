#!/usr/bin/env python3
"""Publish measured and historical layout results from their receipts."""

import json
import math
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import gate

ATTEMPTS = ROOT / "evidence/mask-retry"
ARCHIVE = ROOT / "evidence/corrected"
SEALED = ROOT / "evidence/mask-retry-sealed"
ABSENT = "AUSENTE"


def read(path, default=None):
    return gate.load(path) if path.is_file() else default


def pin(path):
    return {"path": str(path.relative_to(ROOT)), "sha256": gate.sha(path)}


def seal(path):
    destination = SEALED / path.relative_to(ATTEMPTS)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, destination)
    return pin(destination)


def receipt(path, sha):
    return read(path, {}) if sha and path.is_file() and gate.sha(path) == sha else {}


def numbers(rows, key):
    values = [row.get(key) for row in rows.values()]
    if not values or any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
        return None
    return f"{min(values):.4f}" + (f"–{max(values):.4f}" if min(values) != max(values) else "")


def shadow_line(report, tag):
    shadow = report.get("contact_shadows", {})
    rows = shadow.get("frames", {})
    sole = numbers(rows, "sole_ring_darkening")
    stand = numbers(rows, "stand_feet_ring_darkening")
    if not sole or not stand or type(shadow.get("pass")) is not bool:
        return f"Shadow evidence {ABSENT}."
    return f"Sole darkening {sole}, stand-foot darkening {stand} {tag}."


def damage_line(record, tag):
    for mode in ("positive", "negative"):
        evidence = record.get(mode, {})
        argv = evidence.get("argv")
        if (argv not in (["./check.sh", mode], ["bash", "./check.sh", mode]) or evidence.get("rc") != 2
                or evidence.get("response", {}).get("reason") != "harness:input_sha256_mismatch:layout_pkg.blend"):
            return f"Damaged-baseline receipt {ABSENT}."
    return f"The damaged baseline returned rc {record['positive']['rc']} in both modes {tag}."


def shadow_bound(report):
    shadow = report.get("contact_shadows", {})
    rel = shadow.get("render_receipt_path")
    if not rel:
        return False
    path = ROOT / rel
    if not path.resolve().is_relative_to(ATTEMPTS / "shadows"):
        return False
    try:
        if gate.sha(path) != shadow["render_receipt_sha256"]:
            return False
        gate.shadow_receipt(path.parent, [int(frame) for frame in shadow["frames"]], report["blend_sha256"])
    except (gate.Harness, OSError, ValueError, KeyError):
        return False
    return True


def astra_attempts():
    pins = read(ROOT / "MANIFEST.json")["inputs"]
    log = pins["astra_review_gate_attempts"]
    path = Path(log["path"])
    if gate.sha(path) != log["sha256"]:
        raise gate.Harness("astra_gate_log_pin_changed")
    trail = {"check_rc": log, "review": pins["astra_review"], "modes": {}}
    lines = path.read_text().splitlines()
    for mode in ("positive", "negative"):
        pin = pins[f"astra_review_{mode}"]
        refusal = receipt(Path(pin["path"]), pin["sha256"])
        if f"{mode} rc=3 (admission retries 0)" not in lines or refusal.get("reason") != "ram_admission_hold":
            raise gate.Harness(f"astra_gate_attempt_unverified:{mode}")
        trail["modes"][mode] = {"rc": 3, "receipt": pin, "refusal": refusal}
    return trail


def main():
    commands, receipts, current, latest = [], {}, {}, {}
    rc_path = ATTEMPTS / "rc_log.jsonl"
    if rc_path.is_file():
        receipts["rc_log"] = seal(rc_path)
        for line in rc_path.read_text().splitlines():
            row = json.loads(line)
            commands.append({"argv": ["./check.sh", row["mode"]], **row})
            latest[row["mode"]] = row
    for mode in ("positive", "negative"):
        path = ATTEMPTS / f"check-{mode}.json"
        record = receipt(path, latest.get(mode, {}).get("report_sha256"))
        if record.get("mode") == mode:
            current[mode] = record
            receipts[mode] = seal(path)
            commands.extend(record.get("commands", []))
        for stream in ("stdout", "stderr"):
            output = ATTEMPTS / f"check-{mode}.{stream}"
            if output.is_file():
                receipts[f"{mode}_{stream}"] = seal(output)

    baseline = read(ROOT / "evidence/review-baseline.json")
    astra = astra_attempts()
    scene_sha, cameras_sha = gate.sha(gate.BLEND), gate.sha(ROOT / "CAMERAS.json")
    archive_pins = baseline["receipts"]
    archived = {name: receipt(ARCHIVE / f"{name}.json", archive_pins.get(f"evidence/corrected/{name}.json"))
                for name in ("check-positive", "check-negative", "manifest-damage")}
    archive_log = ARCHIVE / "rc_log.jsonl"
    archived_rcs = {}
    if archive_log.is_file() and gate.sha(archive_log) == archive_pins.get("evidence/corrected/rc_log.jsonl"):
        for line in archive_log.read_text().splitlines():
            item = json.loads(line)
            archived_rcs[item["mode"]] = item["rc"]
        archived_rcs = {mode: archived_rcs.get(mode, ABSENT) for mode in ("positive", "negative")}

    positive, negative = current.get("positive", {}), current.get("negative", {})
    rcs = {mode: latest.get(mode, {}).get("rc", ABSENT) for mode in ("positive", "negative")}
    archived_positive, archived_negative = archived["check-positive"], archived["check-negative"]
    same_inputs = (scene_sha, cameras_sha) == (baseline["scene_sha256"], baseline["cameras_sha256"])
    old_render_pass = (same_inputs and archived_rcs.get("positive") == 0
                       and archived_positive.get("blend_sha256") == scene_sha and archived_positive.get("pass") is True)
    old_negative_pass = (same_inputs and archived_rcs.get("negative") == 1
                         and archived_negative.get("blend_sha256") == scene_sha
                         and archived_negative.get("rejected") is True)
    shadow_ok = shadow_bound(positive)
    shadow = ABSENT
    if shadow_ok:
        shadow = dict(positive["contact_shadows"])
        log = ROOT / shadow["render_receipt_path"]
        for image in gate.load(log)["images"]:
            seal(log.parent / image)
        shadow["render_receipt_path"] = seal(log)["path"]
    fresh_pass = (rcs["positive"] == 0 and positive.get("pass") is True
                  and positive.get("blend_sha256") == scene_sha and shadow_ok)
    fresh_negative = (rcs["negative"] == 1 and negative.get("rejected") is True and negative.get("blend_sha256") == scene_sha)
    for name in ("fixtures", "panel-check", "panel-original-stage", "panel-matched-stage", "manifest-damage"):
        path = ATTEMPTS / f"{name}.json"
        item = read(path, {})
        if item:
            receipts[name] = seal(path)
            commands.extend(item.get("commands", []))
    fresh_damage = read(ATTEMPTS / "manifest-damage.json", {})
    if (fresh_damage.get("baseline_scene_sha256") != scene_sha
            or fresh_damage.get("damaged_scene_sha256") in (None, scene_sha)):
        fresh_damage = {}

    admission = {mode: record.get("ram_admission", ABSENT) for mode, record in current.items()}
    panel = read(ROOT / "panel/matched/INPUTS.json", {})
    panel_check = read(ATTEMPTS / "panel-check.json", {})
    if panel:
        for name in ("hit_clock", "control_clock"):
            commands.extend(panel[name]["commands"])
        commands.extend(read(ROOT / "panel/matched/control-source.json", {}).get("commands", []))
    verification = {
        "unit": "SN-C-LAYOUT", "measurement_tag": "[MEASURED]", "status": "HOLD",
        "render_verdict": "PASS" if fresh_pass else "HOLD",
        "archived": {"render_verdict": "PASS" if old_render_pass else ABSENT,
                     "negative_gate": "PASS" if old_negative_pass else ABSENT,
                     "gate_rcs": archived_rcs, "receipt_pins": archive_pins,
                     "astra_review_attempts": baseline["review"], "scene_and_cameras_preserved": same_inputs},
        "astra_rereview": astra,
        "gate_rcs": rcs, "commands": commands, "receipts": receipts, "ram_admission": admission,
        "camera_results": positive.get("cameras", ABSENT),
        "contact_shadows": shadow,
        "retimed_consumer": positive.get("retimed_consumer", ABSENT),
        "retimed_stale_motion_contrast": positive.get("retimed_stale_motion_contrast", ABSENT),
        "negative_contrasts": negative.get("observed", ABSENT) if fresh_negative else ABSENT,
        "pending": {"negative_gate": "PASS" if fresh_negative else "HOLD",
                    "full_length_blind_control": panel.get("status", ABSENT),
                    "blind_observers": ABSENT, "independent_stance": ABSENT, "qualified_assembly": ABSENT},
    }
    (ROOT / "verification.json").write_text(json.dumps(verification, indent=1, sort_keys=True) + "\n")

    specs = read(ROOT / "CAMERAS.json")["delivered"]
    camera_rows = []
    for name in gate.DELIVERED:
        spec = specs[name]
        previous = archived_positive.get("cameras", {}).get(name) if old_render_pass else None
        latest_camera = positive.get("cameras", {}).get(name) if fresh_pass else None

        def stroke(row):
            return f"{row['stroke_px']:.3f} px / {row['stroke_visible_mm']:.2f} mm" if row else ABSENT

        camera_rows.append(f"| `{name}` | {spec['theta']:.0f}° / {spec['elev']:.0f}° / {spec['lens']:.0f} mm | "
                           f"{stroke(previous)} | {stroke(latest_camera)} |")
    headroom = ", ".join(f"{mode} {rec['projected_headroom_bytes'] / 2**30:.2f} GiB"
                         for mode, rec in admission.items() if isinstance(rec, dict)) or ABSENT
    astra_headroom = ", ".join(f"{mode} {record['refusal']['ram_admission']['projected_headroom_bytes']:,} B"
                               for mode, record in astra["modes"].items())
    failure = ", ".join(f"{mode} `{record['reason']}`" for mode, record in current.items() if "reason" in record)
    stage = next((command["rc"] for command in panel_check.get("commands", [])
                  if command.get("argv") == ["bash", "panel/RUN_AT_DEPTH0.sh", "--check-only"]), ABSENT)
    technical = (f"**Wave C HOLD.** Fresh camera gate {verification['render_verdict']}. "
                 f"Archived camera render {verification['archived']['render_verdict']} [CITED].")
    fresh = (f"Current writer gate exits were positive **{rcs['positive']}**, negative **{rcs['negative']}** [MEASURED]. "
             f"Writer projected headroom was {headroom} [MEASURED] against the {gate.admit.FLOOR // gate.GIB} GiB floor [TARGET]. "
             + (f"Refusals were {failure}. " if failure else "")
             + shadow_line(positive if shadow_ok else {}, "[MEASURED]") + " " + damage_line(fresh_damage, "[MEASURED]"))
    archive = (f"Archived gate exits were positive **{archived_rcs.get('positive', ABSENT)}**, "
               f"negative **{archived_rcs.get('negative', ABSENT)}** [CITED]. "
               + shadow_line(archived_positive if old_render_pass else {}, "[CITED]"))
    if not fresh_damage:
        archive += " " + damage_line(archived["manifest-damage"], "[CITED]")
    distances = read(ATTEMPTS / "fixtures.json", {}).get("results", {})
    exact = distances.get("exact_anticipation", {})
    exact_camera_rows = distances.get("archived_camera_anticipation", {}).get("cameras", {})
    distance_line = (f"The exact sweep accepted {exact['passing_gap_px']:.0f} px and rejected "
                     f"{exact['rejected_gap_px']:.0f} px [MEASURED] at the {exact['target_px']:.0f} px floor [TARGET]. "
                     if exact else "Exact mask contrast AUSENTE. ")
    if exact_camera_rows:
        distance_line += "Rechecked archived anticipation masks [MEASURED]. " + ", ".join(
            f"`{name}` {exact_camera_rows[name]['gap_px']:.2f} px" for name in gate.DELIVERED) + "."
    (ROOT / "RESULT.md").write_text("\n".join([
        "# SN-C-LAYOUT · STRATEGY_1127C wave C", "", technical, "",
        "| Camera | Authored azimuth / elevation / lens [CITED] | Archived stroke [CITED] | Fresh stroke [MEASURED] |",
        "|---|---:|---:|---:|", *camera_rows, "",
        fresh + " [Verification](verification.json) · [Manifest](MANIFEST.json)", "",
        f"Astra's orchestrator attempt recorded positive **3**, negative **3** and projected headroom of {astra_headroom} "
        "[MEASURED in the orchestrator receipts]. [Astra exits](../../REV-studio-next/layout/check_rc.txt)", "",
        archive + " [Archived receipts](evidence/review-baseline.json)", "",
        distance_line + " [Contrasts](evidence/mask-retry-sealed/fixtures.json) · [Astra closure](REVIEW.md)", "",
        f"Panel package verification returned rc **{stage}** [MEASURED]. Original clay `59bd512853a701fc` replays "
        "as `7196150e69d4bf9c`. The `CAM_M` hit `1668a1fc288bae8a` and dark miss `6d3df5a51db4af44` "
        "are staged. A `CANNOT_SEE` retry opens a new attempt on the same movies. "
        "Observer cards, independent stance labels and qualified-assembly replay are AUSENTE. "
        "[Panel handoff](PANEL.md) · [Parent command](panel/RUN_AT_DEPTH0.sh)", "",
        "Production uses the accepted `E2E-SET` and appends `SN_CAMERAS`. The proxy assembly and round cap "
        "remain rehearsal stubs. [Layout](LAYOUT.json) · [Motion contract](MOTION_CONTRACT.json) · "
        "[Accepted SET receipt](upstream/E2E-SET_receipt.json)", "",
    ]))


if __name__ == "__main__":
    main()
