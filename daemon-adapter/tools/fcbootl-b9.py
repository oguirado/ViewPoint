"""Run the provisioned B9 batch owner or verify its installation offline."""

import argparse
from functools import partial
import os
from pathlib import Path
import secrets
import shlex
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_private_key
from jsonschema import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "internal/headless"))
from fc_boot import (BOOT_ID, WITNESS_BINDING, Contract, Refusal, RuntimeFailure, canonical, decode,
                     digest, hash_bytes, make_witness, selected, verify_signature, write_record)
from fc_boot_owner import (OWNER, OutcomeUnknown, ReconciliationRequired, SocketTools, authorize_job,
                           launch_owner, main as owner_main, owned, private_read, settle_release, signing_key)
from fc_boot_tier1 import (BATCH_PROFILE_SHA256, NEVER_STARTED, NativeTier1, Tier1Policy,
                          directory, read_pin, verify_ancestor_caps)


# JCS digest of the complete receipt published in the accepted R7 live log.
R7_RELEASE_SHA256 = "a6ccf608f8b9471b68a71c3baf1ab155a0efa152333a01f8257c300e16ddb79f"


class B9Refusal(Refusal):
    """A B9 check with a reason safe to publish."""


class PendingTransaction(B9Refusal):
    """A fresh run must yield to replay of the journaled transaction."""


def require(condition, reason):
    if not condition:
        raise B9Refusal(reason)


def emit_refusal(state, check, error):
    action = getattr(error, "action", {})
    details = {}
    retry_after = None
    next_flag = "--check"
    reason = f"B9 could not complete the operation ({type(error).__name__})."
    if isinstance(error, B9Refusal):
        reason = str(error)
    if isinstance(error, PendingTransaction):
        retry_after = 0
        next_flag = "--replay-pending"
    elif isinstance(error, OutcomeUnknown):
        details = error.reply
        reason = "Tools may have committed the journaled transaction."
        next_flag = "--replay-pending"
    elif isinstance(error, ReconciliationRequired):
        details = {name: error.reply[name] for name in ("outcome", "code")}
        action = error.reply
        reason = "Tools requires reconciliation of the journaled transaction."
    elif isinstance(error, InvalidSignature):
        reason = "The provisioned witness signature could not be verified."
    command = shlex.join([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                          "--state", os.path.abspath(state), next_flag])
    reply = {**details, "status": "B9_PREFLIGHT_REFUSED" if check else "B9_REFUSED",
             "reason": action.get("reason") or getattr(error, "reason", None) or reason,
             "retry_after": action.get("retry_after", retry_after),
             "next_command": action.get("next_command") or command}
    print(canonical(reply).decode(), file=sys.stderr)


def read_record(path):
    return decode(private_read(path))


def provisioned_witness(site, contract):
    signer = site["owner"]["main_signer"]
    path = Path(signer["key_path"])
    require(signer["iss"] == OWNER and path.resolve(strict=True) == path,
            "The provisioned MAIN witness path or issuer differs")
    key = load_pem_private_key(private_read(path), password=None)
    require(isinstance(key, Ed25519PrivateKey), "The MAIN witness key must use Ed25519")
    fingerprint = hash_bytes(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
    require(fingerprint == signer["kid"], "The MAIN witness key differs from the R7-accepted identity")
    main_key, sign = signing_key(OWNER, fingerprint, key)
    attempt = Path(site["r7_accepted_attempt"])
    witness = contract.validate("reap_witness", read_record(attempt / "witness.json"))
    receipt = contract.validate("release_receipt", read_record(attempt / "release.json"))
    verify_signature(witness, *main_key)
    require(digest(receipt) == R7_RELEASE_SHA256, "The accepted R7 release digest differs")
    require(receipt["receipt_id"] == site["r7_release_id"]
            and receipt["disposition"] == "released"
            and receipt["proof_ref"] == {"id": witness["witness_id"], "sha256": digest(witness)}
            and selected(receipt, WITNESS_BINDING) == selected(witness, WITNESS_BINDING),
            "The accepted R7 release does not bind this MAIN witness")
    return main_key, sign


def verify_settlement(state, contract, owner, main_key, sign, ram):
    # Give the probe its own host, boot and attempt identities. Only an
    # ephemeral verifier can sign the inbound receipt, and there is no socket.
    probe = "b9-preflight-" + secrets.token_hex(16)
    binding = {"host_id": probe, "boot_id": str(uuid4()), "slot_id": probe, "lease_id": probe,
               "epoch": 1, "attempt_id": probe, "profile_sha256": BATCH_PROFILE_SHA256,
               "backend": "firecracker"}
    reference = {"id": probe, "sha256": digest(binding)}
    grant = {**binding, "ram_reservation_bytes": ram, "receipt_ref": reference}
    witness = make_witness(contract, grant, NEVER_STARTED, reference, "1", sign, main_key)
    verifier, sign_receipt = signing_key("b9-offline-fixture", probe, Ed25519PrivateKey.generate())
    receipt = {"schema": "vp.slot_release_receipt/v1", **binding, "released_mono_ns": "2",
               "release_basis": NEVER_STARTED["kind"], "disposition": "released", "receipt_id": probe,
               "prior_admission_receipt_ref": reference,
               "proof_ref": {"id": witness["witness_id"], "sha256": digest(witness)}}
    incorrect = sign_receipt({**receipt, "ram_released_bytes": ram - 1})
    correct = sign_receipt({**receipt, "ram_released_bytes": ram})

    class OfflineTools(SocketTools):
        response = incorrect

        def _exchange(self, frame, request):
            require(request == self._load() and request["op"] == "release",
                    "The release transaction was not durably journaled")
            self._validate_reply(self.response, request)
            return self.response

    with TemporaryDirectory(prefix="release-check-", dir=state) as temporary:
        root = Path(temporary)
        attempt = root / probe
        attempt.mkdir(mode=0o700)
        write_record(attempt / "witness.json", witness)
        client = OfflineTools(root, contract, owner["socket_path"], tier1=True)
        claim = {**binding, "principal_id": OWNER}
        client._persist({"op": "claim", "body": claim, "transaction_id": secrets.token_hex(16)})
        reply = client.release_claim(claim, witness)
        pending = client._load()
        try:
            settle_release(client, contract, attempt, grant, witness, reply, verifier, main_key)
        except RuntimeFailure as error:
            require(str(error) == "release receipt does not settle this attempt"
                    and client._load() == pending and not (attempt / "release.json").exists(),
                    "The invalid release receipt changed settlement state")
        else:
            raise B9Refusal("A release receipt for the wrong RAM amount settled the claim")

        def settle(saved_witness, reply):
            require(client._load() == pending, "Release replay changed the pending transaction")
            return settle_release(client, contract, attempt, grant, saved_witness, reply, verifier, main_key)

        client.response = correct
        require(client.replay_pending(recover_release=settle) == correct
                and read_record(attempt / "release.json") == correct and not client.pending.exists(),
                "The matching receipt did not settle the journaled release")


def before_reservation(policy, boot, attempt, journal):
    runtime = NativeTier1(policy, {"boot_id": boot, "attempt_id": attempt, "lease_id": attempt}, journal)

    class BoundaryReached(Exception):
        pass

    def refuse_write(path, *args, **kwargs):
        require(path == runtime.scope, "Unexpected write in B9 preflight")
        raise BoundaryReached

    try:
        with patch.object(Path, "mkdir", refuse_write):
            runtime.before_boot()
    except BoundaryReached:
        verify_ancestor_caps(runtime.scope, policy.value["leaf_caps"])
        return
    raise B9Refusal("B9 preflight did not reach the reservation boundary")


def jobs(owner, profile, boot, ram, ttl):
    run = "b9-" + secrets.token_hex(16)
    cell, block = profile["profile_id"], run + "-aa"

    def job(leg):
        name = run + "-" + leg
        return {"admission": {"schema": "vp.admission_request/v1", "request_id": name,
                              "host_id": owner["host_id"], "boot_id": boot, "principal_id": OWNER,
                              "backend": "firecracker", "profile": profile, "profile_sha256": BATCH_PROFILE_SHA256,
                              "requested_ram_bytes": ram},
                "create_request_id": "create-" + name,
                "stage_identity": {"run_id": name, "cell_id": cell, "block_id": block, "arm": "A"}}

    now = time.monotonic_ns()
    pair = {"schema": "vp.paired_reservation/v1", "reservation_id": run + "-pair",
            "cell_id": cell, "block_id": block, "host_id": owner["host_id"], "boot_id": boot,
            "design": "A/A", "profile_sha256": BATCH_PROFILE_SHA256, "draw_budget": 2,
            "max_concurrent": 1, "full_cap_bytes": ram,
            "opens_mono_ns": str(now), "closes_mono_ns": str(now + ttl)}
    return {**owner, "single": job("n1"), "pair": {"jobs": [job("a1"), job("a2")], "reservation": pair}}


def run(state, check, replay):
    site = read_record(state / "site.json")
    owner = site["owner"]
    socket_path = Path(owner["socket_path"])
    uid, gid = site["uid"], site["gid"]
    require((os.getuid(), os.getgid(), os.getgroups()) == (uid, gid, []),
            "The B9 owner did not enter the provisioned same-user scope")
    journal = Path(owner["journal_root"])
    directory(journal, private=True)
    config_path = state / "owner.json"
    owner_args = ["fcbootl", "--inside-owner", "--config", str(config_path), "--socket", str(socket_path)]
    report_failure = partial(emit_refusal, state, check)
    if not (check or replay) and os.path.lexists(journal / "pending-tools.json"):
        raise PendingTransaction("A B9 Tools transaction is pending.")
    contract = Contract(owner["contract_root"])
    signer, sign = provisioned_witness(site, contract)
    if replay:
        saved = read_record(config_path)
        require(all(saved.get(name) == value for name, value in owner.items()),
                "The pending B9 owner configuration differs from this installation")
        return owner_main([*owner_args, "--replay-pending"], report_failure=report_failure)

    profile = read_record(site["profile"])
    require(digest(profile) == BATCH_PROFILE_SHA256, "The deployed batch profile differs from the B9 pin")
    read_pin(site["initramfs"], profile["image"]["image_sha256"])
    provenance = profile["credential_provenance"]
    require(digest(read_record(site["provenance"])) == provenance["sha256"]
            and Path(site["provenance"]).name == provenance["id"],
            "The batch credential provenance pin differs")
    service = read_record(site["service"])
    policy_value = read_record(owner["tier1_policy"]["path"])
    require(digest(policy_value) == owner["tier1_policy"]["sha256"], "The installed B9 policy pin differs")
    require(service["auth_mode"] == "same_user" and service["socket_path"] == str(socket_path)
            and service["host_id"] == owner["host_id"] and service["cgroup_root"] == policy_value["cgroup_root"]
            and service["runtime_root"] == policy_value["runtime_root"]
            and Path(service["ledger_root"]) / "evidence" == Path(policy_value["evidence_root"]),
            "The same-user Tools service binding differs")
    profiles = service.get("profiles")
    registered = profiles.get(BATCH_PROFILE_SHA256) if isinstance(profiles, dict) else None
    expected = site["registration"]
    require(isinstance(registered, dict) and registered.get("tier") == 1
            and isinstance(expected, dict) and bool(expected)
            and all(name in registered and registered[name] == value for name, value in expected.items()),
            "Tools has not registered the provisioned B9 batch profile")
    directory(Path(policy_value["evidence_root"]), private=True)
    info = socket_path.lstat()
    require(socket_path.resolve(strict=True) == socket_path and stat.S_ISSOCK(info.st_mode)
            and info.st_uid == uid and stat.S_IMODE(info.st_mode) == 0o600,
            "The provisioned same-user Tools socket is unavailable")
    psi = read_record(owner["psi_policy_path"])
    require(digest(psi) == owner["psi_policy_sha256"] and psi["mode"] in {"shadow", "enforce"},
            "The Tools PSI policy pin differs")
    live_lines = Path(owner["contract_root"]) / "LIVE_LINES.jsonl"
    info = live_lines.lstat()
    require(live_lines.resolve(strict=True) == live_lines and stat.S_ISREG(info.st_mode)
            and info.st_uid == uid and info.st_nlink == 1 and os.access(live_lines, os.W_OK),
            "The B9 live output path is unavailable")

    policy = Tier1Policy(policy_value)
    boot, ram = BOOT_ID.read_text().strip(), site["requested_ram_bytes"]
    ttl, = owner["accepted_grant_ttl_ns"]
    config = jobs(owner, profile, boot, ram, ttl)
    contract.validate_pair(config["pair"]["reservation"])
    for job in (config["single"], *config["pair"]["jobs"]):
        authorize_job(contract, job, policy)
    before_reservation(policy, boot, config["single"]["create_request_id"], journal)
    if check:
        verify_settlement(state, contract, owner, signer, sign, ram)
        write_record(state / "preflight.json", {"status": "B9_PREFLIGHT_OK", "profile_sha256": BATCH_PROFILE_SHA256,
                     "main_signer": {"iss": signer[0], "kid": signer[1], "alg": "Ed25519"},
                     "r7_release_id": site["r7_release_id"], "tools_socket": str(socket_path),
                     "r7_release_sha256": R7_RELEASE_SHA256, "registration": "verified_offline",
                     "settlement": "offline", "wrong_ram_receipt": "refused", "release_replay": "settled"},
                     replace=True)
        print("B9_PREFLIGHT_OK")
        return 0

    write_record(config_path, config, replace=True)
    return owner_main([*owner_args, "--live-lines", str(live_lines)], report_failure=report_failure)


def entry():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--inside-scope", action="store_true", help=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="verify offline without contacting Tools")
    mode.add_argument("--replay-pending", action="store_true", help="recover the journaled Tools transaction")
    args = parser.parse_args()
    os.umask(0o077)
    state = args.state
    try:
        directory(state, private=True)
        if args.inside_scope:
            with owned(state):
                if args.check:
                    (state / "preflight.json").unlink(missing_ok=True)
                return run(state, args.check, args.replay_pending)
        site = read_record(state / "site.json")
        uid, gid = site["uid"], site["gid"]
        require((os.getuid(), os.getgid()) == (uid, gid), "The runner must use the provisioned account")
        bootstrap = ("import os, sys; os.setgroups([]); os.setgid(int(sys.argv[1])); "
                     "os.setuid(int(sys.argv[2])); os.execv(sys.argv[3], sys.argv[3:])")
        command = ["/usr/bin/unshare", f"--map-user={uid}", f"--map-group={gid}",
                   f"--map-users=0:{site['subuid']}:1", f"--map-groups=0:{site['subgid']}:1",
                   "--setgroups", "allow", "--setuid", "0", "--setgid", "0",
                   "/usr/bin/python3", "-I", "-B", "-c", bootstrap, str(gid), str(uid),
                   sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--inside-scope", *sys.argv[1:]]
        return launch_owner(command)
    except (OSError, ValueError, KeyError, InvalidSignature, RuntimeFailure, ValidationError,
            subprocess.SubprocessError) as error:
        emit_refusal(state, args.check, error)
        return 1


if __name__ == "__main__":
    raise SystemExit(entry())
