"""Run the provisioned R7 owner with Medicion receipts, or verify it offline."""

import argparse
from functools import partial
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import time
from unittest.mock import patch

from jsonschema import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "internal/headless"))
from fc_boot import BOOT_ID, Contract, Refusal, canonical, decode, digest, write_record
from fc_boot_medicion import (TOOLS_IDENTITY_UNAVAILABLE, bind_attempt, error_reason, finalize_missing,
                              qualification_state, retry_fields, run_identity, runner_command, runner_recovery)
from fc_boot_owner import (OWNER, OutcomeUnknown, ReconciliationRequired, authorize_job, launch_owner,
                           load_signers, main, owned, private_read, single_reservation)
from fc_boot_tier1 import NativeTier1, Tier1Policy, directory, require, verify_ancestor_caps


def read(path):
    return decode(private_read(path))


def emit_refusal(state, error, *, run_id=None):
    commands = runner_recovery(__file__, state, run_id)
    action = getattr(error, "action", {})
    reply = {"status": "R7_REFUSED" if isinstance(error, Refusal) else "R7_FAILED"}
    command, delay = commands["check"], None
    if isinstance(error, OutcomeUnknown):
        reply = {**error.reply, "next_action": "--replay-pending"}
        command, delay = commands["replay"], 0
    elif str(error) == TOOLS_IDENTITY_UNAVAILABLE:
        command = runner_command(__file__, state, "--describe")
    elif isinstance(error, ReconciliationRequired):
        reply = {"status": "R7_REFUSED", "code": error.reply["code"], "outcome": error.reply["outcome"]}
        action = error.reply
        command = commands["replay"]
    reason = action.get("reason") or error_reason(error)
    print(canonical({**reply, **retry_fields(reason, action.get("next_command") or command,
                                           retry_after=action.get("retry_after", delay))}).decode(),
          file=sys.stderr)


def config_for(owner, profile, ram):
    boot = BOOT_ID.read_text().strip()
    profile_sha = digest(profile)
    run = "r7-" + secrets.token_hex(16)
    cell, block = profile["profile_id"], run + "-aa"

    def job(leg):
        name = run + "-" + leg
        return {"admission": {"schema": "vp.admission_request/v1", "request_id": name,
                              "host_id": owner["host_id"], "boot_id": boot, "principal_id": OWNER,
                              "backend": "firecracker", "profile": profile, "profile_sha256": profile_sha,
                              "requested_ram_bytes": ram},
                "create_request_id": "create-" + name,
                "stage_identity": {"run_id": name, "cell_id": cell, "block_id": block, "arm": "A"}}

    now = time.monotonic_ns()
    ttl, = owner["accepted_grant_ttl_ns"]
    pair = {"schema": "vp.paired_reservation/v1", "reservation_id": run + "-pair",
            "cell_id": cell, "block_id": block, "host_id": owner["host_id"], "boot_id": boot,
            "design": "A/A", "profile_sha256": profile_sha, "draw_budget": 2,
            "max_concurrent": 1, "full_cap_bytes": ram,
            "opens_mono_ns": str(now), "closes_mono_ns": str(now + ttl)}
    return {**owner, "single": job("n1"), "pair": {"jobs": [job("a1"), job("a2")], "reservation": pair}}


def verify_preflight(policy, boot, attempt, journal):
    runtime = NativeTier1(policy, {"boot_id": boot, "attempt_id": attempt, "lease_id": attempt}, journal)

    class BeforeReservation(Exception):
        pass

    def stop_before_write(path, *args, **kwargs):
        require(path == runtime.scope, "Unexpected path in the R7 preflight")
        raise BeforeReservation

    try:
        with patch.object(Path, "mkdir", stop_before_write):
            runtime.before_boot()
    except BeforeReservation:
        verify_ancestor_caps(runtime.scope, policy.value["leaf_caps"])
        return
    raise Refusal("R7 preflight did not reach the reservation boundary")


def run(state, site, args):
    uid, gid = site["uid"], site["gid"]
    require((os.getuid(), os.getgid(), os.getgroups()) == (uid, gid, []),
            "R7 did not enter the provisioned same-user scope")
    owner = site["owner"]
    journal = Path(owner["journal_root"])
    directory(journal, private=True)
    socket_path = Path(owner["socket_path"])
    if args.replay_pending:
        private, owner, run_id = qualification_state(__file__, state, owner, args.run_id, replay=True)
        config_path = private / "owner.json"
        saved = read(config_path)
        require(all(saved.get(name) == value for name, value in owner.items()),
                "The pending R7 owner configuration differs from this installation")
        return main(["fcbootl", "--inside-owner", "--config", str(config_path), "--socket", str(socket_path),
                     "--replay-pending"], report_failure=partial(emit_refusal, state, run_id=run_id))
    if not (args.check or args.describe) and os.path.lexists(journal / "pending-tools.json"):
        error = OutcomeUnknown(read(journal / "pending-tools.json")["transaction_id"])
        error.action = retry_fields("OUTCOME_UNKNOWN", runner_recovery(__file__, state)["replay"], retry_after=0)
        if args.measurement_attempt is not None:
            finalize_missing(args.measurement_attempt, "held", "OUTCOME_UNKNOWN", retry=error.action)
        raise error

    revision = subprocess.check_output(
        ["git", "-C", site["tools_checkout"], "rev-parse", "HEAD"], text=True).strip()
    service = read(site["service"])
    policy_value = read(owner["tier1_policy"]["path"])
    profile = read(site["profile"])
    profile_sha = digest(profile)
    registration = service["profiles"][profile_sha]
    require(digest(policy_value) == owner["tier1_policy"]["sha256"]
            and profile_sha == site["profile_sha256"]
            and service["auth_mode"] == "same_user" and service["socket_path"] == str(socket_path)
            and service["host_id"] == owner["host_id"] and service["cgroup_root"] == policy_value["cgroup_root"]
            and service["runtime_root"] == policy_value["runtime_root"]
            and Path(service["ledger_root"]) / "evidence" == Path(policy_value["evidence_root"])
            and registration["tier"] == 1 and registration["guardian_digest_mode"] == "raw-sha256"
            and registration["guardian_sha256"] == profile["guardian_policy_sha256"],
            "The R7 same-user service, policy or profile pin differs")
    require(digest(read(owner["psi_policy_path"])) == owner["psi_policy_sha256"],
            "The R7 PSI policy pin differs")
    directory(Path(policy_value["evidence_root"]), private=True)
    info = socket_path.lstat()
    require(socket_path.resolve(strict=True) == socket_path and stat.S_ISSOCK(info.st_mode)
            and info.st_uid == uid and stat.S_IMODE(info.st_mode) == 0o600,
            "The provisioned same-user Tools socket is unavailable")
    live = Path(owner["contract_root"]) / "LIVE_LINES.jsonl"
    info = live.lstat()
    require(live.resolve(strict=True) == live and stat.S_ISREG(info.st_mode)
            and info.st_uid == uid and info.st_nlink == 1 and os.access(live, os.W_OK),
            "The R7 live output path is unavailable")

    config = config_for(owner, profile, site["requested_ram_bytes"])
    contract = Contract(owner["contract_root"])
    policy = Tier1Policy(policy_value)
    pair = config["pair"]["reservation"]
    contract.validate_pair(pair)
    contract.validate_pair(single_reservation(pair))
    for job in [config["single"], *config["pair"]["jobs"]]:
        authorize_job(contract, job, policy)
    load_signers(config)
    single = config["single"]
    verify_preflight(policy, single["admission"]["boot_id"], single["create_request_id"], journal)
    require(revision == site["tools_revision"],
            f"The R7 Tools checkout pin differs (expected {site['tools_revision']}, found {revision})")
    if args.check or args.describe:
        identity = run_identity(config) if args.describe else None
        print("R7_PREFLIGHT_OK")
        if identity is not None:
            print("MEDICION_BUILD " + canonical(identity).decode())
        return 0
    run_id = args.run_id
    if args.measurement_attempt is not None:
        bind_attempt(config, args.measurement_attempt)
        require(run_id is None or run_id == args.measurement_attempt.name, "MEDICION_RUN_ID_MISMATCH")
        run_id = args.measurement_attempt.name
    private, owner, run_id = qualification_state(__file__, state, owner, run_id, measurement=args.measurement_attempt)
    config_path = private / "owner.json"
    write_record(config_path, {**config, **owner, "qualification_id": run_id})
    recovery = runner_recovery(__file__, state, run_id)
    print("MEDICION_OWNER_RUN " + canonical({"run_id": run_id, "replay": recovery["replay"]}).decode(), flush=True)
    return main(["fcbootl", "--inside-owner", "--config", str(config_path), "--socket", str(socket_path),
                 "--live-lines", str(live)], report_failure=partial(emit_refusal, state, run_id=run_id),
                measurement=args.measurement_attempt if args.measurement_attempt is not None else True,
                measurement_recovery=recovery)


def entry():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True, help=argparse.SUPPRESS)
    parser.add_argument("--inside-scope", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--run-id", help="use or replay this private qualification identity")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--describe", action="store_true")
    mode.add_argument("--replay-pending", action="store_true")
    mode.add_argument("--measurement-attempt", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        directory(args.state, private=True)
        site = read(args.state / "site.json")
        if args.inside_scope:
            with owned(args.state):
                return run(args.state, site, args)
        uid, gid = site["uid"], site["gid"]
        require((os.getuid(), os.getgid()) == (uid, gid), "Use the R7 provisioned account")
        bootstrap = ("import os, sys; os.setgroups([]); os.setgid(int(sys.argv[1])); "
                     "os.setuid(int(sys.argv[2])); os.execv(sys.argv[3], sys.argv[3:])")
        command = ["/usr/bin/unshare", f"--map-user={uid}", f"--map-group={gid}",
                             f"--map-users=0:{site['subuid']}:1", f"--map-groups=0:{site['subgid']}:1",
                             "--setgroups", "allow", "--setuid", "0", "--setgid", "0",
                             "/usr/bin/python3", "-I", "-B", "-c", bootstrap, str(gid), str(uid),
                             sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--inside-scope", *sys.argv[1:]]
        return launch_owner(command, describe=True) if args.describe else launch_owner(command)
    except OutcomeUnknown as error:
        emit_refusal(args.state, error, run_id=args.run_id)
        return 4
    except Refusal as error:
        emit_refusal(args.state, error, run_id=args.run_id)
        return 4 if str(error) == "TOOLS_TRANSACTION_PENDING" else 1
    except (OSError, ValueError, KeyError, ValidationError, subprocess.SubprocessError) as error:
        emit_refusal(args.state, error, run_id=args.run_id)
        return 3


if __name__ == "__main__":
    raise SystemExit(entry())
