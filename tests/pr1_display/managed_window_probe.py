"""Offline reference for binding a Blender frame to the context that drew it."""

from dataclasses import dataclass
import hashlib


class ProbeError(ValueError):
    """The draw cannot be attributed to the intended display context."""


@dataclass(frozen=True)
class Context:
    thread: int
    api: str
    display: int
    context: int
    device: int
    framebuffer: int
    render_node: str | None
    vendor: str
    renderer: str


def capture_rgb(backend, arm, nonce):
    """The caller supplies a draw/readback adapter, synthetic in this package."""
    if arm not in {"physical", "software"} or not nonce:
        raise ProbeError("arm or run nonce missing")
    with backend.bind():
        before = backend.current()
        if not before.thread or not before.context or not before.framebuffer:
            raise ProbeError("no current drawing context or framebuffer")
        if arm == "physical":
            if (before.api != "EGL" or not before.display or not before.device
                    or before.render_node != "/dev/dri/renderD128"
                    or before.vendor != "NVIDIA Corporation" or before.renderer != "NVIDIA GB10/PCIe"):
                raise ProbeError("physical context attributable to GB10 required")
        elif (before.render_node is not None or before.vendor != "Mesa"
              or not before.renderer.lower().startswith("llvmpipe")):
            raise ProbeError("Mesa software contrast required")

        backend.draw(nonce)
        if backend.current() != before:
            raise ProbeError("drawing context changed")
        rgb = backend.read_rgb()
        if backend.current() != before:
            raise ProbeError("readback context changed")
        if type(rgb) is not bytes or len(rgb) != 32 * 32 * 3:
            raise ProbeError("invalid RGB8 readback")
        return rgb, hashlib.sha256(rgb).hexdigest(), before


def server_extension_gate(pidfd_live, reply, tcp, tcp6, gpu_devices):
    """Interpret captured X11 QueryExtension presence and Linux TCP table states."""
    if not pidfd_live or gpu_devices:
        raise ProbeError("server liveness or GPU access violated")
    for extension in ("DRI3", "MIT-SHM"):
        if reply.get(extension) is not False:
            raise ProbeError(f"X11 extension is present or unproven: {extension}")
    for table in (tcp, tcp6):
        lines = table.splitlines()
        if not lines or lines[0].split()[:4] != ["sl", "local_address", "rem_address", "st"]:
            # Linux's tcp6 header uses 'remote_address'.
            if not lines or lines[0].split()[:4] != ["sl", "local_address", "remote_address", "st"]:
                raise ProbeError("TCP table header unavailable")
        for line in lines[1:]:
            fields = line.split()
            if len(fields) < 4 or len(fields[3]) != 2:
                raise ProbeError("malformed TCP state")
            try:
                state = int(fields[3], 16)
            except ValueError as exc:
                raise ProbeError("malformed TCP state") from exc
            if state == 0x0A:
                raise ProbeError("TCP listener found")


def assert_peer_window(pre, during, post, nonce, window):
    """Bind an X-Resource base to the only non-verifier peer in the snapshot."""
    for snapshot in (pre, during, post):
        if not snapshot["pidfds_live"] or not snapshot["listener_verified"]:
            raise ProbeError("pidfd or listener custody lost")
        if (snapshot["accepted_to_client"] != {snapshot["server_inode"]: snapshot["client_inode"]}
                or snapshot["client_to_accepted"] != {snapshot["client_inode"]: snapshot["server_inode"]}):
            raise ProbeError("reciprocal peer evidence missing")
    pair = (pre["server_inode"], pre["client_inode"])
    if any((snap["server_inode"], snap["client_inode"]) != pair for snap in (during, post)):
        raise ProbeError("application peer changed")
    if pre["extra_peers"] or post["extra_peers"] or during["extra_peers"] != [during["verified_verifier_pair"]]:
        raise ProbeError("ambiguous accepted peer set")
    bases = during["active_xres_client_bases"]
    verifier = during["verifier_setup_base"]
    if len(bases) != 2 or verifier not in bases:
        raise ProbeError("X-Resource did not identify one application")
    app_base = next(iter(bases.keys() - {verifier}))
    mask = bases[app_base]
    if (type(app_base) is not int or app_base <= 0 or type(mask) is not int
            or not 0 < mask < 0x1fffffff or app_base & mask):
        raise ProbeError("invalid X-Resource application base or mask")
    if window["nonce"] != nonce or window["xid"] & ~mask != app_base:
        raise ProbeError("window does not belong to the measured peer")


if __name__ == "__main__":
    raise SystemExit("Offline reference only. Stage 1 managed probe implementation: AUSENTE.")
