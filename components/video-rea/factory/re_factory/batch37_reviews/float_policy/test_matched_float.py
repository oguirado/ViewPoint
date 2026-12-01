# SPDX-License-Identifier: AGPL-3.0-only
"""Replay the matched-float run control that the release ledger could not measure.

`contracts/loop9/release/verify_release.py` changed twice. At 2942c8c381 the
release entry point took the caller's policy as the policy in force and required
only that `scoped_run.passed` be an integer; at a1b75eecad it reads the policy
from `FROZEN_AUTHORITY` and refuses any supplied copy that does not restate it,
in type as well as in value.

The defect this unit answers is a misattributed measurement: the accepted
receipt named `test_restated_policy_must_restate_the_types` as the test that
measures the integral-float policy, but that test built its bundle once with an
integer `passed=18` and changed only the supplied policy. It never submitted the
`passed=18.0` fixture, so it never produced the refusal it was credited with.

The fixtures here are the pair that was missing. The integral-float policy is the
frozen policy with only `test_count` spelled `18.0`, with `mutable_revisions`
kept as the frozen tuple. That policy offered against a run whose `passed` is
that same `18.0` is refused by 2942c8c381 as
`release_scoped_run_type: passed=float`, before the policy is consulted at all.
The same bundle bytes replayed against a1b75eecad are refused earlier, as
`release_authority_override: policy`, because `18.0` does not restate the frozen
`18`. Omitting the policy keyword leaves the run-type refusal standing on the
fixed revision too, so the run control is not what changed between them.

Changing one field separates the two: with `passed=18` and the same `18.0`
policy, 2942c8c381 releases, because `18 == 18.0` satisfies its count comparison
once the type gate has admitted the run. a1b75eecad still refuses that policy,
and with the matched `18` policy it releases. The matched pair therefore
releases on both revisions while the integral-float pair refuses on both, and
the refusal reason - not the outcome - is what moved.

Each revision is materialized from its own tracked blobs into its own temporary
root, and each call runs in a fresh interpreter whose `contracts` package is
that root; the run reports the module bytes it imported, so the revision behind
an outcome is identified from the code that ran and not from the table's label.
That root is also enforced: a call whose interpreter imports some other
`contracts` package is refused by name instead of answered, and one control runs
a declared call from a decoy root to show the refusal rather than assume it.
`outcomes.json` records that identification for every call together with its
serialized inputs, policy presence and result.

Nothing here publishes, promotes or boots: both revisions are offline fixtures,
the release receipt is synthetic, and the live release route is never opened. No
test reads `HEAD` or requires the worker checkout to be either revision.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SURFACE = Path(__file__).resolve().parent
OUTCOMES = SURFACE / "outcomes.json"
MODULE = "components/video-rea/contracts/loop9/release/verify_release.py"
# The revision root is the tree that makes `contracts` importable, so the fixture
# root is the historical checkout's own package root.
IMPORT_ROOT = "components/video-rea"
# The tracked fixtures each revision needs to answer one release decision on its
# own: the verifier, the two modules it imports, both pinned manifests and the
# review schema those manifests pin.
FIXTURES = (
    MODULE,
    "components/video-rea/contracts/loop9/verify.py",
    "components/video-rea/contracts/pins.py",
    "components/video-rea/contracts/PINS.json",
    "components/video-rea/contracts/loop9/PINS.json",
    "components/video-rea/contracts/loop9/loop9_review.schema.json",
)
# The keywords that could carry a receipt into the decision. All three are passed
# for a synthetic receipt and none of them for the control, so "offered" is exact.
RECEIPT_ARGUMENTS = ("external_receipt_bytes", "external_receipt_sha256",
                     "external_receipt_coordinate")
# The synthetic receipt coordinate. It is deliberately not a live path: no run
# here reopens a real release receipt, and the release it allows is fixture-only.
SYNTHETIC = "fixture/synthetic/release_receipt.json"
ROW_FIELDS = {"case", "revision", "module_sha256", "policy", "run", "serialized",
              "receipt", "bundle_sha256", "result"}

# One fresh interpreter, importing the historical package from the root it is
# given. It builds the review, the bundle and the synthetic receipt from that
# root's own frozen coordinate, frozen policy and pinned schema, so the fixture
# belongs to the revision under replay and to no other tree. `policy` is the
# number the supplied copy restates `test_count` as, or null to omit the keyword.
DRIVER = r'''# Read once by a fresh interpreter: the revision root is the only source.
import hashlib
import json
import os
import pathlib
import sys

import contracts
from jsonschema import Draft202012Validator

from contracts.pins import canonical_digest
from contracts.loop9.verify import ContractError, decode_json, raw_digest
from contracts.loop9.release import verify_release as subject

tree = pathlib.Path(sys.argv[1])
case = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))

contracts_root = pathlib.Path(os.path.realpath(contracts.__path__[0]))
expected = pathlib.Path(os.path.realpath(tree / "contracts"))
module_path = pathlib.Path(os.path.realpath(subject.__file__))
if contracts_root != expected or module_path.parent != expected / "loop9" / "release":
    print(json.dumps({"refused": {"code": "replay_root", "detail": str(module_path)}}))
    raise SystemExit(3)

coordinate = dict(subject.FROZEN_COORDINATE)
frozen = dict(subject.RELEASE_POLICY)
nested = decode_json((expected / "loop9" / "PINS.json").read_bytes())
schema = decode_json((expected / "loop9" / "loop9_review.schema.json").read_bytes())

review = {
    "schema": subject.REVIEW_SCHEMA,
    "run_id": "matched-float-policy-replay",
    "generation": 0,
    "contract_manifest_sha256": coordinate["nested_manifest_sha256"],
    "schema_sha256": nested["files"]["loop9_review.schema.json"],
    "origin": "fixture",
    "promotion": False,
    "assignment_id": "matched-float-policy-replay",
    "candidate_sha256": canonical_digest(coordinate),
    "pack_sha256": "d" * 64,
    "attempt": 1,
    "author": {"id": "rea-contracts-owner", "family": "anthropic-claude",
               "revision": "sol-6.2-xhigh"},
    "reviewer": {"id": "glm-seat", "family": frozen["reviewer_family"],
                 "revision": "glm-high-1125"},
    "eligibility": {"schema": "fixture.release-policy/v1", "sha256": "c" * 64,
                    "producer": "fixture-policy"},
    "verdict": "accept",
    "reopened_evidence": [{
        "artifact": {"schema": subject.NESTED_SCHEMA,
                     "sha256": coordinate["nested_manifest_sha256"],
                     "producer": "rea-contracts-owner"},
        "coordinate": frozen["nested_coordinate"],
    }],
    "blocking_findings": [],
    "nonblocking_findings": [],
    "prior_review": None,
}
bundle = {
    "schema": subject.BUNDLE_SCHEMA,
    "assignment_id": "matched-float-policy-replay",
    "coordinate": coordinate,
    "scoped_run": {"command_sha256": raw_digest(subject.FROZEN_RUN_COMMAND.encode("utf-8")),
                   "rc": 0, "passed": case["passed"], "failed": 0,
                   "candidate_sha256": canonical_digest(coordinate)},
    "release_scope": frozen["scope"],
    "manifest_release_verdict": "release",
    "review": review,
    "adjudication": {"id": frozen["adjudicator_id"], "family": "astra-adjudication",
                     "revision": "astra-1125", "disposition": "release"},
}
bundle_bytes = (json.dumps(bundle, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
# Read back from the bytes that were submitted, so the spelling and the type
# below describe the serialized input and not the object that built it.
serialized = json.loads(bundle_bytes.decode("utf-8"))


def plain(policy):
    return {name: (list(value) if isinstance(value, tuple) else value)
            for name, value in policy.items()}


observation = {
    "case": case["case"],
    "root": str(tree),
    "module": str(module_path),
    "module_sha256": hashlib.sha256(module_path.read_bytes()).hexdigest(),
    "package": str(contracts_root),
    "review": dict(review["reviewer"]),
    "review_valid": next(iter(Draft202012Validator(schema).iter_errors(review)), None) is None,
    "bundle_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
    "frozen_coordinate": coordinate,
    "frozen_policy": plain(frozen),
    "supplied_policy": None,
    "policy_types": None,
    "test_count_spelling": None,
    "passed_spelling": json.dumps(serialized["scoped_run"]["passed"]),
    "passed_type": type(serialized["scoped_run"]["passed"]).__name__,
}
arguments = {"custody_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
             "manifest_root": expected}
if case["policy"] is not None:
    # The frozen policy with only `test_count` changed. dict() keeps the
    # `mutable_revisions` tuple, which is what makes the copy a restatement.
    policy = dict(frozen)
    policy["test_count"] = case["policy"]
    if case.get("mutable_revisions") == "list":
        policy["mutable_revisions"] = list(policy["mutable_revisions"])
    arguments["policy"] = policy
    observation["supplied_policy"] = plain(policy)
    observation["policy_types"] = {name: type(value).__name__ for name, value in policy.items()}
    observation["test_count_spelling"] = json.dumps(policy["test_count"])
if case["receipt"] == "synthetic":
    receipt = {
        "schema": subject.RECEIPT_SCHEMA,
        "coordinate": "fixture/synthetic/release_receipt.json",
        "review_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
        "candidate_sha256": canonical_digest(coordinate),
        "released_manifest_sha256": coordinate["nested_manifest_sha256"],
        "adjudication": {"schema": subject.ADJUDICATION_SCHEMA,
                         "sha256": canonical_digest(bundle["adjudication"]),
                         "producer": bundle["adjudication"]["id"]},
    }
    receipt_bytes = (json.dumps(receipt, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    arguments["external_receipt_bytes"] = receipt_bytes
    arguments["external_receipt_sha256"] = hashlib.sha256(receipt_bytes).hexdigest()
    arguments["external_receipt_coordinate"] = receipt["coordinate"]
observation["arguments"] = sorted(arguments)
try:
    observation["record"] = subject.release_decision(bundle_bytes, **arguments)
except ContractError as error:
    code, _, detail = str(error).partition(": ")
    observation["refusal"] = {"code": code, "detail": detail}
print(json.dumps(observation, sort_keys=True))
'''


class FixtureError(ValueError):
    """A fixture the replay needs is missing, named by the object that is absent."""

    def __init__(self, code, name):
        self.code = code
        self.name = name
        super().__init__(f"{code}: {name}")


class ReplayMismatch(AssertionError):
    """A declared call does not match the call that ran, named by field."""

    def __init__(self, case, field, detail):
        self.case = case
        self.field = field
        super().__init__(f"{case}: {field}: {detail}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def repository_root(start):
    """The checkout holding the historical objects, found without reading text."""
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    raise FixtureError("repository", str(start))


class GitReader:
    """Reads tracked objects from the repository with no ambient Git override.

    Only object lookups are issued, so the worker's checked-out state, index,
    branch and `HEAD` are never consulted for anything this file records.
    """

    def __init__(self, root):
        self.root = root
        self.commands = []

    def run(self, *arguments):
        self.commands.append(arguments)
        environment = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", ""),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "LC_ALL": "C",
        }
        try:
            return subprocess.run(["git", *arguments], cwd=self.root, env=environment,
                                  capture_output=True, check=False)
        except OSError as error:
            raise FixtureError("git", " ".join(arguments)) from error

    def commit(self, revision):
        """The full commit OID a revision name resolves to, or a refusal naming it."""
        done = self.run("rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}")
        if done.returncode != 0 or not done.stdout.strip():
            raise FixtureError("revision", revision)
        return done.stdout.decode().strip()

    def blob(self, revision, path):
        """The bytes tracked at a path in a revision, or a refusal naming the object."""
        name = f"{revision}:{path}"
        found = self.run("rev-parse", "--verify", "--quiet", name)
        if found.returncode != 0 or not found.stdout.strip():
            raise FixtureError("object", name)
        data = self.run("cat-file", "-p", found.stdout.decode().strip())
        if data.returncode != 0:
            raise FixtureError("object", name)
        return data.stdout


def materialize(reader, revision, destination, fixtures=FIXTURES):
    """Write one revision's tracked fixtures beneath its own import root.

    Every blob is read before anything is written, so a missing object leaves no
    half-built root behind and the refusal names the object that is absent.
    """
    contents = [(path, reader.blob(revision, path)) for path in fixtures]
    tree = Path(destination) / "tree"
    for path, data in contents:
        target = tree / path[len(IMPORT_ROOT) + 1:]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return tree


def replay(tree, case, cwd=None):
    """Run one decision in a fresh interpreter that imports from this root.

    `cwd` is the working directory of that interpreter, and it is searched for
    `contracts` before the root handed in argv, so passing another directory is
    how the driver's own root check is exercised rather than assumed.
    """
    cases = Path(tree).parent / "cases"
    cases.mkdir(parents=True, exist_ok=True)
    request = cases / f"{case['case']}.json"
    request.write_text(json.dumps({"case": case["case"],
                                   "policy": case["policy"]["test_count"],
                                   "passed": case["run"]["passed"],
                                   "receipt": case["receipt"],
                                   "mutable_revisions": case.get("mutable_revisions",
                                                                 "tuple")},
                                  sort_keys=True), encoding="utf-8")
    environment = dict(os.environ, PYTHONPATH=str(tree), PYTHONDONTWRITEBYTECODE="1")
    environment.pop("PYTHONHOME", None)
    done = subprocess.run([sys.executable, "-B", "-c", DRIVER, str(tree), str(request)],
                          cwd=str(tree if cwd is None else cwd), env=environment,
                          capture_output=True, text=True)
    try:
        printed = json.loads(done.stdout)
    except ValueError as error:
        raise FixtureError("replay", f"{case['case']}: {done.stderr.strip()[-400:]}") from error
    if "refused" in printed:
        raise FixtureError(printed["refused"]["code"], printed["refused"]["detail"])
    if done.returncode != 0:
        raise FixtureError("replay", f"{case['case']}: {done.stderr.strip()[-400:]}")
    return printed


def identify_revision(module_digests, module_sha256):
    """The revision whose module bytes produced an outcome, by digest alone."""
    matches = [name for name, value in module_digests.items() if value == module_sha256]
    if not matches:
        raise FixtureError("revision_of_run", module_sha256)
    if len(matches) > 1:
        raise FixtureError("revision_of_run", "ambiguous " + module_sha256)
    return matches[0]


def observe(module_digests, recorded):
    """One observed call: the revision that ran, the inputs offered and the result."""
    record = recorded.get("record")
    if record is None:
        refusal = recorded["refusal"]
        result = {"refusal": refusal["code"], "detail": refusal["detail"]}
    else:
        receipt = record["external_receipt"]
        result = {"state": record["state"],
                  "released_sha256": record["released_sha256"],
                  "external_receipt": None if receipt is None else {
                      "coordinate": receipt["coordinate"], "sha256": receipt["sha256"]}}
    offered = sorted(set(recorded["arguments"]) & set(RECEIPT_ARGUMENTS))
    supplied = recorded["supplied_policy"]
    return {
        "case": recorded["case"],
        "revision": identify_revision(module_digests, recorded["module_sha256"]),
        "module_sha256": recorded["module_sha256"],
        "module": recorded["module"],
        "root": recorded["root"],
        "package": recorded["package"],
        "review": recorded["review"],
        "review_valid": recorded["review_valid"],
        "bundle_sha256": recorded["bundle_sha256"],
        "frozen_coordinate": recorded["frozen_coordinate"],
        "frozen_policy": recorded["frozen_policy"],
        "supplied_policy": supplied,
        "policy_types": recorded["policy_types"],
        "passed_type": recorded["passed_type"],
        "serialized": {"passed": recorded["passed_spelling"],
                       "test_count": recorded["test_count_spelling"]},
        "arguments": recorded["arguments"],
        "policy": {"present": supplied is not None,
                   "test_count": (supplied or {}).get("test_count")},
        "receipt": "synthetic" if offered else "AUSENTE",
        "record": record,
        "result": result,
    }


class MatchedFloatPolicyTests(unittest.TestCase):
    """Every declared call is replayed from its own revision root and matched."""

    @classmethod
    def setUpClass(cls):
        cls.outcomes = json.loads(OUTCOMES.read_text(encoding="utf-8"))
        cls.revisions = cls.outcomes["revisions"]
        cls.reader = GitReader(repository_root(SURFACE))
        # Which revision produced an outcome is read from the module bytes that
        # ran, so the table's label is never its own evidence.
        cls.module_digests = {name: digest(cls.reader.blob(oid, MODULE))
                              for name, oid in cls.revisions.items()}
        cls.recorded = {}
        cls.trees = {}
        for name, oid in cls.revisions.items():
            temporary = tempfile.TemporaryDirectory()
            cls.addClassCleanup(temporary.cleanup)
            cls.trees[name] = materialize(cls.reader, oid, temporary.name)
            for row in cls.outcomes["calls"]:
                if row["revision"] != name:
                    continue
                cls.recorded[row["case"]] = replay(cls.trees[name], row)
        cls.matched = None

    def observed(self):
        """The calls that ran, each attributed to the revision its bytes name."""
        if self.matched is None:
            self.matched = {case: observe(self.module_digests, recorded)
                            for case, recorded in self.recorded.items()}
        return self.matched

    def by_case(self):
        return self.observed()

    # -- helpers -----------------------------------------------------------

    def temporary(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)

    def rows(self):
        return json.loads(json.dumps(self.outcomes["calls"]))

    def row(self, rows, case):
        found = [row for row in rows if row["case"] == case]
        self.assertEqual(len(found), 1, case)
        return found[0]

    def swap(self, first, second, field):
        rows = self.rows()
        left, right = self.row(rows, first), self.row(rows, second)
        left[field], right[field] = right[field], left[field]
        return rows

    def compare(self, rows, observations):
        """Match each declared call to the call that ran, naming the first mismatch."""
        matched, names = [], set()
        for row in rows:
            case = row["case"]
            name = row["revision"]
            if case in names:
                raise ReplayMismatch(case, "case", "duplicate case name")
            names.add(case)
            if name not in self.revisions:
                raise ReplayMismatch(case, "revision", f"undeclared revision {name}")
            # The declared revision has to be the commit that carries the module
            # bytes the row records, so a swapped revision cannot borrow them.
            if self.module_digests[name] != row["module_sha256"]:
                raise ReplayMismatch(case, "revision",
                                     f"{self.revisions[name]} does not carry module "
                                     f"{row['module_sha256']}")
            observed = observations.get(case)
            if observed is None:
                raise ReplayMismatch(case, "case", f"no call observed for {case}")
            if observed["revision"] != name:
                raise ReplayMismatch(case, "revision", f"ran {observed['revision']}")
            if observed["module_sha256"] != row["module_sha256"]:
                raise ReplayMismatch(case, "module_sha256", observed["module_sha256"])
            # The declared inputs are the bytes that were submitted, so a changed
            # input cannot keep the digest of the call that ran.
            if observed["bundle_sha256"] != row["bundle_sha256"]:
                raise ReplayMismatch(case, "bundle_sha256", observed["bundle_sha256"])
            if observed["policy"]["present"] != row["policy"]["present"]:
                raise ReplayMismatch(case, "policy",
                                     f"observed present={observed['policy']['present']}")
            if row["policy"]["present"]:
                # 18.0 == 18, so a value comparison alone cannot separate the two
                # spellings: the serialized text and the offered type both have
                # to agree as well.
                if json.dumps(row["policy"]["test_count"]) != observed["serialized"]["test_count"]:
                    raise ReplayMismatch(case, "policy",
                                         "observed test_count "
                                         f"{observed['serialized']['test_count']}")
                if (type(row["policy"]["test_count"]).__name__
                        != observed["policy_types"]["test_count"]):
                    raise ReplayMismatch(case, "policy", "observed test_count type "
                                                         f"{observed['policy_types']['test_count']}")
                if observed["policy"]["test_count"] != row["policy"]["test_count"]:
                    raise ReplayMismatch(case, "policy",
                                         f"observed {observed['policy']['test_count']}")
            if json.dumps(row["run"]["passed"]) != observed["serialized"]["passed"]:
                raise ReplayMismatch(case, "run",
                                     f"observed passed {observed['serialized']['passed']}")
            if observed["serialized"] != row["serialized"]:
                raise ReplayMismatch(case, "serialized", f"observed {observed['serialized']}")
            if observed["receipt"] != row["receipt"]:
                raise ReplayMismatch(case, "receipt", f"observed {observed['receipt']}")
            if observed["result"] != row["result"]:
                raise ReplayMismatch(case, "result", f"observed {observed['result']}")
            matched.append(observed)
        return matched

    def call(self, case, revision, test_count, passed, receipt, mutable_revisions="tuple"):
        """One extra call, shaped like a row but not declared in the table."""
        return replay(self.trees[revision], {
            "case": case, "revision": revision,
            "policy": {"present": test_count is not None, "test_count": test_count},
            "run": {"passed": passed}, "receipt": receipt,
            "mutable_revisions": mutable_revisions})

    # -- the declared table ------------------------------------------------

    def test_outcomes_table_declares_every_call_and_every_spelling(self):
        """Each call declares its revision, inputs, policy presence and result."""
        self.assertEqual(self.outcomes["schema"], "rea.l9.matched_float_policy_replay/v1")
        self.assertEqual(self.outcomes["unit"], "L9_MATCHED_FLOAT_POLICY_REPLAY_B37")
        self.assertEqual(self.outcomes["answers"], "FLOAT_RUN_CONTROL_MISATTRIBUTED")
        self.assertEqual(self.outcomes["module"], MODULE)
        calls = self.outcomes["calls"]
        self.assertEqual(len(calls), 9)
        self.assertEqual(len({case["case"] for case in calls}), len(calls))
        self.assertEqual({case["revision"] for case in calls}, set(self.revisions))
        for case in calls:
            self.assertEqual(set(case), ROW_FIELDS)
            self.assertEqual(set(case["policy"]), {"present", "test_count"})
            self.assertEqual(set(case["run"]), {"passed"})
            self.assertEqual(set(case["serialized"]), {"passed", "test_count"})
            # The declared spelling has to be the spelling of the declared value,
            # so a row cannot record 18.0 while its inputs say 18.
            self.assertEqual(json.dumps(case["run"]["passed"]), case["serialized"]["passed"])
            if case["policy"]["present"]:
                self.assertEqual(json.dumps(case["policy"]["test_count"]),
                                 case["serialized"]["test_count"])
            else:
                self.assertIsNone(case["policy"]["test_count"])
                self.assertIsNone(case["serialized"]["test_count"])
        # Both spellings of both quantities are exercised; that is the contrast.
        self.assertEqual({case["serialized"]["passed"] for case in calls}, {"18", "18.0"})
        self.assertEqual({case["serialized"]["test_count"] for case in calls
                          if case["policy"]["present"]}, {"18", "18.0"})
        self.assertEqual({case["receipt"] for case in calls}, {"synthetic", "AUSENTE"})
        # Each revision is exercised in both polarities, so neither label stands
        # for a single outcome.
        for name in self.revisions:
            results = [case["result"] for case in calls if case["revision"] == name]
            self.assertIn("RELEASED", {result.get("state") for result in results}, name)
            self.assertTrue(any("refusal" in result for result in results), name)

    def test_the_two_revisions_resolve_to_the_declared_commits(self):
        """2942c8c381 and a1b75eecad are commit OIDs with distinct module bytes."""
        for name, oid in self.revisions.items():
            self.assertEqual(self.reader.commit(name), oid)
            self.assertRegex(oid, "^[0-9a-f]{40}$")
        self.assertEqual(len(set(self.module_digests.values())), len(self.revisions))
        for name, value in self.module_digests.items():
            self.assertEqual(identify_revision(self.module_digests, value), name)

    # -- the positive oracle -----------------------------------------------

    def test_the_float_run_is_a_float_in_the_serialized_bytes(self):
        """`passed=18.0` survives into the bundle bytes as `18.0`, not as `18`."""
        by_case = self.by_case()
        floats = [case["case"] for case in self.outcomes["calls"]
                  if case["serialized"]["passed"] == "18.0"]
        integers = [case["case"] for case in self.outcomes["calls"]
                    if case["serialized"]["passed"] == "18"]
        self.assertEqual(len(floats), 3)
        self.assertEqual(len(integers), 6)
        for case in floats:
            self.assertEqual(by_case[case]["passed_type"], "float")
            self.assertEqual(by_case[case]["serialized"]["passed"], "18.0")
            self.assertNotIn("state", by_case[case]["result"])
        for case in integers:
            self.assertEqual(by_case[case]["passed_type"], "int")
            self.assertEqual(by_case[case]["serialized"]["passed"], "18")
        # One bundle per spelling, and the two are different bytes. The float-run
        # rows share a bundle across both revisions, so the fixture is one input
        # measured twice rather than two documents that merely look alike.
        float_bundles = {by_case[case]["bundle_sha256"] for case in floats}
        integer_bundles = {by_case[case]["bundle_sha256"] for case in integers}
        self.assertEqual(len(float_bundles), 1)
        self.assertEqual(len(integer_bundles), 1)
        self.assertNotEqual(float_bundles, integer_bundles)
        self.assertEqual({by_case[case]["revision"] for case in floats}, set(self.revisions))

    def test_the_integral_float_policy_restates_only_test_count(self):
        """`test_count` is spelled `18.0` and `mutable_revisions` stays a tuple."""
        by_case = self.by_case()
        for case in self.outcomes["calls"]:
            observed = by_case[case["case"]]
            if not case["policy"]["present"]:
                self.assertIsNone(observed["policy_types"])
                self.assertIsNone(observed["supplied_policy"])
                self.assertIsNone(observed["serialized"]["test_count"])
                continue
            supplied, frozen = observed["supplied_policy"], observed["frozen_policy"]
            # The supplied policy is the frozen policy with only `test_count`
            # changed, so every other field is restated in type and in value.
            self.assertEqual(set(supplied), set(frozen))
            for field in frozen:
                if field in ("test_count", "mutable_revisions"):
                    continue
                self.assertEqual(supplied[field], frozen[field], field)
                self.assertEqual(observed["policy_types"][field],
                                 type(frozen[field]).__name__, field)
            self.assertEqual(supplied["mutable_revisions"], frozen["mutable_revisions"])
            self.assertEqual(observed["policy_types"]["mutable_revisions"], "tuple")
            self.assertEqual(observed["serialized"]["test_count"],
                             json.dumps(case["policy"]["test_count"]))
            self.assertEqual(observed["policy_types"]["test_count"],
                             type(case["policy"]["test_count"]).__name__)
        self.assertEqual({by_case[case["case"]]["serialized"]["test_count"]
                          for case in self.outcomes["calls"] if case["policy"]["present"]},
                         {"18", "18.0"})

    def test_each_historical_call_matches_the_declared_outcome(self):
        """The replay reproduces every declared result from its own revision root."""
        matched = self.compare(self.outcomes["calls"], self.observed())
        self.assertEqual(len(matched), len(self.outcomes["calls"]))
        for observed in matched:
            case = observed["case"]
            # The evidence offered is a schema-valid review on the frozen seat.
            self.assertTrue(observed["review_valid"], case)
            self.assertEqual(observed["review"]["family"],
                             observed["frozen_policy"]["reviewer_family"], case)
            # The replay imported the historical package, not the worker tree.
            self.assertTrue(observed["module"].startswith(observed["root"] + os.sep), case)
            self.assertEqual(observed["package"],
                             os.path.join(observed["root"], "contracts"), case)
        # Each revision was read into its own temporary root, and no root serves
        # two revisions.
        roots = {observed["revision"]: observed["root"] for observed in matched}
        self.assertEqual(len(set(roots.values())), len(self.revisions))

    def test_float_passed_refusals_are_asserted_against_one_bundle(self):
        """Both recorded refusals land on the same `passed=18.0` bundle bytes."""
        by_case = self.by_case()
        pre_fix = by_case["pre_fix_float_passed_float_policy"]
        fixed = by_case["fixed_float_passed_float_policy"]
        omitted = by_case["fixed_float_passed_omitted_policy"]
        self.assertEqual({pre_fix["bundle_sha256"], fixed["bundle_sha256"],
                          omitted["bundle_sha256"]}, {pre_fix["bundle_sha256"]})
        for observed in (pre_fix, fixed, omitted):
            self.assertEqual(observed["passed_type"], "float")
            self.assertEqual(observed["serialized"]["passed"], "18.0")
        # The pre-fix refusal is the run control, and it is unchanged on the
        # fixed revision once the policy keyword is omitted.
        self.assertEqual(pre_fix["result"], {"refusal": "release_scoped_run_type",
                                             "detail": "passed=float"})
        self.assertEqual(omitted["result"], pre_fix["result"])
        self.assertEqual(pre_fix["revision"], "2942c8c381")
        self.assertEqual(omitted["revision"], "a1b75eecad")
        # With the policy offered, the fixed revision refuses it first.
        self.assertEqual(fixed["result"], {"refusal": "release_authority_override",
                                           "detail": "policy"})
        # "Omit only the policy" is exact: one keyword leaves the call.
        self.assertEqual(set(fixed["arguments"]) - set(omitted["arguments"]), {"policy"})
        self.assertEqual(set(omitted["arguments"]) - set(fixed["arguments"]), set())

    def test_the_float_policy_is_admitted_pre_fix_and_refused_after(self):
        """One bundle releases on 2942c8c381 and is refused on a1b75eecad."""
        by_case = self.by_case()
        pre_fix = by_case["pre_fix_matched_run_float_policy"]
        fixed = by_case["fixed_matched_run_float_policy"]
        self.assertEqual(pre_fix["bundle_sha256"], fixed["bundle_sha256"])
        self.assertEqual(pre_fix["supplied_policy"], fixed["supplied_policy"])
        self.assertEqual(pre_fix["serialized"], {"passed": "18", "test_count": "18.0"})
        self.assertEqual(pre_fix["revision"], "2942c8c381")
        self.assertEqual(pre_fix["result"]["state"], "RELEASED")
        # The pre-fix entry point admits the integral-float policy because its
        # count comparison is a value comparison: 18 == 18.0.
        self.assertEqual(fixed["revision"], "a1b75eecad")
        self.assertEqual(fixed["result"], {"refusal": "release_authority_override",
                                           "detail": "policy"})

    def test_matched_policy_and_matched_run_release_on_both_revisions(self):
        """With `test_count=18` and `passed=18` both revisions release the fixture."""
        by_case = self.by_case()
        released = [by_case["pre_fix_matched_policy_matched_run"],
                    by_case["fixed_matched_policy_matched_run"]]
        self.assertEqual({observed["revision"] for observed in released}, set(self.revisions))
        self.assertEqual(len({observed["bundle_sha256"] for observed in released}), 1)
        self.assertEqual({observed["serialized"]["test_count"] for observed in released},
                         {"18"})
        for observed in released:
            case = observed["case"]
            self.assertEqual(observed["result"]["state"], "RELEASED", case)
            self.assertNotIn("refusal", observed["result"])
            # The released digest names the nested manifest bytes on disk and the
            # coordinate that was frozen, not a literal in the table.
            pin = observed["frozen_coordinate"]["nested_manifest_sha256"]
            self.assertEqual(observed["result"]["released_sha256"], pin, case)
            on_disk = Path(observed["root"]) / "contracts" / "loop9" / "PINS.json"
            self.assertEqual(digest(on_disk.read_bytes()), pin, case)
            # The receipt is the synthetic one, and it is recorded as reopened.
            self.assertEqual(observed["receipt"], "synthetic", case)
            receipt = observed["result"]["external_receipt"]
            self.assertEqual(receipt["coordinate"], SYNTHETIC, case)
            self.assertIn("synthetic", receipt["coordinate"], case)
            self.assertNotIn("/run/", receipt["coordinate"], case)
            self.assertEqual(receipt["sha256"],
                             self.outcomes["synthetic_receipt_sha256"], case)
            # A released record carries the supplied review bytes and the one
            # frozen candidate, so both revisions released the same object.
            record = observed["record"]
            self.assertEqual(record["state"], "RELEASED", case)
            self.assertEqual(record["review_sha256"], observed["bundle_sha256"], case)
            self.assertEqual(record["release_scope"], "combined_manifest", case)
        self.assertEqual({observed["record"]["candidate_sha256"] for observed in released},
                         {self.outcomes["frozen_candidate_sha256"]})

    def test_the_synthetic_receipt_decides_release_and_its_absence_blocks(self):
        """The same bundle stays BLOCKED with null fields when no receipt is offered."""
        by_case = self.by_case()
        released = {"2942c8c381": by_case["pre_fix_matched_policy_matched_run"],
                    "a1b75eecad": by_case["fixed_matched_policy_matched_run"]}
        blocked = [by_case["pre_fix_matched_policy_no_receipt"],
                   by_case["fixed_matched_policy_no_receipt"]]
        self.assertEqual({observed["revision"] for observed in blocked}, set(self.revisions))
        # Same bundle bytes as the released calls: only the receipt differs.
        released_bundle = by_case["pre_fix_matched_policy_matched_run"]["bundle_sha256"]
        self.assertEqual({observed["bundle_sha256"] for observed in blocked}, {released_bundle})
        for observed in blocked:
            case = observed["case"]
            self.assertEqual(observed["receipt"], "AUSENTE", case)
            self.assertEqual(observed["result"], {"state": "BLOCKED",
                                                  "released_sha256": None,
                                                  "external_receipt": None}, case)
            self.assertIsNone(observed["record"]["released_sha256"], case)
        # The isolation is the same on both revisions and it is exact: each
        # blocked call offers the matched policy and the same bundle bytes as the
        # released call beside it, so the three receipt keywords are the whole
        # difference. A blocked call that also dropped the policy would be
        # comparing two edits at once, which is what this asserts it does not do.
        for observed in blocked:
            case = observed["case"]
            same = released[observed["revision"]]
            self.assertEqual(same["bundle_sha256"], observed["bundle_sha256"], case)
            self.assertTrue(observed["policy"]["present"], case)
            self.assertEqual(same["supplied_policy"], observed["supplied_policy"], case)
            self.assertEqual(same["serialized"], observed["serialized"], case)
            self.assertEqual(set(same["arguments"]) - set(observed["arguments"]),
                             set(RECEIPT_ARGUMENTS), case)
            self.assertEqual(set(observed["arguments"]) - set(same["arguments"]), set(), case)
            self.assertEqual(set(observed["arguments"]) & set(RECEIPT_ARGUMENTS), set(), case)
        # No call mixes the keywords, so a receipt is either complete or absent.
        for observed in self.observed().values():
            offered = set(observed["arguments"]) & set(RECEIPT_ARGUMENTS)
            self.assertIn(offered, (set(), set(RECEIPT_ARGUMENTS)), observed["case"])

    # -- the rejecting controls -------------------------------------------

    def test_swapped_revision_fails(self):
        """Attributing one revision's outcome to the other fails, named by revision."""
        rows = self.swap("pre_fix_float_passed_float_policy",
                         "fixed_float_passed_float_policy", "revision")
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "pre_fix_float_passed_float_policy")
        self.assertEqual(raised.exception.field, "revision")
        self.assertIn(self.revisions["a1b75eecad"], str(raised.exception))

        # A module digest that belongs to no declared revision is refused the same
        # way, so the binding is the bytes and not the label above them.
        rows = self.rows()
        self.row(rows, "pre_fix_float_passed_float_policy")["module_sha256"] = "0" * 64
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.field, "revision")
        self.assertIn("0" * 64, str(raised.exception))

    def test_swapped_outcome_fails(self):
        """Attributing one call's result to another fails, named by result."""
        rows = self.swap("pre_fix_float_passed_float_policy",
                         "pre_fix_matched_policy_matched_run", "result")
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "pre_fix_float_passed_float_policy")
        self.assertEqual(raised.exception.field, "result")
        # The row declares a release where the float-run call refused the run.
        self.assertIn("release_scoped_run_type", str(raised.exception))
        self.assertIn("RELEASED", str(self.row(rows, raised.exception.case)["result"]))

        # The two fixed-revision refusals cannot trade reasons either: a policy
        # refusal is not the run-type refusal.
        rows = self.rows()
        self.row(rows, "fixed_float_passed_float_policy")["result"] = {
            "refusal": "release_authority_override", "detail": "coordinate"}
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.field, "result")
        self.assertIn("policy", str(raised.exception))

    def test_swapped_policy_spelling_fails(self):
        """A value-equal but differently spelled `test_count` is not the same offer."""
        rows = self.rows()
        row = self.row(rows, "pre_fix_matched_run_float_policy")
        # 18.0 == 18, so a value comparison alone would call this the same
        # policy; the declared spelling is what has to match the call that ran.
        # The row is the float one, and the spelling says so where a value test
        # could not.
        self.assertEqual(json.dumps(row["policy"]["test_count"]), "18.0")
        row["policy"]["test_count"] = 18
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "pre_fix_matched_run_float_policy")
        self.assertEqual(raised.exception.field, "policy")
        self.assertIn("18.0", str(raised.exception))

        # Moving the whole offer cannot hide it either: the call that ran still
        # offered the other spelling, whatever the row now declares.
        rows = self.rows()
        row = self.row(rows, "fixed_matched_policy_matched_run")
        row["policy"]["test_count"] = 18.0
        row["serialized"]["test_count"] = "18.0"
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "fixed_matched_policy_matched_run")
        self.assertEqual(raised.exception.field, "policy")

    def test_swapped_run_spelling_fails(self):
        """A run's declared type, its bytes and its digest are the same fact."""
        # Declaring an integral run for a float-run call is caught by the run the
        # call reports, even though the row keeps the digest of that call.
        rows = self.rows()
        row = self.row(rows, "fixed_float_passed_omitted_policy")
        row["run"]["passed"] = 18
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "fixed_float_passed_omitted_policy")
        self.assertEqual(raised.exception.field, "run")
        self.assertIn("18.0", str(raised.exception))

        # Keeping the digest and altering only the declared spelling is caught by
        # the serialized input itself, not by the digest.
        rows = self.rows()
        self.row(rows, "fixed_float_passed_omitted_policy")["serialized"]["passed"] = "18"
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.field, "serialized")
        self.assertIn("18.0", str(raised.exception))

        # Claiming the other bundle for this call fails on the digest alone, so a
        # row cannot borrow the inputs of a call it did not make.
        rows = self.rows()
        row = self.row(rows, "fixed_float_passed_omitted_policy")
        row["bundle_sha256"] = self.by_case()["fixed_matched_policy_matched_run"][
            "bundle_sha256"]
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.field, "bundle_sha256")

    def test_list_spelled_mutable_revisions_is_refused(self):
        """The tuple is load-bearing: the same values spelled as a list refuse."""
        row = self.row(self.rows(), "fixed_matched_policy_matched_run")
        declared = self.by_case()[row["case"]]
        control = self.call("control_fixed_list_spelled_mutable_revisions",
                            "a1b75eecad", row["policy"]["test_count"],
                            row["run"]["passed"], "synthetic", mutable_revisions="list")
        self.assertEqual(control["module_sha256"], declared["module_sha256"])
        self.assertEqual(control["bundle_sha256"], declared["bundle_sha256"])
        # The values offered are the declared ones; only the spelling differs.
        self.assertEqual(control["supplied_policy"], declared["supplied_policy"])
        self.assertEqual(control["policy_types"]["mutable_revisions"], "list")
        self.assertEqual(declared["policy_types"]["mutable_revisions"], "tuple")
        self.assertEqual(control["refusal"], {"code": "release_authority_override",
                                              "detail": "policy"})
        self.assertNotIn("record", control)
        # The declared call, offering the tuple, released from that same policy.
        self.assertEqual(declared["result"]["state"], "RELEASED")

    def test_missing_objects_fail_by_name(self):
        """An absent object stops the replay by name instead of borrowing a tree."""
        absent_fixture = "components/video-rea/contracts/loop9/rea_absent_fixture.py"
        destination = self.temporary()
        with self.assertRaises(FixtureError) as raised:
            materialize(self.reader, self.revisions["2942c8c381"], destination,
                        fixtures=FIXTURES + (absent_fixture,))
        self.assertEqual(raised.exception.code, "object")
        self.assertIn(absent_fixture, str(raised.exception))
        self.assertIn(self.revisions["2942c8c381"], str(raised.exception))
        self.assertFalse((destination / "tree").exists())

        absent_revision = "0" * 40
        with self.assertRaises(FixtureError) as raised:
            self.reader.commit(absent_revision)
        self.assertEqual(raised.exception.code, "revision")
        self.assertIn(absent_revision, str(raised.exception))

        with self.assertRaises(FixtureError) as raised:
            identify_revision(self.module_digests, "0" * 64)
        self.assertEqual(raised.exception.code, "revision_of_run")
        self.assertIn("0" * 64, str(raised.exception))

    def test_a_foreign_import_root_is_refused_by_name(self):
        """A `contracts` package that is not the handed root stops the call."""
        row = self.row(self.rows(), "fixed_matched_policy_matched_run")
        declared = self.by_case()[row["case"]]
        # A decoy root carrying the same package. The interpreter searches the
        # working directory first, so this is the case where the driver imports
        # something other than the root it was handed and has to say so.
        foreign = self.temporary()
        shutil.copytree(Path(declared["root"]) / "contracts", foreign / "contracts")
        with self.assertRaises(FixtureError) as raised:
            replay(self.trees["a1b75eecad"], row, cwd=foreign)
        self.assertEqual(raised.exception.code, "replay_root")
        imported = os.path.realpath(raised.exception.name)
        self.assertEqual(imported, os.path.realpath(
            foreign / "contracts" / "loop9" / "release" / "verify_release.py"))
        self.assertFalse(imported.startswith(os.path.realpath(declared["root"]) + os.sep))
        # The same row, run from its own root, still answers with the declared
        # release, so the refusal is the foreign root and not the row.
        same = replay(self.trees["a1b75eecad"], row)
        self.assertEqual(identify_revision(self.module_digests, same["module_sha256"]),
                         "a1b75eecad")
        self.assertEqual(same["bundle_sha256"], declared["bundle_sha256"])

    def test_replay_reads_no_worker_head(self):
        """The replay resolves objects only, so no checkout state can name a run."""
        commands = self.reader.commands
        self.assertTrue(commands)
        self.assertTrue(any("rev-parse" in command for command in commands))
        for arguments in commands:
            for flag in ("HEAD", "symbolic-ref", "--abbrev-ref", "branch", "--all"):
                self.assertNotIn(flag, arguments)
        self.assertEqual({observed["revision"] for observed in self.observed().values()},
                         set(self.revisions))


if __name__ == "__main__":
    unittest.main()
