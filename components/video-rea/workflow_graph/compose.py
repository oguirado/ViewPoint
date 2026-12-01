# SPDX-License-Identifier: AGPL-3.0-only
"""Commit a private bank from closed cuts and an independent chronology.

Run from components/video-rea with an input root containing parent.tsv,
kept.tsv, pixels.framehash and one directory per cut. Each cut contains
w1/ and gui/segmentation.json. Pass --cut-ranges FILE --pin SHA256 with a
rea.workflow_graph.cut_ranges/v1 JSON record containing origin, visibility,
promotion, session, epoch, clock (the three file digests) and ordered cuts.
Each cut has id, first, stop (half-open kept.tsv row indices), gap_before
(an explicit chain break) and segmentation_sha256 (the report receipt pin).

--out names a new bank in an existing directory outside the input root.
The command prints the same JSON it publishes as pins.json. Resolve its
manifest paths relative to the committed bank for the ordinary graph CLI.

For origin=recording, pass the operator policy, its digest and the current
privacy state outside both banks. The range record also includes
recording_policy_sha256 and its cut intervals must match the approved cuts.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import stat
from tempfile import TemporaryDirectory

from factory.re_factory.kernel import publication
from segment.fixture_scope import load_scope, mask_boxes, redact
from segment.inputs import DirectoryInputs, MANIFEST, SIDECARS, Recording, locator, read
from segment.provider import REPORT, admitted_recording
from segment.recording_policy import RecordingPolicy, add_policy_options, checked_directory
from source.records import canonical, digest

from . import build_graph
from .evidence import (
    CLOCK_FILES, LIVE_PARKED, SEGMENT_SCHEMA, ParentClock, coordinate, offline_fixture,
    pinned, pixel_digest, report_gaps, require, require_id, visual_state,
)


RANGES_SCHEMA = "rea.workflow_graph.cut_ranges/v1"
SEGMENT = "segment.json"
PINS = "pins.json"


def copy_w1(source, target, *, parent_fd=None):
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    directory = os.open(source, directory_flags, dir_fd=parent_fd)
    try:
        target.mkdir()
        with os.scandir(directory) as entries:
            for entry in entries:
                name = entry.name
                mode = entry.stat(follow_symlinks=False).st_mode
                if stat.S_ISDIR(mode):
                    copy_w1(name, target / name, parent_fd=directory)
                    continue
                require(stat.S_ISREG(mode), f"nonregular W1 member: {name}")
                with os.fdopen(os.open(name, file_flags, dir_fd=directory), "rb") as stream:
                    require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), f"nonregular W1 member: {name}")
                    with (target / name).open("xb") as output:
                        shutil.copyfileobj(stream, output)
    finally:
        os.close(directory)


def load_ranges(path, sha256, policy=None):
    directory = checked_directory(path.parent)
    ranges = json.loads(pinned(directory / path.name, sha256))
    require(isinstance(ranges, dict), "invalid cut ranges")
    fields = set()
    if policy is None:
        offline_fixture(ranges)
    else:
        policy.verify_binding(ranges)
        fields.add("recording_policy_sha256")
    require(ranges.get("schema") == RANGES_SCHEMA and ranges.keys() == {
        "schema", "origin", "visibility", "promotion", "session", "epoch", "clock", "cuts",
    } | fields, "invalid cut ranges fields")
    require_id(ranges["session"])
    require(type(ranges["epoch"]) is int and ranges["epoch"] >= 0, "invalid cut ranges epoch")
    require(isinstance(ranges["clock"], dict) and ranges["clock"].keys() == set(CLOCK_FILES),
            "missing parent clock pins")
    require(isinstance(ranges["cuts"], list) and ranges["cuts"], "missing cut ranges")
    return ranges


def verify_ranges(cuts, retained):
    first = 0
    seen = set()
    for cut in cuts:
        require(isinstance(cut, dict) and cut.keys() == {
            "id", "first", "stop", "gap_before", "segmentation_sha256",
        }, "invalid cut range fields")
        name = cut["id"]
        require_id(name)
        require(Path(name).name == name and name not in {".", "..", *CLOCK_FILES, PINS}
                and name not in seen, "invalid or duplicate cut directory name")
        seen.add(name)
        require(type(cut["gap_before"]) is bool and type(cut["first"]) is int
                and type(cut["stop"]) is int and cut["first"] == first
                and first < cut["stop"] <= retained, "cut ranges do not tile the retained clock")
        first = cut["stop"]
    require(first == retained, "cut ranges do not cover the retained clock")


def stage_cut(source, target, ranges, cut, ordinal, clock, prior_period, policy=None):
    source = checked_directory(source)
    require(not os.path.lexists(source / SEGMENT), "cut already has segment.json")
    gui = (checked_directory(source / "gui") if policy is None
           else policy.directory(source / "gui", private=True))
    report_sha = cut["segmentation_sha256"]
    report_bytes = pinned(gui / REPORT, report_sha)
    report = json.loads(report_bytes)
    require(isinstance(report, dict), "invalid segmentation report")
    if policy is None:
        offline_fixture(report)
    else:
        require(report.get("origin") != "live", LIVE_PARKED)

    target.mkdir(mode=0o700 if policy is not None else 0o777)
    if policy is None:
        copy_w1(source / "w1", target / "w1")
        inputs = DirectoryInputs(target / "w1" / MANIFEST)
        scope = load_scope(inputs.read, report.get("fixture_scope_sha256"))
        require(scope is not None, "missing private fixture scope")
        recording = Recording(inputs.read, refs_sha256=scope["refs_sha256"])
    else:
        w1 = policy.directory(source / "w1")
        inputs = DirectoryInputs(w1 / MANIFEST)
        recording = admitted_recording(inputs, policy.record["cuts"][ordinal])
        scope = policy.record
        destination = target / "w1"
        destination.mkdir(mode=0o700)
        (destination / "artifacts").mkdir(mode=0o700)
        artifacts = {entry["file"] for entry in recording.manifest["frames"]}
        for name in ("refs.json", "video_source.json", *SIDECARS, *sorted(artifacts)):
            (destination / name).write_bytes(read(inputs.read, name))
        recording = admitted_recording(DirectoryInputs(destination / MANIFEST), policy.record["cuts"][ordinal])
    (target / "gui").mkdir(mode=0o700 if policy is not None else 0o777)
    (target / "gui" / REPORT).write_bytes(report_bytes)

    period = recording.clock.get("sample_period_ms")
    require(type(period) is int and period > 0, "invalid W1 sampling period")
    first, stop = cut["first"], cut["stop"]
    require(len(recording.occurrences) == len(report["frames"]) == stop - first,
            "cut range, W1 and GUI occurrence counts disagree")

    gaps = report_gaps(report)
    if first == 0 or cut["gap_before"]:
        gaps.add(0)
    else:
        elapsed = coordinate(*clock.kept[first][1:]) - coordinate(*clock.kept[first - 1][1:])
        if elapsed * 1000 > min(prior_period, period):
            gaps.add(0)

    manifest = {
        **{key: ranges[key] for key in ("origin", "visibility", "promotion", "session", "epoch", "clock")},
        "schema": SEGMENT_SCHEMA, "id": cut["id"], "ordinal": ordinal, "inventory": locator(report_sha),
        "samples": [],
    }
    if policy is not None:
        manifest["recording_policy_sha256"] = policy.sha256
    size = (recording.width, recording.height)
    masks = mask_boxes(scope["masks"], *size)
    for index, (rgb, _) in enumerate(recording):
        position = first + index
        parent, pts, base = clock.kept[position]
        pixels = pixel_digest(redact(rgb, masks))
        manifest["samples"].append({
            "id": f"sample-{position}", "prev": None if index in gaps else f"sample-{position - 1}",
            "parent_ordinal": parent, "pts": pts, "time_base": base,
            "witness": {"segment": cut["id"], "frame": index},
            "state": visual_state(manifest, masks, size, pixels),
        })
    data = canonical(manifest)
    (target / SEGMENT).write_bytes(data)
    return digest(data), period


def compose(source, ranges_path, sha256, output, *, policy=None):
    if policy is None:
        source = checked_directory(source)
        output = checked_directory(output.parent) / output.name
    else:
        policy.check_epoch()
        source = policy.bank(source)
        output = policy.bank(output, existing=False)
    ranges = load_ranges(ranges_path, sha256, policy)
    require(not output.is_relative_to(source), "output must be outside the closed input root")
    require(not os.path.lexists(output), "output bank already exists")
    with TemporaryDirectory(prefix=".compose-", dir=output.parent) as scratch:
        bank = Path(scratch) / "bank"
        bank.mkdir(mode=0o700)
        for name in CLOCK_FILES:
            (bank / name).write_bytes(pinned(source / name, ranges["clock"][name]))
        clock = ParentClock.reopen(bank, ranges["clock"])
        verify_ranges(ranges["cuts"], len(clock.kept))
        if policy is not None:
            fields = ("id", "first", "stop", "gap_before")
            require([{key: cut[key] for key in fields} for cut in ranges["cuts"]]
                    == [{key: cut[key] for key in fields} for cut in policy.record["cuts"]],
                    "cut ranges disagree with the recording policy")

        manifests = []
        prior_period = None
        for ordinal, cut in enumerate(ranges["cuts"]):
            name = cut["id"]
            pin, prior_period = stage_cut(source / name, bank / name, ranges, cut, ordinal, clock, prior_period, policy)
            manifests.append({"path": f"{name}/{SEGMENT}", "sha256": pin})

        build_graph(((bank / entry["path"], entry["sha256"]) for entry in manifests), policy=policy)
        receipt = {"cut_ranges_sha256": sha256, "manifests": manifests}
        if policy is not None:
            receipt["recording_policy_sha256"] = policy.sha256
        (bank / PINS).write_bytes(canonical(receipt))
        if policy is not None:
            policy.check_epoch()
        try:
            publication._rename_directory(bank, output)
        except FileExistsError as error:
            raise ValueError("output bank already exists") from error
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", nargs="?", type=Path, help="root of closed cuts and original clock files")
    parser.add_argument("--cut-ranges", type=Path, help="independent cut ranges and clock pins")
    parser.add_argument("--pin", metavar="SHA256", help="independent digest of --cut-ranges")
    parser.add_argument("--out", type=Path, help="new bank directory")
    parser.add_argument("--live", action="store_true", help="request the parked live route")
    add_policy_options(parser)
    args = parser.parse_args(argv)
    if args.live:
        parser.exit(3, f"workflow graph compose refused: {LIVE_PARKED}\n")
    if any(value is None for value in (args.source, args.cut_ranges, args.pin, args.out)):
        parser.error("source, --cut-ranges, --pin and --out are required")
    try:
        policy = RecordingPolicy.from_args(args)
        receipt = compose(args.source, args.cut_ranges, args.pin, args.out, policy=policy)
    except (KeyError, OSError, TypeError, ValueError, RuntimeError) as error:
        parser.exit(3 if str(error) == LIVE_PARKED else 1, f"workflow graph compose refused: {error}\n")
    print(canonical(receipt).decode(), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
