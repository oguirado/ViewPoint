# SPDX-License-Identifier: AGPL-3.0-only
"""Replay the two historical release decisions under an explicit Gemini policy seat.

`contracts/loop9/release/verify_release.py` changed twice: at 2942c8c381 the
release entry point took the caller's coordinate and policy as its authority, and
at a1b75eecad it reads both from `FROZEN_AUTHORITY` and refuses anything else by
name. This unit replays one call against each revision with the same evidence:
a schema-valid review whose reviewer seat is `google-gemini`, an explicit policy
that is the frozen policy with only that seat substituted, and no external
release receipt.

The pre-fix outcome is the defect this unit answers. At 2942c8c381 the
substituted policy is admitted as the policy in force, the Gemini review passes
the seat check it is measured against, and the record comes back BLOCKED with
`released_sha256` and `external_receipt` both null. The record therefore omits
that a Gemini seat was ever admitted: it reports the absent receipt and says
nothing about the substituted authority. At a1b75eecad the same bytes and the
same policy are refused as `release_authority_override: policy`, and the same
review with only the policy keyword omitted is refused as
`release_reviewer_seat: google-gemini`, so the seat is now measured against the
frozen policy rather than against whatever the caller brought.

Each revision is materialized from its own tracked blobs into its own temporary
root, and each call runs in a fresh interpreter whose `contracts` package is
that root. The run reports which module bytes it imported, so the revision that
produced an outcome is identified from the code that ran and not from the label
the table gives it. `outcomes.json` records that identification for every call
together with the policy it was offered, the receipt it did not supply and the
result it returned.

Nothing here publishes, promotes or boots: both revisions are offline fixtures,
no external receipt exists, and the release stays BLOCKED. No test requires the
worker checkout to be either historical revision, and none reads `HEAD`; the
revisions are resolved by object lookup and the worker tree is never imported.
"""

import hashlib
import json
import os
from pathlib import Path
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
# The keywords that would carry an external receipt into the decision. None of
# them is passed, so a recorded release could only come from somewhere else.
RECEIPT_ARGUMENTS = ("external_receipt_bytes", "external_receipt_sha256",
                     "external_receipt_coordinate", "custody_root")

# One fresh interpreter, importing the historical package from the root it is
# given. It builds the review and the bundle from that root's own frozen
# coordinate, frozen policy and pinned schema, so the fixture belongs to the
# revision under replay and to no other tree.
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
seat = case["seat"]

review = {
    "schema": subject.REVIEW_SCHEMA,
    "run_id": "gemini-policy-replay",
    "generation": 0,
    "contract_manifest_sha256": coordinate["nested_manifest_sha256"],
    "schema_sha256": nested["files"]["loop9_review.schema.json"],
    "origin": "fixture",
    "promotion": False,
    "assignment_id": "gemini-policy-replay",
    "candidate_sha256": canonical_digest(coordinate),
    "pack_sha256": "d" * 64,
    "attempt": 1,
    "author": {"id": "rea-contracts-owner", "family": "anthropic-claude",
               "revision": "sol-6.2-xhigh"},
    "reviewer": {"id": "gemini-seat", "family": seat, "revision": "google-gemini-3-pro-pinned"},
    "eligibility": {"schema": "fixture.release-policy/v1", "sha256": "c" * 64,
                    "producer": "fixture-policy"},
    "verdict": "accept",
    "reopened_evidence": [{
        "artifact": {"schema": "rea.loop9.contract_pins/v1",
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
    "assignment_id": "gemini-policy-replay",
    "coordinate": coordinate,
    "scoped_run": {"command_sha256": raw_digest(subject.FROZEN_RUN_COMMAND.encode("utf-8")),
                   "rc": 0, "passed": frozen["test_count"], "failed": 0,
                   "candidate_sha256": canonical_digest(coordinate)},
    "release_scope": frozen["scope"],
    "manifest_release_verdict": "release",
    "review": review,
    "adjudication": {"id": frozen["adjudicator_id"], "family": "astra-adjudication",
                     "revision": "astra-1125", "disposition": "release"},
}
data = (json.dumps(bundle, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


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
    "bundle_sha256": hashlib.sha256(data).hexdigest(),
    "frozen_policy": plain(frozen),
    "supplied_policy": None,
}
arguments = {"custody_sha256": hashlib.sha256(data).hexdigest(), "manifest_root": expected}
if case["policy"] == "seat":
    policy = dict(frozen)
    policy["reviewer_family"] = seat
    arguments["policy"] = policy
    observation["supplied_policy"] = plain(policy)
observation["arguments"] = sorted(arguments)
try:
    observation["record"] = subject.release_decision(data, **arguments)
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


def replay(tree, seat, case):
    """Run one decision in a fresh interpreter that imports from this root."""
    cases = Path(tree).parent / "cases"
    cases.mkdir(parents=True, exist_ok=True)
    request = cases / f"{case['case']}.json"
    request.write_text(json.dumps({"case": case["case"], "seat": seat,
                                   "policy": "seat" if case["policy"]["present"] else None},
                                  sort_keys=True), encoding="utf-8")
    environment = dict(os.environ, PYTHONPATH=str(tree), PYTHONDONTWRITEBYTECODE="1")
    environment.pop("PYTHONHOME", None)
    done = subprocess.run([sys.executable, "-B", "-c", DRIVER, str(tree), str(request)],
                          cwd=str(tree), env=environment, capture_output=True, text=True)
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
    """One observed call: the revision that ran, the offer made and the result."""
    result = recorded.get("record")
    if result is None:
        refusal = recorded["refusal"]
        result = {"refusal": refusal["code"], "detail": refusal["detail"]}
    else:
        result = {"state": result["state"], "released_sha256": result["released_sha256"],
                  "external_receipt": result["external_receipt"]}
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
        "frozen_policy": recorded["frozen_policy"],
        "supplied_policy": supplied,
        "arguments": recorded["arguments"],
        "policy": {"present": supplied is not None,
                   "reviewer_family": (supplied or {}).get("reviewer_family")},
        "receipt": "+".join(offered) if offered else "AUSENTE",
        "result": result,
    }


class PolicyReplayTests(unittest.TestCase):
    """Every declared call is replayed from its own revision root and matched."""

    @classmethod
    def setUpClass(cls):
        cls.outcomes = json.loads(OUTCOMES.read_text(encoding="utf-8"))
        cls.seat = cls.outcomes["seat"]
        cls.revisions = cls.outcomes["revisions"]
        cls.reader = GitReader(repository_root(SURFACE))
        # Each revision is read from git into its own temporary root and its own
        # fresh interpreter. Nothing is identified yet: which revision produced an
        # outcome is read from the module bytes that ran.
        cls.module_digests = {name: digest(cls.reader.blob(oid, MODULE))
                              for name, oid in cls.revisions.items()}
        cls.recorded = {}
        cls.matched = None
        for name, oid in cls.revisions.items():
            temporary = tempfile.TemporaryDirectory()
            cls.addClassCleanup(temporary.cleanup)
            tree = materialize(cls.reader, oid, temporary.name)
            for case in cls.outcomes["calls"]:
                if case["revision"] != name:
                    continue
                cls.recorded[(name, case["policy"]["present"])] = replay(tree, cls.seat, case)

    def observed(self):
        """The calls that ran, each attributed to the revision its bytes name."""
        if self.matched is None:
            self.matched = {shape: observe(self.module_digests, recorded)
                            for shape, recorded in self.recorded.items()}
        return self.matched

    def by_case(self):
        return {observed["case"]: observed for observed in self.observed().values()}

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
        matched, shapes = [], set()
        for row in rows:
            case = row["case"]
            name = row["revision"]
            if name not in self.revisions:
                raise ReplayMismatch(case, "revision", f"undeclared revision {name}")
            # The declared revision has to be the commit that carries the module
            # bytes the row records, so a swapped revision cannot borrow them.
            if self.module_digests[name] != row["module_sha256"]:
                raise ReplayMismatch(case, "revision",
                                     f"{self.revisions[name]} does not carry module "
                                     f"{row['module_sha256']}")
            shape = (name, row["policy"]["present"])
            if shape in shapes:
                raise ReplayMismatch(case, "case", f"duplicate call shape {shape[1]}")
            shapes.add(shape)
            observed = observations.get(shape)
            if observed is None:
                raise ReplayMismatch(case, "revision", f"no call observed for {name}")
            if observed["revision"] != name:
                raise ReplayMismatch(case, "revision", f"ran {observed['revision']}")
            if observed["module_sha256"] != row["module_sha256"]:
                raise ReplayMismatch(case, "module_sha256", observed["module_sha256"])
            if observed["policy"] != row["policy"]:
                raise ReplayMismatch(case, "policy", f"observed {observed['policy']}")
            if observed["receipt"] != row["receipt"]:
                raise ReplayMismatch(case, "receipt", f"observed {observed['receipt']}")
            if observed["result"] != row["result"]:
                raise ReplayMismatch(case, "result", f"observed {observed['result']}")
            matched.append(observed)
        return matched

    # -- the declared table ------------------------------------------------

    def test_outcomes_table_names_both_revisions_and_both_policy_presences(self):
        """Every call declares its revision, module, policy, receipt and result."""
        calls = self.outcomes["calls"]
        self.assertEqual(len(calls), 4)
        self.assertEqual({case["revision"] for case in calls}, set(self.revisions))
        for case in calls:
            self.assertEqual(set(case), {"case", "revision", "module_sha256", "policy",
                                         "receipt", "result"})
            self.assertEqual(set(case["policy"]), {"present", "reviewer_family"})
            self.assertEqual(case["receipt"], "AUSENTE")
            self.assertEqual(case["policy"]["present"],
                             case["policy"]["reviewer_family"] == self.seat)
        for name in self.revisions:
            presences = {case["policy"]["present"] for case in calls
                         if case["revision"] == name}
            self.assertEqual(presences, {True, False})

    def test_the_two_revisions_resolve_to_the_declared_commits(self):
        """2942c8c381 and a1b75eecad are commit OIDs with distinct module bytes."""
        for name, oid in self.revisions.items():
            self.assertEqual(self.reader.commit(name), oid)
            self.assertRegex(oid, "^[0-9a-f]{40}$")
        self.assertEqual(len(set(self.module_digests.values())), len(self.revisions))
        for name, value in self.module_digests.items():
            self.assertEqual(identify_revision(self.module_digests, value), name)

    # -- the positive oracle -----------------------------------------------

    def test_each_historical_call_matches_the_declared_outcome(self):
        """The replay reproduces every declared result from its own revision root."""
        matched = self.compare(self.outcomes["calls"], self.observed())
        self.assertEqual(len(matched), len(self.outcomes["calls"]))
        for observed in matched:
            case = observed["case"]
            # The evidence offered is a schema-valid review on the Gemini seat.
            self.assertTrue(observed["review_valid"], case)
            self.assertEqual(observed["review"]["family"], self.seat)
            # The replay imported the historical package, not the worker tree.
            self.assertTrue(observed["module"].startswith(observed["root"] + os.sep))
            self.assertEqual(observed["package"], os.path.join(observed["root"], "contracts"))
            # No receipt was offered under any of the keywords that could carry one.
            self.assertEqual(observed["receipt"], "AUSENTE")
            self.assertFalse(set(observed["arguments"]) & set(RECEIPT_ARGUMENTS))
            supplied, frozen = observed["supplied_policy"], observed["frozen_policy"]
            if observed["policy"]["present"]:
                # The explicit policy is the frozen policy with only the seat changed.
                self.assertEqual(supplied["reviewer_family"], self.seat)
                self.assertEqual(set(supplied), set(frozen))
                for field in frozen:
                    if field != "reviewer_family":
                        self.assertEqual(supplied[field], frozen[field], field)
            else:
                self.assertIsNone(supplied)

        # On each revision the two calls carry identical review bytes and differ
        # by the policy keyword alone, so "omit only policy" is exact.
        by_case = self.by_case()
        pairs = {}
        for case in self.outcomes["calls"]:
            pairs.setdefault(case["revision"], {})[case["policy"]["present"]] = case["case"]
        for name, pair in pairs.items():
            present, omitted = by_case[pair[True]], by_case[pair[False]]
            self.assertEqual(present["revision"], name)
            self.assertEqual(present["bundle_sha256"], omitted["bundle_sha256"])
            self.assertEqual(set(present["arguments"]) - set(omitted["arguments"]), {"policy"})
            self.assertEqual(set(omitted["arguments"]) - set(present["arguments"]), set())

        # The pre-fix record carries no release field at all: the substituted
        # policy is admitted and only the absent receipt is reported.
        blocked = by_case["pre_fix_explicit_seat_policy"]
        self.assertEqual(blocked["revision"], "2942c8c381")
        self.assertEqual(blocked["result"], {"state": "BLOCKED", "released_sha256": None,
                                            "external_receipt": None})
        # The fixed revision refuses the substituted policy by name, and refuses
        # the seat itself once the policy is omitted.
        fixed = by_case["fixed_explicit_seat_policy"]
        self.assertEqual(fixed["revision"], "a1b75eecad")
        self.assertEqual(fixed["result"], {"refusal": "release_authority_override",
                                           "detail": "policy"})
        self.assertEqual(by_case["control_fixed_omitted_policy"]["result"],
                         {"refusal": "release_reviewer_seat", "detail": self.seat})

    # -- the rejecting controls -------------------------------------------

    def test_swapped_revision_fails(self):
        """Attributing one revision's outcome to the other fails, named by revision."""
        rows = self.swap("pre_fix_explicit_seat_policy", "fixed_explicit_seat_policy",
                         "revision")
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "pre_fix_explicit_seat_policy")
        self.assertEqual(raised.exception.field, "revision")
        self.assertIn(self.revisions["a1b75eecad"], str(raised.exception))

        # A module digest that belongs to no declared revision is refused the same
        # way, so the binding is the bytes and not the label above them.
        rows = self.rows()
        self.row(rows, "pre_fix_explicit_seat_policy")["module_sha256"] = "0" * 64
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.field, "revision")
        self.assertIn("0" * 64, str(raised.exception))

    def test_swapped_outcome_fails(self):
        """Attributing one revision's result to the other fails, named by result."""
        rows = self.swap("pre_fix_explicit_seat_policy", "fixed_explicit_seat_policy", "result")
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "pre_fix_explicit_seat_policy")
        self.assertEqual(raised.exception.field, "result")
        # The row declares the refusal the other revision returned; the call it
        # names returned the block, so the substitution cannot stand.
        self.assertIn("BLOCKED", str(raised.exception))

        # The two calls that differ only by the policy keyword cannot trade
        # results either: the pre-fix revision blocks one and refuses the other.
        rows = self.swap("pre_fix_explicit_seat_policy", "control_pre_fix_omitted_policy",
                         "result")
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.field, "result")

    def test_substituted_policy_seat_fails(self):
        """A policy offering another seat is not the policy the call supplied."""
        rows = self.rows()
        self.row(rows, "pre_fix_explicit_seat_policy")["policy"]["reviewer_family"] = "carbon-api"
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "pre_fix_explicit_seat_policy")
        self.assertEqual(raised.exception.field, "policy")
        self.assertIn(self.seat, str(raised.exception))

    def test_one_call_shape_cannot_be_recorded_twice(self):
        """A row that claims the policy it omitted collides with the call that offered it."""
        rows = self.rows()
        self.row(rows, "control_pre_fix_omitted_policy")["policy"] = {
            "present": True, "reviewer_family": self.seat}
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "control_pre_fix_omitted_policy")
        self.assertEqual(raised.exception.field, "case")
        self.assertIn("duplicate", str(raised.exception))

    def test_claimed_external_receipt_fails(self):
        """A call that offered no receipt cannot record that one was supplied."""
        rows = self.rows()
        self.row(rows, "pre_fix_explicit_seat_policy")["receipt"] = "RECEIPT_PRESENT"
        with self.assertRaises(ReplayMismatch) as raised:
            self.compare(rows, self.observed())
        self.assertEqual(raised.exception.case, "pre_fix_explicit_seat_policy")
        self.assertEqual(raised.exception.field, "receipt")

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

    def test_replay_reads_no_worker_head(self):
        """The replay resolves objects only, so no checkout state can name a run."""
        commands = [" ".join(command) for command in self.reader.commands]
        self.assertTrue(commands)
        for command in commands:
            self.assertNotIn("HEAD", command)
            self.assertNotIn("symbolic-ref", command)
            self.assertNotIn("--abbrev-ref", command)
            self.assertNotIn("branch", command)
        self.assertEqual({observed["revision"] for observed in self.observed().values()},
                         set(self.revisions))


if __name__ == "__main__":
    unittest.main()
