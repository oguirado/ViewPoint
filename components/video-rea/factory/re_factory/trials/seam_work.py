# SPDX-License-Identifier: AGPL-3.0-only
"""Bind seam timing evidence to the independently reopened fixture bank."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path

from engine.trials import pairs
from slot_host.adapters.rea.adapter_gate import OfflineKit, oracle
from slot_host.projections.q1_conformance import PROJECTIONS_SHA256, RECEIPTS_SHA256, legacy_parity
from slot_host.projections.schema import jcs_bytes
from slot_host.runtime.live_park import LIVE_EXECUTION_PARKED

from ..measure_contract.contract import ContractError
from ..measure_contract.seals import read_seal
from contracts.ext.verify import decode


CELLS = {
    "M-SEAM-Q1": ("seam.q1.verify", "seam.q1.verify", "Q-REA-1"),
    "M-SEAM-Q1OPT": ("seam.q1.confirm", "seam.q1.confirm", "Q-REA-1"),
}
SEAM_NAMES = CELLS.keys() | {name for identity in CELLS.values() for name in identity[:2]}
FACES = {"cli": "cli_shapes", "json": "json_contracts", "mcp": "mcp_tools", "router": "router_rows"}
Q1_RECEIPT = Path(__file__).resolve().parents[3] / "slot_host/projections/Q1_OFFLINE_CONFORMANCE.json"
Q1_SHA256 = "cb2836dce20249033eae4ad1cc3df2952397499e1ef2ff504fe3c3144209e9f8"
X2_READBACK_SHA256 = "40b003d69a6edd3f3a5369bb4a0e7e1bdfb6751c2641cc1746588e3c424f6918"


@dataclass(frozen=True)
class CaseObservation:
    """Bytes and terminal observed for one case during one arm's fixture run."""

    transport: str
    operation: str
    case_id: str
    polarity: str
    input_bytes: bytes
    projection_bytes: bytes
    outcome: str
    code: str
    result_sha256: str

    def identity(self):
        if type(self.input_bytes) is not bytes or type(self.projection_bytes) is not bytes:
            raise ContractError("seam observations require immutable input and projection bytes")
        return {
            "transport": self.transport, "operation": self.operation,
            "case_id": self.case_id, "polarity": self.polarity,
            "input_sha256": sha256(self.input_bytes).hexdigest(), "input_bytes": len(self.input_bytes),
            "projection_sha256": sha256(self.projection_bytes).hexdigest(),
            "projection_bytes": len(self.projection_bytes), "outcome": self.outcome,
            "code": self.code, "result_sha256": self.result_sha256,
        }


@dataclass(frozen=True)
class AttemptObservation:
    """Case observations in execution order for a registered attempt."""

    session_id: str
    arm: str
    cases: tuple[CaseObservation, ...]


def _digest(record):
    return sha256(jcs_bytes(record)).hexdigest()


def _output_digest(identities):
    return _digest({"schema": "re.seam.fixture_work/v1", "cases": identities})


def output_sha256(observation):
    """Derive the Medicion Finish output pin from the captured attempt cases."""
    return _output_digest([case.identity() for case in observation.cases])


def _read(path, pin):
    if not path.is_file() or path.is_symlink():
        raise ContractError(f"missing regular seam fixture file: {path}")
    return decode(read_seal(path, pin).data)


def reopen_bank(directory):
    """Read the verified Q1 receipt and independently enumerate accepted X2 work."""
    q1 = _read(Q1_RECEIPT, Q1_SHA256)
    x2 = _read(directory / "READBACK.json", X2_READBACK_SHA256)
    products = {"projections.json": PROJECTIONS_SHA256, "offline-receipts.json": RECEIPTS_SHA256}
    projections = _read(directory / "projections.json", PROJECTIONS_SHA256)
    receipts = _read(directory / "offline-receipts.json", RECEIPTS_SHA256)
    kit = OfflineKit()
    if (q1["scope"] != "offline_fixture" or q1["status"] != "PASS"
            or q1["live_status"] != LIVE_EXECUTION_PARKED
            or q1["legacy"] != legacy_parity(kit) or projections != kit.bundle
            or x2["status"] != "PASS" or x2["artifacts_sha256"] != products
            or x2["parity"]["expected"] != x2["parity"]["matched"]
            or x2["parity"]["matched"] != len(kit.cases)):
        raise ContractError("Q1/X2 seam fixture parity mismatch")

    bank = {face: [] for face in FACES}
    face_bytes = {face: jcs_bytes(projections[key]) for face, key in FACES.items()}
    for (case_id, polarity), case in kit.cases.items():
        nominal = kit.cases[case_id, "nominal"]["fixture"]
        fixture = nominal if polarity == "nominal" else oracle._negative_fixture(nominal, case["mutation"])
        raw = jcs_bytes(fixture)
        retained = receipts["cases"][case_id][polarity]
        independently_read = x2["parity"]["cases"][case_id][polarity]
        if (any(retained[key] != value for key, value in independently_read.items())
                or sha256(raw).hexdigest() != retained["fixture_sha256"]
                or _digest(case) != retained["case_sha256"]):
            raise ContractError(f"Q1/X2 seam case mismatch: {case_id}/{polarity}")
        operation = retained["receipt"]["attempt"]["operation"]
        for face, cases in bank.items():
            cases.append(CaseObservation(face, operation, case_id, polarity, raw, face_bytes[face],
                                         retained["outcome"], retained["code"], retained["record_sha256"]).identity())
    return bank


def bind_work(pilot, assignment, bank):
    """Bind the complete face-specific bank to each slot in the frozen pilot."""
    blocks = assignment.record(pairs.ASSIGNMENTS)["blocks"]
    profiles = {(block["stratum"], tuple(row["offset_ns"] for row in block["attempts"] if row["arm"] == "A"))
                for block in blocks}
    counts = Counter(block["stratum"] for block in blocks)
    if set(counts) != FACES.keys() or profiles != {(face, (0,)) for face in FACES}:
        raise ContractError("frozen seam assignment profile mismatch")
    workload = {
        "cell": pilot["cell"], "q1_receipt_sha256": Q1_SHA256, "x2_readback_sha256": X2_READBACK_SHA256,
        "pilot_assignments_sha256": assignment.digest, "cases_by_transport": bank,
    }
    workload_sha256 = _digest(workload)
    return {
        "workload": workload, "workload_sha256": workload_sha256,
        "oracle_sha256": _digest({"pilot_oracle_sha256": pilot["oracle_sha256"],
                                  "workload_sha256": workload_sha256}),
        "pilot_scheduled_cases_per_arm": {face: counts[face] * len(bank[face]) for face in bank},
    }


def requires_seam_work(record):
    """Require the canonical identity whenever any contract label names the seam."""
    identity = (record["stage_id"], record["function_id"], record["question_id"])
    if SEAM_NAMES.isdisjoint((record["cell"], *identity[:2])):
        return False
    if CELLS.get(record["cell"]) != identity:
        raise ContractError("seam measurement identity mismatch")
    return True


def require_contract_binding(record, pilot, work):
    fixed = ("cell", "stage_id", "function_id", "question_id", "medicion_path", "primary_endpoint",
             "reference_profile", "candidate_profile", "baseline_id", "strata", "stop_policy_sha256")
    candidate = pilot["baseline_id" if record["mode"] == "aa" else "candidate_id"]
    guard = {**pilot["quality_guard"], "oracle_sha256": work["oracle_sha256"]}
    if (any(record[key] != pilot[key] for key in fixed) or record["candidate_id"] != candidate
            or record["quality_guard"] != guard
            or any(record[key] != work[key] for key in ("workload_sha256", "oracle_sha256"))
            or {tuple(block["offsets_ns"]) for block in record["offered_schedule"]} != {(0,)}):
        raise ContractError("seam comparison workload binding mismatch")


def timing_overlap(decision, decision_blocks, aa, aa_blocks):
    """Find reused assignment identifiers and sealed timing sources across trials."""
    def keys(evidence, blocks):
        sources = [row["source"] for kind in ("arrivals", "finishes", "windows", "drains")
                   for row in evidence[kind]] if evidence is not None else []
        return {
            "session_id": {block["session_id"] for block in blocks},
            "block_id": {block["block_id"] for block in blocks},
            "attempt_id": {row["attempt_id"] for block in blocks for row in block["attempts"]},
            "cut_id": {source["cut_id"] for source in sources},
            "source_digest": {source["digest"] for source in sources},
        }

    decision_keys = keys(decision, decision_blocks)
    aa_keys = keys(aa, aa_blocks)
    overlap = {field: values & aa_keys[field] for field, values in decision_keys.items()}
    return {field: sorted(values) for field, values in overlap.items() if values}


def _medicion_bytes(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def index_finishes(evidence):
    """Check immutable Finish bodies before deriving a seal with withdrawn credit."""
    finishes = {}
    if evidence is None:
        return finishes
    for row in evidence["finishes"]:
        attempt_id = row["attempt_id"]
        previous = finishes.get(attempt_id)
        if previous is None:
            finishes[attempt_id] = row
        # Medicion excludes source provenance from native row identity.
        elif (previous | {"source": None}) != (row | {"source": None}):
            raise ContractError("conflicting immutable trial evidence")
    return finishes


def audit_attempts(assignments, evidence, observations, bank, oracle_sha256):
    """Return the case audit and a Medicion seal with only independently verified completions."""
    blocks = assignments.record(pairs.ASSIGNMENTS)["blocks"]
    schedule = {row["attempt_id"]: (block, row["arm"])
                for block in blocks for row in block["attempts"]}
    counts = {arm: {"scheduled": 0, "matched": 0} for arm in pairs.ARMS}
    for block, arm in schedule.values():
        counts[arm]["scheduled"] += len(bank[block["stratum"]])
    if evidence is not None and evidence["assignments"] != assignments.digest:
        raise ContractError("seam timing evidence assignments mismatch")
    if observations is not None and not isinstance(observations, Mapping):
        raise ContractError("seam observations must be keyed by attempt ID")
    finishes = index_finishes(evidence)
    observations = {} if observations is None else observations
    first = None
    verified = set()
    for attempt_id, (block, arm) in schedule.items():
        expected = bank[block["stratum"]]
        observation = observations.get(attempt_id)
        coordinate = {"attempt_id": attempt_id, "session_id": block["session_id"], "arm": arm,
                      "transport": block["stratum"], "scheduled_cases": len(expected)}
        if (not isinstance(observation, AttemptObservation)
                or (observation.session_id, observation.arm) != (block["session_id"], arm)):
            kind = "missing_attempt_observation" if observation is None else "attempt_identity_mismatch"
            first = first or {**coordinate, "reason": kind, "case_index": 0, "expected": expected[0]}
            continue

        actual = [case.identity() for case in observation.cases]
        for index, (wanted, seen) in enumerate(zip_longest(expected, actual)):
            if wanted != seen:
                first = first or {**coordinate, "reason": "case_work_mismatch", "case_index": index,
                                  "expected": wanted, "actual": seen}
                break
        else:
            if evidence is None:
                continue
            finish = finishes.get(attempt_id)
            if finish is not None:
                finish_oracle = finish["oracle_sha256"]
                if finish["disposition"] != "completed" or (
                    finish["oracle_verified"] is not True and finish_oracle in (None, oracle_sha256)
                ):
                    # Medicion retains the terminal and its scheduled timing slot.
                    continue
                if finish_oracle == oracle_sha256 and finish["output_sha256"] == _output_digest(actual):
                    counts[arm]["matched"] += len(expected)
                    verified.add(attempt_id)
                    continue
            first = first or {**coordinate, "reason": "timing_output_binding_mismatch"}

    extra = observations.keys() - schedule.keys()
    if extra and first is None:
        first = {"reason": "unscheduled_attempt_observation", "attempt_id": min(extra)}
    audit = {"denominators": counts, "first_difference": first}
    if evidence is None:
        return audit, None

    # The factory receipt stays intact. The derived seal retains each lifecycle
    # row and withdraws oracle credit only from unverified completions.
    checked = [
        {**row, "oracle_verified": False}
        if (row["disposition"] == "completed" and row["oracle_verified"] is True
            and row["attempt_id"] not in verified) else row
        for row in evidence["finishes"]
    ]
    if checked != evidence["finishes"]:
        checked.sort(key=_medicion_bytes)
    return audit, pairs.Seal(_medicion_bytes({**evidence, "finishes": checked}))
