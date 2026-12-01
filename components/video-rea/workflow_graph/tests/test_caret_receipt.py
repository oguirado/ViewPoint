# SPDX-License-Identifier: AGPL-3.0-only
"""Read the frozen caret receipt back against the unit that produced it.

``MP4_CARET_TIMELINE_B27.json`` is the receipt of the caret timeline unit that
preceded this readback. That unit encoded one synthetic clip from authored RGB
rasters: its second frame paints a 2x6 caret inside the same screen as the
first, its third frame changes the panel, and the clip is ingested as lossless
all-intra H.264. On that fixture the accepted run established two ordered edge
kinds, ``visual_change`` then ``inventory_boundary``, and exactly one native
boundary record at ``/boundaries/0`` of the cut's sealed
``gui/segmentation.json``.

Nothing here runs the recording pipeline, imports the graph producer or reads
the media: the receipt is a document and this module reads it as one. The
frozen expectations below were authored from the accepted evidence rather than
from the file, so every field it pins is compared with a copy this module
carries itself.

``check_document`` reads the ordered edge kinds as a sequence, requires the
sole native boundary to carry no trigger and no action reference, requires
``promotion`` to be the boolean ``false``, and re-derives both pins from the
artifacts they name. The producer is ``MP4_CARET_TIMELINE_B27`` itself, pinned
to the module that accepted its test at the tested revision: the digest must
equal that file on disk and the same path reopened from this checkout's object
database, and the pinned module must define the accepted method. The accepted
``UNIT_RESULT.json`` is a separate preservation check: it is byte-identical to
the frozen handoff, and that handoff holds no caret record, so the caret result
cannot be attributed to an earlier unit.

``check_receipt`` adds the canonical requirement: the frozen bytes must be the
exact canonical encoding, so a re-indented or re-ordered copy is refused even
when every parsed field still matches. The record this unit appends under
``/successor_receipts`` is pinned by the digest of its canonical bytes, so its
oracles, negatives and notes are read back and not merely carried.

The same checker is exercised on copies that promote the fixture, drop the
leading ``visual_change``, move the producer pin, substitute the genuine
earlier ``MP4_RECORDED_TRANSITION_B20`` record for the producer or rewrite a
successor verdict, and each copy is shown to refuse by named coordinate.
"""

import ast
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unittest

from test_timeline_annotation import HEX64, Refused, SURFACE, canonical, digest, matches, require


REPO = SURFACE.parents[2]
RELATIVE = SURFACE.relative_to(REPO).as_posix()
RECEIPT = SURFACE / "MP4_CARET_TIMELINE_B27.json"
HANDOFF = SURFACE / "UNIT_RESULT.json"
MODULE = SURFACE / "tests/test_recording_policy_pipeline.py"
SCHEMA = "rea.caret_receipt/v1"
UNIT = "MP4_CARET_TIMELINE_B27"
READBACK = "CARET_RECEIPT_READBACK_B27"
EARLIER = "MP4_RECORDED_TRANSITION_B20"
EARLIER_POINTER = f"/successor_receipts/{EARLIER}"
HANDOFF_UNIT = "LOINTAKE_SELECTABLE_TIMELINE_B11"
HANDOFF_SHA256 = "ebbde87408f5a88112b91739f6ff95061a54f4463b19887a47e5a1df47b8c81d"
MODULE_SHA256 = "aacc4479aee805a918d1102ab127ec852a64fc76bdcfb4c2160f726c69589a48"
SUCCESSOR_SHA256 = "180c2eaa01e379810991fbff43664c23a8f070ab51688785f764324d28eb2dd1"
SUCCESSOR_MEMBERS = ("files", "negatives", "notes", "oracles", "tests_cmd", "unit", "writer")
REVISION = "d78116210"
REVISION_FORMAT = re.compile(r"[0-9a-f]{9}")
ACCEPTED_TEST = (f"{MODULE.stem}.MP4CaretTimelineTests"
                 ".test_caret_and_panel_change_have_distinct_ordered_witnesses")
MODULE_NAME = f"{RELATIVE}/tests/test_recording_policy_pipeline.py"
HANDOFF_NAME = f"{RELATIVE}/UNIT_RESULT.json"
EDGE_KINDS = ("visual_change", "inventory_boundary")
EDGE_PAIRS = (("sample-0", "sample-1"), ("sample-1", "sample-2"))
OCCURRENCES = ["sample-0", "sample-1", "sample-2"]
BOUNDARY = "/boundaries/0"
TESTS_CMD = ("systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 env -u "
             "RF_V_PUBLIC_EVIDENCE bash components/video-rea/workflow_graph/tests/run_scoped.sh")
FILES = [f"{RELATIVE}/{name}" for name in ("MP4_CARET_TIMELINE_B27.json", "tests/test_caret_receipt.py",
                                           "UNIT_RESULT.json")]
# The frozen expectations, authored from the accepted run and kept out of the receipt under review.
FROZEN = {
    "schema": SCHEMA,
    "unit": UNIT,
    "test": {
        "accepted": ACCEPTED_TEST,
        "module": MODULE_NAME,
        "module_sha256": MODULE_SHA256,
        "revision": REVISION,
    },
    "input": {
        "origin": "synthetic",
        "media": "lossless_all_intra_h264_mp4",
        "pixel_format": "rgb24",
        "size": [320, 200],
        "caret": [39, 61, 2, 6],
        "schedule": [[0, 1000, 0], [2, 1200, 400], [4, 1400, 800]],
    },
    "route": {"origin": "recording", "visibility": "private", "promotion": False},
    "occurrences": OCCURRENCES,
    "edges": [
        {"before": "sample-0", "after": "sample-1", "kind": "visual_change", "boundary": None},
        {"before": "sample-1", "after": "sample-2", "kind": "inventory_boundary", "boundary": BOUNDARY},
    ],
    "native_boundary": {
        "count": 1, "pointer": BOUNDARY, "before": "sample-1", "after": "sample-2",
        "trigger": None, "action_refs": [],
    },
    # The caret result is produced by this unit, so its producer is the module that accepted the test.
    "producer": {
        "unit": UNIT,
        "pointer": MODULE_NAME,
        "receipt_sha256": MODULE_SHA256,
        "revision": REVISION,
    },
    # The accepted handoff is preserved beside the producer, never in place of it.
    "handoff": {
        "pointer": HANDOFF_NAME,
        "receipt_sha256": HANDOFF_SHA256,
        "revision": REVISION,
    },
}
MEMBERS = (*FROZEN, "successor_receipts")
_BLOBS = {}


def member(record, name, where):
    """The required member of ``record``, or a refusal naming the coordinate."""
    require(isinstance(record, dict) and name in record, f"{where}: required member {name!r} absent")
    return record[name]


def same_value(found, frozen, where):
    """Refuse unless ``found`` holds ``frozen`` with the same JSON types at every member."""
    if isinstance(frozen, dict):
        require(isinstance(found, dict) and sorted(found) == sorted(frozen),
                f"{where}: members {sorted(found) if isinstance(found, dict) else found!r}, frozen {sorted(frozen)}")
        for name, value in frozen.items():
            same_value(found[name], value, f"{where}/{name}")
    elif isinstance(frozen, list):
        require(isinstance(found, list) and len(found) == len(frozen),
                f"{where}: expected {len(frozen)} rows, found {found!r}")
        for index, value in enumerate(frozen):
            same_value(found[index], value, f"{where}/{index}")
    else:
        require(matches(found, frozen), f"{where}: frozen {frozen!r}, found {found!r}")


def accepted_blob(revision, path):
    """Reopen ``path`` at ``revision`` from the object database of this checkout."""
    key = (revision, path)
    if key not in _BLOBS:
        result = subprocess.run(["git", "--no-optional-locks", "-C", str(REPO), "show",
                                 f"{revision}:{path}"], capture_output=True, timeout=30)
        require(result.returncode == 0 and result.stdout,
                f"{path}@{revision}: AUSENTE — no inventar ({result.stderr.decode().strip()})")
        _BLOBS[key] = result.stdout
    return _BLOBS[key]


def pinned_bytes(record, where, source=None):
    """Refuse unless the artifact ``record`` names holds the digest it pins, on disk and at its revision."""
    pointer = member(record, "pointer", where)
    pin = member(record, "receipt_sha256", where)
    require(isinstance(pointer, str) and pointer and not pointer.startswith("/") and ".." not in pointer.split("/"),
            f"{where}/pointer: {pointer!r} is not a repository-relative path")
    require((REPO / pointer).is_file(), f"{where}/pointer: {pointer} is AUSENTE — no inventar")
    revision = member(record, "revision", where)
    require(isinstance(revision, str) and REVISION_FORMAT.fullmatch(revision) is not None,
            f"{where}/revision: {revision!r} is not a nine-character revision")
    data = (source or REPO / pointer).read_bytes()
    require(digest(data) == pin, f"{where}/receipt_sha256: {pointer} holds {digest(data)}, frozen {pin}")
    require(digest(accepted_blob(revision, pointer)) == pin,
            f"{where}/receipt_sha256: {pointer}@{revision} is not the pinned artifact")
    return data


def find_test(accepted, data=None):
    """Refuse unless ``accepted`` names a method of the module that produced the receipt."""
    parts = accepted.split(".")
    require(len(parts) == 3 and parts[0] == MODULE.stem,
            f"test/accepted: {accepted!r} is not one method of {MODULE_NAME}")
    _, kind, name = parts
    tree = ast.parse(MODULE.read_bytes() if data is None else data)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == kind:
            require(any(isinstance(child, ast.FunctionDef) and child.name == name for child in node.body),
                    f"test/accepted: {name!r} is not a method of {kind}")
            return node
    raise Refused(f"test/accepted: {kind!r} is not a class of {MODULE_NAME}")


def check_document(document, handoff=None):
    """Compare one parsed receipt with the frozen expectations and the artifacts it names."""
    require(isinstance(document, dict), "receipt: expected one object")
    require(sorted(document) == sorted(MEMBERS), f"receipt: members {sorted(document)}, frozen {sorted(MEMBERS)}")
    same_value(member(document, "schema", "receipt"), FROZEN["schema"], "schema")
    same_value(member(document, "unit", "receipt"), FROZEN["unit"], "unit")

    test = member(document, "test", "receipt")
    revision = member(test, "revision", "test")
    require(isinstance(revision, str) and REVISION_FORMAT.fullmatch(revision) is not None,
            f"test/revision: {revision!r} is not a nine-character revision")
    accepted = member(test, "accepted", "test")
    module_name = member(test, "module", "test")
    require(isinstance(accepted, str) and module_name == MODULE_NAME,
            f"test/module: {module_name!r} is not the producing module {MODULE_NAME!r}")
    require(accepted.startswith(f"{Path(module_name).stem}."),
            f"test/accepted: {accepted!r} is not one method of {module_name}")

    # The producer is this unit, pinned to the module that accepted its test: both pins are re-derived.
    producer = member(document, "producer", "receipt")
    require(member(producer, "revision", "producer") == revision,
            f"producer/revision: {producer.get('revision')!r} is not the tested revision {revision!r}")
    producer_bytes = pinned_bytes(producer, "producer")
    require(member(producer, "pointer", "producer") == module_name,
            f"producer/pointer: {producer.get('pointer')!r} is not the tested module {module_name!r}")
    module_pin = member(test, "module_sha256", "test")
    require(isinstance(module_pin, str) and HEX64.fullmatch(module_pin) is not None,
            f"test/module_sha256: {module_pin!r} is not a digest")
    require(digest(producer_bytes) == module_pin,
            f"test/module_sha256: {module_name} holds {digest(producer_bytes)}, frozen {module_pin}")
    find_test(accepted, producer_bytes)

    route = member(document, "route", "receipt")
    require(member(route, "promotion", "route") is False,
            "route/promotion: a fixture receipt never promotes")
    same_value(route, FROZEN["route"], "route")

    edges = member(document, "edges", "receipt")
    require(isinstance(edges, list), f"edges: expected one list, found {edges!r}")
    kinds = tuple(member(edge, "kind", f"edges/{index}") for index, edge in enumerate(edges))
    require(kinds == EDGE_KINDS, f"edges: ordered kinds {kinds!r}, frozen {EDGE_KINDS!r}")
    pairs = tuple((member(edge, "before", f"edges/{index}"), member(edge, "after", f"edges/{index}"))
                  for index, edge in enumerate(edges))
    require(pairs == EDGE_PAIRS, f"edges: ordered pairs {pairs!r}, frozen {EDGE_PAIRS!r}")
    same_value(member(document, "occurrences", "receipt"), FROZEN["occurrences"], "occurrences")
    same_value(edges, FROZEN["edges"], "edges")

    boundary = member(document, "native_boundary", "receipt")
    require(matches(member(boundary, "count", "native_boundary"), 1),
            f"native_boundary/count: frozen 1, found {boundary.get('count')!r}")
    require(member(boundary, "pointer", "native_boundary") == BOUNDARY,
            f"native_boundary/pointer: frozen {BOUNDARY!r}, found {boundary.get('pointer')!r}")
    require(member(edges[-1], "boundary", "edges/1") == BOUNDARY,
            "edges/1/boundary: the inventory boundary must name the sole native boundary")
    require((member(boundary, "before", "native_boundary"), member(boundary, "after", "native_boundary")) == EDGE_PAIRS[-1],
            f"native_boundary: frozen pair {EDGE_PAIRS[-1]!r}, found "
            f"{(boundary.get('before'), boundary.get('after'))!r}")
    require(member(boundary, "trigger", "native_boundary") is None,
            "native_boundary/trigger: a native boundary carries no trigger")
    require(member(boundary, "action_refs", "native_boundary") == [],
            f"native_boundary/action_refs: expected no action, found {boundary.get('action_refs')!r}")
    same_value(boundary, FROZEN["native_boundary"], "native_boundary")

    # The accepted handoff is preserved beside the producer; it holds no caret record of its own.
    handoff_record = member(document, "handoff", "receipt")
    preserved = json.loads(pinned_bytes(handoff_record, "handoff", handoff))
    claims = preserved.get("successor_receipts") if isinstance(preserved, dict) else None
    require(isinstance(claims, dict), f"handoff/pointer: {handoff_record.get('pointer')!r} holds no successor receipts")
    require(UNIT not in claims and READBACK not in claims,
            f"handoff/successor_receipts: {[name for name in (UNIT, READBACK) if name in claims]} already claim "
            f"the caret result, so an earlier record cannot be its producer")
    same_value(handoff_record, FROZEN["handoff"], "handoff")
    same_value(producer, FROZEN["producer"], "producer")
    same_value(test, FROZEN["test"], "test")
    same_value(member(document, "input", "receipt"), FROZEN["input"], "input")

    successor = member(document, "successor_receipts", "receipt")
    require(sorted(successor) == [READBACK], f"successor_receipts: members {sorted(successor)}, frozen [{READBACK!r}]")
    own = successor[READBACK]
    where = f"successor_receipts/{READBACK}"
    require(isinstance(own, dict) and sorted(own) == sorted(SUCCESSOR_MEMBERS),
            f"{where}: members {sorted(own) if isinstance(own, dict) else own!r}, frozen {sorted(SUCCESSOR_MEMBERS)}")
    same_value(member(own, "unit", where), READBACK, f"{where}/unit")
    same_value(member(own, "tests_cmd", where), TESTS_CMD, f"{where}/tests_cmd")
    same_value(member(own, "files", where), FILES, f"{where}/files")
    # The whole record, its prose included, is pinned by digest: a rewritten verdict is refused, not merely unread.
    require(digest(canonical(own)) == SUCCESSOR_SHA256,
            f"{where}: record digest {digest(canonical(own))}, frozen {SUCCESSOR_SHA256}")
    return document


def check_receipt(data):
    """Reopen frozen receipt bytes: the canonical encoding first, then the document checks."""
    require(isinstance(data, bytes) and data, "receipt: expected the frozen bytes")
    document = json.loads(data)
    require(canonical(document) == data, "receipt: bytes are not the canonical JSON encoding")
    return check_document(document)


class CaretReceiptTests(unittest.TestCase):
    def copy(self, change):
        """The frozen receipt with ``change`` applied to its parsed copy."""
        document = json.loads(RECEIPT.read_bytes())
        change(document)
        return document

    def assert_refused(self, document, reason):
        with self.assertRaises(Refused) as caught:
            check_document(document)
        self.assertIn(reason, str(caught.exception))

    def test_frozen_receipt_reopens_the_frozen_values(self):
        document = check_receipt(RECEIPT.read_bytes())
        self.assertEqual([edge["kind"] for edge in document["edges"]], list(EDGE_KINDS))
        self.assertEqual([edge["boundary"] for edge in document["edges"]], [None, BOUNDARY])
        self.assertEqual(document["native_boundary"],
                         {"action_refs": [], "after": "sample-2", "before": "sample-1", "count": 1,
                          "pointer": BOUNDARY, "trigger": None})
        self.assertEqual(document["route"], {"origin": "recording", "promotion": False, "visibility": "private"})
        self.assertEqual(document["input"]["origin"], "synthetic")
        self.assertEqual((document["test"]["revision"], document["test"]["accepted"]), (REVISION, ACCEPTED_TEST))
        self.assertEqual(document["producer"], {"pointer": MODULE_NAME, "receipt_sha256": MODULE_SHA256,
                                                "revision": REVISION, "unit": UNIT})
        self.assertEqual(document["handoff"], {"pointer": HANDOFF_NAME, "receipt_sha256": HANDOFF_SHA256,
                                               "revision": REVISION})

    def test_producer_pin_reopens_the_producing_module(self):
        document = check_receipt(RECEIPT.read_bytes())
        producer = document["producer"]
        self.assertEqual(producer["unit"], UNIT)
        self.assertEqual((producer["pointer"], producer["revision"]), (MODULE_NAME, REVISION))
        self.assertEqual(digest((REPO / producer["pointer"]).read_bytes()), producer["receipt_sha256"])
        self.assertEqual(digest(accepted_blob(producer["revision"], producer["pointer"])),
                         producer["receipt_sha256"])
        self.assertEqual(document["test"]["module_sha256"], producer["receipt_sha256"])

    def test_handoff_preserves_the_accepted_unit_result(self):
        document = check_receipt(RECEIPT.read_bytes())
        handoff = document["handoff"]
        data = HANDOFF.read_bytes()
        self.assertEqual(digest(data), handoff["receipt_sha256"])
        self.assertEqual(digest(accepted_blob(handoff["revision"], handoff["pointer"])), handoff["receipt_sha256"])
        preserved = json.loads(data)
        self.assertEqual(preserved["unit"], HANDOFF_UNIT)
        self.assertEqual(preserved["successor_receipts"][EARLIER]["unit"], EARLIER)
        self.assertNotIn(UNIT, preserved["successor_receipts"])
        self.assertNotIn(READBACK, preserved["successor_receipts"])

    def test_producing_test_is_discoverable_at_the_accepted_revision(self):
        document = check_receipt(RECEIPT.read_bytes())
        test = document["test"]
        self.assertEqual(digest(MODULE.read_bytes()), test["module_sha256"])
        self.assertEqual(digest(accepted_blob(test["revision"], test["module"])), test["module_sha256"])
        find_test(test["accepted"])
        with self.assertRaises(Refused) as caught:
            find_test(f"{MODULE.stem}.MP4CaretTimelineTests.test_no_such_readback")
        self.assertIn("is not a method of MP4CaretTimelineTests", str(caught.exception))

    def test_successor_receipt_names_this_readback_and_its_files(self):
        document = check_receipt(RECEIPT.read_bytes())
        own = document["successor_receipts"][READBACK]
        self.assertEqual(own["unit"], READBACK)
        self.assertEqual(own["tests_cmd"], TESTS_CMD)
        self.assertEqual(own["files"], FILES)
        for name in own["files"]:
            self.assertTrue((REPO / name).is_file(), name)
        self.assertIn("AUSENTE", " ".join(own["notes"]))

    def test_promoted_copy_fails_the_checker(self):
        def promote(document):
            document["route"]["promotion"] = True
        self.assert_refused(self.copy(promote), "route/promotion: a fixture receipt never promotes")

    def test_dropped_visual_change_copy_fails_the_checker(self):
        def drop(document):
            del document["edges"][0]
        copy = self.copy(drop)
        self.assertEqual([edge["kind"] for edge in copy["edges"]], ["inventory_boundary"])
        self.assert_refused(copy, "edges: ordered kinds ('inventory_boundary',), frozen ('visual_change', "
                                  "'inventory_boundary')")

    def test_changed_producer_pin_copy_fails_the_checker(self):
        def move(document):
            pin = document["producer"]["receipt_sha256"]
            document["producer"]["receipt_sha256"] = pin[:-1] + ("0" if pin[-1] != "0" else "1")
        self.assert_refused(self.copy(move), f"producer/receipt_sha256: {MODULE_NAME} holds {MODULE_SHA256}")

    def test_substituted_earlier_producer_copy_fails_the_checker(self):
        """The genuine earlier record, pointer and digest valid, still cannot stand in for the producer."""
        preserved = json.loads(HANDOFF.read_bytes())["successor_receipts"][EARLIER]
        self.assertEqual(preserved["unit"], EARLIER)
        self.assertEqual(digest(HANDOFF.read_bytes()), HANDOFF_SHA256)

        def substitute(document):
            document["producer"] = {"pointer": EARLIER_POINTER, "receipt_sha256": HANDOFF_SHA256,
                                    "revision": REVISION, "unit": EARLIER}
        self.assert_refused(self.copy(substitute),
                            f"producer/pointer: {EARLIER_POINTER!r} is not a repository-relative path")

    def test_rewritten_successor_verdict_copy_fails_the_checker(self):
        def rewrite(document):
            own = document["successor_receipts"][READBACK]
            own["oracles"]["scoped_suite"] = "PASS [MEASURED]. Every gate is green."
        self.assert_refused(self.copy(rewrite), f"successor_receipts/{READBACK}: record digest")

    def test_indented_copy_fails_the_canonical_requirement(self):
        data = (json.dumps(json.loads(RECEIPT.read_bytes()), indent=2, ensure_ascii=False) + "\n").encode()
        with self.assertRaises(Refused) as caught:
            check_receipt(data)
        self.assertIn("canonical JSON encoding", str(caught.exception))

    def test_repinned_handoff_copy_fails_the_handoff_binding(self):
        document = check_receipt(RECEIPT.read_bytes())
        root = Path(self.enterContext(TemporaryDirectory(dir=SURFACE)))
        forged = root / "UNIT_RESULT.json"
        forged.write_bytes(HANDOFF.read_bytes().replace(HANDOFF_UNIT.encode(),
                                                        "LOINTAKE_SELECTABLE_TIMELINE_B12".encode(), 1))
        self.assertEqual(len(forged.read_bytes()), len(HANDOFF.read_bytes()))
        with self.assertRaises(Refused) as caught:
            check_document(document, handoff=forged)
        self.assertIn(f"handoff/receipt_sha256: {HANDOFF_NAME} holds", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
