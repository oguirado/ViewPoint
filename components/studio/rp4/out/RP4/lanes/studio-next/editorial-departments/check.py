# SPDX-License-Identifier: AGPL-3.0-only
"""Replay and reject controlled revisions through the editorial entry points."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import numpy as np

from common import ENV, FIXTURE, Parser, Refusal, digest, dump, ffmpeg, load, path_in, run
from panel import EXPECTED
from sound import write_wav
from verification import inspect, verify_picture, wav

ROOT = Path(__file__).resolve().parent
CHECK = "sh check.sh positive"


def insist(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args, rc=0, expected_reason=None):
    result = subprocess.run([sys.executable, "-B", *map(str, args)], cwd=ROOT, env=ENV,
                            capture_output=True, text=True)
    insist(result.returncode == rc,
           f"{args[0]} returned {result.returncode}, expected {rc}: {result.stdout}{result.stderr}")
    response = json.loads(result.stdout)
    if expected_reason:
        insist(response.get("reason") == expected_reason
               and set(response) == {"reason", "retry_when", "next_command"},
               f"expected {expected_reason}, received {response}")
    return response


def files(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def verify_manifest():
    manifest = load(ROOT / "MANIFEST.json")
    insist(manifest["schema"] == "rp4.editorial-manifest/v1", "unexpected manifest schema")
    for filename, sha256 in manifest["files"].items():
        path = path_in(ROOT, filename)
        insist(path.is_file() and digest(path) == sha256, f"manifest file mismatch: {filename}")
    observed = set()
    for entry in ROOT.iterdir():
        if entry.is_dir() and entry.name.startswith((".gate-", ".editorial-")):
            continue
        if entry.is_file():
            observed.add(entry.name)
        else:
            observed.update(f"{entry.name}/{name}" for name in files(entry))
    insist(set(manifest["files"]) | {"MANIFEST.json"} == observed, "manifest file census differs")


def move_cut(bundle, target):
    edit = load(bundle / "timeline.json")
    first, second = edit["shots"]
    first["edit_end"] += 2
    first["cut"][1] += 2
    first["handles"][1] -= 2
    second["edit_start"] += 2
    second["cut"][0] += 2
    second["handles"][0] += 2
    altered = bundle / "revised-timeline.json"
    dump(altered, edit)
    try:
        response = command("conform.py", "--timeline", altered, "--out", target)
        movie = target / "master.mp4"
        _, audit = verify_picture(edit, bundle, movie)
        insist(digest(movie) != digest(bundle / "master.mp4"), "reconform did not apply moved cut")
        return {"new_cut_frame": first["edit_end"], "conform": response, "picture": audit}
    finally:
        altered.unlink()


def check_panel(work, cut):
    packet = work / "panel"
    prep = command("panel.py", "prepare", "--bundle", cut, "--out", packet)
    insist(set(files(packet)) == {"cut.mp4", "job.json"}, "the panel packet contains extra artifacts")
    card = {"schema": "rp4.editorial-observation/v1", "sha256": prep["sha256"],
            "observer": "synthetic-contract-test", "notes": "Scripted inputs exercise the judge contract.",
            "answers": EXPECTED}
    observation = work / "card.json"
    dump(observation, card)
    test = command("panel.py", "judge", "--packet", packet, "--card", observation)
    insist(test["status"] == "MATCHED_OBSERVATION", "scripted matching observation failed")
    return {"packet": prep, "contract_test": test, "independent_observation": "AUSENTE"}


def positive(work, verify_seal=True):
    if verify_seal:
        verify_manifest()
    base = ROOT / "delivery"
    sealed = inspect(base, FIXTURE)
    replay = work / "replay"
    receipt = command("editorial.py", "execute", "--request", FIXTURE / "request.json", "--out", replay)
    insist(receipt["status"] == "DELIVERED" and files(base) == files(replay),
           "cold rebuild differs from the sealed delivery")
    revised = move_cut(replay, work / "reconform")
    talk = work / "dialogue"
    command("editorial.py", "build", "--project", FIXTURE, "--out", talk, "--dialogue")
    dialogue = inspect(talk, FIXTURE, dialogue=True)
    return {"unit": "PS-D-EDITORIAL", "status": "PASS_EDITORIAL_FIXTURE", "delivery": sealed,
            "cold_rebuild": {"status": "REPLAY_IDENTICAL", "files": len(files(base))},
            "edited_reconform": revised, "optional_dialogue": dialogue, "panel": check_panel(work, base)}


def mutate_job(work, key, document, update, reason):
    revised = work / key
    shutil.copytree(FIXTURE, revised)
    config_path = revised / document
    config = load(config_path)
    update(config)
    dump(config_path, config)
    out = work / f"{key}-output"
    reply = command("editorial.py", "build", "--project", revised, "--out", out, rc=1, expected_reason=reason)
    insist(not out.exists(), f"refused project left an output: {key}")
    return reply, revised


def early_mux(root, source):
    edit = load(root / "timeline.json")
    sample_rate = edit["sample_rate"]
    step = sample_rate // edit["fps"]
    count = edit["total_edit_frames"] * step
    mix = wav(root / "mix.wav", sample_rate, count)
    stem = wav(root / "stems" / "signal.wav", sample_rate, count)
    early = 3 * step
    early_mix = mix - stem + np.pad(stem[early:], (0, early))
    audio = root.parent / "early.wav"
    write_wav(audio, early_mix, sample_rate)
    ffmpeg("-i", source, "-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-map", "0:s:0",
           "-c:v", "copy", "-c:s", "copy", "-c:a", "aac", "-b:a", "160k", root / "master.mp4")


def stale_mux(root, source):
    subtitle = root.parent / "previous.srt"
    subtitle.write_text((root / "captions.en.srt").read_text().replace(
        "[Switch clicks. Relay chimes.]", "[Switch is silent.]"), encoding="utf-8")
    ffmpeg("-i", source, "-i", subtitle, "-map", "0:v:0", "-map", "0:a:0", "-map", "1:s:0",
           "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
           root / "master.mp4")


def tamper_master(work, key, mutator, reason):
    root = work / key
    delivery = ROOT / "delivery"
    shutil.copytree(delivery, root, ignore=shutil.ignore_patterns("master.mp4"))
    mutator(root, delivery / "master.mp4")
    receipt = load(root / "receipt.json")
    receipt["conform"]["sha256"] = digest(root / "master.mp4")
    dump(root / "receipt.json", receipt)
    return command("check.py", "inspect", "--bundle", root, rc=1, expected_reason=reason)


def negative(work, verify_seal=True):
    if verify_seal:
        verify_manifest()
    reports = {}
    controls = (
        ("wrong_actor", "blocking-plan.json", lambda doc: doc["shot_cast"]["reply"].update(
            {"signal-cart": "pin-swivel-clay"}), "wrong_actor"),
        ("flipped_eyeline", "cameras.json", lambda doc: doc["presets"]["bench-close"].update(side=1),
         "flipped_eyeline"),
        ("early_cue", "cue-sheet.json", lambda doc: next(
            r for r in doc["effects"] if r["role"] == "signal").update(start=55), "early_cue"),
        ("stale_subtitle", "cue-sheet.json", lambda doc: doc["captions"][1].update(start=57), "stale_subtitle"),
    )
    for key, path, mutate, reason in controls:
        reports[key], revised = mutate_job(work, key, path, mutate, reason)
    out = work / "stale-request-output"
    reports["stale_request"] = command("editorial.py", "execute", "--project", revised, "--request",
                                       FIXTURE / "request.json", "--out", out, rc=1,
                                       expected_reason="request_identity_conflict")
    insist(not out.exists(), "a stale request left an output")
    reports["early_mux_audio"] = tamper_master(work, "early-mux", early_mux, "early_audio")
    reports["stale_mux_subtitle"] = tamper_master(work, "stale-mux", stale_mux, "stale_subtitle")
    bad_job = work / "bad-panel"
    prepared = command("panel.py", "prepare", "--bundle", ROOT / "delivery", "--out", bad_job)
    card = {"schema": "rp4.editorial-observation/v1", "sha256": prepared["sha256"],
            "observer": "synthetic-contract-test", "notes": "Exercise the obscured-view refusal.",
            "answers": {**EXPECTED, "eyeline": "cannot_see"}}
    dump(work / "bad-card.json", card)
    reports["blind_cannot_see"] = command("panel.py", "judge", "--packet", bad_job, "--card",
                                          work / "bad-card.json", rc=1, expected_reason="cannot_see")
    return {"status": "EXPECTED_REFUSALS", "reason": "negative_controls_observed",
            "retry_when": "after changing the controls or amending the editorial fixture",
            "next_command": CHECK, "controls": reports}


def main():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("positive")
    sub.add_parser("negative")
    verify = sub.add_parser("inspect")
    verify.add_argument("--bundle", type=Path, required=True)
    verify.add_argument("--project", type=Path, default=FIXTURE)
    verify.add_argument("--dialogue", action="store_true")
    args = parser.parse_args()
    if args.mode == "inspect":
        return inspect(args.bundle, args.project, args.dialogue)
    with tempfile.TemporaryDirectory(prefix=".gate-", dir=ROOT) as tmp:
        # The empty scratch root already exists when the manifest is checked.
        action = positive if args.mode == "positive" else negative
        try:
            return action(Path(tmp))
        except Refusal as exc:
            raise RuntimeError(f"unexpected gate refusal: {exc.receipt}") from exc


if __name__ == "__main__":
    rc = run(main)
    if rc == 0 and sys.argv[1:2] == ["negative"]:
        rc = 1
    raise SystemExit(rc)
