"""Linux directory operations for adapter evidence files."""
import ctypes
import errno
import os
from functools import cache


_libc = ctypes.CDLL(None, use_errno=True)
_inotify_init1 = getattr(_libc, "inotify_init1", None)
_inotify_add_watch = getattr(_libc, "inotify_add_watch", None)


@cache
def _renameat2():
    renameat2 = getattr(_libc, "renameat2", None)
    if renameat2 is None:
        raise OSError(errno.ENOSYS, "renameat2 unavailable")
    renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    return renameat2


def rename_noreplace(dir_fd, source, target):
    """Rename byte-string names within an open directory, preserving any destination."""
    if _renameat2()(dir_fd, source, dir_fd, target, 1) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), target)


def watch_directory(dir_fd):
    """Open a nonblocking stream of structural changes to an open directory."""
    if _inotify_init1 is None or _inotify_add_watch is None:
        raise OSError(errno.ENOSYS, "directory notifications unavailable")

    # Moved-from, moved-to, create, delete, delete-self, move-self.
    name_changes = 0x40 | 0x80 | 0x100 | 0x200 | 0x400 | 0x800
    watch = _inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    if watch < 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    if _inotify_add_watch(watch, os.fsencode(f"/proc/self/fd/{dir_fd}"), name_changes) < 0:
        code = ctypes.get_errno()
        os.close(watch)
        raise OSError(code, os.strerror(code))
    return watch
