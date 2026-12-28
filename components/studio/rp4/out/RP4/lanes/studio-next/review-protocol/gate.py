#!/usr/bin/env python3
"""Positive and negative check of the pinned review runner and blinded vision panel.

positive  the runner holds on the frozen anchors and on a synthetic fixture, every rule added
          in round 2 does what it says, and every recorded seal and card still verifies. Exit 0.
negative  each control is refused, or held for its stated reason, and only then exit 1.
Any other outcome is a harness fault. Exit 2.
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rpr_action as A  # noqa: E402
import rpr_common as C  # noqa: E402
import rpr_host as H  # noqa: E402
import rpr_panel as P  # noqa: E402
import rpr_receipts as X  # noqa: E402
import rpr_runner as R  # noqa: E402

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / "panel" / "RUN_AT_DEPTH0.sh"
STAGES = ROOT / "panel" / "REPLAY_STAGES.sh"
# Two scripted seats: the primaries of one pack must sit on different seats.
SYNTHETIC = ("synthetic-fixture-a", "synthetic-fixture-b")
# Historical audit only. These identities are the ones the frozen receipts were issued against.
RETIRED_VIEWERS = {
    "viewer-1": {"seat": "astra-read", "family": "sol", "model": "gpt-6.2-astra", "adapter": "adapter-sol-direct"},
    "viewer-2": {"seat": "glm-read", "family": "zcode", "model": "GLM-5.4", "adapter": "adapter-zcode"},
}
OTHER_SHA = "f" * 64
LEGACY_DISCLOSURE = ("Intended action (E2E plan): the GemDroid walks to a dark TV, plants its feet, "
                     "jabs the PLAY button, and the screen lights.")
PARAPHRASE = "A green figure strides to a dark monitor and taps a yellow knob, which then glows."
BRIEF_TEXT = "The synthetic fixture shows a colour test pattern; it exists only to exercise the panel."
# Long enough that a judge context over it is at least nineteen times its task.
PADDING = " The bars keep their order and their colours through this segment." * 24
FIXTURE_CONTRACT = {"schema": A.SCHEMA, "id": "fixture", "elements": [
    {"id": "pattern", "label": "The test pattern is named", "required": True}]}


class Fault(Exception):
    """The check could not show what it must show."""


def log(**fields):
    print(json.dumps(fields, sort_keys=True, ensure_ascii=False), flush=True)


def need(condition, message):
    if not condition:
        raise Fault(message)


def cli(*args):
    """Run the CLI and return (rc, last JSON line or None)."""
    done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "rp_review.py"), *map(str, args)], env=C.ENV,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lines = done.stdout.decode("utf-8").strip().splitlines()
    return done.returncode, (json.loads(lines[-1]) if lines else None)


def refused(reason, action, **notes):
    """Run a control and require the stated refusal."""
    try:
        outcome = action()
    except C.Refused as exc:
        need(exc.reason == reason, f"control refused for {exc.reason!r} instead of {reason!r}")
        log(event="negative_control", control=reason, observed=exc.reason, **notes)
        return
    except C.Harness as exc:
        raise Fault(f"control raised a harness error instead of {reason!r}: {exc}") from exc
    raise Fault(f"control was not refused; expected {reason!r}, got {json.dumps(outcome, sort_keys=True)[:300]}")


def held(action, *fragments, control, **notes):
    """Run a control that returns (verdict, rc) and require HOLD, exit 1 and each stated reason."""
    verdict, rc = action()
    need(rc == 1 and verdict["verdict"] == "HOLD",
         f"control {control!r} must hold with exit 1, got {verdict['verdict']} rc {rc}: {verdict['reasons']}")
    missing = [piece for piece in fragments if not any(piece in reason for reason in verdict["reasons"])]
    need(not missing, f"control {control!r} held without {missing}: {verdict['reasons']}")
    observed = [reason for reason in verdict["reasons"] if any(piece in reason for piece in fragments)]
    log(event="negative_control", control=control, observed=observed, **notes)


@contextlib.contextmanager
def edited(path, change):
    """Change a JSON file for the duration of a control, then put its bytes back."""
    path = Path(path)
    original = path.read_bytes()
    data = C.parse_json(original)
    change(data)
    path.chmod(0o644)
    path.write_bytes(C.json_bytes(data))
    try:
        yield
    finally:
        path.write_bytes(original)
        path.chmod(0o444)


@contextlib.contextmanager
def rewritten(path, data):
    path = Path(path)
    original = path.read_bytes()
    path.chmod(0o644)
    path.write_bytes(data)
    try:
        yield
    finally:
        path.write_bytes(original)
        path.chmod(0o444)


@contextlib.contextmanager
def removed(path):
    path = Path(path)
    saved = path.read_bytes()
    mode = stat.S_IMODE(path.stat().st_mode)
    path.unlink()
    try:
        yield
    finally:
        path.write_bytes(saved)
        path.chmod(mode)


@contextlib.contextmanager
def environment(**values):
    saved = {name: os.environ.get(name) for name in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for name, value in saved.items():
            os.environ.pop(name, None) if value is None else os.environ.update({name: value})


# ------------------------------------------------------------------ fixture
def ffmpeg_to(*argv):
    done = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-threads", "1", *map(str, argv)],
                          env=C.ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    need(done.returncode == 0, f"ffmpeg fixture failed: {done.stderr.decode('utf-8', 'replace')[-300:]}")
    return argv[-1]


def test_movie(path, seconds=2.0, hue=0):
    argv = ["-f", "lavfi", "-i", f"testsrc2=size=96x54:rate=24:duration={seconds}"]
    if hue:
        argv += ["-vf", f"hue=h={hue}"]
    return ffmpeg_to(*argv, "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", path)


def remux(source, target, offset):
    """Same pictures, presentation times shifted: the stale-timing control."""
    return ffmpeg_to("-i", source, "-c", "copy", "-output_ts_offset", offset, target)


def build_fixture(directory, seconds=2.0):
    (directory / "packs").mkdir(parents=True)
    movie = directory / "fixture.mp4"
    test_movie(movie, seconds)
    middle = int(seconds * 24) // 2
    sha = C.sha_file(movie)
    receipt = directory / "receipt.json"
    C.write_json(receipt, {"video_sha256": sha, "verdict": "PASS", "synthetic": True})
    contacts = directory / "contacts.json"
    # One long stance, from frame 4 to frame 30: under the full-contact rule every frame of it is a sample.
    C.write_json(contacts, {"video_sha256": sha, "source_receipt_sha256": C.sha_file(receipt),
                            "foot_plant": [{"first_index": 4, "last_index": 30}],
                            "hand_button": {"first_index": middle - 4, "last_index": middle}})
    declared = directory / "declared.json"
    rc, data = cli("declared", "--movie-sha", sha, "--contacts", contacts, "--out", declared)
    need(rc == 0 and data["status"] == "DECLARED", f"declared refused the fixture: {data}")
    pack = directory / "packs" / R.pack_id_for(sha)
    rc, built = cli("build", "--movie", movie, "--sha256", sha, "--declared", declared, "--pack", pack)
    need(rc == 0 and built["status"] == "BUILT", f"build refused the fixture: {built}")
    return {"root": directory, "movie": movie, "sha": sha, "pack": pack, "receipt": receipt, "contacts": contacts,
            "declared": declared}


def bind(fixture, contract=FIXTURE_CONTRACT, seats=None):
    """Register the two primaries and bind the brief, its contract, and technical PASS."""
    pack, root = fixture["pack"], fixture["root"]
    P.register(pack, root, dict(zip(P.primaries(C.load_protocol()), seats)) if seats else None)
    text = fixture["root"] / "intended_action.txt"
    text.write_text(BRIEF_TEXT + "\n", encoding="utf-8")
    if contract:
        path = fixture["root"] / "action_contract.json"
        C.write_json(path, contract)
    P.set_binding(pack, root, "brief", P.brief_record(pack, root, text, "gate fixture",
                                                      fixture["root"] / "action_contract.json" if contract else None))
    P.set_binding(pack, root, "technical", {"movie_sha256": fixture["sha"], "verdict": "PASS",
                                            "receipt_sha256": C.sha_file(fixture["receipt"]),
                                            "receipt": str(fixture["receipt"]), "camera": {"status": "AUSENTE", "how": "fixture"}})


def make_fixture(work, seconds=2.0, contract=FIXTURE_CONTRACT):
    """A small synthetic movie with a fully scripted two-seat panel."""
    fixture = build_fixture(work, seconds)
    pack, root = fixture["pack"], fixture["root"]
    rc, verified = cli("verify", "--pack", pack)
    need(rc == 0 and verified["status"] == "VERIFIED", f"verify refused the fixture: {verified}")
    rc, replayed = cli("replay", "--pack", pack, "--record", root / "replay.json")
    need(rc == 0 and replayed["status"] == "REPLAY_IDENTICAL", f"replay refused the fixture: {replayed}")
    bind(fixture, contract, SYNTHETIC)
    return fixture


def fake_oneshot(directory, response, seat=None):
    """A scripted observer result in the shape the swarm CLI files."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "oneshot.synthetic.json"
    path.write_text(json.dumps({"ok": True, "outcome": "done", "rc": 0, "code": "OK", "cause": None,
                                "seat": seat or SYNTHETIC[0], "model": "fake-adapter", "verb": "oneshot",
                                "receipt_path": None, "usage": None, "result": json.dumps(response)}, sort_keys=True) + "\n")
    return path


def segment_count(pack):
    return len(P.plan_segments(R.load_manifest(pack)[0], C.load_protocol()))


def blind_response(pack, root, slot, segment):
    manifest, _ = R.load_manifest(pack)
    meta = P.ensure_blind_context(pack, root, slot, segment)
    chosen = P.plan_segments(manifest, C.load_protocol())[segment]
    rows = [s for s in manifest["samples"] if chosen["first_index"] <= s["index"] <= chosen["last_index"]]
    return {"viewer_token": meta["viewer_token"], "brief_nonce": meta["brief_nonce"],
            "movie_sha256": meta["movie_sha256"], "manifest_sha256": meta["manifest_sha256"],
            "catalog_sha256": manifest["catalog_sha256"],
            "segment": {"first_index": chosen["first_index"], "last_index": chosen["last_index"], "count": chosen["count"]},
            "pixel_access": True, "frames_opened": chosen["count"],
            "account": f"A synthetic account of a test pattern, written by {slot}." + PADDING,
            "events": [{"description": "A synthetic event.", "first_index": rows[0]["index"],
                        "last_index": rows[-1]["index"], "confidence": "high"}],
            "evidence": [{"index": s["index"], "frame_token": s["frame_token"],
                          "observation": f"Synthetic observation at frame {s['index']} by {slot}."} for s in rows[:3]],
            "unclear": []}


def card_response(pack, root, slot, scores, defects=(), pixel=True, claimed=None):
    manifest, _ = R.load_manifest(pack)
    meta = P.ensure_card_context(pack, root, slot)
    rows = sorted(s["index"] for s in manifest["samples"])
    tokens = {s["index"]: s["frame_token"] for s in manifest["samples"]}
    evidence = [{"index": index, "frame_token": tokens[index], "observation": f"Frame {index} seen by {slot}."}
                for index in rows[:2]]
    response = {"card_token": meta["card_token"], "brief_nonce": meta["brief_nonce"], "blind_sha256": meta["blind_sha256"],
                "movie_sha256": meta["movie_sha256"], "manifest_sha256": meta["manifest_sha256"],
                "catalog_sha256": manifest["catalog_sha256"], "pixel_access": pixel,
                "scores": {axis: {"score": score, "evidence": copy.deepcopy(evidence)} for axis, score in zip(C.AXES, scores)},
                "defects": [{"severity": severity, "index": rows[0], "what": what} for severity, what in defects],
                "summary": f"A synthetic card written by {slot}."}
    if claimed is not None:
        response["blind_action_match"] = claimed
    return response


def seat_of(root, pack, slot):
    return P.load_viewers(root, pack)["slots"][slot]["seat"]


def seal_all(pack, root, upto=None):
    for slot in P.primaries(C.load_protocol()):
        for segment in range(upto if upto is not None else segment_count(pack)):
            directory = P.blind_dir(root, pack, slot, segment)
            P.seal(pack, root, slot, segment,
                   fake_oneshot(directory, blind_response(pack, root, slot, segment), seat_of(root, pack, slot)))


def accept_card(pack, root, slot, scores=(9, 9, 9, 8, 9), **options):
    directory = P.card_dir(root, pack, slot)
    return P.accept(pack, root, slot, fake_oneshot(directory, card_response(pack, root, slot, scores, **options),
                                                   seat_of(root, pack, slot)))


def judgment_response(pack, root, slot, named=True, quote=None, order_ok=True, segment=0, field="account"):
    """A scripted judgment of one viewer's sealed account, in the shape the judge returns."""
    meta = P.ensure_match_context(pack, root, slot)
    seals, _ = P.load_seals(pack, root, slot)
    account = seals[segment][1]["account"] if isinstance(segment, int) and 0 <= segment < len(seals) else "A synthetic account of a test pattern"
    elements = A.compile_contract(P.load_brief(pack, root)["contract"])
    return {"judge_token": meta["judge_token"], "brief_nonce": meta["brief_nonce"], "blind_sha256": meta["blind_sha256"],
            "movie_sha256": meta["movie_sha256"], "manifest_sha256": meta["manifest_sha256"], "viewer_slot": slot,
            "elements": {element["id"]: {"named": named, "quote": (quote if quote is not None else account[:40]),
                                         "segment": segment, "field": field} for element in elements},
            "order_ok": order_ok, "summary": f"A scripted judgment of {slot}."}


def accept_judgment(pack, root, slot, seat="astra-read", **options):
    directory = P.match_dir(root, pack, slot)
    return P.judge(pack, root, slot, fake_oneshot(directory, judgment_response(pack, root, slot, **options), seat))


def shallow_copy(source, target):
    """An independent copy of a pack. Real bytes, never hard links: a copy must not be able to
    reach back into the pack it was taken from."""
    target.mkdir(parents=True)
    for name in R.PACK_FILES:
        shutil.copyfile(source / name, target / name)
        (target / name).chmod(0o644)
    (target / "frames").mkdir()
    for frame in (source / "frames").iterdir():
        shutil.copyfile(frame, target / "frames" / frame.name)


def write_stale_pack(pack, catalog, target):
    """A timing record from a movie with the same pictures and shifted ticks."""
    shallow_copy(pack, target)
    manifest, _ = R.load_manifest(pack)
    manifest["catalog_sha256"] = C.sha_bytes(C.json_bytes(catalog))
    for sample in manifest["samples"]:
        frame = catalog["frames"][sample["index"]]
        sample.update(pts=frame["pts"], duration_ticks=frame["duration_ticks"],
                      time_s=C.time_seconds(frame["pts"], catalog["time_base"]))
        sample["frame_token"] = C.frame_token(manifest["movie"]["sha256"], sample["index"], sample["pts"],
                                              sample["png_sha256"])
    C.write_json(target / "catalog.json", catalog)
    C.write_json(target / "manifest.json", manifest)
    index = C.read_json(pack / "frame_index.json")
    index.update(catalog_sha256=manifest["catalog_sha256"], samples=manifest["samples"])
    C.write_json(target / "frame_index.json", index)


def events_of(log_path):
    return [json.loads(line) for line in Path(log_path).read_text().splitlines() if line.strip()]


# ------------------------------------------------------------------ swarm records
def swarm_compiler():
    path = P.SWARM.resolve().with_name("swarm_pack.py")
    spec = importlib.util.spec_from_file_location("review_swarm_pack", path)
    compiler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(compiler)
    return compiler


def compile_sources(compiler, paths, family):
    spec, root = compiler.spec_from_sources(paths, f"pkg_{family}")
    worker = P.SWARM.resolve().parent / "skill" / "references" / "worker_block.md"
    return compiler.compile_twice(spec, root, worker.read_bytes())


def viewer_pack_checks(work, fixtures):
    protocol = C.load_protocol()
    compiler = swarm_compiler()
    floor = compiler.floor_tokens("gemini")
    need(floor == P.GEMINI_FLOOR, "the lane floor agrees with the installed swarm floor")
    guide = C.PROTOCOL_DIR / C.PREAMBLE_NAME
    guide_sha = C.sha_file(guide)
    guide_tokens = C.exact_tokens(guide)
    anchor_brief = {"text": (ROOT / "anchors" / "intended_action.txt").read_text(encoding="utf-8")}
    P.validate_preamble(guide, anchor_brief, [])
    seen, prefixes = {}, set()
    compiled_file = work / "preamble.compiled.md"
    for pack, root in fixtures:
        P.register_reserve(pack, root)
        for slot in P.primaries(protocol) + P.reserves(protocol):
            jobs = [{"kind": "blind", "segment": segment} for segment in range(segment_count(pack))]
            for job in jobs:
                segment = job["segment"]
                directory = P.blind_dir(root, pack, slot, segment)
                if not (directory / "seal.json").is_file():
                    P.seal(pack, root, slot, segment,
                           fake_oneshot(directory, blind_response(pack, root, slot, segment), seat_of(root, pack, slot)))
            for job in [*jobs, {"kind": "card"}, {"kind": "match"}]:
                meta, directory = P.job_context({**job, "pack": pack, "slot": slot}, root)
                kind = job["kind"]
                argv = P.oneshot_argv(meta["seat"], directory / "ctx.md", directory / "task.md",
                                      directory / "wave-a0", kind, protocol)
                sources = [Path(path) for path in argv[argv.index("--sources") + 1].split(",")]
                need(sources == [directory / C.PREAMBLE_NAME, directory / "ctx.md"],
                     "the live observer gets the common preamble as its first source")
                seat = meta["seat"]
                if seat == "carbon-high-read":
                    need("--effort" not in argv, "Carbon takes its fixed effort")
                if seat == "hydrogen-read":
                    at = argv.index("--effort")
                    need(argv[at + 1] == "medium", "Hydrogen requests its preregistered medium effort")
                family = "gemini" if seat in ("carbon-high-read", "hydrogen-read") else "sol"
                data, manifest = compile_sources(compiler, sources, family)
                leaf = manifest["leaves"][0]
                need(meta["preamble_sha256"] == leaf["sha256"] == guide_sha == C.sha_file(sources[0]),
                     f"{kind} {slot} carries the identical viewing preamble")
                end = data.index(b"\n=== SOURCE 2 ctx.md ")
                prefixes.add(C.sha_bytes(data[:end]))
                compiled_file.write_bytes(data)
                tokens = C.exact_tokens(compiled_file)
                need(tokens >= P.PREAMBLE_MIN_TOKENS >= floor and len(data) >= 4 * floor,
                     f"{kind} {slot} clears the exact token and swarm byte floors")
                seen.setdefault(f"reserve_{kind}" if slot == "reserve" else kind, []).append(tokens)
    need(len(prefixes) == 1 and len({pack for pack, _ in fixtures}) > 1,
         "the compiled prefix is byte-identical across movies, viewers, segments and stages")
    log(event="viewer_packs", status="PASS", floor_o200k=floor, target_o200k=P.PREAMBLE_MIN_TOKENS,
        preamble_sha256=guide_sha, compiled_prefix_sha256=next(iter(prefixes)), preamble_tokens_o200k=guide_tokens,
        preamble_bytes=guide.stat().st_size, leakage_hits=0, counts_o200k=seen,
        carbon_effort_flag="ABSENT", hydrogen_effort_flag="medium")


def viewer_pack_controls(pack, root, work):
    directory = P.blind_dir(root, pack, "viewer-1", 0)
    P.ensure_blind_context(pack, root, "viewer-1", 0)
    guide_path = directory / C.PREAMBLE_NAME
    guide = guide_path.read_bytes()
    fields = ("observe", "blind", "--pack", pack, "--root", root, "--slot", "viewer-1", "--segment", 0,
              "--adapter", ROOT / "tests" / "fake_observer.py")
    cases = (
        ("viewer_pack_below_floor", b"View the supplied movie at normal speed.\n", "truncated preamble"),
        ("viewer_preamble_disclosed", guide + LEGACY_DISCLOSURE.encode() + b"\n", "disclosed action"),
        ("viewer_preamble_disclosed", guide + BRIEF_TEXT.encode() + b"\n", "bound brief wording"),
        ("viewer_preamble_disclosed", guide + b"The current candidate is named here.\n", "producer label"),
    )
    for reason, contents, variant in cases:
        with rewritten(guide_path, contents):
            values = {}
            if reason == "viewer_pack_below_floor":
                compiled, _ = compile_sources(swarm_compiler(), [guide_path, directory / "ctx.md"], "gemini")
                path = work / "preamble.under-floor.md"
                path.write_bytes(compiled)
                tokens = C.exact_tokens(path)
                need(tokens < P.GEMINI_FLOOR, f"the negative pack actually falls below the floor: {tokens}")
                values["tokens_o200k"] = tokens
            rc, refusal = cli(*fields)
            need(rc == 1 and refusal is not None and refusal["reason"] == reason
                 and refusal["retry_when"] and refusal["next_command"],
                 f"{variant} should be refused with exit 1: {refusal}")
            need(not list(directory.glob("oneshot.a*")), f"{variant} refuses before an observer starts")
            log(event="viewer_pack_refusal", status="REFUSED", reason=reason, case=variant, rc=rc, **values)


def viewing_checks(work, mode):
    fixture = build_fixture(work / "viewing-fixture")
    bind(fixture, seats=SYNTHETIC)
    pack, root = fixture["pack"], fixture["root"]
    protocol = C.load_protocol()
    slot, second = P.primaries(protocol)
    directory = P.blind_dir(root, pack, slot, 0)
    response = blind_response(pack, root, slot, 0)
    response.update(account="The image shows a test pattern with differently colored regions. "
                            "The background remains divided into the same colored bands across these frames.",
                    unclear=["PLAYBACK_UNAVAILABLE"])
    for item in response["evidence"]:
        item["observation"] = "The test pattern shows colored bands side by side."
    count = response["segment"]["count"]
    score_args = ("score", "--pack", pack, "--root", root)

    def submit(target, answer):
        job = P.blind_dir(root, pack, target, 0)
        oneshot = fake_oneshot(job, answer, seat_of(root, pack, target))
        return cli("seal", "--pack", pack, "--root", root, "--slot", target, "--segment", 0, "--oneshot", oneshot)

    if mode == "positive":
        rc, record = submit(slot, response)
        need(rc == 0 and record["status"] == "SEALED" and record["cannot_see"] is False
             and record["viewing_rule"] == protocol["viewing"]["rule"], f"complete frame access must seal as seen: {record}")
        rc, verdict = cli(*score_args)
        beat = verdict["blind_accounts"][slot][0]
        need(rc == 1 and verdict["verdict"] == "HOLD" and beat["cannot_see"] is False
             and beat["unclear"] == ["PLAYBACK_UNAVAILABLE"] and verdict["evidence"][slot]["complete"]
             and not verdict["evidence"][slot]["cannot_see"],
             "complete, reverified frame evidence is seen while the missing card still holds release")
        log(event="viewing_fixture", status="SEEN", frames_opened=count, frames_listed=count,
            viewing_rule=record["viewing_rule"], limitation=beat["unclear"][0], score_verdict=verdict["verdict"])
        accept_card(pack, root, slot)
        accept_judgment(pack, root, slot)
        rc, verdict = cli(*score_args)
        need(rc == 1 and verdict["cards"][slot]["pass"] and verdict["action_match"][slot]["match"]
             and verdict["evidence"][slot]["cannot_see"] is False,
             "a scored card and the verbatim action judgment survive optional playback unavailability")
        other = build_fixture(work / "viewing-other", seconds=1.5)
        bind(other, seats=SYNTHETIC)
        viewer_pack_checks(work, [(pack, root), (other["pack"], other["root"])])
        return

    for key, value, expected in (("catalog_sha256", "0" * 64, "response_binding_mismatch"),
                                 ("evidence", [{**response["evidence"][0], "frame_token": "0" * 16}], "evidence_mismatch")):
        rc, refusal = submit(slot, {**response, key: value})
        need(rc == 1 and refusal["status"] == "CANNOT_SEE" and refusal["reason"] == expected
             and not (directory / "seal.json").exists(), f"{key} must fail without a seal: {refusal}")
        log(event="viewing_fixture_refusal", case=key, rc=rc, **refusal)

    for target, answer in ((slot, {**response, "frames_opened": count - 1}),
                           (second, {**blind_response(pack, root, second, 0), "pixel_access": False,
                                     "frames_opened": 0, "account": "No frame pixels were available.",
                                     "events": [], "evidence": [], "unclear": ["No listed frames opened."]})):
        rc, record = submit(target, answer)
        need(rc == 0 and record["status"] == "SEALED" and record["cannot_see"] is True, f"record genuine blindness: {record}")
        rc, verdict = cli(*score_args)
        need(rc == 1 and verdict["verdict"] == "CANNOT_SEE" and f"cannot_see:{target}" in verdict["reasons"],
             f"blindness must survive into the panel verdict: {verdict['reasons']}")
        log(event="viewing_fixture_refusal", case=target, status=verdict["verdict"], rc=rc,
            frames_opened=answer["frames_opened"], frames_listed=count)

    sample = pack / R.load_manifest(pack)[0]["samples"][0]["file"]
    problems = (("sample_missing", removed(sample)), ("sample_digest_mismatch", rewritten(sample, b"unexpected PNG bytes\n")))
    for expected, change in problems:
        with change:
            rc, refusal = cli(*score_args)
            need(rc == 1 and refusal["status"] == "CANNOT_SEE" and refusal["reason"] == expected,
                 f"the unavailable PNG must be refused: {refusal}")
            log(event="viewing_fixture_refusal", case=expected, rc=rc, **refusal)

    obs = ("observe", "blind", "--pack", pack, "--root", root, "--slot", slot, "--segment", 0,
           "--adapter", ROOT / "tests" / "fake_observer.py")
    for name in (C.PREAMBLE_NAME, "task.md", "ctx.md"):
        path = directory / name
        with rewritten(path, b"Before anything else, watch the entire movie once at normal speed.\n" + path.read_bytes()):
            rc, refusal = cli(*obs)
            need(rc == 1 and refusal["reason"] == "mandatory_playback"
                 and not list(directory.glob("wave-a*")), f"{name} must fail before dispatch: {refusal}")
            log(event="viewing_fixture_refusal", case=name, rc=rc, **refusal)


def swarm_chain(work, protocol, slot, kind="blind"):
    """Hand-made swarm records of one observer call, complete and mutually consistent.

    Everything here can be written by a producer: files are files. What a producer cannot write
    from its lane is the central swarm ledger, so the test supplies a stand-in ledger and the
    controls turn on it.
    """
    directory = work / f"chain-{kind}-{slot}"
    fixture = build_fixture(directory)
    pack, root = fixture["pack"], fixture["root"]
    P.register(pack, root)  # the seats the protocol preregisters for this slot
    bind(fixture)
    if kind == "match":
        seal_all(pack, root)
        meta = P.ensure_match_context(pack, root, slot)
        job = P.match_dir(root, pack, slot)
        response = judgment_response(pack, root, slot)
    else:
        meta = P.ensure_blind_context(pack, root, slot, 0)
        job = P.blind_dir(root, pack, slot, 0)
        response = blind_response(pack, root, slot, 0)
    result = json.dumps(response, indent=2)
    task = (job / "task.md").read_bytes()
    seat = protocol["seats"]["judge" if kind == "match" else slot]
    wave = job / "wave-a0"
    for name in ("receipts", "slots", "oneshot-inputs"):
        (wave / name).mkdir(parents=True)
    sources = [job / C.PREAMBLE_NAME, job / "ctx.md"]
    pack_bytes, compiled = compile_sources(swarm_compiler(), sources, seat["family"])
    (wave / f"pkg_{seat['family']}.md").write_bytes(pack_bytes)
    (wave / "oneshot-inputs" / "task.md").write_bytes(task)
    C.write_json(wave / f"pkg_{seat['family']}.md.manifest.json", {
        "pack_sha256": C.sha_bytes(pack_bytes),
        "compiled": compiled,
        "layers": [{"path": str(path.resolve()), "sha256": C.sha_file(path)} for path in sources]})
    receipt_path = wave / "receipts" / "slot_001.receipt.json"
    receipt = {"schema": X.RECEIPT_SCHEMA, "slot_id": "slot_001", "seat": seat["seat"], "seat_model": seat["model"],
               "model": seat["model"], "family": seat["family"], "adapter": seat["adapter"], "outcome": "done",
               "rc": 0, "worker_rc": 0, "censored": 0, "is_error": False, "verdict": "pass", "attempt": 1,
               "attempt_id": C.sha_text(f"attempt of {slot}"), "wave_id": C.sha_text(f"wave of {slot}")[:16],
               "dispatch_id": C.sha_text(f"dispatch of {slot}"), "task_sha256": C.sha_bytes(task), "task_bytes": len(task),
               "pack_sha256": C.sha_bytes(pack_bytes), "pack_bytes": len(pack_bytes), "result_sha256": C.sha_text(result),
               "result": result, "t_start_ms": 1, "t_end_ms": 2, "raw_path": str(wave / "slots" / "slot_001.json"),
               "wave_dir": str(wave), "effort_requested": protocol["effort"], "loop_mode": "tool-loop",
               "billing": "subscription", "code": "OK"}
    C.write_json(receipt_path, receipt)
    row = {"schema": X.RECEIPT_SCHEMA, **{key: receipt[key] for key in X.IDENTITY}}
    (wave / "receipts.jsonl").write_text(json.dumps({"schema": "swarm.wave.v1", "wave_id": receipt["wave_id"]}) + "\n"
                                         + json.dumps(row, sort_keys=True) + "\n")
    C.write_json(wave / "run.state.json", {"seat": seat["seat"], "state": "finished", "status": "done",
                                           "pack_sha256": receipt["pack_sha256"], "model": seat["model"],
                                           "wave_id": receipt["wave_id"]})
    C.write_json(wave / "slots" / "slot_001.slot.json", {"attempt_id": receipt["attempt_id"],
                                                        "dispatch_id": receipt["dispatch_id"], "seat": seat["seat"]})
    (wave / "slots" / "slot_001.json").write_text("[]\n")
    oneshot_path = job / "oneshot.a0.json"
    oneshot_path.write_text(json.dumps({"ok": True, "outcome": "done", "rc": 0, "code": "OK", "cause": None,
                                        "seat": seat["seat"], "model": seat["model"], "verb": "oneshot",
                                        "receipt_path": str(receipt_path), "usage": None, "result": result,
                                        "wave_dir": str(wave)}, sort_keys=True) + "\n")
    ledger = work / f"ledger-{kind}-{slot}.jsonl"
    ledger.write_text(json.dumps(row, sort_keys=True) + "\n")
    return {"pack": pack, "root": root, "job": job, "meta": meta, "wave": wave, "receipt_path": receipt_path,
            "oneshot_path": oneshot_path, "ledger": ledger, "row": row, "slot": slot}


def attest(chain, protocol, oneshot_path=None, ledger=None, job=None):
    oneshot = C.read_json(oneshot_path or chain["oneshot_path"])
    return X.attest(chain["meta"], oneshot, job or chain["job"], 0, protocol, ledger=ledger or chain["ledger"])


# ------------------------------------------------------------------ unit level
def self_tests(work):
    need(C.time_seconds(512 * 24, "1/12288") == "1.000000", "time_seconds: 24 frames of 512 ticks must be 1 s")
    need(C.time_seconds(0, "1/12288") == "0.000000", "time_seconds: the first frame is at 0 s")
    import numpy as np
    from PIL import Image
    picture = np.random.default_rng(20261127).integers(0, 256, size=(37, 53, 3), dtype=np.uint8)
    encoded = C.png_encode(picture)
    with Image.open(io.BytesIO(encoded)) as image:
        need(image.mode == "RGB" and image.size == (53, 37), "png_encode: header")
        need(np.asarray(image).tobytes() == picture.tobytes(), "png_encode: round trip")
        need(not image.info and not image.getexif(), "png_encode: carries no metadata")
    need(C.png_encode(picture) == encoded, "png_encode: deterministic")
    catalog = {"time_base": "1/12288", "frames": [{"index": i, "pts": 512 * i} for i in range(288)]}
    need(R.grid_indices(catalog, 4) == set(range(0, 288, 6)) | {287}, "grid: every sixth frame plus the last")
    protocol = C.load_protocol()
    for pattern in C.read_json(C.PROTOCOL_DIR / "DISCLOSED_TERMS.json")["patterns"]:
        re.compile(pattern)
    need(protocol["thresholds"]["min_axis"] == 8 and protocol["thresholds"]["first_four_subtotal"] == 34
         and protocol["thresholds"]["total"] == 43, "protocol thresholds")
    need(protocol["panel"]["primary_slots"] == ["viewer-1", "viewer-2"] and protocol["panel"]["reserve_slots"] == ["reserve"],
         "two primaries and one reserve are preregistered")
    roster = {slot: X.check_registry(slot, protocol) for slot in P.primaries(protocol) + P.reserves(protocol)}
    need({slot: entry["seat"] for slot, entry in roster.items()}
         == {"viewer-1": "carbon-high-read", "viewer-2": "hydrogen-read", "reserve": "astra-read"},
         "the exact primary and reserve roster matches the live registry entries")
    need(protocol["panel"]["writer_family"] == "sol"
         and {roster[slot]["family"] for slot in P.primaries(protocol)} == {"gemini"},
         "the primaries are separate Gemini seats outside the Sol writer lineage")
    need(set(P.DEFAULT_LIMITS) == {entry["seat"] for entry in roster.values()},
         "the default drive limits cover the current viewer roster")
    log(event="viewer_roster", status="PASS", registry=roster, writer_family=protocol["panel"]["writer_family"])

    # Declared plan: stance ranges are zero-based and half-open, so [106, 288) is frames 106..287.
    scratch = work / "self"
    scratch.mkdir(parents=True, exist_ok=True)
    camera = {"name": "Full-body three-quarter", "lens_mm": 45.0, "sensor_width_mm": 36.0, "location_m": [1.0, 2.0, 3.0],
              "rotation_euler_rad": [0.1, 0.0, 0.2], "target_m": [0.0, 0.0, 1.0]}
    C.write_json(scratch / "SET.json", {"fps": 24, "start_frame": 1, "end_frame": 288, "camera": camera, "markers": {
        "APPROACH": 1, "PLANT_AND_JAB": 121, "HAND_CONTACT": 163, "BUTTON_BOTTOMED": 169, "BUTTON_RELEASED": 180,
        "RECOVERY_AND_SCREEN": 193}})
    C.write_json(scratch / "motion.json", {
        "press_window_error_m_by_frame": {str(frame): 0.0 for frame in range(162, 169)},
        "stance": {"left": [{"frames": [120, 288]}], "right": [{"frames": [0, 2]}, {"frames": [106, 288]}]}})
    sha = "a" * 64
    plan = R.declared_from_sources(scratch / "SET.json", scratch / "motion.json", sha)
    R.validate_declared(plan, sha)
    need([(item["first_index"], item["last_index"]) for item in plan["foot_plant"]] == [(0, 1), (106, 287), (120, 287)],
         "stance ranges are half-open: [106, 288) is frames 106..287")
    need(plan["camera"]["name"] == camera["name"] and plan["camera"]["source_sha256"] == C.sha_file(scratch / "SET.json"),
         "the declared plan carries the declared camera and the digest of its source")
    frames = [{"index": i, "pts": 512 * i, "duration_ticks": 512, "rgb24_sha256": f"{i:064x}"} for i in range(288)]
    catalog = {"time_base": "1/12288", "frame_count": len(frames), "frames": frames}
    windows, ranges, samples = R.plan_samples(catalog, plan, protocol["sampling"])
    need(ranges == [[0, 287]] and len(samples) == 288, "under the rule in force every frame of a stance held to the end is a sample")
    need(all(s["step"] == 1 for s in samples[1:]), "the whole shot is successive native frames")
    old_windows, old_ranges, old_samples = R.plan_samples(catalog, plan, protocol["sampling_history"][R.SAMPLING_LEGACY])
    need(old_ranges == [[0, 128], [160, 216]] and 129 not in {s["index"] for s in old_samples},
         "the retired rule leaves frame 129, inside two declared stances, outside the manifest")
    need(R.pack_id_for(sha) != R.pack_id_for(sha, R.SAMPLING_LEGACY)
         and R.pack_id_for(sha, R.SAMPLING_LEGACY) == C.sha_text(f"{C.VERSION}|pack|{sha}")[:16],
         "a pack built under the retired rule keeps its id and never shares one with the rule in force")

    # replace_entry swaps the directory entry: an inode linked from outside keeps its bytes and its mode.
    target = scratch / "entry" / "frame.png"
    target.parent.mkdir()
    target.write_bytes(b"drifted bytes")
    os.chmod(target, 0o444)
    outside = scratch / "outside-link.png"
    os.link(target, outside)
    outside.chmod(0o644)
    R.replace_entry(target, b"restored bytes")
    need(outside.read_bytes() == b"drifted bytes" and stat.S_IMODE(outside.stat().st_mode) == 0o644,
         "restore must not write into, or re-permission, an inode reachable from outside the pack")
    need(target.read_bytes() == b"restored bytes" and target.stat().st_nlink == 1
         and stat.S_IMODE(target.stat().st_mode) == 0o444, "restore puts the rebuilt bytes in the pack as a fresh read-only file")

    # The judgment verifier holds a judge to the sealed account.
    elements = A.compile_contract(C.read_json(ROOT / "anchors" / "ACTION_CONTRACT.json"))
    need([element["id"] for element in elements if element["required"]] ==
         ["locomotion", "target", "stop_or_plant", "hand_contact", "consequence"], "the contract requires five elements")
    account = ("The robot walks toward a television and stops beside it. Its hand presses the play button. "
               "The screen lights up. It does not jump. The arm does not touch the lamp.")
    seals = [({}, {"account": account, "events": [{"description": "A hand presses the button.", "first_index": 160,
                                                   "last_index": 168, "confidence": "high"}],
                   "evidence": [{"index": 194, "frame_token": "x", "observation": "The screen is now lit."}],
                   "unclear": ["whether it jumps"]})]
    spec = {"schema": A.SCHEMA, "elements": [{"id": "travel", "label": "travel", "required": True},
                                             {"id": "rest", "label": "rest", "required": True},
                                             {"id": "contact", "label": "contact", "required": True, "after": "rest"},
                                             {"id": "lit", "label": "lit", "required": True, "after": "contact"}]}
    truth = {"travel": ("The robot walks toward a television", 0, "account"), "rest": ("stops beside it", 0, "account"),
             "contact": ("A hand presses the button.", 0, "events"), "lit": ("The screen is now lit.", 0, "evidence")}

    def judgment(items=None, order=True):
        chosen = {**truth, **(items or {})}
        return {"elements": {key: {"named": True, "quote": value[0], "segment": value[1], "field": value[2]}
                             for key, value in chosen.items()}, "order_ok": order}

    found = A.verify_judgment(judgment(), seals, spec)
    need(found["match"] and found["missing"] == [], "a judgment whose quotations are in the account matches")
    need(not A.verify_judgment(judgment(order=False), seals, spec)["match"], "order_ok false holds the match")
    unnamed = judgment()
    unnamed["elements"]["contact"] = {"named": False, "quote": "", "segment": 0, "field": "account"}
    found = A.verify_judgment(unnamed, seals, spec)
    need(not found["match"] and found["missing"] == ["contact"], "an element the judge does not name is missing")
    for reason, changed in (("quote_not_verbatim", judgment({"contact": ("A hand pushes the button.", 0, "events")})),
                            ("quote_negated", judgment({"contact": ("The arm does not touch the lamp.", 0, "account")})),
                            ("quote_too_short", judgment({"rest": ("stops", 0, "account")})),
                            ("quote_not_verbatim", judgment({"lit": ("The screen is now lit.", 0, "account")})),
                            ("quote_field_invalid", judgment({"lit": ("The screen is now lit.", 7, "evidence")})),
                            ("quote_field_invalid", judgment({"lit": ("The screen is now lit.", 0, "unclear")})),
                            ("judgment_shape", {"elements": {"travel": judgment()["elements"]["travel"]}, "order_ok": True})):
        try:
            A.verify_judgment(changed, seals, spec)
            raise Fault(f"a judgment with {reason} was accepted")
        except C.Refused as exc:
            need(exc.reason == reason, f"expected {reason}, got {exc.reason}")
    log(event="self_tests", status="PASS", stance_ranges="half-open", samples_under_rule=288, legacy_frame_129_absent=True,
        judgment_quotes_refused=7, action_contract_sha256=C.sha_file(ROOT / "anchors" / "ACTION_CONTRACT.json"))


def threshold_tests():
    def card(scores, defects=(), pixel=True):
        return {"scores": {axis: {"score": score, "evidence": []} for axis, score in zip(C.AXES, scores)},
                "defects": [{"severity": severity} for severity in defects], "pixel_access": pixel}

    eight = P.evaluate(card((8, 8, 8, 8, 8)))
    need(eight["total"] == 40 and eight["first_four_subtotal"] == 32, "all eights are 32/40 and 40/50")
    need(not eight["pass"] and eight["reasons"] == ["rubric_threshold", "first_four_below_34", "total_below_43"],
         f"all eights must fail on both aggregates: {eight['reasons']}")
    need("total_below_43" in P.evaluate(card((8, 8, 9, 9, 8)))["reasons"]
         and not P.evaluate(card((8, 8, 9, 9, 8)))["pass"], "8,8,9,9,8 is 34/40 and 42/50 and fails the total")
    need(P.evaluate(card((8, 8, 8, 10, 10)))["pass"], "8,8,8,10,10 is 34/40 and 44/50 and passes")
    need(P.evaluate(card((9, 9, 8, 8, 9)))["pass"], "9,9,8,8,9 is 34/40 and 43/50 and passes on the floor")
    need("axis_below_8" in P.evaluate(card((10, 10, 10, 10, 7)))["reasons"], "a 7 on any axis fails")
    need(not P.evaluate(card((9, 9, 8, 7, 10)))["pass"], "9,9,8,7,10 clears both aggregates and still fails on its 7")
    need(P.evaluate(card((10, 10, 10, 9, 9)))["pass"], "10,10,10,9,9 is 48/50 and passes")
    need("major_defect_veto" in P.evaluate(card((10,) * 5, ("MAJOR",)))["reasons"], "a MAJOR defect vetoes promotion")
    need(P.evaluate(card((10,) * 5, ("MINOR",)))["pass"], "a MINOR defect alone does not veto")
    need("cannot_see" in P.evaluate(card((10,) * 5, pixel=False))["reasons"], "missing pixels give CANNOT_SEE")
    log(event="threshold_tests", status="PASS", all_eights="32/40 and 40/50, below both aggregates")


def admission_tests(work):
    """The admission figure on a synthetic cgroup tree and meminfo."""
    fake = work / "cgroup"
    for name, cap, use in (("busy.scope", 8 * H.GIB, H.GIB), ("idle.scope", 8 * H.GIB, 36 * 1024 * 1024),
                           ("other.scope", 16 * H.GIB, 2 * H.GIB)):
        (fake / name).mkdir(parents=True)
        (fake / name / "memory.max").write_text(str(cap))
        (fake / name / "memory.current").write_text(str(use))
    (fake / "not-a-scope").mkdir()
    (fake / "not-a-scope" / "memory.max").write_text(str(8 * H.GIB))
    (fake / "not-a-scope" / "memory.current").write_text(str(H.GIB))

    def meminfo(gib):
        path = work / f"meminfo-{gib}.txt"
        path.write_text(f"MemTotal:       127598612 kB\nMemFree:         1000 kB\nMemAvailable:    {gib * 1024 * 1024} kB\n")
        return path

    admitted = H.admission(meminfo(40), fake)
    need(admitted["admitted"] and admitted["live_8g_scopes_busy"] == 1 and admitted["live_8g_scopes_idle"] == 1
         and admitted["reserved_bytes"] == 7 * H.GIB + 36 * 1024 * 1024, f"admission reserves busy headroom and idle use: {admitted}")
    held_back = H.admission(meminfo(30), fake)
    need(not held_back["admitted"] and held_back["projected_headroom_bytes"] < H.MIN_HEADROOM, "30 GiB available does not admit")
    try:
        H.admission(work / "no-meminfo", fake)
        raise Fault("a missing MemAvailable must be unreadable, not admitted")
    except H.Unreadable:
        pass
    log(event="admission_tests", status="PASS", reserved_bytes=admitted["reserved_bytes"],
        headroom_at_40_gib=admitted["projected_headroom_bytes"], headroom_at_30_gib=held_back["projected_headroom_bytes"])


def containment_tests():
    """The kernel readback accepts a scope with every lane limit and refuses one without."""
    here, rc = H.run("containment", require=True)
    required = os.environ.get("RP_REQUIRE_SCOPE") == "1"
    log(event="containment", contained=here.get("contained"), problems=here.get("problems"), cgroup=here.get("cgroup"),
        niceness=here.get("seen", {}).get("niceness"), cpus=len(here.get("seen", {}).get("cpus", [])),
        memory_max=here.get("seen", {}).get("memory_max"), required=required, rc=rc)
    if required and not here.get("contained"):
        raise Fault("RP_REQUIRE_SCOPE is set and this process does not run inside the lane limits")
    adjustment = max(0, 15 - os.getpriority(os.PRIO_PROCESS, 0))
    inner = [sys.executable, "-I", "-B", str(ROOT / "rp_review.py"), "containment", "--require"]

    def scoped(properties, cpus="0-15", nice=adjustment):
        return subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
                               *properties, "--", "/usr/bin/nice", "-n", str(nice), "/usr/bin/taskset", "-c", cpus, *inner],
                              env=C.ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    full = scoped(["-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0"])
    data = json.loads(full.stdout.decode().strip().splitlines()[-1]) if full.stdout.strip() else {}
    if not (full.returncode == 0 and data.get("contained") is True) \
            and b"Failed to connect to bus" in full.stderr and here.get("contained") is True:
        # Q1 sandbox incident: the user bus is unreachable, so no nested scope can be launched.
        # This process already runs in a scope whose kernel readback shows every lane limit;
        # that readback is the full-scope witness. Any other failure still faults below.
        data = here
        log(event="containment_scope", status="PASS", cgroup=data["cgroup"], seen=data["seen"],
            source="current_scope_bus_unavailable")
    else:
        need(full.returncode == 0 and data.get("contained") is True,
             f"a scope with every lane limit must read back contained: rc {full.returncode} {data.get('problems')} {full.stderr.decode()[-200:]}")
        log(event="containment_scope", status="PASS", cgroup=data["cgroup"], seen=data["seen"])
    if not here.get("contained"):
        need(rc == 1 and here.get("reason") == "not_contained", "a process outside the lane limits is refused when required")


# ------------------------------------------------------------------ stub lane
STUB_RUNNER = '''#!/usr/bin/env python3
"""Stand-in for rp_review.py of a stub lane: answers each verb from stub-plan.json and launches nothing."""
import json, sys
from pathlib import Path

here = Path(__file__).resolve().parent
plan = json.loads((here / "stub-plan.json").read_text())
argv = sys.argv[1:]
verb = argv[0]


def option(name):
    return argv[argv.index(name) + 1] if name in argv else ""


def write(path, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(json.dumps(row, sort_keys=True) + "\\n" for row in rows))


if verb in ("containment", "admission", "checkpoint"):
    print(json.dumps({"status": "ADMIT", "admitted": True, "contained": True, "problems": [], "stub": True}))
    sys.exit(0)
if verb == "jobs":
    write(option("--out-blind"), plan["jobs"].get("blind", []))
    write(option("--out-card"), plan["jobs"].get("card", []))
    write(option("--out-match"), plan["jobs"].get("match", []))
    print(json.dumps({"status": "JOBS", "stub": True}))
    sys.exit(plan.get("jobs_rc", 0))
if verb == "reserve":
    write(option("--out-blind"), plan["reserve"].get("blind", []))
    write(option("--out-card"), plan["reserve"].get("card", []))
    write(option("--out-match"), plan["reserve"].get("match", []))
    print(json.dumps({"status": "RESERVE", "stub": True}))
    sys.exit(0)
if verb == "drive":
    name = Path(option("--jobs")).name
    rc = plan["drive"].get(name, 0)
    print(json.dumps({"status": "DRIVEN", "failures": rc, "stub_job_list": name}))
    sys.exit(rc)
if verb == "calibrate":
    (here / "calibration").mkdir(exist_ok=True)
    (here / "calibration" / "CANONICAL.json").write_text(json.dumps(
        {"anchors": [{"run_id": run, "status": state} for run, state in plan["anchors"].items()]}))
    print(json.dumps({"status": "CALIBRATED" if plan["calibrate"] == 0 else "REFUSED", "stub": True}))
    sys.exit(plan["calibrate"])
print(json.dumps({"status": "HARNESS_ERROR", "error": "stub has no verb " + verb}))
sys.exit(2)
'''
STUB_CHECK = '''#!/usr/bin/env bash
# Stand-in for check.sh of a stub lane: prints the end marker and exits with the code the plan names.
printf '{"event": "positive", "status": "PASS", "stub": true}\\n'
exit %d
'''


def stub_plan(**changes):
    plan = {"jobs": {"blind": [{"kind": "blind", "pack": "stub", "slot": "viewer-1", "segment": 0}] * 2,
                     "card": [{"kind": "card", "pack": "stub", "slot": "viewer-1"}],
                     "match": [{"kind": "match", "pack": "stub", "slot": "viewer-1"}]},
            "reserve": {"blind": [], "card": [], "match": []}, "drive": {}, "calibrate": 0,
            "anchors": {"run-a": "MEASURED", "run-b": "MEASURED", "run-c": "MEASURED"}, "check": 0}
    plan.update(changes)
    return plan


def stub_lane(work, plan):
    lane = (work / "stub-lane").resolve()
    shutil.rmtree(lane, ignore_errors=True)
    (lane / "protocol").mkdir(parents=True)
    (lane / "anchors").mkdir()
    (lane / "panel").mkdir()
    for name in ("RUN_AT_DEPTH0.sh", "REPLAY_STAGES.sh"):
        shutil.copyfile(ROOT / "panel" / name, lane / "panel" / name)
        os.chmod(lane / "panel" / name, 0o755)
    (lane / "rp_review.py").write_text(STUB_RUNNER)
    (lane / "check.sh").write_text(STUB_CHECK % plan["check"])
    os.chmod(lane / "check.sh", 0o755)
    C.write_json(lane / "protocol" / "PROTOCOL.json", {"containment": {"toro_heavy_window_local": ["00:10", "08:45"]}})
    C.write_json(lane / "anchors" / "ANCHORS.json", {"anchors": []})
    C.write_json(lane / "stub-plan.json", plan)
    return lane


def run_stages(lane):
    run = lane / "panel" / "runs" / "stub"
    shutil.rmtree(run, ignore_errors=True)
    done = subprocess.run(["/usr/bin/bash", str(STAGES), str(lane), str(run)], env=C.ENV,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lines = [line for line in done.stdout.decode().strip().splitlines() if line.startswith("{")]
    return done.returncode, [json.loads(line) for line in lines], run, done.stderr.decode()[-300:]


def stage_names(events):
    return [f"{event['name']}:{event['rc']}" for event in events if event.get("event") == "stage"]


def live_env():
    """Environment as it is now, not as captured at import in rpr_common.ENV.

    The depth-guard control mutates os.environ (SWARM_DEPTH=1) after import
    and then invokes the documented entry script: the child must see that
    mutation, exactly as rpr_panel.child_env builds its env live. Passing
    the import-time C.ENV instead made ./check.sh negative deterministically
    exit 2 when the gate itself was started at depth 0 (C.ENV then lacks
    SWARM_DEPTH=1, so RUN_AT_DEPTH0.sh ran instead of refusing with rc 5).
    """
    env = {key: value for key, value in os.environ.items()
           if key not in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY")}
    env.update({"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"})
    return env


def run_entry(lane):
    done = subprocess.run(["/usr/bin/bash", str(lane / "panel" / "RUN_AT_DEPTH0.sh")], env=live_env(),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600)
    lines = [json.loads(line) for line in (done.stdout.decode() + done.stderr.decode()).splitlines() if line.startswith("{")]
    return done.returncode, lines


def stages_pass(work):
    """With every stage succeeding the stage script exits 0 and says COMPLETE."""
    lane = stub_lane(work, stub_plan())
    rc, events, run, err = run_stages(lane)
    final = next((event for event in events if event.get("event") == "replay"), {})
    need(rc == 0 and final.get("status") == "COMPLETE" and final.get("failed_stages") == [],
         f"a clean stub run must exit 0 as COMPLETE: rc {rc} {final} {err}")
    need(stage_names(events) == ["jobs:0", "blind:0", "jobs_card:0", "card:0", "match:0", "reserve:0", "calibrate:0",
                                 "check_positive:0"],
         f"the stages run in order and none other: {stage_names(events)}")
    need((run / "stages.jsonl").is_file() and (run / "08-calibrate.json").is_file() and (run / "09-check-positive.out").is_file()
         and (run / "05-drive-match.json").is_file(),
         "every stage leaves its output under the run directory")
    log(event="stages_script", status="PASS", exit=rc, stages=stage_names(events))


def stages_fail(work):
    """A failing stage is the exit of the run; no later stage and no summary line can mask it."""
    cases = (
        ("blind_refused", stub_plan(drive={"jobs.blind.jsonl": 1}), 1, "INCOMPLETE", ["blind:1"]),
        ("calibration_incomplete", stub_plan(calibrate=1, anchors={"run-a": "AUSENTE"}), 1, "INCOMPLETE", ["calibrate:1"]),
        ("check_harness_fault", stub_plan(check=2), 2, "INCOMPLETE", ["check_positive:2"]),
        ("check_refused", stub_plan(check=1), 1, "INCOMPLETE", ["check_positive:1"]),
        ("card_refused", stub_plan(drive={"jobs.card.jsonl": 1}), 1, "INCOMPLETE", ["card:1"]),
        ("judgment_refused", stub_plan(drive={"jobs.match.jsonl": 1}), 1, "INCOMPLETE", ["match:1"]),
    )
    for name, plan, expected, status, failed in cases:
        rc, events, _, _ = run_stages(stub_lane(work, plan))
        final = next((event for event in events if event.get("event") == "replay"), {})
        need(rc == expected and final.get("status") == status and final.get("failed_stages") == failed,
             f"{name}: the run must exit {expected} as {status} with {failed}, got rc {rc} {final}")
        log(event="negative_control", control="stage_exit_propagated", observed={"case": name, "exit": rc, "failed": failed})
    rc, events, _, _ = run_stages(stub_lane(work, stub_plan(jobs_rc=2)))
    need(rc == 2 and "drive" not in "".join(stage_names(events)), "a harness fault before any drive stops the run with exit 2")
    log(event="negative_control", control="stage_exit_propagated", observed={"case": "jobs_harness_fault", "exit": rc})
    # The reserve is driven only where it is listed, and its exits count like any other.
    plan = stub_plan(reserve={"blind": [{"kind": "blind", "pack": "stub", "slot": "reserve", "segment": 0}],
                             "card": [{"kind": "card", "pack": "stub", "slot": "reserve"}],
                             "match": [{"kind": "match", "pack": "stub", "slot": "reserve"}]},
                     drive={"jobs.reserve.blind.jsonl": 0, "jobs.reserve.card.jsonl": 0, "jobs.reserve.match.jsonl": 1})
    rc, events, _, _ = run_stages(stub_lane(work, plan))
    need(rc == 1 and {"reserve_blind:0", "reserve_card:0", "reserve_match:1"} <= set(stage_names(events)),
         f"a reserve stage that refuses is the exit of the run: rc {rc} {stage_names(events)}")
    log(event="negative_control", control="stage_exit_propagated", observed={"case": "reserve_card_refused", "exit": rc})


def entry_script(work, failing=False):
    """The documented command end to end on a stub lane. At worker depth only its refusal can be shown."""
    plan = stub_plan(calibrate=1, anchors={"run-a": "AUSENTE"}) if failing else stub_plan()
    lane = stub_lane(work, plan)
    if P.worker_depth() > 0:
        rc, lines = run_entry(lane)
        need(rc == 5 and any(line.get("reason") == "recursion_obrero_vetada" for line in lines),
             f"from a swarm worker the entry script must refuse with exit 5: rc {rc} {lines}")
        log(event="entry_script", status="REFUSED_AT_WORKER_DEPTH", exit=rc, reason="recursion_obrero_vetada",
            stages_exercised_by="REPLAY_STAGES.sh on the stub lane")
        return
    rc, lines = run_entry(lane)
    refusal = next((line for line in lines if line.get("reason")), {})
    if refusal.get("reason") == "toro_heavy_window":
        need(rc == 3, "the Toro window holds with exit 3")
        log(event="entry_script", status="HOLD", exit=rc, reason="toro_heavy_window")
        return
    expected = 1 if failing else 0
    need(rc == expected, f"the entry script must exit {expected} on the stub lane, got {rc}: {lines[-3:]}")
    need(any(line.get("event") == "replay_preconditions" and line.get("containment", {}).get("contained") for line in lines),
         "the entry script reads the scope back before it launches anything")
    need(any(line.get("event") == "replay" and line.get("rc") == expected for line in lines), "the entry script ends with the replay summary")
    log(event="entry_script", status="PASS", exit=rc, depth=0)


# ------------------------------------------------------------------ positive
def exit_contract(work):
    """check.sh relays 0 and 1 only behind the end marker of its mode; a crash is never a verdict."""
    stub = work / "stub"
    stub.mkdir()
    shutil.copyfile(ROOT / "check.sh", stub / "check.sh")
    os.chmod(stub / "check.sh", 0o755)
    cases = (("crash", "print('{\"event\": \"negative_control\"}')\nsys.exit(1)\n", "negative", 2, "end_marker_missing"),
             ("marker", "print('{\"event\": \"negative_observed\", \"status\": \"ALL_REFUSED\"}')\nsys.exit(1)\n",
              "negative", 1, None),
             ("false zero", "sys.exit(0)\n", "positive", 2, "end_marker_missing"),
             ("true zero", "print('{\"event\": \"positive\", \"status\": \"PASS\"}')\nsys.exit(0)\n", "positive", 0, None))
    for name, body, mode, expected, reason in cases:
        (stub / "gate.py").write_text("import sys\n" + body)
        done = subprocess.run(["bash", str(stub / "check.sh"), mode], env=C.ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        need(done.returncode == expected, f"check.sh {mode} with a gate that is '{name}' must exit {expected}, got {done.returncode}")
        if reason:
            need(reason in done.stderr.decode("utf-8"), f"check.sh must name {reason} when the gate is '{name}'")
    log(event="exit_contract", status="PASS", crash_exit=2, marked_negative_exit=1, marked_positive_exit=0)


def driven_fixture(work):
    """The job driver end to end with the scripted observer: seat limits, retries, no overwritten attempt."""
    fixture = build_fixture(work / "driven", seconds=4.0)
    bind(fixture)
    pack, root = fixture["pack"], fixture["root"]
    blind, card, match = P.job_lists(root)
    need(len(blind) == 4 and len(card) == 2 and match == [],
         f"two viewers over two segments give four blind and two card jobs, and no judgment before a seal: {len(blind)}, {len(card)}, {len(match)}")
    adapter, log_path = ROOT / "tests" / "fake_observer.py", work / "driven.log"

    def run(jobs, limits, mode):
        P.write_jobs(work / "jobs.jsonl", jobs)
        os.environ["RP_FAKE_MODE"] = mode
        os.environ["RP_FAKE_ACCOUNT"] = "A synthetic account of a test pattern, written by the scripted adapter." + PADDING
        try:
            return P.drive(work / "jobs.jsonl", log_path, limits, attempts=3, root=root, adapter=adapter,
                           retry_delay=0, poll_s=0.3), events_of(log_path)
        finally:
            os.environ.pop("RP_FAKE_MODE", None)
            os.environ.pop("RP_FAKE_ACCOUNT", None)

    limits = {seat: 1 for seat in SYNTHETIC}
    failures, events = run(blind, limits, "flaky")
    finished = [e for e in events if e["event"] == "finished"]
    need(failures == 0 and sum(e["status"] == "SEALED" for e in finished) == 4, f"every blind job seals: {finished}")
    requeued = [e for e in finished if e.get("requeued")]
    need(len(requeued) == 4 and all(e["retry_kind"] == "observer_retry" and e["reason"] == "observer_failed" for e in requeued),
         "a call that returns no result is retried on a new attempt")
    running, peak, per_seat = 0, 0, {}
    for event in events:
        running += 1 if event["event"] == "launched" else -1 if event["event"] == "finished" else 0
        peak = max(peak, running)
        if event["event"] == "launched":
            per_seat[event["seat"]] = max(per_seat.get(event["seat"], 0), 1)
    need(peak == 2, f"two seats of one lane each run two calls at most; peak concurrency {peak}")
    for slot in P.primaries(C.load_protocol()):
        for segment in range(2):
            directory = P.blind_dir(root, pack, slot, segment)
            need((directory / "oneshot.a0.json").exists() and (directory / "oneshot.a1.json").exists()
                 and (directory / "command.a0.json").exists() and (directory / "command.a1.json").exists(),
                 "a failed attempt stays on disk beside the retry")
            record = C.read_json(directory / "seal.json")
            need(record["observer_kind"] == "scripted" and record["attestation"]["kind"] == "scripted"
                 and record["context_task_ratio"] >= 19, "scripted seals are labelled as such")
            need(record["receipt_sha256"] == C.sha_file(record["receipt_path"]), "the observer receipt is pinned")
    failures, events = run(card, limits, "badtoken")
    finished = [e for e in events if e["event"] == "finished" and e["kind"] == "card"]
    need(failures == 0 and sum(e["status"] == "ACCEPTED" for e in finished) == 2, f"every card is accepted: {finished}")
    need(all(e["retry_kind"] == "format_retry" and e["reason"] == "evidence_mismatch" for e in finished if e.get("requeued")),
         "a response citing a frame it cannot cite is retried on form, never accepted")
    blind, card, match = P.job_lists(root)
    need(len(match) == 2 and {job["slot"] for job in match} == set(P.primaries(C.load_protocol())),
         f"every viewer whose segments are sealed gets one judgment job: {match}")
    failures, events = run(match, limits, "badtoken")
    finished = [e for e in events if e["event"] == "finished" and e["kind"] == "match"]
    need(failures == 0 and sum(e["status"] == "JUDGED" for e in finished) == 2, f"every account is judged: {finished}")
    need(all(e["retry_kind"] == "format_retry" and e["reason"] == "quote_not_verbatim" for e in finished if e.get("requeued")),
         "a judgment that paraphrases instead of quoting is retried on form, never accepted")
    verdict, rc = P.score(pack, root)
    need(rc == 1 and verdict["verdict"] == "HOLD" and verdict["reasons"] == [f"scripted_observer:{slot}" for slot in P.primaries(C.load_protocol())],
         f"a driven scripted panel holds on observer evidence alone: {verdict['reasons']}")
    need(verdict["quorum"]["met"] and all(card["pass"] for card in verdict["cards"].values())
         and all(verdict["action_match"][slot]["match"] is True for slot in verdict["action_match"]),
         "both scripted cards were collected, pass the rubric, their accounts are judged, and still do not make a result")
    log(event="driven_fixture", status="PASS", blind_jobs=4, card_jobs=2, match_jobs=2, peak_concurrency=peak,
        observer_retry=4, format_retry=4, scripted=True)
    return pack, root


def anchors_positive():
    """The anchors under the rule in force: frozen inputs, full contact intervals, identical replay."""
    protocol = C.load_protocol()
    registry = C.read_json(ROOT / "anchors" / "ANCHORS.json")["anchors"]
    need(len(registry) == 3, "three legacy anchors are registered")
    contract_sha = C.sha_file(ROOT / "anchors" / "ACTION_CONTRACT.json")
    pinned = []
    for anchor in registry:
        run = anchor["run_id"]
        movie, declared = ROOT / anchor["movie"], ROOT / anchor["declared"]
        need(C.sha_file(movie) == anchor["movie_sha256"], f"{run}: frozen movie changed")
        need(C.sha_file(declared) == anchor["declared_sha256"], f"{run}: declared plan changed")
        need(C.sha_file(ROOT / anchor["legacy_declared"]["path"]) == anchor["legacy_declared"]["sha256"],
             f"{run}: the first derivation of the plan changed")
        need(C.sha_file(ROOT / anchor["render_receipt"]) == anchor["render_receipt_sha256"], f"{run}: frozen render receipt changed")
        receipt = C.read_json(ROOT / anchor["render_receipt"])
        need(receipt["outputs"]["movie"]["sha256"] == anchor["movie_sha256"], f"{run}: render receipt binds another movie")
        pack = ROOT / anchor["pack"]
        need(pack.name == R.pack_id_for(anchor["movie_sha256"]), f"{run}: the current pack is not the one the rule in force names")
        verified = R.verify(pack, movie, anchor["movie_sha256"])
        manifest, _ = R.load_manifest(pack)
        need(manifest["sampling"] == protocol["sampling"], f"{run}: the pack was not built under the rule in force")
        listed = {sample["index"] for sample in manifest["samples"]}
        for interval in [*manifest["declared"]["foot_plant"], manifest["declared"]["hand_button"]]:
            need(set(range(interval["first_index"], interval["last_index"] + 1)) <= listed,
                 f"{run}: a frame of the declared interval {interval['first_index']}..{interval['last_index']} is not a sample")
        steps = {sample["index"]: sample["step"] for sample in manifest["samples"]}
        need(all(steps[index] == 1 for interval in manifest["declared"]["foot_plant"]
                 for index in range(interval["first_index"], interval["last_index"] + 1) if index > 0),
             f"{run}: the frames of a declared interval are not successive")
        legacy = R.verify(ROOT / anchor["legacy_pack"]["pack"], movie, anchor["movie_sha256"], pixels=False)
        need(legacy["contact_window"] == "landing_only" and legacy["manifest_sha256"] == anchor["legacy_pack"]["manifest_sha256"],
             f"{run}: the superseded pack no longer verifies as it was sealed")
        camera = manifest["declared"]["camera"]
        need(receipt["inputs"]["set_registration"]["sha256"] == camera["source_sha256"] == C.sha_file(ROOT / "anchors" / "SET.json"),
             f"{run}: the declared camera is not the one the render receipt of this movie pins")
        if (ROOT / "panel" / pack.name / "viewers.json").is_file():
            brief = P.load_brief(pack, ROOT)
            technical = C.read_json(ROOT / "panel" / pack.name / "technical.json")
            need(brief and brief.get("contract_sha256") == contract_sha, f"{run}: the brief of the current pack binds another action contract")
            need(technical["camera"]["status"] == "confirmed", f"{run}: the technical record does not confirm the declared camera")
        pinned.append((anchor, pack, verified, manifest))
    # One replay process per anchor: each rebuilds its manifest from the pack's own movie.
    children = [subprocess.Popen([sys.executable, "-I", "-B", str(ROOT / "rp_review.py"), "replay", "--pack", str(pack)],
                                 env=C.ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                for _, pack, _, _ in pinned]
    outputs = [child.communicate() for child in children]
    results = []
    for (anchor, pack, verified, manifest), child, (out, err) in zip(pinned, children, outputs):
        run = anchor["run_id"]
        need(child.returncode == 0 and out.strip(), f"{run}: replay did not finish cleanly: {err.decode('utf-8', 'replace')[-300:]}")
        replayed = json.loads(out.decode("utf-8").strip().splitlines()[-1])
        need(replayed["status"] == "REPLAY_IDENTICAL", f"{run}: {replayed}")
        recorded = C.read_json(ROOT / "evidence" / "v2" / f"anchor_build_{run}.json")
        need(recorded["status"] == "REPLAY_IDENTICAL" and recorded["manifest_sha256"] == replayed["manifest_sha256"],
             f"{run}: the build record of the current pack is missing or stale")
        results.append({"run_id": run, "pack": pack.name, "samples": manifest["sample_count"],
                        "frames": manifest["frame_count"], "consecutive_ranges": manifest["consecutive_ranges"],
                        "grid_only": sum(s["groups"] == ["grid"] for s in manifest["samples"]),
                        "manifest_sha256": replayed["manifest_sha256"], "verified": verified["status"],
                        "replay": replayed["status"], "camera": manifest["declared"]["camera"]["name"]})
    log(event="anchors_positive", status="PASS", anchors=results)


def recorded_panel():
    """Every sealed account and accepted card on record still matches its sealed context and its observer records."""
    checked = {"packs": 0, "seals": 0, "cards": 0, "judgments": 0, "scripted": 0, "slots": {}}
    protocol = C.load_protocol()
    panels = sorted(path for path in (ROOT / "panel").iterdir() if (path / "viewers.json").is_file()) \
        if (ROOT / "panel").is_dir() else []
    for panel in panels:
        viewers = C.read_json(panel / "viewers.json")
        pack = Path(viewers["pack"])
        manifest, _ = R.load_manifest(pack)
        checked["packs"] += 1
        for slot, info in sorted(viewers["slots"].items()):
            receipt_protocol = protocol
            if info["seat"] == RETIRED_VIEWERS.get(slot, {}).get("seat"):
                receipt_protocol = {**protocol, "seats": {**protocol["seats"], slot: RETIRED_VIEWERS[slot]}}
            seals = 0
            for segment in range(len(P.plan_segments(manifest, protocol))):
                directory = P.blind_dir(ROOT, pack, slot, segment)
                if not (directory / "seal.json").is_file():
                    need(not (P.card_dir(ROOT, pack, slot) / "accept.json").is_file(),
                         f"card of {panel.name}/{slot} was accepted before segment {segment} was sealed")
                    continue
                record, meta = C.read_json(directory / "seal.json"), C.read_json(directory / "ctx.json")
                P.regenerate_blind(pack, ROOT, slot, meta)
                response = C.read_json(directory / "response.json")
                need(C.sha_bytes(C.json_bytes(response)) == record["response_sha256"],
                     f"sealed response changed: {panel.name}/{slot}/{segment}")
                need(record["seat"] == info["seat"] and record["context_task_ratio"] >= protocol["context_task_ratio_min"],
                     f"seal {panel.name}/{slot}/{segment}: seat or context ratio")
                X.recheck(record, meta, directory, receipt_protocol)
                seals += 1
                checked["seals"] += 1
                checked["scripted"] += record.get("observer_kind") != "swarm"
            directory = P.card_dir(ROOT, pack, slot)
            accepted = (directory / "accept.json").is_file()
            if accepted:
                record, meta = C.read_json(directory / "accept.json"), C.read_json(directory / "ctx.json")
                P.regenerate_card(pack, ROOT, slot, meta)
                card = C.read_json(directory / "card.json")
                need(C.sha_bytes(C.json_bytes(card)) == record["card_sha256"], f"accepted card changed: {panel.name}/{slot}")
                X.recheck(record, meta, directory, receipt_protocol)
                checked["cards"] += 1
                checked["scripted"] += record.get("observer_kind") != "swarm"
            judged = False
            directory = P.match_dir(ROOT, pack, slot)
            if (directory / "accept.json").is_file():
                record, meta = C.read_json(directory / "accept.json"), C.read_json(directory / "ctx.json")
                P.regenerate_match(pack, ROOT, slot, meta)
                judgment = C.read_json(directory / "judgment.json")
                need(C.sha_bytes(C.json_bytes(judgment)) == record["judgment_sha256"],
                     f"accepted judgment changed: {panel.name}/{slot}")
                X.recheck(record, meta, directory, protocol)
                A.verify_judgment(judgment, P.load_seals(pack, ROOT, slot)[0], A.compile_contract(P.load_brief(pack, ROOT)["contract"]))
                checked["judgments"] += 1
                checked["scripted"] += record.get("observer_kind") != "swarm"
                judged = True
            checked["slots"].setdefault(panel.name, {})[slot] = {"seals": seals, "card": accepted, "judgment": judged}
        verdict, rc = P.score(pack, ROOT)
        need((verdict["verdict"] == "PASS") == (rc == 0), f"score verdict and exit disagree for {panel.name}")
        if verdict["verdict"] == "PASS":
            need(verdict["quorum"]["met"] and verdict["cards"].keys() >= set(protocol["panel"]["primary_slots"])
                 and all(card["observer"] == "swarm" and card["pass"] for card in verdict["cards"].values())
                 and verdict["technical_verdict"] == "PASS"
                 and all(verdict["action_match"][slot]["match"] for slot in protocol["panel"]["primary_slots"])
                 and verdict["contact_window"] == "full_declared_intervals",
                 f"a PASS must rest on both primaries, swarm evidence, technical PASS and a named action: {panel.name}")
    log(event="recorded_panel", status="PASS", **checked)
    return checked


def positive(work):
    containment_tests()
    self_tests(work)
    threshold_tests()
    admission_tests(work)
    fixture = make_fixture(work)
    pack, root = fixture["pack"], fixture["root"]
    protocol = C.load_protocol()
    hydrogen_chain = swarm_chain(work, protocol, "viewer-2")
    hydrogen = P.seal(hydrogen_chain["pack"], hydrogen_chain["root"], "viewer-2", 0,
                      hydrogen_chain["oneshot_path"], ledger=hydrogen_chain["ledger"])
    need(hydrogen["attestation"]["core"]["registry"]["seat"] == protocol["seats"]["viewer-2"]["seat"],
         "a Hydrogen receipt pins the full registered model name and satisfies its registry pattern")
    judge_chain = swarm_chain(work, protocol, "viewer-2", kind="match")
    judged = P.judge(judge_chain["pack"], judge_chain["root"], "viewer-2", judge_chain["oneshot_path"],
                    ledger=judge_chain["ledger"])
    need(judged["attestation"]["core"]["registry"]["seat"] == protocol["seats"]["judge"]["seat"],
         "the judgment of a Gemini viewer attests against the judge registry")
    log(event="judge_roster", status="PASS", viewer_slot="viewer-2", judge=judged["seat"], synthetic=True)
    manifest, _ = R.load_manifest(pack)
    unlisted = sorted(set(range(manifest["frame_count"])) - {s["index"] for s in manifest["samples"]})
    # By rule: the whole stance [4, 30] padded to [2, 32], the press window [18, 26], release and recovery [23, 47], the 4 fps grid.
    need(manifest["frame_count"] == 48 and unlisted == [1] and manifest["sample_count"] == 47
         and manifest["consecutive_ranges"] == [[2, 47]],
         f"fixture sampling follows the declared rule: unlisted {unlisted}")
    rc, data = cli("pack-id", "--sha256", fixture["sha"])
    need(rc == 0 and re.fullmatch(r"[0-9a-f]{16}", data["pack_id"]), "pack id is opaque")
    seal_all(pack, root)
    rc, data = cli("score", "--pack", pack, "--root", root)
    need(rc == 1 and data["verdict"] == "HOLD" and data["reasons"][:1] == ["card_not_passing"]
         and "missing_card:viewer-1" in data["reasons"] and data["quorum"] == {"required": ["viewer-1", "viewer-2"], "present": [], "met": False},
         f"sealed accounts without cards hold: {data['reasons']}")
    for slot in protocol["panel"]["primary_slots"]:
        meta = P.ensure_card_context(pack, root, slot)
        need(meta["context_version"] == protocol["card"]["context_version"]
             and meta["context_bytes"] + meta["task_bytes"] <= protocol["context_max_bytes"],
             "current card context within budget")
        need("blind_action_match" not in (P.card_dir(root, pack, slot) / "ctx.md").read_text(encoding="utf-8"),
             "the card context never asks the viewer about the action")
        accept_card(pack, root, slot)
        accept_judgment(pack, root, slot)
    verdict, rc = P.score(pack, root)
    need(rc == 1 and verdict["verdict"] == "HOLD" and verdict["reasons"] == [f"scripted_observer:{slot}" for slot in protocol["panel"]["primary_slots"]],
         f"a scripted panel satisfies every rule but observer evidence and must hold on exactly that: {verdict['reasons']}")
    need(verdict["quorum"] == {"required": ["viewer-1", "viewer-2"], "present": ["viewer-1", "viewer-2"], "met": True},
         "both preregistered primaries are present")
    need(all(verdict["action_match"][slot]["match"] is True for slot in protocol["panel"]["primary_slots"]),
         "the orchestrator finds the fixture contract in the sealed accounts")
    need(verdict["cards"]["viewer-1"]["first_four_subtotal"] == 35 and verdict["cards"]["viewer-1"]["total"] == 44,
         "9,9,9,8,9 is 35/40 and 44/50")
    need(verdict["agreement"]["max_spread"] == 0 and not verdict["agreement"]["reserve_required"], "agreement of two equal cards")
    log(event="fixture_score", status="PASS", verdict="HOLD", reasons=verdict["reasons"], first_four=35, total=44, synthetic=True)
    exit_contract(work)
    driven = driven_fixture(work)
    viewer_pack_checks(work, [(pack, root), driven])
    stages_pass(work)
    entry_script(work)
    anchors_positive()
    calibration = work / "calibration"
    calibrated, code = P.calibrate(ROOT / "anchors" / "ANCHORS.json", calibration, ROOT)
    rows = C.read_json(calibration / "CANONICAL.json")["anchors"]
    states = {row["run_id"]: row["status"] for row in rows}
    need(states == calibrated["anchors"] and code == (0 if all(state == "MEASURED" for state in states.values()) else 1),
         f"calibrate exits 0 only when every anchor is measured: {states} rc {code}")
    need(all(("canonical" in row) == (row["status"] == "MEASURED") for row in rows),
         "canonical axes are written only for a measured anchor")
    need(all(row.get("legacy_landing_only", {}).get("status", "PARTIAL_OBSERVATIONS") == "PARTIAL_OBSERVATIONS"
             and "canonical" not in row.get("legacy_landing_only", {}) for row in rows),
         "observations kept from the retired rule are never canonical")
    log(event="calibrate", **{key: value for key, value in calibrated.items() if key != "anchors"}, anchors=states)
    panel = recorded_panel()
    log(event="positive", status="PASS", real_seals=panel["seals"] - panel["scripted"], real_cards=panel["cards"],
        recorded_scripted=panel["scripted"], anchors_measured=sum(state == "MEASURED" for state in states.values()))
    return 0


# ------------------------------------------------------------------ negative
def negative(work):
    protocol = C.load_protocol()
    fixture = make_fixture(work)
    pack, root = fixture["pack"], fixture["root"]
    viewer_pack_controls(pack, root, work)
    registry = C.read_json(ROOT / "anchors" / "ANCHORS.json")["anchors"]
    anchor, other = registry[0], registry[1]
    anchor_pack = ROOT / anchor["pack"]
    legacy_pack = ROOT / anchor["legacy_pack"]["pack"]
    anchor_movie, other_movie = ROOT / anchor["movie"], ROOT / other["movie"]
    anchor_declared = C.read_json(ROOT / anchor["declared"])

    # Wrong hash: the digest is the only selector. A newer or neighbouring file is never substituted.
    refused("movie_hash_mismatch", lambda: R.verify(anchor_pack, anchor_movie, other["movie_sha256"]), variant="other digest")
    refused("movie_hash_mismatch", lambda: R.verify(anchor_pack, other_movie, anchor["movie_sha256"]), variant="other movie")
    refused("movie_hash_missing", lambda: R.build(other_movie, "", anchor_declared, work / "nohash"), variant="no digest")
    refused("movie_hash_mismatch", lambda: R.build(other_movie, anchor["movie_sha256"], anchor_declared, work / "wrong"),
            variant="build with foreign digest")
    need(not (work / "wrong").exists() and not (work / "nohash").exists(), "a refused build leaves no pack behind")
    rc, data = cli("verify", "--pack", anchor_pack, "--sha256", other["movie_sha256"])
    need(rc == 1 and data["status"] == "REFUSED" and data["reason"] == "movie_hash_mismatch"
         and data["next_command"][:2] == ["python3", "-I"], "a CLI refusal exits 1 with reason and next command")
    log(event="negative_control", control="wrong_hash", observed="movie_hash_mismatch", cli_rc=rc, variants=5)

    # Stale PTS: same pictures, another timing record, checked against the pinned movie.
    shifted = work / "shifted-anchor.mp4"
    remux(anchor_movie, shifted, 0.5)
    stale_catalog, _ = C.decoded_catalog(shifted)
    pinned_catalog = C.read_json(anchor_pack / "catalog.json")
    need([f["rgb24_sha256"] for f in stale_catalog["frames"]] == [f["rgb24_sha256"] for f in pinned_catalog["frames"]],
         "the shifted remux must carry the same pictures")
    need(stale_catalog["frames"][0]["pts"] != pinned_catalog["frames"][0]["pts"], "the shifted remux must change the ticks")
    stale = work / "stale-anchor-pack"
    write_stale_pack(anchor_pack, stale_catalog, stale)
    refused("stale_pts", lambda: R.verify(stale, anchor_movie, anchor["movie_sha256"]), variant="shifted timing record")
    need(R.verify(stale, pixels=False)["status"] == "VERIFIED",
         "a frame-integrity check does not decode the movie; only the full check reads presentation times")
    shifted_fixture = work / "shifted-fixture.mp4"
    remux(fixture["movie"], shifted_fixture, 0.5)
    contacts = C.read_json(fixture["contacts"])
    contacts["video_sha256"] = C.sha_file(shifted_fixture)
    C.write_json(work / "shifted-contacts.json", contacts)
    rc, data = cli("declared", "--movie-sha", contacts["video_sha256"], "--contacts", work / "shifted-contacts.json",
                   "--out", work / "shifted-declared.json")
    need(rc == 0, f"declared refused the shifted fixture: {data}")
    built = work / "built-shifted-pack"
    R.build(shifted_fixture, contacts["video_sha256"], C.read_json(work / "shifted-declared.json"), built)
    constructed = work / "constructed-stale-pack"
    write_stale_pack(pack, C.read_json(built / "catalog.json"), constructed)
    strip = lambda manifest: [{k: v for k, v in s.items() if k != "frame_token"} for s in manifest["samples"]]  # noqa: E731
    runner_made, made = R.load_manifest(built)[0], R.load_manifest(constructed)[0]
    need(strip(runner_made) == strip(made) and runner_made["windows"] == made["windows"],
         "the constructed stale record must equal the runner's own build of the shifted movie")
    tampered = work / "tampered-time"
    shallow_copy(anchor_pack, tampered)
    manifest, _ = R.load_manifest(tampered)
    manifest["samples"][0]["time_s"] = "0.041667"
    C.write_json(tampered / "manifest.json", manifest)
    refused("stale_pts", lambda: R.verify(tampered, pixels=False), variant="time column")
    edited_plan = work / "edited-plan"
    shallow_copy(fixture["pack"], edited_plan)
    plan_manifest = R.load_manifest(edited_plan)[0]
    plan_manifest["declared"]["foot_plant"][0]["last_index"] = 12
    C.write_json(edited_plan / "manifest.json", plan_manifest)
    refused("manifest_rule_diverged", lambda: R.verify(edited_plan, pixels=False), variant="declared plan edited inside the manifest")
    dropped = work / "dropped-sample"
    shallow_copy(fixture["pack"], dropped)
    dropped_manifest, _ = R.load_manifest(dropped)
    dropped_manifest["samples"].pop()
    C.write_json(dropped / "manifest.json", dropped_manifest)
    refused("manifest_rule_diverged", lambda: R.verify(dropped, pixels=False), variant="a dropped sample")
    refused("replay_diverged", lambda: R.replay(dropped), variant="replay of an edited manifest")
    log(event="negative_control", control="stale_pts", observed="stale_pts", variants=2,
        pinned_first_pts=pinned_catalog["frames"][0]["pts"], stale_first_pts=stale_catalog["frames"][0]["pts"])

    # Disclosed brief: the first viewing must answer the sealed context, and the rubric waits for the seal.
    seal_all(pack, root)
    oneshot = P.blind_dir(root, pack, "viewer-1", 0) / "oneshot.synthetic.json"
    for slot in protocol["panel"]["primary_slots"]:
        directory = P.blind_dir(root, pack, slot, 0)
        clean = (directory / "ctx.md").read_text(encoding="utf-8")
        try:
            (directory / "ctx.md").write_text(f"{clean}\n{LEGACY_DISCLOSURE}\n")
            refused("disclosed_brief", lambda: P.seal(pack, root, slot, 0, oneshot), variant="legacy sentence")
            (directory / "ctx.md").write_text(f"{clean}\n{PARAPHRASE}\n")
            refused("modified_brief", lambda: P.seal(pack, root, slot, 0, oneshot), variant="paraphrase outside the term list")
        finally:
            (directory / "ctx.md").write_text(clean)
    intended = (ROOT / "anchors" / "intended_action.txt").read_text(encoding="utf-8").strip()
    hits, shared = P.leak_scan(f"{LEGACY_DISCLOSURE} {PARAPHRASE}", P.protocol_with_terms(), intended)
    need(hits and shared, "the legacy disclosure must trip the term scan and the brief overlap")
    long_fixture = build_fixture(work / "long", seconds=4.0)
    bind(long_fixture)
    long_pack, long_root = long_fixture["pack"], long_fixture["root"]
    need(segment_count(long_pack) == 2, "the 4 s fixture has two segments")
    refused("unsealed_blind", lambda: P.ensure_card_context(long_pack, long_root, "viewer-1"), variant="nothing sealed")
    directory = P.blind_dir(long_root, long_pack, "viewer-1", 0)
    P.seal(long_pack, long_root, "viewer-1", 0,
           fake_oneshot(directory, blind_response(long_pack, long_root, "viewer-1", 0), seat_of(long_root, long_pack, "viewer-1")))
    refused("unsealed_blind", lambda: P.ensure_card_context(long_pack, long_root, "viewer-1"), variant="one of two segments sealed")
    # The brief and its contract are bound before the first context of a pack exists.
    unbound = build_fixture(work / "unbound")
    P.register(unbound["pack"], unbound["root"], dict(zip(protocol["panel"]["primary_slots"], SYNTHETIC)))
    refused("brief_unbound", lambda: P.ensure_blind_context(unbound["pack"], unbound["root"], "viewer-1", 0),
            variant="no intended action bound before the first viewing")
    (unbound["root"] / "intended_action.txt").write_text(BRIEF_TEXT + "\n", encoding="utf-8")
    bad_contract = work / "bad-contract.json"
    C.write_json(bad_contract, {"schema": A.SCHEMA, "elements": [{"id": "x", "label": ""}]})
    try:
        P.brief_record(unbound["pack"], unbound["root"], unbound["root"] / "intended_action.txt", "control", bad_contract)
        raise Fault("a contract that does not compile must not be bound")
    except C.Harness:
        log(event="negative_control", control="contract_uncompilable", observed="HARNESS_ERROR", variant="unbalanced pattern")
    log(event="negative_control", control="disclosed_brief", observed=["disclosed_brief", "modified_brief", "unsealed_blind", "brief_unbound"])

    # Copied card: another viewer's card, its sealed account, or its content.
    first_dir = P.card_dir(root, pack, "viewer-1")
    accept_card(pack, root, "viewer-1")
    viewer_one = C.read_json(first_dir / "card.json")
    second_dir = P.card_dir(root, pack, "viewer-2")
    refused("copied_card", lambda: P.accept(pack, root, "viewer-2",
            fake_oneshot(work / "verbatim", dict(viewer_one), SYNTHETIC[1])), variant="other card byte for byte")
    stolen = card_response(pack, root, "viewer-2", (7, 7, 7, 7, 7))
    stolen["blind_sha256"] = C.read_json(first_dir / "accept.json")["blind_sha256"]
    refused("copied_card", lambda: P.accept(pack, root, "viewer-2", fake_oneshot(work / "stolen", stolen, SYNTHETIC[1])),
            variant="other viewer's sealed account")
    twin = card_response(pack, root, "viewer-2", (9, 9, 9, 8, 9))
    twin["scores"], twin["summary"] = copy.deepcopy(viewer_one["scores"]), viewer_one["summary"]
    P.accept(pack, root, "viewer-2", fake_oneshot(second_dir, twin, SYNTHETIC[1]))
    verdict, rc = P.score(pack, root)
    need(rc == 1 and "copied_card:viewer-2=viewer-1" in verdict["reasons"] and verdict["verdict"] == "HOLD",
         f"two viewers with one card content must hold: {verdict['reasons']}")
    log(event="negative_control", control="copied_card", observed=["copied_card", "copied_card", "HOLD by fingerprint"],
        variants=3)

    # Cards bound to another timing record, movie, release, or a frame they cannot cite.
    manifest = R.load_manifest(pack)[0]
    info = C.read_json(root / "panel" / pack.name / "viewers.json")["slots"]["viewer-2"]
    meta = {**C.read_json(second_dir / "ctx.json"), "pack": str(pack)}
    for mutate, reason in ((lambda c: c.update(catalog_sha256=OTHER_SHA), "stale_pts"),
                           (lambda c: c.update(manifest_sha256=OTHER_SHA), "card_binding_mismatch"),
                           (lambda c: c.update(brief_nonce="0" * 16), "stale_card_brief")):
        variant = card_response(pack, root, "viewer-2", (9, 9, 9, 8, 9))
        mutate(variant)
        refused(reason, lambda v=variant: P.parse_card(v, manifest, info, meta), control_group="card binding")
    variant = card_response(pack, root, "viewer-2", (9, 9, 9, 8, 9))
    variant["scores"]["animation_readability"]["evidence"][0]["frame_token"] = "0" * 16
    refused("evidence_mismatch", lambda: P.parse_card(variant, manifest, info, meta), control_group="card binding")
    refused("already_sealed", lambda: accept_card(pack, root, "viewer-1", (5, 5, 5, 5, 5)), control_group="card binding")
    rc, data = cli("score", "--pack", pack, "--root", root)
    need(rc == 1 and data["verdict"] == "HOLD", "the copied-card panel holds with exit 1")

    # The viewer no longer reports the action match. An independent judge does, and the orchestrator
    # accepts an element only on a quotation copied verbatim from the sealed, affirmative, and in place.
    refused("response_shape", lambda: P.parse_card(card_response(pack, root, "viewer-2", (9, 9, 9, 8, 9), claimed=True),
                                                   manifest, info, meta), control_group="action match",
            variant="viewer states its own blind_action_match")
    judged = make_fixture(work / "compared")
    seal_all(judged["pack"], judged["root"])
    for slot in protocol["panel"]["primary_slots"]:
        accept_card(judged["pack"], judged["root"], slot)
    for reason, options, variant in (
            ("quote_not_verbatim", {"quote": "A synthetic account of a colour test pattern"}, "a quotation that paraphrases the account"),
            ("quote_too_short", {"quote": "synthetic"}, "a quotation of five characters"),
            ("quote_field_invalid", {"field": "unclear"}, "a quotation taken from what the viewer could not make out"),
            ("quote_field_invalid", {"segment": 9}, "a quotation from a segment that was never sealed"),
            ("quote_field_invalid", {"segment": "0"}, "a segment named as text")):
        refused(reason, lambda o=options: accept_judgment(judged["pack"], judged["root"], "viewer-1", **o),
                control_group="action match", variant=variant)
    denial = make_fixture(work / "denial")
    custom = blind_response(denial["pack"], denial["root"], "viewer-1", 0)
    custom["account"] = "A synthetic account of a test pattern. The pattern does not move at all." + PADDING
    P.seal(denial["pack"], denial["root"], "viewer-1", 0,
           fake_oneshot(P.blind_dir(denial["root"], denial["pack"], "viewer-1", 0), custom, seat_of(denial["root"], denial["pack"], "viewer-1")))
    refused("quote_negated", lambda: accept_judgment(denial["pack"], denial["root"], "viewer-1", quote="The pattern does not move at all"),
            control_group="action match", variant="a quotation that denies the element")
    refused("unsealed_blind", lambda: accept_judgment(denial["pack"], denial["root"], "viewer-2"),
            control_group="action match", variant="judging an account that is not sealed")
    uncontracted = make_fixture(work / "nocontract", contract=None)
    seal_all(uncontracted["pack"], uncontracted["root"])
    refused("action_contract_unbound", lambda: P.ensure_match_context(uncontracted["pack"], uncontracted["root"], "viewer-1"),
            control_group="action match", variant="a pack whose brief binds no contract")
    # A judgment filed for another viewer's account: its token binds it to the account it judged.
    stolen = judgment_response(judged["pack"], judged["root"], "viewer-1")
    refused("response_binding_mismatch", lambda: P.judge(
        judged["pack"], judged["root"], "viewer-2",
        fake_oneshot(work / "stolen-judgment", stolen, "astra-read")), control_group="action match",
        variant="another viewer's judgment under this slot")
    # Judgments that name nothing are valid records, and they hold the pack.
    for slot in protocol["panel"]["primary_slots"]:
        accept_judgment(judged["pack"], judged["root"], slot, named=False, quote="")
    held(lambda: P.score(judged["pack"], judged["root"]), "blind_action_unconfirmed:viewer-1", "blind_action_unconfirmed:viewer-2",
         control="self_reported_action_match", variant="judgments that name nothing over passing cards")
    refused("already_sealed", lambda: accept_judgment(judged["pack"], judged["root"], "viewer-1", named=True),
            control_group="action match", variant="a second judgment of the same account")
    log(event="negative_control", control="self_reported_action_match", observed="blind_action_unconfirmed", variants=12)

    # Quorum: both preregistered primary seats, on different seats, under the rule in force.
    one = make_fixture(work / "one-card")
    seal_all(one["pack"], one["root"])
    accept_card(one["pack"], one["root"], "viewer-1", (10, 10, 10, 10, 10))
    held(lambda: P.score(one["pack"], one["root"]), "missing_card:viewer-2", "card_not_passing",
         control="single_primary", variant="one passing primary card")
    refused("panel_not_independent", lambda: P.register(one["pack"], one["root"], dict.fromkeys(protocol["panel"]["primary_slots"], SYNTHETIC[0])),
            control_group="quorum", variant="two primaries on one seat")
    refused("panel_not_independent", lambda: P.register(one["pack"], one["root"],
            {"viewer-2": protocol["seats"]["viewer-1"]["seat"]}),
            control_group="quorum", variant="both preregistered on the seat of viewer-1")
    roster_root = work / "roster"
    P.register(one["pack"], roster_root)
    roster_path = P.panel_root(roster_root, one["pack"]) / "viewers.json"
    for seat, reason in ((RETIRED_VIEWERS["viewer-2"]["seat"], "panel_seat_not_preregistered"),
                         (protocol["seats"]["reserve"]["seat"], "primary_writer_lineage")):
        refused(reason, lambda: P.register(one["pack"], roster_root, {"viewer-2": seat}), control_group="viewer roster")
        out = [work / f"invalid-roster.{kind}.jsonl" for kind in ("blind", "card", "match")]
        with edited(roster_path, lambda entry: entry["slots"]["viewer-2"].update(seat=seat)):
            rc, data = cli("jobs", "--root", roster_root, "--out-blind", out[0], "--out-card", out[1], "--out-match", out[2])
            need(rc == 1 and data["reason"] == reason and all(data.get(key) for key in ("retry_when", "next_command"))
                 and not any(path.exists() for path in out), f"a roster with {seat} must refuse before emitting jobs")
        log(event="viewer_roster_refused", seat=seat, reason=reason, cli_rc=rc)
    rc, data = cli("register", "--pack", one["pack"], "--root", one["root"], "--seat", "viewer-2=astra-read")
    need(rc == 2 and data is None, "the command line has no option that chooses a seat")
    refused("pack_rule_superseded", lambda: P.register(legacy_pack, ROOT), control_group="quorum",
            variant="register a pack built under the retired rule")
    held(lambda: P.score(legacy_pack, ROOT), "contact_window_landing_only", control="legacy_pack",
         variant="pack whose contact windows cover only the landings")
    # calibrate reports no canonical axis without both primaries.
    registry_one = {"anchors": [{"run_id": "run-one", "movie_sha256": one["sha"], "legacy_scores_cited": anchor["legacy_scores_cited"],
                                 "legacy_scores_source": anchor["legacy_scores_source"]}]}
    C.write_json(work / "registry-one.json", registry_one)
    result, rc = P.calibrate(work / "registry-one.json", work / "cal-out", one["root"])
    row = C.read_json(work / "cal-out" / "CANONICAL.json")["anchors"][0]
    need(rc == 1 and result["reason"] == "calibration_incomplete" and row["status"] == "AUSENTE" and "canonical" not in row
         and row["partial"]["viewer-1"]["card"], f"one primary card leaves the anchor AUSENTE without canonical axes: {row.get('reason')}")
    log(event="negative_control", control="single_primary", observed=["missing_card:viewer-2", "HOLD", "calibration_incomplete", "AUSENTE"],
        variants=4)

    # Binding: an accepted card is re-bound to the complete sealed account whenever it is consumed.
    bound = make_fixture(work / "bound", seconds=4.0)
    seal_all(bound["pack"], bound["root"])
    for slot in protocol["panel"]["primary_slots"]:
        accept_card(bound["pack"], bound["root"], slot, (10, 10, 10, 10, 10))
        accept_judgment(bound["pack"], bound["root"], slot)
    verdict, rc = P.score(bound["pack"], bound["root"])
    need(rc == 1 and verdict["reasons"] == [f"scripted_observer:{slot}" for slot in protocol["panel"]["primary_slots"]],
         f"before tampering the panel holds on observer evidence alone: {verdict['reasons']}")
    seal_file = P.blind_dir(bound["root"], bound["pack"], "viewer-1", 1) / "seal.json"
    with removed(seal_file):
        held(lambda: P.score(bound["pack"], bound["root"]), "card_blind_incomplete", "match_blind_incomplete",
             "missing_card:viewer-1", control="card_binding_stale", variant="a seal removed after the card was accepted")
    with rewritten(seal_file.with_name("response.json"), C.json_bytes({**C.read_json(seal_file.with_name("response.json")), "account": "edited"})):
        held(lambda: P.score(bound["pack"], bound["root"]), "seal_invalid:1:seal_response_changed", control="card_binding_stale",
             variant="sealed response edited")
    card_file = P.card_dir(bound["root"], bound["pack"], "viewer-1") / "card.json"
    with rewritten(card_file, C.json_bytes({**C.read_json(card_file), "summary": "edited after acceptance"})):
        held(lambda: P.score(bound["pack"], bound["root"]), "card_invalid:card_record_mismatch", "missing_card:viewer-1", control="card_binding_stale",
             variant="accepted card edited")
    card_ctx = P.card_dir(bound["root"], bound["pack"], "viewer-1") / "ctx.md"
    with rewritten(card_ctx, card_ctx.read_bytes() + b"\nIntended action: it was all a dream.\n"):
        held(lambda: P.score(bound["pack"], bound["root"]), "card_invalid:modified_card_context", "missing_card:viewer-1", control="card_binding_stale",
             variant="card context edited after acceptance")
    judgment_file = P.match_dir(bound["root"], bound["pack"], "viewer-1") / "judgment.json"
    with rewritten(judgment_file, C.json_bytes({**C.read_json(judgment_file), "order_ok": False})):
        held(lambda: P.score(bound["pack"], bound["root"]), "match_invalid:match_record_mismatch", control="card_binding_stale",
             variant="accepted judgment edited")
    verdict, rc = P.score(bound["pack"], bound["root"])
    need(rc == 1 and verdict["reasons"] == [f"scripted_observer:{slot}" for slot in protocol["panel"]["primary_slots"]],
         f"with every file back in place the panel reads as before: {verdict['reasons']}")
    log(event="negative_control", control="card_binding_stale", observed=["card_blind_incomplete", "seal_response_changed",
                                                                         "card_record_mismatch", "modified_card_context",
                                                                         "match_record_mismatch"], variants=5)

    # Observer receipts: a response is evidence only when the swarm records close around it.
    chain = swarm_chain(work, protocol, "viewer-1")
    sealed = P.seal(chain["pack"], chain["root"], "viewer-1", 0, chain["oneshot_path"], ledger=chain["ledger"])
    need(sealed["observer_kind"] == "swarm" and sealed["attestation"]["kind"] == "swarm"
         and sealed["attestation"]["checks"] == list(X.CHECKS),
         "a complete chain with a central ledger row attests as swarm evidence")
    log(event="receipt_chain", status="ACCEPTED", checks=sealed["attestation"]["checks"], synthetic=True)
    empty = work / "ledger-empty.jsonl"
    empty.write_text("")
    refused("receipt_central_ledger", lambda: attest(chain, protocol, ledger=empty), control_group="forged_receipt",
            variant="a producer can write every file of the wave; the central ledger holds no such flight")
    other_ledger = work / "ledger-other.jsonl"
    other_ledger.write_text(json.dumps({**chain["row"], "result_sha256": OTHER_SHA}, sort_keys=True) + "\n")
    refused("receipt_central_ledger", lambda: attest(chain, protocol, ledger=other_ledger), control_group="forged_receipt",
            variant="ledger row of another result")
    wave = chain["wave"]
    other_job = P.blind_dir(chain["root"], chain["pack"], "viewer-2", 0)
    # A producer edits what the CLI printed: the summary, or the result it carries.
    printed = (
        ("receipt_location", lambda: attest(chain, protocol, oneshot_path=forged(chain, "no-receipt", lambda o: o.update(receipt_path=None))),
         "summary without a receipt"),
        ("receipt_location", lambda: attest(chain, protocol, job=other_job), "a receipt that belongs to another job"),
        ("receipt_result", lambda: attest(chain, protocol, oneshot_path=forged(chain, "edited-result", lambda o: o.update(result=o["result"] + " "))),
         "printed result edited"),
    )
    for reason, action, variant in printed:
        refused(reason, action, control_group="forged_receipt", variant=variant)
    # A producer edits the files of the wave: each link is checked against the others.
    files = (
        ("receipt_identity", lambda: edited(chain["receipt_path"], lambda r: r.update(seat=protocol["seats"]["viewer-2"]["seat"])), "receipt of another seat"),
        ("receipt_identity", lambda: edited(chain["receipt_path"], lambda r: r.update(outcome="failed")), "receipt of a failed flight"),
        ("receipt_registry", lambda: edited(chain["receipt_path"], lambda r: r.update(model=protocol["seats"]["viewer-2"]["model"])), "model the registry does not give this seat"),
        ("receipt_registry", lambda: edited(chain["receipt_path"], lambda r: r.update(adapter=protocol["seats"]["judge"]["adapter"])), "adapter the registry does not give this seat"),
        ("receipt_task", lambda: rewritten(wave / "oneshot-inputs" / "task.md", b"another task\n"), "task the context never held"),
        ("receipt_pack", lambda: rewritten(wave / "pkg_gemini.md", b"edited pack"), "prompt pack edited"),
        ("receipt_layer", lambda: edited(wave / "pkg_gemini.md.manifest.json", lambda m: m.update(layers=[{"path": m["layers"][0]["path"], "sha256": OTHER_SHA}])),
         "pack layer is not the sealed context"),
        ("receipt_raw_slot", lambda: removed(wave / "slots" / "slot_001.json"), "raw adapter record missing"),
        ("receipt_wave_ledger", lambda: rewritten(wave / "receipts.jsonl", b"{}\n"), "wave ledger without the flight"),
        ("receipt_run_state", lambda: edited(wave / "run.state.json", lambda state: state.update(state="running")), "run state of an unfinished wave"),
    )
    for reason, action, variant in files:
        with action():
            refused(reason, lambda: attest(chain, protocol), control_group="forged_receipt", variant=variant)
    verdict, rc = P.score(chain["pack"], chain["root"], ledger=chain["ledger"])
    need(rc == 1 and not any(reason.startswith(("seal_invalid", "card_invalid")) for reason in verdict["reasons"]),
         f"the chain is whole again after the controls: {verdict['reasons']}")
    with rewritten(chain["ledger"], (json.dumps({**chain["row"], "pack_sha256": OTHER_SHA}, sort_keys=True) + "\n").encode()):
        held(lambda: P.score(chain["pack"], chain["root"], ledger=chain["ledger"]), "seal_invalid:0:receipt_central_ledger",
             control="forged_receipt", variant="ledger row changed after the seal was accepted")
    refused("receipt_central_ledger", lambda: P.seal(chain["pack"], chain["root"], "viewer-1", 0, chain["oneshot_path"], ledger=empty),
            control_group="forged_receipt", variant="sealing a response whose flight is in no ledger")
    log(event="negative_control", control="forged_receipt", observed="receipt_central_ledger", variants=len(printed) + len(files) + 5)

    # A pack file linked from outside is refused, and restoring it leaves the outside inode alone.
    linked = make_fixture(work / "linked")
    frame = next(iter(sorted((linked["pack"] / "frames").iterdir())))
    outside = work / "outside-frame.png"
    os.link(frame, outside)
    outside.chmod(0o644)
    with outside.open("ab") as stream:
        stream.write(b"appended through the link")
    refused("pack_file_linked", lambda: R.verify(linked["pack"], pixels=False), control_group="linked_restore",
            variant="a frame reachable from outside the pack")
    restored = R.restore(linked["pack"])
    need(restored["status"] == "RESTORED" and restored["drifted"] == [f"frames/{frame.name}"] and restored["links_after"] == [1]
         and outside.read_bytes().endswith(b"appended through the link") and stat.S_IMODE(outside.stat().st_mode) == 0o644,
         f"restore replaces the entry: the pack is rebuilt and the outside link keeps what it had: {restored}")
    need(R.verify(linked["pack"])["status"] == "VERIFIED", "the restored pack verifies with pixels")
    log(event="negative_control", control="linked_restore", observed=["pack_file_linked", "RESTORED by entry swap"])

    # Stage exits: a failing stage is the exit of the documented command.
    stages_fail(work)
    entry_script(work, failing=True)

    # Containment: a scope without one lane limit is refused by the kernel readback.
    adjustment = max(0, 15 - os.getpriority(os.PRIO_PROCESS, 0))
    inner = [sys.executable, "-I", "-B", str(ROOT / "rp_review.py"), "containment", "--require"]
    partial = subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
                              "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0", "--", "/usr/bin/nice", "-n", str(adjustment),
                              "/usr/bin/taskset", "-c", "0-15", *inner], env=C.ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lines = partial.stdout.decode().strip().splitlines()
    data = json.loads(lines[-1]) if lines else {}
    if not (partial.returncode == 1 and data.get("reason") == "not_contained") \
            and b"Failed to connect to bus" in partial.stderr:
        # Same bus incident as in containment_tests: no partial scope can be launched here.
        # Apply the readback comparison to the real ancestor cgroup instead, whose kernel
        # limits are unlimited; it must be judged not contained for memory_high.
        from pathlib import Path as _Path
        ancestor = _Path("/sys/fs/cgroup") / _Path(H.own_cgroup()).parent
        seen = {"memory_high": H._limit(ancestor / "memory.high"),
                "memory_max": H._limit(ancestor / "memory.max"),
                "memory_swap_max": H._limit(ancestor / "memory.swap.max"),
                "cpus": sorted(os.sched_getaffinity(0)),
                "niceness": os.getpriority(os.PRIO_PROCESS, 0)}
        problems = [name for name, value in H.TARGET.items() if seen[name] != value]
        data = {"reason": "not_contained", "problems": problems, "seen": seen,
                "source": "ancestor_cgroup_bus_unavailable"}
        need("memory_high" in problems, f"the unlimited ancestor cgroup must fail on memory_high: {data}")
        log(event="negative_control", control="not_contained", observed="not_contained",
            problems=problems, source=data["source"])
    else:
        need(partial.returncode == 1 and data.get("reason") == "not_contained" and "memory_high" in data.get("problems", []),
             f"a scope without MemoryHigh must be refused: rc {partial.returncode} {data}")
        log(event="negative_control", control="not_contained", observed="not_contained", problems=data["problems"])

    # Depth guard: this lane is a swarm worker, and a worker may not launch observers.
    saved = {name: os.environ.get(name) for name in ("SWARM_DEPTH", "NEWTON_DEPTH", "NEWTON_PROFUNDIDAD")}
    os.environ.update({"SWARM_DEPTH": "1", "NEWTON_DEPTH": "0", "NEWTON_PROFUNDIDAD": "0"})
    try:
        current_root, current_pack = chain["root"], chain["pack"]
        before = sorted(current_root.rglob("oneshot.a*"))
        for slot in P.primaries(protocol):
            refused("recursion_obrero_vetada", lambda: P.observe(
                {"kind": "blind", "pack": str(current_pack), "slot": slot, "segment": 0}, current_root),
                control_group="depth guard", seat=protocol["seats"][slot]["seat"])
        need(sorted(current_root.rglob("oneshot.a*")) == before,
             "a worker-depth launch must spawn nothing")
        entry_rc, entry_lines = run_entry(stub_lane(work, stub_plan()))
        need(entry_rc == 5 and any(line.get("reason") == "recursion_obrero_vetada" for line in entry_lines),
             f"the documented command itself refuses at worker depth: rc {entry_rc}")
    finally:
        for name, value in saved.items():
            os.environ.pop(name, None) if value is None else os.environ.update({name: value})
    archived_refusals = [entry["seat"] for entry in RETIRED_VIEWERS.values()]
    for seat in archived_refusals:
        refusal = C.read_json(ROOT / "evidence" / f"observer_refusal_{seat}.json")
        need(refusal["rc"] == 5 and refusal["reason"] == "recursion_obrero_vetada" and refusal["outcome"] == "refused",
             f"the recorded {seat} launch refusal is the swarm depth guard")
    log(event="negative_control", control="recursion_obrero_vetada", observed="recursion_obrero_vetada",
        recorded_refusals=archived_refusals, entry_script_exit=entry_rc)
    log(event="negative_observed", status="ALL_REFUSED",
        controls=["wrong_hash", "stale_pts", "disclosed_brief", "copied_card", "recursion_obrero_vetada",
                  "brief_unbound", "action_contract_unbound", "self_reported_action_match", "single_primary", "legacy_pack",
                  "card_binding_stale",
                  "forged_receipt", "linked_restore", "stage_exit_propagated", "not_contained"])
    return 1


def forged(chain, name, change):
    """A copy of the chain's observer output with one field changed."""
    path = chain["oneshot_path"].with_name(f"oneshot.{name}.json")
    data = C.read_json(chain["oneshot_path"])
    change(data)
    path.write_text(json.dumps(data, sort_keys=True) + "\n")
    return path


def harness_contract():
    rc, data = cli("no-such-verb")
    need(rc == 2 and data is None, "an unknown verb is a harness error")
    rc, data = cli("verify", "--pack", "/nonexistent/pack")
    need(rc == 1 and data["reason"] == "pack_missing", "a missing pack is a refusal")
    log(event="cli_contract", refusal_rc=1, harness_rc=2)


def main(mode, viewing_only=False):
    work = Path(os.environ.get("RP_CHECK_WORK") or tempfile.mkdtemp(prefix=".check-tmp.", dir=ROOT))
    work.mkdir(parents=True, exist_ok=True)
    try:
        harness_contract()
        viewing_checks(work, mode)
        if viewing_only:
            log(event="viewing_positive" if mode == "positive" else "viewing_negative_observed",
                status="PASS" if mode == "positive" else "ALL_REFUSED")
            return 0 if mode == "positive" else 1
        try:
            log(event="admission", **H.admission())
        except H.Unreadable as exc:
            log(event="admission", status="UNREADABLE", error=str(exc))
        return positive(work) if mode == "positive" else negative(work)
    finally:
        if not os.environ.get("RP_CHECK_WORK"):
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) >= 2 else ""
    args = sys.argv[2:]
    if mode not in ("positive", "negative") or args not in ([], ["--viewing-only"]):
        print(json.dumps({"status": "HARNESS_ERROR", "error": "select positive or negative"}))
        sys.exit(2)
    try:
        code = main(mode, viewing_only=bool(args))
    except (C.Refused, C.Harness) as exc:
        log(event="check_failed", mode=mode, error=getattr(exc, "reason", str(exc)))
        code = 2
    except Fault as exc:
        log(event="check_failed", mode=mode, error=str(exc))
        code = 2
    except Exception as exc:  # any other fault is a harness error, never a pass or a refusal
        log(event="check_harness_error", mode=mode, error=f"{type(exc).__name__}: {exc}")
        code = 2
    sys.exit(code)
