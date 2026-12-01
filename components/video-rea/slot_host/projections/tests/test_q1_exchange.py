# SPDX-License-Identifier: AGPL-3.0-only
"""Independent synthetic cases for REA Q1 and its reproducible receipt."""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import re
from shutil import copy2, copytree
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from contracts.ext import successor as s
from contracts.ext.verify import Catalog, ContractError, decode
from factory.re_factory.exchange_candidate.validate import ExchangeRejected
from slot_host.adapters.rea.adapter_gate import OfflineKit
from slot_host.projections import (
    PublicationError, SlotProjector, availability_for, cli_invoke, control_envelope, generate, json_invoke,
    mcp_invoke, router_invoke, verify_publication,
)
from slot_host.projections.q1_conformance import (
    ConformanceReadbackError, ParityError, legacy_parity, verify_legacy_identity, verify_offline_conformance,
)
from slot_host.projections.q1_fixtures import (
    BASE_FIXTURE, COMPONENT, ROWS, RUST_MANIFEST, _pin, _selectors, fixture, frozen_operations, manifest_for,
)
from slot_host.projections.schema import accepts, digest, jcs_bytes, standalone
from slot_host.projections.tests.schema_check_fixture import Q1Case
from slot_host.runtime import binding, runner
from slot_host.runtime.exchange_fixture import FixtureRejected, validate_fixture
from slot_host.runtime.live_park import authorize_live

RECEIPT = Path(__file__).resolve().parents[1] / "Q1_OFFLINE_CONFORMANCE.json"
PORTABLE_RECEIPT = RECEIPT.with_name("Q1_PORTABLE_OFFLINE_CONFORMANCE.json")
CANONICAL_RECEIPT = RECEIPT.with_name("Q1_CANONICAL_CODEFACTS_OFFLINE_CONFORMANCE.json")
CANONICAL_RECEIPT_SHA256 = "76d9b0845de94713cf3911626687940321c08c5b9bd9914148081b6a4d0e74ae"
STALE_GENERATION = "adde9a173f726d6f95380386ff43c844c2afe7a95988091277f2040a1da2c8e2"


def proof(name, *, generation=s.HISTORICAL_FIXTURE_GENERATION, **options):
    provider, request, result, authority, pages = fixture(name, generation=generation, **options)
    return validate_fixture(provider, request, result, authority=authority, pages=pages)


def control_registry():
    return {uri: schema for uri, schema in OfflineKit._schema_registry().items()
            if uri.startswith("urn:vp.control.")}


def project(name, *, generation=s.HISTORICAL_FIXTURE_GENERATION):
    manifest = manifest_for(name, generation=generation)
    inputs = {"registry": control_registry(), "exchange_generation": generation}
    bundle = generate(manifest, **inputs)
    verify_publication(bundle, manifest, **inputs)
    return manifest, bundle


def spawn_refusal(*, generation=s.HISTORICAL_FIXTURE_GENERATION):
    manifest = manifest_for("lift", generation=generation)
    auth = Mock()
    auth.verify.return_value = True
    retained = Mock()
    with patch("subprocess.Popen", side_effect=AssertionError("fixture qualification spawned a process")) as spawn:
        kit = OfflineKit()
        legacy = legacy_parity(kit)
        results = {}
        for profile in ("offline_fixture", "external_process"):
            bound = SimpleNamespace(operation_id="lift", execution_profile=profile, executable_path="/fixture/uninstalled")
            try:
                runner.run_bound(bound, ["fixture"], live_authority=auth, attempt_store=retained)
            except binding.BindingRejected as error:
                results[profile] = {"reason": error.reason, "detail": error.detail}
            else:
                raise AssertionError(f"runtime accepted {profile}")
            if authorize_live(bound, bound.executable_path, live_authority=auth, operation_id="lift",
                              request_id="fixture-request", attempt_id="fixture-attempt", readiness_only=True):
                raise AssertionError(f"runtime advertised live readiness for {profile}")
        try:
            runner.execute(manifest, "/fixture/uninstalled", ["fixture"], operation_id="lift",
                           host_grants=["grant.exec.external_process"], live_authority=auth, attempt_store=retained)
        except binding.BindingRejected as error:
            results["bind_then_run"] = {"reason": error.reason, "detail": error.detail}
        else:
            raise AssertionError("bind-then-run accepted a successor route")
        spawn.assert_not_called()
        auth.verify.assert_not_called()
        retained.assert_not_called()
    return legacy, {"process_starts": spawn.call_count, "paths": results}


def receipt(*, generation=s.HISTORICAL_FIXTURE_GENERATION):
    verify_legacy_identity()
    legacy, refusal = spawn_refusal(generation=generation)
    exchange = s.FixtureExchange(generation)
    successor_proofs = {}
    for name in ROWS:
        _, bundle = project(name, generation=generation)
        witness = proof(name, generation=generation)
        if witness["manifest_digest"] != bundle["manifest_digest"]:
            raise AssertionError(f"Exchange and publication manifest differ for {name}")
        successor_proofs[name] = {
            **witness, "projection_sha256": digest(bundle),
            "availability": bundle["route_availability"]["ext.q1-fixture." + name],
        }
    return {"schema": "rea.q1.offline_conformance/v1", "scope": "offline_fixture", "status": "PASS",
            "exchange_generation": exchange.generation, "exchange_schema_sha256": dict(exchange.schema_digests),
            "legacy": legacy, "successor": successor_proofs, "spawn_refusal": refusal,
            "installation_status": "not_installed", "live_status": "LIVE_EXECUTION_PARKED",
            "production_generation": "AUSENTE", "live_admission_receipt": "AUSENTE"}


class Q1ExchangeTests(Q1Case):
    def test_operations_and_projections_are_pinned_on_all_faces(self):
        exchange = s.FixtureExchange(s.HISTORICAL_FIXTURE_GENERATION)
        for name, (role, _, _) in ROWS.items():
            with self.subTest(name=name):
                manifest, bundle = project(name)
                case = proof(name)
                route = "ext.q1-fixture." + name
                row = next(row for row in bundle["router_rows"] if row["id"] == route)
                request, result = _selectors(role, name)
                self.assertEqual((case["request_selector"], case["result_selector"]), (request, result))
                self.assertEqual(bundle["exchange_generation"], s.HISTORICAL_FIXTURE_GENERATION)
                self.assertEqual(bundle["manifest_digest"], case["manifest_digest"])
                self.assertEqual(bundle["json_contracts"][route]["request_selector"], request)
                self.assertEqual(bundle["json_contracts"][route]["result_selector"], result)
                self.assertEqual(row["json_contract_ref"], bundle["json_contracts"][route])
                self.assertEqual(row["cli_argv_shape"], bundle["cli_shapes"][route])
                self.assertNotIn(row["mcp_name"], bundle["mcp_tools"])
                self.assertEqual(row["availability"], "not_installed")
                self.assertTrue(bundle["resolved_params"][name].endswith("/then/properties/params"))
                self.assertEqual(exchange.compatibility()[role]["v2"][name]["request"], request)
                self.assertEqual(manifest["status"], "not_installed")
        compat = exchange.compatibility()
        self.assertEqual(compat["replay"]["operations"], ["record", "replay"])
        self.assertEqual(compat["verify"]["operations"], ["compare"])
        self.assertEqual({entry["compatibility"] for entry in compat.values()}, {"explicit_new_binding_and_pins"})
        for name in ("load", "opt", "model"):
            self.assertEqual(proof(name, include_optional=False)["operation_id"], name)

    def test_fixture_and_joint_live_paths_refuse_before_launch_or_retention(self):
        legacy, evidence = spawn_refusal()
        paths = evidence["paths"]
        self.assertEqual(evidence["process_starts"], 0)
        self.assertEqual(paths["offline_fixture"]["reason"], "profile_not_admitted")
        self.assertIn("offline_fixture does not start processes", paths["offline_fixture"]["detail"])
        for name in ("external_process", "bind_then_run"):
            self.assertEqual(paths[name]["reason"], "availability_parked")
            self.assertIn("LIVE_EXECUTION_PARKED", paths[name]["detail"])
        self.assertEqual(legacy["polarities"]["admit-and-project"]["negative"]["code"],
                         "ORACLE_LIVE_PROFILE_NOT_ADMITTED")

    def test_projection_refuses_stale_generation_and_selector_substitution(self):
        manifest, bundle = project("lift")
        for generation in (s.GEN, STALE_GENERATION, None):
            with self.subTest(generation=generation), self.assertRaises(PublicationError):
                verify_publication(bundle, manifest, registry={}, exchange_generation=generation)
        for suffix in ("", "&operation=decode", "&operation=unknown"):
            mixed = deepcopy(manifest)
            mixed["operations"][-1]["input_ref"] = "urn:rea.slot_request:v2#slot=binary_lift" + suffix
            with self.subTest(suffix=suffix), self.assertRaisesRegex(PublicationError, "Exchange selectors disagree"):
                generate(mixed, registry={}, exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)
        for digest_field in ("request_digest", "result_digest"):
            mixed = deepcopy(manifest)
            mixed["contract_refs"][-1][digest_field] = _pin(b"other-generation")
            with self.assertRaisesRegex(PublicationError, "Joint exchange pins disagree"):
                verify_publication(bundle, mixed, registry={}, exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)
        mixed = deepcopy(manifest)
        mixed["contract_refs"][-1]["result_schema_ref"] = "urn:rea.slot_result:v1"
        mixed["operations"][-1]["output_ref"] = "urn:rea.slot_result:v1#slot=binary_lift"
        with self.assertRaises(PublicationError):
            generate(mixed, registry={}, exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)
        mixed = deepcopy(manifest)
        mixed["provider_ref"]["schema"] = "rea.provider/v1"
        with self.assertRaises(PublicationError):
            generate(mixed, registry={}, exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)
        original = decode((BASE_FIXTURE.parent.parent / "schemas/rea.slot_request_v2.schema.json").read_bytes())
        with self.assertRaisesRegex(PublicationError, "substituted resource"):
            generate(manifest, registry={s.REQUEST: original}, exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)

    def test_projection_cannot_stamp_gen_manifest_with_fixture_generation(self):
        manifest = decode(RUST_MANIFEST.read_bytes())
        registry = OfflineKit._schema_registry()
        legacy = generate(manifest, registry=registry, exchange_generation=None)
        verify_publication(legacy, manifest, registry=registry, exchange_generation=None)
        self.assertNotIn("exchange_generation", legacy)
        with self.assertRaises(PublicationError):
            generate(manifest, registry=control_registry(), exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)

    def test_projection_refuses_mixed_refs_with_or_without_fixture_generation(self):
        # These unscoped operations have pending pins and matching role selectors.
        # The schema generations themselves must be checked before publication.
        controls = control_registry()
        for generation, registry in ((s.HISTORICAL_FIXTURE_GENERATION, controls),
                                     (None, s.FixtureExchange(s.HISTORICAL_FIXTURE_GENERATION).registry(controls))):
            for successor_refs in ({"provider"}, {"request"}, {"result"}, {"provider", "request"},
                                   {"provider", "result"}, {"request", "result"}):
                manifest = decode(RUST_MANIFEST.read_bytes())
                if "provider" in successor_refs:
                    manifest["provider_ref"]["schema"] = s.PROVIDER_RECORD
                for kind, ref, selector in (("request", s.REQUEST, "input_ref"),
                                            ("result", s.RESULT, "output_ref")):
                    if kind in successor_refs:
                        for contract in manifest["contract_refs"]:
                            contract[f"{kind}_schema_ref"] = ref
                        for op in manifest["operations"]:
                            op[selector] = f"{ref}#slot={op['role']}"
                with self.subTest(generation=generation, refs=successor_refs), self.assertRaises(PublicationError):
                    generate(manifest, registry=registry, exchange_generation=generation)

    def test_projection_refuses_unregistered_verb_on_fixture_generation(self):
        manifest = manifest_for("lift", generation=s.HISTORICAL_FIXTURE_GENERATION)
        ordinary = deepcopy(next(op for op in manifest["operations"] if op["id"] == "record"))
        ordinary["id"] = "unregistered"
        manifest["operations"].append(ordinary)
        manifest["discovery"]["operation_descriptions"]["unregistered"] = "Unregistered fixture operation."
        with self.assertRaises(PublicationError):
            generate(manifest, registry=control_registry(), exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)

    def test_projection_requires_joint_operation_for_fixture_generation(self):
        manifest = manifest_for("lift", generation=s.HISTORICAL_FIXTURE_GENERATION)
        manifest["operations"] = [op for op in manifest["operations"] if op["id"] != "lift"]
        manifest["contract_refs"] = [row for row in manifest["contract_refs"] if row["role"] != "binary_lift"]
        del manifest["discovery"]["operation_descriptions"]["lift"]
        with self.assertRaises(PublicationError):
            generate(manifest, registry=control_registry(), exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)

    def test_joint_faces_refuse_without_dispatching(self):
        manifest, bundle = project("lift")
        route = "ext.q1-fixture.lift"
        row = next(row for row in bundle["router_rows"] if row["id"] == route)
        args = {"request_id": "q1-refusal-0001", "params": {"seed": 17}}
        dispatch = Mock()
        host = {"registry": control_registry(), "policy": {}}
        context = {"caller": "operator", "agent_instance": "fixture"}
        projector = SlotProjector(manifest, bundle, **host, dispatch=dispatch, context=context,
                                  exchange_generation=s.HISTORICAL_FIXTURE_GENERATION)
        envelope = control_envelope(manifest, route, args, context=context)
        command = bundle["cli_shapes"][route]
        for call in (
            lambda: router_invoke(manifest, bundle, route, args, **host),
            lambda: mcp_invoke(manifest, bundle, row["mcp_name"], args, **host),
            lambda: cli_invoke(manifest, bundle, command, args_document=args, **host),
            lambda: json_invoke(manifest, bundle, envelope, **host),
        ):
            with self.assertRaisesRegex(PublicationError, "Route .* is not_installed"):
                call()
        self.assertEqual(projector.call_tool(row["mcp_name"], args)["structuredContent"]["code"],
                         "AVAILABILITY_NOT_INSTALLED")
        dispatch.assert_not_called()

    def test_joint_projection_cannot_advertise_live_availability(self):
        manifest = manifest_for("lift", generation=s.HISTORICAL_FIXTURE_GENERATION)
        manifest["status"] = "registered"
        manifest["evidence"]["shared_schema_ref"] = "evidence-store:EVIDENCE_RECEIPT_SCHEMA@v0.3"
        measured = {**manifest["provider_ref"], **manifest["capabilities"]["adapter_identity"],
                    "installations": ["fixture-installation"], "selected_ref": "fixture-installation",
                    "probes": {row["id"]: "passed" for row in manifest["capabilities"]["prerequisite_probes"]}}
        policy = {"licence": "allowed", "perception_ceiling": "none", "evidence_schema_bound": True,
                  "conformance_receipts": {"lift": "fixture-conformance-ref"}}
        self.assertEqual(availability_for(manifest, binding=measured, policy=policy), "admitted")
        self.assertEqual(availability_for(manifest, "lift", binding=measured, policy=policy), "parked")
        bundle = generate(manifest, registry={}, binding=measured, policy=policy,
                          exchange_generation=s.HISTORICAL_FIXTURE_GENERATION,
                          admissions={(digest(manifest), "lift", "fixture-installation", digest(policy))})
        self.assertEqual(bundle["route_availability"]["ext.q1-fixture.lift"], "parked")
        self.assertEqual(bundle["route_availability"]["ext.q1-fixture.record"], "parked")
        retained = Mock()
        with patch("subprocess.Popen", side_effect=AssertionError("fixture pin reached spawn")) as spawn:
            with self.assertRaisesRegex(binding.BindingRejected, "LIVE_EXECUTION_PARKED"):
                runner.execute(manifest, "/fixture/uninstalled", ["fixture"], operation_id="record",
                               host_grants=["grant.exec.external_process"], attempt_store=retained)
            spawn.assert_not_called()
        retained.assert_not_called()

    def test_legacy_parity_rejects_one_divergent_polarity_and_projection(self):
        kit = OfflineKit()
        replayed = kit.gate()
        changed = deepcopy(replayed)
        changed["cases"]["admit-and-project"]["negative"]["passed"] = False
        with patch.object(kit, "gate", return_value=changed), self.assertRaisesRegex(ParityError, "diverging polarity"):
            legacy_parity(kit)
        row = next(row for row in kit.bundle["router_rows"] if row["id"] == "ext.rea.record")
        row["json_contract_ref"]["request_selector"] = "urn:rea.slot_request:v1#slot=verify"
        with patch.object(kit, "gate", return_value=replayed), self.assertRaisesRegex(ParityError, "projection digest differs"):
            legacy_parity(kit)

    def test_extension_pin_bytes_and_legacy_output_cardinality(self):
        catalog = Catalog(COMPONENT, s.GEN)
        raw = decode((catalog.generation / "fixtures.json").read_bytes())["exchange"]
        actual = s.FixtureExchange(s.HISTORICAL_FIXTURE_GENERATION)
        self.assertEqual(actual.registry()["urn:rea.slot_result:v1"], catalog.registry.contents("urn:rea.slot_result:v1"))
        catalog.validate("rea.slot_result/v1", raw["result"])
        raw["result"]["outputs"].append(dict(raw["result"]["outputs"][0], path="fixture/extra.json"))
        with self.assertRaises(ContractError):
            catalog.validate("rea.slot_result/v1", raw["result"])
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            pins = root / "contracts/ext/Q1_EXCHANGE_PINS.json"
            pins.parent.mkdir(parents=True)
            pins.write_bytes((COMPONENT / "contracts/ext/Q1_EXCHANGE_PINS.json").read_bytes() + b"\n")
            with self.assertRaisesRegex(s.SelectionError, "digest mismatch"):
                s.FixtureExchange(s.HISTORICAL_FIXTURE_GENERATION, component=root)

    def test_legacy_byte_gate_rejects_each_altered_pin(self):
        paths = ["contracts/PINS.json", "contracts/ext/PINS.json",
                 f"contracts/ext/generations/{s.GEN}/PINS.json"]
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            fixture_component = root / "components/video-rea"
            generation = f"contracts/ext/generations/{s.GEN}"
            copytree(COMPONENT / generation, fixture_component / generation)
            for path in paths[:-1]:
                copy2(COMPONENT / path, fixture_component / path)
            verify_legacy_identity(checkout=root)
            for path in paths:
                file = fixture_component / path
                original = file.read_bytes()
                file.write_bytes(original + b"\n")
                with self.subTest(path=path), self.assertRaisesRegex(ExchangeRejected, "bytes differ from BASE"):
                    verify_legacy_identity(checkout=root)
                file.write_bytes(original)

    def test_exchange_rejects_stale_binding_job_handle_and_measurement(self):
        for case, diagnostic in (
            ("stale-generation", "STALE_EXCHANGE_GENERATION"),
            ("wrong-adapter", "FIXTURE_BINDING_MISMATCH"),
            ("unsealed-job", "UNSEALED_JOB"),
            ("private-origin", "LIVE_EXECUTION_PARKED"),
            ("wrong-epoch", "FIXTURE_HANDLE_MISMATCH"),
            ("wrong-cell", "FIXTURE_CAPABILITY_MISMATCH"),
            ("wrong-measure", "MEASUREMENT_CONTRACT_MISMATCH"),
            ("missing-effect", "FIXTURE_EFFECT_MISMATCH"),
            ("wrong-image", "FIXTURE_IMAGE_MISMATCH"),
            ("wrong-seed", "SEED_MISMATCH"),
            ("time-overrun", "FIXTURE_BUDGET_EXCEEDED"),
            ("wrong-request-hash", "REQUEST_DIGEST_MISMATCH"),
        ):
            with self.subTest(case=case):
                provider, request, result, authority, pages = fixture(
                    "lift", origin="private" if case == "private-origin" else "fixture",
                    generation=s.HISTORICAL_FIXTURE_GENERATION,
                )
                if case == "stale-generation":
                    authority = replace(authority, generation=STALE_GENERATION)
                if case == "wrong-adapter":
                    result["binding"]["adapter_sha256"] = _pin(b"wrong adapter")
                if case == "unsealed-job":
                    authority = replace(authority, job_sha256=_pin(b"untrusted job"))
                if case == "wrong-epoch":
                    request["handles"][-1]["epoch"] += 1
                if case == "wrong-cell":
                    request["capability_cell"] = dict(request["capability_cell"], isa="other")
                if case == "wrong-measure":
                    result["measurement"]["measure_contract_ref"] = _pin(b"unadmitted measurement")
                if case == "missing-effect":
                    provider["tool_effects"].pop("CARRIES_TARGET_CONTENT")
                    authority = replace(authority, provider_sha256=digest(provider))
                if case == "wrong-image":
                    provider["runtime"]["container"] = "q1-fixture:latest"
                    authority = replace(authority, provider_sha256=digest(provider))
                if case == "wrong-seed":
                    request["params"]["seed"] += 1
                if case == "time-overrun":
                    request["context"]["timeout_s"] += 1
                result["request_sha256"] = _pin(b"wrong request") if case == "wrong-request-hash" else digest(request)
                with self.assertRaisesRegex(FixtureRejected, diagnostic):
                    validate_fixture(provider, request, result, authority=authority, pages=pages)

    def test_exchange_rejects_cardinality_custody_and_missing_pages(self):
        for case, diagnostic in (
            ("duplicate-typed-row", "violates its pinned schema"),
            ("missing-output", "violates its pinned schema"),
            ("legacy-game-evidence", "violates its pinned schema"),
            ("missing-page", "FIXTURE_PAGE_MISMATCH"),
            ("reordered-pages", "FIXTURE_PAGE_MISMATCH"),
            ("surplus-page", "FIXTURE_PAGE_MISMATCH"),
            ("dropped-residual", "FIXTURE_RESIDUAL_MISMATCH"),
            ("missing-chunk", "FIXTURE_READBACK_MISMATCH"),
            ("private-receipt", "FIXTURE_RECEIPT_SCOPE_MISMATCH"),
            ("missing-claim", "FIXTURE_CLAIM_INVENTORY_MISMATCH"),
        ):
            with self.subTest(case=case):
                provider, request, result, authority, pages = fixture(
                    "emit" if case == "missing-claim" else "lift", generation=s.HISTORICAL_FIXTURE_GENERATION,
                )
                if case == "duplicate-typed-row":
                    result["outputs"].append(dict(result["outputs"][0], path="fixture/duplicate.json"))
                if case in ("missing-output", "missing-claim"):
                    result["outputs"].pop()
                if case == "legacy-game-evidence":
                    result["outputs"][0].update(role="game_evidence", record_schema="rea.game.evidence/v1")
                if case == "missing-page":
                    pages.pop()
                if case == "reordered-pages":
                    pages.reverse()
                if case == "surplus-page":
                    pages.append(deepcopy(pages[-1]))
                if case == "dropped-residual":
                    result["residuals"] = []
                if case == "missing-chunk":
                    authority.archive.pop("fixture/chunk-0-1.bin")
                if case == "private-receipt":
                    result["receipts"][0]["schema"] = "re.lift.receipt/v1"
                with self.assertRaisesRegex(FixtureRejected, diagnostic):
                    validate_fixture(provider, request, result, authority=authority, pages=pages)

    def test_decode_fixture_page_limit_preserves_proof_and_page_checks(self):
        provider, request, result, authority, pages = fixture("decode")
        original_authority = deepcopy(authority)
        request["evidence_page"]["limit"] = decode(b"1")
        integer_proof = validate_fixture(provider, request, result, authority=authority, pages=pages)
        self.assertEqual(integer_proof["request_sha256"],
                         "e6a29b253cb2b1f1a9c0210d3d46bd183663bb8c64aff8cbffc3524d1def6970")
        self.assertEqual(integer_proof["execution_profile"], "offline_fixture")
        self.assertEqual(integer_proof["live_status"], "LIVE_EXECUTION_PARKED")

        request["evidence_page"]["limit"] = decode(b"1.0")
        with self.subTest(limit="1.0"):
            decimal_proof = validate_fixture(provider, request, result, authority=authority, pages=pages)
            self.assertEqual(jcs_bytes(decimal_proof), jcs_bytes(integer_proof))
            self.assertEqual(authority, original_authority)

        first_page, *follow_up = reversed([result["evidence_page"], *pages])
        for case, page_result, page_follow_up in (
            ("missing-page", result, pages[:-1]),
            ("reordered-pages", dict(result, evidence_page=first_page), follow_up),
        ):
            with self.subTest(case=case), self.assertRaisesRegex(FixtureRejected, "^FIXTURE_PAGE_MISMATCH$"):
                validate_fixture(provider, request, page_result, authority=authority, pages=page_follow_up)

        request["evidence_page"]["limit"] = decode(b"1.5")
        fractional_result = dict(result, request_sha256=digest(request))
        with self.assertRaisesRegex(FixtureRejected, rf"^{re.escape(s.REQUEST)} violates its pinned schema\.$"):
            validate_fixture(provider, request, fractional_result, authority=authority, pages=pages)

    def test_status_pairs_and_bounded_diagnostics(self):
        for status, rc in (("ERROR", 2), ("INCOMPLETE", 3), ("STALE", 4), ("FAIL", 5), ("BUDGET_EXCEEDED", 6)):
            provider, request, result, authority, _ = fixture("decode", generation=s.HISTORICAL_FIXTURE_GENERATION)
            result.update(status=status, rc=rc, outputs=[], receipts=[])
            del result["evidence_page"]
            with self.subTest(status=status):
                validate_fixture(provider, request, result, authority=authority)
                result["rc"] = 0
                with self.assertRaisesRegex(FixtureRejected, "violates its pinned schema"):
                    validate_fixture(provider, request, result, authority=authority)

    def test_receipt_reopens_byte_for_byte(self):
        document = receipt(generation=s.HISTORICAL_FIXTURE_GENERATION)
        self.assertEqual(jcs_bytes(document) + b"\n", RECEIPT.read_bytes())


class Q1ConformanceReadbackTests(Q1Case):
    EXPECTED_SHA256 = "cb2836dce20249033eae4ad1cc3df2952397499e1ef2ff504fe3c3144209e9f8"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.raw = RECEIPT.read_bytes()
        cls.operations = frozen_operations(generation=s.HISTORICAL_FIXTURE_GENERATION)
        _, cls.witness = spawn_refusal(generation=s.HISTORICAL_FIXTURE_GENERATION)

    def verify(self, raw, expected_sha256, **overrides):
        inputs = {
            "exchange_generation": s.HISTORICAL_FIXTURE_GENERATION,
            "operations": self.operations,
            "spawn_witness": self.witness,
        }
        return verify_offline_conformance(raw, expected_sha256, **{**inputs, **overrides})

    def assert_rejects_rehashed(self, altered, diagnostic, **inputs):
        altered_raw = jcs_bytes(altered) + b"\n"
        self.assertNotEqual(altered_raw, self.raw)
        with self.assertRaisesRegex(ConformanceReadbackError, diagnostic):
            self.verify(altered_raw, sha256(altered_raw).hexdigest(), **inputs)

    def test_accepts_published_receipt_with_independent_witness(self):
        with patch("subprocess.Popen", side_effect=AssertionError("readback spawned a process")) as spawn:
            verified = self.verify(self.raw, self.EXPECTED_SHA256)
        spawn.assert_not_called()
        self.assertEqual(verified, decode(self.raw))
        self.assertEqual(verified["installation_status"], "not_installed")
        self.assertEqual(verified["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(verified["live_admission_receipt"], "AUSENTE")

    def test_rejects_mismatched_expected_digest(self):
        with self.assertRaisesRegex(ConformanceReadbackError, "Q1_READBACK_DIGEST"):
            self.verify(self.raw, "0" * 64)

    def test_rejects_rehashed_operation_transplant(self):
        altered = decode(self.raw)
        altered["successor"]["lift"] = dict(altered["successor"]["decode"], operation_id="lift")
        self.assert_rejects_rehashed(altered, "Q1_READBACK_OPERATION: lift")

    def test_rejects_rehashed_projection_or_availability(self):
        for field, value in (("projection_sha256", "0" * 64), ("availability", "admitted")):
            with self.subTest(field=field):
                altered = decode(self.raw)
                altered["successor"]["load"][field] = value
                self.assert_rejects_rehashed(altered, "Q1_READBACK_OPERATION: load")

    def test_rejects_rehashed_omitted_negative_polarity(self):
        altered = decode(self.raw)
        del altered["legacy"]["polarities"]["admit-and-project"]["negative"]
        self.assert_rejects_rehashed(altered, "Q1_READBACK_LEGACY")

    def test_rejects_rehashed_extra_legacy_row(self):
        altered = decode(self.raw)
        polarities = altered["legacy"]["polarities"]
        polarities["extra-case"] = polarities["admit-and-project"]
        self.assert_rejects_rehashed(altered, "Q1_READBACK_LEGACY")

    def test_rejects_rehashed_claim_contradicted_by_witness(self):
        altered = decode(self.raw)
        altered["spawn_refusal"]["paths"]["offline_fixture"]["reason"] = "availability_parked"
        self.assert_rejects_rehashed(altered, "Q1_READBACK_SPAWN: receipt contradicts")

    def test_rejects_missing_witness_or_witness_with_process_start(self):
        for witness in (None, {}, dict(self.witness, process_starts=1), dict(self.witness, process_starts=False)):
            with self.subTest(witness=witness):
                with self.assertRaisesRegex(ConformanceReadbackError, "Q1_READBACK_SPAWN"):
                    self.verify(self.raw, self.EXPECTED_SHA256, spawn_witness=witness)

    def test_rejects_rehashed_stale_generation_or_schema_pin(self):
        for field, value in (("exchange_generation", s.GEN), ("exchange_schema_sha256", {})):
            with self.subTest(field=field):
                altered = decode(self.raw)
                altered[field] = value
                self.assert_rejects_rehashed(altered, "Q1_READBACK_CONTRACT")
        with self.assertRaisesRegex(ConformanceReadbackError, "STALE_EXCHANGE_GENERATION"):
            self.verify(self.raw, self.EXPECTED_SHA256, exchange_generation=s.GEN)

    def test_rejects_rehashed_live_admission_claim(self):
        for field, value in (("installation_status", "admitted"), ("live_status", "PASS"),
                             ("live_admission_receipt", "asserted-live-receipt")):
            with self.subTest(field=field):
                altered = decode(self.raw)
                altered[field] = value
                self.assert_rejects_rehashed(altered, "Q1_READBACK_CONTRACT")


class PortableFixtureExchangeTests(Q1Case):
    def assert_pattern_agrees(self, pattern, values, expected):
        for flags in (0, re.ASCII):
            self.assertEqual([re.search(pattern, value, flags) is not None for value in values], expected)
        engine = subprocess.run(
            ["node", "-e", "const [pattern, ...values] = process.argv.slice(1); "
             "const regexes = [new RegExp(pattern), new RegExp(pattern, 'u')]; "
             "process.stdout.write(JSON.stringify(regexes.map(regex => values.map(value => regex.test(value)))));",
              pattern, *values], check=True, capture_output=True, timeout=10,
        )
        self.assertEqual(decode(engine.stdout), [expected, expected])

    def attachment_patterns(self, schema, field):
        if isinstance(schema, dict):
            properties = schema.get("properties", {})
            if {"role", "record_schema", "sha256", "path", "media_type"} <= properties.keys():
                yield properties[field]["pattern"]
            for value in schema.values():
                yield from self.attachment_patterns(value, field)
        elif isinstance(schema, list):
            for value in schema:
                yield from self.attachment_patterns(value, field)

    def test_pinned_portable_attachment_paths_agree_in_python_and_ecmascript(self):
        path = "fixture/job.json"
        paths = (path, *(path + end for end in ("\n", "\r", "\r\n", "\u2028", "\u2029")),
                 "fixture/sub/job.json", "other/job.json")
        self.assert_pinned_patterns("path", paths, [True] + [False] * (len(paths) - 1))

    def test_pinned_portable_attachment_digests_agree_in_python_and_ecmascript(self):
        generation = s.PORTABLE_FIXTURE_GENERATION
        exchange = s.FixtureExchange(generation)
        registry = exchange.registry()
        _, request, result, _, _ = fixture("load", generation=generation)
        valid = "a0" * 32
        hashes = (valid, *(valid + end for end in ("\n", "\r", "\r\n", "\u2028", "\u2029")),
                  valid[:-1], valid + "a", valid.upper(), "x" + valid[1:])
        expected = [True] + [False] * (len(hashes) - 1)
        for ref, document, field in ((s.REQUEST, request, "inputs"), (s.RESULT, result, "outputs")):
            with self.subTest(ref=ref):
                schema = standalone(registry[ref], registry)
                self.assertTrue(accepts(document, schema))
                for value, accepted in zip(hashes, expected):
                    with self.subTest(value=value):
                        altered = deepcopy(document)
                        altered[field][0]["sha256"] = value
                        self.assertEqual(accepts(altered, schema), accepted)
        self.assert_pinned_patterns("sha256", hashes, expected)

    def assert_pinned_patterns(self, field, values, expected):
        for generation in (s.PORTABLE_FIXTURE_GENERATION, s.FIXTURE_GENERATION):
            registry = s.FixtureExchange(generation).registry()
            for ref, rules_per_operation in ((s.REQUEST, 1), (s.RESULT, 2)):
                with self.subTest(generation=generation, ref=ref):
                    patterns = list(self.attachment_patterns(registry[ref], field))
                    self.assertEqual(len(patterns), rules_per_operation * len(ROWS))
                    pattern, = set(patterns)
                    self.assert_pattern_agrees(pattern, values, expected)

    def test_published_portable_receipt_reopens_and_legacy_digests_hold(self):
        generation = s.PUBLISHED_PORTABLE_FIXTURE_GENERATION
        raw = PORTABLE_RECEIPT.read_bytes()
        document = receipt(generation=generation)
        self.assertEqual(raw, jcs_bytes(document) + b"\n")
        _, witness = spawn_refusal(generation=generation)
        verified = verify_offline_conformance(
            raw, "f0a038049e5bee450f7b1cd75fb4d0f6ac73a49d3b9d635ff9c3226cd2cad7cb",
            exchange_generation=generation, operations=frozen_operations(generation=generation), spawn_witness=witness,
        )
        self.assertEqual(verified["legacy"], decode(RECEIPT.read_bytes())["legacy"])
        self.assertEqual(verified["live_status"], "LIVE_EXECUTION_PARKED")

    def test_portable_pin_and_historical_manifest_cannot_be_mixed_or_used_live(self):
        historical_generation = s.HISTORICAL_FIXTURE_GENERATION
        portable_generation = s.PORTABLE_FIXTURE_GENERATION
        published_generation = s.PUBLISHED_PORTABLE_FIXTURE_GENERATION
        legacy = manifest_for("model", generation=historical_generation)
        portable = manifest_for("model", generation=portable_generation)
        published = manifest_for("model", generation=published_generation)
        for manifest, selected in ((legacy, portable_generation), (portable, historical_generation),
                                   (published, portable_generation), (portable, published_generation)):
            with self.subTest(selected=selected), self.assertRaises(PublicationError):
                generate(manifest, registry=control_registry(), exchange_generation=selected)
        for generation in (historical_generation, published_generation, portable_generation):
            with self.subTest(generation=generation):
                exchange = s.FixtureExchange(generation)
                pins = exchange.schema_digests
                self.assertTrue(s.fixture_exchange_pins(pins[s.REQUEST], None))
                self.assertTrue(s.fixture_exchange_pins(None, pins[s.RESULT]))
                with self.assertRaisesRegex(s.SelectionError, "LIVE_EXECUTION_PARKED"):
                    exchange.select("binary_model", "model", s.PROFILE, verified_origin="private")


class CanonicalCodefactsFixtureTests(Q1Case):
    def test_default_model_and_emit_carry_the_same_admitted_profile_s_bytes(self):
        operations = frozen_operations()
        self.assertEqual(s.FIXTURE_GENERATION, s.CANONICAL_CODEFACTS_FIXTURE_GENERATION)
        fact_bodies = []
        for name, rows in (("model", operations["model"].result["outputs"]),
                           ("emit", operations["emit"].request["inputs"])):
            with self.subTest(operation=name):
                operation = operations[name]
                row = next(row for row in rows if row["record_schema"] == "re.codefacts/v1")
                body = operation.authority.archive[row["path"]]
                self.assertEqual(row["sha256"],
                                 "88d719c4c8c51185618ead5cca7bd0bf95113b9f6d5d2978a23b15ec3f0e3815")
                self.assertEqual(sha256(body).hexdigest(), row["sha256"])
                self.assertEqual(operation.authority.generation, s.FIXTURE_GENERATION)
                case = validate_fixture(operation.provider, operation.request, operation.result,
                                        authority=operation.authority, pages=operation.pages)
                self.assertEqual(case["request_sha256"], digest(operation.request))
                self.assertEqual(case["result_sha256"], digest(operation.result))
                fact_bodies.append(body)
        self.assertEqual(fact_bodies[0], fact_bodies[1])

    def test_default_receipt_reproduces_and_reopens_with_independent_inputs(self):
        raw = CANONICAL_RECEIPT.read_bytes()
        self.assertEqual(raw, jcs_bytes(receipt(generation=s.FIXTURE_GENERATION)) + b"\n")
        _, witness = spawn_refusal(generation=s.FIXTURE_GENERATION)
        self.assertEqual(witness["process_starts"], 0)
        inputs = {"exchange_generation": s.FIXTURE_GENERATION,
                  "operations": frozen_operations(), "spawn_witness": witness}
        verified = verify_offline_conformance(raw, CANONICAL_RECEIPT_SHA256, **inputs)
        self.assertEqual(verified["legacy"], decode(RECEIPT.read_bytes())["legacy"])
        self.assertEqual(verified["installation_status"], "not_installed")
        self.assertEqual(verified["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(verified["live_admission_receipt"], "AUSENTE")

        with self.assertRaisesRegex(ConformanceReadbackError, "Q1_READBACK_CONTRACT"):
            verify_offline_conformance(RECEIPT.read_bytes(), Q1ConformanceReadbackTests.EXPECTED_SHA256, **inputs)
        for field, replacement, diagnostic in (
            ("exchange_schema_sha256", {**verified["exchange_schema_sha256"], s.REQUEST: "0" * 64},
             "Q1_READBACK_CONTRACT"),
            ("successor", {**verified["successor"], "load": {**verified["successor"]["load"],
                           "request_selector": "urn:rea.slot_request:v1#slot=binary_ingest"}},
             "Q1_READBACK_OPERATION: load"),
        ):
            with self.subTest(field=field):
                changed = jcs_bytes({**verified, field: replacement}) + b"\n"
                with self.assertRaisesRegex(ConformanceReadbackError, diagnostic):
                    verify_offline_conformance(changed, sha256(changed).hexdigest(), **inputs)

    def test_same_schema_older_model_and_emit_bodies_cannot_be_rebound(self):
        for name in ("model", "emit"):
            with self.subTest(operation=name):
                provider, request, result, authority, pages = fixture(name, generation=s.PORTABLE_FIXTURE_GENERATION)
                predecessors = tuple(row["sha256"] for row in request["inputs"]
                                     if row["role"] not in ("lift_job", "codefacts"))
                authority = replace(authority, generation=s.FIXTURE_GENERATION, predecessor_sha256s=predecessors)
                with self.assertRaisesRegex(FixtureRejected, "^codefacts_fields$"):
                    validate_fixture(provider, request, result, authority=authority, pages=pages)

    def test_default_generation_refuses_changed_pin_file(self):
        relative = Path("contracts/ext/Q1_EXCHANGE_CANONICAL_CODEFACTS_PINS.json")
        with TemporaryDirectory() as scratch:
            component = Path(scratch)
            substitute = component / relative
            substitute.parent.mkdir(parents=True)
            substitute.write_bytes((COMPONENT / relative).read_bytes() + b"\n")
            with self.assertRaisesRegex(s.SelectionError, "STALE_EXCHANGE_GENERATION: digest mismatch"):
                s.FixtureExchange(s.FIXTURE_GENERATION, component=component)


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--portable", dest="generation", action="store_const",
                       const=s.PUBLISHED_PORTABLE_FIXTURE_GENERATION, help="Reproduce the published portable receipt.")
    modes.add_argument("--canonical-codefacts", dest="generation", action="store_const",
                       const=s.CANONICAL_CODEFACTS_FIXTURE_GENERATION, help="Reproduce the canonical-codefacts receipt.")
    parser.set_defaults(generation=s.HISTORICAL_FIXTURE_GENERATION)
    sys.stdout.buffer.write(jcs_bytes(receipt(generation=parser.parse_args().generation)) + b"\n")
