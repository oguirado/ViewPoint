# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen private fixture parents at independently retained SHA-256 pins."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import site
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from PIL import Image
from binary.electron import PackageRefusal, verify_package_receipt

from ..kernel import KernelError, decode_json, load_json
from ..kernel.profiles import is_sha256

SCOPE = {"origin": "private_fixture", "profile": "offline_fixture", "promotion": False}
LOCAL_RECORDS = {"annotations": "annotations.json", "binding": "binding.receipt.json"}
W1_RECORDS = ("video_source.json", "frames.json", "frames.manifest.json", "clock.json",
              "keyframes.json", "refs.json")
OBS_PREFLIGHT = "private_clip_preflight.json"
PRIVACY_STATE = "privacy-state.json"
COMPONENT = Path(__file__).resolve().parents[3]
MAX_RECORD = 1 << 20
MAX_FIXTURE_CLIP = 8 << 20
MAX_PACKAGE = 64 << 10
MAX_FRAMES = 128
MAX_SIDE = 1024
_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_MARKER = re.compile(
    rb"(?i)(?<![a-z0-9])(?:credentials?|passwords?|passwds?|authorization|cookies?|"
    rb"(?:(?:access|refresh|session|auth)[_ -]?)?tokens?|api[_ -]?keys?|"
    rb"client[_ -]?secrets?|localstorage|sessionstorage|bearer|private[_ -]?keys?)(?![a-z0-9])"
    rb"|://[^\s/@:]+:[^\s/@]+@"
)
_SCHEMA = load_json(Path(__file__).with_name("fixture_inputs.schema.json"), profile="S")
_VALIDATORS = {
    role: Draft202012Validator({"$defs": _SCHEMA["$defs"], "$ref": f"#/$defs/{role}"})
    for role in LOCAL_RECORDS
}


@dataclass(frozen=True)
class ReceiptPin:
    """A local role directory and the expected raw SHA-256 of its receipt."""

    root: Path
    sha256: str


class Refusal(ValueError):
    """Only fixed public reason codes and optional occurrence ordinals escape."""

    def __init__(self, code, occurrence=None):
        self.code = code
        self.occurrence = occurrence
        super().__init__(code)

    def disposition(self):
        result = {"status": "REFUSED", "reason": self.code}
        if self.occurrence is not None:
            result["occurrence"] = self.occurrence
        return result


def require(condition, code, occurrence=None):
    if not condition:
        raise Refusal(code, occurrence)


def digest(raw):
    return sha256(raw).hexdigest()


def guard(raw):
    require(_MARKER.search(raw) is None, "credential_marker")


def _guard_decoded(value):
    if type(value) is str:
        guard(value.encode("utf-8"))
    elif type(value) is list:
        for item in value:
            _guard_decoded(item)
    elif type(value) is dict:
        for key, item in value.items():
            guard(key.encode("utf-8"))
            _guard_decoded(item)


def checked_json(raw, *, profile="S"):
    guard(raw)
    try:
        value = decode_json(raw, profile=profile)
    except KernelError:
        raise Refusal("malformed_record") from None
    _guard_decoded(value)
    return value


@contextmanager
def directory(root):
    try:
        fd = os.open(root, _DIRECTORY)
    except (OSError, ValueError, TypeError):
        raise Refusal("input_unavailable") from None
    try:
        yield fd
    finally:
        os.close(fd)


def read_child(root_fd, name, limit, *, owner_controlled=False):
    """Open fixed relative components without following links or special files."""
    parts = name.split("/")
    with ExitStack() as stack:
        try:
            for part in parts[:-1]:
                root_fd = os.open(part, _DIRECTORY, dir_fd=root_fd)
                stack.callback(os.close, root_fd)
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root_fd)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "input_not_regular")
            require(0 < info.st_size <= limit, "input_extent")
            if owner_controlled:
                require(info.st_uid == os.geteuid() and not info.st_mode & 0o022, "fixture_admission")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(limit + 1)
            require(len(raw) == info.st_size, "input_extent")
            if owner_controlled:
                require(os.fstat(fd).st_ctime_ns == info.st_ctime_ns, "fixture_admission")
            return raw
        except OSError:
            raise Refusal("input_unavailable") from None


def read_pinned(root_fd, name, limit, expected, *, owner_controlled=False):
    raw = read_child(root_fd, name, limit, owner_controlled=owner_controlled)
    require(digest(raw) == expected, "pin_mismatch")
    return raw


def _parent(root_fd, role, pin):
    raw = read_pinned(root_fd, LOCAL_RECORDS[role], MAX_RECORD, pin)
    row = checked_json(raw)
    try:
        _VALIDATORS[role].validate(row)
    except ValidationError:
        if type(row) is dict and any(key in row for key in ("trigger", "runtime_trigger")):
            raise Refusal("unsupported_trigger") from None
        raise Refusal("parent_contract") from None
    require(row["terminal"] == "OK", f"parent_{row['terminal'].lower()}")
    return row


_LABEL = rb"([A-Z][A-Z0-9 ]{0,30})"
_CHANNEL = rb"(fixture:[a-z0-9-]{1,32})"
_BBOX = rb"(\[(?:0|[1-9][0-9]{0,3})(?:, (?:0|[1-9][0-9]{0,3})){3}\])"
_JS = (
    ("renderer_transition", re.compile(
        rb'const fixtureTransition = \{from: "' + _LABEL + rb'", fromBox: ' + _BBOX
        + rb', to: "' + _LABEL + rb'", toBox: ' + _BBOX + rb', channel: "' + _CHANNEL + rb'"\};'),
     ("from_label", "from_bbox", "to_label", "to_bbox", "channel")),
    ("ipc_handler", re.compile(
        rb'ipcMain\.handle\("' + _CHANNEL + rb'", \(\) => "' + _LABEL + rb'"\);'),
     ("channel", "to_label")),
)


def reopen_binding(pin, video, package):
    with directory(pin.root) as root_fd:
        proof = _parent(root_fd, "binding", pin.sha256)
    require(proof["workflow"] == video["workflow"] and all(
        proof[field] == video[field] for field in
        ("source_sha256", "recording_sha256", "session", "generation", "stream")
    ), "foreign_recording")
    require(all(proof[field] == package[field] for field in ("build_sha256", "package_sha256")),
            "foreign_build")


def _run_producer(module, args, work, refusal):
    env = {"PATH": os.defpath, "LANG": "C.UTF-8", "TMPDIR": str(work),
           "PYTHONUSERBASE": site.getuserbase()}
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-m", module, *args], cwd=COMPONENT, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=45, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise Refusal(refusal) from None
    require(result.returncode == 0, refusal)


def _check_occurrences(clip, ui, annotations):
    occurrences = clip["occurrences"]
    require(0 < len(occurrences) <= MAX_FRAMES, "recording_extent")
    frames, notes = ui["frames"], annotations["occurrences"]
    for index, (source, frame, annotation) in enumerate(zip(occurrences, frames, notes)):
        witness = frame["source"]
        require(source["frame_index"] == witness["occurrence"] == annotation["ordinal"] == index,
                "occurrence_order", index)
        require(source["pts"] == witness["pts_ticks"] == annotation["pts_ticks"],
                "pts_mismatch", index)
        require(all(source[key] == witness[key] == annotation[key]
                    for key in ("png_sha256", "rgb_sha256")), "occurrence_digest", index)
    require(len(occurrences) == len(frames) == len(notes), "occurrence_count",
            min(len(occurrences), len(frames), len(notes)))


def _stage_recording(root_fd, staging, clip, recording_sha):
    recording = staging / "recording"
    recording.mkdir()
    (recording / "artifacts").mkdir()
    expected = set(W1_RECORDS) | {
        f"artifacts/{witness['png_sha256']}.png" for witness in clip["occurrences"]
    }
    artifacts = clip["artifacts"]
    require(set(artifacts) == expected, "recording_artifacts")
    require(all(name in W1_RECORDS or re.fullmatch(r"artifacts/[a-f0-9]{64}\.png", name)
                for name in artifacts), "recording_locator")
    require(artifacts["refs.json"] == recording_sha, "foreign_recording")
    for name, sha in artifacts.items():
        limit = 4 << 20 if name.startswith("artifacts/") else MAX_RECORD
        raw = read_pinned(root_fd, f"recording/{name}", limit, sha)
        if name in W1_RECORDS:
            checked_json(raw, profile="R")
        else:
            guard(raw)
        (recording / name).write_bytes(raw)
    return recording


def _check_producers(root_fd, pin, clip, clip_bytes, scope_sha, recording_sha,
                     dependency_pins, admission_sha, preflight_sha):
    require(len(dependency_pins) <= 8192, "dependency_pins")
    checked_json(dependency_pins)
    media = Path(pin.root).absolute() / "clip.mkv"
    approval_bytes = read_pinned(root_fd, "approval.json", 8192, admission_sha, owner_controlled=True)
    approval = checked_json(approval_bytes)
    require(type(approval) is dict and approval.get("path") == str(media)
            and approval.get("scope") == "owned_synthetic_fixture"
            and approval.get("privacy_cleared") is True
            and approval.get("sha256") == clip["source_sha256"], "fixture_admission")
    clip_raw = read_pinned(root_fd, "clip.mkv", MAX_FIXTURE_CLIP, clip["source_sha256"])
    guard(clip_raw)
    require(len(clip_raw) == clip["source_bytes"], "recording_identity")
    scope = read_pinned(root_fd, "ui-state-fixture.json", MAX_RECORD, scope_sha)
    require(checked_json(scope)["refs_sha256"] == recording_sha, "foreign_recording")
    preflight = read_pinned(root_fd, OBS_PREFLIGHT, 8192, preflight_sha)
    checked_json(preflight)
    with TemporaryDirectory(prefix=".join-video-") as scratch:
        work = Path(scratch)
        retained = work / "obs"
        retained.mkdir()
        (retained / "clip_receipt.json").write_bytes(clip_bytes)
        (retained / OBS_PREFLIGHT).write_bytes(preflight)
        recording = _stage_recording(root_fd, retained, clip, recording_sha)
        approval_file = work / "approval.json"
        approval_file.touch(mode=0o600)
        approval_file.write_bytes(approval_bytes)
        dependencies = work / "dependencies.json"
        dependencies.write_bytes(dependency_pins)
        _run_producer("source.obs", [
            str(media), "--out", str(retained), "--fixture-admission", str(approval_file),
            "--privacy-state", str(media.with_name(PRIVACY_STATE)),
            "--dependency-pins", str(dependencies), "--sample",
            str(clip["stream"]["sample_period_ms"]), "--verify",
        ], work, "clip_readback")
        # This fixture profile has no tessdata. Its OCR degradation is reproducible.
        (recording / "ui-state-fixture.json").write_bytes(scope)
        output = work / "segment"
        _run_producer("segment", [
            str(recording / "frames.manifest.json"), "--out", str(output),
            "--fixture-scope-sha256", scope_sha, "--tessdata-dir", str(work / "no-tessdata"),
        ], work, "segment_readback")
        with directory(output) as fd:
            realized = read_child(fd, "segmentation.json", MAX_RECORD)
        require(digest(realized) == pin.sha256, "segment_readback")


def _overlaps(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def _timeline(root_fd, ui, annotations):
    width, height = ui["reference_size"]
    masks = [row["bbox"] for row in ui["unavailable_regions"]]
    rows = ui["frames"]
    gaps = {}
    for gap in ui["clock_gaps"]:
        if gap["kind"] in {"sampling_gap", "repeated_pts"}:
            gaps[gap["after_index"]] = gap["kind"]
    for index, row in enumerate(rows):
        if row["change"] and row["change"].get("owner_gap"):
            gaps[index] = "privacy_hold"
    previous = -1
    for hold in annotations["holds"]:
        before, after = hold["before"], hold["after"]
        require(previous < before and before + 1 == after < len(rows), "hold_extent")
        gaps[after] = "privacy_hold"
        previous = before

    timeline = []
    labels_by_region = {}
    for index, (annotation, frame) in enumerate(zip(annotations["occurrences"], rows, strict=True)):
        witness = frame["source"]
        visible = annotation["visible"]
        if visible is not None:
            x, y, w, h = visible["bbox"]
            require(w > 0 and h > 0 and x + w <= width and y + h <= height,
                    "visible_extent", index)
            if any(_overlaps(visible["bbox"], mask) for mask in masks):
                visible = None
            else:
                sha = witness["png_sha256"]
                png = read_pinned(root_fd, f"recording/artifacts/{sha}.png", 4 << 20, sha)
                with Image.open(BytesIO(png), formats=["PNG"]) as image:
                    require(image.mode == "RGB" and image.size == (width, height),
                            "visible_extent", index)
                    region = digest(image.crop((x, y, x + w, y + h)).tobytes())
                require(region == visible["rgb_sha256"], "visible_digest", index)
                label = labels_by_region.setdefault((w, h, region), visible["label"])
                require(label == visible["label"], "contradictory_label", index)
        timeline.append({**annotation, "visible": visible, "duplicate_of": witness["duplicate_of"],
                         "gap_before": gaps.get(index), "screen_id": frame["screen"]["screen_id"],
                         "degraded_reasons": frame["screen"]["degraded_reasons"]})
    return timeline


def reopen_video(pin, recording_sha, clip_sha, scope_sha, annotation_sha, dependency_pins,
                 admission_sha, preflight_sha):
    require(all(is_sha256(sha) for sha in
                (recording_sha, clip_sha, scope_sha, annotation_sha, admission_sha))
            and type(dependency_pins) is bytes, "video_pins_required")
    with directory(pin.root) as root_fd:
        annotations = _parent(root_fd, "annotations", annotation_sha)
        require(annotations["recording_sha256"] == recording_sha, "foreign_recording")
        # Check the sealed parent even for an archive that predates mandatory OBS preflight.
        ui_bytes = read_pinned(root_fd, "segmentation.json", MAX_RECORD, pin.sha256)
        require(is_sha256(preflight_sha), "video_pins_required")
        ui = checked_json(ui_bytes, profile="R")
        clip_bytes = read_pinned(root_fd, "clip_receipt.json", MAX_RECORD, clip_sha)
        clip = checked_json(clip_bytes, profile="R")
        try:
            require(clip["schema"] == "rea.obs_clip_receipt/v1" and clip["status"] == "OK"
                    and clip["origin"] == "private" and clip["profile"] == "offline_fixture"
                    and clip["promotion"] is False, "clip_contract")
            require(ui["schema"] == "rea.segmentation/v1" and ui["status"] == "fixture_candidate"
                    and ui["origin"] == "fixture" and ui["visibility"] == "private"
                    and ui["promotion"] is False and ui["fixture_scope_sha256"] == scope_sha,
                    "segment_contract")
            stream = clip["stream"]
            geometry = [stream["width"], stream["height"]]
            require(all(type(side) is int and 0 < side <= MAX_SIDE for side in geometry),
                    "recording_extent")
            require(clip["source_sha256"] == annotations["source_sha256"] == ui["video_sha256"]
                    and stream["stream_index"] == annotations["stream"]
                    and stream["time_base"] == ui["time_base"] and geometry == ui["reference_size"],
                    "recording_identity")
            _check_occurrences(clip, ui, annotations)
            _check_producers(root_fd, pin, clip, clip_bytes, scope_sha, recording_sha,
                             dependency_pins, admission_sha, preflight_sha)
            timeline = _timeline(root_fd, ui, annotations)
        except Refusal:
            raise
        except (KeyError, TypeError, IndexError, OSError, ValueError, RecursionError):
            raise Refusal("recording_readback") from None
    identity = {key: annotations[key] for key in ("workflow", "source_sha256", "recording_sha256",
                                                  "session", "generation", "stream")}
    return {**identity, "time_base": stream["time_base"], "geometry": geometry, "timeline": timeline,
            "segmentation_schema": ui["schema"], "segmentation_sha256": pin.sha256,
            "unavailable_regions": ui["unavailable_regions"], "clip_receipt_sha256": clip_sha,
            "unavailable": clip["unavailable"]}


def _fixture_facts(raw, package):
    member = next((row["range"] for row in package["inventory"]["members"]
                   if row["member_id"] == "workflow.js" and row["status"] == "selected"), None)
    if member is None:
        return []
    start, length = member["offset"], member["length"]
    facts, handlers = [], {}
    offset = 0
    for line in raw[start:start + length].splitlines(keepends=True):
        statement = line.removesuffix(b"\n")
        for kind, pattern, fields in _JS:
            match = pattern.fullmatch(statement)
            if match is None:
                continue
            values = {field: decode_json(value, profile="S") if field.endswith("_bbox")
                      else value.decode("ascii")
                      for field, value in zip(fields, match.groups(), strict=True)}
            if kind == "ipc_handler":
                handlers[offset, values["channel"]] = values["to_label"]
            elif offset == 0:
                # The authored route declaration is the first statement of this fixture member.
                facts.append({"kind": kind, **values, "source": {
                    "member_id": "workflow.js", "member_sha256": member["sha256"],
                    "member_offset": offset, "range": {
                        "offset": start + offset, "length": len(statement),
                        "sha256": digest(statement),
                    },
                }})
        offset += len(line)

    kinds = {"ipcRenderer.invoke": "ipc_call", "ipcMain.handle": "ipc_handler",
             "ipcMain.handleOnce": "ipc_handler"}
    for row in package["static_facts"]:
        if row["kind"] != "ipc" or row["operation"] not in kinds:
            continue
        kind = kinds[row["operation"]]
        channel, source = row["value"], row["source"]
        fact = {"kind": kind, "channel": channel, "source": source}
        if kind == "ipc_handler":
            fact["to_label"] = (handlers.get((source["member_offset"], channel))
                                if source["member_id"] == "workflow.js" else None)
        facts.append(fact)
    return facts


def reopen_package(pin, package_sha, workflow_members, source_maps):
    require(is_sha256(package_sha), "package_pin_required")
    with directory(pin.root) as root_fd:
        receipt = read_pinned(root_fd, "package.receipt.json", MAX_RECORD, pin.sha256)
        checked_json(receipt)
        raw = read_pinned(root_fd, "app.asar", MAX_PACKAGE, package_sha)
        guard(raw)
    try:
        package = verify_package_receipt(
            Path(pin.root) / "app.asar", package_sha256=package_sha, workflow_members=workflow_members,
            mode="offline_fixture", receipt_bytes=receipt, receipt_sha256=pin.sha256,
            source_maps=source_maps,
        )
    except PackageRefusal as error:
        raise Refusal(error.code) from None
    return {**package, "build_sha256": package_sha, "facts": _fixture_facts(raw, package)}
