# SPDX-License-Identifier: AGPL-3.0-only
"""Independent field readback of the U01 primary outcome selector.

Pinned mode, the default, materialises the selector module and the labelled bank
from commit content and verifies the git blob object ids before import, so a
readback never depends on the working tree.  ``--worktree PATH --readback`` loads
both objects from the selected checkout instead, for the later aggregate.

The witness compares the five fields of ``wire/outcomes/__init__.py:49`` by JSON
type and value and names each differing field.  It is independent of
``field_mismatches`` (:315-334), whose ``!=`` accepts ``3 == 3.0`` and ``1 == True``.

The pinned historical record traverses ``bank["vectors"]`` and ``bank["oracles"]``
only, so ``readback_digest`` stays the b96d981259 readback.  ``--worktree`` also
replays ``bank["incomplete_rows"]["rows"]``, the folded-verify rule of
``VISION_SDK_CONTRACT.md:153``, and requires exactly R01-R04: an omitted row is
named in ``rows_missing`` and a wrong label is named in that row's ``mismatches``.
Row replay never enters ``readback_digest``, and never reads a live origin.
"""

import dataclasses
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PIN = "b96d9812595cf1bd3ed87df0740010aa00b728f4"
SEL = "components/vision-sdk/viewpoint_vision/wire/outcomes/__init__.py"
BANK = (
    "components/video-rea/factory/re_factory/vision_sdk_units/U01/"
    "outcomes/fixtures/primary_outcomes.json"
)
PINNED = {
    SEL: "8d77b4f1186ccfb934c1a021c9fbe3730b55ff13",
    BANK: "d81764904b227530730796f854ecb19eb79b92a0",
}
FIELDS = ("code", "status", "rc", "literal", "upstream_rc")
# SHA-256 of the same two blobs, so the digest is compared, not only reported.
DIGESTS = {
    SEL: "06cc49e0dc6141e74adbe2b9c1db23dac5d707a636257c8bf5ddeef88f08421e",
    BANK: "516e8334b68ebf4832b81dc7b7ba8fe9a8effbd98c4e18000b61a138494a02f7",
}
# The thirteen vectors and five oracles of the frozen bank, restated here so the
# fixture cannot shrink the replay to nothing and still report success.
REQUIRED_CASES = tuple(f"V{index:02d}" for index in range(1, 14)) + tuple(
    f"O{index:02d}" for index in range(1, 6)
)
TEST_DIR = Path(__file__).resolve().parent
RUNNER = TEST_DIR / "run_scoped.sh"
LIMITS = (
    "U01 outcome readback cgroup memory limits in bytes (high, max, swap max):"
    " 6442450944 8589934592 0"
)
REFUSAL = (
    "U01 outcome readback is fixture-only: arguments are [], --readback or"
    " --worktree PATH --readback. Live execution is AUSENTE."
)
SELECTOR_POISON = (
    '\n\ndef select(envelope, **kwargs):\n'
    '    row = outcome_for_status("ok")\n'
    '    return _decision(row, literal=None, upstream_rc=None, stage="assessment",\n'
    '                     origin="fixture")\n'
)
INCOMPLETE = "incomplete_rows"
ROW_IDS = ("R01", "R02", "R03", "R04")
HISTORICAL_DIGEST = "69e0237b672c7db56b06013052086223ea8142cf5998f63c2c5ced5a18a13dfa"
# The row rule of VISION_SDK_CONTRACT.md:153, restated here so the fixture is not
# the only oracle: an incomplete fold reports its first blocking leg, a valid fail
# keeps its leg diagnostics, and a provider error keeps its safe native literal.
REQUIRED_ROWS = {
    "R01": {
        "code": "EVIDENCE_MISSING",
        "status": "incomplete",
        "rc": 3,
        "literal": "evidence leg",
        "upstream_rc": None,
        "leg_codes": (),
    },
    "R02": {
        "code": "POOL_TIMEOUT",
        "status": "incomplete",
        "rc": 3,
        "literal": "lease leg",
        "upstream_rc": None,
        "leg_codes": (),
    },
    "R03": {
        "code": None,
        "status": "fail",
        "rc": 1,
        "literal": None,
        "upstream_rc": None,
        "leg_codes": ("POOL_TIMEOUT",),
    },
    "R04": {
        "code": "INTERNAL_ERROR",
        "status": "error",
        "rc": 3,
        "literal": "native pool helper exited",
        "upstream_rc": 70,
        "leg_codes": (),
    },
}
# Drops every leg diagnostic while keeping the five primary fields intact, so a
# readback that ignores ``leg_refusals`` cannot see R03 lose POOL_TIMEOUT.
ROW_POISON = (
    "\n\n_pristine_decision = _decision\n\n\n"
    "def _decision(row, *, literal, upstream_rc, stage, origin, refusal=None,\n"
    "              leg_refusals=(), job=None):\n"
    "    return _pristine_decision(row, literal=literal, upstream_rc=upstream_rc,\n"
    "                              stage=stage, origin=origin, refusal=refusal,\n"
    "                              leg_refusals=(), job=job)\n"
)

_ROOT = {}
_LOADS = [0]


class PinMismatch(RuntimeError):
    """A materialised object is not the pinned commit content."""


def unique(prefix):
    _LOADS[0] += 1
    return f"{prefix}_{_LOADS[0]}"


def checkout_root():
    return Path(os.environ["U01_CHECKOUT"]).resolve()


def scratch_root():
    """One fresh private scratch tree, verified empty the first time it is used."""
    if "root" not in _ROOT:
        base = os.environ.get("U01_SCRATCH")
        if base is None:
            _ROOT["root"] = Path(tempfile.mkdtemp(prefix="u01-readback-"))
        else:
            root = Path(base)
            if not root.is_dir() or any(root.iterdir()):
                raise AssertionError("U01_SCRATCH is not a fresh empty directory")
            _ROOT["root"] = root
    return _ROOT["root"]


def git(*args):
    done = subprocess.run(["git", "-C", str(checkout_root()), *args], capture_output=True)
    if done.returncode:
        raise RuntimeError(done.stderr.decode("utf-8", "replace")[-500:])
    return done.stdout


def blob_id(data):
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def materialise(target, pins=None, digests=None):
    """Write each pinned object under target: both verified before either is written."""
    pins = PINNED if pins is None else pins
    digests = DIGESTS if digests is None else digests
    content = {}
    for path, pin in pins.items():
        if git("rev-parse", f"{PIN}:{path}").decode().strip() != pin:
            raise PinMismatch(f"{path} is not {pin} at {PIN}")
        data = git("show", f"{PIN}:{path}")
        if blob_id(data) != pin or sha256(data) != digests[path]:
            raise PinMismatch(f"{path} content is not {pin}")
        content[path] = data
    written = {}
    for path, data in content.items():
        destination = Path(target) / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        written[path] = destination
    return written


def load_selector(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise
    return module


def accept(body):
    return isinstance(body, dict)


def require_binding(body):
    return isinstance(body, dict) and isinstance(body.get("binding"), dict)


def require_questions(body):
    return (
        isinstance(body, dict)
        and isinstance(body.get("observation_ids"), list)
        and bool(body["observation_ids"])
        and isinstance(body.get("questions"), list)
        and bool(body["questions"])
    )


VALIDATORS = {
    "accept": accept,
    "require_binding": require_binding,
    "require_questions": require_questions,
}


def verbs_of(bank):
    return {op: VALIDATORS[name] for op, name in bank["verbs"].items()}


def declared_cases(bank):
    for kind in ("vectors", "oracles"):
        for case in bank[kind]:
            yield kind, case


def fields_of(decision):
    return {name: getattr(decision, name) for name in FIELDS}


JSON_TYPES = {type(None): "null", bool: "boolean", int: "integer", float: "float", str: "string"}
MISSING = object()


def json_type(value):
    kind = JSON_TYPES.get(type(value))
    if kind is None:
        raise AssertionError(f"not a JSON scalar: {type(value).__name__}")
    return kind


def mismatches(actual, expected):
    """Names of the compared fields that differ in JSON type or value, in order."""
    names = []
    for name in FIELDS:
        want = expected.get(name, MISSING)
        got = actual[name]
        if want is MISSING or json_type(got) != json_type(want) or got != want:
            names.append(name)
    return tuple(names)


def row_fields(decision):
    """The five primary fields plus the leg diagnostics a fail must retain."""
    legs = tuple(leg["code"] for leg in decision.leg_refusals)
    return {**fields_of(decision), "leg_codes": legs}


def declared_row(row):
    return {**row["expected"], "leg_codes": tuple(row.get("leg_codes", ()))}


def row_mismatches(actual, expected):
    """Names of the row fields that differ, with the leg diagnostics last."""
    names = list(mismatches(actual, expected))
    want = expected.get("leg_codes", MISSING)
    got = actual["leg_codes"]
    if want is MISSING or tuple(got) != tuple(want):
        names.append("leg_codes")
    return tuple(names)


def replay_rows(module, bank):
    """Replay every declared incomplete row and require exactly R01-R04."""
    records = []
    for row in bank.get(INCOMPLETE, {}).get("rows", []):
        stimulus = row["stimulus"]
        decision = module.select(
            stimulus["envelope"],
            verbs=verbs_of(bank),
            observed=stimulus.get("observed", {}),
            origin=stimulus.get("origin", "fixture"),
        )
        actual = row_fields(decision)
        expected = declared_row(row)
        records.append(
            {
                "id": row["id"],
                "expected": expected,
                "actual": actual,
                "mismatches": list(row_mismatches(actual, expected)),
            }
        )
    declared = [record["id"] for record in records]
    return {
        "rows": records,
        "rows_missing": [identifier for identifier in ROW_IDS if identifier not in declared],
        "rows_extra": sorted({name for name in declared if name not in ROW_IDS}),
    }


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def readback(selector, bank_path, *, mode, commit=None, checkout=None, rows=False):
    """Load both objects, replay every declared case and name each mismatch.

    ``rows`` replays the incomplete-row section as well; it stays out of the
    historical ``readback_digest`` so the pinned record is unchanged.
    """
    module = load_selector(selector, unique("selector"))
    bank = json.loads(Path(bank_path).read_text(encoding="utf-8"))
    records = []
    for kind, case in declared_cases(bank):
        stimulus = case["stimulus"]
        decision = module.select(
            stimulus["envelope"],
            verbs=verbs_of(bank),
            observed=stimulus.get("observed", {}),
            origin=stimulus.get("origin", "fixture"),
        )
        actual = fields_of(decision)
        records.append(
            {
                "id": case["id"],
                "kind": kind,
                "expected": case["expected"],
                "actual": actual,
                "mismatches": list(mismatches(actual, case["expected"])),
            }
        )
    core = canonical(
        [
            {"id": record["id"], "actual": record["actual"], "mismatches": record["mismatches"]}
            for record in records
        ]
    )
    declared = [record["id"] for record in records]
    missing = [name for name in REQUIRED_CASES if name not in declared]
    extra = sorted({n for n in declared if n not in REQUIRED_CASES or declared.count(n) > 1})
    section_prefix = {"vectors": "V", "oracles": "O"}
    misplaced = sorted({
        f"{name}@{kind}"
        for name, kind in ((record["id"], record["kind"]) for record in records)
        if name in REQUIRED_CASES and not name.startswith(section_prefix[kind])
    })
    section = (
        replay_rows(module, bank)
        if rows
        else {"rows": [], "rows_missing": [], "rows_extra": []}
    )
    row_core = canonical(
        [
            {"id": row["id"], "actual": row["actual"], "mismatches": row["mismatches"]}
            for row in section["rows"]
        ]
    )
    row_mismatch_count = sum(len(row["mismatches"]) for row in section["rows"])
    return {
        "mode": mode,
        "commit": commit,
        "checkout": None if checkout is None else str(checkout),
        "selector_sha256": sha256(Path(selector).read_bytes()),
        "bank_sha256": sha256(Path(bank_path).read_bytes()),
        "fields": list(FIELDS),
        "cases": records,
        "mismatch_count": sum(len(record["mismatches"]) for record in records),
        "cases_missing": missing,
        "cases_extra": extra,
        "cases_misplaced": misplaced,
        "case_defect_count": len(missing) + len(extra) + len(misplaced),
        "readback_digest": sha256(core.encode("utf-8")),
        "required_row_ids": list(ROW_IDS),
        "rows": section["rows"],
        "rows_missing": section["rows_missing"],
        "rows_extra": section["rows_extra"],
        "row_mismatch_count": row_mismatch_count,
        "row_defect_count": (
            row_mismatch_count + len(section["rows_missing"]) + len(section["rows_extra"])
        ),
        "row_digest": sha256(row_core.encode("utf-8")) if rows else None,
    }


def pinned():
    """The pinned selector, bank and readback, built once per process."""
    if "state" not in _ROOT:
        files = materialise(scratch_root() / "pinned")
        _ROOT["state"] = {
            "files": files,
            "module": load_selector(files[SEL], unique("pinned")),
            "bank": json.loads(files[BANK].read_text(encoding="utf-8")),
            "readback": readback(files[SEL], files[BANK], mode="pinned", commit=PIN),
        }
    return _ROOT["state"]


def worktree_readback(root):
    root = Path(root).resolve()
    return readback(root / SEL, root / BANK, mode="worktree", checkout=root, rows=True)


ROW_FIXTURE_REVISION = "ebe7f3e4315bb801979ec50247563260d0f8cdf7"


def worktree_bank():
    """The bank for the historical worktree controls."""
    if "declared" not in _ROOT:
        _ROOT["declared"] = json.loads(git("show", f"{ROW_FIXTURE_REVISION}:{BANK}"))
    return _ROOT["declared"]


def disposable(revision=ROW_FIXTURE_REVISION):
    """A throwaway copy of the declared revision's two fixture inputs."""
    root = scratch_root() / unique("copy")
    for path in (SEL, BANK):
        destination = root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(git("show", f"{revision}:{path}"))
    return root


def poison_checkout():
    """A scratch checkout with its own HEAD and read-only access to the pin."""
    root = disposable(PIN)
    subprocess.run(["git", "init", "--quiet", "--template=", str(root)], check=True)
    objects = git("rev-parse", "--path-format=absolute", "--git-path", "objects")
    (root / ".git/objects/info/alternates").write_bytes(objects)
    subprocess.run(
        ["git", "-C", str(root), "update-ref", "--no-deref", "HEAD", PIN], check=True,
    )
    test_dir = root / TEST_DIR.relative_to(checkout_root())
    test_dir.mkdir(parents=True)
    for source in (RUNNER, Path(__file__).resolve()):
        (test_dir / source.name).write_bytes(source.read_bytes())
    return root


def replays():
    state = pinned()
    for kind, case in declared_cases(state["bank"]):
        stimulus = case["stimulus"]
        decision = state["module"].select(
            stimulus["envelope"],
            verbs=verbs_of(state["bank"]),
            observed=stimulus.get("observed", {}),
            origin=stimulus.get("origin", "fixture"),
        )
        yield kind, case, decision


def value_mutant(name, got):
    if name == "code":
        return "REQUEST_INVALID" if got is None else got + "-MUTANT"
    if name == "status":
        return got + "-MUTANT"
    if name == "rc":
        return got + 1000
    if name == "literal":
        return "mutant literal" if got is None else got + " mutant"
    return 0 if got is None else got + 1


def type_mutants(name, got):
    """Mutants with a different JSON type, some also with a different value."""
    if name == "rc":
        yield float(got), "rc-integer-to-float"
        if got == 1:
            yield True, "rc-integer-to-boolean"
    elif type(got) is int:
        yield True, "upstream_rc-integer-to-boolean"
    elif got is None:
        yield 0, "upstream_rc-null-to-integer"


def run_wrapper(*args, cwd=None):
    checkout = checkout_root()
    cwd = checkout if cwd is None else cwd
    return subprocess.run(
        ["bash", str(cwd / RUNNER.relative_to(checkout)), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=300,
    )


class ScopeTests(unittest.TestCase):
    def test_declared_memory_scope_is_enforced(self):
        hierarchy, controllers, scope = (
            Path("/proc/self/cgroup").read_text(encoding="utf-8").strip().splitlines()[0].split(":", 2)
        )
        self.assertEqual(hierarchy, "0")
        self.assertEqual(controllers, "")
        self.assertTrue(scope.endswith(".scope"), scope)
        cgroup = Path("/sys/fs/cgroup" + scope)
        self.assertEqual((cgroup / "memory.high").read_text().strip(), "6442450944")
        self.assertEqual((cgroup / "memory.max").read_text().strip(), "8589934592")
        self.assertEqual((cgroup / "memory.swap.max").read_text().strip(), "0")

    def test_wrapper_refuses_arguments_outside_the_fixture_grammar(self):
        cases = (
            ["--live"],
            ["--worktree"],
            ["--worktree", "/nonexistent-checkout", "--readback"],
            ["--readback", "--worktree"],
            ["--worktree", tempfile.mkdtemp(prefix="u01-empty-"), "--readback"],
        )
        for args in cases:
            with self.subTest(args=args):
                done = run_wrapper(*args)
                self.assertEqual(done.returncode, 2, done.stderr[-500:])
                self.assertEqual(done.stderr.strip(), LIMITS + "\n" + REFUSAL)
                self.assertEqual(done.stdout, "")

    def test_readback_command_reproduces_the_pinned_record(self):
        done = run_wrapper("--readback")
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        self.assertIn(LIMITS, done.stderr)
        record = json.loads(done.stdout)
        self.assertEqual(record["readback_digest"], pinned()["readback"]["readback_digest"])
        self.assertEqual(record["mismatch_count"], 0)


class PinTests(unittest.TestCase):
    def test_pins_are_the_recorded_commit_objects(self):
        self.assertEqual(git("rev-parse", PIN).decode().strip(), PIN)
        for path, pin in PINNED.items():
            self.assertEqual(git("rev-parse", f"{PIN}:{path}").decode().strip(), pin)

    def test_materialised_bytes_match_the_pin_before_import(self):
        state = pinned()
        for path, pin in PINNED.items():
            self.assertEqual(blob_id(state["files"][path].read_bytes()), pin)
        self.assertEqual(state["module"].FIELDS, FIELDS)
        self.assertEqual(
            [field.name for field in dataclasses.fields(state["module"].Decision)][:5],
            list(FIELDS),
        )

    def test_a_doctored_pin_or_digest_refuses_before_anything_is_written(self):
        for doctored, digests in ((SEL, None), (BANK, None), (None, {SEL: "0" * 64})):
            with self.subTest(doctored=doctored):
                target = scratch_root() / unique("pin-negative")
                pins = None if doctored is None else dict(PINNED, **{doctored: "0" * 40})
                digests = None if digests is None else dict(DIGESTS, **digests)
                with self.assertRaises(PinMismatch):
                    materialise(target, pins, digests)
                self.assertFalse((target / SEL).exists())
                self.assertFalse((target / BANK).exists())

    def test_pinned_and_worktree_readbacks_agree(self):
        self.assertEqual(
            worktree_readback(disposable())["readback_digest"],
            pinned()["readback"]["readback_digest"],
        )


class ReplayTests(unittest.TestCase):
    def test_bank_declares_thirteen_vectors_and_five_oracles(self):
        bank = pinned()["bank"]
        self.assertEqual(len(bank["vectors"]), 13)
        self.assertEqual(len(bank["oracles"]), 5)
        for kind, case in declared_cases(bank):
            with self.subTest(case=case["id"]):
                self.assertEqual(sorted(case["expected"]), sorted(FIELDS))
                for name in FIELDS:
                    json_type(case["expected"][name])
                self.assertIn("request_id", case["stimulus"]["envelope"])
                self.assertEqual(case["stimulus"].get("origin", "fixture"), "fixture")

    def test_every_replayed_case_matches_its_stored_label(self):
        record = pinned()["readback"]
        self.assertEqual(len(record["cases"]), 18)
        self.assertEqual(
            [case["id"] for case in record["cases"]],
            [f"V{index:02d}" for index in range(1, 14)] + [f"O{index:02d}" for index in range(1, 6)],
        )
        for case in record["cases"]:
            with self.subTest(case=case["id"]):
                self.assertEqual(case["mismatches"], [])
                for name in FIELDS:
                    self.assertEqual(json_type(case["actual"][name]), json_type(case["expected"][name]))
                    self.assertEqual(case["actual"][name], case["expected"][name])
        self.assertEqual(record["mismatch_count"], 0)

    def test_replay_reads_the_stimulus_envelope_and_observed(self):
        state = pinned()
        for kind, case, decision in replays():
            with self.subTest(case=case["id"]):
                if kind == "vectors":
                    self.assertEqual(decision.stage, case["stage"])
                    self.assertEqual(decision.retry, case["retry"])
                if decision.refusal is not None:
                    self.assertEqual(
                        decision.refusal["request_id"],
                        case["stimulus"]["envelope"]["request_id"],
                    )
        lease = next(case for case in state["bank"]["vectors"] if case["id"] == "V07")
        with self.assertRaises(state["module"].OutcomeError) as raised:
            state["module"].select(
                lease["stimulus"]["envelope"],
                verbs=verbs_of(state["bank"]),
                observed={},
                origin="fixture",
            )
        self.assertEqual(raised.exception.code, "no_outcome")


class MutationTests(unittest.TestCase):
    def test_one_field_mutation_reports_only_that_name(self):
        seen = 0
        for kind, case, decision in replays():
            self.assertEqual(mismatches(fields_of(decision), case["expected"]), ())
            for name in FIELDS:
                value = value_mutant(name, getattr(decision, name))
                mutant = dataclasses.replace(decision, **{name: value})
                with self.subTest(case=case["id"], field=name):
                    self.assertEqual(mismatches(fields_of(mutant), case["expected"]), (name,))
                seen += 1
        self.assertEqual(seen, 18 * len(FIELDS))

    def test_named_type_mutations_are_reported(self):
        observed = {}
        for kind, case, decision in replays():
            for name in ("rc", "upstream_rc"):
                got = getattr(decision, name)
                for value, label in type_mutants(name, got):
                    mutant = dataclasses.replace(decision, **{name: value})
                    with self.subTest(case=case["id"], mutation=label):
                        self.assertEqual(mismatches(fields_of(mutant), case["expected"]), (name,))
                    observed.setdefault(label, {})[case["id"]] = got
        self.assertEqual(
            {case: value for case, value in observed["rc-integer-to-float"].items() if value == 3},
            {"V02": 3, "V03": 3, "V07": 3, "V08": 3, "V10": 3, "O04": 3},
        )
        self.assertEqual(observed["rc-integer-to-boolean"], {"V12": 1, "O03": 1})
        self.assertEqual(observed["upstream_rc-integer-to-boolean"], {"V07": 3, "V10": 70, "O04": 3})
        nulls = observed["upstream_rc-null-to-integer"]
        self.assertEqual(len(nulls), 15)
        for carried in ("V07", "V10", "O04"):
            self.assertNotIn(carried, nulls)
        self.assertIsNone(nulls["V01"])

    def test_witness_is_stricter_than_the_module_helper(self):
        blind = {}
        for kind, case, decision in replays():
            for value, label in type_mutants("rc", decision.rc):
                mutant = dataclasses.replace(decision, rc=value)
                with self.subTest(case=case["id"], mutation=label):
                    self.assertEqual(pinned()["module"].field_mismatches(mutant, case["expected"]), {})
                    self.assertEqual(mismatches(fields_of(mutant), case["expected"]), ("rc",))
                blind.setdefault(label, {})[case["id"]] = decision.rc
        self.assertEqual(len(blind["rc-integer-to-float"]), 18)
        self.assertEqual(blind["rc-integer-to-boolean"], {"V12": 1, "O03": 1})
        for kind, case, decision in replays():
            if decision.upstream_rc != 3:
                continue
            mutant = dataclasses.replace(decision, upstream_rc=True)
            with self.subTest(case=case["id"], mutation="upstream_rc-integer-to-boolean"):
                self.assertEqual(
                    sorted(pinned()["module"].field_mismatches(mutant, case["expected"])),
                    ["upstream_rc"],
                )
                self.assertEqual(mismatches(fields_of(mutant), case["expected"]), ("upstream_rc",))


def replay_process(*args, expect=0):
    """Replay through the declared wrapper as a fresh process, never in memory."""
    done = run_wrapper(*args)
    if done.returncode != expect:
        raise AssertionError(done.stderr[-500:] or done.stdout[-500:])
    return json.loads(done.stdout)


def assert_pinned_intact(case, root):
    """Compare every byte of a fresh pinned record from the checkout under test."""
    done = run_wrapper("--readback", cwd=root)
    record = pinned()["readback"]
    case.assertEqual(done.stdout, json.dumps(record, indent=1, sort_keys=True) + "\n")
    case.assertEqual(done.returncode, 0, done.stderr[-500:])


class PoisonTests(unittest.TestCase):
    """Poison one object of a disposable checkout and replay it out of process."""

    def clean_checkout(self, root):
        record = replay_process("--worktree", str(root), "--readback", expect=1)
        self.assertEqual(record["readback_digest"], HISTORICAL_DIGEST)
        self.assertEqual(record["mismatch_count"], 0)
        self.assertEqual(record["case_defect_count"], 0)
        self.assertEqual(record["rows_missing"], list(ROW_IDS))
        self.assertEqual(record["row_defect_count"], len(ROW_IDS))
        return record

    def test_poisoned_copy_selector_leaves_the_pinned_readback_identical(self):
        baseline = pinned()["readback"]["readback_digest"]
        root = poison_checkout()
        before = self.clean_checkout(root)
        assert_pinned_intact(self, root)
        selector = root / SEL
        clean = selector.read_bytes()
        selector.write_bytes(clean + SELECTOR_POISON.encode("utf-8"))
        poisoned = replay_process("--worktree", str(root), "--readback", expect=1)
        self.assertNotEqual(poisoned["readback_digest"], baseline)
        self.assertEqual(poisoned["cases"][0]["mismatches"], ["code", "status", "rc", "literal"])
        self.assertEqual(
            sorted({case["id"] for case in poisoned["cases"] if case["mismatches"]}),
            sorted({case["id"] for case in pinned()["readback"]["cases"]} - {"V11"}),
        )
        assert_pinned_intact(self, root)
        selector.write_bytes(clean)
        assert_pinned_intact(self, root)
        self.assertEqual(self.clean_checkout(root), before)

    def test_poisoned_copy_bank_leaves_the_pinned_readback_identical(self):
        baseline = pinned()["readback"]["readback_digest"]
        root = poison_checkout()
        before = self.clean_checkout(root)
        assert_pinned_intact(self, root)
        bank_path = root / BANK
        clean = bank_path.read_bytes()
        bank = json.loads(clean)
        bank["vectors"][0]["expected"]["literal"] = "poisoned literal"
        bank["oracles"][0]["expected"]["rc"] = 5.5
        bank_path.write_text(json.dumps(bank), encoding="utf-8")
        poisoned = replay_process("--worktree", str(root), "--readback", expect=1)
        self.assertNotEqual(poisoned["readback_digest"], baseline)
        self.assertEqual(
            {case["id"]: case["mismatches"] for case in poisoned["cases"] if case["mismatches"]},
            {"V01": ["literal"], "O01": ["rc"]},
        )
        assert_pinned_intact(self, root)
        bank_path.write_bytes(clean)
        assert_pinned_intact(self, root)
        self.assertEqual(self.clean_checkout(root), before)


class CompletenessTests(unittest.TestCase):
    def test_the_command_requires_every_vector_and_oracle_by_identifier(self):
        for mutate, missing, extra in (
            (lambda bank: bank.update(vectors=[], oracles=[]), list(REQUIRED_CASES), []),
            (lambda bank: bank.update(vectors=bank["vectors"][:4] + bank["vectors"][5:]), ["V05"], []),
            (lambda bank: bank.update(vectors=bank["vectors"] + [bank["vectors"][2]]), [], ["V03"]),
        ):
            root = disposable()
            bank = json.loads((root / BANK).read_text(encoding="utf-8"))
            mutate(bank)
            (root / BANK).write_text(json.dumps(bank), encoding="utf-8")
            record = replay_process("--worktree", str(root), "--readback", expect=1)
            self.assertEqual(
                [record["mismatch_count"], record["cases_missing"], record["cases_extra"],
                 record["case_defect_count"]],
                [0, missing, extra, len(missing) + len(extra)],
            )

    def test_moving_a_vector_to_oracles_preserves_digest_but_refuses(self):
        root = disposable()
        bank_path = root / BANK
        bank = json.loads(bank_path.read_bytes())
        bank["oracles"].insert(0, bank["vectors"].pop())
        bank_path.write_text(json.dumps(bank), encoding="utf-8")
        record = replay_process("--worktree", str(root), "--readback", expect=1)
        self.assertEqual(record["cases_misplaced"], ["V13@oracles"])
        self.assertEqual(record["case_defect_count"], 1)
        self.assertEqual(record["mismatch_count"], 0)
        self.assertEqual(record["row_defect_count"], 0)
        self.assertEqual(record["readback_digest"], HISTORICAL_DIGEST)


class LiveTests(unittest.TestCase):
    def test_no_origin_outside_the_fixture_can_be_selected(self):
        state = pinned()
        self.assertEqual(state["module"].ADMITTED_ORIGINS, ("fixture",))
        case = next(case for case in state["bank"]["vectors"] if case["id"] == "V11")
        for origin in ("live", "platform", "studio"):
            with self.subTest(origin=origin):
                with self.assertRaises(state["module"].LivePathRefused):
                    state["module"].select(
                        case["stimulus"]["envelope"],
                        verbs=verbs_of(state["bank"]),
                        observed=case["stimulus"]["observed"],
                        origin=origin,
                    )


class IncompleteRowTests(unittest.TestCase):
    def test_pinned_record_stays_the_historical_readback(self):
        record = pinned()["readback"]
        self.assertEqual(record["readback_digest"], HISTORICAL_DIGEST)
        self.assertEqual(record["rows"], [])
        self.assertEqual(record["rows_missing"], [])
        self.assertEqual(record["row_defect_count"], 0)
        self.assertEqual(record["required_row_ids"], list(ROW_IDS))
        self.assertNotIn(INCOMPLETE, pinned()["bank"])

    def test_bank_declares_exactly_the_four_required_rows(self):
        section = worktree_bank()[INCOMPLETE]
        self.assertEqual(section["cite"], "VISION_SDK_CONTRACT.md:153")
        self.assertEqual([row["id"] for row in section["rows"]], list(ROW_IDS))
        for row in section["rows"]:
            with self.subTest(row=row["id"]):
                self.assertEqual(declared_row(row), REQUIRED_ROWS[row["id"]])
                self.assertEqual(row["stimulus"]["origin"], "fixture")

    def test_worktree_readback_replays_the_four_required_rows(self):
        record = worktree_readback(disposable())
        self.assertEqual([row["id"] for row in record["rows"]], list(ROW_IDS))
        self.assertEqual(record["rows_missing"], [])
        self.assertEqual(record["rows_extra"], [])
        self.assertEqual(record["row_mismatch_count"], 0)
        self.assertEqual(record["row_defect_count"], 0)
        self.assertEqual(record["mismatch_count"], 0)
        self.assertEqual(record["readback_digest"], HISTORICAL_DIGEST)
        actual = {row["id"]: row["actual"] for row in record["rows"]}
        for identifier, required in REQUIRED_ROWS.items():
            with self.subTest(row=identifier):
                for name in FIELDS:
                    self.assertEqual(json_type(actual[identifier][name]), json_type(required[name]))
                    self.assertEqual(actual[identifier][name], required[name])
                self.assertEqual(actual[identifier]["leg_codes"], required["leg_codes"])
        self.assertEqual(
            [actual["R01"][name] for name in ("code", "status", "rc")],
            ["EVIDENCE_MISSING", "incomplete", 3],
        )
        self.assertEqual(
            [actual["R02"][name] for name in ("code", "status", "rc")],
            ["POOL_TIMEOUT", "incomplete", 3],
        )
        self.assertEqual(
            [actual["R03"][name] for name in ("code", "status", "rc")], [None, "fail", 1]
        )
        self.assertEqual(actual["R03"]["leg_codes"], ("POOL_TIMEOUT",))
        self.assertEqual(
            [actual["R04"][name] for name in ("code", "status", "rc", "literal", "upstream_rc")],
            ["INTERNAL_ERROR", "error", 3, "native pool helper exited", 70],
        )

    def test_omitting_a_row_names_the_missing_identifier(self):
        baseline = pinned()["readback"]["readback_digest"]
        root = disposable()
        bank_path = root / BANK
        clean = bank_path.read_bytes()
        bank = json.loads(clean)
        bank[INCOMPLETE]["rows"] = [row for row in bank[INCOMPLETE]["rows"] if row["id"] != "R03"]
        bank_path.write_text(json.dumps(bank), encoding="utf-8")
        record = worktree_readback(root)
        self.assertEqual(record["rows_missing"], ["R03"])
        self.assertEqual([row["id"] for row in record["rows"]], ["R01", "R02", "R04"])
        self.assertEqual(record["rows_extra"], [])
        self.assertEqual(record["row_mismatch_count"], 0)
        self.assertEqual(record["row_defect_count"], 1)
        self.assertEqual(record["mismatch_count"], 0)
        done = run_wrapper("--worktree", str(root), "--readback")
        self.assertEqual(done.returncode, 1, done.stderr[-500:])
        self.assertEqual(json.loads(done.stdout)["rows_missing"], ["R03"])
        self.assertEqual(pinned()["readback"]["readback_digest"], baseline)
        bank_path.write_bytes(clean)
        restored = worktree_readback(root)
        self.assertEqual(restored["rows_missing"], [])
        self.assertEqual(restored["row_defect_count"], 0)

    def test_an_undeclared_row_identifier_is_reported(self):
        root = disposable()
        bank_path = root / BANK
        clean = bank_path.read_bytes()
        bank = json.loads(clean)
        bank[INCOMPLETE]["rows"] = bank[INCOMPLETE]["rows"] + [
            dict(bank[INCOMPLETE]["rows"][2], id="R05")
        ]
        bank_path.write_text(json.dumps(bank), encoding="utf-8")
        record = worktree_readback(root)
        self.assertEqual(record["rows_extra"], ["R05"])
        self.assertEqual(record["rows_missing"], [])
        self.assertEqual(record["row_defect_count"], 1)
        bank_path.write_bytes(clean)
        self.assertEqual(worktree_readback(root)["row_defect_count"], 0)

    def test_a_wrong_expected_upstream_rc_names_only_that_field(self):
        root = disposable()
        bank_path = root / BANK
        clean = bank_path.read_bytes()
        bank = json.loads(clean)
        row = next(entry for entry in bank[INCOMPLETE]["rows"] if entry["id"] == "R04")
        row["expected"]["upstream_rc"] = None
        bank_path.write_text(json.dumps(bank), encoding="utf-8")
        record = worktree_readback(root)
        self.assertEqual(record["rows_missing"], [])
        self.assertEqual(
            {entry["id"]: entry["mismatches"] for entry in record["rows"] if entry["mismatches"]},
            {"R04": ["upstream_rc"]},
        )
        self.assertEqual(record["row_mismatch_count"], 1)
        self.assertEqual(record["row_defect_count"], 1)
        self.assertEqual(record["mismatch_count"], 0)
        done = run_wrapper("--worktree", str(root), "--readback")
        self.assertEqual(done.returncode, 1, done.stderr[-500:])
        self.assertEqual(
            {
                entry["id"]: entry["mismatches"]
                for entry in json.loads(done.stdout)["rows"]
                if entry["mismatches"]
            },
            {"R04": ["upstream_rc"]},
        )
        bank_path.write_bytes(clean)
        self.assertEqual(worktree_readback(root)["row_defect_count"], 0)

    def test_a_dropped_leg_refusal_is_reported_for_that_row_alone(self):
        root = disposable()
        selector = root / SEL
        clean = selector.read_bytes()
        selector.write_bytes(clean + ROW_POISON.encode("utf-8"))
        record = worktree_readback(root)
        self.assertEqual(
            {entry["id"]: entry["mismatches"] for entry in record["rows"] if entry["mismatches"]},
            {"R03": ["leg_codes"]},
        )
        self.assertEqual(record["rows_missing"], [])
        self.assertEqual(record["mismatch_count"], 0)
        selector.write_bytes(clean)
        self.assertEqual(worktree_readback(root)["row_defect_count"], 0)

    def test_row_witness_compares_type_and_value(self):
        required = REQUIRED_ROWS["R04"]
        self.assertEqual(row_mismatches(dict(required), required), ())
        for name, value in (("upstream_rc", 70.0), ("rc", 3.0)):
            with self.subTest(field=name, mutation="value-equal type-different"):
                mutant = dict(required, **{name: value})
                self.assertEqual(mutant[name], required[name])
                self.assertEqual(row_mismatches(mutant, required), (name,))
        boolean = dict(REQUIRED_ROWS["R03"], rc=True)
        self.assertEqual(boolean["rc"], REQUIRED_ROWS["R03"]["rc"])
        self.assertEqual(row_mismatches(boolean, REQUIRED_ROWS["R03"]), ("rc",))
        for name, value in (
            ("upstream_rc", 71),
            ("literal", None),
            ("code", None),
            ("status", "ok"),
            ("leg_codes", ("POOL_TIMEOUT",)),
        ):
            with self.subTest(field=name, mutation="value-different"):
                self.assertEqual(row_mismatches(dict(required, **{name: value}), required), (name,))


class AggregateTests(unittest.TestCase):
    def test_worktree_command_reads_both_objects_from_the_named_checkout(self):
        root = disposable()
        done = run_wrapper("--worktree", str(root), "--readback")
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        record = json.loads(done.stdout)
        self.assertEqual(record["mode"], "worktree")
        self.assertEqual(Path(record["checkout"]), root)
        self.assertEqual(record["mismatch_count"], 0)
        self.assertEqual(len(record["cases"]), 18)
        self.assertEqual(record["readback_digest"], pinned()["readback"]["readback_digest"])
        bank_path = root / BANK
        bank = json.loads(bank_path.read_text(encoding="utf-8"))
        bank["vectors"][0]["expected"]["status"] = "poisoned"
        bank_path.write_text(json.dumps(bank), encoding="utf-8")
        poisoned = json.loads(run_wrapper("--worktree", str(root), "--readback").stdout)
        self.assertEqual(poisoned["mismatch_count"], 1)
        self.assertEqual(poisoned["cases"][0]["mismatches"], ["status"])
        self.assertEqual(pinned()["readback"]["readback_digest"], record["readback_digest"])


def readback_command(argv):
    """The explicit selector: pinned by default, or both objects from --worktree."""
    argv = list(argv)
    if argv == ["--readback"]:
        files = materialise(scratch_root() / "cli-pinned")
        return readback(files[SEL], files[BANK], mode="pinned", commit=PIN)
    if len(argv) == 3 and argv[0] == "--worktree" and argv[2] == "--readback":
        root = Path(argv[1])
        if not (root / SEL).is_file() or not (root / BANK).is_file():
            return None
        return worktree_readback(root)
    return None


def main(argv):
    if "--readback" not in argv:
        return
    record = readback_command(argv)
    if record is None:
        print(REFUSAL, file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(record, indent=1, sort_keys=True))
    defects = record["mismatch_count"] + record["case_defect_count"] + record["row_defect_count"]
    raise SystemExit(0 if defects == 0 else 1)


if __name__ == "__main__":
    main(sys.argv[1:]) or unittest.main(verbosity=2)
