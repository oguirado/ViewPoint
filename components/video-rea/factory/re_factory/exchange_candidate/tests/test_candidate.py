# SPDX-License-Identifier: AGPL-3.0-only
"""Oracles and negative controls for the unpublished exchange generation."""

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import shutil
import tempfile
import unittest

from contracts.ext.verify import decode
from factory.re_factory.exchange_candidate.identity import (
    ADAPTER,
    GENERATION_PATH,
    PINS,
    verify_q1_parity,
    verify_v1_identity,
)
from factory.re_factory.exchange_candidate.validate import (
    COMPONENT,
    PROVIDER,
    REQUEST,
    RESULT,
    SCHEMAS,
    CandidateExchange,
    EvidenceReceipt,
    ExchangeRejected,
    OfflineAuthority,
)
from slot_host.adapters.rea.adapter_gate import OfflineKit
from slot_host.projections import generate, verify_publication
from slot_host.projections.schema import PublicationError, digest
from slot_host.runtime.binding import Binding


SURFACE = Path(__file__).resolve().parents[1]
REPO = COMPONENT.parents[1]


def pin(label):
    return sha256(label.encode()).hexdigest()


class ExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exchange = CandidateExchange()
        cls.fixtures = decode((SURFACE / "fixtures/exchanges.json").read_bytes())

    def fixture(self, operation_id="record"):
        records = deepcopy(self.fixtures[operation_id])
        provider, request = records["provider"], records["request"]
        identity = request["binding"]
        operation = {
            "id": operation_id, "role": request["slot"],
            "input_ref": f"{REQUEST}#slot={request['slot']}",
            "output_ref": f"{RESULT}#slot={request['slot']}",
            "required_effects": ["process.spawn:child"],
            "required_grants": ["grant.exec.external_process"],
        }
        binding = Binding(
            **identity, slot_id="fixture-slot", provider_id="fixture-provider",
            provider_revision="fixture-revision", implementation_sha256=pin("implementation"),
            executable_path="/fixture/never-executed", observed_sha256=pin("implementation"),
            execution_profile="external_process", grants=tuple(operation["required_grants"]),
            transport_kind="cli_argv", argv_prefix=(), framing="none", cwd_policy="run_scratch",
            env_allowlist=(), role=operation["role"], required_effects=tuple(operation["required_effects"]),
            provider_schema=PROVIDER, provider_sha256=digest(provider),
            request_schema_ref=REQUEST, request_digest=self.exchange.request_digest,
            result_schema_ref=RESULT, result_digest=self.exchange.result_digest,
        )
        conformance = {
            "receipt_id": "fixture-conformance", "slot_id": "fixture-slot", "operation_id": operation_id,
            "implementation_sha256": pin("implementation"), "manifest_digest": pin("fixture-manifest"),
            "conformance_kit_sha256": pin("kit"), "registry_generation": 3, "outcome": "passed",
            "issued_at": "2026-01-01T00:00:00Z", "expires_at": "2026-01-02T00:00:00Z",
            "provider_revision": "fixture-revision", "adapter_sha256": pin("adapter"),
            "installation_ref": "fixture-installation",
        }
        authority = OfflineAuthority(
            now=datetime(2026, 1, 1, 12, tzinfo=timezone.utc),
            registry_generation=3, kit_sha256=pin("kit"), conformance=conformance,
            evidence={"fixture/receipt.json": EvidenceReceipt(pin("receipt"),
                      (pin("evidence-item-1"), pin("evidence-item-2")))},
            capability_trials={("fixture_isa", "fixture_container", "fixture_os"): pin("cell-trial")},
            handles={("session", "fixture-session"): (3, None),
                     ("artifact", "fixture-artifact"): (5, None),
                     ("borrowed_view", "fixture-view"): (5, 7)},
            measure_contract_ref=pin("measure-contract"),
        )
        return records, {"binding": binding, "operation": operation, "authority": authority}

    def test_draft_schema_bodies_and_exact_routes(self):
        route = decode((COMPONENT / "slot_host/retention.local-open.v1.json").read_bytes())["successor_route"]
        self.assertEqual(route, {"provider": PROVIDER, "request": REQUEST, "result": RESULT})
        for filename, (uri, schema_name) in SCHEMAS.items():
            with self.subTest(uri=uri):
                body = decode((SURFACE / "schemas" / filename).read_bytes())
                self.assertEqual(self.exchange.registry.contents(uri), body)
                self.assertEqual(body["$id"], uri)
                self.assertEqual(body["properties"]["schema"]["const"], schema_name)
                self.assertGreater(len(body["required"]), 5)
                self.assertFalse(body["additionalProperties"])
        manifest_schema = decode((COMPONENT / "contracts/manifest/rea.slot_manifest_v2.schema.json").read_bytes())
        roles = set(manifest_schema["$defs"]["role"]["enum"])
        for uri in (REQUEST, RESULT):
            self.assertEqual({f"{uri}#slot={role}" for role in roles},
                             {selector for selector in self.exchange.selectors if selector.startswith(uri + "#")})

    def test_successor_fixtures_and_status_codes(self):
        for operation_id in self.fixtures:
            with self.subTest(operation=operation_id):
                records, host = self.fixture(operation_id)
                self.exchange.validate(**records, **host)

        for status, rc in (("ERROR", 2), ("INCOMPLETE", 3), ("STALE", 4), ("FAIL", 5), ("BUDGET_EXCEEDED", 6)):
            with self.subTest(status=status):
                records, host = self.fixture()
                result = records["result"]
                del result["evidence_page"]
                result.update(status=status, rc=rc, receipts=[], outputs=[])
                self.exchange.validate(**records, **host)
                result["rc"] = 0
                with self.assertRaisesRegex(ExchangeRejected, "schema_invalid"):
                    self.exchange.validate(**records, **host)

    def test_compatibility_matrix_covers_q1_roles_and_both_selectors_work(self):
        manifest = decode((COMPONENT / ADAPTER / "rea.slot.json").read_bytes())
        matrix = decode((SURFACE / "compatibility.json").read_bytes())
        self.assertEqual(matrix.keys(), {operation["role"] for operation in manifest["operations"]})
        self.assertEqual({op for row in matrix.values() for op in row["operations"]},
                         {op["id"] for op in manifest["operations"]})
        for operation in manifest["operations"]:
            with self.subTest(operation=operation["id"]):
                role = operation["role"]
                row = matrix[role]
                self.assertIn(operation["id"], row["operations"])
                self.assertEqual(row["v1"], {"provider": "rea.provider/v1", "request": operation["input_ref"],
                                            "result": operation["output_ref"], "execution_profile": "offline_fixture"})
                self.assertEqual(row["v2"], {"provider": PROVIDER, "request": f"{REQUEST}#slot={role}",
                                            "result": f"{RESULT}#slot={role}", "execution_profile": "external_process"})
                self.assertEqual(row["compatibility"], "explicit_new_binding_and_pins")
                records, _ = self.fixture(operation["id"])
                for kind in ("request", "result"):
                    v2 = records[kind]
                    self.exchange.validate_selector(row["v2"][kind], v2)
                    selector = row["v1"][kind]
                    schema = self.exchange.registry.contents(selector.split("#", 1)[0])
                    v1 = {key: v2[key] for key in schema["properties"]}
                    v1.update(schema=f"rea.slot_{kind}/v1", execution_profile="offline_fixture")
                    self.exchange.validate_selector(selector, v1)

    def test_each_role_exposes_its_pinned_closed_params(self):
        registry = self.exchange.registry
        predecessor = "urn:rea.slot_request:v1"
        for index, v1 in enumerate(registry.contents(predecessor)["allOf"]):
            role = v1["if"]["properties"]["slot"]["const"]
            with self.subTest(role=role):
                v2 = registry.contents(REQUEST)["allOf"][index]
                self.assertEqual(v2["if"], v1["if"])
                pointer = f"/allOf/{index}/then/properties"
                params = registry.resolver().lookup(f"{REQUEST}#{pointer}/params").contents
                self.assertEqual(params, v1["then"]["properties"]["params"])
                self.assertEqual(params["type"], "object")
                self.assertIs(params["additionalProperties"], False)
                self.assertEqual(v2["then"]["properties"]["inputs"],
                                 {"$ref": f"{predecessor}#{pointer}/inputs"})

    def test_registered_adapter_projections_reject_mixed_exchange_generations(self):
        matrix = decode((SURFACE / "compatibility.json").read_bytes())
        registry = OfflineKit._schema_registry()
        registry.update({uri: self.exchange.registry.contents(uri) for uri, _ in SCHEMAS.values()})
        params_indexes = {
            branch["if"]["properties"]["slot"]["const"]: index
            for index, branch in enumerate(registry[REQUEST]["allOf"])
        }
        for adapter in ("rea", "rust-anything"):
            with self.subTest(adapter=adapter):
                path = COMPONENT / f"slot_host/adapters/{adapter}/{adapter}.slot.json"
                manifest = decode(path.read_bytes())
                manifest["status"] = "registered"
                manifest["provider_ref"].update(
                    schema=matrix["replay"]["v2"]["provider"], provider_revision="fixture-revision",
                    provider_sha256=pin("fixture-provider"), implementation_sha256=pin("fixture-implementation"),
                )
                manifest["capabilities"]["adapter_identity"]["adapter_sha256"] = pin("fixture-adapter")
                for contract in manifest["contract_refs"]:
                    route = matrix[contract["role"]]["v2"]
                    contract["execution_profile"] = route["execution_profile"]
                    for kind in ("request", "result"):
                        ref = route[kind].split("#", 1)[0]
                        contract[f"{kind}_schema_ref"] = ref
                        contract[f"{kind}_digest"] = digest(registry[ref])
                for operation in manifest["operations"]:
                    route = matrix[operation["role"]]["v2"]
                    operation.update(input_ref=route["request"], output_ref=route["result"])

                bundle = generate(manifest, registry=registry)
                verify_publication(bundle, manifest, registry=registry)
                for operation in manifest["operations"]:
                    index = params_indexes[operation["role"]]
                    self.assertEqual(bundle["resolved_params"][operation["id"]],
                                     f"{REQUEST}#/allOf/{index}/then/properties/params")
                    self.assertEqual(bundle["route_availability"][f"ext.{adapter}.{operation['id']}"],
                                     "not_installed")

                for kind in ("request", "result", "provider"):
                    with self.subTest(kind=kind):
                        mixed = deepcopy(manifest)
                        if kind == "provider":
                            mixed["provider_ref"]["schema"] = matrix["replay"]["v1"]["provider"]
                        else:
                            for contract in mixed["contract_refs"]:
                                ref = matrix[contract["role"]]["v1"][kind].split("#", 1)[0]
                                contract[f"{kind}_schema_ref"] = ref
                                contract[f"{kind}_digest"] = digest(registry[ref])
                            selector_key = "input_ref" if kind == "request" else "output_ref"
                            for operation in mixed["operations"]:
                                operation[selector_key] = matrix[operation["role"]]["v1"][kind]
                        with self.assertRaisesRegex(PublicationError, "Manifest violates its pinned schema"):
                            generate(mixed, registry=registry)
                        with self.assertRaisesRegex(PublicationError, "Manifest violates its pinned schema"):
                            verify_publication(bundle, mixed, registry=registry)

    def test_private_custody_receipts_are_rejected_even_when_pinned(self):
        for schema in ("rea.custody.wide_truth/v1", "rea.custody.binary_truth/v1",
                       "rea.custody.phase_policy/v1", "rea.custody.phase_receipt/v1"):
            with self.subTest(schema=schema):
                records, host = self.fixture()
                records["result"]["receipts"][0]["schema"] = schema
                with self.assertRaisesRegex(ExchangeRejected, "private_receipt"):
                    self.exchange.validate(**records, **host)

    def test_ok_result_cannot_splice_screen_and_game_routes(self):
        for input_version, output_version in ((1, 2), (2, 1)):
            with self.subTest(input_version=input_version, output_version=output_version):
                records, host = self.fixture("compare")
                records["request"]["inputs"][0]["record_schema"] = f"rea.scaffold_receipt/v{input_version}"
                records["result"]["outputs"][0]["record_schema"] = f"rea.verification/v{output_version}"
                records["result"]["request_sha256"] = digest(records["request"])
                with self.assertRaisesRegex(ExchangeRejected, "BRANCH"):
                    self.exchange.validate(**records, **host)

    def test_request_timeout_respects_each_independent_ceiling(self):
        for provider, binding, operation, ceiling in ((1, 2, 2, "provider"), (2, 1, 2, "binding"),
                                                      (2, 2, 1, "operation")):
            with self.subTest(ceiling=ceiling):
                records, host = self.fixture()
                records["provider"]["runtime"]["timeout_s"] = provider
                records["request"]["context"]["timeout_s"] = 2
                records["result"]["request_sha256"] = digest(records["request"])
                host["binding"] = replace(host["binding"], timeout_s=binding,
                                          provider_sha256=digest(records["provider"]))
                host["operation"]["limits"] = {"timeout_s": operation, "max_output_bytes": 4096}
                with self.assertRaisesRegex(ExchangeRejected, f"timeout_exceeded.*{ceiling}"):
                    self.exchange.validate(**records, **host)

    def test_operation_authorization_is_required_with_no_tool_effect_mapping(self):
        spawn = ("process.spawn:child",)
        execute = ("grant.exec.external_process",)
        for effects, grants, bound_effects, bound_grants, reason in (
            (spawn, execute, (), execute, "operation_effects_ungranted"),
            (spawn, execute, spawn, (), "operation_grants_ungranted"),
            ((), execute, (), execute, "subprocess_effect_required"),
            (spawn, (), spawn, (), "subprocess_grant_required"),
        ):
            with self.subTest(reason=reason):
                records, host = self.fixture()
                records["provider"]["tool_effects"] = {}
                host["binding"] = replace(host["binding"], provider_sha256=digest(records["provider"]))
                self.exchange.validate(**records, **host)
                host["operation"].update(required_effects=list(effects), required_grants=list(grants))
                host["binding"] = replace(host["binding"], required_effects=bound_effects, grants=bound_grants)
                with self.assertRaisesRegex(ExchangeRejected, reason):
                    self.exchange.validate(**records, **host)

    def test_profile_r_rejects_lossy_numbers_at_each_record_boundary(self):
        records, host = self.fixture()
        lossy = (1 << 53) + 1
        for uri, kind, group, field in (
            ("urn:rea.provider:v2", "provider", "runtime", "timeout_s"),
            (REQUEST, "request", "params", "seed"),
            (RESULT, "result", "metrics", "wall_ms"),
        ):
            with self.subTest(kind=kind):
                record = deepcopy(records[kind])
                record[group][field] = lossy
                with self.assertRaisesRegex(ExchangeRejected, "canonical JSON"):
                    self.exchange.validate_record(uri, record)
        records["result"]["metrics"]["wall_ms"] = lossy
        with self.assertRaisesRegex(ExchangeRejected, "canonical JSON"):
            self.exchange.validate_selector(f"{RESULT}#slot=replay", records["result"])
        with self.assertRaisesRegex(ExchangeRejected, "canonical JSON"):
            self.exchange.validate(**records, **host)

    def test_wrong_binding(self):
        for field in ("manifest_digest", "adapter_sha256", "installation_ref", "operation_id"):
            with self.subTest(field=field):
                records, host = self.fixture()
                records["result"]["binding"][field] = pin(f"foreign-{field}")
                with self.assertRaisesRegex(ExchangeRejected, "wrong_binding"):
                    self.exchange.validate(**records, **host)
        records, host = self.fixture()
        host["authority"].conformance["conformance_kit_sha256"] = pin("other-kit")
        with self.assertRaisesRegex(ExchangeRejected, "wrong_binding"):
            self.exchange.validate(**records, **host)

    def test_stale_conformance(self):
        records, host = self.fixture()
        authority = host["authority"]
        for stale in (replace(authority, now=datetime(2026, 1, 2, tzinfo=timezone.utc)),
                      replace(authority, registry_generation=authority.registry_generation + 1)):
            with self.subTest(stale=stale.now):
                with self.assertRaisesRegex(ExchangeRejected, "stale_conformance"):
                    self.exchange.validate(**records, **{**host, "authority": stale})

    def test_vendoring(self):
        for field, value in (("vendored", True), ("user_installed", False),
                             ("driver_location", "inside_capsule"), ("executable_binding", "bundled")):
            with self.subTest(field=field):
                records, host = self.fixture()
                records["provider"]["installation"][field] = value
                host["binding"] = replace(host["binding"], provider_sha256=digest(records["provider"]))
                with self.assertRaisesRegex(ExchangeRejected, f"schema_invalid.*installation/{field}"):
                    self.exchange.validate(**records, **host)

    def test_provider_ok_on_empty_evidence(self):
        records, host = self.fixture()
        result = records["result"]
        for field in ("receipts", "outputs"):
            with self.subTest(field=field):
                altered = {**result, field: []}
                with self.assertRaisesRegex(ExchangeRejected, f"schema_invalid.*/{field}"):
                    self.exchange.validate(**{**records, "result": altered}, **host)
        result["evidence_page"]["items"] = []
        with self.assertRaisesRegex(ExchangeRejected, "schema_invalid.*/evidence_page/items"):
            self.exchange.validate(**records, **host)

    def test_v2_record_cannot_use_v1_selector_or_mix_route_versions(self):
        records, host = self.fixture()
        for kind in ("request", "result"):
            selector = f"urn:rea.slot_{kind}:v1#slot=replay"
            with self.subTest(selector=selector), self.assertRaisesRegex(ExchangeRejected, "route_mismatch"):
                self.exchange.validate_selector(selector, records[kind])
        host["binding"] = replace(host["binding"], result_schema_ref="urn:rea.slot_result:v1")
        with self.assertRaisesRegex(ExchangeRejected, "route_mismatch"):
            self.exchange.validate(**records, **host)

    def test_paged_evidence_is_bounded_and_bound_to_authorized_receipt(self):
        records, host = self.fixture()
        request, result = records["request"], records["result"]
        request["evidence_page"]["continuation"] = {"receipt_ref": "fixture/receipt.json", "offset": 1}
        result["request_sha256"] = digest(request)
        result["evidence_page"].update(offset=1, items=[pin("evidence-item-2")], next_offset=None)
        self.exchange.validate(**records, **host)

        result["evidence_page"]["items"].append(pin("forged-item"))
        with self.assertRaisesRegex(ExchangeRejected, "evidence_page_mismatch"):
            self.exchange.validate(**records, **host)
        request["evidence_page"]["limit"] = 101
        with self.assertRaisesRegex(ExchangeRejected, "schema_invalid.*/evidence_page/limit"):
            self.exchange.validate(**records, **host)

        records, host = self.fixture()
        host["authority"] = replace(host["authority"], evidence={})
        with self.assertRaisesRegex(ExchangeRejected, "evidence_receipt_unauthorized"):
            self.exchange.validate(**records, **host)

    def test_effect_mapping_requires_declared_effects_and_grants(self):
        for flag in ("EXECUTES_FOREIGN_CODE", "MUTATES_DEVICE", "CARRIES_TARGET_CONTENT"):
            with self.subTest(flag=flag):
                records, host = self.fixture()
                records["provider"]["tool_effects"] = {flag: {"required_effects": ["process.spawn:child"],
                                                              "required_grants": ["grant.exec.external_process"]}}
                host["binding"] = replace(host["binding"], provider_sha256=digest(records["provider"]))
                self.exchange.validate(**records, **host)
                host["binding"] = replace(host["binding"], grants=())
                with self.assertRaisesRegex(ExchangeRejected, "effect_mapping_ungranted"):
                    self.exchange.validate(**records, **host)

    def test_trial_handles_measurement_and_binary_residuals_are_checked(self):
        for field, value in (("capability_trials", {}), ("handles", {}), ("measure_contract_ref", pin("other"))):
            with self.subTest(field=field):
                records, host = self.fixture("binary_lift")
                host["authority"] = replace(host["authority"], **{field: value})
                with self.assertRaisesRegex(ExchangeRejected, "capability_trial|stale_or_unknown|measurement_contract"):
                    self.exchange.validate(**records, **host)
        records, host = self.fixture("binary_lift")
        records["request"]["handles"][-1]["epoch"] -= 1
        records["result"]["request_sha256"] = digest(records["request"])
        with self.assertRaisesRegex(ExchangeRejected, "stale_or_unknown_handle"):
            self.exchange.validate(**records, **host)
        records, host = self.fixture("binary_lift")
        del records["result"]["residuals"]
        with self.assertRaisesRegex(ExchangeRejected, "schema_invalid.*residuals"):
            self.exchange.validate(**records, **host)


class RegressionTests(unittest.TestCase):
    def test_v1_generation_and_all_pin_files_are_byte_identical(self):
        verify_v1_identity(REPO)

    def test_v1_identity_rejects_a_change_in_each_pin_file(self):
        with tempfile.TemporaryDirectory(dir=SURFACE) as directory:
            shadow = Path(directory)
            shutil.copytree(REPO / GENERATION_PATH, shadow / GENERATION_PATH)
            for pin_path in PINS:
                shutil.copyfile(REPO / pin_path, shadow / pin_path)
            protected = (*PINS, GENERATION_PATH / "PINS.json")
            verify_v1_identity(REPO, checkout=shadow)
            for pin_path in protected:
                with self.subTest(pin=pin_path):
                    target = shadow / pin_path
                    original = target.read_bytes()
                    target.write_bytes(original + b"\n")
                    with self.assertRaisesRegex(ExchangeRejected, f"v1_identity: bytes differ from BASE: {pin_path}"):
                        verify_v1_identity(REPO, checkout=shadow)
                    target.write_bytes(original)

    def test_q1_projection_and_all_polarities_match_pinned_receipts(self):
        baseline = verify_q1_parity(REPO)
        self.assertTrue(baseline["passed"])
        oracle_index = decode((COMPONENT / "contracts/oracle/INDEX.json").read_bytes())
        self.assertEqual({(case, polarity) for case, pair in baseline["cases"].items() for polarity in pair},
                         {(row["test_id"], row["case"]) for row in oracle_index["cases"]})
        for case, pair in baseline["cases"].items():
            with self.subTest(case=case):
                self.assertTrue(pair["nominal"]["passed"])
                self.assertEqual(pair["nominal"]["outcome"], "pass")
                self.assertTrue(pair["negative"]["passed"])
                self.assertEqual(pair["negative"]["outcome"], "fail")
