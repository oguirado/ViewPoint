# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the withheld replay and each rejecting control in offline scratch."""

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from copy import deepcopy
import ctypes
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
from shutil import copytree
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from demo.owned_workflow import capture, verifier
from ..fixture_build import isolated
from ..fixture_build.test_fixture_build import BASE_TRIAL, MUTANT_TRIAL, PUBLIC_KEYS, PUBLIC_PANELS
from ..fixture_spec import JournalPin, ReceiptPin, publish_spec, reopen_spec
from . import evidence as ev, runner
from .__main__ import main as cli_main
from .protocol import UNBOUND


MODULE = "re_factory.live_observe.fixture_diff"
HISTORICAL_RECEIPT_PIN = "4db5d5306c6fe131e742c025e785dac503c33f09f03d90297331640fae02fefd"
HISTORICAL_PLAN_PIN = "325e91af100ea8a5ed336abac855bc32276c879a44df1b901574545018b95f55"
B3_RECEIPT_PIN = "bd54c586196226ca6e0250b78892d55801337d02d3244ec826788c0713bd5ec3"
B3_PLAN_PIN = "fd00a2c499411328d774d98ebda491a96173d5859676f10e34ef9538affd872d"
PREVIOUS_PREPARATION = verifier.Trial(b".2b1b2b", ("Start", "Start", "Options", "Start",
                                                     "Details", "Start", "Options", "Start"))
PRIVATE_ADMISSION = verifier.Trial(b".2b1b3b", ("Start", "Start", "Options", "Start",
                                                  "Details", "Start", "Details", "Start"))
MUTANT_ADMISSION = verifier.Trial(PRIVATE_ADMISSION.inputs, ("Start", "Start", "Options", "Start",
                                                              "Details", "Start", "Options", "Start"))
WITHHELD = ".3..b3.b"
EXPECTED = ["Start", "Start", "Details", "Details", "Details",
            "Start", "Details", "Details", "Start"]
EXPECTED_MUTANT = {"input_index": 1, "occurrence": 2, "action": "3", "source_visible": "Start",
                   "original_visible": "Details", "reconstruction_visible": "Options"}


def read_json(path):
    return json.loads(path.read_bytes())


def cli(*args, env=None):
    return subprocess.run([sys.executable, "-B", "-m", MODULE, *map(str, args)],
                          env=env, capture_output=True, timeout=50, check=False)


def assert_cli_verify(case, bundle, receipt_pin, plan_pin, receipt_bytes, reason=None):
    """Reusable CLI readback: one bundle, both external pins and the exact expected bytes."""
    verify = cli("verify", "--out", bundle, "--receipt-sha256", receipt_pin,
                 "--plan-sha256", plan_pin)
    refused = (3, b"", f"INCOMPLETE: {reason}\n".encode())
    case.assertEqual((verify.returncode, verify.stdout, verify.stderr),
                     refused if reason else (0, receipt_bytes, b""))
    return verify


def admit(root, trial, source):
    root.mkdir()
    original, custody, spec = (root / name for name in ("original", "custody", "spec"))
    with patch.object(verifier.Trial, "issue", return_value=trial), patch.object(
        verifier, "build_archive", side_effect=lambda directory: capture.build_archive(directory, source=source)
    ):
        verifier.exercise(original, custody)
    original_pin = ev.digest((original / verifier.RECEIPT).read_bytes())
    parent = ReceiptPin(original, original_pin)
    journal = JournalPin(custody, ev.digest((custody / verifier.JOURNAL).read_bytes()), original_pin)
    pins = {"video": parent, "code": parent, "journal": journal}
    spec_pin = publish_spec(spec, "joined", **pins)
    assert reopen_spec(spec, spec_pin, "joined", **pins)["status"] == "OK"
    return original, original_pin, spec, spec_pin


class HistoricalBundleTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("B3_BUNDLE"), "original B3 handoff required")
    def test_original_b3_bundle_refuses_historical_pins(self):
        bundle = Path(os.environ["B3_BUNDLE"])
        authentic = cli("verify", "--out", bundle, "--receipt-sha256", B3_RECEIPT_PIN,
                        "--plan-sha256", B3_PLAN_PIN)
        self.assertEqual((authentic.returncode, authentic.stderr), (0, b""))
        self.assertEqual(ev.digest(authentic.stdout), B3_RECEIPT_PIN)

        historical = cli("verify", "--out", bundle, "--receipt-sha256", HISTORICAL_RECEIPT_PIN,
                         "--plan-sha256", HISTORICAL_PLAN_PIN)
        self.assertEqual((historical.returncode, historical.stdout, historical.stderr),
                         (3, b"", b"INCOMPLETE: fixture_pin_mismatch\n"))


class FixtureDifferentialTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory(dir=ev.HERE, prefix=".test-")
        cls.addClassCleanup(temporary.cleanup)
        root = Path(temporary.name)
        retained = os.getenv("REA_DIFF_RETAIN_DIR")
        cls._produce_fixture(root, Path(retained) if retained else root / "differential")
        if retained:
            print(f"Retained fixture differential [MEASURED] plan_sha256={cls.plan_pin} "
                  f"receipt_sha256={cls.receipt_pin}", flush=True)

    @classmethod
    def _produce_fixture(cls, root, destination):
        cls.root, cls.destination = root, destination
        # The public demo and builder stay read-only. This private branch alias
        # keeps the accepted renderer, visible panels and existing actions.
        public_source = capture.APPLICATION.read_text()
        baseline_source = public_source.replace('    ("Start", "2"): "Options",\n',
                                                '    ("Start", "2"): "Options",\n'
                                                '    ("Start", "3"): "Details",\n', 1)
        assert baseline_source != public_source
        baseline = cls.root / "baseline.py"
        baseline.write_text(baseline_source)
        original, original_pin, cls.clean_spec, cls.clean_pin = admit(
            cls.root / "baseline", PRIVATE_ADMISSION, baseline)
        mutant_source = cls.root / "mutant.py"
        mutant_source.write_text(baseline_source.replace('("Start", "3"): "Details"',
                                                        '("Start", "3"): "Options"', 1))
        cls.mutant_owned, _, cls.mutant_spec, cls.mutant_pin = admit(
            cls.root / "variant", MUTANT_ADMISSION, mutant_source)
        cls.compiler_inputs = {
            "clean": {"root": str(cls.clean_spec), "receipt_sha256": cls.clean_pin},
            "mutant": {"root": str(cls.mutant_spec), "receipt_sha256": cls.mutant_pin},
        }
        cls.original = original
        observed = read_json(original / capture.CAPTURE)
        plan = {
            "schema": ev.PLAN_SCHEMA, **ev.SCOPE, "original_receipt_sha256": original_pin,
            "actions": WITHHELD, "panels": EXPECTED, "reset_occurrences": [5, 8],
            "initial_bgra_sha256": observed["frames"][0]["bgra_sha256"],
            "visual_witnesses": {label: [list(rgb), title, controls]
                                 for label, (rgb, title, controls) in verifier.PANEL_PINS.items()},
            "tolerances": {"pixels": "byte_exact", "visible": "exact", "occurrences": "exact",
                           "terminal": "zero_exit_empty_stderr_and_reaped"},
            "expected_mutant": EXPECTED_MUTANT,
        }
        cls.draft = {"plan": plan, "compiler_inputs": cls.compiler_inputs}
        proposed, cls.frozen = cls.root / "proposed.json", cls.root / "frozen.json"
        proposed.write_bytes(ev.canonical(cls.draft))
        commit = cli("freeze", "--input", proposed, "--out", cls.frozen)
        assert commit.returncode == 0, commit.stderr.decode()
        cls.plan_pin, cls.plan = commit.stdout.decode().strip(), read_json(cls.frozen)
        # Exercise the accepted compiler with only its real mounts. Probe from the same
        # namespace as each compiler pass, while the custody path visibly exists outside.
        compiler_call = runner.compiler_call

        def prove_withdrawal(args, runtime, readonly, writable=()):
            hidden = tuple(map(str, (cls.frozen, original, cls.destination)))
            program = "import sys; from pathlib import Path; sys.exit(any(Path(p).exists() for p in sys.argv[1:]))"
            command = runner.isolated.command(("-c", program, *hidden), runtime=runtime,
                                                readonly=readonly, writable=writable)
            result = subprocess.run(command, capture_output=True, timeout=10, check=False)
            assert result.returncode == 0, result.stderr.decode()
            return compiler_call(args, runtime, readonly, writable)

        with patch.object(runner, "compiler_call", side_effect=prove_withdrawal) as compiler:
            cls.receipt_pin, cls.receipt = runner.exercise(
                cls.frozen, cls.plan_pin, original, cls.clean_spec, cls.clean_pin,
                cls.mutant_spec, cls.mutant_pin, cls.destination, mutant_owned_root=cls.mutant_owned)
        assert compiler.call_count == 4
        cls.files = {name: (cls.destination / name).read_bytes() for name in ev.member_names()}
        if cls.receipt["status"] != "OK":
            detail = {role: (ev.decode(cls.files[f"{role}.json"])["terminal"],
                             cls.files[f"{role}.stderr"].decode(errors="replace")) for role in ev.ARMS}
            raise AssertionError((detail, read_json(cls.destination / "clean.comparison.json")))

    def test_clean_replay_from_separate_processes_includes_repeat_resets_and_teardown(self):
        self.assertEqual(self.receipt["status"], "OK")
        self.assertEqual(self.receipt["withheld_journal"], "OK")
        self.assertEqual(self.receipt["comparisons"], {"clean": "OK", "mutant": "FAIL"})
        self.assertEqual(len(set(self.receipt["artifacts"].values())), len(ev.ARMS))
        expected_count = {"assigned": 8, "observed": 8, "cancelled": 0, "gap": 0,
                          "initial": "observed", "occurrences_observed": 9}
        self.assertEqual(self.receipt["accounting"], dict.fromkeys(ev.ARMS, expected_count))
        self.assertEqual(self.files["original.bgra"], self.files["clean.bgra"])
        self.assertEqual(len(self.files["original.bgra"]), 9 * ev.FRAME_BYTES)
        run_ids = set()
        for role in ev.ARMS:
            arm = ev.decode(self.files[f"{role}.json"])
            run_ids.add(arm["run_id"])
            self.assertEqual({key: arm["terminal"][key] for key in ("returncode", "reaped", "group_gone")},
                             {"returncode": 0, "reaped": True, "group_gone": True})
            self.assertEqual(self.files[f"{role}.stderr"], b"")
            self.assertEqual([row["repeat_of"] for row in arm["rows"]], [None, 0, None, 2, 3, None, None, 6, None])
            self.assertEqual([arm["rows"][index]["visible"] for index in self.plan["reset_occurrences"]],
                             ["Start", "Start"])
        self.assertEqual(len(run_ids), len(ev.ARMS))
        clean = read_json(self.destination / "clean.comparison.json")
        self.assertEqual((clean["status"], clean["first_difference"], clean["matching_prefix_occurrences"]),
                         ("OK", None, 9))

    def test_private_admissions_refuse_branch_credit_even_when_public_replay_omits_it(self):
        public_trials = (BASE_TRIAL, MUTANT_TRIAL, PREVIOUS_PREPARATION, verifier.Trial(PUBLIC_KEYS, PUBLIC_PANELS))
        coordinate = ("Start", "3")
        for trial in public_trials:
            self.assertNotIn(coordinate, set(zip(trial.panels[:-1], trial.inputs.decode(), strict=True)))
        for role, trial, destination in (("clean", PRIVATE_ADMISSION, "Details"),
                                         ("mutant", MUTANT_ADMISSION, "Options")):
            with self.subTest(role=role):
                spec = ev.decode(self.files[f"{role}.spec-body.json"])
                self.assertIn((*coordinate, destination),
                              {(fact["from"], fact["action"], fact["to"]) for fact in spec["static_facts"]["actions"]})
                expected_journal = ev.canonical({"inputs": trial.inputs.decode(), "panels": trial.panels})
                expected_coordinates = {(source, action) for source, action in
                                        zip(trial.panels[:-1], trial.inputs.decode(), strict=True) if action != "."}
                receipt_pin = self.compiler_inputs[role]["receipt_sha256"]
                self.assertEqual(self.plan["compiler_inputs"][role], {
                    "receipt_sha256": receipt_pin,
                    "spec_sha256": ev.digest(self.files[f"{role}.spec-body.json"]),
                    "journal_sha256": ev.digest(expected_journal),
                    "exposed_coordinates": [list(pair) for pair in sorted(expected_coordinates)],
                })
        branch = {"status": "AUSENTE", "acceptance": "OPEN", "reason": "compiler_input_exposure",
                  "coordinate": list(coordinate), "exposed_by": ["clean", "mutant"]}
        self.assertEqual(self.plan["withheld_branch"], branch)
        self.assertEqual(self.receipt["withheld_branch"], branch)

    def test_admitted_journal_refuses_at_freeze_even_when_mutant_destination_differs(self):
        data = deepcopy(self.draft)
        plan = data["plan"]
        plan.update(actions=MUTANT_ADMISSION.inputs.decode(), panels=list(MUTANT_ADMISSION.panels),
                    reset_occurrences=[3, 5, 7])
        plan["expected_mutant"].update(input_index=5, occurrence=6, original_visible="Options",
                                       reconstruction_visible="Details")
        draft, output = self.root / "seen-journal-draft.json", self.root / "seen-journal-plan.json"
        draft.write_bytes(ev.canonical(data))
        with self.assertRaisesRegex(ev.Refusal, "replay_journal_exposed_to_compiler"):
            ev.freeze(draft, output)
        self.assertFalse(output.exists())

    def test_freeze_refuses_a_missing_or_substituted_compiler_pin(self):
        draft, output = self.root / "wrong-input-draft.json", self.root / "wrong-input-plan.json"
        data = deepcopy(self.draft)
        del data["compiler_inputs"]["mutant"]
        draft.write_bytes(ev.canonical(data))
        with self.assertRaisesRegex(ev.Refusal, "compiler_inputs_required"):
            ev.freeze(draft, output)
        data["compiler_inputs"]["mutant"] = self.compiler_inputs["mutant"] | {"receipt_sha256": self.clean_pin}
        draft.write_bytes(ev.canonical(data))
        with self.assertRaisesRegex(ev.Refusal, "fixture_pin_mismatch"):
            ev.freeze(draft, output)
        self.assertFalse(output.exists())

    def test_changed_destination_is_exact_first_divergence_with_fail_receipt(self):
        pair = read_json(self.destination / "mutant.comparison.json")
        self.assertEqual((pair["status"], pair["rc"], pair["matching_prefix_occurrences"]), ("FAIL", 5, 2))
        self.assertDictEqual(self.plan["expected_mutant"],
                             {key: pair["first_difference"][key] for key in self.plan["expected_mutant"]})
        original = ev.decode(self.files["original.json"])["rows"]
        variant = ev.decode(self.files["mutant.json"])["rows"]
        self.assertEqual(original[:2], variant[:2])
        self.assertEqual(pair["matching_prefix_sha256"], ev.digest(ev.canonical(original[:2])))
        self.assertNotEqual(pair["first_difference"]["original_bgra_sha256"],
                            pair["first_difference"]["reconstruction_bgra_sha256"])
        self.assertNotEqual(ev.decode(self.files["clean.build.json"])["spec_sha256"],
                            ev.decode(self.files["mutant.build.json"])["spec_sha256"])

    def test_fresh_reader_recomputes_pins_receipt_and_scope(self):
        assert_cli_verify(self, self.destination, self.receipt_pin, self.plan_pin,
                          ev.canonical(self.receipt))
        self.assertEqual({key: self.receipt[key] for key in ev.SCOPE}, ev.SCOPE)
        with self.assertRaises(FileExistsError):
            ev.publish(self.destination, self.files, self.plan_pin)

    def test_historical_pins_refuse_fresh_fixture(self):
        self.assertNotEqual(self.receipt_pin, HISTORICAL_RECEIPT_PIN)
        self.assertNotEqual(self.plan_pin, HISTORICAL_PLAN_PIN)
        for receipt_pin, plan_pin, reason in (
            (HISTORICAL_RECEIPT_PIN, HISTORICAL_PLAN_PIN, "fixture_pin_mismatch"),
            (HISTORICAL_RECEIPT_PIN, self.plan_pin, "fixture_pin_mismatch"),
            (self.receipt_pin, HISTORICAL_PLAN_PIN, "fixture_plan_pin_mismatch"),
        ):
            with self.subTest(receipt_pin=receipt_pin, plan_pin=plan_pin):
                verify = cli("verify", "--out", self.destination, "--receipt-sha256", receipt_pin,
                             "--plan-sha256", plan_pin)
                self.assertEqual((verify.returncode, verify.stdout, verify.stderr),
                                 (3, b"", f"INCOMPLETE: {reason}\n".encode()))

    def test_historical_pins_require_a_bundle(self):
        missing = self.root / "missing-historical-bundle"
        verify = cli("verify", "--out", missing, "--receipt-sha256", HISTORICAL_RECEIPT_PIN,
                     "--plan-sha256", HISTORICAL_PLAN_PIN)
        self.assertEqual((verify.returncode, verify.stdout, verify.stderr),
                         (3, b"", b"INCOMPLETE: invalid_diff_evidence_directory\n"))
        self.assertFalse(missing.exists())

    def test_runner_and_reopen_refuse_resealed_plan_omitting_private_exposure(self):
        plan = deepcopy(self.plan)
        for role in ev.BUILD_ARMS:
            plan["compiler_inputs"][role]["exposed_coordinates"].remove(["Start", "3"])
        plan["withheld_branch"].update(status="PASS", acceptance="CLOSED", exposed_by=[])
        replay = self.root / "false-exposure"
        replay.mkdir()
        for path in self.destination.iterdir():
            (replay / path.name).write_bytes(path.read_bytes())
        raw_plan = ev.canonical(plan)
        plan_pin = ev.digest(raw_plan)
        forged_plan = replay / "plan.json"
        forged_plan.write_bytes(raw_plan)
        output = self.root / "false-exposure-output"
        with patch.object(runner, "verified_runtime") as launch:
            with self.assertRaisesRegex(ev.Refusal, "frozen_compiler_inputs_mismatch"):
                runner.exercise(forged_plan, plan_pin, self.original, self.clean_spec, self.clean_pin,
                                self.mutant_spec, self.mutant_pin, output, mutant_owned_root=self.mutant_owned)
        launch.assert_not_called()
        self.assertFalse(output.exists())

        receipt = deepcopy(self.receipt)
        receipt["withheld_branch"] = plan["withheld_branch"]
        receipt["plan_sha256"] = receipt["members"]["plan.json"] = plan_pin
        for role in ev.ARMS:
            path = replay / f"{role}.json"
            arm = read_json(path)
            arm["plan_sha256"] = plan_pin
            raw = ev.canonical(arm)
            path.write_bytes(raw)
            receipt["members"][path.name] = ev.digest(raw)
        raw_receipt = ev.canonical(receipt)
        (replay / "receipt.json").write_bytes(raw_receipt)
        with self.assertRaisesRegex(ev.Refusal, "frozen_compiler_inputs_mismatch"):
            ev.reopen(replay, ev.digest(raw_receipt), plan_pin)

    def test_branch_disposition_alone_is_refused_by_runner_and_both_readers(self):
        replay = copytree(self.destination, self.root / "false-branch-disposition")
        forged_plan = replay / "plan.json"
        plan = read_json(forged_plan)
        plan["withheld_branch"].update(status="PASS", acceptance="CLOSED", exposed_by=[])
        raw_plan = ev.canonical(plan)
        plan_pin = ev.digest(raw_plan)
        forged_plan.write_bytes(raw_plan)
        for role in ev.BUILD_ARMS:
            self.assertEqual(ev.canonical(ev.decode(raw_plan)["compiler_inputs"][role]),
                             ev.canonical(self.plan["compiler_inputs"][role]))

        receipt_path = replay / "receipt.json"
        receipt = read_json(receipt_path)
        receipt["withheld_branch"] = plan["withheld_branch"]
        receipt["plan_sha256"] = receipt["members"]["plan.json"] = plan_pin
        for role in ev.ARMS:
            arm_path = replay / f"{role}.json"
            arm = read_json(arm_path)
            arm["plan_sha256"] = plan_pin
            raw_arm = ev.canonical(arm)
            arm_path.write_bytes(raw_arm)
            receipt["members"][arm_path.name] = ev.digest(raw_arm)
        raw_receipt = ev.canonical(receipt)
        receipt_path.write_bytes(raw_receipt)
        receipt_pin = ev.digest(raw_receipt)

        reason = "frozen_branch_disposition_mismatch"
        output = self.root / "false-branch-output"
        with (patch.object(runner, "verified_runtime") as runtime,
              patch.object(runner, "build_arm") as build,
              patch.object(runner, "capture") as capture_arm):
            with self.assertRaisesRegex(ev.Refusal, f"^{reason}$"):
                runner.exercise(forged_plan, plan_pin, self.original, self.clean_spec, self.clean_pin,
                                self.mutant_spec, self.mutant_pin, output, mutant_owned_root=self.mutant_owned)
        for entrypoint in (runtime, build, capture_arm):
            entrypoint.assert_not_called()
        self.assertFalse(output.exists())

        with self.assertRaisesRegex(ev.Refusal, f"^{reason}$"):
            ev.reopen(replay, receipt_pin, plan_pin)
        verify = cli("verify", "--out", replay, "--plan-sha256", plan_pin, "--receipt-sha256", receipt_pin)
        self.assertEqual((verify.returncode, verify.stdout, verify.stderr),
                         (3, b"", f"INCOMPLETE: {reason}\n".encode()))

    def simulated_arm(self, mode):
        # Reuse captured fixture pixels. This transport emits one raster per action
        # except at the planted fault. It never enters the positive application path.
        original = self.destination / "original.bgra"
        program = self.root / "simulated_arm.py"
        program.write_text("""
from pathlib import Path
import sys
raw, size, mode = Path(sys.argv[1]).read_bytes(), int(sys.argv[2]), sys.argv[3]
frames = [raw[i:i+size] for i in range(0, len(raw), size)]
def send(frame):
    sys.stdout.buffer.write(frame)
    sys.stdout.buffer.flush()
send(frames[2] if mode == 'wrong_initial' else frames[0])
first = 1
if mode == 'early_repeat':
    try:
        send(frames[1])
    except ValueError:
        pass
    first = 2
for index in range(first, len(frames)):
    if not sys.stdin.buffer.read(1):
        break
    if mode == 'lost_repeat' and index == 1:
        break
    if mode == 'truncated' and index == 6:
        sys.stdout.buffer.write(frames[index][:100])
        break
    send(frames[index])
if mode == 'early_repeat':
    sys.__stdin__.buffer.read()
if mode == 'stderr_only':
    sys.stderr.write('teardown failed')
if mode == 'exit_only':
    sys.exit(7)
""")
        return runner.capture((sys.executable, "-IB", str(ev.HERE / "protocol.py"), str(program),
                               str(original), str(ev.FRAME_BYTES), mode),
                              self.plan, self.plan_pin, "clean", self.receipt["artifacts"]["clean"])

    def compare_replacement(self, observation):
        files = self.files | {"clean.json": ev.canonical(observation.ledger),
                              "clean.bgra": observation.pixels, "clean.stderr": observation.stderr}
        receipt, pairs = ev.make_receipt(files, self.plan_pin)
        self.assertEqual((receipt["status"], receipt["rc"]), ("FAIL", 5))
        clean = ev.decode(pairs["clean.comparison.json"])
        self.assertEqual((clean["status"], clean["rc"]), ("INCOMPLETE", 3))
        return clean["reasons"]["clean"]

    def test_lost_repeat_counts_gap_and_cancellations(self):
        observed = self.simulated_arm("lost_repeat")
        self.assertIn("lost_repeat", self.compare_replacement(observed))
        self.assertEqual(observed.ledger["accounting"],
                         {"assigned": 8, "observed": 0, "cancelled": 7, "gap": 1,
                          "initial": "observed", "occurrences_observed": 1})

    def test_repeat_emitted_ahead_of_action_cannot_fill_its_occurrence(self):
        observed = self.simulated_arm("early_repeat")
        self.assertIn("unbound_response", self.compare_replacement(observed))
        self.assertEqual(observed.ledger["bindings"]["responses"][1], UNBOUND.hex())
        self.assertEqual(observed.ledger["rows"][1]["state"], "gap")
        self.assertEqual(observed.ledger["accounting"]["cancelled"], len(WITHHELD) - 1)

    def test_readback_refuses_unbound_frame_with_matching_pixels(self):
        clean = ev.decode(self.files["clean.json"])
        clean["bindings"]["responses"][1] = clean["bindings"]["responses"][0]
        with self.assertRaisesRegex(ev.Refusal, "unbound_observed_frame"):
            ev.make_receipt(self.files | {"clean.json": ev.canonical(clean)}, self.plan_pin)

    def test_incomplete_journal_and_partial_frame_fail_closed(self):
        bad = deepcopy(self.plan)
        bad["actions"] = bad["actions"][:-1]
        with self.assertRaisesRegex(ev.Refusal, "incomplete_fixture_journal"):
            ev.validate_plan(bad)
        drop = ev.decode(self.files["clean.json"])
        del drop["rows"][1]
        with self.assertRaisesRegex(ev.Refusal, "incomplete_observation_journal"):
            ev.make_receipt(self.files | {"clean.json": ev.canonical(drop)}, self.plan_pin)
        partial = self.simulated_arm("truncated")
        self.assertIn("observation_gap", self.compare_replacement(partial))
        self.assertEqual(partial.ledger["terminal"]["trailing_bytes"], 100)
        self.assertEqual(partial.ledger["accounting"]["gap"], 1)
        self.assertEqual(partial.ledger["accounting"]["cancelled"], 2)

    def test_wrong_initial_cancels_without_dispatching(self):
        observed = self.simulated_arm("wrong_initial")
        self.assertIn("wrong_initial_state", self.compare_replacement(observed))
        self.assertEqual(observed.ledger["terminal"]["attempted"], 0)
        self.assertEqual(observed.ledger["accounting"]["cancelled"], len(WITHHELD))

    def test_stderr_with_zero_exit_blocks_matching_pixels(self):
        observed = self.simulated_arm("stderr_only")
        self.assertEqual(observed.pixels, self.files["original.bgra"])
        self.assertEqual(observed.ledger["terminal"]["returncode"], 0)
        self.assertEqual(observed.stderr, b"teardown failed")
        self.assertEqual(self.compare_replacement(observed), ["unclean_terminal"])

    def test_nonzero_exit_with_empty_stderr_blocks_matching_pixels(self):
        observed = self.simulated_arm("exit_only")
        self.assertEqual(observed.pixels, self.files["original.bgra"])
        self.assertEqual(observed.ledger["terminal"]["returncode"], 7)
        self.assertEqual(observed.stderr, b"")
        self.assertEqual(self.compare_replacement(observed), ["unclean_terminal"])

    def test_changed_plan_and_invented_verdict_fail_reopen(self):
        with self.assertRaisesRegex(ev.Refusal, "fixture_plan_pin_mismatch"):
            ev.reopen(self.destination, self.receipt_pin, "0" * 64)
        copy = self.root / "false-terminal"
        copy.mkdir()
        for path in self.destination.iterdir():
            (copy / path.name).write_bytes(path.read_bytes())
        replay = deepcopy(self.receipt)
        pair = read_json(copy / "mutant.comparison.json")
        pair.update(status="OK", rc=0)
        new_pair = ev.canonical(pair)
        (copy / "mutant.comparison.json").write_bytes(new_pair)
        replay["members"]["mutant.comparison.json"] = ev.digest(new_pair)
        replay["comparisons"]["mutant"] = "OK"
        altered = ev.canonical(replay)
        (copy / "receipt.json").write_bytes(altered)
        with self.assertRaisesRegex(ev.Refusal, "diff_receipt_replay_mismatch"):
            ev.reopen(copy, ev.digest(altered), self.plan_pin)

    def test_missing_receipt_and_changed_pixels_fail_reopen(self):
        copy = self.root / "uncommitted"
        copy.mkdir()
        for path in self.destination.iterdir():
            if path.name != "receipt.json":
                (copy / path.name).write_bytes(path.read_bytes())
        with self.assertRaises(FileNotFoundError):
            ev.reopen(copy, self.receipt_pin, self.plan_pin)
        (copy / "receipt.json").write_bytes(ev.canonical(self.receipt))
        raw = self.files["clean.bgra"]
        (copy / "clean.bgra").write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        with self.assertRaisesRegex(ev.Refusal, "fixture_pin_mismatch"):
            ev.reopen(copy, self.receipt_pin, self.plan_pin)

    def test_foreign_spec_refuses_before_build_or_output(self):
        output = self.root / "foreign"
        with patch.object(runner, "verified_runtime") as launch:
            with self.assertRaisesRegex(ev.Refusal, "spec_owned_lineage_mismatch"):
                runner.exercise(self.frozen, self.plan_pin, self.original, self.mutant_spec,
                                self.mutant_pin, self.clean_spec, self.clean_pin, output,
                                mutant_owned_root=self.mutant_owned)
        launch.assert_not_called()
        self.assertFalse(output.exists())

    def test_unrelated_admitted_mutant_with_same_diff_refuses_lineage(self):
        source = self.root / "unrelated.py"
        source.write_text((self.root / "mutant.py").read_text().replace(
            '("Start", "1"): "Details",\n    ("Start", "2"): "Options"',
            '("Start", "1"): "Options",\n    ("Start", "2"): "Details"', 1))
        trial = verifier.Trial(MUTANT_ADMISSION.inputs,
                               ("Start", "Start", "Details", "Start", "Options", "Start", "Options", "Start"))
        owned, _, spec, spec_pin = admit(self.root / "unrelated", trial, source)
        owned_path = owned / "receipt.json"
        archive = capture.archive_path(owned, read_json(owned_path)["archive_sha256"])
        output = self.root / "unrelated-output"
        with patch.object(runner, "verified_runtime") as launch:
            with self.assertRaisesRegex(ev.Refusal, "mutant_destination_lineage_mismatch"):
                runner.exercise(self.frozen, self.plan_pin, self.original, self.clean_spec, self.clean_pin,
                                spec, spec_pin, output, mutant_owned_root=owned)
        launch.assert_not_called()
        self.assertFalse(output.exists())

        # Build the unrelated spec separately to show that its replay alone
        # satisfies the differential, then present all its evidence at readback.
        work = self.root / "unrelated-build"
        work.mkdir()
        runtime = runner.verified_runtime(work)
        spec_receipt = (spec / "receipt.json").read_bytes()
        spec_body = (spec / "spec.json").read_bytes()
        spec_member_pin = ev.spec_member(spec_receipt)
        app, build = runner.build_arm(spec_body, spec_member_pin, work, runtime)
        artifact = ev.build_artifact(build, spec_member_pin)
        command = runner.isolated.command(("/fixture_observer.py", "/app.pyz"), runtime=runtime,
                                          readonly=((app, "/app.pyz"),
                                                    (ev.HERE / "protocol.py", "/fixture_observer.py")))
        unrelated = runner.capture(command, self.plan, self.plan_pin, "mutant", artifact)
        self.assertEqual(unrelated.pixels, self.files["mutant.bgra"])
        observations = {
            role: ev.Observation(ev.decode(self.files[f"{role}.json"]), self.files[f"{role}.bgra"],
                                 self.files[f"{role}.stderr"])
            for role in ("original", "clean")
        } | {"mutant": unrelated}
        artifacts = self.receipt["artifacts"] | {"mutant": artifact}
        comparisons, accepted = ev.evaluate(self.plan, self.plan_pin, observations, artifacts)
        self.assertTrue(accepted)

        files = self.files | {"mutant.spec.json": spec_receipt, "mutant.spec-body.json": spec_body,
                              "mutant.owned.json": owned_path.read_bytes(), "mutant.owned.pyz": archive.read_bytes(),
                              "mutant.build.json": build, "mutant.json": ev.canonical(unrelated.ledger),
                              "mutant.bgra": unrelated.pixels, "mutant.stderr": unrelated.stderr}
        files.update({f"{role}.comparison.json": ev.canonical(pair) for role, pair in comparisons.items()})
        replay_dir = self.root / "unrelated-retained"
        replay_dir.mkdir()
        for name, raw in files.items():
            (replay_dir / name).write_bytes(raw)
        replay = self.receipt | {"artifacts": artifacts, "members": {name: ev.digest(raw) for name, raw in files.items()}}
        raw_receipt = ev.canonical(replay)
        (replay_dir / "receipt.json").write_bytes(raw_receipt)
        with self.assertRaisesRegex(ev.Refusal, "mutant_destination_lineage_mismatch"):
            ev.reopen(replay_dir, ev.digest(raw_receipt), self.plan_pin)

    def test_wrong_preregistered_delta_cannot_pass(self):
        plan = deepcopy(self.plan)
        plan["expected_mutant"].update(input_index=5, occurrence=6)
        files = self.files | {"plan.json": ev.canonical(plan)}
        pin = ev.digest(files["plan.json"])
        for role in ev.ARMS:
            arm = ev.decode(files[f"{role}.json"])
            arm["plan_sha256"] = pin
            files[f"{role}.json"] = ev.canonical(arm)
        self.assertEqual(ev.make_receipt(files, pin)[0]["status"], "FAIL")

    def test_live_is_parked(self):
        live = cli("live")
        self.assertEqual((live.returncode, live.stdout, live.stderr),
                         (3, b"", b"LIVE_EXECUTION_PARKED: live admission AUSENTE\n"))


def produce_transfer(scratch, destination):
    """Run the fixture producer without starting another test suite."""
    bundle = ev.write_destination(scratch / "differential")
    destination = ev.write_destination(destination)
    # The suite is the scoped namespace's init. Let the producer adopt its own
    # launcher descendants so the accepted runner can reap each arm's group.
    pr_set_child_subreaper = 36  # <linux/prctl.h>
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    prctl.argtypes = (ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong)
    if prctl(pr_set_child_subreaper, 1, 0, 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    fixture = FixtureDifferentialTest
    fixture._produce_fixture(bundle.parent, bundle)
    copytree(bundle, destination)
    sys.stdout.buffer.write(ev.canonical({"receipt_sha256": fixture.receipt_pin,
                                          "plan_sha256": fixture.plan_pin}))


@contextmanager
def received_fixture():
    with TemporaryDirectory(dir=ev.HERE, prefix=".receiver-") as transfer:
        bundle = Path(transfer) / "bundle"
        with TemporaryDirectory(dir=ev.HERE, prefix=".producer-") as scratch:
            production = subprocess.run(
                [sys.executable, "-B", "-m", f"{MODULE}.test_fixture_diff", scratch, str(bundle)],
                env=os.environ | {"TMPDIR": scratch},
                capture_output=True, timeout=100, check=False,
            )
            if production.returncode != 0:
                raise AssertionError((production.returncode, production.stderr.decode(errors="replace")))
        if os.path.lexists(scratch):
            raise AssertionError(f"Producer scratch survived cleanup: {scratch}")
        pins = ev.decode(production.stdout)
        ev.require(pins.keys() == {"receipt_sha256", "plan_sha256"} and all(map(ev.is_pin, pins.values())),
                   "invalid_fixture_transfer_pins")
        relocated = bundle.rename(bundle.with_name("relocated-bundle"))
        yield relocated, pins["receipt_sha256"], pins["plan_sha256"]


class ReceiverAfterProducerExitTest(unittest.TestCase):
    def test_relocated_bundle_reopens_with_exact_refusals(self):
        with received_fixture() as (bundle, receipt_pin, plan_pin):
            accepted = (bundle / "receipt.json").read_bytes()
            reopened = assert_cli_verify(self, bundle, receipt_pin, plan_pin, accepted)
            self.assertEqual(ev.digest(reopened.stdout), receipt_pin)
            receipt = ev.decode(reopened.stdout)
            self.assertEqual((receipt["status"], receipt["rc"], receipt["plan_sha256"]),
                             ("OK", 0, plan_pin))
            self.assertEqual(receipt["comparisons"], {"clean": "OK", "mutant": "FAIL"})
            self.assertEqual(receipt["withheld_journal"], "OK")
            self.assertEqual(receipt["withheld_branch"], {
                "status": "AUSENTE", "acceptance": "OPEN", "reason": "compiler_input_exposure",
                "coordinate": ["Start", "3"], "exposed_by": ["clean", "mutant"],
            })

            plan = read_json(bundle / "plan.json")
            clean = read_json(bundle / "clean.comparison.json")
            mutant = read_json(bundle / "mutant.comparison.json")
            self.assertEqual((clean["status"], clean["rc"], clean["first_difference"],
                              clean["matching_prefix_occurrences"]), ("OK", 0, None, 9))
            self.assertEqual((mutant["status"], mutant["rc"], mutant["matching_prefix_occurrences"]),
                             ("FAIL", 5, 2))
            self.assertEqual(plan["expected_mutant"], EXPECTED_MUTANT)
            first = mutant["first_difference"]
            self.assertEqual({key: first[key] for key in EXPECTED_MUTANT}, EXPECTED_MUTANT)
            self.assertNotEqual(first["original_bgra_sha256"], first["reconstruction_bgra_sha256"])

            expected_order = list(zip(range(9), [None, *WITHHELD],
                                      [None, 0, None, 2, 3, None, None, 6, None], strict=True))
            for role in ev.ARMS:
                with self.subTest(role=role):
                    arm = read_json(bundle / f"{role}.json")
                    self.assertEqual([(row["occurrence"], row["action"], row["repeat_of"])
                                      for row in arm["rows"]], expected_order)
                    terminal = arm["terminal"]
                    self.assertEqual((terminal["returncode"], terminal["reaped"], terminal["group_gone"]),
                                     (0, True, True))
                    self.assertEqual((bundle / f"{role}.stderr").read_bytes(), b"")

            absent = bundle.parent / "absent-member"
            copytree(bundle, absent)
            (absent / "clean.bgra").unlink()
            assert_cli_verify(self, absent, receipt_pin, plan_pin, accepted,
                              reason="unexpected_diff_evidence_members")

            flipped = bundle.parent / "flipped-byte"
            copytree(bundle, flipped)
            raw = (flipped / "clean.bgra").read_bytes()
            (flipped / "clean.bgra").write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
            assert_cli_verify(self, flipped, receipt_pin, plan_pin, accepted, reason="fixture_pin_mismatch")

            substituted = bundle.parent / "distinct-plan-pin"
            copytree(bundle, substituted)
            substitute = ev.digest(b"distinct valid plan pin for the private copy")
            self.assertNotIn(substitute, (receipt_pin, plan_pin))
            assert_cli_verify(self, substituted, receipt_pin, substitute, accepted,
                              reason="fixture_plan_pin_mismatch")
        self.assertFalse(os.path.lexists(bundle.parent))

    def test_failed_producer_cleans_both_directories(self):
        directories = []

        def fail(command, **kwargs):
            producer, bundle = map(Path, command[-2:])
            receiver = bundle.parent
            self.assertEqual((producer.parent, receiver.parent), (ev.HERE, ev.HERE))
            self.assertNotEqual(producer, receiver)
            self.assertEqual(kwargs["timeout"], 100)
            directories.extend((producer, receiver))
            (producer / "partial").touch()
            bundle.mkdir()
            return subprocess.CompletedProcess(command, 1, b"", b"fixture producer failed")

        with patch.object(subprocess, "run", side_effect=fail) as launch:
            with self.assertRaisesRegex(AssertionError, "fixture producer failed"):
                with received_fixture():
                    self.fail("A failed producer admitted the receiver")
            launch.assert_called_once()
        self.assertEqual(len(directories), 2)
        for path in directories:
            self.assertFalse(os.path.lexists(path))


class ReceiverCleanBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle, cls.receipt_pin, cls.plan_pin = cls.enterClassContext(received_fixture())

    def args(self, destination, *, receipt_pin=None, plan_pin=None, bundle=None):
        return ("clean-build", "--bundle", str(bundle or self.bundle),
                "--receipt-sha256", receipt_pin or self.receipt_pin,
                "--plan-sha256", plan_pin or self.plan_pin, "--out", str(destination))

    def in_process(self, args):
        stderr = StringIO()
        with (BytesIO() as raw, TextIOWrapper(raw, encoding="utf-8", write_through=True) as stdout,
              patch.object(sys, "argv", [MODULE, *args]), redirect_stdout(stdout), redirect_stderr(stderr)):
            rc = cli_main()
            return rc, raw.getvalue(), stderr.getvalue().encode()

    def assert_refusal(self, result, reason):
        self.assertEqual(result, (3, b"", f"INCOMPLETE: {reason}\n".encode()))

    def replay_args(self, plan_pin):
        return ("replay-clean", "--bundle", str(self.bundle), "--receipt-sha256", self.receipt_pin,
                "--plan-sha256", plan_pin)

    @contextmanager
    def replay_preserves_bundle(self):
        members = {path.name: path.read_bytes() for path in self.bundle.iterdir()}
        scratch = set(ev.HERE.glob(".replay-clean-*"))
        try:
            yield
        finally:
            self.assertEqual({path.name: path.read_bytes() for path in self.bundle.iterdir()}, members)
            self.assertEqual(set(ev.HERE.glob(".replay-clean-*")), scratch)

    def assert_journal_report(self, result, status, rc):
        exit_code, stdout, stderr = result
        self.assertEqual((exit_code, stderr), (rc, b""), stdout.decode(errors="replace"))
        report = ev.decode(stdout)
        comparison = report["comparison"]
        self.assertEqual((report["status"], report["rc"]), (status, rc))
        self.assertEqual((comparison["role"], comparison["status"], comparison["rc"]), ("clean", status, rc))
        self.assertEqual(report["first_difference"], comparison["first_difference"])
        self.assertEqual(report["live_admission"], "AUSENTE")
        retained = read_json(self.bundle / "receipt.json")
        self.assertEqual(report["withheld_branch"], retained["withheld_branch"])
        original = read_json(self.bundle / "original.json")
        self.assertEqual(report["terminal"], original["terminal"])
        counts = {"assigned": 8, "observed": 8, "cancelled": 0, "gap": 0,
                  "initial": "observed", "occurrences_observed": 9}
        self.assertEqual({key: report[key] for key in counts}, counts)
        original_id, candidate_id = comparison["run_ids"]
        self.assertEqual(original_id, original["run_id"])
        self.assertNotIn(candidate_id, (original_id, read_json(self.bundle / "clean.json")["run_id"]))
        return report

    def test_replay_clean_cli_rebuilds_and_replays_the_relocated_journal(self):
        env = os.environ | {"TMPDIR": str(ev.HERE.parent)}
        with self.replay_preserves_bundle():
            result = cli(*self.replay_args(self.plan_pin), env=env)
        report = self.assert_journal_report((result.returncode, result.stdout, result.stderr), "OK", 0)
        self.assertIsNone(report["first_difference"])
        self.assertEqual(report["comparison"]["matching_prefix_occurrences"], 9)
        self.assertEqual(report["comparison"]["reasons"], {"original": [], "clean": []})
        self.assertEqual(report["withheld_journal"], "OK")

    def test_replay_clean_cli_refuses_foreign_plan_before_build_or_capture(self):
        env = os.environ | {"TMPDIR": str(ev.HERE.parent)}
        foreign_pin = ev.digest(b"foreign receiver journal plan")
        self.assertNotEqual(foreign_pin, self.plan_pin)
        args = self.replay_args(foreign_pin)
        reason = "fixture_plan_pin_mismatch"
        with self.replay_preserves_bundle():
            result = cli(*args, env=env)
            self.assert_refusal((result.returncode, result.stdout, result.stderr), reason)
            with (patch.object(runner, "TemporaryDirectory") as scratch,
                  patch.object(runner, "verified_runtime") as runtime,
                  patch.object(runner, "build_arm") as build,
                  patch.object(runner, "capture") as capture_spy):
                self.assert_refusal(self.in_process(args), reason)
                scratch.assert_not_called()
                runtime.assert_not_called()
                build.assert_not_called()
                capture_spy.assert_not_called()

    def test_replay_clean_cli_reports_the_rebuilt_mutant_as_incomplete(self):
        receipt = ev.reopen(self.bundle, self.receipt_pin, self.plan_pin)
        _, plan = ev.load_plan(self.bundle / "plan.json", self.plan_pin)
        with TemporaryDirectory(dir=self.bundle.parent, prefix=".journal-mutant-") as directory:
            scratch = Path(directory)
            runtime = runner.verified_runtime(scratch)
            mutant = self.rebuild_mutant(receipt, scratch, runtime)
            observed = runner.capture_replay_candidate(mutant, runtime, plan, self.plan_pin,
                                                       receipt["artifacts"]["mutant"])

        with (self.replay_preserves_bundle(),
              patch.object(runner, "capture_replay_candidate", return_value=observed) as seam):
            result = self.in_process(self.replay_args(self.plan_pin))
            seam.assert_called_once()
            executable, _, _, _, artifact = seam.call_args.args
            self.assertEqual(artifact, receipt["artifacts"]["clean"])
            self.assertEqual(executable.parents[2], ev.HERE)
            self.assertTrue(executable.parents[1].name.startswith(".replay-clean-"))

        report = self.assert_journal_report(result, "INCOMPLETE", 3)
        self.assertEqual(report["comparison"]["reasons"], {"original": [], "clean": ["unexpected_visible_output"]})
        self.assertEqual(report["comparison"]["matching_prefix_occurrences"], EXPECTED_MUTANT["occurrence"])
        first = report["first_difference"]
        self.assertEqual({key: first[key] for key in EXPECTED_MUTANT}, EXPECTED_MUTANT)
        self.assertEqual(first, read_json(self.bundle / "mutant.comparison.json")["first_difference"])
        self.assertEqual(report["withheld_journal"], "FAIL")

    def test_fresh_cli_clean_build_verifies_delivered_bytes(self):
        destination = self.bundle.parent / "clean-build"
        diff = ev.decode((self.bundle / "receipt.json").read_bytes())
        retained = (self.bundle / "clean.build.json").read_bytes()
        build_pin = diff["members"]["clean.build.json"]
        expected = (0, f"{build_pin}\n".encode(), b"")
        original_members = {path.name for path in self.bundle.iterdir()}
        result = cli(*self.args(destination))
        self.assertEqual((result.returncode, result.stdout, result.stderr), expected)
        self.assertEqual({path.name for path in destination.iterdir()}, {"source", "app.pyz", "receipt.json"})
        source = destination / "source"
        self.assertEqual({path.name for path in source.iterdir()}, {"__main__.py", "font.py", "model.py"})
        for directory in (destination, source):
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        for path in (destination / "app.pyz", destination / "receipt.json", *source.iterdir()):
            self.assertTrue(stat.S_ISREG(path.lstat().st_mode))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual((destination / "receipt.json").read_bytes(), retained)
        self.assertEqual(ev.digest(retained), build_pin)
        self.assertEqual(ev.digest((destination / "app.pyz").read_bytes()), diff["artifacts"]["clean"])
        self.assertEqual({path.name for path in self.bundle.iterdir()}, original_members)

        with TemporaryDirectory(dir=self.bundle.parent) as directory:
            runtime = runner.verified_runtime(Path(directory))
            mounts = isolated.compiler_mounts(isolated.HERE, self.bundle / "clean.spec-body.json")
            argv = isolated.command(
                ("/builder/build.py", "verify", "--mode", "joined", "--spec", "/admitted.json",
                 "--spec-sha256", diff["members"]["clean.spec-body.json"], "--out", "/bundle",
                 "--receipt-sha256", build_pin),
                runtime=runtime, readonly=(*mounts, (destination, "/bundle")),
            )
            verified = subprocess.run(argv, capture_output=True, timeout=30, check=False)
        self.assertEqual((verified.returncode, verified.stdout, verified.stderr), expected)

    def rebuild_mutant(self, receipt, scratch, runtime):
        members = receipt["members"]
        spec_pin = members["mutant.spec-body.json"]
        spec = ev.read(self.bundle / "mutant.spec-body.json", pin=spec_pin)
        retained = ev.read(self.bundle / "mutant.build.json", pin=members["mutant.build.json"])
        executable, build_receipt = runner.build_arm(spec, spec_pin, scratch, runtime)
        ev.require(build_receipt == retained, "mutant_build_receipt_mismatch")
        ev.require(ev.digest(ev.read(executable)) == receipt["artifacts"]["mutant"],
                   "mutant_build_archive_mismatch")
        return executable

    def test_delivered_archives_replay_after_producer_exit(self):
        receipt = ev.reopen(self.bundle, self.receipt_pin, self.plan_pin)
        self.assertEqual((receipt["status"], receipt["rc"]), ("OK", 0))
        artifacts = receipt["artifacts"]
        _, plan = ev.load_plan(self.bundle / "plan.json", self.plan_pin)
        self.assertEqual(plan["actions"], WITHHELD)
        self.assertEqual(plan["reset_occurrences"], [5, 8])

        members = receipt["members"]
        original = ev.Observation(
            ev.decode(ev.read(self.bundle / "original.json", pin=members["original.json"])),
            ev.read(self.bundle / "original.bgra", ev.MAX_PIXELS, members["original.bgra"]),
            ev.read(self.bundle / "original.stderr", ev.MAX_STDERR, members["original.stderr"]),
        )
        observations = {"original": original}
        with TemporaryDirectory(dir=self.bundle.parent, prefix=".delivered-replay-") as directory:
            scratch = Path(directory)
            destination = scratch / "clean"
            result = cli(*self.args(destination))
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (0, f'{members["clean.build.json"]}\n'.encode(), b""))
            ev.read(destination / "receipt.json", pin=members["clean.build.json"])
            clean = destination / "app.pyz"
            ev.read(clean, pin=artifacts["clean"])

            runtime = runner.verified_runtime(scratch)
            mutant_scratch = scratch / "mutant"
            mutant_scratch.mkdir(mode=0o700)
            mutant = self.rebuild_mutant(receipt, mutant_scratch, runtime)
            for role, executable in (("clean", clean), ("mutant", mutant)):
                argv = isolated.command(
                    ("/fixture_observer.py", "/app.pyz"), runtime=runtime,
                    readonly=((executable, "/app.pyz"),
                              (ev.HERE / "protocol.py", "/fixture_observer.py")),
                )
                observations[role] = runner.capture(argv, plan, self.plan_pin, role, artifacts[role])

        comparisons, accepted = ev.evaluate(plan, self.plan_pin, observations, artifacts)
        clean_comparison, mutant_comparison = comparisons["clean"], comparisons["mutant"]
        self.assertTrue(accepted, comparisons)
        self.assertEqual((clean_comparison["status"], clean_comparison["rc"],
                          clean_comparison["first_difference"],
                          clean_comparison["matching_prefix_occurrences"]), ("OK", 0, None, 9))
        self.assertEqual((mutant_comparison["status"], mutant_comparison["rc"],
                          mutant_comparison["matching_prefix_occurrences"]), ("FAIL", 5, 2))
        first = mutant_comparison["first_difference"]
        self.assertEqual({key: first[key] for key in EXPECTED_MUTANT}, EXPECTED_MUTANT)
        self.assertNotEqual(first["original_bgra_sha256"], first["reconstruction_bgra_sha256"])
        self.assertTrue(observations["clean"].pixels == original.pixels,
                        "delivered clean pixels differ from the pinned original")

        expected_count = {"assigned": 8, "observed": 8, "cancelled": 0, "gap": 0,
                          "initial": "observed", "occurrences_observed": 9}
        expected_order = list(zip(range(9), [None, *WITHHELD],
                                  [None, 0, None, 2, 3, None, None, 6, None], strict=True))
        initial = original.pixels[:ev.FRAME_BYTES]
        for role, observation in observations.items():
            with self.subTest(role=role):
                ledger = observation.ledger
                self.assertEqual([(row["occurrence"], row["action"], row["repeat_of"])
                                  for row in ledger["rows"]], expected_order)
                self.assertEqual(ledger["accounting"], expected_count)
                self.assertEqual(ledger["accounting"], receipt["accounting"][role])
                self.assertEqual(ledger["terminal"], original.ledger["terminal"])
                self.assertEqual((ledger["terminal"]["attempted"], observation.stderr), (8, b""))
                self.assertEqual(ev.digest(observation.pixels), members[f"{role}.bgra"])
                for occurrence in plan["reset_occurrences"]:
                    start = occurrence * ev.FRAME_BYTES
                    self.assertTrue(observation.pixels[start:start + ev.FRAME_BYTES] == initial)

        reopened = assert_cli_verify(self, self.bundle, self.receipt_pin, self.plan_pin,
                                     ev.canonical(receipt))
        reopened_receipt = ev.decode(reopened.stdout)
        self.assertEqual(reopened_receipt["withheld_journal"], "OK")
        self.assertEqual(reopened_receipt["withheld_branch"], {
            "status": "AUSENTE", "acceptance": "OPEN", "reason": "compiler_input_exposure",
            "coordinate": ["Start", "3"], "exposed_by": ["clean", "mutant"],
        })
        self.assertEqual(reopened_receipt["live_admission"], "AUSENTE")

    def test_mutant_rebuild_rejects_changed_receipt_and_owned_archive(self):
        receipt = ev.reopen(self.bundle, self.receipt_pin, self.plan_pin)
        retained = ev.read(self.bundle / "mutant.build.json", pin=receipt["members"]["mutant.build.json"])
        owned = self.bundle / "mutant.owned.pyz"
        self.assertNotEqual(ev.digest(ev.read(owned, ev.MAX_OWNED)), receipt["artifacts"]["mutant"])
        with TemporaryDirectory(dir=self.bundle.parent, prefix=".mutant-control-") as directory:
            scratch = Path(directory)
            runtime = runner.verified_runtime(scratch)
            rebuilt = self.rebuild_mutant(receipt, scratch, runtime)
            for executable, generated_receipt, reason in (
                (rebuilt, retained + b" ", "mutant_build_receipt_mismatch"),
                (owned, retained, "mutant_build_archive_mismatch"),
            ):
                with self.subTest(reason=reason), patch.object(
                    runner, "build_arm", return_value=(executable, generated_receipt)
                ):
                    with self.assertRaisesRegex(ev.Refusal, f"^{reason}$"):
                        self.rebuild_mutant(receipt, scratch, runtime)

    def test_wrong_pins_and_existing_destination_refuse_before_build(self):
        destination = self.bundle.parent / "never-created"
        existing = self.bundle.parent / "already-present"
        existing.mkdir()
        sentinel = existing / "sentinel"
        sentinel.write_bytes(b"keep this")
        wrong_pin = ev.digest(b"foreign evidence pin")
        for args, reason in (
            (self.args(destination, plan_pin=wrong_pin), "fixture_plan_pin_mismatch"),
            (self.args(destination, receipt_pin=wrong_pin), "fixture_pin_mismatch"),
            (self.args(existing), "diff_destination_exists"),
        ):
            with self.subTest(reason=reason):
                result = cli(*args)
                self.assert_refusal((result.returncode, result.stdout, result.stderr), reason)
                with (patch.object(runner, "verified_runtime") as runtime,
                      patch.object(runner, "build_arm") as build):
                    self.assert_refusal(self.in_process(args), reason)
                    runtime.assert_not_called()
                    build.assert_not_called()
                self.assertFalse(os.path.lexists(destination))
                self.assertEqual(list(existing.iterdir()), [sentinel])
                self.assertEqual(sentinel.read_bytes(), b"keep this")

    def test_destination_inside_bundle_refuses_without_changing_evidence(self):
        with TemporaryDirectory(dir=self.bundle.parent) as directory:
            bundle = Path(directory) / "bundle"
            copytree(self.bundle, bundle)
            members = {path.name for path in bundle.iterdir()}
            receipt = (bundle / "receipt.json").read_bytes()
            args = self.args(bundle / "new", bundle=bundle)
            reason = "diff_destination_inside_bundle"

            result = cli(*args)
            self.assert_refusal((result.returncode, result.stdout, result.stderr), reason)
            self.assertEqual({path.name for path in bundle.iterdir()}, members)
            assert_cli_verify(self, bundle, self.receipt_pin, self.plan_pin, receipt)

            with (patch.object(runner, "TemporaryDirectory") as scratch,
                  patch.object(runner, "verified_runtime") as runtime,
                  patch.object(runner, "build_arm") as build):
                self.assert_refusal(self.in_process(args), reason)
                scratch.assert_not_called()
                runtime.assert_not_called()
                build.assert_not_called()

    def test_member_changes_after_reopen_refuse_before_build(self):
        with TemporaryDirectory(dir=self.bundle.parent) as directory:
            root = Path(directory)
            for name in ("clean.spec-body.json", "clean.build.json"):
                with self.subTest(member=name):
                    bundle = root / name
                    copytree(self.bundle, bundle)
                    destination = bundle / "unpublished"
                    member = bundle / name
                    reopen = ev.reopen

                    def change_member(*args):
                        reopened = reopen(*args)
                        member.write_bytes(member.read_bytes() + b"\n")
                        return reopened

                    with (patch.object(ev, "reopen", side_effect=change_member) as gate,
                          patch.object(runner, "verified_runtime") as runtime,
                          patch.object(runner, "build_arm") as build):
                        self.assert_refusal(self.in_process(self.args(destination, bundle=bundle)),
                                            "fixture_pin_mismatch")
                        gate.assert_called_once_with(bundle, self.receipt_pin, self.plan_pin)
                        runtime.assert_not_called()
                        build.assert_not_called()
                    self.assertFalse(os.path.lexists(destination))

    def test_reopened_failed_diff_refuses_before_build(self):
        with TemporaryDirectory(dir=self.bundle.parent) as directory:
            root = Path(directory)
            files = {name: (self.bundle / name).read_bytes() for name in ev.member_names()}
            plan = ev.decode(files["plan.json"])
            plan["expected_mutant"].update(input_index=5, occurrence=6)
            files["plan.json"] = ev.canonical(plan)
            plan_pin = ev.digest(files["plan.json"])
            for role in ev.ARMS:
                name = f"{role}.json"
                arm = ev.decode(files[name])
                arm["plan_sha256"] = plan_pin
                files[name] = ev.canonical(arm)
            bundle, destination = root / "diff", root / "unpublished"
            receipt_pin, receipt = ev.publish(bundle, files, plan_pin)
            self.assertEqual((receipt["status"], receipt["rc"]), ("FAIL", 5))
            with (patch.object(ev, "reopen", wraps=ev.reopen) as gate,
                  patch.object(runner, "verified_runtime") as runtime,
                  patch.object(runner, "build_arm") as build):
                self.assert_refusal(self.in_process(self.args(destination, bundle=bundle,
                                                               receipt_pin=receipt_pin, plan_pin=plan_pin)),
                                    "diff_receipt_not_accepted")
                gate.assert_called_once_with(bundle, receipt_pin, plan_pin)
                runtime.assert_not_called()
                build.assert_not_called()
            self.assertFalse(os.path.lexists(destination))

    def test_changed_generated_receipt_or_archive_refuses_after_reopen(self):
        retained = (self.bundle / "clean.build.json").read_bytes()
        artifact_pin = ev.decode((self.bundle / "receipt.json").read_bytes())["artifacts"]["clean"]
        build_arm = runner.build_arm
        for member in ("receipt", "archive"):
            with self.subTest(member=member):
                destination = self.bundle.parent / f"unpublished-{member}"
                initial = set(destination.parent.iterdir())

                def change_output(*args):
                    gate.assert_called_once_with(self.bundle, self.receipt_pin, self.plan_pin)
                    archive, receipt = build_arm(*args)
                    self.assertEqual(receipt, retained)
                    self.assertEqual(ev.digest(archive.read_bytes()), artifact_pin)
                    if member == "receipt":
                        return archive, receipt + b"\n"
                    archive.write_bytes(archive.read_bytes() + b"\n")
                    return archive, receipt

                with (patch.object(ev, "reopen", wraps=ev.reopen) as gate,
                      patch.object(runner, "build_arm", side_effect=change_output) as build):
                    self.assert_refusal(self.in_process(self.args(destination)),
                                        f"clean_build_{member}_mismatch")
                    build.assert_called_once()
                self.assertFalse(os.path.lexists(destination))
                self.assertEqual(set(destination.parent.iterdir()), initial)

    def test_late_empty_destination_survives_publication(self):
        destination = self.bundle.parent / "late-destination"
        initial = set(destination.parent.iterdir())
        publish = runner.publish_directory
        claimed = []

        def claim(staged, target):
            self.assertEqual(target, destination)
            self.assertFalse(os.path.lexists(target))
            destination.mkdir()
            claimed.append(destination.stat().st_ino)
            publish(staged, target)

        with patch.object(runner, "publish_directory", side_effect=claim):
            self.assert_refusal(self.in_process(self.args(destination)), "diff_destination_exists")
        self.assertEqual(claimed, [destination.stat().st_ino])
        self.assertEqual(list(destination.iterdir()), [])
        self.assertEqual(set(destination.parent.iterdir()), initial | {destination})

    def test_partial_staging_is_removed_on_write_failure(self):
        destination = self.bundle.parent / "failed-stage"
        initial = set(destination.parent.iterdir())
        write = ev.write_private

        def fail_receipt(path, data):
            if path.name == "receipt.json":
                self.assertEqual({entry.name for entry in path.parent.iterdir()}, {"source", "app.pyz"})
                self.assertFalse(os.path.lexists(destination))
                raise OSError("fixture staged receipt write failed")
            write(path, data)

        with patch.object(ev, "write_private", side_effect=fail_receipt):
            self.assert_refusal(self.in_process(self.args(destination)), "fixture staged receipt write failed")
        self.assertFalse(os.path.lexists(destination))
        self.assertEqual(set(destination.parent.iterdir()), initial)


if __name__ == "__main__":
    produce_transfer(*map(Path, sys.argv[1:]))
