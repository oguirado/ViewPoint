"""Supply the pinned Tools test archive from a checkout or verified archive."""

import hashlib
import os
from pathlib import Path
import subprocess

PINNED_TOOLS_COMMIT = "8a00cea74ce8bdd4032d0bc30b86c0c076221208"
PINNED_TOOLS_ARCHIVE_SHA256 = "fc60edc043cdbbd8ef72f32b4083dc4eaf457df68a71559b6290edcdfefdd10f"


def read_pinned_tools_archive(tools_repo=None):
    repo = tools_repo or os.environ.get("VP_TOOLS_REPO")
    archive = os.environ.get("VP_TOOLS_ARCHIVE_FILE")
    if tools_repo is None and archive:
        data = Path(archive).read_bytes()
    elif repo:
        command = ["git", "-C", str(repo)]
        revision = subprocess.check_output(
            [*command, "rev-parse", "--verify", f"{PINNED_TOOLS_COMMIT}^{{commit}}"],
            text=True, timeout=15,
        ).strip()
        if revision != PINNED_TOOLS_COMMIT:
            raise ValueError("Tools checkout does not resolve the pinned revision")
        data = subprocess.check_output([*command, "archive", PINNED_TOOLS_COMMIT], timeout=15)
    else:
        raise ValueError("Set VP_TOOLS_REPO or VP_TOOLS_ARCHIVE_FILE to supply the pinned Tools fixture")

    if hashlib.sha256(data).hexdigest() != PINNED_TOOLS_ARCHIVE_SHA256:
        raise ValueError("Tools fixture archive digest mismatch")
    return data
