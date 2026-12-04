from ast import FunctionDef, parse
from copy import deepcopy
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from control.core.control import CapabilityRegistry
from router import router


ROOT = Path(__file__).resolve().parents[4]


def supported_choices():
    """Yield every supported, bound operation the way build_index admits it."""
    for entry in router._index_entries(CapabilityRegistry().entries()):
        for row in entry.get("op_table") or []:
            if row["supported"] and row["binding"]["kind"] != "none":
                yield router.Choice(entry, row["op"], row, 0)


class CatalogCitationTest(unittest.TestCase):
    def test_supported_operations_cite_the_bytes_in_this_tree(self):
        choices = list(supported_choices())
        self.assertEqual(sorted(choice.key for choice in choices),
                         [("vp_capsule_call", "add"), ("vp_capsule_call", "stop"),
                          ("vp_capture_call", "guest_frame"), ("vp_guest_call", "focus"),
                          ("vp_guest_call", "input")])
        for choice in choices:
            with self.subTest(op=choice.key):
                self.assertEqual(router._static_policy(choice, {"caller": "agent"}), (True, None))
                router._citations(choice, ROOT, {})
                source = choice.row["binding"]["source"]
                raw = (ROOT / source["path"]).read_bytes()
                definition, = [node for node in parse(raw).body
                               if isinstance(node, FunctionDef) and node.lineno == source["line_start"]]
                # A citation names one function: from its def line to its last body line.
                self.assertEqual(definition.end_lineno, source["line_end"])

    def test_stale_bytes_or_coordinates_are_refused_per_operation(self):
        for choice in supported_choices():
            source = choice.row["binding"]["source"]
            lines = len((ROOT / source["path"]).read_bytes().splitlines())
            for field, stale in (("sha256", "0" * 64), ("line_start", 0), ("line_end", lines + 1)):
                with self.subTest(op=choice.key, field=field):
                    row = deepcopy(choice.row)
                    row["binding"]["source"][field] = stale
                    with self.assertRaisesRegex(ValueError, "Citation bytes or coordinates differ from their pin"):
                        router._citations(router.Choice(choice.entry, choice.op, row, 0), ROOT, {})


if __name__ == "__main__":
    unittest.main()
