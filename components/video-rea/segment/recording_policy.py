# SPDX-License-Identifier: AGPL-3.0-only
"""Operator admission for sealed W1 cuts in a private recording bank.

The independently pinned canonical policy designates either an
owned_synthetic_fixture or an owner_designated_private_file. Both scopes
bind the session, privacy epoch, privacy-state path, private root, masks,
parent clock files and ordered cuts. Each cut pins the clip digest and W1
refs.json, plus its half-open interval in kept.tsv and whether it follows a
gap. The owner can rotate the canonical {"privacy_epoch": ...} state at
the bound path without modifying the bank.
"""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat

from source.records import canonical, digest
from source.timeline import read_regular

from .fixture_scope import LIVE_PARKED
from .inputs import HEX, MAX_BYTES, require


POLICY_SCHEMA = "rea.workflow_graph.recording_policy/v1"
POLICY_SCOPES = ("owned_synthetic_fixture", "owner_designated_private_file")
CLOCK_FILES = ("parent.tsv", "kept.tsv", "pixels.framehash")
RECORDING = {"profile": "private_recording", "origin": "recording", "visibility": "private", "promotion": False}


def add_policy_options(parser):
    parser.add_argument("--recording-policy", metavar="FILE", type=Path)
    parser.add_argument("--policy-sha256", metavar="HEX")
    parser.add_argument("--privacy-state", metavar="FILE", type=Path)


POLICY_OPTIONS = ("recording_policy", "policy_sha256", "privacy_state")
MISSING_AUTHORITY = "recording requires --recording-policy, --policy-sha256 and --privacy-state"


def sha256_pin(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def checked_directory(path):
    path = path.absolute()
    for part in (*reversed(path.parents), path):
        require(stat.S_ISDIR(part.lstat().st_mode), f"not a regular directory: {part}")
    return path.resolve(strict=True)


def read_control(path):
    path = checked_directory(path.parent) / path.name
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                and not info.st_mode & 0o022 and info.st_nlink == 1
                and 0 < info.st_size <= MAX_BYTES, "recording controls must be owner-controlled files")
        data = stream.read(info.st_size + 1)
        require(len(data) == info.st_size
                and os.fstat(stream.fileno()).st_ctime_ns == info.st_ctime_ns,
                "recording control changed during read")
    return path, data


@dataclass(frozen=True)
class RecordingPolicy:
    path: Path
    state: Path
    sha256: str
    root: Path
    record: dict

    @classmethod
    def from_args(cls, args: argparse.Namespace):
        return cls.from_controls(args.recording_policy, args.policy_sha256, args.privacy_state)

    @classmethod
    def from_controls(cls, path, pin, state):
        if path is None and pin is None and state is None:
            return None
        require(isinstance(path, (str, Path)) and str(path) and sha256_pin(pin)
                and isinstance(state, (str, Path)) and str(state), MISSING_AUTHORITY)
        path, data = read_control(Path(path))
        require(digest(data) == pin, "recording policy digest mismatch")
        record = json.loads(data)
        require(isinstance(record, dict), "invalid recording policy")
        require(record.get("origin") != "live", LIVE_PARKED)
        require(record.keys() == {
            "schema", "scope", "origin", "visibility", "promotion", "private_root", "session",
            "privacy_epoch", "privacy_state", "clock", "cuts", "masks",
        } and record["schema"] == POLICY_SCHEMA and record["scope"] in POLICY_SCOPES
                and record["origin"] == "recording" and record["visibility"] == "private"
                and record["promotion"] is False and canonical(record) == data, "invalid recording policy")
        require(isinstance(record["session"], str) and 0 < len(record["session"]) <= 256
                and type(record["privacy_epoch"]) is int and 0 <= record["privacy_epoch"] < 1 << 63,
                "invalid recording session or privacy epoch")
        require(isinstance(record["clock"], dict) and record["clock"].keys() == set(CLOCK_FILES)
                and all(map(sha256_pin, record["clock"].values())), "invalid recording clock pins")
        cuts = record["cuts"]
        require(isinstance(cuts, list) and cuts, "missing approved recording cuts")
        first, seen = 0, set()
        for cut in cuts:
            require(isinstance(cut, dict) and cut.keys() == {
                "id", "first", "stop", "gap_before", "clip_sha256", "refs_sha256",
            }, "invalid approved recording cut")
            name = cut["id"]
            require(isinstance(name, str) and 0 < len(name) <= 256 and Path(name).name == name
                    and name not in {".", "..", *CLOCK_FILES, "pins.json"} and name not in seen
                    and type(cut["gap_before"]) is bool and type(cut["first"]) is int
                    and type(cut["stop"]) is int and first == cut["first"] < cut["stop"]
                    and sha256_pin(cut["clip_sha256"]) and sha256_pin(cut["refs_sha256"]),
                    "invalid approved recording cut")
            first = cut["stop"]
            seen.add(name)
        root = checked_directory(Path(record["private_root"]))
        require(str(root) == record["private_root"], "recording private root must be canonical")
        state = Path(state)
        state = checked_directory(state.parent) / state.name
        require(str(state) == record["privacy_state"], "privacy state path disagrees with the recording policy")
        policy = cls(path, state, pin, root, record)
        policy.directory(root, private=True)
        policy.check_epoch()
        return policy

    def check_epoch(self):
        _, data = read_control(self.state)
        state = json.loads(data)
        require(isinstance(state, dict) and state.keys() == {"privacy_epoch"}
                and type(state["privacy_epoch"]) is int and 0 <= state["privacy_epoch"] < 1 << 63
                and canonical(state) == data, "invalid current privacy state")
        require(state["privacy_epoch"] == self.record["privacy_epoch"], "PRIVACY_EPOCH_STALE")

    def directory(self, path, *, private=False):
        path = checked_directory(path)
        require(path.is_relative_to(self.root), "recording path requires the approved private root")
        for member in (path, *path.parents):
            info = member.stat()
            mode_mask = 0o077 if member == self.root or (private and member == path) else 0o022
            require(info.st_uid == os.geteuid() and not info.st_mode & mode_mask,
                    "recording directory is not private or owner-controlled")
            if member == self.root:
                break
        return path

    def bank(self, path, *, existing=True):
        require(path.name not in {"", ".", ".."}, "invalid recording bank name")
        path = self.directory(path) if existing else self.directory(path.parent) / path.name
        require(path != self.root and all(not control.is_relative_to(path) for control in (self.path, self.state)),
                "recording policy and privacy state must be outside the bank")
        return path

    def clock_bytes(self, bank, name):
        data = read_regular(bank / name, MAX_BYTES)
        require(digest(data) == self.record["clock"][name], f"recording clock pin mismatch: {name}")
        return data

    def cut(self, directory):
        directory = self.directory(directory)
        self.bank(directory.parent)
        for cut in self.record["cuts"]:
            if cut["id"] == directory.name:
                return cut
        raise ValueError("cut is absent from the recording policy")

    def verify_binding(self, record):
        require(record.get("origin") != "live", LIVE_PARKED)
        require(record.get("origin") == "recording" and record.get("visibility") == "private"
                and record.get("promotion") is False
                and record.get("recording_policy_sha256") == self.sha256
                and record.get("session") == self.record["session"]
                and type(record.get("epoch")) is int and record["epoch"] == self.record["privacy_epoch"]
                and record.get("clock") == self.record["clock"], "recording policy binding mismatch")
