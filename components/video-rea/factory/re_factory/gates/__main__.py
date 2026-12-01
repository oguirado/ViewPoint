# SPDX-License-Identifier: AGPL-3.0-only
"""Run or verify the scoped RE Factory G-ALL receipt."""

import argparse
import os
import re
import selectors
import signal
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from time import monotonic

from slot_host.projections.schema import digest
from slot_host.runtime.receipts import receipt_digest

from ..kernel import Digest, KernelError, canonical_s, decode_json, publish, validate_envelope, worst_rc
from ..kernel.profiles import is_sha256
from ..kernel.records import STATUS

GATES = Path(__file__).resolve().parent
COMPONENT = GATES.parents[2]
REPO = COMPONENT.parents[1]
GATE_PATH = GATES.relative_to(REPO).as_posix()
SOURCES = ("__init__.py", "__main__.py", "checks.py", "test_gates.py")
AF_ROOT = Path("/home/OPERATOR/Documentos/publish/viewpoint-asset-factory/components/asset-factory")
MED_ROOT = Path("/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/campaigns/vp-medicion-0/engine-repo")
ACCEPTED = {
    "K1": "4f15d2f441ba64e1a812b6cb54e99d15dfe5fe57",
    "K2": "326ad2b1b00968dbd24c24b2eb8a4ec9a85be46e",
}
SCOPE = "RF-K/K3 fixture skeleton"
SCOPED = ("kernel-parity", "pins", "projections", "oracle-bank-q1", "adverse-fixtures", "stub-scan")
DEFERRED = {
    "licensing-notice": "Complete NOTICE text is AUSENTE pending the declaration of REF.",
    "documentation-ratio": "Documentation ratio threshold is AUSENTE.",
    "ram-only-frames": "Frame stage is AUSENTE from this scope. The disk-frame control belongs to W1.",
}
REQUIRED = (*SCOPED, *DEFERRED)
CASES = {
    "admit-and-project", "outside-record-replay-compare", "perception-and-pool",
    "freshness-and-value-semantics", "event-and-presentation-time", "custody-and-wrong-binding",
    "transport-parity-and-retry", "oracle-independence-and-coverage", "update-and-remove",
}
MEMORY = {"memory.high": 6 * 2**30, "memory.max": 8 * 2**30, "memory.swap.max": 0}
MAX_OUTPUT = 2 * 2**20
DEADLINE_S = 30
REPORT = "report.json"
REPORT_SCHEMA = "re.g-all.report/v1"
RECEIPT_SCHEMA = "re.g-all/v1"


def require(condition, reason, detail="$", *, rc=2):
    if not condition:
        raise KernelError(reason, detail, rc=rc)


def git(*argv):
    return subprocess.run(
        ("git", *argv), cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**child_env(), "GIT_OPTIONAL_LOCKS": "0"}, check=True, timeout=DEADLINE_S,
    ).stdout


def child_env():
    return {
        "PATH": os.defpath, "PYTHONPATH": os.pathsep.join(
            map(str, (COMPONENT, MED_ROOT, AF_ROOT))),
        "REA_K1_AF_ROOT": str(AF_ROOT),
    }


def pinned_checkout(revision):
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "unpinned_checkout")
    require(git("rev-parse", "--verify", "HEAD").decode().strip() == revision, "checkout_pin_mismatch", rc=5)
    for accepted in ACCEPTED.values():
        git("merge-base", "--is-ancestor", accepted, revision)
    require(not git("status", "--porcelain=v1", "--untracked-files=all", "--", ".", f":(exclude){GATE_PATH}"),
            "dirty_checkout")
    return {"commit": revision, "accepted_dependencies": ACCEPTED,
            "gate_sources": {name: raw_ref((GATES / name).read_bytes()) for name in SOURCES}}


def scope_limits():
    fields = Path("/proc/self/cgroup").read_text().splitlines()
    unified = [line[3:] for line in fields if line.startswith("0::/")]
    require(len(unified) == 1, "memory_scope_missing")
    cgroup = Path(unified[0])
    require(cgroup.name.endswith(".scope") and "user.slice" in cgroup.parts, "memory_scope_missing")
    base = Path("/sys/fs/cgroup") / cgroup.relative_to("/")
    limits = {name: (base / name).read_text().strip() for name in MEMORY}
    require(limits == {name: str(size) for name, size in MEMORY.items()}, "memory_scope_mismatch")
    return {"cgroup": cgroup.as_posix(), **MEMORY}


def raw_ref(raw):
    return Digest("R", "sha256_rea_raw_pin", sha256(raw).hexdigest()).as_record()


def run_owned(argv, timeout=DEADLINE_S):
    deadline = monotonic() + timeout
    with subprocess.Popen(argv, cwd=COMPONENT, env=child_env(), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True) as process:
        output = bytearray()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise KernelError("leg_deadline", rc=6)
                    data = os.read(process.stdout.fileno(), 65536)
                    if not data:
                        break
                    output.extend(data)
                    require(len(output) <= MAX_OUTPUT, "leg_output_limit", rc=6)
                selector.unregister(process.stdout)
                # Wait without reaping the group leader, so its ID cannot be reused
                # before we clean up any surviving children in the group.
                pid_fd = os.pidfd_open(process.pid)
                try:
                    selector.register(pid_fd, selectors.EVENT_READ)
                    require(selector.select(max(0, deadline - monotonic())), "leg_deadline", rc=6)
                finally:
                    os.close(pid_fd)
            info = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT)
            rc = info.si_status if info.si_code == os.CLD_EXITED else -info.si_status
            return rc, bytes(output)
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


def verify_projection(payload):
    routes = payload["route_availability"]
    require(payload["slot_id"] == "rea" and routes["ext.rea"] == "not_installed"
            and payload["unresolved_conformance_refs"] == [] and is_sha256(payload["manifest_digest"]),
            "invalid_projection", rc=5)
    projections = ("cli_shapes", "json_contracts", "mcp_tools", "router_rows")
    require(all(payload[name] for name in projections), "empty_projection", rc=5)


def verify_bank(payload, projection):
    require(payload["passed"] is True and payload["execution_profile"] == "offline_fixture"
            and payload["slot_id"] == "rea" and payload["manifest_digest"] == projection["manifest_digest"]
            and payload["projection_sha256"] == digest(projection), "q1_projection_mismatch", rc=5)
    cases = payload["cases"]
    require(cases.keys() == CASES, "q1_case_coverage", rc=5)
    for case_id, pair in cases.items():
        require(pair.keys() == {"nominal", "negative"}, "q1_polarity_coverage", case_id, rc=5)
        for polarity, row in pair.items():
            where = f"{case_id}/{polarity}"
            nominal = polarity == "nominal"
            require(row["passed"] is True and row["code"] == row["expected_code"]
                    and (row["code"] == "ORACLE_PASS") == nominal
                    and row["outcome"] == ("pass" if nominal else "fail")
                    and row["assertions"] and all(value is True for value in row["assertions"].values()),
                    "q1_verdict_mismatch", where, rc=5)
            require(row["receipt"] and row["receipt_sha256"] == receipt_digest(row["receipt"])
                    and row["record_sha256"] == digest({k: v for k, v in row.items() if k != "record_sha256"}),
                    "q1_receipt_mismatch", where, rc=5)


def result(name, rc, *, reason=None, evidence=None):
    return {"leg": name, "rc": rc, "status": STATUS[rc], "reason": reason, "receipt": evidence}


def run_leg(name, artifacts):
    adapter = ("-m", "slot_host.adapters.rea.adapter_gate")
    commands = {"projections": (*adapter, "--projections"), "oracle-bank-q1": adapter}
    argv = [sys.executable, "-B", *commands.get(name, ("-m", f"{__package__}.checks", name))]
    try:
        rc, raw = run_owned(argv)
        if rc != 0:
            reason = raw[-3600:].decode(errors="replace").strip() or f"Child exited with code {rc}."
            return result(name, rc if rc in STATUS else 5 if name in commands and rc == 1 else 2, reason=reason)
        require(raw, "ok_without_receipt", name)
        payload = decode_json(raw, profile="R")
        if name == "projections":
            verify_projection(payload)
        elif name == "oracle-bank-q1":
            require("projections.json" in artifacts, "q1_projection_missing", rc=3)
            verify_bank(payload, decode_json(artifacts["projections.json"], profile="R"))
        else:
            require(isinstance(payload, dict) and payload.get("checks"), "empty_leg_coverage", name)
        filename = name + ".json"
        artifacts[filename] = raw
        return result(name, 0, evidence={"path": filename, **raw_ref(raw)})
    except KernelError as error:
        return result(name, error.rc, reason=str(error))
    except (KeyError, AttributeError, OSError, TypeError, ValueError) as error:
        return result(name, 2, reason=f"invalid_leg_output: {error}")


def verdict(rows):
    rc = worst_rc(row["rc"] for row in rows)
    return {"rc": rc, "status": STATUS[rc]}


def assemble(checkout, scope, rows):
    return {"schema": REPORT_SCHEMA, "scope": SCOPE, "memory_scope": scope,
            "checkout": checkout, "legs": rows,
            "scoped": verdict(rows[:len(SCOPED)]), "full": verdict(rows)}


def verify_report(report, artifacts):
    require(report["schema"] == REPORT_SCHEMA and report["scope"] == SCOPE, "report_scope_mismatch")
    rows = report["legs"]
    require(tuple(row["leg"] for row in rows) == REQUIRED, "missing_or_unexpected_leg")
    paths = set()
    for row in rows:
        name, rc, reason, ref = row["leg"], row["rc"], row["reason"], row["receipt"]
        require(type(rc) is int and rc in STATUS and row["status"] == STATUS[rc], "rc_status_mismatch", name)
        if name in DEFERRED:
            require(rc == 3 and reason == DEFERRED[name], "deferred_leg_misrepresented", name)
        if rc == 0:
            require(isinstance(ref, dict) and reason is None, "ok_without_receipt", name)
            path = name + ".json"
            require(path in artifacts, "ok_without_receipt", name)
            require(ref == {"path": path, **raw_ref(artifacts[path])}, "leg_receipt_mismatch", name, rc=5)
            paths.add(path)
        else:
            require(isinstance(reason, str) and reason.strip() and ref is None, "missing_leg_reason", name)
    require(paths == artifacts.keys(), "leg_receipt_inventory")
    require(report["scoped"] == verdict(rows[:len(SCOPED)]) and report["full"] == verdict(rows),
            "aggregate_rc_mismatch")
    require(report["scoped"]["rc"] != 0 or all(row["rc"] == 0 for row in rows[:len(SCOPED)]),
            "aggregate_rc_mismatch")
    require(report["full"]["rc"] != 0, "aggregate_rc_mismatch")
    scope = report["memory_scope"]
    require({key: scope.get(key) for key in MEMORY} == MEMORY
            and isinstance(scope.get("cgroup"), str) and scope["cgroup"].endswith(".scope"),
            "memory_scope_mismatch")
    checkout = report["checkout"]
    require(re.fullmatch(r"[0-9a-f]{40}", checkout["commit"])
            and checkout["accepted_dependencies"] == ACCEPTED
            and checkout["gate_sources"].keys() == set(SOURCES), "checkout_metadata_mismatch")
    for name, pin in checkout["gate_sources"].items():
        require(pin["profile"] == "R" and pin["digest_method"] == "sha256_rea_raw_pin"
                and is_sha256(pin["sha256"]), "checkout_metadata_mismatch", name)


def receipt_for(report):
    return {
        "schema": RECEIPT_SCHEMA, "kind": "result", "slot": "G-ALL", "request_id": SCOPE,
        "provider_revision": report["checkout"]["commit"], **report["scoped"],
        "full": report["full"],
        "receipts": [{"schema": REPORT_SCHEMA, "path": REPORT,
                      **Digest("S", "sha256_strict", sha256(canonical_s(report)).hexdigest()).as_record()}],
        "metrics": {"wall_ms": None, "peak_rss_bytes": None},
        "absence_reasons": {"wall_ms": "functional verification only", "peak_rss_bytes": "not measured"},
    }


def run(revision, destination):
    scope = scope_limits()
    checkout = pinned_checkout(revision)
    artifacts = {}
    rows = [run_leg(name, artifacts) for name in SCOPED]
    rows.extend(result(name, 3, reason=reason) for name, reason in DEFERRED.items())
    require(checkout == pinned_checkout(revision), "checkout_changed", rc=5)
    report = assemble(checkout, scope, rows)
    verify_report(report, artifacts)
    publish(destination, {**artifacts, REPORT: canonical_s(report)}, receipt_for(report))
    return report["scoped"]["rc"]


def verify(directory):
    """Read back a scoped bundle and check its internal consistency."""
    return _verify(directory)


def qualify_fixture(directory, *, expected_receipt_sha256):
    """Read back the scoped fixture selected by the consumer's receipt SHA-256."""
    require(expected_receipt_sha256 is not None and expected_receipt_sha256 != "",
            "missing_expected_receipt_sha256")
    require(is_sha256(expected_receipt_sha256), "invalid_expected_receipt_sha256")
    return _verify(directory, expected_receipt_sha256=expected_receipt_sha256)


def _verify(directory, *, expected_receipt_sha256=None):
    def read(path):
        require(path.is_file() and not path.is_symlink(), "invalid_receipt_file", str(path))
        with path.open("rb") as stream:
            data = stream.read(MAX_OUTPUT + 1)
        require(len(data) <= MAX_OUTPUT, "leg_output_limit")
        return data

    require(directory.is_dir() and not directory.is_symlink(), "invalid_receipt_directory")
    receipt_path = directory / "receipt.json"
    raw_receipt = read(receipt_path)
    if expected_receipt_sha256 is not None:
        require(sha256(raw_receipt).hexdigest() == expected_receipt_sha256, "receipt_pin_mismatch", rc=5)
    receipt = decode_json(raw_receipt, profile="S")
    validate_envelope(receipt)
    files = {path.name: read(path) for path in directory.iterdir() if path.name != receipt_path.name}
    raw = files.pop(REPORT)
    report = decode_json(raw, profile="S")
    verify_report(report, files)
    require(raw == canonical_s(report) and receipt == receipt_for(report), "report_receipt_mismatch", rc=5)
    return receipt


def interrupt(signum, _frame):
    raise KeyboardInterrupt(f"Received signal {signum}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    execute = commands.add_parser("run")
    execute.add_argument("--revision", required=True, help="full Git object ID of the pinned checkout")
    execute.add_argument("--output", required=True, type=Path, help="new directory for the receipt bundle")
    inspect = commands.add_parser("verify")
    inspect.add_argument("directory", type=Path)
    qualify = commands.add_parser("qualify-fixture", help="reopen a consumer-pinned scoped fixture bundle")
    qualify.add_argument("directory", type=Path)
    qualify.add_argument("--expected-receipt-sha256", required=True,
                         help="SHA-256 of the exact receipt.json bytes selected before readback")
    args = parser.parse_args(argv)
    try:
        if args.action == "verify":
            sys.stdout.buffer.write(canonical_s(verify(args.directory)))
            return 0
        if args.action == "qualify-fixture":
            receipt = qualify_fixture(args.directory, expected_receipt_sha256=args.expected_receipt_sha256)
            sys.stdout.buffer.write(canonical_s(receipt))
            return receipt["rc"]
        return run(args.revision, args.output)
    except KernelError as error:
        print(error, file=sys.stderr)
        return error.rc
    except (AttributeError, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as error:
        print(f"gate_error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 6


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    raise SystemExit(main())
