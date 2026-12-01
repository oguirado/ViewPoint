# SPDX-License-Identifier: AGPL-3.0-only
"""Synthetic Series and MetaStream controls for the frozen Q1 exchange."""

from hashlib import sha256

from contracts.ext import successor
from contracts.ext.verify import decode
from slot_host.projections import PublicationError
from slot_host.projections.project import _validate_against_public
from slot_host.projections.q1_conformance import ConformanceReadbackError, verify_offline_conformance
from slot_host.projections.q1_fixtures import ROWS, fixture, frozen_operations
from slot_host.projections.schema import digest, jcs_bytes, standalone
from slot_host.projections.tests import test_q1_exchange as q1
from slot_host.projections.tests.schema_check_fixture import Q1Case
from slot_host.runtime.exchange_fixture import FixtureRejected, validate_fixture


META_TYPES = ("Series", "MetaStream")


class Q1SeriesGuardTests(Q1Case):
    generation = successor.HISTORICAL_FIXTURE_GENERATION
    receipt_path = q1.RECEIPT
    receipt_pin = q1.Q1ConformanceReadbackTests.EXPECTED_SHA256

    def test_public_wrapper_rejects_dict_meta_at_both_levels(self):
        exchange = successor.FixtureExchange(self.generation)
        registry = exchange.registry(q1.control_registry())
        for operation in ROWS:
            manifest, publication = q1.project(operation, generation=self.generation)
            route = f"ext.q1-fixture.{operation}"
            row = next(row for row in publication["router_rows"] if row["id"] == route)
            schema = standalone(publication["schemas"][row["input_schema_ref"]], registry)
            nominal = {
                "request_id": "q1-series-0001",
                "params": {"seed": 17},
                "determinism_mode": manifest["record_replay"]["determinism_modes"][0],
            }
            _validate_against_public(nominal, schema)
            for meta_type in META_TYPES:
                meta = {"version": "v2", "type": meta_type}
                for location, arguments in (
                    ("wrapper", dict(nominal, dict_meta=meta)),
                    ("params", dict(nominal, params=dict(nominal["params"], dict_meta=meta))),
                ):
                    with self.subTest(operation=operation, type=meta_type, location=location):
                        with self.assertRaisesRegex(PublicationError, "Arguments violates its pinned schema"):
                            _validate_against_public(arguments, schema)

    def test_pinned_exchange_rejects_dict_meta_and_record_schema_substitution(self):
        for operation in ROWS:
            provider, request, result, authority, pages = fixture(operation, generation=self.generation)
            proof = validate_fixture(provider, request, result, authority=authority, pages=pages)
            self.assertEqual(proof["operation_id"], operation)
            for location, envelope, key, selector in (
                ("input", request, "inputs", successor.REQUEST),
                ("output", result, "outputs", successor.RESULT),
            ):
                for meta_type in META_TYPES:
                    for field, value, rehash in (
                        ("dict_meta", {"version": "v2", "type": meta_type}, True),
                        ("record_schema", meta_type, False),
                        ("record_schema", meta_type, True),
                    ):
                        with self.subTest(operation=operation, row=location, type=meta_type,
                                          field=field, rehash=rehash):
                            first, *rest = envelope[key]
                            mutated_row = dict(first, **{field: value})
                            changed = dict(envelope, **{key: [mutated_row, *rest]})
                            altered_request = changed if location == "input" else request
                            altered_result = changed if location == "output" else result
                            if rehash:
                                altered_result = dict(altered_result, request_sha256=digest(altered_request))
                            with self.assertRaises(FixtureRejected) as refusal:
                                validate_fixture(provider, altered_request, altered_result,
                                                 authority=authority, pages=pages)
                            self.assertEqual(str(refusal.exception), f"{selector} violates its pinned schema.")

    def test_readback_rejects_dict_meta_in_rehashed_operation_proof(self):
        raw = self.receipt_path.read_bytes()
        _, witness = q1.spawn_refusal(generation=self.generation)
        inputs = {
            "exchange_generation": self.generation,
            "operations": frozen_operations(generation=self.generation),
            "spawn_witness": witness,
        }
        nominal = verify_offline_conformance(raw, self.receipt_pin, **inputs)
        self.assertEqual(nominal, decode(raw))
        for operation in ROWS:
            for meta_type in META_TYPES:
                with self.subTest(operation=operation, type=meta_type):
                    altered = decode(raw)
                    altered["successor"][operation]["dict_meta"] = {"version": "v2", "type": meta_type}
                    altered_raw = jcs_bytes(altered) + b"\n"
                    with self.assertRaises(ConformanceReadbackError) as refusal:
                        verify_offline_conformance(altered_raw, sha256(altered_raw).hexdigest(), **inputs)
                    self.assertEqual(str(refusal.exception),
                                     f"Q1_READBACK_OPERATION: {operation}: receipt proof differs")


class DefaultQ1SeriesGuardTests(Q1SeriesGuardTests):
    generation = successor.FIXTURE_GENERATION
    receipt_path = q1.CANONICAL_RECEIPT
    receipt_pin = q1.CANONICAL_RECEIPT_SHA256

    def setUp(self):
        self.assertEqual(self.generation, successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION)
