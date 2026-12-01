# SPDX-License-Identifier: AGPL-3.0-only
"""Verifier-owned plan and observation-only differential decisions."""

import ast
from dataclasses import dataclass
from io import BytesIO
import json
import os
from pathlib import Path
import stat
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from ..fixture_build.build import (
    FONT_PIN, RECEIPT_SCHEMA as BUILD_SCHEMA, SCOPE, SPEC_SCHEMA as SPEC_BODY_SCHEMA, TOOLCHAIN_PIN,
    canonical, digest, is_pin, resolve_actions, unique_keys,
)
from .protocol import FRAME_BYTES, HEIGHT, INITIAL, WIDTH


HERE = Path(__file__).resolve().parent
PLAN_SCHEMA = "re.live_observe.fixture_diff_plan/v3"
ARM_SCHEMA = "re.live_observe.fixture_diff_observation/v2"
PAIR_SCHEMA = "re.live_observe.fixture_diff_comparison/v2"
RECEIPT_SCHEMA = "re.live_observe.fixture_diff_receipt/v3"
OWNED_SCHEMA = "rea.owned_workflow.fixture_receipt/v1"
CAPTURE_SCHEMA = "rea.owned_workflow.capture/v1"
SPEC_SCHEMA = "re.live_observe.fixture_spec_receipt/v1"
MAX_ACTIONS = 32
MAX_RECORD = 1 << 20
MAX_OWNED = 64 * 1024  # OWNED_WORKFLOW archive and source bound
MAX_PIXELS = (MAX_ACTIONS + 2) * FRAME_BYTES
MAX_STDERR = 8192
PANELS = {"Start", "Details", "Options"}
BUILD_ARMS = ("clean", "mutant")
ARMS = ("original", *BUILD_ARMS)
STREAM_STOPS = {"eof", "timeout", "output_limit", "closed_input", "forced_cleanup", "unbound_response"}


class Refusal(ValueError):
    """The fixture evidence failed admission or integrity checks."""


def require(condition, reason):
    if not condition:
        raise Refusal(reason)


def read(path, maximum=MAX_RECORD, pin=None):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size <= maximum, "invalid_fixture_member")
        raw = stream.read(maximum + 1)
        require(len(raw) == info.st_size, "fixture_extent_changed")
    if pin is not None:
        require(is_pin(pin) and digest(raw) == pin, "fixture_pin_mismatch")
    return raw


def decode(raw):
    record = json.loads(raw, object_pairs_hook=unique_keys)
    require(type(record) is dict and raw == canonical(record), "noncanonical_fixture_record")
    return record


def scoped(record, schema):
    return (record.get("schema") == schema and record.get("promotion") is False
            and all(record.get(key) == value for key, value in SCOPE.items()))


def write_private(path, raw):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def write_destination(path):
    parent = path.parent.resolve(strict=True)
    require(parent == HERE or HERE in parent.parents, "output_outside_fixture_diff")
    require(path.name not in ("", ".", ".."), "invalid_fixture_destination")
    return parent / path.name


def validate_plan(plan):
    require(scoped(plan, PLAN_SCHEMA), "fixture_plan_scope_required")
    require(plan.keys() == {"schema", *SCOPE, "original_receipt_sha256", "actions", "panels",
                            "reset_occurrences", "initial_bgra_sha256", "visual_witnesses",
                            "tolerances", "expected_mutant", "compiler_inputs", "withheld_branch"},
            "invalid_fixture_plan_fields")
    require(is_pin(plan["original_receipt_sha256"]) and is_pin(plan["initial_bgra_sha256"]),
            "invalid_fixture_witness_pin")
    require(plan["tolerances"] == {"pixels": "byte_exact", "visible": "exact", "occurrences": "exact",
                                   "terminal": "zero_exit_empty_stderr_and_reaped"},
            "unsupported_observation_tolerances")
    actions, panels = plan["actions"], plan["panels"]
    require(type(actions) is str and 0 < len(actions) <= MAX_ACTIONS and set(actions) <= set("123b.")
            and "." in actions
            and type(panels) is list and len(panels) == len(actions) + 1 and panels[0] == "Start"
            and all(type(panel) is str and panel in PANELS for panel in panels),
            "incomplete_fixture_journal")
    resets = [index for index, action in enumerate(actions, 1) if action == "b"]
    require(resets and type(plan["reset_occurrences"]) is list
            and all(type(index) is int for index in plan["reset_occurrences"])
            and plan["reset_occurrences"] == resets and all(panels[index] == "Start" for index in resets),
            "incomplete_reset_witnesses")
    require(all(panels[index] == panels[index - 1] for index, action in enumerate(actions, 1) if action == "."),
            "invalid_repeat_witness")
    witnesses = plan["visual_witnesses"]
    require(type(witnesses) is dict and witnesses.keys() == PANELS, "incomplete_visible_witnesses")
    for witness in witnesses.values():
        require(type(witness) is list and len(witness) == 3 and type(witness[0]) is list
                and len(witness[0]) == 3 and all(type(byte) is int and 0 <= byte <= 255 for byte in witness[0])
                and is_pin(witness[1]) and is_pin(witness[2]), "invalid_visible_witness")
    require(len({canonical(witness) for witness in witnesses.values()}) == len(PANELS),
            "ambiguous_visible_witness")
    expected = plan["expected_mutant"]
    require(type(expected) is dict and expected.keys() ==
            {"input_index", "occurrence", "action", "source_visible", "original_visible", "reconstruction_visible"},
            "invalid_expected_divergence")
    index = expected["input_index"]
    require(type(index) is int and 0 <= index < len(actions)
            and type(expected["occurrence"]) is int and expected["occurrence"] == index + 1
            and expected["action"] == actions[index] and expected["action"] in "123"
            and expected["source_visible"] == panels[index]
            and expected["original_visible"] == panels[index + 1]
            and type(expected["reconstruction_visible"]) is str
            and expected["reconstruction_visible"] in PANELS - {"Start", panels[index + 1]},
            "invalid_expected_divergence")


def freeze(source, destination):
    draft = decode(read(source))
    require(draft.keys() == {"plan", "compiler_inputs"} and type(draft["plan"]) is dict,
            "invalid_fixture_draft")
    plan = draft["plan"]
    require(not (plan.keys() & {"compiler_inputs", "withheld_branch"}), "derived_fixture_plan_fields")
    inputs = draft["compiler_inputs"]
    require(type(inputs) is dict and inputs.keys() == set(BUILD_ARMS), "compiler_inputs_required")
    files = {}
    for role in BUILD_ARMS:
        entry = inputs[role]
        require(type(entry) is dict and entry.keys() == {"root", "receipt_sha256"}
                and type(entry["root"]) is str and Path(entry["root"]).is_absolute(),
                "invalid_compiler_input_reference")
        files[f"{role}.spec.json"], files[f"{role}.spec-body.json"] = read_spec(
            Path(entry["root"]), entry["receipt_sha256"])
    plan["compiler_inputs"] = audit_compiler_inputs(files, plan["actions"])
    plan["withheld_branch"] = branch_disposition(plan, plan["compiler_inputs"])
    validate_plan(plan)
    raw = canonical(plan)
    destination = write_destination(destination)
    write_private(destination, raw)
    sync_directory(destination.parent)
    return digest(raw)


def load_plan(path, pin):
    require(is_pin(pin), "invalid_fixture_plan_pin")
    raw = read(path, pin=pin)
    plan = decode(raw)
    validate_plan(plan)
    return raw, plan


def rgb_tile(frame, box):
    left, top, right, bottom = box
    rgb = bytearray()
    for y in range(top, bottom):
        for x in range(left, right):
            offset = (y * WIDTH + x) * 4
            rgb.extend(frame[offset:offset + 3][::-1])
    return digest(rgb)


def visible(frame, plan):
    witness = [list(frame[:3][::-1]), rgb_tile(frame, (8, 40, 152, 60)),
               rgb_tile(frame, (8, 60, 152, 85))]
    return next((panel for panel, reference in plan["visual_witnesses"].items() if witness == reference), None)


def initial_matches(frame, plan):
    return digest(frame) == plan["initial_bgra_sha256"] and visible(frame, plan) == plan["panels"][0]


@dataclass(frozen=True)
class Observation:
    ledger: dict
    pixels: bytes
    stderr: bytes


def coordinates(plan):
    return [None, *plan["actions"]]


def frame_row(index, action, frame, plan, repeat_of):
    return {"occurrence": index, "input_index": index - 1 if index else None, "action": action,
            "state": "observed", "bgra_sha256": digest(frame), "visible": visible(frame, plan),
            "repeat_of": repeat_of}


def missing_row(index, action, state):
    return {"occurrence": index, "input_index": index - 1 if index else None, "action": action,
            "state": state, "bgra_sha256": None, "visible": None, "repeat_of": None}


def observation_rows(plan, frames, missing):
    rows = []
    for index, action in enumerate(coordinates(plan)):
        if index < len(frames):
            frame = frames[index]
            previous = index - 1 if index and frame == frames[index - 1] else None
            rows.append(frame_row(index, action, frame, plan, previous))
        else:
            state = "gap" if missing == index else "cancelled"
            rows.append(missing_row(index, action, state))
    return rows


def accounting(rows):
    actions = rows[1:]
    return {"assigned": len(actions),
            **{state: sum(row["state"] == state for row in actions)
               for state in ("observed", "cancelled", "gap")},
            "initial": rows[0]["state"],
            "occurrences_observed": sum(row["state"] == "observed" for row in rows)}


def verify_bindings(plan, bindings, terminal, captured, missing):
    require(type(bindings) is dict and bindings.keys() == {"requests", "responses"},
            "invalid_action_binding")
    requests, responses = bindings["requests"], bindings["responses"]
    require(type(requests) is list and len(requests) == terminal["attempted"]
            and type(responses) is list and captured <= len(responses) <= captured + (missing is not None),
            "invalid_action_binding")
    require(all(type(header) is str and len(header) == len(INITIAL) * 2
                and all(nibble in "0123456789abcdef" for nibble in header)
                for header in (*requests, *responses)), "invalid_action_binding")
    require(len({header[:-2] for header in requests}) == len(requests)
            and all(header[:-2] != INITIAL[:-1].hex() and header[-2:] == action.encode("ascii").hex()
                    for header, action in zip(requests, plan["actions"])), "invalid_action_request")
    expected = [INITIAL.hex(), *requests]
    require(responses[:captured] == expected[:captured], "unbound_observed_frame")
    unbound = len(responses) > captured and responses[captured] != expected[captured]
    require(unbound == (terminal["stream_stop"] == "unbound_response"), "invalid_action_binding_stop")


def verify_observation(plan, plan_pin, role, artifact, observed):
    ledger, raw, stderr = observed.ledger, observed.pixels, observed.stderr
    require(scoped(ledger, ARM_SCHEMA) and ledger.keys() == {
        "schema", *SCOPE, "role", "run_id", "plan_sha256", "artifact_sha256", "rows",
        "bindings", "terminal", "accounting",
    } and ledger["role"] == role and ledger["plan_sha256"] == plan_pin
        and ledger["artifact_sha256"] == artifact, "observation_lineage_mismatch")
    require(type(ledger["run_id"]) is str and UUID(hex=ledger["run_id"], version=None).version == 4
            and UUID(hex=ledger["run_id"]).hex == ledger["run_id"], "invalid_fixture_run_id")
    rows = ledger["rows"]
    require(type(rows) is list and len(rows) == len(plan["actions"]) + 1
            and all(type(row) is dict for row in rows), "incomplete_observation_journal")
    states = [row.get("state") for row in rows]
    captured = states.count("observed")
    missing = states.index("gap") if "gap" in states else None
    end = captured * FRAME_BYTES
    require(end <= len(raw) <= MAX_PIXELS and len(stderr) <= MAX_STDERR, "invalid_observation_extent")
    frames = [raw[start:start + FRAME_BYTES] for start in range(0, end, FRAME_BYTES)]
    require(canonical({"rows": rows}) == canonical({"rows": observation_rows(plan, frames, missing)}),
            "observation_pixels_or_coordinates_mismatch")
    terminal = ledger["terminal"]
    require(type(terminal) is dict and terminal.keys() == {"returncode", "reaped", "group_gone",
            "stream_stop", "trailing_bytes", "stderr_sha256", "attempted"}
            and type(terminal["returncode"]) is int and type(terminal["reaped"]) is bool
            and type(terminal["group_gone"]) is bool and terminal["stream_stop"] in STREAM_STOPS
            and type(terminal["trailing_bytes"]) is int and terminal["trailing_bytes"] == len(raw) - end
            and terminal["stderr_sha256"] == digest(stderr)
            and type(terminal["attempted"]) is int and 0 <= terminal["attempted"] <= len(plan["actions"]),
            "invalid_terminal_evidence")
    counts = accounting(rows)
    require(canonical(ledger["accounting"]) == canonical(counts)
            and terminal["attempted"] == counts["observed"] + counts["gap"]
            and (missing is None or missing == captured), "assignment_accounting_mismatch")
    verify_bindings(plan, ledger["bindings"], terminal, captured, missing)
    require(captured or missing == 0, "missing_initial_observation")
    require(captured == len(rows) or missing is not None or
            (captured == 1 and not initial_matches(frames[0], plan)), "unaccounted_observation_gap")
    if captured and not initial_matches(frames[0], plan):
        require(captured == 1 and missing is None, "actions_before_verified_initial_state")
    return rows


def arm_reasons(plan, observed, rows, *, reference):
    reasons = []
    if rows[0]["bgra_sha256"] != plan["initial_bgra_sha256"] or rows[0]["visible"] != "Start":
        reasons.append("wrong_initial_state")
    for row in rows[1:]:
        index, action = row["occurrence"], row["action"]
        if row["state"] == "gap":
            reasons.append("lost_repeat" if action == "." else "observation_gap")
        if row["state"] != "observed":
            continue
        if action == "." and row["repeat_of"] != index - 1:
            reasons.append("changed_repeat")
        if index in plan["reset_occurrences"] and (
            row["bgra_sha256"] != plan["initial_bgra_sha256"] or row["visible"] != "Start"
        ):
            reasons.append("wrong_reset")
        if row["visible"] is None or (reference and row["visible"] != plan["panels"][index]):
            reasons.append("unexpected_visible_output")
    if any(row["state"] != "observed" for row in rows):
        reasons.append("incomplete_observation_journal")
    terminal = observed.ledger["terminal"]
    if terminal["stream_stop"] == "unbound_response":
        reasons.append("unbound_response")
    if (terminal["returncode"], terminal["stream_stop"], terminal["trailing_bytes"], observed.stderr) != (
        0, "eof", 0, b""
    ) or not (terminal["reaped"] and terminal["group_gone"]):
        reasons.append("unclean_terminal")
    return list(dict.fromkeys(reasons))


def compare(plan, original, candidate, original_rows, candidate_rows, role):
    reasons = {
        "original": arm_reasons(plan, original, original_rows, reference=True),
        role: arm_reasons(plan, candidate, candidate_rows, reference=role == "clean"),
    }
    prefix = []
    difference = None
    for left, right in zip(original_rows, candidate_rows, strict=True):
        if left["state"] != "observed" or right["state"] != "observed":
            break
        if left != right:
            difference = {key: left[key] for key in ("input_index", "occurrence", "action")}
            difference.update(source_visible=prefix[-1]["visible"] if prefix else None,
                              original_visible=left["visible"], reconstruction_visible=right["visible"],
                              original_bgra_sha256=left["bgra_sha256"],
                              reconstruction_bgra_sha256=right["bgra_sha256"])
            break
        prefix.append(left)
    status = "INCOMPLETE" if any(reasons.values()) else "FAIL" if difference else "OK"
    return {"schema": PAIR_SCHEMA, **SCOPE, "role": role, "status": status,
            "rc": {"OK": 0, "INCOMPLETE": 3, "FAIL": 5}[status], "first_difference": difference,
            "matching_prefix_occurrences": len(prefix), "matching_prefix_sha256": digest(canonical(prefix)),
            "reasons": reasons, "run_ids": [original.ledger["run_id"], candidate.ledger["run_id"]]}


def evaluate(plan, plan_pin, observations, artifacts):
    verified = {role: verify_observation(plan, plan_pin, role, artifacts[role], observations[role])
                for role in ARMS}
    require(len({observations[role].ledger["run_id"] for role in ARMS}) == len(ARMS), "reused_fixture_run")
    pairs = {role: compare(plan, observations["original"], observations[role],
                           verified["original"], verified[role], role) for role in ("clean", "mutant")}
    mutant = pairs["mutant"]
    expected = plan["expected_mutant"]
    localized = (mutant["status"] == "FAIL" and mutant["matching_prefix_occurrences"] == expected["occurrence"]
                 and all(mutant["first_difference"][key] == value for key, value in expected.items()))
    return pairs, pairs["clean"]["status"] == "OK" and localized


def owned_record(raw):
    owned = decode(raw)
    require(owned.get("schema") == OWNED_SCHEMA
            and owned.get("origin") == "fixture" and owned.get("visibility") == "private"
            and owned.get("promotion") is False and is_pin(owned.get("archive_sha256"))
             and is_pin(owned.get("capture_sha256")) and is_pin(owned.get("package_facts_sha256")),
             "owned_receipt_mismatch")
    return owned


def original_artifact(raw, capture_raw, plan):
    owned = owned_record(raw)
    require(digest(raw) == plan["original_receipt_sha256"], "owned_receipt_mismatch")
    captured = decode(capture_raw)
    frames = captured.get("frames")
    require(digest(capture_raw) == owned["capture_sha256"] and captured.get("schema") == CAPTURE_SCHEMA
            and captured.get("archive_sha256") == owned["archive_sha256"]
            and captured.get("source") == "zipapp_stdout_bgra"
            and captured.get("size") == [WIDTH, HEIGHT]
            and type(frames) is list and frames and type(frames[0]) is dict
            and frames[0].get("bgra_sha256") == plan["initial_bgra_sha256"], "initial_witness_mismatch")
    return owned["archive_sha256"]


def spec_member(raw):
    record = decode(raw)
    require(scoped(record, SPEC_SCHEMA) and record.get("mode") == "joined"
            and record.get("status") == record.get("terminal") == "OK"
            and type(record.get("rc")) is int and record["rc"] == 0,
            "joined_spec_receipt_required")
    members = record.get("receipts")
    require(type(members) is list and len(members) == 1 and type(members[0]) is dict,
            "spec_receipt_member_mismatch")
    member = members[0]
    require(member.get("path") == "spec.json" and member.get("schema") == SPEC_BODY_SCHEMA
            and member.get("profile") == "S" and member.get("digest_method") == "sha256_strict"
            and is_pin(member.get("sha256")), "spec_receipt_member_mismatch")
    return member["sha256"]


def read_spec(root, receipt_pin):
    require(is_pin(receipt_pin), "invalid_compiler_input_receipt_pin")
    receipt = read(root / "receipt.json", pin=receipt_pin)
    return receipt, read(root / "spec.json", pin=spec_member(receipt))


def audit_compiler_inputs(files, replay_actions):
    audited = {}
    for role in BUILD_ARMS:
        receipt = files[f"{role}.spec.json"]
        raw = files[f"{role}.spec-body.json"]
        spec_pin = spec_member(receipt)
        spec = decode(raw)
        parents = spec["parents"]
        require(digest(raw) == spec_pin and scoped(spec, SPEC_BODY_SCHEMA) and spec.get("mode") == "joined"
                and spec.get("status") == "OK" and type(spec.get("rc")) is int and spec["rc"] == 0
                and parents == decode(receipt).get("parents"), "compiler_input_pin_mismatch")
        visual = spec["visual"]
        states = {row["id"]: row for row in visual["states"]}
        timeline = visual["timeline"]
        occurrences = {row["id"]: row for row in timeline}
        require(len(states) == len(visual["states"]) and len(occurrences) == len(timeline) and timeline,
                "invalid_compiler_input_timeline")
        # The builder requires all static declarations to have occurrence-bound links.
        actions = resolve_actions(spec, states, occurrences)
        coordinates = sorted([states[source]["label"], action.decode("ascii")] for source, action in actions)

        # Decode the admitted journal from the same bytes mounted at /admitted.json.
        linked = {(link["transition"]["before"], link["transition"]["after"]): link["action"]
                  for link in spec["links"]}
        ordered = []
        for before, after in zip(timeline[:-1], timeline[1:], strict=True):
            pair = before["id"], after["id"]
            if pair in linked:
                ordered.append(linked[pair])
            else:
                require(after["repeat_of"] == before["id"] and not after["gap_before"]
                        and after["state_id"] == before["state_id"], "unproved_compiler_input_repeat")
                ordered.append(".")
        admitted_actions = "".join(ordered)
        journal = {"inputs": admitted_actions, "panels": [states[row["state_id"]]["label"] for row in timeline]}
        require(digest(canonical(journal)) == parents["journal"], "compiler_input_journal_pin_mismatch")
        require(admitted_actions != replay_actions, "replay_journal_exposed_to_compiler")
        audited[role] = {"receipt_sha256": digest(receipt), "spec_sha256": spec_pin,
                         "journal_sha256": parents["journal"], "exposed_coordinates": coordinates}
    return audited


def branch_disposition(plan, audited):
    expected = plan["expected_mutant"]
    coordinate = [expected["source_visible"], expected["action"]]
    exposed_by = [role for role in BUILD_ARMS if coordinate in audited[role]["exposed_coordinates"]]
    require(exposed_by, "withheld_branch_unproved")
    return {"status": "AUSENTE", "acceptance": "OPEN", "reason": "compiler_input_exposure",
            "coordinate": coordinate, "exposed_by": exposed_by}


def verify_compiler_inputs(files, plan):
    audited = audit_compiler_inputs(files, plan["actions"])
    require(audited == plan["compiler_inputs"], "frozen_compiler_inputs_mismatch")
    branch = branch_disposition(plan, audited)
    require(branch == plan["withheld_branch"], "frozen_branch_disposition_mismatch")
    return branch


def literal_actions(raw, archive_pin):
    require(len(raw) <= MAX_OWNED and digest(raw) == archive_pin, "owned_archive_pin_mismatch")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            require(archive.namelist() == ["__main__.py"]
                    and archive.getinfo("__main__.py").file_size <= MAX_OWNED, "invalid_owned_archive")
            source = archive.read("__main__.py")
        require(b"\r" not in source, "invalid_owned_archive")
        tree = ast.parse(source.decode("utf-8"))
        tables = [statement.value for statement in tree.body
                  if isinstance(statement, ast.Assign) and len(statement.targets) == 1
                  and isinstance(statement.targets[0], ast.Name) and statement.targets[0].id == "ACTIONS"]
        require(len(tables) == 1 and isinstance(tables[0], ast.Dict), "invalid_owned_action_table")
        actions = {}
        for key, value in zip(tables[0].keys, tables[0].values, strict=True):
            coordinate = ast.literal_eval(key)
            require(type(coordinate) is tuple and len(coordinate) == 2
                    and all(type(item) is str for item in coordinate) and coordinate not in actions
                    and isinstance(value, ast.Constant) and type(value.value) is str, "invalid_owned_action")
            actions[coordinate] = value
        return source, actions
    except (BadZipFile, RuntimeError, SyntaxError, UnicodeError) as error:
        raise Refusal("invalid_owned_archive") from error


def outside_literal(source, literal):
    lines = source.splitlines(keepends=True)
    start = sum(map(len, lines[:literal.lineno - 1])) + literal.col_offset
    end = sum(map(len, lines[:literal.end_lineno - 1])) + literal.end_col_offset
    return source[:start], source[end:]


def verify_lineage(files, plan):
    admitted = {}
    sources = {}
    for role, owner in (("clean", "original"), ("mutant", "mutant")):
        raw_receipt = files[f"{role}.spec.json"]
        raw_body = files[f"{role}.spec-body.json"]
        spec_pin = spec_member(raw_receipt)
        body = decode(raw_body)
        owned_raw = files[f"{owner}.owned.json"]
        owned = owned_record(owned_raw)
        owned_pin = digest(owned_raw)
        parents = decode(raw_receipt).get("parents")
        require(type(parents) is dict and parents.get("video") == parents.get("code") == owned_pin
                and parents.get("package_facts") == owned["package_facts_sha256"]
                and (owned_pin == plan["original_receipt_sha256"]) == (role == "clean")
                and digest(raw_body) == spec_pin and scoped(body, SPEC_BODY_SCHEMA)
                and body.get("parents") == parents, "spec_owned_lineage_mismatch")
        source, actions = literal_actions(files[f"{owner}.owned.pyz"], owned["archive_sha256"])
        facts = body.get("static_facts")
        require(type(facts) is dict and facts.get("archive_sha256") == owned["archive_sha256"]
                and digest(canonical(facts)) == parents["package_facts"]
                and facts.get("member") == {"path": "__main__.py", "bytes": len(source), "sha256": digest(source)}
                and [(row["from"], row["action"], row["to"]) for row in facts["actions"]]
                == [(*coordinate, node.value) for coordinate, node in actions.items()],
                "spec_owned_lineage_mismatch")
        sources[role] = source, actions
        admitted[role] = raw_body, spec_pin
    source, actions = sources["clean"]
    variant, variant_actions = sources["mutant"]
    expected = plan["expected_mutant"]
    key = expected["source_visible"], expected["action"]
    require(key in actions and key in variant_actions
            and actions[key].value == expected["original_visible"]
            and variant_actions[key].value == expected["reconstruction_visible"]
            and outside_literal(source, actions[key]) == outside_literal(variant, variant_actions[key]),
            "mutant_destination_lineage_mismatch")
    return admitted


def build_artifact(raw, spec_pin):
    build = decode(raw)
    require(scoped(build, BUILD_SCHEMA) and build.get("mode") == "joined" and build.get("status") == "OK"
            and build.get("spec_sha256") == spec_pin and build.get("toolchain_sha256") == TOOLCHAIN_PIN
            and build.get("font_sha256") == FONT_PIN and is_pin(build.get("artifact_sha256")),
            "sealed_build_mismatch")
    sources = build.get("source")
    require(type(sources) is dict and sources.keys() == {"__main__.py", "font.py", "model.py"}
            and all(map(is_pin, sources.values())) and digest(canonical(sources)) == build.get("source_sha256"),
            "sealed_build_source_mismatch")
    return build["artifact_sha256"]


def member_names():
    return {"plan.json", "original.capture.json",
            *(f"{owner}.owned.{suffix}" for owner in ("original", "mutant") for suffix in ("json", "pyz")),
            *(f"{role}.{suffix}.json" for role in ("clean", "mutant") for suffix in ("spec", "spec-body", "build")),
            *(f"{role}.{suffix}" for role in ARMS for suffix in ("json", "bgra", "stderr"))}


def make_receipt(files, plan_pin):
    require(set(files) == member_names(), "missing_diff_evidence_member")
    require(is_pin(plan_pin) and digest(files["plan.json"]) == plan_pin, "fixture_plan_pin_mismatch")
    plan = decode(files["plan.json"])
    validate_plan(plan)
    artifacts = {"original": original_artifact(files["original.owned.json"], files["original.capture.json"], plan)}
    admitted = verify_lineage(files, plan)
    branch = verify_compiler_inputs(files, plan)
    for role, (_, spec_pin) in admitted.items():
        artifacts[role] = build_artifact(files[f"{role}.build.json"], spec_pin)
    require(len(set(artifacts.values())) == len(ARMS), "reused_fixture_artifact")
    observations = {role: Observation(decode(files[f"{role}.json"]), files[f"{role}.bgra"],
                                      files[f"{role}.stderr"]) for role in ARMS}
    pairs, accepted = evaluate(plan, plan_pin, observations, artifacts)
    comparisons = {f"{role}.comparison.json": canonical(pair) for role, pair in pairs.items()}
    receipt = {
        "schema": RECEIPT_SCHEMA, **SCOPE, "status": "OK" if accepted else "FAIL",
        "rc": 0 if accepted else 5, "plan_sha256": plan_pin, "artifacts": artifacts,
        "comparisons": {role: pair["status"] for role, pair in pairs.items()},
        "accounting": {role: observation.ledger["accounting"] for role, observation in observations.items()},
        "withheld_journal": "OK" if accepted else "FAIL", "withheld_branch": branch,
        "live_admission": "AUSENTE",
        "members": {name: digest(raw) for name, raw in (files | comparisons).items()},
    }
    return receipt, comparisons


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(destination, files, plan_pin):
    receipt, comparisons = make_receipt(files, plan_pin)
    destination = write_destination(destination)
    destination.mkdir(mode=0o700)
    for name, raw in sorted((files | comparisons).items()):
        write_private(destination / name, raw)
    sync_directory(destination)
    # A crash before the rename leaves no published receipt.
    raw = canonical(receipt)
    staging = destination / ".receipt.pending"
    write_private(staging, raw)
    staging.rename(destination / "receipt.json")
    sync_directory(destination)
    sync_directory(destination.parent)
    return digest(raw), receipt


def reopen(destination, receipt_pin, plan_pin):
    require(is_pin(receipt_pin) and is_pin(plan_pin), "invalid_diff_readback_pin")
    require(destination.is_dir() and not destination.is_symlink(), "invalid_diff_evidence_directory")
    raw_receipt = read(destination / "receipt.json", pin=receipt_pin)
    receipt = decode(raw_receipt)
    require(scoped(receipt, RECEIPT_SCHEMA), "diff_receipt_scope_required")
    comparisons = {f"{role}.comparison.json" for role in ("clean", "mutant")}
    expected = member_names() | comparisons
    pins = receipt.get("members")
    require(type(pins) is dict and pins.keys() == expected and all(map(is_pin, pins.values()))
            and {path.name for path in destination.iterdir()} == expected | {"receipt.json"},
            "unexpected_diff_evidence_members")
    files = {}
    for name in expected:
        maximum = {".bgra": MAX_PIXELS, ".stderr": MAX_STDERR, ".pyz": MAX_OWNED}.get(Path(name).suffix, MAX_RECORD)
        files[name] = read(destination / name, maximum, pins[name])
    actual_comparisons = {name: files.pop(name) for name in comparisons}
    computed, recomputed_comparisons = make_receipt(files, plan_pin)
    require(raw_receipt == canonical(computed) and actual_comparisons == recomputed_comparisons,
            "diff_receipt_replay_mismatch")
    return computed
