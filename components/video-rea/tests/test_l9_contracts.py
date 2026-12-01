# SPDX-License-Identifier: AGPL-3.0-only
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

# Use the same Draft 2020-12 implementation and offline registry as the
# accepted root-contract suite.
from jsonschema import Draft202012Validator, ValidationError
from referencing import Registry, Resource

from contracts.loop9.verify import (
    ContractError,
    ObservationArtifact,
    admit_fixture_request,
    decode_json,
    decode_jsonl,
    raw_digest,
    reopen_occurrences,
    verify_capture_bindings,
    verify_observation_links,
    verify_pins,
    verify_record_binding,
    verify_review_independence,
)
from contracts.pins import canonical_digest


TESTS = Path(__file__).resolve().parent
CONTRACTS = TESTS.parent / "contracts"
# Kept outside both manifests. Root bytes were reopened from pinned HEAD.
# The nested pin addresses the frozen candidate pending cross-family review.
ROOT_PIN = "669125919ed4e5205e89429644405d53c8bb1eaed235def4db8e1bf5e1b4b247"
NESTED_CANDIDATE_PIN = "6707421641f0a2d8b727a3027ba4a00037bb8a33b73fc863415036d68c271602"
EXAMPLE_PINS = {
    "tests/examples/rea.ui_element.json": "9476aa2e11d68886c886bed350eaffa05c6e26dfae97e920123876e8d8427d2f",
    "tests/examples/rea.screen.json": "59697163a80e31b1abf88e25d89c6b0aae3d6596dbdfe3c567602b41e60501bb",
}
ARTIFACTS = {
    "request.json": "request", "scope.json": "scope", "status.json": "status",
    "occurrences.jsonl": "occurrences", "masks.jsonl": "masks", "intervals.jsonl": "intervals",
    "geometry.jsonl": "geometry", "observation-links.jsonl": "observation_links",
    "hypotheses.jsonl": "hypotheses", "inventory.jsonl": "inventory", "render-map.jsonl": "render_map",
    "facts.jsonl": "facts", "derivations.jsonl": "derivations", "closure.json": "closure",
    "scorecard.json": "scorecard", "acceptance.json": "acceptance", "review.json": "review",
    "refusal.json": "refusal", "steps.jsonl": "step", "lessons.jsonl": "lessons",
}
LEGACY = {"rea.ui_element", "rea.screen"}
SOURCE = "a" * 64
PIXELS = "b" * 64
OTHER_PIXELS = "c" * 64
PIN = "d" * 64
POLICY = {"schema": "fixture.policy/v1", "sha256": PIN, "producer": "fixture-policy-owner"}
EVIDENCE = {"artifact": POLICY, "coordinate": "case/settings"}
AUTHOR = {"id": "fixture-writer", "family": "writer-family", "revision": "fixture-writer-1"}
REVIEWER = {"id": "fixture-reviewer", "family": "reviewer-family", "revision": "fixture-reviewer-1"}
CUSTODY = {"origin": "fixture", "promotion": False}
RECT = {"x": 10, "y": 20, "width": 80, "height": 24}
KNOWN_BUILD = {"status": "known", "sha256": PIN, "evidence": EVIDENCE}
UNKNOWN_BUILD = {"status": "unknown", "missing": {
    "status": "AUSENTE — no inventar", "reason": "recording only", "claim_id": "same-build",
}}
COVERAGE = {"eligible": 1, "witnessed": 1}
ACCEPTANCE_PRODUCERS = {"scorecard": REVIEWER["id"], "closure": AUTHOR["id"], "review": REVIEWER["id"]}
# A different pinned schema per parent, used to substitute the registry entry.
ACCEPTANCE_FOREIGN_SCHEMAS = {"scorecard": "loop9_closure.schema.json",
                              "closure": "loop9_scorecard.schema.json",
                              "review": "loop9_acceptance.schema.json"}
# The parent receipt is appended whole. These are the bytes of
# 4bf17933a2:components/video-rea/contracts/loop9/UNIT_RESULT.json.
UNIT_RECEIPT = CONTRACTS / "loop9" / "UNIT_RESULT.json"
PRIOR_UNIT = "L9_ACCEPT_PARENT_TYPES_B31"
PRIOR_SHA256 = "d68992d57e08de5d060d39d87700b96c0602ff54bcc6f02c08e5d850562c45c9"
PRIOR_BYTES = 35268
PRIOR_MEMBERS = ("unit", "tests_cmd", "files", "oracles", "negatives", "notes", "pins", "prior_receipt")
PRIOR_SECTIONS = {"files": 2, "oracles": 15, "negatives": 4, "notes": 6, "pins": 5}
PRIOR_ROWS = {"mutation_matrix": 9, "baseline_controls": 3}
PRIOR_CHAIN = "L9_CONTRACTS_B30"
PRIOR_CHAIN_MUTATIONS = 29
# What the previous round pointed at instead of appending.
COMPACT_POINTER = {
    "unit": PRIOR_UNIT, "receipt_sha256": PRIOR_SHA256,
    "verifier_sha256": "50b8b7db4b3996dde89a5b7866543ba9464793d8620581c2021f1814acc80cca",
    "tests_sha256": "101e15b326d8d7bba4e74cf5b24f9527ae37fdf1755186c3ab092af2079dfdfb",
    "outcome": "PASS on ACCEPTANCE_EVIDENCE_TYPES, 16 tests [CITED].",
    "chain": "Its full receipt is preserved in git at 4bf17933a2.",
}


def open_pins(root=CONTRACTS):
    return verify_pins(root, root_manifest_sha256=ROOT_PIN,
                       loop9_manifest_sha256=NESTED_CANDIDATE_PIN, legacy_examples=EXAMPLE_PINS)


def jsonl(rows):
    return b"".join((json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
                    for row in rows)


def receipt_bytes(document):
    """Write JSON the way this contract family writes a unit receipt."""
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def compare_prior_receipt(receipt):
    """Require the appended receipt to be the complete parent record.

    The parent file is two-space indented UTF-8 JSON with one trailing newline,
    so re-serializing the embedded object reproduces the parent's own bytes. Its
    digest and length therefore prove equality with the parsed source without a
    second copy of those bytes, and the named sections show what was measured.
    """
    binding = receipt.get("prior_receipt_binding")
    if not isinstance(binding, dict) or (binding.get("sha256"), binding.get("bytes")) != (PRIOR_SHA256, PRIOR_BYTES):
        raise ContractError("prior_receipt_binding", "not the measured parent receipt")
    embedded = receipt.get("prior_receipt")
    if not isinstance(embedded, dict):
        raise ContractError("prior_receipt_members", "prior_receipt is absent")
    if sorted(embedded) != sorted(PRIOR_MEMBERS):
        raise ContractError("prior_receipt_members",
                            ", ".join(sorted(set(PRIOR_MEMBERS) ^ set(embedded))))
    for name, rows in PRIOR_SECTIONS.items():
        if len(embedded[name]) != rows:
            raise ContractError("prior_receipt_section", f"{name} {len(embedded[name])}")
    section = embedded["negatives"]
    for name, rows in PRIOR_ROWS.items():
        if not isinstance(section, dict) or len(section.get(name) or ()) != rows:
            raise ContractError("prior_receipt_section", f"negatives/{name}")
    chain = embedded["prior_receipt"]
    if not isinstance(chain, dict) or sorted(chain) != sorted(PRIOR_MEMBERS):
        raise ContractError("prior_receipt_chain", "the parent's own record is not kept whole")
    terminal = chain["prior_receipt"]
    reached = (terminal.get("unit"), len(terminal.get("mutation_matrix") or ())) \
        if isinstance(terminal, dict) else (None, 0)
    if reached != (PRIOR_CHAIN, PRIOR_CHAIN_MUTATIONS):
        raise ContractError("prior_receipt_chain", f"{reached[0]} {reached[1]}")
    data = receipt_bytes(embedded)
    if (hashlib.sha256(data).hexdigest(), len(data)) != (PRIOR_SHA256, PRIOR_BYTES):
        raise ContractError("prior_receipt_source", f"{hashlib.sha256(data).hexdigest()} {len(data)}")
    return embedded


def key(ordinal, *, stream="video", generation=7):
    return {"stream": stream, "ingest_generation": generation, "decode_ordinal": ordinal}


def clock(pts):
    return {"original_pts": pts, "time_base": {"numerator": 1, "denominator": 2000}}


def occurrence(ordinal, presentation, pts, pixels, **extra):
    return dict(CUSTODY, occurrence=key(ordinal), source_sha256=SOURCE, clock=clock(pts),
                kind="frame", presentation_index=presentation, dimensions={"width": 640, "height": 480},
                cursor_mode="capture_excluded", scope_sha256=PIN, mask_set_sha256=PIN,
                permitted_view_sha256=pixels, drop_reason=None) | extra


def companion_examples():
    return {
        "request.json": dict(CUSTODY, mode="offline_fixture", subject={"subject_id": "settings", "build": UNKNOWN_BUILD},
            modality="video", claims=["settings-visible"], source_grants=[POLICY], policy=POLICY,
            authority_epoch=3, input_refs=[POLICY], independent_witness=POLICY, case_ids=["settings"],
            seat_policy=POLICY, prefix_sha256=PIN, pack_policy=POLICY, private_inbox=POLICY,
            attempt_limit=1, wall_time_limit_ms=1000),
        "scope.json": dict(CUSTODY, request_sha256=PIN, subject_id="settings", policy_sha256=PIN, authority_epoch=3,
            allowed_sources=[POLICY], capture_surface={"rect": RECT},
            permitted_regions=[{"region_id": "settings", "purpose": "measurement", "region": {"rect": RECT}}],
            forbidden_classes=["brand"], authorized_baseline=None, retention=POLICY),
        "status.json": dict(CUSTODY, subject_id="settings", policy_sha256=PIN, stage="capture",
            attempt=1, state="committed", committed_refs=[POLICY], missing_parents=[], owner="capture",
            reason_code=None, next="extract", event_head=PIN),
        "occurrences.jsonl": occurrence(2, 1, 85, PIXELS),
        "masks.jsonl": dict(mask_id="cursor", occurrence=key(2), scope_sha256=PIN, region_id="settings",
            region={"rect": RECT}, category="cursor", reason="cursor overlap", source=EVIDENCE, author=AUTHOR,
            policy_version="fixture-1", transform_sha256=PIN,
            effects={"measurement": "exclude", "comparison": "exclude", "export": "exclude"}),
        "intervals.jsonl": dict(interval_id="settings", ledger_sha256=PIN, start=key(0), end=key(2),
            clock=clock(85)["time_base"], signature_series=[{"occurrence": key(2), "signature_sha256": PIN,
                "local_contrast": 0.25}], settled_bounds={"start": key(0), "end": key(2)}, gaps=[key(1)],
            method="fill-minus-ring", fit=None, alternatives=["cut"]),
        "geometry.jsonl": dict(geometry_id="button", occurrence=key(2), target={"control_id": "settings_item"},
            mask_set_sha256=PIN, measurement_view_sha256=PIXELS, rect=RECT, coordinate_origin="top_left", unit="px",
            parent_control_id=None, clip=None, baseline=40, cap_height=10, x_height=6, method="edges",
            visibility="visible", cursor_class="capture_excluded", uncertainty=1, scale=None, actionable=False),
        "observation-links.jsonl": dict(artifact_sha256=PIN, row_ordinal=0, row_sha256=PIN,
            occurrence=key(2), clock=clock(85)),
        "hypotheses.jsonl": dict(hypothesis_id="wait", interval_ids=["settings"], endpoints=[key(0), key(2)],
            model=POLICY, guard=None, alternatives=["timed"], evidence=[EVIDENCE], prediction="settings settles",
            disconfirming_occurrence=None, disposition="unresolved"),
        "inventory.jsonl": dict(inventory_id="file", build=KNOWN_BUILD, file_sha256=PIN, file_size=10,
            family="synthetic", reader={"name": "fixture", "version": "1"}, rights=POLICY, container=None,
            ranges=[{"span": {"offset": 0, "length": 10}, "disposition": "opaque", "residual_reason": "unknown"}]),
        "render-map.jsonl": dict(render_id="layout", inventory_id="file", inventory_sha256=PIN, build=KNOWN_BUILD,
            file_sha256=PIN, byte_range={"offset": 0, "length": 10}, kind="layout_region", symbol=None,
            licence=POLICY, build_match=EVIDENCE, branch_witness=None, visual=None),
        "facts.jsonl": dict(fact_id="seen", relation="visible", arguments=[{"type": "occurrence", "value": key(2)}],
            modality="video", disposition="observed", evidence=[EVIDENCE]),
        "derivations.jsonl": dict(derivation_id="visible-through", rule_id="dwell", rule_sha256=PIN,
            premise_fact_ids=["seen"], conclusion_fact_id="dwell"),
        "closure.json": dict(closure_id="video", modality="video", universe=POLICY, parents=[POLICY],
            strata=[{"index": 0, "relations": ["visible"]}], cardinalities=[{"relation": "visible", "count": 1}],
            contradictions=[], unresolved_claims=[]),
        "scorecard.json": dict(CUSTODY, policy_sha256=PIN, candidate_sha256=PIN, case_manifest_sha256=PIN,
            coverage=COVERAGE, cases=[{"case_id": "settings", "region_id": "settings",
                "evidence": {"occurrence": key(2)}, "coverage": COVERAGE,
                "metrics": [{"name": "mae", "unit": "level", "value": 0}],
                "expected": EVIDENCE, "actual": EVIDENCE, "first_divergence": None, "status": "pass"}],
            negative_controls=[{"control_id": "shifted", "expected": "reject", "observed": "reject",
                "witness": EVIDENCE}], independent_readback=POLICY, status="pass"),
        "acceptance.json": dict(CUSTODY, request_sha256=PIN, candidate_sha256=PIN, scope_sha256=PIN,
            modality="video", proposition="settings visible", assumptions=[], policy_sha256=PIN, checker=REVIEWER,
            case_ids=["settings"], coverage=COVERAGE,
            independent_readback=POLICY, unresolved_blockers=[], disposition="accepted"),
        "review.json": dict(CUSTODY, assignment_id="fixture", candidate_sha256=PIN, pack_sha256=PIN,
            attempt=1, author=AUTHOR, reviewer=REVIEWER, eligibility=POLICY, verdict="accept",
            reopened_evidence=[EVIDENCE], blocking_findings=[], nonblocking_findings=[], prior_review=None),
        "refusal.json": dict(CUSTODY, assignment_id="fixture", candidate_sha256=PIN, attempt=1, author=AUTHOR,
            state="refused", reason_code="no_pude", reason={"literal": "NO PUDE: fixture.\n"}),
        "steps.jsonl": dict(CUSTODY, sequence=0, predecessor_sha256=None, assignment_id="fixture", attempt=1,
            stage="capture", event="started", actor=AUTHOR, refs=[POLICY]),
        "lessons.jsonl": dict(CUSTODY, lesson_id="wrong-frame", source_event_sha256=[PIN], finding_id="wrong-ordinal",
            regression_case=POLICY, verification=EVIDENCE, witness=REVIEWER),
    }


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest, root_docs, cls.schemas = open_pins()
        needed = [root_docs[f"{name}_v1.schema.json"] for name in LEGACY | {"rea.frame"}]
        registry = Registry().with_resources((doc["$id"], Resource.from_contents(doc)) for doc in needed)
        cls.legacy = {name: Draft202012Validator(root_docs[f"{name}_v1.schema.json"], registry=registry)
                      for name in LEGACY}
        scratch = TemporaryDirectory(dir=TESTS, prefix=".l9-companions-")
        cls.addClassCleanup(scratch.cleanup)
        cls.companions = Path(scratch.name)
        records = {artifact: cls.bound(artifact, fields) for artifact, fields in companion_examples().items()}
        encoded = {artifact: jsonl([record]) for artifact, record in records.items()}
        # Bind the published bytes before reopening the files in the tests.
        status = records["status.json"]
        status["manifest_sha256"] = hashlib.sha256(encoded["request.json"]).hexdigest()
        acceptance = records["acceptance.json"]
        for field, producer in ACCEPTANCE_PRODUCERS.items():
            artifact = f"{field}.json"
            acceptance[field] = {"schema": records[artifact]["schema"],
                                 "sha256": hashlib.sha256(encoded[artifact]).hexdigest(),
                                 "producer": producer}
        encoded.update({"status.json": jsonl([status]), "acceptance.json": jsonl([acceptance])})
        encoded["stdout"] = encoded["status.json"]
        for artifact, data in encoded.items():
            (cls.companions / artifact).write_bytes(data)

    @classmethod
    def bound(cls, artifact, fields):
        entry = cls.manifest["artifacts"][artifact]
        return dict(fields, schema=entry["schema"], run_id="settings-fixture", generation=3,
                    contract_manifest_sha256=NESTED_CANDIDATE_PIN,
                    schema_sha256=cls.manifest["files"][entry["file"]])

    def reopen_acceptance_evidence(self):
        return {f"{field}.json": (self.companions / f"{field}.json").read_bytes()
                for field in ACCEPTANCE_PRODUCERS}

    def validator(self, artifact):
        return Draft202012Validator(self.schemas[self.manifest["artifacts"][artifact]["file"]])

    def assert_code(self, code, check, *args, **kwargs):
        with self.assertRaises(ContractError) as error:
            check(*args, **kwargs)
        self.assertEqual(error.exception.code, code, str(error.exception))

    def assert_refusal(self, code, detail, check, *args, **kwargs):
        """Require the whole refusal text, so one coordinate cannot stand in for another."""
        with self.assertRaises(ContractError) as error:
            check(*args, **kwargs)
        self.assertEqual(str(error.exception), f"{code}: {detail}")

    @staticmethod
    def misnamed(check, detail):
        """Answer every refusal with one fixed name, as a name-blind verifier would."""
        def refused(*args, **kwargs):
            try:
                check(*args, **kwargs)
            except ContractError as error:
                raise ContractError(error.code, detail) from error
        return refused

    def test_external_pins_and_companion_examples(self):
        self.assertEqual(set(self.manifest["artifacts"]), set(ARTIFACTS))
        self.assertEqual(self.manifest["artifacts"]["status.json"]["aliases"], ["stdout"])
        self.assertEqual(self.manifest["artifacts"]["review.json"]["aliases"], ["PRIOR_REVIEW.json"])
        self.assertEqual({path.name for path in self.companions.iterdir()}, ARTIFACTS.keys() | {"stdout"})
        request = (self.companions / "request.json").read_bytes()
        evidence = self.reopen_acceptance_evidence()
        for artifact, stem in ARTIFACTS.items():
            with self.subTest(artifact=artifact):
                entry = self.manifest["artifacts"][artifact]
                self.assertEqual(entry["file"], f"loop9_{stem}.schema.json")
                self.assertEqual(entry["format"], artifact.rsplit(".", 1)[1])
                self.assertEqual(entry["schema"], f"rea.loop9.{stem}/v1")
                validator = self.validator(artifact)
                Draft202012Validator.check_schema(validator.schema)
                data = (self.companions / artifact).read_bytes()
                if entry["format"] == "jsonl":
                    example, = decode_jsonl(data)
                else:
                    example = decode_json(data)
                validator.validate(example)
                verify_record_binding(example, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                                      request_data=request, acceptance_evidence=evidence,
                                      pinned_schemas=self.schemas)
                for alias in entry["aliases"]:
                    verify_record_binding(example, alias, self.manifest, NESTED_CANDIDATE_PIN,
                                          request_data=request)
                for missing in example:
                    with self.subTest(missing=missing):
                        with self.assertRaises(ValidationError):
                            validator.validate({key: value for key, value in example.items() if key != missing})
                with self.assertRaises(ValidationError):
                    validator.validate(dict(example, stray_field=True))

    def test_schema_and_manifest_binding(self):
        artifact = "status.json"
        record = decode_json((self.companions / artifact).read_bytes())
        for field in ("schema_sha256", "contract_manifest_sha256"):
            with self.subTest(field=field):
                wrong = dict(record, **{field: PIN})
                self.validator(artifact).validate(wrong)
                self.assert_code("record_schema_binding", verify_record_binding, wrong, artifact,
                                 self.manifest, NESTED_CANDIDATE_PIN)

    def test_status_and_stdout_bind_reopened_request(self):
        request = (self.companions / "request.json").read_bytes()
        request_record = decode_json(request)
        other_request = dict(request_record, case_ids=["other-case"])
        self.validator("request.json").validate(request_record)
        self.validator("request.json").validate(other_request)
        other_digest = hashlib.sha256(jsonl([other_request])).hexdigest()
        self.assertNotEqual(other_digest, hashlib.sha256(request).hexdigest())
        validator = self.validator("status.json")
        for artifact in ("status.json", "stdout"):
            with self.subTest(artifact=artifact):
                status = decode_json((self.companions / artifact).read_bytes())
                validator.validate(status)
                verify_record_binding(status, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                                      request_data=request)
                wrong = dict(status, manifest_sha256=other_digest)
                validator.validate(wrong)
                self.assert_code("status_request_binding", verify_record_binding, wrong, artifact,
                                 self.manifest, NESTED_CANDIDATE_PIN, request_data=request)
                self.assert_code("status_request_binding", verify_record_binding, status, artifact,
                                 self.manifest, NESTED_CANDIDATE_PIN)

    def test_acceptance_reopens_typed_evidence(self):
        artifact = "acceptance.json"
        acceptance = decode_json((self.companions / artifact).read_bytes())
        evidence = self.reopen_acceptance_evidence()
        validator = self.validator(artifact)
        validator.validate(acceptance)
        verify_record_binding(acceptance, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                              acceptance_evidence=evidence, pinned_schemas=self.schemas)
        for field in ACCEPTANCE_PRODUCERS:
            with self.subTest(field=field):
                parent = f"{field}.json"
                record = decode_json(evidence[parent])
                self.validator(parent).validate(record)
                verify_record_binding(record, parent, self.manifest, NESTED_CANDIDATE_PIN)
                self.assertEqual(acceptance[field]["schema"], f"rea.loop9.{field}/v1")
                self.assertEqual(acceptance[field]["schema"], record["schema"])
                self.assertEqual(acceptance[field]["sha256"], hashlib.sha256(evidence[parent]).hexdigest())
                with self.assertRaises(ValidationError) as error:
                    validator.validate(dict(acceptance, **{field: POLICY}))
                self.assertEqual(error.exception.validator, "const")
                self.assertEqual(list(error.exception.path), [field, "schema"])
                self.assert_refusal("acceptance_evidence_binding", parent, verify_record_binding,
                                    acceptance, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                                    acceptance_evidence={name: data for name, data in evidence.items()
                                                         if name != parent},
                                    pinned_schemas=self.schemas)
                self.assert_refusal("acceptance_evidence_binding", parent, verify_record_binding,
                                    acceptance, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                                    acceptance_evidence=evidence | {parent: evidence[parent] + b"\n"},
                                    pinned_schemas=self.schemas)
                policy_data = jsonl([POLICY])
                forged = dict(acceptance, **{field: dict(acceptance[field],
                              sha256=hashlib.sha256(policy_data).hexdigest())})
                validator.validate(forged)
                self.assert_refusal("acceptance_evidence_binding", parent, verify_record_binding,
                                    forged, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                                    acceptance_evidence=evidence | {parent: policy_data},
                                    pinned_schemas=self.schemas)

    def test_acceptance_parents_validate_against_pinned_schemas(self):
        artifact = "acceptance.json"
        acceptance = decode_json((self.companions / artifact).read_bytes())
        evidence = self.reopen_acceptance_evidence()
        validator = self.validator(artifact)
        # The complete three-parent fixture reopens through the acceptance entry point.
        validator.validate(acceptance)
        verify_record_binding(acceptance, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                              acceptance_evidence=evidence, pinned_schemas=self.schemas)
        for field, foreign_schema in ACCEPTANCE_FOREIGN_SCHEMAS.items():
            with self.subTest(field=field):
                parent = f"{field}.json"
                entry = self.manifest["artifacts"][parent]
                record = decode_json(evidence[parent])
                self.validator(parent).validate(record)
                self.assertEqual(record["schema_sha256"], self.manifest["files"][entry["file"]])
                self.assertEqual(record["contract_manifest_sha256"], NESTED_CANDIDATE_PIN)
                # The schema identifier alone must not satisfy the pinned parent schema.
                alone = jsonl([{"schema": record["schema"]}])
                with self.assertRaises(ValidationError):
                    self.validator(parent).validate(decode_json(alone))
                self.assert_refusal("acceptance_evidence_schema", parent, verify_record_binding,
                                    self.refreshed(acceptance, field, alone), artifact,
                                    self.manifest, NESTED_CANDIDATE_PIN,
                                    acceptance_evidence=evidence | {parent: alone},
                                    pinned_schemas=self.schemas)
                # A complete parent record is refused once its own pins are foreign.
                for pinned in ("contract_manifest_sha256", "schema_sha256"):
                    with self.subTest(pinned=pinned):
                        foreign = jsonl([dict(record, **{pinned: PIN})])
                        forged = self.refreshed(acceptance, field, foreign)
                        validator.validate(forged)
                        self.validator(parent).validate(decode_json(foreign))
                        self.assert_refusal("acceptance_parent_binding", parent, verify_record_binding,
                                            forged, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                                            acceptance_evidence=evidence | {parent: foreign},
                                            pinned_schemas=self.schemas)
        # The registry is consulted, so an absent or substituted schema refuses.
        self.assert_code("acceptance_evidence_schema", verify_record_binding, acceptance, artifact,
                         self.manifest, NESTED_CANDIDATE_PIN, acceptance_evidence=evidence)
        for field, foreign_schema in ACCEPTANCE_FOREIGN_SCHEMAS.items():
            with self.subTest(substituted=field):
                entry = self.manifest["artifacts"][f"{field}.json"]
                substituted = self.schemas | {entry["file"]: self.schemas[foreign_schema]}
                self.assert_code("acceptance_evidence_schema", verify_record_binding, acceptance,
                                 artifact, self.manifest, NESTED_CANDIDATE_PIN,
                                 acceptance_evidence=evidence, pinned_schemas=substituted)

    @staticmethod
    def refreshed(acceptance, field, parent_data):
        return dict(acceptance, **{field: dict(acceptance[field],
                    sha256=hashlib.sha256(parent_data).hexdigest())})

    def test_accepted_review_binds_candidate_and_independence(self):
        # The accepted candidate has to be the one the reopened review judged, and
        # that review has to be the independent one. A reference digest carries
        # neither fact, so the acceptance readback reads both from the bytes.
        artifact = "acceptance.json"
        acceptance_bytes = (self.companions / artifact).read_bytes()
        acceptance = decode_json(acceptance_bytes)
        evidence = self.reopen_acceptance_evidence()
        review = decode_json(evidence["review.json"])
        validator = self.validator(artifact)
        self.assertEqual(acceptance["disposition"], "accepted")
        self.assertEqual(review["candidate_sha256"], acceptance["candidate_sha256"])
        self.assertNotEqual(review["author"]["id"], review["reviewer"]["id"])
        self.assertNotEqual(review["author"]["family"], review["reviewer"]["family"])
        validator.validate(acceptance)
        verify_record_binding(acceptance, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                              acceptance_evidence=evidence, pinned_schemas=self.schemas)
        mutations = {
            # Only the judged candidate moves, so the review stays schema-valid.
            "review_candidate": (dict(review, candidate_sha256=SOURCE), "acceptance_review_candidate"),
            # Only the reviewer identity moves, to the author's own id and family.
            "reviewer_is_author": (dict(review, reviewer=dict(AUTHOR)), "reviewer_not_independent"),
        }
        for mutation, (mutated, code) in mutations.items():
            with self.subTest(mutation=mutation):
                data = jsonl([mutated])
                self.assertNotEqual(data, evidence["review.json"])
                # The pinned schema and the refreshed reference digest both hold...
                self.validator("review.json").validate(mutated)
                self.assertEqual(mutated["schema_sha256"], review["schema_sha256"])
                forged = self.refreshed(acceptance, "review", data)
                validator.validate(forged)
                self.assertEqual(forged["review"]["sha256"], hashlib.sha256(data).hexdigest())
                supplied = {"acceptance_evidence": evidence | {"review.json": data},
                            "pinned_schemas": self.schemas}
                # ...so acceptance refuses it for its own reason, and names that reason.
                self.assert_refusal(code, "fixture", verify_record_binding, forged, artifact,
                                    self.manifest, NESTED_CANDIDATE_PIN, **supplied)
                wrong = next(other for name, (_, other) in mutations.items() if name != mutation)
                with self.assertRaises(AssertionError):
                    self.assert_refusal(wrong, "fixture", verify_record_binding, forged, artifact,
                                        self.manifest, NESTED_CANDIDATE_PIN, **supplied)
        candidate_review = jsonl([dict(review, candidate_sha256=SOURCE)])
        foreign = self.refreshed(acceptance, "review", candidate_review)
        supplied = {"acceptance_evidence": evidence | {"review.json": candidate_review},
                    "pinned_schemas": self.schemas}
        # The binding is scoped to a standing acceptance, so a non-accepted reading of
        # the same bytes still passes, and the gate cannot stand in for the disposition.
        for disposition in ("refused", "failed", "blocked", "incomplete"):
            with self.subTest(disposition=disposition):
                record = dict(foreign, disposition=disposition)
                validator.validate(record)
                verify_record_binding(record, artifact, self.manifest, NESTED_CANDIDATE_PIN, **supplied)
        # Restoring the genuine bytes on disk returns acceptance to a pass, so the
        # refusal is read from the reopened files rather than from a cached digest.
        with TemporaryDirectory(dir=TESTS, prefix=".l9-reviewed-") as tmp:
            staged = Path(tmp)
            for name, data in evidence.items():
                (staged / name).write_bytes(data)
            (staged / artifact).write_bytes(jsonl([foreign]))
            (staged / "review.json").write_bytes(candidate_review)
            reopened = {name: (staged / name).read_bytes() for name in (*evidence, artifact)}
            self.assert_refusal("acceptance_review_candidate", "fixture", verify_record_binding,
                                decode_json(reopened[artifact]), artifact, self.manifest,
                                NESTED_CANDIDATE_PIN, acceptance_evidence=reopened,
                                pinned_schemas=self.schemas)
            (staged / artifact).write_bytes(acceptance_bytes)
            (staged / "review.json").write_bytes(evidence["review.json"])
            restored = {name: (staged / name).read_bytes() for name in (*evidence, artifact)}
            self.assertEqual(restored["review.json"], evidence["review.json"])
            self.assertEqual(restored[artifact], acceptance_bytes)
            verify_record_binding(decode_json(restored[artifact]), artifact, self.manifest,
                                  NESTED_CANDIDATE_PIN, acceptance_evidence=restored,
                                  pinned_schemas=self.schemas)
        verify_record_binding(decode_json((self.companions / artifact).read_bytes()), artifact,
                              self.manifest, NESTED_CANDIDATE_PIN,
                              acceptance_evidence=self.reopen_acceptance_evidence(),
                              pinned_schemas=self.schemas)

    def test_parent_refusal_names_the_mutated_parent(self):
        # The three-parent controls bind a parent only if the refusal names it, so a
        # refusal reported under scorecard.json has to fail when review.json was mutated.
        artifact = "acceptance.json"
        parent = "review.json"
        acceptance = decode_json((self.companions / artifact).read_bytes())
        evidence = self.reopen_acceptance_evidence()
        record = decode_json(evidence[parent])
        mutations = {
            "schema_identifier_only": (jsonl([{"schema": record["schema"]}]), "acceptance_evidence_schema"),
            **{f"foreign_{pinned}": (jsonl([dict(record, **{pinned: PIN})]), "acceptance_parent_binding")
               for pinned in ("contract_manifest_sha256", "schema_sha256")},
        }
        for mutation, (parent_data, code) in mutations.items():
            with self.subTest(mutation=mutation):
                forged = self.refreshed(acceptance, "review", parent_data)
                supplied = {"acceptance_evidence": evidence | {parent: parent_data},
                            "pinned_schemas": self.schemas}
                self.assert_refusal(code, parent, verify_record_binding, forged, artifact,
                                    self.manifest, NESTED_CANDIDATE_PIN, **supplied)
                with self.assertRaises(AssertionError):
                    self.assert_refusal(code, parent, self.misnamed(verify_record_binding, "scorecard.json"),
                                        forged, artifact, self.manifest, NESTED_CANDIDATE_PIN, **supplied)

    def test_coverage_denominators(self):
        scorecard = decode_json((self.companions / "scorecard.json").read_bytes())
        acceptance = decode_json((self.companions / "acceptance.json").read_bytes())
        evidence = self.reopen_acceptance_evidence()
        above_denominator = {"eligible": 1, "witnessed": 2}
        for location, artifact, record, mutated in (
            ("case", "scorecard.json", scorecard,
             dict(scorecard, cases=[dict(scorecard["cases"][0], coverage=above_denominator)])),
            ("total", "scorecard.json", scorecard, dict(scorecard, coverage=above_denominator)),
            ("acceptance", "acceptance.json", acceptance, dict(acceptance, coverage=above_denominator)),
        ):
            with self.subTest(location=location):
                coverage = record["cases"][0]["coverage"] if location == "case" else record["coverage"]
                self.assertEqual(coverage["witnessed"], coverage["eligible"])
                validator = self.validator(artifact)
                validator.validate(record)
                verify_record_binding(record, artifact, self.manifest, NESTED_CANDIDATE_PIN,
                                      acceptance_evidence=evidence, pinned_schemas=self.schemas)
                validator.validate(mutated)
                self.assert_code("coverage_denominator", verify_record_binding, mutated, artifact,
                                 self.manifest, NESTED_CANDIDATE_PIN, acceptance_evidence=evidence,
                                 pinned_schemas=self.schemas)

    def test_inventory_mutations_in_disposable_copies(self):
        schema = Path("loop9/loop9_occurrences.schema.json")
        for mutation, expected in {
            "extra_root_schema": "root_inventory",
            "missing_nested_schema": "nested_inventory",
            "substituted_nested_schema": "nested_schema_sha256",
            "rewritten_root_manifest": "root_manifest_sha256",
            "rewritten_nested_manifest": "nested_manifest_sha256",
            "modified_frozen_element_example": "legacy_example_sha256",
            "modified_frozen_screen_example": "legacy_example_sha256",
        }.items():
            with self.subTest(mutation=mutation), TemporaryDirectory(dir=TESTS, prefix=".l9-contracts-") as tmp:
                staged = Path(tmp) / "contracts"
                shutil.copytree(CONTRACTS, staged)
                open_pins(staged)
                if mutation == "extra_root_schema":
                    shutil.copyfile(staged / schema, staged / "unexpected.schema.json")
                elif mutation == "missing_nested_schema":
                    (staged / schema).unlink()
                elif mutation == "substituted_nested_schema":
                    shutil.copyfile(staged / "loop9/loop9_masks.schema.json", staged / schema)
                elif mutation == "rewritten_root_manifest":
                    self.rewrite_manifest(staged, Path("unexpected.schema.json"), schema)
                elif mutation == "rewritten_nested_manifest":
                    self.rewrite_manifest(staged, schema, Path("loop9/loop9_masks.schema.json"))
                else:
                    name = "ui_element" if mutation == "modified_frozen_element_example" else "screen"
                    fixture = staged / f"tests/examples/rea.{name}.json"
                    fixture.write_bytes(fixture.read_bytes() + b"\n")
                self.assert_code(expected, open_pins, staged)

    @staticmethod
    def rewrite_manifest(root, destination, substitute):
        shutil.copyfile(root / substitute, root / destination)
        path = (root / destination).parent / "PINS.json"
        doc = decode_json(path.read_bytes())
        doc["files"][destination.name] = canonical_digest(decode_json((root / destination).read_bytes()))
        path.write_text(json.dumps(doc) + "\n", encoding="utf-8")

    def test_frozen_legacy_examples_and_extra_fields(self):
        for name in sorted(LEGACY):
            with self.subTest(name=name):
                examples = decode_json((CONTRACTS / f"tests/examples/{name}.json").read_bytes())
                validator = self.legacy[name]
                Draft202012Validator.check_schema(validator.schema)
                validator.validate(examples["valid"])
                with self.assertRaises(ValidationError):
                    validator.validate(examples["invalid"])
                with self.assertRaises(ValidationError) as error:
                    validator.validate(dict(examples["valid"], decode_ordinal=2))
                self.assertEqual(error.exception.validator, "additionalProperties")
                if "degraded" in examples:
                    validator.validate(examples["degraded"])
                    self.assertIsNone(examples["degraded"]["element_id"])

    def fixture_observations(self):
        elements = decode_json((CONTRACTS / "tests/examples/rea.ui_element.json").read_bytes())
        screens = decode_json((CONTRACTS / "tests/examples/rea.screen.json").read_bytes())
        repeated = copy.deepcopy(elements["degraded"])
        repeated["provenance"]["frame_index"] = 2
        element_rows = [elements["valid"], elements["degraded"], repeated, repeated]
        screen_rows = [screens["valid"]]
        artifact_rows = [("rea.ui_element", element_rows, [1, 0, 3, 3]), ("rea.screen", screen_rows, [0])]
        occ_artifact = "occurrences.jsonl"
        occ_rows = [
            occurrence(0, 1, 85, PIXELS),
            occurrence(1, 0, 0, OTHER_PIXELS),
            occurrence(2, None, None, None, kind="drop", drop_reason="fixture_drop", dimensions=None,
                       mask_set_sha256=None),
            occurrence(3, 2, 85, PIXELS),
        ]
        ledger = jsonl(self.bound(occ_artifact, row) for row in occ_rows)
        for row in decode_jsonl(ledger):
            self.validator(occ_artifact).validate(row)
        occurrences = reopen_occurrences(ledger, expected_sha256=raw_digest(ledger))
        artifacts, links = [], []
        for name, rows, ordinals in artifact_rows:
            data = jsonl(rows)
            digest = raw_digest(data)
            artifacts.append(ObservationArtifact(data, digest, f"{name}/v1", "video", 7))
            for ordinal, (row, decode_ordinal) in enumerate(zip(decode_jsonl(data), ordinals, strict=True)):
                self.legacy[name].validate(row)
                link = self.bound("observation-links.jsonl", dict(artifact_sha256=digest, row_ordinal=ordinal,
                    row_sha256=canonical_digest(row), occurrence=key(decode_ordinal),
                    clock=occ_rows[decode_ordinal]["clock"]))
                self.validator("observation-links.jsonl").validate(link)
                links.append(link)
        return ledger, occurrences, artifacts, links

    def test_occurrence_joins_preserve_decode_presentation_and_repeats(self):
        _, occurrences, artifacts, links = self.fixture_observations()
        self.assertEqual(list(occurrences), [("video", 7, i) for i in range(4)])
        self.assertEqual(occurrences[("video", 7, 2)]["kind"], "drop")
        self.assertEqual(links[2]["row_sha256"], links[3]["row_sha256"])
        self.assertNotEqual(links[2]["row_ordinal"], links[3]["row_ordinal"])
        self.assertEqual(links[1]["clock"], links[2]["clock"])
        self.assertNotEqual(links[1]["occurrence"], links[2]["occurrence"])
        self.assertNotEqual(links[2]["generation"], links[2]["occurrence"]["ingest_generation"])
        verify_observation_links(occurrences, artifacts, links)

    def test_isolated_observation_mutations(self):
        _, occurrences, artifacts, links = self.fixture_observations()
        repeated_link = links[2]
        wrong_key = key(0)
        good_clock = repeated_link["clock"]
        self.assertEqual(occurrences[("video", 7, 0)]["permitted_view_sha256"],
                         occurrences[("video", 7, 3)]["permitted_view_sha256"])
        self.assertEqual(occurrences[("video", 7, 0)]["clock"], good_clock)
        for foreign in (key(3, stream="other"), key(3, generation=8)):
            foreign_key = foreign["stream"], foreign["ingest_generation"], foreign["decode_ordinal"]
            occurrences[foreign_key] = dict(occurrences[("video", 7, 3)], occurrence=foreign)
        for mutation, fields, code in (
            ("equal_pixels_wrong_decode_ordinal", {"occurrence": wrong_key}, "observation_occurrence"),
            ("wrong_stream", {"occurrence": key(3, stream="other")}, "observation_link_coverage"),
            ("wrong_ingest_generation", {"occurrence": key(3, generation=8)}, "observation_link_coverage"),
            ("wrong_run_id", {"run_id": "other-run"}, "observation_run_binding"),
            ("wrong_top_level_generation", {"generation": 7}, "observation_run_binding"),
            ("wrong_original_pts", {"clock": clock(86)}, "observation_clock"),
            ("wrong_rational_time_base", {"clock": {"original_pts": 85,
                "time_base": {"numerator": 2, "denominator": 4000}}}, "observation_clock"),
            ("wrong_row_digest", {"row_sha256": PIN}, "observation_row_sha256"),
        ):
            with self.subTest(mutation=mutation), TemporaryDirectory(dir=TESTS, prefix=".l9-links-") as tmp:
                altered = links.copy()
                altered[2] = repeated_link | fields
                path = Path(tmp) / "observation-links.jsonl"
                path.write_bytes(jsonl(altered))
                rows = decode_jsonl(path.read_bytes())
                self.validator(path.name).validate(rows[2])
                verify_record_binding(rows[2], path.name, self.manifest, NESTED_CANDIDATE_PIN)
                self.assert_code(code, verify_observation_links, occurrences, artifacts, rows)

        for mutation in (links[1:], links + [links[-1]]):
            self.assert_code("observation_link_coverage", verify_observation_links,
                             occurrences, artifacts, mutation)
        changed = [replace(artifacts[0], data=artifacts[0].data + b"\n"), artifacts[1]]
        self.assert_code("observation_artifact_sha256", verify_observation_links,
                         occurrences, changed, links)

    def test_masks_reopen_against_scope_and_exact_occurrence(self):
        _, occurrences, _, _ = self.fixture_observations()
        mask = self.bound("masks.jsonl", dict(companion_examples()["masks.jsonl"], occurrence=key(3)))
        self.validator("masks.jsonl").validate(mask)
        for row in occurrences.values():
            if row["kind"] == "frame":
                row["mask_set_sha256"] = canonical_digest([mask] if row["occurrence"] == key(3) else [])
        verify_capture_bindings(occurrences, scope_sha256=PIN, masks=[mask])
        self.assert_code("mask_set_sha256", verify_capture_bindings,
                         occurrences, scope_sha256=PIN, masks=[dict(mask, occurrence=key(0))])
        self.assert_code("mask_occurrence_scope", verify_capture_bindings,
                         occurrences, scope_sha256=PIN, masks=[dict(mask, occurrence=key(3, generation=8))])
        self.assert_code("mask_occurrence_scope", verify_capture_bindings,
                         occurrences, scope_sha256=PIN, masks=[dict(mask, scope_sha256=SOURCE)])
        self.assert_code("mask_set_sha256", verify_capture_bindings,
                         occurrences, scope_sha256=PIN, masks=[])

    def test_legacy_pts_projection_is_independently_checked(self):
        _, occurrences, artifacts, links = self.fixture_observations()
        changed = copy.deepcopy(occurrences)
        changed[("video", 7, 3)]["clock"] = clock(86)
        changed_links = [dict(link, clock=clock(86)) if link["occurrence"] == key(3) else link for link in links]
        self.assert_code("observation_clock", verify_observation_links, changed, artifacts, changed_links)

    def test_ledger_pin_order_duplicate_and_clock(self):
        ledger, _, _, _ = self.fixture_observations()
        rows = decode_jsonl(ledger)
        self.assert_code("occurrence_ledger_sha256", reopen_occurrences, ledger + b"\n",
                         expected_sha256=raw_digest(ledger))
        for altered, code in (
            (rows + [rows[0]], "occurrence_duplicate"),
            (rows[:2] + rows[3:], "occurrence_order"),
            (rows[:3] + [dict(rows[3], presentation_index=1)], "presentation_index_duplicate"),
            (rows[:3] + [dict(rows[3], clock={"original_pts": 85,
                "time_base": {"numerator": 2, "denominator": 4000}})], "occurrence_source_clock"),
        ):
            with self.subTest(code=code):
                data = jsonl(altered)
                self.assert_code(code, reopen_occurrences, data, expected_sha256=raw_digest(data))

    def test_fixture_route_refuses_live_and_missing_mode(self):
        fixture = self.bound("request.json", companion_examples()["request.json"])
        admit_fixture_request(fixture)
        for field, substituted in (("mode", "live"), ("origin", "live"), ("promotion", True)):
            with self.subTest(field=field):
                live = dict(fixture, **{field: substituted})
                with self.assertRaises(ValidationError):
                    self.validator("request.json").validate(live)
                self.assert_code("LIVE_EXECUTION_PARKED", admit_fixture_request, live)
        self.assert_code("LIVE_EXECUTION_PARKED", admit_fixture_request,
                         {name: value for name, value in fixture.items() if name != "mode"})

    def test_prior_receipt_is_the_complete_parent_record(self):
        # The parent receipt has to be in this file. A digest, a git coordinate or a
        # summary only points at it, so a reader cannot reopen the parent's oracles,
        # mutation matrix, baseline controls or its own chain from a pointer.
        data = UNIT_RECEIPT.read_bytes()
        receipt = json.loads(data)
        # This receipt is written losslessly under the parent's serialization, so the
        # embedded object can be compared against the parent's file byte for byte.
        self.assertEqual(receipt_bytes(receipt), data)
        embedded = compare_prior_receipt(receipt)
        self.assertEqual(embedded["unit"], PRIOR_UNIT)
        self.assertEqual(sorted(receipt), sorted((*PRIOR_MEMBERS, "release", "prior_receipt_binding")))
        # Release stays blocked until an independent review accepts the combined
        # revision and separately binds the nested manifest digest.
        self.assertEqual((receipt["release"]["state"], receipt["release"]["released_sha256"]),
                         ("BLOCKED", None))
        shortened = dict(receipt["prior_receipt_binding"], sha256=PRIOR_SHA256[:12])
        negatives = {name: value for name, value in embedded["negatives"].items()
                     if name != "mutation_matrix"}
        controls = {name: value for name, value in embedded["negatives"].items()
                    if name != "baseline_controls"}
        mutations = {
            # The previous round's shape: a pointer that carries the right digest.
            "pointer": (dict(receipt, prior_receipt=COMPACT_POINTER), "prior_receipt_members"),
            "chain_dropped": (dict(receipt, prior_receipt={name: value for name, value in embedded.items()
                                                           if name != "prior_receipt"}), "prior_receipt_members"),
            "absent_receipt": ({name: value for name, value in receipt.items()
                               if name != "prior_receipt"}, "prior_receipt_members"),
            "shortened_binding": (dict(receipt, prior_receipt_binding=shortened), "prior_receipt_binding"),
            "absent_binding": ({name: value for name, value in receipt.items()
                                if name != "prior_receipt_binding"}, "prior_receipt_binding"),
            # Summarised sections: the members are right and the rows are gone.
            "oracles_summarised": (dict(receipt, prior_receipt=dict(embedded, oracles={"status": "PASS"})),
                                   "prior_receipt_section"),
            "matrix_dropped": (dict(receipt, prior_receipt=dict(embedded, negatives=negatives)),
                               "prior_receipt_section"),
            "baseline_dropped": (dict(receipt, prior_receipt=dict(embedded, negatives=controls)),
                                 "prior_receipt_section"),
            # Same members and same row counts, one altered verdict: only the bytes
            # carry that, so the digest is what refuses it.
            "oracles_altered": (dict(receipt, prior_receipt=dict(
                embedded, oracles=dict(embedded["oracles"], status="FAIL"))), "prior_receipt_source"),
        }
        for mutation, (mutated, code) in mutations.items():
            with self.subTest(mutation=mutation):
                self.assert_code(code, compare_prior_receipt, mutated)
        # The refusal is read from the reopened file, and writing the genuine bytes
        # back returns the same call to a pass.
        with TemporaryDirectory(dir=TESTS, prefix=".l9-receipt-") as tmp:
            staged = Path(tmp) / "UNIT_RESULT.json"
            staged.write_bytes(receipt_bytes(dict(receipt, prior_receipt=COMPACT_POINTER)))
            self.assert_code("prior_receipt_members", compare_prior_receipt,
                             json.loads(staged.read_bytes()))
            staged.write_bytes(data)
            self.assertEqual(compare_prior_receipt(json.loads(staged.read_bytes())), embedded)
        self.assertEqual(compare_prior_receipt(json.loads(UNIT_RECEIPT.read_bytes())), embedded)

    def test_nonvacuous_review_and_scorecard(self):
        review = self.bound("review.json", companion_examples()["review.json"])
        verify_review_independence(review)
        for field in ("id", "family"):
            self.assert_code("reviewer_not_independent", verify_review_independence,
                             dict(review, reviewer=dict(REVIEWER, **{field: AUTHOR[field]})))
        open_finding = {"finding_id": "blocked", "coordinate": EVIDENCE, "reproducer": POLICY,
                        "disposition": "open", "closure_witness": None}
        for fields in ({"blocking_findings": [open_finding]}, {"verdict": ""}, {"reopened_evidence": []}):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                self.validator("review.json").validate(review | fields)
        score = self.bound("scorecard.json", companion_examples()["scorecard.json"])
        for bad_score in (dict(score, coverage={"eligible": 0, "witnessed": 0}),
                          dict(score, negative_controls=[dict(score["negative_controls"][0], observed="accept")]),
                          dict(score, cases=[dict(score["cases"][0], status="fail")])):
            with self.assertRaises(ValidationError):
                self.validator("scorecard.json").validate(bad_score)
        for malformed in (b'{"verdict":"accept","verdict":"revise"}', b'{} trailing', b'chat {}'):
            self.assert_code("invalid_json", decode_json, malformed)
        self.assert_code("jsonl_framing", decode_jsonl, b"{}")
        self.assert_code("jsonl_framing", decode_jsonl, b"{}\r\n")


if __name__ == "__main__":
    unittest.main()
