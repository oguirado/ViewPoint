import ctypes as c
import errno
import os
import socket
import sys

class Argument(c.Structure):
    _fields_ = [("index", c.c_uint), ("op", c.c_int), ("value", c.c_uint64), ("unused", c.c_uint64)]

seccomp = c.CDLL("libseccomp.so.2")
seccomp.seccomp_init.restype = c.c_void_p
seccomp.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
seccomp.seccomp_rule_add_array.argtypes = [c.c_void_p, c.c_uint32, c.c_int, c.c_uint, c.POINTER(Argument)]
seccomp.seccomp_load.argtypes = [c.c_void_p]
seccomp.seccomp_release.argtypes = [c.c_void_p]
context = seccomp.seccomp_init(0x7FFF0000)
socket_call = seccomp.seccomp_syscall_resolve_name(b"socket")
if not context or socket_call < 0:
    raise SystemExit("cannot prepare offline socket filter")
except_unix = Argument(0, 1, socket.AF_UNIX, 0)
if seccomp.seccomp_rule_add_array(context, 0x00050000 | errno.EAFNOSUPPORT, socket_call, 1, c.byref(except_unix)) or seccomp.seccomp_load(context):
    raise SystemExit("cannot install offline socket filter")
seccomp.seccomp_release(context)
for family in (socket.AF_INET, socket.AF_INET6):
    try:
        handle = socket.socket(family)
    except OSError as error:
        if error.errno != errno.EAFNOSUPPORT:
            raise
    else:
        handle.close()
        raise SystemExit("offline socket filter did not deny internet sockets")
os.execv(sys.executable, [sys.executable, "-IB", *sys.argv[1:]])