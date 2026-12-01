# SPDX-License-Identifier: AGPL-3.0-only
"""Rehearse the private clip handoff under the source fixture scope."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from source import obs
from source.records import canonical


FIXTURE_PINS = Path(__file__).with_name("obs_dependency_pins.json")
WINDOW = {"start_pts": 0, "end_pts": 1000, "time_base": {"numerator": 1, "denominator": 1000}}
MASK = [{"x": 0, "y": 0, "width": 16, "height": 16}]
EPOCH = 7


class ObsFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(dir=Path(obs.__file__).parent)
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.clip = cls.root / "fixture.mp4"
        cls.extent = (64, 48)
        frames = b"".join(
            b"".join(bytes(3) if x < 16 and y < 16 else bytes(color)
                     for y in range(cls.extent[1]) for x in range(cls.extent[0]))
            for color in [(229, 0, 0), (0, 237, 0), (0, 237, 0), (0, 0, 211)])
        subprocess.run(
            ["/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-video_size", "64x48", "-framerate", "5", "-i", "pipe:0", "-vf",
             "setpts=if(lt(N\\,2)\\,N\\,N+1)", "-fps_mode", "passthrough", "-an", "-c:v",
             "libx264", "-qp", "0", "-pix_fmt", "yuv444p", "-video_track_timescale", "1000",
             "-threads", "1", str(cls.clip)], input=frames, check=True, capture_output=True)
        cls.pin = sha256(cls.clip.read_bytes()).hexdigest()

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(temp.cleanup)
        self.sink = Path(temp.name)
        self.bundle = self.sink / "bundle"
        self.request = self.sink / "approval.json"
        self.privacy_state = self.sink / "privacy-state.json"
        self.request.touch(mode=0o600)
        self.privacy_state.touch(mode=0o600)
        self.set_epoch(EPOCH)
        self.approve(self.clip)

    def set_epoch(self, value):
        self.privacy_state.write_bytes(canonical({"privacy_epoch": value}))

    def approve(self, clip, **changes):
        record = {"scope": "owned_synthetic_fixture", "path": str(clip),
                  "sha256": self.pin, "privacy_cleared": True,
                  "window": WINDOW, "mask": MASK, "privacy_epoch": EPOCH,
                  "unavailable": ["redacted_regions", "omitted_hold_intervals"]}
        record.update(changes)
        self.request.write_bytes(canonical(record))

    def invoke(self, code, status, *, clip=None, bundle=None, verify=False, pins=FIXTURE_PINS,
               env=None, request=None, live=False, period=None):
        args = [sys.executable, "-B", "-m", "source.obs", str(clip or self.clip),
                "--out", str(bundle or self.bundle), "--fixture-admission", str(request or self.request),
                "--privacy-state", str(self.privacy_state)]
        if pins is not None:
            args.extend(("--dependency-pins", str(pins)))
        if verify:
            args.append("--verify")
        if live:
            args.append("--live")
        if period is not None:
            args.extend(("--sample", str(period)))
        process = subprocess.run(args, capture_output=True, check=False, env=env, cwd=obs.COMPONENT)
        self.assertEqual(process.stderr, b"")
        self.assertEqual((process.returncode, json.loads(process.stdout)),
                         (code, {"status": status, "origin": "private", "promotion": False}))
        self.assertFalse(list(self.sink.glob(".obs-*")))

    def receipt(self, bundle=None):
        return json.loads(((bundle or self.bundle) / obs.RECEIPT).read_bytes())

    def fixture_args(self, clip=None, verify=False):
        return (str(clip or self.clip), str(self.bundle), str(self.request),
                200, verify, FIXTURE_PINS, self.privacy_state)

    def edit_retained(self, name, edit, *, bundle=None):
        bundle = bundle or self.bundle
        receipt = self.receipt(bundle)
        path = bundle / "recording" / name
        document = json.loads(path.read_bytes())
        edit(document)
        data = canonical(document)
        path.write_bytes(data)
        refs_path = path.with_name("refs.json")
        refs = json.loads(refs_path.read_bytes())
        receipt["artifacts"][name] = sha256(data).hexdigest()
        refs[name] = "af://sha256/" + receipt["artifacts"][name]
        data = canonical(refs)
        refs_path.write_bytes(data)
        receipt["artifacts"]["refs.json"] = sha256(data).hexdigest()
        (bundle / obs.RECEIPT).write_bytes(canonical(receipt))

    def bind_preflight(self, bundle):
        path = bundle / obs.PREFLIGHT_RECEIPT
        proof = json.loads(path.read_bytes())
        proof["clip_receipt_sha256"] = sha256((bundle / obs.RECEIPT).read_bytes()).hexdigest()
        path.write_bytes(canonical(proof))

    def decode_fixture_rgb(self):
        return subprocess.check_output(
            ["/usr/bin/ffmpeg", "-v", "error", "-i", str(self.clip), "-map", "0:0",
             "-fps_mode", "passthrough", "-c:v", "rawvideo", "-threads", "1",
             "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])

    def test_finalized_clip_and_independent_repeat(self):
        self.invoke(0, "OK", env={**obs.SANDBOX_ENV, "DISPLAY": "synthetic-display",
                                "WAYLAND_DISPLAY": "synthetic-wayland",
                                "DBUS_SESSION_BUS_ADDRESS": "synthetic-bus",
                                "XAUTHORITY": "synthetic-authority",
                                "XDG_RUNTIME_DIR": "synthetic-runtime",
                                "SSH_AUTH_SOCK": "synthetic-agent"})
        repeat = self.sink / "independent"
        self.invoke(0, "OK", bundle=repeat)
        self.invoke(0, "OK", verify=True)
        receipt = self.receipt()
        self.assertEqual((receipt["source_sha256"], receipt["source_bytes"]),
                         (self.pin, self.clip.stat().st_size))
        stream = receipt["stream"]
        self.assertEqual((stream["stream_index"], stream["codec"], stream["width"], stream["height"]),
                         (0, "h264", *self.extent))
        self.assertEqual(stream["time_base"], {"numerator": 1, "denominator": 1000})
        self.assertEqual(stream["packet_clock"], "packet_pts")
        self.assertIn("mp4", stream["container"].split(","))
        self.assertEqual(stream["decoder"], subprocess.check_output(
            ["/usr/bin/ffmpeg", "-version"]).decode().splitlines()[0])
        dependencies = {"ffmpeg": Path("/usr/bin/ffmpeg"), "ffprobe": Path("/usr/bin/ffprobe"),
                        "contracts": obs.COMPONENT / "contracts/PINS.json",
                        "vision_schema": obs.VISION / "schemas/vqa.frame.v1.schema.json",
                        "vision_frame": obs.VISION / "frame.py"}
        self.assertEqual(receipt["dependencies"],
                         {name: sha256(path.read_bytes()).hexdigest()
                          for name, path in dependencies.items()})
        self.assertEqual(receipt["unavailable"], ["omitted_hold_intervals", "redacted_regions"])
        proof = json.loads((self.bundle / obs.PREFLIGHT_RECEIPT).read_bytes())
        self.assertEqual((proof["profile"], proof["promotion"]), ("offline_fixture", False))
        self.assertEqual(proof["policy"], {"scope": "owned_synthetic_fixture", "sha256": self.pin,
                                          "window": WINDOW, "mask": MASK, "privacy_epoch": EPOCH,
                                          "unavailable": receipt["unavailable"]})
        self.assertEqual(proof["clip_receipt_sha256"],
                         sha256((self.bundle / obs.RECEIPT).read_bytes()).hexdigest())
        self.assertEqual(proof["confinement"], {
            "private_mounts": True, "private_pid": True, "private_network": True,
            "host_sentinel_hidden": True, "host_procfs_hidden": True,
            "environment_allowlisted": True, "scratch_bytes": obs.SCRATCH_BYTES})

        rgb = self.decode_fixture_rgb()
        stride = self.extent[0] * self.extent[1] * 3
        self.assertEqual(len(rgb), 4 * stride)
        rows = receipt["occurrences"]
        self.assertEqual([(row["frame_index"], row["pts"]) for row in rows],
                         [(0, 0), (1, 200), (2, 600), (3, 800)])
        self.assertEqual(rows[1]["png_sha256"], rows[2]["png_sha256"])
        self.assertNotEqual(rows[0]["rgb_sha256"], rows[1]["rgb_sha256"])
        for index, row in enumerate(rows):
            raw = rgb[index * stride:(index + 1) * stride]
            png = (self.bundle / "recording/artifacts" / (row["png_sha256"] + ".png")).read_bytes()
            self.assertEqual(sha256(png).hexdigest(), row["png_sha256"])
            with Image.open(BytesIO(png)) as image:
                self.assertEqual((image.size, image.tobytes()), (self.extent, raw))
                self.assertIsNone(image.crop((0, 0, 16, 16)).getbbox())
            self.assertEqual(sha256(raw).hexdigest(), row["rgb_sha256"])

        recording = self.bundle / "recording"
        artifact_hashes = {str(path.relative_to(recording)): sha256(path.read_bytes()).hexdigest()
                           for path in recording.rglob("*") if path.is_file()}
        self.assertEqual(receipt["artifacts"], artifact_hashes)

        def inventory(bundle):
            return {path.relative_to(bundle): stat.S_IFMT(path.lstat().st_mode)
                    for path in bundle.rglob("*")}

        expected = inventory(self.bundle)
        self.assertEqual(inventory(repeat), expected)
        for path, kind in expected.items():
            self.assertIn(kind, (stat.S_IFDIR, stat.S_IFREG), path)
            if kind == stat.S_IFREG:
                self.assertEqual((repeat / path).read_bytes(), (self.bundle / path).read_bytes(),
                                 str(path))

    def test_receiver_rejects_valid_bundle_for_another_designation(self):
        # Freeze the two receiver designations before either producer starts.
        # Both windows admit every occurrence. Only the first window ends at 1000.
        base_policy = {
            "scope": "owned_synthetic_fixture", "sha256": self.pin, "window": WINDOW,
            "mask": MASK, "privacy_epoch": EPOCH,
            "unavailable": ["omitted_hold_intervals", "redacted_regions"],
        }
        policies = (base_policy, {**base_policy, "window": {**WINDOW, "end_pts": 900}})
        bundles = (self.bundle, self.sink / "alternate")
        pins_data = FIXTURE_PINS.read_bytes()
        pins = json.loads(pins_data)
        receiver_pins = self.sink / "receiver-pins.json"
        frozen = {receiver_pins: pins_data}
        for index, policy in enumerate(policies):
            approval = canonical({**policy, "path": str(self.clip), "privacy_cleared": True})
            for role in ("producer", "receiver"):
                frozen[self.sink / f"{role}-{index}.json"] = approval
        for path, data in frozen.items():
            path.touch(mode=0o600)
            path.write_bytes(data)
            path.chmod(0o400)
        self.privacy_state.chmod(0o400)

        probe = json.loads(subprocess.check_output(
            ["/usr/bin/ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
             "-show_entries", "frame=pts", "-of", "json", str(self.clip)]))
        pts = [frame["pts"] for frame in probe["frames"]]
        self.assertEqual(pts, [0, 200, 600, 800])
        rgb = self.decode_fixture_rgb()
        stride = self.extent[0] * self.extent[1] * 3
        self.assertEqual(len(rgb), len(pts) * stride)
        expected_pixels = [rgb[i:i + stride] for i in range(0, len(rgb), stride)]
        self.assertEqual(expected_pixels[1], expected_pixels[2])

        def snapshot(bundle):
            entries = {}
            for path in (bundle, *sorted(bundle.rglob("*"))):
                info = path.lstat()
                kind = stat.S_IFMT(info.st_mode)
                self.assertIn(kind, (stat.S_IFDIR, stat.S_IFREG), path)
                data = path.read_bytes() if kind == stat.S_IFREG else None
                entries[path.relative_to(bundle)] = (
                    info.st_mode, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, data)
            return entries

        retained = []
        for index, (bundle, policy) in enumerate(zip(bundles, policies, strict=True)):
            self.invoke(0, "OK", bundle=bundle, request=self.sink / f"producer-{index}.json")
            retained.append(snapshot(bundle))
            readback = (bundle / obs.RECEIPT).read_bytes()
            proof = json.loads((bundle / obs.PREFLIGHT_RECEIPT).read_bytes())
            self.assertEqual((proof["profile"], proof["promotion"], proof["policy"]),
                             ("offline_fixture", False, policy))
            self.assertEqual(proof["clip_receipt_sha256"], sha256(readback).hexdigest())
            receipt = json.loads(readback)
            self.assertEqual((receipt["profile"], receipt["promotion"], receipt["source_sha256"]),
                             ("offline_fixture", False, policy["sha256"]))
            dependency_names = ("contracts", "vision_schema", "vision_frame", "ffmpeg", "ffprobe")
            self.assertEqual(receipt["dependencies"], {name: pins[name] for name in dependency_names})
            window = policy["window"]
            recording = bundle / "recording"
            clock = json.loads((recording / "clock.json").read_bytes())
            self.assertEqual(receipt["stream"]["time_base"], window["time_base"])
            self.assertEqual(clock["time_base"], window["time_base"])
            self.assertTrue(all(window["start_pts"] <= value < window["end_pts"] for value in pts))
            for rows in (receipt["occurrences"], clock["occurrences"]):
                self.assertEqual([(row["frame_index"], row["pts"]) for row in rows], list(enumerate(pts)))
            for row, tick, pixels in zip(receipt["occurrences"], clock["occurrences"],
                                         expected_pixels, strict=True):
                pin = row["png_sha256"]
                self.assertEqual(tick["artifact_ref"], "af://sha256/" + pin)
                self.assertEqual(row["rgb_sha256"], sha256(pixels).hexdigest())
                self.assertEqual(tick["rgb_sha256"], row["rgb_sha256"])
                png = (recording / "artifacts" / f"{pin}.png").read_bytes()
                self.assertEqual(sha256(png).hexdigest(), pin)
                with Image.open(BytesIO(png), formats=["PNG"]) as image:
                    self.assertEqual((image.mode, image.size, image.tobytes()), ("RGB", self.extent, pixels))
                    for region in policy["mask"]:
                        x, y = region["x"], region["y"]
                        self.assertIsNone(image.crop((x, y, x + region["width"], y + region["height"])).getbbox())

        # The entire retained payload is equal between arms except for the approval envelope.
        envelope = Path(obs.PREFLIGHT_RECEIPT)
        self.assertNotEqual(retained[0][envelope][-1], retained[1][envelope][-1])
        payloads = [{path: entry[-1] for path, entry in tree.items() if path != envelope}
                    for tree in retained]
        self.assertEqual(payloads[0], payloads[1])
        for index, bundle in enumerate(bundles):
            self.invoke(0, "OK", bundle=bundle, verify=True, pins=receiver_pins,
                        request=self.sink / f"receiver-{index}.json")
        receiver_a = self.sink / "receiver-0.json"
        self.invoke(14, "CLIP_WITNESS_MISMATCH", bundle=bundles[1], verify=True,
                    pins=receiver_pins, request=receiver_a)
        parked = self.sink / "live"
        self.invoke(3, "LIVE_EXECUTION_PARKED", bundle=parked, pins=receiver_pins,
                    request=receiver_a, live=True)
        self.assertFalse(parked.exists())
        self.assertEqual([snapshot(bundle) for bundle in bundles], retained)
        self.assertEqual({path: path.read_bytes() for path in frozen}, frozen)
        self.assertEqual(json.loads(self.privacy_state.read_bytes()), {"privacy_epoch": EPOCH})
        self.assertEqual(sha256(self.clip.read_bytes()).hexdigest(), base_policy["sha256"])

        # Probe the worker boundary as well as the ordinary CLI. A wrong designation
        # is resolved before the media replay can run.
        policy = obs._approval(self.clip, receiver_a)
        read_json = obs._fixture_json
        with (patch.object(obs, "_check_confinement"),
              patch.object(obs, "_fixture_json", side_effect=lambda path: read_json(bundles[1] / path.name)),
              patch("source.obs_worker._worker", return_value=13) as worker):
            rc = obs._isolated_worker(json.dumps(policy), "200", json.dumps(pins),
                                      "", str(os.getpid()), "{}", "verify")
        self.assertEqual(rc, 14)
        worker.assert_not_called()

    def test_namespace_witness_hides_outer_process(self):
        pid = os.getpid()
        self.assertTrue(Path(f"/proc/{pid}/status").is_file())
        probe = """
import os
from pathlib import Path
import sys

from source.proc import require_namespace

require_namespace()
for root in (Path("/proc"), Path(os.environ["AF_PROC_PIDNS_PROC"])):
    try:
        (root / sys.argv[1] / "status").stat()
    except FileNotFoundError:
        continue
    sys.exit("outside process is visible through the worker's procfs")
"""
        command = obs._sandbox() + obs._nested_command("/usr/bin/python3", "-BS", "-c", probe, str(pid))
        process = subprocess.run(command, capture_output=True, check=False)
        self.assertEqual(process.returncode, 0, process.stderr.decode())

    def test_launcher_refuses_unproved_confinement_before_decode(self):
        # The unsuitable digest would fail later in the accepted media worker.
        self.approve(self.clip, sha256=sha256(b"different bytes").hexdigest())
        sandbox = obs._sandbox()
        run = subprocess.run

        def run_changed(argv, *, control, **kwargs):
            start = argv.index("--")
            if control == "mount":
                sentinel = argv[-4]
                self.assertTrue(Path(sentinel).is_file())
                before_remount = argv.index("--remount-ro")
                argv[before_remount:before_remount] = ["--ro-bind", sentinel, sentinel]
            elif control == "scratch":
                argv[argv.index("--size") + 1] = str(obs.SCRATCH_BYTES * 2)
            elif control == "credential":
                argv[start:start] = ["--setenv", "XAUTHORITY", "synthetic-authority"]
            elif control == "net":
                argv.remove("--unshare-net")
            return run(argv, **kwargs)

        for control in ("mount", "scratch", "credential", "net"):
            with self.subTest(control=control), patch.object(
                    obs.subprocess, "run", side_effect=lambda *a, **kw: run_changed(*a, control=control, **kw)):
                self.assertEqual(obs._run_fixture(*self.fixture_args()), 16)
                self.assertFalse(self.bundle.exists())
        with patch.object(obs, "_sandbox", return_value=[arg for arg in sandbox if arg != "--unshare-pid"]):
            self.assertEqual(obs._run_fixture(*self.fixture_args()), 16)
            self.assertFalse(self.bundle.exists())

    def test_scratch_limit_is_enforced_by_the_mount(self):
        probe = """
import errno
import os
import sys

limit = int(sys.argv[1])
with open("/scratch/first", "wb") as first, open("/scratch/second", "wb") as second:
    os.posix_fallocate(first.fileno(), 0, limit // 2)
    try:
        os.posix_fallocate(second.fileno(), 0, limit // 2 + 4096)
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            sys.exit(0)
        raise
sys.exit("aggregate scratch cap not enforced")
"""
        command = obs._sandbox() + obs._scratch_mount() + obs._nested_command(
            "/usr/bin/python3", "-BS", "-c", probe, str(obs.SCRATCH_BYTES))
        process = subprocess.run(command, capture_output=True, check=False)
        self.assertEqual(process.returncode, 0, process.stderr.decode())

    def test_sandbox_output_refuses_foreign_paths_and_unwritten_bytes(self):
        for name, byte_count in (("../foreign", 10240), (obs.RECEIPT, 512)):
            with self.subTest(name=name):
                transfer = BytesIO()
                with tarfile.open(fileobj=transfer, mode="w") as archive:
                    entry = tarfile.TarInfo(name)
                    entry.size = 1
                    archive.addfile(entry, BytesIO(b"x"))
                transfer.seek(0)
                with tempfile.TemporaryDirectory(dir=self.sink) as destination:
                    with self.assertRaisesRegex(ValueError, "invalid sandbox output"):
                        obs._unpack_bundle(transfer, Path(destination) / "bundle", byte_count)
                    self.assertFalse((Path(destination) / "foreign").exists())
                    self.assertFalse((Path(destination) / "bundle" / obs.RECEIPT).exists())

    def test_changed_approved_bytes_are_refused(self):
        clip = self.sink / "changed.mp4"
        data = self.clip.read_bytes()
        clip.write_bytes(data)
        self.approve(clip)
        clip.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        self.invoke(12, "SOURCE_DIGEST_MISMATCH", clip=clip)
        self.assertFalse(self.bundle.exists())

    def test_stale_missing_or_unusable_epoch_is_refused_before_launch(self):
        with patch.object(obs, "_run_isolated") as launch:
            self.set_epoch(EPOCH + 1)
            self.assertEqual(obs._run_fixture(*self.fixture_args()), 15)
            self.invoke(15, "PRIVACY_EPOCH_STALE")
            self.set_epoch(True)
            self.assertEqual(obs._run_fixture(*self.fixture_args()), 10)
            self.set_epoch(EPOCH)
            self.privacy_state.chmod(0o666)
            self.assertEqual(obs._run_fixture(*self.fixture_args()), 10)
            self.privacy_state.unlink()
            self.assertEqual(obs._run_fixture(*self.fixture_args()), 10)
            launch.assert_not_called()
        self.assertFalse(self.bundle.exists())

    def test_epoch_change_during_decode_is_refused_before_publication(self):
        run = obs._run_isolated

        def rotate_epoch(*args):
            code = run(*args)
            self.assertEqual(code, 0)
            self.set_epoch(EPOCH + 1)
            return code

        with patch.object(obs, "_run_isolated", side_effect=rotate_epoch):
            self.assertEqual(obs._run_fixture(*self.fixture_args()), 15)
        self.assertFalse(self.bundle.exists())

    def test_epoch_change_during_receiver_readback(self):
        def snapshot():
            # Relative path -> file type, mode, inode, nanosecond times, content digest.
            tree = {}
            for path in (self.bundle, *sorted(self.bundle.rglob("*"))):
                info = path.lstat()
                kind = stat.S_IFMT(info.st_mode)
                self.assertIn(kind, (stat.S_IFDIR, stat.S_IFREG), path)
                data = path.read_bytes() if kind == stat.S_IFREG else None
                tree[path.relative_to(self.bundle)] = (
                    kind, info.st_mode, info.st_ino, info.st_mtime_ns, info.st_ctime_ns,
                    None if data is None else sha256(data).hexdigest())
            return tree

        # The ordinary producer retains the bundle. The receiver first reopens
        # it under a stable epoch. The inventory is complete against the receipt.
        self.invoke(0, "OK")
        produced = snapshot()
        self.assertEqual({str(path): entry[-1] for path, entry in produced.items() if entry[-1]},
                         {name: sha256((self.bundle / name).read_bytes()).hexdigest()
                          for name in (obs.RECEIPT, obs.PREFLIGHT_RECEIPT)} |
                         {"recording/" + name: value
                          for name, value in self.receipt()["artifacts"].items()})
        self.assertEqual({path for path, entry in produced.items() if not entry[-1]},
                         {Path("."), Path("recording"), Path("recording/artifacts")})
        self.invoke(0, "OK", verify=True)
        before = snapshot()
        self.assertEqual(before, produced)

        run = obs._run_isolated
        process_run = subprocess.run
        exits = []

        def rotate_epoch(clip_fd, work, retained_fd, policy, sample_ms, pins):
            # The real receiver must finish a confined readback of this retained
            # bundle before the owner revokes the epoch.
            self.assertEqual(policy["privacy_epoch"], EPOCH)
            self.assertEqual(os.fstat(retained_fd).st_ino, self.bundle.stat().st_ino)
            code = run(clip_fd, work, retained_fd, policy, sample_ms, pins)
            self.assertEqual(code, 0, f"readback exited {obs.STATUS.get(code)}")
            self.set_epoch(EPOCH + 1)
            return code

        def launch(argv, **kwargs):
            result = process_run(argv, **kwargs)
            if argv[0] == "/usr/bin/bwrap":
                self.assertEqual((argv[argv.index("/retained") - 2], argv[-1]),
                                 ("--ro-bind-fd", "verify"))
                exits.append(result.returncode)
            return result

        args = [str(self.clip), "--out", str(self.bundle), "--fixture-admission", str(self.request),
                "--privacy-state", str(self.privacy_state), "--dependency-pins", str(FIXTURE_PINS),
                "--verify"]
        with (patch.object(obs, "_run_isolated", side_effect=rotate_epoch) as readback,
              patch.object(obs.subprocess, "run", side_effect=launch),
              redirect_stdout(StringIO()) as report):
            self.assertEqual(obs.main(args), 15)
        self.assertEqual(report.getvalue(), json.dumps(
            {"status": "PRIVACY_EPOCH_STALE", "origin": "private", "promotion": False}) + "\n")
        self.assertEqual((readback.call_count, exits), (1, [0]))
        self.assertEqual(snapshot(), before)
        self.assertEqual(json.loads(self.privacy_state.read_bytes()), {"privacy_epoch": EPOCH + 1})
        self.assertFalse(list(self.sink.glob(".obs-*")))

        # Control: the refusal rests on the comparison after the readback. Keep
        # the entry check and blind only that comparison. The same revoked
        # readback is then accepted.
        self.set_epoch(EPOCH)
        current, trace = obs._current_epoch, []

        def blind_final(path):
            trace.append("epoch")
            return current(path) if len(trace) == 1 else EPOCH

        def traced_launch(*args):
            trace.append("readback")
            return rotate_epoch(*args)

        with (patch.object(obs, "_current_epoch", side_effect=blind_final),
              patch.object(obs, "_run_isolated", side_effect=traced_launch)):
            self.assertEqual(obs._run_fixture(*self.fixture_args(verify=True)), 0)
        self.assertEqual(trace, ["epoch", "readback", "epoch"])
        self.assertEqual(snapshot(), before)

        # The live route stays parked and publishes nothing.
        self.invoke(3, "LIVE_EXECUTION_PARKED", verify=True, live=True)
        self.assertEqual(snapshot(), before)

    def test_window_and_mask_are_required_before_launch(self):
        with patch.object(obs, "_run_isolated") as launch:
            for change in ({"window": None}, {"window": {**WINDOW, "end_pts": 0}},
                           {"mask": None}, {"mask": []}, {"scope": "private_live"}):
                with self.subTest(change=change):
                    self.approve(self.clip, **change)
                    self.assertEqual(obs._run_fixture(*self.fixture_args()), 10)
            launch.assert_not_called()
        self.assertFalse(self.bundle.exists())

    def test_false_window_and_mask_are_refused_before_publication(self):
        for change in ({"window": {**WINDOW, "end_pts": 800}},
                       {"window": {**WINDOW, "time_base": {"numerator": 1, "denominator": 999}}},
                       {"mask": [{**MASK[0], "x": 16}]},
                       {"mask": [{**MASK[0], "x": 60}]}):
            with self.subTest(change=change):
                self.approve(self.clip, **change)
                self.invoke(17, "PRIVACY_WITNESS_MISMATCH")
                self.assertFalse(self.bundle.exists())

    def test_verify_reopens_preflight_policy_and_current_epoch(self):
        self.invoke(0, "OK")
        self.approve(self.clip, window={**WINDOW, "end_pts": 801})
        self.invoke(14, "CLIP_WITNESS_MISMATCH", verify=True)
        self.approve(self.clip)
        self.set_epoch(EPOCH + 1)
        self.invoke(15, "PRIVACY_EPOCH_STALE", verify=True)

    def test_dependency_pin_mismatch(self):
        pins = json.loads(FIXTURE_PINS.read_bytes())
        pin_file = self.sink / "foreign-pins.json"
        for name in pins:
            with self.subTest(dependency=name):
                bundle = self.sink / name
                pin_file.write_bytes(canonical({**pins, name: sha256(name.encode()).hexdigest()}))
                self.invoke(11, "DEPENDENCY_PREFLIGHT_REFUSED", bundle=bundle, pins=pin_file)
                self.assertFalse((bundle / obs.RECEIPT).exists())
                self.assertFalse(bundle.exists())
        self.invoke(11, "DEPENDENCY_PREFLIGHT_REFUSED", pins=None)
        self.assertFalse(self.bundle.exists())

    def test_truncated_even_when_digest_is_approved(self):
        clip = self.sink / "truncated.mp4"
        clip.write_bytes(self.clip.read_bytes()[:-100])
        self.approve(clip, sha256=sha256(clip.read_bytes()).hexdigest())
        self.invoke(13, "CLIP_MEDIA_REFUSED", clip=clip)
        self.assertFalse(self.bundle.exists())

    def test_foreign_digest(self):
        self.approve(self.clip, sha256=sha256(b"foreign source").hexdigest())
        self.invoke(12, "SOURCE_DIGEST_MISMATCH")
        self.assertFalse(self.bundle.exists())

    def test_period_longer_than_spacing_keeps_dense_obs_and_verifies(self):
        period = 500
        self.invoke(0, "OK", period=period)
        receipt = self.receipt()
        self.assertEqual(receipt["stream"]["sample_period_ms"], period)
        self.assertEqual([(row["frame_index"], row["pts"]) for row in receipt["occurrences"]],
                         [(0, 0), (1, 200), (2, 600), (3, 800)])
        manifest = json.loads((self.bundle / "recording/frames.manifest.json").read_bytes())
        self.assertEqual([(row["i"], row["render_index"]) for row in manifest["frames"]],
                         [(i, i) for i in range(4)])
        self.invoke(0, "OK", verify=True, period=period)

    def test_verify_reopens_legacy_dense_bundle_and_rejects_shifted_equal_pixels(self):
        period = 500
        self.invoke(0, "OK", period=period)
        legacy = self.sink / "legacy"
        shutil.copytree(self.bundle, legacy)

        def prior_manifest(manifest):
            fields = ("i", "t_us", "file", "sha256", "file_sha256")
            manifest["frames"] = [{field: row[field] for field in fields} for row in manifest["frames"]]

        def tree(bundle):
            return {p.relative_to(bundle): p.read_bytes() if p.is_file() else None
                    for p in bundle.rglob("*")}

        self.edit_retained("frames.manifest.json", prior_manifest, bundle=legacy)
        self.bind_preflight(legacy)
        before = tree(legacy)
        self.invoke(0, "OK", bundle=legacy, verify=True, period=period)
        self.assertEqual(tree(legacy), before)

        # A legacy manifest match still requires the complete regenerated receipt.
        shifted = self.sink / "legacy-shifted"
        shutil.copytree(legacy, shifted)
        receipt = self.receipt(shifted)
        self.assertEqual(receipt["occurrences"][1]["png_sha256"], receipt["occurrences"][2]["png_sha256"])
        receipt["occurrences"][2]["pts"] = 650
        (shifted / obs.RECEIPT).write_bytes(canonical(receipt))
        self.bind_preflight(shifted)
        shifted_before = tree(shifted)
        self.invoke(14, "CLIP_WITNESS_MISMATCH", bundle=shifted, verify=True, period=period)
        self.assertEqual(tree(shifted), shifted_before)

        self.edit_retained("clock.json", lambda clock: clock["occurrences"][2].update(pts=650),
                           bundle=shifted)
        self.edit_retained("frames.manifest.json", lambda manifest: manifest["frames"][2].update(t_us=650000),
                           bundle=shifted)
        self.bind_preflight(shifted)
        shifted_before = tree(shifted)
        self.invoke(14, "CLIP_WITNESS_MISMATCH", bundle=shifted, verify=True, period=period)
        self.assertEqual(tree(shifted), shifted_before)

    def test_legacy_dense_projection_requires_verification_or_exact_read_only_mount(self):
        from source import obs_worker

        retained = self.sink / "retained"
        recording = retained / "recording"
        recording.mkdir(parents=True)
        receipt = b"fixture receipt\n"
        (retained / obs.RECEIPT).write_bytes(receipt)
        read_only = b"44 1 0:1 / /retained ro,relatime - tmpfs tmpfs rw\n"
        writable = b"45 1 0:1 / /retained rw,relatime - tmpfs tmpfs ro\n"
        for name, mounts, verify, legacy in (
            ("read-only bind", read_only, False, True),
            ("explicit verify", writable, True, True),
            ("ambient directory", read_only.replace(b" /retained ", b" / "), False, False),
            ("prefix only", read_only.replace(b"/retained", b"/retained-other"), False, False),
            ("child mount", read_only.replace(b"/retained", b"/retained/recording"), False, False),
            ("writable bind", writable, False, False),
            ("stacked mounts", read_only + writable, False, False),
            ("malformed row", read_only.split(b" - ")[0], False, False),
            ("unreadable mountinfo", None, False, False),
        ):
            with self.subTest(name=name), tempfile.TemporaryDirectory(dir=self.sink) as run:
                scratch = Path(run)
                mountinfo = scratch / "mountinfo"
                if mounts is not None:
                    mountinfo.write_bytes(mounts)
                paths = {"/proc/self/mountinfo": mountinfo, "/retained": retained,
                         "/scratch": scratch, "/input/clip": self.clip}
                with (patch.object(obs_worker, "Path", side_effect=paths.__getitem__),
                      patch.object(obs_worker.os, "umask"),
                      patch.object(obs_worker, "_preflight", return_value={}),
                      patch.object(obs_worker.media, "snapshot", return_value=(self.pin, 1)),
                      patch.object(obs_worker.media, "_probe",
                                   return_value={"streams": [{"codec_type": "video"}]}),
                      patch.object(obs_worker, "source_cli", return_value=0),
                      patch.object(obs_worker, "_rebuild_legacy_dense_manifest",
                                   return_value=True) as project,
                      patch.object(obs_worker, "_receipt", return_value=receipt) as rebuild,
                      patch.object(obs_worker, "compare_resume") as compare):
                    self.assertEqual(obs_worker._worker(self.pin, 500, [], verify, {}), 0)
                regenerated = scratch / "bundle" / "recording"
                rebuild.assert_called_once_with(regenerated, self.pin, 1, {}, [], legacy_dense=legacy)
                if legacy:
                    project.assert_called_once_with(regenerated, recording)
                else:
                    project.assert_not_called()
                if verify:
                    compare.assert_called_once_with(regenerated, recording)
                else:
                    self.assertEqual((regenerated.parent / obs.RECEIPT).read_bytes(), receipt)

    def test_shifted_pts_on_equal_pixels(self):
        self.invoke(0, "OK")
        rows = self.receipt()["occurrences"]
        self.assertEqual(rows[1]["png_sha256"], rows[2]["png_sha256"])
        self.edit_retained("clock.json", lambda clock: clock["occurrences"][2].update(pts=650))
        self.edit_retained("frames.manifest.json", lambda manifest: manifest["frames"][2].update(t_us=650000))
        receipt = self.receipt()
        receipt["occurrences"][2]["pts"] = 650
        (self.bundle / obs.RECEIPT).write_bytes(canonical(receipt))
        self.invoke(14, "CLIP_WITNESS_MISMATCH", verify=True)

    def test_duplicate_ordinal(self):
        self.invoke(0, "OK")
        self.edit_retained("clock.json", lambda clock: clock["occurrences"][2].update(frame_index=1))
        self.invoke(14, "CLIP_WITNESS_MISMATCH", verify=True)

    def test_wrong_geometry(self):
        self.invoke(0, "OK")
        self.edit_retained("frames.manifest.json", lambda manifest: manifest.update(width=65))
        self.invoke(14, "CLIP_WITNESS_MISMATCH", verify=True)

    def test_changed_png_and_extra_artifact(self):
        self.invoke(0, "OK")
        png = next((self.bundle / "recording/artifacts").glob("*.png"))
        original = png.read_bytes()
        png.write_bytes(original + b"foreign")
        self.invoke(14, "CLIP_WITNESS_MISMATCH", verify=True)
        png.write_bytes(original)
        (png.parent / "extra.png").write_bytes(original)
        self.invoke(14, "CLIP_WITNESS_MISMATCH", verify=True)

    def test_unapproved_path_and_symlink(self):
        unapproved = self.sink / "unapproved.mp4"
        unapproved.write_bytes(self.clip.read_bytes())
        self.invoke(10, "PRIVATE_INPUT_REFUSED", clip=unapproved)
        self.assertFalse(self.bundle.exists())

        alias = self.sink / "alias.mp4"
        alias.symlink_to(self.clip)
        self.approve(alias)
        self.invoke(10, "PRIVATE_INPUT_REFUSED", clip=alias)
        self.assertFalse(self.bundle.exists())

    def test_audio_refused(self):
        clip = self.sink / "with-audio.mp4"
        subprocess.run(["/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-i", str(self.clip),
                        "-f", "lavfi", "-i", "anullsrc", "-t", "1", "-c:v", "copy", "-c:a",
                        "aac", str(clip)], check=True, capture_output=True)
        self.approve(clip, sha256=sha256(clip.read_bytes()).hexdigest())
        self.invoke(13, "CLIP_MEDIA_REFUSED", clip=clip)
        self.assertFalse(self.bundle.exists())

    def test_missing_scope_or_dependency(self):
        args = self.fixture_args()
        with patch.object(obs, "_require_scope", side_effect=ValueError):
            self.assertEqual(obs._run_fixture(*args), 11)
        with patch.object(obs, "find_spec", return_value=None):
            self.assertEqual(obs._run_fixture(*args), 11)
        process = subprocess.run(
            [sys.executable, "-BS", str(obs.SOURCE / "obs.py"), str(self.clip),
             "--out", str(self.bundle), "--fixture-admission", str(self.request),
             "--privacy-state", str(self.privacy_state),
             "--dependency-pins", str(FIXTURE_PINS)],
            capture_output=True, check=False, env={"PATH": "/usr/bin"})
        self.assertEqual(process.stderr, b"")
        self.assertEqual((process.returncode, json.loads(process.stdout)["status"]),
                         (11, "DEPENDENCY_PREFLIGHT_REFUSED"))
        self.assertFalse(self.bundle.exists())

    def test_live_refusal_discloses_only_status(self):
        process = subprocess.run(
            [sys.executable, "-BS", str(obs.SOURCE / "obs.py"), "--live", "/synthetic/opaque-private-marker",
             "--out", str(self.bundle), "--fixture-admission", "/nonexistent/approval.json"],
            capture_output=True, check=False)
        self.assertEqual(process.returncode, 3)
        self.assertEqual(process.stderr, b"")
        self.assertEqual(json.loads(process.stdout), {"status": "LIVE_EXECUTION_PARKED",
                                                     "origin": "private", "promotion": False})
        self.assertFalse(self.bundle.exists())
