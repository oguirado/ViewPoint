"""Verify PERF's Q1R5 frame viewing and its refusal paths without launching observers."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
from contextlib import contextmanager
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel_adapter import baseline_verdict, pair, paired_verdict, panel, viewing_order
from panel_handoff import ROOT, launch_root, load_attempt, prepare_retry, registered_packs
from perf_paths import read, retained_review_receipt

BASELINE = ROOT / "baseline" / "review"
CLAY = ROOT / "layout-replay" / "review"
ARCHIVED_ATTEMPT = "retry-ea9ca78df4c9acb1"
NEGATIVES = ("short-frame", "mandatory-playback")


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


@contextmanager
def fresh_review(source):
    with tempfile.TemporaryDirectory(prefix=".viewing-fixture-", dir=ROOT) as temp:
        root = Path(temp) / source.parent.name / "review"
        shutil.copytree(source / "packs", root / "packs")
        shutil.copy2(retained_review_receipt(source), root / "receipt.json")
        for pack in registered_packs(source).values():
            original = panel.panel_root(source, pack)
            fixture = panel.panel_root(root, pack)
            fixture.mkdir(parents=True)
            for filename in ("viewers.json", "brief.json", "technical.json"):
                shutil.copy2(original / filename, fixture)
        yield root


def sample_response(root, pack, slot, segment, *, missing_frame=False):
    manifest, _ = panel.R.load_manifest(pack)
    _, chosen, samples = panel.segment_samples(manifest, panel.C.load_protocol(), segment)
    meta = read(panel.blind_dir(root, pack, slot, segment) / "ctx.json")
    frame = samples[0]
    response = {key: meta[key] for key in ("viewer_token", "brief_nonce", "movie_sha256", "manifest_sha256")}
    response.update(catalog_sha256=manifest["catalog_sha256"],
                    segment={key: chosen[key] for key in ("first_index", "last_index", "count")},
                    pixel_access=True, frames_opened=chosen["count"] - int(missing_frame),
                    account="Fixture account for the listed segment.", events=[],
                    evidence=[{"index": frame["index"], "frame_token": frame["frame_token"],
                               "observation": "Fixture observation."}],
                    unclear=["PLAYBACK_UNAVAILABLE"])
    return response, manifest, meta, chosen


def short_frame_control(root, pack):
    slot = "viewer-1"
    response, _, _, chosen = sample_response(root, pack, slot, 0, missing_frame=True)
    directory = panel.blind_dir(root, pack, slot, 0)
    oneshot = directory / "fixture-oneshot.json"
    panel.C.write_json(oneshot, {})
    # Only observer transport is simulated. The protocol parses, seals and scores the frame response.
    with patch.object(panel, "observer_record", return_value=(response, {})), patch.object(panel, "append_seal"):
        seal = panel.seal(pack, root, slot, 0, oneshot)
    with patch.object(panel.X, "recheck", return_value={"kind": "scripted"}):
        result, rc = baseline_verdict(root)
    require(seal["cannot_see"] and seal["incomplete_viewing"] and rc == 1
            and result["status"] == "CANNOT_SEE" and result["reason"] == "viewing_unavailable"
            and result["next_command"] == ["./run-panel.sh", "baseline", "--retry", root.name],
            "short_frame_rejection_missing")
    return {**result, "rc": rc, "frames_opened": response["frames_opened"], "segment_count": chosen["count"]}


def mandatory_playback_control():
    pack, = registered_packs(BASELINE).values()
    slot = "viewer-1"
    protocol = panel.C.load_protocol()
    command = panel.observe_command(pack, slot, "blind", 0)
    context, task, meta = panel.build_blind(pack, BASELINE, slot, 0, "fixture", protocol["blind"]["context_version"])
    mandatory = "\nWatch the entire movie at normal speed before opening the frames.\n"
    refusals = []
    with tempfile.TemporaryDirectory(prefix=".viewing-prompt-", dir=ROOT) as temp:
        directory = Path(temp)
        for ctx_layer, task_layer in ((context + mandatory, task), (context, task + mandatory)):
            try:
                panel.write_viewer_context(directory, ctx_layer, task_layer, meta, None, command)
            except panel.C.Refused as error:
                require(error.reason == "mandatory_playback", error.reason)
                refusals.append({"status": error.status, "reason": error.reason, "retry_when": error.retry_when,
                                 "next_command": error.next_command, "rc": 1})
            else:
                raise RuntimeError("mandatory_playback_prompt_accepted")
        require(not any(directory.iterdir()), "refused_prompt_was_written")
    return {**refusals[0], "layers_refused": ["context", "task"]}


def archive_controls():
    checks = {}
    for source in (BASELINE, CLAY):
        record = load_attempt(source, ARCHIVED_ATTEMPT)
        root = Path(record["review_root"])
        verified = {}
        for name, pack in registered_packs(source).items():
            report, _ = panel.score(pack, root)
            counts = {slot: item["seals"] for slot, item in report["evidence"].items()}
            require(counts and all(0 < item["seals"] == item["seals_on_record"]
                                   for item in report["evidence"].values()), "archived_seals_did_not_verify")
            verified[name] = counts
        checks[source.parent.name] = {"attempt": ARCHIVED_ATTEMPT, "verified_seals": verified}
    return checks


def completed_viewing(root, pack):
    protocol = panel.C.load_protocol()
    slots = panel.primaries(protocol)
    segments = panel.plan_segments(panel.R.load_manifest(pack)[0], protocol)
    sealed = {}
    for slot in slots:
        sealed[slot] = []
        for segment in segments:
            number = segment["segment"]
            response, manifest, meta, chosen = sample_response(root, pack, slot, number)
            parsed = panel.parse_blind(response, manifest, meta, chosen)
            visibility = panel.blind_visibility(parsed, current=True)
            require(parsed["pixel_access"] and parsed["frames_opened"] == chosen["count"]
                    and not visibility["cannot_see"], "fully_viewed_segment_rejected")
            directory = panel.blind_dir(root, pack, slot, number)
            context = (directory / "ctx.md").read_text()
            require("Open every listed native image in chronological order" in context and "time_s" in context
                    and f"`{pack}/movie.mp4`" in context
                    and not any(name in context for name in
                                ("matched-miss.mp4", "miss-control.mp4", "intended_action.txt", "miss-action.txt")),
                    "native_frame_context_invalid")
            sealed[slot].append((visibility, parsed))
    manifest, manifest_sha = panel.R.load_manifest(pack)
    report = {"verdict": "PASS", "quorum": {"required": slots}, "agreement": {"reserve_required": False},
              "action_match": {slot: {"match": True, "observer": "swarm"} for slot in slots},
              "cards": {slot: {"reasons": []} for slot in slots},
              "movie_sha256": manifest["movie"]["sha256"], "manifest_sha256": manifest_sha,
              "evidence": {slot: {"attested": True, "complete": True, "segments": len(segments)} for slot in slots},
              "blind_accounts": {slot: [visibility for visibility, _ in sealed[slot]] for slot in slots}}
    return report, sealed


def predispatch_controls(root, jobs):
    packs = {job["pack"] for job in jobs}
    for pack in sorted(packs):
        first = next(job for job in jobs if job["pack"] == pack)
        with patch.object(panel, "oneshot_argv", side_effect=DispatchReached):
            try:
                panel.spawn(first, root, adapter=Path(__file__).resolve())
            except DispatchReached:
                continue
        raise RuntimeError("observer_dispatch_boundary_not_reached")
    return len(packs)


class DispatchReached(Exception):
    """Stop immediately after the protocol has validated all observer prompt layers."""


def baseline_controls(fixture):
    attempt = prepare_retry(fixture, "initial")
    root = Path(attempt["review_root"])
    pack, = registered_packs(fixture).values()
    pending, rc = baseline_verdict(root)
    require((pending["status"], pending["reason"], rc) == ("HOLD", "baseline_unsealed", 1),
            "baseline_claimed_viewing_without_seals")
    report, sealed = completed_viewing(root, pack)
    with patch.object(panel, "score", return_value=(report, 0)), \
            patch.object(panel, "load_seals", side_effect=lambda _pack, _root, slot: (sealed[slot], None)):
        result, rc = baseline_verdict(root)
        require((result["status"], result["viewing_pack_id"], rc) == ("BASELINE_VIEWED", pack.name, 0),
                "baseline_native_frame_viewing_rejected")
        slot = report["quorum"]["required"][0]
        report["evidence"][slot]["attested"] = False
        result, rc = baseline_verdict(root)
        require((result["status"], result["reason"], rc) == ("HOLD", "baseline_unsealed", 1),
                "baseline_unattested_viewing_accepted")
    jobs = panel.job_lists(root)[0]
    return {"pack": pack.name, "blind_jobs": len(jobs), "ready_packs": predispatch_controls(root, jobs), "no_live_seals": "HOLD",
            "sealed_fixture": "BASELINE_VIEWED", "short_frame": short_frame_control(root, pack)}


def pair_controls(fixture):
    pairing = pair(fixture)
    packs = registered_packs(fixture)
    slot = "viewer-1"
    hit = read(fixture / "receipt.json")["pack_id"]
    miss, = set(packs) - {hit}
    archive_dir = panel.blind_dir(CLAY, registered_packs(CLAY)[hit], slot, 0)
    fixture_dir = panel.blind_dir(fixture, packs[hit], slot, 0)
    fixture_dir.mkdir(parents=True)
    shutil.copy2(archive_dir / "ctx.json", fixture_dir)
    marker = b'{"fixture_only":true,"cannot_see":true}\n'
    (fixture_dir / "seal.json").write_bytes(marker)
    attempt = launch_root(fixture)
    root = Path(attempt["review_root"])
    require(attempt == prepare_retry(fixture, "initial")
            and (fixture_dir / "seal.json").read_bytes() == marker,
            "fresh_retry_did_not_preserve_old_seal")
    second = prepare_retry(fixture, root.name)
    require(second["previous_review_root"] == str(root) and second["review_root"] != str(root),
            "subsequent_retry_did_not_create_new_attempt")
    for pack in packs.values():
        old_slots = panel.load_viewers(fixture, pack)["slots"]
        for viewer, info in panel.load_viewers(root, pack)["slots"].items():
            require(info["viewer_token"] != old_slots[viewer]["viewer_token"], "fresh_retry_reused_token")

    jobs, _, _ = panel.job_lists(root)
    reports, seals = {}, {}
    for name, pack in packs.items():
        reports[name], seals[name] = completed_viewing(root, pack)
    for viewer in panel.primaries(panel.C.load_protocol()):
        order = list(dict.fromkeys(Path(job["pack"]).name for job in jobs if job["slot"] == viewer))
        require(order == viewing_order(pairing, packs, viewer), "blind_job_order_changed")

    reports[miss]["verdict"] = "HOLD"
    with patch.object(panel, "score", side_effect=lambda pack, _: (reports[pack.name], 0)), \
            patch.object(panel, "load_seals", side_effect=lambda pack, _root, viewer: (seals[pack.name][viewer], None)):
        for verb, status in (("pair-seals", "SEALED"), ("pair-score", "PASS")):
            result, rc = paired_verdict(verb, root)
            require((result["status"], rc) == (status, 0), "fully_viewed_pair_rejected")
        for name, report in reports.items():
            report["cards"][slot]["reasons"] = ["cannot_see"]
            for verb in ("pair-seals", "pair-score"):
                result, rc = paired_verdict(verb, root)
                require((result["status"], result["reason"], rc) == ("CANNOT_SEE", "viewing_unavailable", 1),
                        f"card_visibility_escaped:{name}:{verb}")
            report["cards"][slot]["reasons"] = []
        for field, value, reason in (("agreement", {"reserve_required": True}, "reserve_required"),
                                     ("action_match", {**reports[miss]["action_match"], slot: {"match": False}},
                                      "matched_miss_action_unverified")):
            original = reports[miss][field]
            reports[miss][field] = value
            result, rc = paired_verdict("pair-score", root)
            require((result["status"], result["reason"], rc) == ("HOLD", reason, 1), reason + "_control_missing")
            reports[miss][field] = original
        reports[miss]["evidence"][slot]["attested"] = False
        for verb in ("pair-seals", "pair-score"):
            result, rc = paired_verdict(verb, root)
            require((result["status"], result["reason"], rc) == ("HOLD", "blind_pair_unsealed", 1),
                    "unattested_pair_accepted")
    return {"packs": sorted(packs), "blind_jobs": len(jobs), "ready_packs": predispatch_controls(root, jobs),
            "pair_seals": "SEALED", "pair_score": "PASS",
            "fresh_tokens": True, "retry_idempotent": True, "previous_seal_preserved": True}


def main(args):
    if args == ["positive"]:
        with fresh_review(BASELINE) as baseline, fresh_review(CLAY) as clay:
            result = {"status": "PASS", "viewing_rule": panel.C.load_protocol()["viewing"]["rule"],
                      "baseline": baseline_controls(baseline), "pair": pair_controls(clay),
                      "mandatory_playback": mandatory_playback_control(), "archives": archive_controls(),
                      "observer_launches": 0}
        return result, 0
    require(args and args[0] == "negative" and (len(args) == 1 or len(args) == 2 and args[1] in NEGATIVES),
            "expected_positive_or_negative_with_optional_case")
    results = {}
    if len(args) == 1 or args[1] == "short-frame":
        with fresh_review(BASELINE) as fixture:
            root = Path(prepare_retry(fixture, "initial")["review_root"])
            pack, = registered_packs(fixture).values()
            results["short-frame"] = short_frame_control(root, pack)
    if len(args) == 1 or args[1] == "mandatory-playback":
        results["mandatory-playback"] = mandatory_playback_control()
    if len(results) == 1:
        return next(iter(results.values())), 1
    return {"status": "REFUSED", "reason": "negative_controls_observed", "observed": results,
            "retry_when": "every listed frame was seen and playback is optional",
            "next_command": ["./check.sh", "positive"]}, 1


if __name__ == "__main__":
    try:
        result, rc = main(sys.argv[1:])
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, panel.C.Refused, panel.C.Harness) as error:
        result, rc = {"status": "HARNESS_ERROR", "reason": str(error),
                      "retry_when": "the PERF viewing gate inputs and arguments verify",
                      "next_command": ["./check.sh", "positive"]}, 2
    print(json.dumps(result, sort_keys=True))
    sys.exit(rc)
