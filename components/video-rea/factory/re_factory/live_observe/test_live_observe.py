# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture oracles for the pilot, using owned video and Electron package bytes."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
from struct import pack
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw
from binary.electron import encode_package_receipt, inspect_package

from . import ReceiptPin, Refusal, evaluate, publish_pilot, reopen_pilot
from .evidence import OBS_PREFLIGHT, PRIVACY_STATE, reopen_package

HERE = Path(__file__).resolve().parent
COMPONENT = HERE.parents[2]
DEPENDENCIES = COMPONENT / "source/tests/obs_dependency_pins.json"
SCOPE = {"origin": "private_fixture", "profile": "offline_fixture", "promotion": False,
         "terminal": "OK", "workflow": "fixture-settings"}
BOX = [8, 12, 64, 24]
MOVED = [20, 22, 64, 24]
LABELS = ["HOME", "HOME", "SETTINGS", "SETTINGS"]
PTS = [0, 250, 500, 750]
FIXTURE_WINDOW = {"start_pts": 0, "end_pts": 1000,
                  "time_base": {"numerator": 1, "denominator": 1000}}
PRIVACY_EPOCH = 7
CHANNEL = "fixture:open-settings"
WORKFLOW_MEMBERS = ("package.json", "workflow.js", "unused.js")


def sha(raw):
    return sha256(raw).hexdigest()


def json_bytes(record):
    return (json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def write_json(path, record):
    raw = json_bytes(record)
    path.write_bytes(raw)
    return sha(raw)


def load(path):
    return json.loads(path.read_bytes())


def panel(label, box):
    x, y, w, h = box
    bg = "#294c60" if label == "HOME" else "#645b38"
    frame = Image.new("RGB", (96, 64), "#141e28")
    draw = ImageDraw.Draw(frame)
    draw.rectangle((x, y, x + w - 1, y + h - 1), fill=bg)
    draw.text((x + 6, y + 6), label, fill="#ffffff")
    return frame


def run_producer(module, *args):
    command = [sys.executable, "-B", "-m", module, *map(str, args)]
    result = subprocess.run(command, cwd=COMPONENT, capture_output=True, timeout=45)
    if result.returncode:
        raise AssertionError(f"{command!r} exited {result.returncode}: {result.stdout!r} {result.stderr!r}")
    return result


def run_segment(root, masks=()):
    recording = root / "recording"
    recording_sha = sha((recording / "refs.json").read_bytes())
    scope_path = recording / "ui-state-fixture.json"
    scope_sha = write_json(scope_path, {
        "origin": "fixture", "visibility": "private", "promotion": False,
        "refs_sha256": recording_sha, "masks": list(masks),
    })
    output = root / "segment-output"
    run_segment_result = run_producer(
        "segment", recording / "frames.manifest.json", "--out", output,
        "--fixture-scope-sha256", scope_sha, "--tessdata-dir", root / "no-tessdata",
    )
    digest = json.loads(run_segment_result.stdout)["receipt"]["sha256"]
    (output / "segmentation.json").rename(root / "segmentation.json")
    output.rmdir()
    scope_path.rename(root / scope_path.name)
    return {
        "video": ReceiptPin(root, digest),
        "fixture_scope_sha256": scope_sha,
        "recording_sha256": recording_sha,
    }


def approve_clip(clip):
    """Issue the fixture owner's test approval before invoking either producer or join."""
    return write_json(clip.with_name("approval.json"), {
        "scope": "owned_synthetic_fixture", "path": str(clip),
        "sha256": sha(clip.read_bytes()), "privacy_cleared": True,
        "unavailable": ["omitted_hold_intervals"],
        "window": FIXTURE_WINDOW, "mask": [], "privacy_epoch": PRIVACY_EPOCH,
    })


def create_video(root, *, move=False, existing_clip=None):
    root.mkdir(mode=0o700)
    labels = ["HOME"] * len(LABELS) if move else LABELS
    boxes = [BOX, BOX, MOVED, MOVED] if move else [BOX] * len(LABELS)
    frames = [panel(label, box) for label, box in zip(labels, boxes, strict=True)]
    clip = root / "clip.mkv"
    if existing_clip is None:
        subprocess.run(["/usr/bin/ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                        "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", "96x64",
                        "-framerate", "4", "-i", "pipe:0", "-an", "-c:v", "ffv1",
                        "-threads", "1", str(clip)], input=b"".join(f.tobytes() for f in frames),
                       check=True, timeout=15)
    else:
        shutil.copyfile(existing_clip, clip)
    clip_sha = sha(clip.read_bytes())
    approval = root / "approval.json"
    admission_sha = approve_clip(clip)
    privacy_state = root / PRIVACY_STATE
    write_json(privacy_state, {"privacy_epoch": PRIVACY_EPOCH})
    bundle = root / "obs"
    run_producer("source.obs", clip, "--out", bundle, "--fixture-admission", approval,
                 "--privacy-state", privacy_state, "--dependency-pins", DEPENDENCIES,
                 "--sample", "500")
    (bundle / "recording").rename(root / "recording")
    clip_receipt = root / "clip_receipt.json"
    (bundle / clip_receipt.name).rename(clip_receipt)
    preflight = root / OBS_PREFLIGHT
    (bundle / preflight.name).rename(preflight)
    bundle.rmdir()

    sealed = load(clip_receipt)
    assert [row["pts"] for row in sealed["occurrences"]] == PTS
    inputs = run_segment(root)
    rows = []
    for frame, label, box, witness in zip(frames, labels, boxes, sealed["occurrences"], strict=True):
        x, y, w, h = box
        rgb_sha = sha(frame.tobytes())
        assert rgb_sha == witness["rgb_sha256"]
        rows.append({"ordinal": witness["frame_index"], "pts_ticks": witness["pts"],
                     "rgb_sha256": rgb_sha, "png_sha256": witness["png_sha256"],
                     "visible": {"label": label, "bbox": box,
                                 "rgb_sha256": sha(frame.crop((x, y, x + w, y + h)).tobytes())}})
    row = {"schema": "re.live_observe.fixture_annotations/v1", **SCOPE, "session": "fixture-run",
           "generation": 7, "stream": 0, "source_sha256": clip_sha,
           "recording_sha256": inputs["recording_sha256"], "occurrences": rows, "holds": []}
    return row, {**inputs, "clip_receipt_sha256": sha(clip_receipt.read_bytes()),
                 "fixture_admission_sha256": admission_sha,
                 "obs_preflight_sha256": sha(preflight.read_bytes()),
                 "dependency_pins": DEPENDENCIES.read_bytes(),
                 "annotations_sha256": write_json(root / "annotations.json", row)}


def create_package(root, *, alternate=False, move=False, target_box=None, unresolved=False,
                   call_in_unused=False):
    root.mkdir()
    target = "HOME" if move else "SETTINGS"
    to_box = target_box if target_box is not None else MOVED if move else BOX
    route = (f'const fixtureTransition = {{from: "HOME", fromBox: {BOX}, to: "{target}", '
             f'toBox: {to_box}, channel: "{CHANNEL}"}};')
    call = f'const fixtureInvoke = () => ipcRenderer.invoke("{CHANNEL}");'
    lines = [route, f'ipcMain.handle("{CHANNEL}", () => "{target}");']
    unused = ['ipcRenderer.invoke(dynamicChannel);']
    if call_in_unused:
        unused.append(call)
    else:
        lines.insert(1, call)
    if alternate:
        lines.append(f'ipcMain.handle("{CHANNEL}", () => "ABOUT");')
    if unresolved:
        lines.append('ipcMain.handle(dynamicChannel, () => "ABOUT");')
    members = {
        "package.json": json_bytes({"name": "fixture-pilot", "main": "workflow.js"}),
        "workflow.js": ("\n".join(lines) + "\n").encode(),
        "unused.js": ("\n".join(unused) + "\n").encode(),
        "opaque.dat": b"independently withheld fixture range",
    }
    index = {}
    offset = 0
    for name, data in members.items():
        index[name] = {"offset": str(offset), "size": len(data)}
        offset += len(data)
    header = json_bytes({"files": index}).rstrip(b"\n")
    padding = b"\0" * (-len(header) % 4)
    header_pickle = pack("<II", 4 + len(header) + len(padding), len(header)) + header + padding
    archive = pack("<II", 4, len(header_pickle)) + header_pickle + b"".join(members.values())
    path = root / "app.asar"
    path.write_bytes(archive)
    package_sha = sha(archive)
    row = inspect_package(path, package_sha256=package_sha, workflow_members=WORKFLOW_MEMBERS,
                          mode="offline_fixture")
    receipt = encode_package_receipt(row)
    (root / "package.receipt.json").write_bytes(receipt)
    return row, {"package": ReceiptPin(root, sha(receipt)), "package_sha256": package_sha,
                 "workflow_members": WORKFLOW_MEMBERS}


def create_binding(root, verified_annotations, reopened_package):
    binding_row = {"schema": "re.live_observe.fixture_binding/v1", **SCOPE,
                   **{key: verified_annotations[key] for key in
                      ("workflow", "source_sha256", "recording_sha256", "session", "generation", "stream")},
                   "build_sha256": reopened_package["build_sha256"],
                   "package_sha256": reopened_package["package_sha256"]}
    return ReceiptPin(root, write_json(root / "binding.receipt.json", binding_row))


def create_inputs(root, *, existing_clip=None):
    annotations, video = create_video(root / "video", existing_clip=existing_clip)
    package_row, package = create_package(root / "code")
    observed = evaluate("video-only", **video)
    assert observed["status"] == "OK", observed["outcomes"]
    reopened = reopen_package(package["package"], package["package_sha256"], package["workflow_members"], None)
    binding = create_binding(root, observed["video"], reopened)
    binding_row = load(root / "binding.receipt.json")
    return annotations, package_row, binding_row, {**video, **package, "binding": binding}



def write_pins(root, inputs, result):
    pins = {k: v for k, v in inputs.items()
            if k not in {"video", "binding", "package", "dependency_pins"}}
    pins.update({role: inputs[role].sha256 for role in ("video", "package", "binding")})
    pins["dependency_pins_sha256"] = sha(inputs["dependency_pins"])
    pins["result"] = result
    write_json(root / "pins.json", pins)


def read_pins(root):
    pins = load(root / "pins.json")
    dependency_pins = DEPENDENCIES.read_bytes()
    if sha(dependency_pins) != pins.pop("dependency_pins_sha256"):
        raise ValueError("fixture dependency pin mismatch")
    result = pins.pop("result")
    for role, directory in (("video", root / "video"), ("package", root / "code"), ("binding", root)):
        pins[role] = ReceiptPin(directory, pins[role])
    return result, {**pins, "dependency_pins": dependency_pins}


class WorkflowJoinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(dir=HERE, prefix=".fixture-")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.annotations, cls.package_row, cls.binding_row, cls.base_inputs = create_inputs(cls.root)
        cls.video_root = cls.base_inputs["video"].root
        cls.pkg_root = cls.base_inputs["package"].root

    def setUp(self):
        self.case = self.root / self._testMethodName
        self.case.mkdir()
        self.inputs = self.base_inputs.copy()

    def video_with(self, row):
        root = self.case / "changed-video"
        shutil.copytree(self.video_root, root)
        self.inputs["video"] = ReceiptPin(root, self.inputs["video"].sha256)
        self.inputs["fixture_admission_sha256"] = approve_clip(root / "clip.mkv")
        self.inputs["annotations_sha256"] = write_json(root / "annotations.json", row)
        return root

    def package_with(self, row=None, **options):
        root = self.case / "changed-code"
        if row is None:
            row, package = create_package(root, **options)
            self.inputs.update(package)
        else:
            shutil.copytree(self.pkg_root, root)
            pin = write_json(root / "package.receipt.json", row)
            self.inputs["package"] = ReceiptPin(root, pin)
        return row, root

    def binding_with(self, row):
        self.inputs["binding"] = ReceiptPin(self.case, write_json(self.case / "binding.receipt.json", row))

    def bind_package(self):
        package_sha = self.inputs["package_sha256"]
        self.binding_with({**self.binding_row, "build_sha256": package_sha, "package_sha256": package_sha})

    def joined(self):
        return evaluate("joined", **self.inputs)

    def assert_blocked(self, report):
        self.assertEqual((report["status"], report["rc"], report["links"]), ("INCOMPLETE", 3, []))
        self.assertFalse(report["promotion"])
        self.assertEqual(report["origin"], "private_fixture")

    def test_occurrence_timeline_minimal_rebuild_and_exact_static_link(self):
        report = self.joined()
        self.assertEqual((report["status"], report["rc"]), ("OK", 0))
        self.assertEqual(report["outcomes"], {role: {"status": "OK"}
                                              for role in ("video", "package", "binding")})
        timeline = report["video"]["timeline"]
        self.assertEqual([entry["ordinal"] for entry in timeline], list(range(4)))
        self.assertEqual([entry["pts_ticks"] for entry in timeline], PTS)
        self.assertEqual([entry["duplicate_of"] for entry in timeline], [None, 0, None, 2])
        self.assertEqual(report["video"]["time_base"], {"numerator": 1, "denominator": 1000})
        self.assertEqual(report["video"]["geometry"], [96, 64])
        rebuild = report["rebuild_spec"]
        self.assertEqual(rebuild["states"], [{"label": "HOME", "bbox": BOX, "occurrences": [0, 1]},
                                             {"label": "SETTINGS", "bbox": BOX, "occurrences": [2, 3]}])
        self.assertEqual(rebuild["transitions"], [{"before": 1, "after": 2, "trigger": "unknown",
                                                 "from": {"label": "HOME", "bbox": BOX},
                                                 "to": {"label": "SETTINGS", "bbox": BOX}}])
        self.assertEqual(rebuild["verified_prefix_through"], 3)
        self.assertEqual({k: report["package"][k] for k in self.package_row}, self.package_row)
        self.assertEqual(report["package"]["schema"], "rea.electron.package_receipt/v1")
        self.assertEqual(report["video"]["segmentation_schema"], "rea.segmentation/v1")
        self.assertEqual(report["video"]["clip_receipt_sha256"], self.inputs["clip_receipt_sha256"])
        self.assertTrue(report["package"]["unresolved"])
        self.assertTrue(report["package"]["inventory"]["residuals"])
        link, = report["links"]
        self.assertEqual(link["kind"], "static_correspondence")
        self.assertEqual([row["ordinal"] for row in link["occurrences"]], [1, 2])
        self.assertEqual([row["pts_ticks"] for row in link["occurrences"]], [250, 500])
        self.assertEqual([f["kind"] for f in link["facts"]],
                         ["renderer_transition", "ipc_call", "ipc_handler"])
        self.assertEqual(link["build_sha256"], self.inputs["package_sha256"])
        archive = (self.pkg_root / "app.asar").read_bytes()
        for fact in link["facts"]:
            span = fact["source"]["range"]
            self.assertEqual(sha(archive[span["offset"]:span["offset"] + span["length"]]),
                             span["sha256"])
            self.assertEqual(fact["source"]["member_sha256"], link["member_sha256"])
        self.assertEqual((link["runtime_ipc"], link["trigger"]), ("AUSENTE", "unknown"))

    def test_independent_process_reopens_published_receipt(self):
        destination = self.case / "result"
        receipt_sha = publish_pilot(destination, "joined", **self.inputs)
        receipt = (destination / "receipt.json").read_bytes()
        self.assertEqual(sha(receipt), receipt_sha)
        self.assertEqual(json.loads(receipt)["terminal"], "OK")
        self.assertEqual(json.loads(receipt)["parents"]["fixture_admission"],
                         self.inputs["fixture_admission_sha256"])
        self.assertEqual(json.loads(receipt)["parents"]["obs_preflight"],
                         self.inputs["obs_preflight_sha256"])
        write_pins(self.root, self.inputs, receipt_sha)
        script = """
import json
from pathlib import Path
import sys
from re_factory.live_observe import reopen_pilot
from re_factory.live_observe.test_live_observe import read_pins

pin, inputs = read_pins(Path(sys.argv[2]))
print(json.dumps(reopen_pilot(Path(sys.argv[1]), pin, "joined", **inputs)))
"""
        process = subprocess.run(
            [sys.executable, "-B", "-c", script, str(destination), str(self.root)],
            check=True, capture_output=True, timeout=60,
        )
        self.assertEqual(json.loads(process.stdout), self.joined())
        with self.assertRaisesRegex(Refusal, "^publication_conflict$"):
            publish_pilot(destination, "joined", **self.inputs)

    def test_committed_example_requires_retained_segmentation(self):
        example = HERE / "fixture_example"
        pin, inputs = read_pins(example)
        retained = example / "result"
        self.assertEqual(pin, "2a0d981b8a36f9757d1df604fd4a9391255603884e26b41dadab51b2776c6afb")
        self.assertEqual(sha((retained / "receipt.json").read_bytes()), pin)
        payload = (retained / "pilot.json").read_bytes()
        self.assertEqual(sha(payload), load(retained / "receipt.json")["receipts"][0]["sha256"])
        with self.assertRaisesRegex(Refusal, "^receipt_replay_mismatch$"):
            reopen_pilot(retained, pin, "joined", **inputs)

        intact = evaluate("joined", **inputs)
        self.assert_blocked(intact)
        self.assertEqual(intact["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "video_pins_required"})
        self.assertEqual(intact["outcomes"]["package"], {"status": "OK"})
        self.assertEqual(intact["package"], json.loads(payload)["package"])

        # Withhold only the committed segmentation in a scratch copy of the video parents.
        copy = self.case / "committed-video"
        shutil.copytree(inputs["video"].root, copy)
        copied_inputs = {**inputs, "video": ReceiptPin(copy, inputs["video"].sha256)}
        self.assertEqual(evaluate("joined", **copied_inputs), intact)
        (copy / "segmentation.json").unlink()
        withheld = evaluate("joined", **copied_inputs)
        self.assert_blocked(withheld)
        self.assertEqual(withheld["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "input_unavailable"})
        self.assertEqual(withheld["package"], intact["package"])

    def test_fresh_export_of_archived_clip_replays_with_current_admission(self):
        example = HERE / "fixture_example"
        archived_pin, archived = read_pins(example)
        historical = example / "result"
        receipt = (historical / "receipt.json").read_bytes()
        payload = (historical / "pilot.json").read_bytes()
        self.assertEqual(sha(receipt), archived_pin)
        self.assertEqual(sha(payload), json.loads(receipt)["receipts"][0]["sha256"])

        old_video = archived["video"].root
        _, fresh = create_video(self.case / "video", existing_clip=old_video / "clip.mkv")
        video = fresh["video"].root
        for role, name in (
            ("fixture_admission", "approval.json"),
            ("clip_receipt", "clip_receipt.json"),
            ("recording", "recording/refs.json"),
            ("fixture_scope", "ui-state-fixture.json"),
            ("annotations", "annotations.json"),
        ):
            with self.subTest(parent=role):
                key = f"{role}_sha256"
                self.assertEqual(sha((old_video / name).read_bytes()), archived[key])
                self.assertEqual(sha((video / name).read_bytes()), fresh[key])
                self.assertNotEqual(fresh[key], archived[key])

        old_clip = load(old_video / "clip_receipt.json")
        clip = load(video / "clip_receipt.json")
        source_sha = sha((old_video / "clip.mkv").read_bytes())
        self.assertEqual(sha((video / "clip.mkv").read_bytes()), source_sha)
        self.assertEqual(clip["source_sha256"], source_sha)
        self.assertEqual(load(video / "approval.json")["sha256"], source_sha)
        self.assertEqual(sha((video / OBS_PREFLIGHT).read_bytes()), fresh["obs_preflight_sha256"])
        self.assertEqual(load(video / OBS_PREFLIGHT)["clip_receipt_sha256"], fresh["clip_receipt_sha256"])

        manifest = "recording/frames.manifest.json"
        old_manifest = load(old_video / manifest)
        old_manifest_sha = sha((old_video / manifest).read_bytes())
        manifest_sha = sha((video / manifest).read_bytes())
        self.assertEqual(load(video / manifest), {
            **old_manifest, "frames": [{**frame, "render_index": index}
                                      for index, frame in enumerate(old_manifest["frames"])],
        })
        self.assertEqual(old_clip["artifacts"]["frames.manifest.json"], old_manifest_sha)
        self.assertEqual(load(video / "recording/refs.json"), {
            **load(old_video / "recording/refs.json"),
            "frames.manifest.json": f"af://sha256/{manifest_sha}",
        })
        self.assertEqual(clip, {
            **old_clip, "unavailable": ["omitted_hold_intervals"],
            "artifacts": {**old_clip["artifacts"], "frames.manifest.json": manifest_sha,
                          "refs.json": fresh["recording_sha256"]},
        })
        self.assertEqual(load(video / "ui-state-fixture.json"), {
            **load(old_video / "ui-state-fixture.json"), "refs_sha256": fresh["recording_sha256"],
        })
        annotation_path = video / "annotations.json"
        annotations = load(annotation_path)
        self.assertEqual(annotations, {
            **load(old_video / annotation_path.name), "recording_sha256": fresh["recording_sha256"],
        })
        old_segmentation = (old_video / "segmentation.json").read_bytes()
        segmentation = (video / "segmentation.json").read_bytes()
        self.assertEqual(sha(old_segmentation), archived["video"].sha256)
        self.assertEqual(sha(segmentation), fresh["video"].sha256)
        self.assertNotEqual(fresh["video"].sha256, archived["video"].sha256)
        old_segment = json.loads(old_segmentation)
        self.assertIn(old_manifest_sha, old_segment["derived_from"])
        self.assertEqual(json.loads(segmentation), {
            **old_segment, "fixture_scope_sha256": fresh["fixture_scope_sha256"],
            "derived_from": [manifest_sha if parent == old_manifest_sha else parent
                             for parent in old_segment["derived_from"]],
        })

        # The archived clip receipt pins the ordered witnesses and the W1 repeat ledger.
        witnesses = old_clip["occurrences"]
        self.assertEqual([row["frame_index"] for row in witnesses], list(range(len(PTS))))
        self.assertEqual([row["pts"] for row in witnesses], PTS)
        clock_path = old_video / "recording/clock.json"
        self.assertEqual(sha(clock_path.read_bytes()), old_clip["artifacts"]["clock.json"])
        repeats = [row["duplicate_of"] for row in load(clock_path)["occurrences"]]
        self.assertEqual(repeats, [None, 0, None, 2])
        observed = evaluate("video-only", **fresh)
        self.assertEqual(observed["status"], "OK", observed["outcomes"])
        for occurrence, witness, repeat in zip(observed["video"]["timeline"], witnesses, repeats, strict=True):
            self.assertIs(type(occurrence["pts_ticks"]), int)
            self.assertEqual(
                (occurrence["ordinal"], occurrence["pts_ticks"], occurrence["rgb_sha256"],
                 occurrence["png_sha256"], occurrence["duplicate_of"]),
                (witness["frame_index"], witness["pts"], witness["rgb_sha256"], witness["png_sha256"], repeat),
            )

        package = reopen_package(archived["package"], archived["package_sha256"], archived["workflow_members"], None)
        binding = create_binding(self.case, observed["video"], package)
        old_binding = archived["binding"]
        binding_file = binding.root / "binding.receipt.json"
        archived_binding_file = old_binding.root / binding_file.name
        self.assertEqual(sha(archived_binding_file.read_bytes()), old_binding.sha256)
        self.assertEqual(sha(binding_file.read_bytes()), binding.sha256)
        self.assertNotEqual(binding.sha256, old_binding.sha256)
        self.assertEqual(load(binding_file), {
            **load(archived_binding_file), "recording_sha256": fresh["recording_sha256"],
        })

        fresh_inputs = {**archived, **fresh, "binding": binding}
        destination = self.case / "result"
        fresh_pin = publish_pilot(destination, "joined", **fresh_inputs)
        self.assertNotEqual(fresh_pin, archived_pin)
        report = reopen_pilot(destination, fresh_pin, "joined", **fresh_inputs)
        expected = json.loads(payload)
        expected["video"].update(recording_sha256=fresh["recording_sha256"],
                                 segmentation_sha256=fresh["video"].sha256,
                                 clip_receipt_sha256=fresh["clip_receipt_sha256"],
                                 unavailable=clip["unavailable"])
        self.assertEqual(report, expected)
        self.assertEqual(load(destination / "receipt.json")["parents"], {
            "video": fresh["video"].sha256, "recording": fresh["recording_sha256"],
            "clip_receipt": fresh["clip_receipt_sha256"], "fixture_scope": fresh["fixture_scope_sha256"],
            "annotations": fresh["annotations_sha256"], "obs_dependencies": sha(fresh["dependency_pins"]),
            "fixture_admission": fresh["fixture_admission_sha256"], "obs_preflight": fresh["obs_preflight_sha256"],
            "package": archived["package"].sha256, "package_bytes": package["package_sha256"],
            "binding": binding.sha256,
        })

        stale = evaluate("joined", **{**fresh_inputs, "binding": old_binding})
        self.assert_blocked(stale)
        self.assertEqual(stale["outcomes"]["binding"], {"status": "REFUSED", "reason": "foreign_recording"})
        self.assertEqual(stale["video"], report["video"])
        self.assertEqual(stale["package"], report["package"])

        link, = report["links"]
        affected = link["occurrences"][0]["ordinal"]
        earlier, selected = annotations["occurrences"][affected - 1:affected + 1]
        for field in ("png_sha256", "rgb_sha256"):
            self.assertEqual(earlier[field], selected[field])
        self.assertLess(earlier["pts_ticks"], selected["pts_ticks"])
        annotations["occurrences"][affected] = earlier
        original = annotation_path.read_bytes()
        try:
            substituted_pin = write_json(annotation_path, annotations)
            substituted = evaluate("joined", **{**fresh_inputs, "annotations_sha256": substituted_pin})
        finally:
            annotation_path.write_bytes(original)
        self.assert_blocked(substituted)
        self.assertEqual(substituted["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "occurrence_order", "occurrence": affected})
        self.assertEqual(substituted["package"], report["package"])

        missing = evaluate("joined", **{**fresh_inputs, "fixture_admission_sha256": None})
        self.assert_blocked(missing)
        self.assertEqual(missing["outcomes"]["video"], {"status": "REFUSED", "reason": "video_pins_required"})
        self.assertEqual(missing["package"], report["package"])

    def test_withdrawals_preserve_exact_evidence_and_do_not_read_withheld_inputs(self):
        joined = self.joined()
        unavailable = ReceiptPin(self.case / "does-not-exist", "f" * 64)
        video_receipt = self.case / "video-result"
        video_inputs = {**self.inputs, "package": unavailable, "binding": unavailable}
        pin = publish_pilot(video_receipt, "video-only", **video_inputs)
        video = reopen_pilot(video_receipt, pin, "video-only", **video_inputs)
        self.assertEqual(video["status"], "OK")
        self.assertEqual(video["video"], joined["video"])
        self.assertEqual(video["rebuild_spec"], joined["rebuild_spec"])
        self.assertIsNone(video["package"])
        self.assertEqual(video["links"], [])
        self.assertEqual(set(json.loads((video_receipt / "receipt.json").read_bytes())["parents"]),
                         {"video", "recording", "clip_receipt", "fixture_scope",
                          "annotations", "obs_dependencies", "fixture_admission", "obs_preflight"})
        code_receipt = self.case / "code-result"
        code_inputs = {**self.inputs, "video": unavailable, "binding": unavailable}
        pin = publish_pilot(code_receipt, "code-only", **code_inputs)
        code = reopen_pilot(code_receipt, pin, "code-only", **code_inputs)
        self.assertEqual(code["status"], "OK")
        self.assertEqual(code["package"], joined["package"])
        self.assertIsNone(code["video"])
        self.assertIsNone(code["rebuild_spec"])
        self.assertEqual(code["links"], [])
        self.assertEqual(set(json.loads((code_receipt / "receipt.json").read_bytes())["parents"]),
                         {"package", "package_bytes"})

    def test_foreign_build_preserves_both_unimodal_findings(self):
        self.binding_with({**self.binding_row, "build_sha256": "f" * 64})
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["binding"], {"status": "REFUSED", "reason": "foreign_build"})
        self.assertEqual(report["video"], evaluate("video-only", **self.inputs)["video"])
        self.assertEqual(report["package"], evaluate("code-only", **self.inputs)["package"])

    def test_missing_modality_or_same_build_attestation_refuses_joined_credit(self):
        for role in ("video", "package", "binding"):
            with self.subTest(role=role):
                report = evaluate("joined", **{**self.inputs, role: None})
                self.assert_blocked(report)
                self.assertEqual(report["outcomes"][role]["status"], "AUSENTE")

    def test_shifted_pts_on_identical_pixels_refuses_at_first_unsupported_occurrence(self):
        row = deepcopy(self.annotations)
        first, repeat = row["occurrences"][:2]
        for key in ("png_sha256", "rgb_sha256"):
            self.assertEqual(first[key], repeat[key])
        row["occurrences"][1]["pts_ticks"] += 1
        self.video_with(row)
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "pts_mismatch", "occurrence": 1})
        self.assertIsNone(report["video"])
        self.assertIsNotNone(report["package"])

    def shift_w1_and_segmentation(self):
        index, tick = 1, PTS[1] + 1
        root = self.video_with(self.annotations)
        recording = root / "recording"
        documents = {name: load(recording / name) for name in
                     ("clock.json", "frames.json", "frames.manifest.json", "video_source.json", "keyframes.json")}
        documents["clock.json"]["occurrences"][index]["pts"] = tick
        documents["clock.json"]["irregular_pts"] = True
        documents["video_source.json"]["vfr"] = True
        documents["frames.json"][index]["provenance"]["pts_ms"] = tick
        documents["frames.manifest.json"]["frames"][index]["t_us"] = tick * 1000
        keyframes = documents["keyframes.json"]
        for witness in keyframes["evidence"] + [r["provenance"] for r in keyframes["keyframes"]]:
            if witness["frame_index"] == index:
                witness["pts_ms"] = tick
        refs = load(recording / "refs.json")
        for name, document in documents.items():
            if name == "keyframes.json":
                document["derived_from"] = [refs["frames.json"].removeprefix("af://sha256/")]
            refs[name] = "af://sha256/" + write_json(recording / name, document)
        write_json(recording / "refs.json", refs)
        self.inputs.update(run_segment(root))
        notes = load(root / "annotations.json")
        notes["recording_sha256"] = self.inputs["recording_sha256"]
        notes["occurrences"][index]["pts_ticks"] = tick
        self.inputs["annotations_sha256"] = write_json(root / "annotations.json", notes)
        frame = load(root / "segmentation.json")["frames"][index]["source"]
        self.assertEqual(frame["pts_ticks"], tick)
        self.assertEqual(frame["duplicate_of"], 0)
        self.assertEqual(frame["png_sha256"], self.annotations["occurrences"][0]["png_sha256"])
        return root

    def test_w1_and_segment_agree_on_shifted_repeat_but_sealed_clip_refuses(self):
        self.shift_w1_and_segmentation()
        destination = self.case / "shifted-result"
        pin = publish_pilot(destination, "joined", **self.inputs)
        report = reopen_pilot(destination, pin, "joined", **self.inputs)
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "pts_mismatch", "occurrence": 1})
        self.assertEqual(report["package"], evaluate("code-only", **self.inputs)["package"])

    def test_resealed_clip_receipt_with_matching_w1_and_segment_still_refuses(self):
        root = self.shift_w1_and_segmentation()
        clip_receipt = root / "clip_receipt.json"
        clip = load(clip_receipt)
        clip["occurrences"][1]["pts"] = PTS[1] + 1
        for name in clip["artifacts"]:
            clip["artifacts"][name] = sha((root / "recording" / name).read_bytes())
        self.inputs["clip_receipt_sha256"] = write_json(clip_receipt, clip)
        preflight = root / OBS_PREFLIGHT
        proof = load(preflight)
        proof["clip_receipt_sha256"] = self.inputs["clip_receipt_sha256"]
        self.inputs["obs_preflight_sha256"] = write_json(preflight, proof)
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "clip_readback"})
        self.assertIsNotNone(report["package"])

    def test_resealed_segmentation_with_authentic_witnesses_still_refuses(self):
        root = self.video_with(self.annotations)
        segmentation = root / "segmentation.json"
        row = load(segmentation)
        row["frames"][1]["screen"]["screen_id"] = "fixture-invented"
        self.inputs["video"] = ReceiptPin(root, write_json(segmentation, row))
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "segment_readback"})
        self.assertIsNotNone(report["package"])

    def test_dropped_repeated_occurrence_refuses(self):
        row = deepcopy(self.annotations)
        del row["occurrences"][1]
        self.video_with(row)
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "occurrence_order", "occurrence": 1})

    def test_double_handler_keeps_static_facts_and_blocks_only_correspondence(self):
        alternate, _ = self.package_with(alternate=True)
        self.bind_package()
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["binding"]["status"], "OK")
        self.assertEqual(report["package"]["static_facts"], alternate["static_facts"])
        self.assertEqual(report["residuals"], [{"before": 1, "after": 2, "reason": "ambiguous_handler"}])

    def test_call_in_unreferenced_member_keeps_both_findings_without_a_link(self):
        alternate, _ = self.package_with(call_in_unused=True)
        self.bind_package()
        destination = self.case / "result"
        pin = publish_pilot(destination, "joined", **self.inputs)
        report = reopen_pilot(destination, pin, "joined", **self.inputs)
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"], {role: {"status": "OK"}
                                              for role in ("video", "package", "binding")})
        video_only = evaluate("video-only", **self.inputs)
        self.assertEqual(report["video"], video_only["video"])
        self.assertEqual(report["rebuild_spec"], video_only["rebuild_spec"])
        self.assertEqual({key: report["package"][key] for key in alternate}, alternate)
        call, = [fact for fact in report["package"]["facts"] if fact["kind"] == "ipc_call"]
        self.assertEqual(call["source"]["member_id"], "unused.js")
        self.assertEqual(report["residuals"], [
            {"before": 1, "after": 2, "reason": "unsupported_call_member"},
        ])

    def test_identical_clip_at_unapproved_path_refuses_only_video(self):
        root = self.case / "relocated-video"
        shutil.copytree(self.video_root, root)
        self.assertEqual((root / "clip.mkv").read_bytes(), (self.video_root / "clip.mkv").read_bytes())
        approval = root / "approval.json"
        self.assertEqual(load(approval)["path"], str(self.video_root / "clip.mkv"))
        self.assertEqual(sha(approval.read_bytes()), self.inputs["fixture_admission_sha256"])
        self.inputs["video"] = ReceiptPin(root, self.inputs["video"].sha256)
        destination = self.case / "result"
        pin = publish_pilot(destination, "joined", **self.inputs)
        report = reopen_pilot(destination, pin, "joined", **self.inputs)
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"], {"status": "REFUSED", "reason": "fixture_admission"})
        self.assertIsNone(report["video"])
        self.assertIsNone(report["rebuild_spec"])
        self.assertEqual(report["package"], evaluate("code-only", **self.inputs)["package"])

    def test_unpinned_fixture_admission_refuses_only_video(self):
        package = evaluate("code-only", **self.inputs)["package"]
        for pin, reason in ((None, "video_pins_required"), ("f" * 64, "pin_mismatch")):
            with self.subTest(pin=pin):
                report = evaluate("joined", **{**self.inputs, "fixture_admission_sha256": pin})
                self.assert_blocked(report)
                self.assertEqual(report["outcomes"]["video"], {"status": "REFUSED", "reason": reason})
                self.assertIsNone(report["video"])
                self.assertEqual(report["package"], package)

    def test_group_or_other_writable_original_approval_refuses_only_video(self):
        root = self.video_with(self.annotations)
        approval = root / "approval.json"
        intact = self.joined()
        self.assertEqual(intact["status"], "OK")
        for mode in (0o620, 0o602):
            with self.subTest(mode=oct(mode)):
                approval.chmod(mode)
                self.assertEqual(sha(approval.read_bytes()), self.inputs["fixture_admission_sha256"])
                report = self.joined()
                self.assert_blocked(report)
                self.assertEqual(report["outcomes"]["video"],
                                 {"status": "REFUSED", "reason": "fixture_admission"})
                self.assertEqual(report["outcomes"]["package"], {"status": "OK"})
                self.assertEqual(report["package"], intact["package"])

    def test_unpinned_obs_preflight_refuses_only_video(self):
        package = evaluate("code-only", **self.inputs)["package"]
        for pin, reason in ((None, "video_pins_required"), ("f" * 64, "pin_mismatch")):
            with self.subTest(pin=pin):
                report = evaluate("joined", **{**self.inputs, "obs_preflight_sha256": pin})
                self.assert_blocked(report)
                self.assertEqual(report["outcomes"]["video"], {"status": "REFUSED", "reason": reason})
                self.assertIsNone(report["video"])
                self.assertEqual(report["package"], package)

    def test_resealed_preflight_witness_refuses_only_video(self):
        root = self.video_with(self.annotations)
        preflight = root / OBS_PREFLIGHT
        witness = load(preflight)
        witness["confinement"]["host_procfs_hidden"] = False
        self.inputs["obs_preflight_sha256"] = write_json(preflight, witness)
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"], {"status": "REFUSED", "reason": "clip_readback"})
        self.assertEqual(report["package"], evaluate("code-only", **self.inputs)["package"])

    def test_advanced_privacy_epoch_refuses_previous_video(self):
        root = self.video_with(self.annotations)
        self.assertEqual(self.joined()["status"], "OK")
        write_json(root / PRIVACY_STATE, {"privacy_epoch": PRIVACY_EPOCH + 1})
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"], {"status": "REFUSED", "reason": "clip_readback"})
        self.assertEqual(report["package"], evaluate("code-only", **self.inputs)["package"])

    def test_leaked_credential_marker_refuses_without_echoing(self):
        marker = "fixture-" + "access_token" + "-marker"
        self.package_with({**self.package_row, "reader": marker})
        destination = self.case / "refused-result"
        pin = publish_pilot(destination, "joined", **self.inputs)
        report = reopen_pilot(destination, pin, "joined", **self.inputs)
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["package"], {"status": "REFUSED", "reason": "credential_marker"})
        for name in ("receipt.json", "pilot.json"):
            raw = (destination / name).read_bytes()
            self.assertNotIn(marker.encode(), raw)
            self.assertNotIn(str(self.case).encode(), raw)

    def test_escaped_marker_is_refused_after_json_decode(self):
        root = self.video_with({**self.annotations, "session": "fixture-access_token-marker"})
        path = root / "annotations.json"
        raw = path.read_bytes().replace(b"access_token", rb"access\u005ftoken")
        path.write_bytes(raw)
        self.inputs["annotations_sha256"] = sha(raw)
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"]["reason"], "credential_marker")

    def test_label_agreement_without_placement_keeps_only_unimodal_evidence(self):
        row = deepcopy(self.annotations)
        for item in row["occurrences"][2:]:
            box = [9, 12, 63, 24]
            region = panel("SETTINGS", BOX).crop((9, 12, 72, 36))
            item["visible"] = {"label": "SETTINGS", "bbox": box, "rgb_sha256": sha(region.tobytes())}
        self.video_with(row)
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"]["status"], "OK")
        self.assertEqual(report["rebuild_spec"]["transitions"][0]["to"]["bbox"], box)
        self.assertEqual(report["residuals"], [{"before": 1, "after": 2, "reason": "unmatched_renderer"}])

    def test_same_label_moved_panel_requires_both_placements(self):
        annotations, video = create_video(self.case / "moved-video", move=True)
        self.inputs.update(video)
        self.package_with(move=True)
        moved_binding = {**self.binding_row, **{field: annotations[field]
                         for field in ("source_sha256", "recording_sha256")}}
        self.binding_row = moved_binding
        self.bind_package()
        video_only = evaluate("video-only", **self.inputs)
        transition, = video_only["rebuild_spec"]["transitions"]
        self.assertEqual(transition, {
            "before": 1, "after": 2, "from": {"label": "HOME", "bbox": BOX},
            "to": {"label": "HOME", "bbox": MOVED}, "trigger": "unknown",
        })
        positive = self.joined()
        self.assertEqual(positive["status"], "OK")
        self.assertEqual(positive["rebuild_spec"], video_only["rebuild_spec"])
        self.assertEqual(len(positive["links"]), 1)
        self.assertEqual(positive["links"][0]["trigger"], "unknown")

        _, wrong = create_package(self.case / "wrong-placement", move=True, target_box=BOX)
        self.inputs.update(wrong)
        self.bind_package()
        rejected = self.joined()
        self.assert_blocked(rejected)
        self.assertEqual(rejected["rebuild_spec"], video_only["rebuild_spec"])
        self.assertEqual(rejected["residuals"], [
            {"before": 1, "after": 2, "reason": "unmatched_renderer"},
        ])

    def test_invented_trigger_refuses_the_video_leg(self):
        self.video_with({**self.annotations, "trigger": "fixture-click"})
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"], {"status": "REFUSED", "reason": "unsupported_trigger"})
        self.assertIsNone(report["rebuild_spec"])

    def test_unresolved_and_refused_legs_never_join(self):
        receipt, _ = self.package_with(unresolved=True)
        self.bind_package()
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["residuals"][0]["reason"], "unresolved_ipc")
        self.assertEqual(report["package"]["unresolved"], receipt["unresolved"])

    def test_each_refused_parent_withholds_only_its_own_findings(self):
        positive = self.joined()
        for role, retained in (("video", "package"), ("package", "video")):
            with self.subTest(role=role):
                refused = ReceiptPin(self.inputs[role].root, "f" * 64)
                report = evaluate("joined", **{**self.inputs, role: refused})
                self.assert_blocked(report)
                self.assertEqual(report["outcomes"][role]["status"], "REFUSED")
                self.assertEqual(report[retained], positive[retained])
                missing = evaluate("joined", **{**self.inputs, role: None})
                self.assert_blocked(missing)
                self.assertEqual(missing[retained], positive[retained])

    def test_privacy_hold_closes_prefix_without_filling_gap(self):
        self.video_with({**self.annotations, "holds": [{"before": 1, "after": 2}]})
        report = self.joined()
        self.assert_blocked(report)
        rebuild = report["rebuild_spec"]
        self.assertEqual(rebuild["verified_prefix_through"], 1)
        self.assertEqual(rebuild["discontinuities"], [{"before": 1, "after": 2, "reason": "privacy_hold"}])
        self.assertEqual(rebuild["transitions"], [])
        self.assertEqual([item["ordinal"] for item in report["video"]["timeline"]], list(range(4)))

    def test_mask_preserves_unknown_region_and_blocks_intervening_transition(self):
        root = self.video_with(self.annotations)
        mask = [10, 14, 10, 10]
        self.inputs.update(run_segment(root, masks=[mask]))
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["video"]["unavailable_regions"], [
            {"bbox": mask, "reason": "privacy_mask"},
        ])
        self.assertIsNone(report["video"]["timeline"][2]["visible"])
        self.assertIn("privacy_mask", report["video"]["timeline"][2]["degraded_reasons"])
        self.assertIsNone(report["rebuild_spec"]["verified_prefix_through"])
        self.assertEqual(report["rebuild_spec"]["transitions"], [])

    def test_package_span_without_matching_source_refuses(self):
        row = deepcopy(self.package_row)
        row["static_facts"][-1]["source"]["range"]["offset"] += 1
        self.package_with(row)
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["package"]["reason"], "receipt_readback_mismatch")

    def test_package_symlink_is_not_reopened(self):
        _, root = self.package_with(self.package_row)
        (root / "app.asar").unlink()
        (root / "app.asar").symlink_to(self.pkg_root / "app.asar")
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["package"]["reason"], "input_unavailable")

    def test_recording_pin_cannot_be_replaced_by_ui_receipt(self):
        self.video_with({**self.annotations, "recording_sha256": "f" * 64})
        report = self.joined()
        self.assert_blocked(report)
        self.assertEqual(report["outcomes"]["video"]["reason"], "foreign_recording")

    def test_preexisting_pilot_requires_original_evidence_on_readback(self):
        destination = self.case / "result"
        pin = publish_pilot(destination, "joined", **self.inputs)
        self.binding_with({**self.binding_row, "generation": 8})
        with self.assertRaisesRegex(Refusal, "^receipt_replay_mismatch$"):
            reopen_pilot(destination, pin, "joined", **self.inputs)

    def test_resealed_fabricated_report_and_receipt_refuse(self):
        destination = self.case / "result"
        publish_pilot(destination, "joined", **self.inputs)
        report_path, receipt_path = destination / "pilot.json", destination / "receipt.json"
        report = json.loads(report_path.read_bytes())
        report["links"][0]["trigger"] = "fixture-click"
        raw = json_bytes(report)
        report_path.write_bytes(raw)
        receipt = json.loads(receipt_path.read_bytes())
        receipt["receipts"][0]["sha256"] = sha(raw)
        forged = json_bytes(receipt)
        receipt_path.write_bytes(forged)
        with self.assertRaisesRegex(Refusal, "^receipt_replay_mismatch$"):
            reopen_pilot(destination, sha(forged), "joined", **self.inputs)

    def test_changed_payload_without_receipt_change_refuses(self):
        destination = self.case / "result"
        pin = publish_pilot(destination, "joined", **self.inputs)
        (destination / "pilot.json").write_bytes(b"{}")
        with self.assertRaisesRegex(Refusal, "^pin_mismatch$"):
            reopen_pilot(destination, pin, "joined", **self.inputs)

    def test_live_route_is_parked_before_opening_inputs(self):
        destination = self.case / "live-result"
        absent = ReceiptPin(self.case / "never-opened", "f" * 64)
        inputs = {"video": absent, "package": absent, "binding": absent}
        pin = publish_pilot(destination, "live", **inputs)
        report = reopen_pilot(destination, pin, "live", **inputs)
        self.assertEqual((report["status"], report["rc"], report["links"]),
                         ("LIVE_EXECUTION_PARKED", 3, []))
        self.assertEqual(report["outcomes"], {"live": {"status": "AUSENTE",
                                                       "reason": "live_admission_absent"}})
        self.assertEqual(json.loads((destination / "receipt.json").read_bytes())["parents"], {})


if __name__ == "__main__":
    unittest.main()
