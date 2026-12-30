#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Package the local extension and verify a freshly extracted factory."""
import argparse
import gzip
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

import install

ROOT = Path(__file__).resolve().parent
BUNDLE = ROOT / "local-episode.tar.gz"
FORBIDDEN = re.compile(rb"/home/[^\s/]+/|/Users/[^\s/]+/|drive\.google\.com|BEGIN [A-Z ]*PRIVATE KEY")
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC")


def content_allowed(name, data):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or str(path) != name or name == "." or any(
        part.startswith(".") or part in {"__pycache__", "credentials", "secrets"} for part in path.parts
    ):
        raise ValueError(f"unsafe package path: {name}")
    if FORBIDDEN.search(data):
        raise ValueError(f"personal path, remote reference or key in package: {name}")


def build(factory):
    with tempfile.TemporaryDirectory(prefix=".bundle-", dir=ROOT) as temp:
        staging = Path(temp) / "install"
        install.install(factory.resolve(), staging)
        pending = Path(temp) / BUNDLE.name
        with pending.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for path in sorted(p for p in staging.rglob("*") if p.is_file()):
                    name = path.relative_to(staging).as_posix()
                    content_allowed(name, path.read_bytes())
                    entry = tarfile.TarInfo(name)
                    entry.size = path.stat().st_size
                    entry.mtime, entry.mode = 0, 0o644
                    with path.open("rb") as source:
                        tar.addfile(entry, source)
        pending.replace(BUNDLE)


def unpack(built):
    built.mkdir()
    seen = []
    with tarfile.open(BUNDLE, "r:gz") as source:
        for item in source:
            if not item.isfile() or item.name in seen or item.issparse():
                raise ValueError("unsafe or duplicated package member")
            with source.extractfile(item) as stream:
                data = stream.read()
            content_allowed(item.name, data)
            target = built / item.name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                out.write(data)
            seen.append(item.name)
    return seen


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "bundle":
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("mode")
        parser.add_argument("--factory-root", required=True, type=Path)
        args = parser.parse_args()
        build(args.factory_root)
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("positive", "negative"))
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--wait-ram-seconds", type=int, default=0)
    args = parser.parse_args()
    if args.evidence:
        evidence = args.evidence.resolve()
        if not evidence.is_relative_to(ROOT) or evidence == ROOT:
            raise ValueError("evidence must be within the lane")
        evidence.mkdir()
    else:
        evidence = Path(tempfile.mkdtemp(prefix=f".gate-{args.mode}-", dir=ROOT))
    installed = evidence / "install"
    paths = unpack(installed)
    (evidence / "distribution-files.json").write_text(json.dumps(paths, indent=2) + "\n")
    argv = [sys.executable, "-EB", "-m", "viewpoint.episode_fixture.conformance",
            args.mode, "--output", str(evidence / "run"), "--wait-ram-seconds", str(args.wait_ram_seconds)]
    result = subprocess.run(argv, cwd=installed, env=ENV)
    (evidence / "entry.json").write_text(json.dumps({"argv": argv, "rc": result.returncode}) + "\n")
    return result.returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, tarfile.TarError) as exc:
        print(json.dumps({"reason": "harness_error", "detail": str(exc),
                          "retry_when": "after resolving the reported packaging or gate error",
                          "next_command": ["./check.sh", "positive"]}))
        sys.exit(2)
