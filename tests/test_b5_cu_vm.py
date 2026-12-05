"""Exercise the bounded Notepad transitions and the pinned pixel reader."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

from b5_host_fixtures import require_notepad_ocr

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
sys.path.insert(0, str(ROOT / "agents"))

from metaviewer_agents.perception.deps_lock import resolve_locked_component
from metaviewer_agents.perception.desk_computer_use import (
    DeskComputerUseRefused, Notepad, choices, drive, evidence_directory, goal_word, launcher_directory,
    planner_identity, run_notepad, vision_frame,
)


def notepad_frame(filename, body, toolbar="Open   Save   New"):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1280, 900), "white")
    draw = ImageDraw.Draw(image)
    glyphs = ImageFont.truetype(str(FIXTURE_FONT), 22)
    for xy, label in (((4, 1), filename), ((1010, 3), toolbar), ((4, 35), body)):
        draw.text(xy, label, font=glyphs, fill="black")
    pixels = image.tobytes()
    frame = {"format": "rgb24", "width": 1280, "height": 900,
             "sha256": hashlib.sha256(pixels).hexdigest()}
    return frame, pixels


def setUpModule():
    packages = {"visioncore", "vadapt", "wender"}
    original = {name: module for name, module in sys.modules.items()
                if name.split(".", 1)[0] in packages}

    def restore_component_modules():
        for name in tuple(sys.modules):
            if name.split(".", 1)[0] in packages and name not in original:
                del sys.modules[name]
        sys.modules.update(original)

    unittest.addModuleCleanup(restore_component_modules)


class DeskComputerUseTests(unittest.TestCase):
    def test_goal_only_accepts_a_supported_task(self):
        self.assertEqual(goal_word("Write the word ALFA in the editor and save."), "ALFA")
        with self.assertRaisesRegex(DeskComputerUseRefused, "single-word"):
            goal_word("Delete the document")

    def test_wrong_pixels_never_reach_ocr(self):
        vision = str(resolve_locked_component("vision-engine"))
        good = bytes(1280 * 900 * 3)
        changed = b"\x01" + good[1:]
        frame = {"format": "rgb24", "width": 1280, "height": 900,
                 "sha256": hashlib.sha256(good).hexdigest()}
        with (patch.object(sys, "path", [vision, *sys.path]),
              self.assertRaisesRegex(DeskComputerUseRefused, "verified desk pixels")):
            vision_frame(frame, changed, "ALFA", None, None)

    def test_vision_reads_the_regions_and_hashes_only_the_matching_guest_export(self):
        ocr = require_notepad_ocr(self, FIXTURE_FONT)
        vision = str(resolve_locked_component("vision-engine"))
        frame, pixels = notepad_frame("note.txt", "ALFA")
        observed = "ALFA"
        with patch.object(sys, "path", [vision, *sys.path]):
            verified = vision_frame(frame, pixels, "ALFA", observed, ocr)
            mismatched = vision_frame(frame, pixels, "ALFA", observed + "\n", ocr)
        self.assertTrue(verified.toolbar_visible)
        self.assertEqual((verified.filename, verified.body, verified.saved), ("note", "goal", True))
        self.assertEqual(verified.document_sha256, hashlib.sha256(observed.encode()).hexdigest())
        self.assertEqual(choices(mismatched, "save", 4), ())
        self.assertIsNone(mismatched.document_sha256)

    def test_toolbar_still_requires_all_three_labels(self):
        ocr = require_notepad_ocr(self, FIXTURE_FONT)
        vision = str(resolve_locked_component("vision-engine"))
        frame, pixels = notepad_frame("note.txt", "ALFA", toolbar="Open   Save")
        with patch.object(sys, "path", [vision, *sys.path]):
            observed = vision_frame(frame, pixels, "ALFA", "ALFA", ocr)
        self.assertFalse(observed.toolbar_visible)
        self.assertEqual(choices(observed, "save", 4), ())

    def test_evidence_directory_requires_owner_only_permissions_and_rejects_symlinks(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as scratch:
            root = Path(scratch)
            output = root / "evidence"
            output.mkdir(mode=0o700)
            self.assertEqual(evidence_directory(output), output)
            output.chmod(0o770)
            with self.assertRaisesRegex(DeskComputerUseRefused, "owner-only evidence directory"):
                evidence_directory(output)
            output.chmod(0o700)
            link = root / "link"
            link.symlink_to(output, target_is_directory=True)
            with self.assertRaisesRegex(DeskComputerUseRefused, "owner-only evidence directory"):
                evidence_directory(link)

    def test_persistent_evidence_refuses_owner_only_runtime_directories(self):
        for root in (Path("/dev/shm"), Path("/run/user") / str(os.getuid())):
            with self.subTest(root=root), tempfile.TemporaryDirectory(dir=root) as scratch:
                with self.assertRaisesRegex(DeskComputerUseRefused, "outside temporary storage"):
                    evidence_directory(Path(scratch))

    def test_launcher_refuses_a_group_writable_directory(self):
        with tempfile.TemporaryDirectory(dir=Path.home().resolve()) as scratch:
            self.assertEqual(launcher_directory(Path(scratch)), Path(scratch))
            Path(scratch).chmod(0o770)
            with self.assertRaisesRegex(DeskComputerUseRefused, "executable, canonical owner-only"):
                launcher_directory(Path(scratch))

    def test_planner_rejects_an_executable_below_a_group_writable_directory(self):
        with tempfile.TemporaryDirectory(dir=Path.home().resolve()) as scratch:
            directory = Path(scratch)
            planner = directory / "muse"
            planner.write_text("#!/bin/sh\nexit 0\n")
            planner.chmod(0o700)
            identity = planner_identity(planner)
            self.assertEqual(planner_identity(planner, expected=identity), identity)
            directory.chmod(0o770)
            with self.assertRaisesRegex(DeskComputerUseRefused, "owner-controlled path"):
                planner_identity(planner)

    def test_planner_refuses_replacement_after_host_preflight(self):
        with tempfile.TemporaryDirectory(dir=Path.home().resolve()) as scratch:
            planner = Path(scratch) / "muse"
            planner.write_text("#!/bin/sh\nexit 0\n")
            planner.chmod(0o700)
            identity = planner_identity(planner)
            replacement = planner.with_name("replacement")
            shutil.copy2(planner, replacement)
            replacement.replace(planner)
            with self.assertRaisesRegex(DeskComputerUseRefused, "owner-controlled path"):
                planner_identity(planner, expected=identity)

    def test_completion_requires_visual_body_and_saved_file(self):
        view = Notepad("a" * 64, True, "note", "goal", True)
        self.assertEqual(choices(view, "save", 4), ("done",))
        self.assertEqual(choices(Notepad(view.frame_sha256, True, "note", "goal", False), "save", 4), ())
        self.assertEqual(choices(Notepad(view.frame_sha256, True, "note", "other", True), "save", 4), ())

    def test_a_fresh_empty_editor_allows_filename_selection_with_unreadable_placeholder(self):
        empty = Notepad("a" * 64, True, "other", "empty", False)
        self.assertEqual(choices(empty, "focus", 0), ("select_filename",))
        self.assertEqual(choices(empty, "select_filename", 0), ("filename",))
        self.assertEqual(choices(empty, "filename", 0), ())
        occupied = Notepad(empty.frame_sha256, True, "other", "other", False)
        self.assertEqual(choices(occupied, "focus", 0), ())

    def test_state_changes_select_different_actions_and_link_their_frames(self):
        states = [("empty", "empty", False)] * 3 + [("note", "empty", False)] * 5 + [
            ("note", "goal", False), ("note", "goal", True)]
        views = [Notepad(f"{step:064x}", True, filename, body, saved)
                 for step, (filename, body, saved) in enumerate(states)]
        log, actions = [], []

        def act(step, action):
            event, intent = log[-1]
            self.assertEqual(event, "intent")
            self.assertEqual(intent["step"], step)
            self.assertEqual(intent["frame_sha256"], views[step].frame_sha256)
            actions.append(action)
            return f"proposal-{step}"

        final, pixels = drive("ALFA", lambda step: (views[step], bytes([step])), act,
                              lambda _, options: options[0]["id"],
                              lambda event, **fields: log.append((event, fields)))
        self.assertEqual((final, pixels), (views[-1], b"\x09"))
        self.assertEqual(actions, [{"op": "focus"}, {"op": "input", "keys": ["ctrl", "a"]},
                                   {"op": "input", "text": "note.txt"},
                                   *[{"op": "input", "keys": ["Tab"]}] * 4,
                                   {"op": "input", "text": "ALFA"}, {"op": "input", "keys": ["ctrl", "s"]}])
        self.assertEqual([row["frame_sha256"] for event, row in log if event == "delivery"],
                         [view.frame_sha256 for view in views[:-1]])

    def test_rejects_abstention_or_premature_done_before_any_keyboard_effect(self):
        for decision in ("abstain", "done"):
            with self.subTest(decision=decision):
                sent = []
                with self.assertRaises(DeskComputerUseRefused) as refused:
                    drive("ALFA", lambda _: (Notepad("a" * 64, True, "empty", "empty", False), b""),
                          lambda _, action: sent.append(action), lambda *_: decision, lambda *_, **__: None)
                self.assertEqual(refused.exception.code, "CU_VM_PLAN_REFUSED")
                if decision == "done":
                    self.assertRegex(str(refused.exception), "unavailable action")
                self.assertEqual(sent, [{"op": "focus"}])

    def test_consumed_wait_requires_a_new_planner_decision_without_repeating_wait(self):
        sent, offers = [], []

        def decide(_intent, options):
            offers.append([option["id"] for option in options])
            return "wait"

        with self.assertRaisesRegex(DeskComputerUseRefused, "unavailable action"):
            drive("ALFA", lambda _: (Notepad("a" * 64, True, "other", "empty", False), b""),
                  lambda _, action: sent.append(action), decide, lambda *_, **__: None)
        self.assertEqual(offers, [["select_filename", "wait"], ["select_filename"]])
        self.assertEqual(sent, [{"op": "focus"}])


class RunNotepadTests(unittest.TestCase):
    def setUp(self):
        ocr = require_notepad_ocr(self, FIXTURE_FONT)
        self.runtime = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.home().resolve())))
        output = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT)))
        self.png = output / "checked.png"
        self.log = output / "cu-vm.jsonl"
        planner = self.runtime / "muse"
        planner.write_text(f"#!{sys.executable}\n" + '''
import json
import os
from pathlib import Path
import sys

assert os.environ["MUSE_NO_AUTO_UPDATE"] == "1"
assert os.environ["MV_HOSTED"] == "1"
assert sys.argv[1:3] == ["exec", "--json"]
assert "--disable-shell" in sys.argv and "--image" not in sys.argv
schema = json.loads(Path(sys.argv[sys.argv.index("--output-schema") + 1]).read_text())
choice = schema["properties"]["id"]["enum"][0]
with Path(__file__).with_name("decisions").open("a") as log:
    log.write(choice + "\\n")
print(json.dumps({"payload_type": "run.output.delta", "payload": {"text": json.dumps({"id": choice})}}))
''', encoding="utf-8")
        planner.chmod(0o700)
        self.config = {"goal": "write the word ALFA in the editor and save", "planner": str(planner),
                       "planner_identity": planner_identity(planner), "launcher": str(self.runtime)}
        self.assertIsNotNone(ocr)
        self.enterContext(patch.dict(os.environ, {"G02_OCR": ocr}))
        self.enterContext(patch.object(sys, "path", list(sys.path)))
        self.frames = [notepad_frame("Untitled", ""), notepad_frame("note.txt", ""),
                       notepad_frame("note.txt", "ALFA")]

    def cycle(self, *, saved_document="ALFA"):
        actions = []

        def observe(_step):
            count = len(actions)
            frame, pixels = self.frames[0 if count < 3 else 1 if count < 8 else 2]
            return frame, pixels, saved_document if count == 9 else None

        def act(step, action):
            row = json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual((row["event"], row["step"], row["frame_sha256"]),
                             ("intent", step, observe(step)[0]["sha256"]))
            actions.append(action)
            return f"proposal-{step}"

        return run_notepad(self.config, self.log, self.png, observe, act), actions

    def test_hosted_launcher_runs_and_publishes_the_verified_pixels(self):
        from PIL import Image

        result, actions = self.cycle()
        self.assertEqual(actions[-2:], [{"op": "input", "text": "ALFA"}, {"op": "input", "keys": ["ctrl", "s"]}])
        self.assertEqual((self.runtime / "decisions").read_text().splitlines(),
                         ["select_filename", "filename", *["tab"] * 4, "type", "save", "done"])
        self.assertEqual(stat.S_IMODE(self.png.stat().st_mode), 0o600)
        with Image.open(self.png) as picture:
            self.assertEqual(picture.tobytes(), self.frames[-1][1])
        self.assertEqual(result["png_sha256"], hashlib.sha256(self.png.read_bytes()).hexdigest())
        self.assertEqual(result["frame_sha256"], self.frames[-1][0]["sha256"])
        self.assertEqual(result["document_sha256"], hashlib.sha256(b"ALFA").hexdigest())

    def test_visible_result_without_the_saved_export_refuses_completion(self):
        with self.assertRaises(DeskComputerUseRefused) as failure:
            self.cycle(saved_document=None)
        self.assertEqual(failure.exception.code, "CU_VM_CHECK_UNPROVED")
        self.assertFalse(self.png.exists())

    def test_png_leaf_symlink_refuses_without_overwriting_its_target(self):
        target = self.png.with_name("existing.png")
        target.write_bytes(b"existing evidence")
        self.png.symlink_to(target)
        with self.assertRaises(DeskComputerUseRefused) as failure:
            self.cycle()
        self.assertEqual(failure.exception.code, "CU_VM_EVIDENCE_REFUSED")
        self.assertTrue(self.png.is_symlink())
        self.assertEqual(target.read_bytes(), b"existing evidence")
