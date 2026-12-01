# SPDX-License-Identifier: AGPL-3.0-only
"""Create independently reopenable W1 and GUI cuts from captured pixels."""

import json

from source.records import canonical, digest
from workflow_graph.evidence import (
    CLOCK_FILES, SEGMENT_SCHEMA, ParentClock, clock_rows, offline_fixture, pinned, require, visual_state,
)

from .capture import CAPTURE, CAPTURE_SCHEMA, FFMPEG, PARENT, PERIOD_MS, module, run


def reopen_capture(directory, capture_sha256):
    data = pinned(directory / CAPTURE, capture_sha256)
    witness = json.loads(data)
    offline_fixture(witness)
    require(witness["schema"] == CAPTURE_SCHEMA and canonical(witness) == data,
            "invalid capture witness")
    pinned(directory / PARENT, witness["parent_sha256"])
    return witness


def bound_clock(directory, pins, witness):
    clock = ParentClock.reopen(directory, pins)
    # All observed frames are retained. Compare absolute PTS to the launcher's clock.
    expected = [(index, frame["pts"], witness["time_base"])
                for index, frame in enumerate(witness["frames"])]
    parent = clock_rows(pinned(directory / "parent.tsv", pins["parent.tsv"]))
    require(parent == clock.kept == expected, "retained absolute PTS disagrees with captured run")
    require(clock.size == tuple(witness["size"]) and
            clock.pixels == [frame["bgra_sha256"] for frame in witness["frames"]],
            "retained pixels disagree with captured run")
    return clock


def make_cuts(directory, capture_sha256):
    witness = reopen_capture(directory, capture_sha256)
    require(len(witness["frames"]) > 6, "fixture requires frames for all cuts")
    stats = "{n} {ni} {ptsi} {tbi}"
    run(
        *FFMPEG, "-copyts", "-noautorotate", "-protocol_whitelist", "file", "-i", directory / PARENT,
        "-filter_complex", "[0:v]split[p][q];[q]format=bgra,setpts=PTS-STARTPTS,split[m][h]",
        "-map", "[p]", "-fps_mode", "passthrough", "-c:v", "wrapped_avframe",
        "-stats_enc_pre", directory / "parent.tsv", "-stats_enc_pre_fmt", stats, "-f", "null", "/dev/null",
        "-map", "[m]", "-fps_mode", "passthrough", "-enc_time_base", "1:1000",
        "-c:v", "ffv1", "-threads", "1", "-g", "1",
        "-stats_enc_pre", directory / "kept.tsv", "-stats_enc_pre_fmt", stats,
        "-f", "segment", "-segment_format", "matroska", "-segment_frames", "3,6",
        "-reset_timestamps", "1", directory / "cut-%d.mkv",
        "-map", "[h]", "-fps_mode", "passthrough", "-c:v", "rawvideo", "-pix_fmt", "bgra",
        "-threads", "1", "-f", "framehash", "-hash", "sha256", directory / "pixels.framehash",
    )
    pins = {name: digest((directory / name).read_bytes()) for name in CLOCK_FILES}
    clock = bound_clock(directory, pins, witness)
    manifests = []
    position = 0
    for ordinal in range(3):
        cut_id = f"cut-{ordinal}"
        cut = directory / cut_id
        cut.mkdir()
        w1 = cut / "w1"
        module("source", directory / f"{cut_id}.mkv", "--out", w1, "--sample", str(PERIOD_MS))
        scope = canonical({
            "origin": "fixture", "visibility": "private", "promotion": False,
            "refs_sha256": digest((w1 / "refs.json").read_bytes()), "masks": [],
        })
        (w1 / "ui-state-fixture.json").write_bytes(scope)
        result = json.loads(module(
            "segment", w1 / "frames.manifest.json", "--out", cut / "gui",
            "--fixture-scope-sha256", digest(scope), "--tessdata-dir", directory / "no-tessdata",
        ))
        receipt = result["receipt"]
        report = json.loads(pinned(cut / "gui" / "segmentation.json", receipt["sha256"]))
        manifest = {
            "schema": SEGMENT_SCHEMA, "origin": "fixture", "visibility": "private", "promotion": False,
            "session": witness["session"], "epoch": witness["epoch"], "ordinal": ordinal, "id": cut_id,
            "inventory": f"af://sha256/{receipt['sha256']}", "clock": pins, "samples": [],
        }
        for index, _ in enumerate(report["frames"]):
            parent, pts, base = clock.kept[position]
            manifest["samples"].append({
                "id": f"sample-{position}", "prev": f"sample-{position - 1}" if position else None,
                "state": visual_state(manifest, [], list(clock.size), clock.pixels[position]),
                "parent_ordinal": parent, "pts": pts, "time_base": base,
                "witness": {"segment": cut_id, "frame": index},
            })
            position += 1
        data = canonical(manifest)
        path = cut / f"{digest(data)}.json"
        path.write_bytes(data)
        manifests.append(path)
    require(position == len(clock.kept), "incomplete captured cut coverage")
    return manifests
