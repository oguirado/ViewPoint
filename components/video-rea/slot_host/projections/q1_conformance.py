# SPDX-License-Identifier: AGPL-3.0-only
"""Read back retained Q1 offline conformance against frozen public fixtures."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from contracts.ext.successor import FixtureExchange, GEN, OPERATIONS
from contracts.ext.verify import decode, read_file
from factory.re_factory.exchange_candidate.identity import BASE, verify_v1_identity
from slot_host.adapters.rea.adapter_gate import OfflineKit, PACKAGE
from slot_host.projections.project import availability_for, generate, verify_publication
from slot_host.projections.schema import digest, jcs_bytes
from slot_host.runtime.exchange_fixture import FixtureAuthority, validate_fixture
from slot_host.runtime.live_park import LIVE_EXECUTION_PARKED

PROJECTIONS_SHA256 = "4693ec068016c28a130d2bcac420c95c54859a0ebf686338a46eeffb3f721b30"
RECEIPTS_SHA256 = "a8a41a4ef671ce981109e2da903e103cfc2295db66728b012268569a20cfe70f"


class ParityError(ValueError):
    """A pinned GEN artifact or replayed polarity differed."""


class ConformanceReadbackError(ValueError):
    """A retained Q1 receipt or its independent evidence did not verify."""


@dataclass(frozen=True)
class Q1FixtureOperation:
    """Public manifest, exchange records and archive for one successor operation."""

    manifest: dict
    provider: dict
    request: dict
    result: dict
    authority: FixtureAuthority
    pages: list


def verify_legacy_identity(*, checkout=None):
    verify_v1_identity(PACKAGE.parents[4], checkout=checkout)


def legacy_parity(kit):
    """Recompute and compare each polarity and both exact pinned byte streams."""
    projection = read_file(PACKAGE / "projections.json", "Q1_PARITY", PROJECTIONS_SHA256)
    receipts = read_file(PACKAGE / "offline-receipts.json", "Q1_PARITY", RECEIPTS_SHA256)
    expected = decode(receipts)
    actual = kit.gate()
    cases = actual["cases"]
    if cases.keys() != expected["cases"].keys() or actual["passed"] is not True:
        raise ParityError("Q1_PARITY: legacy case inventory or disposition differs")
    polarities = {}
    for test_id, pair in cases.items():
        if pair.keys() != {"nominal", "negative"}:
            raise ParityError(f"Q1_PARITY: missing fixture polarity for {test_id}")
        polarities[test_id] = {}
        for polarity, outcome in (("nominal", "pass"), ("negative", "fail")):
            row = pair[polarity]
            if (row["outcome"] != outcome or row["passed"] is not True or row["code"] != row["expected_code"]
                    or not all(row["assertions"].values())
                    or jcs_bytes(row) != jcs_bytes(expected["cases"][test_id][polarity])):
                raise ParityError(f"Q1_PARITY: diverging polarity {test_id}/{polarity}")
            polarities[test_id][polarity] = {
                "outcome": outcome, "code": row["code"], "record_sha256": row["record_sha256"],
            }
    projection_digest = digest(kit.bundle)
    if projection_digest != actual["projection_sha256"]:
        raise ParityError("Q1_PARITY: legacy canonical projection digest differs")
    replayed_projection = jcs_bytes(kit.bundle) + b"\n"
    replayed_receipts = jcs_bytes(actual) + b"\n"
    if (replayed_projection, replayed_receipts) != (projection, receipts):
        raise ParityError("Q1_PARITY: legacy artifact bytes differ")
    return {
        "exchange_generation": GEN, "base": BASE, "projection_sha256": projection_digest,
        "projections.json": sha256(replayed_projection).hexdigest(),
        "offline-receipts.json": sha256(replayed_receipts).hexdigest(),
        "byte_parity": True, "polarities": polarities,
    }


def _reopen_operation(operation, fixture, registry, exchange_generation):
    try:
        manifest = fixture.manifest
        proof = validate_fixture(fixture.provider, fixture.request, fixture.result,
                                 authority=fixture.authority, pages=fixture.pages)
        options = {"registry": registry, "exchange_generation": exchange_generation}
        projection = generate(manifest, **options)
        verify_publication(projection, manifest, **options)
        route = f"ext.{manifest['slot_id']}.{operation}"
        availability = availability_for(manifest, operation)
        if (proof["operation_id"] != operation or proof["exchange_generation"] != exchange_generation
                or proof["manifest_digest"] != projection["manifest_digest"]
                or fixture.result["status"] != "OK" or manifest["status"] != "not_installed"
                or projection["route_availability"][route] != availability or availability != "not_installed"):
            raise ValueError("fixture operation, projection or availability differs")
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        raise ConformanceReadbackError(f"Q1_READBACK_OPERATION: {operation}: {error}") from error
    return {**proof, "projection_sha256": digest(projection), "availability": availability}


def has_zero_start_refusal(report):
    """Check the complete fixture refusal record without making a new observation."""
    parked = {"reason": "availability_parked", "detail": f"{LIVE_EXECUTION_PARKED}: joint exchange is fixture-only"}
    paths = {
        "offline_fixture": {"reason": "profile_not_admitted", "detail": "offline_fixture does not start processes"},
        "external_process": parked,
        "bind_then_run": parked,
    }
    return (type(report) is dict and report.keys() == {"process_starts", "paths"}
            and type(report["process_starts"]) is int and report["process_starts"] == 0
            and report["paths"] == paths)


def _verify_spawn_witness(claim, witness):
    if not has_zero_start_refusal(witness):
        raise ConformanceReadbackError("Q1_READBACK_SPAWN: no complete zero-start refusal witness")
    if not has_zero_start_refusal(claim):
        raise ConformanceReadbackError("Q1_READBACK_SPAWN: receipt contradicts the independent witness")


def verify_offline_conformance(raw, expected_sha256, *, exchange_generation, operations, spawn_witness):
    """Return the verified receipt or raise ConformanceReadbackError.

    The caller supplies the digest, expected generation, frozen per-operation
    inputs and an independently observed spawn witness. Use q1_fixtures for
    the published synthetic operation inputs. The witness is a dict with an
    observed integer process_starts and the outcomes for offline_fixture,
    external_process and bind_then_run under paths. Supply it from a trusted
    offline refusal probe. Readback consumes that observation without invoking
    the runner. All checks are scoped to offline fixture evidence.
    """
    if type(raw) is not bytes or type(expected_sha256) is not str or sha256(raw).hexdigest() != expected_sha256:
        raise ConformanceReadbackError("Q1_READBACK_DIGEST: retained receipt digest mismatch")
    try:
        receipt = decode(raw)
        exchange = FixtureExchange(exchange_generation)
    except (OSError, RecursionError, ValueError) as error:
        raise ConformanceReadbackError(f"Q1_READBACK_CONTRACT: {error}") from error

    expected = {
        "schema": "rea.q1.offline_conformance/v1", "scope": "offline_fixture", "status": "PASS",
        "exchange_generation": exchange.generation, "exchange_schema_sha256": dict(exchange.schema_digests),
        "installation_status": "not_installed", "live_status": LIVE_EXECUTION_PARKED,
        "production_generation": "AUSENTE", "live_admission_receipt": "AUSENTE",
    }
    if (type(receipt) is not dict or receipt.keys() != expected.keys() | {"legacy", "successor", "spawn_refusal"}
            or any(receipt[key] != value for key, value in expected.items())):
        raise ConformanceReadbackError("Q1_READBACK_CONTRACT: receipt envelope or exchange pins differ")

    _verify_spawn_witness(receipt["spawn_refusal"], spawn_witness)
    expected["spawn_refusal"] = spawn_witness
    try:
        kit = OfflineKit()
        expected["legacy"] = legacy_parity(kit)
    except (KeyError, OSError, TypeError, ValueError) as error:
        raise ConformanceReadbackError(f"Q1_READBACK_LEGACY: {error}") from error
    if receipt["legacy"] != expected["legacy"]:
        raise ConformanceReadbackError("Q1_READBACK_LEGACY: legacy bytes or fixture polarities differ")

    successor = receipt["successor"]
    if (type(successor) is not dict or successor.keys() != OPERATIONS.keys()
            or not isinstance(operations, Mapping) or operations.keys() != OPERATIONS.keys()):
        raise ConformanceReadbackError("Q1_READBACK_OPERATION: successor operation inventory differs")
    registry = {uri: schema for uri, schema in kit.registry.items() if uri.startswith("urn:vp.control.")}
    reopened = {}
    for operation in OPERATIONS:
        reopened[operation] = _reopen_operation(operation, operations[operation], registry, exchange.generation)
        if successor[operation] != reopened[operation]:
            raise ConformanceReadbackError(f"Q1_READBACK_OPERATION: {operation}: receipt proof differs")
    expected["successor"] = reopened
    if raw != jcs_bytes(expected) + b"\n":
        raise ConformanceReadbackError("Q1_READBACK_BYTES: noncanonical receipt bytes")
    return receipt

