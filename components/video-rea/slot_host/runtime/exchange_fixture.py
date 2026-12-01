# SPDX-License-Identifier: AGPL-3.0-only
"""Verify a passive synthetic joint exchange against independent fixture readback."""

from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import re

from contracts.ext import successor
from contracts.ext.verify import ContractError, decode, read_file
from factory.re_factory.codefacts import FactAdmissionError, admit_fixture_facts, reopen_fixture_facts
from factory.re_factory.kernel import canonical_s
from slot_host.projections.schema import digest, jcs_bytes, require, standalone

from .live_park import LIVE_EXECUTION_PARKED

_RECEIPT = "rea.q1.fixture_output/v1"
_SPAWN = "process.spawn:child"
_GRANT = "grant.exec.external_process"
_EXPORT_PIN = "FIXTURE_EXPORT_PIN"


class FixtureRejected(ValueError):
    """The fixture did not meet its independently pinned expectations."""


@dataclass(frozen=True)
class FixtureAuthority:
    """Independent expectations and readback of the synthetic fixture archive."""

    generation: str
    provider_sha256: str
    binding: dict
    selectors: tuple[str, str]
    job_sha256: str
    measure_contract_ref: str
    capability_cell: dict
    handles: list
    timeout_s: int
    max_output_bytes: int
    residuals: list
    archive: dict[str, bytes]
    # Ordered independent input pins. The job and canonical facts have their own pins.
    predecessor_sha256s: tuple[str, ...] | None = None


def _check(condition, diagnostic):
    if not condition:
        raise FixtureRejected(diagnostic)


def _read(authority, path, expected):
    raw = authority.archive.get(path)
    _check(type(raw) is bytes and sha256(raw).hexdigest() == expected, "FIXTURE_READBACK_MISMATCH")
    return raw


def _record(authority, path, expected, schema):
    raw = _read(authority, path, expected)
    record = decode(raw)
    _check(type(record) is dict and record.get("schema") == schema and canonical_s(record) == raw,
           "FIXTURE_RECORD_MISMATCH")
    return record


def _job(authority, row):
    _check(row["sha256"] == authority.job_sha256 and row["media_type"] == "application/json", "UNSEALED_JOB")
    job = _record(authority, row["path"], row["sha256"], "re.lift.job/v1")
    _check(job.keys() == {"schema", "origin", "seed", "function_ids"}
           and isinstance(job["function_ids"], list)
           and all(type(key) is str and key for key in job["function_ids"])
           and len(set(job["function_ids"])) == len(job["function_ids"])
           and (job["seed"] is None or type(job["seed"]) is int and job["seed"] >= 0), "UNSEALED_JOB")
    return job


def _read_export(path, pin):
    try:
        return decode(read_file(path, _EXPORT_PIN, pin))
    except ContractError as error:
        # read_file chains the error from strict resolution or the byte read.
        # A readable substitute carries no cause and keeps the export pin refusal.
        missing = error.__cause__
        if error.code == _EXPORT_PIN and isinstance(missing, FileNotFoundError):
            raise FixtureRejected("FIXTURE_WITNESS_READ_FAILED") from missing
        raise


def _admit_codefacts(body, pins):
    reader = import_module("slot_host.adapters.craft-anything.fixture_format")
    path = Path(reader.__file__).with_name("equal-content.receipt.json")
    try:
        sources = {
            "container_walk": reader.run_format("container_walk", fixture_case="equal-content"),
            "game_assets_list": reader.run_format("game_assets_list", fixture_case="equal-content"),
            "game_assets_export": _read_export(path, pins["export_receipt_sha256"]),
        }
        projection = reopen_fixture_facts("b2uf", sources)
        projection["codefacts"] = body
        admission = admit_fixture_facts("b2uf", sources, projection)
    except (OSError, FactAdmissionError) as error:
        # The fact reader wraps witness errors during retained readback.
        cause = error.__cause__ if isinstance(error, FactAdmissionError) else error
        if isinstance(cause, OSError):
            raise FixtureRejected("FIXTURE_WITNESS_READ_FAILED") from cause
        raise
    _check(sha256(canonical_s(admission)).hexdigest() == pins["admission_sha256"],
           "FIXTURE_FACT_ADMISSION_PIN_MISMATCH")


def _attachments(rows, authority, registry, *, parents=None, codefacts_pins=None):
    records = []
    _check(len({row["path"] for row in rows}) == len(rows), "ALIASED_ATTACHMENT")
    for row in rows:
        schema = row["record_schema"]
        if schema is None:
            _read(authority, row["path"], row["sha256"])
            continue
        _check(row["media_type"] == "application/json", "FIXTURE_MEDIA_TYPE_MISMATCH")
        body = _record(authority, row["path"], row["sha256"], schema)
        if codefacts_pins is not None and schema == codefacts_pins["schema"]:
            _admit_codefacts(body, codefacts_pins)
        elif schema == "vp.artifact_ref/v1":
            uri = "urn:vp.artifact_ref:v1"
            require(body, standalone(registry[uri], registry), "Synthetic GTIRB reference")
            prefix = "af://fixture/"
            _check(body["locator"].startswith(prefix) and body["media_type"] == "application/x-protobuf",
                   "FIXTURE_STRUCTURE_MISMATCH")
            payload_path = "fixture/" + body["locator"].removeprefix(prefix)
            _check(len(_read(authority, payload_path, body["sha256"])) == body["bytes"],
                   "FIXTURE_STRUCTURE_MISMATCH")
        else:
            keys = {"schema", "origin", "job_sha256", "parents"}
            if schema == "re.claim/v1":
                keys.add("function_id")
            _check(body.keys() == keys and body["origin"] == "fixture" and body["job_sha256"] == authority.job_sha256
                   and isinstance(body["parents"], list)
                   and (parents is None or body["parents"] == parents), "FIXTURE_PARENT_MISMATCH")
        records.append(body)
    return records


def _pages(request, result, follow_up, authority):
    outputs, receipts = result["outputs"], result["receipts"]
    pages = [result["evidence_page"]] if "evidence_page" in result else []
    pages.extend(follow_up)
    _check(request["evidence_page"]["continuation"] is None, "FIXTURE_FIRST_PAGE_REQUIRED")
    _check(len(receipts) == len(outputs) and len({row["path"] for row in receipts}) == len(receipts),
           "FIXTURE_RECEIPT_INVENTORY_MISMATCH")
    remaining = iter(pages)
    for output, receipt in zip(outputs, receipts):
        _check(receipt["schema"] == _RECEIPT and receipt["path"].startswith("fixture/")
               and "/" not in receipt["path"].removeprefix("fixture/"), "FIXTURE_RECEIPT_SCOPE_MISMATCH")
        witness = _record(authority, receipt["path"], receipt["sha256"], _RECEIPT)
        _check(witness.keys() == {"schema", "output_sha256", "chunks"} and witness["output_sha256"] == output["sha256"]
               and isinstance(witness["chunks"], list) and witness["chunks"], "FIXTURE_RECEIPT_MISMATCH")
        expected = []
        for chunk in witness["chunks"]:
            _check(type(chunk) is dict and chunk.keys() == {"path", "sha256"}
                   and chunk["path"].startswith("fixture/"), "FIXTURE_CHUNK_MISMATCH")
            _read(authority, chunk["path"], chunk["sha256"])
            expected.append(chunk["sha256"])
        # JSON Schema accepts integral floats as integers.
        limit = int(request["evidence_page"]["limit"])
        for offset in range(0, len(expected), limit):
            end = offset + limit
            wanted = {"receipt_ref": receipt["path"], "offset": offset, "items": expected[offset:end],
                      "next_offset": end if end < len(expected) else None}
            _check(jcs_bytes(next(remaining, None)) == jcs_bytes(wanted), "FIXTURE_PAGE_MISMATCH")
    _check(not any(True for _ in remaining), "FIXTURE_PAGE_MISMATCH")


def validate_fixture(provider, request, result, *, authority, pages=()):
    """Validate fixture identities and typed rows without preparing an executable."""
    try:
        pages = tuple(pages)
        exchange = successor.FixtureExchange(authority.generation)
        registry = exchange.registry()
        for kind, document in ((successor.PROVIDER, provider), (successor.REQUEST, request), (successor.RESULT, result)):
            require(document, standalone(registry[kind], registry), kind)
        job_rows = [row for row in request["inputs"] if row["role"] == "lift_job"]
        _check(len(job_rows) == 1, "UNSEALED_JOB")
        job = _job(authority, job_rows[0])
        binding = authority.binding
        operation = binding["operation_id"]
        selectors = exchange.select(request["slot"], operation, request["execution_profile"],
                                    verified_origin=job["origin"])
        _check(selectors == authority.selectors, "EXCHANGE_SELECTOR_MISMATCH")
        _check(digest(provider) == authority.provider_sha256
               and provider["kind"] == "tool" and provider["runnable"]
               and provider["slot"] == request["slot"], "FIXTURE_PROVIDER_MISMATCH")
        runtime = provider["runtime"]
        _check(runtime["device"] == "cpu" and isinstance(runtime["container"], str)
               and re.fullmatch(r"[^\s@]+@sha256:[0-9a-f]{64}", runtime["container"])
               and runtime["native_identity"]["implementation_sha256"] == provider["implementation_sha256"],
               "FIXTURE_IMAGE_MISMATCH")
        identity = provider["id"], provider["revision"], provider["implementation_sha256"], provider["slot"]
        for document in (request, result):
            _check((document["provider_id"], document["provider_revision"],
                    document["implementation_sha256"], document["slot"]) == identity
                   and document["binding"] == binding, "FIXTURE_BINDING_MISMATCH")
            _check(document["measurement"]["measure_contract_ref"] == authority.measure_contract_ref,
                   "MEASUREMENT_CONTRACT_MISMATCH")
        _check(result["request_id"] == request["request_id"] and result["request_sha256"] == digest(request),
               "REQUEST_DIGEST_MISMATCH")
        effects = provider["tool_effects"].get("CARRIES_TARGET_CONTENT", {})
        _check(_SPAWN in effects.get("required_effects", []) and _GRANT in effects.get("required_grants", [])
               and "MUTATES_DEVICE" not in provider["tool_effects"], "FIXTURE_EFFECT_MISMATCH")
        _check(request["capability_cell"] == authority.capability_cell
               and request["capability_cell"] in provider["capability_cells"], "FIXTURE_CAPABILITY_MISMATCH")
        _check(request["handles"] == authority.handles
               and len({(handle["kind"], handle["id"]) for handle in request["handles"]}) == len(request["handles"]),
               "FIXTURE_HANDLE_MISMATCH")
        _check("seed" not in request["params"] or job["seed"] in (None, request["params"]["seed"]), "SEED_MISMATCH")
        _check(request["context"]["timeout_s"] <= min(authority.timeout_s, provider["runtime"]["timeout_s"])
               and len(jcs_bytes(result)) <= authority.max_output_bytes
               and all(len(jcs_bytes(page)) <= authority.max_output_bytes for page in pages), "FIXTURE_BUDGET_EXCEEDED")
        inputs = [row for row in request["inputs"] if row["role"] != "lift_job"]
        codefacts_pins = exchange.codefacts_pins
        if codefacts_pins is not None and operation in ("model", "emit"):
            predecessors = tuple(row["sha256"] for row in inputs if row["role"] != "codefacts")
            _check(predecessors == authority.predecessor_sha256s, "FIXTURE_PARENT_MISMATCH")
        _attachments(inputs, authority, registry, codefacts_pins=codefacts_pins if operation == "emit" else None)
        parent_digests = [row["sha256"] for row in request["inputs"]]
        readback = _attachments(result["outputs"], authority, registry, parents=parent_digests,
                                codefacts_pins=codefacts_pins if operation == "model" else None)
        if operation == "emit":
            claims = [record["function_id"] for record in readback if record["schema"] == "re.claim/v1"]
            _check(all(type(key) is str for key in claims) and len(set(claims)) == len(claims)
                   and set(claims) <= set(job["function_ids"])
                   and (result["status"] != "OK" or set(claims) == set(job["function_ids"])),
                   "FIXTURE_CLAIM_INVENTORY_MISMATCH")
        _check(result["residuals"] == authority.residuals, "FIXTURE_RESIDUAL_MISMATCH")
        _pages(request, result, pages, authority)
    except FixtureRejected:
        raise
    except (ValueError, TypeError, KeyError) as error:
        raise FixtureRejected(str(error)) from error
    return {
        "exchange_generation": exchange.generation, "operation_id": operation, "role": provider["slot"],
        "manifest_digest": binding["manifest_digest"], "binding_sha256": digest(binding),
        "request_selector": selectors[0], "result_selector": selectors[1],
        "provider_sha256": digest(provider), "request_sha256": digest(request), "result_sha256": digest(result),
        "follow_up_pages_sha256": digest(list(pages)), "job_sha256": authority.job_sha256,
        "execution_profile": "offline_fixture", "live_status": LIVE_EXECUTION_PARKED,
    }
