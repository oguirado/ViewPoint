#!/usr/bin/env bash
# Run only from a qualified Atalaya attach environment and a capped owner scope.
set -euo pipefail
unset DISPLAY WAYLAND_DISPLAY
exec python3 -B - "$@" <<'PY'
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import shlex
import subprocess
import sys
import tempfile


def fail(message):
    raise SystemExit(message)


def require(value, message):
    if not value:
        fail(message)
    return value


def run(argv, *, env=None, data=None, timeout=70):
    return subprocess.run(argv, env=env, input=data, capture_output=True,
                          text=True, timeout=timeout, check=False)


def decode(result):
    if result.stderr:
        diagnostic = json.loads(result.stderr)
        require(diagnostic.get("schema") == "vp.desk_refusal/v1",
                "The public entry emitted an unexpected diagnostic.")
    return json.loads(result.stdout)


def invoke(tool, args, request_id, lane, *, overrides=None):
    verb = {"vp_capsule_call": "capsule", "vp_guest_call": "guest", "vp_capture_call": "capture"}[tool]
    env = {**os.environ, **(overrides or {})}
    if lane == "mcp":
        rpc = {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
               "params": {"name": tool, "arguments": {
                   **args, "session_id": session_id,
                   "request_id": request_id, "dry_run": False,
               }}}
        reply = decode(run([sys.executable, "-B", str(mcp_path)], env=env, data=json.dumps(rpc) + "\n"))
        result = reply["result"]
        doc = result.get("_meta", {}).get("viewpoint/r34_refusal") if result["isError"] else None
        return not result["isError"], doc or json.loads(result["content"][0]["text"])
    envelope = {"schema": "vp.control.req/v1", "request_id": request_id, "op": tool,
                "context": {"session_id": session_id, "caller": "agent", "agent_instance": agent},
                "args": args, "dry_run": False}
    request_path = scratch / "request.json"
    request_path.write_text(json.dumps(envelope), encoding="utf-8")
    reply = run([sys.executable, "-B", "-m", "metaviewer_agents.mvctl", verb,
                 "--config", os.environ["MV_CORE_CONFIG"], "--socket", os.environ["MV_CORE_SOCKET"],
                 "--session-id", session_id, "--agent-instance", agent,
                 "--core-instance", os.environ["MV_CORE_INSTANCE"], "--timeout-ms", "60000",
                 "--max-line-bytes", "65536", "--max-reply-bytes", "65536", "--json-arg", str(request_path)],
                env=env)
    doc = decode(reply)
    if reply.returncode != 0 and doc.get("schema") == "vp.control.reply/v1" and doc.get("evidence"):
        evidence = doc["evidence"][0]
        with open(evidence["path"], "rb") as stream:
            raw = stream.read(262_145)
        require(len(raw) <= 262_144 and hashlib.sha256(raw).hexdigest() == evidence["sha256"],
                "The CLI r34 evidence digest did not verify.")
        doc = json.loads(raw)
    return reply.returncode == 0, doc


def call(tool, args, label, lane):
    ok, doc = invoke(tool, args, f"{tag}-{label}", lane)
    require(ok and doc.get("ok") is True, f"{label} refused ({doc.get('code')}).")
    return doc


def read_private(path):
    with open(path, "rb") as stream:
        raw = stream.read(262_145)
    require(len(raw) <= 262_144, "Oversized desk evidence.")
    return json.loads(raw)


def checked_frame(result):
    frame = result["frame"]
    with open(frame["path"], "rb") as stream:
        pixels = stream.read(1280 * 900 * 3 + 1)
    require(frame["format"] == "rgb24" and len(pixels) == frame["width"] * frame["height"] * 3
            and hashlib.sha256(pixels).hexdigest() == frame["sha256"], "Guest frame digest did not verify.")
    return frame


def joined_release(capsule, stop):
    run_id = capsule.removeprefix("desk-")
    evidence = stop["evidence"]
    require(len(evidence) == 1, "The public stop did not return a signed release receipt.")
    attempt = Path(owner_doc["journal_root"]) / capsule
    receipt_path = attempt / "release.json"
    require(Path(evidence[0]["path"]) == receipt_path, "Release evidence names a different run.")
    with receipt_path.open("rb") as receipt_file:
        raw = receipt_file.read(262_145)
    require(len(raw) <= 262_144 and hashlib.sha256(raw).hexdigest() == evidence[0]["sha256"],
            "Release receipt digest did not verify.")
    sys.path[:0] = [str(root / "daemon-adapter" / "tools"), str(root / "daemon-adapter" / "internal" / "headless")]
    from b5_desk_driver import Ledger
    from fc_boot import verify_release
    from qemu_desk import DeskContract
    from fc_boot_owner import load_public_signer
    release = json.loads(raw)
    grant, witness = (read_private(attempt / leaf) for leaf in ("grant.json", "witness.json"))
    verify_release(DeskContract(owner_doc["contract_root"]), release, grant, witness,
                   load_public_signer(owner_doc["tools_signer"]))
    header = read_private(attempt / "attempt.json")
    require(header["ledger"]["path"] == str(ledger_path) and header["run"] == run_id,
            "The released desk does not bind the owning ledger.")
    ledger = Ledger(ledger_path, run_id, identity={key: header["ledger"][key] for key in ("device", "inode")})
    with closing(ledger.attempt_rows()) as rows:
        relevant = [row for row in rows if row["event"] in {"START", "END"}]
    require(len(relevant) == 2 and [row["event"] for row in relevant] == ["START", "END"]
            and all(row["resource"] == "vm-desk:notepad-vm" for row in relevant)
            and relevant[-1]["rc"] == 0, "Desk release has no unique START/END chain.")
    replay_argv = [sys.executable, "-B", str(root / "daemon-adapter/tools/b5_desk_driver.py"),
                   "--config", str(owner_path), "--run-id", run_id, "--replay",
                   "--desk-transaction", header["transactions"]["release"], "--live-lines", str(ledger_path)]
    replayed = run(replay_argv)
    require(replayed.returncode == 0 and decode(replayed) == release,
            "The same-run release replay did not reproduce the signed receipt.")
    return {"start": relevant[0], "end": relevant[1], "release": evidence[0]}


def guardian_recovery(lane):
    bad_guardian = scratch / "invalid-guardian.json"
    private_owner = scratch / "owner.json"
    bad_guardian.write_text('{"memory_high":9007199254740993}', encoding="ascii")
    bad_guardian.chmod(0o600)
    config = {**owner_doc, "guardian": {**owner_doc["guardian"], "path": str(bad_guardian)}}
    private_owner.write_text(json.dumps(config), encoding="utf-8")
    private_owner.chmod(0o600)
    overrides = {"MV_DESK_OWNER_CONFIG": str(private_owner)}
    if lane == "mcp":
        session = read_private(Path(os.environ["VP_MCP_SESSION"]))
        attachment = scratch / "guardian-attach.env"
        with open(session["attach_env"], encoding="utf-8") as source:
            attach_text = source.read(65_537)
        require(len(attach_text) <= 65_536, "The MCP attach record exceeded its bound.")
        attachment.write_text(attach_text + "\nMV_DESK_OWNER_CONFIG=" + shlex.quote(str(private_owner)) + "\n",
                              encoding="utf-8")
        session_path = scratch / "guardian-mcp.json"
        session_path.write_text(json.dumps({**session, "attach_env": str(attachment)}), encoding="utf-8")
        overrides["VP_MCP_SESSION"] = str(session_path)
    request_id = f"{tag}-guard-{lane}"
    expected_run = hashlib.sha256(f"qemu-desk-add:{request_id}".encode()).hexdigest()[:32]
    ok, refusal = invoke("vp_capsule_call", {"op": "add", "kind": "vm", "mode": "agent",
                                             "profile_id": "notepad-vm"}, request_id, lane, overrides=overrides)
    require(not ok and refusal["code"] == "DESK_GUARDIAN_POLICY_MISMATCH" and refusal["run"] == expected_run,
            "Guardian negative control did not return the same-run refusal.")
    argv = refusal["next_command"]["argv"]
    driver = str(root / "daemon-adapter/tools/b5_desk_driver.py")
    require(argv[:3] == [sys.executable, "-B", driver]
            and argv[3:8] == ["--config", str(private_owner), "--run-id", expected_run, "--open"],
            "Guardian recovery named a different driver, owner, or run.")
    private_owner.write_text(json.dumps(owner_doc), encoding="utf-8")
    recovered = run(argv)
    try:
        require(recovered.returncode == 0 and decode(recovered)["run"] == expected_run,
                "The emitted guardian recovery did not open the original run.")
    finally:
        cleaned = run([*argv[:7], "--stop", *argv[8:]])
        require(cleaned.returncode == 0 and decode(cleaned)["run"] == expected_run,
                "Guardian recovery did not settle the original run.")


lane = sys.argv[1] if len(sys.argv) == 2 else ""
require(lane in {"cli", "mcp"}, "Usage: G02_RUN.sh cli|mcp")
root = Path(os.environ["G02_ROOT"]).resolve(strict=True)
schema_path = root / "components" / "vp-direct" / "schemas" / "adapter_ops.json"
policy = read_private(schema_path)
for tool, op in (("vp_capsule_call", "add"), ("vp_guest_call", "focus"),
                 ("vp_guest_call", "input"), ("vp_capture_call", "guest_frame"),
                 ("vp_capsule_call", "role_switch"), ("vp_capsule_call", "stop")):
    row = policy[tool]["ops"][op]
    require(row["supported"] and row["binding"]["kind"] == "core_route",
            f"{tool}.{op} is ABSENT — do not invent. No desk was opened.")
require(policy["vp_capsule_call"]["ops"]["role_switch"]["operator_only"], "Operator role is not protected.")

owner_path = Path(os.environ["MV_DESK_OWNER_CONFIG"]).resolve(strict=True)
owner_doc = read_private(owner_path)
ledger_path = Path(os.environ["G02_LIVE_LINES"]).resolve(strict=True)
require(owner_doc["live_lines"] == str(ledger_path), "Attach and owner select different LIVE_LINES ledgers.")
session_id, agent = os.environ["MV_SESSION"], os.environ["MV_AGENT"]
mcp_path = root / "hackathon" / "mcp" / "vp_mcp" / "vp_mcp.py"
preflight = run([sys.executable, "-B", str(root / "daemon-adapter/tools/b5_r3_install_preflight.py"),
                 "--pins", os.environ["G02_INSTALL_PINS"], "--live-lines", str(ledger_path),
                 "--socket", owner_doc["socket_path"]])
require(preflight.returncode == 0 and decode(preflight)["outcome"] == "ready", "The installed B5 preflight refused.")
tag = "g02-" + secrets.token_hex(8)
marker = "ATALAYA-" + tag
capsule = None
with tempfile.TemporaryDirectory(prefix="g02-", dir=os.environ["G02_STATE"]) as directory:
    scratch = Path(directory)
    try:
        opened = call("vp_capsule_call", {"op": "add", "kind": "vm", "mode": "agent",
                                         "profile_id": "notepad-vm"}, "add", lane)["result"]
        capsule = opened["capsule_id"]
        target = {"capsule_id": capsule, "incarnation": opened["incarnation"]}
        call("vp_guest_call", {"op": "focus", **target}, "focus", lane)
        call("vp_guest_call", {"op": "input", "text": marker, **target}, "type", lane)
        call("vp_guest_call", {"op": "input", "keys": ["ctrl", "s"], **target}, "save", lane)
        before = call("vp_capture_call", {"op": "guest_frame", **target}, "capture", lane)["result"]
        require(before.get("document", "").count(marker) == 1, "The saved guest note lacks a unique marker.")
        print(json.dumps({"capture_before_takeover": checked_frame(before)}, sort_keys=True))
        fail("The authenticated operator entry for G02 steps 5 and 6 is ABSENT — do not invent.")
    finally:
        if capsule:
            stopped = call("vp_capsule_call", {"op": "stop", "capsule_id": capsule}, "stop", lane)
            print(json.dumps(joined_release(capsule, stopped), sort_keys=True))
    guardian_recovery(lane)
PY
