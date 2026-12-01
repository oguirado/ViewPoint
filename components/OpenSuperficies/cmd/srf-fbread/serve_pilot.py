"""Isolated end-to-end checks and a local pair/serve wall-clock pilot."""

import hashlib
import json
import math
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import sys
import time

if os.getpid() != 1 or os.geteuid() != 0:
    sys.exit("run this pilot as namespace init under unshare -Urpf")
exe = sys.argv[1]
env = {**os.environ, "DISPLAY": ":100", "XAUTHORITY": "/dev/null", "MV_OBS_STAGES_PATH": ""}
fb = Path("/run/vqa/fb")
fb.mkdir(parents=True)
root = Path("/tmp/srf-pilot")
root.mkdir(mode=0o700)
endpoint = root / "capture.sock"
stamps = root / "stages.jsonl"
xvfb = subprocess.Popen(
    ["Xvfb", ":100", "-screen", "0", "1280x900x24", "-fbdir", str(fb), "-nolisten", "tcp", "-noreset", "-nocursor", "-ac"],
    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env
)
servers = []
clients = []

def until(predicate, what, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.005)
    raise AssertionError(what)

def server(stamped=False):
    proc = subprocess.Popen(
        [exe, "serve", ":100", "0", str(root), "pilot-generation"],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE, env={**env, "MV_OBS_STAGES_PATH": str(stamps) if stamped else ""}
    )
    servers.append(proc)
    def can_connect():
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(.1)
            try:
                sock.connect(str(endpoint))
            except (ConnectionError, FileNotFoundError, TimeoutError):
                return False
            return True

    until(lambda: can_connect() or proc.poll() is not None, "serve had no listening socket")
    if proc.poll() is not None:
        raise AssertionError(proc.stderr.read().decode())
    until(lambda: (endpoint.stat().st_mode & 0o777) == 0o600, "socket permissions")
    assert stat.S_ISSOCK(endpoint.stat().st_mode)
    return proc

def get(id, png=False):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(3)
        sock.connect(str(endpoint))
        sock.sendall(json.dumps({"request_id": id, "generation": "pilot-generation", "png": png}).encode() + b"\n")
        with sock.makefile("rb") as reader:
            data = json.loads(reader.readline())
            assert data["request_id"] == id and data["generation"] == "pilot-generation", data
            assert "error" not in data and data["end_ns"] > data["start_ns"] > 0, data
            assert data["boot_id"] and data["time_namespace_id"], data
            payload = reader.read(data["pair_bytes"])
            png = reader.read(data["png_bytes"])
            assert len(payload) == data["pair_bytes"] and len(png) == data["png_bytes"] and not reader.read(1), data
            return payload, png, data

def pair(binary=exe):
    return subprocess.run([binary, "pair", ":100", "0"], capture_output=True, check=True, env=env).stdout

def absent(proc):
    assert not Path(f"/proc/{proc.pid}").exists(), f"residual PID {proc.pid}"
    assert not endpoint.exists(), "residual socket"

def percentile(values, q):
    return sorted(values)[math.ceil(len(values) * q) - 1] / 1e6

try:
    until(lambda: (fb / "Xvfb_screen0").exists() and Path("/tmp/.X11-unix/X100").exists(), "Xvfb did not start")
    subprocess.run(["xsetroot", "-solid", "#124578"], check=True, env=env)
    before = pair()
    if len(sys.argv) == 3:
        assert before == pair(sys.argv[2]), "legacy pair bytes changed"
        print("PASS baseline pair byte parity", flush=True)
    proc = server()
    contender = subprocess.run([exe, "serve", ":100", "0", str(root), "other-generation"],
                               input=b"", capture_output=True, timeout=3, env=env)
    assert contender.returncode == 5 and b"capture holder" in contender.stderr, contender
    alternate = root / "alternate"
    alternate.mkdir(mode=0o700)
    contender = subprocess.run([exe, "serve", ":100", "0", str(alternate), "other-generation"],
                               input=b"", capture_output=True, timeout=3, env=env)
    assert contender.returncode == 5 and b"capture holder" in contender.stderr, contender
    assert not (alternate / "capture.sock").exists()
    assert get("first")[0] == before
    time.sleep(2.25)
    assert get("after-idle")[0] == before
    client_code = """
import socket, sys, time
s = socket.socket(socket.AF_UNIX)
s.connect(sys.argv[1])
s.sendall(b'{"request_id":"die-after-send","generation":"pilot-generation"}\\n')
assert b'"pair_bytes"' in s.makefile("rb").readline()
print("header", flush=True)
time.sleep(30)
"""
    abandoned = subprocess.Popen([sys.executable, "-c", client_code, str(endpoint)], stdout=subprocess.PIPE)
    clients.append(abandoned)
    assert abandoned.stdout.readline() == b"header\n"
    abandoned.send_signal(signal.SIGKILL)
    assert abandoned.wait(timeout=2) == -signal.SIGKILL
    assert not Path(f"/proc/{abandoned.pid}").exists()
    assert get("after-killed-client")[0] == before
    assert not stamps.exists()
    times = {"pair": [], "serve": []}
    for i in range(51):
        order = ("pair", "serve") if i % 2 == 0 else ("serve", "pair")
        for name in order:
            start = time.perf_counter_ns()
            payload = pair() if name == "pair" else get(f"pilot-{i}")[0]
            elapsed = time.perf_counter_ns() - start
            assert payload == before, (i, name)
            times[name].append(elapsed)
    with socket.socket(socket.AF_UNIX) as blocked:
        blocked.settimeout(3)
        blocked.connect(str(endpoint))
        blocked.sendall(b'{"request_id":')
        time.sleep(.02)
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=3) == 0, proc.stderr.read()
    absent(proc)
    proc = server()
    proc.send_signal(signal.SIGKILL)
    assert proc.wait(timeout=3) == -signal.SIGKILL
    assert endpoint.is_socket(), "hard kill did not leave a stale socket"
    proc = server(stamped=True)
    body, png, reply = get("stamped-recovered", png=True)
    assert body == before and png.startswith(b"\x89PNG\r\n\x1a\n")
    rows = [json.loads(line) for line in stamps.read_bytes().splitlines()]
    assert [r["stage"] for r in rows] == [
        "native_geometry_begin", "native_pair_begin", "native_pair_end", "native_rgb_ready", "native_png_begin", "native_png_end"
    ]
    assert all(r["join_id"] == reply["join_id"] and r["boot_id"] == reply["boot_id"] and
               r["time_namespace_id"] == reply["time_namespace_id"] for r in rows)
    clocks = [reply["start_ns"], *(r["monotonic_ns"] for r in rows), reply["end_ns"]]
    assert all(a < b for a, b in zip(clocks, clocks[1:]))
    proc.stdin.close()
    assert proc.wait(timeout=3) == 0, proc.stderr.read()
    absent(proc)
    print("PASS live parity, idle renewal, 0600, holder refusal, client SIGKILL, server SIGTERM, stale socket after server SIGKILL, PNG/JSONL, stdin close, residual PID/socket")
    print("CPU affinity:", sorted(os.sched_getaffinity(0)))
    print("pair bytes", len(before), "sha256", hashlib.sha256(before).hexdigest())
    for name, values in times.items():
        print(f"{name} n={len(values)} p50_ms={percentile(values, .50):.3f} p95_ms={percentile(values, .95):.3f}")
finally:
    for child in [*clients, *servers, xvfb]:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=3)
