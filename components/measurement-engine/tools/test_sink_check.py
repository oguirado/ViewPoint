"""Fixture and mutation tests for the isolated sink checker CLI.

Run with `python3.11 -I tools/test_sink_check.py` inside the unit's systemd scope.
"""

import base64
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parent
FIXTURES = TOOLS / "sink_fixtures"
CHECKER = TOOLS / "sink_check.py"
BAD_CODES = {
    "CENSORED_REASON", "CLOCK_INVALID", "CORR_EMPTY", "CORR_KEY", "CORR_LANE",
    "CORR_POSITION", "CORR_TYPE", "CORR_VALUE", "COUNTER_DECREASE", "DERIVED_FIELD",
    "HOME_PATH", "JSON_INVALID", "JSON_NONCANONICAL", "JSON_NONFINITE", "KEY_LIKE",
    "KIND_UNKNOWN", "MANIFEST_ENV", "MANIFEST_FIELDS", "MANIFEST_FILES",
    "MANIFEST_ROWS", "MANIFEST_SHA", "MANIFEST_STATUS", "ROWS_MISMATCH",
    "ROW_FIELDS", "ROW_HASH", "ROW_IDENTITY", "ROW_SCHEMA", "ROW_TYPE",
    "ROW_VALUE", "RUN_CLOSE", "RUN_OPEN", "RUN_STATUS", "SEQ_GAP", "TIME_DECREASE",
}


DIGEST = "aB1c" * 16


def row(kind, **fields):
    return {"build": DIGEST[:40], "clock": "monotonic", "kind": kind, "pid": 1,
            "schema": "vp.meas.row.v0", **fields}


def open_row(**fields):
    return row("run_open", **({"argv_sha256": DIGEST, "config_sha256": DIGEST} | fields))


def span(**fields):
    return row("span", **({"dur_ns": 0, "name": "dispatch"} | fields))


def compact(value, *, sort_keys=True):
    return json.dumps(value, ensure_ascii=False, sort_keys=sort_keys, separators=(",", ":"))


def sealed_run(directory, *middle, component="core.serve", run_id="sink-run", first=None,
               transform=None, edit_seal=None):
    run = Path(directory)
    stream = f"{component}/{run_id}.jsonl"
    rows = (open_row() if first is None else first, *middle,
            row("run_close", rows=len(middle) + 2, status="ok"))
    raw = "".join(
        compact({"component": component, "run_id": run_id, "seq": seq,
                 "t_mono_ns": seq, **entry}) + "\n"
        for seq, entry in enumerate(rows)
    ).encode("utf-8")
    if transform is not None:
        raw = transform(raw)
    seal = {"status": "CLOSED", "env": {},
            "files": {stream: {"rows": len(rows), "sha256": hashlib.sha256(raw).hexdigest()}}}
    if edit_seal is not None:
        edit_seal(seal)
    (run / component).mkdir()
    (run / stream).write_bytes(raw)
    (run / f"{run_id}.manifest.json").write_text(compact(seal) + "\n", encoding="utf-8")
    return run


class FixtureTests(unittest.TestCase):
    checker = CHECKER

    def run_checker(self, *args):
        return subprocess.run(
            [sys.executable, "-I", str(self.checker), *map(str, args)],
            cwd=TOOLS.parent,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_good(self):
        result = self.run_checker(FIXTURES / "good", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout), {"ok": True, "findings": []})

    def test_bad(self):
        bad = FIXTURES / "bad"
        self.assertEqual({entry.name for entry in bad.iterdir() if entry.is_dir()}, BAD_CODES)
        for code in sorted(BAD_CODES):
            with self.subTest(code=code):
                result = self.run_checker(bad / code, "--json")
                self.assertEqual(result.stderr, "")
                report = json.loads(result.stdout)
                self.assertEqual([finding["code"] for finding in report["findings"]], [code])
                self.assertIs(report["ok"], False)
                self.assertEqual(result.returncode, 1)

    def test_manifest_override_and_text_output(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory) / "run"
            shutil.copytree(FIXTURES / "bad" / "SEQ_GAP", run)
            seal = (run / "sink-run.manifest.json").rename(Path(directory) / "seal.json")
            result = self.run_checker(run, "--manifest", seal)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, "core.serve/sink-run.jsonl:2: SEQ_GAP expected seq 1\n")

    def test_default_manifest_name_must_match_stream_run_id(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory) / "run"
            shutil.copytree(FIXTURES / "good", run)
            (run / "sink-run.manifest.json").rename(run / "wrong-run.manifest.json")
            result = self.run_checker(run, "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual([item["code"] for item in json.loads(result.stdout)["findings"]], ["MANIFEST_FILES"])

    def test_usage_and_io_exit_status(self):
        usage = self.run_checker()
        self.assertEqual(usage.returncode, 2)
        self.assertIn("usage:", usage.stderr)
        with tempfile.TemporaryDirectory() as directory:
            missing = self.run_checker(directory, "--manifest", Path(directory) / "missing", "--json")
        self.assertEqual(missing.returncode, 2)
        self.assertTrue(missing.stderr)
        self.assertEqual(json.loads(missing.stdout), {"ok": False, "findings": []})

    def assert_case(self, expected, *rows, **options):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_checker(sealed_run(directory, *rows, **options), "--json")
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.returncode, int(bool(expected)), result.stdout)
        report = json.loads(result.stdout)
        self.assertIs(report["ok"], not expected)
        self.assertCountEqual([item["code"] for item in report["findings"]], expected)

    def test_privacy_allows_digest_env(self):
        def set_env(seal):
            seal["env"] = {"VP_MEAS_BUILD": DIGEST[:40], "VP_MEAS_CONFIG_SHA256": DIGEST}

        self.assert_case([], edit_seal=set_env)

    def test_privacy_allows_long_ids(self):
        self.assert_case([], span(corr={"proposal_id": "desk-run-" + "a1" * 16}))

    def test_privacy_checks_stream_paths_by_segment(self):
        self.assert_case(
            [], component="Core" + "x" * 14 + "1", run_id="Desk" + "y" * 19 + "2",
        )

    def test_privacy_allows_relative_paths(self):
        with self.subTest(field="name"):
            self.assert_case([], span(name="benchmarks/LegacyVision/Round3/mvExact01"))
        with self.subTest(field="VP_MEAS_TARGET"):
            self.assert_case([], edit_seal=lambda seal: seal["env"].update(
                VP_MEAS_TARGET="components/OpenSuperficies/cmd/srfVmEntry123",
            ))

    def test_privacy_rejects_key_like_values(self):
        unpadded = bytes(range(27)) + b"\xfb\xff\xfe"
        tokens = [
            "sk" + "-example", "AK" + "IAexample", "gh" + "p_example",
            base64.b64encode(b"A" * 29).decode(),
            base64.b64encode(b"A" * 28).decode(),
            base64.b64encode(unpadded).decode(),
            base64.urlsafe_b64encode(unpadded).decode(),
        ]
        for index, token in enumerate(tokens):
            with self.subTest(case=index):
                self.assert_case(["KEY_LIKE"], span(corr={"proposal_id": token}))

    def test_privacy_rejects_embedded_base64(self):
        padded_bytes = b"A" * 12 + b"\xff\xff\xff" + b"A" * 17
        padded = base64.b64encode(padded_bytes).decode("ascii")
        unpadded = base64.b64encode(bytes(range(12)) + b"\xfb\xff\xfe" + b"A" * 15).decode("ascii")
        urlsafe = base64.urlsafe_b64encode(padded_bytes).decode("ascii")
        for context, token in (
            ("bearer_", padded), ("key-", unpadded),
            ("https://host/v1/", padded), ("token-", urlsafe),
        ):
            with self.subTest(context=context):
                self.assert_case(["KEY_LIKE"], span(corr={"proposal_id": context + token}))

    def test_privacy_mixed_segment_length(self):
        token = "aB0x" * 8
        self.assert_case([], span(name="benchmarks/" + token[:-1]))
        self.assert_case(["KEY_LIKE"], span(name="benchmarks/" + token))

    def test_manifest_content_guards(self):
        for code, value in (("HOME_PATH", "/home/fixture/private"),
                            ("KEY_LIKE", "gh" + "p_example")):
            with self.subTest(code=code):
                self.assert_case([code], edit_seal=lambda seal: seal["env"].update(VP_MEAS_NOTE=value))

        def add_derived(seal):
            next(iter(seal["files"].values()))["p95"] = 1

        self.assert_case(["DERIVED_FIELD"], edit_seal=add_derived)

    def test_sorted_keys(self):
        def unsort_first(raw):
            first, rest = raw.split(b"\n", 1)
            fields = json.loads(first)
            fields = dict(reversed(fields.items()))
            return compact(fields, sort_keys=False).encode("utf-8") + b"\n" + rest

        self.assert_case(["JSON_NONCANONICAL"], transform=unsort_first)

    def test_lf_termination(self):
        self.assert_case(["JSON_NONCANONICAL"], transform=lambda raw: raw.removesuffix(b"\n"))

    def test_canonical_numbers(self):
        for token in ("0", "0.00001", "-0.000001", "1e-7", "12.5", "1e+21", "1.25e+21",
                      "9007199254740993", "100000000000000000000"):
            with self.subTest(token=token):
                self.assert_gauge_token([], token)
        for token in ("-0.0", "1.0", "1e-05", "1e-6", "1.25e+1", "1e21", "1.25E+21"):
            with self.subTest(token=token):
                self.assert_gauge_token(["JSON_NONCANONICAL"], token)

    def test_nonfinite_numbers(self):
        for token in ("Infinity", "-Infinity", "1e999"):
            with self.subTest(token=token):
                self.assert_gauge_token(["JSON_NONFINITE"], token)

    def assert_gauge_token(self, expected, token):
        self.assert_case(
            expected, row("gauge", name="load", unit="ratio", value="NUMBER"),
            transform=lambda raw: raw.replace(b'"NUMBER"', token.encode("ascii")),
        )

    def test_row_value_bounds(self):
        for field, value in (("pid", 0), ("pid", -1), ("dur_ns", -1),
                             ("bytes", -1), ("items", -1)):
            with self.subTest(field=field, value=value):
                self.assert_case(["ROW_VALUE"], span(**{field: value}))
        self.assert_case(["ROW_VALUE"], first=open_row(t_mono_ns=-1))
        self.assert_case([], span(bytes=0, items=0))

    def test_span_fields_are_span_only(self):
        self.assert_case(["ROW_FIELDS"], row("counter", name="count", value=0, bytes=0))
        self.assert_case(["ROW_FIELDS"], row("gauge", name="load", unit="ratio", value=0, items=0))

    def test_empty_row_identifiers(self):
        for field in ("name", "pair_id", "arm", "order", "block", "component", "run_id"):
            with self.subTest(field=field):
                expected = ["ROW_VALUE"]
                if field in ("component", "run_id"):
                    expected.append("ROW_IDENTITY")
                self.assert_case(expected, span(**{field: ""}))
        self.assert_case(["ROW_VALUE"], row("gauge", name="load", unit="", value=0))

    def test_build_digest(self):
        for build in ("", "main", "a" * 39):
            with self.subTest(build=build):
                self.assert_case(["ROW_HASH"], span(build=build))
        self.assert_case([], span(build=DIGEST))

    def test_unexpected_component_entries(self):
        for entry in ("rotated", "directory", "stream link", "dangling component link"):
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as directory:
                run = sealed_run(directory)
                component = run / "core.serve"
                if entry == "rotated":
                    (component / "sink-run.jsonl.1").touch()
                elif entry == "directory":
                    (component / "nested.jsonl").mkdir()
                elif entry == "stream link":
                    (component / "extra.jsonl").symlink_to("sink-run.jsonl")
                else:
                    (run / "dangling").symlink_to("missing", target_is_directory=True)
                result = self.run_checker(run, "--json")
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("only regular JSONL files" if entry != "dangling component link"
                              else "must not be symbolic links", result.stderr)
                self.assertEqual(json.loads(result.stdout), {"ok": False, "findings": []})

    def test_corr_value_bounds(self):
        self.assert_case(["CORR_TYPE"], span(corr=""))
        self.assert_case([], span(corr={"incarnation": 0, "proposal_id": "é" * 64, "capsule_id": "a"}))
        for field, values in (("incarnation", (-1, True)), ("proposal_id", ("", "é" * 64 + "a"))):
            for value in values:
                with self.subTest(field=field, value=value):
                    self.assert_case(["CORR_VALUE"], span(corr={field: value}))

    def test_every_derived_key(self):
        for field in ("p50", "p95", "p99", "mean", "avg", "rate"):
            with self.subTest(field=field):
                self.assert_case(["DERIVED_FIELD"], span(corr={field: 1, "lane": "cli"}))

    def test_counter_identity(self):
        self.assert_case([], row("counter", name="count", value=5),
                         row("counter", name="count", pid=2, value=1),
                         row("counter", name="other", value=0),
                         row("counter", name="count", value=6))

    def test_missing_field(self):
        missing = span()
        del missing["dur_ns"]
        self.assert_case(["ROW_FIELDS"], missing)

    def test_config_digest(self):
        self.assert_case(["ROW_HASH"], first=open_row(config_sha256="bad-digest"))

    def test_run_id_identity(self):
        self.assert_case(["ROW_IDENTITY"], span(run_id="wrong-run"))

    def test_duplicate_run_open(self):
        self.assert_case(["RUN_OPEN"], open_row())

    def test_row_after_run_close(self):
        self.assert_case(["RUN_CLOSE"], row("run_close", rows=2, status="ok"), span())


class MutationTests(unittest.TestCase):
    def test_fixture_suite_rejects_a_checker_without_sequence_validation(self):
        condition = "if type(seq) is int and seq != line - 1:"
        source = CHECKER.read_text(encoding="utf-8")
        self.assertEqual(source.count(condition), 1)
        with tempfile.TemporaryDirectory() as directory:
            mutant = Path(directory) / CHECKER.name
            mutant.write_text(source.replace(condition, "if False:"), encoding="utf-8")
            cases = [FixtureTests("test_good"), FixtureTests("test_bad")]
            for case in cases:
                case.checker = mutant
            output = io.StringIO()
            result = unittest.TextTestRunner(stream=output).run(unittest.TestSuite(cases))
        self.assertEqual(result.testsRun, 2, output.getvalue())
        self.assertEqual(result.errors, [], output.getvalue())
        self.assertEqual(len(result.failures), 1, output.getvalue())
        self.assertIn("code='SEQ_GAP'", str(result.failures[0][0]))

    def test_review_mutants_are_rejected(self):
        mutants = (
            ("test_privacy_allows_digest_env",
             'and BUILD_HASH.fullmatch(item)\n                )',
             'and False\n                )'),
            ("test_privacy_allows_long_ids", 'elif (\n            any(char.isupper()',
             'elif True or (\n            any(char.isupper()'),
            ("test_privacy_allows_relative_paths",
             'last_marker = max(token.rfind("+"), token.rfind("="))', 'last_marker = len(token) - 1'),
            ("test_privacy_rejects_embedded_base64", '[A-Za-z0-9+/]+={0,2}', '[A-Za-z0-9+/_-]+={0,2}'),
            ("test_privacy_rejects_embedded_base64", 'has_aligned_suffix(token, "/", last_marker)',
             'has_aligned_suffix(token, "", last_marker)'),
            ("test_privacy_rejects_embedded_base64", 'has_aligned_suffix(token, "-_", len(token) - 1)',
             'has_aligned_suffix(token, "", len(token) - 1)'),
            ("test_privacy_mixed_segment_length", 'MIN_KEY_TOKEN = 32', 'MIN_KEY_TOKEN = 40'),
            ("test_privacy_rejects_key_like_values", '(?:sk-|AKIA|ghp_)', '(?:sk-)'),
            ("test_privacy_rejects_embedded_base64", 'max(token.rfind("+"), token.rfind("="))',
             'token.rfind("+")'),
            ("test_sorted_keys", 'for key in sorted(value)', 'for key in value'),
            ("test_lf_termination", 'raw != encoded + b"\\n"', 'raw.removesuffix(b"\\n") != encoded'),
            ("test_canonical_numbers", 'return canonical_float(value)', 'return repr(value)'),
            ("test_canonical_numbers", 'if -6 <= number.adjusted() < 21:',
             'if -6 <= number.adjusted() < 1:'),
            ("test_span_fields_are_span_only", 'SPAN_OPTIONAL if kind == "span" else {}', 'SPAN_OPTIONAL'),
            ("test_row_value_bounds", 'value < minimum:', 'False:'),
            ("test_empty_row_identifiers", 'row.get(field) == "":', 'False:'),
            ("test_build_digest", 'and not BUILD_HASH.fullmatch(row["build"])', 'and False'),
            ("test_unexpected_component_entries", 'if component.is_symlink():',
             'if component.is_symlink() and component.is_dir():'),
            ("test_unexpected_component_entries",
             'raise InputError("component directories may contain only regular JSONL files")', 'continue'),
            ("test_corr_value_bounds", 'valid = type(value) is int and value >= 0', 'valid = True'),
            ("test_corr_value_bounds", ' and 1 <= len(value.encode("utf-8")) <= 128', ''),
            ("test_every_derived_key", 'DERIVED = {"p50", "p95", "p99", "mean", "avg", "rate"}',
             'DERIVED = {"p95"}'),
            ("test_manifest_content_guards", 'check_content(manifest, report, manifest=True)', 'pass'),
            ("test_counter_identity", 'key = (pid, name)', 'key = ()'),
            ("test_missing_field", 'if missing:', 'if False:'),
            ("test_config_digest", '("argv_sha256", "config_sha256"):', '("argv_sha256",):'),
            ("test_run_id_identity", '("component", component), ("run_id", run_id)',
             '("component", component),'),
            ("test_duplicate_run_open", 'if kind == "run_open" and line != 1:', 'if False:'),
            ("test_row_after_run_close", 'if last_kind == "run_close":', 'if False:'),
            ("test_nonfinite_numbers", 'parse_constant=reject_nonfinite,', 'parse_constant=lambda _: 0,'),
        )
        source = CHECKER.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            mutant = Path(directory) / CHECKER.name
            for test, guard, weakened in mutants:
                with self.subTest(test=test, guard=guard):
                    self.assertEqual(source.count(guard), 1)
                    mutant.write_text(source.replace(guard, weakened), encoding="utf-8")
                    case = FixtureTests(test)
                    case.checker = mutant
                    output = io.StringIO()
                    result = unittest.TextTestRunner(stream=output).run(case)
                    self.assertEqual(result.errors, [], output.getvalue())
                    self.assertTrue(result.failures, output.getvalue())


if __name__ == "__main__":
    unittest.main()
