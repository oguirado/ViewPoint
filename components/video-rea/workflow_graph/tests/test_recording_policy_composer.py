# SPDX-License-Identifier: AGPL-3.0-only
"""Verify publication from independently pinned, closed synthetic W1 cuts."""

import json
import shutil
import stat
from unittest.mock import patch

from test_private_recording import RecordingCLI
from test_timeline_annotation import BANK, canonical, digest


CLOCK_PINS = {
    "parent.tsv": "3649e378c3dd74792ca187aa57f6cc0f87c29769d33e3513e2db750a761ecf61",
    "kept.tsv": "2399514939be882716312901fcb5f4d1404eb85a7f5749da0f4a94a56042214b",
    "pixels.framehash": "11f01a4b5afa4c27146d3f17306107b49dfd1db3211d37960e5f8b70e7c9f18c",
}
CUT_PINS = (
    ("9cbb616b4ce7091d1fb71f7f9e2177c03652a31c8459caba4f470f8e3f9b3dad",
     "7b44e7ad818ce859204c626e176eae97f6c030733210b370a5ec4301a8e82384"),
    ("b78b202de0cb468017ece6773d7a20a7d8a3626277ef41b24689418c62a712cc",
     "fa74cbcad3967d479f5e29a4cdf7dd35eaba106c5a34ba89f67fdaefe818d961"),
    ("983d79344d7353715f7f58423a478bc680a2e18b399e82a25f97de148e026e42",
     "1cbf6b2ba8e080c785da9560488115bef966776f6f315961251099ef7da88dea"),
)


class RecordingPolicyComposerTests(RecordingCLI):
    def setUp(self):
        super().setUp()
        for name in CLOCK_PINS:
            shutil.copyfile(BANK / name, self.source / name)
        for i in range(len(CUT_PINS)):
            name = f"cut-{i}"
            cut = self.source / name
            cut.mkdir(mode=0o700)
            shutil.copytree(BANK / name / "w1", cut / "w1", ignore=shutil.ignore_patterns("ui-state-fixture.json"))
            (cut / "w1").chmod(0o700)
        self.designation_path = self.scratch / "owner-designation.json"
        self.designation = {
            "scope": "owner_designated_private_file", "origin": "recording",
            "visibility": "private", "promotion": False, "private_root": str(self.private),
            "session": "owner-test-ñ", "privacy_epoch": 42, "masks": [[16, 12, 8, 8]],
            "clock": CLOCK_PINS.copy(), "cuts": [
                {"id": f"cut-{i}", "first": lo, "stop": hi, "gap_before": gap,
                 "clip_sha256": clip, "refs_sha256": refs}
                for i, ((lo, hi, gap), (clip, refs)) in enumerate(zip(
                    ((0, 4, False), (4, 8, False), (8, 12, True)), CUT_PINS, strict=True))
            ],
        }
        self.designation_path.touch(mode=0o600)
        self.state.touch(mode=0o600)
        self.write(self.state, {"privacy_epoch": 42})
        self.seal_designation()
        self.output = self.private / "controls"

    def seal_designation(self):
        self.designation_pin = self.write(self.designation_path, self.designation)

    def writer(self, *, pin=None, extra=()):
        return self.cli("workflow_graph.recording_policy", self.source,
                        "--designation", self.designation_path,
                        "--designation-sha256", self.designation_pin if pin is None else pin,
                        "--current-state", self.state, "--out", self.output, *extra)

    def reject(self, diagnostic, *, code=1, **kwargs):
        self.refused(self.writer(**kwargs), diagnostic, code)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.private.iterdir()), [self.source])

    def test_publishes_independent_bytes_and_pins_and_reopens(self):
        from segment.recording_policy import RecordingPolicy

        source_before = {p.relative_to(self.source): p.read_bytes() for p in self.source.rglob("*") if p.is_file()}
        result = self.writer()
        self.assertEqual(result.returncode, 0, result.stderr)
        policy_path = self.output / "recording_policy.json"
        state_path = self.output / "privacy_state.json"
        expected_policy = canonical({"schema": "rea.workflow_graph.recording_policy/v1",
                                     **self.designation, "privacy_state": str(self.state)})
        expected_state = b'{"privacy_epoch":42}\n'
        expected_receipt = canonical({"designation_sha256": self.designation_pin,
                                      "recording_policy_sha256": digest(expected_policy),
                                      "privacy_state_sha256": digest(expected_state)})
        expected = {policy_path: expected_policy, state_path: expected_state,
                    self.output / "pins.json": expected_receipt}
        self.assertEqual(set(self.output.iterdir()), set(expected))
        for path, data in expected.items():
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(digest(path.read_bytes()), digest(data))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(result.stdout.encode(), expected_receipt)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o700)
        policy = RecordingPolicy.from_controls(policy_path, digest(expected_policy), self.state)
        self.assertEqual(policy.record, json.loads(expected_policy))
        self.assertEqual(policy.bank(self.source), self.source)
        self.assertEqual({p.relative_to(self.source): p.read_bytes() for p in self.source.rglob("*") if p.is_file()},
                         source_before)
        self.assertEqual(self.state.read_bytes(), expected_state)

        with self.assertRaisesRegex(ValueError, "privacy state path disagrees"):
            RecordingPolicy.from_controls(policy_path, digest(expected_policy), state_path)
        self.write(self.state, {"privacy_epoch": 43})
        with self.assertRaisesRegex(ValueError, "PRIVACY_EPOCH_STALE"):
            RecordingPolicy.from_controls(policy_path, digest(expected_policy), self.state)
        self.refused(self.writer(), "output controls already exist")
        self.assertEqual(state_path.read_bytes(), expected_state)

    def test_requires_independently_pinned_owner_designation(self):
        self.reject("owner designation digest mismatch", pin="0" * 64)
        del self.designation["scope"]
        self.seal_designation()
        self.reject("invalid owner designation")

    def test_refuses_a_change_to_each_clock_file(self):
        for name in CLOCK_PINS:
            with self.subTest(name=name):
                path = self.source / name
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                try:
                    self.reject(f"digest mismatch for {name}")
                finally:
                    path.write_bytes(original)

    def test_refuses_clock_pixels_even_when_repinned(self):
        path = self.source / "pixels.framehash"
        lines = path.read_bytes().splitlines(keepends=True)
        index = next(i for i, line in enumerate(lines) if not line.startswith(b"#"))
        lines[index] = lines[index].rsplit(b",", 1)[0] + b", " + b"0" * 64 + b"\n"
        data = b"".join(lines)
        path.write_bytes(data)
        self.designation["clock"][path.name] = digest(data)
        self.seal_designation()
        self.reject("retained pixel witness mismatch")

    def test_refuses_wrong_clip_and_refs_pins(self):
        cut = self.designation["cuts"][1]
        for key, diagnostic in (("clip_sha256", "recording clip digest mismatch"),
                                ("refs_sha256", "fixture recording pin mismatch")):
            with self.subTest(key=key):
                original, cut[key] = cut[key], "0" * 64
                self.seal_designation()
                self.reject(diagnostic)
                cut[key] = original

    def test_refuses_repeated_cut_and_uncovered_range(self):
        first, second, last = self.designation["cuts"]
        second["id"] = first["id"]
        self.seal_designation()
        self.reject("invalid approved recording cut")
        second["id"] = "cut-1"
        last["stop"] -= 1
        self.seal_designation()
        self.reject("approved cuts do not cover retained clock")

    def test_refuses_old_epoch_without_refreshing_owner_state(self):
        path = self.source / "parent.tsv"
        path.unlink()
        self.write(self.state, {"privacy_epoch": 43})
        self.reject("PRIVACY_EPOCH_STALE")
        self.assertEqual(self.state.read_bytes(), b'{"privacy_epoch":43}\n')

    def test_refuses_live_before_opening_evidence_or_controls(self):
        self.refused(self.cli("workflow_graph.recording_policy", "--live"), "LIVE_EXECUTION_PARKED", 3)
        self.designation["origin"] = "live"
        self.seal_designation()
        self.state.unlink()
        self.reject("LIVE_EXECUTION_PARKED", code=3)

    def test_refuses_live_w1_even_when_repinned(self):
        w1 = self.source / "cut-0" / "w1"
        source = w1 / "video_source.json"
        record = json.loads(source.read_bytes())
        record["source_kind"] = "live_tap"
        pin = self.write(source, record)
        refs = w1 / "refs.json"
        record = json.loads(refs.read_bytes())
        record[source.name] = f"af://sha256/{pin}"
        self.designation["cuts"][0]["refs_sha256"] = self.write(refs, record)
        self.seal_designation()
        self.reject("LIVE_EXECUTION_PARKED", code=3)

    def test_refuses_existing_conflicting_state_without_replacing_any_bytes(self):
        self.output.mkdir(mode=0o700)
        existing = self.output / "privacy_state.json"
        data = b'{"privacy_epoch":99}\n'
        existing.write_bytes(data)
        before = self.output.stat()
        self.refused(self.writer(), "output controls already exist")
        self.assertEqual(self.output.stat().st_ino, before.st_ino)
        self.assertEqual(existing.read_bytes(), data)
        self.assertEqual(list(self.output.iterdir()), [existing])

    def test_concurrent_empty_destination_is_not_replaced(self):
        from workflow_graph import recording_policy as writer

        rename = writer.publication._rename_directory

        def compete(staged, target):
            target.mkdir(mode=0o700)
            self.assertTrue(target.samefile(self.output))
            return rename(staged, target)

        with patch.object(writer.publication, "_rename_directory", compete):
            with self.assertRaisesRegex(ValueError, "output controls already exist"):
                writer.compose(self.source, self.designation_path, self.designation_pin, self.state, self.output)
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertEqual(set(self.private.iterdir()), {self.source, self.output})

    def test_rechecks_epoch_after_evidence_verification(self):
        from workflow_graph import recording_policy as writer

        verify = writer.verify_evidence

        def rotate(source, policy):
            verify(source, policy)
            self.write(self.state, {"privacy_epoch": 43})

        with patch.object(writer, "verify_evidence", rotate):
            with self.assertRaisesRegex(ValueError, "PRIVACY_EPOCH_STALE"):
                writer.compose(self.source, self.designation_path, self.designation_pin, self.state, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.private.iterdir()), [self.source])
        self.assertEqual(self.state.read_bytes(), b'{"privacy_epoch":43}\n')

    def test_rotation_at_rename_revokes_published_policy(self):
        from segment.recording_policy import RecordingPolicy
        from workflow_graph import recording_policy as writer

        rename = writer.publication._rename_directory

        def rotate(staged, target):
            replacement = self.state.with_name("next-privacy.json")
            replacement.touch(mode=0o600)
            self.write(replacement, {"privacy_epoch": 43})
            replacement.replace(self.state)
            return rename(staged, target)

        with patch.object(writer.publication, "_rename_directory", rotate):
            with self.assertRaisesRegex(ValueError, "PRIVACY_EPOCH_STALE"):
                writer.compose(self.source, self.designation_path, self.designation_pin, self.state, self.output)

        policy_path = self.output / "recording_policy.json"
        snapshot = self.output / "privacy_state.json"
        receipt_path = self.output / "pins.json"
        self.assertEqual(set(self.output.iterdir()), {policy_path, snapshot, receipt_path})
        self.assertEqual(snapshot.read_bytes(), b'{"privacy_epoch":42}\n')
        pin = json.loads(receipt_path.read_bytes())["recording_policy_sha256"]
        with self.assertRaisesRegex(ValueError, "PRIVACY_EPOCH_STALE"):
            RecordingPolicy.from_controls(policy_path, pin, self.state)
        with self.assertRaisesRegex(ValueError, "privacy state path disagrees"):
            RecordingPolicy.from_controls(policy_path, pin, snapshot)

    def test_exact_encoded_policy_size_is_checked_before_publication(self):
        from segment import recording_policy as reader
        from workflow_graph import recording_policy as writer

        self.output = self.private / ("controls-" + "x" * 200)
        record = {"schema": "rea.workflow_graph.recording_policy/v1",
                  **self.designation, "privacy_state": str(self.state)}
        expected = canonical(record)
        formerly_published = canonical({**record, "privacy_state": str(self.output / "privacy_state.json")})
        limit = len(expected)
        self.assertLess(self.designation_path.stat().st_size, limit - 1)
        self.assertLess(self.state.stat().st_size, limit - 1)
        self.assertGreater(len(formerly_published), limit)

        with patch.object(reader, "MAX_BYTES", limit - 1):
            with self.assertRaisesRegex(ValueError, "recording controls must be owner-controlled files"):
                writer.compose(self.source, self.designation_path, self.designation_pin, self.state, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.private.iterdir()), [self.source])

        with patch.object(reader, "MAX_BYTES", limit):
            pins = writer.compose(self.source, self.designation_path, self.designation_pin, self.state, self.output)
            policy_path = self.output / "recording_policy.json"
            self.assertEqual(policy_path.read_bytes(), expected)
            self.assertEqual(pins["recording_policy_sha256"], digest(expected))
            reader.RecordingPolicy.from_controls(policy_path, digest(expected), self.state)
