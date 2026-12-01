# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the stage replay and each rejecting control in offline scratch."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ..fixture_build.build import canonical, digest
from . import evidence as ev, stage_replay as sr
from .__main__ import main as cli_main


MODULE = "re_factory.live_observe.fixture_diff"
PYTHONPATH = "components/video-rea/factory:components/video-rea"
SCOPE = "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0"
# The historical B2 readback, and the length and digest of the command the suite rendered as
# its entry 19 [CITED: branch-check/cmds.bin; DIFF_HISTORICAL_READBACK_B4 at 5ecadc321].
HISTORICAL_RECEIPT_PIN = "4db5d5306c6fe131e742c025e785dac503c33f09f03d90297331640fae02fefd"
HISTORICAL_PLAN_PIN = "325e91af100ea8a5ed336abac855bc32276c879a44df1b901574545018b95f55"
RENDERED = (899, "1f67dd7a01af89f758ecb2c34690174d465e176447112e3fde98fdbf637d5f0a")
B2_GUARD = '${B2_BUNDLE:?custodian handoff required}'
B3_GUARD = 'B3_BUNDLE="${B3_BUNDLE:?original B3 handoff required}"'
OWNER_STAGES = (
    SCOPE + " env -u B3_BUNDLE"
            " bash components/video-rea/factory/re_factory/live_observe/fixture_diff/run_scoped.sh",
    SCOPE + f" env PYTHONPATH={PYTHONPATH} python3 -B -m {MODULE} verify"
            f' --out "{B2_GUARD}"'
            f" --receipt-sha256 {HISTORICAL_RECEIPT_PIN} --plan-sha256 {HISTORICAL_PLAN_PIN}",
    SCOPE + f" env {B3_GUARD} PYTHONPATH={PYTHONPATH} python3 -B -m unittest -v"
            f" {MODULE}.test_fixture_diff.HistoricalBundleTest",
)
OWNER_COMMAND = " && ".join(OWNER_STAGES)
DEFAULT_STAGES = (
    SCOPE + " env -u B2_BUNDLE -u B3_BUNDLE"
            " bash components/video-rea/factory/re_factory/live_observe/fixture_diff/run_scoped.sh",
    SCOPE + f" env -u B2_BUNDLE -u B3_BUNDLE PYTHONPATH={PYTHONPATH}"
            f" python3 -B -m unittest -v {MODULE}.test_stage_replay",
)
DEFAULT_COMMAND = " && ".join(DEFAULT_STAGES)
# The command this unit's first commit stored: its own tests inserted as a second stage.
INSERTED = f"{SCOPE} env PYTHONPATH={PYTHONPATH} python3 -B -m unittest -v {MODULE}.test_stage_replay"
INSERTED_COMMAND = " && ".join((OWNER_STAGES[0], INSERTED, *OWNER_STAGES[1:]))
# Length, digest and first differing offset the review measured for that command.
INSERTED_MEASURED = (1127, "2f59b8b3dd47d10587af8912f9afbb48a055775e299179ff6bc7ffe3592e685f", 342)
GUARD_EXIT = 'true && echo "${STAGE_REPLAY_ABSENT:?unset}"'


def handoff_free(extra=None):
    environment = {name: os.environ[name] for name in (
        "PATH", "HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if name in os.environ}
    environment.update(extra or {})
    return environment


def stored_result():
    """The unit result, read as the replay reads it."""
    return json.loads((sr.HERE / "UNIT_RESULT.json").read_bytes(), object_pairs_hook=ev.unique_keys)


def cli(*args):
    return subprocess.run([sys.executable, "-B", "-m", MODULE, *args], cwd=sr.ROOT,
                          env=handoff_free({"PYTHONPATH": PYTHONPATH}),
                          capture_output=True, timeout=60, check=False)


def green(role, index):
    return {"index": index, "role": role, "status": sr.OK, "handoff": {}, "executable": "systemd-run",
            "launched": True, "rc": 0}


class StageIdentityTest(unittest.TestCase):
    """The original command is fixed bytes; the replay derives them itself, never from its input."""

    def test_original_command_is_the_rendered_suite_entry_byte_for_byte(self):
        raw = OWNER_COMMAND.encode()
        self.assertEqual((len(raw), digest(raw)), RENDERED)
        self.assertEqual(sr.ORIGINAL_COMMAND, OWNER_COMMAND)
        self.assertEqual(sr.ORIGINAL_STAGES, OWNER_STAGES)
        self.assertEqual(sr.split_stages(OWNER_COMMAND), list(OWNER_STAGES))
        self.assertEqual(sr.ROLES, ("scoped_suite", "b2_verify", "b3_readback"))
        self.assertEqual(sr.CGROUP_SCOPE, SCOPE)
        self.assertTrue(all(stage.startswith(SCOPE + " ") for stage in OWNER_STAGES))
        self.assertEqual((sr.B2_GUARD, sr.B3_GUARD),
                         (B2_GUARD, "${B3_BUNDLE:?original B3 handoff required}"))
        self.assertEqual([sr.handoff_guards(stage) for stage in OWNER_STAGES],
                         [[], [("B2_BUNDLE", ":?", "custodian handoff required")],
                          [("B3_BUNDLE", ":?", "original B3 handoff required")]])

    def test_split_keeps_quoted_or_expanded_separators_and_refuses_other_operators(self):
        command = "x 'a && b' && y \"${Z:-c && d}\" && w"
        self.assertEqual(sr.split_stages(command), ["x 'a && b'", "y \"${Z:-c && d}\"", "w"])
        for other in ("a; b", "a || b", "a | b", "a&& b", "a && b\n", "a > f && b", "(a) && b",
                      "a &&", "a &&  "):
            with self.subTest(command=other), self.assertRaises(ev.Refusal):
                sr.split_stages(other)

    def test_admit_runs_only_the_complete_original_sequence(self):
        self.assertEqual(sr.admit(OWNER_COMMAND, {}), (list(OWNER_STAGES), None))
        scoped = f"{SCOPE} touch /nonexistent-sentinel"
        for command, reason, index, role, expected in (
                (OWNER_COMMAND.replace(OWNER_STAGES[0], scoped, 1), "stage_not_original", 1,
                 sr.UNRECOGNIZED, "scoped_suite"),
                (OWNER_COMMAND.replace(OWNER_STAGES[1], scoped, 1), "stage_not_original", 2,
                 sr.UNRECOGNIZED, "b2_verify"),
                (OWNER_COMMAND.replace(OWNER_STAGES[2], scoped, 1), "stage_not_original", 3,
                 sr.UNRECOGNIZED, "b3_readback"),
                (" && ".join((OWNER_STAGES[1], OWNER_STAGES[0], OWNER_STAGES[2])), "stage_not_original", 1,
                 sr.UNRECOGNIZED, "scoped_suite"),
                (OWNER_COMMAND + " && " + scoped, "extra_stage", 4, sr.UNRECOGNIZED, None),
                (OWNER_STAGES[0], "required_stage_absent", 2, sr.ABSENT, "b2_verify"),
                (" && ".join(OWNER_STAGES[:2]), "required_stage_absent", 3, sr.ABSENT, "b3_readback"),
                (OWNER_COMMAND.replace(" && ", " ; ", 1), "unsupported_stage_operator", None,
                 sr.UNRECOGNIZED, None),
                (OWNER_COMMAND + " && ", "empty_stage", None, sr.UNRECOGNIZED, None)):
            with self.subTest(reason=reason, index=index):
                stages, refused = sr.admit(command, {})
                self.assertEqual(stages, [] if index is None else command.split(" && "))
                self.assertEqual((refused["status"], refused["reason"], refused["launched"], refused["rc"]),
                                 (sr.REFUSED, reason, False, None))
                self.assertEqual((refused["index"], refused["role"], refused["expected_role"]),
                                 (index, role, expected))
                if reason == "stage_not_original":
                    stage = stages[index - 1]
                    offset = len(os.path.commonprefix((stage, OWNER_STAGES[index - 1])))
                    self.assertEqual(refused["first_differing_offset"], offset)
                    self.assertEqual(refused["differing_bytes"], {
                        "stage": stage[offset:offset + sr.WINDOW],
                        "original": OWNER_STAGES[index - 1][offset:offset + sr.WINDOW]})
                else:
                    self.assertNotIn("first_differing_offset", refused)


class CommandParityTest(unittest.TestCase):
    def test_identical_commands_have_no_differing_bytes(self):
        report = sr.parity(OWNER_COMMAND.encode(), OWNER_COMMAND.encode())
        self.assertEqual(report, {"equal": True, "first_differing_offset": None, "stored_bytes": 899,
                                  "rendered_bytes": 899, "stored_sha256": RENDERED[1],
                                  "rendered_sha256": RENDERED[1]})

    def assert_difference(self, stored, rendered):
        report = sr.parity(stored, rendered)
        offset = len(os.path.commonprefix((stored, rendered)))
        self.assertEqual(report["equal"], False)
        self.assertEqual(report["first_differing_offset"], offset)
        self.assertEqual(report["differing_bytes"], {
            "stored": stored[offset:offset + sr.WINDOW].decode(),
            "rendered": rendered[offset:offset + sr.WINDOW].decode()})
        return report

    def test_first_dropped_byte_is_returned_to_the_suite_owner(self):
        stored = OWNER_COMMAND.encode()
        report = self.assert_difference(stored, stored[1:])
        self.assertEqual(report["first_differing_offset"], 0)
        self.assertTrue(report["differing_bytes"]["rendered"].startswith("ystemd-run"))

    def test_truncated_rendering_returns_the_omitted_bytes(self):
        stored = OWNER_COMMAND.encode()
        report = self.assert_difference(stored, stored[:300])
        self.assertEqual((report["rendered_bytes"], report["first_differing_offset"]), (300, 300))
        self.assertEqual(report["differing_bytes"]["rendered"], "")
        self.assertEqual(report["differing_bytes"]["stored"], stored[300:420].decode())

    def test_inserted_stage_is_returned_at_its_first_differing_byte(self):
        # The review measured 1127 stored bytes against 899 rendered ones, first differing at 342.
        stored = INSERTED_COMMAND.encode()
        self.assertEqual((len(stored), digest(stored)), INSERTED_MEASURED[:2])
        report = self.assert_difference(stored, OWNER_COMMAND.encode())
        self.assertEqual((report["stored_bytes"], report["first_differing_offset"], report["stored_sha256"]),
                         (INSERTED_MEASURED[0], INSERTED_MEASURED[2], INSERTED_MEASURED[1]))

    def test_rendered_entry_reads_numbered_suite_lines_and_delimited_inventories(self):
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            root = Path(scratch)
            (root / "cmds.bin").write_bytes(b"one\0" + OWNER_COMMAND.encode() + b"\0three\0")
            (root / "cmds.txt").write_bytes(b"one\n\n" + OWNER_COMMAND.encode() + b"\nthree\n")
            (root / "SUITE.txt").write_bytes(
                b"head fixture\n[1] rc=0 :: ok :: one\n"
                b"[19] rc=127 :: Ran 24 tests in 1.000s OK (skipped=1)  :: " + OWNER_COMMAND.encode()
                + b"\n[20] rc=0 :: ok :: three\n")
            self.assertEqual(sr.rendered_entry(root / "cmds.bin", 2), OWNER_COMMAND.encode())
            # A text inventory without numbers is one command per line; a blank line carries nothing.
            self.assertEqual([sr.rendered_entry(root / "cmds.txt", n) for n in (1, 2, 3)],
                             [b"one", OWNER_COMMAND.encode(), b"three"])
            self.assertEqual(sr.rendered_entry(root / "SUITE.txt", 1), b"one")
            self.assertEqual(sr.rendered_entry(root / "SUITE.txt", 19), OWNER_COMMAND.encode())
            for name, index in (("SUITE.txt", 2), ("SUITE.txt", 4), ("cmds.txt", 4), ("cmds.bin", 4)):
                with self.subTest(inventory=name, index=index):
                    with self.assertRaisesRegex(ev.Refusal, "rendered_entry_absent"):
                        sr.rendered_entry(root / name, index)

    def test_newline_appended_before_the_delimiter_is_returned_at_offset_899(self):
        # The B14-fix review appended one newline to the stored command inside a NUL-delimited
        # record. The reader returned the command without it, so the parity report lost the byte
        # [CITED: REVIEW.json of DIFF_COMMAND_STAGE_REPLAY_B14-fix, RENDERED_COMMAND_PARITY].
        stored = stored_result()["operator_tests_cmd"].encode()
        appended = stored + b"\n"
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            inventory = Path(scratch) / "cmds.bin"
            # Three terminated entries. The unmodified owner command compares equal.
            inventory.write_bytes(b"one\0" + stored + b"\0three\0")
            self.assertEqual(sr.parity(stored, sr.rendered_entry(inventory, 2)),
                             {"equal": True, "first_differing_offset": None, "stored_bytes": 899,
                              "rendered_bytes": 899, "stored_sha256": RENDERED[1],
                              "rendered_sha256": RENDERED[1]})
            with self.assertRaisesRegex(ev.Refusal, "rendered_entry_absent"):
                sr.rendered_entry(inventory, 4)
            # The newline sits immediately before the delimiter of the second entry.
            inventory.write_bytes(b"one\0" + appended + b"\0three\0")
            self.assertEqual(sr.rendered_entry(inventory, 2), appended)
            self.assertEqual(sr.rendered_entry(inventory, 3), b"three")
            with self.assertRaisesRegex(ev.Refusal, "rendered_entry_absent"):
                sr.rendered_entry(inventory, 4)
            parity = sr.parity(stored, sr.rendered_entry(inventory, 2))
            self.assertEqual(parity, {"equal": False, "first_differing_offset": 899,
                                      "differing_bytes": {"stored": "", "rendered": "\n"},
                                      "stored_bytes": 899, "rendered_bytes": 900,
                                      "stored_sha256": RENDERED[1], "rendered_sha256": digest(appended)})

    def test_nul_inventory_keeps_leading_and_interior_empty_records_in_position(self):
        # Every NUL ends a record. An empty record is a record and keeps the positions after it.
        records = [b"", b"one", b"", OWNER_COMMAND.encode(), b"", b"three"]
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            inventory = Path(scratch) / "cmds.bin"
            inventory.write_bytes(b"\0".join(records) + b"\0")
            for index, record in enumerate(records, 1):
                with self.subTest(index=index):
                    self.assertEqual(sr.rendered_entry(inventory, index), record)
            self.assertTrue(sr.parity(OWNER_COMMAND.encode(), sr.rendered_entry(inventory, 4))["equal"])
            with self.assertRaisesRegex(ev.Refusal, "rendered_entry_absent"):
                sr.rendered_entry(inventory, 7)

    def test_nul_inventory_keeps_a_final_empty_record_and_removes_one_terminal_nul(self):
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            inventory = Path(scratch) / "cmds.bin"
            # The first terminal NUL ends the owner command; the second ends an empty last record.
            inventory.write_bytes(b"one\0" + OWNER_COMMAND.encode() + b"\0\0")
            self.assertEqual([sr.rendered_entry(inventory, n) for n in (1, 2, 3)],
                             [b"one", OWNER_COMMAND.encode(), b""])
            with self.assertRaisesRegex(ev.Refusal, "rendered_entry_absent"):
                sr.rendered_entry(inventory, 4)
            # A last record without a terminator is still a record; no other byte is removed.
            inventory.write_bytes(b"one\0" + OWNER_COMMAND.encode() + b"\0three")
            self.assertEqual([sr.rendered_entry(inventory, n) for n in (1, 2, 3)],
                             [b"one", OWNER_COMMAND.encode(), b"three"])
            with self.assertRaisesRegex(ev.Refusal, "rendered_entry_absent"):
                sr.rendered_entry(inventory, 4)

    def test_nul_inventory_splits_only_on_nul_so_a_multiline_record_keeps_its_place(self):
        # The suite inventory holds a record whose command continues on further lines
        # [CITED: branch-check/cmds.bin]. Those newlines are bytes of that record.
        records = [b"one", b"python3 -IB -c 'import os\nimport sys\nprint(1)'", OWNER_COMMAND.encode(),
                   b"three"]
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            inventory = Path(scratch) / "cmds.bin"
            inventory.write_bytes(b"\0".join(records) + b"\0")
            self.assertEqual([sr.rendered_entry(inventory, n) for n in (1, 2, 3, 4)], records)
            self.assertTrue(sr.parity(OWNER_COMMAND.encode(), sr.rendered_entry(inventory, 3))["equal"])

    def test_bracketed_number_starting_a_nul_record_is_part_of_the_command(self):
        # Only a text inventory carries ``[index] rc=… ::`` lines. In a NUL inventory the position
        # selects the record, so a command that starts with ``[19]`` is returned whole.
        first = b"[19] " + OWNER_COMMAND.encode()
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            inventory = Path(scratch) / "cmds.bin"
            inventory.write_bytes(first + b"\0[20] echo two\0")
            self.assertEqual(sr.rendered_entry(inventory, 1), first)
            self.assertEqual(sr.rendered_entry(inventory, 2), b"[20] echo two")
            # The suite owner gets the inserted bytes back at offset zero.
            report = sr.parity(OWNER_COMMAND.encode(), sr.rendered_entry(inventory, 1))
            self.assertEqual((report["equal"], report["first_differing_offset"]), (False, 0))
            self.assertEqual(report["differing_bytes"], {"stored": OWNER_COMMAND.encode()[:sr.WINDOW].decode(),
                                                         "rendered": first[:sr.WINDOW].decode()})
            for index in (3, 19, 20):
                with self.subTest(index=index):
                    with self.assertRaisesRegex(ev.Refusal, "rendered_entry_absent"):
                        sr.rendered_entry(inventory, index)


class StoredOwnerResultTest(unittest.TestCase):
    def test_operator_tests_cmd_is_the_original_command_byte_for_byte(self):
        record = stored_result()
        self.assertEqual(record["unit"], "DIFF_RECEIVER_JOURNAL_CLI_B29")
        command = record["operator_tests_cmd"]
        self.assertEqual(command, OWNER_COMMAND)
        raw = command.encode()
        self.assertEqual((len(raw), digest(raw)), RENDERED)
        self.assertEqual(sr.admit(command, {}), (list(OWNER_STAGES), None))

    def test_tests_cmd_selects_both_default_modules_with_bundles_unset(self):
        command = stored_result()["tests_cmd"]
        self.assertEqual(command, DEFAULT_COMMAND)
        self.assertEqual(sr.split_stages(command), list(DEFAULT_STAGES))

    def test_historical_parent_result_matches_the_complete_parent(self):
        # Pin the complete canonical ancestors, including in a shallow checkout.
        ancestors = (
            ("DIFF_DELIVERED_ARCHIVE_REPLAY_B28",
             "7f2ed9e7a7e6c455b34b5accea3373a3c8d6df1077d6d0fa0ac5299a2b667f3d"),
            ("DIFF_RECEIVER_CLEAN_BUILD_B27",
             "795785c07998b9d0d2d8cbaa7622c9fd92b597193eb2123d2d8e6c9a1401cf14"),
            ("DIFF_RECEIVER_AFTER_PRODUCER_EXIT_B26",
             "b4826fd5ad90ae1257ca82be821f09cf10ae0f121f3a6eeecec8324fd865b74c"),
            ("DIFF_UNATTENDED_AND_CUSTODY_B22",
             "1dbab8d88350b41675fde35b315a9f9e00f298023edb3d971a51d5a6c3372ae0"),
            ("DIFF_COMMAND_STAGE_REPLAY_B14",
             "3ef3730f3ee525319a59b2b1d47de4ddd8196795915f473f7b08f3e1e76d0bc1"),
        )
        result = stored_result()
        for unit, pin in ancestors:
            result = result["historical_parent_result"]
            with self.subTest(unit=unit):
                self.assertEqual(result["unit"], unit)
                self.assertEqual(digest(canonical(result)), pin)


class StageDecisionTest(unittest.TestCase):
    """Judge captured results. No generated bytes are the historical receipt, so none earns OK."""

    def receipt(self, plan_pin):
        return canonical({"schema": ev.RECEIPT_SCHEMA, "status": "OK", "rc": 0, "plan_sha256": plan_pin})

    def test_b2_expected_pins_are_the_historical_record_not_the_command(self):
        self.assertEqual(sr.B2_PINS, (HISTORICAL_RECEIPT_PIN, HISTORICAL_PLAN_PIN))
        self.assertEqual(sr.pins(OWNER_STAGES[1]), (HISTORICAL_RECEIPT_PIN, HISTORICAL_PLAN_PIN))
        plan_pin = digest(b"stage-replay fixture plan")
        for replaced in ({"receipt"}, {"plan"}, {"receipt", "plan"}):
            with self.subTest(replaced=sorted(replaced)):
                # The supplied fixture is a receipt under the plan the stage will name.
                out = self.receipt(plan_pin if "plan" in replaced else HISTORICAL_PLAN_PIN)
                stage = OWNER_STAGES[1]
                if "plan" in replaced:
                    stage = stage.replace(HISTORICAL_PLAN_PIN, plan_pin)
                if "receipt" in replaced:
                    stage = stage.replace(HISTORICAL_RECEIPT_PIN, digest(out))
                self.assertNotIn(digest(out), (HISTORICAL_RECEIPT_PIN, HISTORICAL_PLAN_PIN))
                # The fixture matches every pin the stage replaced.
                matched = {label for label, stage_pin, fixture_pin in
                           zip(("receipt", "plan"), sr.pins(stage), sr.printed_pins(out))
                           if stage_pin == fixture_pin}
                self.assertLessEqual(replaced, matched)
                row = sr.assess("b2_verify", stage, 0, out, b"")
                self.assertEqual((row["rc"], row["status"], row["reason"]),
                                 (0, sr.REFUSED, "b2_pin_not_historical"))

    def test_b2_stage_passes_only_when_the_historical_receipt_is_reproduced(self):
        stage = OWNER_STAGES[1]
        substitute = self.receipt(HISTORICAL_PLAN_PIN)
        self.assertNotEqual(digest(substitute), HISTORICAL_RECEIPT_PIN)
        for out in (substitute, canonical({"plan_sha256": HISTORICAL_PLAN_PIN}), b"", b"not json"):
            with self.subTest(out=out[:24]):
                row = sr.assess("b2_verify", stage, 0, out, b"")
                self.assertEqual((row["rc"], row["status"], row["reason"]),
                                 (0, sr.REFUSED, "b2_receipt_not_reproduced"))
        self.assertEqual(sr.assess("b2_verify", stage, 3, b"", b"INCOMPLETE: fixture_pin_mismatch\n")["reason"],
                         "stage_failed")
        # The authentic bytes are AUSENTE — no inventar. Only the observation is stubbed here;
        # the expected pair stays the historical one and nothing is generated.
        with patch.object(sr, "printed_pins", return_value=sr.B2_PINS):
            self.assertEqual(sr.assess("b2_verify", stage, 0, b"absent authentic bytes", b""),
                             {"rc": 0, "launched": True, "status": sr.OK})

    def test_whole_command_passes_only_on_authentic_b2_readback_and_b3_refusal(self):
        report = sr.decide(OWNER_COMMAND, [green(role, index) for index, role in enumerate(sr.ROLES, 1)])
        self.assertEqual((report["whole_command"], report["rc"], report["reason"]), (sr.PASS, 0, None))
        self.assertEqual(report["historical_readback"], {"status": sr.PASS, "reason": None})
        self.assertIsNone(report["first_failing_stage"])
        self.assertEqual(report["stages_not_run"], [])
        self.assertEqual(report["live_admission"], "AUSENTE")
        self.assertEqual(report["historical_pins"],
                         {"receipt_sha256": HISTORICAL_RECEIPT_PIN, "plan_sha256": HISTORICAL_PLAN_PIN})
        self.assertEqual(report["command_sha256"], digest(OWNER_COMMAND.encode()))

    def test_green_first_stage_alone_earns_no_whole_command_pass(self):
        report = sr.decide(OWNER_STAGES[0], [green("scoped_suite", 1)])
        self.assertEqual((report["whole_command"], report["rc"], report["reason"]),
                         (sr.REFUSED, 5, "required_stages_absent"))
        self.assertEqual(report["historical_readback"],
                         {"status": sr.INCOMPLETE, "reason": "b2_readback_not_reached"})
        self.assertIsNone(report["first_failing_stage"])
        self.assertEqual(report["stages_not_run"], ["b2_verify", "b3_readback"])
        for roles in (("scoped_suite", "b3_readback", "b2_verify"), ("scoped_suite", "b2_verify", "b2_verify"),
                      ("scoped_suite", "stage_replay_suite", "b2_verify", "b3_readback")):
            with self.subTest(roles=roles):
                report = sr.decide(" && ".join(roles),
                                   [green(role, index) for index, role in enumerate(roles, 1)])
                self.assertEqual((report["whole_command"], report["reason"]),
                                 (sr.REFUSED, "stage_sequence_mismatch"))
        # A failing extra stage before the gated ones still stops the command.
        extra = {**green("stage_replay_suite", 2), "status": sr.REFUSED, "reason": "stage_failed", "rc": 1}
        report = sr.decide(INSERTED_COMMAND, [green("scoped_suite", 1), extra])
        self.assertEqual((report["whole_command"], report["first_failing_stage"]["index"]), (sr.REFUSED, 2))

    def stopped(self, role, index, name, message):
        return {**green(role, index), "status": sr.INCOMPLETE, "reason": "handoff_absent", "launched": False,
                "rc": 127, "stopped_by": name, "message": message, "handoff": {name: "absent"}}

    def test_missing_handoff_stops_the_command_and_leaves_readback_incomplete(self):
        b2 = self.stopped("b2_verify", 2, "B2_BUNDLE", "custodian handoff required")
        report = sr.decide(OWNER_COMMAND, [green("scoped_suite", 1), b2])
        self.assertEqual((report["whole_command"], report["rc"], report["reason"]),
                         (sr.INCOMPLETE, 3, "handoff_absent"))
        self.assertEqual(report["historical_readback"], {"status": sr.INCOMPLETE, "reason": "handoff_absent"})
        self.assertEqual(report["first_failing_stage"], {
            "index": 2, "role": "b2_verify", "executable": "systemd-run", "launched": False, "rc": 127,
            "reason": "handoff_absent", "stopped_by": "B2_BUNDLE", "message": "custodian handoff required"})
        self.assertEqual(report["handoff"], {"B2_BUNDLE": "absent"})
        self.assertEqual(report["stages_not_run"], ["b3_readback"])
        b3 = self.stopped("b3_readback", 3, "B3_BUNDLE", "original B3 handoff required")
        report = sr.decide(OWNER_COMMAND, [green("scoped_suite", 1), green("b2_verify", 2), b3])
        self.assertEqual((report["whole_command"], report["historical_readback"]["status"],
                          report["first_failing_stage"]["index"], report["first_failing_stage"]["stopped_by"]),
                         (sr.INCOMPLETE, sr.INCOMPLETE, 3, "B3_BUNDLE"))

    def test_substitute_and_skipped_adverse_decide_nothing_but_a_refusal(self):
        substitute = {**green("b2_verify", 2), "status": sr.REFUSED, "reason": "stage_failed", "rc": 3}
        report = sr.decide(OWNER_COMMAND, [green("scoped_suite", 1), substitute])
        self.assertEqual((report["whole_command"], report["rc"]), (sr.REFUSED, 5))
        self.assertEqual(report["historical_readback"], {"status": sr.REFUSED, "reason": "stage_failed"})
        self.assertEqual(report["stages_not_run"], ["b3_readback"])
        skipped = {**green("b3_readback", 3), "status": sr.REFUSED, "reason": "adverse_skipped"}
        report = sr.decide(OWNER_COMMAND, [green("scoped_suite", 1), green("b2_verify", 2), skipped])
        self.assertEqual((report["whole_command"], report["rc"], report["first_failing_stage"]["index"]),
                         (sr.REFUSED, 5, 3))
        self.assertEqual(report["historical_readback"], {"status": sr.REFUSED, "reason": "adverse_skipped"})
        failed_suite = {**green("scoped_suite", 1), "status": sr.REFUSED, "reason": "stage_failed", "rc": 1}
        report = sr.decide(OWNER_COMMAND, [failed_suite])
        self.assertEqual(report["historical_readback"],
                         {"status": sr.INCOMPLETE, "reason": "b2_readback_not_reached"})


class StageReplayReadmeTest(unittest.TestCase):
    """The stage replay section of README.md states what the replay does."""

    def readme(self):
        return " ".join((sr.HERE / "README.md").read_text().split())

    def test_stages_not_run_is_described_as_the_original_stages_the_replay_never_reached(self):
        # With B2_BUNDLE absent the replay reaches b2_verify and its guard stops it before launch.
        # That stage is absent from stages_not_run; the stages after it are listed
        # [CITED: REVIEW.json of DIFF_COMMAND_STAGE_REPLAY_B14-fix, STAGES_NOT_RUN_DESCRIPTION].
        stopped = {**green("b2_verify", 2), "status": sr.INCOMPLETE, "reason": "handoff_absent",
                   "launched": False, "rc": 127, "stopped_by": "B2_BUNDLE",
                   "message": "custodian handoff required", "handoff": {"B2_BUNDLE": "absent"}}
        report = sr.decide(OWNER_COMMAND, [green("scoped_suite", 1), stopped])
        self.assertEqual((report["stages_not_run"], report["first_failing_stage"]["role"]),
                         (["b3_readback"], "b2_verify"))
        # A command refused before any launch reaches none of the original stages.
        scoped = f"{sr.CGROUP_SCOPE} touch /nonexistent-sentinel"
        report = sr.decide(scoped, [sr.admit(scoped, {})[1]])
        self.assertEqual((report["stages_not_run"], report["first_failing_stage"]["launched"]),
                         (list(sr.ROLES), False))
        text = self.readme()
        self.assertIn("`stages_not_run` lists the original stages the replay never reached", text)
        self.assertNotIn("the original stages that never ran", text)

    def test_historical_readback_is_recorded_as_open(self):
        text = self.readme()
        self.assertIn("Historical readback acceptance is `OPEN`", text)
        self.assertIn("waits for the authentic `B2_BUNDLE` readback and the authentic `B3_BUNDLE` "
                      "refusal", text)


class AdverseTranscriptTest(unittest.TestCase):
    """The real verbose transcript of the original test class, recorded without its handoff."""

    LINE = f"{sr.ADVERSE} ({sr.ADVERSE_TEST})".encode()
    PASSED = b" ... ok"
    SKIPPED = b" ... skipped 'original B3 handoff required'"

    @classmethod
    def setUpClass(cls):
        unguarded = OWNER_STAGES[2].replace(B3_GUARD, 'B3_BUNDLE=""')
        assert unguarded != OWNER_STAGES[2]
        done = subprocess.run(["bash", "-c", unguarded], cwd=sr.ROOT, env=handoff_free(),
                              capture_output=True, timeout=120, check=False)
        assert done.returncode == 0, done.stderr
        cls.skipped = done.stderr
        # The transcript an authentic handoff prints differs only in the adverse result.
        assert cls.skipped.count(cls.LINE + cls.SKIPPED) == 1, cls.skipped
        assert b"\nRan 1 test in " in cls.skipped and cls.skipped.endswith(b"\nOK (skipped=1)\n"), cls.skipped

    def test_b3_stage_passes_only_when_the_original_adverse_test_ran_and_passed(self):
        stage, ok = OWNER_STAGES[2], self.LINE + self.PASSED
        passed = self.skipped.replace(self.LINE + self.SKIPPED, ok).replace(b"\nOK (skipped=1)\n", b"\nOK\n")
        self.assertEqual(sr.assess("b3_readback", stage, 0, b"", passed),
                         {"rc": 0, "launched": True, "status": sr.OK})
        self.assertEqual(sr.assess("b3_readback", stage, 0, b"", self.skipped)["reason"], "adverse_skipped")
        for forged in (
                passed.replace(ok, f"{sr.ADVERSE} ... ok".encode()),             # the name and suffix alone
                passed.replace(ok, f"{sr.ADVERSE} (other.Class.{sr.ADVERSE}) ... ok".encode()),  # another id
                ok + b"\n",                                                       # the line without a summary
                passed.replace(b"\nOK\n", b"\nOK (skipped=1)\n"),                 # a summary that disagrees
                passed.replace(b"Ran 1 test in", b"Ran 2 tests in"),              # an unaccounted result
                passed.replace(ok, self.LINE + b"... FAIL").replace(b"\nOK\n", b"\nFAILED (failures=1)\n"),
                b""):
            self.assertNotEqual(forged, passed)
            with self.subTest(transcript=forged[-70:]):
                row = sr.assess("b3_readback", stage, 0, b"", forged)
                self.assertEqual((row["rc"], row["status"], row["reason"]),
                                 (0, sr.REFUSED, "adverse_not_ok"))
        self.assertEqual(sr.assess("b3_readback", stage, 1, b"", self.skipped)["reason"], "stage_failed")


class StageExecutionTest(unittest.TestCase):
    """Run real owner stage bytes in the declared scope with an explicit environment.

    ``systemd-run`` is shadowed by a witness that records each launch and then
    runs the real one, so a refusal or a guard stop is observed, not only reported.
    """

    def setUp(self):
        temporary = TemporaryDirectory(dir=ev.HERE, prefix=".stage-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.log = self.root / "launches.log"
        binary = self.root / "bin"
        binary.mkdir()
        (binary / "systemd-run").write_text(
            '#!/bin/sh\nprintf "%s\\n" "$*" >> "$STAGE_REPLAY_LAUNCH_LOG"\nexec '
            + shutil.which("systemd-run") + ' "$@"\n')
        (binary / "systemd-run").chmod(0o755)
        self.environment = handoff_free({"PATH": f"{binary}:{os.environ['PATH']}",
                                         "STAGE_REPLAY_LAUNCH_LOG": str(self.log)})

    def launches(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def substitute(self):
        bundle = self.root / "substitute"
        bundle.mkdir()
        (bundle / "receipt.json").write_bytes(canonical({
            "schema": ev.RECEIPT_SCHEMA, "status": "OK", "rc": 0, "plan_sha256": HISTORICAL_PLAN_PIN}))
        return bundle

    def test_missing_handoff_stops_each_gated_stage_before_launch(self):
        reference = subprocess.run(["bash", "-c", GUARD_EXIT], capture_output=True, check=False).returncode
        for stage, role, name, message in (
                (OWNER_STAGES[1], "b2_verify", "B2_BUNDLE", "custodian handoff required"),
                (OWNER_STAGES[2], "b3_readback", "B3_BUNDLE", "original B3 handoff required")):
            with self.subTest(stage=name):
                row = sr.run_stage(role, stage, self.environment, timeout=60)
                self.assertEqual((row["status"], row["launched"], row["stopped_by"], row["message"],
                                  row["executable"], row["handoff"]),
                                 (sr.INCOMPLETE, False, name, message, "systemd-run", {name: "absent"}))
                self.assertEqual(row["rc"], reference)
                self.assertNotEqual(row["rc"], 0)
        self.assertEqual(self.launches(), [])

    def test_absent_or_substitute_b2_bundle_is_refused_by_the_original_verifier(self):
        for bundle, diagnostic in ((self.root / "absent", "invalid_diff_evidence_directory"),
                                   (self.substitute(), "fixture_pin_mismatch")):
            with self.subTest(bundle=bundle.name):
                row = sr.run_stage("b2_verify", OWNER_STAGES[1],
                                   {**self.environment, "B2_BUNDLE": str(bundle)}, timeout=60)
                self.assertEqual((row["status"], row["launched"], row["rc"], row["reason"], row["diagnostic"]),
                                 (sr.REFUSED, True, 3, "stage_failed", diagnostic))
        self.assertEqual(len(self.launches()), 2)

    def test_unguarded_b3_stage_skips_the_adverse_test_and_earns_no_pass(self):
        self.assertIn(B3_GUARD, OWNER_STAGES[2])
        row = sr.run_stage("b3_readback", OWNER_STAGES[2].replace(B3_GUARD, 'B3_BUNDLE=""'),
                           self.environment, timeout=120)
        self.assertEqual((row["rc"], row["launched"], row["status"], row["reason"]),
                         (0, True, sr.REFUSED, "adverse_skipped"))

    def test_substitute_b3_bundle_fails_the_adverse_test(self):
        row = sr.run_stage("b3_readback", OWNER_STAGES[2],
                           {**self.environment, "B3_BUNDLE": str(self.substitute())}, timeout=120)
        self.assertEqual((row["status"], row["launched"], row["rc"], row["reason"]),
                         (sr.REFUSED, True, 1, "stage_failed"))

    def test_stage_without_the_declared_scope_is_never_launched(self):
        sentinel = self.root / "sentinel"
        row = sr.run_stage("scoped_suite", f"touch {sentinel}", self.environment, timeout=60)
        self.assertEqual((row["status"], row["launched"], row["rc"], row["reason"]),
                         (sr.REFUSED, False, None, "stage_without_declared_scope"))
        self.assertFalse(sentinel.exists())
        self.assertEqual(self.launches(), [])

    def assert_refused_before_launch(self, command, reason, index, role, expected, environment=None):
        report = sr.replay(command, self.environment if environment is None else environment, timeout=60)
        self.assertEqual((report["whole_command"], report["rc"], report["reason"]),
                         (sr.REFUSED, 5, reason))
        first = report["first_failing_stage"]
        self.assertEqual((first["index"], first["role"], first["expected_role"], first["launched"], first["rc"]),
                         (index, role, expected, False, None))
        self.assertEqual(report["historical_readback"],
                         {"status": sr.INCOMPLETE, "reason": "b2_readback_not_reached"})
        self.assertEqual(report["stages_not_run"], list(sr.ROLES))
        self.assertEqual(report["live_admission"], "AUSENTE")
        # Independent witness: systemd-run was never started for any stage.
        self.assertEqual(self.launches(), [])
        return report

    def test_unrecognized_scoped_stage_is_refused_before_any_launch(self):
        sentinel = self.root / "sentinel"
        scoped = f"{SCOPE} touch {sentinel}"
        for command, reason, index, expected in (
                (OWNER_COMMAND.replace(OWNER_STAGES[0], scoped, 1), "stage_not_original", 1, "scoped_suite"),
                (OWNER_COMMAND.replace(OWNER_STAGES[1], scoped, 1), "stage_not_original", 2, "b2_verify"),
                (OWNER_COMMAND.replace(OWNER_STAGES[2], scoped, 1), "stage_not_original", 3, "b3_readback"),
                (OWNER_COMMAND + " && " + scoped, "extra_stage", 4, None),
                (OWNER_COMMAND.replace(" && ", " ; ", 1), "unsupported_stage_operator", None, None),
                (OWNER_COMMAND + " && ", "empty_stage", None, None)):
            with self.subTest(reason=reason, index=index):
                report = self.assert_refused_before_launch(command, reason, index, sr.UNRECOGNIZED, expected)
                self.assertFalse(sentinel.exists())
                if reason in ("stage_not_original", "extra_stage"):
                    self.assertEqual(report["stages"][0]["stage"], scoped)
                if reason == "stage_not_original":
                    row, original = report["stages"][0], OWNER_STAGES[index - 1]
                    # The scope is shared; the bytes returned to the owner begin after it.
                    self.assertEqual(row["first_differing_offset"], len(SCOPE) + 1)
                    self.assertEqual(row["differing_bytes"], {
                        "stage": scoped[len(SCOPE) + 1:len(SCOPE) + 1 + sr.WINDOW],
                        "original": original[len(SCOPE) + 1:len(SCOPE) + 1 + sr.WINDOW]})

    def test_substituted_b3_stage_is_refused_before_any_launch(self):
        self.assertIn(B3_GUARD, OWNER_STAGES[2])
        original = OWNER_STAGES[2]
        forged = (f"{SCOPE} sh -c 'echo \"{sr.ADVERSE} ({sr.ADVERSE_TEST}) ... ok\"; echo; "
                  "echo Ran 1 test in 0.000s; echo; echo OK'")
        for stage in (
                original.replace(B3_GUARD, 'B3_BUNDLE=""'),                           # handoff guard dropped
                original.replace(B3_GUARD, f'B3_BUNDLE="{self.root}/absent"'),        # a path, not a handoff
                original.replace("HistoricalBundleTest", "FixtureDifferentialTest"),  # another class
                original.replace("unittest -v", "unittest -q"),                       # no transcript
                original.replace(f"{MODULE}.test_fixture_diff.HistoricalBundleTest",
                                 f"echo {sr.ADVERSE} ... ok"),                         # another command prints it
                forged):                                                              # the full line, printed
            self.assertNotEqual(stage, original)
            with self.subTest(stage=stage[len(SCOPE) + 1:len(SCOPE) + 80]):
                report = self.assert_refused_before_launch(
                    OWNER_COMMAND.replace(original, stage), "stage_not_original", 3,
                    sr.UNRECOGNIZED, "b3_readback")
                row = report["stages"][0]
                offset = len(os.path.commonprefix((stage, original)))
                self.assertEqual(row["first_differing_offset"], offset)
                self.assertEqual(row["differing_bytes"], {
                    "stage": stage[offset:offset + sr.WINDOW], "original": original[offset:offset + sr.WINDOW]})
        # A stage that never arrived stops the command before the scoped suite runs.
        self.assert_refused_before_launch(" && ".join(OWNER_STAGES[:2]), "required_stage_absent", 3,
                                          sr.ABSENT, "b3_readback")
        self.assert_refused_before_launch(OWNER_STAGES[0], "required_stage_absent", 2, sr.ABSENT, "b2_verify")

    def test_replaced_b2_pins_are_refused_before_any_launch(self):
        receipt_pin, plan_pin = digest(b"replaced receipt"), digest(b"replaced plan")
        environment = {**self.environment, "B2_BUNDLE": str(self.substitute())}
        for replaced in ({"receipt"}, {"plan"}, {"receipt", "plan"}):
            with self.subTest(replaced=sorted(replaced)):
                stage = OWNER_STAGES[1]
                if "receipt" in replaced:
                    stage = stage.replace(HISTORICAL_RECEIPT_PIN, receipt_pin)
                if "plan" in replaced:
                    stage = stage.replace(HISTORICAL_PLAN_PIN, plan_pin)
                report = self.assert_refused_before_launch(
                    OWNER_COMMAND.replace(OWNER_STAGES[1], stage), "stage_not_original", 2,
                    sr.UNRECOGNIZED, "b2_verify", environment)
                # The handoff is present; the substituted stage still never launches.
                self.assertEqual(report["handoff"], {"B2_BUNDLE": "present"})
                self.assertEqual(report["historical_pins"], {"receipt_sha256": HISTORICAL_RECEIPT_PIN,
                                                             "plan_sha256": HISTORICAL_PLAN_PIN})

    def test_live_stage_is_refused_before_any_launch(self):
        live = f"{SCOPE} env PYTHONPATH={PYTHONPATH} python3 -B -m {MODULE} live"
        report = self.assert_refused_before_launch(live, "stage_not_original", 1, sr.UNRECOGNIZED,
                                                  "scoped_suite")
        self.assertEqual(report["stages"][0]["stage"], live)
        # The command itself parks, as the preserved scoped suite asserts; the replay never starts it.
        done = cli("live")
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (3, b"", b"LIVE_EXECUTION_PARKED: live admission AUSENTE\n"))

    def test_operator_replay_stops_at_the_b2_verifier_before_launch_when_handoff_is_absent(self):
        reference = subprocess.run(["bash", "-c", GUARD_EXIT], capture_output=True, check=False).returncode
        with patch.dict(os.environ, self.environment, clear=True):
            report = sr.owner_replay(sr.HERE / "UNIT_RESULT.json")
        self.assertEqual((report["whole_command"], report["rc"], report["reason"]),
                         (sr.INCOMPLETE, 3, "handoff_absent"))
        self.assertEqual(report["historical_readback"], {"status": sr.INCOMPLETE, "reason": "handoff_absent"})
        self.assertEqual(report["first_failing_stage"], {
            "index": 2, "role": "b2_verify", "executable": "systemd-run", "launched": False,
            "rc": reference, "reason": "handoff_absent", "stopped_by": "B2_BUNDLE",
            "message": "custodian handoff required"})
        self.assertEqual([(row["index"], row["role"], row["rc"], row["status"], row["launched"])
                          for row in report["stages"]],
                         [(1, "scoped_suite", 0, sr.OK, True), (2, "b2_verify", reference, sr.INCOMPLETE, False)])
        self.assertEqual(report["stages_not_run"], ["b3_readback"])
        self.assertEqual(report["handoff"], {"B2_BUNDLE": "absent"})
        # Independent witness: the only systemd-run launch is the scoped suite's own.
        self.assertEqual(len(self.launches()), 1)
        self.assertIn("run_scoped.sh", self.launches()[0])
        self.assertFalse(any(" verify " in line or "HistoricalBundleTest" in line for line in self.launches()))
        self.assertEqual((report["command_bytes"], report["command_sha256"]), RENDERED)
        self.assertEqual(report["schema"], sr.SCHEMA)

    def test_verified_active_parity_cannot_admit_a_substituted_operator_pin(self):
        result = self.root / "UNIT_RESULT.json"
        inventory = self.root / "cmds.bin"
        record = stored_result()
        record["operator_tests_cmd"] = OWNER_COMMAND.replace(HISTORICAL_PLAN_PIN, digest(b"replacement plan"))
        result.write_bytes(canonical(record))
        inventory.write_bytes(DEFAULT_COMMAND.encode() + b"\0")
        with patch.dict(os.environ, self.environment, clear=True):
            report = sr.owner_replay(result, inventory)
        self.assertTrue(report["command_parity"]["equal"])
        self.assertEqual((report["whole_command"], report["rc"], report["reason"]),
                         (sr.REFUSED, 5, "stage_not_original"))
        first = report["first_failing_stage"]
        self.assertEqual((first["index"], first["expected_role"], first["launched"]), (2, "b2_verify", False))
        self.assertEqual(self.launches(), [])


class ReplayCommandTest(unittest.TestCase):
    def test_rendered_active_selection_must_include_both_default_stages(self):
        result = sr.HERE / "UNIT_RESULT.json"
        active = DEFAULT_COMMAND.encode()
        successful_replay = sr.decide(OWNER_COMMAND, [green(role, index)
                                                      for index, role in enumerate(sr.ROLES, 1)])
        self.assertEqual(successful_replay["rc"], 0)
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            inventory = Path(scratch) / "cmds.bin"
            argv = [MODULE, "replay", "--unit-result", str(result),
                    "--rendered", str(inventory), "--index", "2"]
            for omitted, rendered, expected_exit in (
                    (None, active, 0),
                    ("test_fixture_diff", DEFAULT_STAGES[1].encode(), 5),
                    ("test_stage_replay", DEFAULT_STAGES[0].encode(), 5)):
                with self.subTest(omitted=omitted):
                    inventory.write_bytes(b"one\0" + rendered + b"\0three\0")
                    with (patch.object(sr, "replay", return_value=successful_replay.copy()) as replay,
                          patch.object(sys, "argv", argv),
                          patch.object(sys, "stdout") as stdout):
                        exit_code = cli_main()
                    report = json.loads(stdout.buffer.write.call_args.args[0])
                    replay.assert_called_once_with(OWNER_COMMAND, dict(os.environ))
                    self.assertEqual(report["suite_rendered_command"],
                                     {"index": 2, "command": rendered.decode(), "command_bytes": len(rendered),
                                      "command_sha256": digest(rendered)})
                    self.assertEqual(report["command_parity"], sr.parity(active, rendered))
                    self.assertEqual(report["command_parity"]["equal"], omitted is None)
                    self.assertEqual((report["whole_command"], report["historical_readback"]),
                                     (sr.PASS, {"status": sr.PASS, "reason": None}))
                    self.assertEqual((exit_code, report["rc"]), (expected_exit, expected_exit))

    def test_cli_reports_a_refused_sequence_and_keeps_the_commands_apart(self):
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            root = Path(scratch)
            sentinel = root / "sentinel"
            refused = f"{sr.CGROUP_SCOPE} touch {sentinel}"
            result = root / "UNIT_RESULT.json"
            result.write_bytes(canonical({"operator_tests_cmd": refused, "tests_cmd": DEFAULT_COMMAND}))
            rendered = DEFAULT_COMMAND[1:]
            (root / "cmds.bin").write_bytes(rendered.encode() + b"\0")
            done = cli("replay", "--unit-result", str(result), "--rendered", str(root / "cmds.bin"))
            report = json.loads(done.stdout)
            self.assertEqual((done.returncode, report["whole_command"], report["reason"]),
                             (5, sr.REFUSED, "stage_not_original"))
            self.assertFalse(sentinel.exists())
            self.assertEqual(report["command"], refused)
            self.assertEqual(report["suite_rendered_command"]["command"], rendered)
            self.assertEqual(report["command_parity"]["first_differing_offset"], 0)
            self.assertNotIn("command_parity", sr.owner_replay(result))

    def test_replay_requires_each_requested_command_field(self):
        with TemporaryDirectory(dir=ev.HERE) as scratch:
            result = Path(scratch) / "UNIT_RESULT.json"
            inventory = Path(scratch) / "cmds.bin"
            inventory.write_bytes(DEFAULT_COMMAND.encode() + b"\0")
            for record, reason in (({"tests_cmd": OWNER_COMMAND}, "owner_command_absent"),
                                   ({"operator_tests_cmd": OWNER_COMMAND}, "tests_cmd_absent")):
                with self.subTest(reason=reason):
                    result.write_bytes(canonical(record))
                    with patch.object(sr, "replay") as replay:
                        with self.assertRaisesRegex(ev.Refusal, reason):
                            sr.owner_replay(result, inventory)
                    replay.assert_not_called()


if __name__ == "__main__":
    unittest.main()
