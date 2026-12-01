"""Hygiene gates: router coverage, commit laws, secrets runner, privacy sweep.

AC-12 coverage for G-ROUTER, G-LAWS and G-SECRETS, with a non-vacuity
(G-NOVAC) mutant for every gate: each gate below has a passing control and
at least one refusal case that must fail. Standard library only. A
missing prerequisite fails its test; nothing passes by default.
"""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(os.environ.get("MV_TEST_REPO_ROOT") or Path(__file__).resolve().parent.parent)
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SECRETS_DIR = REPO_ROOT / "tests" / "fixtures" / "secrets"
if str(SECRETS_DIR) not in sys.path:
    sys.path.insert(0, str(SECRETS_DIR))
from tools.ownership import root_owned_paths
from tools import check_laws as laws  # noqa: E402
import gate  # noqa: E402

ROUTER_PY = REPO_ROOT / "tools" / "router_index.py"
LAWS_PY = REPO_ROOT / "tools" / "check_laws.py"
GATE_PY = SECRETS_DIR / "gate.py"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "secrets.yml"
HOOK = REPO_ROOT / ".githooks" / "pre-push"

GIT_TIMEOUT = 60
CLI_TIMEOUT = 180

# Split marker keeps this committed source inert under history scans.
_TOKEN_A = "gh"
_TOKEN_B = "p_"

# Stub scanner: same environment contract as the one exercised by the
# committed secrets fixture suite (STUB_STATUS/STUB_REPORT for history,
# STUB_NOGIT_* for controls, STUB_BLIND to hide one control directory).
_STUB = r"""#!/usr/bin/env python3
import json
import os
import sys


def _value(argv, flag):
    for pos, token in enumerate(argv):
        if token == flag and pos + 1 < len(argv):
            return argv[pos + 1]
    return ""


def main(argv):
    log = os.environ.get("STUB_ARGV_LOG", "")
    if log:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(argv) + "\n")
    nap = float(os.environ.get("STUB_SLEEP", "0") or 0)
    if nap:
        import time
        time.sleep(nap)
    prefix = "STUB_NOGIT" if "--no-git" in argv else "STUB"
    status = int(os.environ.get(prefix + "_STATUS", "0"))
    body = os.environ.get(prefix + "_REPORT", "[]")
    blind = os.environ.get("STUB_BLIND", "")
    if blind and os.path.basename(_value(argv, "--source")) == blind:
        status, body = 0, "[]"
    report = _value(argv, "--report-path")
    if os.environ.get("STUB_NO_WRITE", "") != "1" and report:
        with open(report, "w", encoding="utf-8") as handle:
            handle.write(body)
    trouble = os.environ.get(prefix + "_STDERR", "")
    if trouble:
        sys.stderr.write(trouble)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
"""


def _finding(rule="test-rule", secret="SENTINEL-SECRET",
             match="SENTINEL-MATCH", file="SENTINEL-FILE"):
    return json.dumps([{
        "RuleID": rule, "Secret": secret, "Match": match,
        "File": file, "StartLine": 1,
    }])


def _write_stub(directory):
    path = directory / "gitleaks-stub"
    path.write_text(_STUB, encoding="utf-8")
    os.chmod(path, 0o700)
    return path


def _scratch(case, prefix="mv-hygiene-"):
    path = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, path, True)
    os.chmod(path, 0o700)
    return path


def _git_env(extra=None):
    env = dict(os.environ)
    env.update({
        "GIT_AUTHOR_NAME": "tctx",
        "GIT_AUTHOR_EMAIL": "tctx@example.invalid",
        "GIT_COMMITTER_NAME": "tctx",
        "GIT_COMMITTER_EMAIL": "tctx@example.invalid",
        "GIT_CONFIG_NOSYSTEM": "1",
    })
    if extra:
        env.update(extra)
    return env


def _run_git(repo, *args, env=None):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, timeout=GIT_TIMEOUT,
        env=_git_env() if env is None else env)


def _make_repo(case, path, payloads):
    if shutil.which("git") is None:
        raise AssertionError("git is required on PATH")
    env = _git_env()
    path.mkdir(parents=True, exist_ok=True)
    case.assertEqual(_run_git(path, "init", "-q", env=env).returncode, 0)
    case.assertEqual(_run_git(path, "config", "user.email", "tctx@example.invalid", env=env).returncode, 0)
    case.assertEqual(_run_git(path, "config", "user.name", "tctx", env=env).returncode, 0)
    case.assertEqual(_run_git(path, "config", "commit.gpgsign", "false", env=env).returncode, 0)
    for name, body in payloads:
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    case.assertEqual(_run_git(path, "add", "-A", env=env).returncode, 0)
    case.assertEqual(_run_git(path, "commit", "-qm", "init", env=env).returncode, 0)


def _gate_cli(command, stub, repo, extra):
    env = dict(os.environ)
    env.update(extra)
    return subprocess.run(
        [sys.executable, "-I", str(GATE_PY), command,
         "--gitleaks", str(stub), "--repo", str(repo)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, timeout=CLI_TIMEOUT, env=env)


def _mirror(case):
    """Copy HEAD into a fresh scratch git repo (router reads git ls-files)."""
    dest = _scratch(case, prefix="mv-hygiene-router-")
    archive = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "HEAD"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=CLI_TIMEOUT)
    case.assertEqual(archive.returncode, 0, archive.stderr.decode("utf-8", "replace")[:400])
    extract = subprocess.run(
        ["tar", "-x", "-C", str(dest)], input=archive.stdout,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=CLI_TIMEOUT)
    case.assertEqual(extract.returncode, 0, extract.stderr.decode("utf-8", "replace")[:400])
    case.assertEqual(_run_git(dest, "init", "-q").returncode, 0)
    case.assertEqual(_run_git(dest, "add", "-A").returncode, 0)
    return dest


def _router_check(root):
    # The script resolves its root from its own path, so the scratch copy
    # must be the invoked one.
    return subprocess.run(
        [sys.executable, "-I", str(root / "tools" / "router_index.py"), "--check"],
        cwd=str(root), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, timeout=CLI_TIMEOUT)


BASELINE_RECORD = REPO_ROOT / "docs" / "ROUTER_INDEX_BASELINE.md"
DECISION_RECORD = REPO_ROOT / "docs" / "BASELINE_REFRESH_DECISION.md"
DECISION_PATH = DECISION_RECORD.relative_to(REPO_ROOT).as_posix()
OPERATOR_ARTIFACT = "docs/decisions/baseline-refresh.v1.yaml"
UNIT_FRAGMENT = "changes/unreleased/router-symlink-policy.md"
BASELINE_FACT_KEYS = ("policy_commit", "refresh_commit", "gate_green_from", "measurement_anchor",
                 "rows_before", "rows_after", "additions", "removals",
                 "unrelated_tracked_additions", "orphan_row")
STATUS_KEYS = ("acceptance", "acceptance_source")
BASELINE_KEYS = BASELINE_FACT_KEYS + STATUS_KEYS
DELTA_KEYS = ("refresh_commit", "rows_before", "rows_after", "additions", "removals",
                 "unrelated_tracked_additions", "orphan_row")
BASELINE_INT_KEYS = ("rows_before", "rows_after", "additions", "removals",
                     "unrelated_tracked_additions")
# A refresh publishes generated bytes; these are exactly the files the two
# builders write, so a hand-maintained neighbour such as catalogue/protocol.json
# or route/route_query.py cannot ride along as "generated".
GENERATED_EXACT = frozenset({"catalogue/nodes.jsonl", "catalogue/routes.tsv",
                             "route/docs.jsonl", "route/manifest.json"})
GENERATED_PREFIXES = ("catalogue/router/", "router/index/")
FRAGMENT_PREFIX = "changes/unreleased/"
FULL_SHA = re.compile(r"[0-9a-f]{40}\Z")
# The refresh is measured and unaccepted. Both pages have to say so, and neither
# may take the retracted claim back up: a signature proves the text was committed
# under the maintainer identity, not that the operator approved the rows.
PENDING_MARKERS = (
    "No operator decision exists",
    "ABSENT — do not invent",
    "retracted",
)
CLAIM = re.compile(r"\b(?:accepted|approv(?:ed|al)|sign[- ]?off|ratifi(?:ed|cation))\b",
                   re.I)
NEGATED_CLAIM = re.compile(r"(?:\bnot approved\b|never that the operator\s+approved\b"
                          r"|\bno page in this repository may describe the\s+refresh as approved\b)", re.I)
DELTA_REFERENCE = re.compile(r"\b(?:663|665|refresh)\b|f7d021a4bb", re.I)
UNSUPPORTED_CLAIMS = (
    "The accepting authority is",
    "is therefore accepted",
    "Accepted: the 665 added rows",
    "The operator approved the 663 unrelated rows.",
    "This refresh is accepted by the maintainer.",
    "Operator sign-off on the 665 added rows is recorded here.",
    "*Accepted*: the 665 added rows.",
)
DELTA_HEADER = "baseline_refresh_delta:"


def is_generated_path(path):
    """True for a path one of the two builders writes, and for nothing else."""
    return path in GENERATED_EXACT or path.startswith(GENERATED_PREFIXES)


def parse_block(text, header, keys, label):
    """Return one fenced `header` block of key/value lines, or raise.

    The block is the machine-readable half of the page, so a missing, duplicated
    or unknown key fails instead of reading as an absent field.
    """
    lines = text.splitlines()
    starts = [index for index, line in enumerate(lines) if line.strip() == header]
    if len(starts) != 1:
        raise AssertionError(
            "the %s needs exactly one %s block, found %d"
            % (label, header.rstrip(":"), len(starts)))
    record = {}
    for line in lines[starts[0] + 1:]:
        if not line.startswith("  ") or not line.strip():
            break
        key, separator, value = line.strip().partition(":")
        if not separator or not key or not value.strip():
            raise AssertionError("malformed %s line %r" % (label, line))
        if key in record:
            raise AssertionError("duplicate %s key %r" % (label, key))
        record[key] = value.strip()
    missing = [key for key in keys if key not in record]
    unknown = [key for key in record if key not in keys]
    if missing or unknown:
        raise AssertionError("%s keys missing %r unknown %r" % (label, missing, unknown))
    return record


def parse_baseline_record(text):
    """Return the fenced `baseline_refresh` block of the acceptance record."""
    return parse_block(text, "baseline_refresh:", BASELINE_KEYS, "baseline record")


def parse_delta_record(text, *, status=False):
    """Read the recorded measurement and reject the withdrawn decision form."""
    if any(line.strip() == "baseline_refresh_decision:" for line in text.splitlines()):
        raise AssertionError("a retracted decision block cannot serve as measurement evidence")
    keys = DELTA_KEYS + STATUS_KEYS if status else DELTA_KEYS
    return parse_block(text, DELTA_HEADER, keys, "delta record")


def acceptance_claims(text, label):
    """Flag assertions near the refresh or its recorded counts."""
    failures = []
    for paragraph in re.split(r"\n\s*\n", text):
        if any(claim in paragraph for claim in UNSUPPORTED_CLAIMS[:3]):
            failures.append("the %s makes an unsupported decision claim" % label)
        elif DELTA_REFERENCE.search(paragraph):
            if CLAIM.search(NEGATED_CLAIM.sub("", paragraph)):
                failures.append("the %s makes an unsupported decision claim" % label)
    return failures


def prose_failures(text, label):
    """Require the pending statements and check the page for unsupported claims."""
    return ["the %s omits %r" % (label, marker)
            for marker in PENDING_MARKERS if marker not in text] + acceptance_claims(text, label)


def pending_acceptance(record, artifact_present):
    """Require independent authority before a record may leave pending."""
    if artifact_present:
        return ["the operator artifact is present, so acceptance needs "
                "independent authority verification"]
    if (record["acceptance"], record["acceptance_source"]) != ("pending", "null"):
        return ["acceptance must be pending with a null source when the artifact is absent"]
    return []


def baseline_prose_failures(text):
    """Return what the baseline record says about the decision it has not got."""
    return prose_failures(text, "baseline record")


def decision_prose_failures(text):
    """Return what the delta record says about the decision it has not got."""
    failures = prose_failures(text, "delta record")
    if DELTA_HEADER not in text:
        failures.append("the delta record omits its %r block" % DELTA_HEADER)
    return failures


def baseline_record_failures(record, facts):
    """Return every disagreement between a parsed record and Git-derived facts."""
    failures = pending_acceptance(record, facts["artifact_present"])
    for key in ("policy_commit", "refresh_commit", "gate_green_from", "measurement_anchor"):
        if not FULL_SHA.match(record[key]):
            failures.append("%s is not a full 40-character lowercase identity: %r"
                            % (key, record[key]))
    for key in BASELINE_INT_KEYS:
        if not record[key].isdigit():
            failures.append("%s is not a non-negative integer: %r" % (key, record[key]))
    if failures:
        return failures
    for key in BASELINE_FACT_KEYS:
        recorded = int(record[key]) if key in BASELINE_INT_KEYS else record[key]
        if recorded != facts[key]:
            failures.append("%s records %r, the history has %r"
                            % (key, record[key], facts[key]))
    delta = facts["rows_after"] - facts["rows_before"] + facts["removals"]
    if facts["additions"] != delta:
        failures.append("additions %d do not explain the row delta %d"
                        % (facts["additions"], delta))
    # Every added row has one of three named origins; a row for a path the refresh
    # does not track is the stale-source condition, not an attribution.
    attributed = (facts["unrelated_tracked_additions"] + facts["link_additions"]
                  + facts["fragment_additions"] + facts["absent_additions"])
    if attributed != facts["additions"]:
        failures.append("the added rows do not partition: %d attributed, %d added"
                        % (attributed, facts["additions"]))
    if facts["absent_additions"]:
        failures.append("the refresh adds rows for %d path(s) it does not track"
                        % facts["absent_additions"])
    # The policy identity is bound to the code it describes, not to its format: a
    # clean commit that never touches the router must not be accepted as policy.
    for required in ("tools/router_index.py", UNIT_FRAGMENT):
        if required not in facts["policy_paths"]:
            failures.append("the policy commit does not change %s" % required)
    # The recorded green gate is checked on the digest the refresh itself broke.
    if not facts["fragment_digest_agrees"]:
        failures.append("%s publishes a stale node for %s"
                        % (facts["gate_green_from"], UNIT_FRAGMENT))
    # The field is bound to the history, not to whichever green commit is
    # convenient: the refresh is red on the fragment digest, and only the first
    # commit that republishes the fragment may be called green.
    if facts["refresh_digest_agrees"]:
        failures.append("the refresh publishes a fresh node for %s, so it is not the red gate"
                        % UNIT_FRAGMENT)
    if facts["gate_green_from"] != facts["first_green_commit"]:
        failures.append("gate_green_from records %r, the first commit with a fresh fragment node "
                        "is %r" % (facts["gate_green_from"], facts["first_green_commit"]))
    # Bind the measurement to a historical delta-only record.
    if facts["measurement_anchor"] in (facts["policy_commit"], facts["refresh_commit"]):
        failures.append("measurement_anchor %r reuses the policy or refresh commit"
                        % facts["measurement_anchor"])
    if DECISION_PATH not in facts["anchor_paths"]:
        failures.append("measurement_anchor %r does not carry %s"
                        % (facts["measurement_anchor"], DECISION_PATH))
    for key in DELTA_KEYS:
        if facts["anchor_fields"].get(key) != str(facts[key]):
            failures.append("the anchor records %s %r, the history has %r"
                            % (key, facts["anchor_fields"].get(key), facts[key]))
    # The current page carries the same measurement under its own header, so a
    # retracted claim cannot hide a delta that drifted after the retraction.
    for key in DELTA_KEYS:
        if facts["delta_fields"].get(key) != str(facts[key]):
            failures.append("the delta records %s %r, the history has %r"
                            % (key, facts["delta_fields"].get(key), facts[key]))
    # Separability: generated bytes move in the refresh commit only.
    stray = sorted(path for path in facts["refresh_paths"]
                   if not is_generated_path(path)
                   and not path.startswith(FRAGMENT_PREFIX))
    if stray:
        failures.append("the refresh commit changes non-generated paths: %s"
                        % ", ".join(stray[:5]))
    leaking = sorted(path for path in facts["policy_paths"] if is_generated_path(path))
    if leaking:
        failures.append("the policy commit changes generated paths: %s"
                        % ", ".join(leaking[:5]))
    return failures


class RouterHygieneTests(unittest.TestCase):
    """G-ROUTER: live coverage plus scratch-tree mutants."""

    def test_check_live_passes(self):
        proc = _router_check(REPO_ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertIn("METAVIEWER_ROUTER_COVERAGE 100%", proc.stdout)

    def test_check_rejects_unknown_option(self):
        proc = subprocess.run(
            [sys.executable, "-I", str(ROUTER_PY), "--bogus"],
            cwd=str(REPO_ROOT), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=CLI_TIMEOUT)
        self.assertEqual(proc.returncode, 2)

    def test_mirror_passes_then_unrouted_plant_rejected(self):
        mirror = _mirror(self)
        clean = _router_check(mirror)
        self.assertEqual(clean.returncode, 0, clean.stderr[-2000:])
        plant = mirror / "UNROUTED_PROBE.txt"
        plant.write_text("probe\n", encoding="utf-8")
        self.assertEqual(_run_git(mirror, "add", "UNROUTED_PROBE.txt").returncode, 0)
        proc = _router_check(mirror)
        self.assertEqual(proc.returncode, 1, proc.stdout[-2000:])
        self.assertIn("Stale or incomplete router", proc.stderr)

    def test_mirror_passes_then_stale_removal_rejected(self):
        mirror = _mirror(self)
        clean = _router_check(mirror)
        self.assertEqual(clean.returncode, 0, clean.stderr[-2000:])
        victim = mirror / "README.md"
        self.assertTrue(victim.is_file())
        self.assertEqual(_run_git(mirror, "rm", "--cached", "README.md").returncode, 0)
        victim.unlink()
        proc = _router_check(mirror)
        self.assertEqual(proc.returncode, 1, proc.stdout[-2000:])
        self.assertIn("Stale or incomplete router", proc.stderr)

    def _git_text(self, *args):
        proc = _run_git(REPO_ROOT, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        return proc.stdout

    def _commit_paths(self, commit):
        return [line for line
                in self._git_text("show", "--name-only", "--format=", commit).splitlines()
                if line]

    def _route_rows(self, rev):
        return [line.split("\t")[1]
                for line in self._git_text("show", rev + ":catalogue/routes.tsv").splitlines()[1:]]

    def _tree_modes(self, commit):
        modes = {}
        for line in self._git_text("ls-tree", "-r", commit).splitlines():
            meta, path = line.split("\t", 1)
            modes[path] = meta.split()[0]
        return modes

    def _fragment_digest_agrees(self, commit):
        """True when the node a commit publishes for the fragment hashes its bytes.

        This is the digest the refresh commit itself left stale: a commit that
        edits the fragment and republishes the table in the same step records the
        digest the fragment had before the edit, and the gate refuses there.
        """
        raw = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", commit + ":" + UNIT_FRAGMENT],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=GIT_TIMEOUT)
        self.assertEqual(raw.returncode, 0, raw.stderr[-2000:])
        route_id = None
        for line in self._git_text("show", commit + ":catalogue/routes.tsv").splitlines()[1:]:
            fields = line.split("\t")
            if len(fields) == 2 and fields[1] == UNIT_FRAGMENT:
                route_id = fields[0]
        if route_id is None:
            return False
        for line in self._git_text("show", commit + ":catalogue/nodes.jsonl").splitlines():
            if not line.strip():
                continue
            node = json.loads(line)
            if node["id"] == route_id:
                return node["source_sha256"] == hashlib.sha256(raw.stdout).hexdigest()
        return False

    def _baseline_facts(self, record):
        """Re-derive the recorded refresh from Git instead of trusting the page."""
        policy, refresh = record["policy_commit"], record["refresh_commit"]
        for commit in (policy, refresh):
            self.assertEqual(
                self._git_text("rev-parse", "--verify", commit + "^{commit}").strip(), commit)
        before, after = self._route_rows(refresh + "~1"), self._route_rows(refresh)
        added = sorted(set(after) - set(before))
        removed = sorted(set(before) - set(after))
        self.assertEqual(len(removed), 1, removed)
        modes = self._tree_modes(refresh)
        # Exactly three origins may enter a refresh: the tracked link the policy
        # makes routable, this unit's fragment, and paths the table was already
        # missing. A row for a path the refresh does not track is not attribution.
        link_rows = [path for path in added if modes.get(path) == "120000"]
        fragment_rows = [path for path in added if path == UNIT_FRAGMENT]
        absent_rows = [path for path in added if path not in modes]
        unrelated = [path for path in added
                     if path in modes and path != UNIT_FRAGMENT
                     and modes.get(path) != "120000"]
        # The commit the record names as the first whose gates are green, which
        # must be reachable from the refresh and still be in this history.
        gate = record["gate_green_from"]
        self.assertEqual(
            self._git_text("rev-parse", "--verify", gate + "^{commit}").strip(), gate)
        self.assertEqual(
            _run_git(REPO_ROOT, "merge-base", "--is-ancestor", refresh, gate).returncode, 0,
            "%s does not descend from the refresh" % gate)
        self.assertEqual(
            _run_git(REPO_ROOT, "merge-base", "--is-ancestor", gate, "HEAD").returncode, 0,
            "%s is not in this history" % gate)
        # Both historical gates, not just the one the record names: the refresh is
        # red on the fragment digest, and the first commit after it that
        # republishes the fragment is the only commit the record may call green.
        history = [refresh] + self._git_text("rev-list", "--reverse", refresh + "..HEAD").split()
        green = [commit for commit in history if self._fragment_digest_agrees(commit)]
        # Resolve the tracked measurement independently of the working pages.
        anchor = record["measurement_anchor"]
        self.assertEqual(
            self._git_text("rev-parse", "--verify", anchor + "^{commit}").strip(), anchor)
        self.assertEqual(
            _run_git(REPO_ROOT, "merge-base", "--is-ancestor", anchor, "HEAD").returncode, 0,
            "%s is not in this history" % anchor)
        anchor_text = self._git_text("show", anchor + ":" + DECISION_PATH)
        return {
            "policy_commit": policy,
            "refresh_commit": refresh,
            "gate_green_from": gate,
            "measurement_anchor": anchor,
            "rows_before": len(before),
            "rows_after": len(after),
            "additions": len(added),
            "removals": len(removed),
            "unrelated_tracked_additions": len(unrelated),
            "link_additions": len(link_rows),
            "fragment_additions": len(fragment_rows),
            "absent_additions": len(absent_rows),
            "fragment_digest_agrees": self._fragment_digest_agrees(gate),
            "refresh_digest_agrees": self._fragment_digest_agrees(refresh),
            "first_green_commit": green[0] if green else None,
            "later_green_commit": green[1] if len(green) > 1 else None,
            "anchor_fields": parse_delta_record(anchor_text),
            "delta_fields": parse_delta_record(
                DECISION_RECORD.read_text(encoding="utf-8"), status=True),
            "anchor_paths": self._commit_paths(anchor),
            "artifact_present": (os.path.lexists(REPO_ROOT / OPERATOR_ARTIFACT)
                                 or bool(self._git_text("ls-files", "--", OPERATOR_ARTIFACT))),
            "orphan_row": removed[0],
            "policy_paths": self._commit_paths(policy),
            "refresh_paths": self._commit_paths(refresh),
        }

    def test_baseline_refresh_record_matches_history(self):
        text = BASELINE_RECORD.read_text(encoding="utf-8")
        delta = DECISION_RECORD.read_text(encoding="utf-8")
        self.assertEqual(baseline_prose_failures(text), [])
        self.assertEqual(decision_prose_failures(delta), [])
        record = parse_baseline_record(text)
        self.assertEqual(baseline_record_failures(record, self._baseline_facts(record)), [])
        current_delta = parse_delta_record(delta, status=True)
        for key in STATUS_KEYS:
            self.assertEqual(current_delta[key], record[key])
        paths = self._git_text("grep", "-ilz", record["refresh_commit"][:10], "--", "*.md")
        for path in filter(None, paths.split("\0")):
            self.assertEqual(acceptance_claims((REPO_ROOT / path).read_text(encoding="utf-8"),
                                              path), [])

    def test_baseline_refresh_record_mutants_rejected(self):
        text = BASELINE_RECORD.read_text(encoding="utf-8")
        delta = DECISION_RECORD.read_text(encoding="utf-8")
        record = parse_baseline_record(text)
        facts = self._baseline_facts(record)
        self.assertEqual(baseline_record_failures(record, facts), [])
        self.assertEqual(baseline_prose_failures(text), [])
        self.assertEqual(decision_prose_failures(delta), [])
        policy, refresh = record["policy_commit"], record["refresh_commit"]
        mutants = {
            "shortened policy identity": (
                dict(record, policy_commit=policy[:12]), facts),
            "refresh identity off by one": (
                dict(record, refresh_commit=refresh[:-1] + ("0" if refresh[-1] != "0" else "1")), facts),
            "row count off by one": (
                dict(record, rows_before=str(int(record["rows_before"]) + 1)), facts),
            "additions off by one": (
                dict(record, additions=str(int(record["additions"]) + 1)), facts),
            "unrelated count short": (
                dict(record, unrelated_tracked_additions=str(int(record["unrelated_tracked_additions"]) - 1)), facts),
            "orphan row renamed": (
                dict(record, orphan_row=record["orphan_row"] + ".alt"), facts),
            "policy commit carries generated bytes": (
                record, dict(facts, policy_paths=facts["policy_paths"] + ["catalogue/routes.tsv"])),
            "policy commit never touches the router": (
                record, dict(facts, policy_paths=["INSTALL.md", "deps.lock"])),
            "refresh commit carries a source edit": (
                record, dict(facts, refresh_paths=facts["refresh_paths"] + ["tools/router_index.py"])),
            "refresh commit edits a hand-maintained catalogue input": (
                record, dict(facts, refresh_paths=facts["refresh_paths"] + ["catalogue/protocol.json"])),
            "unrelated rows double-counted": (
                dict(record, unrelated_tracked_additions="664"),
                dict(facts, unrelated_tracked_additions=664)),
            "added row whose source is absent from the refresh": (
                dict(record, unrelated_tracked_additions="662"),
                dict(facts, unrelated_tracked_additions=662, absent_additions=1)),
            "green gate moved onto the red refresh": (
                dict(record, gate_green_from=refresh), facts),
            "decision commit that never carried the decision": (
                record, dict(facts, anchor_paths=["INSTALL.md"])),
            "decision naming the wrong refresh": (
                record, dict(facts, anchor_fields=dict(facts["anchor_fields"],
                                                         refresh_commit="0" * 40))),
            "delta block naming the wrong refresh": (
                record, dict(facts, delta_fields=dict(facts["delta_fields"],
                                                      refresh_commit="0" * 40))),
            "delta block with a drifted count": (
                record, dict(facts, delta_fields=dict(facts["delta_fields"],
                                                      unrelated_tracked_additions="662"))),
            "decision moved onto the refresh commit": (
                dict(record, measurement_anchor=refresh),
                dict(facts, measurement_anchor=refresh)),
            "refresh publishes a stale fragment node": (
                record, dict(facts, fragment_digest_agrees=False)),
        }
        for name, (mutant_record, mutant_facts) in mutants.items():
            with self.subTest(name=name):
                self.assertTrue(baseline_record_failures(mutant_record, mutant_facts), name)
        # The acceptance gate is part of the record check, not a helper the check
        # happens to call: both arms are driven through the wired call and the
        # rejection has to name acceptance, so a check that stopped consulting it
        # cannot leave every record accepted.
        for name, (mutant_record, mutant_facts) in {
                "acceptance recorded without an artifact": (
                    dict(record, acceptance="accepted"), facts),
                "acceptance source filled without an artifact": (
                    dict(record, acceptance_source=OPERATOR_ARTIFACT), facts),
                "operator artifact present while the record is pending": (
                    record, dict(facts, artifact_present=True)),
        }.items():
            with self.subTest(name=name):
                failures = baseline_record_failures(mutant_record, mutant_facts)
                self.assertTrue(any("acceptance" in failure for failure in failures), failures)
        # A commit that is green but not the first one is still the wrong answer.
        # It re-derives its own facts — ancestry and the fragment digest both hold
        # there — so only the first-green binding can reject it, and the failure
        # has to be that binding rather than a plain field mismatch.
        if facts["later_green_commit"]:
            with self.subTest(name="green gate moved onto a later green commit"):
                later = parse_baseline_record(text)
                later["gate_green_from"] = facts["later_green_commit"]
                failures = baseline_record_failures(later, self._baseline_facts(later))
                self.assertTrue(
                    any("fresh fragment node" in failure for failure in failures), failures)
        # And the record cannot claim the refresh itself was green. Only the
        # digest fact changes, and the rejection has to be that clause: the gate
        # field stays the recorded one, so nothing else can carry the assertion.
        with self.subTest(name="refresh recorded as the green gate"):
            failures = baseline_record_failures(record, dict(facts, refresh_digest_agrees=True))
            self.assertTrue(any("is not the red gate" in failure for failure in failures),
                            failures)
        # A real commit that never touched the router is not a policy commit, so the
        # record cannot be replayed onto an unrelated unit by its format alone.
        replayed = parse_baseline_record(text)
        replayed["policy_commit"] = refresh
        self.assertTrue(baseline_record_failures(replayed, self._baseline_facts(replayed)),
                        "re-pointed policy commit")
        # The pending statements are required, not decorative: dropping one leaves a
        # record that reads as if the question had been settled.
        for marker in PENDING_MARKERS:
            with self.subTest(name="record without %r" % marker):
                self.assertTrue(baseline_prose_failures(text.replace(marker, "recorded")))
        # And the retracted claim cannot be re-issued on either page, whatever else
        # the page says, which is the whole point of retracting it.
        for page, body, check in (("record", text, baseline_prose_failures),
                                  ("delta record", delta, decision_prose_failures)):
            for claim in UNSUPPORTED_CLAIMS:
                with self.subTest(name="%s claims %r" % (page, claim)):
                    self.assertTrue(check(body + "\n" + claim + "\n"))

    def test_acceptance_status_matches_decision_artifact(self):
        record = {"acceptance": "pending", "acceptance_source": "null"}
        self.assertEqual(pending_acceptance(record, artifact_present=False), [])
        self.assertTrue(pending_acceptance(dict(record, acceptance="accepted"), False))
        self.assertTrue(pending_acceptance(dict(record, acceptance_source=OPERATOR_ARTIFACT), False))
        self.assertTrue(pending_acceptance(record, artifact_present=True))

    def test_anchor_carries_no_decision_block(self):
        record = parse_baseline_record(BASELINE_RECORD.read_text(encoding="utf-8"))
        anchor = self._git_text("show", record["measurement_anchor"] + ":" + DECISION_PATH)
        self.assertEqual(parse_delta_record(anchor)["refresh_commit"], record["refresh_commit"])
        with self.assertRaisesRegex(AssertionError, "retracted decision block"):
            parse_delta_record(anchor + "\nbaseline_refresh_decision:\n")

    def test_paraphrased_acceptance_rejected_on_another_page(self):
        body = "# Architecture\n\nRefresh f7d021a4bb is measured.\n"
        self.assertEqual(acceptance_claims(body, "architecture"), [])
        self.assertTrue(acceptance_claims(body + "\nThe operator approved the 663 rows.\n",
                                         "architecture"))


class CommitLawTests(unittest.TestCase):
    """G-LAWS: version, message, identity and range checks."""

    def _laws(self, *args):
        return subprocess.run(
            [sys.executable, "-I", str(LAWS_PY), *args],
            cwd=str(REPO_ROOT), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=CLI_TIMEOUT)

    def test_version_live_passes(self):
        proc = self._laws("--version")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Laws check: OK", proc.stdout)

    def test_message_file_valid_passes(self):
        tmp = _scratch(self)
        msg = tmp / "good.msg"
        msg.write_text("core: add replay journal tests\n", encoding="utf-8")
        proc = self._laws("--message-file", str(msg))
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_message_file_mutants_rejected(self):
        # Forbidden markers are built at runtime so this source stays clean.
        bad = {
            "scope": "other: add widgets\n",
            "imperative": "core: added widgets\n",
            "length": "core: add " + "x" * 70 + "\n",
            "token_a": "core: add widgets\n\n" + "Generated " + "with tooling\n",
            "token_b": "core: add widgets\n\n" + "Co-" + "Authored-By: t <t@e.i>\n",
        }
        for name, body in bad.items():
            with self.subTest(name=name):
                tmp = _scratch(self)
                msg = tmp / "bad.msg"
                msg.write_text(body, encoding="utf-8")
                proc = self._laws("--message-file", str(msg))
                self.assertEqual(proc.returncode, 1, body)
                self.assertIn("ERROR:", proc.stderr)

    def test_ident_cli_passes_and_rejects(self):
        good = "%s <%s> 100 +0200" % (laws.NAME, laws.EMAIL)
        proc = self._laws("--check-ident", good)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = self._laws("--check-ident", "someone <s@e.i> 100 +0200")
        self.assertEqual(proc.returncode, 1)

    def test_invalid_range_rejected(self):
        proc = self._laws("--range", "invalid..range")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR:", proc.stderr)


class SecretsGateTests(unittest.TestCase):
    """G-SECRETS: pins, CLI shape, stub-driven scans, runtime plants."""

    def _repo_with_context(self, parent):
        repo = parent / "repo"
        _make_repo(self, repo, [("note.txt", "clean content\n")])
        workflow = repo / ".github" / "workflows" / "secrets.yml"
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text(
            "name: Secrets\n# pinned digest " + gate.GITLEAKS_SHA256 + "\n",
            encoding="utf-8")
        return repo

    def test_pins_match_workflow_and_hook(self):
        workflow_text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(gate.GITLEAKS_VERSION, workflow_text)
        self.assertIn(gate.GITLEAKS_SHA256, workflow_text)
        self.assertTrue(HOOK.is_file())
        self.assertTrue(os.access(HOOK, os.X_OK))
        hook_text = HOOK.read_text(encoding="utf-8")
        self.assertIn("tests/fixtures/secrets/gate.py", hook_text)
        self.assertIn("stays blocked", hook_text)

    def test_help_and_usage_shape(self):
        proc = subprocess.run(
            [sys.executable, "-I", str(GATE_PY), "--help"],
            cwd=str(REPO_ROOT), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=CLI_TIMEOUT)
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(proc.stdout.startswith("usage: gate.py"))
        cases = [
            [],
            ["bogus", "--gitleaks", "/x", "--repo", "/y"],
            ["history", "--gitleaks", "relative-tool", "--repo", "/y"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                proc = subprocess.run(
                    [sys.executable, "-I", str(GATE_PY), *argv],
                    cwd=str(REPO_ROOT), stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, timeout=CLI_TIMEOUT)
                self.assertEqual(proc.returncode, 2)

    def test_missing_or_broken_tool_rejects(self):
        tmp = _scratch(self)
        repo = self._repo_with_context(tmp)
        missing = _gate_cli("history", tmp / "no-such-tool", repo, {})
        self.assertEqual(missing.returncode, 1)
        self.assertIn("history: rejected", missing.stdout)
        broken = tmp / "plain-file"
        broken.write_text("not executable\n", encoding="utf-8")
        os.chmod(broken, 0o600)
        proc = _gate_cli("history", broken, repo, {})
        self.assertEqual(proc.returncode, 1)

    def test_history_clean_passes_and_finding_rejects(self):
        tmp = _scratch(self)
        repo = self._repo_with_context(tmp)
        stub = _write_stub(tmp)
        clean = _gate_cli("history", stub, repo, {"STUB_STATUS": "0", "STUB_REPORT": "[]"})
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertIn("history: clean", clean.stdout)
        dirty = _gate_cli("history", stub, repo, {"STUB_STATUS": "1", "STUB_REPORT": _finding()})
        self.assertEqual(dirty.returncode, 1)
        self.assertIn("1 test-rule", dirty.stdout)
        self.assertNotIn("SENTINEL", dirty.stdout + dirty.stderr)

    def test_controls_all_detected_then_blind_rejected(self):
        tmp = _scratch(self)
        repo = self._repo_with_context(tmp)
        stub = _write_stub(tmp)
        ok_env = {"STUB_NOGIT_STATUS": "7", "STUB_NOGIT_REPORT": _finding()}
        ok = _gate_cli("controls", stub, repo, ok_env)
        self.assertEqual(ok.returncode, 0, ok.stdout)
        self.assertIn("controls: clean", ok.stdout)
        blind_env = dict(ok_env, STUB_BLIND="entropy")
        blind = _gate_cli("controls", stub, repo, blind_env)
        self.assertEqual(blind.returncode, 1)
        self.assertIn("control entropy: NOT detected", blind.stdout)

    def test_gate_combines_history_and_controls(self):
        tmp = _scratch(self)
        repo = self._repo_with_context(tmp)
        stub = _write_stub(tmp)
        base = {"STUB_STATUS": "0", "STUB_REPORT": "[]",
                "STUB_NOGIT_STATUS": "7", "STUB_NOGIT_REPORT": _finding()}
        ok = _gate_cli("gate", stub, repo, base)
        self.assertEqual(ok.returncode, 0, ok.stdout)
        self.assertIn("gate: clean", ok.stdout)
        bad = dict(base, STUB_STATUS="1", STUB_REPORT=_finding())
        proc = _gate_cli("gate", stub, repo, bad)
        self.assertEqual(proc.returncode, 1)

    def test_runtime_plants_live_in_scratch_only(self):
        tmp = _scratch(self)
        first = gate.generate_controls(tmp / "run-a", WORKFLOW)
        second = gate.generate_controls(tmp / "run-b", WORKFLOW)
        self.assertEqual(set(first), set(gate.CONTROL_IDS))
        self.assertEqual(set(second), set(gate.CONTROL_IDS))

        def _only(mapping, control_id):
            files = list(mapping[control_id].iterdir())
            self.assertEqual(len(files), 1)
            return files[0]

        for mapping in (first, second):
            for control_id, control_dir in mapping.items():
                with self.subTest(control_id=control_id):
                    self.assertTrue(str(control_dir).startswith(str(tmp) + os.sep))
                    target = _only(mapping, control_id)
                    self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
                    self.assertTrue(target.stat().st_size > 0)
        prefix = (_TOKEN_A + _TOKEN_B).encode("utf-8")
        self.assertIn(prefix, _only(first, "github").read_bytes())
        self.assertNotEqual(_only(first, "github").read_bytes(),
                            _only(second, "github").read_bytes())
        self.assertEqual(_only(first, "entropy").read_bytes(),
                         _only(second, "entropy").read_bytes())
        self.assertNotEqual(_only(first, "pem").read_bytes(),
                            _only(second, "pem").read_bytes())

    def test_generate_controls_rejects_bad_context(self):
        tmp = _scratch(self)
        empty = tmp / "empty.yml"
        empty.write_text("", encoding="utf-8")
        with self.assertRaises(gate.GateFailure):
            gate.generate_controls(tmp / "x", empty)
        nohash = tmp / "nohash.yml"
        nohash.write_text("name: Secrets\nno digest here\n", encoding="utf-8")
        with self.assertRaises(gate.GateFailure):
            gate.generate_controls(tmp / "y", nohash)

    def test_report_sanitizer_counts_and_rejects(self):
        tmp = _scratch(self)
        report = tmp / "r.json"
        report.write_text(
            '[{"RuleID": "b-rule"}, {"RuleID": "a-rule"}, {"RuleID": "b-rule"}]',
            encoding="utf-8")
        self.assertEqual(gate.summarize_findings(report), [("b-rule", 2), ("a-rule", 1)])
        for body in ("{oops", '{"a": 1}', '[{"RuleID": 7}]', '[42]'):
            with self.subTest(body=body):
                report.write_text(body, encoding="utf-8")
                with self.assertRaises(gate.GateFailure):
                    gate.summarize_findings(report)


class PrivacySweepTests(unittest.TestCase):
    """L5: no operator home path in tracked bytes, with a planted mutant."""

    def _tracked_files(self):
        proc = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files", "-z", "--cached"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=GIT_TIMEOUT)
        self.assertEqual(proc.returncode, 0)
        rels = [chunk.decode("utf-8") for chunk in proc.stdout.split(b"\0") if chunk]
        self.assertTrue(rels)
        return [REPO_ROOT / rel for rel in root_owned_paths(REPO_ROOT, rels)]

    @staticmethod
    def _sweep(paths, needle):
        return sorted(str(path) for path in paths if needle in path.read_bytes())

    def test_tracked_tree_has_no_operator_home(self):
        needle = str(Path.home()).encode("utf-8")
        hits = self._sweep(self._tracked_files(), needle)
        self.assertEqual(hits, [])

    def test_sweep_catches_planted_home(self):
        tmp = _scratch(self)
        home = str(Path.home())
        plant = tmp / "plant.txt"
        plant.write_text("see " + home + "/secret/file for details\n", encoding="utf-8")
        self.assertEqual(self._sweep([plant], home.encode("utf-8")), [str(plant)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
