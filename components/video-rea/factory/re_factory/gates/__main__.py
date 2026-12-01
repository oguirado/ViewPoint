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

from slot_host.adapters.rea.adapter_gate import OfflineKit, PROFILE, PRODUCER, oracle
from slot_host.projections.schema import digest, jcs_bytes
from slot_host.runtime.live_park import LIVE_EXECUTION_PARKED
from slot_host.runtime.receipts import build_attempt_receipt, finalize_receipt, receipt_digest

from ..kernel import Digest, KernelError, canonical_s, decode_json, publish, validate_envelope, worst_rc
from ..kernel.profiles import is_sha256
from ..kernel.records import STATUS
from . import checks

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
CASES = set(oracle.CASE_IDS)
MEMORY = {"memory.high": 6 * 2**30, "memory.max": 8 * 2**30, "memory.swap.max": 0}
MAX_OUTPUT = 2 * 2**20
DEADLINE_S = 30
REPORT = "report.json"
REPORT_SCHEMA = "re.g-all.report/v1"
RECEIPT_SCHEMA = "re.g-all/v1"
REQUIRED_CHECKS = {
    "kernel-parity": [*checks.PARITY_TESTS, checks.MEDICION_VECTOR],
    "pins": list(checks.PIN_CHECKS),
    "adverse-fixtures": [*checks.ADVERSE_TESTS, checks.ADVERSE_PLAN_CHECK, *checks.MUTANT_TESTS],
    "stub-scan": [checks.STUB_CHECK],
}
# Frozen RF-K evidence from the accepted g-all-receipt [CITED].
MEDICION_WITNESS = Digest(
    "M", "sha256_file", "fae16391737e7afd22e11bd7367da4f63661d5873b4598f5b270c40be5b1f99e",
)
ADVERSE_PLAN = Digest(
    "S", "sha256_strict", "ebebc13e9741fe26394045a65fb71b07d24f91d926cefe922a66d06c3dfba7a2",
)
REQUIRED_EVIDENCE = {
    "kernel-parity": {"medicion_seal": MEDICION_WITNESS.as_record(), "value_id": MEDICION_WITNESS.sha256},
    "pins": {"base_members": 23, "extension_members": 30},
    "adverse-fixtures": {
        "plan_id": ADVERSE_PLAN.as_record(),
        "stage_ids": [
            "claim.ledger", "measure.contract", "plan.compile", "re_kernel.digests",
            "re_kernel.publish", "re_kernel.validation", "re_kernel.worst_rc",
            "seam.q1", "seed.load", "spine.join",
        ],
        "mutants_killed": list(checks.MUTANT_TESTS),
    },
    "stub-scan": {"pattern": checks.STUB_PATTERN, "scope": checks.STUB_SCOPE, "matches": []},
}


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
    expected = OfflineKit().bundle
    require(payload["slot_id"] == "rea"
            and payload["unresolved_conformance_refs"] == []
            and payload["manifest_digest"] == expected["manifest_digest"],
            "invalid_projection", rc=5)
    reason = "q1_live_path_not_parked"

    def is_rea(route):
        return route == "ext.rea" or route.startswith("ext.rea.")

    expected_rows = {row["id"]: row for row in expected["router_rows"] if is_rea(row["id"])}
    router = payload.get("router_rows")
    require(isinstance(router, list)
            and all(isinstance(row, dict) and isinstance(row.get("id"), str) for row in router),
            reason, "router_rows", rc=5)
    rows = [row for row in router if is_rea(row["id"])]
    require({row["id"] for row in rows} == expected_rows.keys() and len(rows) == len(expected_rows),
            reason, "router_rows", rc=5)
    for table in ("route_availability", "route_installation", "cli_shapes", "json_contracts"):
        actual = payload.get(table)
        require(isinstance(actual, dict)
                and {route: value for route, value in actual.items() if is_rea(route)}
                == {route: expected[table][route] for route in expected_rows},
                reason, table, rc=5)
    require(payload.get("installation_refs") == [], reason, "installation_refs", rc=5)
    for row in rows:
        route = row["id"]
        require(jcs_bytes(row) == jcs_bytes(expected_rows[route]), reason, route, rc=5)

    tools = payload.get("mcp_tools")
    require(isinstance(tools, dict) and jcs_bytes(tools) == jcs_bytes(expected["mcp_tools"]),
            reason, "mcp_tools", rc=5)
    require(payload.get("resolved_params") == dict.fromkeys(expected["resolved_params"]),
            reason, "resolved_params", rc=5)


def expected_case_receipt(kit, case_id, polarity, fixture_sha):
    identity = f"offline-rea-{case_id}-{polarity}-{fixture_sha[:16]}"
    upstream = kit.manifest["upstream"]
    opened = build_attempt_receipt(
        attempt_id=identity, request_id=identity, slot_id="rea", tool_version=upstream["version"],
        upstream_licence_id=upstream["licence_id"], source_url=upstream["source_url"],
        slot_role="replay", producer_kind="host_level", producer_id=PRODUCER,
        manifest_sha256=kit.bundle["manifest_digest"], shared_schema_ref=kit.manifest["evidence"]["shared_schema_ref"],
    )
    receipt = finalize_receipt(opened, None)
    # The offline projection omits the observation time from the reproducible receipt.
    del receipt["attempt"]["started_at"]
    return receipt


def verify_case_assertions(row, expected, where):
    reason = "q1_assertion_mismatch"
    assertions = row.get("assertions")
    require(isinstance(assertions, dict) and assertions.keys() == {item["pointer"] for item in expected}
            and all(value is True for value in assertions.values()), reason, where, rc=5)
    for item in expected:
        pointer = item["pointer"]
        detail = f"{where}{pointer}"
        try:
            actual = jcs_bytes(oracle._at(row["observation"], oracle._tokens(pointer)))
        except (KeyError, IndexError, ValueError) as error:
            raise KernelError(reason, detail, rc=5) from error
        require(actual == jcs_bytes(item["equals"]), reason, detail, rc=5)


def verify_bank(payload, projection):
    kit = OfflineKit()
    require(payload["passed"] is True and payload["execution_profile"] == PROFILE
            and payload["slot_id"] == "rea" and payload["manifest_digest"] == projection["manifest_digest"]
            == kit.bundle["manifest_digest"]
            and payload["projection_sha256"] == digest(projection), "q1_projection_mismatch", rc=5)
    require(payload["live_status"] == LIVE_EXECUTION_PARKED and payload["installation_ref"] is None
            and payload["executable_path"] is None, "q1_live_path_not_parked", rc=5)
    require(payload.get("fixture_catalog_sha256") == kit.catalog_sha256,
            "q1_case_binding_mismatch", "fixture_catalog_sha256", rc=5)
    cases = payload["cases"]
    require(cases.keys() == CASES, "q1_case_coverage", rc=5)
    for case_id, pair in cases.items():
        require(pair.keys() == {"nominal", "negative"}, "q1_polarity_coverage", case_id, rc=5)
        nominal_fixture = kit.cases[case_id, "nominal"]["fixture"]
        for polarity, row in pair.items():
            where = f"{case_id}/{polarity}"
            nominal = polarity == "nominal"
            case = kit.cases[case_id, polarity]
            expected = case["expected"]
            code = expected["code"]
            require(row["code"] == row["expected_code"] == code, "q1_verdict_mismatch",
                    f"{where} (expected {code}, got {row['code']}, declared {row['expected_code']})", rc=5)
            fixture = nominal_fixture if nominal else oracle._negative_fixture(nominal_fixture, case["mutation"])
            fixture_sha = digest(fixture)
            require(row.get("case_sha256") == digest(case) and row.get("fixture_sha256") == fixture_sha
                    and row.get("fixture_catalog_sha256") == kit.catalog_sha256,
                    "q1_case_binding_mismatch", where, rc=5)
            require(row["passed"] is True and (code == "ORACLE_PASS") == nominal
                    and row["outcome"] == expected["outcome"],
                    "q1_verdict_mismatch", where, rc=5)
            verify_case_assertions(row, expected["assertions"], where)
            receipt = row.get("receipt")
            require(isinstance(receipt, dict), "q1_receipt_mismatch", where, rc=5)
            adapter = receipt.get("shared_receipt_adapter")
            require(isinstance(adapter, dict) and adapter.get("live_use_permitted") is False,
                    "q1_live_path_not_parked", where, rc=5)
            expected_receipt = expected_case_receipt(kit, case_id, polarity, fixture_sha)
            require(row["receipt_sha256"] == receipt_digest(receipt) == receipt_digest(expected_receipt)
                    and row["record_sha256"] == digest({k: v for k, v in row.items() if k != "record_sha256"}),
                    "q1_receipt_mismatch", where, rc=5)


def result(name, rc, *, reason=None, evidence=None):
    return {"leg": name, "rc": rc, "status": STATUS[rc], "reason": reason, "receipt": evidence}


def verify_leg(name, raw, artifacts):
    require(raw, "ok_without_receipt", name)
    payload = decode_json(raw, profile="R")
    if name == "projections":
        verify_projection(payload)
    elif name == "oracle-bank-q1":
        require("projections.json" in artifacts, "q1_projection_missing", rc=3)
        verify_bank(payload, decode_json(artifacts["projections.json"], profile="R"))
    else:
        require(isinstance(payload, dict) and payload.get("checks") == REQUIRED_CHECKS[name],
                "empty_leg_coverage", name)
        for field, expected in REQUIRED_EVIDENCE[name].items():
            actual = payload.get(field)
            require(type(actual) is type(expected) and actual == expected,
                    "invalid_leg_evidence", f"{name}/{field}")
        if name == "pins":
            require("extension" in payload and "extension_pin" in payload, "invalid_leg_evidence", name)
            require(payload["extension"] == checks.EXTENSION
                    and payload["extension_pin"] == checks.EXTENSION_PIN.as_record(), "pin_mismatch", name, rc=5)


def run_leg(name, artifacts):
    adapter = ("-m", "slot_host.adapters.rea.adapter_gate")
    commands = {"projections": (*adapter, "--projections"), "oracle-bank-q1": adapter}
    argv = [sys.executable, "-B", *commands.get(name, ("-m", f"{__package__}.checks", name))]
    try:
        rc, raw = run_owned(argv)
        if rc != 0:
            reason = raw[-3600:].decode(errors="replace").strip() or f"Child exited with code {rc}."
            return result(name, rc if rc in STATUS else 5 if name in commands and rc == 1 else 2, reason=reason)
        verify_leg(name, raw, artifacts)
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
    for name in SCOPED:
        filename = name + ".json"
        if filename in files:
            verify_leg(name, files[filename], files)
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
