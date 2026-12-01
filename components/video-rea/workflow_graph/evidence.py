# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen committed cut evidence using the W1 and segmentation readers."""

from bisect import bisect_left
from dataclasses import dataclass
import json
from pathlib import Path

from segment.fixture_scope import LIVE_PARKED, load_scope, mask_boxes, redact
from segment.inputs import DirectoryInputs, MANIFEST, Recording, require
from segment.provider import REPORT, admitted_recording, reopen_fixture, reopen_recording
from segment.recording_policy import CLOCK_FILES
from segment.retained_clock import ParentClock, clock_rows, coordinate, pinned, pixel_digest
from source.records import canonical, digest


SEGMENT_SCHEMA = "vp.live_observe.segment/v1"


def offline_fixture(record):
    require(record.get("origin") != "recording", "recording requires the operator policy and current privacy state")
    require(record.get("origin") == "fixture" and record.get("visibility") == "private"
            and record.get("promotion") is False, LIVE_PARKED)


def require_id(value):
    require(isinstance(value, str) and value and len(value) <= 256, "invalid occurrence or cut identity")


def reopen_manifest(path, sha256, policy=None):
    path = Path(path)
    if policy is not None:
        policy.directory(path.parent)
        policy.bank(path.parent.parent)
        require(path.name == "segment.json", "unexpected recording manifest name")
    require(path.parent.is_dir() and not path.parent.is_symlink()
            and not path.parent.parent.is_symlink(), "invalid cut directory")
    data = pinned(path, sha256)
    manifest = json.loads(data)
    require(isinstance(manifest, dict), "invalid segment manifest")
    fields = set()
    if policy is None:
        offline_fixture(manifest)
    else:
        policy.verify_binding(manifest)
        fields.add("recording_policy_sha256")
    require(manifest.get("schema") == SEGMENT_SCHEMA and canonical(manifest) == data,
            "expected a canonical committed vp.live_observe.segment/v1 manifest")
    require(manifest.keys() == {
        "schema", "origin", "visibility", "promotion", "session", "epoch", "ordinal", "id",
        "inventory", "clock", "samples",
    } | fields, "unexpected segment manifest fields")
    for key in ("session", "id"):
        require_id(manifest[key])
    for key in ("epoch", "ordinal"):
        require(type(manifest[key]) is int and manifest[key] >= 0, f"invalid segment {key}")
    require(isinstance(manifest["samples"], list) and manifest["samples"], "missing cut samples")
    return manifest


def visual_state(manifest, masks, size, pixels):
    return digest(canonical([manifest["session"], manifest["epoch"], masks, size, pixels]))


@dataclass(frozen=True)
class Cut:
    report: dict
    first: int
    last: int
    sample_period_ms: int
    gaps: set
    masks: tuple


def report_gaps(report):
    gaps = {gap["after_index"] for gap in report["clock_gaps"] if gap["kind"] == "sampling_gap"}
    gaps.update(i for i, frame in enumerate(report["frames"]) if (frame["change"] or {}).get("owner_gap"))
    return gaps


def reopen_cut(path, manifest, clock, policy=None, approved=None):
    w1, gui = path.parent / "w1", path.parent / "gui"
    require(not w1.is_symlink() and not gui.is_symlink(), "symlink in cut evidence")
    if policy is not None:
        policy.directory(w1)
        policy.directory(gui, private=True)
    report_ref = manifest["inventory"]
    require(isinstance(report_ref, str) and report_ref.startswith("af://sha256/"), "invalid inventory reference")
    report_sha = report_ref.removeprefix("af://sha256/")
    data = pinned(gui / REPORT, report_sha)
    candidate = json.loads(data)
    require(isinstance(candidate, dict), "invalid segmentation report")
    inputs = DirectoryInputs(w1 / MANIFEST)
    if policy is None:
        offline_fixture(candidate)
        scope_sha = candidate.get("fixture_scope_sha256")
        scope = load_scope(inputs.read, scope_sha)
        require(scope is not None, "missing private fixture scope")
        recording = Recording(inputs.read, refs_sha256=scope["refs_sha256"])
        recording.verify_source()
        report = reopen_fixture(inputs, scope_sha, data, report_sha)
    else:
        require(candidate.get("origin") != "live", LIVE_PARKED)
        scope = policy.record
        recording = admitted_recording(inputs, approved)
        report = reopen_recording(inputs, policy, approved, data)
    sample_period_ms = recording.clock.get("sample_period_ms")
    require(type(sample_period_ms) is int and sample_period_ms > 0, "invalid W1 sampling period")
    size = (recording.width, recording.height)
    require(size == clock.size, "W1 source identity mismatch")
    masks = mask_boxes(scope["masks"], *size)
    samples = manifest["samples"]
    require(len(samples) == len(report["frames"]) == len(recording.occurrences), "incomplete cut inventory")
    require(all(isinstance(sample, dict) and sample.keys() == {
        "id", "state", "prev", "parent_ordinal", "pts", "time_base", "witness",
    } for sample in samples), "invalid sample fields")
    require(type(samples[0]["parent_ordinal"]) is int, "invalid parent ordinal")
    first = bisect_left(clock.parents, samples[0]["parent_ordinal"])
    last = first + len(samples) - 1
    require(last < len(clock.kept), "cut exceeds retained clock")
    ordinal = manifest["ordinal"]
    require(ordinal <= first and (ordinal == 0) == (first == 0), "unverified cut start")
    if approved is not None:
        require((first, last + 1) == (approved["first"], approved["stop"]), "recording cut extent mismatch")
    gaps = report_gaps(report)
    verified = clock.cut_pixels(recording, first, last + 1)
    for index, (sample, (rgb, frame, pixels)) in enumerate(zip(samples, verified, strict=True)):
        require_id(sample["id"])
        if sample["prev"] is not None:
            require_id(sample["prev"])
        pos = first + index
        parent, pts, base = clock.kept[pos]
        require(type(sample["parent_ordinal"]) is int and sample["parent_ordinal"] == parent
                and type(sample["pts"]) is int and sample["pts"] == pts
                and canonical(sample["time_base"]) == canonical(base), "original PTS or retained ordinal mismatch")
        require(canonical(sample["witness"]) == canonical({"segment": manifest["id"], "frame": index})
                and frame == report["frames"][index]["source"], "invalid W1 frame witness")
        masked = redact(rgb, masks)
        if approved is not None:
            require(digest(masked.tobytes()) == report["frames"][index]["masked_rgb_sha256"],
                    "masked pixel witness mismatch")
        masked_pixels = pixel_digest(masked) if masks else pixels
        require(sample["state"] == visual_state(manifest, masks, size, masked_pixels), "visual state mismatch")
    return Cut(report, first, last, sample_period_ms, gaps, masks)
