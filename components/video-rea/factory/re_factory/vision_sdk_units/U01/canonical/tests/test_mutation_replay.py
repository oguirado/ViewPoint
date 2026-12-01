# SPDX-License-Identifier: AGPL-3.0-only
"""Replay single encoder mutations against the unchanged frozen fixture test.

The scope witness holds every arm of one systemd scope to that driver's own read.
"""

from contextlib import redirect_stdout
from difflib import diff_bytes, unified_diff
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
import traceback
import unittest


TEST_DIR = Path(__file__).resolve().parent
SURFACE = TEST_DIR.parent
CHECKOUT = Path(os.environ["U01_CHECKOUT"]).resolve()
ENCODER = Path("viewpoint_vision/wire/encoding/__init__.py")
PARENT_TEST = TEST_DIR / "test_encoding.py"
FIXTURE_TEST = "test_frozen_bytes_pins_and_raw_refusals"
PARENT_PINS = {
    CHECKOUT / "components/vision-sdk" / ENCODER:
        "05ae933546845cd655541bc0e684d7ea3837d2bf4d28b0fc48da306ce9ff1f82",
    SURFACE / "fixtures/rfc8785.json":
        "761cc6a0fca08243fa8ef1f9a1e51d205e10764cb934c2e60052b1e99bb4d93c",
    PARENT_TEST:
        "151ff946b817b3c37fa53a186fcb8ea9b36eea36a18b3f370b9a549308b47cbc",
}
WRAPPER = TEST_DIR / "run_scoped.sh"
WITNESS_PREFIX = "U01 cgroup memory limits in bytes (high, max, swap max): "
MARKER_PREFIX = "U01 controlled downstream marker "
LIMIT_DIAGNOSTIC = "U01 canonical tests require MemoryHigh=6G, MemoryMax=8G and MemorySwapMax=0.\n"
LIVE_DIAGNOSTIC = "U01 canonical encoding is fixture-only. Live execution is AUSENTE.\n"
ARMS = ("acceptance", "witness", "marker", "entry", "empty")
REFUSAL = {"rc": 1, "stdout": "", "stderr": LIMIT_DIAGNOSTIC, "launch": None}
DECLARED_LIMITS = {"memory.high": 6442450944, "memory.max": 8589934592, "memory.swap.max": 0}
SWAP_ONLY_LIMITS = DECLARED_LIMITS | {"memory.swap.max": 1073741824}
DECLARED_SCOPE = ("-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0")
SWAP_ONLY_SCOPE = ("-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=1G")
LIMIT_CHECK = (
    b"if [[ $memory_high != 6442450944 || $memory_max != 8589934592 "
    b"|| $memory_swap_max != 0 ]]; then"
)
LIMIT_CHECK_DISABLED = b"if false; then"
# Fixture-only scopes that move one declared leg at a time, so a wrapper substituting the
# nominal constant for either cgroupfs read is visible against the driver's own read.
VARIED_SCOPES = (
    (
        "memory.high",
        ("-p", "MemoryHigh=5G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0"),
        b'memory_high=$(<"$cgroup/memory.high")\n',
        b"memory_high=6442450944\n",
        DECLARED_LIMITS | {"memory.high": 5368709120},
    ),
    (
        "memory.max",
        ("-p", "MemoryHigh=6G", "-p", "MemoryMax=7G", "-p", "MemorySwapMax=0"),
        b'memory_max=$(<"$cgroup/memory.max")\n',
        b"memory_max=8589934592\n",
        DECLARED_LIMITS | {"memory.max": 7516192768},
    ),
)
ARM_SCRIPT = """#!/usr/bin/env bash
# Report this child's own cgroup identity, then run the arm in that same process.
IFS=: read -r hierarchy controllers scope </proc/self/cgroup
root="/sys/fs/cgroup$scope"
printf '{"cgroup":"%s","memory.high":%s,"memory.max":%s,"memory.swap.max":%s}\\n' \\
    "$scope" "$(<"$root/memory.high")" "$(<"$root/memory.max")" "$(<"$root/memory.swap.max")" >"$1"
shift
exec "$@"
"""
SHIM = """#!/usr/bin/env bash
# Recording stand-in for python3: the record proves the suite entry point started.
printf '%s %s %s\\n' "$1" "$2" "$3" >>"$U01_LAUNCH_RECORD"
exit 20
"""
SHIM_RC = 20
DRIVER = """import json
import os
from pathlib import Path
import subprocess
import sys

config = json.loads(sys.argv[1])
LIMITS = ("memory.high", "memory.max", "memory.swap.max")


def identity():
    _, _, scope = Path("/proc/self/cgroup").read_text(encoding="ascii").strip().split(":", 2)
    root = Path("/sys/fs/cgroup" + scope)
    return {"cgroup": scope, **{name: int((root / name).read_text()) for name in LIMITS}}


def read(path):
    file = Path(path)
    return file.read_text(encoding="utf-8") if file.exists() else None


arms = {}
for name, argv in config["arms"].items():
    record = Path(config["scratch"]) / ("launch-" + name + ".log")
    stamp = Path(config["scratch"]) / ("identity-" + name + ".json")
    environment = dict(os.environ)
    environment["PATH"] = config["shim"] + ":" + environment["PATH"]
    environment["U01_LAUNCH_RECORD"] = str(record)
    child = subprocess.run(
        ["bash", config["arm_script"], str(stamp), *argv],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=environment,
    )
    arms[name] = {
        "rc": child.returncode,
        "stdout": child.stdout,
        "stderr": child.stderr,
        "identity": json.loads(stamp.read_text(encoding="utf-8")),
        "launch": read(record),
    }
print(json.dumps({"scope": identity(), "arms": arms}, sort_keys=True))
"""


def executing_scope():
    entries = Path("/proc/self/cgroup").read_text(encoding="ascii").strip().splitlines()
    if len(entries) != 1:
        raise AssertionError(f"expected one cgroup entry, saw {entries!r}")
    hierarchy, controllers, scope = entries[0].split(":", 2)
    if hierarchy != "0" or controllers or not scope.endswith(".scope"):
        raise AssertionError(f"not the declared systemd user scope: {entries[0]!r}")
    return scope


def independent_limits():
    root = Path("/sys/fs/cgroup" + executing_scope())
    return {name: int((root / name).read_text().strip()) for name in DECLARED_LIMITS}


def witness_line(limits):
    return WITNESS_PREFIX + " ".join(str(limits[name]) for name in DECLARED_LIMITS) + "\n"


def in_new_scope(properties, payload):
    return subprocess.run(
        ["systemd-run", "--quiet", "--user", "--scope", *properties, "--", *payload],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def run_scope_arms(scratch, arms, properties=SWAP_ONLY_SCOPE):
    """Run every arm as a child of one systemd-run scope and reopen the one report."""
    shim = scratch / "shim"
    shim.mkdir()
    (shim / "python3").write_text(SHIM, encoding="utf-8")
    (shim / "python3").chmod(0o755)
    (scratch / "arm.sh").write_text(ARM_SCRIPT, encoding="utf-8")
    (scratch / "arm.sh").chmod(0o755)
    (scratch / "driver.py").write_text(DRIVER, encoding="utf-8")
    return in_new_scope(
        properties,
        [
            sys.executable,
            "-I",
            "-B",
            str(scratch / "driver.py"),
            json.dumps(
                {
                    "arm_script": str(scratch / "arm.sh"),
                    "arms": arms,
                    "scratch": str(scratch),
                    "shim": str(shim),
                }
            ),
        ],
    )


def witness_legs(text):
    """Split one witness line into its reported limit legs in declaration order."""
    if not text.startswith(WITNESS_PREFIX) or not text.endswith("\n") or "\n" in text[:-1]:
        raise AssertionError(f"not exactly one witness line: {text!r}")
    legs = text[len(WITNESS_PREFIX):-1].split(" ")
    if len(legs) != len(DECLARED_LIMITS) or not all(leg.isdigit() for leg in legs):
        raise AssertionError(f"not {len(DECLARED_LIMITS)} numeric limit legs: {text!r}")
    return legs


def witness_disagreements(legs, limits):
    """Name every leg where the wrapper's own reading differs from this process."""
    return [name for name, leg in zip(DECLARED_LIMITS, legs) if int(leg) != limits[name]]


def refusal_breaks(arm):
    """Name every refusal expectation the recorded arm violates."""
    return [field for field, expected in REFUSAL.items() if arm[field] != expected]


def scope_arms(wrapper, copy, marker):
    """The five arms of one scope: the two refusals on the wrapper, three on the copy."""
    return {
        "acceptance": ["bash", str(wrapper)],
        "witness": ["bash", str(wrapper), "--witness-only"],
        "marker": ["bash", str(copy), "--downstream-marker=" + marker],
        "entry": ["bash", str(copy)],
        "empty": ["bash", str(copy), "--downstream-marker="],
    }


def replace_once(source, before, after):
    if source.count(before) != 1 or before == after:
        raise ValueError("Expected exactly one mutation anchor and a changed replacement")
    return source.replace(before, after, 1)


def single_line_copy(scratch, before, after, filename="run_scoped.sh"):
    """Write the wrapper with one line replaced by another and prove that is the whole diff."""
    source = WRAPPER.read_bytes()
    mutant = replace_once(source, before, after)
    diff = list(
        unified_diff(
            source.decode("utf-8").splitlines(),
            mutant.decode("utf-8").splitlines(),
            lineterm="",
            n=0,
        )
    )
    removed = [line for line in diff if line.startswith("-") and not line.startswith("---")]
    added = [line for line in diff if line.startswith("+") and not line.startswith("+++")]
    wanted = ["-" + before.decode("utf-8").rstrip("\n")]
    wanted += ["+" + after.decode("utf-8").rstrip("\n")]
    if removed + added != wanted:
        raise AssertionError(f"the copy changed more than one line: {removed!r} {added!r}")
    copy = scratch / filename
    copy.write_bytes(mutant)
    copy.chmod(0o755)
    return copy


def guard_disabled_copy(scratch):
    """Write the wrapper with only the limit guard disabled."""
    return single_line_copy(scratch, LIMIT_CHECK, LIMIT_CHECK_DISABLED)


class FixtureResult(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.fixture_failures = []

    def addSubTest(self, test, subtest, error):
        super().addSubTest(test, subtest, error)
        if error is not None and issubclass(error[0], test.failureException):
            assertion = next(
                (frame.line for frame in reversed(traceback.extract_tb(error[2]))
                 if frame.filename == str(PARENT_TEST)),
                None,
            )
            self.fixture_failures.append({
                "fixture_id": subtest.params.get("vector"),
                "assertion": assertion,
            })


def run_fixture_test(copy_root):
    sys.path.insert(0, str(copy_root))
    from viewpoint_vision.wire import encoding

    if Path(encoding.__file__).resolve() != copy_root / ENCODER:
        raise RuntimeError("The fixture test imported a different encoder")
    tests = runpy.run_path(str(PARENT_TEST))
    result = FixtureResult()
    suite = unittest.TestSuite([tests["EncodingTests"](FIXTURE_TEST)])
    with redirect_stdout(io.StringIO()):
        suite.run(result)
    for test, error in result.errors:
        print(f"{test}\n{error}", file=sys.stderr)
    print(json.dumps({
        "encoder_sha256": sha256((copy_root / ENCODER).read_bytes()).hexdigest(),
        "test": FIXTURE_TEST,
        "tests_run": result.testsRun,
        "assertion_failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "failures": result.fixture_failures,
    }, sort_keys=True))
    return 0 if result.wasSuccessful() else 1


class MutationReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        reopened = {}
        for path, expected in PARENT_PINS.items():
            contents = path.read_bytes()
            actual = sha256(contents).hexdigest()
            if actual != expected:
                raise AssertionError(f"Parent pin mismatch for {path}: {actual} != {expected}")
            reopened[str(path.relative_to(CHECKOUT))] = actual
            if path.name == ENCODER.name:
                cls.source = contents
        print("Reopened parent pins " + json.dumps(reopened, sort_keys=True), flush=True)

    def check_replay(self, name, before, after, fixture_ids, assertion):
        mutant = replace_once(self.source, before, after)
        patch = b"".join(diff_bytes(
            unified_diff,
            self.source.splitlines(keepends=True),
            mutant.splitlines(keepends=True),
            fromfile=b"parent/encoding/__init__.py",
            tofile=b"mutant/encoding/__init__.py",
        ))
        with TemporaryDirectory(prefix=".mutation-", dir=SURFACE) as directory:
            copy_root = Path(directory)
            copy = copy_root / ENCODER
            copy.parent.mkdir(parents=True)
            copy.write_bytes(mutant)
            child = subprocess.run(
                [sys.executable, "-I", "-B", __file__, str(copy_root)],
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual(child.returncode, 1, child.stdout + child.stderr)
        self.assertEqual(child.stderr, "", child.stderr)
        observed = json.loads(child.stdout)
        self.assertEqual(observed["encoder_sha256"], sha256(mutant).hexdigest())
        self.assertEqual(observed["test"], FIXTURE_TEST)
        self.assertEqual(observed["tests_run"], 1)
        self.assertEqual(observed["errors"], 0)
        self.assertEqual(observed["skipped"], 0)
        self.assertEqual(observed["assertion_failures"], len(fixture_ids), child.stdout)
        self.assertCountEqual(observed["failures"], [
            {"fixture_id": fixture_id, "assertion": assertion} for fixture_id in fixture_ids
        ])
        observed["patch_sha256"] = sha256(patch).hexdigest()
        observed["child_rc"] = child.returncode
        print("Mutation " + name + " " + json.dumps(observed, sort_keys=True), flush=True)

    def test_duplicates_allowed(self):
        self.check_replay(
            "duplicates_allowed",
            b'    keys = set()\n'
            b'    for key, _ in pairs:\n'
            b'        if key in keys:\n'
            b'            raise CanonicalJSONError("duplicate_key", "Duplicate JSON object key.")\n'
            b'        keys.add(key)\n'
            b'    return dict(pairs)\n',
            b'    return dict(pairs)\n',
            ("duplicate-key", "escaped-duplicate-key", "surrogate-pair-duplicate-key"),
            "with self.assertRaises(encoding.CanonicalJSONError) as error:",
        )

    def test_extensions_omitted_from_hash(self):
        self.check_replay(
            "extensions_omitted_from_hash",
            b'    return hashlib.sha256(canonical_bytes(value)).hexdigest()\n',
            b'    if type(value) is dict and "extensions" in value:\n'
            b'        value = value.copy()\n'
            b'        del value["extensions"]\n'
            b'    return hashlib.sha256(canonical_bytes(value)).hexdigest()\n',
            ("extension-value-a", "extension-value-b"),
            "self.assertEqual(encoding.canonical_sha256(value), digest)",
        )

    def test_native_numeric_spelling(self):
        header = b"def _number(value: int | float) -> str:\n"
        start = self.source.index(header) + len(header)
        end = self.source.index(b"\n\n\ndef _serialize", start)
        self.check_replay(
            "native_numeric_spelling",
            self.source[start:end],
            b'    if type(value) is int:\n'
            b'        if abs(value) >= _BINARY64_INTEGER_LIMIT:\n'
            b'            _integer_as_binary64(value)\n'
            b'    else:\n'
            b'        _require_finite(value)\n'
            b'    return str(value)',
            (
                "zero", "negative-zero", "two-to-68", "second-below-one-e21", "below-one-e21",
                "below-one-e-minus6", "one-e-minus6", "negative-fraction", "one-e-minus7",
                "one-e20", "positive-two-to-60", "negative-two-to-60", "max-exact-integer",
                "exponent-underflow",
            ),
            "self.assertEqual(encoding.canonical_bytes(value), expected)",
        )


class ScopeWitnessTests(unittest.TestCase):
    """Compare the wrapper's scope witness with cgroupfs read by this process."""

    def test_witness_line_matches_independent_scope_read(self):
        limits = independent_limits()
        for name, declared in DECLARED_LIMITS.items():
            with self.subTest(limit=name):
                self.assertEqual(limits[name], declared)

        child = subprocess.run(
            ["bash", str(WRAPPER), "--witness-only"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(child.returncode, 8, child.stderr)
        self.assertEqual(child.stderr, "")
        self.assertEqual(child.stdout, witness_line(limits))
        legs = witness_legs(child.stdout)
        self.assertEqual(witness_disagreements(legs, limits), [])
        print(
            "Scope witness "
            + json.dumps(
                {"scope": executing_scope(), "limits": limits, "legs": legs}, sort_keys=True
            ),
            flush=True,
        )

    def test_witness_comparison_rejects_one_altered_leg(self):
        limits = independent_limits()
        child = subprocess.run(
            ["bash", str(WRAPPER), "--witness-only"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(child.returncode, 8, child.stderr)
        self.assertEqual(child.stderr, "")
        legs = witness_legs(child.stdout)
        self.assertEqual(witness_disagreements(legs, limits), [])
        self.assertEqual(legs, [str(limits[name]) for name in DECLARED_LIMITS])
        rejected = {}
        for index, name in enumerate(DECLARED_LIMITS):
            altered = list(legs)
            altered[index] = str(int(altered[index]) + 1)
            rejected[name] = witness_disagreements(altered, limits)
            with self.subTest(altered=name):
                self.assertEqual(rejected[name], [name])
        print(
            "Altered witness legs "
            + json.dumps({"legs": legs, "rejected": rejected}, sort_keys=True),
            flush=True,
        )

    def test_one_scope_runs_the_five_arms(self):
        marker = "marker-" + sha256(os.urandom(16)).hexdigest()
        scratch = Path(mkdtemp(prefix=".scope-arms-", dir=SURFACE))
        try:
            copy = guard_disabled_copy(scratch)
            self.assertNotEqual(
                sha256(copy.read_bytes()).hexdigest(), sha256(WRAPPER.read_bytes()).hexdigest()
            )
            child = run_scope_arms(scratch, scope_arms(WRAPPER, copy, marker))
            self.assertEqual(child.returncode, 0, child.stderr)
            report = json.loads(child.stdout)
            scope = report["scope"]
            self.assertCountEqual(report["arms"], ARMS, "the report must hold the arms that ran")
            self.assertEqual(
                sorted(path.name for path in scratch.glob("identity-*.json")),
                sorted("identity-" + name + ".json" for name in ARMS),
                "the scope ran an arm outside the five",
            )
            self.assertEqual(
                sorted(path.name for path in scratch.glob("launch-*.log")),
                ["launch-entry.log"],
                "only the entry arm may reach a python launch",
            )
            self.assertTrue(scope["cgroup"].endswith(".scope"), scope["cgroup"])
            for name, expected in SWAP_ONLY_LIMITS.items():
                with self.subTest(scoped=name):
                    self.assertEqual(scope[name], expected)
            self.assertNotEqual(scope["memory.swap.max"], DECLARED_LIMITS["memory.swap.max"])
            identities = set()
            for name, arm in report["arms"].items():
                with self.subTest(arm=name):
                    self.assertEqual(arm["identity"], scope, "the arm ran outside the one scope")
                identities.add(json.dumps(arm["identity"], sort_keys=True))
            self.assertEqual(len(identities), 1, "the five arms did not share one identity")
            for name in ("acceptance", "witness"):
                with self.subTest(refused=name):
                    arm = report["arms"][name]
                    self.assertEqual(refusal_breaks(arm), [], arm["stderr"])
                    self.assertEqual(arm["rc"], 1, arm["stderr"])
                    self.assertEqual(arm["stdout"], "")
                    self.assertEqual(arm["stderr"], LIMIT_DIAGNOSTIC)
                    self.assertIsNone(arm["launch"], "the refusal started the suite entry point")
            reached = report["arms"]["marker"]
            self.assertEqual(reached["rc"], 7, reached["stderr"])
            self.assertEqual(reached["stderr"], "")
            self.assertEqual(
                reached["stdout"], witness_line(SWAP_ONLY_LIMITS) + MARKER_PREFIX + marker + "\n"
            )
            self.assertIsNone(reached["launch"], "the marker arm started the suite entry point")
            started = report["arms"]["entry"]
            self.assertEqual(started["rc"], SHIM_RC, started["stderr"])
            self.assertNotIn(started["rc"], (0, 1, 2, 7, 8))
            self.assertEqual(started["stdout"], witness_line(SWAP_ONLY_LIMITS))
            self.assertEqual(started["launch"], "-I -B -c\n", "the entry arm recorded no argv")
            empty = report["arms"]["empty"]
            self.assertEqual(empty["rc"], 2, empty["stderr"])
            self.assertEqual(empty["stdout"], "")
            self.assertEqual(empty["stderr"], LIVE_DIAGNOSTIC)
            self.assertIsNone(empty["launch"], "the empty marker arm started the suite entry point")
            print("One scope five arms " + json.dumps(report, sort_keys=True), flush=True)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        self.assertFalse(scratch.exists(), "the scratch scope directory survived the control")

    def test_varied_leg_scopes_report_cgroupfs_and_refuse_constants(self):
        """One moved leg per scope: the wrapper must report cgroupfs, not the declared constant."""
        observed = {}
        scratch = Path(mkdtemp(prefix=".scope-varied-", dir=SURFACE))
        try:
            for leg, properties, read, constant, expected in VARIED_SCOPES:
                with self.subTest(varied=leg):
                    arm_scratch = scratch / leg.replace(".", "-")
                    arm_scratch.mkdir()
                    copy = guard_disabled_copy(arm_scratch)
                    constant_copy = single_line_copy(
                        arm_scratch, read, constant, "constant_run_scoped.sh"
                    )
                    arms = {
                        "copy-acceptance": ["bash", str(copy)],
                        "copy-witness": ["bash", str(copy), "--witness-only"],
                        "constant-witness": ["bash", str(constant_copy), "--witness-only"],
                        "wrapper-acceptance": ["bash", str(WRAPPER)],
                        "wrapper-witness": ["bash", str(WRAPPER), "--witness-only"],
                    }
                    child = run_scope_arms(arm_scratch, arms, properties)
                    self.assertEqual(child.returncode, 0, child.stderr)
                    report = json.loads(child.stdout)
                    scope = report["scope"]
                    self.assertNotEqual(scope[leg], DECLARED_LIMITS[leg], scope)
                    for name, value in expected.items():
                        with self.subTest(declared=name):
                            self.assertEqual(scope[name], value)
                    for name, arm in report["arms"].items():
                        with self.subTest(arm=name):
                            self.assertEqual(arm["identity"], scope, "the arm left the one scope")
                    reported = report["arms"]["copy-witness"]
                    self.assertEqual(reported["rc"], 8, reported["stderr"])
                    self.assertEqual(reported["stderr"], "")
                    self.assertEqual(reported["stdout"], witness_line(expected))
                    legs = witness_legs(reported["stdout"])
                    self.assertEqual(witness_disagreements(legs, expected), [])
                    self.assertEqual(legs, [str(expected[name]) for name in DECLARED_LIMITS])
                    substituted = witness_legs(report["arms"]["constant-witness"]["stdout"])
                    self.assertEqual(
                        witness_disagreements(substituted, expected),
                        [leg],
                        "the comparison missed the substituted leg",
                    )
                    reached = report["arms"]["copy-acceptance"]
                    self.assertEqual(reached["rc"], SHIM_RC, reached["stderr"])
                    self.assertEqual(reached["stdout"], witness_line(expected))
                    self.assertEqual(reached["launch"], "-I -B -c\n")
                    for refused in ("wrapper-acceptance", "wrapper-witness"):
                        with self.subTest(refused=refused):
                            arm = report["arms"][refused]
                            self.assertEqual(refusal_breaks(arm), [], arm["stderr"])
                            self.assertEqual(arm["stdout"], "")
                            self.assertEqual(arm["stderr"], LIMIT_DIAGNOSTIC)
                            self.assertIsNone(
                                arm["launch"], "the refusal started the suite entry point"
                            )
                    observed[leg] = {
                        "scope": scope["cgroup"],
                        "limits": scope,
                        "copy_legs": legs,
                        "constant_legs": substituted,
                        "wrapper_rc": report["arms"]["wrapper-acceptance"]["rc"],
                    }
            print("Varied leg scopes " + json.dumps(observed, sort_keys=True), flush=True)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        self.assertFalse(scratch.exists(), "the varied-leg scratch survived the control")

    def test_guard_disabled_copy_breaks_the_refusal_assertion(self):
        marker = "marker-" + sha256(os.urandom(16)).hexdigest()
        scratch = Path(mkdtemp(prefix=".scope-control-", dir=SURFACE))
        try:
            copy = guard_disabled_copy(scratch)
            arms = scope_arms(copy, copy, marker)
            arms["original-acceptance"] = ["bash", str(WRAPPER)]
            arms["original-witness"] = ["bash", str(WRAPPER), "--witness-only"]
            child = run_scope_arms(scratch, arms)
            self.assertEqual(child.returncode, 0, child.stderr)
            report = json.loads(child.stdout)
            scope = report["scope"]
            self.assertCountEqual(report["arms"], arms, "the control holds the arms that ran")
            for name, arm in report["arms"].items():
                with self.subTest(arm=name):
                    self.assertEqual(arm["identity"], scope, "the arm ran outside the one scope")
            for name in ("original-acceptance", "original-witness"):
                with self.subTest(original=name):
                    self.assertEqual(refusal_breaks(report["arms"][name]), [])
            substituted = {}
            for name in ("acceptance", "witness"):
                with self.subTest(substituted=name):
                    arm = report["arms"][name]
                    substituted[name] = {
                        "rc": arm["rc"],
                        "stdout": arm["stdout"],
                        "stderr": arm["stderr"],
                        "launch": arm["launch"],
                        "refusal_breaks": refusal_breaks(arm),
                    }
                    self.assertNotEqual(
                        refusal_breaks(arm),
                        [],
                        "the guard-disabled copy still satisfied the refusal",
                    )
            acceptance = report["arms"]["acceptance"]
            self.assertEqual(acceptance["rc"], SHIM_RC, acceptance["stderr"])
            self.assertEqual(acceptance["stdout"], witness_line(SWAP_ONLY_LIMITS))
            self.assertEqual(acceptance["launch"], "-I -B -c\n")
            self.assertEqual(refusal_breaks(acceptance), ["rc", "stdout", "stderr", "launch"])
            witness = report["arms"]["witness"]
            self.assertEqual(witness["rc"], 8, witness["stderr"])
            self.assertEqual(witness["stdout"], witness_line(SWAP_ONLY_LIMITS))
            self.assertIsNone(witness["launch"])
            self.assertEqual(refusal_breaks(witness), ["rc", "stdout", "stderr"])
            for name, expected, launch in (
                ("marker", 7, None),
                ("entry", SHIM_RC, "-I -B -c\n"),
                ("empty", 2, None),
            ):
                with self.subTest(downstream=name):
                    self.assertEqual(report["arms"][name]["rc"], expected)
                    self.assertEqual(report["arms"][name]["launch"], launch)
            print(
                "Guard disabled "
                + json.dumps({"scope": scope, "substituted": substituted}, sort_keys=True),
                flush=True,
            )
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        self.assertFalse(scratch.exists(), "the scratch copy survived the control")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        sys.exit(run_fixture_test(Path(sys.argv[1]).resolve()))
    unittest.main(verbosity=2)
