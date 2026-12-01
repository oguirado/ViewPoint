# SPDX-License-Identifier: AGPL-3.0-only

import hashlib
import tempfile
import unittest
from pathlib import Path

from factory.re_factory.capsule import (
    canonical_record,
    load_record,
    record_digest,
    validate_fence,
    validate_frame_link,
    validate_record,
    validate_restore,
)
from factory.re_factory.kernel import (
    MAX_JSON_BYTES,
    MAX_JSON_DEPTH,
    KernelError,
    decode_json,
    sha256_strict,
)

CAPSULE = Path(__file__).resolve().parents[1]
FIXTURES = CAPSULE / "fixtures"
VALID_DIGESTS = {
    "checkpoint_journal": "581c0bec83ec7dd260c987d63ef330a90ab0df57cf540f12829a0c5578cac887",
    "checkpoint_microvm": "08e0644bca8e3c45766b260751fae2a32b3f7e38176400a1ea8fbb8f1455feca",
    "checkpoint_vm": "bfd2ad406d1d31611a4381910cfcd3d3e4655f626f625fed446ae0e153a53363",
    "session_actor": "794379f06271e9bf0cdaadfd53e958715ae5ed8f5937708843b8641b8905e25b",
    "session_reader": "56e9d79eba848a26d9ceae848419b56672630d672f8ea97060c5dcae1c1f1a34",
    "restore": "fcaac95985c5bd59ceb5d3090040ce4b396a2611986b97d5a2649cc87206e6e9",
    "hostile_denied": "6f3b59cbe618a27914af9981fb54a3b86e8b79cc38b63b5bb0f47225af97f81f",
    "hostile_microvm": "745b657b7a07d5ae7518869b3e0495ba472886655e5a811ab8c7a4f165cfb608",
    "hostile_vm": "60884f7b3d1f334537eef480b4d54696dfefb429bf82a9327b5c0efc902398ec",
    "frame": "a1d65931296c2117ea77979bb69078c5fd09730474b26708f74700fec270cfd3",
    "frame_after_gap": "c91796c87a5ff6e8fd92d76ad08df7b86b8eec2c8c7bf63794821ad3591efab1",
}


def fixture(name, group="valid"):
    return FIXTURES / group / (name + ".json")


def fence(binding):
    return {key: binding[key] for key in ("capsule_session", "generation", "epoch")}


class CapsuleTests(unittest.TestCase):
    def assert_refusal(self, code, fn, *args, rc=2, path=None, **kwargs):
        with self.assertRaises(KernelError) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(caught.exception.rc, rc)
        if path is not None:
            self.assertEqual(caught.exception.path, path)

    def test_all_valid_examples_are_byte_and_digest_stable(self):
        names = {path.stem for path in (FIXTURES / "valid").glob("*.json")}
        self.assertEqual(names, set(VALID_DIGESTS))
        for name, expected in VALID_DIGESTS.items():
            with self.subTest(name=name):
                path = fixture(name)
                record = load_record(path)
                canonical = canonical_record(record)
                self.assertEqual(canonical, path.read_bytes())
                self.assertEqual(hashlib.sha256(canonical).hexdigest(), expected)
                self.assertEqual(record_digest(record).as_record(), {
                    "profile": "S", "digest_method": "sha256_strict", "sha256": expected,
                })
                decoded = decode_json(canonical, profile="S")
                self.assertEqual(canonical_record(decoded), canonical)
                self.assertEqual(record_digest(decoded), record_digest(record))

    def test_checkpoint_body_hash_and_backend_reference(self):
        journal = load_record(fixture("checkpoint_journal"))
        microvm = load_record(fixture("checkpoint_microvm"))
        self.assertEqual(microvm["parent"], journal["checkpoint_id"])
        body = {key: value for key, value in journal.items() if key != "checkpoint_id"}
        self.assertEqual(journal["checkpoint_id"], sha256_strict(body).sha256)
        self.assert_refusal("checkpoint_digest_mismatch", validate_record,
                            {**journal, "tick": journal["tick"] + 1}, rc=4)
        self.assert_refusal("schema_mismatch", validate_record,
                            {**journal, "backend_ref": "unexpected"})
        microvm.pop("backend_ref")
        self.assert_refusal("schema_mismatch", validate_record, microvm)

    def test_hostile_target_refuses_docker_downgrade_and_effectful_denial(self):
        for name in ("hostile_docker", "hostile_p1_upgrade", "hostile_vm_downgrade",
                     "hostile_denial_with_effects"):
            with self.subTest(name=name):
                self.assert_refusal("schema_mismatch", load_record, fixture(name, "invalid"))

    def test_current_actor_can_mutate_and_readers_survive_handoff(self):
        actor = load_record(fixture("session_actor"))
        reader = load_record(fixture("session_reader"))
        for operation in ("read", "inject", "checkpoint", "restore", "fork", "stop"):
            with self.subTest(operation=operation):
                validate_fence(fence(actor), actor, operation=operation)
        validate_fence({**fence(reader), "epoch": reader["epoch"] - 1},
                       reader, operation="read")

    def test_actor_fences_reject_stale_epoch_generation_and_forged_session(self):
        current = load_record(fixture("session_actor"))
        stale = load_record(fixture("stale_epoch", "invalid"))
        for operation in ("read", "inject"):
            self.assert_refusal("stale_epoch", validate_fence, fence(stale), current,
                                operation=operation, path="$/epoch")
        self.assert_refusal("stale_generation", validate_fence,
                            {**fence(current), "generation": current["generation"] - 1},
                            current, operation="checkpoint")
        self.assert_refusal("session_mismatch", validate_fence,
                            {**fence(current), "capsule_session": "forged"},
                            current, operation="restore")
        self.assert_refusal("invalid_fence", validate_fence,
                            {**fence(current), "generation": True},
                            current, operation="inject")
        self.assert_refusal("unknown_capsule_operation", validate_fence,
                            fence(current), current, operation="unrecognized")

    def test_reader_cannot_inject_or_read_a_stale_generation(self):
        reader = load_record(fixture("session_reader"))
        self.assert_refusal("actor_required", validate_fence, fence(reader), reader,
                            operation="inject")
        self.assert_refusal("stale_generation", validate_fence,
                            {**fence(reader), "generation": reader["generation"] - 1},
                            reader, operation="read")

    def test_restore_requires_and_verifies_independent_state_digest(self):
        checkpoint = load_record(fixture("checkpoint_journal"))
        current = load_record(fixture("session_actor"))
        matching = load_record(fixture("restore"))
        validate_restore(matching, checkpoint, current)
        missing = fixture("restore_missing_state_digest", "invalid")
        self.assert_refusal("missing_required", load_record, missing,
                            path="$/state_digest_observed")
        mismatched = load_record(fixture("restore_mismatched_state", "invalid"))
        for claimed_match in (True, False):
            self.assert_refusal("restore_state_mismatch", validate_restore,
                                {**mismatched, "match": claimed_match}, checkpoint, current,
                                rc=4, path="$/state_digest_observed")
        self.assert_refusal("restore_match_flag_mismatch", validate_restore,
                            {**matching, "match": False}, checkpoint, current)

    def test_restore_is_bound_to_checkpoint_backend_playbox_and_next_generation(self):
        checkpoint = load_record(fixture("checkpoint_journal"))
        current = load_record(fixture("session_actor"))
        restore = load_record(fixture("restore"))
        self.assert_refusal("restore_checkpoint_mismatch", validate_restore,
                            {**restore, "backend": "vm"}, checkpoint, current)
        self.assert_refusal("restore_checkpoint_mismatch", validate_restore,
                            restore, checkpoint, {**current, "playbox_id": "another-playbox"})
        self.assert_refusal("invalid_restore_generation", validate_record,
                            {**restore, "generation_before": restore["generation_after"]})
        self.assert_refusal("stale_generation", validate_restore,
                            restore, checkpoint, {**current, "generation": current["generation"] + 1})

    def test_frame_chain_detects_missing_rows_and_generation_changes(self):
        previous = load_record(fixture("frame"))
        row = load_record(fixture("frame_after_gap"))
        validate_frame_link(row, previous)
        contiguous = {**row, "gap": None, "seq": previous["seq"] + 1}
        validate_frame_link(contiguous, previous)
        undeclared = load_record(fixture("frame_undeclared_gap", "invalid"))
        self.assert_refusal("undeclared_frame_gap", validate_frame_link, undeclared, previous)
        wrong_link = load_record(fixture("frame_wrong_predecessor", "invalid"))
        self.assert_refusal("frame_chain_mismatch", validate_frame_link, wrong_link, previous)
        self.assert_refusal("frame_stream_mismatch", validate_frame_link,
                            {**row, "generation": row["generation"] + 1}, previous)
        self.assert_refusal("invalid_frame_gap", validate_frame_link,
                            {**row, "gap": {**row["gap"], "from_seq": row["gap"]["to_seq"]}},
                            previous)
        self.assert_refusal("invalid_frame_gap", validate_record,
                            {**row, "gap": {**row["gap"], "to_seq": row["seq"]}})

    def test_unknown_keys_are_rejected_recursively(self):
        self.assert_refusal("unknown_property", load_record,
                            fixture("checkpoint_unknown_key", "invalid"), path="$/unknown")
        self.assert_refusal("unknown_property", load_record,
                            fixture("frame_nested_unknown_key", "invalid"), path="$/gap/unknown")
        row = load_record(fixture("frame"))
        self.assert_refusal("unknown_property", validate_record, {**row, "pixels": "AA=="})

    def test_additional_draft_assertions_are_enforced(self):
        row = load_record(fixture("frame"))
        for key, value in (("width", 0), ("t_pixel_ns", -1), ("ram_ref", ""),
                           ("frame_sha256", row["frame_sha256"] + "\n"), ("tick", -1),
                           ("t_present_ns", 1)):
            with self.subTest(field=key):
                self.assert_refusal("schema_mismatch", validate_record, {**row, key: value},
                                    path="$/" + key)

    def test_bounded_file_load_accepts_limit_and_rejects_one_extra_byte(self):
        prefix = fixture("frame").read_bytes()
        with tempfile.TemporaryDirectory(dir=CAPSULE) as directory:
            path = Path(directory) / "record.json"
            with path.open("wb") as stream:
                stream.write(prefix)
                stream.write(b" " * (MAX_JSON_BYTES - len(prefix)))
            self.assertEqual(canonical_record(load_record(path)), prefix)
            with path.open("ab") as stream:
                stream.write(b" ")
            self.assert_refusal("json_size_limit", load_record, path)

    def test_profile_s_refuses_duplicate_keys_floats_and_excess_depth(self):
        cases = (
            ("duplicate_json_key", b'{"schema":"one","schema":"two"}'),
            ("non_integer_number", b'{"tick":1.5}'),
            ("non_finite_number", b'{"tick":NaN}'),
            ("depth_limit", b"[" * (MAX_JSON_DEPTH + 1) + b"0" + b"]" * (MAX_JSON_DEPTH + 1)),
        )
        with tempfile.TemporaryDirectory(dir=CAPSULE) as directory:
            path = Path(directory) / "record.json"
            for code, raw in cases:
                with self.subTest(code=code):
                    path.write_bytes(raw)
                    self.assert_refusal(code, load_record, path)
