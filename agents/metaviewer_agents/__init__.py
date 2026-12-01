"""Public surface of the MetaViewer Python agent package."""

import os
from pathlib import Path
import sys

__all__ = ["build_parser", "run", "main"]


def _hold_installation_lease():
    package = Path(__file__).resolve().parent
    if (sys.platform != "linux" or len(package.parents) < 4 or
            tuple(p.name for p in package.parents[:3]) != ("agents", "operator", "resources") or
            package.parents[3].name not in {"MetaViewer-linux-arm64", "MetaViewer-linux-x64"}):
        return None

    import fcntl

    # A process importing the packaged runtime keeps a shared lease until exit.
    # The installer takes an exclusive lease before moving or deleting it.
    lease = os.open(package / "installation-lease.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        fcntl.flock(lease, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BaseException:
        os.close(lease)
        raise
    return lease


_installation_lease = _hold_installation_lease()


def __getattr__(name):
    """Resolve the documented entry points lazily."""
    if name in __all__:
        from . import mvctl

        return getattr(mvctl, name)
    raise AttributeError(
        "module 'metaviewer_agents' has no attribute %r" % (name,)
    )
