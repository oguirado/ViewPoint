"""Run the blinded PERF panel with Q1R5's ordered native-frame viewing rule."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from perf_paths import retained_review_receipt
from footfall.contract import PANEL as FOOTFALL_PANEL
from gather.contract import PANEL as GATHER_PANEL
from look.contract import PANEL as LOOK_PANEL

REACH_PANEL = ROOT / "reach" / "panel-stage"
STOP_PANEL = ROOT / "stop" / "panel-stage"
TURN_PANEL = ROOT / "turn" / "panel-stage"
RECOIL_PANEL = ROOT / "recoil" / "panel-stage"
sys.path.insert(0, str(ROOT.parent / "review-protocol"))
import rp_review
import rpr_panel as panel

ARCHIVED_ADDENDUM = "## Full movie at speed\n\n"
ARCHIVED_ADDENDUM_SHA = "1dc33e32204b16029326870c21ab6f8ecf69d2bf81b4d2ff3f5422d59e47bd64"
regenerate_blind = panel.regenerate_blind


def verify_blind_context(pack, root, slot, meta, *, archive=False):
    """Verify the published PERF v2 addendum as archived bytes against the v2 template."""
    directory = panel.blind_dir(root, pack, slot, meta["segment"])
    if (meta.get("context_version") == 2 and "viewing_rule" not in meta
            and (archive or (directory / "seal.json").is_file())):
        context = (directory / "ctx.md").read_bytes().decode("utf-8")
        before, heading, tail = context.partition(ARCHIVED_ADDENDUM)
        if heading:
            addendum, report_header, after = tail.partition("## What to report\n")
            expected_context, task, expected_meta = panel.build_blind(
                pack, root, slot, meta["segment"], meta["brief_nonce"], meta["context_version"])
            panel.bind_rebuilt_preamble(expected_meta, meta)
            expected_meta["ctx_sha256"] = panel.C.sha_text(context)
            expected_meta.update(panel.check_budget(context, task, panel.protocol_with_terms(),
                                                    f"archived blind context {slot}/{meta['segment']}"))
            if (panel.C.sha_text(heading + addendum) != ARCHIVED_ADDENDUM_SHA
                    or not report_header or before + report_header + after != expected_context
                    or expected_meta != meta or panel.C.sha_file(directory / "task.md") != meta["task_sha256"]
                    or ("preamble_sha256" in meta and
                        panel.C.sha_file(directory / panel.C.PREAMBLE_NAME) != meta["preamble_sha256"])):
                raise panel.C.Refused("modified_brief", "restore the archived first-view prompt and its pins",
                                      panel.observe_command(pack, slot, "blind", meta["segment"]))
            return context
    return regenerate_blind(pack, root, slot, meta)


panel.regenerate_blind = verify_blind_context


def original_review(root):
    root = Path(root)
    return root.parent.parent if root.parent.name == "attempts" else root


def pair(root):
    receipt = retained_review_receipt(original_review(root))
    return json.loads(receipt.read_text()).get("blind_pair") if receipt.is_file() else None


def paired_packs(root, pairing):
    packs = {entry["pack_id"]: original_review(root) / "packs" / entry["pack_id"] for entry in pairing["members"]}
    if len(packs) != 2:
        raise panel.C.Harness("invalid blind pair roster")
    return packs


def viewing_order(pairing, names, slot):
    return sorted(names, key=lambda name: hashlib.sha256(f"{pairing['seed']}|{slot}|{name}".encode()).hexdigest())


job_lists = panel.job_lists


def paired_jobs(root, slots=None, labels=None):
    root = Path(root)
    pairing = pair(root)
    if not pairing:
        return job_lists(root, slots, labels)
    packs = paired_packs(root, pairing)
    blind, card, match = job_lists(root, slots, {name: name for name in packs})
    if any(Path(job["pack"]).name not in packs for job in (*blind, *card, *match)):
        raise panel.C.Harness("unregistered pack in blind pair")
    for job in blind:
        job["presentation"] = viewing_order(pairing, packs, job["slot"]).index(Path(job["pack"]).name)
    blind.sort(key=lambda job: (job["presentation"], job["segment"], job["slot"]))
    return blind, card, match


panel.job_lists = paired_jobs
reserve_jobs = panel.reserve_jobs


def paired_reserve(root):
    root = Path(root)
    pairing = pair(root)
    if not pairing:
        return reserve_jobs(root)
    packs = paired_packs(root, pairing)
    if not any(panel.score(pack, root)[0]["agreement"]["reserve_required"] for pack in packs.values()):
        return [], [], []
    protocol = panel.C.load_protocol()
    for pack in packs.values():
        panel.register_reserve(pack, root)
    return paired_jobs(root, panel.reserves(protocol))


panel.reserve_jobs = paired_reserve


def panel_refusal(root, status, reason, retry_when):
    original = original_review(root)
    stage = "layout-replay" if original in (REACH_PANEL, STOP_PANEL, TURN_PANEL, RECOIL_PANEL, FOOTFALL_PANEL, GATHER_PANEL, LOOK_PANEL) else original.parent.name
    command = ["./run-panel.sh", stage]
    if status == "CANNOT_SEE":
        command += ["--retry", root.name if root.parent.name == "attempts" else "initial"]
    elif root.parent.name == "attempts":
        command += ["--attempt", root.name]
    return {"status": status, "reason": reason, "retry_when": retry_when,
            "next_command": command}


def cannot_see(report):
    return (report["verdict"] == "CANNOT_SEE"
            or any(beat["cannot_see"] for account in report["blind_accounts"].values() for beat in account)
            or any("cannot_see" in card["reasons"] for card in report["cards"].values()))


def viewing_complete(report, pack, root):
    required = report["quorum"]["required"]
    evidence = report["evidence"]
    if not required or not set(required) <= evidence.keys():
        return False
    for slot, record in evidence.items():
        if not (record["complete"] and record["attested"]):
            return False
        # The score summary omits pixel_access and frames_opened. Read the responses it verified.
        seals, missing = panel.load_seals(pack, root, slot)
        if (missing is not None or not seals or len(seals) != record["segments"]
                or any(response["pixel_access"] is not True
                       or response["frames_opened"] != response["segment"]["count"] for _, response in seals)):
            return False
    return True


def viewing_refusal(root, reason="viewing_unavailable"):
    return panel_refusal(root, "CANNOT_SEE", reason,
                         "fresh independent viewers can open every listed native frame with matching tokens and digests")


def baseline_verdict(root):
    receipt = json.loads((original_review(root) / "receipt.json").read_text())
    pack = original_review(root) / "packs" / receipt["pack_id"]
    report, _ = panel.score(pack, root)
    if cannot_see(report):
        return viewing_refusal(root), 1
    if not viewing_complete(report, pack, root):
        return panel_refusal(root, "HOLD", "baseline_unsealed",
                             "both registered primary viewers seal attested accounts covering every listed frame"), 1
    result = {key: report[key] for key in ("movie_sha256", "manifest_sha256", "blind_accounts", "evidence")}
    return {**result, "status": "BASELINE_VIEWED", "baseline_pack_id": receipt["baseline_pack_id"],
            "viewing_pack_id": receipt["pack_id"]}, 0


def paired_verdict(verb, root):
    pairing = pair(root)
    if not pairing:
        raise panel.C.Harness("blind pair is missing")
    packs = paired_packs(root, pairing)
    reports = {name: panel.score(pack, root)[0] for name, pack in packs.items()}
    unable = any(cannot_see(report) for report in reports.values())
    if verb == "pair-seals":
        if unable:
            return {**viewing_refusal(root), "packs": sorted(packs)}, 1
        if not all(viewing_complete(reports[name], pack, root) for name, pack in packs.items()):
            return {**panel_refusal(root, "HOLD", "blind_pair_unsealed",
                                    "both opaque movies have valid first-view seals for each registered viewer"),
                    "packs": sorted(packs)}, 1
        return {"status": "SEALED", "packs": sorted(packs)}, 0

    if unable:
        return {**viewing_refusal(root), "packs": reports}, 1
    hit = json.loads(retained_review_receipt(original_review(root)).read_text())["pack_id"]
    control = next(name for name in reports if name != hit)
    control_match = all(reports[control]["action_match"][slot].get("match") is True
                        and reports[control]["action_match"][slot].get("observer") == "swarm"
                        for slot in reports[control]["quorum"]["required"])
    result = {"control_matched": control_match, "packs": reports}
    if any(report["agreement"]["reserve_required"] for report in reports.values()):
        refusal = panel_refusal(root, "HOLD", "reserve_required",
                                "the blind reserve has reviewed both movies and Astra has resolved the dissent")
    elif not control_match:
        refusal = panel_refusal(root, "HOLD", "matched_miss_action_unverified",
                                "the required independent judgments confirm a weighted stop and a dark screen in the miss")
    elif reports[hit]["verdict"] != "PASS":
        refusal = panel_refusal(root, "HOLD", "contacting_take_panel_hold",
                                "Astra resolves the recorded hit findings or supplies a new digest-pinned take")
    elif not all(viewing_complete(reports[name], pack, root) for name, pack in packs.items()):
        refusal = panel_refusal(root, "HOLD", "blind_pair_unsealed",
                                "both opaque movies have valid first-view seals for each registered viewer")
    else:
        return {**result, "status": "PASS"}, 0
    return {**result, **refusal}, 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in {"baseline-seals", "pair-seals", "pair-score"}:
        root = Path(sys.argv[2])
        try:
            verdict, rc = baseline_verdict(root) if sys.argv[1] == "baseline-seals" else paired_verdict(sys.argv[1], root)
            print(json.dumps(verdict, sort_keys=True))
        except (panel.C.Harness, panel.C.Refused, OSError, KeyError, ValueError) as error:
            if isinstance(error, panel.C.Refused) and error.status == "CANNOT_SEE":
                print(json.dumps(viewing_refusal(root, error.reason), sort_keys=True))
                rc = 1
            else:
                print(json.dumps(panel_refusal(root, "HARNESS_ERROR", str(error),
                                              "after restoring the sealed viewing package"), sort_keys=True))
                rc = 2
        sys.exit(rc)
    sys.exit(rp_review.main())
