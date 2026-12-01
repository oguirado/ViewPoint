# SPDX-License-Identifier: AGPL-3.0-only
"""Public synthetic inputs for the frozen Q1 exchange receipt."""

from copy import deepcopy
from hashlib import sha256
from importlib import import_module
from pathlib import Path

from contracts.ext import successor as s
from contracts.ext.verify import decode, read_file
from factory.re_factory.codefacts import admit_fixture_facts, reopen_fixture_facts
from factory.re_factory.kernel import canonical_s
from slot_host.projections.q1_conformance import Q1FixtureOperation
from slot_host.projections.schema import digest
from slot_host.runtime.exchange_fixture import FixtureAuthority

COMPONENT = Path(__file__).resolve().parents[2]
BASE_FIXTURE = COMPONENT / "factory/re_factory/exchange_candidate/fixtures/exchanges.json"
RUST_MANIFEST = COMPONENT / "slot_host/adapters/rust-anything/rust-anything.slot.json"
_BASE_FIXTURE_SHA256 = "f2ca5de299772acae02bd23d69c77e69867f0614687ddaf544b7c8c8770efcbd"
_RUST_MANIFEST_SHA256 = "18dc6fce40d4b0959b802fee9cb3a05ad1d47400166d148d90ada1a19ccf639d"


# The fixture inventory is transcribed from AGREED r2 §2, independently of the compiler.
ROWS = {
    "load": ("binary_ingest", [("authored_build", None), ("trace_manifest", "re.trace/v1")],
             [("lift_image", "re.lift.image/v1")]),
    "decode": ("binary_lift", [("lift_image", "re.lift.image/v1")],
               [("lift_manifest", "re.lift.decode/v1")]),
    "lift": ("binary_lift", [("lift_image", "re.lift.image/v1"), ("lift_manifest", "re.lift.decode/v1")],
             [("lift_manifest", "re.lift.ir/v1"), ("lift_manifest", "re.lift.effects/v1")]),
    "opt": ("binary_lift", [("lift_manifest", "re.lift.ir/v1"), ("case_manifest", "re.lift.cases/v1")],
            [("lift_manifest", "re.lift.ir/v1"), ("lift_manifest", "re.lift.opt/v1")]),
    "eval": ("binary_lift", [("lift_manifest", "re.lift.ir/v1"), ("case_manifest", "re.lift.cases/v1")],
             [("lift_manifest", "re.lift.pred/v1")]),
    "model": ("binary_model", [("lift_image", "re.lift.image/v1"), ("lift_manifest", "re.lift.ir/v1"),
                               ("lift_manifest", "re.lift.effects/v1"), ("trace_manifest", "re.trace/v1")],
              [("codefacts", "re.codefacts/v1"), ("lift_structure", "vp.artifact_ref/v1")]),
    "emit": ("binary_model", [("lift_manifest", "re.lift.ir/v1"), ("codefacts", "re.codefacts/v1")],
             [("lift_emit", "re.lift.emit/v1"), ("claim", "re.claim/v1"), ("claim", "re.claim/v1")]),
}


def _pin(raw):
    return sha256(raw).hexdigest()


def _selectors(role, name):
    suffix = f"#slot={role}&operation={name}"
    return f"urn:rea.slot_request:v2{suffix}", f"urn:rea.slot_result:v2{suffix}"


def _base(role):
    data = decode(read_file(BASE_FIXTURE, "Q1_FIXTURE_INPUT", _BASE_FIXTURE_SHA256))["record"]
    provider = data["provider"]
    provider["slot"] = role
    provider["runtime"]["container"] = f"q1-fixture@sha256:{_pin(b'q1-synthetic-image')}"
    provider["tool_effects"] = {"CARRIES_TARGET_CONTENT": {
        "required_effects": ["process.spawn:child"], "required_grants": ["grant.exec.external_process"],
    }}
    return provider, data["request"], data["result"]


def _canonical_codefacts(generation):
    pins = s.FixtureExchange(generation).codefacts_pins
    reader = import_module("slot_host.adapters.craft-anything.fixture_format")
    case = pins["fixture"].removeprefix("b2uf/")
    export = Path(reader.__file__).with_name(f"{case}.receipt.json")
    sources = {
        "container_walk": reader.run_format("container_walk", fixture_case=case),
        "game_assets_list": reader.run_format("game_assets_list", fixture_case=case),
        "game_assets_export": decode(read_file(export, "Q1_FIXTURE_EXPORT", pins["export_receipt_sha256"])),
    }
    projection = reopen_fixture_facts("b2uf", sources)
    admission = admit_fixture_facts("b2uf", sources, projection)
    if _pin(canonical_s(admission)) != pins["admission_sha256"]:
        raise ValueError("Q1_FIXTURE_FACT_ADMISSION: retained admission digest differs")
    return canonical_s(projection["codefacts"])


def fixture(name, *, origin="fixture", include_optional=True, generation=s.FIXTURE_GENERATION):
    role, inputs, outputs = deepcopy(ROWS[name])
    if not include_optional:
        inputs = [row for row in inputs if row[0] != "trace_manifest"
                  and not (name == "opt" and row[0] == "case_manifest")]
        outputs = [row for row in outputs if row[0] != "lift_structure"]
    provider, request, result = _base(role)
    archive = {}
    canonical_face = generation == s.CANONICAL_CODEFACTS_FIXTURE_GENERATION and name in ("model", "emit")
    fact_bytes = _canonical_codefacts(generation) if canonical_face and origin == "fixture" else None

    def put(path, raw):
        archive[path] = raw if type(raw) is bytes else canonical_s(raw)
        return _pin(archive[path])

    def row(role, schema, path, value):
        return {"role": role, "record_schema": schema, "path": path, "sha256": put(path, value),
                "media_type": "application/octet-stream" if schema is None else "application/json"}

    job = row("lift_job", "re.lift.job/v1", "fixture/job.json",
              {"schema": "re.lift.job/v1", "origin": origin, "seed": 17, "function_ids": ["f0", "f1"]})
    job_pin = job["sha256"]

    def record(schema, parents, **extra):
        if schema == "re.codefacts/v1" and fact_bytes is not None:
            return fact_bytes
        return {"schema": schema, "origin": "fixture", "job_sha256": job_pin, "parents": parents, **extra}

    binding_row = dict(request["binding"], operation_id=name,
                       manifest_digest=digest(manifest_for(name, generation=generation)))
    request.update(slot=role, request_id="q1-fixture-" + name, binding=binding_row,
                   params={"seed": 17}, inputs=[job])
    for index, (key, schema) in enumerate(inputs):
        payload = b"REA Q1 synthetic authored build" if schema is None else record(schema, [])
        request["inputs"].append(row(key, schema, f"fixture/in-{index}.json", payload))
    parents = [item["sha256"] for item in request["inputs"]]
    predecessor_pins = (tuple(item["sha256"] for item in request["inputs"][1:] if item["role"] != "codefacts")
                        if canonical_face else None)
    result.update(slot=role, request_id=request["request_id"], binding=deepcopy(binding_row),
                  outputs=[], receipts=[], request_sha256=digest(request), residuals=[{
                      "kind": "undecoded_range", "coordinate": _pin(b"synthetic range") + ":8+4@0",
                      "reason": "fixture_opaque",
                  }])
    claims = iter(("f0", "f1"))
    pages = []
    for index, (key, schema) in enumerate(outputs):
        if key == "lift_structure":
            raw = b"\x08\x01"
            payload = {"schema": schema, "locator": "af://fixture/structure.pb", "bytes": len(raw),
                       "sha256": put("fixture/structure.pb", raw), "media_type": "application/x-protobuf",
                       "stage": "fixture", "copy": "none"}
        else:
            extra = {"function_id": next(claims)} if key == "claim" else {}
            payload = record(schema, parents, **extra)
        output = row(key, schema, f"fixture/out-{index}.json", payload)
        result["outputs"].append(output)
        path = f"fixture/rcp-{index}.json"
        chunks = []
        for part in range(2):
            name_path = f"fixture/chunk-{index}-{part}.bin"
            chunks.append({"path": name_path, "sha256": put(name_path, f"synthetic:{index}:{part}".encode())})
        receipt = {"schema": "rea.q1.fixture_output/v1", "output_sha256": output["sha256"], "chunks": chunks}
        result["receipts"].append({"path": path, "schema": receipt["schema"], "sha256": put(path, receipt)})
        for offset, chunk in enumerate(chunks):
            pages.append({"receipt_ref": path, "offset": offset, "items": [chunk["sha256"]],
                          "next_offset": 1 if offset == 0 else None})
    result["evidence_page"] = pages.pop(0)
    authority = FixtureAuthority(
        generation=generation, provider_sha256=digest(provider), binding=deepcopy(binding_row),
        selectors=_selectors(role, name), job_sha256=job_pin,
        measure_contract_ref=request["measurement"]["measure_contract_ref"],
        capability_cell=deepcopy(request["capability_cell"]), handles=deepcopy(request["handles"]),
        timeout_s=1, max_output_bytes=8192, residuals=deepcopy(result["residuals"]), archive=archive,
        predecessor_sha256s=predecessor_pins,
    )
    return provider, request, result, authority, pages


def manifest_for(name, *, generation=s.FIXTURE_GENERATION):
    manifest = decode(read_file(RUST_MANIFEST, "Q1_FIXTURE_INPUT", _RUST_MANIFEST_SHA256))
    manifest["slot_id"] = "q1-fixture"
    role = ROWS[name][0]
    provider, request, _ = _base(role)
    pr = manifest["provider_ref"]
    pr.update(schema=provider["schema"], provider_id=provider["id"], provider_revision=provider["revision"],
              provider_sha256=digest(provider), implementation_sha256=provider["implementation_sha256"])
    manifest["capabilities"]["adapter_identity"]["adapter_sha256"] = request["binding"]["adapter_sha256"]
    schema_pins = s.FixtureExchange(generation).schema_digests
    request_pin = schema_pins[s.REQUEST]
    result_pin = schema_pins[s.RESULT]
    for contract in manifest["contract_refs"]:
        contract.update(request_schema_ref=s.REQUEST, request_digest=request_pin,
                        result_schema_ref=s.RESULT, result_digest=result_pin, execution_profile=s.PROFILE)
    for operation in manifest["operations"]:
        suffix = "#slot=" + operation["role"]
        operation.update(input_ref=s.REQUEST + suffix, output_ref=s.RESULT + suffix)
    manifest["contract_refs"].append({"role": role, "request_schema_ref": s.REQUEST, "request_digest": request_pin,
                                      "result_schema_ref": s.RESULT, "result_digest": result_pin,
                                      "execution_profile": s.PROFILE})
    joint = deepcopy(next(op for op in manifest["operations"] if op["id"] == "record"))
    input_ref, output_ref = _selectors(role, name)
    joint.update(id=name, role=role, input_ref=input_ref, output_ref=output_ref)
    joint["binding"]["argv"] = [name]
    manifest["operations"].append(joint)
    manifest["discovery"]["operation_descriptions"][name] = "Synthetic exchange conformance."
    return manifest


def frozen_operations(*, generation=s.FIXTURE_GENERATION):
    """Reconstruct the published public operation inputs independently of a receipt."""
    return {name: Q1FixtureOperation(manifest_for(name, generation=generation), *fixture(name, generation=generation))
            for name in ROWS}
