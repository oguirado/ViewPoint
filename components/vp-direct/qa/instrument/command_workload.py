# SPDX-License-Identifier: AGPL-3.0-only
"""Run a registered backend command and independently identify its synchronous receipt."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
import time


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_registration(profile):
    for kind in ("backend", *(() if profile["display"] is None else ("x_server",))):
        binary = profile[kind]
        require(Path(binary["path"]).is_absolute() and
                isinstance(binary["sha256"], str) and re.fullmatch("[0-9a-f]{64}", binary["sha256"]),
                f"invalid {kind} executable pin")
    for name in profile["inputs"]:
        require(re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]*", name), "invalid named input")
    require(isinstance(profile["success"], dict) and profile["success"] and
            isinstance(profile["receipt_fields"], list) and profile["receipt_fields"] and
            all(isinstance(field, str) and field for field in profile["receipt_fields"]),
            "missing receipt verifier registration")
    for attempt in profile["attempts"]:
        argv = attempt["argv"]
        require(isinstance(argv, list) and all(isinstance(arg, str) and "\x00" not in arg for arg in argv),
                "invalid registered argv")
        for token in argv:
            if token.startswith("{input:"):
                require(token.endswith("}") and token[7:-1] in profile["inputs"], "missing argv input pin")


class Profile:
    def __init__(self, spec, scratch, inputs, environment, display_pid):
        self.spec = spec
        self.scratch = scratch
        self.inputs = inputs
        self.environment = environment
        self.display = spec["display"]
        self.display_pid = display_pid
        self.attempts = {attempt["id"]: attempt["argv"] for attempt in spec["attempts"]}

    @contextmanager
    def slot(self, directory):
        with TemporaryDirectory(prefix="backend-", dir=directory) as workspace:
            yield Observer(self, Path(workspace))


class Observer:
    def __init__(self, profile, workspace):
        self.profile = profile
        self.workspace = workspace
        self.environment = profile.environment.copy()
        for name in ("HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
                     "XDG_RUNTIME_DIR", "TMPDIR"):
            directory = workspace / name.lower()
            directory.mkdir(mode=0o700)
            self.environment[name] = str(directory)

    def verify(self, key):
        spec = self.profile.spec
        argv = [spec["backend"]["path"]]
        for arg in self.profile.attempts[key]:
            if arg == "{scratch}":
                arg = str(self.workspace)
            elif arg.startswith("{input:"):
                arg = str(self.profile.inputs[arg[7:-1]])
            argv.append(arg)
        with TemporaryFile(dir=self.workspace) as stdout:
            completed = subprocess.run(argv, cwd=self.workspace, env=self.environment,
                                       stdin=subprocess.DEVNULL, stdout=stdout, stderr=subprocess.DEVNULL)
            stdout.seek(0)
            raw = stdout.read(65537)
        if completed.returncode != 0 or len(raw) > 65536:
            return None
        try:
            receipt = json.loads(raw)
            if not isinstance(receipt, dict) or any(key not in receipt or receipt[key] != value
                                                    for key, value in spec["success"].items()):
                return None
            selected = {key: receipt[key] for key in spec["receipt_fields"]}
            canonical = json.dumps(selected, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        except (KeyError, ValueError, TypeError):
            return None
        return sha256(canonical).hexdigest()


@contextmanager
def open_profile(spec, scratch, pinned):
    check_registration(spec)
    inputs = {}
    for name, item in spec["inputs"].items():
        path = scratch / ("input-" + name)
        path.write_bytes(pinned(item["path"], item["sha256"]))
        path.chmod(0o400)
        inputs[name] = path
    binary = spec["backend"]
    pinned(binary["path"], binary["sha256"], maximum=256 << 20)
    environment = {"PATH": os.defpath, "LANG": "C.UTF-8", "HOME": str(scratch),
                   "TORO_TELEMETRIA_SESSION_ID": os.environ["TORO_TELEMETRIA_SESSION_ID"]}
    if spec["display"] is None:
        yield Profile(spec, scratch, inputs, environment, None)
        return

    display = spec["display"]
    socket = Path("/tmp/.X11-unix") / ("X" + display[1:])
    require(not os.path.lexists(socket), "private X socket already exists")
    server = spec["x_server"]
    pinned(server["path"], server["sha256"], maximum=256 << 20)
    with subprocess.Popen([server["path"], display, "-screen", "0", "1280x720x24", "-nolisten", "tcp", "-ac"],
                          cwd=scratch, env=environment, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as xserver:
        try:
            end = time.monotonic() + 10
            while not socket.is_socket():
                require(xserver.poll() is None and time.monotonic() < end, "private display did not start")
                time.sleep(0.02)
            yield Profile(spec, scratch, inputs, {**environment, "DISPLAY": display}, xserver.pid)
        finally:
            if xserver.poll() is None:
                xserver.terminate()
                try:
                    xserver.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    xserver.kill()
                    xserver.wait(timeout=5)
            require(not os.path.lexists(socket), "owned private X socket remained after teardown")
