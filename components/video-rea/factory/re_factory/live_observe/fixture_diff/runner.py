# SPDX-License-Identifier: AGPL-3.0-only
"""Build sealed fixture arms and observe independent application processes."""

from contextlib import contextmanager
import ctypes
import errno
import json
import os
from pathlib import Path
from secrets import token_bytes
import selectors
import signal
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from ..fixture_build import isolated
from ..fixture_build.build import SCOPE, canonical, digest, is_pin
from . import evidence as ev
from .protocol import INITIAL, NONCE_BYTES


DEADLINE_SECONDS = 20
FRAME_SECONDS = 3
PILLOW = Path("/usr/lib/python3/dist-packages/PIL")
ORIGINAL_LIBS = Path("/lib/aarch64-linux-gnu")


class StreamStop(Exception):
    pass


class Pipes:
    def __init__(self, pipes, child):
        self.pipes = pipes
        self.stdout = bytearray()
        self.stderr = bytearray()
        self.stdout_seen = 0
        self.responses = []
        for stream, name in ((child.stdout, "stdout"), (child.stderr, "stderr")):
            pipes.register(stream, selectors.EVENT_READ, name)

    def receive(self, deadline):
        remaining = deadline - monotonic()
        if remaining <= 0 or not (ready := self.pipes.select(remaining)):
            raise StreamStop("timeout")
        for key, _ in ready:
            chunk = os.read(key.fd, 65536)
            if not chunk:
                self.pipes.unregister(key.fileobj)
                continue
            if key.data == "stdout":
                room = ev.MAX_PIXELS + (ev.MAX_ACTIONS + 2) * len(INITIAL) - self.stdout_seen
                self.stdout.extend(chunk[:room])
                self.stdout_seen += min(room, len(chunk))
            else:
                room = ev.MAX_STDERR - len(self.stderr)
                self.stderr.extend(chunk[:room])
            if len(chunk) > room:
                raise StreamStop("output_limit")

    def take(self, size, deadline):
        while len(self.stdout) < size:
            if not any(key.data == "stdout" for key in self.pipes.get_map().values()):
                raise StreamStop("eof")
            self.receive(deadline)
        data = bytes(self.stdout[:size])
        del self.stdout[:size]
        return data

    def expect_header(self, expected, deadline):
        response = self.take(len(INITIAL), deadline)
        self.responses.append(response.hex())
        if response != expected:
            raise StreamStop("unbound_response")

    def frame(self, expected, deadline):
        self.expect_header(expected, deadline)
        return self.take(ev.FRAME_BYTES, deadline)

    def drain(self, deadline):
        while self.pipes.get_map():
            self.receive(deadline)


def group_gone(pid):
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return True
    return False


def reap_group(pid):
    # In the scoped PID namespace, orphaned launcher children can be adopted
    # here. Reap only this already-waited arm's group, never another job.
    deadline = monotonic() + FRAME_SECONDS
    while True:
        try:
            adopted, _ = os.waitpid(-pid, os.WNOHANG)
        except ChildProcessError:
            adopted = 0
        if adopted:
            continue
        if group_gone(pid):
            return True
        if monotonic() >= deadline:
            return False
        sleep(0.01)


def stop_child(child):
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    child.wait(timeout=FRAME_SECONDS)
    return reap_group(child.pid)


def capture(argv, plan, plan_pin, role, artifact):
    frames = []
    requests = []
    gap = None
    attempted = 0
    stop = "eof"
    deadline = monotonic() + DEADLINE_SECONDS
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          start_new_session=True, bufsize=0) as child, selectors.DefaultSelector() as selector:
        pipes = Pipes(selector, child)
        try:
            try:
                frames.append(pipes.frame(INITIAL, min(deadline, monotonic() + FRAME_SECONDS)))
                if ev.initial_matches(frames[0], plan):
                    for action in plan["actions"]:
                        request = token_bytes(NONCE_BYTES) + action.encode("ascii")
                        requests.append(request.hex())
                        attempted += 1
                        frame_deadline = min(deadline, monotonic() + FRAME_SECONDS)
                        try:
                            if child.stdin.write(request) != len(request):
                                raise BrokenPipeError
                        except BrokenPipeError:
                            # The adapter may have rejected pre-action output and exited.
                            try:
                                pipes.expect_header(request, frame_deadline)
                            except StreamStop as error:
                                if str(error) == "unbound_response":
                                    raise
                            raise
                        frames.append(pipes.frame(request, frame_deadline))
            except BrokenPipeError:
                gap, stop = len(frames), "closed_input"
            except StreamStop as error:
                gap, stop = len(frames), str(error)
            child.stdin.close()
            if stop in ("eof", "closed_input"):
                try:
                    pipes.drain(deadline)
                    child.wait(timeout=max(0, deadline - monotonic()))
                except (StreamStop, subprocess.TimeoutExpired) as error:
                    stop = str(error) if isinstance(error, StreamStop) else "timeout"
            if child.returncode is None:
                gone = stop_child(child)
            else:
                gone = reap_group(child.pid)
                if not gone:
                    gone = stop_child(child)
                    stop = "forced_cleanup"
        finally:
            if child.returncode is None:
                stop_child(child)

        terminal = {"returncode": child.returncode, "reaped": child.returncode is not None,
                    "group_gone": gone, "stream_stop": stop,
                    "trailing_bytes": len(pipes.stdout), "stderr_sha256": digest(pipes.stderr),
                    "attempted": attempted}
    rows = ev.observation_rows(plan, frames, gap)
    ledger = {"schema": ev.ARM_SCHEMA, **SCOPE, "role": role, "run_id": uuid4().hex,
              "plan_sha256": plan_pin, "artifact_sha256": artifact, "rows": rows,
              "bindings": {"requests": requests, "responses": pipes.responses},
              "terminal": terminal, "accounting": ev.accounting(rows)}
    return ev.Observation(ledger, b"".join(frames) + pipes.stdout, bytes(pipes.stderr))


def verified_runtime(scratch):
    raw = ev.read(isolated.HERE / "toolchain.json", pin=isolated.TOOLCHAIN_PIN)
    lock = json.loads(raw, object_pairs_hook=ev.unique_keys)
    runtime = scratch / "runtime"
    isolated.stage_runtime(runtime)
    ev.require(isolated.runtime_digest(runtime) == lock["runtime_sha256"], "runtime_pin_mismatch")
    return runtime


def compiler_call(args, runtime, readonly, writable=()):
    command = isolated.command(args, runtime=runtime, readonly=readonly, writable=writable)
    result = subprocess.run(command, capture_output=True, timeout=30, check=False)
    ev.require(result.returncode == 0 and not result.stderr, "fixture_compiler_refused")
    pin = result.stdout.decode("ascii").strip()
    ev.require(is_pin(pin), "invalid_compiler_receipt_pin")
    return pin


def build_arm(spec_bytes, spec_pin, scratch, runtime):
    spec = scratch / "admitted.json"
    ev.write_private(spec, spec_bytes)
    readonly = isolated.compiler_mounts(isolated.HERE, spec)
    common = ("--mode", "joined", "--spec", "/admitted.json", "--spec-sha256", spec_pin)
    # The only writable mount is fresh build scratch. The plan and all other arms are outside it.
    build_output = scratch / "output"
    build_output.mkdir(mode=0o700)
    pin = compiler_call(("/builder/build.py", "build", *common, "--out", "/output/bundle"),
                        runtime, readonly, writable=((build_output, "/output"),))
    bundle = build_output / "bundle"
    confirmed = compiler_call(("/builder/build.py", "verify", *common, "--out", "/bundle",
                               "--receipt-sha256", pin), runtime, (*readonly, (bundle, "/bundle")))
    ev.require(confirmed == pin, "compiler_readback_pin_mismatch")
    build_receipt = ev.read(bundle / "receipt.json", pin=pin)
    executable = bundle / "app.pyz"
    ev.read(executable, pin=ev.build_artifact(build_receipt, spec_pin))
    return executable, build_receipt


def publish_directory(staging, destination):
    """Atomically claim the destination, including when an empty directory races us."""
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    ev.require(rename is not None, "atomic_noreplace_unavailable")
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    at_fdcwd, rename_noreplace = -100, 1  # Linux renameat2 flags.
    if rename(at_fdcwd, os.fsencode(staging), at_fdcwd, os.fsencode(destination), rename_noreplace):
        error = ctypes.get_errno()
        ev.require(error != errno.EEXIST, "diff_destination_exists")
        raise OSError(error, os.strerror(error), destination)


def clean_build(bundle, receipt_pin, plan_pin, destination):
    """Rebuild an accepted clean arm from the receiver's pinned evidence."""
    receipt = ev.reopen(bundle, receipt_pin, plan_pin)
    ev.require(receipt["status"] == "OK" and receipt["rc"] == 0, "diff_receipt_not_accepted")
    destination = ev.write_destination(destination)
    ev.require(not os.path.lexists(destination), "diff_destination_exists")

    members = receipt["members"]
    spec_pin = members["clean.spec-body.json"]
    spec = ev.read(bundle / "clean.spec-body.json", pin=spec_pin)
    retained = ev.read(bundle / "clean.build.json", pin=members["clean.build.json"])
    ev.require(not destination.is_relative_to(bundle.resolve(strict=True)),
               "diff_destination_inside_bundle")
    with TemporaryDirectory(dir=destination.parent, prefix=".clean-build-runtime-") as directory:
        scratch = Path(directory)
        runtime = verified_runtime(scratch)
        executable, build_receipt = build_arm(spec, spec_pin, scratch, runtime)
        ev.require(build_receipt == retained, "clean_build_receipt_mismatch")
        archive = ev.read(executable)
        ev.require(digest(archive) == receipt["artifacts"]["clean"], "clean_build_archive_mismatch")
        sources = {name: ev.read(executable.parent / "source" / name, pin=pin)
                   for name, pin in ev.decode(retained)["source"].items()}

    with TemporaryDirectory(dir=destination.parent, prefix=".clean-build-stage-") as directory:
        staging = Path(directory)
        staging.chmod(0o700)
        source = staging / "source"
        source.mkdir(mode=0o700)
        source.chmod(0o700)
        files = {source / name: data for name, data in sources.items()}
        files.update({staging / "app.pyz": archive, staging / "receipt.json": build_receipt})
        for path, data in files.items():
            ev.write_private(path, data)
            path.chmod(0o600)
        ev.sync_directory(source)
        ev.sync_directory(staging)
        publish_directory(staging, destination)
    return members["clean.build.json"]


@contextmanager
def replay_child_subreaper():
    # A standalone receiver may be below the namespace init. Adopt orphaned
    # launcher children so capture can reap them from the fixture's group.
    pr_set_child_subreaper, pr_get_child_subreaper = 36, 37  # <linux/prctl.h>
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    prctl.argtypes = (ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong)
    prctl.restype = ctypes.c_int

    def checked_prctl(operation, argument):
        if prctl(operation, argument, 0, 0, 0) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))

    previous = ctypes.c_int()
    checked_prctl(pr_get_child_subreaper, ctypes.addressof(previous))
    if not previous.value:
        checked_prctl(pr_set_child_subreaper, 1)
    try:
        yield
    finally:
        if not previous.value:
            checked_prctl(pr_set_child_subreaper, 0)


def capture_replay_candidate(executable, runtime, plan, plan_pin, artifact):
    """Capture and verify an artifact in the clean comparison role."""
    ev.read(executable, pin=artifact)
    mounts = ((executable, "/app.pyz"), (ev.HERE / "protocol.py", "/fixture_observer.py"))
    argv = isolated.command(("/fixture_observer.py", "/app.pyz"), runtime=runtime, readonly=mounts)
    with replay_child_subreaper():
        observation = capture(argv, plan, plan_pin, "clean", artifact)
    rows = ev.verify_observation(plan, plan_pin, "clean", artifact, observation)
    return observation, rows


def replay_clean(bundle, receipt_pin, plan_pin):
    """Replay the receiver's clean rebuild against the pinned original journal."""
    receipt = ev.reopen(bundle, receipt_pin, plan_pin)
    ev.require(receipt["status"] == "OK" and receipt["rc"] == 0, "diff_receipt_not_accepted")
    _, plan = ev.load_plan(bundle / "plan.json", plan_pin)
    members = receipt["members"]
    artifacts = receipt["artifacts"]
    original = ev.Observation(
        ev.decode(ev.read(bundle / "original.json", pin=members["original.json"])),
        ev.read(bundle / "original.bgra", ev.MAX_PIXELS, members["original.bgra"]),
        ev.read(bundle / "original.stderr", ev.MAX_STDERR, members["original.stderr"]),
    )
    original_rows = ev.verify_observation(plan, plan_pin, "original", artifacts["original"], original)
    with TemporaryDirectory(dir=ev.HERE, prefix=".replay-clean-") as directory:
        scratch = Path(directory)
        destination = scratch / "clean"
        clean_build(bundle, receipt_pin, plan_pin, destination)
        runtime = verified_runtime(scratch)
        candidate, candidate_rows = capture_replay_candidate(
            destination / "app.pyz", runtime, plan, plan_pin, artifacts["clean"],
        )

    ev.require(candidate.ledger["run_id"] != original.ledger["run_id"], "reused_fixture_run")
    comparison = ev.compare(plan, original, candidate, original_rows, candidate_rows, "clean")
    status = comparison["status"]
    difference = comparison["first_difference"]
    return {
        "status": status,
        "rc": comparison["rc"],
        "first_difference": difference,
        "comparison": comparison,
        "terminal": candidate.ledger["terminal"],
        **candidate.ledger["accounting"],
        "withheld_journal": "OK" if status == "OK" and difference is None else "FAIL",
        "withheld_branch": receipt["withheld_branch"],
        "live_admission": receipt["live_admission"],
    }


def exercise(plan_path, plan_pin, original_root, clean_root, clean_pin, mutant_root, mutant_pin,
             destination, *, mutant_owned_root):
    raw_plan, plan = ev.load_plan(plan_path, plan_pin)
    original = ev.read(original_root / "receipt.json", pin=plan["original_receipt_sha256"])
    original_capture = ev.read(original_root / "capture.json")
    original_pin = ev.original_artifact(original, original_capture, plan)
    original_bytes = ev.read(original_root / f"{original_pin}.pyz", ev.MAX_OWNED, pin=original_pin)
    destination = ev.write_destination(destination)
    ev.require(not os.path.lexists(destination), "diff_destination_exists")
    ev.require(is_pin(clean_pin) and is_pin(mutant_pin) and clean_pin != mutant_pin,
               "distinct_pinned_fixture_specs_required")
    files = {"plan.json": raw_plan, "original.owned.json": original, "original.capture.json": original_capture,
             "original.owned.pyz": original_bytes}
    for role, root, pin in (("clean", clean_root, clean_pin), ("mutant", mutant_root, mutant_pin)):
        files[f"{role}.spec.json"], files[f"{role}.spec-body.json"] = ev.read_spec(root, pin)
    mutant_owned = ev.read(mutant_owned_root / "receipt.json")
    mutant_archive = ev.owned_record(mutant_owned)["archive_sha256"]
    files["mutant.owned.json"] = mutant_owned
    files["mutant.owned.pyz"] = ev.read(mutant_owned_root / f"{mutant_archive}.pyz", ev.MAX_OWNED, pin=mutant_archive)
    admitted = ev.verify_lineage(files, plan)
    ev.verify_compiler_inputs(files, plan)
    with TemporaryDirectory(dir=destination.parent, prefix=".diff-runtime-") as directory:
        scratch = Path(directory)
        runtime = verified_runtime(scratch)
        original_app = scratch / "original.pyz"
        ev.write_private(original_app, original_bytes)
        apps = {"original": original_app}
        artifacts = {"original": original_pin}
        for role, (spec_bytes, spec_pin) in admitted.items():
            work = scratch / role
            work.mkdir(mode=0o700)
            executable, receipt = build_arm(spec_bytes, spec_pin, work, runtime)
            apps[role] = executable
            files[f"{role}.build.json"] = receipt
            artifacts[role] = ev.build_artifact(receipt, spec_pin)
        ev.require(len(set(artifacts.values())) == len(ev.ARMS), "reused_fixture_artifact")
        for role in ev.ARMS:
            mounts = ((apps[role], "/app.pyz"), (ev.HERE / "protocol.py", "/fixture_observer.py"))
            args = ("/fixture_observer.py", "/app.pyz")
            if role == "original":
                mounts += ((PILLOW, "/original-deps/PIL"), (ORIGINAL_LIBS, str(ORIGINAL_LIBS)))
            argv = isolated.command(args, runtime=runtime, readonly=mounts)
            observation = capture(argv, plan, plan_pin, role, artifacts[role])
            files[f"{role}.json"] = canonical(observation.ledger)
            files[f"{role}.bgra"], files[f"{role}.stderr"] = observation.pixels, observation.stderr
    return ev.publish(destination, files, plan_pin)
