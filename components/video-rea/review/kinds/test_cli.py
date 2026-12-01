# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the quick command with owned media, witness and oracle fixtures."""

from contextlib import redirect_stderr
from hashlib import sha256
from importlib import import_module
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, sentinel

import numpy as np

from review.kinds import cli
from review.media import sample as local_media
from review.media import validate
from review.media.test_media import encode_movie, namespaced, write_png
from video_rea.expose import wire

HERE = Path(__file__).resolve().parent
OWNERS = {
    "face_centred": "review.pose_residuals.face_centred",
    "eye_symmetry": "review.pose_residuals.eye_symmetry",
    "plate_free": "review.contributors.plate_free",
    "gaze_on_target": "review.forward_ray.gaze_on_target",
    "contact_reads": "review.contact_pixels.contact_reads",
}


class ReviewCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.media = self.root / "media"
        self.questions = self.root / "questions.json"
        self.out = self.root / "review.json"
        self.facts = self.root / "facts"
        self.facts.mkdir()
        self.pin = self.facts / "0001.json"
        self.pin.write_bytes(b'{"frame":1}\n')
        self.reader = self.root / "view.py"
        self.reader.write_text("raise AssertionError('the stub owner must not import this file')\n")
        self.providers = None, None
        self.stderr = ""

    def pictures(self, frames, *, film=None, crop=None, shots=None):
        rows = []
        for number, pixels in frames:
            height, width, _ = pixels.shape
            write_png(self.media / f"{number:04d}.png", width, height,
                      lambda x, y: pixels[y, x])
            rows.append({"frame": number, "box": crop})
        (self.media / local_media.GATE_FILE).write_bytes(wire.encode({
            "schema": local_media.GATE_SCHEMA, "film": film or [width, height], "frames": rows,
        }))
        numbers = sorted(n for n, _ in frames)
        if shots is None:
            shots = [{"id": "fixture", "frames": [numbers[0], numbers[-1]]}]
        (self.media / "SHOTS.json").write_bytes(wire.encode({"shots": shots}))

    def request(self, *rows):
        self.questions.write_bytes(wire.encode({
            "schema": "rea.review.questions.v0", "questions": list(rows),
        }))

    def question(self, kind="plate_free", first=1, last=None, shots=("fixture",), **params):
        return {"id": kind, "kind": kind, "frames": [first, first if last is None else last],
                "shots": list(shots), "params": params}

    def argv(self, *, level="quick", with_inputs=True, media=None):
        options = ["review", "--media", str(media or self.media), "--questions", str(self.questions),
                   "--level", level, "--out", str(self.out)]
        if with_inputs:
            options += ["--facts", str(self.facts), "--view", str(self.reader)]
        return options

    def binder(self, facts_dir, view_path, rasters):
        self.assertEqual((facts_dir, view_path), (self.facts, self.reader))
        self.rasters = rasters
        facts, view = self.providers
        pins = getattr(facts, "pins", {})
        facts = facts if facts is not None else sentinel.owned_facts
        # The provider owns bytes for both inputs. Do not patch publication or reopen.
        facts.pins = {**pins, str(self.pin): sha256(self.pin.read_bytes()).hexdigest(),
                      str(self.reader): sha256(self.reader.read_bytes()).hexdigest()}
        return facts, view

    def invoke(self, **options):
        with patch.object(cli.recorded_gate, "load_inputs", side_effect=self.binder):
            return self.call(self.argv(**options))

    def call(self, argv):
        with redirect_stderr(io.StringIO()) as stderr:
            rc = cli.main(argv)
        self.stderr = stderr.getvalue()
        return rc

    def reopened(self, *, with_inputs=True, media=None):
        with patch.object(cli.recorded_gate, "load_inputs", side_effect=self.binder):
            return cli.verify_receipt(self.out, media=media or self.media, questions=self.questions,
                                      facts=self.facts if with_inputs else None,
                                      view=self.reader if with_inputs else None)

    def executable(self, argv):
        return subprocess.run([str(HERE / "rea"), *argv], cwd=self.root, capture_output=True,
                              text=True, timeout=10)

    def fake_row(self, frames, _facts, _view, params):
        number, _pixels = frames[0]
        return {"id": params["id"], "verdict": "pass", "confidence": 1.0,
                "reason": "The fixture mark is where expected, pixel vérifié.",
                "facts_crosscheck": [],
                "evidence": [{"frame": number, "bbox": [1, 0, 3, 2], "metric": "fixture_mark",
                              "value": 4.0, "threshold": 4.0, "image": ""}]}

    def small(self, *, crop=None, shots=None):
        image = np.arange(60, dtype=np.uint8).reshape(4, 5, 3)
        self.pictures([(2, image), (1, image)], film=[12, 9] if crop else None,
                      crop=crop, shots=shots)
        self.request(self.question(first=1, last=2))
        return image

    def fake_pass(self):
        self.small()
        with patch.object(import_module("review.kinds.plate_free"), "evaluate", self.fake_row):
            self.assertEqual(self.invoke(), 0, self.stderr)
        return self.reopened()

    def test_documented_options_and_encoded_crop(self):
        image = self.small(crop=[3, 2, 8, 6])
        with patch.object(import_module("review.kinds.plate_free"), "evaluate",
                          side_effect=self.fake_row) as evaluator:
            self.assertEqual(self.invoke(), 0, self.stderr)
        frames, facts, view, params = evaluator.call_args.args
        self.assertEqual(self.rasters, {1: (12, 9, (3, 2, 8, 6)), 2: (12, 9, (3, 2, 8, 6))})
        self.assertEqual(tuple(number for number, _ in frames), (1, 2))
        for _, rgb in frames:
            self.assertEqual(rgb.dtype, np.uint8)
            self.assertEqual(rgb.shape, (4, 5, 3))
            self.assertTrue(np.array_equal(rgb, image))
        self.assertIs(facts, sentinel.owned_facts)
        self.assertIsNone(view)
        self.assertEqual(params, {"id": "plate_free", "origin": "fixture"})
        document = self.reopened()
        self.assertEqual((document["schema"], document["level"], document["verdict"]),
                         ("rea.review.result.v0", "quick", "pass"))
        row = document["results"][0]["evidence"][0]
        path = self.out.parent / row["image"]
        self.assertEqual(local_media._ihdr(path.read_bytes(), path)[:2], (2, 2))
        self.assertEqual(local_media._decode_png(path.read_bytes(), path),
                         image[0:2, 1:3].tobytes())

    def test_finalized_mp4_reopens_its_bytes_and_rgb_crop(self):
        if not namespaced():
            # The accepted source decoder requires the same procfs witness
            # as source/tests/run_scoped.sh. Keep its temporary files here.
            child = subprocess.run(
                ["bash", "-c",
                 'exec unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child '
                 '-- env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 "$@" 9</proc',
                 "review-media", sys.executable, "-B", "-m", "unittest", self.id()],
                env=dict(os.environ, TMPDIR=str(self.root)), capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(child.returncode, 0, child.stderr)
            return
        image = self.small()
        for number in (1, 2):
            (self.root / f"f{number}.png").hardlink_to(self.media / f"{number:04d}.png")
        (self.root / "SHOTS.json").write_bytes((self.media / "SHOTS.json").read_bytes())
        movie = encode_movie(self.root, self.root / "take.mp4", "ultrafast", "owned quick fixture")
        with (patch.object(tempfile, "tempdir", str(self.root)),
              patch.object(import_module("review.kinds.plate_free"), "evaluate", self.fake_row)):
            self.assertEqual(self.invoke(media=movie), 0, self.stderr)
            document = self.reopened(media=movie)
        self.assertEqual(document["inputs"]["media_sha256"], sha256(movie.read_bytes()).hexdigest())
        row = document["results"][0]["evidence"][0]
        path = self.out.parent / row["image"]
        self.assertEqual(local_media._decode_png(path.read_bytes(), path),
                         image[0:2, 1:3].tobytes())

    def test_only_the_requested_module_is_imported_and_called(self):
        self.small()
        requested = "review.kinds.plate_free"
        owner = import_module(OWNERS["plate_free"])

        def guarded_import(name):
            self.assertEqual(name, requested)
            return import_module(name)

        with patch.object(cli, "import_module", side_effect=guarded_import) as importer:
            with patch.object(owner, "evaluate", side_effect=self.fake_row) as evaluator:
                self.assertEqual(self.invoke(), 0, self.stderr)
        importer.assert_called_once_with(requested)
        evaluator.assert_called_once()

    def test_kind_wrappers_forward_to_the_exact_accepted_owner(self):
        for kind, owner in OWNERS.items():
            with self.subTest(kind=kind):
                objects = sentinel.frames, sentinel.facts, sentinel.view, sentinel.params
                module = import_module(f"review.kinds.{kind}")
                with patch.object(import_module(owner), "evaluate", return_value=sentinel.row) as evaluator:
                    self.assertIs(module.evaluate(*objects), sentinel.row)
                evaluator.assert_called_once_with(*objects)

    def test_kind_positives_and_failing_negatives(self):
        from review.contributors import test_final_pixels as plate
        from review.contact_pixels import test_contact_pixels as contact
        from review.forward_ray import test_forward_ray as gaze
        from review.pose_residuals import test_residuals as pose

        def posed(**changes):
            scene = pose.Scene(number=1, **changes)
            return [(1, pose.rgb())], pose.Facts((scene,)), pose.view_of(scene), {}

        def composited(foreign):
            beauty, index, visible = plate.small_scene()
            if foreign:
                x, y = plate.box_pixels(plate.SMALL_BOX)[0]
                index[y][x] = max(plate.QUESTION["allowed_ids"]) + 100
            passes = plate.Passes({1: visible}, {1: index},
                                  bound=plate.bindings(1, plate.SMALL_WIDTH, plate.SMALL_HEIGHT))
            passes.pin_beauty([(1, beauty)])
            return [(1, np.array(beauty, dtype=np.uint8))], passes, None, dict(plate.QUESTION)

        def aimed(off_axis):
            lane = gaze.write_lane(self.root / f"aim-{off_axis}")
            facts, view = gaze.load(lane)
            target = (gaze.AXIS_PIXEL[0] + 8, gaze.AXIS_PIXEL[1]) if off_axis else gaze.AXIS_PIXEL
            return [(1, gaze.render(target_px=target))], facts, view, gaze.question()

        def touched(moves):
            frames, facts, view = contact.declared(
                contact=contact.CAP_AT_CONTACT if moves else contact.CAP_BEFORE)
            first, before = frames[0]
            last, _ = frames[-1]
            return [(n, before) for n in range(first, last)] + frames[-1:], facts, view, contact.question()

        fixtures = {
            "face_centred": (lambda: posed(), lambda: posed(visor_rotate_deg=12.0)),
            "eye_symmetry": (lambda: posed(), lambda: posed(left_lens_lateral_m=-0.050)),
            "plate_free": (lambda: composited(False), lambda: composited(True)),
            "gaze_on_target": (lambda: aimed(False), lambda: aimed(True)),
            "contact_reads": (lambda: touched(True), lambda: touched(False)),
        }
        for kind, pair in fixtures.items():
            for rc, fixture in enumerate(pair):
                with self.subTest(kind=kind, rc=rc):
                    frames, facts, view, params = fixture()
                    params = {k: v for k, v in params.items() if k not in {"id", "kind"}}
                    self.providers = facts, view
                    self.out = self.root / f"{kind}-{rc}.json"
                    self.pictures(frames)
                    self.request(self.question(kind, frames[0][0], frames[-1][0], **params))
                    self.assertEqual(self.invoke(), rc, self.stderr)
                    document = self.reopened()
                    row = document["results"][0]
                    self.assertEqual((row["id"], row["verdict"]), (kind, ("pass", "fail")[rc]),
                                     row["reason"])
                    self.assertTrue(row["evidence"])
                    if kind != "plate_free" and rc == 0:
                        self.assertTrue(row["facts_crosscheck"])

    def test_recorded_witness_admits_its_pins_and_absence_refuses(self):
        from review.recorded_gate import test_binding as recorded

        lane = recorded.Fixture(self.root / "lane", frames=(1,))
        self.facts, self.reader = lane.root, Path(recorded.RECORDED_VIEW)
        self.pictures([(1, np.full((recorded.FILM[1], recorded.FILM[0], 3), 31, dtype=np.uint8))])
        self.request(self.question())
        self.assertEqual(self.call(self.argv()), 3)
        self.assertIn("witness_absent", self.stderr)
        self.assertFalse(self.out.exists())

        witness = self.root / "witness.json"
        witness.write_bytes(wire.encode(recorded.witness_document(lane)))
        producer_hash = sha256(lane.producer_path.read_bytes()).hexdigest()
        argv = self.argv() + ["--witness", str(witness), "--fixture",
                              "--calibrated", lane.producer_name, producer_hash]
        witnessed = [*argv, "--recording", lane.producer_name, producer_hash]
        with patch.object(import_module("review.kinds.plate_free"), "evaluate", self.fake_row):
            bad_recording = [*argv, "--recording", lane.producer_name, "0" * 64]
            self.assertEqual(self.call(bad_recording), 3)
            self.assertIn("producer_mismatch", self.stderr)
            self.assertFalse(self.out.exists())
            self.assertEqual(self.call(witnessed), 0, self.stderr)
        document = json.loads(self.out.read_bytes())
        journal = wire.loads((self.out.parent / document["receipt"]["journal"]).read_bytes())
        self.assertEqual(journal["facts_pins"][str(witness)], sha256(witness.read_bytes()).hexdigest())
        witness.write_bytes(witness.read_bytes() + b"\n")
        self.assertEqual(self.call(witnessed), 3)
        self.assertIn("facts pin", self.stderr)

    def test_executable_passes_real_witness_and_refuses_withdrawal(self):
        from review.forward_ray import test_forward_ray as gaze
        from review.recorded_gate import test_binding as recorded

        lane = recorded.Fixture(self.root / "lane", frames=(1,), layout="snapshots")
        gaze.write_lane(lane.root, eyes=gaze.eyes_document(drop=("Left",)))
        self.facts, self.reader = lane.root, recorded.RECORDED_VIEW
        snapshot = json.loads((lane.root / "snapshots.jsonl").read_bytes())
        witness = self.root / "witness.json"
        witness.write_bytes(wire.encode(recorded.witness_document(
            lane, poses={(1, "eye_right"): snapshot["views"][gaze.RIGHT_VIEW]},
            cameras={"eye_right": gaze.RIGHT_VIEW})))
        digest = sha256(lane.producer_path.read_bytes()).hexdigest()
        identity = {"name": lane.producer_name, "sha256": digest}
        params = gaze.question()
        params.pop("id")
        params.pop("kind")
        self.request(self.question("gaze_on_target", **params))
        self.pictures([(1, gaze.render())])
        fixture_options = ["--fixture", "--calibrated", lane.producer_name, digest]
        witness_option = ["--witness", str(witness)]
        result = self.executable([*self.argv(), *fixture_options, *witness_option])
        self.assertEqual(result.returncode, 0, result.stderr)

        original_out = self.out
        reopen_inputs = dict(media=self.media, questions=self.questions, facts=self.facts,
                             view=self.reader, fixture=True, calibrated=identity)
        document = cli.verify_receipt(original_out, **reopen_inputs, witness=witness)
        self.assertEqual(document["verdict"], "pass")
        row, = document["results"]
        self.assertEqual((row["id"], row["verdict"]), ("gaze_on_target", "pass"))
        self.assertTrue(row["evidence"])
        self.assertTrue(row["facts_crosscheck"])
        with self.assertRaisesRegex(validate.ContractRefused, "source paths"):
            cli.verify_receipt(original_out, **reopen_inputs)

        original_result = original_out.read_bytes()
        receipt = document.pop("receipt")
        journal_path = original_out.parent / receipt["journal"]
        journal = wire.loads(journal_path.read_bytes())
        self.assertEqual(journal["facts_pins"].pop(str(witness)),
                         sha256(witness.read_bytes()).hexdigest())
        document["inputs"]["facts_sha256"] = wire.digest(journal["facts_pins"])
        receipt["sha256_of_this_file_without_receipt"] = wire.digest(document)
        forged_journal = journal_path.with_name(f"journal-{wire.digest(journal)}.json")
        forged_journal.write_bytes(wire.encode(journal))
        receipt["journal"] = forged_journal.relative_to(original_out.parent).as_posix()
        document["receipt"] = receipt
        original_out.write_bytes(wire.encode(document))
        with self.assertRaisesRegex(validate.ContractRefused, "recorded gate pin .*witness.json"):
            cli.verify_receipt(original_out, **reopen_inputs, witness=witness)
        original_out.write_bytes(original_result)

        self.out = self.root / "withdrawn.json"
        result = self.executable([*self.argv(), *fixture_options])
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("witness_absent", result.stderr)
        self.assertFalse(self.out.exists())
        self.assertFalse(cli._evidence_root(self.out).exists())

        self.pictures([(1, gaze.render(target_px=(gaze.AXIS_PIXEL[0] + 8, gaze.AXIS_PIXEL[1])))])
        result = self.executable([*self.argv(), *fixture_options, *witness_option])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(self.out.read_bytes())["verdict"], "fail")

    def test_executable_refuses_gaze_evaluator_crashes_without_a_result(self):
        self.small()
        for eye_side in ([], {}):
            with self.subTest(eye_side=eye_side):
                self.request(self.question("gaze_on_target", eye_side=eye_side))
                result = self.executable(self.argv(with_inputs=False))
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn("oracle_error: gaze_on_target", result.stderr)
                self.assertIn("TypeError", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(self.out.exists())
                self.assertFalse(cli._evidence_root(self.out).exists())

    def test_shot_aliases_boundaries_and_disjoint_coverage(self):
        self.small(shots=[{"name": "First", "frame_range_inclusive": [1, 1]},
                          {"name": "Second", "frame_range_inclusive": [2, 2]}])
        with patch.object(import_module("review.kinds.plate_free"), "evaluate",
                          side_effect=self.fake_row) as evaluate:
            self.request(self.question(first=2, shots=("Second",)))
            self.assertEqual(self.invoke(), 0, self.stderr)
            self.assertEqual(tuple(n for n, _ in evaluate.call_args.args[0]), (2,))
            self.out = self.root / "both.json"
            self.request(self.question(first=1, last=2, shots=("Second", "First")))
            self.assertEqual(self.invoke(), 0, self.stderr)
            self.assertEqual(tuple(n for n, _ in evaluate.call_args.args[0]), (1, 2))
        (self.media / "0002.png").rename(self.media / "0003.png")
        self.small(shots=[{"id": "a", "frames": [1, 1]}, {"id": "c", "frames": [3, 3]}])
        self.out = self.root / "gap.json"
        self.request(self.question(first=1, last=3, shots=("a", "c")))
        self.assertEqual(self.invoke(), 3)
        self.assertIn("shot_range", self.stderr)
        self.assertFalse(self.out.exists())

    def test_disjoint_questions_journal_the_exact_sampled_ordinals(self):
        image = np.zeros((4, 5, 3), dtype=np.uint8)
        self.pictures([(3, image), (1, image)],
                      shots=[{"id": "early", "frames": [1, 1]}, {"id": "late", "frames": [3, 3]}])
        self.request(dict(self.question(first=1, shots=("early",)), id="early"),
                     dict(self.question(first=3, shots=("late",)), id="late"))
        with patch.object(import_module("review.kinds.plate_free"), "evaluate", self.fake_row):
            self.assertEqual(self.invoke(), 0, self.stderr)
        doc = self.reopened()
        journal = wire.loads((self.out.parent / doc["receipt"]["journal"]).read_bytes())
        self.assertEqual(journal["frames"], [1, 3])
        self.assertEqual([row["evidence"][0]["frame"] for row in doc["results"]], [1, 3])

    def test_duplicate_id_reversed_range_unknown_shot_and_escape_refuse(self):
        self.small(shots=[{"id": "fixture", "frames": [1, 1]}])
        cases = [
            ("duplicate_id", [self.question()] * 2),
            ("range_reversed", [self.question(first=2, last=1)]),
            ("shot_absent", [self.question(shots=("unknown",))]),
            ("shot_range", [self.question(last=2)]),
        ]
        for error, questions in cases:
            with self.subTest(error=error):
                self.request(*questions)
                with patch.object(cli, "_evaluate") as evaluator:
                    self.assertEqual(self.invoke(), 3)
                evaluator.assert_not_called()
                self.assertIn(error, self.stderr)
                self.assertFalse(self.out.exists())

    def test_gate_and_evidence_outside_crop_refuse(self):
        self.small(crop=[3, 2, 8, 6])
        gate = self.media / local_media.GATE_FILE
        record = wire.loads(gate.read_bytes())
        for error, rows in (
            ("gate_invalid", [{"frame": 1, "box": [3, 2, 13, 6]}]),
            ("crop_duplicate", [record["frames"][0]] * 2),
        ):
            with self.subTest(error=error):
                gate.write_bytes(wire.encode(dict(record, frames=rows)))
                self.assertEqual(self.invoke(), 3)
                self.assertIn(error, self.stderr)

        gate.write_bytes(wire.encode(record))

        def outside(*args):
            row = self.fake_row(*args)
            row["evidence"][0]["bbox"] = [0, 0, 6, 4]
            return row

        with patch.object(import_module("review.kinds.plate_free"), "evaluate", side_effect=outside):
            self.assertEqual(self.invoke(), 3)
        self.assertIn("evidence_bbox", self.stderr)
        self.assertFalse(self.out.exists())

    def test_crops_and_journal_are_written_and_reopened_before_result(self):
        self.small()
        original_write, original_link = cli._write, cli.os.link
        writes = []

        def observe_write(path, data):
            self.assertFalse(self.out.exists())
            writes.append(path)
            original_write(path, data)

        def observe_link(staged, out):
            self.assertEqual(out, self.out)
            doc = wire.loads(staged.read_bytes())
            self.assertTrue((out.parent / doc["receipt"]["journal"]).is_file())
            self.assertTrue((out.parent / doc["results"][0]["evidence"][0]["image"]).is_file())
            original_link(staged, out)

        with (patch.object(cli, "_write", side_effect=observe_write),
              patch.object(cli.os, "link", side_effect=observe_link),
              patch.object(import_module("review.kinds.plate_free"), "evaluate", self.fake_row)):
            self.assertEqual(self.invoke(), 0, self.stderr)
        self.assertEqual([path.suffix for path in writes], [".png", ".json", ""])
        original = self.out.read_bytes()
        self.assertEqual(self.invoke(), 3)
        self.assertIn("output_exists", self.stderr)
        self.assertEqual(self.out.read_bytes(), original)

    def test_independent_wire_hash_and_input_pins(self):
        document = self.fake_pass()
        body = dict(document)
        receipt = body.pop("receipt")
        independently = (json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                    allow_nan=False) + "\n").encode("utf-8")
        self.assertEqual(sha256(independently).hexdigest(),
                         receipt["sha256_of_this_file_without_receipt"])
        inputs = body["inputs"]
        self.assertEqual(sha256(self.questions.read_bytes()).hexdigest(), inputs["questions_sha256"])
        media_digest, _ = local_media.media_info(self.media, (1, 2))
        self.assertEqual(media_digest, inputs["media_sha256"])
        journal = wire.loads((self.out.parent / receipt["journal"]).read_bytes())
        self.assertEqual(wire.digest(journal["facts_pins"]), inputs["facts_sha256"])
        for path, digest in journal["facts_pins"].items():
            self.assertEqual(sha256(Path(path).read_bytes()).hexdigest(), digest)
        for path, digest in journal["crops"].items():
            self.assertEqual(sha256((self.out.parent / path).read_bytes()).hexdigest(), digest)

    def test_wrong_kind_mixed_with_valid_cannot_pass(self):
        self.small()
        bad = self.question("unimplemented_kind")
        self.request(self.question(), bad)
        self.assertEqual(self.invoke(), 3)
        self.assertIn("questions_invalid", self.stderr)
        self.assertFalse(self.out.exists())

        self.request(self.question(), self.question("face_centred"))

        def missing(name):
            if name == "review.kinds.face_centred":
                raise ModuleNotFoundError(name)
            return import_module(name)

        with (patch.object(cli, "import_module", side_effect=missing),
              patch.object(import_module("review.kinds.plate_free"), "evaluate",
                           side_effect=self.fake_row) as good):
            self.assertEqual(self.invoke(), 3)
        good.assert_called_once()
        self.assertIn("kind_missing", self.stderr)
        self.assertFalse(self.out.exists())

    def test_altered_crop_missing_crop_and_stale_receipt_cannot_pass(self):
        doc = self.fake_pass()
        row = doc["results"][0]["evidence"][0]
        crop = self.out.parent / row["image"]
        original = crop.read_bytes()
        write_png(crop, 2, 2, lambda x, y: (0, 0, 0))
        with self.assertRaisesRegex(validate.ContractRefused, "crop hashes"):
            self.reopened()
        self.assertEqual(self.invoke(), 3)
        crop.unlink()
        self.assertEqual(self.invoke(), 3)
        self.assertIn(str(crop), self.stderr)
        crop.write_bytes(original)

        for field, path in (
            ("questions_sha256", self.questions),
            ("media_sha256", self.media / "0001.png"),
            ("shots", self.media / "SHOTS.json"),
            ("facts pin", self.pin),
            ("facts pin", self.reader),
        ):
            with self.subTest(field=field, path=path):
                data = path.read_bytes()
                if path.suffix == ".png":
                    write_png(path, 5, 4, lambda x, y: (10, 20, 30))
                else:
                    path.write_bytes(data + b"\n")
                self.assertEqual(self.invoke(), 3)
                self.assertIn(field, self.stderr)
                path.write_bytes(data)

        doc["receipt"]["sha256_of_this_file_without_receipt"] = "0" * 64
        self.out.write_bytes(wire.encode(doc))
        self.assertEqual(self.invoke(), 3)
        self.assertIn("sha256_of_this_file_without_receipt", self.stderr)

    def test_rehashed_altered_crop_disagrees_with_reopened_media(self):
        doc = self.fake_pass()
        image = doc["results"][0]["evidence"][0]["image"]
        crop = self.out.parent / image
        write_png(crop, 2, 2, lambda x, y: (0, 0, 0))
        journal_path = self.out.parent / doc["receipt"]["journal"]
        journal = wire.loads(journal_path.read_bytes())
        journal["crops"][image] = sha256(crop.read_bytes()).hexdigest()
        new_path = journal_path.with_name(f"journal-{wire.digest(journal)}.json")
        new_path.write_bytes(wire.encode(journal))
        doc["receipt"]["journal"] = new_path.relative_to(self.out.parent).as_posix()
        self.out.write_bytes(wire.encode(doc))
        self.assertEqual(self.invoke(), 3)
        self.assertIn("crop pixels", self.stderr)

    def test_changed_input_before_publication_leaves_no_result(self):
        self.small()
        original_write = cli._write

        def change_media(path, data):
            original_write(path, data)
            if path.name.startswith("journal-"):
                write_png(self.media / "0001.png", 5, 4, lambda x, y: (0, 0, 0))

        with (patch.object(cli, "_write", side_effect=change_media),
              patch.object(import_module("review.kinds.plate_free"), "evaluate", self.fake_row)):
            self.assertEqual(self.invoke(), 3)
        self.assertIn("media_sha256", self.stderr)
        self.assertFalse(self.out.exists())
        self.assertFalse(cli._evidence_root(self.out).exists())

    def test_selected_rgb_budget_refuses_before_decoding(self):
        image = self.small()
        exact_budget = image.nbytes * 2
        with (patch.object(cli.bounded, "MAX_DECODED", exact_budget),
              patch.object(import_module("review.kinds.plate_free"), "evaluate", self.fake_row)):
            self.assertEqual(self.invoke(), 0, self.stderr)
        self.out = self.root / "over-budget.json"
        with (patch.object(cli.bounded, "MAX_DECODED", exact_budget - 1),
              patch.object(cli.media_gate or local_media, "sample") as sample):
            self.assertEqual(self.invoke(), 3)
        sample.assert_not_called()
        self.assertIn("decoded_bytes_limit", self.stderr)
        self.assertFalse(self.out.exists())

    def test_refused_seat_cannot_be_credited_by_a_rehashed_pass(self):
        doc = self.fake_pass()
        doc["refusals"] = [{"seat": "vision_pool", "literal": "LIVE_EXECUTION_PARKED"}]
        doc["receipt"]["sha256_of_this_file_without_receipt"] = wire.digest(
            {key: value for key, value in doc.items() if key != "receipt"})
        self.out.write_bytes(wire.encode(doc))
        self.assertEqual(self.invoke(), 3)
        self.assertIn("refusal_credited", self.stderr)

    def test_usage_unknown_and_live_exit_codes_never_return_pending(self):
        self.assertEqual(self.call(["review"]), 2)
        with patch.object(cli, "_read_json_bytes", side_effect=AssertionError("read before refusal")):
            for options, seat in (({"level": "full"}, "full"), ({"media": "rtsp://fixture"}, "media"),
                                  ({"media": "http://fixture"}, "media"),
                                  ({"media": "/dev/video0"}, "media")):
                with self.subTest(options=options):
                    self.assertEqual(self.invoke(**options), 5)
                    self.assertEqual(json.loads(self.stderr)["refusals"],
                                     [{"seat": seat, "literal": "LIVE_EXECUTION_PARKED"}])
                    self.assertFalse(self.out.exists())

        self.small()
        for question, refused in (
            (self.question("face_readable"), "face_readable"),
            (self.question(origin="live"), "plate_free"),
            (self.question(url="rtsp://fixture"), "plate_free"),
        ):
            with self.subTest(question=question):
                self.request(question)
                self.assertEqual(self.invoke(), 5)
                self.assertEqual(json.loads(self.stderr)["refusals"],
                                 [{"seat": refused, "literal": "LIVE_EXECUTION_PARKED"}])
                self.assertFalse(self.out.exists())

        self.request(self.question())
        self.assertEqual(self.invoke(with_inputs=False), 3)
        self.assertEqual(self.reopened(with_inputs=False)["verdict"], "incomplete")

    def test_executable_works_outside_repository_cwd(self):
        result = self.executable(self.argv(level="full"))
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertEqual(json.loads(result.stderr)["refusals"],
                         [{"seat": "full", "literal": "LIVE_EXECUTION_PARKED"}])
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
