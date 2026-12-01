# SPDX-License-Identifier: AGPL-3.0-only
"""Publish private recording controls from owner-approved, closed W1 cuts."""

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from factory.re_factory.kernel import publication
from segment.fixture_scope import LIVE_PARKED, mask_boxes
from segment.inputs import DirectoryInputs, MANIFEST, locator, read, require
from segment.provider import admitted_recording
from segment.recording_policy import (
    POLICY_SCHEMA, RecordingPolicy, checked_directory, read_control, sha256_pin,
)
from segment.retained_clock import ParentClock
from source.records import ValidationError, canonical, digest


POLICY = "recording_policy.json"
STATE = "privacy_state.json"
PINS = "pins.json"
DESIGNATION_FIELDS = {
    "scope", "origin", "visibility", "promotion", "private_root", "session",
    "privacy_epoch", "masks", "clock", "cuts",
}


def load_designation(path, pin):
    path, data = read_control(path)
    require(sha256_pin(pin) and digest(data) == pin, "owner designation digest mismatch")
    record = json.loads(data)
    require(isinstance(record, dict), "invalid owner designation")
    require(record.get("origin") != "live", LIVE_PARKED)
    require(record.keys() == DESIGNATION_FIELDS and canonical(record) == data
            and isinstance(record["private_root"], str), "invalid owner designation")
    return path, record


def write_control(path, data):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with os.fdopen(os.open(path, flags, 0o600), "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def verify_evidence(source, policy):
    clock = ParentClock.reopen(source, policy.record["clock"])
    cuts = policy.record["cuts"]
    require(cuts[-1]["stop"] == len(clock.kept), "approved cuts do not cover retained clock")
    mask_boxes(policy.record["masks"], *clock.size)
    for cut in cuts:
        w1 = policy.directory(source / cut["id"] / "w1")
        inputs = DirectoryInputs(w1 / MANIFEST)
        recording = admitted_recording(inputs, cut)
        video_source = read(inputs.read, "video_source.json")
        require(recording.refs.get("video_source.json") == locator(digest(video_source)), "W1 source pin mismatch")
        require(json.loads(video_source).get("source_kind") == "file", LIVE_PARKED)
        for _ in clock.cut_pixels(recording, cut["first"], cut["stop"]):
            pass


def compose(source, designation_path, designation_pin, current_state, output):
    """Verify current owner authority and publish a fresh, complete control directory."""
    designation_path, designation = load_designation(designation_path, designation_pin)
    root = checked_directory(Path(designation["private_root"]))
    require(str(root) == designation["private_root"], "recording private root must be canonical")
    current_state = checked_directory(current_state.parent) / current_state.name
    scope = RecordingPolicy(designation_path, current_state, designation_pin, root, designation)
    source = scope.bank(source)
    output = scope.bank(output, existing=False)
    require(not output.is_relative_to(source), "output controls must be outside the closed input root")
    require(not os.path.lexists(output), "output controls already exist")

    record = {"schema": POLICY_SCHEMA, **designation, "privacy_state": str(current_state)}
    policy_bytes = canonical(record)
    state_bytes = canonical({"privacy_epoch": record["privacy_epoch"]})
    pins = {
        "designation_sha256": designation_pin,
        "recording_policy_sha256": digest(policy_bytes),
        "privacy_state_sha256": digest(state_bytes),
    }
    with TemporaryDirectory(prefix=".recording-policy-", dir=output.parent) as scratch:
        staged = Path(scratch) / "controls"
        staged.mkdir(mode=0o700)
        write_control(staged / POLICY, policy_bytes)
        policy = RecordingPolicy.from_controls(staged / POLICY, pins["recording_policy_sha256"], current_state)
        verify_evidence(source, policy)

        write_control(staged / STATE, state_bytes)
        # Validate the snapshot bytes with the same epoch reader used for owner state.
        replace(policy, state=staged / STATE).check_epoch()
        write_control(staged / PINS, canonical(pins))
        publication._sync_dir(staged)
        policy.check_epoch()
        try:
            publication._rename_directory(staged, output)
        except FileExistsError as error:
            raise ValueError("output controls already exist") from error
        publication._sync_dir(output.parent)

    RecordingPolicy.from_controls(output / POLICY, pins["recording_policy_sha256"], current_state)
    return pins


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="root containing closed W1 cuts and clock files")
    parser.add_argument("--designation", type=Path, help="independent owner designation")
    parser.add_argument("--designation-sha256", metavar="HEX", help="independent SHA-256 of the designation")
    parser.add_argument("--current-state", type=Path, help="owner's current privacy state")
    parser.add_argument("--out", type=Path, help="new private controls directory")
    parser.add_argument("--live", action="store_true", help="request the parked live route")
    args = parser.parse_args(argv)
    if args.live:
        parser.exit(3, f"recording policy refused: {LIVE_PARKED}\n")
    if any(value is None for value in (args.source, args.designation, args.designation_sha256,
                                       args.current_state, args.out)):
        parser.error("source, --designation, --designation-sha256, --current-state and --out are required")
    try:
        pins = compose(args.source, args.designation, args.designation_sha256, args.current_state, args.out)
    except ValidationError:
        parser.exit(1, "recording policy refused: invalid W1 evidence\n")
    except (AttributeError, KeyError, OSError, TypeError, ValueError, RuntimeError) as error:
        parser.exit(3 if str(error) == LIVE_PARKED else 1, f"recording policy refused: {error}\n")
    print(canonical(pins).decode(), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
