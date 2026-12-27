"""Regression contrasts for the Astra follow-up, using only lane-local fixtures."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "evidence"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "panel"))
import diagnostics as D
import first_view as F


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def write(path, doc):
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def insist(condition, message):
    if not condition:
        raise RuntimeError(message)


def missing_pair():
    manifest = read(ROOT / "MANIFEST.json")
    index_path = ROOT / "evidence/renders/RENDERS.json"
    pipeline_path = OUT / "matched-render.pipeline.json"
    mutated_index = read(index_path)
    joint = read(OUT / "audit-positive.json")["joints"]["L.shoulder"]
    swing_frame = joint["max_swing_deg"][1]
    clearance_frame = joint["min_stem_clearance_mm"][1]
    insist(swing_frame != clearance_frame, "left shoulder control must distinguish both measured poses")
    existing = mutated_index["entries"]
    remaining = [row for row in existing if
                 (row["kind"], row["set_frame"], row.get("joint"), row.get("angle"))
                 != ("sweep", swing_frame, "L.shoulder", 1)]
    insist(len(existing) - len(remaining) == 2, "left shoulder maximum-swing pair is unavailable")
    mutated_index["entries"] = remaining
    with TemporaryDirectory(prefix=".missing-pair-", dir=OUT) as td:
        scratch = Path(td)
        index = scratch / index_path.name
        pipeline = scratch / pipeline_path.name
        mutated_manifest = scratch / "MANIFEST.json"
        write(index, mutated_index)
        pipeline_receipt = read(pipeline_path)
        pipeline_receipt["output_sha256"] = F.digest(index)
        write(pipeline, pipeline_receipt)
        overlays = {index_path: index, pipeline_path: pipeline}
        for item in manifest["files"]:
            if replacement := overlays.get(ROOT / item["path"]):
                item.update(sha256=F.digest(replacement), bytes=replacement.stat().st_size)
        manifest.pop("self_sha256_canonical_json_excluding_this_field")
        manifest["self_sha256_canonical_json_excluding_this_field"] = sha256(canonical(manifest)).hexdigest()
        write(mutated_manifest, manifest)
        overlays[ROOT / "MANIFEST.json"] = mutated_manifest
        argv = ["/usr/bin/bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-net"]
        for real, fixture in overlays.items():
            argv.extend(("--ro-bind", str(fixture), str(real)))
        argv.extend(("--chdir", str(ROOT), "--", "./check.sh", "positive"))
        result = subprocess.run(argv, text=True, capture_output=True, check=False, env=os.environ)
        out = json.loads(result.stdout)
        expected = f"render matrix incomplete: missing=[('sweep', {swing_frame}, 'L.shoulder', 1)]"
        insist(result.returncode == 2 and out.get("reason") == expected,
               f"missing maximum-swing pair did not trigger the render gate: {result.stdout} {result.stderr}")
        return {"argv": argv, "rc": result.returncode, "rejection": out,
                "omitted_max_swing_frame": swing_frame, "retained_minimum_clearance_frame": clearance_frame}


def depth_refusal():
    argv = ["/usr/bin/bash", "panel/RUN_AT_DEPTH0.sh", "--check-only"]
    proc = subprocess.run(argv, env={**os.environ, "NEWTON_PROFUNDIDAD": "1"}, text=True,
                          capture_output=True, check=False)
    doc = json.loads(proc.stderr)
    insist(proc.returncode == 5 and not proc.stdout and doc["reason"] == "recursion_obrero_vetada",
           "worker mode reached host admission or media verification")
    return {"argv": argv, "environment": {"NEWTON_PROFUNDIDAD": "1"}, "rc": proc.returncode,
            "rejection": doc}


def unscoped_refusal():
    argv = ["/usr/bin/bash", "panel/RUN_AT_DEPTH0.sh", "--inside", "--check-only", "15"]
    depth = {name: "0" for name in ("SWARM_DEPTH", "NEWTON_DEPTH", "NEWTON_PROFUNDIDAD")}
    proc = subprocess.run(argv, env={**os.environ, **depth}, text=True, capture_output=True, check=False)
    out = json.loads(proc.stdout)
    refusal = json.loads(proc.stderr)
    insist(proc.returncode == 2 and out["status"] == "SCOPE_MISMATCH"
           and refusal["reason"] == "containment_mismatch", "unscope check reached media verification")
    return {"argv": argv, "environment": depth, "rc": proc.returncode, "scope": out, "rejection": refusal}


def scoped_panel():
    argv = ["/usr/bin/bash", "panel/RUN_AT_DEPTH0.sh", "--check-only"]
    depth = {name: "0" for name in ("SWARM_DEPTH", "NEWTON_DEPTH", "NEWTON_PROFUNDIDAD")}
    entry_priority = os.getpriority(os.PRIO_PROCESS, 0)
    proc = subprocess.run(argv, env={**os.environ, **depth}, text=True, capture_output=True, check=False)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())
    documents = [json.loads(line) for line in proc.stdout.splitlines()]
    insist([row["status"] for row in documents] ==
           ["ADMIT", "CONTAINED", "PASS", "ADMIT", "VERIFIED", "ADMIT", "VERIFIED"],
           "panel media verification ordering or scope readback changed")
    insist(documents[1]["entry_niceness"] == documents[1]["niceness"] == entry_priority,
           "panel changed the entry niceness")
    registry = read(OUT / "panel-movies/PACKS.json")
    packs = registry["packs"]
    insist(documents[2]["candidate_sha256"] == registry["candidate_sha256"],
           "lane gate and panel registry verified different scenes")
    insist({row["movie_sha256"] for row in documents if row["status"] == "VERIFIED"} ==
           {value["sha256"] for value in packs.values()}, "panel verified unexpected movies")
    return {"argv": argv, "environment": depth, "rc": proc.returncode, "stdout": documents,
            "entry_niceness":entry_priority}


def mismatched_panel_priority():
    from scoped import admit

    admission = admit()
    inherited = os.getpriority(os.PRIO_PROCESS, 0)
    wrong = 1 if inherited == 0 else 0
    argv = ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
            "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0", "--",
            "/usr/bin/taskset", "-c", "0-15", "/usr/bin/bash", "panel/RUN_AT_DEPTH0.sh",
            "--inside", "--check-only", str(wrong)]
    depth = {name: "0" for name in ("SWARM_DEPTH", "NEWTON_DEPTH", "NEWTON_PROFUNDIDAD")}
    proc = subprocess.run(argv, env={**os.environ, **depth}, text=True, capture_output=True, check=False)
    scope, refusal = json.loads(proc.stdout), json.loads(proc.stderr)
    insist(proc.returncode == 2 and scope["status"] == "SCOPE_MISMATCH"
           and scope["cpu_affinity"] == list(range(16)) and scope["scope"].endswith(".scope")
           and scope["memory.high"] == 6*1024**3 and scope["memory.max"] == 8*1024**3
           and scope["memory.swap.max"] == 0
           and scope["niceness"] == inherited and scope["entry_niceness"] == wrong
           and refusal["reason"] == "containment_mismatch",
           "wrong niceness reached media verification or another scope limit differed")
    return {"argv":argv, "environment":depth, "rc":proc.returncode, "scope":scope,
            "admission":admission, "rejection":refusal}


def panel_fixture():
    """Exercise the same first-release and diagnostic functions without a viewer."""
    protocol = F.C.load_protocol()
    slots = F.P.primaries(protocol)
    ids = read(OUT / "panel-movies/PACKS.json")["packs"]
    packs = [ROOT / "panel/packs" / identifier for identifier in sorted(ids)]
    cases = {}
    with TemporaryDirectory(prefix=".playback-fixture-", dir=OUT) as td:
        root = Path(td)
        F.STATE = root
        for pack in packs:
            manifest, digest = F.R.load_manifest(pack)
            views = {
                "pack": str(pack), "movie_sha256": manifest["movie"]["sha256"], "manifest_sha256": digest,
                "slots": {slot: {"seat": protocol["seats"][slot]["seat"], "viewer_token": f"fixture-{slot}"}
                          for slot in slots},
            }
            F.C.write_json(F.P.panel_root(root, pack) / "viewers.json", views)

        unsealed, missing = F.require(root)
        insist(len(missing) == len(packs) * len(slots) and not any(unsealed.values()),
               "first-view release did not hold for missing accounts")
        cases["missing_playback"] = "HOLD"
        insist(all({path.name for path in Path(directory).iterdir()} == {"movie.mp4", "request.json"}
                   for directory in missing), "diagnostic material leaked into the movie-only handoff")

        for pair_index, pack in enumerate(packs):
            for slot_index, slot in enumerate(slots):
                directory = F.handoff_dir(pack, root, slot)
                binding = read(directory / "request.json")
                account = {
                    "schema": "sn-c-joint.playback-account.v1", "medium": "continuous_video", "rate": "1/1",
                    "complete": True, "viewer_id": f"fixture-viewer-{slot_index}",
                    "playback_receipt_id": f"fixture-session-{pair_index}-{slot_index}",
                    "request_sha256": F.digest(directory / "request.json"),
                    **{key: binding[key] for key in ("movie_sha256", "viewer_token", "slot", "seat",
                                                    "first_pts", "last_pts", "end_pts")},
                    "account": f"Fixture {pair_index}-{slot_index}. This synthetic account contains no pixel observation.",
                }
                evidence = root / "submission.json"
                for name, variant in (
                    ("image_only", {**account, "medium": "sampled_png", "frames_opened": 100}),
                    ("wrong_movie", {**account, "movie_sha256": "0" * 64}),
                    ("early_exit", {**account, "end_pts": account["last_pts"], "complete": False}),
                    ("wrong_rate", {**account, "rate": "2/1"}),
                ):
                    write(evidence, variant)
                    try:
                        F.submit(pack, root, slot, evidence)
                    except ValueError:
                        insist(not (directory / "seal.json").is_file(), f"refused {name} created a seal")
                    else:
                        raise RuntimeError(f"invalid first-view control cleared the gate: {name}")
                    cases[name] = "HOLD"
                try:
                    D.build_diagnostic(pack, root, slot, 0, "fixture-nonce", 2)
                except F.C.Refused as refusal:
                    insist(refusal.reason == "movie_playback_account_required", "diagnostic refusal changed")
                    cases["diagnostics_before_playback"] = "HOLD"
                else:
                    raise RuntimeError("unsealed input reached diagnostic context")
                write(evidence, account)
                F.submit(pack, root, slot, evidence)

        receipts, missing = F.require(root)
        insist(not missing and all(set(views) == set(slots) for views in receipts.values()),
               "valid scripted receipts did not release the fixture")
        pack, slot = packs[0], slots[0]
        brief = F.P.panel_root(root, pack) / "brief.json"
        contract = read(F.REVIEW / "anchors/ACTION_CONTRACT.json")
        F.C.write_json(brief, {"text": "Scripted fixture brief.", "contract": contract})
        ctx, _, meta = D.build_diagnostic(pack, root, slot, 0, "fixture-nonce", 2)
        digest = receipts[pack.name][slot]
        insist(meta["playback_sha256"] == digest and digest in ctx and "movie, watch it" not in ctx,
               "released diagnostic context did not bind to the first playback")
        cases["bound_scripted_playback"] = "DIAGNOSTICS_RELEASED"

        manifest, _ = F.R.load_manifest(pack)
        diagnostic_account = "A diagnostic-only phrase reserved for the negative quote test."
        for segment in F.P.plan_segments(manifest, protocol):
            number = segment["segment"]
            directory = F.P.blind_dir(root, pack, slot, number)
            F.C.write_json(directory / "seal.json", {"segment": number, "response_sha256": "fixture"})
            F.C.write_json(directory / "response.json", {
                "segment": segment, "pixel_access": True, "frames_opened": segment["count"],
                "account": diagnostic_account, "events": [], "evidence": [], "unclear": [],
            })
        first_account = F.sealed(pack, root, slot)["playback"]["account"]
        ctx, _, meta = D.build_playback_match(pack, root, slot, "fixture-match")
        insist(meta["playback_sha256"] == digest and first_account in ctx and diagnostic_account not in ctx,
               "action judge was shown a diagnostic account in place of first playback")
        elements = F.P.A.compile_contract(contract)
        judgement = {"movie_sha256": manifest["movie"]["sha256"], "viewer_slot": slot, "order_ok": True,
                     "elements": {element["id"]: {"named": True, "quote": diagnostic_account,
                                                  "segment": 0, "field": "account"} for element in elements}}
        try:
            D.verify_playback_judgment(judgement, [], elements)
        except F.C.Refused as refusal:
            insist(refusal.reason == "quote_not_verbatim", "diagnostic-only quote refusal changed")
            cases["diagnostic_only_action_quote"] = "HOLD"
        else:
            raise RuntimeError("diagnostic-only observation cleared the first-view action judgement")
    return {"cases": cases, "status": "PASS", "observer_dispatched": False,
            "evidence_kind": "scripted contract test"}


def main():
    mode = sys.argv[1]
    command = [sys.executable, "-IB", "verify_revision.py", mode]
    if mode == "panel":
        receipt = {"fixture": panel_fixture(), "commands": [depth_refusal(), unscoped_refusal()]}
    elif mode == "panel-scope":
        receipt = {"commands": [scoped_panel(), mismatched_panel_priority()]}
    elif mode == "render":
        receipt = {"commands": [missing_pair()]}
    else:
        raise ValueError(f"unknown contrast {mode}")
    receipt["commands"].append({"argv": command, "rc": 0})
    receipt["measurement_tag"] = "[MEASURED]"
    receipt["candidate_sha256"] = read(OUT / "CANDIDATE_PIN.json")["sha256"]
    write(OUT / f"revision-{mode}.json", receipt)
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (F.C.Harness, RuntimeError, OSError, ValueError, KeyError, IndexError) as error:
        print(json.dumps({"reason": str(error), "retry_when": "when the input pins and lane fixtures verify",
                          "next_command": [sys.executable, "-IB", *sys.argv]}), file=sys.stderr)
        sys.exit(2)
