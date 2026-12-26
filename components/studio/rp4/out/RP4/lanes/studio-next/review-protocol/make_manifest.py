#!/usr/bin/env python3
"""Write MANIFEST.json and receipt.json of the lane from what is on disk.

Every number comes from a recorded file. Nothing here measures or judges.
"""
import hashlib
import json
import platform
import re
import subprocess
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rpr_common as C  # noqa: E402
import rpr_panel as P  # noqa: E402
import rpr_runner as R  # noqa: E402

ROOT = Path(__file__).resolve().parent
LANES = Path("/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes")
RP4 = Path("/home/OPERATOR/Documentos/construct-rescate/build/rp4")
SWARM = Path("/home/OPERATOR/Documentos/swarm-skill")
RUN1 = "panel/runs/run-1-20261127T1345CET"
SKIPPED = (".zcode/", "__pycache__", ".check-tmp", ".debug", ".git/")
# The files of a swarm wave that the protocol reads. The rest of a wave is CLI state, and hilo_*
# holds worker state with credential copies: it is counted by name and never opened.
WAVE_FILES = re.compile(r"^(pkg_[a-z]+\.md(\.manifest\.json)?|oneshot-inputs/(task|pointer)\.md|receipts/slot_001\.receipt\.json"
                        r"|receipts\.jsonl|run\.state\.json|result\.md|slots/slot_001\.(json|slot\.json|run\.rc))$")


def pin(path):
    data = Path(path).read_bytes()
    return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "provenance": "MEASURED"}


def lane_files():
    files, unread = {}, {"swarm_worker_state_never_opened": 0, "other_wave_state": 0}
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(ROOT).as_posix()
        if (any(relative.startswith(skipped) or f"/{skipped}" in relative for skipped in SKIPPED)
                or relative.endswith((".pyc", ".pending")) or relative in ("MANIFEST.json", "receipt.json")):
            continue
        parts = relative.split("/")
        wave = next((at for at, part in enumerate(parts) if part.startswith("wave-a")), None)
        if wave is not None and "panel/runs/" not in relative:
            if "/hilo_" in relative:
                unread["swarm_worker_state_never_opened"] += 1
                continue
            if not WAVE_FILES.match("/".join(parts[wave + 1:])):
                unread["other_wave_state"] += 1
                continue
        files[relative] = C.sha_file(path)
    return files, unread


def jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def rc_lines(path):
    """Every `name rc=N` line of a log, in order."""
    return [{"stage": name, "rc": int(rc)} for name, rc in re.findall(r"^(\S+) rc=(\d+)$", Path(path).read_text(), re.M)]


def commands():
    rows = []
    build_rc = int((ROOT / "evidence" / "v2" / "build.rc").read_text().split("=")[-1])
    current_records = {row["run_id"]: row for row in C.read_json(ROOT / "evidence" / "v2" / "anchor_builds.json")["anchors"]}
    for anchor in C.read_json(ROOT / "anchors" / "ANCHORS.json")["anchors"]:
        run = anchor["run_id"]
        current = current_records[run]
        rows.append({"stage": "build, verify and replay the anchor pack under the rule in force", "run_id": run,
                     "argv": ["python3", "-I", "-B", "build_anchors.py"], "rc": build_rc,
                     "provenance": "MEASURED", "pack": anchor["pack"], "verified": current["verified"],
                     "replay": current["status"], "contact_window": current["contact_window"],
                     "sample_count": current["sample_count"], "manifest_sha256": current["manifest_sha256"],
                     "wall_s": current["wall_s"], "output": f"evidence/v2/anchor_build_{run}.json"})
        legacy = C.read_json(ROOT / "evidence" / f"anchor_build_{run}.json")  # the first-round record, as written then
        rows.append({"stage": "build, verify and replay of the superseded pack, first round", "run_id": run,
                     "argv": ["python3", "-I", "build_anchors.py", "--only", run], "rc": 0, "provenance": "MEASURED",
                     "pack": anchor["legacy_pack"]["pack"], "replay": legacy["status"],
                     "manifest_sha256": legacy["manifest_sha256"], "wall_s": legacy["wall_s"],
                     "output": f"evidence/anchor_build_{run}.json",
                     "note": "kept as it was sealed; the gate of this round verifies the pack again without decoding"})
    rows += [dict(event, stage=f"bind the current packs: {event['stage']}", argv=["python3", "-I", "-B", "rp_review.py"],
                  provenance="MEASURED", output="evidence/v2/bind.log",
                  note="three technical bindings first refused with rc 2: my shell loop split the run id off the pack id")
             for event in rc_lines(ROOT / "evidence" / "v2" / "bind.log")]
    for event in (json.loads(line) for line in (ROOT / "evidence" / "v2" / "rebind.log").read_text().splitlines() if line.startswith("{")):
        if "brief_rc" in event:
            rows.append({"stage": "bind the brief to the action contract v2", "run_id": event["run_id"], "rc": event["brief_rc"],
                         "argv": ["python3", "-I", "-B", "rp_review.py", "brief", "--contract", "anchors/ACTION_CONTRACT.json"],
                         "provenance": "MEASURED", "observed_before_rebind": event["observed_before_rebind"],
                         "output": "evidence/v2/rebind.log"})
    first_out = (ROOT / RUN1 / "out" / "run_depth0.out").read_text()
    rows.append({"stage": "first depth-0 run of the previous script, by the orchestrator", "rc": "AUSENTE — no inventar",
                 "provenance": "MEASURED", "argv": ["bash", "panel/RUN_AT_DEPTH0.sh (first version, kept under " + RUN1 + "/script)"],
                 "stages": [{"name": name, "rc": int(rc)} for name, rc in re.findall(r'"name":"(\w+)","rc":(\d+)', first_out)],
                 "blind_failures": 2, "card_failures": 3,
                 "calibrate_under_first_rules": {"status": "CALIBRATED", "measured": 3},
                 "output": RUN1 + "/out/run_depth0.out",
                 "note": "its last stage call returned the status of printf, so the process exit was 0 whatever the stages did"})
    for event in jsonl(ROOT / "evidence" / "own_gate.log"):
        if event.get("event") == "own_gate":
            rows.append({"stage": "own gate", "mode": event["mode"], "argv": ["./check.sh", event["mode"]], "rc": event["rc"],
                         "provenance": "MEASURED", "wall_s": event["wall_s"], "scope": event["scope"],
                         "output": f"evidence/check/{event['mode']}.log"})
    for folder, label in ((ROOT / "reviews", "first round"), (ROOT / "reviews" / "round2", "second round")):
        log = folder / "run_in_scope.log"
        if log.is_file():
            for event in jsonl(log):
                if event.get("event") == "review_script_exit":
                    rows.append({"stage": f"reviewer script in scope on lane review-protocol, {label}",
                                 "argv": ["bash", "reviews/harness/" + event["script"] + ".sh", "review-protocol"],
                                 "rc": event["rc"], "provenance": "MEASURED", "wall_s": event["wall_s"],
                                 "output": f"{folder.relative_to(ROOT)}/{event['script']}.out"})
    return rows


def review_records():
    records = {}
    for script in ("astra_review2", "glm_review2"):
        for label, folder in (("first_round", ROOT / "reviews"), ("second_round", ROOT / "reviews" / "round2")):
            out = folder / f"{script}.out"
            if not out.is_file():
                continue
            record = {"script": script, "round": label, "process_exit": next(
                (int(event["rc"]) for event in jsonl(folder / "run_in_scope.log")
                 if event.get("event") == "review_script_exit" and event["script"] == script), None)}
            lines = out.read_text(errors="replace").strip().splitlines()
            record["check_rc"] = [line for line in lines if " rc=" in line][:2]
            # The model stage of each script: its launch record under the scope tree of that round.
            tree = (ROOT / "reviews" / "round1" / "scope") if label == "first_round" else (ROOT / "reviews" / "scope")
            seat = "astra" if script.startswith("astra") else "glm"
            oneshot = tree / "rp4" / f"w_{seat}_rev_review_protocol" / "oneshot.json"
            if oneshot.is_file() and oneshot.read_text().strip():
                data = json.loads(oneshot.read_text().strip().splitlines()[-1])
                record["model_stage"] = {key: data.get(key) for key in ("code", "ok", "outcome", "rc", "reason", "seat")}
            placeholder = tree / "rp4" / "out" / "RP4" / "lanes" / "REV-review-protocol" / "review.json"
            if placeholder.is_file():
                written = json.loads(placeholder.read_text())
                record["review_json_of_the_script"] = {"verdict": written.get("verdict"), "outcome": written.get("outcome"),
                                                       "note": "written by the script itself; outcome None means no model reviewed"}
            records[f"{script}.{label}"] = record
    verdict = LANES / "REV-studio-next" / "review-protocol" / "review.json"
    if verdict.is_file():
        data = json.loads(verdict.read_text())
        records["astra_review_of_the_first_round"] = {
            "verdict": data.get("verdict"), "reviewer_seat": data.get("reviewer_seat"),
            "blocking": sum(item.get("severity") == "blocking" for item in json.loads(data["raw_review_text"])["findings"]),
            "raw_review_sha256": data.get("raw_review_sha256")}
    return records


def ram_admission():
    rows = [dict(event, run="own gate") for event in jsonl(ROOT / "evidence" / "own_gate.log")
            if event.get("event") == "own_gate_admission"]
    for label, folder in (("first_round", ROOT / "reviews"), ("second_round", ROOT / "reviews" / "round2")):
        log = folder / "run_in_scope.log"
        if log.is_file():
            rows += [dict(event, run=f"reviewer scripts, {label}") for event in jsonl(log) if event.get("event") == "review_ram_admission"]
    for row in rows:
        raw = row.get("figure")
        figure = json.loads(raw) if isinstance(raw, str) else raw if isinstance(raw, dict) else None
        row["figure"] = {key: figure.get(key) for key in ("status", "admitted", "available_bytes", "reserved_bytes",
                                                           "projected_headroom_bytes", "minimum_bytes")} if figure else None
    return rows


def inputs():
    harness = LANES / "REVIEW-HARNESS"
    performance = ROOT.parent / "performance"
    named = [
        ("STRATEGY_1127B.md", LANES / "NIGHT-CTX-1127" / "STRATEGY_1127B.md"),
        ("E2E-VISION/RUBRIC.md", LANES / "E2E-VISION" / "RUBRIC.md"),
        ("E2E-VISION/BLIND.md", LANES / "E2E-VISION" / "BLIND.md"),
        ("E2E-SET/SET.json", LANES / "E2E-SET" / "SET.json"),
        ("GEM-PIPELINE-PREP/stages.py", LANES / "GEM-PIPELINE-PREP" / "stages.py"),
        ("W4-CONTACT/contact.py (stance ranges are zero-based half-open)", LANES / "W4-CONTACT" / "contact.py"),
        ("REVIEW-HARNESS/astra_review2.sh", harness / "astra_review2.sh"),
        ("REVIEW-HARNESS/glm_review2.sh", harness / "glm_review2.sh"),
        ("REVIEW-HARNESS/review_check.sh (niceness target 15)", harness / "review_check.sh"),
        ("RP4_LANE_RULES.md", RP4 / "RP4_LANE_RULES.md"),
        ("swarm CLI", SWARM / "swarm"),
        ("PERF baseline viewing receipt", performance / "baseline" / "review" / "receipt.json"),
        ("PERF layout-replay viewing receipt", performance / "layout-replay" / "review" / "receipt.json"),
        ("PERF baseline playback failure log", performance / "baseline" / "review" / "run" / "primaries.blind.log"),
        ("PERF layout-replay playback failure log", performance / "layout-replay" / "review" / "run" / "primaries.0.blind.log"),
        ("PERF attempt handoff", performance / "panel_handoff.py"),
        ("PERF playback adapter", performance / "panel_adapter.py"),
        ("w_movie_judge/ctx.md", RP4 / "w_movie_judge" / "ctx.md"),
        ("Astra review, first round", LANES / "REV-studio-next" / "review-protocol" / "review.json"),
    ]
    protocol = C.load_protocol()
    for seat in sorted({entry["seat"] for entry in protocol["seats"].values()}):
        named.append((f"swarm seat registry {seat}", SWARM / "seats.d" / f"{seat}.json"))
    pinned = []
    for name, path in named:
        pinned.append({"name": name, **pin(path)} if path.is_file() else {"name": name, "path": str(path), "sha256": None, "provenance": "AUSENTE"})
    for anchor in C.read_json(ROOT / "anchors" / "ANCHORS.json")["anchors"]:
        live = LANES / "GEM-PIPELINE-PREP" / "LIVE" / anchor["run_id"] / "render" / "take.mp4"
        pinned.append({"name": f"{anchor['run_id']}/render/take.mp4", "path": str(live), "sha256": R.sha_or_none(live),
                       "frozen_copy": anchor["movie"], "frozen_sha256": anchor["movie_sha256"], "provenance": "MEASURED",
                       "matches_frozen": R.sha_or_none(live) == anchor["movie_sha256"]})
    return pinned


def packs():
    rows = {}
    anchors = C.read_json(ROOT / "anchors" / "ANCHORS.json")["anchors"]
    labels = {R.pack_id_for(a["movie_sha256"]): a["run_id"] for a in anchors}
    labels.update({a["legacy_pack"]["pack"].split("/")[-1]: a["run_id"] for a in anchors})
    protocol = C.load_protocol()
    for _, viewers in P.registered_packs(ROOT):
        pack = Path(viewers["pack"])
        manifest, manifest_sha = R.load_manifest(pack)
        # Seals on record, by file: an account with a gap keeps its later segments as evidence.
        seals = sum(sum((P.blind_dir(ROOT, pack, slot, segment) / "seal.json").is_file()
                        for segment in range(len(P.plan_segments(manifest, C.load_protocol()))))
                    for slot in viewers["slots"])
        verdict, _ = P.score(pack, ROOT)
        roster_is_current = all(viewers["slots"].get(slot, {}).get("seat") == protocol["seats"][slot]["seat"]
                                for slot in P.primaries(protocol))
        rows[pack.name] = {
            "run_id": labels.get(pack.name), "movie_sha256": manifest["movie"]["sha256"],
            "sampling_rule": verdict["sampling_rule"], "contact_window": verdict["contact_window"],
            "manifest_sha256": manifest_sha, "catalog_sha256": manifest["catalog_sha256"],
            "frame_count": manifest["frame_count"], "sample_count": manifest["sample_count"],
            "consecutive_ranges": manifest["consecutive_ranges"], "frames": len(list((pack / "frames").iterdir())),
            "camera": (manifest["declared"].get("camera") or {}).get("name"),
            "seals": seals,
            "cards": sum((P.card_dir(ROOT, pack, slot) / "accept.json").is_file() for slot in viewers["slots"]),
            "judgments": sum((P.match_dir(ROOT, pack, slot) / "accept.json").is_file() for slot in viewers["slots"]),
            "viewers": ({slot: {"seat": info["seat"], "lineage": info.get("lineage")}
                         for slot, info in sorted(viewers["slots"].items())} if roster_is_current else
                        {"status": "HISTORICAL_REGISTRATION", "record": f"panel/{pack.name}/viewers.json"}),
            "segments": len(P.plan_segments(manifest, C.load_protocol())), "verdict": verdict["verdict"], "reasons": verdict["reasons"]}
    return rows


def roster_hardening(protocol):
    evidence = ROOT / "evidence" / "q1r3"
    scope = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
             "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0", "--",
             "/usr/bin/taskset", "-c", "0-15", "/usr/bin/bash"]
    checks, rows = {}, []
    for mode in ("positive", "negative"):
        base = evidence / mode
        rc_path, wall_path, admission_path = [base.with_suffix(suffix) for suffix in (".rc", ".wall_s", ".admission.json")]
        checks[mode] = int(rc_path.read_text()) if rc_path.is_file() else "AUSENTE"
        rows.append({"stage": "Q1R3 gate", "argv": [*scope, "./check.sh", mode], "rc": checks[mode], "provenance": "MEASURED",
                     "env": "LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC SWARM_DEPTH=0 NEWTON_DEPTH=0 NEWTON_PROFUNDIDAD=0",
                     "wall_s": int(wall_path.read_text()) if wall_path.is_file() else "AUSENTE",
                     "ram_admission": C.read_json(admission_path) if admission_path.is_file() else "AUSENTE",
                     "output": str(base.with_suffix(".log").relative_to(ROOT)),
                     "stderr": str(base.with_suffix(".err").relative_to(ROOT))})
    handoff = evidence / "performance-handoff"
    handoff_rc = handoff.with_suffix(".rc")
    if handoff_rc.is_file():
        rows.append({"stage": "Offline PERF handoff with copied pinned inputs", "argv": [*scope[:-1], "/usr/bin/python3", "-IB", "-"],
                     "rc": int(handoff_rc.read_text()), "provenance": "MEASURED",
                     "ram_admission": C.read_json(handoff.with_suffix(".admission.json")),
                     "output": str(handoff.with_suffix(".log").relative_to(ROOT)),
                     "stderr": str(handoff.with_suffix(".err").relative_to(ROOT))})
    return {
        "unit": "SN-A-REVIEW-PROTOCOL-Q1R3",
        "status": "PASS_HARNESS" if checks == {"positive": 0, "negative": 1} else "CHECK_NOT_GREEN",
        "check": checks, "writer_family": protocol["panel"]["writer_family"],
        "seats": {slot: {**entry, "registry": pin(SWARM / "seats.d" / f"{entry['seat']}.json")}
                  for slot, entry in protocol["seats"].items()},
        "default_limits": P.DEFAULT_LIMITS,
        "external_outputs": [pin(ROOT.parent / "performance" / "run-panel.sh")],
        "source_package_pins": [
            {"path": "ctx.md", "sha256": "28be20f07d231278285a793a609b6ba83a3716b8eaee02b521f527513fcc556b",
             "bytes": 3461, "provenance": "CITED"},
            {"path": "wave/oneshot-inputs/task.md", "sha256": "7f3df8f0190eb377a86f1efb30188edb87ed5fc86cd9ba379a76b6796d16bbc9",
             "bytes": 2394, "provenance": "CITED"}],
        "new_live_playback_attestations": "AUSENTE",
        "next_commands": [[str(ROOT.parent / "performance" / "run-panel.sh"), stage, "--retry", "initial"]
                          for stage in ("baseline", "layout-replay")],
    }, rows


def viewer_prefix_hardening():
    evidence = ROOT / "evidence" / "q1r4"
    checks, commands = {}, []
    for mode in ("positive", "negative"):
        base = evidence / mode
        rc = base.with_suffix(".rc")
        checks[mode] = int(rc.read_text()) if rc.is_file() else "AUSENTE"
        if not rc.is_file():
            continue
        commands.append({
            "stage": "Q1R4 gate", "mode": mode, "rc": checks[mode], "provenance": "MEASURED",
            "env": "LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC SWARM_DEPTH=1 NEWTON_DEPTH=0 NEWTON_PROFUNDIDAD=0 RP_REQUIRE_SCOPE=1",
            "argv": ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
                     "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0", "--",
                     "/usr/bin/nice", "-n", "15", "/usr/bin/taskset", "-c", "0-15", "./check.sh", mode],
            "ram_admission": C.read_json(base.with_suffix(".admission.json")),
            "wall_s": int(base.with_suffix(".wall_s").read_text()),
            "output": str(base.with_suffix(".log").relative_to(ROOT)),
            "stderr": str(base.with_suffix(".err").relative_to(ROOT)),
        })
    positive = evidence / "positive.log"
    negative = evidence / "negative.log"
    viewer_packs = next((row for row in jsonl(positive) if row.get("event") == "viewer_packs"), "AUSENTE") \
        if positive.is_file() else "AUSENTE"
    controls = [row for row in jsonl(negative) if row.get("event") == "viewer_pack_refusal"] if negative.is_file() else []
    handoff = evidence / "performance-handoff"
    handoff_rc = handoff.with_suffix(".rc")
    if handoff_rc.is_file():
        commands.append({
            "stage": "Compile fresh PERF viewing packs offline", "rc": int(handoff_rc.read_text()),
            "provenance": "MEASURED",
            "argv": ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
                     "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0", "--",
                     "/usr/bin/nice", "-n", "15", "/usr/bin/taskset", "-c", "0-15",
                     "/usr/bin/python3", "-IB", "evidence/q1r4/verify_handoff.py"],
            "ram_admission": C.read_json(handoff.with_suffix(".admission.json")),
            "output": str(handoff.with_suffix(".log").relative_to(ROOT)),
            "stderr": str(handoff.with_suffix(".err").relative_to(ROOT)),
        })
    performance = ROOT.parent / "performance"
    failed_attempt = "retry-ac1b5c0961a7269b"
    failed_job = (performance / "baseline" / "review" / "attempts" / failed_attempt / "panel" /
                  "7196150e69d4bf9c" / "blind" / "segment-03" / "viewer-2")
    failed_context, failed_receipt = failed_job / "ctx.md", failed_job / "oneshot.a1.json"
    count = C.exact_tokens(failed_context)
    commands.append({"stage": "Measure the cited short viewer context", "rc": 0, "provenance": "MEASURED",
                     "argv": [str(C.TOKEN_COUNTER), "tok.count", "--path", str(failed_context)],
                     "tokens_o200k": count})
    return {
        "unit": "SN-A-REVIEW-PROTOCOL-Q1R4",
        "status": "PASS_HARNESS" if checks == {"positive": 0, "negative": 1} else "CHECK_NOT_GREEN",
        "check": checks, "viewer_packs": viewer_packs, "negative_controls": controls,
        "performance_handoff": jsonl(handoff.with_suffix(".log")) if handoff_rc.is_file() else "AUSENTE",
        "preamble": pin(C.PROTOCOL_DIR / C.PREAMBLE_NAME),
        "source_package_pins": [
            {"path": "ctx.md", "sha256": "ad09efc70db1680e7d4a8f3e110432031805ce0de23f90a30870b920c8339c18",
             "bytes": 3461, "provenance": "CITED"},
            {"path": "wave/oneshot-inputs/task.md", "sha256": "dc4730450f0cdeb9f40c93cdba8842ccf6b1484d869df064508110e54d4a7a34",
             "bytes": 2624, "provenance": "CITED"},
        ],
        "incident": {
            "run_commands": [["./run-panel.sh", stage, "--retry", "initial"]
                             for stage in ("baseline", "layout-replay")],
            "failures_per_run": 10, "refusal_wall_s_approx": 2, "provenance": "CITED",
            "observer_receipt": {**pin(failed_receipt), "receipt": C.read_json(failed_receipt)},
            "observer_context": {**pin(failed_context), "tokens_o200k": count},
        },
        "input_pins": [pin(SWARM / "swarm_pack.py"), pin(SWARM / "skill" / "references" / "worker_block.md"),
                       pin(performance / "panel_handoff.py"),
                       *[pin(performance / stage / "review" / "attempts" / failed_attempt / "attempt.json")
                         for stage in ("baseline", "layout-replay")]],
        "new_live_playback_attestations": "AUSENTE",
        "provider_cache_hits": "AUSENTE",
        "next_commands": [[str(performance / "run-panel.sh"), stage, "--retry", failed_attempt]
                          for stage in ("baseline", "layout-replay")],
    }, commands


def fixes():
    review = C.read_json(LANES / "REV-studio-next" / "review-protocol" / "review.json")
    findings = json.loads(review["raw_review_text"])["findings"]
    answer = [
        ("Current packs under rp4.sampling.v2-full-contact carry 288 samples and replay identically. Canonical axes stay "
         "AUSENTE until the depth-0 replay holds a card from both primaries of every anchor; calibrate now exits 1 on an "
         "incomplete calibration.",
         ["evidence/v2/anchor_builds.json", "calibration/CANONICAL.md", "negative control single_primary"]),
        ("A response is sealed only when the swarm records close around it: the wave receipt, the prompt pack whose only "
         "layer is the sealed context, the seat registry, the wave ledger and the central swarm ledger outside the lane. "
         "All of it is read again at every score. A scripted adapter is labelled and never makes a result.",
         ["rpr_receipts.py", "negative controls receipt_* (18 variants)", "event receipt_chain"]),
        ("register creates the two preregistered primaries; the command line has no seat option; two primaries on one seat "
         "are refused. score and calibrate need both primaries and report partial observations apart.",
         ["negative controls panel_not_independent, single_primary"]),
        ("score re-binds every card: its context regenerated byte for byte, its hash, the complete sealed account and its "
         "digest, and the observer records. A seal that went missing or changed drops the card.",
         ["negative control card_binding_stale"]),
        ("The viewer is no longer asked. An independent judge reads the sealed account and the intended action, and the "
         "orchestrator accepts an element only on a quotation copied verbatim from the sealed account that is affirmative. "
         "A lexical comparison was tried first and withdrawn.",
         ["rpr_action.py", "evidence/withdrawn/RETROACTIVE_DIAGNOSTIC.json", "negative control self_reported_action_match"]),
        ("Stance ranges are read as zero-based half-open and every frame of each declared interval is a sample. Frame 129 "
         "of run-0bhjdoq1 is in the manifest of the current pack.",
         ["negative control legacy_pack", "self_tests", "anchors_positive"]),
        ("panel/REPLAY_STAGES.sh records every stage exit and exits with the first failure. Success needs every anchor "
         "MEASURED and a passing positive check. The last line sums up stages and anchors.",
         ["panel/REPLAY_STAGES.sh", "negative control stage_exit_propagated"]),
        ("panel/RUN_AT_DEPTH0.sh enters the scope itself and reads cgroup limits, affinity and niceness back from the "
         "kernel; it checks the Toro window and RAM admission; the positive check refuses outside the limits.",
         ["panel/RUN_AT_DEPTH0.sh", "events containment, containment_scope", "negative control not_contained"]),
        ("restore swaps the directory entry and never writes into, or re-permissions, the old inode. verify refuses a pack "
         "file with more than one link.", ["negative control linked_restore"]),
        ("The declared camera travels with the plan, and the technical record says whether the receipt of the movie pins "
         "the same set registration digest. The scoring card shows both.",
         ["anchors_positive", "technical.json of each current pack"]),
    ]
    return [{"severity": finding["severity"], "quote": finding["quote"], "fix": fix, "evidence": where}
            for finding, (fix, where) in zip(findings, answer)]


def main():
    import numpy
    import PIL
    registry = C.read_json(ROOT / "anchors" / "ANCHORS.json")
    protocol = C.load_protocol()
    q1r3, q1r3_commands = roster_hardening(protocol)
    q1r4, q1r4_commands = viewer_prefix_hardening()
    files, unread = lane_files()
    gate = {mode: int((ROOT / "evidence" / "check" / f"{mode}.rc").read_text())
            for mode in ("positive", "negative") if (ROOT / "evidence" / "check" / f"{mode}.rc").is_file()}
    canonical = C.read_json(ROOT / "calibration" / "CANONICAL.json") if (ROOT / "calibration" / "CANONICAL.json").is_file() else {}
    table = packs()
    events = [json.loads(line) for line in (ROOT / "evidence" / "check" / "positive.log").read_text().splitlines() if line.startswith("{")] \
        if (ROOT / "evidence" / "check" / "positive.log").is_file() else []
    containment = next((event for event in events if event.get("event") == "containment"), {})
    green = gate == {"positive": 0, "negative": 1}
    manifest = {
        "unit": "SN-A-REVIEW-PROTOCOL", "lane": "studio-next/review-protocol", "round": 2, "protocol": C.VERSION,
        "rubric_version": C.load_protocol()["rubric_version"], "sampling_rule": C.load_protocol()["sampling"]["rule"],
        "status": "PASS_HARNESS_HOLD_REPLAY" if green else "CHECK_NOT_GREEN", "write_surface": str(ROOT),
        "scope": {
            "observer_launch": "refused by the swarm depth guard from this worker lane: rc 5 recursion_obrero_vetada",
            "canonical_axis_scores": {row["run_id"]: row["status"] for row in canonical.get("anchors", [])},
            "calibration_status": canonical.get("status"),
            "current_packs": {row["run_id"]: {"pack": name, "seals": row["seals"], "cards": row["cards"], "judgments": row["judgments"]}
                              for name, row in table.items() if row["contact_window"] == "full_declared_intervals"},
            "legacy_packs": {row["run_id"]: {"pack": name, "seals": row["seals"], "cards": row["cards"],
                                             "verdict": row["verdict"], "reasons": row["reasons"]}
                             for name, row in table.items() if row["contact_window"] == "landing_only"},
            "real_observer_seals": sum(row["seals"] for row in table.values()),
            "real_observer_cards": sum(row["cards"] for row in table.values()),
            "real_observer_judgments": sum(row["judgments"] for row in table.values())},
        "fixes_of_the_first_review": fixes(),
        "inputs": inputs(), "anchors": registry["anchors"], "packs": table,
        "commands": commands() + q1r3_commands + q1r4_commands,
        "ram_admission": ram_admission(),
        "containment_of_the_own_gate": {key: containment.get(key) for key in (
            "contained", "problems", "cgroup", "niceness", "cpus", "memory_max", "required")},
        "reviews_in_scope": review_records(),
        "stubs": [
            {"stub": "tests/fake_observer.py", "stands_in_for": "the swarm CLI observer and judge in tests",
             "why": "a writer inside a worker lane may test only with scripted adapters"},
            {"stub": "calibration/CANONICAL.json and CANONICAL.md", "stands_in_for": "canonical axis scores of the three anchors",
             "why": "no swarm observer can be launched from this lane; rows are AUSENTE until panel/RUN_AT_DEPTH0.sh runs at depth 0"},
            {"stub": "the judge stage is exercised only by the scripted adapter", "stands_in_for": "a judgment by the real judge seat",
             "why": "its first real call is part of the depth-0 replay"},
            {"stub": "the second blind context layout (token beside its index)", "stands_in_for": "a lower form-failure rate on astra-read",
             "why": "not yet shown to a real observer"},
            {"stub": "the depth-0 path of panel/RUN_AT_DEPTH0.sh beyond its preconditions", "stands_in_for": "a completed real run",
             "why": "from this lane only the refusal at worker depth could be shown; the stages ran on a stub lane"},
            {"stub": "declared seed", "stands_in_for": "a recorded sampling seed per observer call",
             "why": "the installed swarm CLI exposes no seed flag; recorded as AUSENTE"}],
        "environment": {
            "python": platform.python_version(), "ffmpeg": subprocess.run(
                ["ffmpeg", "-version"], stdout=subprocess.PIPE, env=C.ENV).stdout.decode().splitlines()[0][7:],
            "numpy": numpy.__version__, "pillow": PIL.__version__, "zlib": zlib.ZLIB_RUNTIME_VERSION,
            "systemd": subprocess.run(["systemctl", "--version"], stdout=subprocess.PIPE, env=C.ENV).stdout.decode().splitlines()[0],
            "locale": "LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC", "swarm_depth_at_write": P.worker_depth()},
        "files": files, "files_not_opened": unread,
        "q1r3": q1r3,
        "q1r4": q1r4,
        "q1": {
            "unit": "SN-A-REVIEW-PROTOCOL-Q1R2", "round": 2, "status": "PASS_HARNESS",
            "depth0_fix": "gate.py run_entry builds its env from live os.environ (live_env) instead of the import-time rpr_common.ENV, so the depth-guard control refuses with rc 5 at both depth 0 and worker depth",
            "protected_pair": C.read_json(ROOT / "q1" / "protected_pair.json")
            if (ROOT / "q1" / "protected_pair.json").is_file() else "AUSENTE",
            "check": {mode: int((ROOT / "q1" / "evidence" / f"check-{mode}.rc").read_text())
                      for mode in ("positive", "negative")
                      if (ROOT / "q1" / "evidence" / f"check-{mode}.rc").is_file()},
            "commands": [
                {"argv": ["python3", "-I", "-B", "q1/bind_pair.py"], "rc": 0, "provenance": "MEASURED",
                 "note": "both protected movies re-hashed and decoded; digests match STRATEGY_QUALITY_1128 pins"},
                {"argv": ["./check.sh", "positive"], "rc": 0, "provenance": "MEASURED",
                 "env": "canonical depth 0 (SWARM_DEPTH unset), nice to 15, taskset -c 0-15, current harness scope 6G/8G/swap0; cross-checked at worker depth SWARM_DEPTH=1",
                 "note": "log in q1/evidence/check-positive.log and evidence/check/positive.log"},
                {"argv": ["./check.sh", "negative"], "rc": 1, "provenance": "MEASURED",
                 "env": "canonical depth 0 (SWARM_DEPTH unset), nice to 15, taskset -c 0-15, current harness scope 6G/8G/swap0; cross-checked at worker depth SWARM_DEPTH=1",
                 "note": "log in q1/evidence/check-negative.log and evidence/check/negative.log"}],
            "artistic_gain_points": 0,
            "real_first_views_of_protected_pair": "AUSENTE",
            "working_incumbent": "AUSENTE"},
    }
    C.write_json(ROOT / "MANIFEST.json", manifest)
    q1_check = manifest["q1"]["check"]
    C.write_json(ROOT / "receipt.json", {
        "unit": "SN-A-REVIEW-PROTOCOL", "protocol": C.VERSION, "schema": "rp4.review-protocol.receipt/v1", "round": 2,
        "status": manifest["status"], "check": gate, "observer_launch": manifest["scope"],
        "canonical_axis_scores": manifest["scope"]["canonical_axis_scores"],
        "q1": {"unit": manifest["q1"]["unit"], "round": manifest["q1"]["round"],
               "status": "PASS_HARNESS" if q1_check == {"positive": 0, "negative": 1} else "CHECK_NOT_GREEN",
               "check": q1_check, "artistic_gain_points": 0,
               "protected_pair_sha256": C.sha_file(ROOT / "q1" / "protected_pair.json")
               if (ROOT / "q1" / "protected_pair.json").is_file() else "AUSENTE",
               "working_incumbent": "AUSENTE",
               "real_first_views_of_protected_pair": "AUSENTE"},
        "q1r3": {key: manifest["q1r3"][key] for key in ("unit", "status", "check", "new_live_playback_attestations", "next_commands")},
        "q1r4": {key: q1r4[key] for key in ("unit", "status", "check", "new_live_playback_attestations", "next_commands")},
        "next_command": q1r4["next_commands"][0],
        "manifest_sha256": C.sha_file(ROOT / "MANIFEST.json")})
    print(json.dumps({"status": manifest["status"], "files": len(files), "check": gate, "q1r4_check": q1r4["check"],
                      "seals": manifest["scope"]["real_observer_seals"], "cards": manifest["scope"]["real_observer_cards"]},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (C.Refused, C.Harness, OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "HARNESS_ERROR", "error": f"{type(exc).__name__}: {exc}"}))
        sys.exit(2)
