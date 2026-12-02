"""Seal the performance revision, measured commands, owner inputs and retained baseline."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from perf_paths import LAYOUT_PINS, LAYOUT_SIDECARS, ROOT, digest, read

OUT = ROOT / "MANIFEST.json"
STAGE = ROOT / "layout-replay"
EVIDENCE = STAGE / "evidence"


def pin(path):
    path = (ROOT / path).resolve(strict=True)
    return {"path": str(path), "sha256": digest(path)}


def receipt(name):
    return read(EVIDENCE / (name + ".json"))


def main():
    commands, checks, admissions = [], [], []
    for phase in ("build", "oracle", "render", "priority", "full-miss", "miss-tail", "replay-fixture"):
        name = f"admission_{phase}"
        admission = receipt(name)
        admissions.append({"phase": phase, "projected_headroom_bytes": admission["projected_headroom_bytes"],
                           "available_bytes": admission["available_bytes"], "reserved_bytes": admission["reserved_bytes"],
                           "requested_bytes": admission["requested_bytes"], "rc": admission["rc"]})
        commands.append({"argv": ["/usr/bin/python3", "-IB", "scope.py", phase],
                         "rc": admission["rc"], "receipt": f"layout-replay/evidence/{name}.json"})
        commands.append({"argv": admission["argv"], "rc": admission["rc"],
                         "receipt": f"layout-replay/evidence/scope_{phase}.json"})
        commands.extend(receipt(f"scope_{phase}")["commands"])
    observed = (
        ("encode_gate", ["./check.sh", "encode"], 0), ("package_gate", ["./check.sh", "package"], 0),
        ("check_positive", ["./check.sh", "positive"], 0), ("check_negative", ["./check.sh", "negative"], 1),
        ("check_invalid", ["./check.sh", "invalid"], 2),
        ("panel_depth_guard", ["env", "NEWTON_PROFUNDIDAD=1", "./run-panel.sh"], 5),
        ("qualified_preflight", ["./replay-qualified.sh", "preflight"], 1),
        ("baseline_pack_verify", ["/usr/bin/python3", "-IB", "../review-protocol/rp_review.py", "verify",
                                  "--pack", "review/packs/59bd512853a701fc", "--movie", "take.mp4", "--sha256",
                                  "374b9655d3d354afc671e2bfe37d7bd0c8a5010a9fc137082ead96f004505837"], 0),
        ("panel_jobs_gate", ["/usr/bin/python3", "-IB", "panel_adapter.py", "jobs",
                             "--root", "layout-replay/review", "--out-blind", "layout-replay/.runtime/panel.blind.jsonl",
                             "--out-card", "layout-replay/.runtime/panel.card.jsonl",
                             "--out-match", "layout-replay/.runtime/panel.match.jsonl"], 0),
        ("panel_playback_gate", ["/usr/bin/python3", "-IB", "playback_check.py"], 0),
    )
    for name, argv, expected in observed:
        rc = int((EVIDENCE / (name+".rc")).read_text())
        if rc != expected:
            raise RuntimeError(f"{name} returned {rc}, expected {expected}")
        row = {"argv": argv, "rc": rc, "receipt": f"layout-replay/evidence/{name}.json"}
        commands.append(row)
        checks.append(row)
    earlier = (
        ("package_initial_refusal", "package", 1), ("package_context_refusal", "package", 2),
        ("package_blind_leak_refusal", "package", 2), ("check_negative_initial", "negative", 2),
    )
    for name, mode, rc in earlier:
        source = f"layout-replay/evidence/{name}.json"
        commands.append({"argv": ["./check.sh", mode], "rc": rc, "receipt": source, "prior_attempt": True})
        commands.extend({**row, "receipt": source, "prior_attempt": True} for row in receipt(name)["commands"])
    for name in ("encode", "measure", "check_positive", "check_negative"):
        commands.extend({**row, "receipt": f"layout-replay/evidence/{name}.json"} for row in receipt(name)["commands"])
    paired = (
        ("full_miss_encode", ["./check.sh", "full-miss"], 0),
        ("panel_pair_gate", ["./check.sh", "pair"], 0),
        ("paired_positive", ["./check.sh", "positive"], 0),
        ("paired_negative", ["./check.sh", "negative"], 1),
        ("paired_invalid", ["./check.sh", "invalid"], 2),
        ("paired_depth_guard", ["env", "NEWTON_PROFUNDIDAD=1", "./run-panel.sh"], 5),
        ("paired_qualified_preflight", ["./replay-qualified.sh", "preflight"], 1),
        ("paired_jobs", ["/usr/bin/python3", "-IB", "panel_adapter.py", "jobs",
                         "--root", "layout-replay/review", "--out-blind", "layout-replay/.runtime/paired.blind.jsonl",
                         "--out-card", "layout-replay/.runtime/paired.card.jsonl",
                         "--out-match", "layout-replay/.runtime/paired.match.jsonl"], 0),
        ("paired_unsealed", ["/usr/bin/python3", "-IB", "panel_adapter.py", "pair-seals", "layout-replay/review"], 1),
        ("paired_playback", ["/usr/bin/python3", "-IB", "playback_check.py"], 0),
        ("qualified_roster_fixture", ["/usr/bin/python3", "-IB", "gate_fixture.py"], 0),
    )
    for name, argv, expected in paired:
        rc = int((EVIDENCE / (name+".rc")).read_text())
        if rc != expected:
            raise RuntimeError(f"{name} returned {rc}, expected {expected}")
        source = f"layout-replay/evidence/{name}.json"
        row = {"argv": argv, "rc": rc, "receipt": source}
        commands.append(row)
        checks.append(row)
        commands.extend({**subcall, "receipt": source} for subcall in receipt(name).get("commands", []))
    probe = "layout-replay/evidence/astra_live_wave_b_probe.json"
    probe_sha = digest(ROOT / probe)
    cpu_scope = ["systemd-run", "--user", "--scope", "--quiet", "--collect"]
    cpu_limits = ["-p", "MemoryHigh=384M", "-p", "MemoryMax=512M", "-p", "MemorySwapMax=0",
                  "--", "taskset", "-c", "0-15"]
    astra = (
        ("astra_package", [*cpu_scope, "--unit=rp4-sn-c-perf-astra-package", *cpu_limits, "/usr/bin/time",
                           "-f", "elapsed_seconds=%e max_rss_kib=%M", "./check.sh", "package"], 0),
        ("astra_positive", [*cpu_scope, *cpu_limits, "./check.sh", "positive"], 0),
        ("astra_negative", [*cpu_scope, *cpu_limits, "./check.sh", "negative"], 1),
        ("astra_invalid", [*cpu_scope, *cpu_limits, "./check.sh", "invalid"], 2),
        ("astra_preflight", ["./replay-qualified.sh", "preflight"], 1),
        ("astra_bound_preflight", ["./replay-qualified.sh", "preflight", probe, probe_sha], 1),
        ("astra_bound_run", ["./replay-qualified.sh", "run", probe, probe_sha], 1),
        ("astra_regression", ["/usr/bin/python3", "-IB", "gate_fixture.py"], 0),
        ("astra_playback", ["/usr/bin/python3", "-IB", "playback_check.py"], 0),
        ("astra_pair_seals", ["/usr/bin/python3", "-IB", "panel_adapter.py", "pair-seals", "layout-replay/review"], 1),
        ("astra_pair_score", ["/usr/bin/python3", "-IB", "panel_adapter.py", "pair-score", "layout-replay/review"], 1),
        ("astra_depth_guard", ["env", "NEWTON_PROFUNDIDAD=1", "./run-panel.sh", "layout-replay"], 5),
        ("astra_qualified_depth_guard", ["env", "NEWTON_PROFUNDIDAD=1", "./run-panel.sh", "qualified-replay"], 5),
    )
    for name, argv, expected in astra:
        rc = int((EVIDENCE / (name + ".rc")).read_text())
        if rc != expected:
            raise RuntimeError(f"{name} returned {rc}, expected {expected}")
        source = f"layout-replay/evidence/{name}.json"
        row = {"argv": argv, "rc": rc, "receipt": source}
        commands.append(row)
        checks.append(row)
        result = receipt(name)
        commands.extend({**subcall, "receipt": source} for subcall in result.get("commands", []))
        commands.extend({"argv": child["argv"], "rc": child["rc"], "receipt": source, "fixture": key}
                        for key, child in result.get("entrypoints", {}).items())
    admissions.append({"phase": "astra-package", **receipt("astra_package_admission"),
                       "receipt": "layout-replay/evidence/astra_package_admission.json",
                       "resources": "layout-replay/evidence/astra_package.resources.log"})
    closure_probe = "layout-replay/evidence/closure_wave_b_probe.json"
    closure_sha = digest(ROOT / closure_probe)
    baseline = read(ROOT / "baseline/review/receipt.json")
    bounded = [*cpu_scope, *cpu_limits]
    closure = (
        ("closure_baseline", [*cpu_scope, "--unit=rp4-sn-c-perf-baseline-pack", *cpu_limits,
                              "/usr/bin/time", "-f", "elapsed_seconds=%e max_rss_kib=%M", "-o",
                              "layout-replay/evidence/closure_baseline.resources.log",
                              "/usr/bin/python3", "-IB", "panel_handoff.py", "stage-baseline"], 0),
        ("closure_baseline_verify", [*bounded, "/usr/bin/python3", "-IB", "panel_handoff.py", "verify-baseline"], 0),
        ("closure_positive", [*bounded, "./check.sh", "positive"], 0),
        ("closure_negative", [*bounded, "./check.sh", "negative"], 1),
        ("closure_invalid", [*bounded, "./check.sh", "invalid"], 2),
        ("closure_replay_fixture", [*bounded, "/usr/bin/python3", "-IB", "gate_fixture.py"], 0),
        ("closure_playback_fixture", [*bounded, "/usr/bin/python3", "-IB", "playback_check.py"], 0),
        ("closure_baseline_unsealed", ["/usr/bin/python3", "-IB", "panel_adapter.py", "baseline-seals", "baseline/review"], 1),
        ("closure_pair_unsealed", ["/usr/bin/python3", "-IB", "panel_adapter.py", "pair-seals", "layout-replay/review"], 1),
        ("closure_baseline_depth_guard", ["env", "NEWTON_PROFUNDIDAD=1", "./run-panel.sh", "baseline"], 5),
        ("closure_layout_depth_guard", ["env", "NEWTON_PROFUNDIDAD=1", "./run-panel.sh", "layout-replay"], 5),
        ("closure_qualified_depth_guard", ["env", "NEWTON_PROFUNDIDAD=1", "./run-panel.sh", "qualified-replay"], 5),
        ("closure_retry_depth_guard", ["env", "NEWTON_PROFUNDIDAD=1", "./run-panel.sh", "layout-replay", "--retry", "initial"], 5),
        ("closure_live_preflight", ["./replay-qualified.sh", "preflight", closure_probe, closure_sha], 1),
        ("closure_live_run", ["./replay-qualified.sh", "run", closure_probe, closure_sha], 1),
    )
    for name, argv, expected in closure:
        rc = int((EVIDENCE / (name + ".rc")).read_text())
        if rc != expected:
            raise RuntimeError(f"{name} returned {rc}, expected {expected}")
        source = f"layout-replay/evidence/{name}.json"
        row = {"argv": argv, "rc": rc, "receipt": source}
        commands.append(row)
        checks.append(row)
        result = receipt(name)
        commands.extend({**subcall, "receipt": source} for subcall in result.get("commands", []))
        commands.extend({"argv": child["argv"], "rc": child["rc"], "receipt": source, "fixture": key}
                        for key, child in result.get("entrypoints", {}).items())
    admissions.append({"phase": "baseline-package", **receipt("closure_baseline_admission"),
                       "receipt": "layout-replay/evidence/closure_baseline_admission.json",
                       "resources": "layout-replay/evidence/closure_baseline.resources.log"})
    panel = read(STAGE / "review/receipt.json")
    commands.extend({**row, "receipt": "layout-replay/review/receipt.json"} for row in panel["commands"])
    old = read(ROOT / "review/receipt.json")
    tech = read(STAGE / "technical.json")
    inventory = []
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if path == OUT or ".runtime" in rel.parts or "__pycache__" in rel.parts or not path.is_file():
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise RuntimeError(f"deliverable escapes write surface: {path}")
        inventory.append({"path": str(rel), "sha256": digest(path), "bytes": path.stat().st_size})
    paths = (
        "../ctx-1127c/STRATEGY_1127C.md", "../../NIGHT-CTX-1127/STRATEGY_1127B.md",
        "../../REV-studio-next/performance/review.json", "../../../RP4_PLAN.md", "../../../RP4_UNITS.jsonl",
        "../../../../../CONTEXT_RP4.md", "../../E2E-SET/SET.json", "../../E2E-SET/RESULT.md",
        "../incumbent/RESULT.md", "../incumbent/frozen/takes/run-mck55gvf/look_lod/selected.glb",
        "../review-protocol/rp_review.py", "../review-protocol/rpr_panel.py", "../review-protocol/rpr_runner.py",
        "../review-protocol/rpr_common.py", "../review-protocol/rpr_action.py",
        "../review-protocol/protocol/PROTOCOL.json", "../review-protocol/protocol/BLIND_SOURCE.md",
        "../review-protocol/protocol/DISCLOSED_TERMS.json", "../review-protocol/protocol/RUBRIC.md",
        "../layout/upstream/SET.json", "../layout/upstream/set.py", "../joint-prototype/MANIFEST.json",
        "../joint-prototype/RESULT.md", "../joint-prototype/evidence/audit-positive.json",
        "../joint-prototype/evidence/CANDIDATE_PIN.json", "../joint-prototype/gate.py",
        "../joint-prototype/fit_scope.py",
        *("layout-input/" + name for name in LAYOUT_PINS),
    )
    inline = [
        {"path": "ctx.md", "kind": "shared pack, SOURCE 1", "bytes": 3445,
         "sha256": "ec69bd9b2cacd792bd2c2a42b25474f9539debc6d7c762e44ad1f4dabc27100e"},
        {"path": "wave/oneshot-inputs/task.md", "kind": "shared pack, SOURCE 2", "bytes": 1697,
         "sha256": "330358a8e2ceac6f257d88b935dfe456c59effb506f49bdb8977d1ed4f0a278e"},
    ]
    fixture_source = "layout-replay/evidence/fixture.json"
    fixture = read(ROOT / fixture_source)["prototype_import"]
    fixture_inputs = []
    for name, key in (("GemDroid-template.blend", "assembly_sha256"), ("ASSEMBLY.json", "metadata_sha256")):
        live = pin("../joint-prototype/" + name)
        fixture_inputs.append({"path": live["path"], "sha256": fixture[key], "live_sha256": live["sha256"],
                               "kind": "historical fixture input", "receipt": fixture_source,
                               "matches_live_at_manifest": fixture[key] == live["sha256"]})
    doc = {
        "unit": "SN-C-PERF", "strategy": "STRATEGY_1127C", "wave": "C",
        "write_surface": str(ROOT), "measurement_tag": "[MEASURED]",
        "status": panel["status"], "technical_status": tech["status"], "blind_acceptance": "AUSENTE",
        "independent_stance": "AUSENTE", "qualified_assembly_replay": "AUSENTE",
        "movie_sha256": tech["video_sha256"], "pack_id": panel["pack_id"],
        "pack_manifest_sha256": panel["verify"]["manifest_sha256"],
        "blind_pair": {"receipt": "layout-replay/review/receipt.json", "camera": "CAM_M",
                       "matched_miss": {key: panel["matched_miss"][key]
                                        for key in ("path", "sha256", "pack_id", "clock", "technical_crop")},
                       "control_manifest_sha256": panel["matched_miss"]["receipt"]["verify"]["manifest_sha256"],
                       "control_verify": panel["matched_miss"]["receipt"]["verify"]["status"],
                       "control_replay": panel["matched_miss"]["receipt"]["replay"]["status"]},
        "astra_fixes": {
            "historical_pair_receipt": "layout-replay/evidence/astra_reviewed_pair.json",
            "historical_control_manifest_sha256": receipt("astra_reviewed_pair")["matched_miss"]["receipt"]["verify"]["manifest_sha256"],
            "control_contacts": f"layout-replay/review/handoff/{panel['matched_miss']['pack_id']}/contacts.json",
            "qualified_live_probe": {"path": probe, "sha256": probe_sha},
            "qualified_live_hold": "layout-replay/evidence/astra_bound_preflight.json",
            "regression_receipt": "layout-replay/evidence/astra_regression.json",
            "playback_receipt": "layout-replay/evidence/astra_playback.json",
            "clay_launch": ["./run-panel.sh", "layout-replay"],
            "qualified_launch": ["./run-panel.sh", "qualified-replay"],
            "resolver_receipts": [{"closure": "vacio", "key": "n1:f443e9aa2563de27"},
                                  {"closure": "vacio", "key": "n1:35918b18b74e2be8"}],
        },
        "baseline": {"movie_sha256": old["verify"]["movie_sha256"], "pack_id": old["pack_id"],
                     "pack_manifest_sha256": old["verify"]["manifest_sha256"],
                     "verify_status": old["verify"]["status"], "replay_status": old["replay"]["status"],
                     "manifest": "evidence/prior-manifest.json", "historical_receipt": pin("review/receipt.json"),
                     "normal_speed_handoff": {"receipt": pin("baseline/review/receipt.json"),
                                              "pack_id": baseline["pack_id"], "status": baseline["status"],
                                              "manifest_sha256": baseline["verify"]["manifest_sha256"],
                                              "next_command": baseline["next_command"], "live_viewing": "AUSENTE"}},
        "astra_followup": {
            "review": pin("../../REV-studio-next/performance/review.json"),
            "playback_regression": "layout-replay/evidence/closure_playback_fixture.json",
            "frozen_replay_pins": pin("CLAY_REPLAY_PINS.json"),
            "replay_regression": "layout-replay/evidence/closure_replay_fixture.json",
            "qualified_live_probe": pin(closure_probe),
            "qualified_live_hold": "layout-replay/evidence/closure_live_preflight.json",
            "resolver_receipts": [{"closure": "vacio", "key": "n1:817de887812c2705"},
                                  {"closure": "completo", "key": "n1:ebe080761439bf8d",
                                   "candidate": "scr-cortex-dream-replay", "applicable": False}],
        },
        "outputs": inventory, "checks": checks, "commands": commands, "admissions": admissions,
        "inputs": [*inline, *fixture_inputs, *[pin(path) for path in paths]],
        "layout": {"qualified_rehearsal_manifest_pins": LAYOUT_PINS, "sidecar_snapshot": LAYOUT_SIDECARS,
                   "source_surface": str(ROOT.parent / "layout"),
                   "production_scope": "E2E-SET retained for qualified replay"},
        "environment": {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"},
    }
    OUT.write_text(json.dumps(doc, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"status": doc["status"], "files": len(inventory), "sha256": digest(OUT)}))


if __name__ == "__main__":
    main()
