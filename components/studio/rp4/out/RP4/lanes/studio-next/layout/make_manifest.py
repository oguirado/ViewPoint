#!/usr/bin/env python3
"""Pin layout files and record exits from their process receipts."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent.parent
SOURCES = {
    "strategy_c": ROOT.parent / "ctx-1127c/STRATEGY_1127C.md",
    "strategy_b": LANES / "NIGHT-CTX-1127/STRATEGY_1127B.md",
    "astra_review": LANES / "REV-studio-next/layout/review.json",
    "astra_review_gate_attempts": LANES / "REV-studio-next/layout/check_rc.txt",
    "astra_review_positive": LANES / "REV-studio-next/layout/check_positive.out",
    "astra_review_negative": LANES / "REV-studio-next/layout/check_negative.out",
    "e2e_set_source": LANES / "E2E-SET/set.py",
    "e2e_set_metadata": LANES / "E2E-SET/SET.json",
    "e2e_set_result": LANES / "E2E-SET/RESULT.md",
    "e2e_set_receipt": LANES / "E2E-SET/receipt.json",
    "qloop_result": LANES / "STUDIO-QLOOP-2/RESULT.md",
    "incumbent_keyed_scene": ROOT.parent / "incumbent/frozen/historical/8c5be27a186aef1f34ddc131c8b8b2105ae9329d157802981802f70d032a9c64/keyed_scene.py",
    "incumbent_take": ROOT.parent / "incumbent/frozen/takes/run-mck55gvf/render/take.blend",
    "incumbent_settings": ROOT.parent / "incumbent/frozen/takes/run-mck55gvf/render/settings.json",
    "performance_movie": ROOT.parent / "performance/review/packs/59bd512853a701fc/movie.mp4",
    "performance_pack_manifest": ROOT.parent / "performance/review/packs/59bd512853a701fc/manifest.json",
    "performance_review_receipt": ROOT.parent / "performance/review/receipt.json",
    "performance_miss": ROOT.parent / "performance/miss-control.mp4",
    "performance_contacts": ROOT.parent / "performance/review/contacts.json",
    "performance_brief": ROOT.parent / "performance/intended_action.txt",
    "performance_technical": ROOT.parent / "performance/technical.json",
    "panel_entrypoint": ROOT.parent / "review-protocol/rp_review.py",
    "panel_adapter": ROOT.parent / "performance/panel_adapter.py",
    "panel_common": ROOT.parent / "review-protocol/rpr_common.py",
    "panel_sampler": ROOT.parent / "review-protocol/rpr_runner.py",
    "panel_handlers": ROOT.parent / "review-protocol/rpr_panel.py",
    "panel_action_match": ROOT.parent / "review-protocol/rpr_action.py",
    "panel_receipts": ROOT.parent / "review-protocol/rpr_receipts.py",
    "panel_protocol": ROOT.parent / "review-protocol/protocol/PROTOCOL.json",
    "wave_b_status": ROOT.parent / "joint-prototype/RESULT.md",
    "qualified_replay_preflight": ROOT.parent / "performance/layout-replay/evidence/qualified_preflight.json",
}
VOLATILE = {"work", "__pycache__", ".zcode"}
EVIDENCE_RUNTIME = {"astra-fix", "review-fix", "mask-retry"}
# Explicitly adopt the latest review and the adapter that reads the original packs from retry roots.
SOURCE_UPDATES = {
    "astra_review": "d43b9ce1a7190c56209782bf9711d81c96ad48469dda047b6e70df6421313474",
    "panel_adapter": "ed07897d8cf3351032a0a34c347412a00e7cd209d057f55c02248644717b8af7",
}
OBSERVATIONAL_SOURCES = {"wave_b_status"}
SUPPLIED_CONTEXT = {
    "ctx.md": {"sha256": "96fd3162d64e6e2eba1d95ba1026615495952ff6453345a0e71c3c1a3479699c", "bytes": 3447},
    "wave/oneshot-inputs/task.md": {
        "sha256": "0210ce4b583bfe5e8556548967718229032f34baa43040dd90c776b8fb777cbd", "bytes": 1563},
}


def pin(path):
    with path.open("rb") as stream:
        return {"sha256": hashlib.file_digest(stream, "sha256").hexdigest(), "bytes": path.stat().st_size}


def read(path, default):
    return json.loads(path.read_text()) if path.is_file() else default


def main():
    files = {}
    for path in sorted(ROOT.rglob("*")):
        parts = path.relative_to(ROOT).parts
        panel_runtime = parts[:2] == ("panel", "run") and parts[3:4] != ("packs",)
        evidence_runtime = parts[0] == "evidence" and len(parts) > 1 and parts[1] in EVIDENCE_RUNTIME
        if (not path.is_file() or path.is_symlink() or parts == ("MANIFEST.json",)
                or panel_runtime or evidence_runtime
                or VOLATILE.intersection(parts) or any(part.startswith(".gate-") for part in parts)):
            continue
        files[path.relative_to(ROOT).as_posix()] = pin(path)
    inputs = {name: {"path": str(path), **(pin(path) if path.is_file() else {"status": "AUSENTE"})}
              for name, path in SOURCES.items()}
    prior = read(ROOT / "MANIFEST.json", {}).get("inputs", {})
    for name, item in inputs.items():
        expected = SOURCE_UPDATES.get(name)
        if expected is not None and item.get("sha256") != expected:
            raise ValueError(f"updated_source_pin_mismatch:{name}")
        if name in prior and name not in SOURCE_UPDATES and name not in OBSERVATIONAL_SOURCES and prior[name] != item:
            raise ValueError(f"source_pin_mismatch:{name}")
    historical = read(ROOT / "metrics/finalize_records.json", {})
    commands = [
        {"step": name, "rc": record.get("rc", "AUSENTE"), "receipt": "metrics/finalize_records.json",
         "scope": "previous layout revision"} for name, record in sorted(historical.items())
    ]
    commands += [{"step": step, "rc": "AUSENTE", "scope": "previous layout revision"}
                 for step in ("sweep.py phase1", "sweep.py phase2", "sweep.py phase2 fine",
                              "write_package.py", "tools/contact_sheet.py")]
    prior_rcs = ROOT / "evidence/rc_log.jsonl"
    if prior_rcs.is_file():
        commands += [{"step": f"./check.sh {row['mode']}", "rc": row["rc"], "utc": row.get("utc"),
                      "scope": "previous layout revision", "receipt": "evidence/rc_log.jsonl"}
                     for row in map(json.loads, prior_rcs.read_text().splitlines())]
    new = read(ROOT / "verification.json", {})
    commands += new.get("commands", [])
    manifest = {
        "schema": "rp4.sn-layout-manifest/v1", "unit": "SN-C-LAYOUT", "wave": "STRATEGY_1127C wave C",
        "files": files, "inputs": inputs, "supplied_context": SUPPLIED_CONTEXT,
        "commands": commands, "gate_rcs": new.get("gate_rcs", "AUSENTE"),
        "ram_admission": new.get("ram_admission", "AUSENTE"),
        "corrected_render_verdict": new.get("render_verdict", "AUSENTE"),
        "archived": new.get("archived", "AUSENTE"),
        "panel": {"original": read(ROOT / "panel/INPUTS.json", {}),
                  "matched": read(ROOT / "panel/matched/INPUTS.json", {"status": "AUSENTE"})},
        "runtime_paths": [*(f"evidence/{name}" for name in sorted(EVIDENCE_RUNTIME)), "work",
                          "panel/run aside from the sealed packs"],
    }
    (ROOT / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
