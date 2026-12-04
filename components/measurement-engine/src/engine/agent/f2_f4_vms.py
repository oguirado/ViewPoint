"""Offline C2/F2–F4 fixture reader. The wire records are Medición projections.

The custodian supplies the fixture pin independently. Producer names and
receipt hash joins in these fixtures cannot establish installed authority.
"""

from dataclasses import dataclass
from fractions import Fraction

from engine.agent.f1_qemu_desk import (
    FixtureError, fixture_digest, reopen_bytes, require, tick_chain, verify_control,
    verify_effect,
)
from engine.custody.archive import ArchiveError, _checked_digest, _digest, _integer, _parse
from engine.lifecycle.stages import Cohort
from engine.observation.stages import _opaque
from engine.trials import pairs, proportions
from engine.trials.stat_certificate import assigned_rank
from engine.upstream import f1_b5_adapters


FIXTURE_SCHEMA = "medicion.c2.vm-fixture/v1"
INSTALLED_STATUS = "ABSENT"


@dataclass(frozen=True)
class Cell:
    provider: str
    profile: str
    faces: tuple[str, ...]
    artifacts: tuple[str, ...]
    holders: tuple[str, ...]


COMMON_HOLDERS = ("processes", "fds", "mounts", "scopes", "scratch", "sockets")
DESK_HOLDERS = (*COMMON_HOLDERS, "displays", "mappings", "input")
CELLS = {
    "f2-headless": Cell("firecracker", "command_microvm", ("fcbootl",),
                        ("provider", "kernel", "initrd", "guest_init", "config"),
                        (*COMMON_HOLDERS, "runtime")),
    "f2-graphical": Cell("firecracker", "graphical_microvm", ("cli", "mcp"),
                         ("provider", "image", "config", "registry"), DESK_HOLDERS),
    "f3-prodesk": Cell("qemu", "packaged_guest", ("cli", "mcp"),
                      ("provider", "guest", "installer", "loader", "release", "registry"),
                      (*DESK_HOLDERS, "units", "containers", "installations")),
    "f4-wasmer": Cell("wasmer", "capsule", ("job",), ("provider", "module", "inputs"),
                      (*COMMON_HOLDERS, "streams")),
    "f4-web": Cell("browser", "capsule", ("web", "mcp"), ("provider", "policy"),
                   (*COMMON_HOLDERS, "displays", "profiles")),
}

IDENTITY = ("occurrence", "request_id", "run_id", "attempt", "host", "boot", "invocation",
            "lease", "allocation", "instance", "principal")
ISSUERS = {
    "binding": "observer", "debit": "authority", "intent": "owner", "birth": "observer",
    "outcome_unknown": "owner", "recover": "observer", "retry": "owner", "fence": "observer",
    "stop": "owner", "census": "oracle", "refund": "authority", "pair": "authority",
    "refusal": "oracle", "wire": "observer",
    "api_ready": "observer", "instance_start": "owner", "start_blocked": "observer",
    "guest_result": "oracle",
    "desk": "oracle", "control": "oracle", "install": "oracle", "remove": "oracle",
    "compile": "observer", "instantiate": "observer", "execute": "observer", "wait": "oracle",
    "cancel": "observer", "job_result": "oracle",
    "navigate": "oracle", "observe": "oracle", "action": "observer", "marker": "oracle",
}
LIFECYCLE_EVENTS = {
    "binding", "debit", "intent", "birth", "outcome_unknown", "recover", "retry", "fence",
    "stop", "census", "refund", "pair", "refusal", "wire",
}
WORK_EVENTS = {
    "f2-headless": {"api_ready", "instance_start", "start_blocked", "guest_result"},
    "f2-graphical": {"desk", "control"},
    "f3-prodesk": {"install", "desk", "remove"},
    "f4-wasmer": {"compile", "instantiate", "execute", "wait", "cancel", "job_result"},
    "f4-web": {"navigate", "observe", "action", "marker"},
}


@dataclass(frozen=True)
class FixtureResult:
    cell: str
    face: str
    occurrence: str
    request_id: str
    reset_block: str
    stratum: str
    cache: str
    clock: str
    due_ns: int
    deadline_ns: int
    disposition: str
    reason: str | None
    debits: int
    births: int
    refunds: int
    held_bytes: int
    settled: bool
    effect_ns: int | None
    stop_ns: int | None
    retirement_ns: int | None
    settlement_ns: int | None
    workload_value: int | None = None

    @property
    def effect_credit(self):
        return int(self.disposition == "verified")

    @property
    def settled_success(self):
        return bool(self.effect_credit and self.settled)


def verify_f1_prerequisite(fixtures):
    """Reopen the independently pinned W4 admission fixture on each public face."""
    require(type(fixtures) is dict and fixtures.keys() == set(f1_b5_adapters.ROUTES),
            "f1_fixture_prerequisite_missing")
    for face, (encoded, digest) in fixtures.items():
        result = f1_b5_adapters.replay_fixture("admission", face, encoded, expected_sha256=digest)
        require(result.disposition == "verified" and result.effect_credit == 1 and
                result.retired and result.held_bytes == 0 and result.retirement_reason is None,
                "f1_fixture_prerequisite_failed")


def _registration(fixture, cell, face):
    require(type(fixture) is dict and fixture["schema"] == FIXTURE_SCHEMA and
            fixture["origin"] == "fixture" and
            fixture["cell"] == cell and fixture["face"] == face,
            "fixture_registration_mismatch")
    spec = fixture["assignment"]
    contract = CELLS[cell]
    Cohort(contract.profile, spec["cache"])
    ids = spec["binding"]
    require(ids.keys() == set(IDENTITY) | {"generation"} and
            _opaque(*(ids[key] for key in IDENTITY)) and _integer(ids["generation"], 1),
            "invalid_assignment_identity")
    require(_opaque(spec["clock"], spec["stratum"], spec["reset_block"], spec["profile_id"],
                    spec["authority_id"], spec["prior_admission_id"]) and
            spec["profile"] == contract.profile and spec["provider"] == contract.provider and
            _integer(spec["reserved_bytes"], 1), "invalid_assignment")
    tick_chain((spec["due_ns"], spec["deadline_ns"]), "invalid_offer_window")
    require(spec["due_ns"] < spec["deadline_ns"], "invalid_offer_window")
    require(spec["request"]["request_id"] == ids["request_id"] and
            spec["request"]["profile_id"] == spec["profile_id"], "request_mismatch")
    require(spec["artifacts"].keys() == set(contract.artifacts), "missing_artifact_pin")
    for digest in (*spec["artifacts"].values(), spec["prior_admission_sha256"]):
        _checked_digest(digest)
    return spec


def _records(fixture, spec):
    rows, seen = {}, set()
    previous, tick = None, spec["due_ns"]
    allowed = LIFECYCLE_EVENTS | WORK_EVENTS[fixture["cell"]]
    require(type(fixture["records"]) is list and fixture["records"], "missing_records")
    for row in fixture["records"]:
        event = row["event"]
        require(event in allowed and _opaque(row["id"]) and row["id"] not in seen and
                row["issuer"] == ISSUERS[event] and row["binding"] == spec["binding"] and
                row["clock"] == spec["clock"] and row["previous_sha256"] == previous and
                type(row["data"]) is dict, "record_binding_or_chain_mismatch")
        tick_chain((tick, row["ns"]), "record_clock_order")
        if event != "binding":
            require("binding" in rows and rows["binding"]["ns"] < row["ns"], "stage_causality")
        if event == "retry":
            rows.setdefault(event, []).append(row)
        else:
            require(event not in rows, f"duplicate_{event}")
            rows[event] = row
        seen.add(row["id"])
        previous, tick = fixture_digest(row), row["ns"]
    return rows


def _ordered(rows, *events):
    ticks = [rows[event]["ns"] for event in events]
    require(all(left < right for left, right in zip(ticks, ticks[1:])), "stage_causality")


def _preflight(cell, spec, rows):
    binding = rows["binding"]["data"]
    if cell in ("f2-graphical", "f3-prodesk"):
        require(spec["request"]["kind"] == ("microvm" if cell == "f2-graphical" else "vm"),
                "wrong_desk_kind")
    elif cell == "f4-web":
        require(spec["cache"] in ("cold", "reuse"), "browser_stratum_mismatch")
    if binding["profile_id"] != spec["profile_id"] or binding["provider"] != spec["provider"]:
        return "PROFILE_UNSUPPORTED"
    observed = binding["artifacts"]
    require(type(observed) is dict and observed.keys() == spec["artifacts"].keys(),
            "artifact_witness_incomplete")
    for name, witness in observed.items():
        if _digest(reopen_bytes(witness)) != spec["artifacts"][name]:
            return "ISOLATION_UNVERIFIED"
    if cell == "f2-headless":
        if binding["network"] != "none" or binding["vm_isolation"] is not True:
            return "ISOLATION_UNVERIFIED"
        require(_integer(spec["expires_ns"]), "grant_expiry_missing")
        if rows["binding"]["ns"] >= spec["expires_ns"]:
            return "GRANT_EXPIRED"
        if "debit" in rows:
            require(rows["debit"]["ns"] < spec["expires_ns"], "claim_after_grant_expiry")
        elif "refusal" in rows and rows["refusal"]["ns"] >= spec["expires_ns"]:
            return "GRANT_EXPIRED"
    elif cell == "f3-prodesk":
        return _install(spec, rows)
    elif cell == "f4-wasmer":
        return _rights(spec, binding)
    return None


def _rights(spec, binding):
    registered = spec["workload"]
    require(spec["cache"] in ("cold", "reuse") and
            binding["cache"] == registered["cache"] and
            _opaque(registered["cache"]["owner"], registered["cache"]["key"]) and
            registered["cache"]["state"] == ("empty" if spec["cache"] == "cold" else
                                             "independently_seeded") and
            _opaque(registered["compiler"], registered["target"]) and
            binding["compiler"] == registered["compiler"] and
            binding["target"] == registered["target"], "wasmer_stratum_mismatch")
    required = registered["capabilities"]
    require(type(required) is list and required and all(map(_opaque, required)) and
            len(set(required)) == len(required) and type(binding["capabilities"]) is list and
            all(map(_opaque, binding["capabilities"])), "capability_witness_missing")
    host_bytes = {name: reopen_bytes(binding[name]) for name in ("host_before", "host_after")
                  if name in binding}
    if not set(required) <= set(binding["capabilities"]):
        return "unsupported_capability"
    rights, layers = binding["rights"], registered["layers"]
    require(type(layers) is list and all(map(_opaque, layers)) and len(layers) == len(set(layers)) and
            type(rights) is dict and rights.keys() == set(layers) and rights and
            all(type(value) is bool for value in rights.values()), "rights_witness_missing")
    if not all(rights.values()):
        require(sum(value is False for value in rights.values()) == 1 and
                len(host_bytes) == 2 and host_bytes["host_before"] == host_bytes["host_after"],
                "denial_contrast_unproven")
        return "denied_operation"
    return None


def _install(spec, rows):
    _ordered(rows, "binding", "install")
    install = rows["install"]["data"]
    workload = spec["workload"]
    require(install["ordinary_user"] is True and install["principal"] == spec["binding"]["principal"] and
            _integer(install["operator_touches"]) and install["operator_touches"] == 0 and
            install["installed"] == {key: spec["artifacts"][key]
                                     for key in ("provider", "loader", "guest", "release")} and
            install["predecessor"] == workload["predecessor"] and
            _opaque(install["predecessor"], workload["generation"]) and
            workload["generation"] != install["predecessor"], "install_identity_unproven")
    require(install.get("partial_generations", []) == [] and install.get("zombies", []) == [],
            "install_residue")
    require("resume_stage" in workload or "resumed_from" not in install, "resume_unproven")
    reason = None
    if install["elf_arch"] != "x86_64":
        reason = "executable_arch_mismatch"
    elif install["guest_arch"] != "x86_64":
        reason = "guest_arch_mismatch"
    elif install["interrupted"] is True:
        previous = install["predecessor_readback"]
        require(_opaque(install["staging_handshake"]) and previous["generation"] == install["predecessor"] and
                previous["principal"] == spec["binding"]["principal"] and previous["started"] is True and
                reopen_bytes(previous) == workload["predecessor_marker"].encode("utf-8"),
                "rollback_unproven")
        reason = "activation_interrupted"
    else:
        require(install["interrupted"] is False and
                _opaque(*(install[name] for name in ("home", "prefix", "runtime", "scratch", "image_store"))) and
                install["fresh"] is True, "install_reset_unproven")
        if "resume_stage" in workload:
            require(_opaque(workload["resume_stage"]) and install.get("resumed_from") == workload["resume_stage"],
                    "resume_unproven")
        if (install["device"] != "/dev/kvm" or install["operation"] != "KVM_CREATE_VM" or
                install["opened_dev_kvm"] is not True or install["kvm_create_vm"] is not True):
            reason = "native_kvm_unavailable"
    require(install["active_generation"] == (install["predecessor"] if reason else workload["generation"]),
            "active_generation_mismatch")
    return reason


def _wire(face, spec, rows, failure):
    if face not in ("cli", "mcp"):
        require("wire" not in rows, "unexpected_wire")
        return
    if failure == "OUTCOME_UNKNOWN" and "wire" not in rows:
        return
    wire = rows["wire"]["data"]
    _ordered(rows, "binding", "wire")
    if "refusal" in rows:
        _ordered(rows, "refusal", "wire")
    else:
        terminal = {"birth", "outcome_unknown", "fence", "recover", "desk", "control"}
        if spec["provider"] == "browser":
            browser_end = next((event for event in ("marker", "stop", "observe", "navigate") if event in rows),
                               None)
            if browser_end is not None:
                terminal.add(browser_end)
        for event in rows.keys() & terminal:
            _ordered(rows, event, "wire")
        require(all(retry["ns"] < rows["wire"]["ns"] for retry in rows.get("retry", ())),
                "stage_causality")
    if spec["provider"] != "browser":
        require(wire["entry"] == f1_b5_adapters.ROUTES[face][0] and
                wire["registry_sha256"] == spec["artifacts"]["registry"], "public_binding_mismatch")
    require(wire["request_id"] == spec["binding"]["request_id"] and
            wire["instance"] == spec["binding"]["instance"] and
            type(wire["ok"]) is bool and wire["ok"] is (failure is None),
            "public_outcome_mismatch")
    if face == "mcp":
        result = wire["result"]
        require(result["isError"] is (failure is not None), "mcp_error_flag_mismatch")
        recorded = result.get("_meta", {}).get("viewpoint/r34_refusal")
        require("refusal" not in rows or recorded is not None, "mcp_refusal_mismatch")
        if recorded is not None:
            require(failure is not None and recorded["code"] == failure, "mcp_refusal_mismatch")
    else:
        require(_integer(wire["returncode"]) and (wire["returncode"] == 0) == (failure is None),
                "cli_exit_mismatch")


def _launch(spec, rows):
    if "debit" not in rows:
        require(not {"intent", "birth", "outcome_unknown", "recover", "retry", "fence",
                     "stop", "census", "refund", "pair"} & rows.keys(), "allocation_without_debit")
        return
    _ordered(rows, "binding", "debit", "intent")
    debit, intent = rows["debit"]["data"], rows["intent"]["data"]
    require(debit == {"authority_id": spec["authority_id"], "bytes": spec["reserved_bytes"],
                      "admission_id": spec["prior_admission_id"],
                      "admission_sha256": spec["prior_admission_sha256"]} and
            _integer(debit["bytes"], 1) and _opaque(intent["token"]) and
            intent["request_sha256"] == fixture_digest(spec["request"]), "original_grant_mismatch")
    if "birth" in rows:
        _ordered(rows, "intent", "birth")
        birth = rows["birth"]["data"]
        process = birth["process"]
        require(birth["provider"] == spec["provider"] and birth["token"] == intent["token"] and
                birth["intent_sha256"] == fixture_digest(rows["intent"]) and
                process["boot"] == spec["binding"]["boot"] and _integer(process["pid"], 1) and
                _integer(process["start_ticks"], 1), "birth_identity_mismatch")


def _recovery(spec, rows):
    if "outcome_unknown" not in rows:
        require(not {"recover", "retry", "fence"} & rows.keys(), "unregistered_recovery")
        return True
    _ordered(rows, "intent", "outcome_unknown")
    unknown = rows["outcome_unknown"]["data"]
    require(unknown["code"] == "OUTCOME_UNKNOWN" and unknown["reply_lost"] is True and
            unknown["intent_sha256"] == fixture_digest(rows["intent"]), "invalid_unknown_boundary")
    if "recover" not in rows:
        require(not {"retry", "fence", "refund"} & rows.keys(), "unresolved_restart")
        return False
    _ordered(rows, "outcome_unknown", "recover")
    recovered = rows["recover"]["data"]
    require(_opaque(recovered["restart_invocation"]) and
            recovered["restart_invocation"] != spec["binding"]["invocation"] and
            recovered["request_sha256"] == fixture_digest(spec["request"]), "restart_identity_mismatch")
    if "birth" in rows:
        _ordered(rows, "birth", "recover")
        require("fence" not in rows and recovered["disposition"] == "landed" and
                recovered["proof_sha256"] == fixture_digest(rows["birth"]), "landed_restart_unproven")
    else:
        _ordered(rows, "outcome_unknown", "fence", "recover")
        require(recovered["disposition"] == "never_born" and rows["fence"]["data"] == {
            "token": rows["intent"]["data"]["token"], "blocked": True,
        } and recovered["proof_sha256"] == fixture_digest(rows["fence"]), "launch_fence_unproven")
    require(rows.get("retry"), "restart_replay_missing")
    for row in rows["retry"]:
        retry = row["data"]
        require(retry.keys() == {"request", "outcome"} and row["ns"] > rows["recover"]["ns"] and
                retry["request"]["request_id"] == spec["binding"]["request_id"],
                "foreign_replay")
        identical = fixture_digest(retry["request"]) == fixture_digest(spec["request"])
        require(retry["outcome"] == (recovered["disposition"] if identical else "REQUEST_ID_CONFLICT"),
                "request_conflict_or_duplicate_effect")
    require(any(fixture_digest(row["data"]["request"]) == fixture_digest(spec["request"])
                for row in rows["retry"]), "original_replay_missing")
    return True


def _settlement(cell, spec, rows):
    if "debit" not in rows:
        return None, False
    if "stop" in rows:
        boundaries = (rows.keys() & {"birth", "fence", "outcome_unknown", "recover"}) or {"intent"}
        for boundary in boundaries:
            _ordered(rows, boundary, "stop")
        require(rows["stop"]["data"]["allocation"] == spec["binding"]["allocation"],
                "foreign_stop")
    if "census" not in rows:
        require("refund" not in rows and "pair" not in rows, "refund_without_census")
        return None, False
    _ordered(rows, "stop", "census")
    census = rows["census"]["data"]
    holders = census["holders"]
    require(census["complete"] is True and holders.keys() == set(CELLS[cell].holders) and
            all(type(value) is list for value in holders.values()) and
            census["process"] == (rows["birth"]["data"]["process"] if "birth" in rows else None),
            "resource_census_incomplete")
    if cell == "f4-wasmer":
        cache = spec["workload"]["cache"]
        retained = census["retained_cache"]
        require(census["streams_eof"] is True and
                (retained is None or
                 cache.get("retention") == "registered" and retained["owner"] == cache["owner"] and
                 retained["key"] == cache["key"] and _integer(retained["size_bytes"])),
                "wasmer_drain_unproven")
    retirement_ns = None if any(holders.values()) else rows["census"]["ns"]
    if "refund" not in rows:
        require("pair" not in rows, "pair_without_refund")
        return retirement_ns, False
    require(retirement_ns is not None, "retained_holder")
    _ordered(rows, "census", "refund")
    witness, release = census["witness"], rows["refund"]["data"]
    require(witness["schema"] == "vp.reap_witness/v1" and _opaque(witness["id"]) and
            witness["basis"] == ("reaped" if "birth" in rows else "never_started") and
            release["schema"] == "vp.slot_release_receipt/v1" and _opaque(release["id"]) and
            release["disposition"] == "released" and release["release_basis"] == witness["basis"] and
            release["algorithm"] == "Ed25519" and
            release["authority_id"] == spec["authority_id"] and
            release["prior_admission_sha256"] == spec["prior_admission_sha256"] and
            release["debit_sha256"] == fixture_digest(rows["debit"]) and
            release["proof_ref"] == {"id": witness["id"], "sha256": fixture_digest(rows["census"])}
            and _integer(release["bytes"], 1) and release["bytes"] == spec["reserved_bytes"],
            "original_refund_mismatch")
    pair = spec.get("paired_reservation")
    if pair is not None:
        require(_opaque(pair) and "pair" in rows, "paired_reservation_open")
        _ordered(rows, "refund", "pair")
        require(rows["pair"]["data"] == {"id": pair, "state": "closed",
                                        "refund_sha256": fixture_digest(rows["refund"])},
                "paired_reservation_open")
    else:
        require("pair" not in rows, "foreign_paired_reservation")
    return retirement_ns, True


def _headless(spec, rows):
    if "instance_start" not in rows:
        require("guest_result" not in rows, "guest_without_instance_start")
        if "api_ready" in rows:
            _ordered(rows, "birth", "api_ready")
            if "stop" in rows:
                _ordered(rows, "api_ready", "stop")
        if "start_blocked" in rows:
            _ordered(rows, "api_ready", "start_blocked", "stop")
            require(rows["start_blocked"]["ns"] >= spec["expires_ns"] and
                    rows["start_blocked"]["data"]["reason"] == "GRANT_EXPIRED", "unproved_ttl_refusal")
            return None, "GRANT_EXPIRED", None
        return None, "guest_result_missing", None
    require("start_blocked" not in rows, "instance_started_after_refusal")
    _ordered(rows, "birth", "api_ready", "instance_start")
    if "stop" in rows:
        _ordered(rows, "instance_start", "stop")
    require(rows["instance_start"]["ns"] < spec["expires_ns"], "GRANT_EXPIRED")
    if "guest_result" not in rows:
        return None, "guest_result_missing", None
    guest = rows["guest_result"]["data"]
    nonce = spec["workload"]["nonce"]
    _ordered(rows, "instance_start", "guest_result")
    require(_opaque(nonce) and guest["exchange"] == [
        ["CONNECT", nonce], ["HELLO", nonce], ["PING", nonce], ["PONG", nonce],
        ["UNAME", "aarch64"],
    ] and guest["nonce"] == nonce and guest["command"] == "SUMSQ" and guest["n"] == 10 and
            type(guest["n"]) is int, "guest_handshake_unproven")
    expected = sum(value * value for value in range(1, 11))
    if type(guest["output"]) is not int or guest["output"] != expected:
        return None, "guest_result_mismatch", None
    return rows["guest_result"]["ns"], None, expected


def _desk(cell, spec, rows):
    native_kvm = True
    if cell == "f3-prodesk":
        birth = rows["birth"]["data"]
        native_kvm = (birth["accelerator"] == "kvm" and
                      birth["provider_sha256"] == spec["artifacts"]["provider"])
        if not native_kvm and not {"desk", "control"} & rows.keys():
            return None, "native_kvm_unproven", None
    stop_ns = rows["stop"]["ns"] if "stop" in rows else None
    desk = rows["desk"]["data"]
    require(desk["active"]["schema"] == "vp.active_desk_incarnation/v1" and
            desk["active"]["capsule_id"] == spec["binding"]["instance"] and
            type(desk["active"]["incarnation"]) is int and
            desk["active"]["incarnation"] == spec["binding"]["generation"], "stale_desk_incarnation")
    stage = desk["stages"]
    tick_chain((rows["birth"]["ns"], stage["guest_ready"]), "desk_before_birth")
    require(stage["readback"] == rows["desk"]["ns"], "desk_readback_tick_mismatch")
    effect_spec = {**spec["workload"]["desk"], "clock": spec["clock"],
                   "request_id": spec["binding"]["request_id"]}
    control = rows.get("control")
    if control is not None:
        _ordered(rows, "desk", "control", "stop")
        require(control["data"]["resumed"]["readback_ns"] == control["ns"], "control_tick_mismatch")
    try:
        verify_effect(effect_spec, spec["binding"], stage, desk["effect"])
        if control is not None:
            verify_control(effect_spec, spec["binding"], control["data"], usable_ns=stage["readback"],
                           baseline_occurrence=desk["effect"]["frame"]["occurrence"], stop_ns=stop_ns)
        else:
            require(effect_spec.get("t20") is False, "control_witness_missing")
    except FixtureError as exc:
        if str(exc) in {
            "evidence_digest_mismatch", "invalid_witness_bytes", "byte_witness_missing",
            "foreign_observation", "effect_clock_order", "control_order", "invalid_marker",
            "invalid_forbidden_marker",
        }:
            raise
        return None, str(exc), None
    if not native_kvm:
        return None, "native_kvm_unproven", None
    return rows["desk"]["ns"], None, None


def _wasmer(spec, rows):
    _ordered(rows, "birth", "compile", "instantiate", "execute")
    execute = rows["execute"]
    job = spec["workload"]
    expected_stdout = bytes.fromhex(job["stdout_hex"])
    expected_stderr = bytes.fromhex(job["stderr_hex"])
    expected_artifact = _checked_digest(job["artifact_sha256"])
    require("wait" not in rows or "cancel" in rows, "orphan_cancel_wait")
    require(rows["compile"]["data"] == {"compiler": job["compiler"], "target": job["target"]} and
            rows["instantiate"]["data"] == {
                "capabilities": job["capabilities"], "rights_sha256": fixture_digest(rows["binding"]["data"]["rights"]),
            } and execute["data"] == {"operation": job["operation"], "runtime": "wasmer",
                                "module_sha256": spec["artifacts"]["module"],
                                "input_sha256": spec["artifacts"]["inputs"]} and
            job["operation"] in ("build", "test"), "wasmer_execution_mismatch")
    result = rows.get("job_result")
    if result is not None:
        _ordered(rows, "execute", "job_result")
        data = result["data"]
        stdout, stderr, artifact = (reopen_bytes(data[name]) for name in ("stdout", "stderr", "artifact"))
    if "cancel" in rows:
        _ordered(rows, "execute", "wait", "cancel", "stop")
        require(_opaque(job["cancel_checkpoint"]) and rows["wait"]["data"]["checkpoint"] == job["cancel_checkpoint"] and
                rows["cancel"]["data"]["wait_sha256"] == fixture_digest(rows["wait"]),
                "cancel_handshake_mismatch")
        if result is None or rows["cancel"]["ns"] <= result["ns"]:
            return None, "cancelled", None
        _ordered(rows, "wait", "job_result", "cancel")
    if result is None:
        return None, "job_result_missing", None
    if (type(data["exit_status"]) is not int or data["exit_status"] != 0 or data["eof"] is not True or
            stdout != expected_stdout or stderr != expected_stderr or _digest(artifact) != expected_artifact):
        return None, "job_result_mismatch", None
    return result["ns"], None, None


def _web(spec, rows):
    job = spec["workload"]
    require(_integer(job["prior_sequence"]) and _opaque(job["action"]), "invalid_browser_workload")
    _ordered(rows, "birth", "navigate")
    nav = rows["navigate"]["data"]
    allowed = job["allowed_destinations"]
    require(type(allowed) is list and allowed and all(type(value) is str and value for value in allowed)
            and type(nav["redirects"]) is list and all(type(value) is str for value in nav["redirects"]) and
            nav["offered"] == job["destination"] and type(nav["final"]) is str and
            nav["final"] == (nav["redirects"][-1] if nav["redirects"] else nav["offered"]),
            "navigation_witness_missing")
    require(reopen_bytes(rows["binding"]["data"]["artifacts"]["policy"]) ==
            _parse_policy(allowed), "destination_policy_mismatch")
    if "observe" in rows:
        _ordered(rows, "navigate", "observe")
        require(reopen_bytes(rows["observe"]["data"]["frame"]), "empty_browser_observation")
    if not all(url in allowed for url in (nav["offered"], *nav["redirects"], nav["final"])):
        require(not {"action", "marker"} & rows.keys(), "action_after_policy_refusal")
        return None, "destination_policy_denied", None
    observation = rows["observe"]["data"]
    if not (_integer(observation["sequence"], 1) and observation["sequence"] > job["prior_sequence"] and
            observation["destination"] == nav["final"] and
            observation["navigation_sha256"] == fixture_digest(rows["navigate"]) and
            _opaque(observation["observation_id"])):
        require(not {"action", "marker"} & rows.keys(), "input_without_fresh_observation")
        return None, "stale_observation", None
    if "action" in rows:
        _ordered(rows, "observe", "action")
        require(rows["action"]["data"] == {
            "observation_sha256": fixture_digest(rows["observe"]),
            "operation": job["action"], "destination": nav["final"],
        }, "browser_action_mismatch")
    if "marker" not in rows:
        if "action" in rows:
            _ordered(rows, "action", "stop")
        require("stop" in rows and rows["stop"]["data"]["basis"] == "interrupted",
                "action_effect_unresolved")
        return None, "interrupted", None
    require("stop" not in rows or rows["stop"]["data"].get("basis") != "interrupted",
            "marker_on_interrupted_action")
    _ordered(rows, "action", "marker")
    action, marker = rows["action"], rows["marker"]["data"]
    require(marker["action_sha256"] == fixture_digest(action) and
            marker["destination"] == nav["final"] and
            reopen_bytes(marker) == job["marker"].encode("utf-8") and
            spec["binding"]["occurrence"] in job["marker"], "browser_action_mismatch")
    return rows["marker"]["ns"], None, None


def _parse_policy(allowed):
    return ("\n".join(allowed) + "\n").encode("utf-8")


def _reduce(cell, face, fixture, spec, rows):
    refusal = _preflight(cell, spec, rows)
    if refusal is not None:
        permitted = {"install"} if cell == "f3-prodesk" and refusal not in (
            "PROFILE_UNSUPPORTED", "ISOLATION_UNVERIFIED",
        ) else set()
        require(not rows.keys() & (WORK_EVENTS[cell] - permitted) and "debit" not in rows,
                "work_after_preflight_refusal")
        _ordered(rows, "install" if "install" in rows else "binding", "refusal")
        require(rows["refusal"]["data"]["reason"] == refusal, "refusal_evidence_mismatch")
    else:
        require("refusal" not in rows and "debit" in rows, "admitted_work_without_debit")
    _launch(spec, rows)
    if cell == "f3-prodesk" and "debit" in rows:
        _ordered(rows, "install", "debit")
    recovered = _recovery(spec, rows)
    work = rows.keys() & (WORK_EVENTS[cell] - {"install", "remove"})
    if "birth" in rows:
        require(all(rows["birth"]["ns"] < rows[event]["ns"] for event in work), "stage_causality")
    if "stop" in rows:
        require(all(rows[event]["ns"] < rows["stop"]["ns"] for event in work), "work_after_stop")
    retirement_ns, settled = _settlement(cell, spec, rows)
    effect, reason, value = None, refusal, None
    if refusal:
        disposition = "refused"
    elif not recovered:
        require(not rows.keys() & (WORK_EVENTS[cell] - {"install"}), "unresolved_restart_work")
        disposition, reason = "unresolved", "OUTCOME_UNKNOWN"
    elif "birth" not in rows:
        require(not rows.keys() & (WORK_EVENTS[cell] - {"install", "remove"}) and "fence" in rows, "missing_birth")
        disposition, reason = "never_born", "launch_fenced"
    else:
        if cell == "f2-headless":
            effect, reason, value = _headless(spec, rows)
        elif cell in ("f2-graphical", "f3-prodesk"):
            effect, reason, value = _desk(cell, spec, rows)
        elif cell == "f4-wasmer":
            effect, reason, value = _wasmer(spec, rows)
        else:
            effect, reason, value = _web(spec, rows)
        if effect is not None:
            disposition = "verified" if effect <= spec["deadline_ns"] else "late_verified"
        elif reason in ("cancelled", "interrupted"):
            disposition = reason
        elif reason == "guest_result_missing":
            disposition = "unresolved"
        else:
            disposition = "rejected"
    if cell == "f3-prodesk" and retirement_ns is not None:
        require("remove" in rows, "removal_witness_missing")
    if cell == "f3-prodesk" and "remove" in rows:
        _ordered(rows, "stop", "remove")
        if "census" in rows:
            _ordered(rows, "remove", "census")
        removal = rows["remove"]["data"]
        require(removal == {"generation": spec["workload"]["generation"], "residue": []},
                "uninstall_residue")
    wire_failure = None if disposition in ("verified", "late_verified") else reason
    _wire(face, spec, rows, wire_failure)
    require(fixture["claim"] == disposition, "claimed_disposition_mismatch")
    return FixtureResult(
        cell, face, spec["binding"]["occurrence"], spec["binding"]["request_id"],
        spec["reset_block"], spec["stratum"], spec["cache"], spec["clock"], spec["due_ns"], spec["deadline_ns"],
        disposition, reason if settled or "debit" not in rows else reason or "TEARDOWN_UNVERIFIED",
        int("debit" in rows), int("birth" in rows), int(settled),
        spec["reserved_bytes"] if "debit" in rows and not settled else 0,
        settled, effect, rows["stop"]["ns"] if "stop" in rows else None, retirement_ns,
        rows.get("pair", rows.get("refund"))["ns"] if settled else None, value,
    )


def replay_fixture(cell, face, encoded, *, expected_sha256, f1_fixtures=None):
    """Recompute a registered fixture from independently pinned original bytes."""
    try:
        require(cell in CELLS and face in CELLS[cell].faces, "unregistered_cell_or_face")
        require(type(encoded) is bytes and _digest(encoded) == _checked_digest(expected_sha256),
                "fixture_seal_mismatch")
        fixture = _parse(encoded)
        spec = _registration(fixture, cell, face)
        if cell == "f2-graphical":
            verify_f1_prerequisite(f1_fixtures)
        return _reduce(cell, face, fixture, spec, _records(fixture, spec))
    except FixtureError:
        raise
    except (ArchiveError, KeyError, TypeError, AttributeError, ValueError, RecursionError) as exc:
        raise FixtureError(f"invalid_fixture_evidence: {exc}") from exc


def summarize_offers(results, *, assigned):
    """Account for each sealed occurrence in a single fixture stratum."""
    rows = {result.occurrence: result for result in results}
    require(rows.keys() == assigned.keys() and len(rows) == len(results) and rows,
            "assignment_coverage_mismatch")
    require(len({(row.cell, row.face, row.stratum, row.cache, row.clock) for row in results}) == 1 and
            len({row.request_id for row in results}) == len(results), "mixed_or_duplicate_offers")
    for occurrence, row in rows.items():
        require(assigned[occurrence] == (row.reset_block, row.due_ns, row.deadline_ns),
                "assignment_identity_mismatch")
        require(_integer(row.due_ns) and _integer(row.deadline_ns) and row.due_ns < row.deadline_ns,
                "invalid_offer_window")
        if row.disposition in ("verified", "late_verified"):
            require(_integer(row.effect_ns, row.due_ns) and
                    (row.effect_ns <= row.deadline_ns) == (row.disposition == "verified"),
                    "offer_latency_outside_horizon")
        else:
            require(row.effect_ns is None and row.disposition in
                    ("refused", "unresolved", "never_born", "cancelled", "interrupted", "rejected"),
                    "invalid_offer_disposition")
    timely = [(row.occurrence, row.effect_ns - row.due_ns) for row in results if row.effect_credit]
    n = len(rows)
    common_horizon = len({row.deadline_ns - row.due_ns for row in results}) == 1
    return {
        "assigned": n, "verified": len(timely),
        "verified_per_assigned": Fraction(len(timely), n),
        "settled_success_per_assigned": Fraction(sum(row.settled_success for row in results), n),
        "assigned_p95": assigned_rank(timely, n, Fraction(95, 100), common_censoring=common_horizon),
    }


def trial_design(**fields):
    """Register a C2 comparison with the v5 compatibility field set to zero."""
    return pairs.Design(min_worthwhile_ns=0, **fields)


def replay_trial(summary, registration, assignments, evidence, *, aa_trial=None, archive=None,
                 verified_owner_binding_sha256=None):
    """Reopen a v5 comparison through the paired reducer."""
    registrations = (registration,) if aa_trial is None else (registration, aa_trial[0])
    for registered in registrations:
        minimum = registered.record(pairs.PREREGISTRATION)["design"]["min_worthwhile_ns"]
        require(_integer(minimum) and minimum == 0, "legacy_minimum_gain")
    return pairs.replay(summary, registration, assignments, evidence, aa_trial=aa_trial,
                        archive=archive, verified_owner_binding_sha256=verified_owner_binding_sha256,
                        floor_only=True)


def decide_proportions(diff_ci, aa_floor, direction, *, protected=None):
    """Use the matched floor and protected outcomes for C2 adoption."""
    decision = proportions.decide(diff_ci, aa_floor, direction, smallest_useful_gain=0,
                                  protected=protected)
    return {key: decision[key] for key in ("status", "reason")}
