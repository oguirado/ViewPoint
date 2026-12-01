"""Stage the pinned baseline and fresh viewing attempts without launching observers."""
import fcntl
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel_adapter import (REACH_PANEL, RECOIL_PANEL, ROOT, STOP_PANEL, TURN_PANEL, pair, paired_packs, panel,
                           panel_refusal, verify_blind_context)
from perf_paths import retained_review_receipt
from res720.contract import PANEL as RES720_PANEL
from footfall.contract import PANEL as FOOTFALL_PANEL, UNIT as FOOTFALL_UNIT
from gather.contract import PANEL as GATHER_PANEL, UNIT as GATHER_UNIT
from look.contract import PANEL as LOOK_PANEL, UNIT as LOOK_UNIT

BASELINE_ID = "59bd512853a701fc"
BASELINE_SHA = "374b9655d3d354afc671e2bfe37d7bd0c8a5010a9fc137082ead96f004505837"
BASELINE_MANIFEST_SHA = "bd6cc4a93ceb6d10f3df618a4df75da954dbdd10d5cbc218322abbdb1a3e0c59"
STAGES = ("baseline", "layout-replay", "qualified-replay", "q1")
DETACHED = {"SN-C-PERF-REACH": REACH_PANEL, "SN-C-PERF-STOP": STOP_PANEL,
            "SN-C-PERF-TURN": TURN_PANEL, "SN-C-PERF-RECOIL": RECOIL_PANEL,
            "SN-C-PERF-RES720": RES720_PANEL, FOOTFALL_UNIT: FOOTFALL_PANEL,
            GATHER_UNIT: GATHER_PANEL, LOOK_UNIT: LOOK_PANEL}


def require(ok, reason):
    if not ok:
        raise panel.C.Harness(reason)


def canonical(path):
    require(path.is_relative_to(ROOT) and path == path.resolve(), "review_path_outside_lane")
    return path


def stage_reviewers(root, pack, source, source_pack):
    movie_sha = panel.R.load_manifest(pack)[0]["movie"]["sha256"]
    destination = panel.panel_root(root, pack)
    canonical(destination / "viewers.json")
    panel.register(pack, root)
    for name in ("brief", "technical"):
        binding = panel.C.read_json(panel.panel_root(source, source_pack) / f"{name}.json")
        require(binding["movie_sha256"] == movie_sha, "viewing_movie_binding_mismatch")
        canonical(destination / f"{name}.json")
        panel.set_binding(pack, root, name, binding)
    viewing_rule = panel.C.load_protocol()["viewing"]["rule"]
    return blind_contexts(root, pack, stage=True, viewing_rule=viewing_rule)


def blind_contexts(root, pack, *, stage=False, viewing_rule=None):
    protocol = panel.C.load_protocol()
    segments = panel.plan_segments(panel.R.load_manifest(pack)[0], protocol)
    contexts = {}
    for slot in panel.primaries(protocol):
        for segment in segments:
            number = segment["segment"]
            directory = panel.blind_dir(root, pack, slot, number)
            for name in ("ctx.json", "ctx.md", "task.md"):
                canonical(directory / name)
            meta = (panel.ensure_blind_context(pack, root, slot, number) if stage
                    else panel.C.read_json(directory / "ctx.json"))
            if viewing_rule is not None:
                require(meta.get("viewing_rule") == viewing_rule, "viewing_attempt_rule_mismatch")
            verify_blind_context(pack, root, slot, meta, archive=not stage)
            require(panel.C.sha_file(directory / "task.md") == meta["task_sha256"], "blind_task_drift")
            contexts[f"{slot}/{number}"] = {key: meta[key] for key in ("ctx_sha256", "task_sha256")}
    return contexts


def baseline_source():
    root = ROOT / "review"
    pack = root / "packs" / BASELINE_ID
    receipt = panel.C.read_json(root / "receipt.json")
    require(receipt["pack_id"] == BASELINE_ID and receipt["verify"]["status"] == "VERIFIED"
            and receipt["replay"]["status"] == "REPLAY_IDENTICAL"
            and receipt["verify"]["movie_sha256"] == BASELINE_SHA
            and receipt["verify"]["manifest_sha256"] == receipt["replay"]["replayed_manifest_sha256"]
            == panel.C.sha_file(pack / "manifest.json") == BASELINE_MANIFEST_SHA,
            "historical_baseline_receipt_mismatch")
    return root, pack


def verify_baseline(root):
    baseline_source()
    receipt = panel.C.read_json(root / "receipt.json")
    pack = canonical(root / "packs" / panel.R.pack_id_for(BASELINE_SHA))
    result = panel.R.verify(pack, expected_sha=BASELINE_SHA)
    require(receipt["status"] == "READY_FOR_DEPTH_0" and receipt["baseline_pack_id"] == BASELINE_ID
            and receipt["baseline_manifest_sha256"] == BASELINE_MANIFEST_SHA
            and receipt["pack_id"] == pack.name and receipt["verify"] == result
            and receipt["replay"]["status"] == "REPLAY_IDENTICAL"
            and receipt["replay"]["replayed_manifest_sha256"] == result["manifest_sha256"]
            and receipt["contexts"] == blind_contexts(root, pack),
            "baseline_viewing_pack_unverified")
    return receipt


def stage_baseline(root):
    source, old_pack = baseline_source()
    canonical(root).mkdir(parents=True, exist_ok=True)
    with canonical(root / ".package.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pack = canonical(root / "packs" / panel.R.pack_id_for(BASELINE_SHA))
        if not pack.exists():
            old_manifest = panel.R.load_manifest(old_pack)[0]
            panel.R.build(old_pack / panel.R.MOVIE_NAME, BASELINE_SHA, old_manifest["declared"], pack)
        verified = panel.R.verify(pack, expected_sha=BASELINE_SHA)
        replayed = panel.R.replay(pack)
        contexts = stage_reviewers(root, pack, source, old_pack)
        receipt = {"status": "READY_FOR_DEPTH_0", "scope": "historical baseline blind viewing",
                   "baseline_pack_id": BASELINE_ID, "baseline_manifest_sha256": BASELINE_MANIFEST_SHA,
                   "pack_id": pack.name, "movie_sha256": BASELINE_SHA, "verify": verified, "replay": replayed,
                   "contexts": contexts, "observer_launches": 0,
                   "next_command": ["./run-panel.sh", "baseline"]}
        path = canonical(root / "receipt.json")
        if path.exists():
            require(panel.C.read_json(path) == receipt, "baseline_handoff_changed")
        else:
            panel.C.write_json(path, receipt, readonly=True)
        return receipt


def attempt_root(root, name):
    require(re.fullmatch(r"retry-[a-f0-9]{16}", name), "unknown_viewing_attempt")
    return canonical(root / "attempts" / name)


def load_attempt(root, name):
    attempt = attempt_root(root, name)
    record = panel.C.read_json(attempt / "attempt.json")
    require(record["review_root"] == str(attempt)
            and record["source_receipt_sha256"] == panel.C.sha_file(retained_review_receipt(root))
            and record["contexts"] == {name: blind_contexts(attempt, pack, viewing_rule=record.get("viewing_rule"))
                                       for name, pack in registered_packs(root).items()},
            "viewing_attempt_unverified")
    return record


def registered_packs(root):
    pairing = pair(root)
    if pairing:
        return paired_packs(root, pairing)
    name = panel.C.read_json(root / "receipt.json")["pack_id"]
    return {name: root / "packs" / name}


def prepare_retry(root, previous):
    canonical(root)
    source = root if previous == "initial" else Path(load_attempt(root, previous)["review_root"])
    viewing_rule = panel.C.load_protocol()["viewing"]["rule"]
    receipt_sha = panel.C.sha_file(retained_review_receipt(root))
    attempt_key = f"{viewing_rule}|{previous}"
    if root in DETACHED.values():
        attempt_key += f"|{receipt_sha}"
    token = hashlib.sha256(attempt_key.encode()).hexdigest()[:16]
    attempt = attempt_root(root, f"retry-{token}")
    attempt.mkdir(parents=True, exist_ok=True)
    with canonical(attempt / ".package.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = canonical(attempt / "attempt.json")
        if path.exists():
            record = load_attempt(root, attempt.name)
            require(record.get("viewing_rule") == viewing_rule, "viewing_attempt_rule_mismatch")
            return record
        packs = registered_packs(root)
        contexts = {name: stage_reviewers(attempt, canonical(pack), root, pack) for name, pack in packs.items()}
        for pack in packs.values():
            old = panel.load_viewers(source, pack)["slots"]
            new = panel.load_viewers(attempt, pack)["slots"]
            require(all(slot in old and old[slot]["viewer_token"] != new[slot]["viewer_token"] for slot in new),
                    "viewing_attempt_reused_slot_token")
        record = {"status": "READY_FOR_DEPTH_0", "previous_review_root": str(source),
                  "review_root": str(attempt), "source_receipt_sha256": receipt_sha,
                  "viewing_rule": viewing_rule, "contexts": contexts}
        panel.C.write_json(path, record, readonly=True)
        return record


def launch_root(root):
    protocol = panel.C.load_protocol()
    rule = protocol["viewing"]["rule"]
    for pack in registered_packs(root).values():
        segments = panel.plan_segments(panel.R.load_manifest(pack)[0], protocol)
        for slot in panel.primaries(protocol):
            for segment in segments:
                path = panel.blind_dir(root, pack, slot, segment["segment"]) / "ctx.json"
                if panel.C.read_json(canonical(path)).get("viewing_rule") != rule:
                    return prepare_retry(root, "initial")
    return {"review_root": str(root), "viewing_rule": rule}


def review_root(stage, previous=None):
    root = canonical(ROOT / stage / "review")
    if stage != "layout-replay":
        return root
    path = root / "receipt.json"
    detached = DETACHED.get(panel.C.read_json(path).get("round"))
    if detached is None:
        return root
    active = canonical(detached)
    require(panel.C.sha_file(path) == panel.C.sha_file(active / "receipt.json"), "active_pair_receipt_mismatch")
    if previous and previous != "initial":
        for retained in (root, *DETACHED.values()):
            if attempt_root(retained, previous).is_dir():
                return retained
    return active


def main(args):
    if args == ["stage-baseline"] or args == ["verify-baseline"]:
        root = ROOT / "baseline" / "review"
        return stage_baseline(root) if args[0] == "stage-baseline" else verify_baseline(root)
    if len(args) == 2 and args[0] == "launch" and args[1] in STAGES:
        return launch_root(review_root(args[1]))
    require(len(args) == 3 and args[0] in ("retry", "attempt", "resume") and args[1] in STAGES,
            "unknown_panel_handoff_command")
    mode, stage, previous = args
    root = review_root(stage, previous)
    if mode == "retry":
        return prepare_retry(root, previous)
    record = load_attempt(root, previous)
    if mode == "resume" and record.get("viewing_rule") != panel.C.load_protocol()["viewing"]["rule"]:
        raise panel.C.Refused("viewing_rule_superseded", "stage fresh contexts under the current viewing rule",
                              ["./run-panel.sh", stage, "--retry", previous])
    return record


if __name__ == "__main__":
    try:
        print(json.dumps(main(sys.argv[1:]), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, panel.C.Harness, panel.C.Refused) as error:
        stage = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] in STAGES else "baseline"
        status = "HOLD" if isinstance(error, panel.C.Refused) else "HARNESS_ERROR"
        if isinstance(error, panel.C.Refused):
            print(json.dumps({"status": error.status if error.status == "CANNOT_SEE" else status,
                              "reason": error.reason, "retry_when": error.retry_when,
                              "next_command": error.next_command}, sort_keys=True))
        else:
            print(json.dumps(panel_refusal(ROOT / stage / "review", status, str(error),
                                          "the pinned movie, viewing package and its receipts are available"), sort_keys=True))
        sys.exit(1 if status == "HOLD" else 2)
