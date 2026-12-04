"""Preflight for the real B5 QEMU qualification suite."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import b5_desk_preflight as preflight
import qemu_desk_launch as qdl


# Hash the tracked build inputs independently of the commit that records their pins.
SOURCE_BUILD_PATHS = (
    "VERSION", "Cargo.lock", "Cargo.toml", "contracts", "core",
    "components/OpenSuperficies", "daemon-adapter/go.mod", "daemon-adapter/go.sum",
    ":(glob)daemon-adapter/**/*.go",
)
QUALIFICATION_SOURCE_SHA256 = "d4dd0642b4c1ee59757ff38c4322190bc0e4f9efca8130bc4063d59fd18d71b3"
SOURCE_EXECUTABLE_SHA256 = {
    "srf_vm_entry": "8ce88bf75ab82607456741396083564505dd6f8c2a96d2aa85c266e9caa71932",
    "srf_identity_admin": "eff3cd9f86419e4e1ba950e1dfb33e3e933dee581bf7306bb612a1b7eaab5e4d",
    "srf_identity_surface": "f843acfc7ae3537520ccaca2c8fc66cb832031d044dfe50073e5bcc7f2f8ded9",
    "metaviewer_core": "74fd06e99b47710ca2f3ae7d67834bc5c95a2b6deec2398cdd1981a2501bd281",
    "mv_daemon_adapter": "9b3129d201f8a74ec342d1102d185c9cf42082c4eeced65b7d181ecadb2ae826",
}
QUALIFICATION_IMAGE_ID = "sha256:7de2d68348c5b9f475e679bcb5b0aabfd928f7c26d309004cfb7cbce06ec35c9"
QUALIFICATION_CLOSURE_SHA256 = "e5d4bb9f1cbf395301551cd9226f1a79a5b83b23f7ebe9982b0ba19087cb244e"
PRIVATE_BASELINE_SHA256 = "5802db7e7e5ea7000a045d20b6243bd69233a20a020683d806e016590fe6130f"
DELIVERY_FENCE_MARKER = b"Core delivery fence unbound"
# The installed seed profile and the re-measured private memory enrollment are
# separate pinned documents, and a measured profile must be one of them.
MEMORY_ENROLLMENT_PATH = Path(__file__).resolve().parents[3] / "docs/b5/notepad-vm-memory.json"
MEMORY_ENROLLMENT_SHA256 = "2704065ab40d17a5cf0ffb723723ca1e671d3b10f007b9bcfb13585ddc01f85d"
HEADROOM_MARGIN_BYTES = 8 * qdl.GIB  # The suite's outer scope memory limit.
HEADROOM_WAIT_SECONDS = 30 * 60
HEADROOM_RECHECK_SECONDS = 2 * 60


def qualification_setup_path():
    """Select the setup record for this suite without changing installed defaults."""
    return Path(os.environ.get("VP_B5_QUALIFICATION_SETUP") or qdl.DEFAULT_SETUP_PATH)


def measure_profile(**launch_paths):
    env = qdl.LaunchEnv(setup_path=qualification_setup_path(), **launch_paths)
    return qdl.measure_notepad_vm_profile(env=env)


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


def qualified_profiles():
    """Return the profile digests this layer accepts as qualified."""
    try:
        payload = MEMORY_ENROLLMENT_PATH.read_bytes()
    except OSError as error:
        raise qdl.LaunchRefusal("DESK_IMAGE_UNVERIFIED", "The memory enrollment is unreadable.", None) from error
    if hashlib.sha256(payload).hexdigest() != MEMORY_ENROLLMENT_SHA256:
        raise qdl.LaunchRefusal("DESK_IMAGE_UNVERIFIED", "The memory enrollment differs from its pin.", None)
    try:
        enrolled = json.loads(payload).get("profile_sha256")
    except (ValueError, AttributeError) as error:
        raise qdl.LaunchRefusal("DESK_IMAGE_UNVERIFIED", "The memory enrollment is invalid.", None) from error
    if not isinstance(enrolled, str) or not re.fullmatch(r"[0-9a-f]{64}", enrolled):
        raise qdl.LaunchRefusal("DESK_IMAGE_UNVERIFIED", "The memory enrollment is invalid.", None)
    return frozenset({preflight.DESK_PROFILE_SHA256, enrolled})


def verify_package_closure(measured, *, profile_sha256=None):
    """Verify the qualified runtime bytes without consulting a source checkout."""
    executables = measured["resolved_spec"]["runtime_closure"]["executables"]
    for role, expected in SOURCE_EXECUTABLE_SHA256.items():
        if executables.get(role, {}).get("sha256") != expected:
            raise qdl.LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"{role} differs from the qualified host artifact.", None)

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
        raise qdl.LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "The qualified relay delivery fence is absent.", None)

    accepted = qualified_profiles() if profile_sha256 is None else frozenset({profile_sha256})
    profile = measured["baseline_profile_jcs_sha256"]
    if (measured["image_id"] != QUALIFICATION_IMAGE_ID
            or measured["closure_manifest_sha256"] != QUALIFICATION_CLOSURE_SHA256
            or measured["candidate_profile_jcs_sha256"] != profile
            or profile not in accepted):
        raise qdl.LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Closure or profile differs from the qualification pins.", None)


def verify_source_revision(repo_root):
    """Return the commit whose clean build inputs match the measured package."""
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=repo_root, stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=30,
        )

    try:
        commit = git("rev-parse", "--verify", "HEAD").strip().decode("ascii")
        git("diff", "--quiet", "--no-ext-diff", commit, "--", *SOURCE_BUILD_PATHS)
        git("diff", "--cached", "--quiet", "--no-ext-diff", commit, "--", *SOURCE_BUILD_PATHS)
        inputs = git("ls-files", "--stage", "-z", "--", *SOURCE_BUILD_PATHS)
        # Fail closed on untracked build inputs that neither diff tracks.
        others = git("ls-files", "--others", "--exclude-standard", "--", *SOURCE_BUILD_PATHS)
        if others.strip():
            raise qdl.LaunchRefusal(
                "DESK_RUNTIME_UNVERIFIED", "Tracked source differs from the qualified layer revision.", None,
            )
        # Fail closed when any tracked input hides skip-worktree/assume-unchanged bits.
        ls_v = git("ls-files", "-v", "--", *SOURCE_BUILD_PATHS).decode("utf-8", "replace")
        for line in ls_v.splitlines():
            if line and line[0] != "H":
                raise qdl.LaunchRefusal(
                    "DESK_RUNTIME_UNVERIFIED", "Tracked source differs from the qualified layer revision.", None,
                )
    except qdl.LaunchRefusal:
        raise
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise qdl.LaunchRefusal(
            "DESK_RUNTIME_UNVERIFIED", "Tracked source differs from the qualified layer revision.", None,
        ) from None
    if hashlib.sha256(inputs).hexdigest() != QUALIFICATION_SOURCE_SHA256:
        raise qdl.LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "Tracked source differs from the qualified layer revision.", None)
    # Re-verify HEAD has not advanced during hashing (concurrent commit).
    try:
        commit_now = git("rev-parse", "--verify", "HEAD").strip().decode("ascii")
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise qdl.LaunchRefusal(
            "DESK_RUNTIME_UNVERIFIED", "Tracked source differs from the qualified layer revision.", None,
        ) from None
    if commit_now != commit:
        raise qdl.LaunchRefusal(
            "DESK_RUNTIME_UNVERIFIED", "Tracked source differs from the qualified layer revision.", None,
        )
    return commit


def verify_source_closure(repo_root, measured, *, profile_sha256=None):
    """Verify source inputs and artifacts in the build and qualification lane."""
    verify_source_revision(repo_root)
    verify_package_closure(measured, profile_sha256=profile_sha256)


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
