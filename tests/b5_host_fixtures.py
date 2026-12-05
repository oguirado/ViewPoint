"""Named preconditions for tests that exercise an enrolled B5 host."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import subprocess


MAX_CLOSURE_MANIFEST_BYTES = 8 * 1024 * 1024


@contextmanager
def _open_bound_regular_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("expected a regular file")
        yield fd, info
    finally:
        os.close(fd)


def is_bound_regular_file(path) -> bool:
    try:
        with _open_bound_regular_file(path):
            return True
    except OSError:
        return False


def require_notepad_enrollment(test, launcher, setup_path):
    """Check the same paths the offline measurement will open."""
    paths = {
        "VP_B5_PROFILE": ("notepad-vm profile", launcher.DEFAULT_PROFILE_PATH),
        "VP_B5_GUARDIAN": ("notepad-vm guardian", launcher.DEFAULT_GUARDIAN_PATH),
        "VP_B5_QUALIFICATION_SETUP": ("ARM64 setup registry", setup_path),
    }
    explicitly_configured = any(os.environ.get(name) for name in paths)
    for label, path in paths.values():
        try:
            with _open_bound_regular_file(path):
                pass
        except FileNotFoundError:
            if explicitly_configured:
                test.fail(f"Explicit B5 enrollment requires a resolvable {label}")
            test.skipTest(f"Offline QEMU measurement requires an enrolled {label}")
        except (OSError, ValueError) as exc:
            test.fail(f"B5 enrollment {label} is unusable: {exc}")


def require_held_image(test, docker, image_id):
    """Skip only when Docker identifies the requested image as absent."""
    held = subprocess.run(
        [docker, "image", "inspect", "--format", "{{.Id}}", image_id],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=240, check=False,
    )
    missing = rf".*\bNo such image:[ \t]+{re.escape(image_id)}"
    if held.returncode == 1 and not held.stdout.strip() and re.fullmatch(missing, held.stderr.strip()):
        test.skipTest("F4 closure comparison requires the held B5 image")
    test.assertEqual(held.returncode, 0, held.stderr)
    test.assertEqual(held.stdout.strip(), image_id)


DEFAULT_DOCKER_SOCKET = Path("/var/run/docker.sock")


def require_docker_endpoint(test):
    if os.environ.get("DOCKER_CONTEXT"):
        return
    endpoint = os.environ.get("DOCKER_HOST")
    if endpoint and not endpoint.startswith("unix://"):
        # Docker itself validates remote endpoint configuration and access.
        return
    candidate = Path(endpoint.removeprefix("unix://")) if endpoint else DEFAULT_DOCKER_SOCKET
    test.assertTrue(candidate.is_absolute(), "The configured Docker socket must be absolute")
    try:
        # The default socket can be a symlink into /run.
        mode = candidate.stat().st_mode
    except FileNotFoundError:
        test.skipTest("F4 closure comparison requires the Docker endpoint holding the enrolled B5 image")
    test.assertTrue(stat.S_ISSOCK(mode), "The configured Docker endpoint must be a socket")


def require_closure_manifest(test, path, *, max_bytes=MAX_CLOSURE_MANIFEST_BYTES):
    """Read the bounded closure manifest from a single regular-file descriptor."""
    try:
        with _open_bound_regular_file(path) as (fd, info):
            test.assertTrue(0 < info.st_size <= max_bytes,
                            "B5 closure manifest size is outside bounds")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(max_bytes + 1)
    except FileNotFoundError:
        test.skipTest("B5 closure comparison requires the held vm-closure cache")
    except OSError as exc:
        test.fail(f"B5 closure manifest is present but unusable: {exc}")
    test.assertEqual(len(raw), info.st_size, "B5 closure manifest size changed during the read")
    test.assertNotIn(b"\x00", raw, "B5 closure manifest contains a NUL byte")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        test.fail("B5 closure manifest must contain valid UTF-8 JSON")
    test.assertIsInstance(manifest, dict, "B5 closure manifest must be a JSON object")
    return manifest


_INVOCATION_RE = re.compile(r"[0-9a-f]{32}")


def require_user_invocation(test):
    preflight_path = Path(__file__).resolve().parents[1] / "daemon-adapter/tools/b5_desk_preflight.py"
    preflight = runpy.run_path(str(preflight_path))
    result = preflight["active_invocation"]("basic.target")
    if result is None:
        test.skipTest("An active systemd user InvocationID is required")
    invocation, entered = result
    test.assertIsNotNone(_INVOCATION_RE.fullmatch(invocation))
    test.assertNotEqual(invocation, "0" * 32)
    test.assertIs(type(entered), int)
    return result


def require_user_runtime(test, *, use_xdg=True):
    xdg = os.environ.get("XDG_RUNTIME_DIR") if use_xdg else None
    raw = xdg or f"/run/user/{os.getuid()}"
    try:
        runtime = Path(raw)
    except (ValueError, TypeError, OSError):
        test.skipTest("A systemd user runtime directory is required")
    try:
        if not runtime.is_absolute():
            test.skipTest("A systemd user runtime directory is required")
        if not runtime.is_dir():
            test.skipTest("A systemd user runtime directory is required")
        if not os.access(runtime, os.W_OK | os.X_OK):
            test.skipTest("A systemd user runtime directory is required")
    except (ValueError, OSError, RuntimeError):
        test.skipTest("A systemd user runtime directory is required")
    return runtime


def require_notepad_ocr(test, font):
    ocr = shutil.which("tesseract")
    test.assertIsNotNone(ocr, "Tesseract is required for real OCR")
    with _open_bound_regular_file(font) as (_, info):
        test.assertGreater(info.st_size, 0, "The real OCR fixture font must be nonempty")
    return ocr


def require_private_stack(test, bootstrap, repo):
    test.assertIsInstance(repo, Path)
    try:
        result = bootstrap.stack_root(repo)
    except bootstrap.Refusal as refusal:
        if refusal.code == "G02_PRIVATE_PACKAGE_UNAVAILABLE":
            test.skipTest("The qualified B5 package is unavailable")
        raise
    test.assertIsInstance(result, Path)
    test.assertTrue(result.is_dir(), "stack_root must return an existing directory")
    return result
