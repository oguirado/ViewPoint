"""Acquire P2 loss proportions from independent, RAM-only fixtures.

The selected arm labels the checked-out implementation. --variant optionally
binds a tracked adapter source file as provenance for that implementation.
"""

import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import stat
import struct
import subprocess
import sys
import tempfile
import time
from typing import NamedTuple
import zlib

import numpy as np

from eval.identity_probe import collect_identity
from eval.p2_loss.fixtures import HEIGHT, WIDTH, Fixture, fake_tesseract, make_roster, rgb
from eval.p2_loss.sink_probe import ATTEMPTS, FAILURES
from eval.p2_loss.verify import (
    check_artifacts,
    crop_inventory,
    is_canonical_crop,
    open_prior_crops,
    snapshot_tree,
    unexpected_in_snapshot,
    verify_fixture,
)
from vadapt import ramws, rtring
from visioncore import canon, params
from visioncore.decode import encode_png
from visioncore.errors import VqaError

_ROOT = Path(__file__).resolve().parents[2]
_ROUTES = ("cli/raw", "vserve/raw", "vserve/png", "vserve/leased_ring")
_ARMS = ("A", "B", "never-B")
_MIN_BLOCKS = 10
_CONTROLS = {
    "empty_marks.marks",
    "unchanged_diff.changed_regions",
    "unchanged_diff.crops",
    "unchanged_diff.stale_crop_files",
}
_FOREIGN_AGE_SECONDS = 3600
_CONTRACT_MODE = "hard_gate_no_rows"
_RULE_2B_ASYMMETRY = (
    "Non-canonical foreign-file loss is measured in the 24 per-block "
    "<route>/<fixture>.foreign_files_removed strata (denominator 5); "
    "isolated caller-contract probes (counts 0, 4->0, 8->4) include "
    "canonical crop_N.png caller names outside each call's emitted "
    "range and fail closed with E_GATE (rc=5, 0 rows emitted) on any "
    "identity, timestamp, link-count or content change so legacy "
    "stale_crop_files denominators stay unchanged."
)
_SCAN_DIR_FLAGS = (
    os.O_RDONLY
    | os.O_DIRECTORY
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_CLOEXEC", 0)
)


class FileStamp(NamedTuple):
    dev: int
    ino: int
    mode: int
    mtime_ns: int
    ctime_ns: int
    sha256: str

    def stat_key(self):
        return (self.dev, self.ino, self.mode, self.mtime_ns)


def _foreign_png():
    image = encode_png(np.full((2, 2, 3), (19, 83, 171), dtype=np.uint8))
    # A caller text chunk distinguishes this fixture from the product encoders,
    # even if they encode pixels identical to the ones above.
    text = b"tEXtOwner\0P2 foreign fixture"
    chunk = struct.pack(">I", len(text) - 4) + text + struct.pack(">I", zlib.crc32(text))
    return image[:-12] + chunk + image[-12:]


_FOREIGN_PNG = _foreign_png()
_FOREIGN_FILES = {
    "notes-{fixture}.txt": b"P2 foreign notes\n",
    # Exercise increasingly broad crop patterns outside the canonical inventory.
    "crop_foreign_{fixture}_0.png": _FOREIGN_PNG,
    "crop_0_{fixture}.png": _FOREIGN_PNG,
    "crop_0{slot}.png": _FOREIGN_PNG,
    "foreign-{fixture}/notes.txt": b"P2 foreign nested notes\n",
}
_CONTRACT_COUNTS = (0, 4, 8)
_FOREIGN_CROP_FILES = {
    "crop_0.png": _FOREIGN_PNG,
    "crop_4.png": _FOREIGN_PNG,
    "crop_7.png": _FOREIGN_PNG,
    "crop_8.png": _FOREIGN_PNG,
    "crop_99.png": _FOREIGN_PNG,
    "crop_00.png": _FOREIGN_PNG,
    "notes.txt": b"P2 caller contract notes\n",
    "foreign/notes.txt": b"P2 caller nested contract notes\n",
}
_RING_LEASE = "0" * 32
_RING_GENERATION = 1
_ENTRY = (
    "import runpy, sys; root, module = sys.argv[1:3]; sys.path.insert(0, root); "
    "sys.argv = [module] + sys.argv[3:]; runpy.run_module(module, run_name='__main__')"
)


def _environment(root, worker):
    return dict(PATH=str(root) + os.pathsep + os.defpath, TMPDIR=tempfile.gettempdir(),
                LC_ALL="C.UTF-8", PYTHONSAFEPATH="1", PYTHONNOUSERSITE="1",
                PYTHONDONTWRITEBYTECODE="1",
                VE_P2_LOSS_PATH=str(root / f"{worker}.loss.jsonl"),
                VE_DIFF_STAGE_PATH=str(root / f"{worker}.stages.jsonl"))


def _command(module, *args):
    return [sys.executable, "-I", "-B", "-c", _ENTRY, str(_ROOT), module, *args]


def request_for(fixture, root, request_id):
    request = dict(request_id=request_id, frame_raw=fixture.raw())
    if fixture.measure_marks:
        request.update(marks_out=str(root / f"{fixture.name}-marks.png"), ocr_marks=bool(fixture.ocr))
    if fixture.ocr:
        request["tessdata_dir"] = str(fixture.frame.parent / fixture.name)
    if fixture.previous is not None:
        request.update(prev_raw=fixture.raw(previous=True), crop_dir=str(root))
    return request


def cli_args(request):
    args = ["--json"]
    for field in ("frame_raw", "prev_raw"):
        if field in request:
            raw = request[field]
            args.extend(["--" + field.replace("_", "-"),
                         f"{raw['path']},{raw['width']},{raw['height']}"])
    for field in ("frame", "prev", "marks_out", "crop_dir"):
        if field in request:
            args.extend(["--" + field.replace("_", "-"), request[field]])
    if request.get("ocr_marks"):
        args.append("--ocr-marks")
    return args


def _dir_file_tuple(path):
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise ValueError(f"{path}: expected single-link regular file")
    return (st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _png_request(request, fixture, expected_block_files=None):
    for field, frame in (("frame", fixture.frame), ("prev", fixture.previous)):
        if frame is not None:
            path = frame.with_suffix(".png")
            if not path.exists():
                path.write_bytes(encode_png(rgb(frame)))
                if expected_block_files is not None:
                    expected_block_files[path.name] = _dir_file_tuple(path)
            del request[field + "_raw"]
            request[field] = str(path)


def _ring_request(request, fixture, ring):
    ref = dict(path=str(ring.path), lease=_RING_LEASE, generation=_RING_GENERATION)
    if fixture.previous is not None:
        request["prev_ring"] = dict(ref, index=ring.publish(rgb(fixture.previous)))
        del request["prev_raw"]
    request["ring"] = dict(ref, index=ring.publish(rgb(fixture.frame)))
    del request["frame_raw"]


class Measurements:
    """Read live sidecar and sink increments at each request boundary."""

    def __init__(self, env):
        self.sidecar = Path(env["VE_P2_LOSS_PATH"])
        self.stage_file = Path(env["VE_DIFF_STAGE_PATH"])
        self.offsets = {}
        self.snapshots = {}

    def _read(self, path):
        if not path.exists():
            return []
        with path.open(encoding="utf-8") as file:
            file.seek(self.offsets.get(path, 0))
            rows = [json.loads(line) for line in file]
            self.offsets[path] = file.tell()
        return rows

    def _delta(self, row):
        epoch = (row["pid"], row["epoch"])
        values = tuple(row[key] for key in ("attempted", "written", "dropped"))
        if any(type(n) is not int or n < 0 for n in values) or values[0] != sum(values[1:]):
            raise ValueError("unreconciled diff-stage sink snapshot")
        previous = self.snapshots.get(epoch, (0, 0, 0))
        delta = [current - before for current, before in zip(values, previous, strict=True)]
        if min(delta) < 0:
            raise ValueError("diff-stage sink counters regressed")
        self.snapshots[epoch] = values
        return delta

    def collect(self, *, described=False, attempted=0):
        observation = None
        sink_pids = set()
        attempts = written = dropped = 0
        for row in self._read(self.sidecar):
            if (row["schema"] != "vqa.lv-p2-sidecar/v1"
                    or any(type(row[key]) is not int or row[key] <= 0 for key in ("pid", "epoch"))):
                raise ValueError("invalid P2 sidecar record")
            if row["kind"] == "describe" and described and observation is None:
                observation = row
            elif row["kind"] == "diff_stage_sink":
                pre, post, lost = self._delta(row)
                attempts += pre
                written += post
                dropped += lost
                if pre:
                    sink_pids.add((row["pid"], row["epoch"]))
            else:
                raise ValueError("unexpected P2 sidecar record")
        if described and observation is None:
            raise ValueError("missing P2 describe observation")
        expected_pids = {(observation["pid"], observation["epoch"])} if attempted else set()
        if attempts != attempted or sink_pids != expected_pids:
            raise ValueError("diff-stage sink attempts do not match the describe epoch")
        actual = self._read(self.stage_file)
        if len(actual) != written or any(
                row["schema"] != "toro.external.stage/v1" or row["stage"] != "diff_result_ready"
                or row["pid"] != observation["pid"] for row in actual):
            raise ValueError("diff-stage rows do not reconcile with the sink snapshots")
        return observation, (dropped, attempts)


def _run_cli(request, env):
    if "tessdata_dir" in request:
        env = dict(env, TESSDATA_PREFIX=request["tessdata_dir"])
    reply = subprocess.run(_command("vadapt.cu_describe", *cli_args(request)),
                           cwd=_ROOT, env=env, check=True, stdout=subprocess.PIPE, timeout=30)
    return json.loads(reply.stdout)


def _run_warm(server, request):
    server.stdin.write(canon.dumps(request).encode("utf-8"))
    server.stdin.flush()
    if not select.select([server.stdout], [], [], 30)[0]:
        raise TimeoutError("warm vserve reply timed out")
    reply = json.loads(server.stdout.readline())
    if reply["schema"] != "ve.vserve.reply/v1" or not reply["ok"] or reply["request_id"] != request["request_id"]:
        raise ValueError(f"unexpected warm vserve reply {reply['code']}")
    return reply["result"]


@contextmanager
def _warm_server(env):
    with subprocess.Popen(_command("vadapt.vserve"), cwd=_ROOT, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as server:
        try:
            yield server
            server.stdin.close()
            if server.wait(timeout=30):
                raise ValueError("warm vserve failed at shutdown")
        finally:
            if server.poll() is None:
                server.kill()


def _proportion(block, fixture_sha, stratum, arm, loss, *, cli=False):
    numerator, denominator = loss
    return dict(schema="vqa.lv-p2-block/v1", producer_id="lv-ve-cli" if cli else "lv-ve-vserve",
                block_id=block, fixture_sha256=fixture_sha, stratum=stratum, arm=arm,
                numerator=numerator, denominator=denominator, excluded=0)


def _file_stamp(path, expected_digest=None):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"{path}: expected single-link regular file")
    digest = sha256(path.read_bytes()).hexdigest()
    if expected_digest is not None and digest != expected_digest:
        raise ValueError(f"{path}: planted file digest mismatch")
    return FileStamp(info.st_dev, info.st_ino, info.st_mode,
                     info.st_mtime_ns, info.st_ctime_ns, digest)


def _plant_files(root, files, past_ns):
    planted = {}
    for name, content in files.items():
        path = root / name
        if path.parent != root:
            path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content)
        os.utime(path, ns=(past_ns, past_ns))
        if path.parent != root:
            os.utime(path.parent, ns=(past_ns, past_ns))
        planted[path] = _file_stamp(path, sha256(content).hexdigest())
    return planted


def _mid_crop_fixture(root, exact_crops):
    regions = exact_crops.regions[:4]
    tiles = [{(tx, ty) for tx in range(x // 16, (x + w + 15) // 16)
              for ty in range(y // 16, (y + h + 15) // 16)} for x, y, w, h in regions]
    if len(regions) != 4 or any(max(abs(ax - bx), abs(ay - by)) <= 1
                                for index, left in enumerate(tiles) for right in tiles[index + 1:]
                                for ax, ay in left for bx, by in right):
        raise ValueError("mid_crops requires 4 distinct, non-adjacent 16-px tile regions")
    frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    source = rgb(exact_crops.frame)
    for x, y, w, h in regions:
        frame[y:y+h, x:x+w] = source[y:y+h, x:x+w]
    path = root / "mid_crops.rgb"
    path.write_bytes(frame.tobytes())
    return Fixture("mid_crops", path, previous=exact_crops.previous, regions=regions, measure_marks=False)


def _plant_foreign_files(root, fixture, slot, past_ns):
    files = {name.format(fixture=fixture, slot=slot): content for name, content in _FOREIGN_FILES.items()}
    return _plant_files(root, files, past_ns)


def _file_changed(path, stamp):
    if path.parent.is_symlink():
        return True
    try:
        info = os.lstat(path)
    except OSError:
        return True
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or (info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns, info.st_ctime_ns)
            != (stamp.dev, stamp.ino, stamp.mode, stamp.mtime_ns, stamp.ctime_ns)):
        return True
    try:
        return sha256(path.read_bytes()).hexdigest() != stamp.sha256
    except OSError:
        return True


def _changed_files(planted):
    return {path for path, stamp in planted.items() if _file_changed(path, stamp)}


def _scan_flat_dir(directory):
    dir_fd = os.open(os.fspath(directory), _SCAN_DIR_FLAGS)
    files, dirs, other = {}, set(), set()
    try:
        with os.scandir(dir_fd) as entries:
            for entry in entries:
                st = os.stat(entry.name, dir_fd=dir_fd, follow_symlinks=False)
                if stat.S_ISDIR(st.st_mode):
                    dirs.add(entry.name)
                elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                    files[entry.name] = (st.st_dev, st.st_ino, st.st_mode,
                                         st.st_size, st.st_mtime_ns, st.st_ctime_ns)
                else:
                    other.add(entry.name)
    finally:
        os.close(dir_fd)
    return files, dirs, other


def _check_run_root(root, ring_census, active_block_name, allowed_root_files):
    files, dirs, other = _scan_flat_dir(root)
    expected_dirs = {"ring-workspace"}
    if active_block_name is not None:
        expected_dirs.add(active_block_name)
    unexpected = sorted(other | (dirs ^ expected_dirs) | (files.keys() - allowed_root_files))
    if unexpected:
        raise ValueError(f"unexpected run-root entries: {unexpected}")
    if ring_census is not None:
        ring_snap = snapshot_tree(root / "ring-workspace")
        if (ring_snap.other
                or {k: v[:3] for k, v in ring_snap.dirs.items()}
                != {k: v[:3] for k, v in ring_census.dirs.items()}
                or {k: (v.dev, v.ino, v.mode, v.nlink) for k, v in ring_snap.files.items()}
                != {k: (v.dev, v.ino, v.mode, v.nlink) for k, v in ring_census.files.items()}):
            raise ValueError("ring-workspace census changed during acquisition")


def _check_block_dir(data, expected_files, expected_dirs, ocr_censuses, *, hash_ocr=False):
    files, dirs, other = _scan_flat_dir(data)
    unexpected = sorted(other | (dirs ^ expected_dirs) | (files.keys() ^ expected_files.keys())
                        | {name for name in files.keys() & expected_files.keys()
                           if files[name] != expected_files[name]})
    if unexpected:
        raise ValueError(f"unexpected block-directory entries: {unexpected}")
    for name, expected_snap in ocr_censuses.items():
        if hash_ocr:
            if snapshot_tree(data / name).signature() != expected_snap.signature():
                raise ValueError(f"OCR fixture directory {name} changed during acquisition")
        else:
            sub_files, sub_dirs, sub_other = _scan_flat_dir(data / name)
            want_files = {
                rel: (s.dev, s.ino, s.mode, s.size, s.mtime_ns, s.ctime_ns)
                for rel, s in expected_snap.files.items()
            }
            if sub_other or sub_dirs or sub_files != want_files:
                raise ValueError(f"OCR fixture directory {name} changed during acquisition")


def _check_workspace_census(root, ring_census, allowed_root_files,
                            data, expected_files, expected_dirs, ocr_censuses,
                            *, hash_ocr=False):
    _check_block_dir(data, expected_files, expected_dirs, ocr_censuses, hash_ocr=hash_ocr)
    _check_run_root(root, ring_census, data.name, allowed_root_files)


def _collect_fixtures(root, seed, blocks, arm, identities, binary, contract_probe=None):
    initial_files, initial_dirs, initial_other = _scan_flat_dir(root)
    if initial_dirs or initial_other:
        raise ValueError("run root contains unexpected initial entries")
    allowed_root_files = set(initial_files) | {
        "cli.loss.jsonl", "cli.stages.jsonl", "vserve.loss.jsonl", "vserve.stages.jsonl",
    }
    cli_env = _environment(root, "cli")
    warm_env = _environment(root, "vserve")
    cli_log, warm_log = Measurements(cli_env), Measurements(warm_env)
    rows = []
    blocks_verified = probes_verified = steps_verified = 0
    with ExitStack() as stack:
        workspace = stack.enter_context(ramws.open_run(
            "p2", "acquire", 8 << 20, tool="p2", root=root / "ring-workspace"))
        ring = stack.enter_context(rtring.RingWriter(workspace, 2, WIDTH, HEIGHT))
        ring.path.parent.chmod(0o700)
        with ring.path.open("r+b") as stream:
            os.pwrite(stream.fileno(), struct.pack("<Q", _RING_GENERATION), rtring._GENERATION_OFF)
        ring_census = snapshot_tree(root / "ring-workspace")
        warm_env.update(VQA_VSERVE_RING_DIR=str(ring.path.parent), VQA_VSERVE_RING_LEASE=_RING_LEASE)
        past_ns = time.time_ns() - _FOREIGN_AGE_SECONDS * 10**9
        server = stack.enter_context(_warm_server(warm_env))
        _check_run_root(root, ring_census, None, allowed_root_files)
        request_id = 0

        def describe(route, fixture, destination, expected_block_files):
            nonlocal request_id
            cli = route.startswith("cli/")
            request_id += 1
            request = request_for(fixture, destination, request_id)
            if route == "vserve/png":
                _png_request(request, fixture, expected_block_files)
            elif route == "vserve/leased_ring":
                _ring_request(request, fixture, ring)
            attempted = int(fixture.previous is not None)
            result = _run_cli(request, cli_env) if cli else _run_warm(server, request)
            if not cli and attempted:
                request_id += 1
                _run_warm(server, dict(request_id=request_id, op="status"))
            log = cli_log if cli else warm_log
            observed, sink = log.collect(described=True, attempted=attempted)
            marks = Path(request["marks_out"]) if fixture.measure_marks else None
            return result, observed, sink, marks

        for block in range(blocks):
            with tempfile.TemporaryDirectory(prefix="block-", dir=root) as block_dir:
                data = Path(block_dir)
                roster = make_roster(data, seed, block)
                fixture_ids = {fixture.name: fixture.digest(seed, block) for fixture in roster}
                by_name = {fixture.name: fixture for fixture in roster}
                unchanged = by_name["unchanged_diff"]
                exact_crops = by_name["exact_crops"]
                mid_crops = _mid_crop_fixture(data, exact_crops)
                expected_block_files, ocr_dir_names, block_other = _scan_flat_dir(data)
                if block_other or ocr_dir_names != {f.name for f in roster if f.ocr}:
                    raise ValueError("unexpected initial block-directory layout")
                ocr_censuses = {name: snapshot_tree(data / name) for name in sorted(ocr_dir_names)}
                expected_block_dirs = set(ocr_dir_names)
                settled_dirs = {}
                contract_probes = ((0, (unchanged,)), (4, (mid_crops, unchanged)), (8, (exact_crops, mid_crops)))
                if identities is not None and block == 0:
                    synthetic = collect_identity(binary=binary, tessdata_dir=data / "ocr_under")
                    if Path(synthetic["ocr_binary_path"]) != binary:
                        raise ValueError("synthetic OCR binary path disagrees with the fixture")
                    synthetic["ocr_binary_path"] = binary.relative_to(root).as_posix()
                    identities["synthetic"] = synthetic
                _check_workspace_census(root, ring_census, allowed_root_files,
                                        data, expected_block_files, expected_block_dirs, ocr_censuses)
                for route in _ROUTES:
                    destination = data / route.replace("/", "-")
                    destination.mkdir()
                    expected_block_dirs.add(destination.name)
                    cli = route.startswith("cli/")
                    prior_files = {}
                    foreign_names = set()
                    canonical_meta = {}
                    last_snap = snapshot_tree(destination)
                    slot = 0
                    for fixture in roster:
                        if snapshot_tree(destination).signature() != last_snap.signature():
                            raise ValueError(f"{route}/{fixture.name}: route directory mutated before fixture")
                        attempted = fixture.previous is not None
                        planted = {}
                        with ExitStack() as step_stack:
                            if attempted:
                                prior, prior_fds = step_stack.enter_context(open_prior_crops(destination))
                                planted = _plant_foreign_files(destination, fixture.name, slot, past_ns + slot)
                                slot += 1
                                foreign_names.update(path.relative_to(destination).as_posix() for path in planted)
                            else:
                                prior, prior_fds = {}, None
                            result, observed, sink, marks = describe(route, fixture, destination, expected_block_files)
                            damaged = _changed_files(prior_files)
                            if damaged:
                                names = sorted(path.relative_to(destination).as_posix() for path in damaged)
                                raise ValueError(f"{route}/{fixture.name}: prior artifact changed or missing: {names}")
                            artifacts = check_artifacts(fixture, result, destination, marks, prior,
                                                        foreign_names=foreign_names, prior_fds=prior_fds)
                            losses = verify_fixture(fixture, result, observed, route, artifacts)
                            if marks is not None:
                                prior_files[marks] = _file_stamp(marks)
                                foreign_names.add(marks.relative_to(destination).as_posix())
                            if attempted:
                                damaged = _changed_files(planted)
                                prior_files.update((path, planted[path]) for path in planted.keys() - damaged)
                                foreign_names.difference_update(path.relative_to(destination).as_posix()
                                                                for path in damaged if not os.path.lexists(path))
                                losses["diff_stage_sink"] = sink
                                losses["foreign_files_removed"] = (len(damaged), len(planted))
                            last_snap = snapshot_tree(destination)
                            current_canonical = {name: entry.metadata() for name, entry in last_snap.files.items()
                                                 if is_canonical_crop(name)}
                            litter = unexpected_in_snapshot(last_snap, set(current_canonical) | foreign_names)
                            if litter:
                                raise ValueError(f"{route}/{fixture.name}: unexpected route artifacts: {litter}")
                            if attempted:
                                if len(current_canonical) != artifacts[1]:
                                    raise ValueError(f"{route}/{fixture.name}: canonical crop count changed after check")
                                canonical_meta = current_canonical
                            elif current_canonical != canonical_meta:
                                raise ValueError(f"{route}/{fixture.name}: canonical crop set changed outside diff fixture")
                            _check_workspace_census(root, ring_census, allowed_root_files,
                                                    data, expected_block_files, expected_block_dirs, ocr_censuses)
                        rows.extend(_proportion(block, fixture_ids[fixture.name],
                                                f"{route}/{fixture.name}.{metric}", arm, loss, cli=cli)
                                    for metric, loss in losses.items())
                    settled_dirs[destination] = (last_snap, set(canonical_meta),
                                                 set(canonical_meta) | set(foreign_names), dict(prior_files))
                    # Exercise 0-crop, mid-count (4-crop) and full-cap (8-crop)
                    # requests in isolated directories so caller-owned files
                    # outside each invocation's output contract are checked
                    # without changing the legacy stale-crop denominators.
                    for count, steps in contract_probes:
                        probe = destination.with_name(f"{destination.name}-crop-contract-{count}")
                        probe.mkdir()
                        expected_block_dirs.add(probe.name)
                        caller_files = _plant_files(probe, _FOREIGN_CROP_FILES, past_ns)
                        non_canonical = ({path.relative_to(probe).as_posix() for path in caller_files}
                                         - crop_inventory(probe).keys())
                        owned = set()
                        protected = dict(caller_files)
                        probe_snap = snapshot_tree(probe)
                        probe_canonical = set()
                        for step in steps:
                            if snapshot_tree(probe).signature() != probe_snap.signature():
                                raise ValueError(f"{route}/{step.name}: contract probe directory mutated before step")
                            with open_prior_crops(probe) as (prior, prior_fds):
                                result, observed, _, marks = describe(route, step, probe, expected_block_files)
                                emitted = min(len(result.get("crops", ())), len(step.regions))
                                owned.update(f"crop_{index}.png" for index in range(emitted))
                                protected = {path: stamp for path, stamp in caller_files.items()
                                             if path.relative_to(probe).as_posix() not in owned}
                                damaged = _changed_files(protected)
                                if damaged:
                                    names = sorted(path.relative_to(probe).as_posix() for path in damaged)
                                    raise ValueError(
                                        f"{route}/{step.name}: crop contract artifacts changed or missing: {names}")
                                artifacts = check_artifacts(step, result, probe, marks, prior,
                                                            foreign_names=non_canonical, prior_fds=prior_fds)
                                verify_fixture(step, result, observed, route, artifacts)
                                probe_snap = snapshot_tree(probe)
                                probe_canonical = {name for name in probe_snap.files if is_canonical_crop(name)}
                                if (len(probe_canonical) != artifacts[1]
                                        or unexpected_in_snapshot(probe_snap, probe_canonical | non_canonical)):
                                    raise ValueError(f"{route}/{step.name}: contract probe directory mutated after check")
                                _check_workspace_census(root, ring_census, allowed_root_files,
                                                        data, expected_block_files, expected_block_dirs, ocr_censuses)
                                steps_verified += 1
                        settled_dirs[probe] = (probe_snap, set(probe_canonical),
                                               probe_canonical | non_canonical, dict(protected))
                        probes_verified += 1
                _check_workspace_census(root, ring_census, allowed_root_files,
                                        data, expected_block_files, expected_block_dirs, ocr_censuses, hash_ocr=True)
                if len(settled_dirs) != len(_ROUTES) * (1 + len(_CONTRACT_COUNTS)):
                    raise ValueError("incomplete per-block directory sweep")
                for dir_path, (expected_snap, expected_canonical, expected_allowed, expected_protected) in settled_dirs.items():
                    final_snap = snapshot_tree(dir_path)
                    if (final_snap.signature() != expected_snap.signature()
                            or unexpected_in_snapshot(final_snap, expected_allowed)
                            or {name for name in final_snap.files if is_canonical_crop(name)} != expected_canonical
                            or _changed_files(expected_protected)):
                        raise ValueError(f"{dir_path.name}: directory mutated before block sweep")
                blocks_verified += 1
    warm_log.collect()
    _check_run_root(root, None, None, allowed_root_files)
    if any((root / "ring-workspace").iterdir()):
        raise ValueError("ring-workspace not empty after teardown")
    if contract_probe is not None:
        contract_probe.update(
            mode=_CONTRACT_MODE,
            rule_2b_asymmetry=_RULE_2B_ASYMMETRY,
            counts=list(_CONTRACT_COUNTS),
            routes=list(_ROUTES),
            blocks_verified=blocks_verified,
            probes_verified=probes_verified,
            steps_verified=steps_verified,
            caller_files_sha256={
                name: sha256(content).hexdigest()
                for name, content in _FOREIGN_CROP_FILES.items()
            },
            caller_files_damaged=0,
            emits_rows=False,
            violation_code="E_GATE",
            violation_rc=5,
        )
    return rows


def acquire(seed, blocks, arm="A", *, identities=None, contract_probe=None):
    if blocks <= 0 or arm not in _ARMS:
        raise ValueError("positive block count and a valid arm required")
    ram = Path("/dev/shm/vqa-cu")
    ram.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="p2-", dir=ram) as directory:
        root = Path(directory)
        binary = fake_tesseract(root)
        rows = _collect_fixtures(root, seed, blocks, arm, identities, binary, contract_probe)
        env = _environment(root, "probe")
        del env["VE_DIFF_STAGE_PATH"]
        probes = subprocess.check_output(_command("eval.p2_loss.sink_probe", str(root), str(blocks)),
                                         cwd=_ROOT, env=env, timeout=30 + 5 * blocks)
        for block, line in zip(range(blocks), probes.splitlines(), strict=True):
            results = json.loads(line)
            for failure in FAILURES:
                fixture_sha = canon.sha256_obj(dict(seed=seed, block=block, failure=failure, attempts=ATTEMPTS))
                rows.append(_proportion(block, fixture_sha, f"sink_probe/{failure}.diff_stage_sink",
                                        arm, results[failure]))
        return rows


def _git(*args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(_ROOT), *args], env=env)


def _commit():
    if _git("status", "--porcelain=v1", "--untracked-files=all").strip():
        raise ValueError("acquisition requires clean tracked and untracked files")
    return _git("rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()


def _variant(value):
    if value is None:
        return "not_applicable", "not_applicable"
    path = Path(value)
    if (path.is_absolute() or ".." in path.parts or path.suffix != ".py"
            or not path.is_relative_to("vadapt") or (_ROOT / path).resolve() != _ROOT / path):
        raise ValueError("--variant must name a tracked vadapt Python source file")
    return path.as_posix(), sha256(_git("show", f"HEAD:{path.as_posix()}")).hexdigest()


def _run_params(args):
    variant, variant_sha = _variant(args.variant)
    return dict(blocks=args.blocks, cpus=sorted(os.sched_getaffinity(0)), routes=list(_ROUTES),
                width=WIDTH, height=HEIGHT, replays=1, bytecode=False, seed=args.seed, arm=args.arm,
                variant=variant, variant_sha256=variant_sha,
                foreign_files={name: sha256(content).hexdigest() for name, content in _FOREIGN_FILES.items()},
                foreign_file_age_seconds=_FOREIGN_AGE_SECONDS,
                foreign_crop_contract={name: sha256(content).hexdigest()
                                       for name, content in _FOREIGN_CROP_FILES.items()},
                foreign_crop_contract_counts=list(_CONTRACT_COUNTS),
                foreign_crop_contract_mode=_CONTRACT_MODE,
                visioncore_params_sha256=params.params_sha256())


def _coverage(rows, blocks):
    coverage = Counter()
    seen = set()
    for row in rows:
        block = row["block_id"]
        if type(block) is not int or not 0 <= block < blocks:
            raise ValueError(f"invalid block ID {block!r}")
        key = (row["stratum"], block)
        if key in seen:
            raise ValueError(f"duplicate block row {key}")
        seen.add(key)
        coverage[row["stratum"]] += int(row["denominator"] > 0)
    if not coverage or len(seen) != len(coverage) * blocks:
        raise ValueError("missing block rows")
    controls = []
    for stratum, positives in coverage.items():
        control = stratum.split("/", 2)[-1] in _CONTROLS
        if control and positives == 0:
            controls.append(stratum)
        elif positives < _MIN_BLOCKS:
            raise ValueError(f"{stratum}: insufficient positive-denominator blocks")
    return dict(sorted(coverage.items())), sorted(controls)


def _publish(output, receipt_path, data, receipt):
    for target in (output, receipt_path):
        if target.is_symlink() or (target.exists() and not stat.S_ISREG(target.stat().st_mode)):
            raise ValueError(f"not a regular publication target: {target}")
    with tempfile.TemporaryDirectory(prefix="p2-publication-") as directory:
        staging = Path(directory)
        staged_output, staged_receipt = staging / "blocks", staging / "receipt"
        staged_output.write_bytes(data)
        staged_receipt.write_text(canon.dumps(receipt), encoding="utf-8")
        backup = staging / "backup"
        if output.exists():
            os.link(output, backup)
        os.replace(staged_output, output)
        try:
            os.replace(staged_receipt, receipt_path)
        except OSError:
            if backup.exists():
                os.replace(backup, output)
            else:
                output.unlink()
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--blocks", type=int, default=_MIN_BLOCKS)
    parser.add_argument("--arm", choices=_ARMS, required=True)
    parser.add_argument("--variant")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.blocks < _MIN_BLOCKS:
        parser.error(f"--blocks must be at least {_MIN_BLOCKS}")
    if args.output.resolve() == args.receipt.resolve():
        parser.error("--output and --receipt must be distinct")
    try:
        commit = _commit()
        run_params = _run_params(args)
        identities = dict(host=collect_identity())
        contract_probe = {}
        rows = acquire(args.seed, args.blocks, args.arm, identities=identities, contract_probe=contract_probe)
        expected_steps_per_route = sum(2 if count else 1 for count in _CONTRACT_COUNTS)
        if (commit != _commit() or set(identities) != {"host", "synthetic"}
                or any(identity["ve_commit"] != commit or identity["ve_worktree_state"] != "clean"
                       or identity["schema"] != "vqa.measurer-identity/v1"
                       or identity["params_sha256"] != run_params["visioncore_params_sha256"]
                       for identity in identities.values())
                or contract_probe.get("mode") != _CONTRACT_MODE
                or contract_probe.get("counts") != list(_CONTRACT_COUNTS)
                or contract_probe.get("routes") != list(_ROUTES)
                or contract_probe.get("blocks_verified") != args.blocks
                or contract_probe.get("probes_verified") != args.blocks * len(_ROUTES) * len(_CONTRACT_COUNTS)
                or contract_probe.get("steps_verified") != args.blocks * len(_ROUTES) * expected_steps_per_route
                or contract_probe.get("caller_files_sha256") != run_params["foreign_crop_contract"]
                or contract_probe.get("caller_files_damaged") != 0
                or contract_probe.get("emits_rows") is not False):
            raise ValueError("checkout identity or contract probe outcome could not be verified")
        coverage, controls = _coverage(rows, args.blocks)
        data = "".join(map(canon.dumps, rows)).encode("utf-8")
        receipt = dict(schema="vqa.lv-p2-acquisition-receipt/v1", output_sha256=sha256(data).hexdigest(),
                       commit=commit, arm=args.arm, seed=args.seed, row_count=len(rows), params=run_params,
                       params_sha256=canon.sha256_obj(run_params),
                       visioncore_params_sha256=run_params["visioncore_params_sha256"],
                       measurer_identity=identities,
                       foreign_crop_contract_probe=contract_probe,
                       semantic_parity="not_applicable" if args.arm == "A" else "not_checked",
                       positive_denominator_blocks=coverage, zero_denominator_control_strata=controls,
                       null_reasons={key: "not_applicable" for key, value in run_params.items() if value is None})
        _publish(args.output, args.receipt, data, receipt)
        print(canon.dumps(receipt), end="")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, VqaError, ramws.RamError) as exc:
        print(canon.dumps(dict(code="E_GATE", detail=str(exc), rc=5)), end="")
        return 5
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
