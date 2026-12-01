"""Read immutable fixture pins from local Git objects."""

from hashlib import sha256
import os
from pathlib import Path
import re
from subprocess import CalledProcessError, run

from ..kernel.profiles import is_sha256
from ..measure_contract.contract import ContractError


def revision_file_sha256(root, revision, name):
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ContractError("invalid_source_revision")
    relative = Path(name)
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ContractError(f"invalid_revision_path: {name}")
    try:
        blob = run(
            ["git", "--no-replace-objects", "-C", str(root), "cat-file", "blob",
             f"{revision}^{{commit}}:./{relative.as_posix()}"],
            env={**os.environ, "GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1"},
            capture_output=True, check=True,
        ).stdout
    except (OSError, CalledProcessError) as exc:
        raise ContractError(f"revision_pin_unreadable: {root / name} at {revision}") from exc
    return sha256(blob).hexdigest()


def check_revision_pin(root, revision, name, pin):
    path = root / name
    if not is_sha256(pin):
        raise ContractError(f"invalid_file_pin: {path}")
    if revision_file_sha256(root, revision, name) != pin:
        raise ContractError(f"revision_pin_mismatch: {path} at {revision}")
