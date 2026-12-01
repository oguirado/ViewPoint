# SPDX-License-Identifier: AGPL-3.0-only
"""Replay the stored owner command stage by stage and decide the whole command.

Only the original fixture command runs. The complete `` && `` sequence must
equal the original stages, byte for byte, before anything is launched, so each
stage keeps its cgroup arguments and handoff guards and nothing outside the
offline fixture surface executes. Architecture v5 §7.5 and §8.3–8.4 decide the
whole command: missing evidence abstains, a refusal is a first-class row and
``rc == 0`` without the historical receipt is invalid.
"""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess

from ..fixture_build.build import SCOPE as EVIDENCE_SCOPE, digest
from . import evidence as ev


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[5]
SCHEMA = "re.live_observe.fixture_diff_stage_replay/v2"
MODULE = __package__
# The only containment kept. A stage without it is never launched.
CGROUP_SCOPE = "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0"
SEPARATOR = " && "
PYTHONPATH = "components/video-rea/factory:components/video-rea"
SCOPED_SUITE = "components/video-rea/factory/re_factory/live_observe/fixture_diff/run_scoped.sh"
# The historical B2 readback the owner command names. Expected digests come
# from here, never from the command under review.
B2_RECEIPT_PIN = "4db5d5306c6fe131e742c025e785dac503c33f09f03d90297331640fae02fefd"
B2_PLAN_PIN = "325e91af100ea8a5ed336abac855bc32276c879a44df1b901574545018b95f55"
B2_PINS = (B2_RECEIPT_PIN, B2_PLAN_PIN)
B2_GUARD = "${B2_BUNDLE:?custodian handoff required}"
B3_GUARD = "${B3_BUNDLE:?original B3 handoff required}"
ADVERSE = "test_original_b3_bundle_refuses_historical_pins"
ADVERSE_TEST = f"{MODULE}.test_fixture_diff.HistoricalBundleTest.{ADVERSE}"
# The original fixture commands, in order. A replay runs these bytes or nothing.
ORIGINAL = (
    ("scoped_suite", f"{CGROUP_SCOPE} env -u B3_BUNDLE bash {SCOPED_SUITE}"),
    ("b2_verify", f"{CGROUP_SCOPE} env PYTHONPATH={PYTHONPATH} python3 -B -m {MODULE} verify "
                  f'--out "{B2_GUARD}" --receipt-sha256 {B2_RECEIPT_PIN} --plan-sha256 {B2_PLAN_PIN}'),
    ("b3_readback", f'{CGROUP_SCOPE} env B3_BUNDLE="{B3_GUARD}" PYTHONPATH={PYTHONPATH} '
                    f"python3 -B -m unittest -v {MODULE}.test_fixture_diff.HistoricalBundleTest"),
)
ROLES = tuple(role for role, _ in ORIGINAL)
ORIGINAL_STAGES = tuple(stage for _, stage in ORIGINAL)
ORIGINAL_COMMAND = SEPARATOR.join(ORIGINAL_STAGES)
OK, PASS, INCOMPLETE, REFUSED = "OK", "PASS", "INCOMPLETE", "REFUSED"
UNRECOGNIZED, ABSENT = "unrecognized", "absent"
EXIT = {PASS: 0, INCOMPLETE: 3, REFUSED: 5}
STAGE_TIMEOUT = 900
WINDOW = 120
GUARD = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(:\?|\?)([^}]*)\}")
PINS = re.compile(r"--receipt-sha256 ([0-9a-f]{64}) --plan-sha256 ([0-9a-f]{64})")
DIAGNOSTIC = re.compile(rb"INCOMPLETE: ([a-z_]+)")
# One verbose unittest result line: the test name, its full dotted id and its status.
RESULT = re.compile(rb"^(test_\w+) \(([\w.]+)\) \.\.\. (.+)$", re.MULTILINE)
RAN = re.compile(rb"^Ran (\d+) tests? in [0-9.]+s$", re.MULTILINE)
# Constructs other than a simple command joined by `` && `` stay with the owner shell.
OPERATORS = ";|&<>\n()[]{}"


def split_stages(command):
    """Split on top-level `` && `` so that joining the stages restores the bytes."""
    stages, stack, start, index = [], [], 0, 0
    while index < len(command):
        char, top = command[index], stack[-1] if stack else None
        if top == "'":
            if char == "'":
                stack.pop()
        elif char == "\\":
            index += 1
        elif top == '"' and char == '"':
            stack.pop()
        elif top != '"' and char in "'\"":
            stack.append(char)
        elif command.startswith("$(", index) or command.startswith("${", index):
            stack.append("}" if command[index + 1] == "{" else ")")
            index += 1
        elif char == "`":
            stack.append("`")
        elif stack and char == stack[-1]:
            stack.pop()
        elif not stack:
            if command.startswith(SEPARATOR, index):
                stages.append(command[start:index])
                start = index = index + len(SEPARATOR)
                continue
            if char in OPERATORS:
                raise ev.Refusal("unsupported_stage_operator")
        index += 1
    stages.append(command[start:])
    ev.require(all(stage.strip() for stage in stages), "empty_stage")
    return stages


def handoff_guards(stage):
    """Name each ``${NAME:?message}`` handoff a stage refuses to run without."""
    return [(name, kind, message) for name, kind, message in GUARD.findall(stage)]


def unset(environment, name, kind):
    return name not in environment or (kind == ":?" and not environment[name])


def describe(stage, role, environment):
    """Identify a stage by text, role, executable and handoff states, never a handoff value."""
    guards = handoff_guards(stage) if stage else []
    try:
        argv = shlex.split(stage) if stage else []
    except ValueError:
        argv = []
    return {"stage": stage, "role": role, "executable": argv[0] if argv else None,
            "requires": [name for name, _, _ in guards],
            "handoff": {name: "absent" if unset(environment, name, kind) else "present"
                        for name, kind, _ in guards}}


def pins(stage):
    found = PINS.search(stage)
    return found.groups() if found else (None, None)


def difference(left, right, names=("stored", "rendered")):
    """The byte offset and bytes of the first difference, or None when both are equal."""
    if left == right:
        return None
    offset = len(os.path.commonprefix((left, right)))
    return {"first_differing_offset": offset,
            "differing_bytes": {name: text[offset:offset + WINDOW].decode("ascii", "backslashreplace")
                                for name, text in zip(names, (left, right))}}


def refusal(stage, role, reason, environment, *, expected=None, index=None, original=None):
    """A first-class REFUSED row for a stage the replay never launches."""
    row = {**describe(stage, role, environment), "status": REFUSED, "reason": reason,
           "launched": False, "rc": None, "expected_role": expected, "index": index}
    if original is not None:
        # The bytes to return to the owner begin at the first difference from the original stage.
        row.update(difference(stage.encode(), original.encode(), ("stage", "original")))
    return row


def admit(command, environment):
    """Split a stored command and refuse any departure from the original stage sequence.

    Returns the stages and a refused, unlaunched row naming the first departure,
    or None when every stage is the original one at its position. Nothing is
    launched before this decides.
    """
    try:
        stages = split_stages(command)
    except ev.Refusal as error:
        return [], refusal(command, UNRECOGNIZED, error.args[0], environment)
    for index, stage in enumerate(stages):
        if index == len(ORIGINAL_STAGES):
            return stages, refusal(stage, UNRECOGNIZED, "extra_stage", environment, index=index + 1)
        if stage != ORIGINAL_STAGES[index]:
            return stages, refusal(stage, UNRECOGNIZED, "stage_not_original", environment,
                                   expected=ROLES[index], index=index + 1, original=ORIGINAL_STAGES[index])
    if len(stages) < len(ORIGINAL_STAGES):
        return stages, refusal(None, ABSENT, "required_stage_absent", environment,
                               expected=ROLES[len(stages)], index=len(stages) + 1)
    return stages, None


def printed_pins(out):
    """The receipt digest and plan digest a verify stage printed."""
    try:
        plan = json.loads(out).get("plan_sha256")
    except (ValueError, AttributeError):
        plan = None
    return digest(out), plan


def judge_b2(stage, out, err):
    """The B2 stage passes only on the historical receipt read back under the historical pins."""
    if pins(stage) != B2_PINS:
        # The command under review never supplies the expected digests.
        return "b2_pin_not_historical"
    if printed_pins(out) != B2_PINS:
        # rc == 0 without the historical receipt is invalid.
        return "b2_receipt_not_reproduced"
    return None


def adverse_verdict(err):
    """Why the original adverse test did not pass in a verbose unittest transcript, or None.

    The judge reads a transcript. Only stage identity establishes who printed it.
    """
    results = RESULT.findall(err)
    outcomes = [status for _, ident, status in results if ident == ADVERSE_TEST.encode()]
    if len(outcomes) == 1 and outcomes[0].startswith(b"skipped"):
        return "adverse_skipped"
    ran = RAN.search(err)
    if outcomes != [b"ok"]:
        return "adverse_not_ok"
    if (not ran or int(ran[1]) != len(results) or any(status != b"ok" for _, _, status in results)
            or err.rstrip(b"\n").rsplit(b"\n", 1)[-1] != b"OK"):
        # The summary must account for every result line and report a bare OK.
        return "adverse_not_ok"
    return None


def judge_b3(stage, out, err):
    """The B3 stage passes only when the original adverse test ran and passed."""
    return adverse_verdict(err)


JUDGEMENTS = {"b2_verify": judge_b2, "b3_readback": judge_b3}


def assess(role, stage, rc, out, err):
    """Judge one executed stage of a known role from its exit code and captured streams."""
    row = {"rc": rc, "launched": True, "status": OK}
    if rc:
        return {**row, "status": REFUSED, "reason": "stage_failed"}
    judge = JUDGEMENTS.get(role)
    reason = judge(stage, out, err) if judge else None
    return {**row, "status": REFUSED, "reason": reason} if reason else row


def stopped_guard(guards, environment, rc, err):
    """Name the handoff whose shell guard stopped a stage before launch, if any."""
    if not rc:
        return None
    for name, kind, message in guards:
        if unset(environment, name, kind):
            text = message or ("parameter null or not set" if kind == ":?" else "parameter not set")
            if err.endswith(f"{name}: {text}\n".encode()):
                return name, message
    return None


def diagnostic(err):
    """Keep a verifier reason code from the last diagnostic line, never a path."""
    match = DIAGNOSTIC.fullmatch(err.rstrip(b"\n").rsplit(b"\n", 1)[-1])
    return match[1].decode() if match else None


def run_stage(role, stage, environment, cwd=ROOT, timeout=STAGE_TIMEOUT):
    """Run one original stage with its stored bytes, scope and handoff guards."""
    guards = handoff_guards(stage)
    row = describe(stage, role, environment)
    if not stage.startswith(CGROUP_SCOPE + " "):
        return {**row, "status": REFUSED, "reason": "stage_without_declared_scope",
                "launched": False, "rc": None}
    try:
        done = subprocess.run(["bash", "-c", stage], cwd=cwd, env=environment, capture_output=True,
                              timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {**row, "status": REFUSED, "reason": "stage_timeout", "launched": True, "rc": None}
    row.update(assess(role, stage, done.returncode, done.stdout, done.stderr))
    code = diagnostic(done.stderr)
    if code:
        row["diagnostic"] = code
    stopped = stopped_guard(guards, environment, done.returncode, done.stderr)
    if stopped:
        # The shell guard stopped the command before its executable ran.
        row.update(status=INCOMPLETE, launched=False, reason="handoff_absent",
                   stopped_by=stopped[0], message=stopped[1])
    return row


FIELDS = ("index", "role", "expected_role", "executable", "launched", "rc", "reason",
          "stopped_by", "message", "diagnostic")


def decide(command, rows):
    """Decide the whole command; a green first stage alone is never a pass."""
    raw = command.encode()
    roles = [row["role"] for row in rows]
    stopping = next((index for index, row in enumerate(rows) if row["status"] != OK), None)
    if stopping is None and roles == list(ROLES):
        whole, reason = PASS, None
    elif stopping is not None:
        whole = INCOMPLETE if rows[stopping]["status"] == INCOMPLETE else REFUSED
        reason = rows[stopping]["reason"]
    elif roles == [role for role in ROLES if role in roles]:
        # A green prefix of the original stages: the rest never ran.
        whole, reason = REFUSED, "required_stages_absent"
    else:
        whole, reason = REFUSED, "stage_sequence_mismatch"
    b2 = next((row for row in rows if row["role"] == "b2_verify"), None)
    b3 = next((row for row in rows if row["role"] == "b3_readback"), None)
    if b2 and b2["status"] == OK and b3 and b3["status"] == OK:
        readback, why = PASS, None
    elif b2 is None or b2["status"] == INCOMPLETE:
        readback, why = INCOMPLETE, "b2_readback_not_reached" if b2 is None else b2["reason"]
    elif b2["status"] == REFUSED:
        readback, why = REFUSED, b2["reason"]
    elif b3 is None or b3["status"] == INCOMPLETE:
        readback, why = INCOMPLETE, "b3_adverse_not_reached" if b3 is None else b3["reason"]
    else:
        readback, why = REFUSED, b3["reason"]
    first = None
    if stopping is not None:
        # The row carries the position of its stage in the command under review.
        first = {key: rows[stopping][key] for key in FIELDS if key in rows[stopping]}
    return {"schema": SCHEMA, **EVIDENCE_SCOPE, "live_admission": "AUSENTE",
            "whole_command": whole, "rc": EXIT[whole], "reason": reason,
            "historical_readback": {"status": readback, "reason": why},
            "historical_pins": {"receipt_sha256": B2_RECEIPT_PIN, "plan_sha256": B2_PLAN_PIN},
            "command": command, "command_bytes": len(raw), "command_sha256": digest(raw),
            "required_stages": list(ROLES), "stages": rows, "first_failing_stage": first,
            "stages_not_run": [role for role in ROLES if role not in roles],
            "handoff": {name: state for row in rows for name, state in row["handoff"].items()}}


def replay(command, environment, cwd=ROOT, timeout=STAGE_TIMEOUT):
    """Replay a stored command; nothing launches unless the whole sequence is the original."""
    stages, refused = admit(command, environment)
    if refused is not None:
        return decide(command, [refused])
    rows = []
    for index, stage in enumerate(stages, 1):
        # The first stage that is not OK stops the command; later stages never run.
        row = {"index": index, **run_stage(ROLES[index - 1], stage, environment, cwd, timeout)}
        rows.append(row)
        if row["status"] != OK:
            break
    return decide(command, rows)


def parity(stored, rendered):
    """Compare the stored command with the suite-rendered command byte for byte."""
    report = {"equal": stored == rendered, "stored_bytes": len(stored), "rendered_bytes": len(rendered),
              "stored_sha256": digest(stored), "rendered_sha256": digest(rendered), "first_differing_offset": None}
    report.update(difference(stored, rendered) or {})
    return report


LABEL = re.compile(rb"\[(\d+)\]")


def rendered_entry(path, index):
    """Read one command from a suite inventory, keeping every byte the suite wrote.

    A NUL inventory holds one record per NUL. At most one terminal NUL ends the
    last record; each other NUL ends the record before it, empty records
    included. Nothing else is split, stripped or read as a label, so the record
    at ``index`` is returned with its newlines and whatever the suite appended.
    A text inventory is numbered ``[index] rc=… :: … ::`` lines or one command
    per line.
    """
    raw = path.read_bytes()
    if b"\0" in raw:
        records = (raw[:-1] if raw.endswith(b"\0") else raw).split(b"\0")
        ev.require(1 <= index <= len(records), "rendered_entry_absent")
        return records[index - 1]
    parts = [part for part in raw.split(b"\n") if part.strip()]
    labeled = {int(match[1]): part for part in parts if (match := LABEL.match(part))}
    if labeled:
        # A rendered suite line carries its own number, after any file header lines.
        ev.require(index in labeled, "rendered_entry_absent")
        entry = labeled[index]
        return entry.split(b" :: ", 2)[2] if entry.count(b" :: ") >= 2 else entry
    ev.require(1 <= index <= len(parts), "rendered_entry_absent")
    return parts[index - 1]


def owner_replay(unit_result, rendered=None, index=1):
    """Replay the operator command and compare the active command with its rendering."""
    record = json.loads(unit_result.read_bytes(), object_pairs_hook=ev.unique_keys)
    operator_command = record.get("operator_tests_cmd")
    ev.require(type(operator_command) is str and operator_command, "owner_command_absent")
    if rendered is None:
        return replay(operator_command, dict(os.environ))

    active_command = record.get("tests_cmd")
    ev.require(type(active_command) is str and active_command, "tests_cmd_absent")
    entry = rendered_entry(rendered, index)
    comparison = parity(active_command.encode(), entry)
    report = replay(operator_command, dict(os.environ))
    report["suite_rendered_command"] = {
        "index": index, "command": entry.decode("utf-8", "replace"),
        "command_bytes": len(entry), "command_sha256": digest(entry)}
    report["command_parity"] = comparison
    if not comparison["equal"] and report["rc"] == EXIT[PASS]:
        report["rc"] = EXIT[REFUSED]
    return report
