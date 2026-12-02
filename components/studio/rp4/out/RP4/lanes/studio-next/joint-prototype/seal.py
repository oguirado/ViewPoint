"""Seal the delivered lane files and measured command receipts."""
from hashlib import file_digest, sha256
from os import walk
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True)+"\n", encoding="utf-8")


out = ROOT/"evidence"
audit = out/"audit-positive.json"
blend = ROOT/"GemDroid-template.blend"
write(out/"CANDIDATE_PIN.json", {"file":blend.name,"sha256":sha(blend),"bytes":blend.stat().st_size,
                               "measurement_tag":"[MEASURED]"})
pins = read(ROOT/"INPUT_PINS.json")
commands = [{"receipt":str(p.relative_to(ROOT)), **read(p)} for p in sorted([*out.glob("*.scope.json"),*out.glob("*.pipeline.json")])]
for receipt in (out/"panel-movies/PACKS.json",out/"finish-commands.json",out/"review-harness/commands.json",
                out/"revision-panel.json",out/"revision-render.json",out/"revision-panel-scope.json"):
    if receipt.is_file():
        commands.extend({"receipt":str(receipt.relative_to(ROOT)), **item} for item in read(receipt)["commands"])
for receipt in (out/"stop-baseline/gate-geometry.scope.json",
                out/"stop-baseline/admission-hold.json",
                out/"stop-fit-third/pipeline-stops-build-final.scope.json"):
    if receipt.is_file():
        commands.append({"receipt":str(receipt.relative_to(ROOT)), **read(receipt)})
for mode in ("positive","negative","invalid"):
    for prefix in ("check-","check-hold-","check-replay-"):
        rc = out/f"{prefix}{mode}.rc"
        proof = out/f"{prefix}{mode}.json"
        if rc.exists() and proof.exists():
            entry = {"argv":["./check.sh",mode],"rc":int(rc.read_text()),"receipt":str(proof.relative_to(ROOT))}
            if prefix == "check-replay-":
                entry["environment"] = {"SN_C_JOINT_REPLAY":"1"}
            commands.append(entry)
depth_receipt = out/"panel-check-depth.rc"
if depth_receipt.is_file():
    commands.append({"argv":["bash","panel/RUN_AT_DEPTH0.sh","--check-only"],"rc":int(depth_receipt.read_text()),
                     "receipt":"evidence/panel-check-depth.json"})
files = []
for current, dirs, names in walk(ROOT):
    dirs[:] = sorted(d for d in dirs if not d.startswith((".","blender_"))
                     and d not in {"__pycache__","thumbnails"})
    for name in sorted(names):
        path = Path(current)/name
        if not name.startswith(".") and name != "MANIFEST.json" and path.is_file():
            rel = path.relative_to(ROOT)
            files.append({"path":str(rel),"bytes":path.stat().st_size,"sha256":sha(path)})
manifest = {"schema":"sn-c-joint.manifest.v1","unit":"SN-C-JOINT","strategy":"STRATEGY_1127C",
            "previous_unit":"SN-B-JOINT","previous_strategy":"STRATEGY_1127B",
            "wave":"B","provisional":False,"measurement_tag":"[MEASURED]","template_route":"GemDroid template",
            "write_surface":str(ROOT),"sources":pins,
            "commands":commands,"files":files,
            "live_admission_log":"evidence/body-mount-admission.log",
            "historical_admission_log":"evidence/admission-retries.jsonl",
            "revision_admission_log":"evidence/excursion-admission.jsonl",
            "resolver_receipts":[{"closes":"vacio","n1":"n1:9defa6a7875ce982"},
                                 {"closes":"vacio","n1":"n1:0954cfa40981f7a7"}],
            "historical_resolver_receipts":[{"closes":"vacio","n1":"n1:00eaed1d23ec63db"},
                                            {"closes":"vacio","n1":"n1:e03eceaec9475a6c"},
                                            {"closes":"vacio","n1":"n1:9b93924ba6c94638"},
                                            {"closes":"vacio","n1":"n1:80a5e437e42c97e7"},
                                            {"closes":"vacio","n1":"n1:4799ccf6feca02d3"},
                                            {"closes":"vacio","n1":"n1:bb06e30e2b74dea7"},
                                            {"closes":"vacio","n1":"n1:ee250f761322c84e"},
                                            {"closes":"vacio","n1":"n1:7e653560af38640c"}],
            "verdicts":{"geometry":read(audit)["status"] if audit.is_file() else "AUSENTE",
                        "incumbent_live":"PASS_LIVE_RENDER","incumbent_legacy_judge":"REJECT",
                        "production":"WITHHELD","independent_visual":"AUSENTE",
                        "full_template_qualification":"AUSENTE"}}
manifest["self_sha256_canonical_json_excluding_this_field"] = sha256(
    json.dumps(manifest, sort_keys=True, separators=(",",":"), ensure_ascii=True).encode()).hexdigest()
write(ROOT/"MANIFEST.json",manifest)
