# SPDX-License-Identifier: AGPL-3.0-only
"""Independently read back rule evidence on a fixed public transition schedule."""
from pathlib import Path

from contracts.ext.verify import ContractError, canonical_digest, decode
from factory.re_factory.kernel import sha256_rea_pin
from game.replay.events import mine_rules
from game.replay.records import rule_records
from game.replay.rule_witnesses import distinct_occurrences, reopen_event

from .custody import fixture_only
from .measure import readback_v1
from .replay_coverage import V1_RECEIPT_SHA256, bind_reference, case_key, public_replay_trace, reopen_schedule

S3_FIXTURES_SHA256 = "39dcec84489e6ea47ed8d8477edf5d99f54488d206b27e2ed6c333414b4537d1"
S3_EVENT_CONTROL = "S3-AMBIGUOUS-03"
EVENT = "rea.game.event/v1"
MODEL = "rea.game.model/v1"
RULE_SET = "rea.game.rule_set/v1"
CASE_ID = "v1-cross-001"
ENTITY = "0:red:1"
ACTION = "advance_fixture_tick"
VISIBLE_GUARD = "red_mark_visible_before_step"
MINIMUM_SUPPORT = 2

# Each advance is a synthetic fixture action from the preceding occurrence.
# The tape supplies the action even when a frame is visually identical or a
# hidden guard is unknown. The first occurrence reference is repeated in arm A.
# Effects come from V1's reopened event observations.
TRANSITIONS = {
    "cross-a-visible": ("a", VISIBLE_GUARD, (1, 1, 2, 3, 4)),
    "cross-b-visible": ("b", VISIBLE_GUARD, (1, 2, 4)),
    "cross-b-unknown": ("b", "red_collision_enabled", (3,)),
}


def _s3_event_control(adverse, catalog):
    from game.scene.fixture_inputs import pinned_bytes

    fixtures = decode(pinned_bytes(adverse, "FIXTURES.json", S3_FIXTURES_SHA256))
    vector, = (row for row in fixtures if row["id"] == S3_EVENT_CONTROL)
    catalog.validate(EVENT, vector["nominal"], profile="legacy")
    try:
        catalog.validate(EVENT, vector["adverse"], profile="legacy")
    except ContractError as error:
        if error.code == "SCHEMA" and str(error) == f"SCHEMA: {EVENT} $.event_kind: enum":
            return
        raise
    raise ValueError("S3 ambiguous event was accepted")


def _case_events(case):
    events = {}
    for event in case["events"]:
        if event["record"]["entity_ids"] != [ENTITY]:
            continue
        index = event["witness"]["occurrence"]["frame_index"]
        if index in events:
            raise ValueError("ambiguous red-track event at scheduled occurrence")
        events[index] = event
    return events


def _read_witnesses(cases, schedule, catalog):
    by_arm = {}
    records = {}
    for case in cases:
        if case["case_id"] != CASE_ID:
            continue
        key = case_key(case)
        source = schedule[key]
        bind_reference(source, case, public_replay_trace(case))
        arm = case["arm"]
        events = _case_events(case)
        scheduled = {index for side, _, indexes in TRANSITIONS.values() if side == arm for index in indexes}
        if arm in by_arm or events.keys() != scheduled:
            raise ValueError("duplicate case arm or incomplete scheduled red-track event inventory")
        by_arm[arm] = (case, events, canonical_digest(source))
        records.update(case["records"])

    if by_arm.keys() != {arm for arm, _, _ in TRANSITIONS.values()}:
        raise ValueError("scheduled rule case arm AUSENTE")
    evidence = {}
    for rule_id, (arm, guard, indexes) in TRANSITIONS.items():
        case, events, source_sha256 = by_arm[arm]
        occurrences = {row["frame_index"]: row for row in case["occurrences"]}
        rows = []
        for index in indexes:
            event = events[index]
            preceding = event["preceding_witness"]
            before = occurrences[index - 1]
            if (preceding is None or preceding["occurrence"]["frame_index"] != before["frame_index"]
                    or preceding["occurrence"]["frame_sha256"] != before["file_sha256"]
                    or preceding["clock"] != before["clock"]
                    or preceding["recording"] != event["witness"]["recording"]):
                raise ValueError("missing preceding occurrence for scheduled fixture step")
            if guard == VISIBLE_GUARD and not any(
                    sample["track_id"] == ENTITY and sample["frame_index"] == before["frame_index"]
                    and sample["clock"] == before["clock"] and sample["position_status"] == "observed"
                    and sample["occlusion"] == "visible" for sample in case["trajectories"]):
                raise ValueError("visible red-mark guard AUSENTE before scheduled step")
            row = reopen_event(case, event, occurrences[index], source_sha256)
            catalog.validate(EVENT, event["record"])
            records[row.event_ref["sha256"]] = event["record"]
            rows.append(row)
        evidence[rule_id] = distinct_occurrences(rows)
    return evidence, records


def _model(evidence):
    events = {row.event_ref["sha256"]: row.witness["occurrence"]
              for rows in evidence.values() for row in rows}
    return {"schema": MODEL, "scene_ids": [CASE_ID], "level_maps": [], "entities": [],
            "events": sorted(events), "physics": None, "rules": [], "hud_and_menus": [],
            "derived_from": sorted({row["frame_sha256"] for row in events.values()}),
            "evidence": [events[digest] for digest in sorted(events)]}


def _compare_rule(rule, rows):
    rule_id = rule["id"]
    arm, guard, _ = TRANSITIONS[rule_id]
    prestate = f"{CASE_ID}/{arm}/fixture_tick_ready"
    if (rule["prestate"], rule["action"], rule["guard"]) != (prestate, ACTION, guard):
        raise ValueError(f"{rule_id}: scheduled prestate, action or guard mismatch")

    refs = {link["sha256"] for link in rule["event_refs"]}
    expected_refs = {row.event_ref["sha256"] for row in rows}
    if refs - expected_refs:
        raise ValueError(f"{rule_id}: foreign event reference for scheduled case and arm")
    if expected_refs - refs:
        raise ValueError(f"{rule_id}: missing scheduled event reference")
    if not any(row.effect == rule["effect"] for row in rows):
        raise ValueError(f"{rule_id}: proposed effect is AUSENTE from the scheduled observations")

    guard_observed = guard == VISIBLE_GUARD
    support = 0
    expected_counterexamples = set()
    occurrences = []
    for row in rows:
        if not guard_observed:
            disposition = "unresolved_guard"
        elif row.effect == rule["effect"]:
            disposition = "support"
            support += 1
        else:
            disposition = "counterexample"
            expected_counterexamples.add(sha256_rea_pin(row.witness).sha256)
        occurrences.append({"event_ref": row.event_ref, "effect": row.effect, "witness": row.witness,
                            "rgb_sha256": row.rgb_sha256, "disposition": disposition})
    if {sha256_rea_pin(witness).sha256 for witness in rule["counterexamples"]} != expected_counterexamples:
        raise ValueError(f"{rule_id}: counterexample occurrence inventory mismatch")
    unique = support >= MINIMUM_SUPPORT and not expected_counterexamples
    if rule["observability"] != ("witnessed" if unique else "unresolved"):
        raise ValueError(f"{rule_id}: observability exceeds or differs from reopened evidence")

    return {"id": rule_id, "case_id": CASE_ID, "arm": arm, "guard_observed": guard_observed,
            "prestate": prestate, "action": ACTION, "guard": guard, "proposed_effect": rule["effect"],
            "observability": rule["observability"], "support": support,
            "unique_effect": rule["effect"] if unique else None, "occurrences": occurrences}


def _public_inputs(v1, receipt_sha256, *, origin, prep, visual, adverse):
    fixture_only(origin)
    if receipt_sha256 != V1_RECEIPT_SHA256:
        raise ValueError("accepted V1 public prediction receipt pin required")
    from game.scene.fixture_inputs import contract_catalog

    schedule, pins = reopen_schedule(prep, visual, origin=origin)
    cases = readback_v1(v1, receipt_sha256, origin=origin)
    catalog = contract_catalog()
    _s3_event_control(adverse, catalog)
    evidence, records = _read_witnesses(cases, schedule, catalog)
    return evidence, records, catalog, pins


def build_public_rule_set(v1, receipt_sha256, *, origin, prep, visual, adverse, effects):
    """Build a fixture proposal for one candidate effect in each scheduled scope."""
    evidence, records, catalog, _ = _public_inputs(v1, receipt_sha256, origin=origin, prep=prep,
                                                    visual=visual, adverse=adverse)
    if effects.keys() != evidence.keys():
        raise ValueError("candidate effects must cover the public rule schedule")
    rules = []
    for rule_id, rows in evidence.items():
        arm, guard, _ = TRANSITIONS[rule_id]
        prestate = f"{CASE_ID}/{arm}/fixture_tick_ready"
        effect = effects[rule_id]
        if not any(row.effect == effect for row in rows):
            raise ValueError(f"{rule_id}: proposed effect is AUSENTE from the scheduled observations")
        observed_guard = guard if guard == VISIBLE_GUARD else None
        key = prestate, ACTION, observed_guard
        mined = mine_rules(((*key, row.effect) for row in rows), MINIMUM_SUPPORT)
        unique = mined.get(key, {}).get("effect") == effect
        rules.append({"id": rule_id, "prestate": prestate, "action": ACTION, "guard": guard,
                      "effect": effect, "observability": "witnessed" if unique else "unresolved",
                      "event_refs": [row.event_ref for row in rows],
                      "counterexamples": [row.witness for row in rows
                                          if observed_guard is not None and row.effect != effect]})
    return rule_records(_model(evidence), rules, catalog, records)


def qualify_public_rules(v1, receipt_sha256, *, origin, prep, visual, adverse, rule_set, rule_set_sha256):
    """Verify a sealed rule set against frozen public evidence before reporting a score."""
    fixture_only(origin)
    from game.scene.fixture_inputs import pinned_bytes

    evidence, records, catalog, pins = _public_inputs(v1, receipt_sha256, origin=origin, prep=prep,
                                                       visual=visual, adverse=adverse)
    model = _model(evidence)
    model_pin = sha256_rea_pin(model).sha256
    records[model_pin] = model

    path = Path(rule_set).absolute()
    candidate = decode(pinned_bytes(path.parent, path.name, rule_set_sha256))
    catalog.validate(RULE_SET, candidate)
    if candidate["model"]["sha256"] != model_pin:
        raise ValueError("candidate model does not bind the public rule event inventory")
    by_id = {row["id"]: row for row in candidate["rules"]}
    if len(by_id) != len(candidate["rules"]) or by_id.keys() != evidence.keys():
        raise ValueError("missing, duplicate or foreign scheduled rule ID")
    compared = [_compare_rule(by_id[rule_id], rows) for rule_id, rows in evidence.items()]
    catalog.validate_closure(RULE_SET, candidate, records)
    return {"origin": "fixture", "promotion": False, "status": "PASS", "minimum_support": MINIMUM_SUPPORT,
            "rule_set_sha256": rule_set_sha256, "model_sha256": model_pin, "rules": compared,
            "source_pins": {**pins, "v1_receipt_sha256": receipt_sha256,
                            "s3_fixtures_sha256": S3_FIXTURES_SHA256},
            "s3_event_control": S3_EVENT_CONTROL}
