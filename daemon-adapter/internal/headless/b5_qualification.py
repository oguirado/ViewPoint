"""Preflight for the real B5 QEMU qualification suite."""

import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import b5_desk_preflight as preflight
import qemu_desk_launch as qdl


SOURCE_BUILD_COMMIT = "f24582356e52b61ecf6355eb24e516a274068ae5"
SOURCE_BUILD_PATHS = (
    "Cargo.lock", "Cargo.toml", "contracts", "core", "components/OpenSuperficies",
    "daemon-adapter/go.mod", ":(glob)daemon-adapter/**/*.go",
)
SOURCE_EXECUTABLE_SHA256 = {
    "srf_vm_entry": "99561c36ae786707361e7745d006d45bf371c0a14b099db042ef79df52d96f9e",
    "srf_identity_admin": "489eca31be48a30aeaa8361e1f9e7c2df8a2de8757e81c2446020e64bc3db551",
    "srf_identity_surface": "825022cfe9577ccb4bba44cadfb3061725b42620668219ff58ed40e64ce159c5",
    "metaviewer_core": "f04f643e1d06bc49419bb244abb1cc480f91b9354921c665d5d3ca14a2ffb7da",
    "mv_daemon_adapter": "cd5310bb9c8f103c09822d11d18770ec57534ee2ead3eda02db4fc8eeaf9bf37",
}
QUALIFICATION_IMAGE_ID = "sha256:4e95e0e219a1195959028c97e8cccaa7039c2769c30e2a372637460657f10d83"
QUALIFICATION_CLOSURE_SHA256 = "cd10e2c51203a9855558b3b4dbe8fd581bc0fe83c24f2a465021d9639988e5e6"
DELIVERY_FENCE_MARKER = b"Core delivery fence unbound"
HEADROOM_MARGIN_BYTES = 8 * qdl.GIB  # The suite's outer scope memory limit.
HEADROOM_WAIT_SECONDS = 30 * 60
HEADROOM_RECHECK_SECONDS = 2 * 60


def require_custodian_imports(python, launcher):
    """Run the launcher imports in the same kind of namespace and fd-exec used at birth."""
    exec_from_fd = (
        "import os, sys\n"
        "python, launcher = sys.argv[1:]\n"
        "with open(python, 'rb') as executable:\n"
        "    os.execve(executable.fileno(), "
        "[python, '-I', '-B', launcher, '--check-custodian-imports'], os.environ)\n"
    )
    try:
        done = subprocess.run(
            ["unshare", "-Urpf", "--mount-proc", python, "-I", "-B", "-c", exec_from_fd, python, launcher],
            env=qdl._scoped_python_env("/usr/sbin:/usr/bin:/sbin:/bin"),
            stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("[HARNESS_PREFLIGHT_REFUSAL] stage=imports custodian import probe failed") from error
    if done.returncode != 0:
        receipt = re.search(rb"^\[CUSTODIAN_STARTUP_REFUSAL\] stage=imports dependency=([a-z0-9_]{1,32})$",
                            done.stderr, re.MULTILINE)
        dependency = receipt[1].decode("ascii") if receipt else None
        if dependency not in qdl._CUSTODIAN_DEPENDENCIES:
            dependency = "unknown"
        raise RuntimeError(f"[HARNESS_PREFLIGHT_REFUSAL] stage=imports dependency={dependency}")


def verify_source_closure(repo_root, measured):
    """Require both the tracked build inputs and the resolved binaries to match."""
    source = subprocess.run(
        ["git", "diff", "--quiet", "--no-ext-diff", SOURCE_BUILD_COMMIT, "--", *SOURCE_BUILD_PATHS],
        cwd=repo_root, stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=False,
    )
    if source.returncode != 0:
        raise qdl.LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "Tracked source differs from the qualification build.", None)

    executables = measured["resolved_spec"]["runtime_closure"]["executables"]
    for role, expected in SOURCE_EXECUTABLE_SHA256.items():
        if executables.get(role, {}).get("sha256") != expected:
            raise qdl.LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"{role} differs from the tracked source build.", None)

    relay = Path(measured["closure_dir"]) / "bin/srf-vm-entry"
    relay_limit = 128 * qdl.MIB
    _, _, sha256, fd, _ = qdl._open_verified_file(
        relay, "qualification relay", None, executable=True, max_bytes=relay_limit,
        keep_fd=True, code="DESK_RUNTIME_UNVERIFIED",
    )
    with os.fdopen(fd, "rb") as stream:
        payload = qdl._read_stream_bounded(stream, relay_limit, "qualification relay", None,
                                           code="DESK_RUNTIME_UNVERIFIED")
    if (sha256 != SOURCE_EXECUTABLE_SHA256["srf_vm_entry"]
            or hashlib.sha256(payload).hexdigest() != sha256 or DELIVERY_FENCE_MARKER not in payload):
        raise qdl.LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "The source-built relay delivery fence is absent.", None)

    if (measured["image_id"] != QUALIFICATION_IMAGE_ID
            or measured["closure_manifest_sha256"] != QUALIFICATION_CLOSURE_SHA256
            or measured["candidate_profile_jcs_sha256"] != preflight.DESK_PROFILE_SHA256):
        raise qdl.LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Closure or profile differs from the qualification pins.", None)


def wait_for_headroom(meminfo=Path("/proc/meminfo")):
    """Sample host headroom before starting QEMU or allocating desk resources."""
    threshold = qdl.MEM_AVAILABLE_FLOOR_BYTES + HEADROOM_MARGIN_BYTES
    deadline = time.monotonic() + HEADROOM_WAIT_SECONDS
    while True:
        try:
            rows = re.findall(r"^MemAvailable:[ \t]+([0-9]+) kB$", meminfo.read_text(encoding="ascii"), re.M)
        except (OSError, UnicodeError) as error:
            raise qdl.LaunchRefusal("DESK_HEADROOM_UNAVAILABLE", "Host MemAvailable is unreadable.", None) from error
        if len(rows) != 1:
            raise qdl.LaunchRefusal("DESK_HEADROOM_UNAVAILABLE", "A unique host MemAvailable sample is required.", None)
        available = int(rows[0]) * 1024
        if available > threshold:
            print(f"[HARNESS_HEADROOM] stage=start available_bytes={available} threshold_bytes={threshold}",
                  file=sys.stderr, flush=True)
            return available
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise qdl.LaunchRefusal("DESK_HEADROOM_INSUFFICIENT", "Timed out waiting for the desk floor plus margin.", None)
        print(f"[HARNESS_HEADROOM] stage=wait available_bytes={available} threshold_bytes={threshold}",
              file=sys.stderr, flush=True)
        time.sleep(min(HEADROOM_RECHECK_SECONDS, remaining))
