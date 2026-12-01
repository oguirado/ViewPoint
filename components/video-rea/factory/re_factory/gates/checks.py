# SPDX-License-Identifier: AGPL-3.0-only
"""Public fixture checks run in G-ALL's owned subprocesses."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ..kernel import (
    Digest, KernelError, canonical_s, compile_plan, sha256_rea_raw_pin,
    verify_digest, verify_medicion_seal,
)

GATES = Path(__file__).resolve().parent
COMPONENT = GATES.parents[2]
EXTENSION = "6deabcc80b13c15c792858fb62c36a103bbf84d40691e32bc755785f12cd4d35"

PARITY_TESTS = (
    "test_s_digest_and_bytes_match_asset_factory",
    "test_s_frozen_empty_and_unicode_canonical_bytes",
    "test_frozen_profile_s_record_digests_and_claim_refusals",
    "test_r_jcs_matches_slot_binding_digest",
    "test_r_frozen_runtime_record_and_draft_schema",
    "test_serialized_digests_always_carry_their_profile",
)
ADVERSE_TESTS = (
    "test_duplicate_keys_are_refused_in_both_json_profiles",
    "test_profile_s_refuses_even_integral_floats",
    "test_non_finite_values_have_rc_two",
    "test_pin_digest_is_refused_for_slot_binding",
    "test_cross_profile_refuses_even_equal_hex",
    "test_frozen_plan_order_content_and_required_fields",
    "test_frozen_aggregate_and_envelope_contrasts",
)
MUTANT_TESTS = (
    "test_skipped_leg",
    "test_ok_without_receipt",
    "test_bad_pin",
    "test_missing_stage_contract",
    "test_kernel_key_order",
    "test_ok_aggregate_with_incomplete_leg",
)


def kernel_profiles():
    sys.path.insert(0, str(GATES.parent / "kernel/tests"))
    try:
        from ..kernel.tests import test_profiles
    finally:
        sys.path.pop(0)
    return test_profiles


def run_tests(case_type, names):
    suite = unittest.TestSuite(case_type(name) for name in names)
    stream = io.StringIO()
    with redirect_stdout(stream):
        result = unittest.TextTestRunner(stream=stream).run(suite)
    if not result.wasSuccessful() or result.skipped or result.testsRun != len(names):
        raise KernelError("fixture_check_failed", stream.getvalue()[-3500:], rc=5)
    return list(names)


def check_parity():
    profiles = kernel_profiles()
    tested = run_tests(profiles.ProfileTests, PARITY_TESTS)
    reference = profiles.load_reference()
    rows = {row["id"]: row for row in reference["vectors"]}
    witness = rows["K1-M-V01"]["digest_or_reason"]
    seal = Path(witness["file"])
    expected = Digest(witness["profile"], witness["digest_method"], witness["sha256"])
    with patch("json.loads", side_effect=AssertionError("seal bytes were parsed")):
        observed = verify_medicion_seal(seal, expected, value_id=seal.stem,
                                        expected_value_id=witness["value_id"])
    return {"checks": tested + ["K1-M-V01"], "medicion_seal": observed.as_record(),
            "value_id": witness["value_id"]}


def check_pins(component=COMPONENT):
    from contracts import pins
    from contracts.ext.verify import Catalog, ContractError

    selector = component / "contracts/ext/PINS.json"
    expected = Digest("R", "sha256_rea_raw_pin", EXTENSION)
    verify_digest(sha256_rea_raw_pin(selector), expected)
    base = component / "contracts"
    if pins.check(base) != 0:
        raise KernelError("pin_mismatch", str(base), rc=5)
    try:
        catalog = Catalog(component, EXTENSION)
    except ContractError as error:
        raise KernelError("pin_mismatch", error.code, rc=5) from error
    manifest = pins.load_json(selector)
    return {"checks": ["base_inventory", "extension_selector", "generation_inventory",
                       "parent_pins", "operation_schema_references"],
            "extension": catalog.extension_sha256, "extension_pin": expected.as_record(),
            "base_members": len(pins.load_json(base / "PINS.json")["files"]),
            "extension_members": len(manifest["files"])}


def fixture_plan():
    from ..measure_contract.pilots import night_pilot_contracts

    contracts = night_pilot_contracts()
    pin = sha256_rea_raw_pin(COMPONENT / "contracts/PINS.json").sha256
    stages = [
        {"stage_id": row["stage_id"], "role": row["stage_id"], "provider_or_slot": "offline",
         "mode": "fixture", "budget": {"wall_ms": 100, "rss_bytes": 4096},
         "measure_contract_ref": digest, "parents": []}
        for digest, row in contracts.items()
    ]
    return {
        "schema": "re.plan/v1", "target": {"kind": "recording", "artifact_sha256": pin},
        "goal_fl": "FL2", "scope": "fixture", "stages": stages,
        "pins": {"contracts": pin, "deps_lock": pin}, "policy_sha256": pin,
    }, contracts


def check_stage_contracts(plan, contracts):
    from ..measure_contract.contract import ContractError, validate_plan

    try:
        validate_plan(plan, contracts)
    except ContractError as error:
        raise KernelError("invalid_stage_contract", str(error)) from error
    return compile_plan(plan)


def check_adverse():
    from .test_gates import MutantTests

    profiles = kernel_profiles()
    tested = run_tests(profiles.ProfileTests, ADVERSE_TESTS)
    compiled = check_stage_contracts(*fixture_plan())
    mutants = run_tests(MutantTests, MUTANT_TESTS)
    return {"checks": tested + ["night_plan_contract_bindings", *mutants],
            "plan_id": Digest("S", "sha256_strict", compiled["plan_id"]).as_record(),
            "stage_ids": [stage["stage_id"] for stage in compiled["stages"]],
            "mutants_killed": mutants}


def scan_stubs(root):
    matches = sorted(str(path.relative_to(root)) for path in root.rglob("_afstub_*.py"))
    if matches:
        raise KernelError("stub_found", ", ".join(matches), rc=5)
    return {"checks": ["asset_factory_stub_pattern"], "pattern": "_afstub_*.py",
            "scope": "video-rea/factory/re_factory", "matches": matches}


def main():
    checks = {
        "kernel-parity": check_parity,
        "pins": check_pins,
        "adverse-fixtures": check_adverse,
        "stub-scan": lambda: scan_stubs(GATES.parent),
    }
    try:
        evidence = checks[sys.argv[1]]()
        sys.stdout.buffer.write(canonical_s(evidence))
    except KernelError as error:
        print(error, file=sys.stderr)
        return error.rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
