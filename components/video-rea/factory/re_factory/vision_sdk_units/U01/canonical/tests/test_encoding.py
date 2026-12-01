# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture-only wire encoding checks with a test-local candidate comparator."""

import hashlib
import json
import math
import os
from pathlib import Path
import random
import struct
import subprocess
import sys
import unittest

from viewpoint_vision.wire import encoding

CHECKOUT = Path(os.environ["U01_CHECKOUT"]).resolve()
SDK_ROOT = CHECKOUT / "components" / "vision-sdk"
REA_ROOT = CHECKOUT / "components" / "video-rea"
TEST_DIR = Path(__file__).resolve().parent
FIXTURE_PATH = TEST_DIR.parent / "fixtures" / "rfc8785.json"
CORPUS_SEED = 8785
CORPUS_SIZE = 1024


def input_bytes(vector):
    if "input_hex" in vector:
        return bytes.fromhex(vector["input_hex"])
    return vector["input_utf8"].encode("utf-8")


def corpus():
    rng = random.Random(CORPUS_SEED)
    for index in range(CORPUS_SIZE):
        while True:
            real = struct.unpack(">d", rng.getrandbits(64).to_bytes(8, "big"))[0]
            if math.isfinite(real):
                break
        integer = ((1 << 52) | rng.getrandbits(52)) << rng.getrandbits(8)
        if rng.getrandbits(1):
            integer = -integer
        if index % 4 == 0:
            yield real
        elif index % 4 == 1:
            yield integer
        else:
            members = [
                ("😀", [real, None, False]),
                ("\ue000", integer),
                ("é", {"z": rng.getrandbits(52), "a": True}),
                ("e\u0301", "\0\n\t\"\\/😀"),
            ]
            rng.shuffle(members)
            yield [dict(members), -real] if index % 4 == 2 else dict(members)


class EncodingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vectors = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        cls.by_id = {row["id"]: row for row in cls.vectors}

    def test_frozen_bytes_pins_and_raw_refusals(self):
        self.assertEqual(len(self.by_id), len(self.vectors), "duplicate fixture ID")
        accepted = refused = 0
        for vector in self.vectors:
            with self.subTest(vector=vector["id"]):
                self.assertTrue(vector["provenance"].strip())
                self.assertEqual(len(vector.keys() & {"input_utf8", "input_hex"}), 1)
                raw = input_bytes(vector)
                if "refusal" in vector:
                    self.assertFalse(vector.keys() & {"canonical_utf8", "sha256", "binary64_hex"})
                    with self.assertRaises(encoding.CanonicalJSONError) as error:
                        encoding.strict_loads(raw)
                    self.assertEqual(error.exception.code, vector["refusal"])
                    refused += 1
                else:
                    expected = vector["canonical_utf8"].encode("utf-8")
                    digest = vector["sha256"]
                    self.assertEqual(hashlib.sha256(expected).hexdigest(), digest)
                    value = encoding.strict_loads(raw)
                    if "binary64_hex" in vector:
                        self.assertEqual(struct.pack(">d", value).hex(), vector["binary64_hex"])
                    self.assertEqual(encoding.canonical_bytes(value), expected)
                    self.assertEqual(encoding.canonical_sha256(value), digest)
                    accepted += 1
        self.assertGreater(accepted, 0)
        self.assertGreater(refused, 0)
        print(f"Frozen vectors: {accepted} canonical bytes/digests, {refused} raw refusals", flush=True)

    def test_extensions_bind_the_only_changed_value(self):
        first, second = (self.by_id[f"extension-value-{label}"] for label in ("a", "b"))
        left, right = (encoding.strict_loads(input_bytes(row)) for row in (first, second))
        left_extensions = left.pop("extensions")
        right_extensions = right.pop("extensions")
        self.assertEqual(left, right)
        key = "fixture.example/tag/v1"
        self.assertEqual(left_extensions, {key: {"label": "A"}})
        self.assertEqual(right_extensions, {key: {"label": "B"}})
        left["extensions"], right["extensions"] = left_extensions, right_extensions

        left_bytes, right_bytes = map(encoding.canonical_bytes, (left, right))
        self.assertEqual(left_bytes, first["canonical_utf8"].encode("utf-8"))
        self.assertEqual(right_bytes, second["canonical_utf8"].encode("utf-8"))
        self.assertEqual(left_bytes.replace(b'"label":"A"', b'"label":"B"'), right_bytes)
        left_pin, right_pin = map(encoding.canonical_sha256, (left, right))
        self.assertEqual((left_pin, right_pin), (first["sha256"], second["sha256"]))
        self.assertNotEqual(left_pin, right_pin)

    def test_exact_large_integer_and_rounded_output_spelling(self):
        vector = self.by_id["positive-two-to-60"]
        value = encoding.strict_loads(input_bytes(vector))
        self.assertIs(type(value), int)
        self.assertEqual(value, 1 << 60)
        canonical = encoding.canonical_bytes(value)
        self.assertEqual(canonical, b"1152921504606847000")
        with self.assertRaises(encoding.CanonicalJSONError) as error:
            encoding.strict_loads(canonical)
        self.assertEqual(error.exception.code, "integer_precision")

    def test_direct_value_refusals(self):
        cycle = []
        cycle.append(cycle)
        cases = [
            ("NaN value", [math.nan], "nonfinite_number"),
            ("positive infinity", {"x": math.inf}, "nonfinite_number"),
            ("negative infinity", -math.inf, "nonfinite_number"),
            ("inexact integer", (1 << 53) + 1, "integer_precision"),
            ("overflow integer", 1 << 1024, "number_range"),
            ("lone surrogate value", ["\ud800"], "lone_surrogate"),
            ("lone surrogate key", {"\udfff": 0}, "lone_surrogate"),
            ("numeric key", {0: "value"}, "invalid_value"),
            ("tuple", (1, 2), "invalid_value"),
            ("bytes value", b"42", "invalid_value"),
            ("cycle", cycle, "nesting_limit"),
        ]
        for name, value, code in cases:
            with self.subTest(value=name):
                with self.assertRaises(encoding.CanonicalJSONError) as error:
                    encoding.canonical_bytes(value)
                self.assertEqual(error.exception.code, code)
        with self.assertRaises(encoding.CanonicalJSONError) as error:
            encoding.strict_loads("{}")
        self.assertEqual(error.exception.code, "invalid_input_type")

    def test_candidate_comparator(self):
        sys.path.insert(0, str(REA_ROOT))
        try:
            from slot_host.projections.schema import jcs_bytes
        finally:
            sys.path.remove(str(REA_ROOT))
        candidate = sys.modules[jcs_bytes.__module__]
        self.assertEqual(
            Path(candidate.__file__).resolve(), REA_ROOT / "slot_host" / "projections" / "schema.py"
        )
        divergences = []
        agreements = {"fixture": 0, "corpus": 0}
        corpus_pin = hashlib.sha256()

        def compare(group, case, value):
            actual = encoding.canonical_bytes(value)
            if group == "corpus":
                corpus_pin.update(actual + b"\n")
            try:
                reference = jcs_bytes(value)
            except ValueError as error:
                divergences.append((group, case, type(error).__name__, str(error)))
                return
            if actual == reference:
                agreements[group] += 1
            else:
                divergences.append((group, case, actual, reference))

        encodable = [vector for vector in self.vectors if "canonical_utf8" in vector]
        for vector in encodable:
            compare("fixture", vector["id"], encoding.strict_loads(input_bytes(vector)))
        for index, value in enumerate(corpus()):
            compare("corpus", index, value)

        print(
            "Comparator "
            + json.dumps(
                {
                    "seed": CORPUS_SEED,
                    "agreements": agreements,
                    "divergences": len(divergences),
                    "corpus_canonical_lf_sha256": corpus_pin.hexdigest(),
                },
                sort_keys=True,
            ),
            flush=True,
        )
        self.assertFalse(divergences, f"unexplained comparator divergences: {divergences[:8]!r}")
        self.assertEqual(agreements, {"fixture": len(encodable), "corpus": CORPUS_SIZE})

    def test_namespace_package_and_encoder_without_schema(self):
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                """
from pathlib import Path
import sys

sdk_root = Path(sys.argv[1])
sys.path.insert(0, str(sdk_root))
from viewpoint_vision.wire import encoding

assert Path(encoding.__file__) == sdk_root / "viewpoint_vision/wire/encoding/__init__.py"
assert sys.modules["viewpoint_vision"].__spec__.origin is None
assert sys.modules["viewpoint_vision.wire"].__spec__.origin is None
value = encoding.strict_loads(b'{"z": 1e-6, "a": true}')
assert encoding.canonical_bytes(value) == b'{"a":true,"z":0.000001}'
assert len(encoding.canonical_sha256(value)) == 64
assert not any(name.split(".")[0] in {"slot_host", "jsonschema", "referencing"}
               for name in sys.modules)
""",
                str(SDK_ROOT),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wrapper_refuses_live(self):
        result = subprocess.run(
            ["bash", str(TEST_DIR / "run_scoped.sh"), "--live"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr, "U01 canonical encoding is fixture-only. Live execution is AUSENTE.\n"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
