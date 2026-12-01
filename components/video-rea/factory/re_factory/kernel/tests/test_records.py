# SPDX-License-Identifier: AGPL-3.0-only
"""Profile S control, plan, claim and trace-record oracles."""

import unittest

from factory.re_factory.kernel import (
    KernelError,
    compile_plan,
    sha256_rea_pin,
    sha256_strict,
    validate_claim,
    validate_envelope,
    validate_spine,
    worst_rc,
)

PIN = "a" * 64


def result():
    return {
        "schema": "re.inspect/v1",
        "kind": "result",
        "slot": "inspect",
        "request_id": "request-1",
        "provider_revision": "1.4.1",
        "rc": 0,
        "status": "OK",
        "receipts": [
            {"schema": "re.inspect.receipt/v1", "path": "inspect.json",
             **sha256_strict({"observed": True}).as_record()},
        ],
        "metrics": {"items": 0, "time_us": None},
        "absence_reasons": {"time_us": "timer unavailable"},
    }


def stage(stage_id, parents):
    return {
        "stage_id": stage_id, "role": stage_id, "provider_or_slot": "offline",
        "mode": "fixture", "budget": {"wall_ms": 100, "rss_bytes": 4096},
        "measure_contract_ref": PIN, "parents": parents,
    }


def plan():
    return {
        "schema": "re.plan/v1", "target": {"artifact_sha256": PIN, "kind": "recording"},
        "goal_fl": "FL2", "scope": "fixture",
        "stages": [stage("check", ["sample", "ingest"]), stage("sample", ["ingest"]),
                   stage("ingest", [])],
        "pins": {"contracts": PIN, "deps_lock": PIN}, "policy_sha256": PIN,
    }


class RecordTests(unittest.TestCase):
    def refusal(self, code, function, record):
        with self.assertRaises(KernelError) as error:
            function(record)
        self.assertEqual((error.exception.code, error.exception.rc), (code, 2))

    def test_worst_rc_uses_the_code_law_not_numeric_order(self):
        for codes, expected in (
            ([], 3), ([0, 0], 0), ([0, 3], 3), ([0, 4], 3), ([0, 6], 3),
            ([6, 5, 4], 5), ([6, 5, 2], 2), ([0, 7], 2), ([True], 2),
        ):
            with self.subTest(codes=codes):
                self.assertEqual(worst_rc(iter(codes)), expected)

    def test_plan_compiles_in_dependency_order_with_measurement_refs(self):
        source = plan()
        compiled = compile_plan(source)
        self.assertEqual([stage["stage_id"] for stage in compiled["stages"]],
                         ["ingest", "sample", "check"])
        self.assertTrue(all(stage["measure_contract_ref"] == PIN for stage in compiled["stages"]))
        self.assertEqual(compiled, compile_plan(compiled))
        self.assertEqual(source["stages"][0]["stage_id"], "check")
        source["stages"].reverse()
        self.assertEqual(compile_plan(source), compiled)

    def test_plan_refuses_cycle(self):
        source = plan()
        source["stages"][-1]["parents"] = ["check"]
        self.refusal("cyclic_plan", compile_plan, source)

    def test_plan_refuses_stage_without_measurement_contract(self):
        source = plan()
        del source["stages"][0]["measure_contract_ref"]
        self.refusal("missing_measure_contract", compile_plan, source)

    def test_plan_refuses_undeclared_parent(self):
        source = plan()
        source["stages"][0]["parents"] = ["undefined"]
        self.refusal("unknown_parent", compile_plan, source)

    def test_envelope_admits_pinned_request_and_receipted_result(self):
        payload = result()
        validate_envelope(payload)
        validate_envelope({**payload, "rc": 3, "status": "INCOMPLETE", "receipts": []})
        request = {key: payload[key] for key in ("schema", "slot", "request_id", "provider_revision")}
        validate_envelope({**request, "kind": "request", "context": {"policy_sha256": PIN}})

    def test_ok_without_receipt(self):
        self.refusal("ok_without_receipt", validate_envelope, {**result(), "receipts": []})

    def test_rc_status_mismatch(self):
        for rc in (False, 1, 5):
            self.refusal("rc_status_mismatch", validate_envelope, {**result(), "rc": rc})

    def test_unpinned_revision(self):
        for revision in (None, "", "main", "master", "latest", "HEAD", "unpinned"):
            self.refusal("unpinned_revision", validate_envelope,
                         {**result(), "provider_revision": revision})

    def test_null_metric_without_reason(self):
        self.refusal("null_metric_without_reason", validate_envelope,
                     {**result(), "absence_reasons": {"time_us": " "}})

    def test_claim_admission_requires_independence_and_no_falsifiers(self):
        claim = {
            "schema": "re.claim/v1", "claim_id": PIN, "level": "structural",
            "subject": "fixture", "statement": {"kind": "observed"}, "authority": "fixture",
            "stream_support": {"V": [PIN], "A": [], "B": []},
            "confidence_class": "observed", "coverage": {"examined": 1, "total": 1},
            "limitations": [], "residuals": [], "falsifiers": [], "support_n": 1,
            "oracle": {"id": "golden", "independent": True}, "status": "admitted",
        }
        validate_claim(claim)
        self.refusal("claim_has_falsifiers", validate_claim, {**claim, "falsifiers": [PIN]})
        self.refusal("oracle_not_independent", validate_claim,
                     {**claim, "oracle": {"id": "golden", "independent": False}})

    def test_spine_keeps_the_source_digest_domain_and_coordinate_types(self):
        row = {
            "schema": "re.spine/v1", "row_id": PIN, "stream": "V",
            "source": {"schema": "rea.frame/v1", **sha256_rea_pin({"time_ms": 0.5}).as_record()},
            "session": {"capsule_session": "fixture", "generation": 0},
            "coordinates": {"frame_sha256": PIN, "render_index": 0, "tick": None},
            "converted": [{"field": "t_us", "rule": "half_even", "source_repr": "0.5"}],
        }
        validate_spine(row)
        self.refusal("digest_method_mismatch", validate_spine,
                     {**row, "source": {**row["source"], "profile": "S"}})
        self.refusal("schema_mismatch", validate_spine, {**row, "coordinates": {"wall_time": 1}})
