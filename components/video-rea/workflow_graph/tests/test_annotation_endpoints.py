# SPDX-License-Identifier: AGPL-3.0-only
"""Bind the native boundary endpoints and every integer coordinate of the frozen annotation.

Closes B5-BOUNDARY-ENDPOINT, B5-SCREEN-TIMESTAMP and B5-ORDINAL-TYPE of LOINTAKE_ANNOTATION_FREEZE_B5:
each forgery reseals a copy of the committed bank, so only an annotated coordinate can refuse it.
"""
from copy import deepcopy
from pathlib import Path
import shutil
import tempfile
import unittest

from test_timeline_annotation import (ANNOTATION, BANK, CLOCK, CUTS, MANIFEST, REPORT, SURFACE, Refused, canonical,
                                      digest, pixel_witnesses, read_json, reopen)

CUT, CARRIER, OTHER = "cut-1", "cut-1/gui/segmentation.json", "cut-0/gui/segmentation.json"
NATIVE = ("boundaries", 0)
SOURCE, SCREEN, ELEMENT = ("source", "provenance"), ("screen", "provenance"), ("elements", 0, "record", "provenance")


def pointer(carrier, path):
    """``carrier`` and ``path`` as the verifier spells a coordinate."""
    return f"{carrier}#/{'/'.join(map(str, path))}"


def mismatch(coordinate, annotated, found):
    """The refusal of a coordinate whose source value differs from the annotated one."""
    return f"{coordinate}: annotation {annotated!r}, source {found!r}"


def slot(document, path, change):
    """Replace the value at ``path`` with ``change`` and return the previous value."""
    for key in path[:-1]:
        document = document[key]
    previous = document[path[-1]]
    document[path[-1]] = change
    return previous


class AnnotationEndpointTests(unittest.TestCase):
    def setUp(self):
        self.annotation, self.report = read_json(ANNOTATION), read_json(BANK / CUT / REPORT)

    def reseal(self, *changes):
        """Copy the bank, apply each ``(carrier, path, change)`` and re-pin the manifests; return it and its digests."""
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=SURFACE))) / "bank"
        shutil.copytree(BANK, root)
        for relative, path, change in changes:
            record = read_json(root / relative)
            slot(record, path, change)
            if relative.endswith(REPORT):
                for frame in record["frames"]:
                    for item in frame["elements"]:
                        item["sha256"] = digest(canonical(item["record"]))
                    frame["screen"]["element_sha256"] = [item["sha256"] for item in frame["elements"]]
            (root / relative).write_bytes(canonical(record))
        for cut in CUTS:
            path, record = root / cut / MANIFEST, read_json(root / cut / MANIFEST)
            record["clock"] = {name: digest((root / name).read_bytes()) for name in CLOCK}
            record["inventory"] = f"af://sha256/{digest((root / cut / REPORT).read_bytes())}"
            path.write_bytes(canonical(record))
        return root, {name: digest((root / name).read_bytes()) for name in self.annotation["sources"]}

    def refused(self, bank, vouched, message, annotation=None):
        with self.assertRaises(Refused) as caught:
            reopen(bank, self.annotation if annotation is None else annotation, vouched)
        self.assertEqual(str(caught.exception), message)

    def each_refused(self, cases):
        """Each ``(carrier, path, forged, annotated)`` refuses at its coordinate."""
        for carrier, path, forged, annotated in cases:
            with self.subTest(coordinate=pointer(carrier, path)):
                bank, vouched = self.reseal((carrier, path, forged))
                self.refused(bank, vouched, mismatch(pointer(carrier, path), annotated, forged))

    def test_committed_transition_reopens_sample5_to_sample6(self):
        """The committed cut-1 transition reopens with the endpoints the verifier bound to it."""
        pixels, frames, boundary = self.annotation["pixels"], self.report["frames"], self.report["boundaries"][0]
        # PTS 2100 and 2300 less the first PTS of cut-1 (1900), in the 1/1000 time base.
        self.assertEqual(reopen(BANK, self.annotation)["transitions"][1], {
            "before": "sample-5", "after": "sample-6", "scope": "within_cut", "boundary": digest(canonical(boundary)),
            "endpoints": {"before": {"occurrence": "sample-5", "frame_index": 1, "pts_ms": 200, "frame_sha256": pixels[2]["png"]},
                          "after": {"occurrence": "sample-6", "frame_index": 2, "pts_ms": 400, "frame_sha256": pixels[0]["png"]}}})
        # Committed integer coordinates are JSON integers; permitted nulls are null.
        manifest, source = read_json(BANK / CUT / MANIFEST), frames[1]["source"]
        provenances = (source["provenance"], frames[1]["screen"]["provenance"], frames[1]["elements"][0]["record"]["provenance"],
                       boundary["before"]["provenance"], boundary["transition"]["before"])
        integers = [manifest["ordinal"], manifest["epoch"], source["occurrence"], source["duplicate_of"],
                    frames[1]["change"]["changed_pixels"], boundary["evidence"]["changed_pixels"],
                    *(item[field] for item in provenances for field in ("frame_index", "pts_ms"))]
        self.assertEqual([(type(item), item) for item in integers],
                         [(int, item) for item in [1, 0, 1, 0, 0, 1774] + [1, 200] * 5])
        self.assertEqual([manifest["samples"][0]["prev"], frames[2]["source"]["duplicate_of"], boundary["transition"]["trigger"],
                          frames[0]["change"]], [None] * 4)
        # A reseal that keeps the annotated facts is the committed bank and reopens unvouched.
        bank, vouched = self.reseal()
        self.assertEqual((vouched, reopen(bank, self.annotation)), (self.annotation["sources"], reopen(BANK, self.annotation)))

    def test_equal_pixel_endpoint_record_is_refused(self):
        """A boundary endpoint replaced by the complete record of an equal-pixel neighbour: sample-4 repeats
        sample-5 and sample-7 those of sample-6 (B5-BOUNDARY-ENDPOINT)."""
        for side, frame, neighbour in (("before", 1, 0), ("after", 2, 3)):
            with self.subTest(endpoint=side):
                record = self.report["frames"][neighbour]["source"]
                self.assertEqual(record["png_sha256"], self.report["frames"][frame]["source"]["png_sha256"])
                path = (*NATIVE, side)
                bank, vouched = self.reseal((CARRIER, path, record))
                self.assertEqual(pixel_witnesses(bank), pixel_witnesses(BANK))
                self.refused(bank, vouched, mismatch(pointer(CARRIER, (*path, "occurrence")), frame, neighbour))

    def test_provenance_timestamp_is_refused(self):
        """A provenance copy of an endpoint frame takes the preceding occurrence's timestamp: the cited
        forgery changes only ``/frames/1/screen/provenance/pts_ms``, from 200 to 0 [CITED: REVIEW.json of
        LOINTAKE_ANNOTATION_FREEZE_B5 at 77019886e, B5-SCREEN-TIMESTAMP]."""
        for frame, pts_ms, earlier in ((1, 200, 0), (2, 400, 200)):
            for name, copy in (("screen", SCREEN), ("source", SOURCE)):
                with self.subTest(frame=frame, copy=name):
                    path = ("frames", frame, *copy, "pts_ms")
                    bank, vouched = self.reseal((CARRIER, path, earlier))  # the frame source stays
                    self.refused(bank, vouched, mismatch(pointer(CARRIER, path), pts_ms, earlier))

    def test_well_typed_forged_values_are_refused(self):
        """A well-typed value is refused unless it is the annotated one: an endpoint, transition side, evidence,
        provenance copy or repeat fact of the cut-1 transition that is not its sealed record."""
        frames, boundary = self.report["frames"], self.report["boundaries"][0]
        before, after, change = frames[1]["source"], frames[2]["source"]["provenance"], ("frames", 1, "change")
        self.each_refused([
            (CARRIER, (*NATIVE, "before", "pts_ticks"), 0, 200),
            (CARRIER, (*NATIVE, "before", "pts"), frames[2]["source"]["pts"], before["pts"]),
            (CARRIER, (*NATIVE, "transition", "before"), {**before["provenance"], "label": "inferred"}, before["provenance"]),
            (CARRIER, (*NATIVE, "transition", "provenance"), {**after, "label": "inferred"}, after),
            (CARRIER, (*NATIVE, "evidence"), {**boundary["evidence"], "dirty_tiles": 15}, boundary["evidence"]),
            (CARRIER, ("frames", 1, *SCREEN, "label"), "inferred", "observed"),
            (CARRIER, ("frames", 1, "source", "duplicate_of"), None, 0),
            (CARRIER, ("frames", 2, "source", "duplicate_of"), 0, None),
            (CARRIER, change + ("exact_prior_occurrence",), 1, 0),
            (CARRIER, ("frames", 2, "change", "changed_pixels"), 0, "a positive integer"),
            (CARRIER, ("frames", 2, "change"), None, "a change record"),
        ])
        native = pointer(CARRIER, NATIVE)
        for path, forged, message in [
                ((*NATIVE, "before"), "sample-4", f"{native}/before: not a frame source record"),
                ((*NATIVE, "before", "provenance"), "observed",
                 f"{native}/before/provenance/frame_index: annotation 1, source None"),
                ((*NATIVE, "evidence"), True, f"{native}: not a boundary record")]:
            with self.subTest(coordinate=pointer(CARRIER, path)):
                bank, vouched = self.reseal((CARRIER, path, forged))
                self.refused(bank, vouched, message)

    def test_boolean_integer_coordinates_are_refused(self):
        """No boolean or float stands for an integer coordinate (B5-ORDINAL-TYPE, B5-BOUNDARY-ENDPOINT)."""
        segment, frame, native = f"{CUT}/segment.json", ("frames", 1), (*NATIVE, "before")
        index, moment = ("frame_index", True, 1), ("pts_ms", False, 200)
        copies = ((frame, (SOURCE, SCREEN, ELEMENT)), (native, (("provenance",),)), ((*NATIVE, "transition", "before"), ((),)))
        cases = [(CARRIER, base + copy + (field,), boolean, annotated)
                 for base, members in copies for copy in members for field, boolean, annotated in (index, moment, ("frame_index", False, 1))]
        cases += [
            (CARRIER, frame + ELEMENT + ("frame_index",), True, 1),
            (segment, ("ordinal",), True, 1), ("cut-0/segment.json", ("ordinal",), False, 0),
            (segment, ("epoch",), False, 0), (segment, ("samples", 1, "witness", "frame"), True, 1),
            (CARRIER, frame + ("source", "occurrence"), True, 1),
            (CARRIER, frame + ("source", "duplicate_of"), False, 0),
            (CARRIER, frame + ("change", "changed_pixels"), False, 0),
            (CARRIER, frame + ("change", "exact_prior_occurrence"), False, 0),
            (OTHER, ("frames", 2, "change", "changed_pixels"), True, "a positive integer"),
            (CARRIER, native + ("occurrence",), True, 1),
            (CARRIER, ("ocr", "observations", 0, "occurrence"), False, "an integer"),
            (CARRIER, (*NATIVE, "transition", "provenance", "pts_ms"), False, 400),
            (CARRIER, (*NATIVE, "evidence", "changed_pixels"), True, "an integer"),
            (CARRIER, native + ("duplicate_of",), False, 0), (CARRIER, native + ("pts_ticks",), 200.0, 200),
        ]
        self.each_refused(cases)
        typed = "occurrences: segment ordinals and frames must be integers"
        for path, forged, message in [
                (("epoch",), False, "epoch: must be an integer"),
                (("occurrences", 5, 1), True, typed), (("occurrences", 5, 2), True, typed),
                (("transitions", 1, 0), True, "transition 1: occurrences True and 6 are out of order"),
                (("repeat", 0), False, "repeat: occurrences False and 1 are not an equal-pixel repeat within one segment"),
                (("gap", "before"), False, "gap: the annotated gap is out of order")]:
            with self.subTest(annotation=path):
                altered = deepcopy(self.annotation)
                slot(altered, path, forged)
                self.refused(BANK, None, message, altered)
