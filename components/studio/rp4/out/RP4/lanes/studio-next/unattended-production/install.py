#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Install the local episode extension into a new factory directory."""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FACTORY_HANDLER = "viewpoint/handlers.py"
HANDLER_SHA256 = "bebbbc3fd981662e24ecd107d6c2e2f147e28311bb0d0937ce47d5432f2f5e27"
BASE = ("LICENSE", "NOTICE", "asset_factory/__init__.py", "asset_factory/core.py",
        "asset_factory/math_acceptance.py", "tools/registry", "viewpoint/capabilities.json", FACTORY_HANDLER)


def install(factory, target):
    original = (factory / FACTORY_HANDLER).read_bytes()
    if hashlib.sha256(original).hexdigest() != HANDLER_SHA256:
        raise ValueError("factory_entry_revision_mismatch")
    target.mkdir()
    for name in BASE:
        source, out = factory / name, target / name
        out.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, out, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copyfile(source, out)
    shutil.copytree(ROOT / "provider", target / "viewpoint/episode_local",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(ROOT / "fixture", target / "viewpoint/episode_fixture",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    text = original.decode()
    text = text.replace('    mode.add_argument("--list-capabilities",',
        '''    mode.add_argument("--execute", action="store_true", help="run or inspect a local episode JSON request")
    parser.add_argument("--episode-state-root", type=Path)
    parser.add_argument("--episode-archive-root", type=Path)
    parser.add_argument("--episode-restore-root", type=Path)
    parser.add_argument("--episode-policy", type=Path)
    parser.add_argument("--episode-policy-sha256")
    parser.add_argument("--conformance-faults", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--list-capabilities",''', 1)
    text = text.replace('    if options.list_capabilities:\n        stdout.write(canonical_json(local_capabilities()))',
        '''    from viewpoint.episode_local import entry as episode_entry
    if options.execute:
        return episode_entry.main(options, stdin, stdout)
    if options.list_capabilities:
        stdout.write(canonical_json([*local_capabilities(), *episode_entry.capabilities()]))''', 1)
    (target / FACTORY_HANDLER).write_text("# SPDX-License-Identifier: AGPL-3.0-only\n" + text)
    shutil.copyfile(ROOT / "USAGE.md", target / "USAGE.md")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--factory-root", required=True, type=Path)
    parser.add_argument("--target", required=True, type=Path)
    options = parser.parse_args()
    try:
        install(options.factory_root.resolve(), options.target.resolve())
    except (OSError, ValueError) as exc:
        print(json.dumps({"reason": str(exc), "retry_when": "with the pinned factory and a fresh install directory",
                          "next_command": ["python3", "-B", "install.py", "--factory-root", "<factory>", "--target", "<new-install>"]}))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
