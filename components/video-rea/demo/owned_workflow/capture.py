# SPDX-License-Identifier: AGPL-3.0-only
"""Build an owned zipapp and capture its output at a fixed fixture cadence."""

import fcntl
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
import zipapp

from source.records import canonical, digest
from source.timeline import read_regular
from workflow_graph.evidence import pinned, require

from .package_facts import MAX_SOURCE, MEMBER


SURFACE = Path(__file__).resolve().parent
COMPONENT = SURFACE.parents[1]
APPLICATION = SURFACE / "application" / MEMBER
RENDERER_VERSION = "10.2.0"
SIZE = (160, 96)
FRAME_BYTES = SIZE[0] * SIZE[1] * 4
PERIOD_MS = 200
START_PTS = 1000
TIME_BASE = {"numerator": 1, "denominator": 1000}
MAX_INPUTS = 32
CAPTURE_SCHEMA = "rea.owned_workflow.capture/v1"
CAPTURE = "capture.json"
PARENT = "parent.mkv"
FFMPEG = ("/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-filter_threads", "1",
          "-filter_complex_threads", "1")


def run(*argv, **kwargs):
    result = subprocess.run(argv, cwd=COMPONENT, capture_output=True, timeout=45, **kwargs)
    require(result.returncode == 0,
            f"{Path(argv[0]).name} refused: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def module(name, *argv):
    return run(sys.executable, "-B", "-m", name, *argv)


def build_archive(directory, source=APPLICATION):
    with TemporaryDirectory(prefix=".build-", dir=directory) as temporary:
        staging = Path(temporary)
        member = staging / MEMBER
        member.write_bytes(read_regular(source, MAX_SOURCE))
        os.utime(member, (946684800, 946684800))
        # The stream target keeps the generated archive outside its own member set.
        archive = staging.parent / "owned.pyz"
        with archive.open("xb") as target:
            zipapp.create_archive(staging, target=target)
        sha256 = digest(archive.read_bytes())
        archive.rename(directory / f"{sha256}.pyz")
    return sha256


def archive_path(directory, sha256):
    return directory / f"{sha256}.pyz"


def launch(archive, actions):
    # The interpreter opens the sealed bytes that were hashed, even if the path is replaced.
    fd = os.memfd_create("owned-workflow.pyz", os.MFD_ALLOW_SEALING)
    try:
        with os.fdopen(os.dup(fd), "wb") as stream:
            stream.write(archive)
        seals = fcntl.F_SEAL_SEAL | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_WRITE
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
        return run(sys.executable, "-I", "-B", f"/proc/self/fd/{fd}", input=actions, pass_fds=(fd,))
    finally:
        os.close(fd)


def capture(directory, archive_sha256, actions):
    require(isinstance(actions, bytes) and 0 < len(actions) <= MAX_INPUTS, "invalid fixture input count")
    archive = pinned(archive_path(directory, archive_sha256), archive_sha256)
    require(len(archive) <= MAX_SOURCE, "owned archive exceeds fixture bound")
    raw = launch(archive, actions)
    require(len(raw) == (len(actions) + 1) * FRAME_BYTES, "incomplete application pixel stream")
    cadence = 1000 // PERIOD_MS
    run(
        *FFMPEG, "-f", "rawvideo", "-pixel_format", "bgra", "-video_size", f"{SIZE[0]}x{SIZE[1]}",
        "-framerate", str(cadence), "-i", "pipe:0", "-c:v", "ffv1", "-pix_fmt", "bgr0",
        "-threads", "1", "-output_ts_offset", f"{START_PTS}ms", directory / PARENT, input=raw,
    )
    frames = []
    for index, start in enumerate(range(0, len(raw), FRAME_BYTES)):
        frames.append({
            "pts": START_PTS + PERIOD_MS * index,
            "bgra_sha256": digest(raw[start:start + FRAME_BYTES]),
        })
    witness = {
        "schema": CAPTURE_SCHEMA, "origin": "fixture", "visibility": "private", "promotion": False,
        "archive_sha256": archive_sha256, "session": uuid4().hex, "epoch": 0,
        "renderer": {"name": "Pillow", "version": RENDERER_VERSION},
        "source": "zipapp_stdout_bgra", "size": list(SIZE), "time_base": TIME_BASE,
        "parent_sha256": digest((directory / PARENT).read_bytes()), "frames": frames,
    }
    data = canonical(witness)
    (directory / CAPTURE).write_bytes(data)
    return digest(data)
