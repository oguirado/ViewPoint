from hashlib import sha256
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from factory.re_factory.measure_contract import seals
from factory.re_factory.measure_contract.contract import ContractError


class RetainedValuesTests(unittest.TestCase):
    def test_three_retained_opt1r_values_match_original_bytes_and_report(self):
        directory = Path(os.environ["MEDICION_OPT1R"])
        values = seals.verify_opt1r(directory)
        source = json.loads((directory / "RESULT.json").read_bytes())
        self.assertEqual(source["status"], "DONE")
        self.assertEqual(set(values), {"slot.inspect", "reconstruction.obligations",
                                       "behaviour.compare"})
        for face, value in values.items():
            with self.subTest(face=face):
                data = (directory / "raw" / f"{face}.result.json").read_bytes()
                self.assertEqual(value.data, data)
                self.assertEqual(value.sha256, sha256(data).hexdigest())
                self.assertEqual(value.profile, "M")
                result = json.loads(value.data)
                self.assertEqual(result["value_id"], source["value_ids"][face])
                self.assertEqual(result["disposition"], source["dispositions"][face])

    def test_retained_value_id_mismatch_is_refused_even_with_correct_file_hash(self):
        directory = Path(os.environ["MEDICION_OPT1R"])
        pins_path = Path(seals.__file__).with_name("opt1r_pins.json")
        pins = json.loads(pins_path.read_bytes())
        pins["slot.inspect"]["value_id"] = pins["behaviour.compare"]["value_id"]
        read_bytes = Path.read_bytes

        def with_wrong_pin(path):
            return json.dumps(pins).encode() if path == pins_path else read_bytes(path)

        with patch.object(Path, "read_bytes", with_wrong_pin):
            with self.assertRaisesRegex(ContractError, "slot.inspect: value_id mismatch"):
                seals.verify_opt1r(directory)


if __name__ == "__main__":
    unittest.main()
