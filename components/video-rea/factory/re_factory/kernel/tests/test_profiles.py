# SPDX-License-Identifier: AGPL-3.0-only
"""Reference parity and adversarial inputs for the kernel profiles."""

import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from contracts.ext.verify import ARTIFACT_REF, TABLE, TABLE_RAW, Catalog, ContractError, urn
from factory.re_factory.kernel import (
    MAX_JSON_BYTES,
    MAX_JSON_DEPTH,
    Digest,
    KernelError,
    canonical_s,
    compile_plan,
    decode_json,
    load_json,
    publish,
    sha256_jcs,
    sha256_rea_pin,
    sha256_rea_raw_pin,
    sha256_strict,
    validate_claim,
    validate_envelope,
    validate_rea,
    validate_strict,
    verify_digest,
    verify_medicion_seal,
    worst_rc,
)
from slot_host.runtime.binding import _manifest_digest
from test_records import PIN, result

KERNEL_ROOT = Path(__file__).resolve().parents[1]
COMPONENT = KERNEL_ROOT.parents[2]
REFERENCE_COMPONENT = Path("/home/OPERATOR/Documentos/publish/rf-night-1125/components/video-rea")
REFERENCE_EXPECTED = Path(
    "/home/OPERATOR/Documentos/construct-rescate/build/rea/out/refactory-1124/"
    "strategy-evidence/context/RF-K/REFERENCE_EXPECTED.json"
)
REFERENCE_SHA256 = "502bdd854125a2bcbcdfdc7602c004a8d957d1eca4e9d190f7bb144bc1af4d62"
# Q1 and Q1OPT changed the implementations that the parity tests exercise.
# The accepted RF-K oracle and all its expected vectors keep their original pins.
PROJECTION_SCHEMA = "slot_host/projections/schema.py"
CURRENT_REFERENCE_SOURCES = {
    # Q1OPT 661c41ef1
    PROJECTION_SCHEMA: "81d89edea7b80d10cb5a10605a95fa14a4f69ab63ade75d16c4d8d9309b3adcb",
    # Q1 d971dd9f0
    "slot_host/runtime/binding.py": "14a3c4c574c5257685997b5eda3f7db0e7777089bb78f5505f0e8edb0e57412d",
}
OPT1R = Path(
    "/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/campaigns/vp-medicion-0/w30r/out/opt1r"
)
EXTENSION_RAW = "6deabcc80b13c15c792858fb62c36a103bbf84d40691e32bc755785f12cd4d35"
BINDING_DIGEST = "c6a58a913977b1d76e9c3000ee6e04a42c37b4928df5f2acf7ce7734308289f2"
VALUE_ID = "fae16391737e7afd22e11bd7367da4f63661d5873b4598f5b270c40be5b1f99e"


def pinned_bytes(path, expected):
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_JSON_BYTES + 1)
    except OSError as error:
        raise AssertionError(f"Cannot read frozen evidence: {path}: {error}") from error
    if hashlib.sha256(raw).hexdigest() != expected:
        raise AssertionError(f"Frozen evidence SHA-256 mismatch: {path}")
    return raw


def load_reference():
    path = Path(os.environ.get("REA_K1_REFERENCE_EXPECTED", str(REFERENCE_EXPECTED)))
    return json.loads(pinned_bytes(path, REFERENCE_SHA256))


def verify_reference_sources(component, reference):
    for relative in ("contracts/pins.py", "contracts/ext/verify.py"):
        pinned_bytes(component / relative, reference["input_sha256"][str(REFERENCE_COMPONENT / relative)])
    for relative, digest in CURRENT_REFERENCE_SOURCES.items():
        pinned_bytes(component / relative, digest)


def load_af(core, raw):
    spec = importlib.util.spec_from_file_location("reference_asset_factory_core", core)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(core), "exec"), module.__dict__)
    return module


def load_slot():
    return load_json(COMPONENT / "slot_host/adapters/rea/rea.slot.json", profile="R")


class ProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = load_reference()
        cls.rows = {row["id"]: row for row in cls.reference["vectors"]}
        vector_file = REFERENCE_EXPECTED.with_name("VECTORS.json")
        cls.vectors = json.loads(pinned_bytes(vector_file, cls.reference["input_sha256"][str(vector_file)]))
        cls.af_root = Path(os.environ["REA_K1_AF_ROOT"])
        core = cls.af_root / "asset_factory/core.py"
        af_reference = "/home/OPERATOR/Documentos/publish/viewpoint-asset-factory/components/asset-factory"
        cls.af = load_af(core, pinned_bytes(
            core, cls.reference["input_sha256"][f"{af_reference}/asset_factory/core.py"]
        ))
        verify_reference_sources(COMPONENT, cls.reference)

    def test_q1_source_pins_reject_substitution(self):
        with tempfile.TemporaryDirectory(dir=KERNEL_ROOT) as directory:
            tree = Path(directory)
            for relative in ("contracts/pins.py", "contracts/ext/verify.py",
                             "slot_host/runtime/binding.py", PROJECTION_SCHEMA):
                source = tree / relative
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes((COMPONENT / relative).read_bytes())
            verify_reference_sources(tree, self.reference)
            for relative in CURRENT_REFERENCE_SOURCES:
                with self.subTest(source=relative):
                    path = tree / relative
                    nominal = path.read_bytes()
                    path.write_bytes(nominal + b"\n")
                    with self.assertRaisesRegex(AssertionError, "Frozen evidence SHA-256 mismatch:"):
                        verify_reference_sources(tree, self.reference)
                    path.write_bytes(nominal)

    def refusal(self, code, function, *args, rc=2, **kwargs):
        with self.assertRaises(KernelError) as error:
            function(*args, **kwargs)
        self.assertEqual((error.exception.code, error.exception.rc), (code, rc))

    def accepted(self, vector_id):
        row = self.rows[vector_id]
        self.assertIs(row["accepted"], True)
        return row["digest_or_reason"]

    def frozen_refusal(self, vector_id, reason, code, function, *args, **kwargs):
        row = self.rows[vector_id]
        self.assertIs(row["accepted"], False)
        self.assertEqual(row["digest_or_reason"], reason)
        self.refusal(code, function, *args, rc=row["rc"], **kwargs)

    def assert_s_parity(self, value, expected):
        reference_bytes = self.af.canonical_json(value).encode("utf-8")
        actual_bytes = canonical_s(value)
        self.assertEqual(actual_bytes, reference_bytes)
        self.assertEqual(self.af.sha256_json(value), expected)
        self.assertEqual(sha256_strict(value), Digest("S", "sha256_strict", expected))
        return actual_bytes

    def test_reference_loader_rejects_missing_or_changed_corpus(self):
        with tempfile.TemporaryDirectory(dir=KERNEL_ROOT) as directory:
            path = Path(directory) / "REFERENCE_EXPECTED.json"
            with mock.patch.dict(os.environ, {"REA_K1_REFERENCE_EXPECTED": str(path)}):
                with self.assertRaisesRegex(AssertionError, "Cannot read frozen evidence"):
                    load_reference()
                path.write_text('{"vectors":[]}', encoding="utf-8")
                with self.assertRaisesRegex(AssertionError, "Frozen evidence SHA-256 mismatch"):
                    load_reference()

    def test_s_digest_and_bytes_match_asset_factory(self):
        vectors = self.vectors["shared_integer_only_corpus"]
        frozen = self.reference["shared_integer_only_corpus"]
        self.assertEqual([row["id"] for row in vectors], [row["id"] for row in frozen])
        observations = []
        for vector, expected in zip(vectors, frozen, strict=True):
            with self.subTest(vector=vector["id"]):
                value = vector["value"]
                if vector["id"] in ("factory.json", "provider.json"):
                    reference_path = self.af_root / "tests/fixtures/f0u2" / vector["id"]
                    raw = pinned_bytes(reference_path, self.reference["input_sha256"][vector["source"]])
                    self.assertEqual(value, decode_json(raw, profile="S"))
                strict_bytes = self.assert_s_parity(value, expected["s"]["sha256"])
                self.assertEqual(sha256_strict(value).as_record(), expected["s"])
                pin_bytes = (json.dumps(value, ensure_ascii=False, sort_keys=True,
                                        separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
                self.assertEqual(hashlib.sha256(pin_bytes).hexdigest(), expected["r"]["sha256"])
                self.assertEqual(sha256_rea_pin(value).as_record(), expected["r"])
                observations.append(strict_bytes == pin_bytes)
        print(f"S and R pin serialization observation: {sum(observations)}/{len(vectors)} byte equal")

    def test_s_frozen_empty_and_unicode_canonical_bytes(self):
        empty = self.accepted("K1-S-V01")
        self.assert_s_parity({}, empty["object"])
        self.assert_s_parity([], empty["array"])
        self.assert_s_parity({"z": [0, -17], "é": {"q": "ñ-🎞"}}, self.accepted("K1-S-V02"))

    def test_frozen_profile_s_record_digests_and_claim_refusals(self):
        projection = self.accepted("K1-S-V04")
        self.assert_s_parity(projection["fields"], projection["projection"]["sha256"])
        self.assertEqual(sha256_rea_pin(self.ui_element()).as_record(),
                         {key: value for key, value in projection["source"].items() if key != "schema"})
        # This pre-join witness is a Profile S hash input. Its time is not a join key.
        spine = {"schema": "re.spine/v1", "row_id": PIN, "stream": "V",
                 "coordinates": {"t_us": projection["fields"]["t_us"]},
                 "source": projection["source"], "converted": projection["converted"],
                 "session": {"capsule_session": "fixture", "generation": 0}}
        self.assert_s_parity(spine, self.accepted("K1-S-V05"))
        claim = {"schema": "re.claim/v1", "claim_id": PIN, "level": "FL2", "subject": "fixture",
                 "statement": {"kind": "observation"}, "stream_support": {"V": [], "A": [], "B": []},
                 "confidence_class": "fixture", "authority": "fixture",
                 "coverage": {"examined": 1, "total": 1}, "limitations": [], "residuals": [],
                 "falsifiers": [], "support_n": 1,
                 "oracle": {"id": "fixture-oracle", "independent": True}, "status": "OK", "rc": 0}
        self.assert_s_parity(claim, self.accepted("K1-S-V06"))
        admitted = {**claim, "status": "admitted"}
        validate_claim(admitted)
        for changes, code in (
            ({"falsifiers": ["counterexample"]}, "claim_has_falsifiers"),
            ({"oracle": {"id": "fixture-oracle", "independent": False}}, "oracle_not_independent"),
        ):
            self.frozen_refusal("K1-S-I07", "claim_admission_refused", code,
                                validate_claim, {**admitted, **changes})

    def test_rea_inventories_verify_with_their_pinned_methods(self):
        ext = Path("contracts/ext")
        selected = ext / "PINS.json"
        generation = ext / "generations" / EXTENSION_RAW
        expected_generation = Digest("R", "sha256_rea_raw_pin", EXTENSION_RAW)
        for relative in (selected, generation / "PINS.json"):
            verify_digest(sha256_rea_raw_pin(COMPONENT / relative), expected_generation)
        self.assertEqual((COMPONENT / selected).read_bytes(),
                         (COMPONENT / generation / "PINS.json").read_bytes())
        catalog = Catalog(COMPONENT, EXTENSION_RAW)
        self.assertEqual(catalog.generation, COMPONENT / generation)
        with self.assertRaises(ContractError) as error:
            Catalog(COMPONENT, "0" * 64)
        self.assertEqual(error.exception.code, "EXTENSION_PIN")

        checks = self.reference["pin_checks"]
        for relative, members, method in (
            (Path("contracts/PINS.json"), Path("contracts"), "sha256_rea_pin"),
            (Path("game/scene/PINS.json"), Path("game/scene"), "sha256_rea_pin"),
            (selected, generation, "sha256_rea_raw_pin"),
            (generation / "PINS.json", generation, "sha256_rea_raw_pin"),
        ):
            with self.subTest(inventory=relative):
                frozen = checks[str(REFERENCE_COMPONENT / relative)]
                path = COMPONENT / relative
                verify_digest(sha256_rea_raw_pin(path), Digest("R", "sha256_rea_raw_pin",
                                                                frozen["raw_sha256"]))
                manifest = load_json(path, profile="R")
                self.assertEqual(manifest["files"], {
                    name: row["expected"] for name, row in frozen["files"].items()
                })
                for name, hex_pin in manifest["files"].items():
                    with self.subTest(member=name):
                        member = COMPONENT / members / name
                        actual = (sha256_rea_raw_pin(member) if method == "sha256_rea_raw_pin"
                                  else sha256_rea_pin(load_json(member, profile="R")))
                        verify_digest(actual, Digest("R", method, hex_pin))

        manifest = load_json(COMPONENT / selected, profile="R")
        for path, hex_pin in (
            (COMPONENT / "contracts/PINS.json", manifest["parents"]["base_manifest_sha256"]),
            (COMPONENT / "game/scene/PINS.json", manifest["parents"]["scene_manifest_sha256"]),
            (COMPONENT / "contracts/ext/verify.py", manifest["verifier_sha256"]),
            (COMPONENT / "contracts" / TABLE, TABLE_RAW),
            (COMPONENT.parent / "vp-direct/schemas/vp.artifact_ref_v1.schema.json", ARTIFACT_REF),
        ):
            verify_digest(sha256_rea_raw_pin(path), Digest("R", "sha256_rea_raw_pin", hex_pin))
        for member in ("schema", "fixtures"):
            path = COMPONENT / "game/scene" / f"scene.{member}.json"
            verify_digest(sha256_rea_pin(load_json(path, profile="R")),
                          Digest("R", "sha256_rea_pin", manifest["parents"][f"scene_{member}_sha256"]))

        for table, registry, reference_count in (
            (catalog.central_table, catalog.legacy_registry, 26),
            (catalog.local_table, catalog.registry, 32),
        ):
            rows = table["op_table"]
            self.assertEqual(2 * len(rows), reference_count)
            for op, row in rows.items():
                for field in ("args", "reply"):
                    with self.subTest(op=op, field=field, table_size=reference_count):
                        value = registry.contents(urn(row[f"{field}_schema"]))
                        verify_digest(sha256_rea_pin(value),
                                      Digest("R", "sha256_rea_pin", row[f"{field}_schema_sha256"]))

    def test_frozen_canonical_resource_and_raw_file_pins(self):
        schema_path = COMPONENT / "contracts/rea.ui_element_v1.schema.json"
        expected = Digest(**self.accepted("K1-R-V01"))
        verify_digest(sha256_rea_pin(load_json(schema_path, profile="R")), expected)

        mutation = self.rows["K1-R-I01"]["observed"]
        self.assertEqual(mutation["expected"], expected.sha256)
        changed = decode_json(schema_path.read_bytes().replace(b"urn:rea", b"urn:reb", 1), profile="R")
        changed_pin = sha256_rea_pin(changed)
        self.assertEqual(changed_pin.sha256, mutation["actual"])
        self.frozen_refusal("K1-R-I01", "pin_mismatch", "pin_mismatch",
                            verify_digest, changed_pin, expected)

        extension = COMPONENT / "contracts/ext/generations" / EXTENSION_RAW / "provider_slot_manifest.json"
        frozen = self.rows["K1-R-V02"]["observed"]
        raw = sha256_rea_raw_pin(extension)
        verify_digest(raw, Digest("R", "sha256_rea_raw_pin", frozen["recorded_pin"]))
        self.assertIs(frozen["raw_pin_reproduced"], True)
        self.assertEqual(raw.sha256, frozen["raw_sha256"])
        canonical = sha256_rea_pin(load_json(extension, profile="R"))
        self.assertEqual(canonical.sha256, frozen["canonical_sha256"])
        self.frozen_refusal("K1-R-V02", "extension_canonical_pin_mismatch", "pin_mismatch",
                            verify_digest, canonical, Digest("R", "sha256_rea_pin", raw.sha256))
        self.refusal("digest_method_mismatch", verify_digest, canonical, raw)

    def test_raw_pin_binds_exact_file_bytes_and_digest_method(self):
        with tempfile.TemporaryDirectory(dir=KERNEL_ROOT) as directory:
            path = Path(directory) / "pin.json"
            path.write_bytes(b'{"i":1}\n')
            raw = sha256_rea_raw_pin(path)
            canonical = sha256_rea_pin(load_json(path, profile="R"))
            self.assertEqual(raw.sha256, canonical.sha256)
            self.refusal("digest_method_mismatch", verify_digest, raw, canonical)
            self.refusal("cross_profile_digest", verify_digest, raw,
                         Digest("M", "sha256_file", raw.sha256))

            path.write_bytes(b'{ "i": 1 }\r\n')
            self.refusal("pin_mismatch", verify_digest, sha256_rea_raw_pin(path), raw, rc=5)
            verify_digest(sha256_rea_pin(load_json(path, profile="R")), canonical)
            path.write_bytes(b'{"i":2}\n')
            self.refusal("pin_mismatch", verify_digest,
                         sha256_rea_pin(load_json(path, profile="R")), canonical, rc=5)

            link = Path(directory) / "link.json"
            link.symlink_to(path)
            for unsafe in (link, Path(directory), path.parent / ".." / path.parent.name / path.name):
                self.refusal("unsafe_file", sha256_rea_raw_pin, unsafe)

    def test_r_jcs_matches_slot_binding_digest(self):
        manifest = load_slot()
        binding = Digest("R", "sha256_jcs", _manifest_digest(manifest))
        self.assertEqual(binding.sha256, BINDING_DIGEST)
        self.assertEqual(binding.as_record(), self.accepted("K1-R-V03"))
        verify_digest(sha256_jcs(manifest), binding)

    def test_pin_digest_is_refused_for_slot_binding(self):
        manifest = load_slot()
        expected = Digest("R", "sha256_jcs", _manifest_digest(manifest))
        actual = sha256_rea_pin(manifest)
        self.assertEqual({"actual": actual.as_record(), "expected": expected.as_record()},
                         self.rows["K1-R-I02"]["observed"])
        self.frozen_refusal("K1-R-I02", "digest_method_mismatch", "digest_method_mismatch",
                            verify_digest, actual, expected)
        self.refusal("digest_method_mismatch", verify_digest, actual,
                     Digest("R", "sha256_jcs", actual.sha256))

    def ui_element(self):
        relative = "contracts/tests/examples/rea.ui_element.json"
        raw = pinned_bytes(COMPONENT / relative,
                           self.reference["input_sha256"][str(REFERENCE_COMPONENT / relative)])
        example = decode_json(raw, profile="R")["valid"]
        example["confidence"] = 0.80
        example["provenance"]["pts_ms"] = 42.5
        return example

    def test_r_frozen_runtime_record_and_draft_schema(self):
        catalog = Catalog(COMPONENT, EXTENSION_RAW)
        example = self.ui_element()
        schema = catalog.legacy_registry.contents(urn(example["schema"]))
        validate_rea(example, schema, registry=catalog.legacy_registry)
        self.assertEqual(sha256_rea_pin(example).sha256, self.accepted("K1-R-V04"))
        self.frozen_refusal("K1-R-I06", "non_integer_number", "non_integer_number", sha256_strict, example)
        out_of_range = {**example, "confidence": 1.1,
                        "provenance": {**example["provenance"], "pts_ms": 0.0}}
        self.frozen_refusal("K1-R-I04", "adapter_non_finite_or_out_of_range", "schema_mismatch",
                            validate_rea, out_of_range, schema, registry=catalog.legacy_registry)
        for confidence, pts_ms in ((float("inf"), 0.0), (0.5, float("inf"))):
            value = {**example, "confidence": confidence,
                     "provenance": {**example["provenance"], "pts_ms": pts_ms}}
            self.frozen_refusal("K1-R-I04", "adapter_non_finite_or_out_of_range", "non_finite_number",
                                sha256_rea_pin, value)

        schema = {"$schema": "https://json-schema.org/draft/2020-12/schema",
                  "allOf": [{"if": {"type": "string"},
                             "then": {"pattern": "^a", "format": "uri"},
                             "else": {"type": "integer"}}]}
        validate_rea("abc:fixture", schema, registry=catalog.legacy_registry)
        self.assertEqual(sha256_rea_pin("abc:fixture").sha256, self.accepted("K1-R-V05"))

    def test_m_verifies_existing_seal_without_json_parsing(self):
        frozen = self.accepted("K1-M-V01")
        seal = Path(os.environ.get("REA_K1_MEDICION_SEAL", frozen["file"]))
        self.assertEqual(seal.stem, VALUE_ID)
        expected = Digest(frozen["profile"], frozen["digest_method"], frozen["sha256"])
        raw = seal.read_bytes()
        with mock.patch("json.loads", side_effect=AssertionError("seal bytes were parsed")):
            verified = verify_medicion_seal(seal, expected,
                                            value_id=seal.stem, expected_value_id=frozen["value_id"])
        self.assertEqual(verified, expected)
        self.assertEqual(verified.as_record(),
                         {"profile": "M", "digest_method": "sha256_file", "sha256": VALUE_ID})
        wrong_id = self.rows["K1-M-I03"]["observed"]["value_id"]
        self.frozen_refusal("K1-M-I03", "value_id_mismatch", "value_id_mismatch",
                            verify_medicion_seal, seal, expected,
                            value_id=wrong_id, expected_value_id=frozen["value_id"])
        self.refusal("pin_mismatch", verify_medicion_seal, seal,
                     Digest("M", "sha256_file", "0" * 64), rc=5)
        self.frozen_refusal("K1-M-I02", "non_integer_number", "non_integer_number",
                            decode_json, raw, profile="S")
        with tempfile.TemporaryDirectory(dir=KERNEL_ROOT) as directory:
            output = Path(directory) / "bundle"
            publish(output, {seal.name: raw}, result())
            saved = output / seal.name
            roundtrip = self.accepted("K1-M-V03")
            self.assertEqual(saved.read_bytes(), raw)
            seal_record = verify_medicion_seal(saved, expected).as_record() | {"value_id": seal.stem}
            self.assertEqual(seal_record, roundtrip["seal"])
            envelope = {"schema": "re.measure-contract/v1", "seal": seal_record}
            self.assert_s_parity(envelope, roundtrip["envelope"]["sha256"])

            changed = Path(directory) / "changed.json"
            changed.write_bytes(raw + b"\n")
            self.assertEqual(hashlib.sha256(changed.read_bytes()).hexdigest(),
                             self.rows["K1-M-I01"]["observed"]["actual"])
            self.frozen_refusal("K1-M-I01", "seal_hash_mismatch", "pin_mismatch",
                                verify_medicion_seal, changed, expected)

    def test_m_frozen_opt1r_seals_are_verified_as_opaque_files(self):
        path = REFERENCE_COMPONENT / "factory/re_factory/measure_contract/opt1r_pins.json"
        pins = json.loads(pinned_bytes(path, self.reference["input_sha256"][str(path)]))
        expected_faces = self.accepted("K1-M-V02")
        self.assertEqual(pins.keys(), expected_faces.keys())
        for face, pin in pins.items():
            with self.subTest(face=face):
                frozen = expected_faces[face]
                self.assertEqual(pin["evidence_sha256"], frozen["evidence_sha256"])
                self.assertEqual(pin["disposition"], frozen["disposition"])
                pinned_bytes(OPT1R / pin["index_path"], frozen["evidence_sha256"])
                expected = Digest(frozen["profile"], frozen["digest_method"], frozen["sha256"])
                with mock.patch("json.loads", side_effect=AssertionError("seal bytes were parsed")):
                    verify_medicion_seal(OPT1R / pin["result_path"], expected,
                                         value_id=pin["value_id"], expected_value_id=frozen["value_id"])

    def test_serialized_digests_always_carry_their_profile(self):
        value = {"i": 1}
        for tagged, profile, method in (
            (sha256_strict(value), "S", "sha256_strict"),
            (sha256_rea_pin(value), "R", "sha256_rea_pin"),
            (sha256_jcs(value), "R", "sha256_jcs"),
        ):
            with self.subTest(method=method):
                saved = tagged.as_record()
                self.assertEqual(saved, {"profile": profile, "digest_method": method,
                                         "sha256": tagged.sha256})
                self.assertEqual(Digest(**saved), tagged)

    def test_cross_profile_refuses_even_equal_hex(self):
        strict = sha256_strict({"i": 1})
        other = Digest("R", "sha256_rea_pin", strict.sha256)
        self.assertEqual({"actual": strict.as_record(), "expected": other.as_record()},
                         self.rows["K1-C-09"]["observed"])
        self.frozen_refusal("K1-C-09", "cross_profile_digest", "cross_profile_digest",
                            verify_digest, strict, other)
        with self.assertRaisesRegex(KernelError, "cross_profile_digest"):
            strict == other
        self.refusal("untagged_digest", verify_digest, strict, strict.sha256)

    def test_wrong_pin_returns_five(self):
        actual = sha256_rea_pin({"name": "changed"})
        expected = sha256_rea_pin({"name": "pinned"})
        self.refusal("pin_mismatch", verify_digest, actual, expected, rc=5)

    def test_duplicate_keys_are_refused_in_both_json_profiles(self):
        for profile in ("S", "R"):
            self.refusal("duplicate_json_key", decode_json,
                         b'{"nested":{"x":0,"\\u0078":1}}', profile=profile)
        for raw in (b'{"a":1,"a":2}', b'{"outer":{"a":1,"a":2}}'):
            self.frozen_refusal("K1-S-I01", "schema_mismatch", "duplicate_json_key",
                                decode_json, raw, profile="S")
        self.frozen_refusal("K1-R-I05", "JSON", "duplicate_json_key",
                            decode_json, b'{"x":1,"x":2}', profile="R")

    def test_profile_s_refuses_even_integral_floats(self):
        self.refusal("non_integer_number", decode_json, b'{"i":1.0}', profile="S")
        self.refusal("non_integer_number", sha256_strict, {"i": 1.0})
        self.assertEqual(decode_json(b'1.0', profile="R"), 1.0)
        for raw in (b"0.5", b"1.0", b"1e2"):
            self.frozen_refusal("K1-S-I02", "non_integer_number", "non_integer_number",
                                decode_json, raw, profile="S")

    def test_non_finite_values_have_rc_two(self):
        for token in (b"NaN", b"Infinity", b"-Infinity"):
            with self.subTest(token=token):
                self.frozen_refusal("K1-S-I03", "non_integer_number", "non_finite_number",
                                    decode_json, token, profile="S")
        for token in (b"NaN", b"Infinity", b"-Infinity", b"1e999"):
            with self.subTest(token=token):
                self.frozen_refusal("K1-R-I03", "JSON", "non_finite_number",
                                    decode_json, token, profile="R")
        self.refusal("non_finite_number", decode_json, b"1e999", profile="S")
        for digest in (sha256_strict, sha256_jcs, sha256_rea_pin):
            self.refusal("non_finite_number", digest, {"x": float("nan")})

    def test_file_load_at_limit_and_one_byte_over(self):
        with tempfile.TemporaryDirectory(dir=KERNEL_ROOT) as directory:
            path = Path(directory) / "boundary.json"
            nested = b"[" * MAX_JSON_DEPTH + b"0" + b"]" * MAX_JSON_DEPTH
            path.write_bytes(nested + b" " * (MAX_JSON_BYTES - len(nested)))
            actual = load_json(path, profile="S")
            self.assertEqual(actual, self.af.load_json(path, max_bytes=MAX_JSON_BYTES))
            self.assert_s_parity(actual, self.accepted("K1-S-V03"))
            self.assertEqual(actual, load_json(path, profile="R"))
            with path.open("ab") as append:
                append.write(b" ")
            self.refusal("json_size_limit", load_json, path, profile="R")
            path.write_bytes(b"0" + b" " * MAX_JSON_BYTES)
            self.frozen_refusal("K1-S-I04", "schema_mismatch", "json_size_limit",
                                load_json, path, profile="S")
            path.write_bytes(b"[" + nested + b"]")
            self.frozen_refusal("K1-S-I05", "schema_mismatch", "depth_limit",
                                load_json, path, profile="S")

    def test_depth_boundary(self):
        for profile in ("S", "R"):
            allowed = b"[" * 128 + b"0" + b"]" * 128
            loadable = decode_json(allowed, profile=profile)
            self.assertIsInstance(loadable, list)
            self.refusal("depth_limit", decode_json, b"[" + allowed + b"]", profile=profile)

    def test_s_validates_the_closed_subset_and_refuses_unknown_keywords(self):
        schema = {"$defs": {"id": {"type": "integer"}},
                  "properties": {"id": {"$ref": "#/$defs/id"}},
                  "required": ["id"], "additionalProperties": False}
        validate_strict({"id": 5}, schema)
        self.refusal("unknown_property", validate_strict, {"id": 5, "extra": 0}, schema)
        self.refusal("schema_mismatch", validate_strict, {"id": 5},
                     {**schema, "properties": {"unused": {"pattern": "x"}}})
        for unsupported in (
            {"allOf": [{"type": "string"}]},
            {"if": {"type": "string"}, "then": {"type": "integer"}, "else": {"type": "string"}},
            {"pattern": "^f"},
            {"format": "uri"},
        ):
            self.frozen_refusal("K1-S-I06", "schema_mismatch", "schema_mismatch",
                                validate_strict, "fixture", unsupported)
        recursive = []
        recursive.append(recursive)
        self.frozen_refusal("K1-S-I08", "schema_mismatch", "schema_mismatch",
                            sha256_strict, recursive)

    def test_frozen_aggregate_and_envelope_contrasts(self):
        self.assertEqual([worst_rc(codes) for codes in ([0, 0, 0], [0])], self.accepted("K1-C-01"))
        cases = ([2, 5, 3, 0], [5, 3, 0], [3, 4, 6, 0], [], [7])
        non_ok = self.rows["K1-C-02"]
        self.assertIs(non_ok["accepted"], False)
        actual = [worst_rc(codes) for codes in cases]
        self.assertEqual(actual, non_ok["observed"])
        self.assertTrue(all(actual))
        for vector, code, changes in (
            ("K1-C-03", "ok_without_receipt", {"receipts": []}),
            ("K1-C-04", "rc_status_mismatch", {"status": "FAIL"}),
            ("K1-C-05", "unpinned_revision", {"provider_revision": "latest"}),
            ("K1-C-06", "null_metric_without_reason", {"absence_reasons": {}}),
        ):
            self.frozen_refusal(vector, code, code, validate_envelope, {**result(), **changes})

    def test_frozen_plan_order_content_and_required_fields(self):
        def fixture(graph):
            stages = [{"stage_id": name, "parents": parents,
                       "measure_contract_ref": self.af.sha256_json(
                           {"schema": "re.measure-contract/v1", "stage_id": name}),
                       "role": "fixture", "provider_or_slot": "fixture", "mode": "fixture",
                       "budget": {"wall_ms": 10, "rss_bytes": 4096}} for name, parents in graph.items()]
            return {"schema": "re.plan/v1", "target": {"artifact_sha256": PIN, "kind": "fixture"},
                    "goal_fl": "FL2", "scope": "fixture", "stages": stages,
                    "pins": {"contracts": PIN, "deps_lock": PIN}, "policy_sha256": PIN}

        chain = {"A": [], "B": ["A"], "C": ["B"]}
        diamond = {"A": [], "B": ["A"], "C": ["A"], "D": ["B", "C"]}
        for vector, graph in (("K1-P-V01", chain), ("K1-P-V02", diamond)):
            plan = fixture(graph)
            expected = self.accepted(vector)
            compiled = compile_plan(plan)
            self.assertEqual([stage["stage_id"] for stage in compiled["stages"]], expected["order"])
            self.assertEqual(compiled["plan_id"], self.af.sha256_json(plan))
            self.assert_s_parity({**plan, "plan_id": PIN}, expected["sha256"])
        self.frozen_refusal("K1-P-I01", "cyclic_plan", "cyclic_plan",
                            compile_plan, fixture({"A": ["B"], "B": ["A"]}))
        for missing in (None, "", "absent"):
            plan = fixture(chain)
            stage = plan["stages"][0]
            if missing == "absent":
                stage.pop("measure_contract_ref")
            else:
                stage["measure_contract_ref"] = missing
            self.frozen_refusal("K1-P-I02", "missing_measure_contract", "missing_measure_contract",
                                compile_plan, plan)

    def test_r_validates_draft_2020_12_offline(self):
        from referencing import Registry, Resource
        from referencing.jsonschema import DRAFT202012

        resource = Resource.from_contents(
            {"type": "number", "exclusiveMinimum": 0.5}, default_specification=DRAFT202012)
        retrieve = mock.Mock(side_effect=AssertionError("external lookup attempted"))
        registry = Registry(retrieve=retrieve).with_resource("urn:fixture:score", resource)
        schema = {"type": "object", "if": {"required": ["score"]},
                  "then": {"properties": {"score": {"$ref": "urn:fixture:score"}}}}
        validate_rea({"score": 0.75}, schema, registry=registry)
        self.refusal("schema_mismatch", validate_rea, {"score": 0.25}, schema, registry=registry)
        self.refusal("invalid_schema", validate_rea, 1,
                     {"$ref": "https://example.invalid/missing"}, registry=registry)
        retrieve.assert_not_called()
