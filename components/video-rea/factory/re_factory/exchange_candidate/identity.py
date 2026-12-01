# SPDX-License-Identifier: AGPL-3.0-only
"""Compare the immutable v1 exchange surface with the overnight Git base."""

from pathlib import Path
import subprocess
import sys

from contracts.ext.verify import decode
from .validate import ExchangeRejected, GENERATION


BASE = "1d1665116fdca4ae09be34c9b28be398cdefabfc"
CONTRACTS = Path("components/video-rea/contracts")
GENERATION_PATH = CONTRACTS / "ext/generations" / GENERATION
PINS = (CONTRACTS / "PINS.json", CONTRACTS / "ext/PINS.json")
ADAPTER = Path("slot_host/adapters/rea")


def _git(repo, *arguments):
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(repo), *arguments])


def verify_v1_identity(repo, checkout=None):
    """Refuse inventory or byte changes to the v1 generation or either parent pin file."""
    target = Path(checkout if checkout is not None else repo).resolve(strict=True)
    tree = _git(repo, "ls-tree", "-rz", BASE, "--", str(GENERATION_PATH), *map(str, PINS))
    expected = {}
    for entry in tree.split(b"\0"):
        if entry:
            header, name = entry.split(b"\t", 1)
            mode, kind, oid = header.split()
            if mode != b"100644" or kind != b"blob":
                raise ExchangeRejected("v1_identity: unexpected base entry type")
            expected[Path(name.decode())] = oid.decode()

    generation = target / GENERATION_PATH
    baseline_generation = {path for path in expected if path.is_relative_to(GENERATION_PATH)}
    if not baseline_generation or not set(PINS) <= expected.keys():
        raise ExchangeRejected("v1_identity: base inputs missing")
    if (not generation.is_dir() or generation != generation.resolve()
            or {path.relative_to(target) for path in generation.iterdir()} != baseline_generation):
        raise ExchangeRejected("v1_identity: generation inventory differs from BASE")

    for path, oid in expected.items():
        workfile = target / path
        if (workfile != workfile.resolve() or not workfile.is_file()
                or workfile.read_bytes() != _git(repo, "cat-file", "blob", oid)):
            raise ExchangeRejected(f"v1_identity: bytes differ from BASE: {path}")


def verify_q1_parity(repo):
    """Rerun both offline Q1 faces and compare their bytes to the tracked BASE receipts."""
    component = Path(repo) / CONTRACTS.parent
    for artifact, flags in (("projections.json", ("--projections",)), ("offline-receipts.json", ())):
        path = CONTRACTS.parent / ADAPTER / artifact
        pinned = _git(repo, "show", f"{BASE}:{path}")
        actual = subprocess.check_output(
            [sys.executable, "-B", "-m", "slot_host.adapters.rea.adapter_gate", *flags], cwd=component,
        )
        if actual != pinned:
            raise ExchangeRejected(f"q1_parity: {artifact} differs from BASE")
    return decode(actual)
