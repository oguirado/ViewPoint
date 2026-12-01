# SPDX-License-Identifier: AGPL-3.0-only
"""Run and independently reopen a fixture-only review of finalized local media."""

import argparse
from hashlib import file_digest, sha256
from importlib import import_module
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import zlib

import numpy as np

from review.inputs.adapter import FACTS_FILE
from review.media import sample as local_media
from review.media import validate
from review.pose_residuals.geometry import Refused as FixtureRefused, require_fixture
from review.recorded_gate import binding as recorded_gate
from source import media as bounded
from source.proc import ChildError, ResourceLimitError
from video_rea.expose import wire

# The SDK is a sibling component in the checkout, including when run via rea.
STATUS_RC = import_module("components.vision-sdk.viewpoint_vision.wire.outcomes").STATUS_RC
try:
    media_gate = import_module("review.media_gate.boundary")
except ModuleNotFoundError as error:
    if error.name not in {"review.media_gate", "review.media_gate.boundary"}:
        raise
    # The independently dispatched boundary is absent in the pinned unit tree.
    media_gate = None

RESULT_SCHEMA = "rea.review.result.v0"
BINDER = "review.recorded_gate.binding"
KINDS = validate.PROJECTED_KINDS | {"plate_free"}


class Parked(Exception):
    def __init__(self, seat, level="quick"):
        self.refusals = [local_media.refuse_live(seat, level)]
        super().__init__(self.refusals[0]["literal"])


def _invalid(code, reason):
    raise validate.ContractRefused(code, reason)


def _local_path(text, seat):
    if local_media.REMOTE.match(text):
        raise Parked(seat)
    path = Path(text).expanduser().resolve()
    if path == Path("/dev") or Path("/dev") in path.parents:
        raise Parked(seat)
    return path


def _paths(args):
    paths = {}
    for key in ("media", "questions", "facts", "view"):
        value = getattr(args, key)
        paths[key] = _local_path(os.fspath(value), key) if value is not None else None
    recorded = {}
    if args.witness is not None:
        recorded["witness"] = str(_local_path(os.fspath(args.witness), "witness"))
    if args.recording is not None:
        if local_media.REMOTE.match(args.recording["producer"]):
            raise Parked("recording")
        recorded["recording"] = args.recording
    if args.fixture:
        recorded["fixture"] = True
    if args.calibrated is not None:
        recorded["calibrated"] = args.calibrated
    if recorded:
        paths["recorded"] = recorded
    return paths


def _regular(path):
    if path.is_symlink() or not path.is_file():
        _invalid("input_unreadable", f"{path} must be a regular file")
    return path


def _read_json_bytes(path):
    with _regular(path).open("rb") as stream:
        return stream.read(wire.MAX_LINE_BYTES + 1)


def _file_sha256(path):
    with _regular(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _questions(raw):
    loader = media_gate.load_questions if media_gate else validate.load_questions
    return loader(raw)


def _check_result(document, questions):
    checker = media_gate.check_result if media_gate else validate.check_result
    return checker(document, questions)


def _shot_path(media, facts):
    # A numbered lane may be the lane root or its recorded .runtime/beauty.
    media_root = media if media.is_dir() else media.parent
    roots = [media_root]
    if media_root.parent.name == ".runtime":
        roots.append(media_root.parent.parent)
    if facts is not None:
        roots.append(facts.parent if facts.name == FACTS_FILE else facts)
    for root in roots:
        path = root / recorded_gate.SHOTS_FILE
        if path.exists() or path.is_symlink():
            return path
    _invalid("shots_absent", f"no {recorded_gate.SHOTS_FILE} for {media}")


def _span(value):
    return (isinstance(value, list) and len(value) == 2
            and all(type(n) is int for n in value) and 1 <= value[0] <= value[1])


def _shot_selection(questions, media, facts):
    path = _shot_path(media, facts)
    raw = _read_json_bytes(path)
    document = wire.loads(raw)
    if not isinstance(document, dict) or not isinstance(document.get("shots"), list):
        _invalid("shots_invalid", f"{path} must contain a shots array")
    spans = {}
    for row in document["shots"]:
        if not isinstance(row, dict):
            _invalid("shots_invalid", f"{path} has a shot that is not an object")
        name, bounds = row.get("id", row.get("name")), row.get("frames", row.get("frame_range_inclusive"))
        if (not isinstance(name, str) or not name or name in spans or not _span(bounds)
                or ("id" in row and "name" in row and row["id"] != row["name"])
                or ("frames" in row and "frame_range_inclusive" in row
                    and row["frames"] != row["frame_range_inclusive"])):
            _invalid("shots_invalid", f"{path} has an invalid or duplicate shot {name!r}")
        if "frame_count" in document:
            count = document["frame_count"]
            if type(count) is not int or bounds[1] > count:
                _invalid("shots_invalid", f"{path} shot {name!r} leaves frame_count")
        spans[name] = bounds

    selections, numbers = {}, set()
    for question in questions["questions"]:
        identifier = question["id"]
        first, last = question["frames"]
        requested = []
        for name in question["shots"]:
            if name not in spans:
                _invalid("shot_absent", f"{identifier!r} names unknown shot {name!r}")
            left, right = spans[name]
            if right < first or left > last:
                _invalid("shot_range", f"{identifier!r} selects no frames in shot {name!r}")
            requested.append((left, right))
        covered = first
        for left, right in sorted(requested):
            if left > covered:
                break
            covered = max(covered, right + 1)
        if covered <= last:
            _invalid("shot_range", f"{identifier!r} frame {covered} is outside its named shots")
        if last - first + 1 > bounded.MAX_FRAMES:
            _invalid("frames_limit", f"{identifier!r} exceeds the media frame limit")
        selections[identifier] = range(first, last + 1)
        numbers.update(selections[identifier])
        if len(numbers) > bounded.MAX_FRAMES:
            _invalid("frames_limit", "the requested frame union exceeds the media frame limit")
    return {"path": str(path), "sha256": sha256(raw).hexdigest()}, selections, tuple(sorted(numbers))


def _extent(raster):
    width, height, crop = raster
    if crop is not None:
        x0, y0, x1, y1 = crop
        return x1 - x0, y1 - y0
    return width, height


def _media_info(path, numbers):
    provider = media_gate or local_media
    return provider.media_info(path, numbers)


def _frames(path, numbers, rasters):
    provider = media_gate or local_media
    extents = {number: _extent(rasters[number]) for number in numbers}
    if sum(width * height * 3 for width, height in extents.values()) > bounded.MAX_DECODED:
        _invalid("decoded_bytes_limit", "the selected RGB rasters exceed the media byte limit")
    sampled = provider.sample(path, numbers)
    if tuple(number for number, _ in sampled) != numbers:
        _invalid("decode_order", "decoded frame numbers differ from the ordered request")
    frames = {}
    for number, pixels in sampled:
        width, height = extents[number]
        if type(pixels) is not bytes or len(pixels) != width * height * 3:
            _invalid("decode_extent", f"frame {number} is not packed {width}x{height} RGB")
        frames[number] = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, 3)
    return frames


def _inputs(paths, rasters):
    recorded = paths.get("recorded", {})
    if paths["facts"] is None and paths["view"] is None:
        if recorded:
            _invalid("view_module_missing", "recorded input options need the witnessed --view reader")
        return None, None
    if paths["view"] is None:
        _invalid("view_module_missing", "recorded facts need the witnessed --view reader")
    return recorded_gate.load_inputs(paths["facts"], paths["view"], rasters, **recorded)


def _params(question):
    params = dict(question.get("params", {}))
    try:
        require_fixture(params)
    except FixtureRefused:
        raise Parked(question["kind"]) from None
    return dict(params, id=question["id"], origin="fixture")


def _evaluate(question, frames, facts, view, params):
    kind = question["kind"]
    if kind not in KINDS:
        _invalid("kind_missing", f"no quick oracle for {kind!r}")
    module_name = f"review.kinds.{kind}"
    try:
        evaluator = getattr(import_module(module_name), "evaluate", None)
    except ImportError as error:
        _invalid("kind_missing", f"{module_name}: {error}")
    if not callable(evaluator):
        _invalid("kind_missing", f"{module_name}.evaluate is unavailable")
    try:
        return evaluator(frames, facts, view, params)
    except (OSError, ValueError, RecursionError, Parked):
        raise
    except Exception as error:
        raise validate.ContractRefused(
            "oracle_error", f"{kind} for {question['id']!r}: {type(error).__name__}: {error}"
        ) from error


def _png(pixels):
    height, width, _ = pixels.shape

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    scanlines = b"".join(b"\0" + row.tobytes() for row in pixels)
    return (local_media.PNG_SIGNATURE + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))


def _crop_bytes(frames, evidence):
    x0, y0, x1, y1 = evidence["bbox"]
    return _png(frames[evidence["frame"]][y0:y1, x0:x1])


def _evidence_root(out):
    return out.with_name(out.name + ".evidence")


def _image_name(identifier, index):
    return f"{identifier}-{index}.png"


def _evidence(document, out, selections, rasters, *, assign=False):
    """Check crop-local positions and derive the only permitted artifact paths."""
    root = _evidence_root(out)
    for result in document["results"]:
        identifier = result["id"]
        for index, row in enumerate(result["evidence"], 1):
            number = row["frame"]
            if number not in selections[identifier]:
                _invalid("evidence_frame", f"{identifier!r} evidence frame {number} was not sampled")
            width, height = _extent(rasters[number])
            x0, y0, x1, y1 = row["bbox"]
            if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                _invalid("evidence_bbox", f"{identifier!r} box {row['bbox']} leaves the {width}x{height} raster")
            path = root / _image_name(identifier, index)
            relative = path.relative_to(out.parent).as_posix()
            if assign:
                row["image"] = relative
            elif row["image"] != relative:
                _invalid("evidence_path", f"{identifier!r} evidence must reference {relative}")
            yield path, row


def _source_paths(paths):
    return {key: str(value) if isinstance(value, Path) else value for key, value in paths.items()}


def _input_pins(facts, view, view_path):
    pins = {}
    for source in (facts, view):
        for path, digest in getattr(source, "pins", {}).items():
            if path in pins and pins[path] != digest:
                _invalid("pin_disagreement", f"facts and view disagree on {path}")
            pins[path] = digest
    if view_path is not None and str(view_path) not in pins:
        _invalid("view_unpinned", f"recorded gate did not pin {view_path}")
    return pins


def _body_hash(document):
    return wire.digest({key: value for key, value in document.items() if key != "receipt"})


def _assert_same(field, actual, expected):
    if actual != expected:
        _invalid("stale_receipt", f"{field} differs from its reopened pin")


def verify_receipt(out, *, media, questions, facts=None, view=None, witness=None,
                   recording=None, fixture=False, calibrated=None):
    """Reopen an already published result against the caller's original local sources."""
    paths = _paths(argparse.Namespace(media=media, questions=questions, facts=facts, view=view,
                                     witness=witness, recording=recording, fixture=fixture,
                                     calibrated=calibrated))
    return _verify(Path(out).expanduser().absolute(), paths)


def _verify(out, paths, *, staged_result=None):
    document = wire.loads(_read_json_bytes(staged_result or out))
    if not isinstance(document, dict) or document.get("level") != "quick":
        _invalid("result_invalid", "receipt reopen requires a quick review result")
    raw_questions = _read_json_bytes(paths["questions"])
    questions = _questions(raw_questions)
    for question in questions["questions"]:
        _params(question)
    _check_result(document, questions)
    receipt = document.get("receipt")
    if receipt is None:
        _invalid("receipt_absent", "review result has no receipt")
    _assert_same("sha256_of_this_file_without_receipt", receipt["sha256_of_this_file_without_receipt"],
                 _body_hash(document))
    inputs = document["inputs"]
    _assert_same("questions_sha256", inputs["questions_sha256"], validate.questions_digest(raw_questions))
    shot_pin, selections, numbers = _shot_selection(questions, paths["media"], paths["facts"])
    _assert_same("inputs.frames", inputs["frames"], [numbers[0], numbers[-1], 1])
    media_digest, rasters = _media_info(paths["media"], numbers)
    _assert_same("media_sha256", inputs["media_sha256"], media_digest)

    root = _evidence_root(out)
    journal_path = Path(receipt["journal"])
    if (root.is_symlink() or journal_path.parent != Path(root.name)
            or not journal_path.name.startswith("journal-") or journal_path.suffix != ".json"):
        _invalid("journal_path", "receipt journal must be inside its evidence directory")
    journal = wire.loads(_read_json_bytes(out.parent / journal_path))
    if not isinstance(journal, dict) or set(journal) != {"sources", "shots", "frames", "facts_pins", "crops"}:
        _invalid("journal_invalid", "journal is missing source, shot, frame, fact or crop evidence")
    _assert_same("journal digest", journal_path.name, f"journal-{wire.digest(journal)}.json")
    _assert_same("source paths", journal["sources"], _source_paths(paths))
    _assert_same("shots", journal["shots"], shot_pin)
    _assert_same("journal frames", journal["frames"], list(numbers))
    pins = journal["facts_pins"]
    if not isinstance(pins, dict) or not isinstance(journal["crops"], dict):
        _invalid("journal_invalid", "fact and crop pins must be mappings")
    _assert_same("facts_sha256", inputs["facts_sha256"], wire.digest(pins) if pins else None)
    if paths["view"] is not None and str(paths["view"]) not in pins:
        _invalid("view_unpinned", f"receipt did not pin {paths['view']}")
    for path, expected in pins.items():
        _assert_same(f"facts pin {path}", _file_sha256(Path(path)), expected)
    # Evaluators can read extra facts or mattes after admission. The journal must
    # include every freshly admitted pin as well as those additional readbacks.
    facts, view = _inputs(paths, rasters)
    for path, digest in _input_pins(facts, view, paths["view"]).items():
        _assert_same(f"recorded gate pin {path}", pins.get(path), digest)
    evidence = list(_evidence(document, out, selections, rasters))
    crops = {row["image"]: _file_sha256(path) for path, row in evidence}
    _assert_same("crop hashes", journal["crops"], crops)
    selected = tuple(sorted({row["frame"] for _, row in evidence}))
    frames = _frames(paths["media"], selected, rasters)
    for _, row in evidence:
        expected = sha256(_crop_bytes(frames, row)).hexdigest()
        _assert_same(f"crop pixels {row['image']}", crops[row["image"]], expected)
    return document


def _write(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _publish(out, document, paths, shot_pin, pins, selections, rasters, frames):
    root = _evidence_root(out)
    root.mkdir(mode=0o700)
    published = False
    try:
        crops = {}
        for path, row in _evidence(document, out, selections, rasters, assign=True):
            data = _crop_bytes(frames, row)
            _write(path, data)
            crops[row["image"]] = sha256(data).hexdigest()
        numbers = list(frames)
        frames.clear()
        journal = {"sources": _source_paths(paths), "shots": shot_pin, "frames": numbers,
                   "facts_pins": pins, "crops": crops}
        journal_path = root / f"journal-{wire.digest(journal)}.json"
        _write(journal_path, wire.encode(journal))

        document["receipt"] = {
            "sha256_of_this_file_without_receipt": _body_hash(document),
            "journal": journal_path.relative_to(out.parent).as_posix(),
        }
        staged = root / ".result"
        _write(staged, wire.encode(document))
        checked = _verify(out, paths, staged_result=staged)
        _sync_dir(root)
        os.link(staged, out)
        published = True
        staged.unlink()
        _sync_dir(root)
        _sync_dir(out.parent)
        return checked
    finally:
        if not published:
            shutil.rmtree(root)


def _run(args):
    if args.level != "quick":
        raise Parked("full", args.level)
    paths = _paths(args)
    out = Path(args.out).expanduser().absolute()
    if out.exists() or out.is_symlink():
        _verify(out, paths)
        _invalid("output_exists", f"{out} already has a verified result")
    raw_questions = _read_json_bytes(paths["questions"])
    questions = _questions(raw_questions)
    params = {q["id"]: _params(q) for q in questions["questions"]}
    shot_pin, selections, numbers = _shot_selection(questions, paths["media"], paths["facts"])
    media_digest, rasters = _media_info(paths["media"], numbers)
    facts, view = _inputs(paths, rasters)
    frames = _frames(paths["media"], numbers, rasters)
    rows = []
    for question in questions["questions"]:
        identifier = question["id"]
        selected = ((number, frames[number]) for number in selections[identifier])
        rows.append(_evaluate(question, tuple(selected), facts, view, params[identifier]))
    pins = _input_pins(facts, view, paths["view"])
    document = {
        "schema": RESULT_SCHEMA, "level": "quick",
        "verdict": validate.aggregate(row["verdict"] for row in rows),
        "inputs": {
            "media_sha256": media_digest, "facts_sha256": wire.digest(pins) if pins else None,
            "questions_sha256": validate.questions_digest(raw_questions),
            "frames": [numbers[0], numbers[-1], 1],
        },
        "tools": [{"name": "video-rea"}, {"name": BINDER}] if view is not None else [{"name": "video-rea"}],
        "results": rows,
    }
    _check_result(document, questions)
    return _publish(out, document, paths, shot_pin, pins, selections, rasters, frames)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="rea")
    commands = parser.add_subparsers(dest="command", required=True)
    review = commands.add_parser("review", help="evaluate fixture questions against finalized local media")
    review.add_argument("--media", required=True)
    review.add_argument("--facts")
    review.add_argument("--view")
    review.add_argument("--witness", metavar="PATH", help="independent recorded-lane witness")
    review.add_argument("--recording", nargs=2, metavar=("PRODUCER", "SHA256"),
                        help="corroborating producer path and digest")
    review.add_argument("--fixture", action="store_true", help="admit an owned recorded fixture")
    review.add_argument("--calibrated", nargs=2, metavar=("NAME", "SHA256"),
                        help="producer identity declared for an owned fixture")
    review.add_argument("--questions", required=True)
    review.add_argument("--level", required=True, choices=("quick", "full"))
    review.add_argument("--out", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return error.code
    if args.recording is not None:
        producer, digest = args.recording
        args.recording = {"producer": producer, "sha256": digest}
    if args.calibrated is not None:
        name, digest = args.calibrated
        args.calibrated = {"name": name, "sha256": digest}
    try:
        document = _run(args)
    except (Parked, validate.QuickRefused) as error:
        print(json.dumps({"refusals": error.refusals, "reason": str(error)}), file=sys.stderr)
        return STATUS_RC["refused"]
    except (OSError, ValueError, ChildError, ResourceLimitError, RecursionError) as error:
        print(str(error), file=sys.stderr)
        return STATUS_RC["invalid"]
    return STATUS_RC["ok" if document["verdict"] == "pass" else document["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
