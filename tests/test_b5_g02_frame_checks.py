"""Frame, save and refusal checks of docs/b5/G02_RUN.sh, exercised without a desk.

The live runner is a bash heredoc. These tests extract its imports, constants and
reviewed helpers from the tracked script and drive them over real frames on the
capture tmpfs and real journal records, so the frame-open refusal, the saved-note
gate, the takeover correlation, the post-release capture binding, the
restored-delivery settle, the guardian recovery shape and the settle are observed
rather than described. No test here opens a desk, boots a VM or touches an
installed service.

Set ``G02_RUNNER_UNDER_TEST`` to another revision's script to replay the same
cases against it. The fail-before/pass-after pair is one command:

    git show <parent>:docs/b5/G02_RUN.sh > "$G02_STATE/parent-G02_RUN.sh"
    G02_RUNNER_UNDER_TEST="$G02_STATE/parent-G02_RUN.sh" \
        python3 -m unittest tests.test_b5_g02_frame_checks
"""

import ast
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
RUNNER = REPO / "docs" / "b5" / "G02_RUN.sh"
for _entry in (REPO / "daemon-adapter" / "tools", REPO / "daemon-adapter" / "internal" / "headless"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))
SHM = Path("/dev/shm")
FRAME_BYTES = 1280 * 900 * 3
CAPSULE = "desk-" + "a" * 32
TARGET = {"capsule_id": CAPSULE, "incarnation": "inc-0001"}
RELEASE = "e" * 64
# Stands in for daemon-adapter/tools/b5_desk_driver.py at the argv path the
# runner builds, so the emitted stop is executed without a private Tools server.
STUB_DRIVER = '''"""Synthetic desk driver for the runner boundary checks."""
import json
from pathlib import Path
import sys

args = sys.argv[1:]
run_id = args[args.index("--run-id") + 1]
ledger = Path(args[args.index("--live-lines") + 1])
release = "e" * 64
row = {"event": "END", "at": "2026-12-03T00:00:00Z", "front": "MAIN", "what": "SCALER-B5",
       "run": run_id, "resource": "vm-desk:notepad-vm", "rc": 0, "status": "retired",
       "release_receipt": release}
with ledger.open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(row, sort_keys=True) + "\\n")
print(json.dumps({"run": run_id, "outcome": "stopped", "release_receipt": release}, sort_keys=True))
'''
KEPT_FUNCTIONS = (
    "fail", "refusal_document", "require", "json_record", "decode", "run", "read_owned", "read_private", "write_private", "call",
    "frame_payload", "read_notepad_region", "note_observation", "saved_note", "last_core_record",
    "role_switch_receipt", "emulate_ui_switch", "operator_switch", "prepare_editor", "restored_handoff",
    "joined_release", "require_cu_vm_custody", "cleanup_cycle", "settle_unopened", "guardian_recovery",
    "private_preflight", "runner_error",
    "released_note", "verified_note", "retain_note", "retain_restored_delivery", "restored_handoff",
    "capture_directory", "capture_ring", "publication_mode", "run_cu_vm",
)


def runner_body(path):
    """Return the Python heredoc body of the tracked bash runner."""
    text = Path(path).read_text(encoding="utf-8")
    start = text.index("<<'PY'\n") + len("<<'PY'\n")
    body = []
    for line in text[start:].splitlines(keepends=True):
        if line.rstrip("\n") == "PY":
            break
        body.append(line)
    return "".join(body)


def load_runner(path):
    """Execute the runner's imports, upper-case constants and reviewed helpers.

    The module half of the script reads its attach environment and opens a desk,
    so nothing else from it is compiled here.
    """
    tree = ast.parse(runner_body(path))
    kept = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            kept.append(node)
        elif isinstance(node, ast.Assign) and all(
                isinstance(target, ast.Name) and target.id.isupper() for target in node.targets):
            kept.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in KEPT_FUNCTIONS:
            kept.append(node)
        elif isinstance(node, ast.ClassDef) and node.name in {"DeferredRefusal", "StepRefusal"}:
            kept.append(node)
    module = ast.fix_missing_locations(ast.Module(body=kept, type_ignores=[]))
    namespace = {"__name__": "g02_runner_under_test"}
    exec(compile(module, str(path), "exec"), namespace)
    return namespace


class RunnerCase(unittest.TestCase):
    """Load the runner helpers and own one capture directory on the tmpfs."""

    def setUp(self):
        if not SHM.is_dir():
            self.fail("the capture tmpfs used by the desk is absent")
        self.source = Path(os.environ.get("G02_RUNNER_UNDER_TEST") or RUNNER)
        self.enterContext(patch.object(sys, "argv", ["-", str(self.source)]))
        self.namespace = load_runner(self.source)
        self.root = Path(tempfile.mkdtemp(prefix="g02-frame-checks-", dir=str(SHM)))
        self.addCleanup(shutil.rmtree, str(self.root), True)

    def frame(self, tag, name=None):
        """Publish one full RGB24 capture and return its public frame record."""
        pixels = bytes([tag]) * FRAME_BYTES
        path = self.root / (name or f"guest-frame-{tag:02x}.rgb")
        path.write_bytes(pixels)
        path.chmod(0o600)
        return {"path": str(path), "sha256": hashlib.sha256(pixels).hexdigest(),
                "format": "rgb24", "width": 1280, "height": 900}, pixels

    def refusal(self, frame):
        with self.assertRaises(SystemExit) as caught:
            self.namespace["frame_payload"]({"frame": frame})
        return str(caught.exception)

    def driver_root(self, source=STUB_DRIVER):
        """Publish a synthetic driver at the repository-relative argv path."""
        root = self.root / "repo"
        driver = root / "daemon-adapter" / "tools" / "b5_desk_driver.py"
        driver.parent.mkdir(parents=True, exist_ok=True)
        driver.write_text(source, encoding="utf-8")
        return root

    def start_row(self, ledger, run_id):
        row = {"event": "START", "at": "2026-12-03T00:00:00Z", "front": "MAIN", "what": "SCALER-B5",
               "run": run_id, "resource": "vm-desk:notepad-vm"}
        ledger.write_text(json.dumps(row, sort_keys=True) + "\n", encoding="utf-8")

    @staticmethod
    def rows(ledger):
        return [json.loads(line) for line in Path(ledger).read_text(encoding="utf-8").splitlines()]

    def attempt_record(self, run_id, ledger, journal, bound_run=None, bound_ledger=None):
        attempt = Path(journal) / f"desk-{run_id}"
        attempt.mkdir(parents=True, exist_ok=True)
        info = Path(ledger).stat()
        record = {"run": bound_run or run_id, "resource": "vm-desk:notepad-vm",
                  "ledger": {"path": str(bound_ledger or ledger),
                             "device": str(info.st_dev), "inode": str(info.st_ino)}}
        (attempt / "attempt.json").write_text(json.dumps(record), encoding="utf-8")
        (attempt / "attempt.json").chmod(0o600)
        return attempt


class FramePayloadTests(RunnerCase):
    def test_a_full_frame_on_the_capture_tmpfs_is_accepted(self):
        frame, pixels = self.frame(1)
        measured, read = self.namespace["frame_payload"]({"frame": frame})
        self.assertIs(measured, frame)
        self.assertEqual(read, pixels)
        self.assertEqual(len(read), FRAME_BYTES)
        self.assertEqual(hashlib.sha256(read).hexdigest(), frame["sha256"])

    def test_a_missing_frame_is_refused_by_message_and_never_by_a_raw_exception(self):
        message = self.refusal({"path": str(self.root / "guest-frame-gone.rgb"),
                                "sha256": "0" * 64, "format": "rgb24",
                                "width": 1280, "height": 900})
        self.assertIn("missing", message)

    def test_a_frame_outside_the_capture_tmpfs_is_refused(self):
        message = self.refusal({"path": str(REPO / "docs" / "b5" / "G02_LIVE_SCRIPT.md"),
                                "sha256": "0" * 64, "format": "rgb24",
                                "width": 1280, "height": 900})
        self.assertIn("outside", message)

    def test_a_symlinked_frame_is_refused(self):
        _, pixels = self.frame(2, name="target.rgb")
        link = self.root / "guest-frame-link.rgb"
        os.symlink(self.root / "target.rgb", link)
        message = self.refusal({"path": str(link), "sha256": hashlib.sha256(pixels).hexdigest(),
                                "format": "rgb24", "width": 1280, "height": 900})
        self.assertIn("outside", message)

    def test_a_hardlinked_frame_is_refused(self):
        _, pixels = self.frame(3, name="target.rgb")
        link = self.root / "guest-frame-link.rgb"
        os.link(self.root / "target.rgb", link)
        message = self.refusal({"path": str(link), "sha256": hashlib.sha256(pixels).hexdigest(),
                                "format": "rgb24", "width": 1280, "height": 900})
        self.assertIn("single-link", message)

    def test_a_short_frame_is_refused(self):
        path = self.root / "guest-frame-short.rgb"
        pixels = b"\0" * (FRAME_BYTES - 1)
        path.write_bytes(pixels)
        path.chmod(0o600)
        message = self.refusal({"path": str(path), "sha256": hashlib.sha256(pixels).hexdigest(),
                                "format": "rgb24", "width": 1280, "height": 900})
        self.assertIn("RGB24", message)

    def test_a_digest_that_does_not_match_the_bytes_is_refused(self):
        frame, _ = self.frame(4)
        frame["sha256"] = hashlib.sha256(b"another frame").hexdigest()
        self.assertIn("digest", self.refusal(frame))

    def test_a_digest_borrowed_from_another_frame_is_refused(self):
        frame, _ = self.frame(5)
        other, _ = self.frame(6)
        frame["sha256"] = other["sha256"]
        self.assertIn("digest", self.refusal(frame))

    def test_a_directory_named_as_the_frame_is_refused_by_message(self):
        message = self.refusal({"path": str(self.root), "sha256": "0" * 64,
                                "format": "rgb24", "width": 1280, "height": 900})
        self.assertIn("not a private file", message)

    def test_the_capture_tmpfs_itself_is_refused(self):
        message = self.refusal({"path": str(SHM), "sha256": "0" * 64,
                                "format": "rgb24", "width": 1280, "height": 900})
        self.assertIn("must name one file", message)

    def test_a_world_writable_frame_is_refused(self):
        frame, _ = self.frame(7)
        Path(frame["path"]).chmod(0o666)
        self.assertIn("not a private file", self.refusal(frame))

    def test_an_unavailable_ocr_refuses_without_an_exception_traceback(self):
        _, pixels = self.frame(4)
        with patch.dict(os.environ, {"G02_OCR": "/bin/false"}):
            with self.assertRaisesRegex(SystemExit, "OCR unavailable"):
                self.namespace["read_notepad_region"](pixels, 0, 34, filename=True)


class PrivateEvidenceTests(RunnerCase):
    def record(self, name="record.json", text='{"record":"data"}', mode=0o600):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path

    def test_an_owned_private_record_is_read(self):
        self.assertEqual(self.namespace["read_private"](self.record()), {"record": "data"})

    def test_a_symlinked_private_record_is_refused_as_a_link(self):
        source = self.record()
        alias = self.root / "alias.json"
        alias.symlink_to(source)
        with self.assertRaisesRegex(SystemExit, "symbolic link"):
            self.namespace["read_private"](alias)

    def test_a_hardlinked_private_record_is_refused(self):
        source = self.record()
        alias = self.root / "alias.json"
        os.link(source, alias)
        with self.assertRaisesRegex(SystemExit, "single-link"):
            self.namespace["read_private"](alias)

    def test_a_world_writable_private_record_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "owned, single-link regular file"):
            self.namespace["read_private"](self.record(mode=0o666))

    def test_a_group_writable_record_is_allowed_only_as_a_source_file(self):
        path = self.record(mode=0o620)
        self.assertEqual(self.namespace["read_owned"](path, source_file=True), b'{"record":"data"}')
        with self.assertRaisesRegex(SystemExit, "owned, single-link regular file"):
            self.namespace["read_private"](path)

    def test_a_truncated_private_record_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "invalid JSON record"):
            self.namespace["read_private"](self.record(text='{"a'))

    def test_a_public_refusal_keeps_the_retry_fields_at_the_boundary(self):
        owner, ledger = self.root / "owner.json", self.root / "LIVE_LINES.jsonl"
        refusal = {"code": "CONTROL_REVOKED", "reason": "A human controls this desk.", "retry_after": None,
                   "retry_on": "operator_release_and_fresh_frame", "run": "a" * 32,
                   "next_command": {"argv": ["mvctl", "guest"], "scope": "current_lane"}}
        self.namespace.update(root=REPO, owner_path=owner, ledger_path=ledger)
        self.namespace["invoke"] = lambda *_args: (False, refusal)
        self.namespace["tag"] = "g02-test"
        with self.assertRaises(SystemExit) as caught:
            self.namespace["call"]("vp_guest_call", {"op": "input"}, "after-takeover", "cli")
        document = json.loads(str(caught.exception))
        self.assertEqual(document["code"], "CONTROL_REVOKED")
        self.assertEqual(document["reason"], refusal["reason"])
        self.assertIsNone(document["retry_after"])
        self.assertEqual(document["retry_on"], refusal["retry_on"])
        self.assertEqual(document["run"], "a" * 32)
        self.assertEqual(document["step"], "after-takeover")
        self.assertEqual(document["refusal"], refusal)
        self.assertEqual(document["next_command"]["argv"], [
            sys.executable, "-B", str(REPO / "daemon-adapter/tools/b5_desk_driver.py"), "--config",
            str(owner), "--run-id", "a" * 32, "--stop", "--live-lines", str(ledger),
        ])

    def test_a_refused_add_binds_its_run_and_executes_its_driver_stop(self):
        root = self.driver_root()
        owner, ledger = self.root / "owner.json", self.root / "LIVE_LINES.jsonl"
        self.start_row(ledger, "b" * 32)
        refusal = {"code": "CAPACITY_BELOW_FLOOR", "reason": "capacity_below_floor", "retry_after": None,
                   "retry_on": "owner_or_tools_evidence_changed", "run": "b" * 32,
                   "next_command": {"argv": ["python3", "-B", "foreign", "--replay"], "scope": "current_lane"}}
        self.namespace.update(root=root, owner_path=owner, ledger_path=ledger)
        self.namespace["invoke"] = lambda *_args: (False, refusal)
        self.namespace["tag"] = "g02-test"
        with self.assertRaises(SystemExit) as caught:
            self.namespace["call"]("vp_capsule_call", {"op": "add"}, "add", "cli")
        document = json.loads(str(caught.exception))
        self.assertEqual(document["run"], "b" * 32)
        self.assertEqual(document["refusal"], refusal)
        self.assertEqual(document["next_command"]["argv"], [
            sys.executable, "-B", str(root / "daemon-adapter/tools/b5_desk_driver.py"), "--config", str(owner),
            "--run-id", "b" * 32, "--stop", "--live-lines", str(ledger),
        ])
        self.assertEqual(document["next_command"]["scope"], "current_lane")
        settled = subprocess.run(document["next_command"]["argv"], capture_output=True, text=True,
                                 timeout=15, check=False)
        self.assertEqual(settled.returncode, 0, settled.stderr)
        self.assertEqual(json.loads(settled.stdout)["run"], "b" * 32)
        self.assertEqual(self.rows(ledger)[-1]["event"], "END")

    def test_a_refusal_without_the_required_fields_is_refused(self):
        self.namespace["invoke"] = lambda *_args: (False, {"code": "CONTROL_REVOKED", "run": "a" * 32})
        self.namespace["tag"] = "g02-test"
        with self.assertRaises(SystemExit) as caught:
            self.namespace["call"]("vp_guest_call", {"op": "input"}, "type", "cli")
        message = str(caught.exception)
        self.assertIn("type refusal is missing required fields", message)
        for field in ("reason", "retry_after", "retry_on", "next_command"):
            self.assertIn(field, message)
        doc = json.loads(message)
        self.assertNotIn("code", doc["reason"].split(":", 1)[1])
        self.assertEqual(doc["code"], "G02_EVIDENCE_REFUSED")
        self.assertIsNone(doc["retry_after"])
        self.assertEqual(doc["next_command"]["scope"], "after_required_evidence")

    def test_a_refusal_without_a_run_is_published_when_the_producer_cannot_name_one(self):
        refusal = {"code": "SURFACE_NOT_AGENT_CONTROLLED", "reason": "no lease", "retry_after": 1,
                   "retry_on": "owner_or_tools_evidence_changed",
                   "next_command": {"argv": ["mvctl", "guest"], "scope": "current_lane"}}
        self.namespace["invoke"] = lambda *_args: (False, refusal)
        self.namespace["tag"] = "g02-test"
        with self.assertRaises(SystemExit) as caught:
            self.namespace["call"]("vp_guest_call", {"op": "input"}, "focus", "cli")
        self.assertEqual(json.loads(str(caught.exception))["refusal"], refusal)


class SavedNoteTests(RunnerCase):
    MARKER = "ATALAYA ABCDEFGHY"

    def setUp(self):
        super().setUp()
        self.bands = {}

        def reader(pixels, top, bottom, *, filename=False):
            name, body = self.bands[hashlib.sha256(pixels).hexdigest()]
            return name if filename else body

        self.namespace["read_notepad_region"] = reader

    def capture(self, tag, document, filename_band, body_band):
        frame, pixels = self.frame(tag)
        self.bands[hashlib.sha256(pixels).hexdigest()] = (filename_band, body_band)
        result = {"frame": frame}
        if document is not None:
            result["document"] = document
        return result

    def focus(self):
        return self.capture(1, "FOCUS", "NOTE.TXT", "FOCUS")

    def observe(self, saved, focus):
        return self.namespace["note_observation"](saved, self.MARKER, focus["frame"]["sha256"])


    def test_the_saved_frame_and_export_are_accepted(self):
        focus = self.focus()
        saved = self.capture(2, self.MARKER, "NOTE.TXT", self.MARKER)
        note = self.observe(saved, focus)
        self.assertIsNotNone(note)
        self.assertEqual(note["document_sha256"], hashlib.sha256(self.MARKER.encode("utf-8")).hexdigest())

    def test_a_marker_only_in_the_filename_is_refused(self):
        focus = self.focus()
        saved = self.capture(2, self.MARKER, self.MARKER, self.MARKER)
        self.assertIsNone(self.observe(saved, focus))

    def test_a_marker_missing_from_the_editor_body_is_refused(self):
        focus = self.focus()
        saved = self.capture(2, self.MARKER, "NOTE.TXT", "FOCUS")
        self.assertIsNone(self.observe(saved, focus))

    def test_an_export_that_does_not_match_the_marker_is_refused(self):
        focus = self.focus()
        saved = self.capture(2, "ATALAYA ZZZZZZZZ", "NOTE.TXT", self.MARKER)
        self.assertIsNone(self.observe(saved, focus))

    def test_a_frame_that_predates_the_save_is_refused(self):
        saved = self.capture(2, self.MARKER, "NOTE.TXT", self.MARKER)
        self.assertIsNone(self.namespace["note_observation"](
            saved, self.MARKER, saved["frame"]["sha256"]))

    def test_a_missing_export_is_refused(self):
        focus = self.focus()
        saved = self.capture(2, None, "NOTE.TXT", self.MARKER)
        self.assertIsNone(self.observe(saved, focus))

    def test_a_delivered_prefix_is_refused(self):
        focus = self.focus()
        saved = self.capture(2, "BLOCK " + self.MARKER, "NOTE.TXT", "BLOCK " + self.MARKER)
        self.assertIsNone(self.observe(saved, focus))

    def test_the_settle_polls_until_the_save_is_observable(self):
        focus = self.focus()
        saved = self.capture(2, self.MARKER, "NOTE.TXT", self.MARKER)
        queue = [{"result": focus}, {"result": focus}, {"result": saved}]
        calls = []

        def fake_call(tool, args, label, lane, *, overrides=None):
            calls.append((tool, args["op"], label, lane))
            return queue.pop(0)

        self.namespace["call"] = fake_call
        self.namespace["time"] = types.SimpleNamespace(monotonic=lambda: 0.0, sleep=lambda _s: None)
        note = self.namespace["saved_note"](TARGET, "cli", "capture-saved", self.MARKER,
                                            focus["frame"]["sha256"])
        self.assertEqual([call[2] for call in calls],
                         ["capture-saved-1", "capture-saved-2", "capture-saved-3"])
        self.assertEqual({call[:2] for call in calls}, {("vp_capture_call", "guest_frame")})
        self.assertEqual(note["frame"]["sha256"], saved["frame"]["sha256"])

    def test_the_settle_refuses_at_its_deadline(self):
        focus = self.focus()
        clock = iter([0.0, 1.0, 2.0, 500.0])

        def fake_call(tool, args, label, lane, *, overrides=None):
            return {"result": focus}

        self.namespace["call"] = fake_call
        self.namespace["time"] = types.SimpleNamespace(monotonic=lambda: next(clock),
                                                      sleep=lambda _s: None)
        with self.assertRaises(SystemExit) as caught:
            self.namespace["saved_note"](TARGET, "cli", "capture-saved", self.MARKER, "0" * 64)
        self.assertIn(self.MARKER, str(caught.exception))



# What each driven variant must refuse with, so a weakened gate cannot pass.
REFUSALS = {
    ("foreign", "settled"): "active desk directory",
    ("mislabelled", "settled"): "content-addressed capture",
    ("uncorrelated", "settled"): "reply is uncorrelated",
    ("rebound", "settled"): "rebound its active incarnation",
    ("export-drift", "settled"): "unchanged saved note",
    ("replaced", "settled"): "bind the open incarnation",
    ("stale-receipt", "settled"): "journal-bound release",
    ("fresh", "silent"): "did not settle",
    ("fresh", "foreign-evidence"): "does not bind the active desk",
    ("fresh", "out-of-order"): "ordered delivery",
    ("fresh", "duplicate-delivery"): "delivered more than once",
    ("fresh", "duplicate-proposal"): "distinct proposal",
    ("fresh", "focus-unverified"): "bind one proposal",
    ("fresh", "uncorrelated-input"): "correlated answer",
}


class RestoredFrameTests(RunnerCase):
    """The release-to-first-input statements of the shared runner.

    The block is compiled out of the tracked script, so the real
    ``released_note``, ``restored_handoff``, ``retain_restored_delivery`` and
    ``saved_note`` run here. Only the UI, the OCR engine and the carrier reply
    are stood in for.
    """

    MARKER = "ATALAYA ABCDEFGHY"

    def setUp(self):
        super().setUp()
        # The desk publishes one content-addressed ring per attempt directory.
        self.desk = self.root / "b5-desk-attempt1"
        self.desk.mkdir(mode=0o700)
        self.previous_desk = self.root / "b5-desk-attempt0"
        self.previous_desk.mkdir(mode=0o700)

    def published(self, tag, directory=None):
        """Publish one content-addressed capture into a desk ring."""
        directory = directory or self.desk
        pixels = bytes([tag]) * FRAME_BYTES
        digest = hashlib.sha256(pixels).hexdigest()
        path = directory / f"guest-frame-{digest}.rgb"
        path.write_bytes(pixels)
        path.chmod(0o600)
        return {"path": str(path), "sha256": digest, "format": "rgb24",
                "width": 1280, "height": 900}

    def relabelled(self, tag):
        """Publish a capture under a name that carries another digest."""
        frame = self.published(tag)
        bogus = self.desk / f"guest-frame-{'0' * 64}.rgb"
        Path(frame["path"]).rename(bogus)
        return {**frame, "path": str(bogus)}

    def custody(self):
        info = self.desk.lstat()
        return {"path": str(self.desk), "device": str(info.st_dev), "inode": str(info.st_ino)}

    def run_restoration(self, lane, *, capture="fresh", delivery="settled"):
        # Execute the actual shared runner statements from role release through
        # the first input, isolating the UI, OCR and carrier endpoints only.
        self.desk = self.root / f"b5-desk-{lane}"
        self.desk.mkdir(mode=0o700, exist_ok=True)
        tree = ast.parse(runner_body(self.source))
        cycle = next(node for node in tree.body if isinstance(node, ast.With)).body
        cycle_steps = next(node.body for node in cycle if isinstance(node, ast.Try))
        steps = next((node.orelse for node in cycle_steps if isinstance(node, ast.If) and node.orelse
                      and ast.unparse(node.test) == "cu_vm is not None"), cycle_steps)
        start = next(index for index, node in enumerate(steps)
                     if "operator_switch(capsule, human=False)" in ast.unparse(node))
        block = compile(ast.Module(body=steps[start:], type_ignores=[]), str(self.source), "exec")
        document = self.MARKER + "\n"
        restored = self.MARKER + " AFTER"
        refusal = {"frame": self.published(1),
                   "document_sha256": hashlib.sha256(document.encode()).hexdigest()}
        # Published before the request, so the desk ring already holds it.
        self.reused = self.published(4)
        active_path = self.root / lane / "active-desk-incarnation-fixture.json"
        events = []
        tag = f"g02-test-{lane}"
        receipt_dir = self.root / f"{tag}-restoration"
        journal = self.root / lane
        attempt = journal / CAPSULE
        attempt.mkdir(parents=True)
        active = {"schema": "vp.active_desk_incarnation/v1", "incarnation": TARGET["incarnation"],
                  "attempt_id": "attempt-1", "boot_id": "boot-1"}
        self.namespace["write_private"](active_path, json.dumps(active))
        self.namespace["write_private"](attempt / "grant.json",
                                        json.dumps({"attempt_id": "attempt-1", "boot_id": "boot-1"}))
        self.namespace["write_private"](attempt / "desk-custody.json", json.dumps({
            "active_incarnation_path": str(active_path), "capsule": {"surface_id": "surface-1"},
            "shm": self.custody(),
        }))
        delivered, gate_events, proposals_sent = [], [], []
        pending = {}
        evidence_incarnation = ("previous-incarnation" if delivery == "foreign-evidence"
                                else TARGET["incarnation"])

        def write_evidence():
            for name, evidence_doc in (
                ("guest-input-gate.json", {"schema": "vp.guest_input_gate_evidence/v1",
                                           "events": gate_events}),
                ("guest-input-evidence.json", {"schema": "vp.qemu_desk_guest_input_evidence/v1",
                                               "surface_id": "surface-1", "entries": delivered}),
            ):
                path = attempt / name
                path.write_text(json.dumps({**evidence_doc, "attempt_id": "attempt-1",
                                            "incarnation": evidence_incarnation}), encoding="utf-8")
                path.chmod(0o600)

        def ui_release(capsule, human):
            self.assertEqual((capsule, human), (CAPSULE, False))
            events.append("release")
            receipt = {"run": CAPSULE.removeprefix("desk-"), "role": "agent", "surface_id": "surface-1",
                       "session_id": "desk-session", "request_id": "g02-test-ui-agent",
                       "ui_sender": "emulated", "begin_record": 7, "finish_record": 8}
            if capture == "stale-receipt":
                receipt.pop("begin_record")
            return receipt

        def carrier(tool, args, request_id, entry):
            self.assertEqual(entry, lane)
            self.assertEqual({key: args[key] for key in TARGET}, TARGET)
            if tool == "vp_capture_call":
                self.assertEqual(args["op"], "guest_frame")
                after_save = request_id.endswith("-capture-released-1")
                events.append("saved-capture" if after_save else "capture")
                if after_save:
                    return True, {"schema": "vp.control.reply/v1", "request_id": request_id,
                                  "op": tool, "ok": True,
                                  "result": {**TARGET, "frame": self.published(3),
                                             "document": restored + "\n"}}
                frames = {"fresh": lambda: self.published(2),
                          "reused": lambda: self.reused,
                          "replaced": lambda: self.published(2),
                          "uncorrelated": lambda: self.published(2),
                          "export-drift": lambda: self.published(2),
                          "rebound": lambda: self.published(2),
                          "stale-receipt": lambda: self.published(2),
                          "mislabelled": lambda: self.relabelled(2),
                          "foreign": lambda: self.published(2, self.previous_desk)}
                result = {**TARGET, "frame": frames[capture](),
                          "document": document + " " if capture == "export-drift" else document}
                if capture == "replaced":
                    result["incarnation"] = "previous-incarnation"
                if capture == "rebound":
                    active_path.write_text(json.dumps({**active, "boot_id": "boot-2"}), encoding="utf-8")
                    active_path.chmod(0o600)
                reply = {"schema": "vp.control.reply/v1", "request_id": request_id,
                         "op": tool, "ok": True, "result": result}
                if capture == "uncorrelated":
                    reply["request_id"] = request_id + "-stale"
                return True, reply
            if not proposals_sent:
                self.assertEqual(events, ["release", "capture"])
                self.assertEqual(args, {**TARGET, "op": "input", "keys": ["ctrl", "a"]})
                evidence = json.loads((receipt_dir / "before-restored-input.json").read_bytes())
                pixels = (receipt_dir / "before-restored-input.rgb").read_bytes()
                note = (receipt_dir / "before-restored-input.txt").read_bytes()
                self.assertEqual(hashlib.sha256(pixels).hexdigest(), evidence["frame"]["sha256"])
                self.assertEqual(hashlib.sha256(note).hexdigest(), evidence["document_sha256"])
                self.assertEqual(evidence["active_incarnation"], active)
                self.assertEqual(evidence["request_id"], f"{tag}-capture-before-restored-input")
                self.assertEqual(evidence["operator_switch"]["request_id"], "g02-test-ui-agent")
                self.assertEqual(evidence["desk_capture_directory"], self.custody())
                self.assertEqual(evidence["frame_publication"],
                                 "content_addressed" if capture == "reused" else "published")
            events.append(args.get("text") or "+".join(args["keys"]))
            proposal = {"proposal_id": request_id, "surface_id": "surface-1"}
            if delivery == "duplicate-proposal":
                proposal["proposal_id"] = "duplicate-proposal"
            proposals_sent.append(proposal["proposal_id"])
            delivered.append({"proposal_id": proposal["proposal_id"], "observed_delivered": True})
            if delivery == "duplicate-delivery":
                delivered.append({"proposal_id": proposal["proposal_id"], "observed_delivered": True})
            gate_events.extend({**proposal, "attempt_id": "attempt-1", "outcome": outcome}
                               for outcome in ("authorized", "delivered"))
            if delivery == "out-of-order":
                gate_events.append({**proposal, "attempt_id": "attempt-1", "outcome": "undelivered"})
            if delivery == "lagging" and len(proposals_sent) == 3:
                pending["write"] = True
            elif delivery != "silent":
                write_evidence()
            reply = {"ok": True, "schema": "vp.control.reply/v1", "op": "vp_guest_call",
                     "request_id": request_id,
                     "result": {**TARGET, **proposal, "focus_verified": delivery != "focus-unverified"}}
            if delivery == "uncorrelated-input":
                reply["request_id"] = request_id + "-stale"
            return True, reply

        def read_region(pixels, *_args, filename=False):
            return "NOTE.TXT" if filename else restored if pixels[0] == 3 else self.MARKER

        clock = [0.0]

        def monotonic():
            clock[0] += 0.25
            return clock[0]

        def sleep(_seconds):
            # The receiver's last append lands after the runner looked once.
            if pending.pop("write", False):
                write_evidence()

        self.namespace.update(lane=lane, tag=tag, capsule=CAPSULE, target=TARGET,
                              marker=self.MARKER, refused_note=refusal, held_note=refusal,
                              operator_switch=ui_release, invoke=carrier,
                              read_notepad_region=read_region, owner_doc={"journal_root": str(journal)},
                              time=types.SimpleNamespace(monotonic=monotonic, sleep=sleep))
        with patch.dict(os.environ, {"G02_STATE": str(self.root)}), redirect_stdout(io.StringIO()):
            if (capture, delivery) not in {("fresh", "settled"), ("fresh", "lagging"),
                                           ("reused", "settled")}:
                with self.assertRaisesRegex(SystemExit, re.escape(REFUSALS[(capture, delivery)])):
                    exec(block, self.namespace)
                if capture != "fresh":
                    # A capture-stage refusal leaves no retained evidence at all.
                    self.assertFalse(receipt_dir.exists())
                else:
                    # A delivery-stage refusal cannot leave a passed handoff behind.
                    for name in ("guest-input-gate.json", "guest-input-evidence.json"):
                        self.assertFalse((receipt_dir / name).exists())
            else:
                exec(block, self.namespace)
                self.assertEqual((receipt_dir / "after-restored-save.txt").read_text(), restored + "\n")
                for name in ("guest-input-gate.json", "guest-input-evidence.json"):
                    self.assertEqual((receipt_dir / name).read_bytes(), (attempt / name).read_bytes())

    def test_restore_captures_and_retains_before_select_all_on_both_entries(self):
        for lane in ("cli", "mcp"):
            with self.subTest(lane=lane):
                self.run_restoration(lane)

    def test_restore_accepts_a_content_addressed_capture_of_an_unchanged_desk(self):
        # The desk names frames by content, so an unchanged picture reuses the
        # file it was published as. That is a live observation, not a cache hit.
        self.run_restoration("cli", capture="reused")

    def test_restore_refuses_a_capture_from_another_desk_directory(self):
        self.run_restoration("cli", capture="foreign")

    def test_restore_refuses_a_capture_whose_name_carries_another_digest(self):
        self.run_restoration("cli", capture="mislabelled")

    def test_restore_refuses_a_release_receipt_without_its_journal_records(self):
        self.run_restoration("cli", capture="stale-receipt")

    def test_restore_refuses_an_uncorrelated_capture_reply(self):
        self.run_restoration("mcp", capture="uncorrelated")

    def test_restore_refuses_a_capture_taken_across_an_incarnation_rebind(self):
        self.run_restoration("cli", capture="rebound")

    def test_restore_refuses_a_drifted_export_of_an_unchanged_note(self):
        self.run_restoration("cli", capture="export-drift")

    def test_restore_refuses_another_incarnation_before_input(self):
        self.run_restoration("mcp", capture="replaced")

    def test_restore_settles_a_late_receiver_append_instead_of_refusing_it(self):
        self.run_restoration("cli", delivery="lagging")

    def test_restore_refuses_a_receiver_append_that_never_settles(self):
        self.run_restoration("cli", delivery="silent")

    def test_restore_refuses_evidence_bound_to_another_incarnation(self):
        self.run_restoration("cli", delivery="foreign-evidence")

    def test_restore_refuses_an_unordered_handoff(self):
        self.run_restoration("cli", delivery="out-of-order")

    def test_restore_refuses_one_proposal_delivered_twice(self):
        self.run_restoration("cli", delivery="duplicate-delivery")

    def test_restore_refuses_duplicate_proposals(self):
        self.run_restoration("cli", delivery="duplicate-proposal")

    def test_restore_refuses_an_unverified_focus(self):
        self.run_restoration("cli", delivery="focus-unverified")

    def test_restore_refuses_a_reply_from_another_request(self):
        self.run_restoration("cli", delivery="uncorrelated-input")


class RetainedDeliveryArityTests(RunnerCase):
    """The retained handoff gate cannot be satisfied by an empty reply list."""

    def setUp(self):
        super().setUp()
        self.journal = self.root / "journal"
        self.attempt = self.journal / CAPSULE
        self.attempt.mkdir(parents=True)
        self.namespace.update(tag="g02-test", owner_doc={"journal_root": str(self.journal)})
        self.directory = self.root / "g02-test-restoration"
        self.directory.mkdir(mode=0o700)

    def retain(self, replies):
        with self.assertRaises(SystemExit) as caught:
            self.namespace["retain_restored_delivery"](
                TARGET, {"surface_id": "surface-1"}, self.directory, replies)
        return str(caught.exception)

    def test_an_empty_reply_list_is_refused(self):
        self.assertIn("one reply per delivery", self.retain([]))

    def test_a_reply_without_a_result_object_is_refused_by_message(self):
        replies = [{"schema": "vp.control.reply/v1", "op": "vp_guest_call",
                    "request_id": f"g02-test-{label}", "ok": True,
                    "result": {**TARGET, "proposal_id": label, "surface_id": "surface-1",
                               "focus_verified": True}}
                   for label in ("select-saved-note", "type-restored", "save-restored")]
        replies[0]["result"] = None
        self.assertIn("correlated answer", self.retain(replies))

    def test_an_uncorrelated_restored_input_reply_is_refused(self):
        replies = [{"schema": "vp.control.reply/v1", "op": "vp_guest_call",
                    "request_id": f"g02-test-{label}", "ok": True,
                    "result": {**TARGET, "proposal_id": label, "surface_id": "surface-1",
                               "focus_verified": True}}
                   for label in ("select-saved-note", "type-restored", "save-restored")]
        replies[1]["request_id"] = "g02-other-type-restored"
        self.assertIn("correlated answer", self.retain(replies))

    def test_a_reply_without_focus_verification_is_refused(self):
        replies = [{"schema": "vp.control.reply/v1", "op": "vp_guest_call",
                    "request_id": f"g02-test-{label}", "ok": True,
                    "result": {**TARGET, "proposal_id": label, "surface_id": "surface-1",
                               "focus_verified": True}}
                   for label in ("select-saved-note", "type-restored", "save-restored")]
        replies[2]["result"]["focus_verified"] = False
        self.assertIn("bind one proposal", self.retain(replies))

    def test_the_retained_copies_are_absent_after_a_refusal(self):
        self.retain([])
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_prepared_focus_requires_core_admission_and_native_receipt(self):
        attempt = {"attempt_id": "desk-attempt", "incarnation": TARGET["incarnation"]}
        proposal = {"proposal_id": "desk-focus", "surface_id": "surface-1"}
        gate = {"schema": "vp.guest_input_gate_evidence/v1", **attempt,
                "events": [{**attempt, **proposal, "outcome": "prepared"}]}
        entry = {**proposal, "observed_delivered": True, "dispatches": 1,
                 "action_type": "focus", "verdict_decision": "admitted", "focus_verified": True}
        delivery = {"schema": "vp.qemu_desk_guest_input_evidence/v1", **attempt,
                    "surface_id": "surface-1", "entries": [entry]}
        write = self.namespace["write_private"]
        write(self.attempt / "guest-input-gate.json", json.dumps(gate).encode())
        receipt = self.attempt / "guest-input-evidence.json"
        write(receipt, json.dumps(delivery).encode())
        handoff = self.namespace["restored_handoff"]
        self.assertIsNotNone(handoff(self.attempt, TARGET, "surface-1", ["desk-focus"], focus=True))
        self.assertIsNone(handoff(self.attempt, TARGET, "surface-1", ["desk-focus"]))
        entry["verdict_decision"] = "refused"
        receipt.unlink()
        write(receipt, json.dumps(delivery).encode())
        self.assertIsNone(handoff(self.attempt, TARGET, "surface-1", ["desk-focus"], focus=True))


class JournalCase(RunnerCase):
    """One real Core-journal directory with numeric event records."""

    SURFACE = "surface-1"
    ENDPOINT = "ui:0"

    def setUp(self):
        super().setUp()
        self.events = self.root / "events"
        self.events.mkdir()

    def record(self, sequence, entry, *, reason=None, schema="metaviewer.event/v1"):
        document = {"schema": schema, "input": entry, "outcome": {"reason": reason}}
        path = self.events / f"{sequence}.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        path.chmod(0o600)

    def switch(self, sequence, event, *, request="req-1", human=True, fenced=True,
               sender=None, success=True, surface=None):
        self.record(sequence, {"event": event, "surface_id": surface or self.SURFACE,
                               "request_id": request, "human": human, "fenced": fenced,
                               "sender": sender or self.ENDPOINT, "success": success})

    def receipt(self, after=0, request="req-1"):
        return self.namespace["role_switch_receipt"](
            self.events, after, self.SURFACE, self.ENDPOINT, True, request)


class RoleSwitchJournalTests(JournalCase):
    def test_a_matching_begin_and_finish_pair_is_accepted(self):
        self.switch(1, "BeginRoleSwitch")
        self.switch(2, "FinishRoleSwitch")
        self.assertEqual(self.receipt(), {"request_id": "req-1", "begin_record": 1, "finish_record": 2})

    def test_a_pair_from_another_sender_is_refused(self):
        self.switch(1, "BeginRoleSwitch", sender="ui:9")
        self.switch(2, "FinishRoleSwitch")
        self.assertIsNone(self.receipt())

    def test_a_pair_with_another_request_id_is_refused(self):
        self.switch(1, "BeginRoleSwitch", request="req-other")
        self.switch(2, "FinishRoleSwitch", request="req-other")
        self.assertIsNone(self.receipt())

    def test_an_unfenced_begin_is_refused(self):
        self.switch(1, "BeginRoleSwitch", fenced=False)
        self.switch(2, "FinishRoleSwitch")
        self.assertIsNone(self.receipt())

    def test_a_refused_begin_is_ignored(self):
        self.switch(1, "BeginRoleSwitch")
        self.switch(2, "FinishRoleSwitch", surface="surface-other")
        self.record(3, {"event": "FinishRoleSwitch", "surface_id": self.SURFACE,
                        "request_id": "req-1", "success": True}, reason="CONTROL_REVOKED")
        self.assertIsNone(self.receipt())

    def test_an_unbounded_journal_gap_is_refused(self):
        self.switch(2000, "BeginRoleSwitch")
        with self.assertRaisesRegex(SystemExit, "bound the new operator action"):
            self.receipt()

    def test_non_numeric_journal_names_are_ignored(self):
        self.switch(1, "BeginRoleSwitch")
        self.switch(2, "FinishRoleSwitch")
        (self.events / "notes.json").write_text("{}", encoding="utf-8")
        (self.events / "3.tmp").write_text("{}", encoding="utf-8")
        self.assertEqual(self.namespace["last_core_record"](self.events), 2)


class EmulatedSwitchTests(RunnerCase):
    def setUp(self):
        super().setUp()
        self.sent = []
        module = types.ModuleType("qemu_desk_launch")
        module._core_send_envelope = lambda sock, session, sender, receiver, sequence, envelope: (
            self.sent.append((session, sender, receiver, sequence, envelope)) or sequence + 1)
        module._core_connect_role = lambda path, session, ui, core: (
            types.SimpleNamespace(close=lambda: None), types.SimpleNamespace(close=lambda: None), 7)
        sys.modules["qemu_desk_launch"] = module
        self.addCleanup(sys.modules.pop, "qemu_desk_launch", None)
        self.binding = {"core_session_id": "b5-session",
                        "core_regs": {"ui": {"endpoint": "ui:0"}, "core": {"endpoint": "core:0"}},
                        "core_socket_path": str(self.root / "core.sock"), "surface_id": "surface-1"}

    def test_the_emulated_switch_sends_the_role_envelope(self):
        self.namespace["emulate_ui_switch"](self.binding, "human", "req-1")
        session, sender, receiver, sequence, envelope = self.sent[0]
        self.assertEqual((session, sender, receiver), ("b5-session", "ui:0", "core:0"))
        self.assertEqual(sequence, 7)
        self.assertEqual(envelope["schema"], "metaviewer.role_switch/v0.3")
        self.assertEqual(envelope["role"], "human")
        self.assertEqual(envelope["request_id"], "req-1")
        self.assertEqual(envelope["surface_id"], "surface-1")


class OperatorSwitchTests(JournalCase):
    SESSION = "b5-session"

    def setUp(self):
        super().setUp()
        self.owner = self.root / "owner"
        self.attempt = self.owner / CAPSULE
        self.attempt.mkdir(parents=True)
        self.events = self.attempt / "core-state" / "metaviewer" / "sessions" / self.SESSION / "events"
        self.events.mkdir(parents=True)
        custody = {"capsule": {"surface_id": self.SURFACE, "core_session_id": self.SESSION,
                               "core_regs": {"ui": {"endpoint": self.ENDPOINT},
                                             "core": {"endpoint": "core:0"}},
                               "core_socket_path": str(self.root / "core.sock")}}
        records = {"desk-custody.json": custody,
                   "grant.json": {"attempt_id": "attempt-1", "boot_id": "boot-1"}}
        for name, document in records.items():
            path = self.attempt / name
            path.write_text(json.dumps(document), encoding="utf-8")
            path.chmod(0o600)
        self.namespace["owner_doc"] = {"journal_root": str(self.owner)}
        self.namespace["tag"] = "g02-test"
        self.namespace["private_mode"] = True
        self.emulated = []
        self.sender = self.ENDPOINT
        self.namespace["emulate_ui_switch"] = self.emulate
        module = types.ModuleType("qemu_desk_launch")
        module._verify_custody_record = lambda *args, **kwargs: True
        sys.modules["qemu_desk_launch"] = module
        self.addCleanup(sys.modules.pop, "qemu_desk_launch", None)

    def emulate(self, binding, role, request_id):
        """The Core journals the switch the runner sends; do the same here."""
        self.emulated.append((role, request_id))
        self.switch(1, "BeginRoleSwitch", request=request_id, sender=self.sender)
        self.switch(2, "FinishRoleSwitch", request=request_id)

    def test_the_private_switch_is_reported_as_an_emulated_sender(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.namespace["operator_switch"](CAPSULE, True)
        receipt = json.loads(out.getvalue())["operator_switch"]
        self.assertEqual(receipt["ui_sender"], "emulated")
        self.assertEqual(receipt["role"], "human")
        self.assertEqual(receipt["request_id"], "g02-test-ui-human")
        self.assertEqual(self.emulated, [("human", "g02-test-ui-human")])

    def test_the_private_switch_returns_the_journal_bound_receipt(self):
        # The release half of the desk cycle consumes this return value, so the
        # journal-derived record numbers are asserted rather than just printed.
        def release(binding, role, request_id):
            self.switch(1, "BeginRoleSwitch", request=request_id, human=False)
            self.switch(2, "FinishRoleSwitch", request=request_id, human=False)

        self.namespace["emulate_ui_switch"] = release
        with redirect_stdout(io.StringIO()):
            receipt = self.namespace["operator_switch"](CAPSULE, False)
        self.assertEqual(receipt, {
            "run": CAPSULE.removeprefix("desk-"), "session_id": self.SESSION,
            "surface_id": self.SURFACE, "role": "agent", "ui_sender": "emulated",
            "request_id": "g02-test-ui-agent", "begin_record": 1, "finish_record": 2,
        })

    def test_an_uncorrelated_switch_is_refused_at_its_deadline(self):
        self.sender = "ui:9"
        clock = iter([0.0, 0.0, 11.0])
        self.namespace["time"] = types.SimpleNamespace(monotonic=lambda: next(clock),
                                                      sleep=lambda _s: None)
        with self.assertRaisesRegex(SystemExit, "no correlated UI role-switch"):
            self.namespace["operator_switch"](CAPSULE, True)


class PrepareEditorTests(RunnerCase):
    def setUp(self):
        super().setUp()
        self.pixels = {}
        self.bands = {}
        self.steps = []
        self.namespace["frame_payload"] = lambda frame: (frame, self.pixels[frame["sha256"]])
        self.namespace["read_notepad_region"] = (
            lambda pixels, top, bottom, *, filename=False:
            self.bands[hashlib.sha256(pixels).hexdigest()][0 if filename else 1])
        self.namespace["time"] = types.SimpleNamespace(monotonic=lambda: 0.0, sleep=lambda _s: None)

    def frame(self, tag, bands):
        pixels = bytes([tag]) * 32
        frame = {"path": str(self.root / f"frame-{tag}"), "sha256": hashlib.sha256(pixels).hexdigest(),
                 "format": "rgb24", "width": 1280, "height": 900}
        self.pixels[frame["sha256"]] = pixels
        self.bands[frame["sha256"]] = bands
        return frame

    def run_editor(self, frames):
        queue = [{"result": frame} for frame in frames]

        def fake_call(tool, args, label, lane, *, overrides=None):
            self.steps.append((tool, args, label, lane))
            return queue.pop(0) if tool == "vp_capture_call" else {"result": {}}

        self.namespace["call"] = fake_call
        recorded = []
        result = self.namespace["prepare_editor"](TARGET, "cli", lambda frame, pixels: recorded.append(frame))
        return result, recorded

    def test_the_editor_settle_requires_the_filename_and_focus_bands(self):
        wrong = self.frame(1, ("NOTE.TXT", "FOC"))
        right = self.frame(2, ("NOTE.TXT", "FOCUS"))
        result, recorded = self.run_editor([wrong, right])
        self.assertEqual(result, right)
        self.assertEqual(recorded, [right])
        self.assertEqual([step[2] for step in self.steps],
                         ["focus", "select-filename", "name", "tab-1", "tab-2", "tab-3", "tab-4",
                          "probe-editor", "editor-focus-1", "editor-focus-2", "select-editor-probe"])
        self.assertEqual({step[0] for step in self.steps}, {"vp_guest_call", "vp_capture_call"})

    def test_an_editor_that_never_shows_focus_is_refused_at_its_deadline(self):
        focus = self.frame(1, ("NOTE.TXT", "FOC"))
        clock = iter([0.0, 99.0])
        self.namespace["time"] = types.SimpleNamespace(monotonic=lambda: next(clock),
                                                      sleep=lambda _s: None)
        with self.assertRaisesRegex(SystemExit, "did not show note.txt"):
            self.run_editor([focus])


class GuardianRecoveryTests(RunnerCase):
    def setUp(self):
        super().setUp()
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        self.namespace["scratch"] = self.scratch
        self.ledger = self.root / "LIVE_LINES.jsonl"
        self.ledger.touch(0o600)
        self.namespace["ledger_path"] = self.ledger
        self.namespace["owner_path"] = self.root / "owner.json"
        self.namespace["owner_doc"] = {"guardian": {"path": "/x"}, "profile": {"path": "/y"},
                                       "journal_root": str(self.root), "live_lines": str(self.ledger)}
        self.namespace["root"] = REPO
        self.namespace["tag"] = "g02-test"
        self.runs = []
        self.owner_copy = self.scratch / "owner.json"
        # fc_boot's release verifier needs the operator dependencies; this case
        # only drives its owner-record write.
        fc_boot = types.ModuleType("fc_boot")
        fc_boot.write_record = lambda path, record, replace=False: Path(path).write_text(
            json.dumps(record), encoding="utf-8")
        sys.modules["fc_boot"] = fc_boot
        self.addCleanup(sys.modules.pop, "fc_boot", None)

    def refusal_for(self, lane, owner):
        sys.path.insert(0, str(REPO / "agents"))
        try:
            from metaviewer_agents.mvctl import _build_capsule_r34_doc
        finally:
            sys.path.pop(0)
        request_id = f"g02-test-guard-{lane}"
        return _build_capsule_r34_doc("DESK_GUARDIAN_POLICY_MISMATCH",
            payload={"request_id": request_id, "args": {"op": "add", "kind": "vm"}},
            desk_owner_config=str(owner))

    def stub_transport(self, lane, change_argv=lambda argv: argv):
        request_id = f"g02-test-guard-{lane}"
        run_id = hashlib.sha256(f"qemu-desk-add:{request_id}".encode()).hexdigest()[:32]

        def refusing_transport(*args, **kwargs):
            owner = Path(kwargs["overrides"]["MV_DESK_OWNER_CONFIG"])
            refusal = self.refusal_for(lane, owner)
            self.assertEqual(refusal["run"], run_id)
            refusal["next_command"]["argv"] = change_argv(refusal["next_command"]["argv"])
            return False, refusal

        def record_command(command, **kwargs):
            self.runs.append(command)
            outcome = "opened" if "--open" in command else "stopped"
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({"run": run_id, "outcome": outcome}),
                                         stderr="")

        self.namespace.update(invoke=refusing_transport, run=record_command)

    def test_a_recovery_command_with_extra_flags_is_refused_before_execution(self):
        self.stub_transport("cli", lambda argv: [*argv, "--json"])
        with self.assertRaisesRegex(SystemExit, "different driver, owner, run, or ledger"):
            self.namespace["guardian_recovery"]("cli")
        self.assertEqual(self.runs, [])

    def test_a_recovery_command_for_a_foreign_ledger_is_refused_before_execution(self):
        self.stub_transport("cli", lambda argv: [*argv[:-1], str(self.root / "foreign.jsonl")])
        with self.assertRaisesRegex(SystemExit, "different driver, owner, run, or ledger"):
            self.namespace["guardian_recovery"]("cli")
        self.assertEqual(self.runs, [])

    def test_guardian_refusal_names_the_guardian_run_after_the_main_run_retires(self):
        self.namespace.update(run_id="a" * 32, retired=True)
        self.stub_transport("cli", lambda argv: [*argv, "--json"])
        with self.assertRaises(SystemExit) as caught:
            self.namespace["guardian_recovery"]("cli")
        self.assertEqual(json.loads(str(caught.exception))["run"],
                         self.refusal_for("cli", self.owner_copy)["run"])
        self.assertEqual(self.runs, [])

    def test_a_failed_open_negative_control_offers_the_opened_run_stop(self):
        request_id = "g02-test-guard-cli"
        run_id = hashlib.sha256(f"qemu-desk-add:{request_id}".encode()).hexdigest()[:32]
        self.namespace.update(invoke=lambda *_args, **_kwargs: (True, {"ok": True, "capsule_id": "desk-" + run_id}))
        with self.assertRaises(SystemExit) as caught:
            self.namespace["guardian_recovery"]("cli")
        document = json.loads(str(caught.exception))
        self.assertEqual(document["run"], run_id)
        self.assertEqual(document["next_command"]["argv"][-5:],
                         ["--run-id", run_id, "--stop", "--live-lines", str(self.ledger)])

    def test_the_recovery_runs_the_exact_shape_and_sets_the_stop_cleanup(self):
        self.stub_transport("cli")
        self.namespace["guardian_recovery"]("cli")
        argv = self.refusal_for("cli", self.owner_copy)["next_command"]["argv"]
        self.assertEqual(argv[-3:], ["--open", "--live-lines", str(self.ledger)])
        self.assertEqual(self.runs, [argv, [*argv[:7], "--stop", "--live-lines", str(self.ledger)]])
        self.assertEqual(json.loads(self.owner_copy.read_text()), self.namespace["owner_doc"])

    def test_capacity_refusal_survives_guardian_recovery_settlement(self):
        writer = sys.modules.pop("fc_boot")
        try:
            ledger_reader()
        finally:
            sys.modules["fc_boot"] = writer
        self.stub_transport("cli")
        self.owner_copy.write_text(json.dumps(self.namespace["owner_doc"]), encoding="utf-8")
        self.owner_copy.chmod(0o600)
        initial = self.refusal_for("cli", self.owner_copy)
        self.owner_copy.unlink()
        run_id = initial["run"]
        argv = initial["next_command"]["argv"]
        stop = [*argv[:7], "--stop", "--live-lines", str(self.ledger)]
        document = {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": {"argv": stop}}

        def refuse_at_capacity(command, **_kwargs):
            self.runs.append(command)
            if command == argv:
                self.start_row(self.ledger, run_id)
                self.attempt_record(run_id, self.ledger, self.root)
            elif command == stop:
                end = {**self.rows(self.ledger)[0], "event": "END", "status": "refused", "rc": 1,
                       "code": document["code"]}
                with self.ledger.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(end) + "\n")
            return types.SimpleNamespace(returncode=1, stdout=json.dumps(document), stderr="")

        self.namespace.update(lane="cli", run=refuse_at_capacity)
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as caught:
            self.namespace["guardian_recovery"]("cli")
        with patch.object(sys, "argv", ["G02_RUN.sh", str(RUNNER), "cli"]):
            refusal = json.loads(str(caught.exception))
        self.assertEqual(self.runs, [argv, stop])
        self.assertEqual([row["event"] for row in self.rows(self.ledger)], ["START", "END"])
        self.assertEqual((refusal["code"], refusal["run"], refusal.get("step")),
                         ("CAPACITY_BELOW_FLOOR", run_id, "guardian-recovery-open"))
        self.assertEqual(refusal["next_command"]["argv"], ["bash", str(RUNNER), "cli"])
        self.assertEqual(refusal["refusal"]["next_command"]["argv"],
                         [*stop[:4], str(self.namespace["owner_path"]), *stop[5:]])
        self.assertNotIn("cleanup_refusal", refusal)

    def drive_capacity(self, build_document):
        writer = sys.modules.pop("fc_boot")
        try:
            ledger_reader()
        finally:
            sys.modules["fc_boot"] = writer
        self.stub_transport("cli")
        self.owner_copy.write_text(json.dumps(self.namespace["owner_doc"]), encoding="utf-8")
        self.owner_copy.chmod(0o600)
        initial = self.refusal_for("cli", self.owner_copy)
        self.owner_copy.unlink()
        run_id = initial["run"]
        argv = initial["next_command"]["argv"]
        stop = [*argv[:7], "--stop", "--live-lines", str(self.ledger)]
        document = build_document(run_id, argv, stop)

        def stub(command, **_kwargs):
            self.runs.append(command)
            if command == argv:
                self.start_row(self.ledger, run_id)
                self.attempt_record(run_id, self.ledger, self.root)
            elif command == stop:
                end = {**self.rows(self.ledger)[0], "event": "END", "status": "refused", "rc": 1,
                       "code": document["code"]}
                with self.ledger.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(end) + "\n")
            return types.SimpleNamespace(returncode=1, stdout=json.dumps(document), stderr="")

        self.namespace.update(lane="cli", run=stub)
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as caught:
            self.namespace["guardian_recovery"]("cli")
        with patch.object(sys, "argv", ["G02_RUN.sh", str(RUNNER), "cli"]):
            refusal = json.loads(str(caught.exception))
        return run_id, argv, stop, document, refusal

    def test_a_foreign_driver_follow_up_is_not_rewritten(self):
        def build(run_id, _argv, _stop):
            foreign = [sys.executable, "-B", str(self.root / "foreign_driver.py"),
                       "--config", str(self.owner_copy), "--run-id", run_id,
                       "--stop", "--live-lines", str(self.ledger)]
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": {"argv": foreign}}

        run_id, argv, stop, document, refusal = self.drive_capacity(build)
        foreign = document["next_command"]["argv"]
        self.assertEqual(refusal["refusal"]["next_command"]["argv"], foreign)
        self.assertNotIn(str(self.namespace["owner_path"]), foreign)
        self.assertEqual(refusal.get("step"), "guardian-recovery-open")

    def test_a_foreign_run_follow_up_is_not_rewritten(self):
        def build(run_id, _argv, _stop):
            foreign_run = "f" * 32
            foreign = [sys.executable, "-B", str(REPO / "daemon-adapter" / "tools" / "b5_desk_driver.py"),
                       "--config", str(self.owner_copy), "--run-id", foreign_run,
                       "--stop", "--live-lines", str(self.ledger)]
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": {"argv": foreign}}

        run_id, argv, stop, document, refusal = self.drive_capacity(build)
        self.assertEqual(refusal["refusal"]["next_command"]["argv"], document["next_command"]["argv"])

    def test_a_missing_follow_up_passes_through_without_rewrite(self):
        def build(run_id, _argv, _stop):
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed"}

        _run_id, _argv, _stop, document, refusal = self.drive_capacity(build)
        self.assertEqual(refusal["refusal"], document)
        self.assertEqual(refusal.get("step"), "guardian-recovery-open")

    def test_a_non_dict_follow_up_passes_through_without_rewrite(self):
        def build(run_id, _argv, _stop):
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": "run --stop"}

        _run_id, _argv, _stop, document, refusal = self.drive_capacity(build)
        self.assertEqual(refusal["refusal"], document)

    def test_a_non_list_argv_follow_up_passes_through_without_rewrite(self):
        def build(run_id, _argv, _stop):
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": {"argv": "--stop"}}

        _run_id, _argv, _stop, document, refusal = self.drive_capacity(build)
        self.assertEqual(refusal["refusal"], document)

    def test_a_follow_up_without_config_passes_through_without_raise(self):
        def build(run_id, _argv, stop):
            argv = [*stop[:3], "--run-id", run_id, "--stop", "--live-lines", str(self.ledger)]
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": {"argv": argv}}

        _run_id, _argv, _stop, document, refusal = self.drive_capacity(build)
        self.assertEqual(refusal["refusal"], document)

    def test_an_equals_form_config_follow_up_is_bound_to_the_durable_owner(self):
        def build(run_id, _argv, stop):
            argv = [*stop[:3], f"--config={self.owner_copy}", "--run-id", run_id,
                    "--stop", "--live-lines", str(self.ledger)]
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": {"argv": argv}}

        run_id, _argv, _stop, _document, refusal = self.drive_capacity(build)
        rewritten = refusal["refusal"]["next_command"]["argv"]
        self.assertIn(f"--config={self.namespace['owner_path']}", rewritten)
        self.assertNotIn(f"--config={self.owner_copy}", rewritten)

    def test_a_symlinked_config_follow_up_is_bound_to_the_durable_owner(self):
        link = self.scratch / "linked-owner.json"

        def build(run_id, _argv, stop):
            os.symlink(str(self.owner_copy), str(link))
            argv = [*stop[:4], str(link), *stop[5:]]
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": {"argv": argv}}

        run_id, _argv, _stop, _document, refusal = self.drive_capacity(build)
        rewritten = refusal["refusal"]["next_command"]["argv"]
        self.assertEqual(rewritten[4], str(self.namespace["owner_path"]))
        self.assertNotIn(str(link), rewritten)

    def test_an_interpreter_spelling_follow_up_is_bound_to_the_durable_owner(self):
        def build(run_id, argv, stop):
            spelled = ["python3", *stop[1:]]
            return {"outcome": "refused", "run": run_id, "code": "CAPACITY_BELOW_FLOOR",
                    "reason": "capacity_below_floor", "retry_after": None,
                    "retry_on": "owner_or_tools_evidence_changed", "next_command": {"argv": spelled}}

        run_id, _argv, stop, _document, refusal = self.drive_capacity(build)
        rewritten = refusal["refusal"]["next_command"]["argv"]
        self.assertEqual(rewritten[0], "python3")
        self.assertEqual(rewritten[4], str(self.namespace["owner_path"]))

    def test_the_rewritten_follow_up_executes_and_settles_the_same_run(self):
        run_id, _argv, _stop, _document, refusal = self.drive_capacity(
            lambda rid, argv, stop: {"outcome": "refused", "run": rid, "code": "CAPACITY_BELOW_FLOOR",
                                     "reason": "capacity_below_floor", "retry_after": None,
                                     "retry_on": "owner_or_tools_evidence_changed",
                                     "next_command": {"argv": stop}})
        rewritten = refusal["refusal"]["next_command"]["argv"]
        self.assertEqual(rewritten[4], str(self.namespace["owner_path"]))
        # Simulate scratch cleanup after the runner exits, then execute the
        # rewritten durable command against the same run-id.
        self.owner_copy.unlink(missing_ok=True)
        self.assertFalse(self.owner_copy.exists(), "scratch owner must be gone after cleanup")
        durable = Path(self.namespace["owner_path"])
        durable.write_text(json.dumps(self.namespace["owner_doc"]), encoding="utf-8")
        durable.chmod(0o600)
        executed = []

        def settling_driver(command, **_kwargs):
            executed.append(command)
            config = command[command.index("--config") + 1]
            self.assertEqual(config, str(durable))
            self.assertEqual(json.loads(Path(config).read_text(encoding="utf-8")),
                             self.namespace["owner_doc"])
            seen_run = command[command.index("--run-id") + 1]
            self.assertEqual(seen_run, run_id)
            self.assertIn("--stop", command)
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({"run": seen_run, "outcome": "stopped"}),
                                         stderr="")

        result = settling_driver(rewritten)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["outcome"], "stopped")
        self.assertEqual(json.loads(result.stdout)["run"], run_id)
        self.assertEqual(executed, [rewritten])
        scratch_argv = [*rewritten[:4], str(self.owner_copy), *rewritten[5:]]
        self.assertFalse(Path(str(self.owner_copy)).exists())
        self.assertNotEqual(scratch_argv, rewritten)

    def test_the_mcp_attach_copies_are_owner_private(self):
        attach = self.root / "attach.env"
        attach.write_text("MV_CORE_CONFIG=/x\n", encoding="utf-8")
        attach.chmod(0o600)
        session = self.root / "mcp-session.json"
        session.write_text(json.dumps({"attach_env": str(attach)}), encoding="utf-8")
        session.chmod(0o600)
        self.stub_transport("mcp")
        with patch.dict(os.environ, {"VP_MCP_SESSION": str(session)}):
            self.namespace["guardian_recovery"]("mcp")
        for name in ("guardian-attach.env", "guardian-mcp.json"):
            mode = stat.S_IMODE((self.scratch / name).stat().st_mode)
            self.assertEqual(mode, 0o600, name)
        self.assertIn("MV_DESK_OWNER_CONFIG=", (self.scratch / "guardian-attach.env").read_text())


class PrivatePreflightTests(RunnerCase):
    PIN = "b" * 64

    class Refusal(Exception):
        def __init__(self, message, reply=None):
            super().__init__(message)
            self.reply = reply or {"code": "FAKE_REFUSAL"}

    def setUp(self):
        super().setUp()
        self.measured = {"image_id": "sha256:" + "c" * 64, "closure_manifest_sha256": "d" * 64,
                         "candidate_profile_jcs_sha256": self.PIN}
        self.owner = {"profile": {"path": str(self.root / "profile.json")},
                      "guardian": {"path": str(self.root / "guardian.json")},
                      "socket_path": str(self.root / "private.sock")}
        self.namespace["owner_doc"] = self.owner
        self.namespace["ledger_path"] = self.root / "LIVE_LINES.jsonl"
        self.namespace["root"] = REPO
        self.pin = self.PIN
        self.problem = None
        driver = types.ModuleType("b5_desk_driver")
        driver.DriverRefusal = self.Refusal
        driver.load_profile = lambda path: ({"profile": True}, self.pin)
        driver.load_guardian_policy = lambda *args: None
        preflight = types.ModuleType("b5_desk_preflight")
        preflight.DESK_PROFILE_SHA256 = self.PIN
        preflight.default_socket = lambda: "/run/user/1000/viewpoint-tools/fcbootl-next.sock"
        preflight.check_tools = lambda ledger, endpoint: self.problem
        qdl = types.ModuleType("qemu_desk_launch")
        qdl.LaunchRefusal = self.Refusal
        qdl.LaunchEnv = types.SimpleNamespace
        setup = self.root / "setup.json"
        setup.write_text(json.dumps({"source_root": str(REPO)}), encoding="utf-8")
        setup.chmod(0o600)

        def measure(*, env, profile_path, guardian_path):
            self.assertEqual(env.setup_path, setup)
            self.assertEqual(env.contracts_dir, REPO / "contracts/v0.2")
            return self.measured

        qdl.measure_notepad_vm_profile = measure
        qualification = types.ModuleType("b5_qualification")

        def verify_package_closure(measured, *, profile_sha256):
            self.assertEqual(measured, self.measured)
            self.assertEqual(profile_sha256, self.PIN)

        qualification.verify_package_closure = verify_package_closure
        for name, module in (("b5_desk_driver", driver), ("b5_desk_preflight", preflight),
                             ("qemu_desk_launch", qdl), ("b5_qualification", qualification)):
            sys.modules[name] = module
            self.addCleanup(sys.modules.pop, name, None)

    def preflight(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.namespace["private_preflight"](self.root / "setup.json")
        return out.getvalue()

    def test_a_profile_pin_mismatch_is_refused(self):
        self.pin = "e" * 64
        with self.assertRaisesRegex(SystemExit, "DESK_PROFILE_UNQUALIFIED"):
            self.preflight()

    def test_the_installed_tools_socket_is_refused_by_resolved_identity(self):
        self.owner["socket_path"] = "/run/../run/user/1000/viewpoint-tools/fcbootl-next.sock"
        with self.assertRaisesRegex(SystemExit, "own Tools socket"):
            self.preflight()

    def test_an_unready_tools_ledger_is_refused(self):
        self.problem = ["DESK_TOOLS_PIN_MISMATCH"]
        with self.assertRaisesRegex(SystemExit, "DESK_TOOLS_PIN_MISMATCH"):
            self.preflight()

    def test_a_qualified_private_profile_is_accepted(self):
        self.assertEqual(json.loads(self.preflight()),
                         {"mode": "private", "image_id": self.measured["image_id"],
                          "closure_manifest_sha256": self.measured["closure_manifest_sha256"],
                          "profile_jcs_sha256": self.PIN})


class CuVmBoundaryTests(RunnerCase):
    def test_missing_configuration_yields_a_structured_runtime_refusal(self):
        self.namespace.update(root=REPO, owner_doc={"journal_root": str(self.root)}, lane="cli")
        with patch.dict(os.environ, {"G02_STATE": str(self.root)}), self.assertRaises(SystemExit) as failure:
            self.namespace["run_cu_vm"]({"evidence": str(self.root)}, TARGET, "cli")
        document = json.loads(str(failure.exception.code))
        self.assertEqual(document["code"], "CU_VM_RUNTIME_REFUSED")
        self.assertTrue(document["reason"])
        self.assertIsNone(document["retry_after"])
        self.assertTrue(document["next_command"]["argv"])


class JoinedReleaseTests(RunnerCase):
    def test_a_stop_without_exactly_one_release_receipt_is_refused(self):
        for evidence in ([], [{"path": "/a"}, {"path": "/b"}]):
            with self.assertRaisesRegex(SystemExit, "signed release receipt"):
                self.namespace["joined_release"](CAPSULE, {"evidence": evidence})

    def cu_vm_custody(self):
        from qemu_desk_launch import _custody_seal, _persist_scope_populated_zero, write_record

        attempt = self.root / CAPSULE
        attempt.mkdir(mode=0o700)
        grant = {"attempt_id": "desk-attempt", "boot_id": "desk-boot"}
        claim = {"attempt_id": grant["attempt_id"]}
        scope = {"invocation_id": "desk-invocation", "path": "/sys/fs/cgroup/desk.scope"}
        custody = {"schema": "vp.qemu_desk_custody/v2", **grant, "incarnation": "desk-incarnation",
                   "scope": scope, "claim": claim, "control_secret": "a" * 64}
        custody["custody_hmac"] = _custody_seal(custody["control_secret"], custody)
        write_record(attempt / "desk-custody.json", custody)
        _persist_scope_populated_zero(attempt, scope, b"populated 0\nfrozen 0\n",
                                     custody["control_secret"], persisted=custody)
        return attempt, grant, claim, scope

    def test_cu_vm_accepts_authenticated_empty_scope_from_the_release_attempt(self):
        self.namespace["require_cu_vm_custody"](*self.cu_vm_custody())

    def test_cu_vm_refuses_a_missing_authenticated_empty_scope(self):
        attempt, grant, claim, scope = self.cu_vm_custody()
        (attempt / "scope-populated-zero.json").unlink()
        with self.assertRaisesRegex(SystemExit, "no authenticated empty-scope record"):
            self.namespace["require_cu_vm_custody"](attempt, grant, claim, scope)

    def test_cu_vm_refuses_an_empty_scope_bound_to_a_different_incarnation(self):
        from qemu_desk_launch import _persist_scope_populated_zero, read_record

        attempt, grant, claim, scope = self.cu_vm_custody()
        custody = read_record(attempt / "desk-custody.json")
        _persist_scope_populated_zero(attempt, scope, b"populated 0\nfrozen 0\n", custody["control_secret"],
                                     persisted={**custody, "incarnation": "other-incarnation"})
        with self.assertRaisesRegex(SystemExit, "no authenticated empty-scope record"):
            self.namespace["require_cu_vm_custody"](attempt, grant, claim, scope)


class RunnerErrorTests(RunnerCase):
    def test_refusal_is_rendered_after_settling_the_run(self):
        program = """
import sys
from pathlib import Path
from tests.test_b5_g02_frame_checks import load_runner

runner = load_runner(sys.argv[1])
runner.update(lane="cli", root=Path.cwd(), run_id="a"*32, retired=False,
              owner_path=Path(sys.argv[2]), ledger_path=Path(sys.argv[3]))
try:
    runner["fail"]("An evidence check failed.")
finally:
    Path(sys.argv[2]).write_text(runner["run_id"], encoding="ascii")
    runner["retired"] = True
"""
        settled = self.root / "settled"
        result = subprocess.run([sys.executable, "-B", "-c", program, str(self.source), str(settled),
                                 str(self.root / "LIVE_LINES.jsonl")], cwd=REPO,
                                capture_output=True, text=True, timeout=15, check=False)
        self.assertEqual(result.returncode, 1)
        refusal = json.loads(result.stderr)
        self.assertEqual(refusal["run"], settled.read_text(encoding="ascii"))
        self.assertEqual(refusal["next_command"]["argv"], ["bash", str(self.source), "cli"])
        clean_env = {key: value for key, value in os.environ.items()
                     if not key.startswith(("G02_", "MV_"))}
        retry = subprocess.run(refusal["next_command"]["argv"], env=clean_env, cwd=REPO,
                               capture_output=True, text=True, timeout=15, check=False)
        self.assertEqual(retry.returncode, 1)
        self.assertEqual(json.loads(retry.stderr)["code"], "G02_ATTACHMENT_INCOMPLETE")

    def test_a_cleanup_refusal_is_attached_to_the_primary_cause(self):
        owner, ledger = self.root / "owner.json", self.root / "LIVE_LINES.jsonl"
        self.namespace.update(root=REPO, run_id="a" * 32, retired=False,
                              owner_path=owner, ledger_path=ledger)
        primary = SystemExit(self.namespace["StepRefusal"]("focus", {
            "code": "CORE_RECEIPT_MISSING", "reason": "The focus receipt is absent.",
            "retry_after": None, "retry_on": "owner_or_tools_evidence_changed", "run": "a" * 32,
            "next_command": {"argv": ["mvctl", "focus"], "scope": "current_lane"}}))

        def refusing_stop(*_args):
            raise SystemExit(self.namespace["StepRefusal"]("stop", {
                "code": "CUSTODY_UNPROVED", "reason": "custody_unproved", "retry_after": None,
                "retry_on": "owner_or_tools_evidence_changed", "run": "a" * 32,
                "next_command": {"argv": ["driver", "--replay"], "scope": "current_lane"}}))

        self.namespace["call"] = refusing_stop
        self.namespace["cleanup_cycle"](CAPSULE, "cli", primary)
        document = json.loads(str(primary.code))
        self.assertEqual(document["code"], "CORE_RECEIPT_MISSING")
        self.assertEqual(document["cleanup_refusal"]["code"], "CUSTODY_UNPROVED")
        self.assertEqual(document["next_command"]["argv"][-5:],
                         ["--run-id", "a" * 32, "--stop", "--live-lines", str(ledger)])

    def test_refusal_keeps_same_run_stop_when_retirement_is_unproved(self):
        owner, ledger = self.root / "owner.json", self.root / "LIVE_LINES.jsonl"
        self.namespace.update(lane="cli", root=REPO, run_id="a" * 32, retired=False,
                              owner_path=owner, ledger_path=ledger)
        with self.assertRaises(SystemExit) as caught:
            self.namespace["fail"]("An evidence check failed.")
        refusal = json.loads(str(caught.exception))
        self.assertEqual(refusal["next_command"]["argv"], [
            sys.executable, "-B", str(REPO / "daemon-adapter/tools/b5_desk_driver.py"), "--config",
            str(owner), "--run-id", "a" * 32, "--stop", "--live-lines", str(ledger),
        ])

    def test_the_boundary_prints_one_bounded_line_without_the_input(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.namespace["runner_error"](ValueError, ValueError("secret marker"), None)
        text = stderr.getvalue()
        self.assertEqual(text.count("\n"), 1)
        self.assertIn("ValueError", text)
        self.assertNotIn("secret marker", text)
        self.assertEqual(json.loads(text)["code"], "G02_INTERNAL_REFUSAL")


def ledger_reader():
    """Import the driver's ledger reader, supplying only its absent strict decoder.

    The driver imports fc_boot and rfc8785 together. When the private wheel is
    not on this interpreter's path (a bare checkout), the module still defines
    Ledger but leaves decode unset. The runner under test is the shell script, so
    the test restores the same strict decoder fc_boot installs instead of
    skipping the settlement route.
    """
    import b5_desk_driver as driver

    if not hasattr(driver, "decode"):
        def decode(raw):
            def unique(pairs):
                fields = {}
                for key, value in pairs:
                    if key in fields:
                        raise ValueError("duplicate JSON key")
                    fields[key] = value
                return fields

            return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)

        driver.decode = decode
    return driver


class RefusedOpenSettlementTests(RunnerCase):
    """Settle a refused open through the owner driver before rendering the refusal."""

    def setUp(self):
        ledger_reader()
        super().setUp()
        self.run_id = "b" * 32
        self.ledger = self.root / "LIVE_LINES.jsonl"
        self.start_row(self.ledger, self.run_id)
        self.journal = self.root / "journal"
        self.attempt_record(self.run_id, self.ledger, self.journal)
        self.primary = self.refused_add()

    def refused_add(self):
        refusal = {"code": "CAPACITY_BELOW_FLOOR", "reason": "capacity_below_floor", "retry_after": None,
                   "retry_on": "owner_or_tools_evidence_changed", "run": self.run_id,
                   "next_command": {"argv": ["python3", "-B", "foreign", "--replay"], "scope": "current_lane"}}
        self.namespace.update(lane="cli", owner_path=self.root / "owner.json", ledger_path=self.ledger,
                              owner_doc={"journal_root": str(self.journal)}, tag="g02-test",
                              run_id=None, retired=False)
        self.namespace["invoke"] = lambda *_args: (False, refusal)
        with self.assertRaises(SystemExit) as caught:
            self.namespace["call"]("vp_capsule_call", {"op": "add"}, "add", "cli")
        self.assertEqual(self.namespace["run_id"], self.run_id)
        self.namespace["root"] = self.driver_root()
        return caught.exception

    def settle(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.namespace["cleanup_cycle"](None, "cli", self.primary)
        return output.getvalue()

    def rendered(self):
        with patch.object(sys, "argv", ["G02_RUN.sh", str(self.source), "cli"]):
            return json.loads(str(self.primary.code))

    def test_a_refused_open_is_settled_before_the_primary_refusal_is_rendered(self):
        settlement = json.loads(self.settle())["refused_open_settlement"]
        self.assertIs(self.namespace["retired"], True)
        self.assertEqual((settlement["run"], settlement["driver_rc"], settlement["end"]["event"],
                          settlement["end"]["status"]), (self.run_id, 0, "END", "retired"))
        self.assertEqual([row["event"] for row in self.rows(self.ledger)], ["START", "END"])
        refusal = self.rendered()
        self.assertEqual(refusal["code"], "CAPACITY_BELOW_FLOOR")
        self.assertNotIn("cleanup_refusal", refusal)
        self.assertEqual(refusal["next_command"]["argv"], ["bash", str(self.source), "cli"])
        self.assertEqual(refusal["next_command"]["scope"], "after_required_evidence")

    def test_a_failed_settlement_keeps_the_primary_cause_and_the_same_run_stop(self):
        self.namespace["root"] = self.driver_root(source="import sys\nsys.exit(3)\n")
        self.assertEqual(self.settle(), "")
        self.assertIs(self.namespace["retired"], False)
        refusal = self.rendered()
        self.assertEqual(refusal["code"], "CAPACITY_BELOW_FLOOR")
        self.assertEqual(refusal["cleanup_refusal"]["code"], "G02_EVIDENCE_REFUSED")
        self.assertEqual(refusal["next_command"]["argv"][-5:],
                         ["--run-id", self.run_id, "--stop", "--live-lines", str(self.ledger)])
        self.assertEqual([row["event"] for row in self.rows(self.ledger)], ["START"])

    def test_a_refused_open_bound_to_another_ledger_is_never_settled(self):
        other = self.root / "other.jsonl"
        other.write_text("", encoding="utf-8")
        self.attempt_record(self.run_id, self.ledger, self.journal, bound_ledger=other)
        self.settle()
        refusal = self.rendered()
        self.assertEqual(refusal["cleanup_refusal"]["reason"], "The refused open does not bind the owning ledger.")
        self.assertEqual([row["event"] for row in self.rows(self.ledger)], ["START"])


if __name__ == "__main__":
    unittest.main()
