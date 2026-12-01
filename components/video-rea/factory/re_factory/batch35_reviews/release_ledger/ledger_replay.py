# SPDX-License-Identifier: AGPL-3.0-only
"""Replay historical release decisions and audit the ledger that records them.

Two inherited items of `rev/L9_FIXED_RELEASE_AUTHORITY_B33-fix/REVIEW.json` are
answered here, and neither answer is a live pass:

* `PRE_FIX_GEMINI_OUTCOME_OMITTED`. The same Gemini inputs are replayed against
  the verifier of 2942c8c381 and the verifier of a1b75eecad, in disposable roots
  built from each revision's tracked blobs and imported by a fresh interpreter.
  Three scenarios are recorded separately for each revision: an explicit policy
  naming the seat with no receipt, the same evidence with no policy at all, and
  the same policy with a receipt bound to that review.
* `FLOAT_RUN_CONTROL_MISATTRIBUTED`. The ledger row that attributed an
  integral-float `passed` run to `test_restated_policy_must_restate_the_types` is
  withdrawn. No such run is recorded anywhere in this tree, so the row is
  AUSENTE rather than replayed, and the two float inputs that do exist — the
  `failed` counter and the policy `test_count` — are refused as substitutes.

The same file checks the one correction appended to the release receipt: it must
be a single named top-level key whose removal recovers the committed bytes, and
every key the receipt already carried must keep its JSON encoding.

Nothing here publishes, promotes or boots. Both revisions are offline fixtures,
no external receipt exists, and the release stays BLOCKED.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


SURFACE = Path(__file__).resolve().parent
LEDGER = SURFACE / "ledger.json"
DRIVER_FILE = "historical_decision.py"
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
# The keywords that carry an external receipt into a decision. The receipt-bearing
# scenario offers all three of the historical ones; no other scenario offers any.
RECEIPT_ARGUMENTS = ("external_receipt_bytes", "external_receipt_sha256",
                     "external_receipt_coordinate", "custody_root")
SCENARIOS = ("explicit_seat_no_receipt", "default_policy_no_receipt",
             "explicit_seat_with_receipt")
REVISIONS = {
    "2942c8c381": "2942c8c38195329bb04e7fba62670650c7a0651a",
    "a1b75eecad": "a1b75eecadd405d49c055542e81d4d8b246c03d4",
}
# The release receipt this unit corrects, and the test file the float row
# misattributed a fixture to.
RECEIPT_PATH = "components/video-rea/contracts/loop9/release/UNIT_RESULT.json"
TEST_PATH = "components/video-rea/contracts/loop9/release/test_release.py"
BASELINE_REVISION = "57f37577fa3ce7c2e1258622012625b0dcce5651"
BASELINE_SHA256 = "e95502d1293c8379cf4a0f66ee133a80a0a319fbc53df2a1569093e8095c46cd"
CORRECTION_NAME = "b35_release_evidence_ledger_correction"
RECEIPT_TAIL = "\n}\n"
# The keys the receipt must still carry once the correction is appended.
PRESERVED_KEYS = ("b33_fix_receipt", "inherited_unresolved", "notes", "files",
                  "tests_cmd", "release")


class FixtureError(ValueError):
    """A fixture the audit needs is missing, named by the object that is absent."""

    def __init__(self, code, name):
        self.code = code
        self.name = name
        super().__init__(f"{code}: {name}")


class ReplayMismatch(AssertionError):
    """A declared row does not match what ran, named by the field that differs."""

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
    """Reads tracked objects with explicit arguments and no ambient Git override."""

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


def receipt_baseline(reader):
    """Reopen the original bytes even when the checkout carries the correction."""
    data = reader.blob(BASELINE_REVISION, RECEIPT_PATH)
    observed = digest(data)
    if observed != BASELINE_SHA256:
        raise ReplayMismatch("receipt", "baseline", f"observed SHA-256 {observed}")
    return data


def materialize(reader, revision, destination, fixtures=FIXTURES):
    """Write one revision's tracked fixtures and the driver beneath its own root.

    Every blob is read before anything is written, so a missing object leaves no
    half-built root behind and the refusal names the object that is absent.
    """
    contents = [(path, reader.blob(revision, path)) for path in fixtures]
    driver = (SURFACE / DRIVER_FILE).read_bytes()
    tree = Path(destination) / "tree"
    for path, data in contents:
        target = tree / path[len(IMPORT_ROOT) + 1:]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (tree / DRIVER_FILE).write_bytes(driver)
    return tree


def command_for(request):
    """The exact argv launched with the historical tree as its working directory."""
    return [sys.executable, "-B", DRIVER_FILE, ".", f"../cases/{request.name}"]


def replay(tree, case):
    """Run one decision in a fresh interpreter that imports from this root."""
    cases = Path(tree).parent / "cases"
    cases.mkdir(parents=True, exist_ok=True)
    request = cases / f"{case['case']}.json"
    request.write_text(json.dumps(case, sort_keys=True), encoding="utf-8")
    argv = command_for(request)
    environment = dict(os.environ, PYTHONPATH=str(tree), PYTHONDONTWRITEBYTECODE="1")
    environment.pop("PYTHONHOME", None)
    done = subprocess.run(argv, cwd=str(tree), env=environment, capture_output=True,
                          text=True)
    try:
        printed = json.loads(done.stdout)
    except ValueError as error:
        raise FixtureError("replay", f"{case['case']}: {done.stderr.strip()[-400:]}") from error
    if "refused" in printed:
        raise FixtureError(printed["refused"]["code"], printed["refused"]["detail"])
    if done.returncode != 0:
        raise FixtureError("replay", f"{case['case']}: {done.stderr.strip()[-400:]}")
    if printed.get("argv") != argv[2:]:
        raise ReplayMismatch(case["case"], "argv", "child report differs from the launch")
    if printed.get("request") != case:
        raise ReplayMismatch(case["case"], "request", "child report differs from the input")
    printed["command"] = argv
    return printed


def identify_revision(module_digests, module_sha256):
    """The revision whose module bytes produced an outcome, by digest alone."""
    matches = [name for name, value in module_digests.items() if value == module_sha256]
    if not matches:
        raise FixtureError("revision_of_run", module_sha256)
    if len(matches) > 1:
        raise FixtureError("revision_of_run", "ambiguous " + module_sha256)
    return matches[0]


def observe(recorded, module_digests, revisions):
    """One observed call: the revision that ran, the offer made and the output."""
    result = recorded.get("record")
    if result is None:
        refusal = recorded["refusal"]
        result = {"refusal": refusal["code"], "detail": refusal["detail"]}
    else:
        result = {"state": result["state"], "released_sha256": result["released_sha256"],
                  "external_receipt": result["external_receipt"]}
    supplied = recorded["supplied_policy"]
    return {
        "case": recorded["case"],
        "scenario": recorded["scenario"],
        "revision": identify_revision(module_digests, recorded["module_sha256"]),
        "module_sha256": recorded["module_sha256"],
        "module": recorded["module"],
        "root": recorded["root"],
        "package": recorded["package"],
        "command": recorded["command"],
        "argv": recorded["argv"],
        "request": recorded["request"],
        "decision_arguments": recorded["decision_arguments"],
        "output": recorded["record"] if "record" in recorded else recorded["refusal"],
        "review": recorded["review"],
        "review_valid": recorded["review_valid"],
        "bundle_sha256": recorded["bundle_sha256"],
        "receipt_sha256": recorded["receipt_sha256"],
        "frozen_policy": recorded["frozen_policy"],
        "supplied_policy": supplied,
        "arguments": recorded["arguments"],
        "policy": {"present": supplied is not None,
                   "reviewer_family": (supplied or {}).get("reviewer_family")},
        "receipt": recorded["receipt"],
        "result": result,
        "reason_matches_blocked_reason": recorded.get("reason_matches_blocked_reason"),
        "record_mentions_seat": recorded.get("record_mentions_seat"),
        "commit": revisions.get(identify_revision(module_digests,
                                                  recorded["module_sha256"])),
    }


def compare(rows, observations, module_digests, revisions):
    """Match each declared row to the call that ran, naming the first mismatch."""
    matched, shapes = [], set()
    for row in rows:
        case = row["case"]
        name = row["revision"]
        if name not in revisions:
            raise ReplayMismatch(case, "revision", f"undeclared revision {name}")
        # The declared revision has to be the commit that carries the module bytes
        # the row records, so a swapped revision cannot borrow another's evidence.
        if module_digests[name] != row["module_sha256"]:
            raise ReplayMismatch(case, "revision",
                                 f"{revisions[name]} does not carry module "
                                 f"{row['module_sha256']}")
        shape = (name, row["scenario"])
        if shape in shapes:
            raise ReplayMismatch(case, "scenario", f"duplicate call shape {shape[1]}")
        shapes.add(shape)
        observed = observations.get(shape)
        if observed is None:
            raise ReplayMismatch(case, "revision", f"no call observed for {name}")
        for field in ("case", "revision", "module_sha256", "scenario", "policy", "receipt",
                      "command", "argv", "request", "arguments", "decision_arguments",
                      "result", "output", "bundle_sha256", "review"):
            if field not in row or observed[field] != row[field]:
                raise ReplayMismatch(case, field, f"observed {observed[field]}")
        if observed["commit"] != revisions[name]:
            raise ReplayMismatch(case, "commit", f"observed {observed['commit']}")
        matched.append(observed)
    return matched


# -- the appended correction -----------------------------------------------


def insertion_for(name, text):
    """The bytes one named top-level correction adds before the closing brace."""
    return f",\n  {json.dumps(name)}: {json.dumps(text, ensure_ascii=False)}"


def with_correction(original, name, text):
    """The receipt with exactly one named top-level correction appended."""
    body = original.decode("utf-8")
    if not body.endswith(RECEIPT_TAIL):
        raise ReplayMismatch("receipt", "tail", repr(body[-8:]))
    appended = body[:-len(RECEIPT_TAIL)] + insertion_for(name, text) + RECEIPT_TAIL
    return appended.encode("utf-8")


def verify_correction(original, current, name):
    """Prove the correction is one appended key and nothing else changed.

    The bytes before the insertion have to be the committed bytes, and the
    insertion has to be the single `,\\n  "<name>": "<text>"` span that closes the
    last old value, so removing it recovers the original file exactly. Every key
    the receipt already carried keeps its position and its JSON encoding.
    """
    before, after = original.decode("utf-8"), current.decode("utf-8")
    if not before.endswith(RECEIPT_TAIL) or not after.endswith(RECEIPT_TAIL):
        raise ReplayMismatch("receipt", "tail", "the receipt does not end with a closed root")
    head = before[:-len(RECEIPT_TAIL)]
    if not after.startswith(head):
        raise ReplayMismatch("receipt", "prefix", "bytes before the insertion changed")
    middle = after[len(head):-len(RECEIPT_TAIL)]
    if not middle.startswith(",\n  "):
        raise ReplayMismatch("receipt", "insertion", "no single top-level key was appended")
    if after.replace(middle, "", 1) != before:
        raise ReplayMismatch("receipt", "removal", "removing the insertion did not recover")
    old = json.loads(before, object_pairs_hook=list)
    new = json.loads(after, object_pairs_hook=list)
    if len(dict(new)) != len(new) or len(dict(old)) != len(old):
        raise ReplayMismatch("receipt", "duplicate", "a key is carried twice")
    added = [key for key, _ in new if key not in dict(old)]
    if added != [name]:
        raise ReplayMismatch("receipt", "key", f"added {added}")
    if [key for key, _ in new[:len(old)]] != [key for key, _ in old]:
        raise ReplayMismatch("receipt", "order", "the old keys were reordered")
    text = dict(new)[name]
    if not isinstance(text, str):
        raise ReplayMismatch("receipt", "text", f"the correction is {type(text).__name__}")
    # The values are compared as plain data, so the key order kept above cannot
    # be confused with the encoding of a nested object.
    olds, news = json.loads(before), json.loads(after)
    encodings = {}
    for key in olds:
        frozen = json.dumps({key: olds[key]}, ensure_ascii=False, indent=2)
        kept = json.dumps({key: news[key]}, ensure_ascii=False, indent=2)
        if frozen != kept:
            raise ReplayMismatch("receipt", "encoding", key)
        encodings[key] = digest(frozen.encode("utf-8"))
    return {"name": name, "text": text, "insertion": middle, "old_keys": list(encodings),
            "encodings": encodings, "bytes": len(original), "appended": len(current)
            - len(original)}


def declared_correction(document):
    correction = document.get("correction")
    if (not isinstance(correction, dict) or correction.get("name") != CORRECTION_NAME
            or correction.get("receipt") != RECEIPT_PATH
            or not isinstance(correction.get("text"), str) or not correction["text"]):
        raise ReplayMismatch("ledger", "correction", "required named text is missing or invalid")
    return correction["text"]


def audit_correction(original, current, text):
    verified = verify_correction(original, current, CORRECTION_NAME)
    if verified["insertion"] != insertion_for(CORRECTION_NAME, text):
        raise ReplayMismatch("receipt", "text", "the insertion differs from the declared text")
    return verified


def apply_correction(path, original, text):
    current = path.read_bytes()
    if current != original:
        return "NOOP", audit_correction(original, current, text)
    candidate = with_correction(original, CORRECTION_NAME, text)
    verified = audit_correction(original, candidate, text)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        staged = Path(pending.name)
        try:
            os.fchmod(pending.fileno(), path.stat().st_mode & 0o777)
            pending.write(candidate)
            pending.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)
    return "APPLIED", verified


# -- run counters recorded in the accepted test file ------------------------


COUNTER = re.compile(r'"(passed|failed|rc)":\s*(-?\d+\.\d+|-?\d+|True|False|"[^"]*")')


def counter_literals(source):
    """Every literal run counter the accepted test file spells out, by line."""
    found = []
    for number, line in enumerate(source.splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        for match in COUNTER.finditer(line):
            field, literal = match.group(1), match.group(2)
            if "." in literal:
                kind = "float"
            elif literal in ("True", "False"):
                kind = "bool"
            elif literal.startswith('"'):
                kind = "text"
            else:
                kind = "int"
            found.append({"line": number, "field": field, "literal": literal,
                          "kind": kind})
    return found


def attribute_counter(literals, field, kind, claimed_test):
    """The recorded counter a row may be attributed to, or a refusal naming why not."""
    matches = [row for row in literals if row["field"] == field and row["kind"] == kind]
    if not matches:
        raise ReplayMismatch(field, "fixture",
                             f"{kind} {field} is AUSENTE, so it cannot be attributed to "
                             f"{claimed_test}")
    if len(matches) > 1:
        raise ReplayMismatch(field, "fixture", f"ambiguous {kind} {field}: "
                                               f"{[row['line'] for row in matches]}")
    return matches[0]


POLICY_COUNT = re.compile(r"float\(FROZEN_RUN_TESTS\)")


def policy_count_literals(source):
    """Every integral-float `test_count` the accepted test file builds, by line.

    These are policy values, not run counters: they are offered as a restated or
    drifted `RELEASE_POLICY`, so they say nothing about a run that measured 18.0.
    """
    found = []
    for number, line in enumerate(source.splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        if POLICY_COUNT.search(line) and "test_count" in line:
            found.append({"line": number, "field": "test_count", "kind": "float"})
    return found


def refuse_substitute(row):
    """Reject one located float control as evidence of a passed run."""
    field = row["field"]
    if row["kind"] != "float" or field not in ("failed", "test_count"):
        raise ReplayMismatch("FLOAT_RUN_CONTROL_MISATTRIBUTED", "substitute",
                             "expected a failed counter or a policy test_count")
    control = "run counter" if field == "failed" else "policy count"
    raise ReplayMismatch("FLOAT_RUN_CONTROL_MISATTRIBUTED", field,
                         f"{TEST_PATH}:{row['line']} is a {control} offered for a passed=float run")


def validate_matrix(document):
    if document.get("revisions") != REVISIONS:
        raise ReplayMismatch("ledger", "revisions", "both pinned commits are required")
    rows = document.get("calls")
    expected = {(revision, scenario) for revision in REVISIONS for scenario in SCENARIOS}
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ReplayMismatch("ledger", "calls", "the full revision and scenario matrix is required")
    for row in rows:
        if not isinstance(row, dict):
            raise ReplayMismatch("ledger", "calls", "a call row must be an object")
        revision, scenario = row.get("revision"), row.get("scenario")
        if (not isinstance(revision, str) or not isinstance(scenario, str)
                or (revision, scenario) not in expected
                or row.get("case") != f"{revision}_{scenario}" or row.get("kind") != "replay"):
            raise ReplayMismatch("ledger", "calls", "invalid or duplicate replay case")
        expected.remove((revision, scenario))


def audit_absence(document, source):
    rows = document.get("absent")
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise ReplayMismatch("ledger", "absent", "the float-run absence record is required")
    row = rows[0]
    literals = counter_literals(source)
    policy_counts = policy_count_literals(source)
    expected = {"path": TEST_PATH, "run_counters": literals,
                "passed_float": "AUSENTE", "policy_counts": policy_counts}
    substitutes = [counter for counter in literals if counter["kind"] == "float"] + policy_counts
    if (row.get("id") != "FLOAT_RUN_CONTROL_MISATTRIBUTED"
            or row.get("kind") != "AUSENTE" or row.get("attribution") != "withdrawn"
            or row.get("test") != "test_restated_policy_must_restate_the_types"
            or row.get("search") != expected
            or row.get("refused_substitutes") != substitutes
            or any(counter["field"] == "passed" and counter["kind"] == "float"
                   for counter in literals)):
        raise ReplayMismatch("ledger", "absent", "the recorded withdrawal or source census differs")


def main(argv):
    """Observe the declared rows, check the ledger, or apply the correction."""
    if set(argv[1:]) - {"--observe", "--check", "--apply"}:
        print(__doc__)
        return 2
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    root = repository_root(SURFACE)
    reader = GitReader(root)
    if "--apply" in argv:
        text = declared_correction(ledger)
        state, verified = apply_correction(root / RECEIPT_PATH, receipt_baseline(reader), text)
        print(json.dumps({"state": state, "correction": verified["name"], "bytes": verified["bytes"],
                          "appended": verified["appended"]}, sort_keys=True))
        return 0
    validate_matrix(ledger)
    if "--observe" not in argv:
        text = declared_correction(ledger)
        audit_absence(ledger, (root / TEST_PATH).read_text(encoding="utf-8"))
        audit_correction(receipt_baseline(reader), (root / RECEIPT_PATH).read_bytes(), text)
    seat, revisions = ledger["seat"], ledger["revisions"]
    module_digests = {name: digest(reader.blob(oid, MODULE))
                      for name, oid in revisions.items()}
    observed = {}
    with tempfile.TemporaryDirectory(dir=SURFACE) as area:
        for name, oid in revisions.items():
            tree = materialize(reader, oid, Path(area) / name)
            for case in ledger["calls"]:
                if case["revision"] != name:
                    continue
                request = {"case": case["case"], "scenario": case["scenario"], "seat": seat,
                           "receipt_coordinate": ledger["receipt_coordinate"]}
                recorded = replay(tree, request)
                observed[(name, case["scenario"])] = observe(recorded, module_digests,
                                                             revisions)
    if "--observe" in argv:
        print(json.dumps([observed[(row["revision"], row["scenario"])]
                          for row in ledger["calls"]], indent=2, sort_keys=True))
        return 0
    matched = compare(ledger["calls"], observed, module_digests, revisions)
    print(json.dumps({"matched": len(matched),
                      "revisions": sorted({row["revision"] for row in matched})}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv))
    except (FixtureError, ReplayMismatch) as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
