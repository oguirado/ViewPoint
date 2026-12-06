# SPDX-License-Identifier: AGPL-3.0-only
"""Isolated launcher for the local production capability."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio import emit, installed_registry, refusal


if __name__ == "__main__":
    args = sys.argv[1:]
    try:
        installed_registry()
    except (OSError, ValueError, RuntimeError, ImportError, KeyError) as exc:
        emit(refusal("registry_stale", "after reinstalling the complete pinned release",
                     ["viewpoint-studio", "--episode", *args], str(exc)))
        sys.exit(1)

    if any(arg == "--shot" or arg.startswith("--shot=") for arg in args):
        from viewpoint.episode_local.episode import retained_cli

        sys.exit(retained_cli(args, public=True))

    from viewpoint import handlers
    from viewpoint.episode_local import common, entry

    if args == ["--list-capabilities"]:
        sys.stdout.buffer.write(common.encoded(entry.capabilities()))
    else:
        sys.exit(handlers.main(["--execute", *args]))
